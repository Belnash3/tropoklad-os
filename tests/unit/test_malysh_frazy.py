"""Первые сто фраз для правок, вторые сто только для итоговой проверки."""
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / 'src'))
from tropo.malysh import desk, talk  # noqa: E402

ROWS = json.loads((HERE / 'frazy.json').read_text(encoding='utf-8'))


def search(name):
    return [SimpleNamespace(package=name, rank=0)] if name in {'vlc', 'gimp'} else []


def measure(rows, alone=False, verbose=False):
    apps = {key: desk.App(key, name, name, {name})
            for name, ids in desk.KNOWN.items() for key in ids}
    for key in ('firefox', 'discord'):
        apps[key].names.add(key)
    right = harmful = 0
    with (patch.object(desk, 'apps', return_value=apps),
          patch.object(desk, 'sh', return_value=(0, 'firefox.desktop')),
          patch.object(desk, '_tropo', return_value=(None, SimpleNamespace(search=search)))):
        for row in rows:
            calls = desk.quick(row['text'], alone=alone)
            expected = row['expected']
            want = [] if expected == 'none' else [(expected, row.get('args', {}))]
            if expected == 'vopros' and len(calls) == 1 and calls[0][0] == 'vopros':
                reply = desk.do(calls, row['text'])
                right += '?' in reply.say and not reply.ask and not reply.ok
            elif calls == want:
                right += 1
            else:
                # Без ключа на «открой глаза» честно отвечаем, что такой программы нет: вреда от этого никакого.
                harmful += any(name != 'vopros' and not (name == 'open_app' and not desk.find_app(args['name']))
                               for name, args in calls)
                if verbose:
                    print(row['text'], calls, 'ожидалось', want)
    return right, harmful


class Frazy(unittest.TestCase):
    def test_set(self):
        self.assertEqual(len(ROWS), 200)
        self.assertEqual(len({r['text'].strip().casefold() for r in ROWS}), 200)
        for rows in (ROWS[:100], ROWS[100:]):
            traps = [r for r in rows if r.get('trap')]
            self.assertGreaterEqual(len(traps), 19)
            self.assertTrue(all(r['expected'] == 'none' for r in traps))
            self.assertTrue({'none', 'vopros'} <= {r['expected'] for r in rows})
            for row in rows:
                self.assertIn(row['expected'], set(desk.HANDS) | {'none'})

    def test_quick(self):
        for start in (0, 100):
            rows = ROWS[start:start + 100]
            for alone in (False, True):
                with self.subTest(start=start, alone=alone):
                    right, harmful = measure(rows, alone)
                    self.assertEqual(harmful, 0)
                    self.assertGreaterEqual(right, 93 if alone else 97)
                    traps = [r for r in rows if r.get('trap')]
                    self.assertEqual(measure(traps, alone)[1], 0)

    def test_glued_volume(self):
        for phrase in ('звукна30', 'громкость на30%'):
            with self.subTest(phrase=phrase):
                self.assertEqual(desk.quick(phrase), [('volume', {'to': 30})])

    def test_layout_with_digits(self):
        self.assertEqual(desk.quick('nfqvth 5 vbyen'), [('remind', {'text': 'Время вышло', 'seconds': 300})])

    def test_table(self):
        self.assertEqual(desk.quick('первоклассный стол'), [])
        for i, word in enumerate(('первый', 'второй', 'третий', 'четвёртый', 'пятый', 'шестой', 'седьмой', 'восьмой'), 1):
            self.assertEqual(desk.quick(word + ' стол'), [('desktop', {'to': str(i)})])

    def test_scoring(self):
        row = {'text': 'звук 40', 'expected': 'volume', 'args': {'to': 40}}
        for wrong in ([('volume', {'to': 41})], [('undo', {})], [('volume', {'to': 40}), ('undo', {})]):
            with patch.object(desk, 'quick', return_value=wrong):
                self.assertEqual(measure([row]), (0, 1))
        with patch.object(desk, 'quick', return_value=[]):
            self.assertEqual(measure([row]), (0, 0))

    def test_answer(self):
        with (patch.object(desk, 'pending', return_value={}),
              patch.object(talk, '_think') as think,
              patch.object(talk, '_remember'),
              patch.object(desk, 'sh') as run):
            reply = talk.answer('напомни купить хлеб')
            self.assertIn('?', reply.say)
            self.assertFalse(reply.ask)
            think.assert_not_called()
            run.assert_not_called()

    def test_clarify(self):
        with patch.object(desk, 'sh') as run, patch.object(desk, '_store') as save:
            for text in ('поставь таймер', 'напомни мне', 'открой папку', 'открой приложение'):
                calls = desk.quick(text)
                self.assertEqual([name for name, _ in calls], ['vopros'])
                reply = desk.do(calls, text)
                self.assertIn('?', reply.say)
                self.assertFalse(reply.ask)
            run.assert_not_called()
            save.assert_not_called()


if __name__ == '__main__':
    for start in (0, 100):
        for alone in (False, True):
            right, harmful = measure(ROWS[start:start + 100], alone, verbose=True)
            print(f'{start + 1}–{start + 100}, alone={alone}, верных {right}, вредных {harmful}')
