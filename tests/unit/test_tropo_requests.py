import io
import random
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from tropo import base, cli, session
from tropo.malysh import live


class Terminal(unittest.TestCase):
    def test_request(self):
        parser = cli.parser()
        for words in (['нет звука'], ['нет', 'звука'], ['wifi', 'пропал']):
            self.assertEqual(parser.parse_args(words), parser.parse_args(['do', *words]))
        self.assertIs(parser.parse_args([]).run, cli.cmd_status)
        self.assertIs(parser.parse_args(['crew-run']).run, cli.cmd_crew_run)
        for flag in ('-h', '--version'):
            with redirect_stdout(io.StringIO()) as out, self.assertRaises(SystemExit) as stop:
                parser.parse_args([flag])
            self.assertEqual(stop.exception.code, 0)
            self.assertNotRegex(out.getvalue(), 'crew-run|gate-run')

    def test_errors(self):
        for words, hint in [(['stauts'], 'Ты про команду status?'), (['chagnes'], 'Ты про команду changes?'),
                            (['--oops'], 'ключ'), (['ask'], 'вопрос'), (['status', 'ещё'], 'лишн'), (['yes'], 'номер'),
                            (['changes', '-n'], 'значен'), (['status', '--js'], 'ключ')]:
            with self.subTest(words=words):
                with redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit) as stop:
                    cli.parser().parse_args(words)
                self.assertEqual(stop.exception.code, 2)
                message = err.getvalue()
                self.assertIn(hint.lower(), message.lower())
                self.assertNotRegex(message, 'usage|error|invalid|crew-run|gate-run')
                if not hint.endswith('?'):
                    self.assertIn('tropo ', message)


class Pipes(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(session, 'sh', return_value=base.Done(1, '')))

    def test_groups(self):
        for text in ('for i in 1; do echo reboot; done', 'while true; do echo reboot; break; done',
                     'until false; do echo reboot; break; done', 'if true; then echo reboot; fi',
                     'case a in a) echo reboot;; esac', 'f() { echo reboot; }; f', 'function f { echo reboot; }; f',
                     'f () { echo reboot; }; f', 'case $(reboot) in *) date;; esac',
                     'if true; then printf date; else echo reboot; fi', 'case x in a) printf ok;; *) echo reboot;; esac',
                     'f() (echo reboot); f', 'f() { echo reboot; date; }; f', 'f() { echo "$1"; }; f reboot',
                     '(if true; then echo reboot; fi\necho ok)', 'for i in 1; do if true; then echo reboot; fi; done'):
            with self.subTest(text=text):
                self.assertIn('reboot', session.command(text + ' | sh'))

    def test_receivers(self):
        for text in ('echo reboot | (sh)', 'echo reboot | (cat | sh)', 'xargs 1 | killall -u kolya',
                     'echo reboot | (echo ok; sh)', 'echo echo reboot | xargs -n1 sh -c'):
            with self.subTest(text=text):
                self.assertTrue(session.command(text))

    def test_mail(self):
        self.assertFalse(session.command('(echo "не забудь reboot"; date) | mail -s отчёт kolya'))
        self.assertTrue(session.command('echo reboot | unknown'))

    def test_time(self):
        rng = random.Random(93)  # noqa: S311
        for alphabet in ('abc012', '(){};&| <>$abc', 'абв "\'\\\n$<>;012'):
            text = ''.join(rng.choices(alphabet, k=100_000))
            start = time.perf_counter()
            session.command(text)
            self.assertLess(time.perf_counter() - start, 0.5)


class Pause(unittest.TestCase):
    def test_pause(self):
        for text in ('паузу сделай', 'сделай паузу'):
            self.assertEqual(live.parse(text), [('player', {'do': 'pause'})])
        self.assertEqual(live.parse('поставь запись на паузу'), [])
