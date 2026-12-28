"""Backend used by tropo.hands for its own Wayland display only."""
import json
import os
from pathlib import Path
import re
import subprocess as sp
import time
from .base import TropoError

def scene():
    runtime=Path("/run/user")/str(os.getuid())/"tropo-desk"
    try:
        if runtime.is_symlink() or runtime.stat().st_uid!=os.getuid() or runtime.stat().st_mode & 0o077:
            raise ValueError
        bus,display,ipc=(runtime/"session").read_text().splitlines()
        display=runtime/display
        ipc=Path(ipc)
        for path,pattern in ((display,r"wayland-\d+"),(ipc,r"sway-ipc\.\d+\.\d+\.sock")):
            if (not re.fullmatch(pattern,path.name) or path.parent!=runtime or path.is_symlink()
                    or not path.is_socket() or path.stat().st_uid!=os.getuid()):
                raise ValueError
        if not bus.startswith("unix:"):
            raise ValueError
        return {"DBUS_SESSION_BUS_ADDRESS":bus,"WAYLAND_DISPLAY":str(display),"DISPLAY":"",
                "SWAYSOCK":str(ipc),"I3SOCK":str(ipc),"QT_QPA_PLATFORM":"wayland","GDK_BACKEND":"wayland",
                "QT_LINUX_ACCESSIBILITY_ALWAYS_ON":"1","QT_NO_XDG_DESKTOP_PORTAL":"1"}
    except (OSError,ValueError) as err:
        raise TropoError("Свой экран ещё не запущен.") from err

def run(env,cmd,*args,data=None):
    if env!=scene():
        raise TropoError("Сеанс проверки уже закончился.")
    clean={"PATH":"/usr/bin","XDG_RUNTIME_DIR":str(Path(env["SWAYSOCK"]).parent),"LANG":"C.UTF-8",**env}
    try:
        return sp.run(["/usr/bin/"+cmd,*args],input=data,stdout=sp.PIPE,stderr=sp.PIPE,check=True,
                      env=clean,timeout=8).stdout
    except (OSError,sp.SubprocessError) as err:
        raise TropoError("Не вижу свой экран.") from err

def windows(env):
    tree=json.loads(run(env,"swaymsg","-s",env["SWAYSOCK"],"-r","-t","get_tree"))
    def collect(node):
        if node["type"] in ("con","floating_con") and node.get("pid") and node.get("visible",True):
            yield {"box":[node["rect"][k] for k in ("x","y","width","height")],
                   "name":node.get("name") or "","pid":node["pid"]}
        for child in node.get("nodes",[])+node.get("floating_nodes",[]):
            yield from collect(child)
    return list(collect(tree))

class Pointer:
    def __init__(self,env,tell):
        self.env,self.tell=env,tell

    def _seat(self,action):
        run(self.env,"swaymsg","-s",self.env["SWAYSOCK"],"-q","seat seat0 cursor "+action)

    def move(self,x,y):
        x,y=max(0,min(1023,int(x))),max(0,min(639,int(y)))
        self.tell("Move","(ddi)",(x,y,120))
        self._seat(f"set {x} {y}")

    def _press(self,button):
        self._seat("press "+button)
        try:
            time.sleep(0.06)
        finally:
            self._seat("release "+button)

    def click(self,spot,around):
        from .hands import permit
        permit(spot,around)
        self.move(*spot.middle)
        self.tell("Click",None,None)
        self._press("button1")

    def write(self,spot,around,text):
        from .hands import permit
        permit(spot,around,text)
        self.click(spot,around)
        self.type(text)

    def type(self,text):
        run(self.env,"wtype","-s","100","-","-s","90",data=text.encode())

    def key(self,name):
        key={"enter":"Return","esc":"Escape","tab":"Tab","backspace":"BackSpace","space":"space",
             "up":"Up","down":"Down","left":"Left","right":"Right","pageup":"Prior",
             "pagedown":"Next","home":"Home","end":"End"}[name]
        run(self.env,"wtype","-s","100","-k",key,"-s","90")

    def scroll(self,down):
        for _ in range(5):
            self._press("button5" if down else "button4")

