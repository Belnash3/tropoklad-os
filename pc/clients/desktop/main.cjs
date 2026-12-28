"use strict";
const {app,BrowserWindow,dialog,ipcMain,Menu,session,desktopCapturer}=require("electron");
const fs=require("node:fs"),path=require("node:path"),crypto=require("node:crypto");
const {address,preview}=require("./endpoint.cjs");
const {pathToFileURL}=require("node:url");
const home=path.join(__dirname,"home.html");
let launcher,remote,connecting=false,activeCapture=false,leaving=false;
app.setName("Tropo Link");
function read(){
  try{
    const j=JSON.parse(fs.readFileSync(path.join(app.getPath("userData"),"servers.json"),"utf8"));
    if(typeof j.last==="string"&&typeof j.pins==="object"&&j.pins)return j;
  }catch{}
  return {last:"tropoklad.local",pins:{}};
}
function write(config){
  const folder=app.getPath("userData");
  fs.mkdirSync(folder,{recursive:true});
  fs.writeFileSync(path.join(folder,"servers.json"),JSON.stringify(config),{mode:0o600});
}
function fromHome(e){
  return launcher&&!launcher.isDestroyed()&&e.sender===launcher.webContents&&e.senderFrame===launcher.webContents.mainFrame&&e.senderFrame.url===pathToFileURL(home).href;
}
function originOf(url){
  try{return new URL(url).origin;}catch{return "";}
}
async function pin(target){
  const cert=await preview(target);
  const known=read(),saved=known.pins[target.name];
  if(cert!==saved){
    const changed=Boolean(saved);
    const answer=await dialog.showMessageBox(launcher,{
      type:changed?"warning":"question",title:"Tropo Link",defaultId:0,cancelId:0,noLink:true,
      buttons:["Отмена",changed?"Заменить после проверки":"Отпечаток совпадает"],
      message:changed?"Сертификат этого сервера изменился":"Проверьте сервер "+target.name,
      detail:(changed?"Возможно, это другое устройство. Сверьте новый отпечаток с владельцем.\n\n":"")+
        "На сервере откройте Tropo Link или введите tropo-web. Сравните SHA-256 по доверенному каналу до ввода пароля.\n\n"+cert
    });
    if(answer.response!==1)return null;
    known.pins[target.name]=cert;
  }
  known.last=target.name;
  write(known);
  return cert;
}
function closeRemote(){
  activeCapture=false;
  if(remote&&!remote.isDestroyed())remote.close();
}
function launch(){
  Menu.setApplicationMenu(null);
  launcher=new BrowserWindow({width:1060,height:700,minWidth:750,minHeight:510,backgroundColor:"#061813",autoHideMenuBar:true,
    webPreferences:{preload:path.join(__dirname,"launcher.cjs"),nodeIntegration:false,contextIsolation:true,sandbox:true}});
  launcher.webContents.setWindowOpenHandler(()=>({action:"deny"}));
  launcher.webContents.on("will-navigate",e=>e.preventDefault());
  launcher.on("close",()=>{leaving=true;closeRemote();});
  launcher.loadFile(home);
}
function connectTo(target,cert){
  const origin=originOf(target.origin);
  const allowed=url=>originOf(url)===origin;
  // A new in-memory session per computer prevents cookie and certificate cache reuse.
  const profile=session.fromPartition("link-"+crypto.randomUUID(),{cache:false});
  profile.setCertificateVerifyProc((request,done)=>{
    try{
      const leaf=new crypto.X509Certificate(request.certificate.data);
      done(request.hostname===target.ip&&leaf.fingerprint256===cert?0:-2);
    }catch{done(-2);}
  });
  const w=new BrowserWindow({width:1440,height:900,minWidth:640,minHeight:390,show:false,backgroundColor:"#061813",
    title:"Tropo Link  •  "+target.name,autoHideMenuBar:true,
    webPreferences:{session:profile,preload:path.join(__dirname,"remote.cjs"),nodeIntegration:false,contextIsolation:true,
      sandbox:true,webSecurity:true,allowRunningInsecureContent:false,webviewTag:false,devTools:false}});
  remote=w;
  const wc=w.webContents;
  const trusted=()=>!w.isDestroyed()&&w===remote&&allowed(wc.getURL());
  profile.webRequest.onBeforeRequest((d,done)=>{
    const dest=d.url.replace(/^wss:/,"https:");
    done({cancel:!allowed(dest)&&!dest.startsWith("data:image/")&&!dest.startsWith("blob:"+origin+"/")});
  });
  wc.setWindowOpenHandler(()=>({action:"deny"}));
  wc.on("will-navigate",(e,url)=>{if(!allowed(url))e.preventDefault();});
  wc.on("will-redirect",(e,url)=>{if(!allowed(url))e.preventDefault();});
  profile.setPermissionCheckHandler((sender,p,uri,details)=>{
    if(!trusted()||sender!==wc||(uri&&!allowed(uri)))return false;
    return ["fullscreen","keyboardLock","keyboard-lock","clipboard-sanitized-write","display-capture"].includes(p)||
           (p==="media"&&details.mediaType!=="video");
  });
  profile.setPermissionRequestHandler(async(sender,p,done,details)=>{
    if(!trusted()||sender!==wc||!w.isFocused()||!allowed(details.requestingUrl||wc.getURL()))return done(false);
    if(p==="media"){
      if(!details.mediaTypes?.includes("audio")||details.mediaTypes.includes("video"))return done(false);
      const choice=await dialog.showMessageBox(w,{type:"question",message:"Передать микрофон на "+target.name+"?",
        detail:"В приложениях сервера появится Tropo Link Microphone. Передача остановится после отключения.",
        buttons:["Отмена","Включить"],cancelId:0,defaultId:0});
      return done(choice.response===1&&trusted());
    }
    done(["fullscreen","keyboardLock","keyboard-lock","clipboard-sanitized-write","display-capture"].includes(p));
  });
  profile.setDisplayMediaRequestHandler(async(req,finish)=>{
    if(!trusted()||!w.isFocused()||req.frame!==wc.mainFrame||!req.audioRequested||!req.userGesture)return finish({});
    try{
      const reply=await dialog.showMessageBox(w,{type:"question",message:"Отправить системный звук этого ПК?",
        detail:"На сервер попадёт воспроизводимый звук, включая звонки и уведомления. Видеодорожка отключается сразу.",
        buttons:["Отмена","Поделиться звуком"],defaultId:0,cancelId:0});
      if(!trusted()||reply.response!==1)return finish({});
      const screens=await desktopCapturer.getSources({types:["screen"],thumbnailSize:{width:0,height:0}});
      if(!screens.length)return finish({});
      finish({video:screens[0],audio:"loopback"});
    }catch{finish({});}
  },{useSystemPicker:process.platform==="linux"});
  const release=()=>{
    activeCapture=false;
    if(!wc.isDestroyed()){wc.setIgnoreMenuShortcuts(false);wc.send("release");}
  };
  w.on("blur",release);
  w.on("leave-full-screen",release);
  wc.on("leave-html-full-screen",release);
  wc.on("before-input-event",(e,input)=>{
    if(!w.isFocused())return;
    if(input.control&&input.alt&&input.shift&&input.code==="KeyQ"){
      e.preventDefault();release();if(w.isFullScreen())w.setFullScreen(false);
    }
    if(!activeCapture&&input.type==="keyDown"&&input.code==="F11"){
      e.preventDefault();if(w.isFullScreen())w.setFullScreen(false);
    }
  });
  w.on("closed",()=>{
    if(remote===w)remote=null;
    activeCapture=false;
    profile.closeAllConnections();
    profile.clearStorageData().catch(()=>{});
    if(!leaving&&!launcher.isDestroyed()){launcher.show();launcher.focus();}
  });
  w.once("ready-to-show",()=>{
    if(!w.isDestroyed()){w.show();w.maximize();launcher.hide();}
  });
  wc.loadURL(target.origin+"/").catch(()=>{
    if(!w.isDestroyed())w.destroy();
    if(!launcher.isDestroyed())launcher.webContents.send("notice","Не удалось установить доверенное соединение. Проверьте адрес и отпечаток.");
  });
}
ipcMain.handle("last",e=>fromHome(e)?read().last:"");
ipcMain.handle("connect",async(e,input)=>{
  if(!fromHome(e)||connecting||remote)return "";
  connecting=true;
  try{
    const target=await address(input),cert=await pin(target);
    if(cert)connectTo(target,cert);
    return "";
  }catch(err){
    return err.code?"Сервер не отвечает. Проверьте адрес и доступность сети.":err.message;
  }finally{connecting=false;}
});
ipcMain.handle("capture",(e,on)=>{
  if(!remote||remote.isDestroyed()||e.sender!==remote.webContents||e.senderFrame!==remote.webContents.mainFrame)return false;
  activeCapture=Boolean(on&&remote.isFocused()&&remote.isFullScreen());
  remote.webContents.setIgnoreMenuShortcuts(activeCapture);
  // Chromium Keyboard Lock owns the actual capture; menu suppression alone is not a system grab.
  return false;
});
ipcMain.on("leave",e=>{if(remote&&e.sender===remote.webContents&&e.senderFrame===remote.webContents.mainFrame)closeRemote();});
app.whenReady().then(launch);
app.on("window-all-closed",()=>app.quit());

