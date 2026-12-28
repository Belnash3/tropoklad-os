package os.tropoklad.link;

import java.io.*;
import java.net.*;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.security.cert.*;
import java.util.*;
import java.util.concurrent.*;
import javax.net.ssl.*;

/**
 * A private, ephemeral localhost origin for the packaged web client. Only the authenticated
 * endpoints listed below leave the phone, over TLS with an explicitly verified leaf certificate.
 * The private session cookie is kept in memory, never passed to JS or stored in Android WebView.
 */
public final class Relay implements Closeable {
    public interface Bundled { InputStream open(String path) throws IOException; }
    public static final class Peer {
        final InetAddress ip;
        final int port;
        public final String name;
        public final String fingerprint;
        Peer(InetAddress host, int port, String name, String cert) {
            this.ip=host; this.port=port;this.name=name;this.fingerprint=cert;
        }
        String authority(){ return ip.getHostAddress()+":"+port; }
    }
    private static String hex(byte[] data){
        StringBuilder text=new StringBuilder();
        for(byte b:data){
            if(text.length()>0)text.append(':');
            text.append(String.format(Locale.ROOT,"%02X",b&0xff));
        }
        return text.toString();
    }
    private static final class Pin implements X509TrustManager {
        final String expected;
        String observed;
        Pin(String wanted){expected=wanted;}
        @Override public X509Certificate[] getAcceptedIssuers(){return new X509Certificate[0];}
        @Override public void checkClientTrusted(X509Certificate[] chain,String type) throws CertificateException{
            throw new CertificateException("Client authentication unavailable");
        }
        @Override public void checkServerTrusted(X509Certificate[] chain,String type) throws CertificateException{
            if(chain==null||chain.length==0)throw new CertificateException("Empty chain");
            chain[0].checkValidity();
            try{observed=hex(MessageDigest.getInstance("SHA-256").digest(chain[0].getEncoded()));}
            catch(GeneralSecurityException ex){throw new CertificateException(ex);}
            if(expected==null||!observed.equals(expected))throw new CertificateException("Check fingerprint");
        }
    }
    private static SSLSocket dial(InetAddress ip,int port,Pin pin) throws GeneralSecurityException,IOException{
        SSLContext ssl=SSLContext.getInstance("TLS");
        ssl.init(null,new TrustManager[]{pin},new SecureRandom());
        SSLSocket s=(SSLSocket)ssl.getSocketFactory().createSocket();
        try{
            List<String> protocols=new ArrayList<>(Arrays.asList(s.getSupportedProtocols()));
            protocols.retainAll(Arrays.asList("TLSv1.2","TLSv1.3"));
            s.setEnabledProtocols(protocols.toArray(new String[0]));
            s.setTcpNoDelay(true);s.setSoTimeout(8000);
            s.connect(new InetSocketAddress(ip,port),6000);
            s.startHandshake();
            if(pin.expected==null||!pin.expected.equals(pin.observed))throw new SSLHandshakeException("Unverified");
            return s;
        }catch(IOException|RuntimeException e){closeQuiet(s);throw e;}
    }
    public static Peer inspect(String address) throws Exception{
        String raw=address.trim().replaceFirst("(?i)^https://","").replaceFirst("/$","").toLowerCase(Locale.ROOT);
        if(raw.length()>150||!raw.matches("[a-z0-9.-]+(:[0-9]{1,5})?"))throw new IOException("Address");
        String[] parts=raw.split(":");
        int port=parts.length==2?Integer.parseInt(parts[1]):8443;
        if(port<1||port>65535)throw new IOException("Port");
        String host=parts[0];
        if(!(host.matches("[0-9.]+")||host.matches("[a-z0-9-]+")||host.endsWith(".local")))throw new IOException("LAN only");
        InetAddress local=null;
        for(InetAddress ip:InetAddress.getAllByName(host)){
            if(ip instanceof Inet4Address && (ip.isSiteLocalAddress()||ip.isLinkLocalAddress()||ip.isLoopbackAddress())){
                local=ip;break;
            }
        }
        if(local==null)throw new IOException("Private network required");
        Pin pin=new Pin(null);
        try{dial(local,port,pin).close();}catch(IOException handshake){if(pin.observed==null)throw handshake;}
        if(pin.observed==null)throw new IOException("No certificate");
        return new Peer(local,port,host+":"+port,pin.observed);
    }
    private final ServerSocket listener;
    private final ExecutorService pool=new ThreadPoolExecutor(0,22,10L,TimeUnit.SECONDS,new SynchronousQueue<Runnable>());
    private final Set<Socket> open=Collections.newSetFromMap(new ConcurrentHashMap<Socket,Boolean>());
    private final Peer dest;
    private final String gate;
    private final Bundled files;
    private volatile String session="";
    private volatile boolean closed=false;
    public Relay(Peer peer,Bundled files) throws IOException{
        this.dest=peer;this.files=files;
        listener=new ServerSocket(0,12,InetAddress.getByName("127.0.0.1"));
        byte[] nonce=new byte[32];new SecureRandom().nextBytes(nonce);
        gate="tl"+listener.getLocalPort()+"="+hex(nonce).replace(":","");
        pool.execute(this::accept);
    }
    private String authority(){return "127.0.0.1:"+listener.getLocalPort();}
    public String origin(){return "http://"+authority();}
    public String gateCookie(){return gate+"; Path=/; HttpOnly; SameSite=Strict";}
    private void accept(){
        while(!closed){
            try{
                Socket s=listener.accept();
                s.setSoTimeout(7000);
                s.setTcpNoDelay(true);
                open.add(s);
                try{pool.execute(()->{
                    try{serve(s);}catch(Exception ignored){}finally{open.remove(s);closeQuiet(s);}
                });}catch(RejectedExecutionException full){open.remove(s);closeQuiet(s);}
            }catch(IOException e){if(closed)return;}
        }
    }
    private static void closeQuiet(Closeable c){try{c.close();}catch(IOException ignored){}}
    private static void write(OutputStream out,String message) throws IOException{
        out.write(message.getBytes(StandardCharsets.US_ASCII));
        out.flush();
    }
    private static String line(InputStream in) throws IOException{
        ByteArrayOutputStream data=new ByteArrayOutputStream();
        while(data.size()<=8192){
            int b=in.read();
            if(b<0)throw new EOFException();
            if(b=='\n')return data.toString("US-ASCII");
            if(b=='\r')continue;
            if((b<32&&b!='\t')||b>126)throw new IOException("Non-ASCII header");
            data.write(b);
        }
        throw new IOException("Header too long");
    }
    private static Map<String,String> headers(InputStream in) throws IOException{
        Map<String,String> fields=new HashMap<>();
        for(int i=0;i<64;i++){
            String row=line(in);if(row.isEmpty())return fields;
            int k=row.indexOf(':');
            if(k<1)throw new IOException("Bad header");
            String key=row.substring(0,k).toLowerCase(Locale.ROOT);
            if(!key.matches("[a-z0-9-]+"))throw new IOException("Bad header");
            if(fields.containsKey(key)&&(key.equals("host")||key.equals("cookie")||key.equals("content-length")))throw new IOException("Duplicate header");
            fields.put(key,row.substring(k+1).trim());
        }
        throw new IOException("Too many headers");
    }
    private static void pump(InputStream in,OutputStream out) throws IOException{
        byte[] buffer=new byte[32768];
        for(int len;(len=in.read(buffer))!=-1;){out.write(buffer,0,len);out.flush();}
    }
    private static boolean cookie(String header,String required){
        if(header==null)return false;
        for(String s:header.split(";"))if(s.trim().equals(required))return true;
        return false;
    }
    private void serve(Socket client) throws Exception{
        BufferedInputStream in=new BufferedInputStream(client.getInputStream(),16384);
        OutputStream out=client.getOutputStream();
        String[] start=line(in).split(" ");
        Map<String,String> h=headers(in);
        if(start.length!=3||!authority().equals(h.get("host"))||!cookie(h.get("cookie"),gate)){
            write(out,"HTTP/1.1 403 Forbidden\r\nConnection: close\r\nContent-Length: 0\r\n\r\n");return;
        }
        String method=start[0],path=start[1];
        boolean get=method.equals("GET");
        if(get&&path.equals("/done")){
            write(out,"HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\nConnection: close\r\nCache-Control: no-store\r\n\r\n<!doctype html><meta charset=utf-8><title>Tropo Link</title>Tropo Link &middot; &#1042;&#1099;&#1093;&#1086;&#1076;");
            return;
        }
        boolean ws=path.matches("/stream/(desktop|sound|mic)");
        boolean api=path.matches("/api/(login|logout|status)");
        if(!ws&&!api){
            if(!get)return;
            String file=path.equals("/")?"index.html":path.substring(1);
            if(!file.matches("(index\\.html|link\\.css|mark\\.svg|link\\.js|pcm\\.js|(?:core|vendor)/[a-zA-Z0-9_./-]+\\.js)")||file.contains("..")){
                write(out,"HTTP/1.1 404 Not Found\r\nConnection: close\r\nContent-Length: 0\r\n\r\n");return;
            }
            String mime=file.endsWith(".js")?"text/javascript":file.endsWith(".css")?"text/css":file.endsWith(".svg")?"image/svg+xml":"text/html";
            String policy="default-src 'self'; connect-src 'self' ws://"+authority()+"; style-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; frame-ancestors 'none'; object-src 'none'; base-uri 'none'";
            try(InputStream asset=files.open(file)){
                write(out,"HTTP/1.1 200 OK\r\nContent-Type: "+mime+"; charset=utf-8\r\nContent-Security-Policy: "+policy+
                          "\r\nX-Content-Type-Options: nosniff\r\nCache-Control: no-store\r\nConnection: close\r\n\r\n");
                pump(asset,out);
            }
            return;
        }
        if(ws||!get){
            if(!origin().equals(h.get("origin")))return;
        }
        if(ws&&!get || (api&& !method.equals(path.endsWith("status")?"GET":"POST")))return;
        if(h.containsKey("transfer-encoding"))return;
        int length=Integer.parseInt(h.getOrDefault("content-length","0"));
        if(length<0||length>2048||(get&&length>0))return;
        String wsKey=h.get("sec-websocket-key");
        if(ws&&(wsKey==null||!wsKey.matches("[A-Za-z0-9+/]{22}==")||!"websocket".equalsIgnoreCase(h.get("upgrade"))))return;
        SSLSocket remote=dial(dest.ip,dest.port,new Pin(dest.fingerprint));
        open.add(remote);
        try{
            if(closed)return;
            remote.setSoTimeout(24000);
            OutputStream up=remote.getOutputStream();
            BufferedInputStream down=new BufferedInputStream(remote.getInputStream(),16384);
            String current=session;
            String head=method+" "+path+" HTTP/1.1\r\nHost: "+dest.authority()+"\r\nOrigin: https://"+dest.authority()+"\r\n"+
                (current.isEmpty()?"":"Cookie: "+current+"\r\n");
            if(ws){
                head+="Connection: Upgrade\r\nUpgrade: websocket\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: "+wsKey+"\r\n";
                if("binary".equals(h.get("sec-websocket-protocol")))head+="Sec-WebSocket-Protocol: binary\r\n";
            }else{
                head+="Connection: close\r\n";
                if(!get)head+="Content-Type: application/json\r\nContent-Length: "+length+"\r\n";
            }
            write(up,head+"\r\n");
            if(length>0){
                byte[] body=new byte[length];
                new DataInputStream(in).readFully(body);
                up.write(body);up.flush();Arrays.fill(body,(byte)0);
            }
            String status=line(down);
            if(!status.startsWith("HTTP/1."))return;
            Map<String,String> reply=headers(down);
            if(ws){
                if(!status.contains(" 101 "))return;
                String accept=reply.get("sec-websocket-accept");
                if(accept==null||!accept.matches("[a-zA-Z0-9+/=]{28}"))return;
                write(out,"HTTP/1.1 101 Switching Protocols\r\nConnection: Upgrade\r\nUpgrade: websocket\r\nSec-WebSocket-Accept: "+accept+"\r\n"+
                    ("binary".equals(reply.get("sec-websocket-protocol"))?"Sec-WebSocket-Protocol: binary\r\n":"")+"\r\n");
                remote.setSoTimeout(38000);client.setSoTimeout(38000);
                pool.execute(()->{
                    try{pump(in,up);}catch(IOException ignored){}finally{closeQuiet(remote);}
                });
                pump(down,out);
            }else{
                if(path.equals("/api/login")&&status.contains(" 200 ")){
                    String value=reply.getOrDefault("set-cookie","").split(";",2)[0];
                    if(!value.matches("__Host-tropoklad=[0-9A-Za-z_-]{30,100}"))throw new IOException("Session");
                    session=value;
                }
                if(path.equals("/api/logout"))session="";
                int bytes=Integer.parseInt(reply.getOrDefault("content-length","0"));
                if(bytes<0||bytes>8192)return;
                byte[] body=new byte[bytes];new DataInputStream(down).readFully(body);
                write(out,status+"\r\nContent-Type: application/json\r\nCache-Control: no-store\r\nContent-Length: "+bytes+"\r\nConnection: close\r\n\r\n");
                out.write(body);out.flush();
            }
        }finally{open.remove(remote);closeQuiet(remote);}
    }
    @Override public void close(){
        closed=true;session="";
        closeQuiet(listener);
        for(Socket s:open)closeQuiet(s);
        pool.shutdownNow();
    }
}

