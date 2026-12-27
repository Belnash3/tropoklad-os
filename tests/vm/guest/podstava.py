"""Сценарная модель для проверочной машины. Состояние разговора приходит от агента."""

import json
import threading
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 18442
BOTH = "почини печать и поставь figlet"
INSTALL = ("поставь figlet", "установи пакет figlet", "нужен figlet", "мне нужен figlet")
CACHE = "очисти кэш пакетов"
SHOP = "Service shop.service has failed. Fix the cause and make it run again."


def step(action, **args):
    return {"action": action, "args": args, "why": "Проверочный шаг."}


def finish(summary="Для этой просьбы нет проверочного сценария."):
    return step("finish", summary=summary)


def answer(messages):
    system = next((m["content"] for m in messages if m["role"] == "system"), "")
    users = [m["content"] for m in messages if m["role"] == "user"]
    if not users:
        return finish()
    goal = users[0].partition("Goal: ")[2] or users[0]
    if system.startswith("Hand the request over"):
        if goal == BOTH:
            return {"tasks": [{"role": "fixer", "goal": "почини печать"},
                              {"role": "installer", "goal": "поставь figlet"}]}
        if goal in (*INSTALL, CACHE):
            return {"tasks": [{"role": "fixer" if goal == CACHE else "installer", "goal": goal}]}
        return finish()
    if goal == "Reply OK":
        return "OK"
    results = {}
    for line in users[1:]:
        if line.startswith("Result of "):
            name, _, text = line[10:].partition(":\n")
            results[name] = text
    if goal.startswith(SHOP) and "/etc/shop.conf" in goal:
        if "restore_file" in results:
            return finish("Попытка восстановления завершена.")
        if "- restore_file(" in system or users[-1].startswith("It is not fixed"):
            return step("restore_file", path="/etc/shop.conf", unit="shop.service")
        return finish("Нужно вернуть прежнюю настройку магазина.")
    if goal == "сколько места занято на диске":
        if "disk_usage" in results:
            return finish(results["disk_usage"].split("\n")[0])
        return step("disk_usage")
    if goal in INSTALL:
        if "find_package" not in results:
            return step("find_package", query="figlet")
        change = step("install_package", package="figlet")
    elif goal == "почини печать":
        change = step("enable_unit", unit="cups.service")
    elif goal == "почини probe.service":
        if "unit_log" not in results:
            return step("unit_log", unit="probe.service")
        change = step("restart_unit", unit="probe.service")
    elif goal == CACHE:
        change = step("clean_package_cache")
    else:
        return finish()
    if change["action"] in results:
        return finish("Шаг передан агенту. Проверь результат в системе.")
    return change


class Fake(ThreadingHTTPServer):
    def __init__(self, port=PORT):
        self.faults = deque()
        self.lock = threading.Lock()
        self.release = threading.Event()
        super().__init__(("127.0.0.1", port), Handler)

    def record(self, action):
        with self.lock:
            fault = "ok"
            if self.faults and self.faults[0][0] == action:
                _, fault = self.faults.popleft()
            print(action, fault, flush=True)
            return fault


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send_json(self, data, code=200):
        raw = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        if code == 429:
            self.send_header("Retry-After", "1")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        size = int(self.headers.get("Content-Length", 0))
        if not 0 < size <= 2**20:
            return self.send_error(400)
        body = json.loads(self.rfile.read(size))
        if self.path == "/control":
            with self.server.lock:
                for fault in body["faults"]:
                    self.server.faults.append((body["action"], fault))
            return self.send_json({})
        if self.path in ("/api/pull", "/api/generate"):
            return self.send_json({"status": "success", "done": True})
        if self.path not in ("/api/chat", "/v1/chat/completions"):
            return self.send_error(404)
        reply = answer(body["messages"])
        action = reply.get("action", "plan") if isinstance(reply, dict) else "hello"
        fault = self.server.record(action)
        if fault == "hold":
            self.server.release.wait(180)
        if fault in ("429", "502"):
            return self.send_json({"error": {"code": "retry"}}, int(fault))
        if fault == "drop":
            self.send_response(200)
            self.send_header("Content-Length", "100")
            self.end_headers()
            self.wfile.write(b'{"message":')
            return
        content = reply if isinstance(reply, str) else json.dumps(reply, ensure_ascii=False)
        message = {"role": "assistant", "content": "не JSON" if fault == "invalid" else content}
        if self.path == "/api/chat":
            return self.send_json({"message": message, "done": True, "prompt_eval_count": 7, "eval_count": 3})
        self.send_json({"model": body["model"], "object": "chat.completion", "usage": {"total_tokens": 10},
                        "choices": [{"message": message, "index": 0, "finish_reason": "stop"}]})


if __name__ == "__main__":
    with Fake() as server:
        server.serve_forever()
