// GPL-3.0-or-later. Offline, s16le / mono / 16 kHz. No temporary recordings.
use std::{io::{self, Read}, env, path::Path};
use tinyasr::{Models, Transcription};
fn run() -> Result<(), String> {
    let a: Vec<_> = env::args().skip(1).collect();
    let lang=a.first().map_or("ru",String::as_str);
    if !matches!(lang,"ru"|"uk"|"en") {return Err("Use ru, uk or en".into())}
    let path=Path::new("/usr/share/tropoklad/asr");
    let mut m=Models::load_file(path.join("en-ru-uk.tzf"),path.join("silero_vad.onnx"))?;
    m.set_threads(std::thread::available_parallelism().map_or(1,|v| v.get().min(4)));
    let mut buf=Vec::new();
    io::stdin().lock().take(32000*125+1).read_to_end(&mut buf).map_err(|e|e.to_string())?;
    if buf.len()>32000*125 || buf.len()%2!=0{return Err("Invalid or oversized recording".into())}
    let raw=if buf.starts_with(b"RIFF") && buf.get(8..12)==Some(b"WAVE") {
        if buf.len()<44 || buf.get(36..40)!=Some(b"data") || buf[20..28]!=[1,0,1,0,128,62,0,0] || buf[34]!=16 {
            return Err("Expected PCM WAV 16k mono 16-bit".into())
        }
        &buf[44..]
    } else {&buf[..]};
    let mut transcript = Transcription::new(&m,lang,4)?;
    let mut result=String::new();
    for block in raw.chunks(32000) {
        let v:Vec<_>=block.chunks_exact(2).map(|p|i16::from_le_bytes([p[0],p[1]]) as f32/32768.0).collect();
        transcript.push(&v);
        for words in transcript.by_ref() { append(&mut result,words); }
    }
    transcript.finish();
    for words in transcript { append(&mut result,words); }
    println!("{}", result.trim()); Ok(())
}
fn append(out:&mut String,words:Vec<tinyasr::Word>){
    for w in words{if !w.join && !out.is_empty(){out.push(' ')} out.push_str(&w.text);}
}
fn main(){ if let Err(e)=run(){eprintln!("{e}"); std::process::exit(1)} }

