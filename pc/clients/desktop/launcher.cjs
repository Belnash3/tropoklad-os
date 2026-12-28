const {contextBridge,ipcRenderer}=require("electron");
contextBridge.exposeInMainWorld("linkLauncher",{
  last:()=>ipcRenderer.invoke("last"),connect:value=>ipcRenderer.invoke("connect",String(value)),
  notice:fn=>ipcRenderer.on("notice",(_,message)=>fn(String(message)))
});
