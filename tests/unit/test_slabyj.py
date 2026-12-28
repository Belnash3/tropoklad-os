"""Проверки на временных файлах, без изменения системы и запросов в сеть."""

import contextlib
import fcntl
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import types
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

SRC = Path(__file__).resolve().parents[2] / "src"
sys.path.insert(0, str(SRC))
from tropo import (  # noqa: E402
    base,
    cli,
    fetch,
    gate,
    journal,
    model,
    pantry,
    pc,
    pet,
    post,
    snap,
    upgrade,
)


class Resources(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, XDG_RUNTIME_DIR=str(self.home)))
        for module, key, value in (
            (journal, "DB", self.home / "journal.db"), (post, "STATE", self.home),
            (model, "SHARE", SRC / "share"), (base, "ETC", self.home),
            (model, "CHOSEN", self.home / "model"), (model, "AGREED", self.home / "agreed"),
            (model, "LOADING", self.home / "loading"),
        ):
            self.enterContext(patch.object(module, key, value))

    def test_cli_imports(self):
        code = """
import sys
sys.path.insert(0, sys.argv[1])
from tropo import cli, clipboard
cli.parser().parse_args(['pet', '--json'])
import types
print(sorted(k for k, m in list(sys.modules.items()) if k.startswith('tropo.') and type(m) is types.ModuleType))
"""
        modules = subprocess.check_output([sys.executable, "-I", "-c", code, str(SRC)], text=True)
        for name in ("agent", "engine", "gate", "movein", "voice", "finds", "report"):
            self.assertNotIn(f"'tropo.{name}'", modules)

    def test_kinds(self):
        with patch.object(cli.finds, "KINDS", {"one": 1, "two": 2}):
            parser = cli.parser()
            self.assertEqual(parser.parse_args(["finds", "--kind", "two"]).kind, "two")
            with contextlib.redirect_stderr(io.StringIO()) as errors, self.assertRaises(SystemExit):
                parser.parse_args(["finds", "--kind", "three"])
            self.assertIn("one", errors.getvalue())

    def test_pc(self):
        with patch.object(model, "memory_gb", return_value=(4, 0)) as probe, \
                patch.object(pc, "sh", return_value=base.Done(1, "")):
            result = pc.about()["able"][0]
            probe.assert_called_once_with()
        self.assertEqual(result["offer"], "1,3 ГБ")
        self.assertFalse(result["good"])

    def test_selection(self):
        with patch.object(model, "memory_gb", return_value=(4, 0)) as probe:
            mine, best = model.selection({"name": "auto"})
            self.assertTrue(model.only_talks(mine))
            self.assertEqual(model.offer(best), "1,3 ГБ")
            model.AGREED.touch()
            self.assertEqual(model.offer(best), "")
            model.CHOSEN.write_text("выбрана\n")
            self.assertEqual(model.selection({"name": "auto"}), ("выбрана", None))
            self.assertEqual(model.selection({"name": "другая"}), ("другая", None))
            probe.assert_called_once_with()

    def test_live(self):
        with patch.object(pantry, "summary") as read:
            self.assertEqual(pantry.live({"services": [{"name": "А", "state": pantry.LIVE}]}), "А")
            self.assertEqual(pantry.live({"services": []}), "")
            read.assert_not_called()

    def test_latest(self):
        self.assertIsNone(upgrade.latest())
        with contextlib.closing(sqlite3.connect(journal.DB)) as db, db:
            db.executescript(journal.SCHEMA)
            for i, state in enumerate(("done", "done", "undone", "started"), start=1):
                db.execute("insert into changes(id,at,by,goal,why,steps,status) values(?,1,'','','','[]',?)", (i, state))
                db.execute("insert into upgrades(id) values(?)", (i,))
        self.assertEqual(upgrade.latest()["id"], 2)
        self.assertEqual(len(journal.upgrades()), 4)
        self.assertEqual(len(journal.upgrades(latest_done=True)), 1)

    def test_mine(self):
        post._shelf(os.getuid()).write_text(json.dumps([{"state": "ждёт ночи"}]))
        (self.home / "agent.toml").write_text("[agent]\nnight_enabled=false\n")
        self.assertEqual(post.mine()[0]["state"], post.night_status(False))

    def test_talk(self):
        folder = self.home / "tropo-window"
        folder.mkdir()
        out = folder / "out"
        with (folder / "lock").open("w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            out.write_text('{"say":"Ещё"}\n' * 5000 + '{"ask":" Да? "}\n{"confirmed":true}\n')
            self.assertEqual(pet._talk(), ("ask", "Да?"))
            for text, expected in [('{}', ("work", "Думаю")), ('{"say":"Раз"}\n{"over":true}', None),
                                   ('{"say":"Раз"}\n{', None), ('{"over":true}\n{"say":"Два"}', ("work", "Два"))]:
                out.write_text(text)
                self.assertEqual(pet._talk(), expected)
        self.assertIsNone(pet._talk())

    def test_fetch(self):
        ready = fetch.File([], self.home / "ready", 1)
        partial = fetch.File([], self.home / "partial", 2)
        ready.path.write_bytes(b"a")
        partial.part.write_bytes(b"ab")
        with patch.object(fetch, "_curl") as curl:
            fetch.load([ready, partial])
            curl.assert_not_called()
        self.assertEqual(partial.path.read_bytes(), b"ab")

    def test_http_error(self):
        data = io.BytesIO(("😀" * 2000).encode())
        error = urllib.error.HTTPError("http://localhost", 500, "", {}, data)
        with patch.object(model.urllib.request, "urlopen", side_effect=error), self.assertRaises(base.TropoError) as raised:
            model._post("http://localhost", {}, {}, 1)
        self.assertTrue(str(raised.exception).endswith("😀" * 400))

    def test_gate_wait(self):
        with patch.dict(os.environ, CREDENTIALS_DIRECTORY=str(self.home), NOTIFY_SOCKET="test"), \
                patch.object(gate, "Server") as server, patch.object(gate.socket, "socket"), \
                patch.object(os, "geteuid", return_value=1):
            gate.serve()
            server.return_value.__enter__.return_value.serve_forever.assert_called_once_with(poll_interval=None)

    def test_window(self):
        folder = self.home / "tropo-window"
        folder.mkdir()
        (folder / "out").write_text("итог\n")
        command = [str(SRC / "lib/window"), "read"]
        self.assertIn('"interrupted":true', subprocess.check_output(command, text=True))      # разговор оборвался, итога нет
        (folder / "out").write_text('итог\n{"over": true}\n')
        self.assertEqual(subprocess.check_output(command, text=True), 'итог\n{"over": true}\n')
        with (folder / "lock").open() as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            (folder / "out").write_text("итог\n")
            self.assertEqual(subprocess.check_output(command, text=True), "итог\n")

    def modules(self):
        # Подмена действует только внутри проверки.
        import tropo

        self.enterContext(patch.dict(vars(tropo)))
        self.enterContext(patch.dict(sys.modules))
        if not (SRC / "tropo/pacnew.py").exists():
            sys.modules["tropo.pacnew"] = types.ModuleType("tropo.pacnew")
        if not (SRC / "tropo/finds.py").exists():
            sys.modules["tropo.finds"] = types.SimpleNamespace(fetch=None, note_state=None, addresses=list)

    def test_status(self):
        self.modules()
        from tropo import crew, finds, health

        with (patch.object(health, "failed_units", return_value=[]), patch.object(gate, "status", return_value={}),
              patch.object(crew, "mine", return_value=[]), patch.object(finds, "addresses", return_value=[]),
              patch.object(pantry, "summary", return_value={"last": None, "services": []}) as read,
              patch.object(model, "memory_gb", return_value=(4, 0)) as probe):
            result = cli.state()
            self.assertEqual(result["offer"], "1,3 ГБ")
            self.assertTrue(result["weak"])
            read.assert_called_once_with()
            probe.assert_called_once_with()

    def test_snapshots(self):
        self.modules()
        rows = [{"num": str(n), "date": "", "text": "clean install"} for n in range(3)]
        with (patch.object(cli, "root"), patch.object(snap, "listing", return_value=rows),
              patch.object(journal, "snapshots", return_value={}) as read, contextlib.redirect_stdout(io.StringIO()) as out):
            cli.cmd_snapshots(None)
            read.assert_called_once_with()
            self.assertEqual(out.getvalue().count("чистая установка"), 3)

    def test_cut(self):
        self.modules()
        from tropo import actions

        path = self.home / "settings"
        for text in ("😀" + " " * 70000 + "\t" * 70000 + "я", "", " " * 70000, "я" * 4000, "ё" * 4001,
                     "\t" * 70000 + "тест" + " " * 70000,
                     "а" * 65000 + " " * 140000 + "б" * 30, "x" * 65536 + " " * 10 + "z" + "\n" * 70000):
            path.write_text(text)
            self.assertEqual(actions._read({"path": str(path)}).out, actions._cut(text))

    def test_firefox(self):
        from tropo import movein

        with contextlib.closing(sqlite3.connect(":memory:")) as db:
            db.executescript("""
                create table moz_places(id, url);
                create table moz_bookmarks(id, parent, type, title, fk, position);
                insert into moz_places values(1, 'https://example.org');
                insert into moz_bookmarks values(1, 0, 2, 'root', null, 0), (2, 1, 1, 'Ссылка', 1, 0);
            """)
            data = db.serialize()
        for header in (b"\x01\x01", b"\x02\x02"):
            content = data[:18] + header + data[20:]
            self.assertEqual(movein.firefox(content, lambda: None), [("Ссылка", "https://example.org")])
