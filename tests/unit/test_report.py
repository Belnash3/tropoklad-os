"""Отчёт о поломке без личного: python3 -m unittest discover tests/unit"""

import errno
import io
import json
import re
import sqlite3
import stat
import sys
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))

DAY = "01.01.2026 00:00"          # дата в шапке отчёта во всех проверках
SERIAL = "PF3XYZ12"
DISK = "123e4567-e89b-12d3-a456-426614174000"
PANTRY = "https://api.vasya-service.example/v1"
KEY = "sk-live-TROPOkey1234567890"
WIFI = "wifipassword123"
# По одному примеру каждого вида личного. Ничего из этого не должно оказаться в файле.
PRIVATE = ("vasya", "Вася", "Пупкин", "olia", "Ольга", "/home/", "Васин-ноутбук", "Васин ноутбук", "паспорт.pdf",
           "secret.txt", "192.168.1.5", "10.0.0.7", "aa:bb:cc:dd:ee:ff", "fe80::", "Васина сеть", "Соседский", "Дом",
           "vasya.petrov@example.org", "912 345-67-89", "123-45-67", SERIAL, "ABC123456", DISK, "550e8400", KEY,
           "hunter2secret", "abc123def456", WIFI, "codexsecretkey123456", "clubsecret-987654321", "localmodelkey123456",
           "vasya-service.example", "Васин сервис", "пароль 12345", "надо запустить pipewire", "echo Вася", "для Васи",
           "редактор для", "ДЕКОЙ")


class Fake:
    """Подменяет запуск программ: помнит вызовы и отвечает заданным."""

    def __init__(self, miss, **answers):
        self.calls, self.miss = [], miss
        self.answers = {k.replace("_", " "): v for k, v in answers.items()}

    def __call__(self, *cmd, **_):
        self.calls.append(" ".join(cmd))
        for k, v in self.answers.items():
            if " ".join(cmd).startswith(k):
                return v
        return self.miss


def line(message: str, priority: str = "3") -> str:
    return json.dumps({"MESSAGE": message, "PRIORITY": priority}, ensure_ascii=False)


JOURNAL = "\n".join(map(line, [
    'cupsd: Unable to open "/home/vasya/Документы/паспорт.pdf" - Permission denied',
    "cupsd: connecting to 192.168.1.5:631 from client 10.0.0.7 (aa:bb:cc:dd:ee:ff)",
    f"cupsd[312]: authorized as vasya on Васин-ноутбук, серийный номер {SERIAL}",
    "ipp: client fe80::1ff:fe23:4567:890a asked for file:///home/olia/foto.jpg",
    "notify vasya.petrov@example.org or call +7 912 345-67-89, 8 (495) 123-45-67",
    f"printer serial: {SERIAL}, Serial Number: ABC123456, disk {DISK}",
    "device token 550e8400-e29b-41d4-a716-446655440000 offline",
    f"upstream {PANTRY}/models said 502; Authorization: Bearer {KEY}",
    f"wifi: connection 'Васина сеть' ssid=Дом psk={WIFI} password: hunter2secret api_key=abc123def456",
    "wpa_supplicant: Trying to associate with SSID 'Соседский Wi-Fi 5G'",
    "root: /root/.bashrc and ~/Downloads/secret.txt failed",
    "keys TROPO_CODEX_KEY=codexsecretkey123456 club: clubsecret-987654321 local: localmodelkey123456",
    "mount /run/media/vasya/ФОТО-olia: busy, asked by vasya@Васин-ноутбук, copy vasya_backup in /srv/olia/x",
]))


class Tty(io.StringIO):
    def isatty(self):
        return True


class Report(unittest.TestCase):
    def setUp(self):
        from tropo import base, cli, health, journal, report, upgrade
        self.base, self.cli, self.health, self.journal, self.report, self.upgrade = base, cli, health, journal, report, upgrade
        self.done = base.Done
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.home = tmp / "home" / "vasya"
        self.home.mkdir(parents=True)
        etc, state = tmp / "etc", tmp / "state"
        for mod, name, value in (
                (base, "ETC", etc), (base, "STATE", state), (report, "STATE", state),
                (journal, "STATE", state), (journal, "DB", state / "journal.db"),
                (upgrade, "LOG", tmp / "pacman.log"), (report, "PASSWD", tmp / "passwd"), (report, "HOST", tmp / "hostname"),
                (report, "MACHINE", tmp / "machine-info"), (report, "DMI", tmp / "dmi"), (report, "NM", tmp / "nm"),
                (report, "BY_UUID", (tmp / "by-uuid",)), (report, "owner", lambda: 1000), (report, "home", lambda: self.home)):
            self.enterContext(mock.patch.object(mod, name, value))
        self.enterContext(mock.patch.object(self.report.pc, "about", return_value={
            "parts": [{"id": "cpu", "name": "Процессор", "said": "Example CPU", "more": "4 ядра"}]}))
        self.fake = Fake(base.Done(0, ""), **{
            "systemctl list-units --state=failed": self.done(0, "cups.service\n"),
            "systemctl show": self.done(0, "Result=exit-code\nExecMainStatus=1\n"),
            "systemctl --user": self.done(1, "Failed to connect to bus"),
            "nmcli -t": self.done(0, "1111:Васина сеть:802-11-wireless\n2222:Дом:802-3-ethernet\n"),
            "nmcli -g": self.done(0, "Васина сеть"),
            "pacman -Q": self.done(0, "tropoklad 0.1.0-1\nplasma-desktop 6.2.4-1\nmesa 25.0.1-1\n"),
            "journalctl": self.done(0, JOURNAL)})
        for mod in (report, health):
            self.enterContext(mock.patch.object(mod, "sh", self.fake))
        self.asked, self.reply = [], lambda parts: json.dumps(report.private(parts), ensure_ascii=False)
        self.enterContext(mock.patch.object(report.subprocess, "run", self.root))
        self.enterContext(mock.patch("os.geteuid", return_value=1000))
        self.out = self.enterContext(mock.patch("sys.stdout", new_callable=io.StringIO))
        self.plant()

    def plant(self):
        """Личное лежит там, откуда отчёт его знает. Незнакомые источники помечены словом ДЕКОЙ."""
        etc, state = self.base.ETC, self.base.STATE
        self.report.PASSWD.write_text("root:x:0:0:root:/root:/bin/bash\nvasya:x:1000:1000:Вася Пупкин,,,:/home/vasya:/bin/bash\n"
                                 "olia:x:1001:1001:Ольга Иванова:/home/olia:/bin/bash\n"
                                 "tropo-club:x:971:971::/var/lib/tropo-club:/usr/bin/nologin\n")
        self.report.HOST.write_text("Васин-ноутбук\n")
        self.report.MACHINE.write_text('PRETTY_HOSTNAME="Васин ноутбук"\n')
        self.report.DMI.mkdir()
        (self.report.DMI / "product_serial").write_text(SERIAL + "\n")
        (self.report.DMI / "product_uuid").write_text("550e8400-e29b-41d4-a716-446655440000\n")
        (self.report.DMI / "chassis_serial").write_text("To be filled by O.E.M.\n")     # заглушка завода, не номер
        self.report.NM.mkdir()
        (self.report.NM / "home.nmconnection").write_text(f"[wifi-security]\npsk={WIFI}\n")
        self.report.BY_UUID[0].mkdir()
        (self.report.BY_UUID[0] / DISK).touch()
        keys = state / "keys"
        keys.mkdir(parents=True)
        (keys / "pantry.json").write_text(json.dumps(
            {"next": 2, "services": [{"id": 1, "name": "Васин сервис", "url": PANTRY, "key": KEY}]}))
        (keys / "club.key").write_text("clubsecret-987654321\n")
        (keys / "codex.env").write_text("TROPO_CODEX_KEY=codexsecretkey123456\n")
        self.base.write_atomic(etc / "agent.toml", f'# ДЕКОЙ_НАСТРОЙКА vasya\n[model]\nkey_file = "{etc}/api.key"\n')
        (etc / "api.key").write_text("localmodelkey123456\n")
        (state / "post").mkdir()
        (state / "post/plan-1.json").write_text('{"ДЕКОЙ_ПИСЬМО": "почини звук для Васи"}')
        (state / "pantry-summary.json").write_text('{"last": 1, "services": [{"name": "ДЕКОЙ_КЛАДОВАЯ"}]}')
        (self.home / "письмо.txt").write_text("ДЕКОЙ_ДОМ vasya")
        # Журнал агента: что менял. Цели просьб и объяснения нейросети в отчёт не берём.
        cid = self.journal.add("человек", "почини звук для Васи, пароль 12345", "Нейросеть: надо запустить pipewire",
                          [("install_package", {"package": "vlc"})], 1, "started")
        self.journal.finish(cid, "done", 2)
        cid = self.journal.add("Codex", "почини звук для Васи", "ответ Codex: надо запустить pipewire",
                          [("codex", {"task": "почини звук для Васи на Васин-ноутбук", "unit": ""})], 3, "started")
        self.journal.finish(cid, "reverted", 4, "не вышло почини звук для Васи, ошибка: /home/vasya/x агенту закрыт")
        cid = self.journal.add("человек", "поставь метку", "ответ", [("run_command", {"command": "echo Вася > f"})], 5, "started")
        self.journal.finish(cid, "reverted", 6, "не вышло выполнить: echo Вася, упала служба печати (cups.service)")
        self.journal.add("человек", "поставь редактор для Ольги", "ответ", [("find_package", {"query": "редактор для Ольги"})],
                    None, "offered")
        self.journal.add("crew/41/fixer/ef528dff", "текст просьбы из письма", "ответ",
                    [("enable_unit", {"unit": "pipewire.socket"})], None, "offered")
        old = self.journal.add("человек", "старая просьба vasya", "", [("install_package", {"package": "nano"})], 7, "started")
        self.journal.finish(old, "done", 8)
        with closing(sqlite3.connect(self.journal.DB)) as con, con:
            con.execute("update changes set at=? where id=?", (time.time() - self.report.WEEK - 3600, old))
        self.upgrade.LOG.write_text("[2026-12-25T03:00:00+0000] [PACMAN] starting full system upgrade\n"
                               "[2026-12-25T03:00:30+0000] [ALPM] transaction completed\n")

    def root(self, cmd, *, input, **_):
        """Часть с правами: пароль дали, если есть чем ответить."""
        self.asked.append(" ".join(cmd))
        return SimpleNamespace(returncode=0 if self.reply else 126, stdout=self.reply(json.loads(input)) if self.reply else "")

    def refuse(self):
        self.reply = None

    def saved(self) -> list[Path]:
        return sorted(self.home.glob("Отчёт Тропо *.txt"), key=lambda p: p.stat().st_mtime_ns)

    def collect(self, words="звук пропал", *, lines=False, tty=False, answer="д", yes=False):
        first = json.dumps(words, ensure_ascii=False) + "\n" if lines else ""
        # Дата в отчёте стоит на месте: иначе два отчёта по обе стороны смены минуты считаются разными.
        with mock.patch.object(self.report, "day", return_value=DAY), \
                mock.patch("sys.stdin", (Tty if tty else io.StringIO)(first + answer + "\n")):
            self.cli.cmd_report(SimpleNamespace(lines=lines, privileged=False, yes=yes, words=[] if lines else [words]))
        return self.out.getvalue()

    def test_nothing_private_in_the_file_and_the_meaning_stays(self):
        self.collect(tty=True)
        files = self.saved()
        self.assertEqual(len(files), 1)
        self.assertEqual(stat.S_IMODE(files[0].stat().st_mode), 0o600)
        text = files[0].read_text()
        for leak in PRIVATE:
            self.assertNotIn(leak, text)
        for said in ("Что случилось\n  звук пропал", "Процессор: Example CPU, 4 ядра", "Ядро: ", "KDE Plasma 6.2.4",
                     "tropoklad 0.1.0-1", "mesa 25.0.1-1", "человек · сделано: установить vlc",
                     "Codex · вернул назад: поручить Codex", "почему вернул: не вышло, причина вырезана",
                     "почему вернул: не вышло, упала служба печати (cups.service)",
                     "чинильщик · ждёт тебя: включить службу звука (pipewire.socket)", "человек · ждёт тебя: искать пакет",
                     "выполнить команду", "cups.service: результат exit-code, код 1", "ERROR: ", "Permission denied",
                     "said 502", "Trying to associate with SSID", "Последнее обновление",
                     "Arch: " + DAY,
                     "<человек>", "<сеть 1>", "<сеть 2>", "<сервис 1>", "<серийный номер>", "<UUID диска>"):
            self.assertIn(said, text)
        self.assertNotIn("nano", text)                       # старше недели
        self.assertRegex(self.out.getvalue(), r"\nСкрыто мест: \d+\.\n")   # показано целиком и сколько скрыто, до вопроса
        self.assertLess(self.out.getvalue().index("Упавшие службы"), self.out.getvalue().index("Сохранить отчёт"))

    def test_refused_password_gives_report_without_journal(self):
        self.refuse()
        out = self.collect(tty=True)
        self.assertIn(self.report.REFUSED, out)
        text = self.saved()[0].read_text()
        self.assertIn(self.report.NO_JOURNAL.strip(), text)       # и так и написано
        self.assertIn("cups.service: результат exit-code, код 1", text)
        for leak in ("Permission denied", "said 502", *PRIVATE):
            self.assertNotIn(leak, text)

    def test_no_journal(self):
        self.fake.answers["journalctl"] = self.done(0, "No journal files were found. Due to permissions, non-sudo users can't.\n")
        self.journal.DB.unlink()
        self.collect()
        text = self.saved()[0].read_text()
        self.assertNotIn("No journal files", text)
        self.assertIn("в журнале за эту загрузку пусто", text)
        self.assertIn("За неделю агент ничего не менял.", text)
        self.fake.answers["systemctl list-units --state=failed"] = self.done(0, "")
        self.collect()
        text = self.saved()[-1].read_text()
        self.assertIn("Упавших системных служб нет.", text)
        self.assertNotIn("Журнал служб", text)

    def test_systemd_did_not_answer(self):
        self.fake.answers["systemctl list-units --state=failed"] = self.done(127, "systemctl: нет такой программы\n")
        text, _ = self.report.build(self.report.gather(""), None)
        self.assertIn("Не удалось узнать, какие службы упали: systemd не ответил.", text)
        self.assertNotIn("systemctl", text)
        self.assertNotIn("Упавших системных служб нет.", text)      # не «всё работает», а честно: не узнал

    def test_no_network(self):
        for name in ("getaddrinfo", "create_connection", "socket"):
            self.enterContext(mock.patch(f"socket.{name}", side_effect=AssertionError("отчёт пошёл в сеть")))
        self.collect()
        self.assertEqual(len(self.saved()), 1)

    def test_full_disk_keeps_no_broken_file(self):
        full = OSError(errno.ENOSPC, "No space left on device")     # на полном диске отказ приходит при записи на диск
        with mock.patch("os.fsync", side_effect=full):
            with self.assertRaises(self.base.TropoError) as failed:
                self.collect(tty=True)
            self.assertIn("Что случилось", self.out.getvalue())      # отчёт уже показан, его можно скопировать
            out = self.collect(lines=True, answer="да")              # окну то же самым сообщением, без ошибки
        self.assertEqual(self.saved(), [])                            # недописанного файла не осталось
        self.assertIn("Не смог сохранить", str(failed.exception))
        self.assertIn("Не смог сохранить отчёт", out)

    def test_old_report_stays(self):
        old = self.home / "Отчёт Тропо 2020-01-01 00-00.txt"
        old.write_text("старый отчёт")
        old.chmod(0o600)
        with mock.patch.object(self.report.time, "strftime", return_value="2020-01-01 00-00"):
            self.collect()
            self.collect()
        self.assertEqual(old.read_text(), "старый отчёт")
        self.assertEqual([p.name for p in self.saved()],
                         ["Отчёт Тропо 2020-01-01 00-00.txt", "Отчёт Тропо 2020-01-01 00-00 (2).txt",
                          "Отчёт Тропо 2020-01-01 00-00 (3).txt"])
        self.assertEqual({stat.S_IMODE(p.stat().st_mode) for p in self.saved()}, {0o600})

    def test_window_shows_whole_report_before_saving(self):
        # Место и память меряем один раз: между двумя отчётами они успевают измениться.
        self.enterContext(mock.patch.object(self.report, "_space", return_value=self.report._space()))
        events = [json.loads(x) for x in self.collect(lines=True, answer="нет").splitlines()]
        self.assertEqual([e["say"] for e in events[:2]], [self.report.COLLECTING, self.report.ASKING])
        self.assertEqual(self.saved(), [])                  # «Не надо»: файла нет
        self.assertFalse(any("report" in e for e in events))
        self.assertEqual(events[-1], {"end": "Отчёт не сохранил."})
        shown = next(e["ask"] for e in events if "ask" in e)
        count = next(e["say"] for e in events if "скрыто мест" in e["say"])
        self.assertRegex(count, r"^Отчёт собран, скрыто мест: \d+\.")
        self.assertGreater(int(re.search(r"скрыто мест: (\d+)", count)[1]), 20)
        events = [json.loads(x) for x in self.collect(lines=True, answer="да").splitlines()]
        self.assertEqual(next(e["ask"] for e in events if "ask" in e), shown)
        self.assertEqual(shown, self.saved()[0].read_text())      # целиком, буква в букву, как в файле
        path = str(self.saved()[0])
        self.assertEqual([e for e in events if "report" in e], [{"report": path}])
        self.assertEqual(events[-1], {"end": f"Отчёт сохранён: {path}"})
        self.assertLess(next(i for i, e in enumerate(events) if "ask" in e), events.index({"report": path}))
        self.assertEqual(events[-2], {"report": path})

    def test_root_never_gives_keys_away(self):
        """Пароль дают на журнал. Программа, которая его выпросила, не должна получить ключи и пароли Wi-Fi."""
        got = self.report.private([f"мой ключ {KEY}, сеть {WIFI}", f"номер {SERIAL}"])
        said = json.dumps(got, ensure_ascii=False)
        for secret in (KEY, WIFI, SERIAL, PANTRY, "codexsecretkey123456", "clubsecret-987654321", "localmodelkey123456"):
            self.assertNotIn(secret, said)
        self.assertEqual(got["parts"], ["мой ключ <ключ>, сеть <ключ>", "номер <серийный номер>"])
        self.assertGreater(got["hits"], 5)

    def test_password_is_asked_once_and_without_the_words(self):
        self.collect("звук пропал для Васи", tty=True)
        self.collect(lines=True, words="звук пропал для Васи")
        self.assertEqual(self.asked, ["sudo /usr/bin/tropo report --privileged", "pkexec /usr/bin/tropo report --privileged"])

    def test_unreadable_answer_counts_as_refusal(self):
        self.reply = lambda _: "мусор"
        out = self.collect()
        self.assertIn(self.report.UNREAD, out)
        self.assertIn(self.report.NO_JOURNAL.strip(), self.saved()[0].read_text())

    def test_root_reads_journal_without_password(self):
        with mock.patch("os.geteuid", return_value=0), mock.patch("os.fchown") as chown:
            self.collect(tty=True)
        self.assertEqual(self.asked, [])
        self.assertEqual([call.args[1] for call in chown.call_args_list], [1000])      # файл достаётся человеку
        self.assertIn("ERROR: ", self.saved()[0].read_text())

    def test_privileged_part_needs_root(self):
        with mock.patch("os.geteuid", return_value=1000), self.assertRaises(self.base.TropoError):
            self.cli.cmd_report(SimpleNamespace(lines=False, privileged=True, yes=False, words=[]))

    def test_without_a_terminal_saves_only_with_yes(self):
        out = self.collect(answer="")                           # спросить некому
        self.assertEqual(self.saved(), [])
        self.assertIn("tropo report --yes", out)
        self.collect(answer="", yes=True)
        self.assertEqual(len(self.saved()), 1)

    def test_size_limit(self):
        units = [f"unit{i}.service" for i in range(12)]
        self.fake.answers["systemctl list-units --state=failed"] = self.done(0, "\n".join(units) + "\n")
        big = "\n".join("ERROR: " + "я" * 600 for _ in range(25))
        text, _ = self.report.build(["", ""], {"log": dict.fromkeys(units, big), "parts": self.report.gather(""), "hits": 0})
        self.assertLessEqual(len(text.encode()), self.report.LIMIT)
        self.assertTrue(text.endswith(self.report.TOO_LONG))
        self.assertLess(text.index("Что менял агент"), text.index("ERROR:"))     # журнал последним: режем его конец

    def test_same_private_gets_the_same_mark(self):
        text, hits = self.report.clean("a 'Васина сеть' b Васина сеть c 'Дом'", {"Васина сеть": "<сеть 1>", "Дом": "<сеть 2>"})
        self.assertEqual((text, hits), ("a '<сеть 1>' b <сеть 1> c '<сеть 2>'", 3))
        self.assertEqual(self.report._fields(r"uuid\:WithName:x:y"), ["uuid:WithName", "x", "y"])

    def test_stock_names_are_not_personal(self):
        self.report.HOST.write_text("archlinux\n")
        self.report.PASSWD.write_text("user:x:1000:1000::/home/user:/bin/bash\n")
        text, hits = self.report.clean("host archlinux for user in /home/user/x", self.report.people() | self.report.hostname())
        self.assertEqual((text, hits), ("host archlinux for user in <домашний путь>", 1))
        self.report.HOST.write_text("tropoklad\n")
        self.report.MACHINE.write_text('PRETTY_HOSTNAME="Васин ноутбук"\n')
        self.assertEqual(self.report.hostname(), {"Васин ноутбук": "<компьютер>"})

    def test_meaning_survives_the_cuts(self):
        kept = "user@1000.service: Failed; at 11:20:03; tropoklad 0.1.0; Mesa 25.0.1-1; keyboard=x; monkey=banana123"
        keys = "; home-olia.mount; TROPO_CODEX_KEY=codexsecretkey123456; OPENAI_API_KEY='abc123def'"
        text, hits = self.report.clean(kept + keys, {"olia": "<человек 2>"})
        self.assertEqual(text, kept + "; home-<человек 2>.mount; TROPO_CODEX_KEY=<ключ>; OPENAI_API_KEY='<ключ>'")
        self.assertEqual(hits, 3)
