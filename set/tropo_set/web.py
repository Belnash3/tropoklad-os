"""Центр по HTTP: разобрать запрос, проверить ключ, позвать книгу. Правил здесь нет, они в book.py.

Сам по себе слушает только этот компьютер. Для других компьютеров в своей сети нужен сертификат, и тогда всё шифруется.
В открытый интернет не выставляется: к такому он не готов.
"""

from __future__ import annotations

import contextlib
import ipaddress
import json
import os
import socket
import ssl
import sys
import threading
import traceback
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .book import Book, Refused
from .link import PORT, local

HOST = "127.0.0.1"
MAX_BODY = 1_000_000
MAX_LINES = 500    # столько соединений сразу, остальным отказ

MISSING = object()


class Body(dict):
    """Тело запроса. Поле не того вида это отказ, а не падение."""

    def want(self, name: str, kind: type, default: Any = MISSING) -> Any:
        got = self.get(name, default)
        if got is MISSING:
            raise Refused("bad", f"В запросе нет поля {name}.", 400)
        if got is not default and (not isinstance(got, kind) or (kind is int and isinstance(got, bool))):
            raise Refused("bad", f"Поле {name} не того вида.", 400)
        if isinstance(got, int) and abs(got) > 2**53:
            raise Refused("bad", f"Число в поле {name} слишком большое.", 400)
        if isinstance(got, str) and not got.isascii():
            try:
                got.encode()
            except UnicodeEncodeError as e:    # половинка смайлика: в базу такое не записать
                raise Refused("bad", f"В поле {name} испорченный текст.", 400) from e
        return got


def enter(book: Book, node: int, b: Body) -> dict[str, Any]:
    models = b.want("models", list)
    if not all(isinstance(m, str) for m in models):
        raise Refused("bad", "Поле models это список названий.", 400)
    return book.enter(node, b.want("share", int), models)


def take(book: Book, node: int, b: Body) -> dict[str, Any]:
    return {"job": book.take(node, b.want("session", str), b.want("wait", int, 0))}


def beat(book: Book, node: int, b: Body) -> dict[str, Any]:
    return {"go_on": book.beat(node, b.want("session", str), b.want("share", int), b.want("lease", str, None))}


def answer(book: Book, node: int, b: Body) -> dict[str, Any]:
    return {"points": book.answer(node, b.want("lease", str), b.want("answer", str))}


def decline(book: Book, node: int, b: Body) -> dict[str, Any]:
    book.decline(node, b.want("lease", str))
    return {}


def leave(book: Book, node: int, b: Body) -> dict[str, Any]:
    book.leave(node, b.want("session", str))
    return {}


def ask(book: Book, person: int, b: Body) -> dict[str, Any]:
    return book.ask(person, b.want("ask", str), b.want("model", str), b.want("prompt", str), b.want("own", bool, False))


def job(book: Book, person: int, b: Body) -> dict[str, Any]:
    return book.job(person, b.want("id", int), b.want("wait", int, 0))


def cancel(book: Book, person: int, b: Body) -> dict[str, Any]:
    book.cancel(person, b.want("id", int))
    return {}


# Чей ключ нужен и что сделать. Ключ компьютера не подходит к вызовам человека, и наоборот.
CALLS: dict[str, tuple[Callable[[Book, str], int], Callable[[Book, int, Body], dict[str, Any]]]] = {
    "/v1/node/enter": (Book.node, enter),
    "/v1/node/take": (Book.node, take),
    "/v1/node/beat": (Book.node, beat),
    "/v1/node/answer": (Book.node, answer),
    "/v1/node/decline": (Book.node, decline),
    "/v1/node/leave": (Book.node, leave),
    "/v1/me": (Book.person, lambda book, who, _: book.me(who)),
    "/v1/me/node": (Book.person, lambda book, who, b: book.add_node(who, b.want("name", str))),
    "/v1/ask": (Book.person, ask),
    "/v1/ask/look": (Book.person, job),
    "/v1/ask/cancel": (Book.person, cancel),
}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 60    # молчащее соединение закрываем
    server: Centre

    def do_GET(self) -> None:
        if urlsplit(self.path).path == "/v1/models":
            self._reply(200, {"models": self.server.book.prices})
        else:
            self._reply(404, {"error": "no_call", "text": "Такого вызова нет."})

    def do_POST(self) -> None:
        try:
            body = self._body()
            call = CALLS.get(self.path)
            if call is None:
                raise Refused("no_call", "Такого вызова нет.", 404)
            who, act = call
            key = self.headers.get("Authorization", "").removeprefix("Bearer ").strip()
            self._reply(200, act(self.server.book, who(self.server.book, key), body))
        except Refused as e:
            self._reply(e.status, {"error": e.code, "text": e.text})
        except OSError:    # связь оборвалась
            self.close_connection = True
        except Exception:
            if self.server.closing.is_set():
                self.close_connection = True
                return
            traceback.print_exc()
            self._reply(500, {"error": "centre", "text": "В центре ошибка. Повтори запрос чуть позже."})

    def _body(self) -> Body:
        size = self.headers.get("Content-Length", "")
        if not size.isdecimal() or int(size) > MAX_BODY:
            self.close_connection = True    # тело не прочитано, следующий запрос из этого соединения не разобрать
            raise Refused("bad", f"Нужен заголовок Content-Length, не больше {MAX_BODY} байт.", 413 if size else 411)
        try:
            got = json.loads(self.rfile.read(int(size)) or b"{}")
        except (ValueError, RecursionError) as e:
            raise Refused("bad", "Тело запроса не JSON.", 400) from e
        if not isinstance(got, dict):
            raise Refused("bad", "Тело запроса должно быть объектом JSON.", 400)
        return Body(got)

    def _reply(self, status: int, body: dict[str, Any]) -> None:
        data = json.dumps(body, ensure_ascii=False).encode()
        # Узел мог уже отключиться. Если он не получил задание, оно вернётся в очередь само.
        with contextlib.suppress(OSError):
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            if self.close_connection:
                self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(data)

    def log_message(self, *_: Any) -> None:
        """Кто и когда спрашивал, не записываем."""


class Centre(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 128
    allow_reuse_address = os.name != "nt"    # на Windows это разрешило бы второй центр на том же порту

    def __init__(self, book: Book, port: int = PORT, host: str = HOST, pem: Path | None = None) -> None:
        if not local(host):
            _own_network(host)
            if pem is None:
                raise Refused("pem", "Без сертификата центр слушает только свой компьютер.")
        self._tls = None
        if pem:
            self._tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            self._tls.minimum_version = ssl.TLSVersion.TLSv1_2
            self._tls.load_cert_chain(pem)
        super().__init__((host, port), Handler)
        self.book = book
        self.closing = threading.Event()
        book.wake()
        threading.Thread(target=self._sweep, daemon=True).start()

    @property
    def port(self) -> int:
        return int(self.server_address[1])

    def _sweep(self) -> None:
        while not self.closing.wait(1):
            try:
                self.book.sweep()
            except Exception:    # например, кончился диск; обход нужен и после этого
                traceback.print_exc()

    def verify_request(self, *_: Any) -> bool:
        return threading.active_count() < MAX_LINES

    def finish_request(self, request: socket.socket, client_address: Any) -> None:    # это уже поток одного соединения
        if self._tls is None:
            return super().finish_request(request, client_address)
        request.settimeout(10)
        with self._tls.wrap_socket(request, server_side=True) as safe:
            return super().finish_request(safe, client_address)

    def handle_error(self, request: Any, client_address: Any) -> None:
        if not isinstance(sys.exception(), OSError):    # оборвалась связь или постучались без шифрования
            traceback.print_exc()

    def server_close(self) -> None:
        self.closing.set()
        super().server_close()


def _own_network(host: str) -> None:
    try:
        ip = ipaddress.IPv4Address(host)
    except ValueError as e:
        raise Refused("host", "Нужен адрес этого компьютера в домашней сети, например 192.168.1.5.") from e
    if ip.is_global or ip.is_unspecified or ip.is_multicast:
        raise Refused("host", f"{host} это не адрес домашней сети. В открытый интернет центр не выставляем.")
