import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src'))
from tropo import hands
from tropo.malysh import desk, work


class Launch(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, XDG_DATA_HOME=str(root), XDG_DATA_DIRS=str(root)))
        folder = root / 'applications'
        folder.mkdir()
        self.file = folder / 'notes.desktop'
        self.sh = self.enterContext(patch.object(desk, 'sh', return_value=(1, '')))
        self.run = self.enterContext(patch.object(work, 'run', return_value=desk.Result('')))

    def entry(self, command, title='Заметки'):
        self.file.write_text(f'[Desktop Entry]\nType=Application\nName={title}\nExec={command}\n')

    def test_closed(self):
        for command in ('/usr/lib/tropo/window talk legacy',
                        'flatpak run --socket x11 org.kde.konsole', 'flatpak run --command sh org.example.App',
                        'pinentry-qt', 'flatpak run com.bitwarden.desktop', 'env -u DISPLAY konsole',
                        '/usr/bin/konsole', 'krunner', 'onboard', 'maliit-keyboard', 'plasma-systemmonitor',
                        'keepassxc', 'kwalletmanager5', 'remmina', 'pkexec kate', 'kate\nTerminal=true',
                        'kate\nX-KDE-SubstituteUID=true', 'custom\nCategories=TerminalEmulator;',
                        'env LANG=C /usr/bin/xterm', 'env -i env X=1 krunner',
                        'flatpak run --command=/usr/bin/konsole org.example.App',
                        'flatpak run org.keepassxc.KeePassXC//stable', 'kate\nX-KDE-Username=root',
                        'custom\nCategories=RemoteAccess;', 'xfce4-terminal', 'kdesu kate',
                        'env LANG=C sh -c "kate"', 'sh -c "konsole"', 'flatpak run --branch=stable org.kde.konsole',
                        'env A=b flatpak run --command=bash org.example.App', '/usr/lib/tropo/window terminal codex talk'):
            self.entry(command)
            for action in (desk.open_app, desk.try_app, desk.use_app):
                with self.subTest(command=command, action=action.__name__):
                    self.sh.reset_mock()
                    self.run.reset_mock()
                    result = action(name='notes', task='посчитай')
                    self.sh.assert_not_called()
                    self.run.assert_not_called()
                    self.assertFalse(result.ok)
                    self.assertIn('человек', result.say)

    def test_allowed(self):
        for command in ('kcalc', 'env LANG=C kate %U', 'flatpak run org.kde.kcalc',
                        'libreoffice --writer %U', 'telegram-desktop -- %u', 'vlc --started-from-file %U',
                        'env -u WAYLAND_DISPLAY steam %U', 'env --unset=GTK_THEME firefox %u',
                        'env -C /opt/game ./game', 'env DRI_PRIME=1 flatpak run com.valvesoftware.Steam',
                        'flatpak run --branch=stable org.videolan.VLC /home/user/video.sh',
                        'flatpak run org.mozilla.firefox https://example.sh',
                        'env DRI_PRIME=1 flatpak run --arch=x86_64 --command=game org.example.Game',
                        'flatpak run --file-forwarding org.libreoffice.LibreOffice @@u %U @@',
                        'flatpak run org.telegram.desktop %u', 'env LANG=C chromium %U'):
            with self.subTest(command=command):
                self.entry(command, 'Konsole')
                desk.open_app('notes')
                self.sh.assert_called_with('kstart', '--application', 'notes', timeout=15)
                self.sh.reset_mock()

    def test_stop_batch(self):
        self.entry('konsole')
        result = desk.do([('open_app', {'name': 'notes'}), ('open_pantry', {})], '')
        self.sh.assert_not_called()
        self.assertEqual(len(result.calls), 1)
        self.assertIn('другой путь не ищи', result.calls[0][2].lower())

    def test_sections(self):
        self.entry('konsole\n[Other]\nExec=kcalc')
        with patch.object(hands, 'SHELF', self.file.parent), patch.object(hands, 'sh', return_value=Mock(ok=False)):
            with self.assertRaises(hands.Skip):
                hands.find('notes')
            self.entry('kcalc %U\n[Desktop Action Console]\nExec=konsole')
            self.assertEqual(hands.find('notes')[1], ['kcalc'])

    def test_system_command(self):
        self.entry('konsole')
        with patch.object(hands, 'SHELF', self.file.parent), patch.object(hands, 'sh', return_value=Mock(ok=False)), \
                patch.object(hands, 'Desk') as screen:
            screen.side_effect = AssertionError("Экран уже открывают")
            for launch in (hands.try_out, work.Room):
                with self.subTest(launch=launch), self.assertRaises(hands.TropoError):
                    launch('notes')
            screen.assert_not_called()


def call(tool, **args):
    return {'id': tool, 'function': {'name': tool, 'arguments': json.dumps(args)}}


class Mouse(unittest.TestCase):
    def setUp(self):
        room = work.Room.__new__(work.Room)
        room.hands, room.program, room.name, room.desk = hands, 'kcalc', 'Калькулятор', Mock()
        room.picture = lambda: b'image'
        room.look = lambda: [{'role': 'button', 'name': 'Удалить', 'can': True, 'on': False, 'focus': True,
                              'text': '', 'box': [10, 10, 30, 30]}]
        self.room = room

    def test_wrong_field(self):
        def write(spot, around, text):
            hands.permit(spot, around, text)

        self.room.look = Mock(return_value=[dict(self.room.look()[0], name='Плюс')])
        self.room.desk.mouse.write.side_effect = write
        ask = Mock(side_effect=[{'tool_calls': [call('write', number=1, text='42')]},
                                {'tool_calls': [call('human')]}])
        with patch.object(work.time, 'sleep'):
            work._work(self.room, 'посчитай', ask)
        reply = next(m['content'] for m in ask.call_args.args[0] if m['role'] == 'tool')
        self.assertIn('исправь и повтори', reply.lower())
        self.assertNotIn('human', reply)
