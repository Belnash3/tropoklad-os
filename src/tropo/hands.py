"""Руки Тропо: мышь на его собственном экране. Экран человека, его мышь и окна им недоступны.

Нейросеть руками не управляет. Есть готовые сцены, а перед каждым нажатием стоит запрет permit():
пароли, оплата, отправка людям и удаление остаются человеку, что бы ни было написано в сцене.
"""
import json
import math
import os
import re
import shlex
import socket
import struct
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from .base import TropoError, sh

SCREEN = "tropo-screen"                        # и служба, и сокет Wayland
TRIAL = "tropo-trial"                          # всё, что запустила открытая программа
SIZE = (1024, 640)
SHELF = Path("/usr/share/applications")
WAIT = 40                                      # столько секунд ждём окно программы
FREE = 900                                     # МБ: если свободно меньше, экран не поднимаем
CLICKABLE = {"kcalc", "systemsettings"}        # только в этих программах руки вообще нажимают
# При первом запуске качают своё. Закрыть их посреди загрузки хуже, чем не проверить.
DOWNLOADS = {"steam", "steam-runtime", "steam-native", "lutris", "discord", "spotify-launcher", "torbrowser-launcher",
             "playonlinux", "heroic", "bottles", "minecraft-launcher"}
WRITABLE = {"text", "entry", "spin button"}
SECRET = re.compile(r"парол|password|passphrase|пин.?код|\bpin\b|cvv|cvc|\bключ|\bkey\b|token|токен|2fa|код из", re.I)
HUMAN = re.compile(
    r"оплат|купить|покупк|заказ|подписк|перевод|перевест|пожертв|корзин|\bpay|\bbuy|purchase|checkout|order|subscri|donat|transfer|"
    r"отправ|опубликов|ответить|поделиться|позвонить|\bsend|\bpost\b|publish|reply|share|\bcall\b|submit|"
    r"удал|стереть|очистить диск|формат|сброс|delete|remove|erase|wipe|format|reset|"
    r"войти|вход|регистрац|согла|принять|разреш|sign ?in|log ?in|sign ?up|register|agree|accept|allow", re.I)


class Stop(TropoError):
    """Дальше только человек."""


class Skip(TropoError):
    """Проверить сейчас нельзя, но программа в этом не виновата."""


@dataclass(frozen=True)
class Spot:
    """Кнопка или поле на экране Тропо."""
    program: str
    role: str
    name: str
    box: tuple[int, int, int, int]

    @property
    def middle(self) -> tuple[float, float]:
        x, y, w, h = self.box
        return x + w / 2, y + h / 2


def permit(spot: Spot, around: list[Spot], text: str | None = None) -> None:
    """Единственный вход к мыши и клавишам. Запрещено всё, что не разрешено прямо."""
    if spot.program not in CLICKABLE:
        raise Stop(f"В программе {spot.program or 'без имени'} нажимает только человек.")
    if any(s.role == "password text" or (s.role in WRITABLE and SECRET.search(s.name)) for s in (spot, *around)):
        raise Stop("Здесь спрашивают пароль или ключ. Введи его сам.")
    if not spot.name.strip():
        raise Stop("У кнопки нет названия, вслепую не нажимаю.")
    if HUMAN.search(spot.name) or SECRET.search(spot.name):
        raise Stop(f"«{spot.name}» нажимает только человек.")
    x, y, w, h = spot.box
    if w <= 0 or h <= 0 or x < 0 or y < 0 or x + w > SIZE[0] or y + h > SIZE[1]:
        raise Stop(f"«{spot.name}» не видно на экране.")
    if text is not None:
        if spot.role not in WRITABLE:
            raise Stop(f"«{spot.name}» не поле для текста.")
        if not text.isprintable() or len(text) > 200:
            raise Stop("Такой текст не печатаю.")


class Mouse:
    """Протокол Wayland без посторонних библиотек: расширение KWin fake_input, только на экране Тропо."""

    def __init__(self, path: Path, tell) -> None:
        self.tell, self.x, self.y = tell, 40.0, 40.0
        self._last, self._rest = 1, b""
        self._wire = socket.socket(socket.AF_UNIX)
        self._wire.settimeout(10)
        self._wire.connect(str(path))
        registry = self._new()
        self._send(1, 1, struct.pack("I", registry))
        found = {}
        for thing, op, data in self._sync():
            if (thing, op) == (registry, 0):
                number, size = struct.unpack_from("II", data)
                found[data[8:7 + size].decode()] = (number, struct.unpack("I", data[-4:])[0])
        if "org_kde_kwin_fake_input" not in found:
            raise TropoError("Экран Тропо не принимает мышь.")
        number, version = found["org_kde_kwin_fake_input"]
        self._fake = self._new()
        self._send(registry, 0, struct.pack("I", number) + self._text("org_kde_kwin_fake_input")
                   + struct.pack("II", version, self._fake))
        self._send(self._fake, 0, self._text("Тропо") + self._text("Работаю за своим столом"))
        self._sync()

    @staticmethod
    def _text(value: str) -> bytes:
        raw = value.encode() + b"\0"
        return struct.pack("I", len(raw)) + raw + b"\0" * (-len(raw) % 4)

    def _new(self) -> int:
        self._last += 1
        return self._last

    def _send(self, thing: int, op: int, data: bytes = b"") -> None:
        self._wire.sendall(struct.pack("II", thing, (8 + len(data)) << 16 | op) + data)

    def _sync(self) -> list[tuple[int, int, bytes]]:
        mark, got = self._new(), []
        self._send(1, 0, struct.pack("I", mark))
        while True:
            while len(self._rest) < 8 or len(self._rest) < struct.unpack_from("I", self._rest, 4)[0] >> 16:
                part = self._wire.recv(65536)
                if not part:
                    raise TropoError("Экран Тропо закрылся.")
                self._rest += part
            thing, word = struct.unpack_from("II", self._rest)
            data, self._rest = self._rest[8:word >> 16], self._rest[word >> 16:]
            if thing == mark:
                return got
            if (thing, word & 0xffff) == (1, 0):
                raise TropoError("Экран Тропо ответил ошибкой.")
            got.append((thing, word & 0xffff, data))

    def move(self, x: float, y: float) -> None:
        """Едем как человек: разгон, торможение и лёгкая дуга."""
        x0, y0, far = self.x, self.y, math.hypot(x - self.x, y - self.y)
        seconds = min(1.2, 0.35 + far / 900)
        self.tell("Move", "(ddi)", (x, y, int(seconds * 1000)))
        steps = max(2, int(seconds * 60))
        for i in range(1, steps + 1):
            t = i / steps
            t = t * t * (3 - 2 * t)
            self.x, self.y = x0 + (x - x0) * t, max(0.0, y0 + (y - y0) * t - math.sin(math.pi * t) * far * 0.1)
            self._send(self._fake, 9, struct.pack("ii", int(self.x * 256), int(self.y * 256)))
            time.sleep(seconds / steps)
        self._sync()

    def click(self, spot: Spot, around: list[Spot]) -> None:
        permit(spot, around)
        self.move(*spot.middle)
        self.tell("Click", None, None)
        for down in (1, 0):
            self._send(self._fake, 2, struct.pack("II", 0x110, down))
            time.sleep(0.08)
        self._sync()

    def write(self, spot: Spot, around: list[Spot], text: str) -> None:
        permit(spot, around, text)
        self.click(spot, around)
        for char in text:
            sign = ord(char) if ord(char) < 128 else 0x01000000 + ord(char)
            for down in (1, 0):
                self._send(self._fake, 12, struct.pack("II", sign, down))
                time.sleep(0.03)
        self._sync()


def _runtime(name: str) -> Path:
    return Path(os.environ.get("XDG_RUNTIME_DIR", "/nonexistent")) / name


def _eye(word: str):
    """Последнее, что сказал eye.qml: номер картинки или список окон."""
    try:
        lines = _runtime("tropo-desk/eye").read_text().splitlines()
    except OSError:
        return None
    return next((json.loads(x.partition(word)[2]) for x in reversed(lines) if word in x), None)


class Desk:
    """Экран на время одной сцены. Закончили или упали, и он закрыт вместе со всем, что на нём открыто."""

    def __enter__(self):
        import gi
        gi.require_version("Gio", "2.0")
        from gi.repository import Gio, GLib
        self.Gio, self.GLib = Gio, GLib
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        took = self.bus.call_sync("org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "RequestName",
                                  GLib.Variant("(su)", ("org.tropoklad.Hands", 4)), None, 0, 5000, None).unpack()[0]
        if took != 1:
            raise Skip("За столом уже идёт другая сцена.")
        free = int(re.search(r"MemAvailable:\s+(\d+)", Path("/proc/meminfo").read_text())[1]) // 1024
        if free < FREE:
            raise Skip("Свободной памяти мало, свой экран не открываю.")
        _runtime("tropo-desk/eye").unlink(missing_ok=True)       # от прошлого раза: номер картинки там уже чужой
        if not sh("systemctl", "--user", "restart", SCREEN + ".service", timeout=20).ok:
            raise Skip("Свой экран не открылся.")
        try:
            end = time.monotonic() + 20
            while not _eye("NODE "):
                if time.monotonic() > end:
                    raise Skip("Свой экран не ответил.")
                time.sleep(0.1)
            address, display = _runtime("tropo-desk/bus").read_text().split("\n")[:2]
            self.env = {"WAYLAND_DISPLAY": SCREEN, "DISPLAY": display, "DBUS_SESSION_BUS_ADDRESS": address,
                        "QT_LINUX_ACCESSIBILITY_ALWAYS_ON": "1", "QT_NO_XDG_DESKTOP_PORTAL": "1"}
            self.tell("Screen", "(u)", (_eye("NODE "),))
            self.mouse = Mouse(_runtime(SCREEN), self.tell)
        except OSError as e:
            self.__exit__()
            raise Skip("Свой экран не ответил.") from e
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *_):
        self.tell("Over", None, None)
        for unit in (TRIAL + ".scope", SCREEN + ".service"):     # по одному: из-за незапущенного не остановился бы и второй
            sh("systemctl", "--user", "stop", unit, timeout=20)

    def open(self, command: list[str]) -> subprocess.Popen:
        """Запускаем сами, а не через общую шину: по ней программа открылась бы на экране человека.

        setpriv: ни программа, ни то, что она запустит, не получит root и не вызовет человеку окно с паролем.
        """
        scope = ["systemd-run", "--user", "--scope", "--quiet", "--collect", "--unit=" + TRIAL, "-p", "MemoryMax=1500M", "--"]
        return subprocess.Popen([*scope, "setpriv", "--no-new-privs", *command], env=os.environ | self.env, cwd=Path.home(),
                                start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)

    def tell(self, word: str, kind: str | None, value) -> None:
        """Следопыту: где курсор и что говорю."""
        self.bus.emit_signal(None, "/org/tropoklad/Hands", "org.tropoklad.Hands", word,
                             self.GLib.Variant(kind, value) if kind else None)
        self.bus.flush_sync(None)

    def say(self, text: str) -> None:
        self.tell("Say", "(s)", (text,))

    def windows(self) -> list[dict]:
        return [w for w in _eye("WINDOWS ") or [] if w["box"][2] > 60 and w["box"][3] > 60]


def find(program: str) -> tuple[str, list[str]]:
    """Имя и команда программы из её ярлыка. Ищем по имени файла или по имени пакета."""
    if not re.fullmatch(r"[\w@.+-]{1,120}", program):
        raise Skip("Не понял, какую программу открыть.")
    files = [SHELF / f"{program}.desktop"]
    owned = sh("pacman", "-Qlq", program)
    if owned.ok:
        files += [Path(x) for x in owned.out.splitlines() if x.startswith(f"{SHELF}/") and x.endswith(".desktop")]
    for file in files:
        try:
            text = file.read_text().partition("\n[Desktop Action")[0]
        except OSError:
            continue
        rows = dict(re.findall(r"^([\w\[\]-]+)\s*=\s*(.*)$", text, re.M))
        if any(rows.get(k, "").lower() == "true" for k in ("NoDisplay", "Hidden", "Terminal")):
            continue
        try:
            command = [x.replace("%%", "%") for x in shlex.split(rows.get("Exec", "")) if not re.fullmatch("%[a-zA-Z]", x)]
        except ValueError:
            continue
        if command:
            name, kind = rows.get("Name[ru]") or rows.get("Name") or program, rows.get("GenericName[ru]", "")
            # «Калькулятор KCalc»: по одному английскому имени не понять, что это.
            return f"{kind} {name}" if kind and not re.search("[а-яё]", name, re.I) else name, command
    raise Skip("У программы нет окна, которое можно открыть.")


def tryable(program: str, command: list[str]) -> bool:
    return not {program, Path(command[0]).name} & DOWNLOADS


def try_out(program: str) -> str:
    """Открыть программу на своём экране, убедиться, что окно появилось, и закрыть. Ничего в ней не нажимаем."""
    name, command = find(program)
    if not tryable(program, command):
        raise Skip(f"{name} при первом запуске качает своё, сам не открываю.")
    if sh("pgrep", "-u", str(os.getuid()), "-x", Path(command[0]).name[:15]).ok:
        raise Skip(f"{name}: уже открыто у тебя.")
    with Desk() as desk:
        desk.say("Открываю")
        app = desk.open(command)
        end = time.monotonic() + WAIT
        while not desk.windows():
            if app.poll():                     # код 0 не ошибка: часть программ запускает окно и сама выходит
                raise TropoError(f"{name} не запускается.")
            if time.monotonic() > end:
                raise TropoError(f"{name}: окно не появилось.")
            time.sleep(0.2)
        time.sleep(1.5)                        # окно успевает нарисоваться, а падение сразу после запуска видно
        if not (rows := desk.windows()):
            raise TropoError(f"{name}: окно сразу закрылось.")
        x, y, w, h = rows[0]["box"]
        desk.say("Проверяю")
        for a, b in ((0.3, 0.3), (0.7, 0.45), (0.5, 0.65)):
            desk.mouse.move(min(x + w * a, SIZE[0] - 1), min(y + h * b, SIZE[1] - 1))
            time.sleep(0.4)
        desk.say("Работает")
        time.sleep(2)
        if not desk.windows():
            raise TropoError(f"{name}: окно открылось и пропало.")
    return f"Проверил: {name} запускается"
