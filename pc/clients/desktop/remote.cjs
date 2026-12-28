const {contextBridge,ipcRenderer}=require("electron");
contextBridge.exposeInMainWorld("tropoNative",{
  capture:on=>ipcRenderer.invoke("capture",on===true),
  onRelease:fn=>ipcRenderer.on("release",()=>fn()),
  leave:()=>ipcRenderer.send("leave")
});
