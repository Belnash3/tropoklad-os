#!/usr/bin/python3 -I
"""Tropo Link. One LAN-only HTTPS endpoint, no public RFB or PulseAudio listeners."""
import asyncio,collections,contextlib,dataclasses,ipaddress,json,os,re,secrets,socket,ssl,time
from pathlib import Path
from aiohttp import web,WSMsgType
WWW=Path("/usr/share/tropoklad/web")
RUN=Path(os.environ["XDG_RUNTIME_DIR"])
FLAGS=Path("/run/tropo-link")
RFB=RUN/"tropo-vnc.sock"
NETWORKS=tuple(ipaddress.ip_network(x) for x in ("127.0.0.0/8","10.0.0.0/8","172.16.0.0/12","192.168.0.0/16","169.254.0.0/16","::1/128","fc00::/7","fe80::/10"))
COOKIE="__Host-tropoklad"
LIFETIME=8*3600
def local(peer):
    try:
        addr=ipaddress.ip_address(peer.split("%")[0])
        if getattr(addr,"ipv4_mapped",None):addr=addr.ipv4_mapped
        return any(addr in net for net in NETWORKS)
    except (ValueError,AttributeError):return False
def allowed_origin(req):
    origin=req.headers.get("Origin","")
    return origin=="https://"+req.host and req.headers.get("Sec-Fetch-Site","same-origin") in ("same-origin","none")
@web.middleware
async def gate(req,handler):
    if not req.secure or not local(req.remote):raise web.HTTPForbidden()
    if not re.fullmatch(r"[a-zA-Z0-9.\-:\[\]]{1,160}",req.host):raise web.HTTPBadRequest()
    if req.path.startswith(("/api/","/stream/")) and (req.method!="GET" or req.path.startswith("/stream/")) and not allowed_origin(req):
        raise web.HTTPForbidden()
    return await handler(req)
async def headers(req,res):
    res.headers["X-Content-Type-Options"]="nosniff"
    res.headers["X-Frame-Options"]="DENY"
    res.headers["Referrer-Policy"]="no-referrer"
    res.headers["Permissions-Policy"]="microphone=(self), camera=(), geolocation=(), display-capture=(self), fullscreen=(self), clipboard-write=(self), clipboard-read=(self)"
    res.headers["Cache-Control"]="no-store"
    res.headers["Content-Security-Policy"]=("default-src 'self'; base-uri 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob:; worker-src 'self' blob:; media-src 'self' blob:; connect-src 'self' wss:; "
        "object-src 'none'; frame-src 'none'; frame-ancestors 'none'; form-action 'self'")
async def page(req):
    return web.FileResponse(WWW/"index.html")
@dataclasses.dataclass
class Session:
    ip:str
    expires:float
    streams:dict=dataclasses.field(default_factory=dict)
    async def close(self):
        for ws in list(self.streams.values()):await ws.close(code=1000,message=b"session ended")
class Store:
    def __init__(self):
        self.by_id={}
        self.attempts=collections.defaultdict(collections.deque)
        self.total=collections.deque()
        self.mic=None
        self.lock=asyncio.Lock()
        self.audio_lock=asyncio.Lock()
        self.viewers=0
        self.output=None
    def limit(self,ip):
        now=time.monotonic()
        q=self.attempts[ip]
        for line in (q,self.total):
            while line and line[0]<now-60:line.popleft()
        if len(q)>=6 or len(self.total)>=30:return False
        q.append(now);self.total.append(now)
        return True
    async def expire(self):
        while True:
            await asyncio.sleep(10)
            now=time.monotonic()
            for key,session in list(self.by_id.items()):
                if session.expires<now:
                    self.by_id.pop(key,None)
                    await session.close()
            for ip,q in list(self.attempts.items()):
                if not q or q[-1]<now-65:self.attempts.pop(ip,None)
    def get(self,req):
        session=self.by_id.get(req.cookies.get(COOKIE,""))
        if not session or session.ip!=req.remote or session.expires<time.monotonic():raise web.HTTPUnauthorized()
        return session
    def flag(self,name,on):
        try:
            path=FLAGS/name
            if on:path.touch()
            else:path.unlink(missing_ok=True)
        except OSError:pass
clients=Store()
async def authenticate(data):
    reader,writer=await asyncio.open_unix_connection("/run/tropo-auth.sock")
    try:
        writer.write(json.dumps(data,ensure_ascii=False).encode()+b"\n")
        await writer.drain()
        return (await reader.readline()).decode().strip()
    finally:
        writer.close()
        with contextlib.suppress(OSError):await writer.wait_closed()
async def login(req):
    if req.content_type!="application/json":raise web.HTTPUnsupportedMediaType()
    if not clients.limit(req.remote):return web.json_response({"status":"limited"},status=429)
    try:
        data=await req.json()
        if type(data)!=dict or set(data)-{"user","password","new"} or not all(isinstance(s,str) for s in data.values()):
            raise web.HTTPBadRequest()
        async with asyncio.timeout(20):
            reply=await authenticate(data)
    except (ValueError,OSError,TimeoutError):return web.json_response({"status":"unavailable"},status=503)
    if reply!="ok":return web.json_response({"status":reply if reply in ("weak","expired") else "denied"},status=401)
    clients.attempts.pop(req.remote,None)
    old=clients.by_id.pop(req.cookies.get(COOKIE,""),None)
    if old:await old.close()
    if len(clients.by_id)>=16:
        oldest=min(clients.by_id,key=lambda k:clients.by_id[k].expires)
        await clients.by_id.pop(oldest).close()
    key=secrets.token_urlsafe(36)
    clients.by_id[key]=Session(req.remote,time.monotonic()+LIFETIME)
    resp=web.json_response({"status":"ok"})
    resp.set_cookie(COOKIE,key,secure=True,httponly=True,samesite="Strict",path="/")
    return resp
async def logout(req):
    session=clients.get(req)
    clients.by_id.pop(req.cookies[COOKIE],None)
    await session.close()
    resp=web.json_response({"status":"bye"})
    resp.set_cookie(COOKIE,"",max_age=0,secure=True,httponly=True,samesite="Strict",path="/")
    return resp
async def status(req):
    clients.get(req)
    return web.json_response({"ready":RFB.is_socket(),"audio":(RUN/"pulse/native").is_socket(),
        "edition":Path("/etc/tropoklad/edition").read_text().strip(),"host":socket.gethostname()})
async def twins(*workers):
    tasks=[asyncio.create_task(w) for w in workers]
    try:
        done,_=await asyncio.wait(tasks,return_when=asyncio.FIRST_COMPLETED)
        for t in done:
            if not t.cancelled():t.result()
    finally:
        for t in tasks:t.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
async def desktop(ws):
    reader,writer=await asyncio.open_unix_connection(RFB)
    clients.viewers+=1
    clients.flag("viewing",True)
    async def remote():
        while data:=await reader.read(131072):
            await ws.send_bytes(data)
    async def user():
        async for message in ws:
            if message.type!=WSMsgType.BINARY:break
            writer.write(message.data)
            await writer.drain()
    try:await twins(remote(),user())
    finally:
        clients.viewers-=1
        clients.flag("viewing",clients.viewers>0)
        writer.close()
        with contextlib.suppress(OSError):await writer.wait_closed()
async def pactl(*cmd,optional=False):
    p=await asyncio.create_subprocess_exec("pactl",*cmd,stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE)
    try:
        out,err=await asyncio.wait_for(p.communicate(),5)
    finally:
        if p.returncode is None:p.kill();await p.wait()
    if p.returncode and not optional:raise RuntimeError("pactl "+cmd[0]+": "+err.decode(errors="replace")[:200])
    return out.decode().strip()
async def ensure_output():
    async with clients.audio_lock:
        default=await pactl("get-default-sink",optional=True)
        if not default or default in ("auto_null","tropo_micbus"):
            current=await pactl("list","short","sinks")
            if "\ttropo_output\t" not in current:
                clients.output=await pactl("load-module","module-null-sink","sink_name=tropo_output",
                    "rate=48000","channels=2","sink_properties=device.description=Tropo-Link")
            default="tropo_output"
            await pactl("set-default-sink",default)
        return default
@contextlib.asynccontextmanager
async def virtual_mic():
    # One isolated virtual input. A remote voice is never monitored by the desktop playback stream.
    modules=[]
    source=await pactl("get-default-source",optional=True)
    sink=await ensure_output()
    try:
        modules.append(await pactl("load-module","module-null-sink","sink_name=tropo_micbus","channels=1","rate=48000",
            "channel_map=mono","sink_properties=device.description=Tropo-Mic-Bus"))
        modules.append(await pactl("load-module","module-remap-source","master=tropo_micbus.monitor",
            "source_name=tropo_mic","source_properties=device.description=Tropo-Link-Microphone"))
        await pactl("set-default-sink",sink)
        await pactl("set-default-source","tropo_mic")
        clients.flag("speaking",True)
        yield "tropo_micbus"
    finally:
        clients.flag("speaking",False)
        if source and await pactl("get-default-source",optional=True)=="tropo_mic":
            await pactl("set-default-source",source,optional=True)
        for module in reversed(modules):
            if module.isdigit():await pactl("unload-module",module,optional=True)
async def audio(ws,kind):
    download=kind=="sound"
    channels=1 if kind=="mic" else 2
    block=960*channels*2
    if kind=="mic":cm=virtual_mic()
    else:cm=contextlib.nullcontext(await ensure_output())
    async with cm as device:
        proc=await asyncio.create_subprocess_exec("parec" if download else "pacat","--raw","--format=s16le","--rate=48000",
            f"--channels={channels}","--latency-msec=36","--client-name=Tropo-Link",
            "--device="+device+(".monitor" if download else ""),stdin=asyncio.subprocess.DEVNULL if download else asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE if download else asyncio.subprocess.DEVNULL)
        async def receive():
            start=time.monotonic()
            size=0
            async for message in ws:
                if message.type!=WSMsgType.BINARY or download:break
                data=message.data
                if not data or len(data)>block*5 or len(data)%(2*channels):break
                size+=len(data)
                if size>(time.monotonic()-start+1.5)*channels*96000*1.03:break
                proc.stdin.write(data)
                await asyncio.wait_for(proc.stdin.drain(),2)
        async def send():
            while True:
                data=await proc.stdout.readexactly(block)
                await asyncio.wait_for(ws.send_bytes(data),2)
        try:
            if not download:await ws.send_str("ready")
            await twins(receive(),send() if download else proc.wait())
        finally:
            if proc.returncode is None:
                with contextlib.suppress(ProcessLookupError):proc.terminate()
                try:await asyncio.wait_for(proc.wait(),1)
                except TimeoutError:
                    with contextlib.suppress(ProcessLookupError):proc.kill()
                    await proc.wait()
async def stream(req):
    session=clients.get(req)
    which=req.match_info["which"]
    if which not in ("desktop","sound","mic","return"):raise web.HTTPNotFound()
    if which=="desktop" and not RFB.is_socket():raise web.HTTPServiceUnavailable()
    if which!="desktop" and "desktop" not in session.streams:raise web.HTTPConflict()
    if which in session.streams or (which=="mic" and clients.mic is not None):raise web.HTTPConflict()
    ws=web.WebSocketResponse(protocols=("binary",) if which=="desktop" else (),heartbeat=10,compress=False,
                             max_msg_size=1024*1024 if which=="desktop" else 19200)
    session.streams[which]=ws
    if which=="mic":clients.mic=ws
    try:
        await ws.prepare(req)
        if which=="desktop":await desktop(ws)
        else:await audio(ws,which)
    except (OSError,asyncio.IncompleteReadError,TimeoutError):pass
    except RuntimeError as err:print("Stream:",which,str(err)[:220],flush=True)
    finally:
        session.streams.pop(which,None)
        if clients.mic is ws:clients.mic=None
        if which=="desktop":await session.close()
        if ws.prepared:await ws.close()
    return ws
async def startup(app):
    timer=asyncio.create_task(clients.expire())
    yield
    timer.cancel()
    await asyncio.gather(timer,return_exceptions=True)
    for s in list(clients.by_id.values()):await s.close()
    if clients.output and clients.output.isdigit():
        await pactl("unload-module",clients.output,optional=True)
def create():
    app=web.Application(middlewares=[gate],client_max_size=2048)
    app.on_response_prepare.append(headers)
    app.cleanup_ctx.append(startup)
    app.router.add_get("/",page)
    app.router.add_post("/api/login",login)
    app.router.add_post("/api/logout",logout)
    app.router.add_get("/api/status",status)
    app.router.add_get("/stream/{which}",stream)
    app.router.add_static("/",WWW,show_index=False,follow_symlinks=False)
    return app
if __name__=="__main__":
    ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version=ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain("/var/lib/tropo-link/cert.pem",Path(os.environ["CREDENTIALS_DIRECTORY"])/"key.pem")
    web.run_app(create(),host="0.0.0.0",port=8443,ssl_context=ctx,access_log=None,shutdown_timeout=3)

