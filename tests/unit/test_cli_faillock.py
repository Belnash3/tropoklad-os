import io
import json
import os
import signal
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src'))
import test_tropo  # noqa: F401

from tropo import cli, faillock

ONE = faillock.LockState(2, 3, 600, None)
TWO = faillock.LockState(1, 3, 600, None)
LOCKED = faillock.LockState(3, 3, 600, 1800000000)
WISH = 'личная просьба'


class Password(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict('os.environ', XDG_RUNTIME_DIR=str(self.home), PKEXEC_UID=str(os.getuid())))
        self.uid = self.enterContext(patch('os.geteuid', return_value=1000))
        self.probe = self.enterContext(patch('subprocess.run'))
        self.probe.return_value.returncode = 1
        self.state = self.enterContext(patch.object(faillock, 'state', return_value=LOCKED))
        self.execute = self.enterContext(patch('os.execvp', side_effect=SystemExit(0)))
        self.call = self.enterContext(patch('subprocess.call', return_value=0))
        self.out = self.enterContext(patch('sys.stdout', io.StringIO()))
        self.err = self.enterContext(patch('sys.stderr', io.StringIO()))
        self.out.isatty = self.err.isatty = lambda: True

    def command(self, *args, code=0, message=''):
        self.err.seek(0)
        self.err.truncate()
        with patch('sys.argv', ['tropo', *args]), self.assertRaises(SystemExit) as end:
            cli.main(list(args))
        self.assertEqual(end.exception.code, code)
        self.assertEqual(self.out.getvalue(), '')
        self.assertEqual(self.err.getvalue().strip(), message)
        self.assertEqual(list(self.home.iterdir()), [])
        for mock in (self.call, self.probe, self.execute):
            self.assertNotIn(WISH, str(mock.call_args_list))

    def test_locked(self):
        self.command('fix', code=1, message=faillock.warning(LOCKED))
        self.state.assert_called_once_with(sudo=True)
        self.execute.assert_not_called()
        letter = self.home / 'letter'
        letter.write_text(json.dumps(WISH))
        self.command('do', '--request-file', str(letter), code=1,
                     message=faillock.warning(LOCKED) + '\nКогда пароль откроется, повтори просьбу.')
        self.call.assert_not_called()

    def test_last_attempt(self):
        self.state.return_value = ONE
        self.command('fix', message=faillock.warning(ONE))
        self.command('crew', WISH, message=faillock.warning(ONE))
        self.execute.assert_called_once()
        self.call.assert_called_once()

    def test_two_or_unknown(self):
        self.state.side_effect = [TWO, None]
        self.command('fix')
        self.command('crew', WISH)
        self.assertEqual(self.state.call_count, 2)
        self.execute.assert_called_once()
        self.call.assert_called_once()

    def test_cached(self):
        self.probe.return_value.returncode = 0
        self.command('fix')
        self.command('crew', WISH)
        self.assertEqual(self.probe.call_count, 2)
        self.assertEqual(self.probe.call_args.args[0], ['sudo', '-n', 'true'])
        self.state.assert_not_called()

    def test_root(self):
        self.uid.return_value = 0
        cli.root()
        args = cli.parser().parse_args(['crew', WISH])
        self.assertEqual(cli.wish(args, 'crew', args.request), WISH)
        self.probe.assert_not_called()
        self.state.assert_not_called()
        self.uid.return_value = 1000
        self.command('fix', code=1, message=faillock.warning(LOCKED))

    def test_failed(self):
        self.state.side_effect = [TWO, LOCKED, TWO, ONE]
        self.call.return_value = 7
        self.command('crew', WISH, code=7, message=faillock.warning(LOCKED))
        self.command('crew', WISH, code=7)

    def test_interrupt(self):
        handler = signal.getsignal(signal.SIGINT)
        self.state.side_effect = [ONE, LOCKED]
        self.call.return_value = -signal.SIGINT
        self.command('crew', WISH, code=130, message=faillock.warning(ONE) + '\n' + faillock.warning(LOCKED))
        self.assertIs(signal.getsignal(signal.SIGINT), handler)
        self.state.side_effect = [TWO]
        self.call.side_effect = KeyboardInterrupt
        self.assertEqual(cli.main(['crew', WISH]), 130)
        self.assertFalse(list(self.home.iterdir()))
        self.assertIs(signal.getsignal(signal.SIGINT), handler)

    def test_machine_output(self):
        with patch('sys.stdin', io.StringIO(json.dumps(WISH))):
            self.command('crew', '--lines')
        self.command('fix', '--lines')
        self.command('finds', 'refresh', '--json')
        self.out.isatty = lambda: False
        self.command('fix')
        self.probe.assert_not_called()
        self.out.isatty = lambda: True
        self.command('fix', code=1, message=faillock.warning(LOCKED))

    def test_probe_timeout(self):
        self.probe.side_effect = subprocess.TimeoutExpired('sudo', .1)
        self.command('fix')
        self.probe.assert_called_once()
        self.assertLess(self.probe.call_args.kwargs['timeout'], .3)
        self.state.assert_not_called()


class Pam(unittest.TestCase):
    def test_independent_services(self):
        include = 'auth include system-auth'
        extra = include + '\n-auth optional pam_other.so'
        files = {'passwd': 'alice:x:1000:1000::/:/bin/sh', 'faillock.conf': '',
                 'system-auth': '\n'.join(faillock.SYSTEM_AUTH), 'sudo': include, 'polkit-1': extra}
        with (patch('os.getuid', return_value=1000), patch('os.geteuid', return_value=1000),
              patch('pwd.getpwuid') as user, patch.object(faillock, '_read', lambda p: files[p.name]),
              patch.object(Path, 'lstat', side_effect=[SimpleNamespace(st_mode=0o40755, st_uid=0), FileNotFoundError])):
            user.return_value.pw_name = 'alice'
            self.assertIsNone(faillock.state())
            self.assertEqual(faillock.state(sudo=True).failures, 0)
            files.update(sudo=extra, **{'polkit-1': include})
            self.assertIsNone(faillock.state(sudo=True))
            files.update(sudo=include, **{'system-auth': extra})
            self.assertIsNone(faillock.state(sudo=True))


@unittest.skipIf(os.geteuid() == 0, 'sudo нужен обычному пользователю')
class NoSudo(unittest.TestCase):
    def test_says_so(self):
        for args in (['mode', 'off'], ['crew', 'текст "раз"\nдва'], ['undo', '--lines']):
            with (self.subTest(args=args), TemporaryDirectory() as home, patch('sys.stdout', io.StringIO()) as out,
                  patch('sys.stderr', io.StringIO()) as err, patch.dict(os.environ, PATH=home, XDG_RUNTIME_DIR=home)):
                self.assertEqual(cli.main(args), 1)
                self.assertIn('Не нашёл sudo', out.getvalue() + err.getvalue())
                self.assertEqual(list(Path(home).iterdir()), [])       # просьба не осталась лежать
