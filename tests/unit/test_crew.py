import json
import os
import sys
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))


def step(name, **args):
    return {"action": name, "why": "проверка", "args": args}


INSTALL = step("install_package", package="kdenlive")
FIX = step("restart_unit", unit="audio.service")
FINISH = step("finish", summary="Всё готово")
PLAN = {"tasks": [{"role": "fixer", "goal": "звук"}, {"role": "installer", "goal": "монтаж"}]}


class Crew(unittest.TestCase):
    def setUp(self):
        from tropo import actions, agent, crew, engine, health, journal, model, pantry, post
        self.scan = self.enterContext(patch.object(crew.known, "scan", return_value=[]))
        self.crew, self.post = crew, post
        self.state = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(actions.programs, "CATALOG", self.state))
        self.enterContext(patch.object(pantry, "listen"))
        self.config = {"agent": {"mode": "auto", "max_steps": 6}}
        for module in (crew, agent):
            self.enterContext(patch.object(module, "load_config", return_value=self.config))
        for module in (post, journal, engine):
            self.enterContext(patch.object(module, "STATE", self.state))
        self.enterContext(patch.object(journal, "DB", self.state / "changes.db"))
        self.ask, self.nudged = Mock(), 0

        def ask(talk, *rest, **named):         # на напоминание «ты ничего не предложил» сценарии отвечают одинаково
            if talk[-1]["content"].startswith("You proposed nothing"):
                self.nudged += 1
                return FINISH
            return self.ask(talk, *rest, **named)

        self.enterContext(patch.object(model, "ask_json", ask))
        self.notify = self.enterContext(patch.object(crew, "sh"))
        self.timer = self.enterContext(patch.object(crew, "_timer"))
        self.proven = self.enterContext(patch.object(crew, "proven", return_value=True))
        self.probe = self.enterContext(patch.object(health, "probe", return_value=health.Health()))
        self.enterContext(patch.object(agent, "_facts", return_value=""))
        self.enterContext(patch.object(actions, "download"))
        self.enterContext(patch.multiple(engine, SETTLE=0, sh=Mock(return_value=actions.Result(True, "")),
                                         snap=Mock(pre=lambda _: 1, post=lambda *_: 2, booted=lambda: False)))
        self.action = Mock(return_value=actions.Result(True, "ок"))
        self.enterContext(patch.dict(actions.ALL, {
            n: replace(actions.ALL[n], check=dict, run=self.action) for n in ("restart_unit", "install_package")}))

    def process(self, *answers):
        self.ask.side_effect = answers
        self.crew.submit("звук и монтаж")
        self.ask.assert_not_called()
        self.crew.run()
        return self.post.status()

    def test_both(self):
        text = self.process(PLAN, FIX, FINISH, INSTALL, FINISH)
        self.notify.assert_called_once()
        self.assertIn("audio.service", text)
        self.assertIn("kdenlive", text)
        self.assertEqual(text.count("tropo undo"), 2)
        self.crew.run()
        self.assertEqual(self.action.call_count, 2)

    def test_refused(self):
        from tropo import journal
        text = self.process(PLAN, step("remove_package", package="x"), FINISH, FIX, INSTALL, FINISH)
        self.assertEqual(len(journal.recent(status="refused")), 2)
        self.assertIn("отказано", text)
        self.action.assert_called_once_with({"package": "kdenlive"})

    def test_invalid_and_false_finish(self):
        from tropo import health, model
        self.probe.side_effect = [health.Health(), health.Health(network=False)]
        text = self.process(model.InvalidAnswer(), FINISH)
        self.assertIn("звук и монтаж", self.ask.call_args.args[0][1]["content"])
        self.assertIn("изменений в журнале нет", text)
        self.assertIn("пропала сеть", text)
        self.assertNotIn("готово", text)

    def test_ask(self):
        from tropo import cli
        self.config["agent"]["mode"] = "ask"
        text = self.process(PLAN, FIX, FINISH, INSTALL, FINISH)
        self.action.assert_not_called()
        self.assertEqual(text.count("tropo yes"), 2)
        self.assertFalse(list(self.state.glob("post/*/work/*.json")))
        with patch.object(cli, "root"):
            cli.main(["yes", "2"])
        self.action.assert_called_once_with({"package": "kdenlive"})
        self.assertIn("tropo undo 3", self.post.status())
        self.assertNotIn("tropo yes 2", self.post.status())
        self.assertIn("tropo yes 1", self.post.status())

    def test_done_is_checked(self):
        """По журналу «сделано», а программы в системе нет: так и говорим."""
        self.proven.side_effect = lambda steps: steps[0][0] != "install_package"
        text = self.process(PLAN, FIX, FINISH, INSTALL, FINISH)
        self.assertIn("Чинильщик: сделано, проверил", text)
        self.assertIn("Установщик: по журналу сделано, а на деле нет", text)

    def test_old_journal_with_same_numbers(self):
        """После отката системы номера писем повторяются. Чужое «сделано» в итог попасть не должно."""
        import shutil
        self.process(PLAN, FIX, FINISH, INSTALL, FINISH)
        shutil.rmtree(self.state / "post")
        (self.state / "crew-results.json").unlink()
        self.ask.reset_mock()
        text = self.process(PLAN, FINISH, FINISH)
        self.assertNotIn("сделано", text)
        self.assertEqual(text.count("изменений в журнале нет"), 2)

    def test_words_are_not_a_proposal(self):
        """Агент нашёл причину и написал «нужно включить», но ничего не предложил. Напоминаем один раз."""
        self.config["agent"]["mode"] = "ask"
        self.process({"tasks": PLAN["tasks"][:1]}, FINISH)
        self.assertEqual(self.nudged, 1)
        self.ask.reset_mock()
        self.process({"tasks": PLAN["tasks"][:1]}, FIX, FINISH)
        self.assertEqual(self.nudged, 1)

    def test_ask_two_causes(self):
        self.config["agent"]["mode"] = "ask"
        second = {**FIX, "args": {"unit": "second.service"}}
        text = self.process({"tasks": PLAN["tasks"][:1]}, FIX, second, FINISH)
        self.action.assert_not_called()
        self.assertEqual(text.count("tropo yes"), 2)

    def test_offline(self):
        from tropo.base import TropoError
        self.process(TropoError("нет сети"))
        self.ask.assert_called_once()
        self.assertFalse(list((self.state / "post/wake").iterdir()))
        self.assertTrue((self.state / "post/foreman/in/10.json").exists())
        self.ask.side_effect = TropoError("нет сети")
        self.assertFalse(self.crew.run(), "служба должна узнать, что надо повторить")
        self.ask.side_effect = [PLAN, FINISH, FINISH]
        self.assertTrue(self.crew.run())
        self.notify.assert_called_once()

    def test_resume_partial_plan(self):
        from tropo.base import TropoError
        self.process(PLAN, FIX, FINISH, TropoError("нет сети"))
        self.notify.assert_not_called()
        self.ask.side_effect = [INSTALL, FINISH]
        self.crew.run()
        self.assertEqual(self.action.call_count, 2)
        self.assertEqual(self.post.status().count("tropo undo"), 2)
        self.notify.assert_called_once()

    def test_boot_after_interruption(self):
        with self.assertRaises(KeyboardInterrupt):
            self.process(PLAN, FIX, KeyboardInterrupt())
        self.assertTrue((self.state / "post/fixer/work/11.json").exists())
        self.ask.side_effect = [INSTALL, FINISH]
        self.crew.run()
        self.assertEqual(self.action.call_count, 2)
        self.assertFalse(list(self.state.glob("post/*/work/*.json")))
        self.assertEqual(self.post.status().count("tropo undo"), 2)

    def test_human_undid_the_interrupted(self):
        """Службу убили посреди изменения, человек отменил его сам. Не повторяем и не держим остальные поручения."""
        from tropo import engine, journal

        class Killed(BaseException):
            pass
        self.action.side_effect = Killed
        with self.assertRaises(Killed):
            self.process({"tasks": PLAN["tasks"][:1]}, FIX)
        self.assertEqual(journal.get(1)["status"], "started")
        self.action.side_effect = None
        engine.undo(1)
        self.ask.side_effect = [{"tasks": PLAN["tasks"][1:]}, INSTALL, FINISH]
        self.crew.submit("монтаж")
        self.crew.run()
        self.assertEqual(self.action.call_count, 2)
        self.assertEqual([(r["id"], r["status"]) for r in journal.recent()], [(2, "done"), (1, "undone")])
        self.assertFalse(list(self.state.glob("post/*/work/*.json")))

    def test_locked_letter(self):
        import fcntl
        self.crew.submit("звук")
        with (self.state / "post/foreman/in/10.json").open() as stream:
            fcntl.flock(stream, fcntl.LOCK_EX)
            self.crew.run()
        self.assertFalse(list((self.state / "post/wake").iterdir()))
        self.ask.assert_not_called()

    def test_still_failed(self):
        from tropo import health
        self.probe.return_value = health.Health(failed=frozenset({"audio.service"}))
        text = self.process({"tasks": PLAN["tasks"][:1]}, FIX, FINISH)
        self.assertIn("не вышло запустить audio.service", text)
        self.assertIn("tropo undo 1", text)

    def test_single_or_ambiguous(self):
        for text, role in (("Поставь vlc", "installer"), ("Почини звук", "fixer"),
                           ("Нет интернета после включения", "fixer"), ("Не запускается cups.service", "fixer")):
            self.assertEqual(self.crew.split(text), [{"role": role, "goal": text}])
        self.ask.assert_not_called()
        self.ask.return_value = PLAN
        for text in ("Поставь vlc и почини звук", "Почини звук, сеть", "Поставь музыку", "сложно"):
            self.assertEqual(self.crew.split(text), PLAN["tasks"])
        self.assertEqual(self.ask.call_count, 4)

    def test_catalog_waits_for_consent_even_in_auto(self):
        import gzip

        from tropo import programs
        from tropo.base import Done

        xml = """<components><component><name>Kdenlive</name><pkgname>kdenlive</pkgname>
        <summary>Video editor</summary></component><component><name>Shotcut</name>
        <pkgname>shotcut</pkgname><summary>Видеоредактор</summary></component></components>"""
        (self.state / "extra.xml.gz").write_bytes(gzip.compress(xml.encode()))
        with patch.object(programs, "sh", return_value=Done(0, "extra kdenlive 1\nextra shotcut 1")):
            self.crew.submit("Поставь программу для монтажа")
            self.crew.run()
            choices = self.crew.recent()[0]
            self.assertIn("kdenlive", choices["details"])
            self.assertIn("shotcut", choices["details"])
            self.assertFalse(choices["actions"])
            self.crew.submit("Поставь kdenlive")
            self.crew.run()
            self.assertTrue(self.crew.recent()[0]["actions"][0]["offer"])
        self.ask.assert_not_called()
        self.action.assert_not_called()

    def test_steam_one_offer_in_auto(self):
        from tropo import games
        conf = self.state / "pacman.conf"
        conf.write_bytes(b"[options]")
        with (patch.object(games, "CONF", conf),
              patch.object(games, "preview", return_value=(["lib32-vulkan-intel", "steam"], "Скачать 123 МБ"))):
            self.crew.submit("Хочу играть")
            self.crew.run()
            item = self.crew.recent()[0]
            self.assertIn("123 МБ", item["details"])
            action, = item["actions"]
            self.assertTrue(action["offer"])
            for part in ("32-битными", "обновить всю систему", "lib32-vulkan-intel", "steam"):
                self.assertIn(part, action["title"])
            self.assertEqual(conf.read_bytes(), b"[options]")
        self.ask.assert_not_called()
        self.action.assert_not_called()

    def test_verified_install_skips_finish(self):
        from tropo.base import Done
        self.notify.return_value = Done(0, "kdenlive")
        self.ask.side_effect = [INSTALL]
        self.crew.submit("Установи kdenlive")
        self.assertTrue(self.crew.run())
        self.ask.assert_called_once()
        self.notify.assert_any_call("pacman", "-Q", "kdenlive")
        self.assertIn("tropo undo", self.post.status())

    def test_prefix_and_installer_menu(self):
        from tropo import agent
        prompts = []
        replies = iter([step("find_package", query="vlc"), FINISH])

        def reply(talk, schema):
            prompts.append(talk[0].copy())
            self.assertEqual(set(schema["properties"]["action"]["enum"]), self.crew.ALLOWED["installer"] | {"finish"})
            self.assertNotIn("unit", schema["properties"]["args"]["properties"])
            return next(replies)

        self.ask.side_effect = reply
        with patch.object(agent, "_step", return_value="vlc"):
            agent.run("цель", agent.Screen(), "тест", allowed=self.crew.ALLOWED["installer"])
        self.assertEqual(prompts[0], prompts[1])
        self.assertEqual(prompts[0]["role"], "system")
        for hidden in ("unit_log", "restore_file", "run_command", "цель"):
            self.assertNotIn(hidden, prompts[0]["content"])
        self.assertIn("install_package", prompts[0]["content"])

    def test_old_log_keeps_middle_errors(self):
        import json

        from tropo import actions, agent
        from tropo.base import Done
        lines = [json.dumps({"MESSAGE": f"line {i} " + "x" * 200}) for i in range(40)]
        lines[18] = json.dumps({"MESSAGE": "parser stopped at /etc/foo.conf:42\nline two", "PRIORITY": "3"})
        lines[19] = "ERROR: typo lisetn"
        lines[20] = "Ошибка запуска сервера"
        lines[21:23] = [f"Dec 26 10:00:0{i} myhost foo[5]: failed to bind" for i in (1, 2)]
        raw = "\n".join(lines)
        logs = [raw, raw.replace("line 15", "second"), raw.replace("line 15", "third")]
        answers = [Done(0, out) for log in logs for out in ("", "status", log)]
        self.ask.side_effect = [*(step("unit_log", unit=f"s{i}") for i in range(3)), FINISH]
        with patch.object(actions, "sh", side_effect=answers):
            agent.run("цель", agent.Screen(say=lambda _: None), "тест")
        history = self.ask.call_args.args[0]
        old = history[3]["content"]
        self.assertIn("s0", history[2]["content"])
        for marker in ("line 0 ", "line 39 ", "parser stopped at /etc/foo.conf:42", "line two", "ERROR: typo lisetn",
                       "Ошибка запуска сервера", "failed to bind (×2)"):
            self.assertIn(marker, old)
        for marker in ("line 15 ", "myhost", "10:00:"):
            self.assertNotIn(marker, old)
        for i, log in enumerate(logs[1:], 1):
            expected = "Result of unit_log:\nstatus\n--- журнал ---\n" + actions._journal(log)
            self.assertEqual(history[3 + 2 * i]["content"], expected)

    def test_loop_stops_after_warning(self):
        from tropo import agent
        self.ask.return_value = step("disk_usage")
        with patch.object(agent, "_step", return_value="мало места") as run:
            report = agent.run("цель", agent.Screen(), "тест")
        run.assert_called_once()
        self.assertEqual(self.ask.call_count, 3)
        self.assertIn("повторяет", report.summary)

    def test_successful_action_is_not_proof(self):
        from tropo import agent
        from tropo.base import Done
        self.notify.return_value = Done(1, "inactive")
        self.ask.side_effect = [FIX, FINISH, FINISH]
        self.crew.submit("Не запускается audio.service")
        self.assertTrue(self.crew.run())
        self.assertEqual(self.ask.call_count, 3)
        self.assertIn("audio.service is inactive", self.ask.call_args.args[0][-1]["content"])
        self.action.assert_called_once()
        self.assertIn("net", agent._schema(["network_by_itself"])["properties"]["args"]["properties"])

    def test_private_question(self):
        import io
        import json
        from contextlib import redirect_stdout

        from tropo import cli
        text = '- "Почему"\nпропадала сеть?'
        self.ask.side_effect = [{"tasks": PLAN["tasks"][:1]}, step("finish", summary="Ответ про роутер")]
        stream = io.StringIO(json.dumps(text) + "\n")
        # Без подмены прав просьба ушла бы в настоящий sudo.
        with (patch.object(cli, "root"), patch.object(cli, "os", Mock(wraps=os, geteuid=lambda: 0)),
              patch.object(sys, "stdin", stream), redirect_stdout(io.StringIO()) as out):
            self.assertEqual(cli.main(["crew", "--lines"]), 0)
            self.assertEqual(self.crew.recent()[0]["request"], text)
            self.crew.run()
            self.assertEqual(cli.main(["post", "1"]), 0)
            self.assertIn("Ответ про роутер (со слов агента, изменений не было)", out.getvalue())
        self.assertEqual((self.state / "post/answer-11.json").stat().st_mode & 0o777, 0o600)
        for word in ("роутер", "Почему"):
            self.assertNotIn(word, self.post.status())
        with patch.object(self.crew, "_owner", return_value=987654):
            self.assertEqual(self.crew.recent(), [])
            self.assertEqual(self.crew.recent(1), [])

    def test_no_and_double_yes(self):
        from tropo import cli, journal
        self.config["agent"]["mode"] = "ask"
        self.process(PLAN, FIX, FINISH, INSTALL, FINISH)
        with patch.object(cli, "root"):
            self.assertEqual(cli.main(["no", "1"]), 0)
            self.assertEqual(cli.main(["yes", "1"]), 1)
            self.action.assert_not_called()
            self.assertEqual(cli.main(["yes", "--lines", "2"]), 0)
            self.assertEqual(cli.main(["yes", "2"]), 1)
        self.action.assert_called_once_with({"package": "kdenlive"})
        self.assertNotIn("монтаж", journal.get(2)["goal"])
        self.assertFalse(journal.get(2)["why"])

    def test_own_shelf_without_password(self):
        """Окно читает свои поручения само: файл виден только хозяину и обновляется с каждым шагом."""
        import os
        self.assertEqual(self.crew.mine(), [])
        self.crew.submit("звук")
        self.assertEqual(self.crew.mine()[0]["state"], "в очереди")
        shelf = self.state / f"crew-{os.getuid()}.json"
        self.assertEqual((shelf.stat().st_mode & 0o777, shelf.stat().st_uid), (0o600, os.getuid()))
        # Хозяин файла не root и может сделать с ним что угодно. Бригада от этого вставать не должна.
        os.link(shelf, self.state / "copy")
        self.ask.side_effect = [{"tasks": PLAN["tasks"][:1]}, FIX, FINISH]
        self.crew.run()
        self.assertEqual(self.crew.mine()[0]["state"], "готово")

    def test_trail_names_the_worker(self):
        from tropo import cli
        self.assertEqual([cli.who(by) for by in ("crew/41/fixer/ef528dff", "crew/12/installer/80d3e46a/yes", "человек")],
                         ["чинильщик", "установщик", "человек"])
    def test_crash_does_not_stop_the_crew(self):
        """Сбой в одном поручении: второе сделано, первое сказало о сбое и потом доделано само."""
        self.crew.submit("почини звук")
        self.crew.submit("почини сеть")
        self.ask.side_effect = [RuntimeError("сломалось внутри"), FIX, FINISH]
        with patch.object(self.crew.traceback, "print_exc"):
            self.assertFalse(self.crew.run())
        second, first = self.crew.mine()
        self.assertEqual((first["state"], second["state"]), ("сбой, попробую ещё раз", "готово"))
        self.assertIn("Попробую ещё раз сам", first["details"])
        self.ask.side_effect = [FIX, FINISH]
        self.assertTrue(self.crew.run())
        self.assertEqual(self.crew.mine()[1]["state"], "готово")
        self.assertNotIn("Попробую", self.crew.mine()[1]["details"])

    def test_third_crash_asks_the_human(self):
        from tropo.base import TropoError
        task = self.crew.submit("почини звук")
        self.crew.submit("почини сеть")
        limit = self.post.budget(task)["limit"]
        with patch.object(self.crew.traceback, "print_exc"):
            self.ask.side_effect = [RuntimeError("раз"), FIX, FINISH]
            self.assertFalse(self.crew.run())
            self.ask.side_effect = TropoError("нет ключа")          # это не сбой: счёт начинается заново
            self.assertFalse(self.crew.run())
            self.ask.side_effect = RuntimeError("снова")
            self.assertEqual([self.crew.run() for _ in range(3)], [False, False, True])
        calls = self.ask.call_count
        self.assertTrue(self.crew.run())
        self.assertEqual(self.ask.call_count, calls)                # больше не пробует
        row = self.crew.mine()[1]
        self.assertEqual((row["state"], row["paused"], row["question"]), ("ждёт тебя", True, self.post.STUCK))
        self.assertIn("Больше не пробую", row["details"])
        self.assertIn(f"{self.post.STUCK} sudo tropo crew-more {task}", self.post.status())
        self.crew.more(task)
        self.assertEqual(self.post.budget(task)["limit"], limit)
        self.assertEqual(self.crew.mine()[1]["state"], "в очереди")
        self.ask.side_effect = [FIX, FINISH]
        self.assertTrue(self.crew.run())
        self.assertEqual(self.crew.mine()[1]["state"], "готово")

    def test_third_crash_returns_the_interrupted_change(self):
        """Компьютер выключили посреди изменения, а потом бригада падает, не дойдя до письма мастера."""
        from tropo import engine
        task = self.crew.submit("почини звук")
        self.ask.side_effect = [FIX]
        self.enterContext(patch.object(self.crew.traceback, "print_exc"))
        with patch.object(self.crew, "_worker", side_effect=lambda *_: (engine.on_start.get()(12), self.fail())):
            self.assertFalse(self.crew.run())
        work = self.state / f"post/fixer/work/{task}1.json"
        self.assertEqual(json.loads(work.read_text())["change"], 12)
        self.scan.side_effect = RuntimeError("не дошёл")
        with patch.object(engine, "recover") as recover:
            self.assertFalse(self.crew.run())
            recover.assert_not_called()
            self.assertTrue(self.crew.run())
        recover.assert_called_once_with(12)
        self.assertTrue(work.exists())

    def test_no_old_notice_while_working(self):
        """Ключ нашёлся, бригада работает: просьба подключить ключ под поручением больше не висит."""
        from tropo.base import TropoError
        self.process(TropoError("нет ключа"))
        self.assertIn("ключ", self.crew.mine()[0]["details"])
        seen = []

        def look(*args, **kwargs):
            seen.append(self.crew.mine()[0])
            return [PLAN, FIX, FINISH, INSTALL, FINISH][len(seen) - 1]

        self.ask.side_effect = look
        self.crew.run()
        self.assertEqual({row["state"] for row in seen}, {"работает"})
        self.assertFalse([row for row in seen if "ключ" in row["details"]])

    def test_human_no_is_not_a_failure(self):
        from tropo import cli, journal
        self.config["agent"]["mode"] = "ask"
        self.process({"tasks": PLAN["tasks"][:1]}, FIX, FINISH)
        with patch.object(cli, "root"):
            self.assertEqual(cli.main(["no", "1"]), 0)
        self.assertEqual(self.crew.mine()[0]["state"], "отменено тобой")
        self.config["agent"]["mode"] = "auto"
        self.ask.reset_mock()
        self.process({"tasks": PLAN["tasks"][:1]}, FIX, FINISH)
        self.assertEqual(self.crew.mine()[0]["state"], "готово")
        journal.finish(2, "undone")
        self.crew.approved(2)
        self.assertEqual(self.crew.mine()[0]["state"], "отменено тобой")

    def test_answer_goes_with_the_deed(self):
        """Просили сделать и рассказать: ответ виден. Просто сделать: пересказ агента не повторяем."""
        told = step("finish", summary="Нажми F10, чтобы выйти.")
        for request, visible in (("поставь монтаж и покажи, как пользоваться", True), ("поставь монтаж и звук", False)):
            self.crew.submit(request)
            self.ask.side_effect = [{"tasks": PLAN["tasks"][1:]}, INSTALL, told]
            self.crew.run()
            row = self.crew.mine()[0]
            self.assertEqual(row["state"], "готово")
            self.assertEqual("Нажми F10" in row["details"], visible)

    def test_window_does_not_trust_journal(self):
        self.proven.return_value = False
        self.process(PLAN, FIX, FINISH, INSTALL, FINISH)
        row = self.crew.recent()[0]
        self.assertEqual(row["state"], "не вышло")
        self.assertEqual([a["real"] for a in row["actions"]], [False, False])

    def test_window_shows_plain_words(self):
        """Имя службы человеку ничего не говорит: в строке русские слова, имя отдельно и мелко."""
        self.process({"tasks": PLAN["tasks"][:1]}, step("restart_unit", unit="cups.service"), FINISH)
        action = self.crew.recent()[0]["actions"][0]
        self.assertEqual((action["title"], action["tech"]), ("перезапустить службу печати", "cups.service"))

    def test_wake_does_not_wait_for_the_pause(self):
        """Одно поручение ждёт ключ, служба спит до получаса: новое поручение будит её сразу, работающую не трогает."""
        from tropo import base
        for state, restarts in (("auto-restart", 1), ("running", 0), ("dead", 0)):
            with patch.object(base, "sh", return_value=base.Done(0, state + "\n")) as sh:
                self.crew.submit("почини сеть")
                self.assertEqual([c.args[1] for c in sh.call_args_list].count("restart"), restarts)
            self.assertTrue((self.state / "post/wake/new").exists())

    def test_tired_key_keeps_talk(self):
        """Ключ ушёл отдыхать посреди починки: продолжаем с того же шага, а не с начала."""
        from tropo.base import TropoError
        self.process({"tasks": PLAN["tasks"][:1]}, step("failed_units"), TropoError("ключ отдыхает"))
        from tropo import pantry
        self.assertEqual(self.crew.recent()[0]["state"], "ждёт ключ")
        wake = self.state / "post/wake/new"
        self.assertFalse(wake.exists())
        with patch.object(pantry, "STATE", self.state), patch.object(pantry, "request", return_value="OK"):
            pantry.add("новый", "https://api.example.org", "m", "test-only", ask=True)
        self.assertTrue(wake.exists())
        self.ask.side_effect = [FINISH]
        self.crew.run()
        self.assertFalse(wake.exists())
        self.assertIn("Result of failed_units", json.dumps(self.ask.call_args.args[0]))

    def test_shared_budget_and_continue(self):
        from tropo import cli, pantry
        self.config["agent"]["crew_tokens"] = 10
        replies = iter([PLAN, FIX, FINISH, INSTALL, FINISH])

        def reply(*args, **kwargs):
            pantry.before_request.get()()
            pantry.after_response.get()({}, {"usage": {"total_tokens": 5}})
            return next(replies)

        self.ask.side_effect = reply
        self.crew.submit("звук и монтаж")
        self.crew.run()
        self.assertEqual(self.post.budget(1)["used"], 10)
        row = self.crew.recent()[0]
        self.assertTrue(row["paused"])
        self.assertIn("Продолжить? sudo tropo crew-more 1", self.post.status())
        self.assertIn("монтаж", row["details"])
        self.assertIn("audio.service", row["actions"][0]["title"])
        self.crew.run()
        self.action.assert_called_once()
        with patch.object(cli, "root"):
            self.assertEqual(cli.main(["crew-more", "1"]), 0)
            self.assertEqual(cli.main(["crew-more", "1"]), 1)
        self.crew.run()
        self.assertEqual(self.post.budget(1)["used"], 20)
        self.crew.more(1)
        self.crew.run()
        self.assertEqual(self.crew.recent()[0]["state"], "готово")
        self.assertEqual(self.action.call_count, 2)

    def test_ten_and_estimate(self):
        for i in range(12):
            self.crew.submit(str(i))
        self.assertEqual([r["id"] for r in self.crew.recent()], list(range(12, 2, -1)))
        self.post._spent(1, {"question": "а" * 300}, {"answer": "б" * 300})
        self.assertGreaterEqual(self.post.budget(1)["used"], 600)

    def test_model_meter(self):
        import io
        import json

        from tropo import model
        self.crew.submit("Почему пропала сеть?")
        config = {"url": "", "provider": "ollama"}
        replies = [
            {"message": {"content": "да"}, "prompt_eval_count": 3, "eval_count": 4},
            {"choices": [{"message": {"content": "да"}}], "usage": {"prompt_tokens": 10, "completion_tokens": 5}},
            {"choices": [{"message": {"content": "да"}}]},
        ]

        def handle(letter):
            model._default(config, [], None, 1)
            self.assertEqual(self.post.budget(letter.task)["used"], 7)
            config.update(provider="openai", key_file=str(self.state / "absent"))
            model._default(config, [], None, 1)
            self.assertEqual(self.post.budget(letter.task)["used"], 22)
            model._default(config, [{"role": "user", "content": "а" * 100}], None, 1)
            self.assertGreater(self.post.budget(letter.task)["used"], 122)

        with patch.object(model, "name", return_value="test"), patch.object(
            model, "_post", side_effect=[io.StringIO(json.dumps(r)) for r in replies]
        ):
            self.post.process_one("foreman", handle)

    def test_empty_and_resting(self):
        from tropo import pantry
        self.assertEqual(self.crew.recent(), [])
        self.crew.submit("почини сеть")
        with patch.object(pantry, "summary", return_value={"services": []}):
            self.assertEqual(self.crew.recent()[0]["state"], "в очереди")
        with patch.object(pantry, "summary", return_value={"services": [{"state": pantry.REST, "until": 2000000000}]}):
            self.assertIn("ждёт ключ до", self.crew.recent()[0]["state"])

    def test_local_before_split(self):
        from tropo import known
        self.scan.return_value = [known.Problem("сеть остановлена", "сеть", (("restart_unit", {"unit": known.NM}),)),
                                  known.Problem("печать выключена", "печать", requested_only=True)]
        self.crew.submit("восстанови интернет")
        self.assertTrue(self.crew.run())
        self.ask.assert_not_called()
        self.action.assert_called_once_with({"unit": known.NM})
        self.assertNotIn("печать выключена", self.crew.recent()[0]["details"])
        self.assertIn("сделано, проверил", self.post.status())
        self.config["agent"]["mode"] = "ask"
        self.crew.submit("почини сеть")
        self.assertTrue(self.crew.run())
        self.assertEqual(self.action.call_count, 1)
        self.assertIn("tropo yes", self.post.status())
        self.ask.assert_not_called()

    def test_ignore_unrelated_model_proposal(self):
        from tropo import known
        self.scan.return_value = [known.Problem("выключена печать", "печать", (("enable_unit", {"unit": "cups.service"}),),
                                                "cups.service", True)]
        self.ask.side_effect = [step("enable_unit", unit="cups.service"), FINISH]
        self.crew.submit("почини звук")
        self.assertTrue(self.crew.run())
        self.assertIn("выключена печать", self.ask.call_args.args[0][1]["content"])
        self.assertNotIn("tropo yes", self.post.status())
        self.assertNotIn("выключена печать", self.crew.recent()[0]["details"])     # мог выключить и сам

    def night_clock(self, clock="04:00"):
        from datetime import datetime
        self.config["agent"]["night_time"] = clock
        self.enterContext(patch.object(self.crew, "POWER", self.state / "power"))
        self.start = datetime(2026, 1, 10, *map(int, clock.split(":"))).timestamp()
        self.now = self.enterContext(patch.object(self.crew.time, "time", return_value=self.start - 60))

    def test_night_cli_and_morning(self):
        from tropo import cli
        self.night_clock("03:15")
        with patch.object(cli, "root"), patch.object(cli, "os", Mock(wraps=os, geteuid=lambda: 0)):
            self.assertEqual(cli.main(["crew", "--night", "звук и монтаж"]), 0)
        self.assertIn("ждёт ночи", self.post.status())
        self.assertEqual(self.crew.recent()[0]["state"], "ждёт ночи")
        self.crew.run()
        self.ask.assert_not_called()
        self.now.return_value = self.start
        self.ask.side_effect = [PLAN, FIX, FINISH, INSTALL, FINISH]
        self.crew.run(night_only=True)
        self.assertEqual(self.action.call_count, 2)
        self.notify.assert_not_called()
        self.now.return_value += 14400
        self.crew.run()
        self.crew.run()
        self.notify.assert_called_once()
        self.assertIn("За ночь: сделано 1, ждут тебя 0", self.notify.call_args.args)

    def test_night_battery_and_resume(self):
        self.night_clock()
        self.crew.submit("ночная", night=True)
        battery = self.crew.POWER / "BAT0"
        battery.mkdir(parents=True)
        (battery / "type").write_text("Battery")
        (battery / "status").write_text("Discharging")
        self.now.return_value = self.start + 3600
        self.crew.run()
        self.ask.assert_not_called()
        (battery / "status").write_text("Charging")
        self.ask.side_effect = [PLAN, FIX, FINISH, INSTALL, FINISH]
        self.now.return_value = self.start + 14399
        self.crew.run()
        self.assertEqual(self.action.call_count, 2)

    def test_missed_night_and_consent(self):
        self.night_clock()
        self.config["agent"]["mode"] = "ask"
        self.crew.submit("почини звук", night=True)
        self.now.return_value = self.start + 14400
        self.crew.run()
        self.ask.assert_not_called()
        self.now.return_value = self.start + 86400
        self.ask.side_effect = [FIX, FINISH]
        self.crew.run()
        self.action.assert_not_called()
        self.assertIn("tropo yes", self.post.status())
        self.notify.assert_not_called()
        self.now.return_value += 14400
        self.crew.run()
        self.assertIn("За ночь: сделано 0, ждут тебя 1", self.notify.call_args.args)

    def night_meter(self, replies):
        from tropo import pantry
        answers = iter(replies)

        def reply(*args, **kwargs):
            pantry.before_request.get()()
            pantry.after_response.get()({}, {"usage": {"total_tokens": 5}})
            return next(answers)

        self.ask.side_effect = reply

    def test_night_timer(self):
        """Таймер работает, только пока есть чего ждать: просьба ночи или утренней сводки."""
        self.night_clock()
        self.crew.submit("почини звук", night=True)
        self.timer.assert_called_once_with("start")
        self.crew.run(night_only=True)
        self.now.return_value = self.start
        self.ask.side_effect = [FIX, FINISH]
        self.crew.run(night_only=True)
        self.timer.assert_called_once_with("start")
        self.now.return_value += 14400
        self.crew.run(night_only=True)
        self.timer.assert_called_with("stop")

    def test_night_ends_between_requests(self):
        """Окно кончилось посреди дела: новый запрос не начинаем, шаг и просьба целы."""
        self.night_clock()
        self.night_meter([FIX, FINISH])
        self.crew.submit("почини звук", night=True)
        self.now.return_value = self.start + 14399
        reply = self.ask.side_effect

        def late(*args, **kwargs):
            answer = reply(*args, **kwargs)
            self.now.return_value = self.start + 14400
            return answer

        self.ask.side_effect = late
        self.crew.run(night_only=True)
        self.assertEqual(self.post.budget(1)["used"], 5)
        self.assertFalse(self.post.budget(1)["paused"])
        self.assertEqual(self.crew.recent()[0]["state"], "ждёт ночи")
        self.crew.run(night_only=True)
        self.assertIn("отложено 1", self.notify.call_args.args[-1])
        self.now.return_value = self.start + 86400
        self.ask.side_effect = [FINISH]
        self.crew.run(night_only=True)
        self.assertEqual(self.action.call_count, 1)

    def test_night_total(self):
        self.night_clock()
        self.config["agent"]["night_tokens"] = 15
        self.night_meter([FIX, FINISH, step("failed_units"), FINISH, FIX, FINISH])
        for _ in range(3):
            self.crew.submit("почини звук", night=True)
        self.now.return_value = self.start
        self.crew.run()
        self.crew.run()
        self.assertEqual([self.post.budget(n)["used"] for n in (1, 2, 3)], [10, 5, 0])
        self.assertFalse(self.post.budget(2)["paused"])
        self.assertIn("ждёт ночи", self.post.status())
        self.now.return_value += 86400
        self.crew.run()
        self.assertEqual([self.post.budget(n)["used"] for n in (1, 2, 3)], [10, 10, 10])

    def test_night_personal_limit(self):
        self.night_clock()
        self.config["agent"]["crew_tokens"] = 5
        self.night_meter([step("failed_units"), FINISH])
        self.crew.submit("почини звук", night=True)
        self.crew.submit("почини сеть", night=True)
        self.now.return_value = self.start
        self.crew.run()
        self.assertTrue(self.post.budget(1)["paused"])
        self.assertEqual(self.post.budget(2)["used"], 5)
        self.notify.assert_not_called()

    def test_night_dst(self):
        import os
        import time
        from datetime import datetime
        self.addCleanup(time.tzset)
        self.enterContext(patch.dict(os.environ, TZ="Europe/Sofia"))
        time.tzset()
        self.night_clock("03:30")
        for month, day, hour in [(3, 29, 4), (10, 25, 3)]:
            start = datetime(2026, month, day, hour, 0 if month == 3 else 30, fold=0).timestamp()
            self.now.return_value = start - 60
            self.crew.submit("почини звук", night=True)
            self.crew.run()
            self.ask.side_effect = [FIX, FINISH]
            self.now.return_value = start
            self.crew.run()
            self.now.return_value += 3600
            self.crew.run()
            self.assertEqual(self.action.call_count, 1)
            self.action.reset_mock()

    def test_night_settings(self):
        from tropo import base, cli
        with patch.object(base, "ETC", self.state), patch.object(cli, "root"):
            conf = base.load_config()["agent"]
            self.assertEqual((conf["night_time"], conf["night_tokens"]), ("04:00", 300000))
            path = self.state / "agent.toml"
            path.write_text('[agent]\nmode = "ask"\nnight_tokens = 20\n')
            self.assertEqual(cli.main(["night-time", "--lines", "23:45"]), 0)
            self.assertEqual(cli.main(["night-time", "--lines", "24:00"]), 1)
            conf = base.load_config()["agent"]
            self.assertEqual((conf["mode"], conf["night_time"], conf["night_tokens"]), ("ask", "23:45", 20))
            path.write_text('[agent]\nnight_tokens = 0\n')
            with self.assertRaises(base.TropoError):
                base.load_config()

    def test_night_separate_from_immediate(self):
        self.night_clock("23:30")
        self.crew.submit("почини звук", night=True)
        self.crew.submit("почини сеть")
        self.ask.side_effect = [FIX, FINISH, FIX, FINISH]
        self.crew.run()
        self.assertEqual(self.action.call_count, 1)
        self.assertTrue((self.state / "post/night-pending").exists())
        self.now.return_value = self.start + 7200
        self.crew.submit("почини звук", night=True)
        self.crew.run(night_only=True)
        self.assertEqual(self.action.call_count, 2)
        self.assertEqual(self.crew.recent(3)[0]["state"], "ждёт ночи")

    def test_night_switch(self):
        from tropo import base, cli
        self.night_clock()
        with patch.object(base, "ETC", self.state), patch.object(cli, "root"), \
                patch.object(self.crew, "load_config", base.load_config):
            self.crew.submit("почини звук", night=True)
            self.assertEqual(cli.main(["crew", "--night", "off", "--lines"]), 0)
            self.now.return_value = self.start
            self.crew.run()
            self.ask.assert_not_called()
            self.assertIn("ночная очередь выключена", self.post.status())
            self.assertIn("ночная очередь выключена", self.crew.mine()[0]["state"])
            self.assertEqual(cli.main(["crew", "--night", "on"]), 0)
            self.assertNotIn("выключена", self.crew.mine()[0]["state"])
            self.ask.side_effect = [FIX, FINISH]
            self.crew.run()
            self.assertEqual(len(self.crew.recent()), 1)
            self.assertEqual(self.crew.recent()[0]["state"], "ждёт тебя")

    def test_night_stop_between_steps(self):
        self.night_clock()
        self.crew.submit("почини звук", night=True)
        self.crew.submit("почини сеть", night=True)
        self.now.return_value = self.start

        def disable(args):
            self.config["agent"]["night_enabled"] = False
            return self.action.return_value

        self.action.side_effect = disable
        self.ask.side_effect = [FIX, step("restart_unit", unit="other.service"), FINISH, FIX, FINISH]
        self.crew.run()
        self.action.assert_called_once()
        self.assertEqual(self.ask.call_count, 1)
        self.assertFalse(self.post.budget(1)["paused"])
        self.assertIn("ночная очередь выключена", self.crew.recent(1)[0]["state"])
        self.action.side_effect = None
        self.config["agent"]["night_enabled"] = True
        self.crew.run()
        self.assertEqual(self.action.call_count, 3)

    def test_night_irreversible(self):
        from tropo import actions, known
        self.night_clock()
        self.crew.submit("мало места", night=True)
        self.crew.submit("мало места", night=True)
        self.now.return_value = self.start
        self.scan.side_effect = [[known.Problem("мало места", "место", (("clean_package_cache", {}),))], []]
        self.ask.side_effect = [step("clean_package_cache"), FINISH]
        with patch.dict(actions.ALL, {"clean_package_cache": replace(actions.ALL["clean_package_cache"], run=self.action)}):
            self.crew.run()
        self.action.assert_not_called()
        self.assertEqual([row["state"] for row in self.crew.recent()], ["ждёт тебя"] * 2)
        self.assertEqual(self.post.status().count("tropo yes"), 2)

    def test_night_no_return_point(self):
        from tropo import engine
        self.night_clock()
        self.crew.submit("почини звук", night=True)
        self.now.return_value = self.start
        self.ask.side_effect = [FIX, FINISH]
        engine.snap.ready.return_value = False
        self.crew.run()
        self.action.assert_not_called()
        self.assertIn("tropo yes", self.post.status())

    def test_night_snapshot_failed(self):
        from tropo import engine, known
        from tropo.base import TropoError
        self.night_clock()
        self.crew.submit("почини звук", night=True)
        self.crew.submit("почини звук", night=True)
        self.now.return_value = self.start
        self.scan.side_effect = [[known.Problem("звук", "звук", (("restart_unit", {"unit": "audio.service"}),))], []]
        self.ask.side_effect = [FIX, FINISH]
        engine.snap.pre = Mock(side_effect=TropoError("снимок не создан"))
        self.crew.run()
        self.action.assert_not_called()
        self.assertEqual(self.post.status().count("tropo yes"), 2)
