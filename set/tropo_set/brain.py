"""Местная нейросеть для узла: Ollama на этом же компьютере.

Чужое задание доходит до неё только текстом вопроса. Ни файлов, ни инструментов, ни команд у неё в этот момент нет,
поэтому вопрос, который просит что-то открыть или запустить, остаётся просто вопросом.
"""

from __future__ import annotations

import contextlib
import http.client
import json
import socket
import threading
from typing import Any

from .book import LONGEST

HOST, PORT = "127.0.0.1", 11434
ANSWER = 2048         # длиннее ответ не пишем, в словах это примерно тысяча
IDLE = "1m"           # столько без дела, и модель уходит из памяти видеокарты сама


class Dead(Exception):
    """Нейросеть не отвечает совсем. Другое задание тоже не выйдет, узлу пора выключаться."""


class Ollama:
    def __init__(self, port: int = PORT) -> None:
        self._port = port
        self._loaded: set[str] = set()    # что держим в памяти мы, а не хозяин компьютера

    def models(self, prices: dict[str, int]) -> list[str]:
        """Что из списка сети здесь уже скачано. Сами ничего не качаем."""
        have = {m["name"] for m in self._call("GET", "/api/tags", None, 10)["models"]}
        fit = [m for m in prices if m in have]
        if not fit:
            small = min(prices, key=prices.__getitem__)
            raise Dead(f"Ни одной модели из списка сети здесь нет. Скачай любую, например: ollama pull {small}")
        return fit

    def __call__(self, model: str, prompt: str, drop: threading.Event) -> str:
        """Посчитать ответ. Подняли drop: бросить сразу, видеокарта освобождается."""
        self._loaded.add(model)
        got = self._call("POST", "/api/chat", {
            "model": model, "messages": [{"role": "user", "content": prompt}],
            "stream": False, "think": False, "keep_alive": IDLE,
            "truncate": False, "shift": False,    # не влезло: честный отказ, а не ответ на обрезанный вопрос
            "options": {"num_ctx": 8192 if len(prompt) < 12_000 else 24_576, "num_predict": ANSWER}}, LONGEST, drop)
        return str(got["message"]["content"])

    def free(self) -> None:
        """Выгрузить из памяти то, что загружали."""
        while self._loaded:
            with contextlib.suppress(Exception):    # уже выключена, значит, и память свободна
                self._call("POST", "/api/generate", {"model": self._loaded.pop(), "keep_alive": 0}, 5)

    def _call(self, method: str, path: str, body: Any, timeout: float, drop: threading.Event | None = None) -> Any:
        con = http.client.HTTPConnection(HOST, self._port, timeout=timeout)
        try:
            con.request(method, path, body and json.dumps(body).encode(), {"Content-Type": "application/json"})
            if drop:
                threading.Thread(target=_hang_up, args=(con.sock, drop), daemon=True).start()
            r = con.getresponse()
            got = json.loads(r.read())
        except ConnectionRefusedError as e:
            raise Dead("Нейросеть не отвечает. Запусти Ollama и включи снова.") from e
        finally:
            con.close()
        if r.status != 200:
            raise RuntimeError(f"нейросеть отказала: {str(got.get('error', r.status))[:200]}")
        return got


def _hang_up(sock: socket.socket, drop: threading.Event) -> None:
    """Ollama бросает считать, когда тот, кто спросил, положил трубку."""
    drop.wait()
    with contextlib.suppress(OSError):    # ответ уже получен, трубка лежит
        sock.shutdown(socket.SHUT_RDWR)
