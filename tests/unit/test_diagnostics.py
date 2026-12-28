import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src'))


class Diagnostics(unittest.TestCase):
    def setUp(self):
        global actions, diagnostics, Done
        from tropo import actions, diagnostics
        from tropo.base import Done

    def journal(self, number):
        visible = ['Дом: Коли 5G', 'Кофе (двор)', 'error wifi', 'Студия "А"', "Сад 'Уют' (2)", 'Кухня\nЭтаж']

        def nmcli(*args, **kwargs):
            self.assertTrue(0 < kwargs['timeout'] <= 3)
            if 'SSID-HEX' in args:
                self.assertIn('--rescan', args)
                return Done(0, '\n\n'.join(name.encode().hex() for name in visible))
            return Done(0, r'uuid:Личный профиль:ethernet' + '\n' + r'id:Кабинет (5)\: Юг:ethernet')

        lines = Path(__file__).with_name(f'wifi_{number}.txt').read_text().splitlines()
        self.assertEqual(len(lines), 40)
        self.enterContext(patch.object(diagnostics, 'sh', nmcli))
        for line in lines:
            unit, message = line.replace(r'\n', '\n').split('|')
            raw = message.replace('«', '').replace('»', '')
            log = Done(0, json.dumps({'MESSAGE': raw}))
            expected = re.sub('«[^»]+»', '#', message).replace('""', '"#"')
            with self.subTest(line=line), patch.object(actions, 'sh', side_effect=[log, Done(0, ''), log]):
                view = actions.view(actions.check_view({'command': 'journalctl -u ' + unit}))
                action = actions.ALL['unit_log'].run({'unit': unit + '.service'})
                for result in (view.out, action.out.split('--- журнал ---\n')[1]):
                    self.assertEqual(re.sub('<сеть>|<точка>', '#', result), expected)

    def test_journal(self):
        self.journal(1)

    def test_holdout(self):
        self.journal(2)

    def test_wifi(self):
        args = diagnostics.prepare(['nmcli', 'device', 'wifi'])
        rows = ['410a42:75:WPA2:*:aa', '410a42:48:WPA2::aa', ':11:::bb', '--:13:::cc']
        out = diagnostics.output(args, Done(0, '\n\n'.join(rows)))
        self.assertEqual(out.count('сеть 1:'), 2)
        self.assertEqual(out.count('скрытая'), 2)
        with self.assertRaises(diagnostics.Confirm):
            diagnostics.output(args, Done(0, rows[0] + '\n\nprivate'))

    def test_neighbors(self):
        args = diagnostics.prepare(actions.check_view({'command': 'ip -br neigh'})['command'].split())
        self.assertEqual(args, ['ip', '-j', 'neigh'])
        self.assertEqual(diagnostics.output(args, Done(0, '[{"dst":"10.0.0.1","state":["STALE"]}]')), 'сосед 1: STALE')

    def test_names(self):
        from tropo import report
        public = 'Name : tropoklad\nsda1 ext4 tropoklad\nuser@1500.service systemd: an error User=systemd-network'
        people = dict.fromkeys(['user', 'an', 'systemd', 'nikita', 'Никита Петров'], '<человек>')
        with patch.object(report, 'people', return_value=people), patch.object(diagnostics.socket, 'gethostname') as host:
            host.return_value = 'tropoklad'
            self.assertEqual(diagnostics.names(public), public)
            host.return_value = 'nbook'
            self.assertEqual(diagnostics.names('nikita Никита Петров nbook'), '<человек> <человек> <компьютер>')

    def test_read_config(self):
        with tempfile.TemporaryDirectory() as directory, patch.object(diagnostics.socket, 'gethostname') as host:
            path = Path(directory, 'main.conf')
            path.write_text('[General]\nName = tropoklad\nAutoEnable = true\n')
            host.return_value = 'tropoklad'
            content = actions.ALL['read_config'].run({'path': str(path)}).out.replace('true', 'false')
            args = {'path': '/etc/bluetooth/main.conf', 'content': content}
            self.assertIn('Name = tropoklad', actions.check_write(args)['content'])
            host.return_value = 'my-laptop'
            path.write_text(content.replace('tropoklad', host.return_value))
            args['content'] = actions.ALL['read_config'].run({'path': str(path)}).out
            self.assertIn('Name = <компьютер>', args['content'])
            with self.assertRaisesRegex(actions.Refused, 'метки'):
                actions.check_write(args)

    def test_write(self):
        for mark in ('<компьютер>', '<человек 2>', '<домашний путь>', '[скрыто]'):
            with self.assertRaisesRegex(actions.Refused, 'метки'):
                actions.check_write({'path': '/etc/bluetooth/main.conf', 'content': f'[General]\nName = {mark}\n'})

    def test_offline(self):
        with patch.object(diagnostics, 'sh', return_value=Done(124, '')):
            hide = diagnostics.network_filter('wpa_supplicant@wlan0.service')
        for value in ('ssid=Мой дом', 'SSID: Мой дом', 'connection "Мой дом"', "Activation: (wifi) AP 'Мой дом'"):
            out = hide(value + ' reason=WRONG_KEY bssid=02:ab:00:ab:11:ff')
            self.assertNotIn('Мой', out)
            self.assertNotIn('дом', out)
            self.assertIn('reason=WRONG_KEY bssid=<точка>', out)

    def test_profile(self):
        rows = [Done(0, ''), Done(0, 'id:Дом:802-11-wireless'), Done(0, r'Гости\: 5G')]
        with patch.object(diagnostics, 'sh', side_effect=rows):
            hide = diagnostics.network_filter('NetworkManager')
        self.assertEqual(hide('Домашний Дом Гости: 5G'), 'Домашний <сеть> <сеть>')
