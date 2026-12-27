"""Окно с паролем говорит обычными словами: на каждую команду, которую зовут наши окна, есть свой текст."""
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

SRC = Path(__file__).parents[2] / "src"


class Policy(unittest.TestCase):
    def setUp(self):
        self.actions = {}
        for a in ET.parse(SRC / "share/tropo.policy").getroot().iter("action"):
            notes = {n.get("key").rpartition(".exec.")[2]: n.text for n in a.iter("annotate")}
            self.assertEqual(notes["path"], "/usr/bin/tropo")
            self.assertEqual(a.get("id"), "org.tropoklad.tropo." + notes["argv1"])      # одно действие на команду
            self.actions[notes["argv1"]] = a

    def test_every_command_has_words(self):
        calls = set()
        for file in (SRC / "desktop/window").glob("*.qml"):
            text = file.read_text()
            calls |= set(re.findall(r'\["([a-z-]+)"(?!\w)(?![^\]]*\]\.includes)', text))      # команда всегда списком
            calls |= set(re.findall(r'\bstrong\("([\w-]+)"', text))
            for choice in re.findall(r"\bproposal\.act\(([^,]+),", text):      # «Сделать» или «Отменить», решает карточка
                calls |= set(re.findall(r'"([\w-]+)"', choice))
        for file in (SRC / "tropo").glob("*.py"):
            calls |= set(re.findall(r'"pkexec", "/usr/bin/tropo", "([\w-]+)"', file.read_text()))
        for file in (SRC / "desktop").glob("*.desktop"):
            calls |= set(re.findall(r"window terminal ([\w-]+)", file.read_text()))
        self.assertLessEqual({"do", "yes", "no", "undo", "keys", "crew", "codex", "move", "club"}, calls)
        self.assertEqual(calls - set(self.actions), set(), "окно с паролем покажет голую команду")

    def test_password_every_time(self):
        for name, a in self.actions.items():
            with self.subTest(name):
                self.assertEqual({d.text for d in a.find("defaults")}, {"auth_admin"})
                self.assertRegex(a.findtext("message"), r"^Тропо хочет [^/$]+$")
