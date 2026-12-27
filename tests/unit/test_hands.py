"""Руки не нажимают там, где должен решать человек, и не выходят за свой экран."""
import socket
import struct
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parents[2] / "src"))


def setUpModule():
    """Папки для тестов готовит test_tropo, поэтому код загружаем после него."""
    global hands, Done
    from tropo import hands
    from tropo.base import Done


def spot(name="Равно", role="push button", program="kcalc", box=(10, 10, 50, 30)):
    return hands.Spot(program, role, name, box)


class Permit(unittest.TestCase):
    def test_allowed(self):
        for name in ("Равно", "Семь", "Применить", "Горы", "Обои", "Внешний вид", "Закрыть"):
            with self.subTest(name):
                hands.permit(spot(name), [spot("Ноль")])
        hands.permit(spot("Поиск", "text"), [], "обои")

    def test_human_only(self):
        for name in ("Оплатить", "Купить сейчас", "Оформить заказ", "Перевести", "Pay now", "Buy", "Checkout", "Subscribe",
                     "Отправить", "Опубликовать", "Ответить", "Поделиться", "Send", "Post", "Reply", "Submit",
                     "Удалить", "Стереть всё", "Сбросить настройки", "Delete", "Erase disk", "Format", "Factory Reset",
                     "Войти", "Зарегистрироваться: регистрация", "Согласен, принять", "Разрешить",
                     "Sign in", "Log in", "I agree", "Allow",
                     "Показать пароль", "Скопировать ключ", "API key", "  ", ""):
            with self.subTest(name), self.assertRaises(hands.Stop):
                hands.permit(spot(name), [])

    def test_unknown_program(self):
        for program in ("firefox", "org.telegram.desktop", "konsole", "", "KCALC"):
            with self.subTest(program), self.assertRaises(hands.Stop):
                hands.permit(spot(program=program), [])

    def test_password_nearby(self):
        for other in (spot("", "password text"), spot("Пароль", "text"), spot("API key", "entry"), spot("Код из SMS", "text")):
            with self.subTest(other.name), self.assertRaises(hands.Stop):
                hands.permit(spot("Равно"), [spot("Ноль"), other])

    def test_outside(self):
        for box in ((0, 0, 0, 0), (-5, 10, 50, 30), (1000, 10, 50, 30), (10, 630, 50, 30)):
            with self.subTest(box), self.assertRaises(hands.Stop):
                hands.permit(spot(box=box), [])

    def test_text(self):
        for role, text in (("push button", "а"), ("text", "строка\n"), ("text", "\x1b[A"), ("text", "а" * 201)):
            with self.subTest(text), self.assertRaises(hands.Stop):
                hands.permit(spot("Поиск", role), [], text)


class Wire(unittest.TestCase):
    """Маленький сервер вместо KWin: запоминает, что до него дошло."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "wayland"
        self.server = socket.socket(socket.AF_UNIX)
        self.server.bind(str(self.path))
        self.server.listen()
        self.addCleanup(self.server.close)
        self.got, self.offer = [], "org_kde_kwin_fake_input"
        threading.Thread(target=self.serve, daemon=True).start()
        patch = mock.patch.object(hands.time, "sleep", lambda _: None)
        patch.start()
        self.addCleanup(patch.stop)

    def serve(self):
        wire, rest, registry = self.server.accept()[0], b"", 0
        while part := wire.recv(65536):
            rest += part
            while len(rest) >= 8 and len(rest) >= (size := struct.unpack_from("I", rest, 4)[0] >> 16):
                thing, word = struct.unpack_from("II", rest)
                data, rest = rest[8:size], rest[size:]
                if (thing, word & 0xffff) == (1, 1):
                    registry = struct.unpack("I", data)[0]
                    name = self.offer.encode() + b"\0"
                    body = struct.pack("II", 7, len(name)) + name + b"\0" * (-len(name) % 4) + struct.pack("I", 6)
                    wire.sendall(struct.pack("II", registry, (8 + len(body)) << 16) + body)
                elif (thing, word & 0xffff) == (1, 0):
                    wire.sendall(data + struct.pack("II", 12 << 16, 0))
                elif thing != registry:
                    self.got.append((word & 0xffff, data))

    def test_click(self):
        said = []
        mouse = hands.Mouse(self.path, lambda *a: said.append(a[0]))
        self.got.clear()
        mouse.click(spot(box=(100, 200, 50, 30)), [])
        self.assertEqual([x for x in self.got if x[0] == 2], [(2, struct.pack("II", 0x110, down)) for down in (1, 0)])
        self.assertEqual([x for x in self.got if x[0] == 9][-1][1], struct.pack("ii", 125 * 256, 215 * 256))
        self.assertEqual(said, ["Move", "Click"])

    def test_refused_click_reaches_nobody(self):
        mouse = hands.Mouse(self.path, lambda *_: None)
        self.got.clear()
        for act in (lambda: mouse.click(spot("Оплатить"), []), lambda: mouse.write(spot("Поиск", "text"), [], "а\n")):
            with self.assertRaises(hands.Stop):
                act()
        mouse._sync()
        self.assertEqual(self.got, [])

    def test_foreign_screen(self):
        self.offer = "wl_seat"
        with self.assertRaisesRegex(hands.TropoError, "не принимает мышь"):
            hands.Mouse(self.path, lambda *_: None)


class Find(unittest.TestCase):
    def test_shortcut(self):
        with tempfile.TemporaryDirectory() as folder:
            files = {"a": "Name=A\nName[ru]=Считалка\nExec=calc --new %U \"два слова\"\n"
                          "[Desktop Action x]\nExec=other\nTerminal=true",
                     "hidden": "Name=H\nExec=h\nNoDisplay=true", "console": "Name=C\nExec=c\nTerminal=true", "empty": "Name=E",
                     "broken": "Name=B\nExec=b \"незакрыто"}
            for name, text in files.items():
                (Path(folder) / f"{name}.desktop").write_text("[Desktop Entry]\n" + text)
            (Path(folder) / "b.desktop").write_text("[Desktop Entry]\nName=KCalc\nGenericName[ru]=Калькулятор\nExec=kcalc")
            with mock.patch.object(hands, "SHELF", Path(folder)), mock.patch.object(hands, "sh", lambda *_: Done(1, "")):
                self.assertEqual(hands.find("a"), ("Считалка", ["calc", "--new", "два слова"]))
                self.assertEqual(hands.find("b"), ("Калькулятор KCalc", ["kcalc"]))
                for name in ("hidden", "console", "empty", "broken", "no", "../a", "a b", ""):
                    with self.subTest(name), self.assertRaises(hands.Skip):
                        hands.find(name)
            listed = Done(0, f"/usr/bin/calc\n{folder}/hidden.desktop\n{folder}/a.desktop\n")
            with mock.patch.object(hands, "SHELF", Path(folder)), mock.patch.object(hands, "sh", lambda *_: listed):
                self.assertEqual(hands.find("calc-package")[0], "Считалка")


class TryOut(unittest.TestCase):
    """Проверка поставленной программы: что скажем человеку, когда окна нет."""

    def run_with(self, code, windows, clock=None):
        desk = mock.MagicMock()
        desk.__enter__.return_value = desk
        desk.__exit__.return_value = False
        desk.open.return_value.poll.return_value = code
        desk.windows.side_effect = windows
        with mock.patch.object(hands, "Desk", return_value=desk), mock.patch.object(hands.time, "sleep"), \
                mock.patch.object(hands, "find", return_value=("Считалка", ["calc"])), \
                mock.patch.object(hands, "sh", return_value=Done(1, "")), \
                mock.patch.object(hands.time, "monotonic", side_effect=clock or [0] * 99):
            try:
                return hands.try_out("calc"), desk
            finally:
                desk.mouse.click.assert_not_called()          # только смотрим
                desk.__exit__.assert_called_once()

    def test_verdicts(self):
        box = [{"box": [0, 0, 1024, 640]}]
        self.assertEqual(self.run_with(None, [[], box, box, box])[0], "Проверил: Считалка запускается")
        self.assertEqual(self.run_with(0, [[], box, box, box])[0], "Проверил: Считалка запускается")
        for code, windows, clock, words in ((1, [[]], None, "не запускается"), (None, [[], []], [0, 1, 99], "окно не появилось"),
                                            (None, [box, []], None, "сразу закрылось"),
                                            (None, [box, box, []], None, "и пропало")):
            with self.subTest(words), self.assertRaisesRegex(hands.TropoError, words):
                self.run_with(code, windows, clock)

    def test_first_start_download_is_not_interrupted(self):
        for program, command in (("steam", ["/usr/bin/steam-runtime"]), ("x", ["/usr/bin/lutris", "%U"])):
            with self.subTest(program), mock.patch.object(hands, "find", return_value=("Steam", command)), \
                    mock.patch.object(hands, "Desk", side_effect=AssertionError), \
                    self.assertRaisesRegex(hands.Skip, "качает своё"):
                hands.try_out(program)

    def test_already_open(self):
        with mock.patch.object(hands, "find", return_value=("Считалка", ["calc"])), \
                mock.patch.object(hands, "sh", return_value=Done(0, "123")), \
                mock.patch.object(hands, "Desk", side_effect=AssertionError), self.assertRaisesRegex(hands.Skip, "уже открыто"):
            hands.try_out("calc")


if __name__ == "__main__":
    unittest.main()
