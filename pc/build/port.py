"""Apply the x86-64 port to a pristine, staged Tropoklad package. Run in the disposable root only."""
from pathlib import Path
import re
root=Path("/usr/lib/tropo")
app=root/"app/tropo"
def section(s,a,b,new):
    start=s.index(a)
    return s[:start]+new+s[s.index(b,start+len(a)):]
p=app/"malysh/desk.py"
s=p.read_text()
s=section(s,"KWIN = ", "# ---------- напоминания",'''def desktop(to: str = "", **_) -> Result:
    def current():
        try:
            return next((w["num"] for w in json.loads(sh("swaymsg","-r","-t","get_workspaces")[1]) if w["focused"]),None)
        except (ValueError,TypeError,KeyError):
            return None
    at=current()
    if not at:
        return Result("Не вижу рабочих столов.",False)
    to=str(to).casefold().strip()
    if to in ("next","previous"):
        target=(at-1+(1 if to=="next" else -1))%10+1
    elif re.fullmatch(r"[0-9]{1,2}",to) and 1<=int(to)<=10:
        target=int(to)
    else:
        return Result("Здесь десять столов. Укажите номер от 1 до 10.",False)
    if at!=target:
        sh("swaymsg","-q","workspace","--no-auto-back-and-forth","number",str(target))
    return Result(f"Стол {target}.") if current()==target else Result("Стол не переключился.",False)


'''.replace('"workspace","--no-auto-back-and-forth","number",str(target)','f"workspace --no-auto-back-and-forth number {target}"'))
for old,new in {"org.kde.kcalc":"galculator","org.kde.konsole":"foot","org.kde.dolphin":"thunar","systemsettings":"tropoklad-settings","org.kde.kwrite":"org.xfce.mousepad","org.kde.plasma-systemmonitor":"btop"}.items():
    s=s.replace('"'+old+'"','"'+new+'"')
s=s.replace('sh("kstart", "--application", app.id, timeout=15)',
            'sh("systemd-run", "--user", "--collect", "--quiet", "--property=ExitType=cgroup", "--unit=app-" + app.id + "-tropo-" + str(time.monotonic_ns()), "gtk-launch", app.id, timeout=15)')
s=section(s,'    program = "kcmshell6"', '    note = " Менять здесь', """    command = {
        "kcm_pulseaudio": ("pavucontrol",),
        "kcm_networkmanagement": ("nm-connection-editor",),
        "kcm_bluetooth": ("blueman-manager",),
    }.get(module, ("tropo-desk", "settings"))
    if sh("systemd-run", "--user", "--collect", "--property=Type=exec", "--", *command)[0]:
        return Result(f"Не удалось запустить «{title}».", False)
    if command[0] == "tropo-desk":
        return Result("Открыл общие настройки Тропоклада. Отдельной страницы для этого модуля KDE здесь нет.")
""")
p.write_text(s)
p=app/"malysh/talk.py"
s=p.read_text().replace("Arch Linux, KDE Plasma","Arch Linux, Тропоклад с Sway")
s=section(s,'    try:\n        key = KEY.read_text()', '    try:\n        with urllib.request.build_opener', '''    provider=Path.home()/".config/tropoklad/provider"
    mode=provider.read_text().strip() if provider.is_file() else "external"
    if mode=="local":
        from ..model import name
        url,model,key="http://127.0.0.1:11434/v1",name(),"ollama"
    elif mode=="external":
        try:
            key=KEY.read_text().strip()
        except OSError:
            raise Trouble(_asleep(CLOSED)) from None
        url,model=GATE,"tropo"
    else:
        raise Trouble("Работают команды без сети. Свободный диалог включается в настройках.")
    body={"model":model,"max_tokens":ANSWER,"temperature":0.6,"messages":messages,**more}
    request=urllib.request.Request(f"{url}/chat/completions",json.dumps(body).encode(),
                                   {"Authorization":f"Bearer {key}","Content-Type":"application/json"})
''')
p.write_text(s)
p=app/"voice.py"
s=p.read_text().replace('/usr/share/tropo-voice/model.bin','/usr/share/tropoklad/asr/en-ru-uk.tzf')
s=section(s,'        threads = str(','            stdin=subprocess.PIPE','''        self._mind = subprocess.Popen(
            ["/usr/bin/tropo-asr", "ru"],
''')
s=s[:s.index("def state()")]+'''def state() -> str:
    if not MODEL.exists():
        return "Не установлен пакет Telegram TinyASR."
    if (Path.home()/".config/tropoklad/voice.disabled").exists():
        return "Голос выключен. Для включения наберите tropo voice on"
    return "TinyASR включён. Зажмите Win+H, говорите и отпустите. Перед вставкой проверьте текст."

def switch(on: bool) -> str:
    if os.getuid()==0:
        raise TropoError("Меняйте диктовку от своего имени, без sudo.")
    path=Path.home()/".config/tropoklad/voice.disabled"
    path.parent.mkdir(parents=True,exist_ok=True)
    if on:
        path.unlink(missing_ok=True)
    else:
        path.touch()
        sh("tropo-desk", "cancel")
    return state()
'''
p.write_text(s)
p=root/"window"
s=section(p.read_text(),"    local pid id kwin=","\n}\ncase ",'''    local pid
    pid=$(cat "$dir/$1.pid" 2>/dev/null)
    [[ $pid =~ ^[0-9]+$ ]] && grep -qz 'tropo/window' "/proc/$pid/cmdline" 2>/dev/null || return 1
    swaymsg -q "[pid=$pid] focus" 2>/dev/null''')
p.write_text(s)
# System upgrades stay on the Arch track. A stock KDE package would overwrite this port.
p=app/"selfupdate.py"
s=section(p.read_text(),"def source() -> str:", "def keyfile(", '''def source() -> str:
    return ""


''')
p.write_text(s)
p=app/"cli.py"
s=p.read_text().replace("Обновить Arch, а затем Тропо, если есть новая версия?", "Обновить пакеты Arch?")
p.write_text(s)
p=app/"hands.py"
s=section(p.read_text(),"class Mouse:", "def _runtime(", '''from .scene import scene, windows, Pointer as Mouse


''')
s=section(s,"def _eye(", "class Desk:", "")
s=section(s,'        _runtime("tropo-desk/eye")', '        except OSError as e:', '''        if not sh("systemctl", "--user", "restart", SCREEN + ".service", timeout=20).ok:
            raise Skip("Свой экран не открылся.")
        try:
            end = time.monotonic() + 15
            while True:
                try:
                    self.env = scene()
                    break
                except TropoError:
                    if time.monotonic() > end:
                        raise Skip("Свой экран не ответил.")
                    time.sleep(0.1)
            self.mouse = Mouse(self.env, self.tell)
''')
s=s.replace('_eye("WINDOWS ") or []','windows(self.env)')
p.write_text(s)
p=app/"malysh/work.py"
s=p.read_text().replace('str(run / "tropo-screen")','_hands().scene()["WAYLAND_DISPLAY"]')
s=section(s,'    def _signs(', '    def do(', '''    def key(self, name: str) -> None:
        self.desk.mouse.key(name)

''')
s=section(s,'    def type(self, text: str)', '    def picture(', '''    def type(self, text: str) -> None:
        self.desk.mouse.type(text)

    def scroll(self, down: bool) -> None:
        self.desk.mouse.scroll(down)

''')
s=s.replace('["spectacle", "-b", "-n", "-f", "-o", str(file)]','["/usr/bin/grim", str(file)]')
p.write_text(s)
p=root/"window"
p.write_text(p.read_text().replace("konsole --hide-menubar -e","foot -e").replace("konsole --hold -e","foot -H -e"))
p=Path("/usr/share/tropo/window/main.qml")
p.write_text(section(p.read_text(),"    Loader {\n        id: voice", "    Timer {", ""))

