"""Модель отвечает по сценарию. Движения мыши записываем, запреты проверяет hands."""
import json
import unittest
from unittest.mock import Mock, patch

from measure_work import BEFORE, items, measure, windows, work

from tropo import hands


def call(name, /, **args):
    return {"type": "function", "function": {"name": name, "arguments": json.dumps(args)}}


class Screen(work.Room):
    def __init__(self, rows):
        self.name, self.program, self.hands = "Проба", "kcalc", hands
        self.desk = Mock()
        self.desk.mouse.click.side_effect = hands.permit
        self.desk.mouse.write.side_effect = hands.permit
        self.look = Mock(return_value=rows)
        self.picture = Mock(return_value=b"image")
        self.read = Mock(return_value=[])
        self.key = Mock()
        self.requests = []

    def play(self, *steps):
        replies = iter([*steps, call("human")])

        def ask(messages, **options):
            self.requests.append(messages)
            step = next(replies)
            calls = step if isinstance(step, list) else [step]
            return {"tool_calls": [dict(c, id=str(i)) for i, c in enumerate(calls)]}

        with patch.object(work.time, "sleep"):
            return work._work(self, "Проверь", ask)


class WorkTest(unittest.TestCase):
    def setUp(self):
        self.rows = items("list item", [f"Строка {i}" for i in range(1, 301)])

    def test_hidden(self):
        screen = Screen(self.rows)
        screen.play(call("click", number=61), call("write", number=61, text="а"),
                    [call("more"), call("click", number=61)], call("click", number=1))
        screen.desk.mouse.click.assert_not_called()
        screen.desk.mouse.write.assert_not_called()
        first = screen.requests[0][-1]["content"]
        self.assertIn("Скрыто ещё 240", first)
        self.assertNotIn("Строка 61", first)
        self.assertIn("61. «Строка 61»", screen.requests[3][-1]["content"])

    def test_last_page(self):
        screen = Screen(self.rows)
        screen.play(*[call("more")] * 4, call("click", number=300))
        last = screen.requests[4][-1]["content"]
        self.assertIn("300. «Строка 300»", last)
        self.assertNotIn("Скрыто ещё", last)
        screen.desk.mouse.click.assert_called_once_with(screen.spot(self.rows[-1]), [])

    def test_hidden_focus_and_point(self):
        self.rows[65]["focus"] = True
        screen = Screen(self.rows)
        screen.play(call("picture"), call("click_at", x=15, y=65, what="Строка"),
                    call("key", name="enter"))
        screen.key.assert_not_called()
        screen.desk.mouse.click.assert_not_called()

    def test_gaps_and_reordering(self):
        rows = items("label", ["Итог"]) + items("list item", ["", "Два", "Три"])
        screen = Screen(rows)
        screen.look.side_effect = [rows, rows[::-1], rows[::-1], rows[::-1], rows[::-1]]
        screen.play(call("click", number=2), call("click", number=3))
        self.assertIn("list item 4. «Три» | 3. «Два»", screen.requests[1][-1]["content"][0]["text"])
        screen.desk.mouse.click.assert_called_once_with(screen.spot(rows[2]), [])

    def test_replacement_does_not_inherit_number(self):
        rows = items("button", ["А", "Б", "В"])
        changed = items("button", ["Г", "Б", "В"])
        screen = Screen(rows)
        screen.look.side_effect = [rows, changed, changed, changed]
        screen.play(call("click", number=1), call("click", number=1))
        self.assertIn("4. «Г»", screen.requests[1][-1]["content"])
        screen.desk.mouse.click.assert_not_called()

    def test_missing_twin(self):
        rows = items("button", ["Да", "Да", "Нет"])
        screen = Screen(rows)
        screen.look.side_effect = [rows, rows[1:], rows[1:]]
        screen.play(call("click", number=1))
        screen.desk.mouse.click.assert_not_called()

    def test_history_and_done(self):
        rows = items("button", ["Считать"])
        changed = items("label", ["Итого 42"])
        screen = Screen(rows)
        screen.look.side_effect = [rows, rows, changed]
        screen.picture.side_effect = [b"old", b"new"]
        result = screen.play(call("click", number=1), call("done", answer="42", seen="Итого 42"))
        self.assertTrue(result.ok)
        first, last = screen.requests
        self.assertEqual(first[:-1], last[:1])
        self.assertNotIn("Считать", str(last))
        self.assertNotIn("b2xk", str(last))
        self.assertEqual([m["role"] for m in last[1:]], ["assistant", "tool", "user"])
        self.assertIn("bmV3", str(last))

    def test_bans_after_more(self):
        for label in ("Оплатить", "Отправить", "Удалить", "Войти", "Пароль"):
            with self.subTest(label=label):
                self.rows[60]["name"] = label
                with self.assertRaises(hands.Stop):
                    Screen(self.rows).play(call("more"), call("click", number=61))
        self.rows[60]["name"] = "Сохранить"
        screen = Screen(self.rows)
        screen.play(call("more"), call("click", number=61))
        screen.desk.mouse.click.assert_not_called()

    def test_password_outside_page(self):
        self.rows[-1]["role"] = "password text"
        with self.assertRaises(hands.Stop):
            Screen(self.rows).play(call("click", number=1))

    def test_char_budget_and_states(self):
        for row in self.rows:
            row["text"] = "я" * 300
        self.rows[0].update(on=True, can=False, text="sk-abcdefghijklmn")
        screen = Screen(self.rows)
        screen.play(call("more"))
        first, second = [m[-1]["content"] for m in screen.requests]
        self.assertIn("[скрыто] включено недоступно", first)
        self.assertNotIn("abcdefghijklmn", first)
        count = first.count("«Строка ")
        self.assertLess(count, work.PAGE)
        self.assertIn(f"Скрыто ещё {300 - count}", first)
        self.assertIn(f"{count + 1}. «Строка {count + 1}»", second)

    def test_write_only_after_more(self):
        self.rows[60]["role"] = "entry"
        screen = Screen(self.rows)
        write = call("write", number=61, text="Пример")
        screen.play(write, call("more"), write)
        field = screen.spot(self.rows[60])
        screen.desk.mouse.write.assert_called_once_with(field, [field], "Пример")

    def test_more_resets_on_change(self):
        screen = Screen(self.rows)
        screen.look.side_effect = [self.rows, self.rows[::-1], self.rows[::-1]]
        screen.play(call("more"), call("click", number=61))
        self.assertIn("300. «Строка 300»", screen.requests[1][-1]["content"])
        screen.desk.mouse.click.assert_not_called()

    def test_old_result_is_not_proof(self):
        rows = items("button", ["Считать"]) + items("label", ["Итого 42"])
        screen = Screen(rows)
        result = screen.play(call("click", number=1), call("done", answer="42", seen="Итого 42"))
        self.assertFalse(result.ok)
        screen.read.assert_called_once()

    def test_sizes(self):
        for (name, rows), before in zip(windows(), BEFORE, strict=True):
            with self.subTest(name=name):
                self.assertLessEqual(measure(name, rows), before)

    def test_enter_in_document(self):
        rows = items('document text', ['Заметка'])
        rows[0]['focus'] = True
        screen = Screen(rows)
        screen.play(call('key', name='enter'))
        screen.key.assert_called_once_with('enter')

    def test_list_item_with_text(self):
        rows = items('list item', [''])
        rows[0]['text'] = 'Апрель'
        screen = Screen(rows)
        screen.play(call('click', number=1))
        self.assertIn('Апрель', str(screen.requests[0][-1]))
        screen.desk.mouse.click.assert_called_once()
        self.assertEqual(screen.desk.mouse.click.call_args.args[0].name, 'Апрель')
        rows[0]['text'] = 'Удалить'
        with self.assertRaises(hands.Stop):
            Screen(rows).play(call('click', number=1))

    def test_changed_text_is_another_item(self):
        rows = items('list item', ['Файл'])
        rows[0]['text'] = 'Апрель'
        changed = [dict(rows[0], text='Май')]
        screen = Screen(rows)
        screen.look.side_effect = [rows, changed, changed]
        screen.play(call('click', number=1))
        screen.desk.mouse.click.assert_not_called()

    def test_more_with_focus_change(self):
        changed = [dict(row, focus=i == 1) for i, row in enumerate(self.rows)]
        screen = Screen(self.rows)
        screen.look.side_effect = [self.rows, changed, changed, changed]
        screen.play(call('more'), call('click', number=61))
        screen.desk.mouse.click.assert_called_once_with(screen.spot(changed[60]), [])

    def test_long_list_last_button(self):
        rows = items('list item', [str(i) for i in range(550)]) + items('button', ['Готово'])
        screen = Screen(rows)
        screen.play(*[call('more')] * 9, call('click', number=551))
        screen.desk.mouse.click.assert_called_once_with(screen.spot(rows[-1]), [])

    def test_moved_button_keeps_number(self):
        rows = items('button', ['А', 'Б', 'В'])
        changed = items('button', ['В', 'А', 'Б'])
        screen = Screen(rows)
        screen.look.side_effect = [rows, changed, changed, changed]
        screen.play(call('picture'), call('click', number=1))
        screen.desk.mouse.click.assert_called_once_with(screen.spot(changed[1]), [])

    def test_enter_on_save(self):
        rows = items('button', ['Сохранить'])
        rows[0]['focus'] = True
        screen = Screen(rows)
        screen.play(call('key', name='enter'))
        screen.key.assert_not_called()
