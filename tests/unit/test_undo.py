"""Проверки отката на ненастоящем диске: оборвали посреди изменения, два изменения подряд, кончилось место.

snapper здесь поддельный, но снимки честные: копии папки, которые он сравнивает и возвращает по файлам.
То же самое на настоящем btrfs проверяет tests/vm/guest/first.sh.
"""

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
for name in ("ETC", "STATE", "FINDS", "LIB"):    # общие с соседними проверками, если те загрузились первыми
    os.environ.setdefault(f"TROPO_{name}", tempfile.mkdtemp(prefix="tropo-test-"))
os.environ.setdefault("TROPO_SHARE", str(REPO / "src/share"))
sys.path.insert(0, str(REPO / "src"))

from tropo import actions, engine, health, journal, snap  # noqa: E402
from tropo.actions import ALL, Result  # noqa: E402
from tropo.base import Done, TropoError  # noqa: E402


class Killed(BaseException):
    """Процесс исчез: дальше в нём не выполнилось ничего."""


class Disk:
    """Папка вместо системы и snapper к ней."""

    def __init__(self, top: Path) -> None:
        self.top, self.live, self.snaps = top, top / "live", top / "snapshots"
        (self.live / "etc").mkdir(parents=True)
        self.snaps.mkdir()
        self.last, self.full = 0, False

    def write(self, **files: str) -> None:
        for name, text in files.items():
            (self.live / "etc" / name).write_text(text)

    def read(self) -> dict[str, str]:
        return {p.name: p.read_text() for p in sorted((self.live / "etc").iterdir())}

    def side(self, num: str) -> dict[str, bytes]:
        root = self.snaps / num / "snapshot" if num != "0" else self.live
        return {"/" + str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}

    def __call__(self, *cmd: str, **_: object) -> Done:
        if cmd[0] != "snapper":
            return Done(0, "")
        verb = next(c for c in cmd if c in ("create", "status", "undochange", "list"))
        if verb == "create":
            if self.full:
                return Done(1, "IO error: No space left on device\nпотом ещё строка")
            self.last += 1
            shutil.copytree(self.live, self.snaps / str(self.last) / "snapshot")
            return Done(0, f"{self.last}\n")
        if verb == "list":
            return Done(0, "number,type,date,description\n" + "".join(f"{n},single,,x\n" for n in range(self.last + 1)))
        old, new = (self.side(n) for n in cmd[-1].split(".."))
        changed = sorted(p for p in old.keys() | new.keys() if old.get(p) != new.get(p))
        if verb == "status":
            return Done(0, "".join(f"c..... {p}\n" for p in changed))
        for p in changed:
            if p in old:
                (self.live / p[1:]).write_bytes(old[p])
            else:
                (self.live / p[1:]).unlink(missing_ok=True)
        return Done(0, "")


class Undo(unittest.TestCase):
    def setUp(self):
        journal.DB.unlink(missing_ok=True)
        self.disk = Disk(Path(tempfile.mkdtemp(prefix="tropo-disk-")))
        self.addCleanup(shutil.rmtree, self.disk.top)
        self.disk.write(a="старое", b="старое")
        for obj, name, value in ((snap, "sh", self.disk), (engine, "sh", self.disk), (actions, "sh", self.disk),
                                 (snap, "SNAPSHOTS", self.disk.snaps),
                                 (engine, "SETTLE", 0), (health, "probe", health.Health)):
            p = mock.patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)

    def change(self, run=None, **files):
        """Одно изменение агента: записать файлы в /etc, потом run."""
        def act(_):
            self.disk.write(**files)
            if run:
                run()
            return Result(True, "ок")
        old = ALL["restart_unit"]
        new = type(old)(old.name, old.help, old.params, old.check, act, old.say, True, True)
        with mock.patch.dict(actions.ALL, {"restart_unit": new}):
            return engine.apply([("restart_unit", {"unit": "x"})], "цель", "почему", "тест")

    def killed(self, **files):
        def die():
            raise Killed
        with self.assertRaises(Killed):
            self.change(die, **files)

    def states(self):
        return [r["status"] for r in reversed(journal.recent())]

    def test_killed_in_the_middle_is_undone_first(self):
        self.change(a="раз")
        self.killed(b="полдела")
        self.assertEqual((self.disk.read(), self.states()), ({"a": "раз", "b": "полдела"}, ["done", "started"]))
        engine.undo(None)
        self.assertEqual((self.disk.read(), self.states()), ({"a": "раз", "b": "старое"}, ["done", "undone"]))
        engine.undo(None)
        self.assertEqual(self.disk.read(), {"a": "старое", "b": "старое"})

    def test_undo_of_the_killed_keeps_what_came_later(self):
        """После обрыва человек обновил систему сам, snap-pac сделал снимок. Его работу не трогаем."""
        self.killed(a="полдела")
        snap.single("pacman -Syu")
        self.disk.write(b="человек поправил")
        engine.undo(1)
        self.assertEqual(self.disk.read(), {"a": "старое", "b": "человек поправил"})

    def test_killed_remembers_units(self):
        def die():
            raise Killed
        with mock.patch.object(engine, "_active", return_value=True), self.assertRaises(Killed):
            self.change(die)
        self.assertEqual(journal.get(1)["units"], '{"x.service": true}')

    def test_full_rollback_covers_the_killed(self):
        self.killed(a="полдела")
        journal.rolled_back(1)
        self.assertEqual(self.states(), ["undone"])
        self.assertRaises(TropoError, engine.undo, None)

    def test_two_changes_of_one_file(self):
        self.change(a="раз")
        self.change(a="два")
        with self.assertRaisesRegex(TropoError, r"/etc/a .*изменение 2.*undo 2.*undo --to 0"):
            engine.undo(1)
        self.assertEqual((self.disk.read()["a"], self.disk.last), ("два", 4))    # не тронули ничего, снимка тоже нет
        engine.undo(2)
        self.assertEqual(self.disk.read()["a"], "раз")
        engine.undo(1)
        self.assertEqual(self.disk.read()["a"], "старое")

    def test_two_changes_all_at_once(self):
        self.change(a="раз")
        self.change(a="два", b="два")
        self.killed(b="полдела")
        self.assertEqual(len(engine.back_to(0)), 3)
        self.assertEqual((self.disk.read(), self.states()), ({"a": "старое", "b": "старое"}, ["undone"] * 3))

    def test_two_changes_of_different_files_do_not_mix(self):
        self.change(a="раз")
        self.change(b="два")
        engine.undo(1)
        self.assertEqual(self.disk.read(), {"a": "старое", "b": "два"})

    def test_no_space_for_the_second_snapshot(self):
        r = self.change(lambda: setattr(self.disk, "full", True), a="раз")
        self.assertFalse(r.ok)
        self.assertEqual((self.disk.read()["a"], self.states()), ("старое", ["reverted"]))
        self.assertIn("второй снимок не сделан, IO error: No space left on device.", r.text)

    def test_no_space_for_the_first_snapshot(self):
        self.disk.full = True
        self.assertRaises(TropoError, self.change, a="раз")
        self.assertEqual((self.disk.read()["a"], self.states()), ("старое", []))

    def test_revert_failed_but_can_be_finished_later(self):
        real = snap.revert
        with mock.patch.object(snap, "revert", side_effect=TropoError("snapper не смог вернуть файлы")), \
                self.assertRaisesRegex(TropoError, "sudo tropo undo 1"):
            self.change(lambda: setattr(self.disk, "full", True), a="раз")
        self.assertIs(snap.revert, real)
        self.disk.full = False
        engine.undo(None)
        self.assertEqual((self.disk.read()["a"], self.states()), ("старое", ["undone"]))


if __name__ == "__main__":
    unittest.main()
