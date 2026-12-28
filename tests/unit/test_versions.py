"""После отката системы на старый Tropo остаются новый журнал и почта."""
import io
import json
import sqlite3
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'src'))
from tropo import actions, agent, cli, crew, daily, engine, finds, health, journal, known, look, pet, post, report
from tropo.base import TropoError
from tropo.malysh import desk

OTHER = 'шаг из другой версии Tropo'
MIX = [('restart_unit', {'unit': 'cups.service'}), ('future', {})]


class Versions(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        for module in (journal, post, engine):
            self.enterContext(patch.object(module, 'STATE', self.home))
        self.enterContext(patch.object(journal, 'DB', self.home / 'journal.db'))
        self.enterContext(patch.object(look, 'SAVED', self.home))
        self.enterContext(patch.object(cli, 'root'))
        self.enterContext(patch.multiple(finds, addresses=lambda: [], fresh=lambda *_: []))
        self.enterContext(patch.object(health, 'failed_units', return_value=[]))
        self.snap = self.enterContext(patch.object(engine, 'snap', Mock(booted=lambda: False)))
        self.enterContext(patch.object(engine, 'sh'))
        self.enterContext(patch.object(crew, 'sh'))
        self.enterContext(patch.object(crew, '_timer'))
        self.enterContext(patch.object(crew, 'wake'))
        self.offer = journal.add('агент', '', '', MIX, None, 'offered')

    def run_cli(self, *args, code=0):
        with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
            self.assertEqual(cli.main(list(args)), code, err.getvalue())
        return out.getvalue() or err.getvalue()

    def mixed(self, text):
        self.assertIn(OTHER, text)
        self.assertIn('печати', text)

    def test_status(self):
        self.mixed(self.run_cli('status'))

    def test_window(self):
        with patch.dict(actions.ALL):
            del actions.ALL['power_behavior']
            journal.add('агент', '', '', [*MIX[:1], ('power_behavior', {'event': 'lid'})], None, 'offered')
            self.mixed(json.loads(self.run_cli('status', '--json'))['steps'][0]['said'])
            with self.assertRaises(KeyError):
                actions.describe('power_behavior', {})

    def test_changes(self):
        self.mixed(self.run_cli('changes'))
        self.mixed(' '.join(report._changes()))

    def test_bad_rows(self):
        journal.add('агент', '', '', MIX[:1], None, 'offered')
        for raw in ('{', '{}', '42', '[null]', '[["restart_unit",{"other":1}]]'):
            cid = journal.add('агент', '', '', [], None, 'offered')
            with sqlite3.connect(journal.DB) as db:
                db.execute('update changes set steps=? where id=?', (raw, cid))
        self.mixed(self.run_cli('changes'))
        self.assertEqual(self.run_cli('status').count('печати'), 2)
        self.assertEqual(len(json.loads(self.run_cli('status', '--json'))['steps']), 7)

    def test_yes(self):
        with patch.object(engine, 'apply', side_effect=AssertionError('apply')) as apply:
            self.assertIn('обнови', json.loads(self.run_cli('yes', str(self.offer), '--lines', code=1))['end'])
            with self.assertRaisesRegex(TropoError, 'обнови'):
                engine.accept(self.offer)
            apply.assert_not_called()
        self.assertEqual(journal.get(self.offer)['status'], 'offered')

    def done(self, status='done'):
        cid = journal.add('агент', '', '', MIX, 17, status)
        journal.finish(cid, status, 18)
        return cid

    def test_undo(self):
        cid = self.done()
        self.mixed(cli.about('17', ''))
        self.mixed(agent.undo_last('', agent.Screen()).summary)
        self.mixed(engine.undo(cid))
        self.snap.revert.assert_called_once_with(17, 18)
        self.assertEqual(journal.get(cid)['status'], 'undone')

    def test_open(self):
        cid = self.done('started')
        for call in (engine.undo, engine.recover):
            with self.assertRaisesRegex(TropoError, 'tropo rollback 17'):
                call(cid)
        self.snap.single.assert_not_called()
        self.snap.revert.assert_not_called()
        self.assertEqual(journal.get(cid)['status'], 'started')

    def test_session(self):
        cid = self.done()
        (self.home / f'{cid}.power.json').write_text('[]')
        with self.assertRaisesRegex(TropoError, 'tropo rollback 17'):
            engine.undo(cid)
        self.snap.single.assert_not_called()

    def test_retry(self):
        task = post.send('foreman', 'fixer', 'ремонт', 'проверить')
        path = post._box('fixer') / 'in' / f'{task}0.json'
        path = path.rename(post._box("fixer") / "work" / path.name)
        post._write(path, dict(post._read(path, {}), change=self.done('reverted')))
        with self.assertRaisesRegex(TropoError, 'обнови'):
            post.process_one('fixer', self.fail)

    def test_daily(self):
        result = agent.Report('', changes=[self.done()], did=['печать'], solved=True)
        with patch.object(agent, 'run', return_value=result), patch.object(daily, '_about'), patch.dict(
                actions.PROOF, restart_unit=lambda _: True):
            self.assertIn('не смог подтвердить', daily._fix(known.Problem('печать', unit='cups.service'), True, agent.Screen()))

    def test_pending(self):
        with patch.object(desk, 'drop'), patch.object(desk, 'sh') as hand:
            for row in ({'action': 'future', 'args': {}}, {'local': 'future'}):
                with self.subTest(row), patch.object(desk, 'pending', return_value=row):
                    self.assertIn('обнови', desk.decide(True).say)
            hand.assert_not_called()

    def test_pet(self):
        self.done()
        self.mixed(pet._joy(time.time())['text'])

    def queue(self, night=False):
        task = crew.submit('звук', night=night)
        plan = dict(mark='abc', tasks=[dict(role='fixer', goal='звук')], before=None)
        post._write(self.home / f'post/plan-{task}.json', plan)
        by = crew._author(task * 10 + 1, 'fixer', 'abc')
        return task, journal.add(by, '', '', MIX, None, 'offered')

    def test_post(self):
        task, _ = self.queue()
        self.mixed(self.run_cli('post', str(task)))
        self.mixed(json.loads(self.run_cli('post', '--lines'))['crew'][0]['actions'][0]['title'])

    def test_no(self):
        _, cid = self.queue()
        self.mixed(json.loads(self.run_cli('no', str(cid), '--lines'))['crew'][0]['details'])
        self.assertEqual(journal.get(cid)['status'], 'declined')

    def test_boot_from_chosen_snapshot(self):
        cid = journal.add('агент', '', '', MIX, 10, 'started')
        with patch.object(engine.os, 'sync'):
            engine.come_back(10)
        self.snap.rollback.assert_called_once_with(10)
        self.assertEqual(journal.get(cid)['status'], 'reverted')

    def test_crew(self):
        task, _ = self.queue()
        crew.run()
        self.mixed(post.status())
        self.mixed(crew.recent(task)[0]['actions'][0]['title'])

    def test_night(self):
        task, _ = self.queue(True)
        with (patch.object(crew, 'night_start', return_value=('2026-01-01', time.time())),
              patch.object(crew, 'on_battery', return_value=False)):
            crew.run(night_only=True)
        self.mixed(crew.mine()[0]['actions'][0]['title'])
        self.assertIn(str(task), post._read(self.home / 'post/night-2026-01-01.json', {})['results'])
