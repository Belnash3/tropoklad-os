import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

SECTION = b"[multilib]\r\nInclude = /etc/pacman.d/mirrorlist\r\n"
OFF = b"#[multilib]\r\n#Include = /etc/pacman.d/mirrorlist\r\n"
AMD = "01:00.0 VGA compatible controller [0300]: AMD [1002:73bf]"
INTEL = "00:02.0 Display controller [0380]: Intel [8086:1234]"
NVIDIA = "02:00.0 3D controller [0302]: NVIDIA [10de:2684]"
VM = "00:01.0 VGA compatible controller [0300]: QEMU [1234:1111]"


class Games(unittest.TestCase):
    def setUp(self):
        from tropo import actions, games
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        from tropo import health, upgrade
        self.enterContext(patch.object(upgrade, "news", return_value=""))
        self.enterContext(patch.object(upgrade, "last_update", return_value=2_000_000_000))
        self.enterContext(patch.object(upgrade, "ignored", return_value=[]))
        self.enterContext(patch.object(upgrade, "PROC", self.root))
        self.enterContext(patch.object(upgrade, "LOCK", self.root / "db.lck"))
        self.enterContext(patch.object(upgrade, "boot_id", return_value="one"))
        self.enterContext(patch.object(upgrade, "ETC", self.root))
        self.enterContext(patch.object(games.shutil, "disk_usage", return_value=Mock(free=5e9)))
        self.baseline = health.baseline(health.Health())
        self.conf = self.root / "pacman.conf"
        self.conf.write_bytes(OFF)
        self.enterContext(patch.object(games, "CONF", self.conf))
        self.enable = actions.ALL["enable_multilib"]

    def test_config(self):
        self.assertFalse(self.enable.auto)
        prefix = b"# \xff\n[extra]\r\nInclude = /etc/pacman.d/mirrorlist\r\n"
        tail = b"#[custom]\n#Server = elsewhere"
        for before, expected in [(OFF + tail, SECTION + tail), (SECTION, SECTION), (b"", SECTION),
                                 (b"# end", b"# end\r\n" + SECTION), (b"[multilib]\r\n", SECTION)]:
            self.conf.write_bytes(prefix + before)
            self.assertTrue(self.enable.run({}).ok)
            self.assertEqual(self.conf.read_bytes(), prefix + expected)
            with patch("tropo.actions.write_atomic") as write:
                self.assertTrue(self.enable.run({}).ok)
                write.assert_not_called()

    def test_foreign(self):
        from tropo import actions, known
        for data in [SECTION + b"Server = https://other", OFF + b"#Server = https://other",
                     b"#[multilib]\n#Include = /other", OFF + b"#[other]\nServer = foreign"]:
            self.conf.write_bytes(data)
            with self.assertRaises(actions.Refused):
                self.enable.check({})
            problem = known.installation("поставь стим")
            self.assertIn("чужой", problem.text)
            self.assertFalse(problem.steps)
            self.assertEqual(self.conf.read_bytes(), data)
        with self.assertRaises(actions.Refused):
            self.enable.check({"server": "other"})

    def test_cards(self):
        from tropo.games import PACKAGES, drivers
        for gpu, name in [(AMD, "vulkan-radeon"), (INTEL, "vulkan-intel"), (NVIDIA, "nvidia-utils"),
                          (AMD, "amdvlk"), (NVIDIA, "vulkan-nouveau")]:
            self.assertEqual(drivers(gpu, {name}, PACKAGES), (["lib32-" + name], []))
        # Карту сменили, а драйвера к ней нет: ставим обе половины.
        self.assertEqual(drivers(AMD, {"nvidia-utils"}, PACKAGES), (["vulkan-radeon", "lib32-vulkan-radeon"], []))
        self.assertEqual(drivers(AMD + "\n" + INTEL, {"vulkan-radeon", "vulkan-intel"}, PACKAGES),
                         (["lib32-vulkan-radeon", "lib32-vulkan-intel"], []))
        for pci, warning in [(NVIDIA.replace("2684", "1180"), "могут не пойти"), (VM, "виртуальная машина")]:
            packages, notes = drivers(pci, {"nvidia-utils"}, PACKAGES)
            self.assertEqual(packages, ["vulkan-swrast", "lib32-vulkan-swrast"])
            self.assertIn(warning, " ".join(notes))

    def preview(self, *cmd, **kwargs):
        from tropo.base import Done
        if cmd[0] == "lspci":
            return Done(0, AMD)
        self.assertIn("--dbpath", cmd)
        self.assertEqual(Path(cmd[2]).read_bytes(), SECTION)
        return Done(0, {"-Syup": "", "-Slq": "steam\nlib32-libxrandr\nlib32-vulkan-radeon", "-Qq": "vulkan-radeon",
                        "-Sup": "extra/linux 1000000\nmultilib/steam 2000000\nmultilib/lib32-vulkan-radeon 4000000",
                        "-Si": "Installed Size  : 10.00 MiB\n" * 3}[cmd[7]])

    def test_decline(self):
        from tropo import agent, engine, games
        ask = Mock(return_value=False)
        with (patch.object(games, "sh", self.preview), patch.object(games.shutil, "disk_usage", return_value=Mock(free=5e9)),
              patch.object(engine, "apply") as apply, patch.object(agent.model, "ask_json") as model):
            for goal in ["поставь стим", "поставь Steam!", "хочу играть", "настрой компьютер для игр"]:
                agent.request(goal, agent.Screen(ask=ask))
                ask.assert_called_once()
                for word in ["примерно 7 МБ", "около 31 МБ", "20 ГБ", "обновить всю систему",
                             "lib32-vulkan-radeon", "lib32-libxrandr", "steam"]:
                    self.assertIn(word, ask.call_args.args[0])
                ask.reset_mock()
            apply.assert_not_called()
            model.assert_not_called()
        self.assertEqual(self.conf.read_bytes(), OFF)

    def transaction(self, interrupt):
        from tropo import actions, agent, engine, games, journal
        from tropo.base import Done
        packages = set()
        calls = []

        def pacman(*cmd, **kwargs):
            calls.append(cmd)
            self.assertEqual(self.conf.read_bytes(), SECTION)
            if cmd[1] == "-S":
                if interrupt and cmd[-1] == "multilib/steam":
                    raise KeyboardInterrupt
                packages.add(cmd[-1].split("/")[-1])
            return Done(int(cmd[1] == "-Q" and cmd[-1] not in packages), "")

        with (patch.object(engine, "STATE", self.root), patch.object(journal, "STATE", self.root),
              patch.object(journal, "DB", self.root / "db"), patch.object(engine, "health") as health,
              patch.object(engine, "snap") as snap, patch.object(engine, "look"), patch.object(engine, "sh"),
              patch.object(engine, "SETTLE", 0), patch.object(actions, "sh", pacman),
              patch.object(games, "sh", self.preview), patch("tropo.fetch.refresh") as refresh):
            seen = []
            refresh.side_effect = lambda conf, *_, **__: seen.append(conf.read_bytes())
            health.baseline.return_value = self.baseline
            health.worse.return_value = []
            snap.booted.return_value = False
            snap.pre.return_value = 10
            snap.post.return_value = 11
            saved = self.conf.read_bytes()
            snap.revert.side_effect = lambda *_: (self.conf.write_bytes(saved), packages.clear())
            report = agent.request("хочу играть", agent.Screen())
            self.assertEqual(len(report.offers), 1, report.summary)
            self.assertEqual(self.conf.read_bytes(), OFF)
            done = engine.accept(report.offers[0])
            self.assertEqual(done.ok, not interrupt, done.text)
            # Всё нужное, и Steam тоже, скачано заранее и по настройкам, где раздел уже включён.
            conf, args = refresh.call_args.args[0], refresh.call_args.args[2:]
            steam = [f"multilib/{p}" for p in ("lib32-vulkan-radeon", "lib32-libxrandr", "steam")]
            self.assertEqual(args, ("-Su", "--needed", *steam))
            self.assertEqual((conf.name, seen), ("pacman.conf", [SECTION]))
            self.assertEqual([c[1] for c in calls if c[1] != "-Q"], ["-Syyu", "-S", "-S", "-S"])
            snap.pre.assert_called_once()
            snap.post.assert_called_once()
            if not interrupt:
                self.assertEqual(packages, {"steam", "lib32-libxrandr", "lib32-vulkan-radeon"})
                engine.undo(done.id)
            snap.revert.assert_called_once_with(10, 11)
            self.assertEqual(self.conf.read_bytes(), OFF)
            self.assertFalse(packages)

    def test_already_there(self):
        from tropo import games, known
        from tropo.base import Done
        everything = "vulkan-radeon\nlib32-vulkan-radeon\nlib32-libxrandr\nsteam"

        def ready(*cmd, **kwargs):
            if "-Qi" in cmd:
                return Done(0, "Installed Size  : 10.00 MiB\n" * 2)
            return Done(0, everything) if "-Qq" in cmd else self.preview(*cmd, **kwargs)

        with patch.object(games, "sh", ready):
            self.assertTrue(known.installation("поставь стим").steps)       # пакеты есть, а раздел выключен
            self.conf.write_bytes(SECTION)
            problem = known.installation("поставь стим")
        self.assertIn("Уже стоит: Steam", problem.text)
        self.assertFalse(problem.steps)

    def test_interrupt(self):
        self.transaction(True)

    def test_undo(self):
        self.transaction(False)

    def test_proof(self):
        from tropo import actions, games
        from tropo.base import Done
        steps = [("enable_multilib", {}), ("update_system", {}), ("install_game_package", {"package": "steam"})]
        tool = self.root / "vulkaninfo"
        with (patch.object(actions, "sh", return_value=Done(0, "")) as query,
              patch.object(games, "VULKAN_TOOLS", (tool,)), patch.object(games, "sh") as probe):
            self.assertFalse(actions.proven(steps))
            self.conf.write_bytes(SECTION)
            self.assertIsNone(actions.proven(steps))
            tool.write_bytes(b"\x7fELF\x02")
            self.assertIsNone(actions.proven(steps))
            probe.assert_not_called()
            tool.write_bytes(b"\x7fELF\x01")
            probe.return_value = Done(0, "deviceType = PHYSICAL_DEVICE_TYPE_CPU")
            self.assertFalse(actions.proven(steps))
            probe.return_value = Done(0, "deviceType = PHYSICAL_DEVICE_TYPE_DISCRETE_GPU")
            self.assertTrue(actions.proven(steps))
            query.return_value = Done(1, "")
            self.assertFalse(actions.proven(steps))

    def test_foreign_repo_before_consent(self):
        from tropo import games, known
        self.conf.write_bytes(OFF + b"[foreign]\nServer = example")
        with patch.object(games, "sh") as run:
            self.assertFalse(known.installation("поставь steam").steps)
            run.assert_not_called()
