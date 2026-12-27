"""Руки малыша на рабочем столе.

Простое делаем сразу: программа, сайт, папка, громкость, музыка, таймер, стол. Установку, удаление и перезапуск службы сначала
спрашиваем, а выполняет их движок Тропо: со снимком, проверкой и отменой. Других рук нет: ни консоли, ни файлов человека.

Слова «сделал» говорит этот код, и только когда проверил. Нейросеть получает короткое «готово» или «не вышло»: ни имён файлов,
ни журналов, ни названий служб к ней не уходит.
"""
import configparser
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from . import STRANGER, memory, owner

ME = "/usr/lib/tropo/malysh"
HAND = "/usr/lib/tropo/hand"
DOOR = "org.tropoklad.hand"                    # действие polkit: что за ним, написано в root.py
UNIT = "tropo-napomni-"                        # по этому имени виджет узнаёт, что пора показать напоминание
PATIENCE = 300                                 # столько секунд ждём «Да»
LONGEST = 366 * 86400


@dataclass
class Result:
    say: str                                   # человеку
    ok: bool = True
    ask: bool = False                          # ждём «Да» или «Нет»
    keep: str = ""                             # что оставить в памяти вместо say, если в say есть лишнее для нейросети
    calls: list = field(default_factory=list)


def sh(*command: str, timeout: float = 10, stdin: str | None = None) -> tuple[int, str]:
    try:
        p = subprocess.run(command, capture_output=True, text=True, timeout=timeout, input=stdin, check=False)
        return p.returncode, p.stdout.strip()
    except subprocess.TimeoutExpired:
        return 124, ""
    except (OSError, subprocess.SubprocessError):
        return 127, ""


def _tropo():
    from .. import actions, programs  # движок грузится заметно дольше самого ответа: берём, только когда нужен
    return actions, programs


def _load(name: str, default):
    try:
        data = json.loads((memory.home() / name).read_text())
        return data if isinstance(data, type(default)) else default
    except (OSError, ValueError):
        return default


def _store(name: str, data) -> None:
    memory.home().mkdir(mode=0o700, parents=True, exist_ok=True)
    new = memory.home() / f"{name}.new"
    with open(new, "w", opener=lambda p, f: os.open(p, f, 0o600)) as stream:
        json.dump(data, stream, ensure_ascii=False)
    new.replace(memory.home() / name)


# ---------- программы, сайты, папки

# Как называют по-русски то, чьё имя в меню другое. Первое найденное и открываем.
KNOWN = {
    "калькулятор": ("org.kde.kcalc",), "терминал": ("org.kde.konsole",), "консоль": ("org.kde.konsole",),
    "файлы": ("org.kde.dolphin",), "проводник": ("org.kde.dolphin",), "настройки": ("systemsettings",),
    "параметры": ("systemsettings",), "параметры системы": ("systemsettings",), "настройки системы": ("systemsettings",),
    "блокнот": ("org.kde.kwrite", "org.kde.kate"), "монитор": ("org.kde.plasma-systemmonitor",),
    "диспетчер задач": ("org.kde.plasma-systemmonitor",), "системный монитор": ("org.kde.plasma-systemmonitor",),
    "телеграм": ("org.telegram.desktop",), "телеграмм": ("org.telegram.desktop",), "телегу": ("org.telegram.desktop",),
    "хром": ("google-chrome", "chromium"), "фаерфокс": ("firefox",), "файрфокс": ("firefox",), "дискорд": ("discord",),
    "стим": ("steam",), "обс": ("com.obsproject.Studio",), "спотифай": ("spotify-launcher", "spotify"),
    "код": ("code", "code-oss"), "вс код": ("code", "code-oss"), "vscode": ("code", "code-oss"),
}


@dataclass
class App:
    id: str
    name: str
    words: str                                 # всё, по чему его ищут
    names: set[str]
    kinds: set[str] = field(default_factory=set)      # Categories из ярлыка


def apps() -> dict[str, App]:
    found = {}
    roots = [os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local/share"),
             *(os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")]
    for root in dict.fromkeys(roots):
        folder = Path(root) / "applications"
        for path in sorted(folder.glob("**/*.desktop")) if folder.is_dir() else ():
            name = str(path.relative_to(folder)).removesuffix(".desktop").replace("/", "-")
            if name in found:
                continue
            parser = configparser.ConfigParser(interpolation=None, strict=False, delimiters=("=",), comment_prefixes=("#",))
            parser.optionxform = str
            try:
                parser.read_string(path.read_text(errors="replace"))
                row = parser["Desktop Entry"]
            except (OSError, configparser.Error, KeyError):
                continue
            if (row.get("Type") != "Application"
                or "true" in (row.get("NoDisplay", ""), row.get("Hidden", ""))
                or not row.get("Exec")):
                found[name] = None             # человек или система спрятали его: нижний слой не показываем
                continue
            titles = [row.get(k, "") for k in ("Name[ru]", "Name", "GenericName[ru]", "GenericName")]
            names = {_plain(t) for t in titles if t} | {_plain(name), _plain(name.rpartition(".")[2])}
            words = " ".join([*names, _plain(row.get("Keywords[ru]", "") + " " + row.get("Keywords", ""))])
            found[name] = App(name, titles[0] or titles[1] or name, words, names,
                              set(row.get("Categories", "").split(";")) - {""})
    return {k: v for k, v in found.items() if v}


def _plain(text: str) -> str:
    return " ".join(re.findall(r"[\w+.-]+", text.casefold().replace("ё", "е")))


def find_app(wish: str) -> list[App]:
    """Одна: точно она. Несколько: выбирает человек."""
    want, rows = re.sub(r"^(?:программу|программа|приложение) ", "", _plain(wish)), apps()
    if not want:
        return []
    if want in ("браузер", "интернет", "веб-браузер"):
        chosen = sh("xdg-settings", "get", "default-web-browser")[1].removesuffix(".desktop")
        if chosen in rows:
            return [rows[chosen]]
    for name in KNOWN.get(want, ()):
        if name in rows:
            return [rows[name]]
    levels = (lambda a: want in a.names,
              lambda a: any(n.startswith(want) for n in a.names),
              lambda a: all(re.search(rf"(?<!\w){re.escape(w[:max(4, len(w) - 2)])}", a.words) for w in want.split()))
    for fits in levels:
        if hits := [a for a in rows.values() if fits(a)]:
            return sorted(hits, key=lambda a: (len(a.name), a.name))
    return []


def _units(name: str) -> dict[str, str]:
    """Службы сеанса, в которых живёт эта программа: имя и состояние."""
    rows = {}
    for line in sh("systemctl", "--user", "list-units", "--all", "--plain", "--no-legend", "app-*", "dbus-*")[1].splitlines():
        unit, _, state, *_ = line.split(None, 4)
        if name in unit.replace("\\x2d", "-"):
            rows[unit] = state
    return rows


def open_app(name: str = "", **_) -> Result:
    found = find_app(str(name))
    if not found:
        return Result(f"Программы «{str(name)[:40]}» у тебя не нашёл. "
                      + (f"Могу поискать, где взять: скажи «поставь {str(name)[:40]}»." if mine() else STRANGER), False)
    if len(found) > 1:
        return Result("Подходит несколько: " + ", ".join(a.name for a in found[:4]) + ". Какую открыть?", False)
    app = found[0]
    before = _units(app.id)
    code, _ = sh("kstart", "--application", app.id, timeout=15)
    if code:
        return Result(f"{app.name} не запускается.", False)
    for _ in range(20):
        time.sleep(0.2)
        now = _units(app.id)
        fresh = {u: s for u, s in now.items() if u not in before}
        if "failed" in fresh.values():
            return Result(f"{app.name} запустил, а она сразу упала.", False)
        if fresh:
            time.sleep(0.5)
            if "failed" in _units(app.id).values():
                return Result(f"{app.name} запустил, а она сразу упала.", False)
            return Result(f"Открыл: {app.name}.")
    if before:
        return Result(f"{app.name} уже была открыта, позвал её вперёд.")
    return Result(f"Попросил {app.name} открыться, но пока её не вижу.", False)


def try_app(name: str = "", **_) -> Result:
    """Собственные руки Тропо: программа открывается на его экране, человек смотрит в монитор."""
    found = find_app(str(name))
    if len(found) != 1:
        return Result("Подходит несколько: " + ", ".join(a.name for a in found[:4]) + ". Какую проверить?" if found
                      else f"Программы «{str(name)[:40]}» у тебя не нашёл.", False)
    code, out = sh("tropo", "try", found[0].id, timeout=120)
    if code == 0:
        return Result(f"Проверил на своём экране: {found[0].name} запускается. Нужна тебе, скажи «открой {found[0].name}».")
    return Result(out.splitlines()[-1] if code == 3 and out else f"{found[0].name} на моём экране не открылась.", False)


def use_app(name: str = "", task: str = "", **_) -> Result:
    from . import work  # тяжёлое берём, только когда оно нужно
    return work.use_app(name, task)


HOST = re.compile(r"(?:[a-z0-9а-я](?:[a-z0-9а-я-]{0,61}[a-z0-9а-я])?\.)+[a-zа-я][a-z0-9а-я-]{1,30}")


def open_site(url: str = "", said: str = "", **_) -> Result:
    url = str(url).strip()
    if "://" not in url:
        url = "https://" + url
    try:
        parts = urlsplit(url)
        host, _ = (parts.hostname or ""), parts.port
    except ValueError:
        return Result("Не понял адрес сайта.", False)
    # Домашние адреса открываем, только если их назвал сам человек.
    known = (HOST.fullmatch(host) and not host.endswith((".local", ".lan", ".internal"))) or (host and host in said)
    if (parts.scheme not in ("http", "https") or not known or parts.username or len(url) > 300 or not url.isprintable()
            or re.search(r"\s", url) or memory.hide(url) != url):
        return Result("Такой адрес открывать не стану, проверь его.", False)
    if sh("xdg-open", url, timeout=20)[0]:
        return Result(f"Браузер не открыл {host}.", False)
    return Result(f"Открыл {host}.")


def open_pantry(**_) -> Result:
    if sh("/usr/lib/tropo/window", "open", timeout=15)[0]:
        return Result("Окно «Тропо» не открылось. Набери в терминале: tropo keys add", False)
    return Result("Открыл. Нажми «Настроить», там «Добавить ключ». Где взять пробный: значок «НейроКаталог» на столе.")


FOLDERS = {"downloads": ("DOWNLOAD", "Загрузки"), "documents": ("DOCUMENTS", "Документы"),
           "pictures": ("PICTURES", "Изображения"),
           "music": ("MUSIC", "Музыка"), "videos": ("VIDEOS", "Видео"), "desktop": ("DESKTOP", "Рабочий стол"),
           "home": ("", "Домашняя папка"), "trash": ("", "Корзина")}
# Как эти папки называют люди. Слово целиком: «видеоредактор» и «фотошоп» это программы.
_FOLDER = {"downloads": r"загруз(?:ки|ок|ками)|скачанн\w+", "documents": r"документ(?:ы|ов|ами)",
           "pictures": r"изображени(?:я|й|ями)|картин(?:ки|ок|ками)|фото(?:графи(?:и|й|ями))?|фот(?:ки|ок|ками)",
           "music": r"музык(?:а|у|и|ой)", "videos": r"видео(?:запис\w+|ролик\w*|файл\w*)?",
           "desktop": r"рабоч(?:ий стол|его стола)", "trash": r"корзин(?:а|у|ы|ой)", "home": r"домашн(?:яя|юю|ей)|домой|файлы"}


def _folder(words: str) -> str:
    """«Домашнюю папку», «папку с моими фотками», «мои документы»: какая это папка. Не узнал: пустая строка."""
    name = " ".join(re.sub(r"\b(?:папк[ауеи]|мо[июяеё]|моими|моих|свои|с|со)\b", " ", words).split())
    return next((folder for folder, names in _FOLDER.items() if re.fullmatch(names, name)), "")


def open_folder(name: str = "", **_) -> Result:
    if name not in FOLDERS:
        return Result("Открываю только обычные папки: загрузки, документы, картинки, музыку, видео, корзину и домашнюю.", False)
    kind, title = FOLDERS[name]
    place = "trash:/" if name == "trash" else str(Path.home()) if name == "home" else sh("xdg-user-dir", kind)[1]
    if name != "trash" and not Path(place).is_dir():
        return Result(f"Папки «{title}» у тебя нет.", False)
    return (Result(f"Открыл: {title}.") if not sh("xdg-open", place, timeout=20)[0]
            else Result(f"Не вышло открыть: {title}.", False))


# ---------- звук и музыка

SINK = "@DEFAULT_AUDIO_SINK@"


def _volume() -> tuple[int, bool] | None:
    found = re.match(r"Volume: ([\d.]+)( \[MUTED\])?", sh("wpctl", "get-volume", SINK)[1])
    return (round(float(found[1]) * 100), bool(found[2])) if found else None


def volume(to: int | None = None, by: int | None = None, mute: bool | None = None, **_) -> Result:
    now = _volume()
    if not now:
        return Result("Не вижу, куда играет звук.", False)
    if to is None and by is not None:
        to = now[0] + int(by)
    if to is not None:
        to = min(100, max(0, int(to)))
        sh("wpctl", "set-volume", SINK, f"{to}%")
        mute = False if mute is None and to else mute
    if mute is not None:
        sh("wpctl", "set-mute", SINK, "1" if mute else "0")
    now = _volume()
    if not now or (to is not None and abs(now[0] - to) > 1) or (mute is not None and now[1] != mute):
        return Result("Звук не послушался.", False)
    return Result("Звук выключил." if now[1] else f"Громкость {now[0]}%.")


PLAYER = "org.mpris.MediaPlayer2"


def _mpris(name: str, prop: str) -> str:
    code, out = sh("busctl", "--user", "--json=short", "get-property", name, "/org/mpris/MediaPlayer2", f"{PLAYER}.Player", prop)
    return out if not code else ""


def player(do: str = "", **_) -> Result:
    if do not in ("play", "pause", "next", "previous"):
        return Result("С музыкой умею: пауза, дальше, следующий и предыдущий трек.", False)
    names = [line.split()[0]
             for line in sh("busctl", "--user", "--no-legend", "--no-pager", "list")[1].splitlines()
             if line.startswith(PLAYER)]
    states = {n: _mpris(n, "PlaybackStatus") for n in names}
    playing = [n for n, s in states.items() if "Playing" in s]
    if not names or (do == "pause" and not playing):
        return Result("Сейчас ничего не играет.", False)
    if do == "play" and playing:
        return Result("Уже играет.")
    name = (playing or [n for n, s in states.items() if "Paused" in s] or names)[0]
    track = _mpris(name, "Metadata")
    if sh("busctl", "--user", "call", name, "/org/mpris/MediaPlayer2", f"{PLAYER}.Player", do.capitalize())[0]:
        return Result("Плеер не послушался.", False)
    for _ in range(10):
        time.sleep(0.2)
        state = _mpris(name, "PlaybackStatus")
        if (do == "pause" and "Playing" not in state) or (do == "play" and "Playing" in state) or (
                do in ("next", "previous") and _mpris(name, "Metadata") != track):
            return Result({"pause": "Пауза.", "play": "Играет.",
                           "next": "Включил следующий.", "previous": "Вернул предыдущий."}[do])
    return Result("Плеер промолчал, похоже, ничего не поменялось.", False)


# ---------- рабочие столы

KWIN = ("org.kde.KWin", "/VirtualDesktopManager", "org.kde.KWin.VirtualDesktopManager")


def desktop(to: str = "", **_) -> Result:
    def read(what):
        try:
            return json.loads(sh("busctl", "--user", "--json=short", "get-property", *KWIN, what)[1])["data"]
        except (ValueError, KeyError):
            return None
    rows, current = read("desktops"), read("current")
    if not rows or not current:
        return Result("Не вижу рабочих столов.", False)
    ids, to = [r[1] for r in rows], str(to).casefold().strip()
    at = ids.index(current)
    if to in ("next", "previous"):
        index = (at + (1 if to == "next" else -1)) % len(ids)
    elif re.fullmatch(r"\d{1,2}", to):
        index = int(to) - 1
    else:
        index = next((i for i, r in enumerate(rows) if to and to in r[2].casefold()), -1)
    if not 0 <= index < len(ids):
        return Result(f"Такого стола нет, всего их {len(ids)}.", False)
    sh("busctl", "--user", "set-property", *KWIN, "current", "s", ids[index])
    return Result(f"Стол {index + 1}.") if read("current") == ids[index] else Result("Стол не переключился.", False)


# ---------- напоминания: лежат в файле, будит systemd, показывает виджет

def _span(seconds: float) -> str:
    seconds = round(seconds)
    if seconds < 60:
        return f"{seconds} с"
    minutes = round(seconds / 60)
    days, hours, minutes = minutes // 1440, minutes // 60 % 24, minutes % 60
    return " ".join(f"{n} {w}" for n, w in ((days, "дн."), (hours, "ч"), (minutes, "мин")) if n)


def _arm(row: dict) -> bool:
    return not sh("systemd-run", "--user", "--collect", "--quiet",
                  f"--unit={UNIT}{row['id']}", f"--on-calendar=@{int(row['at'])}",
                  "--timer-property=AccuracySec=1s", ME, "--fire", row["id"])[0]


def remind(text: str = "", seconds: int | None = None, at: str = "", **_) -> Result:
    now = time.time()
    try:
        when = now + int(seconds) if seconds else datetime.strptime(str(at).replace("T", " ")[:16], "%Y-%m-%d %H:%M").timestamp()
    except ValueError:
        return Result("Не понял, когда напомнить. Скажи, например: через 20 минут.", False)
    if not now + 1 < when < now + LONGEST:
        return Result("Это время уже прошло." if when <= now + 1 else "Так далеко не загадываю, до года.", False)
    text = " ".join(str(text).split())[:200] or "Время вышло"
    rows = _load("reminders.json", [])
    if len(rows) >= 30:
        return Result("У меня уже тридцать напоминаний, больше не удержу. Скажи «отмени напоминания».", False)
    row = {"id": secrets.token_hex(4), "at": when, "text": memory.hide(text)}
    _store("reminders.json", [*rows, row])
    if not _arm(row):
        _store("reminders.json", rows)
        return Result("Будильник не завёлся.", False)
    clock = datetime.fromtimestamp(when)
    today = clock.date() - datetime.now().date()
    day = "" if not today.days else "завтра " if today == timedelta(days=1) else f"{clock:%d.%m} "
    return Result(f"Напомню через {_span(when - now)}" + (f", {day}в {clock:%H:%M}" if when - now >= 3600 else "") + f": {text}.")


def reminders(do: str = "list", **_) -> Result:
    rows = sorted(_load("reminders.json", []), key=lambda r: r["at"])
    if not rows:
        return Result("Напоминаний нет.")
    if do == "cancel":
        for row in rows:
            sh("systemctl", "--user", "stop", f"{UNIT}{row['id']}.timer")
        _store("reminders.json", [])
        return Result(f"Снял напоминания: {len(rows)}.")
    lines = [f"• через {_span(max(1, r['at'] - time.time()))}: {r['text']}" for r in rows]
    return Result("\n".join(lines), keep="Показал напоминания.")


def news() -> str:
    """Что пора показать. Заодно заводим то, что потерялось вместе с перезагрузкой."""
    now, rows = time.time(), _load("reminders.json", [])
    due = [r for r in rows if r["at"] <= now + 1]
    if due:
        _store("reminders.json", [r for r in rows if r not in due])
    timers = (sh("systemctl", "--user", "list-units", "--all", "--plain", "--no-legend", f"{UNIT}*.timer")[1]
              if len(rows) > len(due) else "")
    for row in rows:
        if row not in due and row["id"] not in timers:
            _arm(row)
    return "\n".join(r["text"] + (f" (было {_span(now - r['at'])} назад)" if now - r["at"] > 120 else "") for r in due)


def fire(number: str) -> None:
    """Зовёт systemd в срок. Показывает виджет, а если его нет на столе, обычное уведомление."""
    for sound in ("ocean/stereo/alarm-clock-elapsed.oga", "freedesktop/stereo/alarm-clock-elapsed.oga"):
        if (path := Path("/usr/share/sounds") / sound).exists():
            sh("pw-play", "--volume=0.5", str(path), timeout=8)
            break
    time.sleep(4)
    rows = _load("reminders.json", [])
    if mine := [r for r in rows if r["id"] == number]:
        _store("reminders.json", [r for r in rows if r["id"] != number])
        sh("notify-send", "-a", "Тропо", "-i", "tropo", "Напоминание", mine[0]["text"])


# ---------- система: смотреть можно, менять только после «Да»

def services(**_) -> Result:
    names = []
    for scope in ((), ("--user",)):
        out = sh("systemctl", *scope, "--failed", "--plain", "--no-legend")[1]
        names += [line.split()[0] for line in out.splitlines() if line.strip()]
    if not names:
        return Result("Все службы живы.")
    return Result("Упали: " + ", ".join(n.removesuffix(".service") for n in names[:8]) + ".",
                  keep=f"Показал упавшие службы, их {len(names)}.")


def mine() -> bool:
    return owner(os.getuid())


def _question(text: str, action: str, args: dict, said: str) -> Result:
    if sh("pkcheck", "--action-id", DOOR, "--process", str(os.getpid()))[0] not in (0, 2):    # 2: пустят, но спросят пароль
        return Result("Отсюда мне это не разрешено. Открой окно «Тропо» и попроси там, оно спросит пароль.", False)
    _store("pending.json", {"action": action, "args": args, "said": said, "until": time.time() + PATIENCE})
    return Result(text, ask=True)


def pending() -> dict:
    row = _load("pending.json", {})
    return row if row.get("until", 0) > time.time() else {}


def drop() -> None:
    (memory.home() / "pending.json").unlink(missing_ok=True)


def _exact(name: str, hits: list) -> list:
    """Точно она. «Калькуляторов» в хранилище три, поэтому сначала тот, что родной для этого стола."""
    for known in KNOWN.get(_plain(name), ()):
        if own := [h for h in hits if h.package == known.rpartition(".")[2]]:
            return own
    return [h for h in hits if h.rank == 0]


def install(name: str = "", **_) -> Result:
    actions, programs = _tropo()
    name = str(name).strip()[:60]
    if re.fullmatch(r"(?:стим|steam)", name, re.I):
        return Result("Steam ставится вместе с обновлением всей системы. Попроси об этом в окне «Тропо».", False)
    hits = programs.search(name)
    if hits is None:
        return Result("Список программ сейчас не читается.", False)
    exact = _exact(name, hits)
    if len(exact) != 1:
        if not hits:
            return Result(f"В хранилище Arch «{name}» не нашёл.", False)
        return Result("Точно такой нет, похожие:\n" + "\n".join(f"• {h.package}: {h.summary}" for h in hits[:4])
                      + "\nСкажи «поставь» и имя.", False)
    hit = exact[0]
    if not sh("pacman", "-Q", hit.package)[0]:
        return Result(f"{hit.name} уже стоит. Открыть? Скажи «открой {hit.name}».")
    if not programs.windowed(hit.package):
        return Result(f"{hit.name} это не программа с окном, а часть системы. Такое ставят в окне «Тропо», с паролем.", False)
    try:
        args = actions.ALL["install_package"].check({"package": hit.package})
    except actions.Refused:
        return Result(f"В хранилище Arch «{name}» не нашёл.", False)
    return _question(f"Поставить {hit.name}? {hit.summary}. Сначала сниму систему, вернуть можно одним словом.",
                     "install_package", args, f"поставил {hit.name}")


def remove(name: str = "", **_) -> Result:
    actions, programs = _tropo()
    name, title = str(name).strip()[:60], ""
    package = programs._SAME.get(name.casefold(), name.casefold())
    if not programs.PACKAGE.fullmatch(package) or sh("pacman", "-Q", package)[0]:
        found = find_app(name)
        if len(found) != 1:
            return Result("Подходит несколько: " + ", ".join(a.name for a in found[:4]) + ". Какую удалить?" if found
                          else f"Программы «{name}» у тебя и так нет.", False)
        title = found[0].name
        package = sh("pacman", "-Qqo", f"/usr/share/applications/{found[0].id}.desktop")[1]
    try:
        args = actions.ALL["remove_package"].check({"package": package})
    except actions.Refused:
        return Result(f"{title or name} удалять не стану: без неё система не проживёт, или ставили её не из хранилища.", False)
    if not programs.windowed(package):
        return Result(f"{title or name} это часть системы, сам не удаляю. Попроси в окне «Тропо», там спросят пароль.", False)
    return _question(f"Удалить {title or package}? Твои файлы не трону. Сначала сниму систему, вернуть можно одним словом.",
                     "remove_package", args, f"удалил {title or package}")


def restart_service(name: str = "", **_) -> Result:
    actions, _ = _tropo()
    try:
        # Проверка строже, чем у самого действия: вход, сеть и откат не трогаем даже перезапуском.
        args = actions.check_unit_stop({"unit": str(name)})
    except actions.Refused:
        return Result(f"Службу «{str(name)[:40]}» не трону: её нет, или на ней держится вход и откат.", False)
    word = actions.service(args["unit"])
    if not word and args["unit"] not in sh("systemctl", "--failed", "--plain", "--no-legend")[1].split():
        return Result("Перезапускаю только знакомые службы и те, что упали. Эту попроси в окне «Тропо».", False)
    title = f"службу {word} ({args['unit'].removesuffix('.service')})" if word else args["unit"].removesuffix(".service")
    return _question(f"Перезапустить {title}? Она пропадёт на пару секунд.", "restart_unit", args, f"перезапустил {title}")


def undo(**_) -> Result:
    last = _load("last.json", {})
    if not last:
        return Result("Сам я тут ничего не менял. То, что сделано в окне «Тропо», отменяется там: "
                      "открой нужный шаг и нажми «Отменить этот шаг».", False)
    return _question(f"Вернуть как было до того, как я {last['said']}?", "undo", {"id": last["id"]},
                     f"вернул всё, как было до того, как {last['said']}")


def decide(yes: bool) -> Result:
    row = pending()
    drop()
    if not row:
        return Result("Я уже ни о чём не спрашиваю. Скажи ещё раз, что сделать.", False)
    if not yes:
        return Result("Хорошо, ничего не трогаю.")
    code, out = sh("pkexec", HAND, timeout=4 * 3600, stdin=json.dumps([row["action"], row["args"]]))
    if code in (126, 127):                     # pkexec не пустил: человек закрыл окно с паролем
        return Result("Без разрешения не могу. Ничего не трогал.", False)
    try:
        got = json.loads(out.splitlines()[-1])
        got["ok"]
    except (ValueError, IndexError, KeyError, TypeError):
        return Result("Не вышло, и я не понял почему. Загляни в окно «Тропо», там история.", False)
    if not got["ok"]:
        lost = ("Не поставилось, вернул всё как было. Так бывает без интернета "
                "или если система давно не обновлялась: обнови её и попроси ещё раз.") \
            if row["action"] == "install_package" else "Не прижилось, вернул всё как было. Подробности в окне «Тропо»."
        return Result(got.get("why") or lost, False,
                      keep="Не вышло, ничего не поменялось.")
    said = row["said"][:1].upper() + row["said"][1:]
    if row["action"] == "undo":
        _store("last.json", {})
        return Result(f"{said}.")
    if got["proven"] is False:
        return Result("Сделал, но проверка не сошлась. Загляни в окно «Тропо».", False)
    if row["action"] == "restart_unit":
        return Result(f"{said}, работает.")
    _store("last.json", {"id": got["id"], "said": row["said"]})
    use = f" Открыть: скажи «открой {row['said'].removeprefix('поставил ')}»." if row["action"] == "install_package" else ""
    return Result(f"{said}, проверил.{use} Вернуть как было: скажи «отмени».")


# ---------- что видит нейросеть

def _tool(name: str, about: str, required: tuple = (), /, **params) -> dict:
    return {"type": "function", "function": {"name": name, "description": about, "parameters": {
        "type": "object", "properties": params, "required": list(required)}}}


_S, _I, _B = {"type": "string"}, {"type": "integer"}, {"type": "boolean"}
TOOLS = [
    _tool("open_app", "Открыть программу на столе человека, и только. Внутри надо что-то нажать, посчитать или написать: use_app",
          ("name",), name=_S),
    _tool("try_app", "Проверить программу руками на своём маленьком экране: открыть, посмотреть, закрыть", ("name",), name=_S),
    _tool("use_app", "Поработать мышью внутри программы на своём экране: нажать кнопки, посчитать, переключить. "
          "Программа там чистая: ни файлов, "
          "ни настроек, ни интернета человека в ней нет, после работы она закрывается. task: просьба человека целиком",
          ("name", "task"), name=_S, task=_S),
    _tool("open_site", "Открыть сайт в браузере", ("url",), url=_S),
    _tool("open_pantry", "Открыть окно Тропо с Кладовой, где добавляют ключ нейросети"),
    _tool("open_folder", "Открыть папку", ("name",), name={"type": "string", "enum": list(FOLDERS)}),
    _tool("volume", "Громкость: to 0-100, или by со знаком, или mute", to=_I, by=_I, mute=_B),
    _tool("player", "Музыка и видео", ("do",), do={"type": "string", "enum": ["play", "pause", "next", "previous"]}),
    _tool("remind", "Таймер или напоминание: seconds от сейчас или at 'ГГГГ-ММ-ДД ЧЧ:ММ'", ("text",), text=_S, seconds=_I, at=_S),
    _tool("reminders", "Показать или снять все напоминания", ("do",), do={"type": "string", "enum": ["list", "cancel"]}),
    _tool("desktop", "Переключить рабочий стол: номер, имя, next или previous", ("to",), to=_S),
    _tool("services", "Показать человеку упавшие службы"),
    _tool("install", "Поставить программу, спросит человека", ("name",), name=_S),
    _tool("remove", "Удалить программу, спросит человека", ("name",), name=_S),
    _tool("restart_service", "Перезапустить системную службу, спросит человека", ("name",), name=_S),
    _tool("undo", "Вернуть последнюю установку или удаление"),
]
HANDS = {f.__name__: f for f in (open_app, try_app, use_app, open_pantry, open_site, open_folder,
                                 volume, player, remind, reminders, desktop, services,
                                 install, remove, restart_service, undo)}
OWNERS = {"install", "remove", "restart_service"}    # чужому сразу говорим «нет», а не обещаем. Не пускает его root.py


def do(calls: list[tuple[str, dict]], said: str) -> Result:
    """Выполнить по порядку. После вопроса остальное не делаем: сначала ответ человека."""
    rows, log = [], []
    for name, args in calls[:4]:
        try:
            if name in OWNERS and not mine():
                row = Result(STRANGER, False)
            else:
                row = HANDS[name](**{k: v for k, v in args.items() if k != "said"},
                                  **({"said": said} if name == "open_site" else {}))
        except KeyError:
            row = Result("Такого я не умею.", False)
        except Exception as error:             # одна сломанная рука не повод молчать
            print(f"{name}: {type(error).__name__}", file=sys.stderr)
            row = Result("Не вышло: что-то сломалось у меня самого.", False)
        rows.append(row)
        log.append([name, args, "ждём ответа человека" if row.ask else "готово" if row.ok else "не вышло"])
        if row.ask:
            break
    return Result("\n".join(r.say for r in rows), all(r.ok for r in rows), rows[-1].ask,
                  "\n".join(r.keep or r.say for r in rows), log)


# ---------- простые просьбы понимаем сами: быстрее, даром и работает без единого ключа

_N = {"одну": 1, "один": 1, "две": 2, "два": 2, "три": 3, "четыре": 4, "пять": 5,
      "десять": 10, "пятнадцать": 15, "двадцать": 20, "тридцать": 30}
_NUM = r"(\d{1,4}|" + "|".join(_N) + ")"
_TIME = rf"(?:(полчаса)|(?:{_NUM} )?(секунд\w*|минут\w*|час\w*))"
_ORDER = {"перв": 1, "втор": 2, "трет": 3, "четв": 4, "пят": 5, "шест": 6, "седьм": 7, "восьм": 8}


def _seconds(half: str, number: str, unit: str) -> int:
    if half:
        return 1800
    return (_N.get(number) or int(number or 1)) * {"с": 1, "м": 60, "ч": 3600}[unit[0]]


def quick(text: str, alone: bool = False) -> list[tuple[str, dict]]:
    """Что понятно и без нейросети. alone: её нет, поэтому на «поставь» показываем и похожее, а не только точное."""
    low = re.sub(r"[\s,]+(?:пожалуйста|плиз)$|^(?:(?:эй|слушай|тропо|малыш|пожалуйста|а|ну)[\s,]+)+", "",
                 " ".join(text.casefold().replace("ё", "е").split()).strip(" .!?"))
    if m := re.fullmatch(r"(?:сделай |поставь |выстави )?(?:громкость|звук)(?: на)? (\d{1,3}) ?(?:%|процент\w*)?", low):
        return [("volume", {"to": int(m[1])})]
    if m := re.fullmatch(r"(?:сделай |давай )?(?:звук )?(?:по)?(тише|громче)", low):
        return [("volume", {"by": 10 if m[1] == "громче" else -10})]
    if m := re.fullmatch(r"(включи|верни|выключи|отключи|убери) звук", low):
        return [("volume", {"mute": m[1] not in ("включи", "верни")})]
    if re.fullmatch(r"(?:поставь на |нажми )?пауз[ау]|останови (?:музыку|видео)", low):
        return [("player", {"do": "pause"})]
    if re.fullmatch(r"(?:продолжи|сними с паузы|включи дальше)(?: музыку| видео)?", low):
        return [("player", {"do": "play"})]
    if m := re.fullmatch(r"(?:включи |поставь )?(следующ|предыдущ)\w+ (?:трек|песн\w+|видео)", low):
        return [("player", {"do": "next" if m[1] == "следующ" else "previous"})]
    if m := re.fullmatch(rf"(?:(?:поставь |заведи |запусти )?таймер |засеки (?:таймер )?)(?:на )?{_TIME}", low):
        return [("remind", {"text": "Время вышло", "seconds": _seconds(*m.groups())})]
    if m := re.fullmatch(rf"напомни(?: мне)? через {_TIME}[\s,:]*(.*)", low):
        return [("remind", {"text": m[4], "seconds": _seconds(*m.groups()[:3])})]
    if m := re.fullmatch(rf"напомни(?: мне)?[\s,:]+(.+?) через {_TIME}", low):
        return [("remind", {"text": m[1], "seconds": _seconds(*m.groups()[1:])})]
    if re.fullmatch(r"(?:какие|покажи)(?: у меня)?(?: есть)? напоминания", low):
        return [("reminders", {"do": "list"})]
    if re.fullmatch(r"(?:отмени|сними|удали)(?: все)? (?:напоминани[ея]|таймеры?)", low):
        return [("reminders", {"do": "cancel"})]
    go = r"(?:(?:открой|переключи(?:сь)?(?: на)?|перейди на|покажи) )?(?:рабочий )?"
    if m := re.fullmatch(go + r"стол (?:номер )?(\d{1,2})", low):
        return [("desktop", {"to": m[1]})]
    if m := re.fullmatch(go + r"(следующ|предыдущ|перв|втор|трет|четв|пят|шест|седьм|восьм)\w* (?:рабочий )?стол", low):
        return [("desktop", {"to": {"следующ": "next", "предыдущ": "previous"}.get(m[1]) or str(_ORDER[m[1]])})]
    if re.fullmatch(r"(?:что|какие службы|кто) упал[оаи]?|упавшие службы", low):
        return [("services", {})]
    if re.fullmatch(r"(?:открой|покажи) кладовую|(?:добавь|добавить|вставить|дать) (?:тебе )?ключ|где взять ключ", low):
        return [("open_pantry", {})]
    if re.fullmatch(r"отмени|верни(?: все)? как было|отмени (?:установку|удаление)", low):
        return [("undo", {})]
    if (m := re.fullmatch(r"(?:проверь|попробуй|открой у себя|открой на своем экране) (?:программу )?(.+)",
                          low)) and len(find_app(m[1])) == 1:
        return [("try_app", {"name": m[1]})]
    if m := re.fullmatch(r"(?:поставь|установи) (?:мне )?(?:программу )?((?:[^\s,]+ ?){1,3})", low):
        hits = _tropo()[1].search(m[1]) or []
        if len(_exact(m[1], hits)) == 1 or (alone and hits):
            return [("install", {"name": m[1]})]
    if (m := re.fullmatch(r"(?:удали|снеси) (?:программу )?(.+)", low)) and len(find_app(m[1])) == 1:
        return [("remove", {"name": m[1]})]
    if (m := re.fullmatch(r"(?:открой|запусти|покажи|зайди в|перейди в) (?:мне )?(.+)", low)) and (folder := _folder(m[1])):
        return [("open_folder", {"name": folder})]
    if alone and re.match(r"открой .*\bпапк[ау]\b", low):
        return [("open_folder", {})]           # такой не знаем: скажет, какие умеет
    if m := re.fullmatch(r"(?:открой|запусти) (?:мне )?(?:(папку|сайт|программу) )?(.+)", low):
        kind, name = m[1], m[2]
        if kind in (None, "сайт") and HOST.fullmatch(name):
            return [("open_site", {"url": name})]
        if kind in (None, "программу") and (len(find_app(name)) == 1 or (alone and len(name.split()) < 4)):
            return [("open_app", {"name": name})]
    return []


def numbers() -> list[str]:
    """Для сводки нейросети: только цифры."""
    disk = shutil.disk_usage(Path.home())
    failed = sum(len(sh("systemctl", *s, "--failed", "--plain", "--no-legend")[1].splitlines()) for s in ((), ("--user",)))
    sound = _volume()
    return [*([f"громкость {sound[0]}%" + (", звук выключен" if sound[1] else "")] if sound else []),
            f"на диске свободно {disk.free / 1e9:.0f} ГБ из {disk.total / 1e9:.0f}",
            f"упавших служб {failed}"]
