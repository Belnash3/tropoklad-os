"""Лента клуба: находки автора канала по личному ключу, с датой ручной проверки, если она была.

Ключ лежит в /var/lib/tropo/keys/club.key и доступен только root. За лентой ходит отдельная служба
tropo-club под своим пользователем: служба находок видит готовый список, но не ключ.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import urllib.error
from pathlib import Path

from . import keys
from .base import CLUB, ETC, TropoError, sh, write_atomic
from .finds import fetch, note_state

KEY = keys.HOME / "club.key"
URL = ETC / "club.url"
LIST = CLUB / "finds.jsonl"
STATE = CLUB / "state.json"
# Сервер ключ не принял. Списка клуба после этого на компьютере нет.
REFUSED = {"denied": "Ключ клуба больше не действует. Новый бери в клубе, старый убери: tropo club off",
           "other": "Этот ключ работает на другом компьютере. Отвяжи его там же, где брал, или возьми новый."}


def clean_key(raw: str) -> str:
    key = raw.strip().upper()
    if not re.fullmatch(r"TK(-[A-Z2-7]{4}){4}", key):
        raise TropoError("Ключ выглядит так: TK-XXXX-XXXX-XXXX-XXXX. Скопируй его целиком.")
    return key


def address() -> str:
    lines = URL.read_text().splitlines() if URL.exists() else []
    return next((s for s in (x.partition("#")[0].strip() for x in lines) if s), "")


def pull() -> str:
    """Забрать ленту. Это делает служба. Неудача не ошибка службы: иначе агент начнёт её чинить."""
    key, _, machine = (Path(os.environ["CREDENTIALS_DIRECTORY"]) / "key").read_text().strip().partition("\n")
    try:
        text = fetch(address(), key, machine)
        write_atomic(LIST, text)
        state = "ok"
    except urllib.error.HTTPError as e:
        state = {401: "denied", 403: "denied", 409: "other"}.get(e.code, "offline")
    except (OSError, TropoError):
        state = "offline"
    if state in REFUSED:
        LIST.unlink(missing_ok=True)
    note_state(STATE, state)
    return state


def state() -> str:
    """ok, offline, слово из REFUSED или пусто, если за лентой ещё не ходили."""
    try:
        return str(json.loads(STATE.read_text())["state"])
    except (OSError, ValueError, KeyError, TypeError):
        return ""


def _machine() -> str:
    """Имя этого компьютера для сервера: случайное число, а не номер железа. Ключ работает только с ним.

    Живёт отдельно от ключа: отключил клуб и подключил снова, компьютер для сервера тот же.
    """
    path = keys.HOME / "machine"
    if not path.exists():
        keys.HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
        keys.secret(path, secrets.token_hex(16))
    return path.read_text().strip()


def adopt() -> None:
    """После обновления: у ключа, подключённого раньше, ещё нет строки с именем компьютера."""
    if KEY.exists() and len(key := KEY.read_text().split()) == 1:
        keys.save(KEY, f"{key[0]}\n{_machine()}\n")


def connect(raw: str) -> str:
    """Сохранить ключ, если сервер его принял. Возвращает, что сказать человеку."""
    key = clean_key(raw)
    if not address():
        raise TropoError("Лента клуба ещё не открыта. Обнови систему позже: sudo pacman -Syu")
    keys.save(KEY, f"{key}\n{_machine()}\n")
    STATE.unlink(missing_ok=True)
    r = sh("systemctl", "restart", "tropo-club.service", timeout=120)
    got = state()
    if got in REFUSED:
        keys.save(KEY, None)
        raise TropoError(REFUSED[got] if got == "other" else "Ключ не подошёл. Проверь его или возьми новый в клубе.")
    if not r.ok or got != "ok":
        return "Ключ сохранён, но сервер сейчас не отвечает. Система попробует сама через пять минут."
    sh("systemctl", "restart", "--no-block", "tropo-finds.service")
    return "Клуб подключён. Находки появятся на рабочем столе через минуту."


def forget() -> str:
    was = KEY.exists()
    keys.save(KEY, None)
    LIST.unlink(missing_ok=True)
    STATE.unlink(missing_ok=True)
    if not was:
        return "Клуб и так не подключён."
    return "Ключ удалён. Находки клуба исчезнут из списка за несколько минут. " + keys.WARNING
