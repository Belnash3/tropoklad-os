const net=require("node:net");
const tls=require("node:tls");
const dns=require("node:dns").promises;
function lan(ip){
  if(net.isIP(ip)!==4)return false;
  const [a,b]=ip.split(".").map(Number);
  return a===10||a===127||(a===172&&b>=16&&b<=31)||(a===192&&b===168)||(a===169&&b===254);
}
async function address(input){
  if(typeof input!=="string"||input.length>160)throw Error("Проверьте адрес.");
  const match=input.trim().match(/^(?:https:\/\/)?([a-zA-Z0-9.-]+)(?::([0-9]{1,5}))?\/?$/i);
  if(!match)throw Error("Введите локальное имя или IPv4-адрес с портом.");
  const host=match[1].toLowerCase(),port=Number(match[2]||8443);
  if(!port||port>65535)throw Error("Неверный номер порта.");
  if(!net.isIP(host)&&!/^([a-z0-9][a-z0-9-]*\.)*local$/.test(host)&&!/^[a-z0-9-]+$/.test(host))
    throw Error("Допустимы только устройства локальной сети.");
  const ip=net.isIP(host)===4?host:(await dns.lookup(host,{family:4})).address;
  if(!lan(ip))throw Error("Разрешены только локальные адреса.");
  return {ip,port,name:host+":"+port,origin:"https://"+ip+":"+port};
}
function preview({ip,port}){
  // Read only the leaf certificate. No application data is exchanged on this probe.
  return new Promise((resolve,reject)=>{
    const s=tls.connect({host:ip,port,minVersion:"TLSv1.2",rejectUnauthorized:false});
    s.setTimeout(5200,()=>s.destroy(Error("Сервер не отвечает.")));
    s.once("error",reject);
    s.once("secureConnect",()=>{
      const cert=s.getPeerCertificate();
      s.destroy();
      if(!cert.fingerprint256||Date.parse(cert.valid_to)<Date.now()||Date.parse(cert.valid_from)>Date.now())
        return reject(Error("Проверьте срок действия сертификата и системное время."));
      resolve(cert.fingerprint256);
    });
  });
}
module.exports={lan,address,preview};
