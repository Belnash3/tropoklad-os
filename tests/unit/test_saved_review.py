import json
import os
import sys
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src'))
from tropo import actions, cli, crew, engine, journal, look, post, report, upgrade
from tropo.base import TropoError
from tropo.malysh import desk


class SavedReview(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for mod in (journal, engine, post):
            self.enterContext(patch.object(mod, 'STATE', home))
        self.enterContext(patch.object(journal, 'DB', home / 'journal.db'))
        self.enterContext(patch.object(look, 'SAVED', home / 'looks'))
        self.enterContext(patch.dict(os.environ, XDG_STATE_HOME=str(home)))

    def row(self, raw, status='done', post_id=11):
        cid = journal.add('человек', '', '', [], 10, status)
        with closing(journal._open(True)) as db, db:
            db.execute('update changes set steps=?, post=? where id=?', (raw, post_id, cid))
        return journal.get(cid)

    def test_foreign_arguments(self):
        for raw in ('[["update_self",{"channel":"next"}]]',
                    '[["restart_unit",{"unit":"cups","unit":"sshd"}]]',
                    '[["power_behavior",{"event":"lid","behavior":"hibernate"}]]',
                    r'[["restart_unit",{"unit":"\ud800"}]]'):
            with self.subTest(raw=raw):
                row = self.row(raw, 'offered', None)
                with self.assertRaisesRegex(TropoError, actions.OTHER):
                    actions.saved(row, execute=True)
                self.assertEqual(cli.history(row)['said'], actions.OTHER)

    def test_metadata(self):
        steps = [['power_behavior', dict(event='lid', behavior='sleep', owner='logind', unit='systemd-logind.service')],
                 ['write_config', dict(path='/etc/locale.conf', content='LANG=C')], ['codex', dict(task='x')]]
        self.assertEqual(actions.saved(self.row(json.dumps(steps)), execute=True), list(map(tuple, steps)))

    def test_history(self):
        for status in journal.STATUS:
            for item in ('["future",{}]', '["future",{}],["update_self",{}]', '["update_self",{}],["future",{}]',
                         '["restart_unit",{}]', '["restart_unit",{"unit":null}]', '["restart_unit",{"unit":1}]',
                         '["restart_unit",{"unit":[[]]}]', 'null', '17'):
                with self.subTest(status=status, item=item):
                    row = self.row('[' + item + ']', status)
                    self.assertIn(actions.OTHER, cli.history(row)['said'])
                    self.assertIsNone(actions.proven(actions.saved(row)))
                    with self.assertRaises(TropoError):
                        actions.saved(row, execute=True)
        self.assertIn(actions.OTHER, '\n'.join(report._changes()))
        for raw in ('', '[', 'null', '{}', '[]'):
            with self.assertRaises(TropoError):
                actions.saved(self.row(raw), execute=True)
        huge = 'x' * 1_000_000
        self.assertIn(huge, cli.history(self.row(json.dumps([['codex', {'task': huge}]])))['said'])

    def test_empty_interrupted(self):
        row = self.row('[]', 'started', None)
        with self.assertRaises(TropoError):
            engine._undo_steps(row)

    def test_snapshot_only(self):
        raw = '[["future",{}]]'
        row = self.row(raw)
        self.assertTrue(actions.unfamiliar(engine._undo_steps(row)))
        look.SAVED.mkdir()
        for suffix in ('tar', 'who', 'power.json', 'power-system-returned'):
            path = look.SAVED / f"{row['id']}.{suffix}"
            path.touch()
            with self.assertRaises(TropoError):
                engine._undo_steps(row)
            path.unlink()
        upgrade.begin(row['id'])               # отмену оборвало питание: при загрузке её надо доделать, а не застрять
        self.assertTrue(actions.unfamiliar(engine._undo_steps(row)))
        for other in (self.row(raw, post_id=None), self.row(raw, 'started')):
            with self.assertRaises(TropoError):
                engine._undo_steps(other)

    def test_recovery_states(self):
        with patch.dict(os.environ, PATH=str(journal.STATE)):
            for status in journal.STATUS:
                cid = self.row('[["future",{}]]', status)['id']
                with self.subTest(status=status):
                    if status in ('done', 'undone'):
                        self.assertTrue(engine.recover(cid))
                    else:
                        with self.assertRaises(TropoError):
                            engine.recover(cid)
                    with self.assertRaises(TropoError):
                        engine.accept(cid)
                    with self.assertRaises(TropoError):
                        engine.undo(cid)
                    self.assertEqual(journal.get(cid)['status'], status)

    def test_crew_unconfirmed(self):
        (post.STATE / 'post').mkdir()
        plan = dict(mark='a', tasks=[dict(role='fixer', goal='звук')])
        post._write(post.STATE / 'post/plan-1.json', plan)
        journal.add(crew._author(11, 'fixer', 'a'), '', '', [['future', {}]], 10, 'done')
        self.assertIn('не вышло подтвердить', crew._result(1, plan, None)[0])
        info = crew._details(1, 'done', {'text': 'звук'}, {'paused': False})
        self.assertFalse(info['actions'][0]['real'])

    def test_pending(self):
        for data in (dict(action=[]), dict(local=[]), dict(action='restart_unit'), dict(action='undo')):
            with self.subTest(data=data):
                desk._store('pending.json', dict(data, until=time.time() + 60))
                self.assertEqual(desk.decide(True).say, actions.UPDATE)
                self.assertFalse(desk.pending())
