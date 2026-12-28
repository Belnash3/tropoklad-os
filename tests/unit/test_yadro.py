import errno
import hashlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

SRC = Path(__file__).resolve().parents[2] / "src"
for name in ("ETC", "STATE", "FINDS", "CLUB", "LIB"):
    os.environ.setdefault(f"TROPO_{name}", tempfile.mkdtemp(prefix="tropo-test-"))
os.environ.setdefault("TROPO_SHARE", str(SRC / "share"))
sys.path.insert(0, str(SRC))

from tropo import base, fetch, journal, look, snap  # noqa: E402


class Failures(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_start(self):
        result = subprocess.run([sys.executable, "-m", "tropo", "--version"], cwd=SRC, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_zero_is_not_last_change(self):
        with patch.multiple(journal, STATE=self.root, DB=self.root / "journal.db"):
            cid = journal.add("человек", "", "", [], 1, "done")
            self.assertEqual(journal.get()["id"], cid)
            with self.assertRaises(base.TropoError):
                journal.get(0)

    def test_snapper_timeout(self):
        with patch.object(snap, "sh", return_value=base.Done(124, "")), self.assertRaises(base.TropoError):
            snap.settings_changed(2, 3)

    def test_restore_failed(self):
        (self.root / "1.who").write_text("вера")
        (self.root / "1.tar").write_bytes(b"")
        with (patch.object(look, "SAVED", self.root), patch.object(look.pwd, "getpwnam"),
              patch.object(look.subprocess, "run", return_value=subprocess.CompletedProcess([], 2)),
              patch.object(look, "sh"), self.assertRaises(base.TropoError)):
            look.restore(1)

    def test_two_writers(self):
        path = self.root / "Мои настройки"
        replace = os.replace

        def publish(src, dst):
            with patch.object(os, "replace", replace):
                base.write_atomic(path, "второй")
            replace(src, dst)

        with patch.object(os, "replace", publish):
            base.write_atomic(path, "первый")
        self.assertEqual(path.read_text(), "первый")

    def test_full_disk(self):
        path = self.root / "настройки"
        path.write_text("старое")
        with patch.object(os, "replace", side_effect=OSError(errno.ENOSPC, "нет места")), self.assertRaises(OSError):
            base.write_atomic(path, "новое")
        self.assertEqual(path.read_text(), "старое")
        self.assertEqual(list(self.root.iterdir()), [path])

    def test_bad_cache(self):
        package = fetch.File(["mirror"], self.root / "pkg", 3, hashlib.sha256(b"abc").hexdigest())
        package.path.write_bytes(b"bad")
        package.part.write_bytes(b"abc")
        fetch.load([package])
        self.assertEqual(package.path.read_bytes(), b"abc")

    def test_model_stream_ended_early(self):
        from tropo import model

        chosen = self.root / "model"
        response = io.BytesIO(b'{"status":"pulling","digest":"abc","total":5,"completed":2}')
        with (patch.multiple(model, CHOSEN=chosen, LOADING=self.root / "progress", SHARE=SRC / "share"),
              patch.object(model, "_post", return_value=response), self.assertRaises(base.TropoError)):
            model.pull("test", self.fail)
        self.assertFalse(chosen.exists())

    def test_download_disk_full(self):
        from tropo import actions

        with (patch.object(fetch, "wanted", return_value=[]),
              patch.object(fetch, "load", side_effect=fetch.Failed("Кончилось место")),
              self.assertRaisesRegex(base.TropoError, "Кончилось место")):
            actions.download([("install_package", {"package": "vlc"})])

    def test_nested_onedrive(self):
        from tropo import movein

        source = Path("Users/Вера Петрова/OneDrive/OneDrive/мой файл.txt")
        (self.root / source).parent.mkdir(parents=True)
        (self.root / source).write_text("фото")
        with patch.object(movein, "attributes", return_value=0):
            sections = list(movein.scan(self.root, "disk"))
        self.assertIn(source, [item[0] for section in sections for item in section.files])

    def test_background_start_failed(self):
        from tropo import cli, model

        agreed = self.root / "agreed"
        args = cli.parser().parse_args(["model", "auto", "--background"])
        with (patch.object(cli, "root"), patch.object(model, "waiting", return_value=True),
              patch.multiple(model, AGREED=agreed, SHARE=SRC / "share"), patch.object(model, "memory_gb", return_value=(8, 0)),
              patch.object(base, "sh", return_value=base.Done(1, "")), self.assertRaises(base.TropoError)):
            cli.cmd_model(args)
        self.assertFalse(agreed.exists())

    def test_missing_snapshot_does_not_stop_service(self):
        from tropo import engine

        with (patch.object(snap, "exists", return_value=False), patch.object(engine, "sh") as command,
              self.assertRaises(base.TropoError)):
            engine._revert(1, 2, {"cups.service": False})
        command.assert_not_called()

    def test_update_lists_unhandled_settings(self):
        from tropo import upgrade

        extra = self.root / "личные настройки.pacnew"
        extra.touch()
        with patch.object(upgrade, "ETC", self.root), patch.object(base, "ETC", self.root):
            self.assertIn(extra, upgrade.files())

    def test_request_file_is_not_a_request(self):
        from tropo import cli

        path = self.root / "Мои записи.txt"
        path.write_text("Список дел")
        with patch.dict(os.environ, PKEXEC_UID=str(os.getuid())), self.assertRaises(base.TropoError):
            cli._letter(path)
        self.assertEqual(path.read_text(), "Список дел")

    def test_command_output_in_c_locale(self):
        raw = "Мои файлы".encode()
        script = ("from tropo.base import sh; "
                  f"assert sh('cat', 'name').out.encode() == {raw!r}")
        (self.root / "name").write_bytes(raw)
        env = dict(os.environ, LC_ALL="C", PYTHONUTF8="0", PYTHONPATH=str(SRC))
        subprocess.run([sys.executable, "-c", script], env=env, cwd=self.root, check=True)

    def test_failed_backup_leaves_nothing_to_undo(self):
        from tropo import engine

        with (patch.multiple(journal, STATE=self.root, DB=self.root / "journal.db"),
              patch.object(engine, "STATE", self.root), patch.object(engine.health, "probe"),
              patch.object(snap, "booted", return_value=False), patch.object(snap, "pre", return_value=1),
              patch.object(look, "save", side_effect=OSError(errno.ENOSPC, "нет места"))):
            with self.assertRaises((OSError, base.TropoError)):
                engine.apply([("codex", {"task": "смени тему"})], "", "", "человек")
            self.assertEqual(journal.done_after(0), [])
            self.assertFalse((self.root / "unfinished").exists())

    def test_bad_cache_does_not_hide_download_progress(self):
        package = fetch.File(["mirror"], self.root / "pkg", 2_000_000, "0" * 64)
        package.path.write_bytes(bytes(package.size))
        package.part.write_bytes(bytes(1_000_000))
        with (patch.object(fetch, "_curl", side_effect=lambda _: subprocess.Popen(
                [sys.executable, "-c", "pass"], stdout=subprocess.PIPE)),
              self.assertRaisesRegex(fetch.Offline, "Скачано 1 МБ")):
            fetch.load([package], hopeless=-1)

    def test_lost_look_does_not_block_undo(self):
        from tropo import engine

        for error in (base.TropoError("нет"), KeyError("вера"), subprocess.TimeoutExpired("tar", 60), OSError()):
            with self.subTest(error=error), patch.object(look, "restore", side_effect=error):
                self.assertIn("вернуть не вышло", engine._look_back(1))
        with patch.object(look, "restore"):
            self.assertEqual(engine._look_back(1), "")
