"""Узел: берёт задания у центра, отдаёт их нейросети, возвращает ответы.

Команды те же три, что ждёт программа под Windows (windows/app/INode.cs): start, set_share, stop.
Нейросеть узлу дают снаружи: настоящая в brain.py, а здесь учебная, она отвечает заранее известным.
"""

from __future__ import annotations

import contextlib
import threading
import time
from collections.abc import Callable
from typing import Any

from .book import BEAT, MAX_WAIT, Refused
from .brain import Dead
from .link import Link, Offline

FAILS = 3    # столько заданий подряд не вышло: дело не в заданиях, а в этом компьютере


# Считает ответ: модель, вопрос и флажок «брось», который надо проверять по ходу дела.
Work = Callable[[str, str, threading.Event], str]


def known(model: str, prompt: str, drop: threading.Event) -> str:
    return f"Учебный ответ {model}: {prompt}"


class Node:
    def __init__(self, link: Link, models: list[str], work: Work = known, free: Callable[[], None] = lambda: None,
                 beat: float = BEAT) -> None:
        self._link, self._models, self._work, self._free, self._beat = link, models, work, free, beat
        self._share = 10
        self._session = ""
        self._off = threading.Event()
        self._off.set()
        self._drop = threading.Event()
        self.fails = 0
        self.note = "Выключен."
        self.earned = 0

    @property
    def on(self) -> bool:
        return not self._off.is_set()

    def start(self, share: int) -> None:
        """Войти и начать брать задания. Центр не отвечает или ключ не тот: исключение, остаёмся выключены."""
        if self.on:
            return
        self._share = share
        self._session = self._link("node/enter", share=share, models=self._models)["session"]
        self._off = threading.Event()    # у каждого включения свой, старый поток новый не оживит
        self.fails = 0
        self.note = "Жду заданий."
        threading.Thread(target=self._life, args=(self._session, self._off), daemon=True).start()

    def set_share(self, share: int) -> None:
        self._share = share    # центр узнает со следующим «я на месте», а темп меняется сразу

    def stop(self) -> None:
        """Перестать сразу. Связи с центром для этого не нужно: заданий без просьбы узла не бывает."""
        self._quit(self._session, self._off, "Выключен.")

    def _quit(self, session: str, off: threading.Event, note: str) -> None:
        """Выключиться: по просьбе человека или самому, когда дальше работать нельзя. Причина остаётся в note."""
        if off.is_set():
            return
        off.set()
        self._drop.set()
        self.note = note
        self._free()
        with contextlib.suppress(Offline, Refused):    # не дошло: центр заметит пропажу сам через минуту
            self._link("node/leave", timeout=3, session=session)

    def _life(self, session: str, off: threading.Event) -> None:
        pause = 1.0
        while not off.is_set():
            try:
                job = self._link("node/take", timeout=MAX_WAIT + 10, session=session, wait=MAX_WAIT)["job"]
                if pause > 1:
                    pause, self.note = 1.0, "Жду заданий."
                if job:
                    self._do(job, session, off)
            except Offline as e:
                self.note = str(e)
                off.wait(pause)
                pause = min(pause * 2, 10)
            except Refused as e:    # вход закрыли или ключ отобрали: сами заново не лезем
                self._quit(session, off, e.text)

    def _do(self, job: dict[str, Any], session: str, off: threading.Event) -> None:
        began = time.monotonic()
        drop = self._drop = threading.Event()
        if off.is_set():    # «стоп» нажали, пока заводили флажок
            return
        threading.Thread(target=self._beats, args=(session, job["lease"], drop), daemon=True).start()
        try:
            call, say = "node/answer", {"answer": self._work(job["model"], job["prompt"], drop)}
            self.fails = 0
        except Dead as e:    # задание ни при чём, уйдёт другому
            self._quit(session, off, str(e))
        except Exception as e:
            if not drop.is_set():
                self.note = f"Задание не вышло: {e}"
                self.fails += 1
            call, say = "node/decline", {}
        if not drop.is_set():
            self._say(call, job["lease"], say, off)
        drop.set()
        if self.fails >= FAILS:
            self._quit(session, off, f"{FAILS} задания подряд не вышли, раздача выключена. {self.note}")
        self._rest(began, time.monotonic() - began, session, off)

    def _beats(self, session: str, lease: str, drop: threading.Event) -> None:
        while not drop.wait(self._beat):
            try:
                if not self._link("node/beat", session=session, share=self._share, lease=lease)["go_on"]:
                    drop.set()
            except Refused:
                drop.set()
            except Offline:    # центр перезапускают: считаем дальше, ответ пригодится
                pass

    def _say(self, call: str, lease: str, say: dict[str, str], off: threading.Event) -> None:
        """Повторять, пока центр не скажет точно. Лишний повтор безвреден: баллы за выдачу начисляются один раз."""
        pause = 0.5
        while not off.is_set():
            try:
                self.earned += self._link(call, lease=lease, **say).get("points", 0)
                return
            except Offline:
                off.wait(pause)
                pause = min(pause * 2, 10)
            except Refused as e:
                self.note = e.text
                if e.code != "bad" or call == "node/decline":
                    return
                call, say = "node/decline", {}    # пустой или слишком длинный ответ: пусть попробует другой
                self.fails += 1

    def _rest(self, began: float, busy: float, session: str, off: threading.Event) -> None:
        """Доля это доля времени: при 10 % после минуты счёта девять минут отдыха."""
        told = time.monotonic()
        while (left := began + busy * 100 / self._share - time.monotonic()) > 0 and not off.wait(min(left, 1)):
            if time.monotonic() - told >= self._beat:
                told = time.monotonic()
                with contextlib.suppress(Offline):
                    self._link("node/beat", session=session, share=self._share)
