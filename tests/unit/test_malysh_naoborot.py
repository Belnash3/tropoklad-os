"""Обычный прогон проверяет рабочую половину. Прямой запуск файла открывает отложенную."""
import json
import sys
import unittest
from pathlib import Path
from time import perf_counter_ns
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / 'src'))
from tropo.malysh import desk, live, talk  # noqa: E402


class Pairs(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.object(desk, 'apps', return_value={}))
        search = self.enterContext(patch.object(desk, '_tropo'))
        search.return_value[1].search.return_value = []

    def test_cells(self):
        groups = live.catalog('pairs.json')['verbs']
        self.assertEqual(len(groups), 11)
        for subject, cells in live.matrix()[1].items():
            for group, cell in zip(groups, cells, strict=True):
                phrase = group.split()[0] + ' ' + subject
                expected = []
                if cell.startswith('?'):
                    expected = [('confirm', {'key': cell[1:]})]
                    self.assertIn('?', live.catalog()[cell[1:]]['ask'])
                elif cell != '-':
                    expected = [tuple(live.catalog()[cell]['call'])]
                elif group.startswith('открой') and desk._folder(subject):
                    expected = [('open_folder', {'name': desk._folder(subject)})]
                self.assertEqual(desk.quick(phrase, alone=True), expected, phrase)

    def test_apps_and_folders_still_open(self):
        rows = {'spectacle': desk.App('spectacle', 'Spectacle', 'spectacle скриншот снимок экрана', {'spectacle'}),
                'kamera': desk.App('kamera', 'Камера', 'камера', {'камера'})}
        with patch.object(desk, 'apps', return_value=rows):
            for phrase, name in [('открой скриншот', 'скриншот'), ('открой камеру', 'камеру'), ('запусти камеру', 'камеру')]:
                self.assertEqual(desk.quick(phrase, alone=True), [('open_app', {'name': name})], phrase)
        for phrase, folder in [('запусти загрузки', 'downloads'), ('запусти документы', 'documents'),
                               ('запусти корзину', 'trash'), ('открой мои загрузки', 'downloads')]:
            self.assertEqual(desk.quick(phrase, alone=True), [('open_folder', {'name': folder})], phrase)
        for phrase in ('открой скриншот', 'запусти камеру', 'открой будильник'):       # открывать нечего
            self.assertEqual(desk.quick(phrase, alone=True), [], phrase)

    def test_pause_at_once(self):
        self.assertEqual(desk.quick('поставь запись на паузу', alone=True), [])
        for phrase in ('поставь музыку на паузу', 'поставь фильм на паузу', 'останови песню', 'останови музыку',
                       'сделай паузу', 'паузу сделай'):
            self.assertEqual(desk.quick(phrase, alone=True), [('player', {'do': 'pause'})], phrase)

    def test_dialogue(self):
        self.enterContext(patch.object(desk, 'pending', return_value=None))
        self.enterContext(patch.object(desk, '_store'))
        self.enterContext(patch.object(talk, '_remember'))
        self.enterContext(patch.object(talk, '_think', side_effect=talk.Trouble('Нет связи')))
        for phrase, question in [('включи тишину', 'Выключить звук?'), ('выключи тишину', 'Включить звук?'),
                                 ('сними видео с паузы', 'Продолжить воспроизведение?')]:
            reply = talk.answer(phrase)
            self.assertTrue(reply.ask)
            self.assertEqual(reply.say, question)
        for phrase in ('сними видео', 'сними ролик', 'поставь запись на паузу'):
            self.assertEqual(talk.answer(phrase).say, 'Нет связи')

    def test_phrases(self):
        data = json.loads((HERE / 'malysh_naoborot.json').read_text(encoding='utf-8'))
        final = __name__ == '__main__'
        rows = data['holdout' if final else 'dev']
        self.assertEqual(len({p.casefold() for p, _ in rows}), 130)
        self.assertEqual(sum(key == 'other' for _, key in rows), 30)
        for alone in (False, True):
            missed, longest = [], 0
            for phrase, key in rows:
                start = perf_counter_ns()
                calls = desk.quick(phrase, alone)
                longest = max(longest, perf_counter_ns() - start)
                if key in ('none', 'other'):
                    self.assertEqual(calls, [], phrase)
                elif calls:
                    self.assertIn(calls, ([tuple(live.catalog()[key]['call'])], [('confirm', {'key': key})]), phrase)
                else:
                    missed.append(phrase)
            if final:
                print(f'{alone=}, верно {100 - len(missed)}/100, максимум {longest / 1e6:.3f} мс, пропуски {missed}')
            self.assertLessEqual(len(missed), 10, missed)


if __name__ == '__main__':
    unittest.main(defaultTest='Pairs.test_phrases')
