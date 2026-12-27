"""Дверь без пароля: за ней ровно четыре действия, и каждое проверяется здесь, а не тем, кто позвал."""

import contextlib
import gzip
import io
import json
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import test_tropo  # noqa: F401

from tropo import actions, engine, health, journal, malysh, programs
from tropo.base import Done
from tropo.malysh import AUTHOR, STRANGER, desk, root

SRC = Path(__file__).parents[2] / "src"
CATALOG = """<components>
<component type="desktop-application"><pkgname>kcolorchooser</pkgname><name>KColorChooser</name></component>
<component type="desktop-application"><pkgname>steam</pkgname><name>Steam</name></component>
<component type="console-application"><pkgname>htop</pkgname><name>htop</name></component>
<component type="font"><pkgname>ttf-dejavu</pkgname><name>DejaVu</name></component></components>"""
REPOS = "core linux 1\ncore openssh 1\nextra kcolorchooser 1 [installed]\nextra htop 1\nextra ttf-dejavu 1\n"


class Root(unittest.TestCase):
    def setUp(self):
        folder = Path(self.enterContext(TemporaryDirectory()))
        with gzip.open(folder / "extra.xml.gz", "wt") as stream:
            stream.write(CATALOG)
        self.enterContext(patch.object(programs, "CATALOG", folder))
        self.enterContext(patch.object(programs, "sh", lambda *c, **_: Done(0, REPOS)))
        self.enterContext(patch.object(actions, "sh", lambda *c, **_: Done(0, "")))
        self.enterContext(patch.object(actions, "proven", lambda _: True))
        self.enterContext(patch.object(health, "failed_units", lambda: ["moya.service"]))
        self.rows, self.applied, self.undone = [], [], []
        self.enterContext(patch.object(journal, "by_author", lambda by: self.rows if by == AUTHOR else self.fail(by)))
        self.enterContext(patch.object(engine, "undo", self.undone.append))
        self.enterContext(patch.object(engine, "apply", self.apply))

    def apply(self, steps, goal, why, by):
        self.applied.append((*steps, by))
        return engine.Outcome(7, True, "")

    def test_programs_with_a_window(self):
        for name in ("install_package", "remove_package"):
            self.assertEqual(root.work(name, {"package": "kcolorchooser"}), {"ok": True, "id": 7, "proven": True})
            self.assertEqual(self.applied.pop(), ((name, {"package": "kcolorchooser"}), AUTHOR))

    def test_no_system_parts(self):
        """Ядро, вход по сети, консольное, шрифты, чужое хранилище, нет такого, мусор вместо имени."""
        for package in (
            "linux",
            "openssh",
            "htop",
            "ttf-dejavu",
            "steam",
            "nope",
            "",
            "../x",
            "-Rdd",
            "kcolorchooser linux",
            None,
            5,
        ):
            for name in ("install_package", "remove_package"):
                with self.subTest(f"{name} {package}"):
                    self.assertFalse(root.work(name, {"package": package})["ok"])
        self.assertEqual(self.applied, [])

    def test_restart(self):
        for unit, good in (
            ("cups", True),
            ("bluetooth.service", True),
            ("moya.service", True),
            ("sshd-keygen.service", False),
            ("evil.service", False),
            ("systemd-logind.service", False),
            ("plasmalogin.service", False),
            ("tropo-gate.service", False),
            ("dbus.service", False),
            ("-h", False),
            ("", False),
        ):
            self.assertEqual(root.work("restart_unit", {"unit": unit})["ok"], good, unit)

    def test_undo_only_own_last(self):
        self.assertFalse(root.work("undo", {"id": 3})["ok"])
        self.rows = [{"id": 3, "status": "done"}, {"id": 5, "status": "done"}, {"id": 6, "status": "undone"}]
        for number in (3, 6, 4, None, "5"):
            self.assertFalse(root.work("undo", {"id": number})["ok"], number)
        self.assertEqual(root.work("undo", {"id": 5}), {"ok": True, "proven": True})
        self.assertEqual(self.undone, [5])

    def test_nothing_else(self):
        for name in (*sorted(set(actions.ALL) - set(root.CHECKS)), "__class__", ""):
            self.assertEqual(root.work(name, {"command": "id", "package": "kcolorchooser", "unit": "cups"}), {"ok": False}, name)
        for args in (None, [], "kcolorchooser"):
            self.assertFalse(root.work("install_package", args)["ok"])
        self.assertEqual(self.applied, [])

    def test_only_through_pkexec(self):
        for uid, env in ((1000, {"PKEXEC_UID": "1000"}), (0, {})):
            with (
                patch.object(root.os, "geteuid", lambda uid=uid: uid),
                patch.dict(root.os.environ, env, clear=True),
                self.assertRaises(SystemExit),
            ):
                root.main()
        for text in ("", "{", "[1]", "null", json.dumps(["install_package", {}]) + "x"):
            with (
                patch.object(root.os, "geteuid", lambda: 0),
                patch.dict(root.os.environ, PKEXEC_UID="1000"),
                patch.object(root, "owner", lambda uid: True),
                patch.object(root.sys, "stdin", io.StringIO(text)),
                self.assertRaises(SystemExit),
            ):
                root.main()

    def through(self, uid: str) -> dict:
        """Позвать дверь, как это делает pkexec: от имени uid, просьба на входе."""
        wish = io.StringIO(json.dumps(["install_package", {"package": "kcolorchooser"}]))
        with (
            patch.object(root.os, "geteuid", lambda: 0),
            patch.dict(root.os.environ, PKEXEC_UID=uid),
            patch.object(root.sys, "stdin", wish),
            contextlib.redirect_stdout(io.StringIO()) as out,
        ):
            root.main()
        return json.loads(out.getvalue().splitlines()[-1])

    def test_only_the_owner(self):
        """Гость сидит за тем же компьютером, polkit его пускает, а дверь нет. Хозяин тот, кто в wheel."""
        people = {1000: ("hozyain", 1000), 1001: ("gost", 1001), 1002: ("vtoroj", 998)}
        groups = {"hozyain": [1000, 998], "gost": [1001, 990], "vtoroj": [998]}
        with (
            patch.object(malysh.pwd, "getpwuid", lambda uid: SimpleNamespace(pw_name=people[uid][0], pw_gid=people[uid][1])),
            patch.object(malysh.os, "getgrouplist", lambda name, gid: groups[name]),
            patch.object(malysh.grp, "getgrnam", lambda name: {"wheel": SimpleNamespace(gr_gid=998)}[name]),
        ):
            for uid in ("1001", "4242", "-1", "1000 ", "root", "²"):
                self.assertEqual(self.through(uid), {"ok": False, "why": STRANGER}, uid)
            self.assertEqual(self.applied, [])
            for uid in ("1000", "1002"):
                self.assertTrue(self.through(uid)["ok"], uid)
            self.assertEqual(len(self.applied), 2)
            with patch.object(malysh.grp, "getgrnam", side_effect=KeyError):    # группы wheel нет совсем
                self.assertFalse(self.through("1000")["ok"])

    def test_door(self):
        """Без пароля пускаем только того, кто сидит за компьютером, и только в эту команду."""
        (action,) = ET.parse(SRC / "share/hand.policy").getroot().iter("action")
        self.assertEqual(
            {d.tag: d.text for d in action.find("defaults")}, {"allow_any": "no", "allow_inactive": "no", "allow_active": "yes"}
        )
        self.assertEqual((action.get("id"), action.findtext("annotate")), (desk.DOOR, desk.HAND))
        advice = re.search(r"polkit\.addRule\(.*\);", (SRC.parent / "docs/HOW.md").read_text())[0]
        self.assertIn(desk.DOOR, advice)
        self.assertNotIn("=>", advice)    # стрелок polkit не знает: правило молча не сработает, и пароль не спросят
        recipe = (SRC.parent / "pkg/PKGBUILD").read_text()
        self.assertIn(desk.DOOR + ".policy", recipe)
        for path in (desk.HAND, desk.ME):
            self.assertRegex(recipe, rf'install -Dm755 "\$s/{Path(path).name}\.launcher" "\$pkgdir{re.escape(path)}"')


if __name__ == "__main__":
    unittest.main()
