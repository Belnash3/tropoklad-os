import io
import json
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from install import live

SSID = 'Дом "Wi Fi"'
DISK = dict(name="vda", type="disk", size=64 * 2**30, ro=False)
USB = dict(DISK, name="sdb", children=[dict(name="sdb1", mountpoints=["/run/archiso/bootmnt"])])


class Live(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory(dir="."))
        self.root = Path(tmp)
        self.efi = self.root / "efivars/SecureBoot-8be4df61-93ca-11d2-aa0d-00e098032b8c"
        self.efi.parent.mkdir()
        self.efi.write_bytes(bytes(5))
        self.enterContext(patch.object(live, "EFI", self.root))
        self.enterContext(patch.object(live, "MODELS", Path("src/share/models.toml")))
        self.enterContext(patch.object(Path, "glob", return_value=[]))
        self.out = self.enterContext(redirect_stdout(io.StringIO()))
        self.commands = {
            "lsblk": json.dumps({"blockdevices": [USB, DISK]}),
            "rfkill": "wlan unblocked unblocked",
            "lspci": "00:02.0 VGA [0300]: Intel [8086:1234]\n\tKernel driver in use: i915",
            "iwctl station wlan0 get-networks rssi-dbms": f"Cafe open -8400\n > {SSID}    psk   -3700",
            "iwctl station wlan0 show": f" Connected network   {SSID}\n",
            "iwctl station list": " wlan0 connected no",
            "curl": "HTTP/2 200",
        }
        self.run_mock = self.enterContext(patch.object(live, "run", side_effect=self.fake))

    def fake(self, *args):
        return self.commands[" ".join(args) if args[0] == "iwctl" else args[0]]

    def test_one_lost_connection_is_not_offline(self):
        self.enterContext(patch.object(live.time, "sleep"))
        for answers, status in (([None, "HTTP/2 200"], live.OK), ([None] * 3, live.BAD)):
            self.run_mock.side_effect = answers
            self.assertEqual(live.internet()[0], status)

    def assert_no_write(self):
        return patch.object(Path, "write_text", side_effect=AssertionError)

    @patch.object(live, "read", side_effect=lambda p: "playback" if "pcm" in str(p) else "MemTotal: 8000000 kB")
    def test_check_read_only(self, _read):
        with patch.object(subprocess, "run", side_effect=AssertionError), self.assert_no_write():
            self.assertEqual(live.main("check"), 0)
        lines = self.out.getvalue().splitlines()
        self.assertEqual(len(lines), 8)
        for word in ("i915", "qwen3.5:2b", "vda", "Wi-Fi: работает", "UEFI"):
            self.assertIn(word, self.out.getvalue())
        self.assertNotIn("sdb", self.out.getvalue())
        self.assertEqual({c.args[0] for c in self.run_mock.call_args_list}, {"lsblk", "curl", "lspci", "iwctl", "rfkill"})
        self.assertIn(("iwctl", "station", "list"), [c.args for c in self.run_mock.call_args_list])

    def test_no_radio(self):
        self.commands.update({"iwctl station list": "", "rfkill": ""})
        self.assertEqual(live.wifi_status()[0], "не найден")
        self.commands["rfkill"] = "wlan unblocked blocked"
        self.assertEqual(live.wifi_status()[0], live.BAD)

    def test_old_gpu(self):
        self.commands["lspci"] = "01:00.0 VGA [0300]: GTX 1060 [10de:1c03]"
        status, description = live.graphics()
        self.assertEqual(status, live.UNKNOWN)
        self.assertIn("не ставится", description)

    def test_gpu_names(self):
        card = "2d:00.0 VGA compatible controller [0300]: {}\n\tSubsystem: Palit [1569:f296]\n\tKernel driver in use: {}"
        nvidia = card.format("NVIDIA Corporation AD103 [GeForce RTX 4080] [10de:2704]", "nouveau")
        intel = card.format("Intel Corporation UHD Graphics 620 [8086:5917]", "i915")
        for text, status, words in ((nvidia, live.LATER, ["NVIDIA GeForce RTX 4080", "nvidia-open"]),
                                    (intel, live.OK, ["UHD Graphics 620, i915"]),
                                    (intel + "\n" + nvidia, live.LATER, ["620", "4080"])):
            self.commands["lspci"] = text
            got, said = live.graphics()
            self.assertEqual(got, status)
            for word in words:
                self.assertIn(word, said)

    def test_secure_boot(self):
        self.efi.write_bytes(bytes(4) + b"\1")
        self.assertEqual(live.main("report"), 2)
        self.assertIn("Secure Boot: не заработает", self.out.getvalue())
        self.efi.unlink()
        self.assertEqual(live.secure()[0], live.UNKNOWN)
        self.efi.with_name("BootOrder-8be4df61").touch()          # прошивка без Secure Boot: пугать нечем
        self.assertEqual(live.secure()[0], "не мешает")
        with patch.object(Path, "iterdir", side_effect=PermissionError):
            self.assertEqual(live.secure()[0], live.UNKNOWN)
        shutil.rmtree(self.efi.parent)                            # прошивка не показала папку: проверка не должна упасть
        self.assertEqual(live.secure()[0], live.UNKNOWN)
        self.assertIn(live.main("report"), (0, 2))
        self.assertIn("Secure Boot: не смог проверить", self.out.getvalue())

    def test_transfer(self):
        settings = self.root / ("=" + SSID.encode().hex() + ".psk")
        settings.write_text("[Security]\nPassphrase=test secret\n")
        live.transfer(self.root, self.root)
        target = self.root / "tropo.nmconnection"
        self.assertEqual(target.stat().st_mode & 0o777, 0o600)
        self.assertIn("psk=test secret", target.read_text())
        self.assertIn("ssid=" + "".join(f"{b};" for b in SSID.encode()), target.read_text())
        self.assertNotIn("test secret", self.out.getvalue())

    @patch("builtins.input", side_effect=["1", ""])
    @patch.object(live.time, "sleep")
    @patch.object(subprocess, "run", return_value=Mock(returncode=1))
    def test_wrong_password(self, command, _sleep, _input):
        self.commands["iwctl station list"] = " wlan0 disconnected no"
        self.commands["iwctl station wlan0 scan"] = ""
        live.wifi()
        command.assert_called_once_with(["iwctl", "station", "wlan0", "connect", SSID], timeout=120)
        self.assertIn("-37 дБм", self.out.getvalue())
        self.assertIn("Проверь пароль", self.out.getvalue())

    def test_empty_disk(self):
        self.commands["lsblk"] = json.dumps({"blockdevices": [DISK]})
        with patch.object(live.tempfile, "mkdtemp", return_value=str(self.root / "fake")), patch.object(Path, "rmdir"):
            live.contents("vda")
        self.assertIn("пустой", self.out.getvalue())

    def test_contents(self):
        parts = [dict(name="vda1", type="part", fstype="ntfs"), dict(name="vda2", type="part", fstype="BitLocker")]
        self.commands.update(lsblk=json.dumps({"blockdevices": [dict(DISK, children=parts)]}), mount="", umount="")
        with (patch.object(live.tempfile, "mkdtemp", return_value=str(self.root / "fake")),
              patch.object(Path, "is_dir", return_value=True), patch.object(Path, "rmdir"),
              patch.object(live.shutil, "disk_usage", return_value=Mock(used=120 * 10**9))):
            live.contents("vda")
        for word in ("BitLocker", "Windows", "120 ГБ"):
            self.assertIn(word, self.out.getvalue())
        mounts = [c.args for c in self.run_mock.call_args_list if c.args[0] == "mount"]
        self.assertEqual(len(mounts), 1)
        self.assertIn("/dev/vda1", mounts[0])
        self.assertIn("ro", mounts[0][5].split(","))


class Installer(unittest.TestCase):
    def simulate(self, *args):
        # Только начало установщика. Даже при поломке проверки разметка сюда не попадает.
        script = Path("install/tropo-install").read_text().split("    [[ -n $(disks) ]]")[0] + "    exit 99\nfi\n"
        script = script.replace("/usr/share/tropo-install", "src/share").replace("/run/archiso", "src/share")
        script = script.replace("[[ $EUID == 0 ]]", "true")
        with tempfile.TemporaryDirectory(dir=".") as tmp:
            stub = Path(tmp) / "python3"
            stub.write_text('#!/bin/bash\necho "$@"\nif [[ $3 == report ]]; then exit 2; fi\n')
            stub.chmod(0o700)
            result = subprocess.run(["/bin/bash", "-c", "clear() { :; }\n" + script, "install", *args],
                                    env={"PATH": tmp}, input="\n", text=True, capture_output=True, timeout=5)
        return result

    def test_check_exits_before_questions(self):
        result = self.simulate("--check")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "-IB src/share/live.py check")

    def test_bad_default_is_no(self):
        result = self.simulate()
        self.assertLess(result.stdout.index("live.py wifi"), result.stdout.index("live.py report"))
        self.assertIn("Отменил", result.stderr)
        self.assertEqual(result.returncode, 1)
