"""Справка малыша: отвечает без ключа и сети, не обещает лишнего, находит по-человечески заданный вопрос."""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from tropo.malysh import desk, launch, memory, spravka, talk

BLIND = json.loads(Path(__file__).with_name("spravka_voprosy.json").read_text(encoding="utf-8"))  # их писали, не видя справки


class Pages(unittest.TestCase):
    def setUp(self):
        self.book = spravka.book()
        self.rows = list(self.book.answers.values())
        self.names = {row["otvet"]: row["id"] for row in self.rows}

    def test_every_own_question(self):
        self.assertEqual(len(self.names), len(self.rows))
        for row in self.rows:
            for question in row["voprosy"]:
                self.assertEqual(self.names.get(self.book.answer(question)), row["id"], question)
                self.assertEqual(self.names.get(self.book.answer(question.capitalize() + "?")), row["id"], question)

    def test_every_page_has_phrases(self):
        phrases = json.loads((spravka.HERE / "spravka_frazy.json").read_text(encoding="utf-8"))
        self.assertEqual(list(phrases), [row["id"] for row in self.rows])
        blind = {ask["text"].casefold() for ask in BLIND}
        self.assertFalse([p for many in phrases.values() for p in many if p.casefold() in blind])     # иначе проверка ниже врёт

    def test_blind_questions(self):
        found = first = 0
        for ask in BLIND:
            said = self.names.get(self.book.answer(ask["text"]))
            self.assertTrue(said is None or said in ask["id"], ask["text"])       # сам, без нейросети, мимо не отвечает
            near = [row["id"] for row in self.book.search(ask["text"], 12)]
            found += bool(set(near) & set(ask["id"]))
            first += bool(set(near[:3]) & set(ask["id"]))
        self.assertGreaterEqual(found, 270)    # из 280
        self.assertGreaterEqual(first, 262)

    def test_advice_works(self):
        """Советуем написать малышу фразу: он обязан её понять сам."""
        many = 0
        for row in self.rows:
            for phrase in re.findall(r"[Нн]апиши мне(?:, например,)? «([^»]+)»", row["otvet"]):
                many += 1
                with tempfile.TemporaryDirectory() as home, patch.dict("os.environ", HOME=home, XDG_STATE_HOME=home), \
                        patch.object(desk, "sh", return_value=(0, "")):
                    known = desk.quick(phrase) or desk.quick(phrase, alone=True) or memory.command(phrase)
                self.assertTrue(known or phrase in ("удали", "запомни, что я люблю чай"), f"{row['id']}: {phrase}")
                for name, args in known if isinstance(known, list) else ():
                    if name == "open_app":     # и открывать это ему не запрещено
                        for program in desk.KNOWN.get(args["name"].casefold(), ()):
                            self.assertFalse(launch._closed(program), phrase)
        self.assertGreater(many, 30)

    def test_odd_input(self):
        for text in ("", " ", "?", "как", "не", "а" * 5000, "\0", "🙂", "[]';,.", "как " * 300):
            self.assertIsInstance(self.book.search(text), list)
            self.assertIsNone(self.book.answer(text))


class Talk(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for it in (patch.dict("os.environ", HOME=tmp.name, XDG_STATE_HOME=tmp.name),
                   patch.object(desk, "sh", return_value=(0, ""))):
            it.start()
            self.addCleanup(it.stop)

    def test_answers_alone(self):
        with patch.object(talk, "_think", side_effect=AssertionError("Вызвана нейросеть")):
            done = talk.answer("Как переименовать файл?")
        self.assertIn("F2", done.say)

    def test_offers_near_without_key(self):
        with patch.object(talk, "_think", side_effect=talk.Trouble("Нужен ключ.")):
            done = talk.answer("слушай а как мне файлик переименовать то")
            self.assertIn("как переименовать файл", done.say)
            self.assertIn("Нужен ключ.", done.say)
            self.assertEqual(talk.answer("привет").say, "Нужен ключ.")
        self.assertEqual(memory._read()["turns"], [])

    def test_pages_go_to_model(self):
        seen = []

        def ask(messages, **_):
            seen.append(messages[-1]["content"])
            return {"content": "Нажми F2."}

        with patch.object(talk, "ask", side_effect=ask):
            talk.answer("слушай а как мне файлик переименовать то")
            talk.answer("привет, это я")
        self.assertIn("Из справки", seen[0])
        self.assertIn("F2", seen[0])
        self.assertNotIn("Из справки", seen[1])
        self.assertNotIn("Из справки", json.dumps(memory._read(), ensure_ascii=False))     # в память только слова человека


if __name__ == "__main__":
    unittest.main()
