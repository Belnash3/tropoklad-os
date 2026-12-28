const form=document.querySelector("form");
const address=document.querySelector("#address");
const notice=document.querySelector("#notice");
const button=document.querySelector("#submit");
window.linkLauncher.last().then(value=>{if(value)address.value=value;});
window.linkLauncher.notice(value=>{notice.textContent=value;button.disabled=false;});
form.onsubmit=async e=>{
  e.preventDefault();
  button.disabled=true;notice.textContent="Проверяем сертификат сервера…";
  try{
    const reply=await window.linkLauncher.connect(address.value);
    notice.textContent=reply||"";
  }catch{notice.textContent="Подключение прервано.";}
  button.disabled=false;
};
address.select();
