"""Настоящий местный шлюз и поддельный сервер вместо OpenAI."""

import json
import sys
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from tropo import gate, pantry

KEY = "fake-private-key"
TOOLS = [{"type": "function", "function": {"name": "click", "parameters": {"type": "object"}}}]
CALL = {"type": "function_call", "name": "click", "call_id": "call_a", "id": "fc_1", "arguments": "{}"}
WORDS = {"type": "message", "content": [{"type": "output_text", "text": "привет"}]}
USAGE = {"input_tokens": 5, "output_tokens": 8}
RESULT = {"status": "completed", "output": [WORDS], "usage": USAGE}
CHAT = {"choices": [{"message": {"content": "привет"}}], "usage": {"total_tokens": 11}}
CUT = {"status": "incomplete", "output": [], "incomplete_details": {"reason": "max_output_tokens"}, "usage": USAGE}


class Provider(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reject(self, field):
        self.send_response(400)
        self.end_headers()
        error = {"param": field, "code": "unsupported_value", "message": KEY}
        self.wfile.write(json.dumps({"error": error}).encode())

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.calls.append((self.path, body))
        model = body["model"]
        responses = self.path == "/v1/responses"
        if self.server.cloud:
            if self.server.reject and self.server.reject in body:
                return self.reject(self.server.reject)
            if model == "o3" and "max_tokens" in body:
                return self.reject("max_tokens")
            if model == "gpt-5" and "temperature" in body:
                return self.reject("temperature")
            if not responses and (model.endswith("-pro") or (body.get("tools") and "astra" in model)):
                return self.reject("model")
            if not responses and body.get("tools") and body.get("reasoning_effort") != "none":
                return self.reject("reasoning_effort")
            if responses and "messages" in body:
                return self.reject("messages")
        data = self.server.data if responses else CHAT
        self.send_response(self.server.status)
        if self.server.status == 307:
            self.send_header("Location", "/again")
        self.end_headers()
        if body.get("stream"):
            for event in self.server.events:
                if event is None:
                    self.wfile.write(b"data: [DONE]\n\n")
                    return
                self.wfile.write(b"event: " + event["type"].encode() + b"\ndata: " + gate.encode(event) + b"\n\n")
        else:
            self.wfile.write(gate.encode(data))


class Oblako(unittest.TestCase):
    def start(self, server):
        self.enterContext(server)
        threading.Thread(target=server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(server.shutdown)
        return server

    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.remote = self.start(ThreadingHTTPServer((gate.HOST, 0), Provider))
        self.remote.calls, self.remote.data = [], RESULT
        self.remote.reject = None
        self.remote.cloud, self.remote.status = True, 200
        self.row = pantry.Service(1, "one", "https://api.openai.com/v1", "gpt-6-astra", KEY)
        (self.home / "digest").write_text(pantry.source_id("local"))
        (self.home / "pantry").write_bytes(gate.encode({"services": [vars(self.row)]}))
        self.server = self.start(gate.Server(self.home, self.home, port=0))
        self.server.queue = lambda: [self.row]
        self.enterContext(patch.object(pantry, "GATE_HOME", self.home))

        def local(host, port, timeout):
            self.assertEqual(host, "api.openai.com")
            return HTTPConnection(gate.HOST, self.remote.server_port, timeout=timeout)

        for module in (gate, pantry):
            self.enterContext(patch.object(module, "HTTPSConnection", local))

    def ask(self, status=200, **options):
        body = {"model": "tropo", "messages": pantry.HELLO, "max_tokens": 123, "temperature": 0.2, **options}
        client = HTTPConnection(gate.HOST, self.server.server_port, timeout=3)
        self.addCleanup(client.close)
        client.request("POST", "/v1/chat/completions", gate.encode(body), {"Authorization": "Bearer local"})
        with client.getresponse() as response:
            raw = response.read().decode()
            self.assertNotIn(KEY, raw)
            self.assertEqual(response.status, status, raw)
            if options.get("stream") and status == 200:
                return raw
            return json.loads(raw)

    def test_pantry(self):
        for model in ("o3", "gpt-5", "gpt-5.5", "gpt-5.4-pro"):
            self.row.model = model
            self.assertEqual(pantry.request(self.row, pantry.HELLO, {"type": "object"}, 3), "привет")
            path, body = self.remote.calls[-1]
            self.assertNotIn("temperature", body)
            self.assertFalse(body["store"])
            if model.endswith("-pro"):
                self.assertEqual(path, "/v1/responses")
                self.assertEqual(body["text"]["format"], {"type": "json_object"})
                self.assertEqual(body["max_output_tokens"], 1500)
                self.assertEqual(self.row.tokens, 13)
            else:
                self.assertEqual(body["max_completion_tokens"], 1500)
                self.assertEqual(self.row.tokens, 11)
        self.assertEqual(len(self.remote.calls), 4)

    def test_chat(self):
        for model in ("gpt-5.4", "gpt-5.5", "gpt-5.6-terra", "gpt-6-sol", "gpt-6-luna"):
            self.row.model = model
            self.assertEqual(self.ask(tools=TOOLS), CHAT)
            path, body = self.remote.calls[-1]
            self.assertEqual(path, "/v1/chat/completions")
            self.assertEqual(body["reasoning_effort"], "none")
            self.assertEqual(body["max_completion_tokens"], 123)
            self.assertEqual(body["tools"], TOOLS)
        self.assertEqual(len(self.remote.calls), 5)
        self.assertEqual(gate.usage(self.server.budget.path), 55)
        self.ask(tools=TOOLS, reasoning_effort="high")
        self.assertEqual(self.remote.calls[-1][1]["reasoning"], {"effort": "high"})

    def test_tools(self):
        thought = {"type": "reasoning", "encrypted_content": "hidden", "summary": []}
        self.remote.data = dict(RESULT, output=[thought, WORDS, CALL, dict(CALL, call_id="call_b")])
        image = {"type": "image_url", "image_url": {"url": "data:image/png;base64,YQ=="}}
        messages = [{"role": "user", "content": [{"type": "text", "text": "экран"}, image]}]
        answer = self.ask(messages=messages, tools=TOOLS, tool_choice={"type": "function", "function": {"name": "click"}})
        choice = answer["choices"][0]
        self.assertEqual(choice["finish_reason"], "tool_calls")
        self.assertEqual(choice["message"]["content"], "привет")
        self.assertNotIn("hidden", str(answer))
        self.assertEqual([c["id"] for c in choice["message"]["tool_calls"]], ["call_a", "call_b"])
        path, body = self.remote.calls[-1]
        self.assertEqual(path, "/v1/responses")
        self.assertEqual(body["input"][0]["content"][1]["type"], "input_image")
        self.assertEqual(body["tool_choice"], {"type": "function", "name": "click"})
        self.assertEqual(body["tools"][0]["name"], "click")
        self.assertFalse(body["store"])
        self.assertEqual(body["max_output_tokens"], 123)
        messages.append(choice["message"])
        messages.extend({"role": "tool", "tool_call_id": name, "content": "да"} for name in ("call_a", "call_b"))
        self.remote.data = CUT
        choice = self.ask(messages=messages)["choices"][0]
        self.assertEqual(choice["finish_reason"], "length")
        items = self.remote.calls[-1][1]["input"]
        self.assertEqual(items[-5], thought)
        self.assertEqual(items[-4]["call_id"], "call_a")
        self.assertEqual(items[-1], {"type": "function_call_output", "call_id": "call_b", "output": "да"})
        self.assertEqual(gate.usage(self.server.budget.path), 26)

    def test_stream(self):
        self.row.model = "gpt-6.1-terra"
        self.remote.events = [{"type": "response.output_text.delta", "delta": "слово"}]
        for index in (2, 4):
            item = dict(CALL, arguments="", call_id=f"call_{index}")
            self.remote.events.append({"type": "response.output_item.added", "output_index": index, "item": item})
            self.remote.events.append({"type": "response.function_call_arguments.delta", "output_index": index, "delta": "{}"})
            self.remote.events.append({"type": "response.function_call_arguments.done", "output_index": index, "arguments": "{}"})
            self.remote.events.append({"type": "response.output_item.done", "output_index": index, "item": item})
        self.remote.events.append({"type": "response.completed", "response": {"usage": USAGE}})
        raw = self.ask(stream=True, tools=TOOLS)
        self.assertTrue(raw.endswith("data: [DONE]\n\n"))
        chunks = [json.loads(line[6:]) for line in raw.splitlines() if line.startswith("data: {")]
        self.assertEqual(len(chunks), 7)
        self.assertEqual(chunks[0]["choices"][0]["delta"]["content"], "слово")
        calls = [c["choices"][0]["delta"]["tool_calls"][0] for c in chunks[1:5]]
        self.assertEqual([c["index"] for c in calls], [0, 0, 1, 1])
        self.assertEqual(calls[2]["id"], "call_4")
        self.assertEqual(chunks[-2]["choices"][0]["finish_reason"], "tool_calls")
        self.assertEqual(chunks[-1]["usage"]["total_tokens"], 13)
        self.assertNotIn("stream_options", self.remote.calls[-1][1])
        self.remote.events = [{"type": "response.incomplete", "response": CUT}]
        self.assertIn('"finish_reason": "length"', self.ask(stream=True, tools=TOOLS))
        self.assertEqual(gate.usage(self.server.budget.path), 26)

    def test_stream_secret(self):
        self.remote.events = [{"type": "response.output_text.delta", "delta": s} for s in (KEY[:6], KEY[6:])]
        raw = self.ask(stream=True, tools=TOOLS)
        self.assertIn("502", raw)
        self.assertNotIn(KEY[6:], raw)
        self.assertNotIn("[DONE]", raw)

    def test_redirect(self):
        self.remote.status = 307
        self.ask(503, tools=TOOLS)
        self.assertEqual(len(self.remote.calls), 1)
        self.assertEqual(gate.usage(self.server.budget.path), 0)

    def test_refusal_memory(self):
        # Проверка механизма на условном имени, а не утверждение о конкретной модели.
        self.row.model = "test-model"
        self.enterContext(patch.dict(gate.oblako.rejected, clear=True))
        self.remote.reject = "temperature"
        self.assertEqual(self.ask(), CHAT)
        self.assertEqual(pantry.request(self.row, pantry.HELLO, None, 3), "привет")
        self.assertEqual(["temperature" in data for _, data in self.remote.calls], [True, False, False])
        self.remote.reject = "messages"
        self.row.model = "other-model"
        self.ask(400)
        self.assertEqual(len(self.remote.calls), 4)
        self.assertIn("temperature", self.remote.calls[-1][1])
        self.assertEqual(gate.usage(self.server.budget.path), 11)

    def test_routes(self):
        for model in ("gpt-6-astra", "gpt-6.1-sol", "gpt-6.1-terra", "gpt-6.2-astra", "gpt-6.2-sol", "gpt-6.3-astra"):
            self.row.model = model
            self.ask(reasoning_effort="none")
            path, body = self.remote.calls[-1]
            self.assertEqual(path, "/v1/chat/completions")
            self.assertEqual(body["reasoning_effort"], "none" if model == "gpt-6.1-terra" else "low")
            self.ask(tools=TOOLS)
            self.assertEqual(self.remote.calls[-1][0], "/v1/responses")
        self.row.model = "gpt-5.2-pro-2025-12-11"
        self.ask(store=True)
        path, body = self.remote.calls[-1]
        self.assertEqual(path, "/v1/responses")
        self.assertFalse(body["store"])

    def test_limits(self):
        self.server.budget.limit = 100
        self.ask(429, tools=TOOLS)
        self.assertFalse(self.remote.calls)
        self.server.budget.limit = gate.DAILY
        with patch.object(pantry, "MAX_RESPONSE", 50):
            self.ask(503, tools=TOOLS)
        self.assertGreater(gate.usage(self.server.budget.path), 123)

    def test_plain_stream(self):
        self.remote.cloud = False
        self.row.url = f"http://127.0.0.1:{self.remote.server_port}/v1"
        self.remote.events = [{"type": "chunk", "choices": [{"delta": {"content": "да"}}]}]
        raw = self.ask(stream=True)
        self.assertIn("да", raw)
        self.assertIn("502", raw)
        self.assertNotIn("[DONE]", raw)
        self.remote.events.append(None)
        raw = self.ask(stream=True)
        self.assertTrue(raw.endswith("data: [DONE]\n\n"))

    def test_local(self):
        self.remote.cloud = False
        self.row.url = f"http://127.0.0.1:{self.remote.server_port}/v1"
        self.assertEqual(self.ask(tools=TOOLS), CHAT)
        self.assertEqual(pantry.request(self.row, pantry.HELLO, None, 3), "привет")
        for path, body in self.remote.calls:
            self.assertEqual(path, "/v1/chat/completions")
            self.assertIn("max_tokens", body)
            self.assertNotIn("store", body)
            self.assertEqual(body["temperature"], 0.2)
