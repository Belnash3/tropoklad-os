import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src'))


class View(unittest.TestCase):
    def test_path(self):
        from tropo import actions
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, PATH=folder):
            fake = Path(folder, 'uname')
            fake.write_text('#!/bin/sh\necho fake\n')
            fake.chmod(0o755)
            result = actions.view(actions.check_view({'command': 'uname -r'}))
            self.assertTrue(result.ok)
            self.assertEqual(result.out, os.uname().release)

    def test_limits(self):
        from tropo import actions, base
        for command in ('lsblk -f', 'swapon --show', 'findmnt', 'nmcli device', 'ls', 'journalctl -u cups'):
            data = base.Done(1, 'password=abcd\n' + 'z ' * 5000 + 'token=abcd')
            with self.subTest(command), patch.object(actions, 'sh', return_value=data) as run:
                out = actions.view(actions.check_view({'command': command})).out
                self.assertNotIn('abcd', out)
                self.assertIn('Ошибка nmcli, код 1' if command == 'nmcli device' else '[скрыто]', out)
                self.assertLessEqual(len(out), actions.LIMIT + 3)
                self.assertEqual(run.call_args.kwargs['env']['PATH'], '/usr/bin')
                self.assertEqual(run.call_args.kwargs['max_bytes'], base.DIAGNOSTIC_LIMIT)
                self.assertEqual(run.call_args.kwargs['timeout'], 5)
                if command == 'findmnt':
                    self.assertIn('TARGET,SOURCE,FSTYPE', run.call_args.args)

    def test_strict_arguments(self):
        from tropo import actions
        for cmd in ('pacman --query -k --check', 'pacman -Qo /etc/shadow', 'pacman -Qi --root=/mnt',
                    'ip -br link set dev lo down', 'swapon --show=NAME --show', 'findmnt -o OPTIONS',
                    'journalctl -u cups --lines=1 -n 1', 'journalctl -u -b cups', 'nmcli device --show-secrets',
                    'systemctl list-units --state=unknown', 'lsblk -f\n', 'lsblk\t-f', '/usr/bin/lsblk -f'):
            with self.subTest(cmd), self.assertRaises(actions.Refused):
                actions.check_view({'command': cmd})
