"""Сходство с примерами простых просьб. Для подтверждения сохраняем только имя из словаря."""

import json
import re
import time
from functools import cache, lru_cache
from pathlib import Path


@cache
def catalog(file='live.json'):
    return json.loads(Path(__file__).with_name(file).read_text(encoding='utf-8'))


def confirm(key):
    from . import desk
    if key == 'undo':  # У отмены свой вопрос с описанием изменения и проверкой прав.
        return desk.do([('undo', {})], '')
    desk._store('pending.json', {'local': key, 'until': time.time() + desk.PATIENCE})
    return desk.Result(catalog()[key]['ask'], ask=True)


def accept(key):
    from . import desk
    if not isinstance(key, str) or key not in catalog():
        from ..actions import UPDATE
        return desk.Result(UPDATE, False)
    return desk.do([tuple(catalog()[key]['call'])], '')


@cache
def vocabulary():
    text = ' '.join(p for row in catalog().values() for p in row['examples'])
    text += ' ' + ' '.join(matrix()[0]) + ' ' + ' '.join(matrix()[1])
    return set(re.findall('[а-я]+', text.lower().replace('ё', 'е'))) | set(' '.join(catalog('subjects.json')).split())


@lru_cache(2048)
def correct(w):
    if len(w) < 5 or w in vocabulary():
        return w
    hits = set()
    for i in range(len(w) + 1):
        a, b = w[:i], w[i:]
        edits = [a + b[1:], a + b[:2][::-1] + b[2:]]
        edits.extend(a + c + tail for c in 'абвгдежзийклмнопрстуфхцчшщъыьэюя' for tail in (b, b[1:]))
        hits.update(vocabulary().intersection(edits))
    return hits.pop() if len(hits) == 1 else w


def words(text):
    return re.findall('[а-я]+', re.sub(r'\b(?:дружок|дружище|слышь|будь добра?|пожалуйста|сынок|тропо|малыш)\b', '', text))


@cache
def index():
    result = {}
    for key, row in catalog().items():
        if key in ('nelzya', 'reminders_cancel'):
            continue
        samples = [set(words(p.lower().replace('ё', 'е'))) - FILLERS for p in row['examples']]
        # В длинных примерах встречаются посторонние слова из предыстории просьбы.
        known = set().union(*(sample for sample in samples if len(sample) <= 5))
        result[key] = known, samples
    return result


MORE = re.compile(r'\b(?:потом|затем|заодно|а еще)\b|\bи (?!(?:все )?(?:тайм|напом|отсчет))\w+|[,;] *(?:открой|включи|проверь) ')
DENY = re.compile(r'\b(?:не|ни|если|вчера|у меня игра|вроде|походу|или|уже|тоже|только|некоторые|был[аио]?|вернулся|зависла)\b')
COMMAND = r'\b(?:открой|включи|выключи|поставь|сделай|проверь|покажи|удали|отмени|верни|перейди|дай|запусти|сними)\b'
CANCEL = re.compile(r'\b(?:отмени|сними|убери|удали|сотри|сбрось|очисти|отключи|выключи|обнули|останови|отменяй|снеси|погаси)\b')
ALL = re.compile(r'\b(?:все|весь (?:мой )?список)\b')
PLURAL = re.compile(r'\b(?:напоминания|напоминаний|напоминалки|напоминалок|таймеры|таймеров|отсчеты|отсчетов)\b')
REMAINDER = re.compile(rf'{CANCEL.pattern}|{PLURAL.pattern}|все|весь|список|из|и|с|мне|мои|мой|моих|разом|сразу|полностью')


@cache
def matrix():
    data = catalog('pairs.json')
    verbs = {v: i for i, group in enumerate(data['verbs']) for v in group.split()}
    rows = {}
    for names, row in data['rows'].items():
        cells = row.split()
        for name in names.split('|'):
            for item in data['media'].split() if '#' in name else ('',):
                rows[name.replace('#', item)] = cells
    return verbs, rows, set(data['skip'].split())


def pair(low, exact=True):
    # Пустой список запрещает догадку по похожести. None оставляет слово другим правилам.
    if not re.fullmatch('[а-я ,!«»-]{1,110}', low):
        return None
    verbs, rows, skip = matrix()
    core = [w for w in words(low) if w not in skip]
    actions = [verbs[w] for w in core if w in verbs]
    if len(actions) != 1:
        return None
    row = rows.get(' '.join(w for w in core if w not in verbs))
    if not row:
        return None
    cell = row[actions[0]]
    if cell == '-':
        return []
    said = [w for w in re.findall('[а-я]+', low) if w not in skip]        # опечатку переспрашиваем
    direct = exact and said == core and (core[0] in verbs or core[-1] in verbs)
    if not direct or cell.startswith('?'):
        return [('confirm', {'key': cell.lstrip('?')})]
    return [tuple(catalog()[cell]['call'])]


def parse(low):
    if re.fullmatch(r'(?:звук|громкость) на половину', low):
        return [('volume', {'to': 50})]
    if m := re.fullmatch(r'(?:сделай )?(?:(?:по)?(громче|тише) на |(прибавь|убавь) (?:на )?)([0-9]{1,3}) ?%?', low):
        return [('volume', {'by': int(m[3]) * (-1 if m[1] == 'тише' or m[2] == 'убавь' else 1)})]

    if not re.fullmatch('[а-я ,!-]{1,110}', low) or DENY.search(low) or MORE.search(low):
        return []
    fixed = re.sub('[а-я]{5,}', lambda m: correct(m[0]), low)
    if len(re.findall(COMMAND, fixed)) > 1:
        return []
    return match(fixed, fixed == low)


QUESTION = {'как', 'что', 'почему', 'где', 'когда', 'зачем',
            'можно', 'я', 'он', 'она', 'мы', 'ты', 'они', 'у', 'сколько', 'кто', 'если'}
FILLERS = {'мне', 'давай', 'плиз', 'пж', 'чуть', 'чуток', 'немного', 'малость', 'слегка', 'сейчас', 'сразу'}


def match(low, exact):
    tokens = words(low)
    if not tokens or tokens[0] in QUESTION:
        return []
    if CANCEL.search(low) and PLURAL.search(low):
        if ALL.search(low) and all(REMAINDER.fullmatch(w) for w in tokens):
            return [('confirm', {'key': 'reminders_cancel'})]
        return []
    if (answer := pair(low, exact)) is not None:
        return answer
    request = set(tokens) - FILLERS
    if len(request) < 2:
        return []
    if re.fullmatch(r'(?:(?:перейти|перейди|переключи|открой|покажи) (?:на )?(?:соседний |следующий )?|соседний )'
                    r'(?:рабочий стол|десктоп)(?: слева| перед этим)?', ' '.join(tokens)):
        side = 'previous' if tokens[-1] in ('слева', 'этим') else 'next'
        return [('confirm', {'key': 'desktop_' + side})]
    # Для этих глаголов за пределами таблицы годится только полный пример.
    paired = not request.isdisjoint(matrix()[0])
    scores = []
    for key, (known, samples) in index().items():
        if request not in samples:
            if paired or not request <= known:
                continue
            row = catalog()[key]
            groups = [tuple(row[field].split()) for field in ('roots', 'context') if field in row]
            if not all(any(w.startswith(group) for w in request) for group in groups):
                continue
        score = max(2 * len(request & sample) / (len(request) + len(sample)) for sample in samples)
        if score >= .5:
            scores.append((score, key))
    scores.sort(reverse=True)
    if not scores or (len(scores) > 1 and scores[0][0] - scores[1][0] < .05):
        return []
    _, key = scores[0]
    if exact and low in catalog()[key]['examples'] and key not in ('undo', 'folder_trash'):
        return [tuple(catalog()[key]['call'])]
    return [('confirm', {'key': key})]
