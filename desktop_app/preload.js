"use strict";
const {contextBridge,ipcRenderer}=require("electron");
const allowed=new Set(["chat.send","status.get","memory.list","memory.remember","memory.delete","screen.inspect","voice.start","voice.live.start","voice.live.stop","sentinel.toggle"]);
contextBridge.exposeInMainWorld("ultron",Object.freeze({
 send(command,payload={}){if(!allowed.has(command))return Promise.reject(new Error("Unsupported command."));return ipcRenderer.invoke("ultron:send",{command,payload});},
 onEvent(callback){if(typeof callback!=="function")return ()=>{};const listener=(_event,message)=>callback(message);ipcRenderer.on("ultron:event",listener);return ()=>ipcRenderer.removeListener("ultron:event",listener);}
}));
