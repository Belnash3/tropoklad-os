// 48 kHz PCM. Bound accumulated delay after a slow frame or backgrounding.
class Receiver extends AudioWorkletProcessor {
  constructor() {
    super();
    this.l=new Float32Array(12000);
    this.r=new Float32Array(12000);
    this.read=0; this.write=0; this.playing=false;
    this.port.onmessage=e=>{
      const v=new Int16Array(e.data);
      for(let i=0;i<v.length;i+=2){
        const p=this.write++ % this.l.length;
        this.l[p]=v[i]/32768;
        this.r[p]=v[i+1]/32768;
      }
      if(this.write-this.read>7680)this.read=this.write-2880;
      if(this.write-this.read>=1920)this.playing=true;
    };
  }
  process(_,outputs){
    const out=outputs[0];
    for(let i=0;i<out[0].length;i++){
      if(this.read===this.write)this.playing=false;
      if(!this.playing)break;
      const p=this.read++ % this.l.length;
      out[0][i]=this.l[p];out[1][i]=this.r[p];
    }
    return true;
  }
}
class Sender extends AudioWorkletProcessor {
  constructor(options){
    super();
    this.n=options.processorOptions.channels;
    this.pcm=new Int16Array(960*this.n);
    this.at=0;
  }
  process(inputs){
    const input=inputs[0];
    if(!input.length)return true;
    for(let i=0;i<input[0].length;i++){
      for(let k=0;k<this.n;k++){
        const s=(input[k]||input[0])[i];
        this.pcm[this.at++]=Math.max(-32768, Math.min(32767, Math.round(32767*s)));
      }
      if(this.at===this.pcm.length){
        this.port.postMessage(this.pcm.buffer,[this.pcm.buffer]);
        this.pcm=new Int16Array(960*this.n);this.at=0;
      }
    }
    return true;
  }
}
registerProcessor("tropo-receive",Receiver);
registerProcessor("tropo-send",Sender);

