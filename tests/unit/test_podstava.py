import json
import sys
import threading
import unittest
from http.client import HTTPConnection, IncompleteRead
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tests/vm/guest"), str(ROOT / "src")]


class Podstava(unittest.TestCase):
    def setUp(self):
        import podstava

        self.fake = podstava
        self.server = self.enterContext(podstava.Fake(0))
        self.assertEqual(self.server.server_address[0], "127.0.0.1")
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(self.server.shutdown)

    def post(self, path, data):
        client = HTTPConnection(*self.server.server_address, timeout=3)
        self.addCleanup(client.close)
        client.request("POST", path, json.dumps(data))
        return client.getresponse()

    def test_protocols(self):
        from tropo import agent, crew, model, pantry
        self.enterContext(patch.object(pantry, "_snapshot", return_value=[]))
        schema = agent._schema(["find_package", "install_package"])
        for provider, suffix in (("ollama", ""), ("openai", "/v1")):
            config = {"model": {"provider": provider, "name": "test", "key_file": "/dev/null/missing",
                                "url": f"http://127.0.0.1:{self.server.server_port}{suffix}"}}
            with self.subTest(provider=provider), patch.object(model, "load_config", return_value=config):
                plan = crew.split(self.fake.BOTH)
                self.assertEqual([item["role"] for item in plan], ["fixer", "installer"])
                talk = [{"role": "user", "content": "Goal: " + plan[1]["goal"]}]
                self.assertEqual(model.ask_json(talk, schema)["action"], "find_package")
                talk.append({"role": "user", "content": "Result of find_package:\nextra/figlet"})
                self.assertEqual(model.ask_json(talk, schema)["action"], "install_package")
                talk.append({"role": "user", "content": "Result of install_package:\nDone."})
                self.assertEqual(model.ask_json(talk, schema)["action"], "finish")

    def test_faults(self):
        path = "/v1/chat/completions"
        body = {"model": "test", "messages": [{"role": "user", "content": "почини probe.service"}]}
        control = {"action": "restart_unit", "faults": ["502", "429", "invalid", "drop"]}
        self.assertEqual(json.load(self.post("/control", control)), {})
        self.assertEqual(self.post(path, body).status, 200)
        body["messages"].append({"role": "user", "content": "Result of unit_log:\ninactive"})
        self.assertEqual(self.post(path, body).status, 502)
        with self.post(path, body) as response:
            self.assertEqual(response.status, 429)
            self.assertEqual(response.getheader("Retry-After"), "1")
        invalid = json.load(self.post(path, body))["choices"][0]["message"]["content"]
        with self.assertRaises(json.JSONDecodeError):
            json.loads(invalid)
        with self.assertRaises(IncompleteRead):
            self.post(path, body).read()
        content = json.load(self.post(path, body))["choices"][0]["message"]["content"]
        self.assertEqual(json.loads(content)["action"], "restart_unit")

    def test_brain(self):
        ask = [{"role": "system", "content": "only look"},
               {"role": "user", "content": "Goal: " + self.fake.SHOP + "\n/etc/shop.conf"}]
        self.assertEqual(self.fake.answer(ask)["action"], "finish")
        ask.append({"role": "user", "content": "It is not fixed, suggest one action"})
        self.assertEqual(self.fake.answer(ask)["action"], "restore_file")
        ask.pop()
        ask[0]["content"] = "- restore_file(path, unit)"
        self.assertEqual(self.fake.answer(ask)["args"], {"path": "/etc/shop.conf", "unit": "shop.service"})

    def test_unknown(self):
        answer = self.fake.answer([{"role": "user", "content": "рисуй"}])
        self.assertEqual(answer["action"], "finish")
        self.assertIn("нет проверочного сценария", answer["args"]["summary"])

    def test_pull_and_chat(self):
        for path in ("/api/pull", "/api/generate"):
            self.assertTrue(json.load(self.post(path, {"model": "test"}))["done"])
        body = {"model": "test", "messages": [{"role": "user", "content": "Reply OK"}]}
        answer = json.load(self.post("/api/chat", body))
        self.assertEqual(answer["message"]["content"], "OK")
        self.assertEqual(answer["prompt_eval_count"] + answer["eval_count"], 10)

    def test_reboot_and_night_steps(self):
        from tropo import crew
        plan = {"role": "system", "content": "Hand the request over as tasks"}
        for request, role, action in (("мне нужен figlet", "installer", "find_package"),
                                      (self.fake.CACHE, "fixer", "clean_package_cache")):
            message = {"role": "user", "content": request}
            tasks = self.fake.answer([plan, message])["tasks"]
            self.assertEqual(tasks, [{"goal": request, "role": role}])
            self.assertEqual(self.fake.answer([message])["action"], action)
            self.assertIn(action, crew.ALLOWED[role])
        self.assertNotIn("clean_package_cache", crew.REVERSIBLE)

    def test_window_requires_both_offers(self):
        import window
        actions = [{"id": i, "offer": True, "real": True, "title": name, "tech": ""}
                   for i, name in enumerate(("cups.service", "figlet"), 1)]
        rows = [{"id": 1, "paused": False, "actions": actions, "state": "ждёт тебя"}]
        names = ["cups.service", "figlet"]
        self.assertEqual(window.check(rows, 1, "ждёт тебя", names), [1, 2])
        actions.pop()
        with self.assertRaises(AssertionError):
            window.check(rows, 1, "ждёт тебя", names)
