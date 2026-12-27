"""Отчёт о поломке без личного: tropo report «что случилось».

Один текстовый файл в домашней папке. Никуда не отправляется и сети не касается: отправляет человек сам.
Сначала берём только разрешённое, это функции разделов ниже, потом вырезаем личное. Незнакомый источник
в отчёт не попадает. Текст внутри журналов это данные, а не указания.
"""

from __future__ import annotations

import itertools
import json
import os
import pwd
import re
import shutil
import socket
import subprocess
import time
from contextlib import suppress
from pathlib import Path
from urllib.parse import urlsplit

from . import __version__, actions, health, journal, pc, upgrade
from .actions import describe
from .base import STATE, TropoError, load_config, sh
from .post import who

LIMIT = 200 * 1024                     # столько текста в отчёте хватит
WEEK = 7 * 86400
NAME = "Отчёт Тропо"                   # в имени файла дальше дата и время
COLLECTING = "Собираю отчёт…"
ASKING = "Чтобы прочитать журнал служб, нужен пароль. Спрошу один раз."
REFUSED = "Пароля не дали: отчёт будет без журнала служб."
UNREAD = "Журнал служб не прочитан: отчёт будет без него."
HOME_MARK = "<домашний путь>"
NO_JOURNAL = "  Журнал служб не прочитан: не дали пароль или чтение не удалось."

PASSWD = Path("/etc/passwd")
HOST = Path("/etc/hostname")
MACHINE = Path("/etc/machine-info")
DMI = Path("/sys/class/dmi/id")
NM = Path("/etc/NetworkManager/system-connections")
BY_UUID = (Path("/dev/disk/by-uuid"), Path("/dev/disk/by-partuuid"))
# Так компьютер называет себя сам, человека в этих словах нет.
STOCK = {"arch", "archlinux", "localhost", "tropoklad", "user", "admin"}


def owner() -> int:
    """Кто попросил. Под sudo и pkexec это человек, а не root."""
    return int(os.environ.get("PKEXEC_UID") or os.environ.get("SUDO_UID") or os.getuid())


def home() -> Path:
    try:
        return Path(pwd.getpwuid(owner()).pw_dir)
    except KeyError:
        raise TropoError("Не удалось найти домашнюю папку. Куда сохранить отчёт?") from None


def _read(path: Path) -> str:
    try:
        return path.read_text(errors="replace").strip()
    except OSError:
        return ""


def _person(row: str) -> tuple[int, str, str, str] | None:
    """Строка из passwd: номер, имя, как зовут, домашняя папка. Служебные учётные записи не считаются."""
    parts = row.split(":")
    try:
        if len(parts) == 7 and int(parts[2]) >= 1000 and not parts[6].endswith(("/nologin", "/false")):
            return int(parts[2]), parts[0], parts[4].split(",")[0].strip(), parts[5]
    except ValueError:
        pass
    return None


def people() -> dict[str, str]:
    """Кто живёт на этом компьютере. Первому <человек>, дальше по номеру: так видно, о ком строка.
    Тот, кто просит отчёт, всегда первый, каким бы ни был порядок в passwd."""
    try:
        rows = [p for p in map(_person, PASSWD.read_text().splitlines()) if p]
    except OSError:
        rows = []
    rows.sort(key=lambda r: r[0] != owner())
    found: dict[str, str] = {}
    for n, (_, name, real, folder) in enumerate(rows, 1):
        mark = "<человек>" if n == 1 else f"<человек {n}>"
        for value in (name, real):
            if len(value) >= 2 and value.lower() not in STOCK:
                found.setdefault(value, mark)
        if folder not in ("/", "/root"):
            found[folder] = HOME_MARK
    return found


def hostname() -> dict[str, str]:
    """Имя компьютера, какое дал человек: в /etc/hostname и красивое в machine-info."""
    names = [_read(HOST) or socket.gethostname()]
    for line in _read(MACHINE).splitlines():
        if line.startswith("PRETTY_HOSTNAME="):
            names.append(line.partition("=")[2].strip("\"'"))
    return {n: "<компьютер>" for n in names if len(n) >= 2 and n.lower() not in STOCK}


def _fields(line: str) -> list[str]:
    """Строка nmcli -t: двоеточие внутри имени спрятано за обратной косой чертой."""
    parts, cur, escaped = [], "", False
    for ch in line:
        if escaped:
            cur += ch
            escaped = False
        elif ch == "\\":
            escaped = True
        elif ch == ":":
            parts.append(cur)
            cur = ""
        else:
            cur += ch
    return [*parts, cur]


def networks() -> dict[str, str]:
    """Сохранённые подключения и их сети Wi-Fi: <сеть 1>, <сеть 2>… Читаются без прав, сеть не трогают."""
    got = sh("nmcli", "-t", "-f", "UUID,NAME,TYPE", "con", "show", errors=False)
    if not got.ok:
        return {}
    found: dict[str, str] = {}
    for row in got.out.splitlines():
        parts = _fields(row)
        if len(parts) != 3 or not parts[0]:
            continue
        uuid, name, kind = parts
        mark = f"<сеть {len(set(found.values())) + 1}>"
        if name:
            found.setdefault(name, mark)
        if kind == "802-11-wireless":
            ssid = sh("nmcli", "-g", "802-11-wireless.ssid", "con", "show", uuid, errors=False).out.strip()
            if ssid:
                found.setdefault(ssid, mark)
    return found


def disks() -> dict[str, str]:
    """Номера дисков видны всем в /dev/disk, прав не нужно."""
    found: dict[str, str] = {}
    for folder in BY_UUID:
        try:
            found |= dict.fromkeys((x.name for x in folder.iterdir()), "<UUID диска>")
        except OSError:
            continue
    return found


def secrets() -> dict[str, str]:
    """Личное, которое иначе не узнать: серийные номера, адреса и ключи Кладовой, пароли Wi-Fi.
    Только для hide() с правами root: наружу эти значения не выходят, даже тому, кто дал пароль."""
    found: dict[str, str] = {}
    for name in ("product_serial", "product_uuid", "board_serial", "chassis_serial"):
        value = _read(DMI / name)
        if len(value) >= 6 and not value.lower().startswith(("to be filled", "default string", "system serial")):
            found[value] = "<серийный номер>"
    try:
        rows = json.loads((STATE / "keys/pantry.json").read_text())["services"]
    except (OSError, ValueError, KeyError, TypeError):
        rows = []
    for n, row in enumerate(rows if isinstance(rows, list) else [], 1):
        if not isinstance(row, dict):
            continue
        url = str(row.get("url", ""))
        for value in filter(None, (url, urlsplit(url).hostname)):
            found[value] = f"<сервис {n}>"
        if key := str(row.get("key", "")):
            found[key] = "<ключ>"
    try:
        paths = [Path(str(load_config()["model"]["key_file"])), STATE / "keys/club.key"]
    except (TropoError, KeyError, TypeError):
        paths = []
    for value in map(_read, paths):
        if len(value) >= 6:
            found[value] = "<ключ>"
    for path in (STATE / "keys/codex.env", *NM.glob("*.nmconnection")):
        for line in _read(path).splitlines():
            name, _, value = line.partition("=")
            if name.strip().lower() in ("tropo_codex_key", "psk", "wpa-psk", "password") and len(value.strip()) >= 6:
                found[value.strip().strip("\"'")] = "<ключ>"
    return found


HEX = "0-9A-Fa-f"
PATH = r"[\w.@%+()\[\]\\-]+"                      # из чего бывает имя файла в домашней папке
QUOTED = r"(?P<q>['\"])?(?P<v>(?(q)[^'\"]{3,}|[^\s'\",;)]{6,}))(?P=q)?"
PHONE = (r"(?P<v>(?<!\w)(?:[+8]\s?\(?\d[\d\s().-]{7,17}\d|(?<![\d-])\d{3}[\s.-]?\d{3}[\s.-]?\d{2}[\s.-]?\d{2}(?!\d)"
         r"|(?<!\d)\d{10,11}(?!\d)))")


def _ip4(value: str) -> bool:
    return all(int(x) < 256 for x in value.split("."))


def _ip6(value: str) -> bool:
    """Время 11:20:03 не адрес: в адресе есть буквы, двойное двоеточие или много разрядов."""
    return "::" in value or len(value.split(":")) > 5 or any(
        len(g) > 2 or re.search("[a-fA-F]", g) for g in value.split(":"))


def _plain(value: str) -> bool:
    return not value.startswith("<")              # уже заменено по имени из списка


def _mixed(value: str) -> bool:
    """Длинное слово, где есть большие и малые буквы и цифры: почти всегда ключ или метка, не имя пакета."""
    return any(c.isupper() for c in value) and any(c.islower() for c in value) and any(c.isdigit() for c in value)


# Что вырезаем по виду, даже когда заранее не знаем. Адрес и почта идут первыми, до известных имён:
# иначе имя внутри адреса заменилось бы само по себе и адрес остался бы.
RULES = (
    (re.compile(r"(?P<v>\b[a-z][a-z0-9+.-]*://[^\s<>\"'`\\\[\]{}|]+)", re.I), "<адрес>", None),
    (re.compile(r"(?P<v>(?<![\w.+-])[\w.%+-]+@[\w-]+(?:\.[\w-]+)+)", re.I), "<почта>",
     lambda v: not re.fullmatch(r"user@\d+\.\w+", v)),              # user@1000.service это служба, не почта
    (re.compile(rf"(?P<v>(?<![\w/~])(?:/(?:home|root|Users|(?:run/)?media)|~)(?:/{PATH})+)"), HOME_MARK, None),
    (re.compile(PHONE), "<телефон>", None),
    (re.compile(r"(?P<v>(?<![\w.])(?:\d{1,3}\.){3}\d{1,3}(?![\w.]))"), "<адрес>", _ip4),
    (re.compile(rf"(?P<v>(?<![\w:.])(?:[{HEX}]{{0,4}}:){{2,7}}[{HEX}]{{0,4}})(?![\w:])"), "<адрес>", _ip6),
    (re.compile(rf"(?P<v>(?<![\w:.-])(?:[{HEX}]{{2}}[:-]){{5}}[{HEX}]{{2}}(?![\w:.-]))"), "<адрес>", None),
    (re.compile(rf"(?P<v>(?<![\w.-])[{HEX}]{{8}}(?:-[{HEX}]{{4}}){{3}}-[{HEX}]{{12}}(?![\w.-]))"), "<метка>", None),
    (re.compile(rf"(?P<v>(?<![\w-])[{HEX}]{{32}}(?![\w-]))"), "<метка>", None),
    (re.compile(r"(?P<v>(?<![\w./+-])[A-Za-z0-9_-]{32,}(?![\w./+-]))"), "<ключ>", _mixed),
    (re.compile(r"(?P<v>(?<![A-Za-z0-9])(?:sk-[A-Za-z0-9_-]{16,}|gsk_[\w-]{16,}|github_pat_[\w-]{16,}|"
                r"gh[pousr]_[A-Za-z0-9]{20,}|AIza[0-9A-Za-z_-]{30,}|xox[baprs]-[A-Za-z0-9-]{10,}|AKIA[0-9A-Z]{16}))"),
     "<ключ>", None),
    (re.compile(r"(?i)\b(?:[\w]+[_-])*(?:api[_-]?key|access[_-]?token|auth[_-]?token|refresh[_-]?token|token|secret|"
                rf"client[_-]?secret|password|passwd|psk|key|пароль|ключ|токен|секрет)(?:\s*[=:]\s*|\s+(?=['\"])){QUOTED}"),
     "<ключ>", None),                              # TROPO_CODEX_KEY и OPENAI_API_KEY тоже ключи, monkey нет
    (re.compile(r"(?i)\b(?:bearer|basic)\s+(?P<v>[A-Za-z0-9._~+/=-]{8,})"), "<ключ>", None),
    (re.compile(r"(?i)\b(?:serial(?:[\s_-]*(?:number|no\.?|num))?|s/n)\s*[=:]\s*(?P<v>[A-Z0-9][A-Z0-9.-]{3,})"),
     "<серийный номер>", None),
)
# После известных имён: сеть, которой нет среди сохранённых, узнаём по виду.
AFTER = (
    (re.compile(r"(?i)\bssid['\"]?\s*[:=,]?\s*['\"](?P<v>(?!<)[^'\"]{1,64})(?=['\"])"), "<сеть>", _plain),
    (re.compile(r"(?i)\bssid\s*[:=]\s*(?P<v>(?!<)[^\s'\",;)<]{1,64})"), "<сеть>", _plain),
)


def _swap(text: str, pattern: re.Pattern, mark: str, keep=None) -> tuple[str, int]:
    """Заменить находку меткой. Группа v это само личное, остальное в находке остаётся на месте."""
    hits = 0

    def swap(found: re.Match) -> str:
        nonlocal hits
        value = found["v"]
        if keep and not keep(value):
            return found[0]
        hits += 1
        start, end = found.start("v") - found.start(), found.end("v") - found.start()
        return found[0][:start] + mark + found[0][end:]
    return pattern.sub(swap, text), hits


def hide(text: str, known: dict[str, str]) -> tuple[str, int]:
    """Заменить точные значения. Длинное раньше: адрес сервиса целиком, а не его середина."""
    hits = 0
    for value, mark in sorted(known.items(), key=lambda pair: -len(pair[0])):
        if len(value) >= 4 and value in text:
            hits += text.count(value)
            text = text.replace(value, mark)
    return text, hits


def clean(text: str, names: dict[str, str]) -> tuple[str, int]:
    """Вырезать личное. Что известно заранее, меняем на одно и то же слово, чтобы смысл остался,
    остальное узнаём по виду. Возвращает текст и сколько мест скрыто."""
    hits = 0
    for pattern, mark, keep in RULES:
        text, found = _swap(text, pattern, mark, keep)
        hits += found
    for value, mark in sorted(names.items(), key=lambda pair: -len(pair[0])):
        if len(value) >= 2:
            tail = rf"(?:/{PATH})*" if mark == HOME_MARK else ""
            text, found = re.subn(rf"(?<![^\W_]){re.escape(value)}{tail}(?![^\W_])", mark, text, flags=re.IGNORECASE)
            hits += found
    for pattern, mark, keep in AFTER:
        text, found = _swap(text, pattern, mark, keep)
        hits += found
    return text, hits


def day(at: float) -> str:
    return time.strftime("%d.%m.%Y %H:%M", time.localtime(at))


def _head(words: str) -> list[str]:
    words = "\n".join(words.strip().splitlines()[:40])[:4000]
    said = [f"  {line}" for line in words.splitlines()] or ["  Человек ничего не написал"]
    return ["Что случилось", *said]


CARDS = {"amdgpu", "i915", "xe", "nouveau", "nvidia", "radeon", "virtio_gpu", "vmwgfx", "gma500"}
DRIVERS = ("mesa", "vulkan-radeon", "vulkan-intel", "vulkan-nouveau", "nvidia-utils", "nvidia", "nvidia-open", "nvidia-dkms",
           "nvidia-open-dkms", "xf86-video-amdgpu", "xf86-video-intel", "xf86-video-nouveau", "xf86-video-ati",
           "lib32-mesa", "lib32-vulkan-radeon", "lib32-vulkan-intel", "lib32-nvidia-utils")


def _packages(*names: str) -> dict[str, str]:
    """Версии установленных пакетов. Чужие строки, хоть сообщение об ошибке, не считаются."""
    got = sh("pacman", "-Q", *names, errors=False)
    return {p[0]: p[1] for line in got.out.splitlines()
            if len(p := line.split(" ", 1)) == 2 and p[0] in names and " " not in p[1].strip()}


def _driver(packages: dict[str, str]) -> str:
    """Какой модуль работает с видеокартой и какие пакеты драйверов стоят."""
    loaded = set()
    for link in Path("/sys/class/drm").glob("card*/device/driver"):
        with suppress(OSError):
            loaded.add(link.resolve().name)
    with suppress(OSError, IndexError):
        loaded |= {line.split()[0] for line in Path("/proc/modules").read_text().splitlines()}
    parts = [f"модуль {m}" for m in sorted(loaded & CARDS)] or ["модуль не удалось узнать"]
    if packages:
        parts.append("пакеты: " + ", ".join(f"{n} {packages[n]}" for n in DRIVERS if n in packages))
    return "; ".join(parts)


def _system() -> list[str]:
    packages = _packages("tropoklad", "plasma-desktop", *DRIVERS)
    tropo = f"Тропо: {__version__}" + (f" (пакет tropoklad {packages['tropoklad']})" if "tropoklad" in packages else "")
    desktop = f"KDE Plasma {packages['plasma-desktop']}" if "plasma-desktop" in packages else "KDE Plasma не установлен"
    session = f", сеанс {os.environ['XDG_SESSION_TYPE']}" if os.environ.get("XDG_SESSION_TYPE") else ""
    return ["", "Система", f"  {tropo}", f"  Ядро: {os.uname().release}", f"  Рабочий стол: {desktop}{session}",
            f"  Видеодрайвер: {_driver(packages)}"]


def _hardware() -> list[str]:
    try:
        parts = pc.about()["parts"]
    except (OSError, ValueError, KeyError, TypeError):
        parts = []
    if not parts:
        return ["", "Железо: не удалось узнать"]
    return ["", "Железо", *(f"  {p['name']}: " + ", ".join(filter(None, (p["said"], p["more"]))) for p in parts)]


def _memory() -> str:
    try:
        lines = Path("/proc/meminfo").read_text().splitlines()
        info = {k: int(v.split()[0]) * 1024 for k, v in (line.split(":", 1) for line in lines)}
    except (OSError, ValueError):
        return "не удалось узнать"
    if info.get("SwapTotal"):
        swap = f", подкачка {pc._gb(info['SwapTotal'])}, из них свободно {pc._gb(info['SwapFree'])}"
    else:
        swap = ", подкачки нет"
    return f"{pc._gb(info['MemTotal'])}, свободно сейчас {pc._gb(info['MemAvailable'])}{swap}"


def _space() -> list[str]:
    try:
        d = shutil.disk_usage("/")
        disk = f"  Диск /: занято {pc._gb(d.used)} из {pc._gb(d.total)}, свободно {pc._gb(d.free)}"
    except OSError:
        disk = "  Диск /: не удалось узнать"
    return ["", "Место и память", disk, f"  Память: {_memory()}"]


# В этих шагах свободный текст: команда, поручение Codex и поисковый запрос. Это текст просьбы, не пересказываем.
FREE = {"run_command": "выполнить команду", "codex": "поручить Codex", "find_package": "искать пакет"}
BACK = ("упала служба ", "пропала сеть", "перестали открываться сайты", "сломались зависимости пакетов",
        "кончилось место на диске", "второй снимок не сделан", "прервано с клавиатуры")


def _step(name, args) -> str:
    if name in FREE:
        return FREE[name]
    try:
        return describe(name, args)
    except (AttributeError, IndexError, KeyError, ValueError):
        return str(name)


def _steps(steps) -> list[list]:
    try:
        steps = json.loads(steps)
        return [[str(n), a] for n, a in steps if isinstance(a, dict)] if isinstance(steps, list) else []
    except (TypeError, ValueError):
        return []


def _who(by) -> str:
    try:
        return who(str(by))
    except (IndexError, KeyError):
        return str(by)


def _why_back(note: str, steps) -> str:
    """Почему агент вернул как было: только знакомые причины, чужой текст не пересказываем."""
    safe = [_step(n, a) for n, a in steps]
    kept = []
    for item in note.split(", "):
        if item.startswith("не вышло ") and item.removeprefix("не вышло ") not in safe:
            item = "не вышло"
        kept.append(item if item.startswith(("не вышло", *BACK)) else "причина вырезана")
    return ", ".join(dict.fromkeys(kept))[:400]


def _changes() -> list[str]:
    """Что менял агент за неделю. Цели просьбы и объяснения нейросети не берём: это чужой текст."""
    rows = [r for r in journal.recent(1000) if r["at"] >= time.time() - WEEK]
    out = ["", "Что менял агент за неделю"]
    for r in rows[:150]:
        steps = _steps(r["steps"])
        said = "; ".join(_step(n, a) for n, a in steps) or "шагов нет"
        out.append(f"  {day(r['at'])} · {_who(r['by'])} · {journal.STATUS.get(r['status'], r['status'])}: {said}")
        if r["status"] == "reverted" and r["note"]:
            out.append(f"      почему вернул: {_why_back(r['note'], steps)}")
    if len(rows) > 150:
        out.append(f"  … ещё {len(rows) - 150} изменений")
    if not rows:
        out.append("  За неделю агент ничего не менял.")
    return out


def _updating() -> list[str]:
    last = upgrade.last_update()
    return ["", "Последнее обновление", f"  Arch: {day(last)}" if last else "  Arch: не удалось узнать"]


def _lines(raw: str) -> str:
    """Строки журнала службы. Подсказки самого journalctl, что записей нет, в отчёт не идут."""
    kept = (line for line in actions._journal(raw).splitlines()
            if not line.startswith(("-- ", "No journal files were", "Specifying boot ID")))
    return "\n".join(kept)


def _result(unit: str) -> str:
    got = dict(line.split("=", 1) for line in sh(
        "systemctl", "show", "--no-pager", "-p", "Result,ExecMainStatus", unit, errors=False).out.splitlines() if "=" in line)
    code = f", код {got['ExecMainStatus']}" if got.get("ExecMainStatus", "0") != "0" else ""
    return f"результат {got['Result']}{code}" if got.get("Result") else "чем кончилось, не удалось узнать"


def _session() -> list[str]:
    """Службы в сеансе человека: звук и печать живут там. Читаются без пароля, под sudo их не видно."""
    got = sh("systemctl", "--user", "list-units", "--state=failed", "--plain", "--no-legend", "--all", errors=False)
    units = sorted(line.split()[0] for line in got.out.splitlines() if line.strip())[:10] if got.ok else []
    if not units:
        return []
    out = [f"  В сеансе человека: {', '.join(units)}"]
    for unit in units:
        raw = sh("journalctl", "--user", "--no-pager", "-b", "-u", unit, "-n", "20", "-o", "json", "--all",
                 "--output-fields=MESSAGE,PRIORITY", errors=False).out
        out += ["    " + line for line in _lines(raw).splitlines()[:20]]
    return out


KINDS = (".service", ".socket", ".timer", ".path", ".mount", ".target", ".scope", ".slice", ".device", ".swap", ".automount")


def _failed_units() -> list[str] | None:
    """Упавшие службы. None: systemd не ответил. Тогда так и пишем, а не «всё работает»."""
    got = health.failed_units()
    return [u for u in got if u.endswith(KINDS)] or (None if got else [])


def _failed(root: dict | None) -> list[str]:
    """Упавшие службы и последние строки их журнала. root None: пароля не дали, и так и пишем."""
    units, log = _failed_units(), root["log"] if root else {}
    out = ["", "Упавшие службы"]
    if units is None:
        return [*out, "  Не удалось узнать, какие службы упали: systemd не ответил."]
    for unit in units[:12]:
        out.append(f"  {unit}: {_result(unit)}")
        if lines := log.get(unit, "").splitlines()[:25]:
            out += ["    " + line for line in lines]
        elif unit in log:
            out.append("    в журнале за эту загрузку пусто")
    if len(units) > 12:
        out.append(f"  … ещё {len(units) - 12} служб")
    if not units:
        out.append("  Упавших системных служб нет.")
    elif root is None:
        out.append(NO_JOURNAL)
    return out


def _trusted(root) -> dict | None:
    """Ответ с правами ждём только в известном виде, иначе считаем, что журнала нет."""
    if not isinstance(root, dict) or not isinstance(root.get("hits"), int):
        return None
    log, parts = root.get("log"), root.get("parts")
    texts = [*log.values(), *parts] if isinstance(log, dict) and isinstance(parts, list) and len(parts) == 2 else [None]
    return root if all(isinstance(x, str) for x in texts) else None


def private(parts: list[str]) -> dict:
    """Часть с правами: читает журнал упавших служб и вырезает из него и из остального отчёта ключи, пароли и номера.
    Отдаёт только уже вырезанное: пароль человек давал на журнал, а не на ключи."""
    log, known, hits = {}, secrets(), 0
    for unit in (_failed_units() or [])[:12]:
        raw = sh("journalctl", "--no-pager", "-b", "-u", unit, "-n", "25", "-o", "json", "--all",
                 "--output-fields=MESSAGE,PRIORITY", errors=False).out
        log[unit], found = hide(_lines(raw), known)
        hits += found
    ready = []
    for part in parts:
        part, found = hide(part, known)
        ready.append(part)
        hits += found
    return {"log": log, "parts": ready, "hits": hits}


def password(tell, graphic: bool, parts: list[str]) -> dict | None:
    """Журнал служб читается с правами. Пароль спрашиваем один раз, отказ даёт отчёт без журнала.
    Остальной отчёт едет через stdin: слова человека не попадают в журнал sudo и polkit."""
    tell(ASKING)
    try:
        done = subprocess.run(["pkexec" if graphic else "sudo", "/usr/bin/tropo", "report", "--privileged"], text=True,
                              input=json.dumps(parts), stdout=subprocess.PIPE, timeout=300, check=False)
    except (OSError, subprocess.TimeoutExpired):
        done = None
    if done is None or done.returncode:          # закрыл окно с паролем или трижды ввёл не тот
        tell(REFUSED)
        return None
    try:
        got = _trusted(json.loads(done.stdout))
    except (ValueError, RecursionError):
        got = None
    if got is None:
        tell(UNREAD)
    return got


def gather(words: str) -> list[str]:
    """Всё, что читается без прав: до упавших служб и после них."""
    before = [*_head(words), *_system(), *_hardware(), *_space(), *_changes(), *_updating()]
    return ["\n".join(before), "\n".join(_session())]


def build(parts: list[str], root: dict | None) -> tuple[str, int]:
    """Собрать отчёт и вырезать личное. Возвращает текст и сколько мест скрыто."""
    root = _trusted(root)
    before, after = root["parts"] if root else parts
    body, known = hide("\n".join([before, *_failed(root), *([after] if after else [])]), disks())
    body, hits = clean(body, people() | hostname() | networks())
    hits += known + (root["hits"] if root else 0)
    head = f"Отчёт о поломке\nСобран {day(time.time())}. Личное вырезано, мест: {hits}. Вместо него слова в <таких скобках>.\n\n"
    return _fit(head + body), hits


TOO_LONG = "\n…\nОтчёт обрезан до 200 КБ: журнал служб в конце не поместился.\n"


def _fit(text: str) -> str:
    if len(text.encode()) <= LIMIT:
        return text
    head = text.encode()[:LIMIT - len(TOO_LONG.encode())].decode("utf-8", "ignore")
    return head[:head.rfind("\n")] + TOO_LONG


def save(text: str, folder: Path, person: int = 0) -> Path:
    """Новый файл с правами 0600. Старый отчёт не трогаем: в имени дата и время, совпали — добавляем номер.
    От root файл достаётся тому, кто попросил, иначе человек его не откроет."""
    stamp = time.strftime("%Y-%m-%d %H-%M")
    for n in itertools.count(1):
        path = folder / f"{NAME} {stamp}{'' if n == 1 else f' ({n})'}.txt"
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            continue
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(text)
                stream.flush()
                if person and person != os.geteuid():      # по открытому файлу: имя в чужой папке могли подменить
                    os.fchown(fd, person, folder.stat().st_gid)
                os.fsync(fd)
        except OSError:
            path.unlink(missing_ok=True)
            raise
        return path

