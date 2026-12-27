import io
import os
import shutil
import tarfile
import tempfile
import unittest
from pathlib import Path


@unittest.skipUnless(shutil.which("pacman") and os.getuid() == 0, "нужен pacman")
class Preview(unittest.TestCase):
    def test_pacman(self):
        from tropo import games
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        (root / "local").mkdir()
        conf = root / "pacman.conf"
        conf.write_text(f"[options]\nArchitecture = auto\nSigLevel = Never\n[multilib]\nServer = file://{root}\n")
        fields = dict(NAME="steam", VERSION="1-1", FILENAME="steam-1-1-any.pkg.tar.zst", ARCH="any",
                      CSIZE=1000000, ISIZE=2000000)
        data = "".join(f"%{name}%\n{value}\n\n" for name, value in fields.items()).encode()
        with tarfile.open(root / "multilib.db", "w") as archive:
            item = tarfile.TarInfo("steam-1-1/desc")
            item.size = len(data)
            archive.addfile(item, io.BytesIO(data))
        cmd = ("--config", str(conf), "--dbpath", str(root), "--logfile", str(root / "log"))
        games._query(*cmd, "-Syup", "--noconfirm")
        self.assertEqual(games._query(*cmd, "-Slq", "multilib").split(), ["steam"])
        estimate = games._sizes(cmd, ["steam"], set())
        self.assertIn("примерно 1 МБ", estimate)
        self.assertIn("около 2 МБ", estimate)
