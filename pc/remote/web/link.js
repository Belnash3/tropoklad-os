import RFB from "/core/rfb.js";
import keysyms from "/core/input/keysymdef.js";
const $=id=>document.getElementById(id);
const show=(id,on=true)=>$(id).hidden=!on;
const mobile=location.protocol==="http:"&&location.hostname==="127.0.0.1";
const wsurl=kind=>(mobile?"ws://":"wss://")+location.host+"/stream/"+kind;
const errorText={expired:"Задайте собственный пароль для Tropo Link и SSH.",weak:"Используйте 12 и более символов без двоеточий и пробелов по краям.",denied:"Проверьте имя пользователя и пароль.",limited:"Много попыток. Подождите минуту.",unavailable:"Сервер запускается. Попробуйте ещё раз."};
let rfb=null,seq=0,connected=false,lastClip="",lock=false,full=false;
const channels=new Map();
const held=new Map();
const bridge=window.tropoNative;
let timer=0,hideTimer=0;
function notify(s){
  clearTimeout(timer);
  $("toast").textContent=s;
  show("toast");
  timer=setTimeout(()=>show("toast",false),4500);
}
function indicators(){
  const active=Array.from(channels.values()).filter(c=>c.on);
  const items=[];
  if(active.some(c=>c.kind==="mic"))items.push("● Микрофон");
  if(active.some(c=>c.kind==="return"))items.push("● Звук вкладки");
  if(lock)items.push("Клавиши на сервере");
  $("tags").textContent=items.join("   •   ");
  show("tags",items.length>0);
  for(const kind of ["mic","return","sound"]){
    const button=$(kind==="return"?"share":kind);
    const on=!!channels.get(kind)?.on;
    button.classList.toggle("on",on);
    button.setAttribute("aria-pressed",on);
    if(kind==="return")button.textContent=on?"Остановить передачу звука":"Передать звук вкладки на сервер";
  }
}
function hidePanels(){
  show("keyboard",false);
  show("tools",false);
  releaseHeld();
}
function toolbar(visible){
  clearTimeout(hideTimer);
  show("bar",visible);
  show("reveal",!visible&&connected);
  if(!visible)hidePanels();
  rfb?.focus();
}
function delayedHide(){
  clearTimeout(hideTimer);
  hideTimer=setTimeout(()=>{if($("keyboard").hidden&&$("tools").hidden&&connected)toolbar(false);},4200);
}
function stopStream(kind,warn=false){
  const c=channels.get(kind);
  if(!c)return;
  channels.delete(kind);
  c.stream?.getTracks().forEach(t=>t.stop());
  c.source?.disconnect();
  c.node?.disconnect();
  c.context?.close().catch(()=>{});
  if(c.ws){
    c.ws.onclose=null;c.ws.onerror=null;
    c.ws.close();
  }
  if(warn)notify(kind==="mic"?"Микрофон недоступен или уже занят.":"Передача звука завершена.");
  indicators();
}
async function toggleStream(kind){
  if(channels.has(kind)){stopStream(kind);return;}
  if(!connected)return;
  const c={kind,on:false};
  const current=()=>channels.get(kind)===c;
  channels.set(kind,c);
  let stream=null;
  try{
    c.context=new AudioContext({sampleRate:48000,latencyHint:"interactive"});
    const ctx=c.context;
    const ok=ctx.resume();
    if(kind==="mic"){
      stream=await navigator.mediaDevices.getUserMedia({video:false,audio:{echoCancellation:true,noiseSuppression:true,channelCount:1,sampleRate:48000}});
    }else if(kind==="return"){
      stream=await navigator.mediaDevices.getDisplayMedia({video:true,audio:true,selfBrowserSurface:"exclude",systemAudio:"include"});
      stream.getVideoTracks().forEach(t=>t.stop());
      if(stream.getAudioTracks().length===0)throw new Error("no audio");
    }
    if(!current()){stream?.getTracks().forEach(t=>t.stop());return;}
    c.stream=stream;
    if(stream)for(const track of stream.getAudioTracks())track.onended=()=>{if(current())stopStream(kind);};
    await ok;
    await ctx.audioWorklet.addModule("/pcm.js");
    if(!current())return;
    c.ws=new WebSocket(wsurl(kind));
    c.ws.binaryType="arraybuffer";
    c.ws.onclose=()=>{if(current())stopStream(kind,true);};
    c.ws.onerror=c.ws.onclose;
    if(kind==="sound"){
      c.node=new AudioWorkletNode(ctx,"tropo-receive",{numberOfInputs:0,numberOfOutputs:1,outputChannelCount:[2]});
      c.node.connect(ctx.destination);
      c.ws.onmessage=e=>{
        if(e.data instanceof ArrayBuffer&&current()){
          c.node.port.postMessage(e.data,[e.data]);
          if(!c.on){c.on=true;indicators();}
        }
      };
    }else{
      c.ws.onmessage=e=>{
        if(e.data!=="ready"||!current())return;
        c.source=ctx.createMediaStreamSource(stream);
        c.node=new AudioWorkletNode(ctx,"tropo-send",{numberOfInputs:1,numberOfOutputs:0,processorOptions:{channels:kind==="mic"?1:2}});
        c.node.port.onmessage=e=>{
          if(c.ws.readyState===1&&c.ws.bufferedAmount<48000)c.ws.send(e.data);
        };
        c.source.connect(c.node);
        c.on=true;indicators();
      };
    }
  } catch(e) {
    if(current()){
      stopStream(kind);
      notify(kind==="mic"?"Проверьте разрешение на использование микрофона.":kind==="return"?"Выберите вкладку с включённым звуком.":"Звук недоступен в этом браузере.");
    }
  } finally {rfb?.focus();}
}
function releaseHeld(){
  for(const [code,id] of held){rfb?.sendKey(id,code,false);}
  held.clear();
  document.querySelectorAll("#pads .on").forEach(e=>e.classList.remove("on"));
}
function tap(code,id){
  rfb?.sendKey(id,code,true);
  rfb?.sendKey(id,code,false);
}
function chord(keys){
  for(const [id,code] of keys)rfb?.sendKey(id,code,true);
  for(const [id,code] of keys.slice().reverse())rfb?.sendKey(id,code,false);
  rfb?.focus();
}
const keys=[
  ["Win","MetaLeft",0xffeb,true],["Ctrl","ControlLeft",0xffe3,true],["Alt","AltLeft",0xffe9,true],["Shift","ShiftLeft",0xffe1,true],
  ["Esc","Escape",0xff1b],["Tab","Tab",0xff09],["Enter","Enter",0xff0d],["⌫","Backspace",0xff08],["Del","Delete",0xffff],
  ["←","ArrowLeft",0xff51],["↑","ArrowUp",0xff52],["↓","ArrowDown",0xff54],["→","ArrowRight",0xff53],
  ["Home","Home",0xff50],["End","End",0xff57],["PgUp","PageUp",0xff55],["PgDn","PageDown",0xff56],["Пробел","Space",32],
  ...Array.from({length:12},(_,i)=>["F"+(i+1),"F"+(i+1),0xffbe+i])
];
for(const [text,code,id,modifier] of keys){
  const b=document.createElement("button");
  b.textContent=text;
  b.onclick=()=>{
    if(modifier){
      rfb?.sendKey(id,code,!held.has(code));
      if(held.has(code))held.delete(code);else held.set(code,id);
      b.classList.toggle("on",held.has(code));
    }else{tap(code,id);releaseHeld();}
  };
  $("pads").append(b);
}
function release(){
  navigator.keyboard?.unlock?.();
  bridge?.capture?.(false);
  lock=false;
  releaseHeld();
  indicators();
}
async function leaveFull(){
  release();
  if(document.fullscreenElement)await document.exitFullscreen().catch(()=>{});
  full=false;
  $("full").textContent="Во весь экран";
  if(connected)toolbar(true);
}
async function toggleFull(){
  if(full||document.fullscreenElement){await leaveFull();return;}
  try{
    await document.documentElement.requestFullscreen({navigationUI:"hide"});
    full=true;
    $("full").textContent="Свернуть";
    toolbar(false);
    if(document.hasFocus()){
      try{
        if(!navigator.keyboard?.lock)throw new Error("keyboard api");
        await navigator.keyboard.lock();
        if(!document.hasFocus()||!document.fullscreenElement){release();return;}
        lock=true;
      }catch{notify("Часть системных клавиш остаётся на клиенте. Используйте панель «Клавиши».");}
      if(bridge?.capture)lock=Boolean(await bridge.capture(true))||lock;
      indicators();
    }
    if(lock)notify("Ctrl + Alt + Shift + Q освобождает клавиши.");
  }catch{notify("Браузер ограничил полноэкранный режим.");}
}
document.addEventListener("fullscreenchange",()=>{if(!document.fullscreenElement)leaveFull();});
window.addEventListener("keydown",event=>{
  if(event.ctrlKey&&event.altKey&&event.shiftKey&&event.code==="KeyQ"&&connected){
    event.preventDefault();event.stopImmediatePropagation();leaveFull();
  }
},true);
window.addEventListener("blur",()=>{release();if(full)leaveFull();});
document.addEventListener("visibilitychange",()=>{
  if(document.hidden){release();stopStream("mic");stopStream("return");}
});
window.addEventListener("pagehide",disconnect);
window.addEventListener("tropo-pause",()=>{release();stopStream("mic");stopStream("return");});
bridge?.onRelease?.(()=>leaveFull());
function disconnect(){
  release();
  connected=false;
  seq++;
  for(const id of [...channels.keys()])stopStream(id);
  if(rfb){
    const old=rfb;
    rfb=null;old.disconnect();
  }
  hidePanels();show("bar",false);show("reveal",false);show("tags",false);
  $("clip").value=$("typed").value=lastClip="";
  if(full||document.fullscreenElement)leaveFull();
}
async function api(path,body){
  const response=await fetch("/api/"+path,body?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}:{cache:"no-store"});
  if(response.status===401&&path!=="login")return null;
  return response.json();
}
function signIn(){
  disconnect();
  show("session",false);
  show("account");
  show("change",false);
  $("new").required=$("again").required=false;
  $("pass").value=$("new").value=$("again").value="";
  $("heading").textContent="Вход в систему";
  $("submit").disabled=false;
  $("notice").textContent="";
  $("pass").focus();
}
async function logout(){
  disconnect();
  try{await api("logout",{});}catch{}
  if(mobile){location.href="/done";return;}
  if(bridge?.leave){bridge.leave();return;}
  signIn();
}
function waiting(msg,retry=false){
  show("shade");
  $("event").textContent=msg;show("retry",retry);
}
async function connect(){
  disconnect();
  const attempt=seq;
  show("account",false);show("session");
  waiting("Проверяем состояние рабочего стола…");
  try{
    let status;
    for(let i=0;i<30;i++){
      status=await api("status");
      if(seq!==attempt)return;
      if(!status){signIn();return;}
      if(status.ready)break;
      waiting("Сервер на связи. Запускаем рабочий стол…");
      await new Promise(resolve=>setTimeout(resolve,1500));
    }
    if(attempt!==seq)return;
    if(!status.ready){waiting("Рабочий стол пока не готов. Проверьте запуск сеанса.",true);return;}
    $("host").textContent=status.host;
    $("stat").textContent=status.edition+" • TLS • PCM 48 кГц";
    $("screen").replaceChildren();
    const client=new RFB($("screen"),wsurl("desktop"),{wsProtocols:["binary"],shared:true});
    rfb=client;
    client.scaleViewport=!$("natural").checked;
    client.resizeSession=false;
    client.clipViewport=true;
    client.showDotCursor=true;
    client.qualityLevel=Number($("quality").value);
    client.compressionLevel=2;
    client.addEventListener("connect",()=>{
      if(rfb!==client)return;
      connected=true;
      show("shade",false);toolbar(true);delayedHide();
    });
    client.addEventListener("clipboard",e=>{
      if(client===rfb)lastClip=e.detail.text;
    });
    client.addEventListener("disconnect",()=>{
      if(rfb!==client)return;
      disconnect();waiting("Связь с рабочим столом прервалась.",true);
    });
    setTimeout(()=>{if(client===rfb&&!connected){disconnect();waiting("Экран не отвечает.",true);}},17000);
  }catch(e){if(attempt===seq)waiting("Не удалось подключиться. Проверьте сеть.",true);}
}
$("login").onsubmit=async e=>{
  e.preventDefault();
  const data={user:$("user").value,password:$("pass").value};
  if(!$("change").hidden){
    if($("new").value!==$("again").value){$("notice").textContent="Новые пароли не совпадают.";return;}
    data.new=$("new").value;
  }
  $("submit").disabled=true;
  try{
    const reply=await api("login",data);
    if(reply.status==="ok"){
      $("pass").value=$("new").value=$("again").value="";
      await connect();
    }else{
      if(reply.status==="expired"||reply.status==="weak"){
        show("change");
        $("heading").textContent="Первый вход";
        $("new").required=$("again").required=true;
        $("new").focus();
      }
      $("notice").textContent=errorText[reply.status]||errorText.denied;
    }
  }catch{$("notice").textContent="Не удаётся связаться с сервером.";}
  finally{$("submit").disabled=false;}
};
$("hide").onclick=()=>toolbar(false);
$("reveal").onclick=()=>{toolbar(true);delayedHide();};
$("bar").onpointerenter=()=>clearTimeout(hideTimer);
$("screen").addEventListener("pointerdown",()=>{hidePanels();toolbar(false);});
$("exit").onclick=$("leave").onclick=logout;
$("retry").onclick=connect;
$("full").onclick=toggleFull;
$("mic").onclick=()=>toggleStream("mic");
$("sound").onclick=()=>toggleStream("sound");
$("share").onclick=()=>toggleStream("return");
if(mobile||!navigator.mediaDevices?.getDisplayMedia){show("share",false);$("share").nextElementSibling.hidden=true;}
if(bridge&&navigator.mediaDevices?.getDisplayMedia){
  $("share").textContent="Передать системный звук";
  $("share").nextElementSibling.textContent="Выберите источник звука на этом ПК. Для предотвращения эха используйте наушники.";
}
for(const [id,panel] of [["more","tools"],["keys","keyboard"]]){
  $(id).onclick=()=>{const shouldShow=$(panel).hidden;hidePanels();show(panel,shouldShow);if(!shouldShow)rfb?.focus();};
}
document.querySelectorAll("[data-close]").forEach(b=>b.onclick=()=>{hidePanels();rfb?.focus();});
$("cad").onclick=()=>{rfb?.sendCtrlAltDel();rfb?.focus();};
$("atab").onclick=()=>chord([[0xffe9,"AltLeft"],[0xff09,"Tab"]]);
$("launcher").onclick=()=>{chord([[0xffeb,"MetaLeft"],[32,"Space"]]);toolbar(false);};
$("osk").onclick=()=>{show("textform");$("typed").focus();};
$("textform").onsubmit=e=>{
  e.preventDefault();
  for(const letter of $("typed").value.slice(0,2000)){
    tap("Unidentified",keysyms.lookup(letter.codePointAt(0)));
  }
  $("typed").value="";releaseHeld();
};
$("quality").onchange=()=>{if(rfb)rfb.qualityLevel=Number($("quality").value);};
$("natural").onchange=()=>{if(rfb)rfb.scaleViewport=!$("natural").checked;};
$("send").onclick=()=>{rfb?.clipboardPasteFrom($("clip").value.slice(0,100000));notify("Текст передан в буфер сервера.");};
$("receive").onclick=async()=>{
  $("clip").value=lastClip;
  if(!lastClip){notify("Сначала скопируйте текст на сервере.");return;}
  try{await navigator.clipboard.writeText(lastClip);notify("Текст скопирован.");}
  catch{$("clip").select();notify("Скопируйте выделенный текст.");}
};
$("server").textContent=location.host;
api("status").then(s=>s?connect():signIn()).catch(()=>signIn());

