import gzip
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

XML = """<components>
<component><pkgname>cut</pkgname><name>Cut</name><summary>Video editor</summary>
<summary xml:lang="ru">&lt;b&gt;Видеоредактор&lt;/b&gt;
https://example.org</summary></component>
<component><pkgname>studio</pkgname><name>Studio</name><name xml:lang="ru">Монтаж видео</name></component>
<component><pkgname>art</pkgname><name>Art</name><keywords xml:lang="ru"><keyword>рисование</keyword></keywords></component>
<component><pkgname>sound</pkgname><name>Sound</name><description><p>Music player</p></description></component>
<component><pkgname>skype</pkgname><name>Скайп</name></component>
</components>"""


class Programs(unittest.TestCase):
    def setUp(self):
        from tropo import programs
        self.programs = programs
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.path = root / "extra.xml.gz"
        self.path.write_bytes(gzip.compress(XML.encode()))
        self.enterContext(patch.object(programs, "CATALOG", root))
        repo = self.enterContext(patch.object(programs, "sh")).return_value
        repo.ok = True
        repo.out = "extra cut 1\nextra studio 1\nextra art 1\nextra sound 1\nother skype 1\ncore nano 1"

    def test_words(self):
        for query, expected in [("программа для монтажа", ["studio", "cut"]), ("монтировать видео", ["studio", "cut"]),
                                ("монтаж", ["studio", "cut"]), ("рисовать", ["art"]), ("слушать музыку", ["sound"]),
                                ("скайп", []), ("поставь мне nano", ["nano"])]:
            self.assertEqual([p.package for p in self.programs.search(query)], expected, query)

    def test_installed(self):
        from tropo import known
        with patch.object(known, "sh") as sh:
            sh.return_value.ok = True
            ready = known.installation("поставь cut")
            sh.return_value.ok = False
            absent = known.installation("поставь cut")
        self.assertEqual((ready.steps, "Уже стоит: Cut" in ready.text), ((), True))
        self.assertEqual(absent.steps, (("install_package", {"package": "cut"}),))

    def test_exact(self):
        for query in ("studio", "Монтаж видео"):
            self.assertEqual(self.programs.search(query)[0].rank, 0)

    def test_find(self):
        from tropo import actions
        find = actions.ALL["find_package"].run
        with patch.object(actions, "sh") as sh:
            self.assertEqual(find({"query": "монтаж"}).out.splitlines()[1], "cut — Видеоредактор")
            sh.assert_not_called()
            sh.return_value.out = "extra/cut 1"
            for data in (b"bad", gzip.compress(b"<components>"), self.path.read_bytes()[:-5], None):
                if data is None:
                    self.path.unlink()
                else:
                    self.path.write_bytes(data)
                self.assertEqual(find({"query": "cut"}).out, "extra/cut 1")
                sh.assert_called_with("pacman", "-Ss", "cut")

    def test_consent(self):
        from tropo import agent, engine, model
        screen = agent.Screen(ask=lambda _: False)
        with patch.object(engine, "apply") as apply, patch.object(model, "ask_json") as ask:
            report = agent.request("Поставь мне программу для монтажа", screen)
            self.assertIn("studio", report.summary)
            self.assertIn("cut", report.summary)
            self.assertIn("ничего не менял", agent.request("поставь cut", screen).summary)
            apply.assert_not_called()
            ask.assert_not_called()

    def test_installed_program_is_where(self):
        """Малыш проверяет программу на своём экране и закрывает: где её искать, говорит ответ."""
        from tropo import agent, engine
        with (patch.object(engine, "apply", return_value=engine.Outcome(1, True, "")),
              patch.object(agent.actions, "proven", return_value=True)):
            self.assertIn("в меню приложений", agent.request("поставь cut", agent.Screen(ask=lambda _: True)).summary)

    def test_not_a_program(self):
        from tropo import known
        for text in ("Поставь обои потемнее", "установи тёмную тему", "поставь громкость на 50", "установи время",
                     "установи обновления", "поставь скайп", "поставь cut и studio"):
            self.assertIsNone(known.installation(text), text)
        self.assertIn("не нашёл", known.absent("поставь скайп"))
        self.assertFalse(known.absent("поставь обои потемнее"))
        self.assertFalse(known.absent("поставь cut"))

    def test_missing_program_without_model(self):
        from tropo import agent
        from tropo.base import TropoError
        with (patch.object(agent, "strong", return_value=None), patch.object(agent.known, "scan", return_value=[]),
              patch.object(agent.model, "waiting", return_value=False),
              patch.object(agent, "run", side_effect=TropoError("Нет ключа"))):
            for text, found in (("поставь скайп", True), ("поставь обои потемнее", False)):
                said = agent.request(text, agent.Screen()).summary
                self.assertEqual("такой программы не нашёл" in said, found, said)
                self.assertIn("ключ", said)

    def test_russian_names(self):
        self.programs.sh.return_value.out = "extra telegram-desktop 1\nextra gimp 1\nextra krita 1\nextra cut 1"
        self.assertEqual([(p.package, p.rank) for p in self.programs.search("поставь телеграм")], [("telegram-desktop", 0)])
        self.assertEqual([(p.package, p.rank) for p in self.programs.search("фотошоп")], [("gimp", 1), ("krita", 1)])
        self.assertEqual(self.programs.search("стим"), [])

    def test_limit(self):
        rows = ''.join(f'<component><name>Drawing</name><pkgname>art{i}</pkgname></component>' for i in range(8))
        self.path.write_bytes(gzip.compress(f'<components>{rows}</components>'.encode()))
        self.programs.sh.return_value.out = ''.join(f'extra art{i} 1\n' for i in range(8))
        self.assertEqual(len(self.programs.search('рисовать')), 5)
