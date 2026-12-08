"use strict";
const $=id=>document.getElementById(id);let turns=0,activities=0,busy=false,liveActive=false;
function addMessage(speaker,text){const box=$("messages"),empty=box.querySelector(".empty-state");if(empty)empty.remove();const item=document.createElement("div");item.className="message "+(speaker==="user"?"user":"ultron");const label=document.createElement("span");label.className="speaker";label.textContent=speaker==="user"?"YOU":"ULTRON";const body=document.createElement("div");body.textContent=String(text||"");item.append(label,body);box.appendChild(item);box.scrollTop=box.scrollHeight;turns++;$("turn-count").textContent=String(turns).padStart(2,"0");}
function activity(text){const box=$("activity"),item=document.createElement("div"),dot=document.createElement("i"),label=document.createElement("span");item.className="activity-item";label.textContent=text;item.append(dot,label);box.prepend(item);while(box.children.length>12)box.lastChild.remove();activities++;$("activity-count").textContent=String(activities).padStart(2,"0");}
function setState(state,label){$("orb").className="orb "+(state||"");$("orb-state").textContent=(label||state||"IDLE").toUpperCase();}
async function send(command,payload={}){try{return await window.ultron.send(command,payload);}catch(e){activity(e.message||"Command failed");addMessage("ultron",e.message||"Command failed");return null;}}
function updateStatus(d){[["cpu","cpu-bar","cpu_percent"],["ram","ram-bar","ram_percent"],["disk","disk-bar","disk_percent"]].forEach(([t,b,k])=>{const n=Number(d[k]);$(t).textContent=Number.isFinite(n)?Math.round(n)+"%":"—";$(b).style.width=Number.isFinite(n)?Math.max(0,Math.min(100,n))+"%":"0%";});$("engine-state").classList.toggle("online",d.state==="online");$("engine-state").textContent=d.state==="online"?"● SYSTEM ONLINE":"● CONNECTING";}
$("composer").addEventListener("submit",async e=>{e.preventDefault();const text=$("prompt").value.trim();if(!text||busy)return;$("prompt").value="";addMessage("user",text);setState("thinking","THINKING");busy=true;await send("chat.send",{text});busy=false;});
$("prompt").addEventListener("keydown",e=>{if(e.key==="Enter"&&!e.shiftKey){e.preventDefault();$("composer").requestSubmit();}});
$("refresh-status").addEventListener("click",()=>send("status.get"));
$("save-memory").addEventListener("click",async()=>{
 const content=window.prompt("What should ULTRON remember?");
 if(!content||!content.trim())return;
 const title=window.prompt("Memory title (optional):",content.trim().slice(0,70))||"";
 await send("memory.remember",{title,content});
 activity("Memory save requested");
});
$("mic").addEventListener("click",async()=>{setState("listening","LISTENING");activity("Push-to-talk · local Whisper speech recognition");await send("voice.start");});
$("live-voice").addEventListener("click",async()=>{
 if(liveActive){await send("voice.live.stop");liveActive=false;return;}
 const ok=window.confirm("Start Gemini Live? Your microphone audio will stream to Google for a real-time voice conversation while this mode is active. No screen is shared. This mode is conversational only; use Push-to-talk for ULTRON tool actions. Free quota and provider terms apply. Use headphones to reduce echo.");
 if(!ok)return;
 setState("listening","CONNECTING LIVE");
 await send("voice.live.start",{cloud_consent:true});
});
$("screen").addEventListener("click",async()=>{if(!window.confirm("ULTRON will capture your screen and send the image to an eligible free cloud vision provider for this request. Continue?"))return;const q=window.prompt("What should ULTRON inspect?","Describe what is visible and identify anything that needs attention.");if(q===null)return;setState("thinking","SCREEN ANALYSIS");activity("One-time screen sharing approved");await send("screen.inspect",{cloud_consent:true,question:q,mode:"general"});});
document.querySelectorAll(".rail-btn").forEach(b=>b.addEventListener("click",async()=>{document.querySelectorAll(".rail-btn").forEach(x=>x.classList.remove("active"));b.classList.add("active");if(b.dataset.view==="memory"){
 await send("memory.list");activity("Memory catalogue requested");
 const id=window.prompt("To forget a memory, enter its ID. Leave blank to keep all memories.");
 if(id&&/^\\d+$/.test(id)&&window.confirm("Permanently delete memory #"+id+"?"))
  await send("memory.delete",{id:Number(id),confirm:true});
 }else if(b.dataset.view==="missions"){activity("Mission pipeline available");addMessage("ultron","Describe the task you want completed. I can launch the existing multi-agent mission pipeline after its normal approval.");}}));
window.ultron.onEvent(e=>{const t=e&&e.type,p=e&&e.payload||{};if(t==="ready"){updateStatus({state:"online"});setState("idle","SYSTEM READY");activity("ULTRON engine connected");send("status.get");}
else if(t==="chat.reply"){if(p.text)addMessage("ultron",p.text);setState("idle","STANDING BY");activity("Response generated · "+(p.handled_by||"assistant"));}
else if(t==="status")updateStatus(p);
else if(t==="voice.status"){setState(p.state==="listening"?"listening":"idle",p.state||"IDLE");if(p.message)activity(p.message);}
else if(t==="voice.transcript"){addMessage("user",p.text);activity("Speech transcribed locally");}
else if(t==="voice.live.text"){addMessage(p.speaker==="user"?"user":"ultron",p.text);activity("Gemini Live transcript");}
else if(t==="voice.live.status"){
 if(p.state==="active"||p.state==="connecting"){liveActive=true;setState("listening","LIVE VOICE");}
 if(p.state==="idle"||p.state==="error"){liveActive=false;setState("idle","STANDING BY");}
 if(p.message)activity(p.message);
}
else if(t==="screen.result"){addMessage("ultron","Screen analysis ("+(p.provider||"cloud")+"):\n\n"+(p.analysis||"No analysis returned."));setState("idle","STANDING BY");activity("Screen analysis complete");}
else if(t==="memory.list"){const items=Array.isArray(p.items)?p.items:[];addMessage("ultron",items.length?"Stored memories ("+items.length+"):\n\n"+items.map(x=>"#"+x.id+" · "+x.kind+" · "+x.title+"\n"+x.content).join("\n\n"):"Your memory store is empty.");}
else if(t==="memory.saved")activity("Memory saved · #"+p.id);
else if(t==="memory.deleted")activity(p.deleted?"Memory deleted":"Memory not found");
else if(t==="mission"){activity("Mission "+(p.state||"updated"));if(p.state==="completed")addMessage("ultron","Mission completed.\nWorkspace: "+(p.project_dir||"not specified")+"\nFiles: "+((p.written_files||[]).join(", ")||"See mission report")+"\n\n"+(p.summary||""));if(p.state==="failed")addMessage("ultron","Mission failed ("+(p.error||"unknown error")+").");}
else if(t==="alert"||t==="reminder")activity(p.message||p.text||t);
else if(t==="error"||t==="fatal"){liveActive=false;setState("idle","ATTENTION");activity(p.message||"Engine error");addMessage("ultron",p.message||"Engine error");}
else if(t==="diagnostic")activity(p.message||"Engine diagnostic");});
send("status.get");
