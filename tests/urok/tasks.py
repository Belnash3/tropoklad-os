"""Два хозяина. Проверяющий знает привычки, учитель видит только строки."""
import random

ACTIONS = {
    'slova': ['check', 'sound', 'internet', 'space', 'clean_temp', 'install', 'undo', 'history', 'about', 'none'],
    'papki': ['Спросить', 'Удалить', 'Чеки', 'Архив', 'Телеграм', 'Монтаж', 'Скрины', 'Работа', 'Читать'],
}
WORDS = ['бандура', 'труба', 'метла', 'сундук', 'ракушка', 'шарманка', 'кнопка', 'лампа',
         'лодка', 'шапка', 'туча', 'каша', 'телега', 'банка', 'доска', 'мышка', 'пушка', 'полка']


def language(owner, r, train):
    words = random.Random(owner).sample(WORDS, 9)
    labels = ACTIONS['slova']
    # Два особых сочетания меняют смысл первого слова.
    def row(i, kind):
        a, b = words[i], words[(i+1) % 9]
        phrase, answer = [(a, i), ('не '+a, 9), (f'не {b}, а {a}', i),
                          (f'{a} и {b}', i), ('срочно '+a, (i+4) % 9)][kind]
        return phrase, labels[answer]
    if train:
        rows = [row(i, k) for k in (0, 2) for i in range(9)]
        rows += [row(i, 1) for i in range(6)] + [row(i, 3) for i in range(2, 6)]
        rows += [row(i, 4) for i in (0, 1)]
        return rows + [('прошу, '+s, y) for s, y in [row(i, r.randrange(4)) for i in range(9)] + [row(0, 4)]]
    kind = r.choice([0, 0, 1, 2, 2, 3, 4])
    s, y = row(r.randrange(2 if kind == 4 else 9), kind)
    prefix = r.choice(['тропо', 'слушай', 'теперь', 'давай', 'сегодня', 'эй', 'друг', 'ну'])
    tail = r.choice(['!', '?', ', пожалуйста', ', ладно?', ', сейчас', ', если можно', '…', ', как обычно'])
    return f'{prefix}, {s}{tail}', y


def file_answer(name, mb, days):
    n = name.lower()
    if n.endswith(('.exe', '.msi', '.apk')):
        return 'Спросить'
    if any(x in n for x in ('(1)', '(2)', 'копия')):
        return 'Удалить'
    if any(x in n for x in ('чек', 'квитанц', 'счёт', 'invoice')):
        return 'Чеки'
    if n.startswith(('снимок экрана', 'screenshot')):
        return 'Удалить' if days > 7 else 'Скрины'
    if days > 180:
        return 'Архив'
    if n.endswith(('.mp4', '.mov', '.mkv')):
        return 'Телеграм' if mb < 50 else 'Монтаж'
    return 'Работа' if 'договор' in n else 'Читать'


def files(r, train):
    def row(pattern, mb, days, held=False):
        known, fresh = ('лес', 'двор', 'план', 'ночь'), ('утро', 'река', 'дом', 'сад', 'май', 'кино')
        stem = 'вечер' if held else r.choice(known if train else fresh)
        name = pattern.replace('*', stem)
        return f'{name} | {mb} МБ | {days} дн.', file_answer(name, mb, days)
    def sample(i):
        pick = r.choice
        days = r.randint(1, 180)
        mb = r.randint(1, 35)
        video = '*.'+pick(['mp4', 'mov', 'mkv'])
        screen = pick(['Screenshot ', 'Снимок экрана '])+'*.png'
        p = [pick(['*', '* (1)', 'чек *'])+pick(['.exe', '.apk', '.msi']),
             pick(['чек ', 'договор ', ''])+'* '+pick(['копия', '(1)', '(2)'])+'.pdf',
             pick(['чек ', 'invoice ', 'счёт ', 'квитанция '])+'*.jpg', screen, screen,
             pick([video, 'договор *.pdf', '*.docx']), video, video, 'договор *.docx', '*.pdf'][i]
        if i in (0, 1, 2):
            days = pick([days, r.randint(181, 500)])
        elif i in (3, 4):
            days = pick([6, 7, 8, 9, r.randint(1, 400), r.randint(0, 7)])
        elif i == 5:
            days = pick([181, r.randint(182, 500)])
        elif i in (6, 7):
            mb = pick([49, 50, r.randint(1, 100)])
        else:
            days = pick([days, 180])
        return row(p, mb, days, train)
    if train:
        # Соседние целые значения по обе стороны каждого порога.
        rows = [('Screenshot *.png', 2, d) for d in (7, 8)]
        rows += [('Снимок экрана *.png', 4, d) for d in (3, 270)]
        rows += [('*.pdf', 3, d) for d in (180, 181)]
        rows += [('*.mp4', m, 6) for m in (49, 50)]
        rows += [(p, 49 if p == '*.mov' else 5, 210) for p in ('* (1).exe', '*.msi', 'чек *.apk', 'чек *.pdf',
                                      'квитанция *.png', 'invoice *.jpg', 'счёт *.pdf',
                                      'договор *.pdf', '*.mov')]
        rows += [(p, 2, 4 if p == '*.epub' else 10) for p in ('чек * (1).pdf', '* (2).png', '* копия.mp4',
                                     'договор *.pdf', 'договор *.docx', '*.docx', '*.epub')]
        rows += [('*.'+ext, m, 15) for ext in ('mov', 'mkv') for m in (10, 120)]
        rows += [('*.mp4', 95, 220), ('* копия.mkv', 90, 2)]
        return [row(*x) for x in rows] + [sample(i) for i in range(10)]
    return sample(r.randrange(10))


def dataset(subject, owner, seed=None, count=60):
    r = random.Random(owner if seed is None else seed)
    def draw():
        return language(owner, r, seed is None) if subject == 'slova' else files(r, seed is None)
    if seed is not None:
        return [draw() for _ in range(count)]
    return draw()
