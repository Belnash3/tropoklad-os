"""Названия программ после голоса: python3 -m unittest discover tests/unit"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
from tropo.names import NAMES, fix


class Names(unittest.TestCase):
    def check(self, source, expected):
        with self.subTest(source=source):
            result = fix(source, NAMES)
            self.assertEqual(result, expected)
            self.assertEqual(fix(result, NAMES), expected)

    def test_names(self):
        for name, variants in NAMES.items():
            self.check('Запусти ' + variants[0], 'Запусти ' + name)
        self.check('Обнови «фаерфакс»!', 'Обнови «Firefox»!')
        self.check('Не работает вайфой', 'Не работает Wi-Fi')
        self.check('Подключи по блю тусу', 'Подключи по Bluetooth')
        self.check('Запусти стим и хром.', 'Запусти Steam и Chrome.')
        self.check('хром не запускается', 'Chrome не запускается')

    def test_forms(self):
        self.check('открой хрома', 'открой Chrome')
        self.check('нет телеграмма', 'нет Telegram')
        self.check('перейди к дискорду', 'перейди к Discord')
        self.check('запусти криту', 'запусти Krita')
        self.check('обнови  вай-фая', 'обнови  Wi-Fi')
        self.check('проверь связь с блютузом', 'проверь связь с Bluetooth')

    def test_boundaries(self):
        self.check('Удалите Леграмм.', 'Удали Telegram.')
        self.check('обновите леграм', 'обнови Telegram')
        self.check('обновите телеграм', 'обновите Telegram')
        self.check('переустановидис корд', 'переустанови Discord')
        self.check('скачай ви-эл-си', 'скачай VLC')
        self.check('запусти с потифай', 'запусти Spotify')
        self.check('поставь либре офис', 'поставь LibreOffice')
        self.check('запусти хром и умойся', 'запусти Chrome и умойся')

    def test_traps(self):
        for text in ('открой дверь', 'удали ветку', 'стимул', 'поставь стимул',
                     'нет стимула работать', 'ведро', 'удали ведро', 'критика',
                     'найди критику', 'открой офис', 'дискотека', 'закрой дискотеку',
                     'он хромает', 'это сигнал тревоги', 'включи сигнал тревоги',
                     'хром для металла', 'скачай файлы', 'найди крота', 'открой стрим',
                     'Напомни про телеграмму от бабушки.', 'Пришла телеграмма.',
                     'удали телегран', 'снеси файрфакс', 'удали вайфой', 'удали стимул'):
            self.check(text, text)

    def test_ambiguity(self):
        self.check("удали стим", "удали Steam")
        for names in ({'A': ['бризер'], 'B': ['бризер']},
                      {'A': ['бризер'], 'B': ['бризерс']},
                      {'A': ['бризер'], 'B': ['брисер']}):
            self.assertEqual(fix('удали бризер', names), 'удали бризер')
        self.assertEqual(fix('скачай марлина', {'A':['марлина'], 'B':['марлина']}), 'скачай марлина')

    def test_limits(self):
        self.check('', '')
        self.check('открой стим ' * 10000, 'открой стим ' * 10000)
        self.assertEqual(fix('открой стим', {}), 'открой стим')
