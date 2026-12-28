"""Местный вход в Кладовую для программ человека."""

import hmac
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from datetime import date
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from . import codex, keys, oblako, pantry
from .base import TropoError, load_config, sh

HOST = "127.0.0.1"
PORT = 17841
ADDRESS = f"http://{HOST}:{PORT}/v1"
UNIT = "tropo-gate.service"
HOME = pantry.GATE_HOME
LOCAL = keys.LOCAL
MAX_BODY = 1024 * 1024
DAILY = 200_000
ANSWER = 4000                                 # программа не назвала предел: код и длинный текст должны влезть


def today():
    return date.today().isoformat()


def usage(path):
    try:
        data = pantry.gate_data(path)
    except FileNotFoundError:
        return 0
    return int(data["tokens"]) if data["day"] == today() else 0


def status():
    try:
        spent = usage(HOME / "usage.json")
    except (OSError, ValueError, TypeError, KeyError, RecursionError, OverflowError):
        spent = None
    return {"active": sh("systemctl", "is-active", "--quiet", UNIT).ok, "address": ADDRESS, "spent": spent}


def receive():
    """Запускается от имени владельца домашней папки."""
    keys.secret(Path.home() / LOCAL, sys.stdin.read())


def switch(enable):
    if enable:
        who = codex.person()
        if not who:
            raise TropoError("Включи из своего сеанса через sudo tropo gate on.")
        if not pantry.listing():
            raise TropoError("Сначала добавь ключ в Кладовую.")
        if codex.needs_terminal() and not codex.TERMINAL.read_text().strip():
            host = urlsplit(codex.about()["url"]).hostname
            if host:
                codex.TERMINAL.write_text(pantry.source_id(host))
        token = secrets.token_urlsafe(32)
        code = 'import sys; sys.path.insert(0, "/usr/lib/tropo/app"); from tropo.gate import receive; receive()'
        result = subprocess.run(["runuser", "-u", who, "--", "/usr/bin/python3", "-I", "-c", code],
                                cwd="/", input=token + "\n", text=True, check=False)
        if result.returncode:
            raise TropoError("Не удалось сохранить местный пароль.")
        keys.secret(keys.HOME / "gate.digest", pantry.source_id(token))
        if not sh("systemctl", "enable", UNIT).ok or not sh("systemctl", "restart", UNIT).ok:
            sh("systemctl", "disable", "--now", UNIT)
            raise TropoError("Не удалось включить местный адрес.")
    elif not sh("systemctl", "disable", "--now", UNIT).ok:
        raise TropoError("Не удалось выключить местный адрес.")


class Limit(Exception):
    pass


class Budget:
    def __init__(self, path, limit):
        self.path = path
        self.limit = limit
        self.lock = threading.Lock()

    def record(self, day, delta):
        pantry._write(self.path, {"day": day, "tokens": usage(self.path) + delta}, 0o644)

    @contextmanager
    def reserve(self, body, outgoing=None):
        # До отправки оставляем запас на вход и весь разрешённый ответ. При обрыве запас списан.
        size = len(encode(body))
        if outgoing is not None and outgoing is not body:
            size = max(size, len(encode(outgoing)))
        amount = size + body.get("max_completion_tokens", body.get("max_tokens", ANSWER))
        with self.lock:
            day = today()
            if usage(self.path) + amount > self.limit:
                raise Limit
            self.record(day, amount)
        charge = [amount]
        try:
            yield charge
        finally:
            with self.lock:
                if day == today():
                    self.record(day, charge[0] - amount)


def encode(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False).encode()


class Server(ThreadingHTTPServer):
    def __init__(self, credentials, home=HOME, port=PORT, parallel=2, daily=DAILY):
        if type(parallel) is not int or type(daily) is not int or min(parallel, daily) < 1:
            raise TropoError("Пределы Кладовой должны быть целыми положительными числами.")
        self.digest = (credentials / "digest").read_text().strip()
        if not re.fullmatch("[0-9a-f]{64}", self.digest):
            raise TropoError("Включи местный адрес заново.")
        rows = json.loads((credentials / "pantry").read_text())["services"]
        self.services = {r["id"]: (r["url"], r["key"]) for r in rows}
        self.secrets = [key for _, key in self.services.values() if key]
        self.tail = max(map(len, self.secrets), default=1)
        self.history = oblako.History()
        self.budget = Budget(home / "usage.json", daily)
        self.slots = threading.BoundedSemaphore(parallel)
        self.clients = threading.BoundedSemaphore(parallel + 6)
        self.lock = threading.Lock()
        self.failures = home / "rests.json"
        super().__init__((HOST, port), Handler)

    def process_request(self, request, client_address):
        if not self.clients.acquire(False):
            self.shutdown_request(request)
            return
        super().process_request(request, client_address)

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.clients.release()

    def queue(self):
        try:
            blocked = codex.TERMINAL.read_text().strip()
        except FileNotFoundError:
            blocked = None
        for info in pantry.summary()["services"]:
            if info["id"] in self.services:
                url, key = self.services[info["id"]]
                if blocked is not None and (not blocked or pantry.source_id(urlsplit(url).hostname or "") == blocked):
                    continue
                yield pantry.Service(info["id"], info["name"], url, info["model"], key,
                                     state=info["state"], last_ok=info["last_ok"])

    def failed(self, row):
        with self.lock:
            pauses = pantry.gate_rests()
            pauses[str(row.id)] = [row.last_ok, row.state, row.until]
            pantry._write(self.failures, pauses, 0o644)

    def handle_error(self, *args):
        # Даже traceback ошибки разбора HTTP может содержать данные клиента.
        pass


def upstream(row, body, path):
    connection = HTTPSConnection if urlsplit(row.url).scheme == "https" else HTTPConnection
    deadline = time.monotonic() + pantry.TIMEOUT
    return pantry.post(row, path, body, deadline, connection, encode, gate=True)


def fragments(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from fragments(item)
    elif isinstance(value, list):
        for item in value:
            yield from fragments(item)


class Handler(BaseHTTPRequestHandler):
    timeout = 15
    started = False

    def log_message(self, *args):
        pass

    def send_error(self, code, *args):
        self.reply(code, "Неверный запрос.")

    def reply(self, code, data):
        if isinstance(data, str):
            data = {"error": {"message": data, "code": code}}
        raw = b"[DONE]" if data is None else encode(data)
        if self.started:
            self.wfile.write(b"data: " + raw + b"\n\n")
            return
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def safe(self, value):
        if any(key in value for key in self.server.secrets):
            raise ValueError

    def do_GET(self):
        host = f"{HOST}:{self.server.server_port}"
        if "Origin" in self.headers or self.headers.get_all("Host") != [host]:
            return self.reply(403, "Только местные программы.")
        auth = self.headers.get_all("Authorization", [])
        if (len(auth) != 1 or not auth[0].startswith("Bearer ")
                or not hmac.compare_digest(pantry.source_id(auth[0][7:]), self.server.digest)):
            return self.reply(401, "Нужен местный пароль.")
        if not self.server.slots.acquire(False):
            return self.reply(429, "Все места заняты.")
        try:
            answer = self.answer(list(self.server.queue()))
        except Limit:
            answer = 429, "Не хватает токенов на сегодня."
        except (ValueError, TypeError, KeyError, RecursionError, OverflowError):
            answer = 400, "Проверь поля запроса."
        finally:
            self.server.slots.release()
        # Конец ответа уходит последним: программа тут же пришлёт следующий запрос, место и запас уже свободны.
        self.reply(*answer)

    do_POST = do_GET

    def answer(self, rows):
        if self.command == "GET" and self.path == "/v1/models":
            names = dict.fromkeys(["tropo", *(r.model for r in rows if r.state == pantry.LIVE)])
            data = [{"id": name, "object": "model", "owned_by": "tropo", "created": 0} for name in names]
            self.safe(encode(data).decode())
            return 200, {"object": "list", "data": data}
        if self.command != "POST" or self.path != "/v1/chat/completions":
            return 404, "Нет такого адреса."
        return self.chat(rows)

    def chat(self, rows):
        lengths = self.headers.get_all("Content-Length", [])
        if "Transfer-Encoding" in self.headers or len(lengths) != 1 or not re.fullmatch("[0-9]+", lengths[0]):
            raise ValueError
        size = int(lengths[0])
        if size > MAX_BODY:
            return 413, "Запрос больше 1 МиБ."
        raw = self.rfile.read(size)
        if len(raw) != size:
            raise ValueError
        body = json.loads(raw)
        if (not isinstance(body, dict) or not isinstance(body.get("messages"), list) or not body["messages"]
                or type(body.get("stream", False)) is not bool or body.get("n", 1) != 1):
            raise ValueError
        if "max_completion_tokens" not in body:
            body.setdefault("max_tokens", ANSWER)
        elif "max_tokens" in body:
            raise ValueError
        maximum = body.get("max_completion_tokens", body.get("max_tokens"))
        if type(maximum) is not int or maximum <= 0:
            raise ValueError
        if any(not isinstance(m, dict) or not isinstance(m.get("role"), str) for m in body["messages"]):
            raise ValueError
        if body.get("stream"):
            body["stream_options"] = {"include_usage": True}
        if body.get("model") != "tropo":
            rows = [row for row in rows if row.model == body.get("model")][:1]
            if not rows:
                return 404, "Такой модели в Кладовой нет."
        for row in rows:
            if row.state != pantry.LIVE:
                continue
            body["model"] = row.model
            path, outgoing = oblako.prepare(row, body, self.server.history)
            if path == oblako.RESPONSES and len(encode(outgoing)) > MAX_BODY:
                return 413, "Запрос больше 1 МиБ."
            with self.server.budget.reserve(body, outgoing) as charge:
                try:
                    with upstream(row, outgoing, path) as response:
                        if response.status != 200:
                            charge[0] = 0
                            if response.status in (400, 422):
                                return 400, "Сервис не принял запрос."
                            spent = response.status == 429 and pantry._spent(response.read(4096))
                            pantry._failed(row, response.status, response.getheader("Retry-After"), spent)
                        else:
                            source = row if path == oblako.RESPONSES else None
                            return self.forward(response, body.get("stream"), charge, source)
                except (HTTPException, OSError, ValueError, TypeError, KeyError, RecursionError, OverflowError):
                    if self.started:
                        return 502, "Поток оборвался."
                    pantry._failed(row, 0, None)
                self.server.failed(row)
        return 503, "Нет доступных сервисов в Кладовой."

    def checked(self, data, charge):
        if not isinstance(data, dict) or "error" in data or not isinstance(data.get("choices"), list):
            raise ValueError
        self.safe(encode(data).decode())
        for part in fragments(data):
            self.safe(part)
        tokens = pantry._tokens(data.get("usage"))
        if tokens:
            charge[0] = tokens
        return data

    def forward(self, response, stream, charge, source):
        left = pantry.MAX_RESPONSE
        if not stream:
            raw = response.read(left + 1)
            if len(raw) > left or response.length:
                raise ValueError
            data = json.loads(raw)
            if source:
                data = oblako.answer(data, source, self.server.history)
            self.checked(data, charge)
            if not data["choices"]:
                raise ValueError
            return 200, data
        tails = {}
        events = self.events(response, source)
        if source:
            events = oblako.chunks(events, source, self.server.history)
        for data in events:
            self.checked(data, charge)
            for choice in data["choices"]:
                if not isinstance(choice, dict) or not isinstance(choice.get("delta"), dict):
                    raise ValueError
                for field, value in choice["delta"].items():
                    if source and field == "tool_calls":
                        field = (field, value[0]["index"])
                    combined = tails.get(field, "") + "".join(fragments(value))
                    self.safe(combined)
                    tails[field] = combined[-self.server.tail:]
            if not self.started:
                self.started = True
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
            self.reply(200, data)
        return 200, None

    def events(self, response, source):
        left = pantry.MAX_RESPONSE
        while line := response.readline(left + 1):
            left -= len(line)
            if left < 0:
                raise ValueError
            if not line.strip() or line.startswith((b":", b"id:", b"event:", b"retry:")):    # служебные строки SSE
                continue
            if not line.startswith(b"data:"):
                raise ValueError
            payload = line[5:].strip()
            if payload == b"[DONE]" and self.started and not source:
                return
            yield json.loads(payload)
        raise ValueError


def serve():
    if not os.geteuid():
        raise TropoError("Службу запускает systemd без прав root.")
    config = load_config().get("gate", {})
    with Server(Path(os.environ["CREDENTIALS_DIRECTORY"]), parallel=config.get("parallel", 2),
                daily=config.get("daily", DAILY)) as server:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.sendto(b"READY=1", os.environ["NOTIFY_SOCKET"].replace("@", "\0", 1))
        # Службу останавливает SIGTERM от systemd. Вызовов shutdown() из другого потока нет.
        server.serve_forever(poll_interval=None)
