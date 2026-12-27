"""Голос: зажал клавишу, сказал, отпустил. Слова видны на экране и уходят в окно «Тропо» обычной просьбой.

Микрофон открыт только пока зажата клавиша, это показывает и сама Plasma значком на панели. Звук живёт в памяти этой службы:
на диск не пишется и никуда не уходит, распознаёт программа на этом же компьютере. Меняет систему по-прежнему только
tropo do, и только после «Сделать».
"""
import array
import math
import os
import re
import signal
import struct
import subprocess
import threading
import time
from pathlib import Path

from . import names
from .base import TropoError, sh

MODEL = Path("/usr/share/tropo-voice/model.bin")        # отдельный пакет: без него службы нет вовсе
WINDOW = "/usr/lib/tropo/window"
SERVICE = "tropo-voice.service"
RATE = 16000
LONGEST = 15                                   # секунд. Дольше просьбы не бывают
HEARS = 768                                    # сколько модель слушает: 1500 это 30 секунд. Вдвое меньше, вдвое быстрее
SHORTEST = 0.4
TAIL = 0.25                                    # палец отпускают чуть раньше, чем договорят
QUIET = 90                                     # громкость самого громкого куска, ниже это тишина
FREE = 900                                     # МБ, модель берёт 540: если свободно меньше, не начинаем
PATIENCE = 20                                  # столько секунд ждём распознавание
SLOW = 8                                       # дольше: честно говорим, что компьютер слабый
KEY = 0x10000000 | ord("H")                    # Win+H, как диктовка в Windows. Меняется в «Параметрах системы»
ACTION = ["tropo-voice", "hold", "Тропо", "Говорить с Тропо, пока зажато"]
# С этой подсказкой ошибок в просьбах почти вдвое меньше: модель знает, как пишутся названия.
HINT = "Поставь Steam и KCalc. Обнови систему. Почини звук, Wi-Fi и Bluetooth. Открой Telegram, Discord, Firefox."
# Whisper учили на субтитрах: в тишине и шуме он «слышит» их концовки.
GHOST = re.compile(r"субтитры (сдел|дел|созд|подогн|предост|от )|редактор субтитров|корректор [а-я]\.|продолжение следует|"
                   r"спасибо за (просмотр|внимание)|подписывайтесь|dimatorzok|amara\.org|thanks for watching", re.I)


class Deaf(TropoError):
    """Просьбы не вышло. Текст говорит человеку, почему."""


def wav(sound: bytes) -> bytes:
    return (b"RIFF" + struct.pack("<I", 36 + len(sound)) + b"WAVEfmt " + struct.pack("<IHHIIHH", 16, 1, 1, RATE, RATE * 2, 2, 16)
            + b"data" + struct.pack("<I", len(sound)) + sound)


def loudness(sound: bytes) -> float:
    """Громкость самого громкого куска в 30 мс. Постоянный сдвиг дешёвых микрофонов вычитаем."""
    data = array.array("h", sound[:len(sound) // 2 * 2])
    step, top = RATE * 30 // 1000, 0.0
    for i in range(0, len(data) - step + 1, step):
        part = data[i:i + step]
        middle = sum(part) / step
        top = max(top, math.sqrt(sum((x - middle) ** 2 for x in part) / step))
    return top


def clean(text: str) -> str:
    """Только слова человека: без пометок вроде [музыка] и без чужих титров."""
    text = re.sub(r"\[[^\]]*\]|\([^)]*\)|\*[^*]*\*|<[^>]*>|[♪♫]", " ", text)
    text = " ".join(text.split())
    if ghost := GHOST.search(text):            # титры всегда в конце: режем с начала их предложения
        text = text[:max(text.rfind(x, 0, ghost.start()) for x in ".!?…") + 1]
    text = text.strip(" -–—,")
    if not re.search(r"\w{2}", text):
        return ""
    return "".join(x for x in text if x.isprintable())[:500]


def free_memory() -> int:
    found = re.search(r"MemAvailable:\s+(\d+)", Path("/proc/meminfo").read_text())
    return int(found[1]) // 1024 if found else 0


class Ear:
    """Одна просьба: от нажатия до слов. Распознаватель запускаем сразу, он читает модель, пока человек говорит."""

    def __init__(self) -> None:
        if free_memory() < FREE:
            raise Deaf("Мало памяти, чтобы разобрать голос. Закрой что-нибудь тяжёлое или напиши словами.")
        self.sound = bytearray()
        threads = str(max(1, min(4, os.cpu_count() or 1)))
        # Звук из канала (-f -) выключает у whisper-cli и ответ, пока не назвать файл вывода. Самого файла он не создаёт.
        self._mind = subprocess.Popen(
            ["whisper-cli", "-m", str(MODEL), "-l", "ru", "-t", threads, "-ac", str(HEARS), "-ng", "-nt", "-np", "-sns",
             "--prompt", HINT, "-of", "none", "-f", "-"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        try:
            self._mic = subprocess.Popen(
                ["pw-record", "--raw", "--rate", str(RATE), "--channels", "1", "--format", "s16", "--latency", "50ms",
                 "--media-role", "Communication", "-P", '{ application.name = "Тропо" node.name = "tropo-voice" }', "-"],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        except OSError:
            self._mind.kill()
            raise
        self._reader = threading.Thread(target=self._read, daemon=True)
        self._reader.start()

    def _read(self) -> None:
        while part := self._mic.stdout.read1(65536):
            self.sound += part
            if len(self.sound) > (LONGEST + 1) * RATE * 2:
                break

    def close(self) -> None:
        """Микрофон закрываем первым и дожидаемся: с этой секунды нас никто не слышит."""
        self._mic.send_signal(signal.SIGINT)
        try:
            self._mic.wait(1)
        except subprocess.TimeoutExpired:
            self._mic.kill()
            self._mic.wait()
        self._reader.join(1)

    def drop(self) -> None:
        self.close()
        self._mind.kill()
        self._mind.wait()
        self.sound.clear()

    def words(self) -> str:
        sound = bytes(self.sound)
        self.sound.clear()
        try:
            if not sound:
                raise Deaf("Не нашёл микрофон. Проверь, что он подключён и выбран в настройках звука.")
            if len(sound) < SHORTEST * RATE * 2:
                raise Deaf("Держи клавишу, пока говоришь.")
            if loudness(sound) < QUIET:
                raise Deaf("Ничего не слышно. Проверь, не выключен ли микрофон.")
            try:
                said, _ = self._mind.communicate(wav(sound), timeout=PATIENCE)
            except BrokenPipeError:
                raise Deaf("Распознавание не сработало. Напиши словами.") from None
            except subprocess.TimeoutExpired:
                raise Deaf("Компьютер не успевает разобрать голос. Напиши словами.") from None
            if self._mind.returncode:
                raise Deaf("Распознавание не сработало. Напиши словами.")
        finally:
            if self._mind.poll() is None:
                self._mind.kill()
                self._mind.wait()
        if text := clean(said.decode(errors="replace")):
            return names.fix(text)
        raise Deaf("Не разобрал. Скажи ещё раз, чуть громче.")


def hand_over(text: str, folder: Path) -> None:
    """Просьбу кладём в личную папку окна, а не в команду: команды видны всем программам."""
    folder.mkdir(mode=0o700, exist_ok=True)
    fresh = folder / "said.new"
    fresh.unlink(missing_ok=True)
    with os.fdopen(os.open(fresh, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as file:
        file.write(text + "\n")
    fresh.replace(folder / "said")


class Voice:
    """Служба: ждёт клавишу. Пока её не нажали, не делает ничего и микрофон не открывает."""

    def __init__(self) -> None:
        from gi.repository import Gio, GLib
        self.gio, self.glib = Gio, GLib
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION)
        Gio.bus_own_name_on_connection(self.bus, "org.tropoklad.Voice", Gio.BusNameOwnerFlags.NONE, None, None)
        self.loop = GLib.MainLoop()
        self.folder = Path(os.environ["XDG_RUNTIME_DIR"]) / "tropo-window"
        self.ear: Ear | None = None
        self.turn = 0                          # номер нажатия: запоздалые таймеры прошлых не трогают новое
        self.thinking = False

    def _keys(self, method: str, args, answer: str | None = None):
        return self.bus.call_sync("org.kde.kglobalaccel", "/kglobalaccel", "org.kde.KGlobalAccel", method, args,
                                  self.glib.VariantType(answer) if answer else None, self.gio.DBusCallFlags.NONE, 10000)

    def _bind(self) -> None:
        v, flat = self.glib.Variant, [([KEY, 0, 0, 0],)]
        self._keys("doRegister", v("(as)", (ACTION,)))
        self._keys("setShortcutKeys", v("(asa(ai)u)", (ACTION, flat, 8)))                      # клавиша по умолчанию
        got = self._keys("setShortcutKeys", v("(asa(ai)u)", (ACTION, flat, 2)), "(a(ai))")     # выбор человека главнее
        if not any(keys[0] for (keys,) in got.unpack()[0] if keys):
            print("Клавиша для голоса не назначена: занята или снята человеком. Параметры системы, «Комбинации клавиш», «Тропо».")
        path = self._keys("getComponent", v("(s)", (ACTION[0],)), "(o)").unpack()[0]
        self.bus.signal_subscribe("org.kde.kglobalaccel", "org.kde.kglobalaccel.Component", None, path, None,
                                  self.gio.DBusSignalFlags.NONE, self._signal)

    def _signal(self, _bus, _sender, _path, _interface, name, args) -> None:
        """У одного нажатия в разных версиях KDE разные имена, бывают и оба сразу: второе ничего не меняет."""
        if ACTION[1] in args.unpack()[:2]:
            if name in ("pressed", "globalShortcutPressed"):
                self.press()
            elif name in ("released", "globalShortcutReleased"):
                self.release()

    def tell(self, name: str, text: str | None = None) -> None:
        """Now: что показать Тропо на столе, пусто: разговор кончился. Heard: просьба готова, её ждёт окно."""
        self.bus.emit_signal(None, "/org/tropoklad/Voice", "org.tropoklad.Voice", name,
                             None if text is None else self.glib.Variant("(s)", (text,)))

    def show(self, icon: str, text: str) -> None:
        self.bus.call("org.kde.plasmashell", "/org/kde/osdService", "org.kde.osdService", "showText",
                      self.glib.Variant("(ss)", (icon, text)), None, self.gio.DBusCallFlags.NO_AUTO_START, 2000, None, None)

    def press(self) -> None:
        if self.ear:
            return
        if self.thinking:
            self.show("tropo", "Ещё разбираю прошлую просьбу")
            return
        try:
            self.ear = Ear()
        except (Deaf, OSError) as e:
            self.show("microphone-sensitivity-muted", str(e) if isinstance(e, Deaf) else "Голос установлен не целиком.")
            return
        self.turn += 1
        turn = self.turn
        self.tell("Now", "Слушаю")
        self._listening(turn)
        self.glib.timeout_add(1200, self._listening, turn)       # подпись гаснет сама, а человек всё говорит
        self.glib.timeout_add(LONGEST * 1000, self._late, turn)

    def _listening(self, turn: int) -> bool:
        if not self.ear or turn != self.turn:
            return False
        self.show("audio-input-microphone", "Слушаю, пока держишь")
        return True

    def _late(self, turn: int) -> bool:
        if turn == self.turn:                  # отпускание могло потеряться: экран заблокировали
            self._stop(turn)
        return False

    def release(self) -> None:
        if self.ear:
            self.glib.timeout_add(int(TAIL * 1000), self._stop, self.turn)

    def _stop(self, turn: int) -> bool:
        if self.ear and turn == self.turn:
            ear, self.ear, self.thinking = self.ear, None, True
            threading.Thread(target=self._think, args=(ear,), daemon=True).start()
        return False

    def _think(self, ear: Ear) -> None:
        began = time.monotonic()
        try:
            ear.close()
            self.show("tropo", "Разбираю")
            self.tell("Now", "Разбираю")
            text = ear.words()
            spent = time.monotonic() - began
            hand_over(text, self.folder)
            self.tell("Heard")
            self.tell("Now", text)
            self.show("tropo", text if spent < SLOW else f"{text}\nРазбирал {spent:.0f} с, компьютер слабый: писать быстрее")
            time.sleep(1)
            if (self.folder / "said").exists():        # открытое окно забрало бы просьбу сразу
                subprocess.run([WINDOW, "open"], check=False, timeout=20)
        except Deaf as e:
            self.show("microphone-sensitivity-muted", str(e))
        except (OSError, subprocess.SubprocessError) as e:
            print(type(e).__name__, e)
            self.show("microphone-sensitivity-muted", "Голос не сработал. Напиши словами.")
        finally:
            self.thinking = False
            self.tell("Now", "")

    def _quit(self) -> bool:
        if self.ear:
            self.ear.drop()
            self.ear = None
        self._keys("setInactive", self.glib.Variant("(as)", (ACTION,)))
        self.loop.quit()
        return False

    def run(self) -> None:
        self._bind()
        for number in (signal.SIGTERM, signal.SIGINT):
            self.glib.unix_signal_add(self.glib.PRIORITY_DEFAULT, number, self._quit)
        self.loop.run()


def state() -> str:
    if not MODEL.exists():
        return "Голос не установлен."
    if not sh("systemctl", "--user", "is-active", SERVICE).ok:
        return "Голос выключен. Включить: tropo voice on"
    return ("Голос включён: зажми Win+H, скажи и отпусти. Микрофон открыт, только пока держишь клавишу. "
            "Звук разбирает этот компьютер, наружу он не уходит.")


def switch(on: bool) -> str:
    if on and not MODEL.exists():
        raise TropoError("Голос не установлен.")
    if not sh("systemctl", "--user", *(("unmask",) if on else ("mask", "--now")), SERVICE).ok:
        raise TropoError("Не вышло. Набери это в терминале на своём рабочем столе, без sudo.")
    if on and not sh("systemctl", "--user", "start", SERVICE).ok:
        raise TropoError("Голос не запустился. Подробности: journalctl --user -u tropo-voice")
    return "Голос включён. Зажми Win+H, скажи и отпусти." if on else "Голос выключен, клавиша свободна. Вернуть: tropo voice on"
