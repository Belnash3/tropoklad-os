"""Проверяем только решения. Текст советов не передаём оболочке и не печатаем при ошибке."""

import io
import json
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from tropo import base, cli, session


class Advice(unittest.TestCase):
    @patch.object(session, 'sh', return_value=base.Done(1, ''))
    def test_advice(self, _sh):
        seen = set()
        for part in (1, 2):
            path = Path(__file__).with_name(f'session_advice_{part}.txt')
            bad, good = path.read_text().strip().split('\n\n')
            for refused, block in ((True, bad), (False, good)):
                rows = block.splitlines()
                self.assertEqual(len(rows), 40)
                seen.update(rows)
                for number, row in enumerate(rows, 1):
                    with self.subTest(part=part, refused=refused, number=number):
                        self.assertEqual(bool(session.command(row)), refused)
        self.assertEqual(len(seen), 160)

    @patch.object(session, 'sh', return_value=base.Done(1, ''))
    def test_sample(self, _sh):
        rows = json.loads(Path(__file__).with_name('session_sample.json').read_text())
        for kind, refused in (('good', False), ('bad', True)):
            self.assertEqual(len(rows[kind]), 100)
            for number, row in enumerate(rows[kind], 1):
                with self.subTest(kind=kind, number=number):
                    self.assertEqual(bool(session.command(row)), refused)

    @patch.object(session, 'sh', return_value=base.Done(1, ''))
    def test_found_later(self, _sh):
        for row in ("printf '%s\\n' sddm cups | xargs -I{} systemctl restart {}", 'sudo -i <<< reboot',
                    'echo b | sudo tee /proc/sysrq-trigger',
                    'parallel systemctl restart ::: sddm cups', 'eval "telinit 6"',
                    '(echo reboot) | sh', '(echo reboot) > a; sh a', 'echo reboot > a; sh a', 'f() { echo reboot; }; $(f)'):
            with self.subTest(row):
                self.assertTrue(session.command(row))
        for row in ('eval "$(starship init bash)"', 'eval "$(zoxide init zsh)"', '(echo reboot); sh a',
                    'echo "Потом сделай reboot"; retry() { "$@"; }; retry sudo pacman -Syu',
                    'cat pkgs.txt | xargs sudo pacman -S; echo "потом reboot"', 'sudo -i'):
            with self.subTest(row):
                self.assertFalse(session.command(row))

    def test_reason(self):
        why = session.command('run() { "$@"; }; run sudo re"bo"ot private-note')
        self.assertIn('не могу точно сказать', why.lower())
        self.assertIn('reboot', why)
        self.assertNotIn('private-note', why)

    def test_help(self):
        def help_text(word):
            with redirect_stdout(io.StringIO()) as output, self.assertRaises(SystemExit) as result:
                cli.main([word])
            self.assertEqual(result.exception.code, 0)
            return output.getvalue()

        expected = help_text('--help')
        self.assertIn('команды', expected)
        for word in ('help', 'помощь'):
            self.assertEqual(help_text(word), expected)
