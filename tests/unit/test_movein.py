import io
import json
import os
import signal
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing, nullcontext, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))


class Move(unittest.TestCase):
    def setUp(self):
        global cli, m
        from tropo import cli
        from tropo import movein as m
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.win = Path(tmp.name) / "disk"
        self.home = Path(tmp.name) / "home"
        self.home.mkdir()
        self.user = self.win / "Users/Вера"
        self.docs = self.user / "Documents"
        self.docs.mkdir(parents=True)
        (self.win / "Windows").mkdir()
        self.out = self.home / "Из Windows/Вера/Документы"
        self.usage = self.enterContext(patch.object(m.shutil, "disk_usage", return_value=Mock(free=100 * 10**9)))

    def scan(self):
        return list(m.scan(self.win, "disk"))

    def snapshot(self):
        return {p.relative_to(self.win): p.readlink() if p.is_symlink() else p.read_bytes() if p.is_file() else None
                for p in self.win.rglob("*")}

    def test_tree(self):
        (self.docs / "Письмо.txt").write_text("Привет!")
        other = self.win / "Users/Лев/Music"
        other.mkdir(parents=True)
        (other / "песня").write_text("ля")
        (self.docs / "цикл").symlink_to(self.docs)
        (self.docs / "наружу").symlink_to(other)
        (self.docs / "ссылка").symlink_to(other / "песня")
        for name in ("desktop.ini", "Thumbs.db", "Игра.lnk"):
            (self.docs / name).write_text("нет")
        before = self.snapshot()
        self.assertTrue(m.windows(self.win))
        rows = self.scan()
        self.assertEqual({s.user for s in rows}, {"Вера", "Лев"})
        m.transfer(rows, self.home)
        self.assertEqual([p.name for p in self.out.iterdir()], ["Письмо.txt"])
        self.assertEqual(m.missed(rows), ([], []))
        self.assertEqual((self.home / "Из Windows/Лев/Музыка/песня").read_text(), "ля")
        self.assertEqual(before, self.snapshot())

    def test_nothing_personal_is_skipped(self):
        # Раньше такие имена пропускались молча, а диск потом стирают.
        names = ("История болезни.pdf", "Мои пароли.kdbx", "cookies рецепт.txt", ".заметка", "id_rsa", "ключи/от дачи.txt")
        (self.docs / "ключи").mkdir()
        for name in names:
            (self.docs / name).write_text(name)
        (self.docs / "второе имя").hardlink_to(self.docs / "id_rsa")
        m.os.utime(self.docs / "id_rsa", (1433672430, 1433672430))
        m.transfer(self.scan(), self.home)
        for name in names:
            self.assertEqual((self.out / name).read_text(), name)
        self.assertEqual((self.out / "второе имя").read_text(), "id_rsa")
        self.assertEqual((self.out / "id_rsa").stat().st_mtime, 1433672430)

    def test_other_folders(self):
        for name in ("Проекты/код.py", "Saved Games/игра.sav", "OneDrive/Важное.docx", "OneDrive/Desktop/план.txt",
                     "AppData/Roaming/чужое", ".vscode/x", "Скрытое/y"):
            path = self.user / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("1")
        (self.user / "NTUSER.DAT").write_text("1")
        with patch.object(m, "attributes", side_effect=lambda p: 0x22 if p.name in ("Скрытое", "NTUSER.DAT") else 0):
            rows = self.scan()
        m.transfer(rows, self.home)
        found = {str(p.relative_to(self.out.parent)) for p in self.out.parent.rglob("*") if p.is_file()}
        self.assertEqual(found, {"Другие папки/Проекты/код.py", "Другие папки/Saved Games/игра.sav",
                                 "Другие папки/OneDrive/Важное.docx", "Рабочий стол/OneDrive/план.txt"})

    def test_look_needs_no_password(self):
        for size, kind, found in ((500 * 10**9, "ntfs", True), (600 * 10**6, "ntfs", False), (500 * 10**9, "BitLocker", True)):
            data = json.dumps({"blockdevices": [dict(name="/dev/a", type="part", fstype=kind, mountpoints=[None], size=size)]})
            with (patch.object(m, "sh", return_value=Mock(ok=True, out=data)), patch.object(m.subprocess, "Popen") as popen,
                  redirect_stdout(io.StringIO()) as out):
                cli.main(["move", "--look"])
            self.assertEqual(json.loads(out.getvalue()), {"found": found})
            popen.assert_not_called()

    def test_two_disks_with_the_same_person(self):
        def told(*parts):
            rows = [dict(name="/dev/sda", type="disk", fstype=None, mountpoints=[None], size=5 * 10**11, model="Samsung 870"),
                    dict(name="/dev/sdb", type="disk", fstype=None, mountpoints=[None], size=10**12, model="Samsung 870")]
            rows += [dict(name=n, type="part", fstype="ntfs", mountpoints=[None], size=s, label=label, model=None, pkname=n[:-1])
                     for n, s, label in parts]
            sections = [m.Section(n, self.win, "Вера", "Документы") for n, *_ in parts]
            with patch.object(m, "sh", return_value=Mock(ok=True, out=json.dumps({"blockdevices": rows}))):
                m.tell_apart(sections)
            return [section.summary()["text"].split(": ")[0] for section in sections]

        self.assertEqual(told(("/dev/sda2", 499 * 10**9, None)), ["Вера, документы"])
        self.assertEqual(told(("/dev/sda2", 499 * 10**9, None), ("/dev/sdb1", 999 * 10**9, "Старый")),
                         ["Вера, документы (Samsung 870, 499 ГБ)", "Вера, документы (Старый, Samsung 870, 999 ГБ)"])
        self.assertEqual(told(("/dev/sda1", 200 * 10**9, None), ("/dev/sda2", 200 * 10**9, None)),
                         ["Вера, документы (Samsung 870, 200 ГБ, sda1)", "Вера, документы (Samsung 870, 200 ГБ, sda2)"])

    def test_refused_password(self):
        issues = []
        disk = dict(name="/dev/a", fstype="ntfs", mountpoints=[None])
        with (patch.object(m, "disks", return_value=[disk]), patch.object(m.subprocess, "Popen") as popen):
            popen.return_value.__enter__.return_value = Mock(stdout=io.StringIO(""), poll=lambda: 126)
            with m.mounted(issues) as roots:
                self.assertFalse(roots)
        self.assertEqual(issues, [m.REFUSED])

    def test_long(self):
        path = Path(*["я" * 100] * 25)
        with m.directory(self.docs, path, True) as parent:
            (parent / "текст").write_text("конец")
        m.transfer(self.scan(), self.home)
        with m.directory(self.out, path) as parent:
            self.assertEqual((parent / "текст").read_text(), "конец")

    def test_space(self):
        (self.docs / "a").write_text("123")
        self.usage.return_value.free = m.RESERVE
        with self.assertRaisesRegex(m.TropoError, "10 ГБ"):
            m.transfer(self.scan(), self.home)
        self.assertFalse(self.out.exists())

    def test_resume(self):
        self.out.mkdir(parents=True)
        (self.out / "a.txt").write_bytes(b"old")
        (self.docs / "a.txt").write_bytes(b"new")
        (self.docs / "b").write_bytes(bytes(m.CHUNK * 2))
        rows = self.scan()
        rows[0].files.sort()
        done = self.out / "a (2).txt"

        ticks = iter((False, True))                        # первый раз перед файлом b, второй посреди него

        def stop():
            if done.exists() and next(ticks):
                raise KeyboardInterrupt

        with self.assertRaises(KeyboardInterrupt):
            m.transfer(rows, self.home, stop)
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), ["a (2).txt", "a.txt"])
        inode = done.stat().st_ino
        m.transfer(self.scan(), self.home)
        self.assertEqual(done.stat().st_ino, inode)
        self.assertEqual(done.read_bytes(), b"new")
        self.assertEqual((self.out / "a.txt").read_bytes(), b"old")
        self.assertEqual((self.out / "b").stat().st_size, m.CHUNK * 2)
        self.assertEqual(len(list(self.out.iterdir())), 3)

    def test_killed_copy_leaves_no_stub(self):
        """Выключили свет посреди фильма: безымянного обрубка на гигабайт среди своих видео не будет."""
        (self.docs / "фильм").write_bytes(bytes(m.CHUNK * 3))
        rows = self.scan()
        ticks = iter((False, False, False, True))

        def die():
            if next(ticks):
                os.kill(os.getpid(), signal.SIGKILL)

        pid = os.fork()
        if not pid:
            try:
                m.transfer(rows, self.home, die)
            finally:
                os._exit(1)
        self.assertEqual(os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]), -signal.SIGKILL)
        self.assertEqual(list(self.out.iterdir()), [])
        m.transfer(self.scan(), self.home)
        self.assertEqual([p.name for p in self.out.iterdir()], ["фильм"])

    def test_cloud_and_permissions(self):
        (self.docs / "нет").touch(mode=0)
        folder = self.user / "OneDrive/Документы"
        folder.mkdir(parents=True)
        (folder / "облако").touch()
        (folder / "дома").write_text("есть")
        # Атрибуты сняты с настоящей Windows: у папок и у файлов на диске своя отметка облака, но содержимое на месте.
        with patch.object(m, "attributes", side_effect=lambda p: 0x401620 if p.name == "облако" else 0x420):
            rows = self.scan()
        m.transfer(rows, self.home)
        errors, cloud, hint = m.details(rows)
        self.assertIn("прочитать или записать: 1.", errors)
        self.assertIn("Только в облаке: 1.", cloud)
        self.assertIn("OneDrive", hint)
        self.assertTrue(m.report(rows, self.home))
        listed = (self.home / m.REPORT).read_text()
        self.assertIn("Users/Вера/OneDrive/Документы/облако", listed)
        self.assertIn("Users/Вера/Documents/нет", listed)
        self.assertNotIn("дома", listed)
        self.assertFalse(m.report([], self.home))
        self.assertEqual((self.home / m.REPORT).read_text(), listed)     # прежний список не стираем
        self.assertEqual((self.out / "OneDrive/дома").read_text(), "есть")

    def test_bookmarks(self):
        for browser, folder in m.BROWSERS.items():
            path = self.user / "AppData" / folder / ("" if browser == "Opera" else "Default")
            path.mkdir(parents=True)
            if browser == "Firefox":
                with closing(sqlite3.connect(path / "places.sqlite")) as db:
                    db.executescript("""CREATE TABLE moz_bookmarks(id, parent, position, type, title, fk);
                        CREATE TABLE moz_places(id, url);
                        INSERT INTO moz_places VALUES(1, 'https://one'), (2, 'https://history');
                        INSERT INTO moz_bookmarks VALUES(1,0,0,2,'',NULL), (2,1,0,2,'toolbar',NULL), (3,1,1,2,'tags',NULL),
                            (4,2,1,2,'Рецепты',NULL), (5,4,0,1,'Один',1), (6,3,0,1,'метка',1);""")
            else:
                data = {"roots": {"bar": {"name": "Панель", "children": [{"name": "Папка", "children": [
                    {"name": "<два>", "url": "https://example.org/" + browser}]}, {"name": "Пустая", "children": []}]}}}
                (path / "Bookmarks").write_text("{" if browser == "Edge" else json.dumps(data))
        before = self.snapshot()
        rows = self.scan()
        self.assertEqual(set(next(s for s in rows if s.title == "Закладки").browsers), set(m.BROWSERS))
        m.transfer(rows, self.home)
        page = (self.out.parent / "Закладки/Закладки.html").read_text()
        self.assertIn("Один", page)
        self.assertIn("&lt;два&gt;", page)
        for word in ("history", "метка", "Пустая"):
            self.assertNotIn(word, page)
        order = [page.index(x) for x in ("<H3>Firefox", "<H3>Панель закладок", "<H3>Рецепты", "Один")]
        self.assertEqual(order, sorted(order))
        self.assertEqual(page.count("<DL><p>"), page.count("</DL><p>"))
        self.assertIn("Edge", str(m.missed(rows)[0]))
        self.assertEqual(before, self.snapshot())

    def test_cli(self):
        (self.docs / "файл").touch()
        (self.user / "Videos").mkdir()
        (self.user / "Videos/фильм").touch()
        self.enterContext(patch.object(m.os, "geteuid", return_value=1000))
        self.enterContext(patch.object(m.pwd, "getpwuid", return_value=Mock(pw_dir=str(self.home))))
        self.enterContext(patch.object(m, "mounted", side_effect=lambda *_: nullcontext({"disk": self.win})))
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(cli.main(["move", "--json"]), 0)
        result = json.loads(output.getvalue())
        self.assertTrue(result["found"])
        self.assertFalse(self.out.exists())
        with redirect_stdout(io.StringIO()):
            self.assertEqual(cli.main(["move", "--go", result["rows"][0]["id"]]), 0)
        self.assertTrue((self.out / "файл").exists())
        self.assertFalse((self.out.parent / "Видео").exists())

    def test_sleep(self):
        for calm in (b"wake", bytes(4)):
            (self.win / "hiberfil.sys").write_bytes(calm)
            self.assertTrue(m.windows(self.win))
        (self.win / "hiberfil.sys").write_bytes(b"HIBR")
        with self.assertRaisesRegex(m.TropoError, "спящем"):
            m.windows(self.win)

    def test_no_writable_mount(self):
        issues = []
        devices = [dict(name="A", fstype="BitLocker"), dict(name="B", fstype="ntfs", mountpoints=[str(self.win)])]
        with patch.object(m, "disks", return_value=devices), m.mounted(issues) as roots:
            self.assertFalse(roots)
        self.assertIn("BitLocker", issues[0])
        self.assertIn("записи", issues[1])

    def test_mount_helper(self):
        row = dict(name="/dev/fake", fstype="ntfs", mountpoints=[])
        self.enterContext(patch.object(m, "disks", return_value=[row]))
        self.enterContext(patch.object(m.os, "geteuid", return_value=0))
        self.enterContext(patch.dict(m.os.environ, PKEXEC_UID="1000"))
        ignored = self.enterContext(patch.object(m.signal, "signal"))
        self.enterContext(patch.object(m.sys, "stdin", io.StringIO()))
        self.enterContext(patch.object(m.tempfile, "mkdtemp", return_value=str(self.home)))
        calls = self.enterContext(patch.object(m, "sh", return_value=Mock(ok=True, out="/dev/loop99\n")))
        with redirect_stdout(io.StringIO()) as out:
            m.mount_helper()
        self.assertEqual(json.loads(out.getvalue()), {"/dev/fake": str(self.home)})
        self.assertEqual({c.args for c in ignored.call_args_list},          # иначе закрытый терминал оставит диск подключённым
                         {(s, signal.SIG_IGN) for s in (signal.SIGINT, signal.SIGHUP)})
        loop, mount, unmount, detach = [c.args for c in calls.call_args_list]
        self.assertIn("--read-only", loop)
        self.assertIn("ro", mount[mount.index("-o") + 1].split(","))
        self.assertEqual(mount[-2], "/dev/loop99")
        self.assertEqual(unmount[0], "umount")
        self.assertEqual(detach, ("losetup", "--detach", "/dev/loop99"))
