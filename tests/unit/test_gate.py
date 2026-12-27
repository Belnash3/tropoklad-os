"""Местные клиенты и поддельные сервисы Кладовой."""

import io
import json
import sys
import tempfile
import threading
import time
import unittest
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
FIRST = "fake-key-first"
SECOND = "fake-key-second"
ANSWER = {"choices": [{"message": {"content": "ответ"}}], "usage": {"total_tokens": 23}}
CHUNK = b'data: {"choices":[{"delta":{"content":"hello"}}]}\n\n'
DONE = b"data: [DONE]\n\n"


class Provider(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.calls.append((self.path, self.headers.get("Authorization"), body["model"]))
        status, data = self.server.responses.pop(0)
        self.send_response(status)
        self.send_header("X-Secret", FIRST)
        self.end_headers()
        self.wfile.write(data if isinstance(data, bytes) else json.dumps(data).encode())


class Gate(unittest.TestCase):
    def start(self, server):
        self.enterContext(server)
        worker = threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True)
        worker.start()
        self.addCleanup(server.shutdown)
        return server

    def setUp(self):
        global gate, pantry
        from tropo import gate, pantry
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(pantry, "STATE", self.home))
        self.enterContext(patch.object(pantry, "GATE_HOME", self.home))
        self.enterContext(patch.object(pantry, "monitor"))
        self.enterContext(patch.object(gate.codex, "TERMINAL", self.home / "terminal"))
        self.provider = self.start(ThreadingHTTPServer((gate.HOST, 0), Provider))
        self.provider.calls = []
        self.provider.responses = []
        url = f"http://127.0.0.1:{self.provider.server_port}/v1"
        pantry.add("one", url, "a", FIRST)
        pantry.add("two", url, "b", SECOND)
        (self.home / "pantry").write_bytes((self.home / "keys/pantry.json").read_bytes())
        (self.home / "digest").write_text(pantry.source_id("local"))
        self.server = self.start(gate.Server(self.home, self.home, port=0))

    def ask(self, expected, model="tropo", headers=None, **params):
        data = {"model": model, "messages": [{"role": "user", "content": "test"}], **params}
        client = HTTPConnection(gate.HOST, self.server.server_port, timeout=3)
        self.addCleanup(client.close)
        auth = {"Authorization": "Bearer local"} if headers is None else headers
        if model is None:
            client.request("GET", "/v1/models", headers=auth)
        else:
            client.request("POST", "/v1/chat/completions", json.dumps(data), auth)
        with client.getresponse() as response:
            raw = response.read().decode()
            for key in (FIRST, SECOND):
                self.assertNotIn(key, str(response.headers) + raw)
            self.assertEqual(response.status, expected, raw)
            return raw

    def test_access(self):
        self.ask(401, headers={})
        self.ask(401, None, headers={"Authorization": "Bearer wrong"})
        for field in ({"Host": "outside"}, {"Origin": ""}, {"Origin": "null"}):
            self.ask(403, headers={**field, "Authorization": "Bearer local"})
        self.ask(404, "unknown")
        self.assertFalse(self.provider.calls)
        self.assertEqual([r["id"] for r in json.loads(self.ask(200, None))["data"]], ["tropo", "a", "b"])

    def test_queue(self):
        self.provider.responses = [(429, {"error": {"code": "quota", "message": FIRST}}), (200, ANSWER)]
        self.assertEqual(json.loads(self.ask(200)), ANSWER)
        self.assertEqual(self.provider.calls, [("/v1/chat/completions", "Bearer " + FIRST, "a"),
                                               ("/v1/chat/completions", "Bearer " + SECOND, "b")])
        self.assertEqual(pantry.listing()[0]["state"], pantry.REST)
        self.ask(503, "a")
        self.assertEqual(gate.usage(self.home / "usage.json"), 23)

    def test_pinned(self):
        self.provider.responses = [(402, FIRST.encode())]
        self.ask(503, "b")
        self.assertEqual(len(self.provider.calls), 1)
        self.assertEqual(self.provider.calls[0][2], "b")

    def test_stream(self):
        self.provider.responses = [(200, CHUNK + DONE), (200, CHUNK)]
        self.assertIn("[DONE]", self.ask(200, stream=True))
        raw = self.ask(200, stream=True)
        self.assertIn("hello", raw)
        self.assertIn("error", raw)
        self.assertNotIn("[DONE]", raw)
        self.assertEqual(len(self.provider.calls), 2)

    def test_stream_service_lines(self):
        """Номера и названия событий стандарт SSE разрешает: поток с ними цел, ключ не уходит отдыхать."""
        chunk = b"id: 0\nevent: message\nretry: 100\n" + CHUNK
        self.provider.responses = [(200, chunk + b"id: 1\n" + DONE), (200, ANSWER), (200, b"<html>" + CHUNK)]
        raw = self.ask(200, "a", stream=True)
        self.assertIn("hello", raw)
        self.assertIn("[DONE]", raw)
        self.assertNotIn("event", raw)
        self.ask(200, "a")
        self.ask(503, "a", stream=True)

    def test_echo(self):
        self.provider.responses = [(200, CHUNK + CHUNK.replace(b"hello", FIRST.encode()) + DONE),
                                   (200, {**ANSWER, "detail": SECOND})]
        self.assertIn("error", self.ask(200, "a", stream=True))
        self.ask(503, "b")

    def test_limits(self):
        with self.server.slots, self.server.slots:
            self.ask(429)
        with patch.object(gate, "MAX_BODY", 10):
            self.ask(413)
        self.server.budget.limit = gate.ANSWER + 300
        self.provider.responses = [(200, {**ANSWER, "usage": {"total_tokens": 1700}})]
        self.ask(200)
        self.ask(429)
        self.assertEqual(len(self.provider.calls), 1)

    def test_next_request_right_after_the_answer(self):
        """Одно место и запас на один запрос: следующий сразу после ответа не должен получить «занято»."""
        self.server.slots = threading.BoundedSemaphore(1)
        self.server.budget.limit = gate.ANSWER + 400
        record = self.server.budget.record

        def slow(day, delta):
            if delta < 0:
                time.sleep(0.1)
            record(day, delta)

        self.enterContext(patch.object(self.server.budget, "record", slow))
        last = b'data: {"choices":[],"usage":{"total_tokens":23}}\n\n'
        self.provider.responses = [(200, ANSWER), (200, CHUNK + last + DONE), (200, ANSWER)]
        self.ask(200, "a")
        self.assertIn("[DONE]", self.ask(200, "a", stream=True))
        self.ask(200, "a")
        self.assertEqual(gate.usage(self.home / "usage.json"), 69)

    def test_terminal_only(self):
        gate.codex.TERMINAL.write_text(pantry.source_id("127.0.0.1"))
        self.ask(503)
        self.assertFalse(self.provider.calls)

    def test_reservation_restart_and_midnight(self):
        path = self.home / "usage.json"
        body = {"max_tokens": 65}
        budget = gate.Budget(path, 100)
        with budget.reserve(body) as charge:
            with self.assertRaises(gate.Limit), budget.reserve(body):
                self.fail("Второй запрос должен учитывать первый")
            charge[0] = 47
        self.assertEqual(gate.usage(path), 47)
        with self.assertRaises(gate.Limit), gate.Budget(path, 100).reserve(body):
            self.fail("Расход потерялся")
        with patch.object(gate, "today", return_value="2099-01-01"):
            self.assertEqual(gate.usage(path), 0)

    def test_local_password(self):
        self.enterContext(patch.object(gate.codex, "person", return_value="someone"))
        self.enterContext(patch.object(gate.keys, "HOME", self.home / "keys"))
        self.enterContext(patch.object(gate, "sh"))
        run = self.enterContext(patch.object(gate.subprocess, "run"))
        run.return_value.returncode = 0
        gate.switch(True)
        token = run.call_args.kwargs["input"].strip()
        self.assertNotIn(token, str(run.call_args.args))
        digest = gate.keys.HOME / "gate.digest"
        self.assertEqual(digest.read_text(), pantry.source_id(token))
        self.assertEqual(digest.stat().st_mode & 0o777, 0o600)
        path = self.home / gate.LOCAL
        with patch.object(Path, "home", return_value=self.home), patch.object(sys, "stdin", io.StringIO(token)):
            gate.receive()
        self.assertEqual(path.read_text(), token)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
