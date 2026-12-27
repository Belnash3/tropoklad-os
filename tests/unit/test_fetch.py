import hashlib
import io
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

from tropo import fetch


class Mirror(BaseHTTPRequestHandler):
    """Зеркало с характером. plan: что делать с очередным запросом файла."""

    protocol_version = "HTTP/1.1"
    data, plan, asked = {}, {}, []

    def do_GET(self):
        data = self.data.get(self.path)
        start = int(m[1]) if (m := re.fullmatch(r"bytes=(\d+)-", self.headers.get("Range", ""))) else 0
        self.asked.append((self.path, start))
        act = (self.plan.get(self.path) or [""]).pop(0) if self.plan.get(self.path) else ""
        if data is None:
            self.send_error(404)
            return
        if act == "портит":
            data = b"<html>" + data[6:]
        self.send_response(206 if start else 200)
        if start:
            self.send_header("Content-Range", f"bytes {start}-{len(data) - 1}/{len(data)}")
        self.send_header("Content-Length", str(len(data) - start))
        self.end_headers()
        body = data[start:]
        if act in ("рвёт", "замирает"):
            self.wfile.write(body[:len(body) // 2])
            self.wfile.flush()
            if act == "замирает":
                time.sleep(4)
            self.close_connection = True
            return
        self.wfile.write(body)

    def log_message(self, *_):
        pass


class Network(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.mirror = type("M", (Mirror,), dict(data={}, plan={}, asked=[]))
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self.mirror)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.enterContext(patch.object(fetch, "PAUSE", .1))
        self.enterContext(patch.object(fetch, "STALL", 1))
        self.said = []

    def file(self, name, data=None, mirrors=("a", "b"), **more):
        data = os.urandom(300_000) if data is None else data
        for m in mirrors:
            self.mirror.data[f"/{m}/{name}"] = data
        urls = [f"http://127.0.0.1:{self.server.server_port}/{m}/{name}" for m in mirrors]
        return data, fetch.File(urls, self.root / name, len(data), hashlib.sha256(data).hexdigest(), **more)

    def load(self, *files, **limits):
        fetch.load(list(files), self.said.append, **limits)


@unittest.skipUnless(shutil.which("curl"), "нужен curl")
class Loading(Network):
    def test_torn_file_continues(self):
        for name, act in (("torn", "рвёт"), ("stuck", "замирает")):
            with self.subTest(act):
                data, file = self.file(f"{name}.zst")
                self.mirror.plan[f"/a/{name}.zst"] = [act]
                self.load(file)
                self.assertEqual(file.path.read_bytes(), data)
                again = [start for path, start in self.mirror.asked if name in path]
                self.assertEqual((again[0], len(again)), (0, 2))
                self.assertIn(again[1], range(100_000, 150_001))           # с середины. Хвост мог не успеть на диск
                self.assertFalse(file.part.exists())

    def test_second_run_takes_what_is_there(self):
        data, file = self.file("half.zst")
        _, whole = self.file("whole.zst")
        file.part.write_bytes(data[:100_000])
        whole.path.write_bytes(self.mirror.data["/a/whole.zst"])
        self.load(file, whole)
        self.assertEqual(file.path.read_bytes(), data)
        self.assertEqual(self.mirror.asked, [("/a/half.zst", 100_000)])

    def test_spoiled_file_is_never_kept(self):
        data, file = self.file("x.zst")
        self.mirror.plan["/a/x.zst"] = ["портит"]
        self.load(file)
        self.assertEqual(file.path.read_bytes(), data)
        self.assertEqual(self.mirror.asked[-1][0], "/b/x.zst")
        _, file = self.file("y.zst")
        file.sha = "0" * 64
        with self.assertRaisesRegex(fetch.Failed, "испорченным"):
            self.load(file)
        self.assertFalse(file.path.exists() or file.part.exists())

    def test_signature_may_be_absent_but_not_a_login_page(self):
        good = b"\x89\x02" + bytes(500)
        _, sig = self.file("a.sig", good, optional=True)
        sig.size, sig.sha = 0, ""
        self.mirror.plan["/a/a.sig"] = ["портит"]
        absent = fetch.File([sig.url.replace("a.sig", "no.sig")], self.root / "no.sig", optional=True)
        self.load(sig, absent)
        self.assertEqual(sig.path.read_bytes(), good)
        self.assertFalse(absent.path.exists())

    def test_gone_everywhere(self):
        _, file = self.file("old.zst")
        self.mirror.data.clear()
        with self.assertRaisesRegex(fetch.Gone, "old.zst"):
            self.load(file)
        self.assertEqual({path for path, _ in self.mirror.asked}, {"/a/old.zst", "/b/old.zst"})

    def test_no_internet_for_long(self):
        data, file = self.file("x.zst")
        file.part.write_bytes(data[:200_000])
        self.server.shutdown()
        self.server.server_close()
        with self.assertRaisesRegex(fetch.Offline, r"уже 1 минута\. Скачано 0 МБ из 0, это сохранено"):
            self.load(file, hopeless=1)
        self.assertEqual(file.part.read_bytes(), data[:200_000])
        self.assertIn("жду", self.said[-1])

    def test_disk_is_full(self):
        file = fetch.File(["http://x/"], self.root / "x", 10)
        with self.assertRaisesRegex(fetch.Failed, "место"):
            fetch._done(file, "23", "200")


class Words(unittest.TestCase):
    def test_line(self):
        self.assertEqual(fetch.words(640_000_000, 1_960_000_000, 1_571_000, 0),
                         "Скачано 640 МБ из 1960, осталось примерно 14 минут")
        self.assertEqual(fetch.words(1_900_000_000, 1_960_000_000, 2_000_000, 0),
                         "Скачано 1900 МБ из 1960, осталось меньше минуты")
        self.assertEqual(fetch.words(1, 1_960_000_000, 0, 0), "Скачано 0 МБ из 1960")
        for text in (fetch.words(1, 2, 0, 60), fetch.words(1, 2, 1, 0)):
            self.assertTrue(text.startswith("Скачано "), text)              # по этому слову окно меняет строку на месте
        self.assertEqual([fetch.minutes(60 * n) for n in (1, 3, 11, 22)], ["1 минута", "3 минуты", "11 минут", "22 минуты"])


@unittest.skipUnless(shutil.which("pacman") and os.getuid() == 0, "нужен pacman")
class WithPacman(Network):
    """Настоящий pacman: после закачки он ставит пакет, когда зеркала уже нет."""

    def test_installs_without_internet(self):
        name = "proba-1-1-any.pkg.tar.zst"
        tree = self.root / "tree"
        (tree / "usr/share/proba").mkdir(parents=True)
        (tree / "usr/share/proba/x").write_bytes(os.urandom(200_000))
        (tree / ".PKGINFO").write_text("pkgname = proba\npkgver = 1-1\narch = any\nsize = 200000\n")
        subprocess.run(["bsdtar", "--zstd", "-cf", self.root / name, "-C", tree, ".PKGINFO", "usr"], check=True)
        data = (self.root / name).read_bytes()
        fields = dict(FILENAME=name, NAME="proba", VERSION="1-1", ARCH="any", CSIZE=len(data), ISIZE=200000,
                      SHA256SUM=hashlib.sha256(data).hexdigest())
        base = io.BytesIO()
        with tarfile.open(fileobj=base, mode="w:gz") as archive:
            desc = "".join(f"%{k}%\n{v}\n\n" for k, v in fields.items()).encode()
            item = tarfile.TarInfo("proba-1-1/desc")
            item.size = len(desc)
            archive.addfile(item, io.BytesIO(desc))
        self.mirror.data |= {"/core/core.db": base.getvalue(), f"/core/{name}": data}
        self.mirror.plan = {"/core/core.db": ["рвёт"], f"/core/{name}": ["рвёт"]}
        conf, new = self.root / "pacman.conf", self.root / "new"
        conf.write_text("[options]\nArchitecture = auto\nSigLevel = Never\n"
                        f"[core]\nServer = http://127.0.0.1:{self.server.server_port}/$repo\n")
        for folder in ("lib/pacman", "log"):
            (new / "var" / folder).mkdir(parents=True)
        cache = new / "var/cache/pacman/pkg"
        cache.mkdir(parents=True)
        for days in (1, 30):
            old = cache / f"old{days}.part"
            old.touch()
            os.utime(old, (time.time() - days * 86400,) * 2)
        with patch.object(fetch, "WORK", self.root / "work"):
            ready, size = fetch.refresh(conf, cache, "-S", "proba", tell=self.said.append)
        self.assertEqual(size, len(data))
        self.assertEqual([p.name for p in cache.glob("*.part")], ["old1.part"])
        self.assertIn((f"/core/{name}", len(data) // 2), self.mirror.asked)
        self.server.shutdown()
        self.server.server_close()
        done = subprocess.run(["pacman", "-r", new, "-b", new / "var/lib/pacman", "--cachedir", cache, "--config", ready,
                               "-Sy", "--noconfirm", "proba"], capture_output=True, text=True, check=False)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertTrue((new / "usr/share/proba/x").exists())
        self.assertTrue((new / "var/log/pacman.log").exists())              # журнал новой системы, а не флешки


if __name__ == "__main__":
    unittest.main()
