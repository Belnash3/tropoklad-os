"""Настоящие запросы только на этом компьютере."""

import contextlib
import io
import json
import multiprocessing
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from datetime import date, timedelta
from email.utils import formatdate
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
os.environ.setdefault("TROPO_SHARE", str(Path(__file__).resolve().parents[2] / "src/share"))
SECRET = "test-only-98765"  # noqa: S105


def insert(folder, barrier, name):
    from tropo import pantry
    pantry.STATE = folder
    barrier.wait(timeout=10)
    pantry.add(name, "http://localhost", "m", SECRET)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"]))) if self.command == "POST" else None
        self.server.calls.append((self.path, body, self.headers.get("Authorization")))
        code, data, headers = self.server.answers.pop(0)
        if code == 0:
            time.sleep(0.3)
            return
        self.send_response(code)
        for key, value in headers.items():
            self.send_header(key, value)
        self.end_headers()
        if isinstance(data, bytes):
            with contextlib.suppress(OSError):
                self.wfile.write(data)
        elif data == "slow":
            for _ in range(80):
                try:
                    self.wfile.write(b" ")
                except OSError:
                    return
                time.sleep(0.025)
        else:
            self.wfile.write(json.dumps(data).encode())

    do_GET = do_POST


class Pantry(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        global agent, base, cli, daily, model, pantry
        from tropo import agent, base, cli, daily, model, pantry

    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(pantry, "STATE", self.folder))
        self.effects = self.enterContext(patch.object(pantry, "sh"))
        self.enterContext(patch.object(base, "ETC", self.folder))
        self.enterContext(patch.object(pantry, "PAUSES", ()))
        self.said = []
        self.enterContext(patch.object(pantry, "listen", self.said.append))
        self.config = self.folder / "agent.toml"
        self.config.write_text('[model]\nurl=""\n')
        self.server = self.enterContext(ThreadingHTTPServer(("127.0.0.1", 0), Handler))
        self.server.answers = []
        self.server.calls = []
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        thread = threading.Thread(target=self.server.serve_forever, args=(0.01,))
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.shutdown)

    def add(self, name="один", expires=""):
        return pantry.add(name, self.url + "/" + name.encode().hex(), "m", SECRET, expires)

    def reply(self, text="OK"):
        self.server.answers.append((200, {"choices": [{"message": {"content": text}}]}, {"X-RateLimit-Remaining-Requests": "8"}))

    def fail(self, code, **headers):
        self.server.answers.append((code, {"error": SECRET}, headers))

    def summary(self):
        return (self.folder / "pantry-summary.json").read_text()

    def test_window_works_while_local_model_downloads(self):
        """Ключ живой, местная нейросеть ещё качается: окно обязано принимать просьбы."""
        with patch.object(model, "loading", return_value=True), patch.object(cli.health, "failed_units", return_value=[]), \
                patch.object(cli.journal, "recent", return_value=[]):
            self.assertTrue(cli.state()["loading"])
            self.add("Мой ключ")
            self.assertEqual(pantry.live(), "Мой ключ")
            self.assertFalse(cli.state()["loading"])

    def test_only_key_survives_hiccup(self):
        """Один ключ и минутный сбой сервиса: переспрашиваем. Есть кем заменить или ключ не подошёл: не ждём."""
        def ask():
            return pantry.try_services([], None, 5, bool)

        self.add()
        self.server.calls.clear()
        with patch.object(pantry, "PAUSES", (0, 0)):
            self.fail(502)
            self.fail(503)
            self.reply("ответ")
            self.assertEqual(ask(), (True, "ответ"))
            self.assertEqual((len(self.server.calls), pantry.listing()[0]["state"], self.said), (3, pantry.LIVE, []))
            self.fail(429, **{"Retry-After": "20"})
            self.reply("после паузы")
            with patch.object(pantry.time, "sleep") as sleep:
                self.assertEqual(ask(), (True, "после паузы"))
            self.assertAlmostEqual(sleep.call_args.args[0], 21, delta=1)
            self.assertIn("просит подождать", self.said.pop())
            self.add("два")
            self.server.calls.clear()
            self.fail(502)
            self.reply("второй")
            self.assertEqual(ask(), (True, "второй"))
            self.assertEqual(len(self.server.calls), 2)
            self.fail(401)
            self.assertEqual(ask(), (True, None))
            self.assertEqual(len(self.server.calls), 3)

    def test_continue(self):
        self.add()
        second = self.add("два")
        self.reply(json.dumps({"why": "проверю", "action": "failed_units", "args": {}}))
        self.fail(402)
        self.reply(json.dumps({"why": "готово", "action": "finish", "args": {}}))
        with patch.object(agent, "_step", return_value="нет ошибок"):
            report = agent.run("задача", agent.Screen(), "тест")
        self.assertEqual(report.summary, "готово")
        a, b, c = self.server.calls
        self.assertEqual(a[0], b[0])
        self.assertNotEqual(b[0], c[0])
        self.assertEqual(a[1]["messages"], c[1]["messages"][:2])
        self.assertEqual(b[1]["messages"], c[1]["messages"])
        self.assertEqual(len(c[1]["messages"]), 4)
        self.assertEqual(pantry.listing()[0]["state"], "кончился")
        self.assertEqual(json.loads(self.summary())["last"], second)

    def test_says_about_change_once(self):
        self.add()
        self.add("два")
        self.fail(402)
        for _ in range(3):
            self.reply()
            model.chat([])
        self.assertEqual(self.said, ["один: лимит кончился. Дальше работает два."])
        self.config.write_text(f'[model]\nurl="{self.url}"\nname="local"')
        self.fail(401)
        for _ in range(2):
            self.server.answers.append((200, {"message": {"content": "ответ"}}, {}))
            model.chat([])
        self.assertEqual(self.said[1:], ["два: ключ не подходит.", "Дальше работает нейросеть из настроек."])

    def tropo(self, *argv, typed=""):
        """Команда так, как её зовёт человек: что напечатала и с каким кодом вышла."""
        out = io.StringIO()
        with patch.object(cli, "root"), patch.object(sys, "stdin", io.StringIO(typed)), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            code = cli.main(["keys", *argv])
        self.assertNotIn(SECRET, out.getvalue())
        self.assertNotIn(self.url, out.getvalue())
        return code, out.getvalue()

    def test_command_add(self):
        new = {"name": "Первый", "url": self.url, "model": "m", "expires": "2999-01-01", "key": SECRET}
        self.fail(401)
        self.assertEqual(self.tropo("add", "--lines", typed=json.dumps(new)),
                         (1, '{"say": "проверяю ключ, это до двух минут"}\nНе сохранил. Первый: ключ не подходит.\n'))
        self.assertEqual(pantry.listing(), [])
        self.reply()
        code, said = self.tropo("add", "--lines", typed=json.dumps(new))
        self.assertEqual((code, json.loads(said.splitlines()[-1])), (0, {"end": "Ключ работает, сохранил под номером 1."}))
        self.assertEqual([(r["name"], r["expires"]) for r in pantry.listing()], [("Первый", "2999-01-01")])
        for bad in ("", "[]", "{", json.dumps({**new, "name": "а\nб"}), json.dumps({**new, "expires": "2020-01-01"})):
            with self.subTest(bad):
                self.assertEqual(self.tropo("add", "--lines", typed=bad)[0], 1)
        self.assertEqual(self.tropo("add")[0], 1)                   # ключ не из терминала и не из окна
        self.assertEqual(len(pantry.listing()), 1)

    def test_welcome_keeps_the_checked_model(self):
        new = dict(name="Первый", url=self.url, model="m", key=SECRET, keepModel=True)
        self.reply()
        code, said = self.tropo("add", "--lines", typed=json.dumps(new))
        self.assertEqual(code, 0)
        self.assertNotIn("models", said)
        self.assertEqual(len(self.server.calls), 1)
        path, body, auth = self.server.calls[0]
        self.assertEqual((path, body["messages"], auth), ("/chat/completions", pantry.HELLO, "Bearer " + SECRET))
        service, = pantry.summary()["services"]
        self.assertEqual((service["name"], service["state"]), ("Первый", pantry.LIVE))
        self.assertGreater(service["last_ok"], 0)
        self.assertNotIn(SECRET, self.summary())

    def test_command_list(self):
        self.assertIn("Кладовая пуста", self.tropo()[1])
        first, second = self.add(), self.add("два", "2999-01-01")
        self.fail(429, **{"Retry-After": "60"})
        self.reply()
        model.chat([])
        with patch.object(pantry, "_edit", side_effect=PermissionError):            # список видит и не root
            said = self.tropo()[1]
            self.assertIn("отдыхает до", said)
            self.assertIn("живой, последний день 2999-01-01, на нём работали в последний раз", said)
            with patch.object(pantry.time, "time", return_value=time.time() + 61):
                self.assertNotIn("отдыхает", self.tropo()[1])
        self.tropo("up", str(second))
        self.assertEqual([r["id"] for r in pantry.listing()], [second, first])
        self.tropo("up", str(second))
        self.assertEqual([r["id"] for r in pantry.listing()], [second, first])
        self.reply()
        self.fail(402)
        said = self.tropo("check")[1]
        self.assertIn("два: отвечает", said)
        self.assertIn("один: лимит кончился", said)
        self.tropo("remove", str(first))
        self.assertEqual([r["id"] for r in pantry.listing()], [second])
        for bad in (["remove"], ["up", "77"], ["check", "77"]):
            self.assertEqual(self.tropo(*bad)[0], 1)

    def test_file_from_newer_version(self):
        """Откат вернул старый Тропо, а кладовая осталась от нового."""
        self.add()
        for path, mode in ((self.folder / "keys" / "pantry.json", 0o600), (self.folder / "pantry-summary.json", 0o644)):
            data = json.loads(path.read_text())
            data["services"][0]["new"] = data["new"] = 1
            pantry._write(path, data, mode)
        self.assertEqual(pantry.summary()["services"][0]["name"], "один")
        self.assertEqual(pantry.listing()[0]["name"], "один")
        for broken in ("", "[]", '{"services": [{}]}'):
            (self.folder / "pantry-summary.json").write_text(broken)
            self.assertEqual(pantry.summary(), {"last": None, "services": []})

    def test_expiry_and_intervals(self):
        today = date.today()
        with patch.object(pantry, "replacements", return_value=[]) as offers:
            first = self.add(expires=(today + timedelta(days=3)).isoformat())
            self.add("два", (today + timedelta(days=2)).isoformat())
            self.effects.assert_not_called()
            offers.assert_not_called()
            pantry.remove(first)
            self.assertIn("Подходящих находок пока нет", pantry.stock()["alert"])
            self.assertEqual(self.effects.call_count, 1)
            start = (self.folder / "keys/notified").stat().st_mtime
            for seconds, calls in [(21600, 1), (86399, 1), (86400, 2)]:
                with patch.object(pantry.time, "time", return_value=start + seconds):
                    pantry.monitor()
                self.assertEqual(self.effects.call_count, calls)
            self.assertEqual(sum(c.args[-1] == pantry.ALERT for c in self.effects.call_args_list), 2)

    def test_three_rests_and_rejection(self):
        key = self.add()
        for i in range(3):
            self.fail(429, **{"Retry-After": "0"})
            pantry.check(key)
            self.assertEqual(bool(pantry.warning(offers=False)), i == 2)
        self.assertIn("перерывов за неделю: 3", self.tropo()[1])
        with patch.object(pantry, "date") as clock:
            clock.today.return_value = date.today() + timedelta(days=1)
            self.assertFalse(pantry.warning())
            self.fail(401)
            pantry.check(key)
            self.assertTrue(pantry.warning(offers=False))

    def test_forecast_and_retention(self):
        key = self.add()
        self.assertIn("мало данных", self.tropo()[1])
        today = date.today()
        with pantry._edit() as (_, rows):
            rows[0].history = {(today - timedelta(days=n)).isoformat(): {"tokens": 10 * n, "rests": 1}
                               for n in range(1, 16)}
        self.reply()
        self.server.answers[-1][1]["usage"] = {"total_tokens": 6}
        pantry.check(key)
        self.assertEqual(len(pantry._read()[1][0].history), 14)
        text = self.tropo()[1]
        self.assertIn("70 токенов в день", text)
        self.assertIn("перерывов за неделю: 6", text)
        self.assertIn("осталось запросов по ответу: 8", text)
        self.effects.assert_not_called()

    def test_one_notice_with_replacement(self):
        with patch.object(pantry, "replacements", return_value=[{"name": "другой"}]):
            self.add(expires=date.today().isoformat())
            self.effects.assert_called_once()
            self.assertEqual(self.effects.call_args.args[-1], pantry.ALERT)

    def test_warning(self):
        self.assertEqual(pantry.warning(), "")
        first = self.add()
        self.assertEqual(pantry.warning(), "")
        self.add("два")
        self.assertEqual(pantry.warning(), "")
        pantry.remove(first)
        self.fail(402)
        with self.assertRaises(base.TropoError):
            model.chat([])
        self.assertEqual(pantry.warning(), pantry.ALERT)
        off = {"mode": "auto", "improve": False, "update": False}
        with patch.object(daily, "load_config", return_value={"agent": off}), patch.object(daily, "diagnose", return_value=[]), \
                patch.object(daily, "updates", return_value=0), patch.object(daily, "REPORT", self.folder / "report.json"), \
                patch.object(daily.journal, "recent", return_value=[]):
            lines = daily.run(agent.Screen())["lines"]
        self.assertEqual(lines, ["Всё в порядке, чинить нечего.", pantry.warning()])

    def test_dead_and_check(self):
        num = self.add()
        self.fail(401)
        for _ in range(2):
            with self.assertRaisesRegex(base.TropoError, "Проверь ключи") as error:
                model.chat([])
            self.assertNotIn(SECRET, repr(error.exception))
        self.assertEqual(len(self.server.calls), 1)
        self.assertEqual(pantry.listing()[0]["state"], "ключ не подходит")
        self.reply()
        ok, name, elapsed = pantry.check(num)
        self.assertTrue(ok and elapsed > 0)
        self.assertEqual(name, "m")
        self.assertEqual(pantry.listing()[0]["remaining"], 8)
        self.assertEqual(pantry.listing()[0]["state"], "живой")

    def test_rest(self):
        num = self.add()
        for code, wait, value in [(429, 60, "60"), (429, 100, formatdate(time.time() + 100, usegmt=True)),
                                  (429, 86400, "999999"), (429, 3600, ""), (404, 3600, ""), (500, 300, ""),
                                  (200, 300, ""), (0, 300, "")]:
            with self.subTest(code=code), patch.object(pantry, "TIMEOUT", 0.1):
                self.fail(code, **{"Retry-After": value})
                self.assertFalse(pantry.check(num)[0])
                row = pantry.listing()[0]
                self.assertEqual(row["state"], "отдыхает")
                self.assertAlmostEqual(row["until"] - time.time(), wait, delta=2)

    def test_limit_or_too_fast(self):
        num = self.add()
        for error, word in (({"code": "free_daily_limit_exceeded", "type": "insufficient_quota"}, "лимит кончился"),
                            ({"code": "rate_limit_exceeded", "message": "daily quota " + SECRET}, "слишком много"),
                            (SECRET, "слишком много")):
            self.server.answers.append((429, {"error": error}, {}))
            self.assertFalse(pantry.check(num)[0])
            row = pantry.listing()[0]
            self.assertIn(word, row["reason"])
            self.assertNotIn(SECRET, row["reason"])
            self.assertEqual(row["state"], "отдыхает")

    def test_wrong_shape(self):
        self.add()
        self.add("два")
        self.reply('{"wrong": 1}')
        self.reply('{"answer": 42}')
        self.assertEqual(model.ask_json([], {"required": ["answer"]}), {"answer": 42})
        self.assertEqual(pantry.listing()[0]["state"], "отдыхает")
        self.assertEqual([call[1]["messages"] for call in self.server.calls], [[], []])

    def test_redirect(self):
        self.add()
        self.fail(307, Location=self.url + "/other")
        self.reply()
        with self.assertRaises(base.TropoError):
            model.chat([])
        self.assertEqual(len(self.server.calls), 1)

    def test_default(self):
        self.config.write_text(f'[model]\nurl="{self.url}"\nname="local"')
        for stocked in (False, True):
            if stocked:
                self.add()
                self.fail(403)
            self.server.answers.append((200, {"message": {"content": "ответ"}}, {}))
            self.assertEqual(model.chat([]), "ответ")
            self.assertEqual(self.server.calls[-1], ("/api/chat", {
                "model": "local", "messages": [], "stream": False, "think": False, "keep_alive": "2m",
                "options": {"temperature": 0.2, "num_ctx": 8192, "num_predict": 1500}}, None))
        self.assertEqual(json.loads(self.summary())["last"], "agent.toml")

    def test_default_with_key(self):
        key = self.folder / "api.key"
        key.write_text(SECRET)
        self.config.write_text(f'''[model]
provider="openai"
url="{self.url}/v1"
name="m"
key_file="{key}"''')
        self.reply()
        self.assertEqual(model.chat([], {"type": "object"}), "OK")
        self.assertEqual(self.server.calls, [("/v1/chat/completions", {
            "model": "m", "messages": [], "temperature": 0.2, "max_tokens": 1500,
            "response_format": {"type": "json_object"}}, "Bearer " + SECRET)])
        self.assertFalse((self.folder / "keys" / "pantry.json").exists())

    def test_lan_default(self):
        # Второе имя петлевого адреса не разрешено для кладовой.
        url = self.url.replace("127.0.0.1", "127.1")
        with self.assertRaises(base.TropoError):
            pantry.add("дом", url, "m", SECRET)
        self.config.write_text(f'[model]\nprovider="openai"\nurl="{url}"\nname="m"\nkey_file="{self.folder}/missing"')
        self.reply()
        with patch.object(urllib.request, "proxy_bypass", return_value=True):
            self.assertEqual(model.chat([]), "OK")

    def test_retry_default(self):
        self.config.write_text(f'[model]\nurl="{self.url}"\nname="local"')
        self.add()
        self.fail(402)
        done = json.dumps({"why": "готово", "action": "finish", "args": {}})
        for content in ("?", done):
            self.server.answers.append((200, {"message": {"content": content}}, {}))
        self.assertEqual(agent.run("цель", agent.Screen(), "тест").summary, "готово")
        self.assertEqual(len(self.server.calls), 3)
        self.assertEqual(self.server.calls[-1][1]["messages"][-2]["content"], "?")

    def test_hint(self):
        self.add()
        self.fail(402)
        for provider, hint in (("ollama", "sudo tropo model auto"), ("openai", "404")):
            self.config.write_text(f'[model]\nurl="{self.url}"\nname="m"\nprovider="{provider}"\n'
                                   f'key_file="{self.folder}/missing"')
            self.server.answers.append((404, {"error": "model " + SECRET}, {}))
            with self.assertRaisesRegex(base.TropoError, hint) as error:
                model.chat([])
            self.assertNotIn(SECRET, str(error.exception))

    def test_limits(self):
        num = self.add()
        self.server.answers.append((200, "slow", {}))
        with patch.object(pantry, "TIMEOUT", 0.2):
            ok, _, elapsed = pantry.check(num)
        self.assertFalse(ok)
        self.assertLess(elapsed, 1)
        self.reply("x" * pantry.MAX_RESPONSE)
        self.assertFalse(pantry.check(num)[0])

    def test_public(self):
        self.assertEqual(pantry.summary(), {"last": None, "services": []})
        self.add()
        (self.folder / "keys" / "pantry.json").unlink()
        (self.folder / "keys" / "pantry.lock").unlink()
        with patch.object(pantry, "_edit", side_effect=PermissionError):
            self.assertEqual(pantry.summary()["services"][0]["name"], "один")

    def test_codex_cannot_read_keys(self):
        from tropo import codex
        self.assertIn(f"InaccessiblePaths=-{base.STATE}/keys", codex.BOX)

    def test_files_and_order(self):
        first = self.add()
        old = self.add("два", (date.today() - timedelta(days=1)).isoformat())
        pantry.move(old, 1)
        self.assertEqual(pantry.listing()[0]["id"], old)
        self.reply()
        self.assertEqual(model.chat([]), "OK")
        self.assertEqual(json.loads(self.summary())["last"], first)
        pantry.remove(first)
        self.assertEqual(pantry.listing()[0]["state"], "срок вышел")
        info = (self.folder / "keys" / "pantry.json").stat()
        self.assertEqual(info.st_mode & 0o777, 0o600)
        self.assertEqual((self.folder / "keys").stat().st_mode & 0o777, 0o700)
        self.assertEqual(info.st_uid, os.geteuid())
        self.assertEqual((self.folder / "pantry-summary.json").stat().st_mode & 0o777, 0o644)
        self.assertNotIn(SECRET, self.summary() + repr(pantry.listing()) + repr(pantry._read()[1]))
        self.assertNotIn(self.url, self.summary())

    def test_bad_url(self):
        for url in ("http://example.org", "https://login@example.org", "http://localhost.example.org", "file:///a"):
            with self.assertRaises(base.TropoError):
                pantry.add("имя", url, "m", SECRET)

    def test_processes(self):
        ctx = multiprocessing.get_context("spawn")
        barrier = ctx.Barrier(2)
        workers = [ctx.Process(target=insert, args=(self.folder, barrier, n)) for n in ("a", "b")]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join(15)
            self.assertEqual(worker.exitcode, 0)
        self.assertEqual({row["name"] for row in pantry.listing()}, {"a", "b"})

    def test_usage_today_by_key(self):
        first, second = self.add(), self.add("два")
        self.reply()
        pantry.check(first)
        self.assertNotIn("токен", self.tropo()[1])
        for key, usage in ((first, {"total_tokens": 10}), (second, {"prompt_tokens": 7, "completion_tokens": 2}),
                           (first, {"total_tokens": 5}), (first, {"total_tokens": True}), (first, {})):
            self.reply()
            self.server.answers[-1][1]["usage"] = usage
            self.assertTrue(pantry.check(key)[0])
        self.assertEqual([s["tokens"] for s in pantry.summary()["services"]], [15, 9])
        text = self.tropo()[1]
        self.assertIn("токенов сегодня: 15", text)
        self.assertIn("токенов сегодня: 9", text)
        with patch.object(pantry, "date") as clock:
            clock.today.return_value = date.today() + timedelta(days=1)
            self.assertNotIn("токен", self.tropo()[1])
            self.reply()
            self.server.answers[-1][1]["usage"] = {"total_tokens": 3}
            pantry.check(first)
            self.assertEqual([s["tokens"] for s in pantry.summary()["services"]], [3, None])

    def test_usage_overlapping_requests(self):
        self.add()
        a, b = pantry._snapshot()[0], pantry._snapshot()[0]
        for row in (a, b):
            self.reply()
            self.server.answers[-1][1]["usage"] = {"total_tokens": 7}
            pantry.request(row, [], None, 5)
        pantry._save(a)
        pantry._save(b)
        self.assertEqual(pantry.summary()["services"][0]["tokens"], 14)

    def test_repair_response_without_retry(self):
        self.add()
        self.reply('{"action":"disk_usage"}')
        schema = agent._schema(["disk_usage", "restart_unit"])
        self.assertEqual(model.ask_json([], schema), {"why": "", "action": "disk_usage", "args": {}})
        self.assertEqual(len(self.server.calls), 1)
        self.assertIsNone(model._answer('{"action":"restart_unit","args":{"unit":"x"}}', schema))

    def test_usage_includes_rejected_answer(self):
        self.add()
        self.add("два")
        self.reply('{"wrong": true}')
        self.server.answers[-1][1]["usage"] = {"total_tokens": 12}
        self.reply('{"answer": 42}')
        self.assertEqual(model.ask_json([], {"required": ["answer"]}), {"answer": 42})
        self.assertEqual([row["tokens"] for row in pantry.summary()["services"]], [12, None])

    def test_find_form_and_choice(self):
        from tropo import finds

        page = self.url + "/pricing"
        item = dict(title="Проба: бесплатно", url=page, api=True, kind="free", confirmed=date.today().isoformat(),
                    ends="2999-12-31", connect=dict(url="https://other.example", model="fake"))
        self.enterContext(patch.object(finds, "DB", self.folder / "finds.db"))
        self.enterContext(patch.object(finds, "FINDS", self.folder))
        self.enterContext(patch.object(finds, "WHY", self.folder / "state"))
        self.enterContext(patch.object(finds, "addresses", return_value=["https://feed.test"]))
        self.enterContext(patch.object(finds, "fetch", return_value=json.dumps(item)))
        finds.refresh()
        form = finds.form(page)
        self.assertEqual(form, dict(name="Проба", page=page, url="", model="", expires=""))
        self.assertFalse(finds.fresh()[0]["connected"])
        key_form = (Path(__file__).parents[2] / "src/desktop/window/KeyForm.qml").read_text()
        for hint in ("Скопируй адрес из поля Base URL", "API или Quickstart", "начинается с https://"):
            self.assertIn(hint, key_form)
        self.reply()
        self.server.answers.append((200, {"data": [{"id": x} for x in (SECRET, "<html>", "org/a:free")]}, {}))
        self.reply()
        form.update(url=" " + self.url + "/v1/chat/completions/ ", key=" " + SECRET + " ", model="first")
        output = io.StringIO()
        with patch.object(sys, "stdin", io.StringIO(json.dumps(form) + "\n1\n")), contextlib.redirect_stdout(output):
            cli.keys_add(True)
        self.assertIn('"models": ["org/a:free"]', output.getvalue())
        self.assertNotIn(SECRET, output.getvalue() + self.summary())
        self.assertEqual([call[0] for call in self.server.calls], ["/v1/chat/completions", "/v1/models", "/v1/chat/completions"])
        self.assertTrue(all(call[2] == "Bearer " + SECRET for call in self.server.calls))
        self.assertEqual(pantry.listing()[0]["model"], "org/a:free")
        self.assertTrue(finds.fresh()[0]["connected"])
        pantry.remove(1)
        self.assertFalse(finds.fresh()[0]["connected"])

    def test_before_send(self):
        for path, key in [("/pricing", SECRET), ("/docs/api", SECRET), ("/v1", '"' + SECRET + '"'), ("", "a b")]:
            with self.subTest(path), self.assertRaises(base.TropoError):
                pantry.add("Demo", self.url + path, "manual", key, ask=True)
        with self.assertRaisesRegex(base.TropoError, "Base URL"):
            pantry.add("Demo", "https://docs.example.org/guide", "manual", SECRET, ask=True)
        self.assertEqual(pantry.domain("www.example.co.uk"), pantry.domain("api.example.co.uk"))
        self.assertNotEqual(pantry.domain("a.co.uk"), pantry.domain("b.co.uk"))
        self.assertNotEqual(pantry.domain("a.github.io"), pantry.domain("b.github.io"))
        self.assertNotEqual(pantry.domain("example.com"), pantry.domain("example.com.evil.org"))
        questions = []
        page = "https://example.org/free"
        with self.assertRaises(base.TropoError):
            pantry.add("Demo", self.url, "m", SECRET, ask=True, page=page, confirm=questions.append)
        self.assertEqual(questions, ["Ключ уйдёт на 127.0.0.1, это не сайт сервиса. Точно?"])
        self.assertFalse(self.server.calls)
        # Находка из бота: сайт сервиса знает только человек, его и спрашиваем.
        bot = "https://t.me/bot?start=n1"
        with self.assertRaises(base.TropoError):
            pantry.add("Demo", self.url, "m", SECRET, ask=True, page=bot, confirm=questions.append)
        self.assertIn("Это адрес того сервиса, где ты его взял?", questions[-1])
        self.assertFalse(self.server.calls)
        self.reply()
        pantry.add("Demo", self.url, "m", SECRET, ask=True, page=page, confirm=lambda _: True)
        self.assertEqual(len(self.server.calls), 1)
        self.reply()
        pantry.add("Demo", self.url, "m", SECRET, ask=True, page=bot, confirm=lambda _: True)
        self.assertNotIn(pantry.site_id(bot), pantry.summary()["services"][-1]["sites"])

    def test_redirect_and_unusable_models(self):
        other = self.url.replace("127.0.0.1", "localhost") + "/other"
        self.fail(307, Location=other)
        with self.assertRaises(base.TropoError):
            pantry.add("Demo", self.url, "manual", SECRET, ask=True)
        for response in [(302, {}, {"Location": other}), (404, {}, {}), (200, b"[" * 5000, {}),
                         (200, b"x" * (10 * 1024 * 1024), {}), (200, {"data": [None, {}, 1]}, {})]:
            self.reply()
            self.server.answers.append(response)
            start = time.monotonic()
            pantry.add("Demo", self.url, "manual", SECRET, ask=True, choose=self.fail)
            self.assertLess(time.monotonic() - start, 3)
            self.assertEqual(pantry.listing()[-1]["model"], "manual")
        self.assertEqual(len(self.server.calls), 11)
        self.assertNotIn("/other", [call[0] for call in self.server.calls])

    def test_empty_model(self):
        for names, answer, expected in [(["a", "b"], "2", "b"), ([], "manual", "manual")]:
            for keep in (True, False):
                self.server.calls.clear()
                self.server.answers.append((200 if names else 404, {"data": [{"id": x} for x in names]}, {}))
                self.reply()
                form = dict(name="Demo", url=self.url, key=SECRET, model="", keepModel=keep)
                code, said = self.tropo("add", "--lines", typed=json.dumps(form) + "\n" + answer + "\n")
                self.assertEqual(code, 0, said)
                self.assertEqual(json.loads(said.splitlines()[1]), {"models": names, "required": True})
                self.assertEqual([call[0] for call in self.server.calls], ["/models", "/chat/completions"])
                self.assertTrue(all(call[2] == "Bearer " + SECRET for call in self.server.calls))
                self.assertEqual(self.server.calls[-1][1]["model"], expected)
                self.assertEqual(pantry.listing()[-1]["model"], expected)

    def test_empty_model_confirmation(self):
        questions = []
        with self.assertRaisesRegex(base.TropoError, "Ключ не отправлен"):
            pantry.add("Demo", self.url, "", SECRET, ask=True, page="https://example.org/free",
                       confirm=questions.append, choose=lambda _: 1)
        self.assertEqual(questions, ["Ключ уйдёт на 127.0.0.1, это не сайт сервиса. Точно?"])
        self.assertFalse(self.server.calls)

    def test_guess(self):
        import socket

        from tropo import guess

        def local(host, deadline):
            hosts.append(host)
            return socket.create_connection(self.server.server_address, timeout=1)

        hosts = []
        self.enterContext(patch.object(guess, "_connect", local))
        page = "https://docs.example.org/pricing"
        self.server.answers.extend([(302, {}, {"Location": self.url + "/other"}), (200, b"<html>", {}),
                                    (200, {"data": [{"id": "ignore"}]}, {})])
        code, said = self.tropo("guess", page)
        self.assertEqual((code, json.loads(said)), (0, {"url": "https://example.org/v1"}))
        self.assertEqual(hosts, ["api.example.org", "example.org", "example.org"])
        self.assertEqual([x[0] for x in self.server.calls], ["/v1/models", "/api/v1/models", "/v1/models"])
        for status in (401, 403):
            self.server.answers.append((status, {"error": "key required"}, {}))
            self.assertEqual(guess.guess(page), "https://api.example.org/v1")
        self.server.answers.extend([(404, {}, {}), (401, b"<html>", {}), (200, b" " * guess.LIMIT + b"{}", {})])
        self.assertFalse(guess.guess(page))
        self.server.answers.extend([(200, "slow", {})] * 3)
        with patch.object(guess, "PER_ADDRESS", 0.1), patch.object(guess, "TOTAL", 0.15):
            start = time.monotonic()
            self.assertFalse(guess.guess(page))
            self.assertLess(time.monotonic() - start, 0.5)
        self.assertTrue(all(auth is None for _, _, auth in self.server.calls))

    def test_guess_private(self):
        from tropo import guess

        with patch.object(guess.socket, "getaddrinfo") as lookup, patch.object(guess.socket, "socket") as connect:
            for host in ("localhost", "x.local", "192.168.1.2", "8.8.8.8", "[::1]", "server", "a.internal"):
                self.assertFalse(guess.guess("https://" + host))
            lookup.assert_not_called()
            for ip in ("10.0.0.1", "127.0.0.1", "::1", "fe80::1"):
                lookup.return_value = [(2, 1, 6, "", (ip, 443))]
                self.assertFalse(guess.guess("https://service.example.org"))
            connect.assert_not_called()

    def test_find_terminal(self):
        page = self.url + "/free"
        self.enterContext(patch.object(cli, "root"))
        for guessed in (self.url, ""):
            self.server.calls.clear()
            self.server.answers.append((200, {"data": [{"id": "choice"}]}, {}))
            self.reply()
            form = dict(name="Demo", page=page, model="", url="", expires="")
            out = io.StringIO()

            def key(prompt, output=out):
                self.assertIn(self.url, output.getvalue())
                self.assertFalse(self.server.calls)
                return SECRET

            with patch.object(cli.finds, "form", return_value=form), patch.object(cli.guess, "guess", return_value=guessed), \
                    patch.object(cli.getpass, "getpass", key), contextlib.redirect_stdout(out), \
                    patch("builtins.input", side_effect=["1"] if guessed else [self.url, "1"]):
                self.assertEqual(cli.main(["keys", "add", "--find", page]), 0)
            self.assertNotIn(SECRET, out.getvalue())
            self.assertEqual(pantry.listing()[-1]["model"], "choice")
