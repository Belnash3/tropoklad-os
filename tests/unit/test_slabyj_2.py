"""Проверки изменений во время чтения, без сети и системных файлов."""

import io
import os
import sqlite3
import sys
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from http.client import HTTPResponse, IncompleteRead
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.error import HTTPError

SRC = Path(__file__).resolve().parents[2] / "src"
sys.path.insert(0, str(SRC))
from tropo import base, cli, journal, model, post, snap, upgrade  # noqa: E402


class Review(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(base, "ETC", home))
        self.enterContext(patch.object(model, "SHARE", SRC / "share"))
        self.enterContext(patch.object(model, "CHOSEN", home / "model"))
        self.enterContext(patch.object(journal, "STATE", home))
        self.enterContext(patch.object(journal, "DB", home / "journal.db"))

    def test_model_finished_during_probe(self):
        def probe():
            model.CHOSEN.write_text("qwen3.5:0.8b\n")
            return 12, 0

        with patch.object(model, "memory_gb", probe):
            mine, best = model.selection({"name": "auto"})
        self.assertEqual(mine, "qwen3.5:0.8b")
        self.assertEqual(best["name"], "qwen3.5:4b")

    def test_model_changed_before_weak(self):
        model.CHOSEN.write_text("qwen3.5:4b")
        mine = model.name()
        model.CHOSEN.write_text("qwen3.5:0.8b")
        self.assertTrue(model.only_talks(mine))

    def test_snapshot_finished_during_listing(self):
        cid = journal.add("человек", "", "", [], 11, "started")
        rows = [{"num": "11", "date": "", "text": "before update_system"},
                {"num": "12", "date": "", "text": "after update_system"}]

        def caption(num, text, snapshots):
            if num == "11":
                journal.finish(cid, "done", post=12)
            return snapshots[int(num)][0] if int(num) in snapshots else text

        with (patch.object(cli, "root"), patch.object(snap, "listing", return_value=rows),
              patch.object(cli, "about", caption), redirect_stdout(io.StringIO()) as out):
            cli.cmd_snapshots(None)
        self.assertIn("после изменения", out.getvalue())

    def test_truncated_model_error(self):
        sock = Mock()
        sock.makefile.return_value = io.BytesIO(b"HTTP/1.1 404 Not Found\r\nContent-Length: 30\r\n\r\nmodel")
        response = HTTPResponse(sock)
        response.begin()
        error = HTTPError("http://localhost", 404, "", response.headers, response)
        with patch.object(model.urllib.request, "urlopen", side_effect=error), self.assertRaises(IncompleteRead):
            model._post("http://localhost", {"model": "test"}, {}, 1)

    def test_upgrade_commit_and_undo(self):
        first = journal.add("человек", "", "", [], 11, "done")
        journal.track(first, "boot", {})
        second = journal.add("человек", "", "", [], 13, "started")
        journal.track(second, "boot", {})
        with closing(sqlite3.connect(journal.DB)) as writer, writer:
            writer.execute("update changes set status='done' where id=?", (second,))
            self.assertEqual(upgrade.latest()["id"], first)
        self.assertEqual(upgrade.latest()["id"], second)
        journal.finish(second, "undone")
        self.assertEqual(upgrade.latest()["id"], first)
        self.assertEqual([row["id"] for row in journal.upgrades()], [second, first])

    @unittest.skipIf(os.geteuid() == 0, "Нужен обычный пользователь")
    def test_private_shelf(self):
        with patch.object(post, "STATE", journal.STATE):
            shelf = post._shelf(os.getuid())
            shelf.write_text('[{"state":"работает"}]')
            shelf.chmod(0)
            self.assertEqual(post.mine(), [])
            shelf.chmod(0o600)
            self.assertEqual(post.mine(), [{"state": "работает"}])
