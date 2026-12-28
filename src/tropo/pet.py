"""Следопыт за столом: чем Тропо занят прямо сейчас. Только то, что есть в системе, без прав root и без сети."""
import fcntl
import json
import os
import re
import sqlite3
import time
from datetime import date
from pathlib import Path

from . import journal
from .base import TropoError, lazy, load_config, sh

# Малыш спрашивает каждые несколько секунд, а нужно ему обычно только последнее поручение.
actions, hands, pantry, post = map(lazy, ("actions", "hands", "pantry", "post"))

JOY = 5 * 60                                   # столько радуется удаче
LONG = 90


def _short(text: str) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= LONG else text[:LONG - 1].rstrip() + "…"


def _talk() -> tuple[str, str] | None:
    """Разговор в окне «Тропо», если он идёт прямо сейчас."""
    folder = Path(os.environ.get("XDG_RUNTIME_DIR", "/nonexistent")) / "tropo-window"
    try:
        with (folder / "lock").open() as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return None                    # замок свободен, значит разговора нет
            except BlockingIOError:
                pass
        # Нужна только последняя реплика. Строки хода загрузки могут идти часами.
        last = {}
        with (folder / "out").open() as stream:
            for line in stream:
                for part in line.splitlines():
                    if part.startswith("{"):
                        row = json.loads(part)
                        if "over" in row or row.get("ask") or row.get("say"):
                            last = row
    except (OSError, ValueError):
        return None
    if "over" in last:
        return None
    if last.get("ask"):
        return "ask", _short(last["ask"])
    return "work", _short(last.get("say", "Думаю"))


def _placed(steps: list) -> tuple[str, str]:
    """Последняя поставленная программа с окном: как её назвать и что открыть для пробы."""
    for package in (a["package"] for name, a in reversed(steps) if name == "install_package"):
        try:
            name, command = hands.find(package)
        except TropoError:
            continue
        if not name[1:2].isupper():            # «инженерный калькулятор KCalc», но «VLC» не трогаем
            name = name[:1].lower() + name[1:] if " " in name else name
        return name, package if hands.tryable(package, command) else ""
    return "", ""


def _made(steps: list) -> str:
    """Что сделано, а не что просили: «Готово: принтер не печатает» читается наоборот."""
    try:
        said = "; ".join(actions.describe(name, args, tech=False) for name, args in steps)
    except KeyError:                           # действие из прошлой версии
        said = ""
    return f"Готово: {said}" if said else "Готово"


def _joy(now: float) -> dict | None:
    """В журнале есть только начало изменения, а конец видно по времени самого журнала."""
    try:
        row = next(iter(journal.recent(1)), None)
        ended = journal.DB.stat().st_mtime
    except (sqlite3.Error, OSError):
        return None
    if not row or row["status"] != "done" or now - row["at"] > 2 * 3600 or not now - ended < JOY:
        return None
    steps = json.loads(row["steps"])
    name, package = _placed(steps)
    return {"state": "happy", "text": _short("Поставил: " + name if name else _made(steps)), "until": ended + JOY,
            "id": row["id"], "open": package}


def _hunger() -> str:
    """Почему пора искать ключ. Сказать прямо и без упрёков."""
    rows = pantry.summary()["services"]
    if not pantry.needs_replacement(rows):
        return ""
    days = [(date.fromisoformat(r["expires"]) - date.today()).days
            for r in rows if r["state"] == pantry.LIVE and r.get("expires")]
    if days and min(days) >= 0:
        left = min(days)
        return "Ключ работает последний день" if not left else f"Ключу осталось дней: {left}"
    if any(r["state"] == pantry.LIVE for r in rows):
        return "Ключ часто отдыхает, пригодится второй"
    return "Ключ отдыхает" if any(r["state"] == pantry.REST for r in rows) else "Рабочего ключа нет"


def now() -> dict:
    """state: work, ask, happy, hungry или sleep. until: когда ответ устареет сам. open: что поставили, id: каким изменением."""
    if talk := _talk():
        return {"state": talk[0], "text": talk[1], "until": None}
    tasks = post.mine()
    for state, word in (("work", "работает"), ("ask", "ждёт тебя")):
        for row in tasks:
            if row["state"] == word:
                return {"state": state, "text": _short(row["request"]), "until": None}
    if joy := _joy(time.time()):
        return joy
    if text := _hunger():
        return {"state": "hungry", "text": text, "until": None}
    night = sum(row["state"] == "ждёт ночи" for row in tasks)
    if night:
        clock = load_config()["agent"]["night_time"]
        return {"state": "sleep", "text": f"На ночь отложено: {night}, начну в {clock}", "until": None}
    if tasks and re.match("не вышло|сбой", tasks[0]["state"]):
        return {"state": "sleep", "text": _short("Не вышло: " + tasks[0]["request"]), "until": None}
    return {"state": "sleep", "text": "Поручений нет", "until": None}


ON = """if (!desktops().some(d => d.widgets("org.tropoklad.pet").length)) {
    const d = desktops()[0], s = screenGeometry(d.screen), p = Math.max(3, Math.min(5, Math.floor(s.height / 270)));
    d.addWidget("org.tropoklad.pet", s.width - 128 * p - 56, s.height - 112 - 72 * p, 128 * p + 16, 72 * p + 16);
}"""
OFF = 'desktops().forEach(d => d.widgets("org.tropoklad.pet").forEach(w => w.remove()))'


def place(on: bool) -> str:
    if not sh("busctl", "--user", "call", "org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell", "evaluateScript", "s",
              ON if on else OFF).ok:
        raise TropoError("Рабочий стол не ответил. Набери это в терминале на своём рабочем столе, без sudo.")
    return "Тропо на столе." if on else "Тропо ушёл со стола. Вернуть: tropo pet on"
