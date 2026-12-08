"use strict";
const {app,BrowserWindow,ipcMain,Tray,Menu,nativeImage}=require("electron");
const {spawn}=require("node:child_process");
const path=require("node:path");
const readline=require("node:readline");
let win=null,child=null,ready=false,closing=false,quitting=false,tray=null;
const allowed=new Set(["chat.send","status.get","memory.list","memory.remember","memory.delete","screen.inspect","voice.start","voice.live.start","voice.live.stop","sentinel.toggle"]);
function event(type,payload={}){if(win&&!win.isDestroyed())win.webContents.send("ultron:event",{type,payload});}
function startBridge(){
 const python=process.env.ULTRON_PYTHON||process.env.PYTHON||(process.platform==="win32"?"python":"python3");
 child=spawn(python,["-m","desktop_app.bridge"],{cwd:path.resolve(__dirname,".."),env:{...process.env,ULTRON_MAX_SPEND:"0",ULTRON_DESKTOP_CONTROL_ENABLED:process.env.ULTRON_DESKTOP_CONTROL_ENABLED||"false"},stdio:["pipe","pipe","pipe"],windowsHide:true});
 readline.createInterface({input:child.stdout}).on("line",line=>{
  if(line.length>65536)return;
  try{const msg=JSON.parse(line);if(!msg||typeof msg.type!=="string"||!msg.payload||typeof msg.payload!=="object")return;if(msg.type==="ready")ready=true;event(msg.type,msg.payload);}
  catch(_){event("error",{message:"Invalid response from the local engine."});}
 });
 child.stderr.on("data",chunk=>{if(/error|failed/i.test(String(chunk)))event("diagnostic",{message:"The local engine reported a diagnostic. See the private terminal log."});});
 child.on("error",()=>event("fatal",{message:"Could not start Python. Run scripts/run_ultron_windows.ps1 to prepare the local environment."}));
 child.on("exit",code=>{ready=false;if(!closing)event("fatal",{message:"ULTRON engine exited ("+String(code)+")."});});
}
function showWindow(){if(!win||win.isDestroyed())createWindow();else{if(win.isMinimized())win.restore();win.show();win.focus();}}
function createTray(){
 if(tray)return;
 const svg='<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 32 32"><circle cx="16" cy="16" r="14" fill="#071421" stroke="#55eaff" stroke-width="2"/><path d="M16 5 24 16 16 27 8 16Z" fill="none" stroke="#55eaff" stroke-width="2"/><circle cx="16" cy="16" r="3" fill="#55eaff"/></svg>';
 tray=new Tray(nativeImage.createFromDataURL("data:image/svg+xml;charset=utf-8,"+encodeURIComponent(svg)));
 tray.setToolTip("ULTRON");
 const refreshMenu=()=>{
  const login=app.getLoginItemSettings().openAtLogin;
  tray.setContextMenu(Menu.buildFromTemplate([
   {label:"Open ULTRON",click:showWindow},
   {label:"Start with Windows",type:"checkbox",checked:login,click:item=>app.setLoginItemSettings({openAtLogin:item.checked,openAsHidden:true})},
   {type:"separator"},
   {label:"Quit ULTRON",click:()=>{quitting=true;app.quit();}}
  ]));
 };
 refreshMenu();
 tray.on("click",showWindow);
 tray.on("right-click",refreshMenu);
}
function createWindow(){
 win=new BrowserWindow({width:1440,height:920,minWidth:1040,minHeight:680,backgroundColor:"#050b13",title:"ULTRON",show:false,
  webPreferences:{preload:path.join(__dirname,"preload.js"),contextIsolation:true,nodeIntegration:false,sandbox:true,webSecurity:true,allowRunningInsecureContent:false}});
 win.webContents.setWindowOpenHandler(()=>({action:"deny"}));
 win.webContents.on("will-navigate",e=>e.preventDefault());
 win.loadFile(path.join(__dirname,"index.html"));
 win.once("ready-to-show",()=>win.show());
 win.on("close",e=>{if(!quitting){e.preventDefault();win.hide();event("app.tray",{message:"ULTRON is still running in the system tray."});}});
 win.on("closed",()=>{win=null;});
}
ipcMain.handle("ultron:send",(_event,msg)=>{
 if(!child||!ready)throw new Error("ULTRON engine is not ready.");
 if(!msg||typeof msg!=="object"||!allowed.has(msg.command))throw new Error("Unsupported command.");
 const payload=msg.payload&&typeof msg.payload==="object"?msg.payload:{};
 const encoded=JSON.stringify({command:msg.command,payload});
 if(Buffer.byteLength(encoded,"utf8")>60000)throw new Error("Request is too large.");
 child.stdin.write(encoded+"\n");return {accepted:true};
});
const gotLock=app.requestSingleInstanceLock();
if(!gotLock){app.quit();}
else{
 app.on("second-instance",showWindow);
 app.whenReady().then(()=>{app.setAppUserModelId("com.ultron.assistant");createTray();startBridge();createWindow();app.on("activate",showWindow);});
}
app.on("before-quit",event=>{
 if(closing)return;
 if(!child||child.killed){closing=true;return;}
 event.preventDefault();
 closing=true;
 const forceExit=setTimeout(()=>{try{if(child&&!child.killed)child.kill();}catch(_){}app.quit();},6000);
 child.once("exit",()=>{clearTimeout(forceExit);child=null;app.quit();});
 try{child.stdin.end(JSON.stringify({command:"app.shutdown",payload:{}})+"\n");}
 catch(_){try{child.kill();}catch(__){}}
});
app.on("window-all-closed",()=>{});
