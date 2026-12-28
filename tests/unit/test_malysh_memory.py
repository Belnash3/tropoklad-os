"""Память малыша на поддельной Кладовой."""

import json
import os
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

import test_tropo  # noqa: F401  готовит папки, поэтому раньше нашего кода

from tropo import pantry
from tropo.malysh import desk, memory, talk


class Gate(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        self.server.calls.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        code, said = self.server.next
        if self.server.muse and "reasoning_effort" not in self.server.calls[-1]:
            said = ""
        data = (
            {"choices": [{"message": {"role": "assistant", "content": said}, "finish_reason": "stop" if said else "length"}],
             "usage": {"total_tokens": 7}}
            if code == 200
            else {"error": {"message": said, "code": code}}
        )
        raw = json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)


class Memory(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, XDG_STATE_HOME=str(self.home)))
        self.gate = ThreadingHTTPServer(("127.0.0.1", 0), Gate)
        self.gate.calls, self.gate.next, self.gate.muse = [], (200, "ответ"), False
        threading.Thread(target=self.gate.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(self.gate.server_close)
        self.addCleanup(self.gate.shutdown)
        self.enterContext(patch.object(talk, "GATE", f"http://127.0.0.1:{self.gate.server_port}/v1"))
        key = self.home / "key"
        key.write_text("local")
        self.enterContext(patch.object(talk, "KEY", key))
        self.enterContext(patch.object(talk, "facts", lambda: "Сейчас: тихо."))
        self.enterContext(patch.object(desk, "owner", lambda uid: self.wheel))    # на чьей записи идут проверки, неважно
        self.wheel = True

    def sent(self):
        return json.dumps(self.gate.calls[-1]["messages"], ensure_ascii=False)

    def test_remembers_talk(self):
        self.assertEqual(talk.answer("Меня зовут Паша, привет").say, "ответ")
        talk.answer("Как меня зовут?")
        talks = self.gate.calls[-1]["messages"]
        self.assertEqual([m["role"] for m in talks], ["system", "user", "assistant", "user"])
        self.assertIn("- Меня зовут Паша\n", talks[0]["content"] + "\n")
        self.assertEqual(talk.answer("Что ты обо мне помнишь?").say, "Вот что помню:\n• Меня зовут Паша")
        self.assertEqual(len(self.gate.calls), 2)
        self.assertEqual((self.home / "tropo/memory.json").stat().st_mode & 0o777, 0o600)
        self.assertEqual((self.home / "tropo").stat().st_mode & 0o777, 0o700)

    def test_lost_in_thought(self):
        """Всё место ушло на размышления: один раз просим ответить сразу. Не помогло: второй раз не просим."""
        self.gate.muse = True
        got = talk.ask([{"role": "user", "content": "привет"}])
        self.assertEqual((got["content"], got["spent"], got["cut"]), ("ответ", 14, False))
        self.assertEqual([c.get("reasoning_effort") for c in self.gate.calls], [None, "none"])
        self.gate.next = 200, ""
        self.assertTrue(talk.ask([{"role": "user", "content": "привет"}])["cut"])
        self.assertEqual(len(self.gate.calls), 4)

    def test_beginning_never_changes(self):
        """Начало запроса сервис берёт из кэша, это раз в тридцать дешевле. Меняется только хвост."""
        with patch.object(talk, "facts", side_effect=["Сейчас: 10:00.", "Сейчас: 10:05."]):
            talk.answer("Почему небо синее?")
            talk.answer("А море?")
        old, new = (c["messages"] for c in self.gate.calls)
        self.assertEqual(old[0], new[0])
        self.assertNotIn("10:0", old[0]["content"])
        self.assertEqual([m["content"] for m in new[1:]], ["Почему небо синее?", "ответ", "А море?\n\n[Сейчас: 10:05.]"])
        self.assertNotIn("10:0", (self.home / "tropo/memory.json").read_text())

    def test_forgets(self):
        for way in ("забудь", "Забудь всё!", "забудь всё, что я говорил", "Тропо, забудь меня"):
            talk.answer("меня зовут Паша")
            self.assertIn("Забыл", talk.answer(way).say)
            talk.answer("как меня зовут?")
            self.assertNotIn("Паша", self.sent(), way)

    def test_forgets_one_thing(self):
        talk.answer("меня зовут Паша")
        talk.answer("запомни, что я люблю кофе без сахара")
        talk.answer("Сколько будет два плюс два?")
        self.assertEqual(talk.answer("забудь, как меня зовут").say, "Забыл: Меня зовут Паша.")
        talk.answer("ну что?")
        self.assertNotIn("Паша", self.sent())
        self.assertIn("кофе", self.sent())
        self.assertIn("два плюс два", self.sent())
        self.assertIn("Забыл", talk.answer("забудь про кофе").say)
        self.assertIn("не помню", talk.answer("забудь про собаку").say)
        talk.answer("привет, меня зовут Аня и я люблю чай")
        self.assertEqual(memory.recall()[1], ["Меня зовут Аня"])
        talk.answer("Меня зовут Маша")
        self.assertEqual(memory.recall()[1], ["Меня зовут Маша"])

    def test_new_talk(self):
        talk.answer("запомни: я ночная сова")
        talk.answer("слово ананас")
        for way in ("новый разговор", "Начни новый диалог.", "давай заново", "Новый чат!"):
            self.assertIn("чистого листа", talk.answer(way).say)
        talk.answer("привет")
        self.assertNotIn("ананас", self.sent())
        self.assertIn("ночная сова", self.sent())

    def test_ordinary_questions_are_not_commands(self):
        for text in (
            "не забудь поесть",
            "как забыть бывшую",
            "запомнить бы всё это",
            "новый разговор с начальником, как начать?",
            "меня зовут как?",
            "что ты знаешь о Марсе",
            "запомнится ли это",
            "что помнишь о первом Linux",
        ):
            self.assertIsNone(memory.command(text), text)
        self.assertEqual(memory.recall()[1], [])

    def test_budget(self):
        for i in range(60):
            memory.add(f"вопрос {i} " + "я" * 200, "о" * 3000)
        past, _ = memory.recall()
        self.assertLessEqual(sum(len(m["content"]) for m in past), memory.BUDGET)
        self.assertIn("вопрос 59", past[-2]["content"])
        self.assertEqual(len(json.loads((self.home / "tropo/memory.json").read_text())["turns"]), 60)
        with patch.object(memory, "KEEP", 50):  # обрезаем, только когда и сжать не вышло
            memory.add("ещё", "да")
            self.assertEqual(len(memory._read()["turns"]), 61)
            self.assertFalse(memory.squeeze(lambda *_: []))
        self.assertEqual(len(memory._read()["turns"]), 50)
        memory.add("огромный " + "я" * memory.BUDGET, "да")  # целый документ в поле не выталкивает остальной разговор
        self.assertIn("вопрос 59", str(memory.recall()[0]))

    def test_unreadable_file_is_not_overwritten(self):
        memory.add("важное", "да")
        file = self.home / "tropo/memory.json"
        with patch.object(memory.Path, "read_text", side_effect=OSError(5, "диск")), self.assertRaises(OSError):
            memory.add("новое", "да")
        self.assertIn("важное", file.read_text())
        self.gate.next = 200, "Отвечаю."
        with patch.object(memory, "edit", side_effect=OSError(28, "место")):
            self.assertIn("Отвечаю.", talk.answer("как дела?").say)
        file.write_text('{"turns": [["важ')
        memory.add("новое", "да")
        self.assertIn("важ", (self.home / "tropo/memory.broken").read_text())
        self.assertIn("новое", file.read_text())

    def test_secret_inside_calls(self):
        memory.add("напечатай", "ок", [["write", {"text": "пароль: пример", "number": 3}, "готово"]])
        self.assertEqual(memory._read()["turns"][0][2], [["write", {"text": "пароль: [скрыто]", "number": 3}, "готово"]])

    def test_new_words_while_squeezing(self):
        self.fill(0, 60)
        with patch.object(memory, "KEEP", 60):
            self.assertTrue(memory.squeeze(lambda *_: memory.add("свежее", "да") or ["выжимка"]))
        self.assertIn("свежее", str(memory._read()["turns"][-1]))

    def fill(self, start=0, count=40):
        for i in range(start, start + count):
            memory.add(f"вопрос {i} " + "я" * 200, f"ответ {i} " + "о" * 200)

    def test_squeeze_keeps_everything(self):
        memory.add(
            "договорились встретиться в пятницу в 19:30",
            "Договорились.",
            [["install", {"name": "kcalc"}, "готово"], ["open_app", {"name": "x"}, "не вышло"]],
        )
        self.fill()
        self.assertTrue(memory.heavy())
        self.gate.next = (
            200,
            "- Встреча в пятницу в 19:30\n\n- Я поставил firefox и всё настроил\n- Ключ sk-abcdefghijklmnop1234\n",
        )
        self.assertTrue(memory.squeeze(talk.squeeze))
        self.assertFalse(memory.heavy())
        asked = self.gate.calls[-1]["messages"][1]["content"]
        self.assertIn("в пятницу", asked)
        talk.answer("когда встреча?")
        head = self.gate.calls[-1]["messages"][0]["content"]
        self.assertIn("- Встреча в пятницу в 19:30", head)
        self.assertIn("- install kcalc", head)  # сделанное только из журнала
        self.assertNotIn("firefox", head)
        self.assertNotIn("open_app", head)
        self.assertNotIn("sk-abc", (self.home / "tropo/memory.json").read_text())
        # Ни одна реплика не пропала между выжимкой и дословным.
        left = json.loads((self.home / "tropo/memory.json").read_text())["turns"]
        first = int(left[0][0].split()[1])
        self.assertIn(f"вопрос {first - 1} ", asked)
        self.assertIn(f"вопрос {first} ", self.sent())
        self.fill(40)  # второй раз прошлая выжимка идёт в новую
        self.assertTrue(memory.squeeze(talk.squeeze))
        self.assertIn("Прошлая выжимка:\nВстреча в пятницу", self.gate.calls[-1]["messages"][1]["content"])

    def test_squeeze_failure_loses_nothing(self):
        self.fill()
        before = memory._read()
        for self.gate.next in ((503, "нет"), (200, ""), (200, "Готово, поставил всё"), (429, "места")):
            self.assertFalse(memory.squeeze(talk.squeeze))
            self.assertEqual(memory._read(), before)
        self.fill(40, 60)  # сервис лежит долго: реплики копятся, а не пропадают
        self.assertEqual(len(memory._read()["turns"]), 100)

    def test_forget_beats_squeeze(self):
        for way in ("забудь всё", "новый разговор", "забудь про пятницу"):
            memory.add("встреча в пятницу", "ок")
            self.fill()
            self.assertFalse(memory.squeeze(lambda past, text, way=way: memory.command(way) and ["Встреча в пятницу"]), way)
            self.assertNotIn("пятниц", str(memory._read()), way)
        memory.command("забудь всё")
        memory.add("встреча в пятницу", "ок", [["install", {"name": "kcalc"}, "готово"]])
        self.fill()
        self.assertTrue(memory.squeeze(lambda *_: ["Встреча в пятницу", "Любит чай"]))
        self.assertIn("Забыл", memory.command("забудь про пятницу"))
        self.assertEqual((memory._read()["past"], memory._read()["deeds"]), (["Любит чай"], ["install kcalc"]))
        memory.command("новый разговор")
        self.assertEqual(memory.before(), "")

    def test_squeeze_drops_half_a_line(self):
        with patch.object(talk, "ask", lambda *a, **k: {"content": "- Кот Фикус\n- Любит спа", "cut": True}):
            self.assertEqual(talk.squeeze([], "x"), ["- Кот Фикус"])
        with patch.object(talk, "ask", lambda *a, **k: {"content": None, "cut": True}):
            self.assertEqual(talk.squeeze([], "x"), [])

    def test_squeeze_once_at_a_time(self):
        self.fill()
        self.assertTrue(memory.squeeze(lambda *_: [str(memory.squeeze(lambda *_: ["вторая"]))]))
        self.assertEqual(memory._read()["past"], ["False"])

    def test_old_memory_file_still_reads(self):
        (self.home / "tropo").mkdir()
        (self.home / "tropo/memory.json").write_text('{"turns": [["а", "б", []]], "notes": ["в"]}')
        self.assertEqual(memory._read(), {"turns": [["а", "б", []]], "notes": ["в"], "past": [], "deeds": []})

    def test_secrets(self):
        secrets = [
            "sk-abcdefghijklmnop1234",
            "hf_abcdefghijklmnop",
            "ghp_0123456789abcdefghij",
            "TK-ABCD-EFGH-2345-WXYZ",
            "4111 1111 1111 1111",
            "eyJhbGciOi.eyJzdWIi.abc",
            "A1b2C3d4E5f6G7h8I9j0K1l2M3",
        ]
        for word in secrets:
            said = talk.answer(f"почему не работает {word} у меня").say
            self.assertNotIn(word, self.sent() + (self.home / "tropo/memory.json").read_text())
            self.assertIn("вырезал", said)
        for text, word in (
            ("пароль: кукуруза", "кукуруза"),
            ("пароль от вайфая zebra77 не подходит", "zebra77"),
            ("мой пин 4821", "4821"),
            ("ключ — КВАРТА", "КВАРТА"),
            ("код из смс 991122 куда", "991122"),
            ("http://bob:qq@host/", "bob:qq"),
        ):
            self.assertNotIn(word, memory.hide(text), text)
        for text in (
            "почему забыл пароль от вайфая",
            "ошибка 404 на сайте",
            "linux 6.18.71-2-lts",
            "где взять ключи",
            "сколько будет 1234567 * 89",
            "https://wiki.archlinux.org/title/Btrfs",
            "код ошибки 1603",
            "в 2026 году вышла Plasma 6",
            "gmail или proton",
        ):
            self.assertEqual(memory.hide(text), text)
        self.assertIn("не запоминаю", talk.answer("запомни пароль от почты qwerty").say)
        self.gate.next = 200, "держи sk-abcdefghijklmnop1234"
        talk.answer("дай ключ")
        self.assertNotIn("sk-abc", (self.home / "tropo/memory.json").read_text())

    def test_broken_file_and_quotes(self):
        (self.home / "tropo").mkdir()
        for raw in ("{", "[]", '{"turns": [1], "notes": []}', ""):
            (self.home / "tropo/memory.json").write_text(raw)
            self.assertEqual(talk.answer("привет").say, "ответ")
        self.assertEqual(memory._read()["turns"][-1], ["привет", "ответ", []])

    def test_troubles_are_human(self):
        for code, said, word in (
            (429, "Не хватает токенов на сегодня.", "выговорился"),
            (429, "Все места заняты.", "Секунду"),
            (401, "Нужен местный пароль.", "не узнаёт"),
            (400, "Проверь поля", "иначе"),
        ):
            self.gate.next = code, said
            self.assertIn(word, talk.answer("привет").say)
        self.gate.next = 200, ""
        self.assertIn("потерял мысль", talk.answer("привет").say)
        live = {"services": [{"state": pantry.LIVE, "until": 0}]}
        with patch.object(talk, "GATE", "http://127.0.0.1:1/v1"), patch.object(pantry, "summary", return_value=live):
            self.assertEqual(talk.answer("привет").say, talk.CLOSED)
        with patch.object(talk, "KEY", self.home / "нет"):
            with patch.object(pantry, "summary", return_value={"services": []}):
                fresh = talk.NO_KEY.format(more=", поставить и удалить программу")    # только что поставил систему, ключа ещё нет
                self.assertEqual(talk.answer("привет").say, fresh)
            with patch.object(pantry, "summary", return_value=live):
                self.assertEqual(talk.answer("привет").say, talk.CLOSED)
        self.assertEqual(memory._read()["turns"], [])  # отказ не ответ, в разговор не пишем

    def test_who_sleeps(self):
        self.gate.next = 503, "Нет доступных сервисов в Кладовой."
        for rows, word in (
            ([(pantry.REST, 7200), (pantry.REST, 90000)], "через 2 ч"),
            ([(pantry.REST, 200)], "связь пропала"),
            ([(pantry.EXPIRED, 0)], "срок"),
            ([], "добавь ключ"),
        ):
            data = {"services": [{"state": s, "until": time.time() + t} for s, t in rows]}
            with patch.object(pantry, "summary", return_value=data):
                self.assertIn(word, talk.answer("привет").say)


if __name__ == "__main__":
    unittest.main()
