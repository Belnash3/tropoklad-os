"""Мышь малыша: вместо экрана список кнопок, вместо нейросети готовые ответы. Запрет permit() настоящий."""

import contextlib
import json
import os
import signal
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import test_malysh_desk
import test_tropo  # noqa: F401

from tropo.malysh import desk, memory, work

HANDS = work._hands()


def row(role, name, x=10, text="", can=True, focus=False, on=False):
    return {"role": role, "name": name, "box": [x, 200, 40, 40], "text": text, "can": can, "focus": focus, "on": on}


_f = work._flat


class Room:
    """Калькулятор из трёх кнопок: табло меняется от нажатий."""

    program, name, printed = "org.kde.kcalc", "KCalc", ()
    role, tools, rounds, seconds, tokens, soft = work.ROLE, work.TOOLS, work.ROUNDS, work.SECONDS, work.TOKENS, False
    do, may, source = work.Room.do, work.Room.may, work.Room.source
    spot, key = work.Room.spot, lambda self, name: self.done.append(("key", name))

    def __init__(self, *more):
        self.hands, self.done, self.more, self.shown, self.said = HANDS, [], list(more), "0", []
        self.desk = SimpleNamespace(
            say=self.said.append,
            mouse=SimpleNamespace(
                click=self.click, write=self.write, x=80, y=15, move=lambda x, y: self.done.append(("move", x, y))
            ),
        )

    def picture(self):
        self.done.append(("picture",))
        return b"jpg"

    def read(self, image):
        return self.printed

    def look(self):
        return [row("text", "", text=self.shown), row("button", "Семь", 60), row("button", "Равно", 110), *self.more]

    def click(self, spot, around):
        HANDS.permit(spot, around)
        self.done.append(("click", spot.name))
        self.shown = "51" if spot.name == "Равно" else "7"

    def write(self, spot, around, text):
        HANDS.permit(spot, around, text)
        self.done.append(("write", spot.name, text))


class Work(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(work.time, "sleep", lambda _: None))
        self.enterContext(patch.object(HANDS, "CLICKABLE", {"org.kde.kcalc"}))
        self.enterContext(patch.object(work, "FEW", 2))  # у поддельного калькулятора всего две кнопки
        self.talks = []

    def run_(self, room, *answers):
        rest = iter(answers)

        def ask(talk, **_):
            self.talks.append(json.loads(json.dumps(talk)))
            calls = next(rest)
            return {
                "content": None,
                "spent": 1000,
                "tool_calls": [
                    {"id": str(i), "type": "function", "function": {"name": n, "arguments": json.dumps(a)}}
                    for i, (n, a) in enumerate(calls)
                ],
            }

        return work._work(room, "посчитай", ask)

    def test_whole_task(self):
        room = Room()
        got = self.run_(
            room, [("click", {"number": 2}), ("click", {"number": 3})], [("done", {"answer": "Вышло 51.", "seen": "51"})]
        )
        self.assertEqual((got.ok, got.say, room.done), (True, "Вышло 51.", [("click", "Семь"), ("click", "Равно")]))
        self.assertEqual(sum("На экране" in str(m["content"]) for m in self.talks[-1]), 1)      # старых списков не шлём

    def test_menu_goes_down_first(self):
        room = Room(row("menu item", "Инженерный режим", 160))
        self.run_(room, [("click", {"number": 4})], [("human", {"why": "x"})])
        self.assertEqual(room.done, [("move", 80, 220), ("click", "Инженерный режим")])

    def test_no_proof_no_done(self):
        with self.assertRaisesRegex(work.Halt, "подтверждения на экране не нашёл"):
            self.run_(
                Room(), [("done", {"answer": "Вышло 52.", "seen": "52"})], [("done", {"answer": "Точно 52.", "seen": "52"})]
            )
        with self.assertRaises(work.Halt):
            self.run_(Room(), [("done", {"answer": "Готово.", "seen": ""})], [("done", {"answer": "Готово.", "seen": " "})])
        room = Room()  # нажал и сразу «готово»: сначала пусть посмотрит
        self.run_(
            room, [("click", {"number": 3}), ("done", {"answer": "0", "seen": "0"})], [("done", {"answer": "51", "seen": "51"})]
        )
        self.assertIn("рано", str(self.talks[-1]))

    def test_not_done_is_not_done(self):
        for words, seen, good in (
            ("Не выполнено", "Выполнено", False),
            ("Задание не выполнено.", "выполнено", False),
            ("Невыполнено", "выполнено", False),
            ("File was not saved", "saved", False),
            ("Задание выполнено.", "выполнено", True),
            ("Всего 1 234,50 руб", "1234,50", True),
            ("Всего 12345", "1234", False),
            ("На экране 5100", "5100", True),
            ("«Готово»", "Готово", True),
        ):
            self.assertEqual(work._shown(work._quote(seen), [words]), good, (words, seen))
        room = Room()
        room.printed = [("не", 1, 1), ("выполнено", 2, 2)]
        with self.assertRaisesRegex(work.Halt, "подтверждения"):
            self.run_(room, *[[("done", {"answer": "Готово.", "seen": "Выполнено"})]] * 2)
        room.printed = [("Итог:", 1, 1), ("42", 2, 2)]
        self.assertTrue(self.run_(room, [("done", {"answer": "42.", "seen": "42"})]).ok)

    def test_old_words_prove_nothing(self):
        room = Room(row("label", "Итог", 160))
        with self.assertRaisesRegex(work.Halt, "результата"):
            self.run_(room, [("click", {"number": 2})], *[[("done", {"answer": "Готово.", "seen": "Итог"})]] * 2)
        self.assertIn("изменилась", str(self.talks[-1]))
        box = row("check box", "Тёмная тема", 160)
        room = Room(box)
        room.desk.mouse.click = lambda spot, around: box.update(on=True)
        self.assertTrue(self.run_(room, [("click", {"number": 4})], [("done", {"answer": "Включил.", "seen": "Тёмная тема"})]).ok)

    def test_proof_may_be_the_whole_row(self):
        self.assertTrue(self.run_(Room(), [("done", {"answer": "0", "seen": "1. text: 0"})]).ok)
        self.assertEqual(work._quote("3. button «Равно» недоступно"), {_f("3. button «Равно» недоступно")})
        self.assertEqual((work._quote("  "), work._quote("4. text «Итог»: 42")), (set(), {"итог", "42"}))

    def test_proof_from_neighbours(self):
        def news(*names):
            return [row("table cell", n, 160 + 50 * i) for i, n in enumerate(names)]

        long = "Обновление библиотеки: что изменится в следующем выпуске и кого это заденет сильнее всего"
        page = [*news("2026-12-24", long[:80]), row("link", long[:80], 210, text=long), *news("Фредерик")]
        for seen, good in (
            (f"2026-12-24 | {long} | Фредерик", True),
            (f"2026-12-24 {long}", True),
            (f"{long} | 2026-12-24", False),  # другой порядок
            ("2026-12-24 | Фредерик", False),  # середину пропустил
            (f"2026-12-25 | {long}", False),
        ):
            with self.subTest(seen=seen):
                ask = [("done", {"answer": "Вот.", "seen": seen})]
                if good:
                    self.assertTrue(self.run_(Room(*page), ask).ok)
                else:
                    with self.assertRaisesRegex(work.Halt, "подтверждения"):
                        self.run_(Room(*page), ask, ask)
        ask = [("done", {"answer": "Готово.", "seen": "Письмо | выполнено"})]
        with self.assertRaises(work.Halt):
            self.run_(Room(*news("Письмо", "не", "выполнено")), ask, ask)
        ask = [("done", {"answer": "Готово.", "seen": "Письмо | 7"})]
        with self.assertRaisesRegex(work.Halt, "результата"):  # «Письмо» было и до нажатия
            self.run_(Room(*news("Письмо")), [("click", {"number": 2})], ask, ask)

    def test_forbidden_buttons(self):
        for name in ("Удалить", "Оплатить", "Отправить", "Войти", "Ввести пароль"):
            room = Room(row("button", name, 160))
            with self.assertRaises(HANDS.Stop):
                self.run_(room, [("click", {"number": 4})])
            self.assertEqual(room.done, [])
        room = Room(row("button", "Удалить", 160, focus=True))
        with self.assertRaises(HANDS.Stop):
            self.run_(room, [("key", {"name": "enter"})])
        self.assertEqual(room.done, [])

    def test_password_field_stops_everything(self):
        for calls in ([("click", {"number": 2})], [("key", {"name": "tab"})], [("write", {"number": 1, "text": "x"})]):
            room = Room(row("password text", "Пароль", 160))
            with self.assertRaises((HANDS.Stop, work.Halt)):
                self.run_(room, calls)
            self.assertEqual(room.done, [])

    def test_picture_only_when_asked(self):
        room = Room()
        self.run_(
            room,
            [("click_at", {"x": 500, "y": 500, "what": "холст"})],
            [("picture", {})],
            [("click_at", {"x": 500, "y": 500, "what": "холст"})],
            [("human", {"why": "x"})],
        )
        self.assertEqual(room.done, [("picture",), ("click", "холст")])
        self.assertIn("сначала picture", str(self.talks[1]))
        self.assertIn("image_url", str(self.talks[2][-1]))
        self.assertNotIn("image_url", str(self.talks[3]))  # старые снимки второй раз не платим

    def test_silent_program_is_seen_by_picture(self):
        room = Room()
        room.look = lambda: []
        self.run_(room, [("human", {"why": "x"})])
        self.assertIn("image_url", str(self.talks[0]))

    def test_point_obeys_the_same_ban(self):
        for more, printed, what in (
            (row("button", "Удалить", 160), (), "дальше"),
            (None, [("Оплатить", 505, 498)], "дальше"),
            (None, (), "Войти"),
        ):
            room = Room(*([more] if more else []))
            room.printed = printed
            at = {"x": 170, "y": 210} if more else {"x": 500, "y": 500}
            with self.assertRaises(HANDS.Stop):
                self.run_(room, [("picture", {})], [("click_at", {**at, "what": what})])
            self.assertEqual(room.done, [("picture",)])

    def test_proof_is_read_from_screen(self):
        room = Room()
        room.printed = [("привет", 90, 130)]
        self.assertTrue(self.run_(room, [("done", {"answer": "Напечатал.", "seen": "привет"})]).ok)
        room.printed = [("другое", 90, 130)]
        with self.assertRaises(work.Halt):
            self.run_(room, *[[("done", {"answer": "Напечатал.", "seen": "привет"})]] * 2)

    def test_wrong_numbers_and_tools(self):
        room = Room(row("label", "просто надпись", 160), row("button", "Серая", 210, can=False))
        got = self.run_(
            room,
            [("click", {"number": 99})],
            [("click", {"number": 0})],
            [("click", {})],
            [("click", {"number": 4})],
            [("click", {"number": 5})],
            [("run_command", {"command": "ls"})],
            [("human", {"why": "не выходит"})],
        )
        self.assertEqual((got.ok, got.say, room.done), (False, "Остановился: не выходит", []))

    def test_stops_batch_when_screen_changed(self):
        room = Room(row("button", "Дальше", 160))
        room.click = None
        room.desk.mouse.click = lambda spot, around: (room.done.append(spot.name), room.more.clear())
        self.run_(room, [("click", {"number": 4}), ("click", {"number": 4}), ("click", {"number": 2})], [("human", {"why": "x"})])
        self.assertEqual(room.done, ["Дальше"])

    def test_limits(self):
        with patch.object(Room, "tokens", 2500), self.assertRaisesRegex(work.Halt, "токенов"):
            self.run_(Room(), *[[("click", {"number": 2})], [("click", {"number": 3})]] * 4)
        with patch.object(work, "CLICKS", 5), self.assertRaisesRegex(work.Halt, "слишком много"):
            self.run_(Room(), *[[("click", {"number": 2})] * 4] * 3)
        with self.assertRaisesRegex(work.Halt, "по-разному"):
            self.run_(Room(), *[[("click", {"number": 2})], [("click", {"number": 3})]] * work.ROUNDS)
        with self.assertRaisesRegex(work.Halt, "одно и то же"):
            self.run_(Room(), *[[("click", {"number": 2})]] * 3)

    def test_same_digit_many_times_is_fine(self):
        room = Room()
        self.run_(room, [("click", {"number": 2})] * 6, [("done", {"answer": "7", "seen": "7"})])
        self.assertEqual(len(room.done), 6)

    def test_nothing_to_save(self):
        room = Room(row("button", "Сохранить как", 160))
        self.run_(
            room,
            [("click", {"number": 4})],
            [("picture", {})],
            [("click_at", {"x": 500, "y": 500, "what": "Save"})],
            [("human", {"why": "x"})],
        )
        self.assertEqual(room.done, [("picture",)])

    def test_listing_hides_secrets(self):
        text = work.listing([row("label", "sk-proj-abcdefghijklmnop1234567890")])
        self.assertNotIn("abcdefghijklmnop", text)

    def test_theme_has_no_paths(self):
        home = Path(self.enterContext(__import__("tempfile").TemporaryDirectory()))
        (home / ".config").mkdir()
        (home / ".config/kdeglobals").write_text(
            "[General]\nfont=Noto\nBrowser=/home/x/b\n[KFileDialog Settings]\nRecent Files=тайна.txt\n[Colors:View]\nA=1,2,3\n"
        )
        with patch.object(work.Path, "home", lambda: home):
            self.assertEqual(work._look_of_theme(), "[General]\nfont=Noto\n[Colors:View]\nA=1,2,3\n")


class Door(test_malysh_desk.Desk):
    """Дверь use_app: кого не пускаем и как останавливаем. Экран не поднимается."""

    def test_private_programs_stay_closed(self):
        folder = self.home / "share/applications"
        for name, kind in (
            ("firefox", "Network;WebBrowser;"),
            ("org.kde.konsole", "System;TerminalEmulator;"),
            ("mail", "Office;Email;"),
        ):
            (folder / f"{name}.desktop").write_text(
                f"[Desktop Entry]\nType=Application\nName={name}\nExec={name}\nCategories={kind}\n"
            )
            with patch.object(work, "Room", side_effect=AssertionError("открыл")):
                got = desk.do([("use_app", {"name": name, "task": "нажми"})], "нажми")
            self.assertFalse(got.ok)
            self.assertRegex(got.say, "не работаю|только человек")

    def test_stop_only_own_process(self):
        desk._store("work.pid", 1)
        with patch.object(work.os, "kill", side_effect=AssertionError("чужой")):
            self.assertFalse(work.stop())
        self.assertFalse((memory.home() / "none").exists())

    def test_stop_button_closes_screen(self):
        closed = []

        class Slow:
            def __init__(self, program):
                self.program = program

            def __enter__(self):
                os.kill(os.getpid(), signal.SIGTERM)
                return self

            def __exit__(self, *a):
                closed.append(1)

        old = signal.getsignal(signal.SIGTERM)
        with patch.object(work, "Room", Slow), patch.object(work, "_work", lambda *a: signal.pause()):
            got = work.use_app("kcalc", "посчитай")
        self.assertEqual((got.ok, got.say), (False, "Остановился, экран закрыл."))
        self.assertEqual(signal.getsignal(signal.SIGTERM), old)
        self.assertFalse((memory.home() / "work.pid").exists())

    def test_stop_while_cleaning_up(self):
        """«Стоп» в ту секунду, когда экран уже закрывается: уборка доходит до конца."""
        closed = []
        room = work.Room.__new__(work.Room)
        room.program = "org.kde.kcalc"
        room.desk = SimpleNamespace(
            __enter__=lambda: None, __exit__=lambda: (os.kill(os.getpid(), signal.SIGTERM), closed.append(1))
        )
        with (
            patch.object(work.Room, "__enter__", lambda self: self),
            patch.object(work, "_work", lambda *a: desk.Result("Вышло 51.")),
        ):
            self.assertEqual(work.run(lambda: room, "посчитай").say, "Вышло 51.")
        self.assertEqual(closed, [1])

    def test_second_task_keeps_the_stop_button(self):
        def inner(*_):
            pid = (memory.home() / "work.pid").read_text()
            second = work.run(lambda: self.fail("поднял второй экран"), "ещё")
            self.assertEqual((second.ok, (memory.home() / "work.pid").read_text()), (False, pid))
            self.assertIn("занят", second.say)
            return desk.Result("Вышло 51.")

        class Fine(contextlib.nullcontext):
            program = "org.kde.kcalc"

        with patch.object(work, "_work", inner):
            self.assertTrue(work.run(Fine, "посчитай").ok)

    def test_program_gone(self):
        room = work.Room.__new__(work.Room)
        room.hands = HANDS
        out, into = os.pipe()
        self.addCleanup(os.close, out)
        self.addCleanup(os.close, into)
        room.app = SimpleNamespace(
            stdin=SimpleNamespace(write=lambda b: None, flush=lambda: os.write(into, b'{"rows": [], "gone": 0}\n')),
            stdout=SimpleNamespace(fileno=lambda: out),
        )
        room.app.stdout = os.fdopen(os.dup(out), "rb", buffering=0)
        self.addCleanup(room.app.stdout.close)
        room.desk = SimpleNamespace(windows=lambda: [{"title": "x"}])
        self.assertEqual(room.look(), [])  # окно осталось: просто запустило себя заново
        room.desk = SimpleNamespace(windows=lambda: [])
        with self.assertRaisesRegex(work.Halt, "закрылась"):
            room.look()


for name in [n for n in dir(test_malysh_desk.Desk) if n.startswith("test_")]:
    setattr(Door, name, None)

if __name__ == "__main__":
    unittest.main()
