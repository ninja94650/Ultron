"use strict";
const {app,BrowserWindow,ipcMain}=require("electron");
const {spawn}=require("node:child_process");
const path=require("node:path");
const readline=require("node:readline");
let win=null,child=null,ready=false,closing=false;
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
 child.on("error",()=>event("fatal",{message:"Could not start Python. Check the local Python environment and dependencies."}));
 child.on("exit",code=>{ready=false;if(!closing)event("fatal",{message:"ULTRON engine exited ("+String(code)+")."});});
}
function createWindow(){
 win=new BrowserWindow({width:1440,height:920,minWidth:1040,minHeight:680,backgroundColor:"#050b13",title:"ULTRON",show:false,
  webPreferences:{preload:path.join(__dirname,"preload.js"),contextIsolation:true,nodeIntegration:false,sandbox:true,webSecurity:true,allowRunningInsecureContent:false}});
 win.webContents.setWindowOpenHandler(()=>({action:"deny"}));
 win.webContents.on("will-navigate",e=>e.preventDefault());
 win.loadFile(path.join(__dirname,"index.html"));
 win.once("ready-to-show",()=>win.show());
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
app.whenReady().then(()=>{startBridge();createWindow();app.on("activate",()=>{if(BrowserWindow.getAllWindows().length===0)createWindow();});});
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
app.on("window-all-closed",()=>{if(process.platform!=="darwin")app.quit();});
