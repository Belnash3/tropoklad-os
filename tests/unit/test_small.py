import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from collections import deque
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

SRC = Path(__file__).resolve().parents[2] / "src"
sys.path.insert(0, str(SRC))


class Small(unittest.TestCase):
    def setUp(self):
        from tropo import base, cli, engine, health, journal, post
        self.base, self.cli = base, cli
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(base, "ETC", self.home))
        for mod in (engine, journal, post):
            self.enterContext(patch.object(mod, "STATE", self.home))
        self.enterContext(patch.object(journal, "DB", self.home / "test.db"))
        self.enterContext(patch.object(health, "probe", return_value=health.Health()))
        self.enterContext(patch.object(engine, "SETTLE", 0))
        self.pre = self.enterContext(patch.object(engine.snap, "pre", return_value=1))
        self.enterContext(patch.object(engine.snap, "post", return_value=2))
        self.enterContext(patch.object(base, "sh", return_value=base.Done(0, "")))
        self.enterContext(patch.object(cli, "root"))
        self.out = self.enterContext(redirect_stdout(io.StringIO()))
        self.path = self.home / "agent.toml"
        self.new = self.home / "agent.toml.pacnew"

    def test_resume(self):
        marker = self.home / "post/wake/new"
        for mode in ("ask", "auto"):
            self.cli.cmd_mode(SimpleNamespace(mode="off"))
            self.assertFalse(marker.exists())
            self.cli.cmd_mode(SimpleNamespace(mode=mode))
            self.assertTrue(marker.is_file())
            marker.unlink()

    def test_defaults(self):
        from tropo import pacnew
        self.path.write_text('[agent] # мои\nmode="off" # оставить\n[model]\nname="mine"')
        self.new.write_text('[agent]\nmode="ask"\nmax_steps=9\n[gate]\ndaily=42\n')
        pacnew.merge()
        self.pre.assert_called_once()
        self.assertFalse(self.new.exists())
        self.assertIn('mode="off" # оставить', self.path.read_text())
        conf = self.base.load_config()
        self.assertEqual((conf["agent"]["max_steps"], conf["gate"]["daily"], conf["model"]["name"]), (9, 42, "mine"))

    def test_bad_defaults_or_no_return_point(self):
        from tropo import pacnew
        self.path.write_text("# моё")
        self.pre.side_effect = self.base.TropoError("нет точки возврата")
        for text in ("[broken", "[agent]\nnight_enabled=true"):
            self.new.write_text(text)
            pacnew.merge()
            self.assertEqual(self.path.read_text(), "# моё")
            self.assertEqual(self.new.read_text(), text)
        self.assertEqual(len(self.out.getvalue().splitlines()), 2)
        self.pre.assert_called_once()

    def test_sources(self):
        from tropo import pacnew
        path = self.home / "channels.txt"
        path.write_text("# мои\nhttps://one.test # моя заметка")
        (self.home / "channels.txt.pacnew").write_text("https://one.test\nhttps://two.test # новая")
        pacnew.merge()
        self.assertEqual(path.read_text(), "# мои\nhttps://one.test # моя заметка\nhttps://two.test # новая\n")

    def test_removed_source_stays_removed(self):
        from tropo import pacnew
        path, url = self.home / "channels.txt", "https://one.test/s/a"
        for mark in ("# ", "#"):
            with self.subTest(mark=mark):
                path.write_text(mark + url + "\n")
                (self.home / "channels.txt.pacnew").write_text(f"{url}\n{url}/new\n")
                pacnew.merge()
                self.assertEqual([x for x in path.read_text().splitlines() if x and x[0] != "#"], [url + "/new"])

    def test_status(self):
        from tropo import codex
        with patch.object(codex, "ready", return_value=True), patch.object(codex, "needs_terminal", return_value=True):
            hint = codex.guidance()
            self.assertIn("закрой", hint)
            self.assertNotRegex(hint, "терминал|провайдер")
            for mod, name, value in ((self.cli.health, "failed_units", []), (self.cli.daily, "last", None),
                                     (self.cli.pantry, "warning", ""), (self.cli.pantry, "live", "x"),
                                     (self.cli.model, "waiting", False), (self.cli.finds, "fresh", [])):
                self.enterContext(patch.object(mod, name, return_value=value))
            self.cli.cmd_status(SimpleNamespace())
            self.assertIn(hint, self.out.getvalue())
        self.assertIn("root.system.codexHint", (SRC / "desktop/window/main.qml").read_text())

    def test_service(self):
        unit = "systemd-timesyncd.service"
        row = dict(steps=json.dumps([("enable_unit", {"unit": unit})] * 2), note="",
                   why=f"служба точного времени ({unit}) выключена")
        item = self.cli.history(row)
        self.assertEqual(item["tech"], unit)
        self.assertIn("службу точного времени", item["said"])
        self.assertEqual(str(item).count(unit), 1)

    def test_sound_step_in_plain_words(self):
        """На тропе «Включить звук», а про откат мелкой строкой и без слов «сеанс» и «снимок»."""
        row = dict(steps=json.dumps([("sound_on", {})]), note="", why="звук выключен")
        item = self.cli.history(row)
        self.assertEqual((item["said"], item["tech"]), ("включить звук", "откат системы это не вернёт"))
        row["steps"] = json.dumps([("enable_unit", {"unit": "wireplumber.service"})])
        self.assertEqual(self.cli.history(row)["tech"], "wireplumber.service · откат системы это не вернёт")

    def test_window_does_not_send_to_itself(self):
        from tropo import codex
        with patch.object(codex, "ready", return_value=False), patch.object(self.cli.health, "failed_units", return_value=[]):
            hint = self.cli.state()["codexHint"]
            self.assertNotIn("в окне «Тропо»", hint)
            self.assertTrue(hint.endswith("нажми «Поставить Codex»."), hint)
            self.assertIn("в окне «Тропо», под «Настроить»", codex.guidance())

    def test_hints_name_the_real_way_to_a_button(self):
        """Ключи, нейросеть и Codex в окне спрятаны под «Настроить»: кто зовёт их нажать, называет и эту кнопку."""
        names = ("«Добавить ключ»", "«Поставить Codex»", "«Скачать»")
        for path in (SRC / "tropo").rglob("*.py"):
            for line in path.read_text().splitlines():
                if any(name in line for name in names) and not line.lstrip().startswith("#"):
                    self.assertTrue("Настроить" in line or "f\"местную" in line, f"{path.name}: {line.strip()}")

    def test_clipboard(self):
        from tropo import clipboard as cb
        conn = Mock()
        pipes = [os.pipe(), os.pipe()]
        files = deque(w for _, w in pipes)
        events = [(cb.REGISTRY, 0, cb.message(0, 0, 12, b"wl_seat", 1)[8:]),
                  (cb.REGISTRY, 0, cb.message(0, 0, 13, b"ext_data_control_manager_v1", 1)[8:]),
                  (cb.SYNC, 0, b""), (cb.SOURCE, 0, cb.message(0, 0, b"x-kde-passwordManagerHint")[8:]),
                  (cb.SOURCE, 0, cb.message(0, 0, b"text/plain")[8:]), (cb.SOURCE, 1, b"")]
        with patch.object(cb, "events", return_value=iter(events)):
            cb.serve(conn, b"sample", files)
        conn.sendall.assert_any_call(cb.message(cb.SOURCE, 0, b"x-kde-passwordManagerHint"))
        for (r, _), expected in zip(pipes, (b"secret", b"sample"), strict=True):
            with os.fdopen(r, "rb") as source:
                self.assertEqual(source.read(), expected)
        qml = (SRC / "desktop/window/Pantry.qml").read_text()
        self.assertIn('password.connectSource("/usr/lib/tropo/copy-password")', qml)
        self.assertNotIn("gate.key", qml)

    def test_guides_icon_leaves_the_desktop(self):
        """«Гайды» из системы убраны: при входе со стола уходит наш ярлык, а правленный человеком остаётся."""
        ours = """[Desktop Entry]
Type=Application
Name=Гайды
Comment=Пошаговые инструкции по бесплатному доступу к нейросетям
Exec=xdg-open https://tropoklad.github.io/abuz-ai/guides/
Icon=tropo-guides
Categories=Network;
Keywords=нейросети;гайды;инструкции;
"""
        desk = self.home / "Рабочий стол"
        desk.mkdir()
        for name, text in (("xdg-user-dir", f'echo "{desk}"'), ("sleep", ""), ("notify-send", "")):
            fake = self.home / name
            fake.write_text(f"#!/bin/bash\n{text}\n")
            fake.chmod(0o755)
        icon = desk / "tropo-guides.desktop"
        env = dict(os.environ, PATH=f"{self.home}:{os.environ['PATH']}")
        for text, stays in ((ours, False), (ours.replace("Гайды", "Мои гайды"), True)):
            icon.write_text(text)
            subprocess.run([SRC / "lib/notify"], env=env, check=False, timeout=20)
            self.assertEqual(icon.exists(), stays)
        self.assertFalse(list(SRC.glob("desktop/**/tropo-guides*")))
        self.assertNotIn("guides", (SRC / "lib/first-login").read_text() + (SRC.parent / "pkg/PKGBUILD").read_text())

    def test_help(self):
        from tropo import agent, known
        with patch.object(known, "scan", side_effect=AssertionError), patch.object(agent, "strong", side_effect=AssertionError):
            for text in ("Покажи, как пользоваться", "Что ты умеешь?", "помоги разобраться!"):
                self.assertIn("Отменить этот шаг", agent.request(text, agent.Screen()).summary)
        self.assertFalse(known.help_text("Покажи, как пользоваться принтером"))
        self.assertFalse(known.help_text("что ты умеешь и поставь vlc"))

    def test_snapshot_menu(self):
        """Живая проба 27.12: рывок питания через 10-36 секунд после снимка оставлял меню загрузки без снимков."""
        grub, snapshots, make = self.home / "grub", self.home / "snapshots", self.home / "make"
        grub.mkdir()
        snapshots.mkdir()
        (grub / "grub.cfg").touch()
        make.write_text(f'#!/bin/sh\n[ -s {grub}/grub-btrfs.cfg.bkp ] && cp {grub}/grub-btrfs.cfg.bkp {grub}/seen\n'
                        f'echo новый > {grub}/grub-btrfs.cfg\n')
        make.chmod(0o755)
        env = dict(os.environ, GRUB=str(grub), SNAPSHOTS=str(snapshots), MAKE=str(make), BRAND=str(SRC / "share/brand"))
        menu, spare, own = grub / "grub-btrfs.cfg", grub / "grub-btrfs.cfg.bkp", grub / "custom.cfg"

        def boot():
            subprocess.run([SRC / "lib/snapshot-menu"], env=env, check=True, timeout=20)

        own.write_text("menuentry 'моё' {\n}\n")
        menu.write_text("прежний")
        os.utime(snapshots, (1, 1))
        boot()
        self.assertEqual(menu.read_text(), "прежний")                   # цел и свежий: не трогаем
        text = own.read_text()
        self.assertTrue(text.startswith("menuentry 'моё'"))
        self.assertIn("submenu 'Tropoklad OS snapshots'", text)
        self.assertIn('configfile "${prefix}/grub-btrfs.cfg.bkp"', text)
        for left in (None, ""):                                         # пропал или лёг на диск пустым
            menu.unlink()
            if left is not None:
                menu.write_text(left)
            spare.write_text("запасной")
            boot()
            self.assertEqual(menu.read_text(), "новый\n")
            self.assertEqual((grub / "seen").read_text(), "запасной")
        menu.write_text("отстал")
        os.utime(menu, (2, 2))
        os.utime(snapshots)
        boot()
        self.assertEqual(menu.read_text(), "новый\n")
        self.assertEqual(own.read_text(), text)                         # запасной пункт один
        from tropo import snap
        own.write_text(text + "# tropo: way back\nx\n# tropo: end\n")
        self.assertEqual(snap.WAY.sub("", own.read_text()), text)       # пункт обновления уходит, этот остаётся

    def test_undo_by_words(self):
        """Живая проба 27.12: «отмени» без нейросети отвечало «Не нашёл знакомых поломок»."""
        from tropo import agent, engine, journal, known
        for text in ("отмени", "Отмени!", "отмени последнее", "отмени установку", "верни как было", "Верни всё как было.",
                     "откати назад", "отменить последний шаг", "отмени, пожалуйста"):
            self.assertTrue(known.undoing(text), text)
        for text in ("отмени печать", "отмени напоминания", "отмена не работает", "верни звук", "отмени и поставь vlc",
                     "верни как было вчера"):
            self.assertFalse(known.undoing(text), text)
        asked = []
        no, yes = (agent.Screen(ask=lambda text, answer=answer: asked.append(text) or answer) for answer in (False, True))
        with patch.object(engine, "undo") as undo, patch.object(known, "scan", side_effect=AssertionError):
            self.assertIn("Отменять нечего", agent.request("отмени", yes).summary)
            self.assertFalse(asked)
            journal.finish(journal.add("человек", "", "", [("install_package", {"package": "krita"})], 1, "started"), "done", 2)
            journal.finish(journal.add("человек", "", "", [("install_package", {"package": "vlc"})], 3, "started"), "done", 4)
            self.assertIn("Отменить этот шаг", agent.request("отмени", no).summary)
            undo.assert_not_called()
            self.assertIn("sudo tropo undo 2", agent.request("отмени", agent.Screen()).summary)
            undo.assert_not_called()
            self.assertEqual(agent.request("отмени", yes).summary, "Отменил: установить vlc.")
            undo.assert_called_once_with(2)
            self.assertEqual(asked[-1], "Отменить последний шаг: установить vlc?")
            undo.side_effect = engine.TropoError("В снимке отменять нельзя.")
            self.assertEqual(agent.request("отмени", yes).summary, "В снимке отменять нельзя.")

    def test_crew_diagnosis(self):
        from tropo import crew, journal
        unit = "systemd-timesyncd.service"
        plan = dict(tasks=[dict(role="fixer", goal="почини часы")], mark="test",
                    diagnosis=f"служба точного времени ({unit}) выключена")
        journal.add("crew/11/fixer/test", "", "", [("enable_unit", {"unit": unit})], None, "offered")
        with patch.object(crew, "_plan", return_value=plan):
            item = crew._details(1, "done", {"text": "почини часы"}, {"paused": False})
        self.assertEqual(item["actions"][0]["tech"], unit)
        self.assertEqual(item["actions"][0]["title"], "включить службу точного времени")
        self.assertEqual(str(item).count(unit), 1)

    def test_crew_help(self):
        self.enterContext(patch.object(os, "geteuid", return_value=0))
        with patch.object(self.cli.crew, "submit", side_effect=AssertionError):
            self.cli.cmd_crew(SimpleNamespace(lines=False, night=False, request_file=None, request=["Что ты умеешь?"]))
        self.assertIn("Отменить этот шаг", self.out.getvalue())
