"""Программа знает признаки задачи, но получает ответы только из поправок."""
import collections
import re


def words(s):
    return re.findall(r'\w+', s.lower())


def learn_words(rows):
    # Словарь из коротких фраз, затем исключения и порядок по ошибкам.
    single = {s: a for s, a in rows if len(words(s)) == 1}
    pairs = {s: a for s, a in rows if len(words(s)) == 2}
    negative = collections.Counter(a for s, a in pairs.items() if s.startswith('не '))
    default = negative.most_common(1)[0][0] if negative else 'none'
    special = {s: a for s, a in pairs.items() if not s.startswith('не ')}

    def predict(s, last):
        ts = words(s)
        for key, a in special.items():
            if ' '+key+' ' in ' '+' '.join(ts)+' ':
                return a
        hits = [single[t] for i, t in enumerate(ts) if t in single and (not i or ts[i-1] != 'не')]
        return hits[-1 if last else 0] if hits else default
    last = max([False, True], key=lambda mode: sum(predict(s, mode) == a for s, a in rows))
    order = 'последнее' if last else 'первое'
    lines = [f'Сначала особые пары. Иначе бери {order} слово из словаря без «не» перед ним. Нет такого → {default}.']
    lines += [f'{s} → {a}' for s, a in (special | single).items()]
    return '\n'.join(lines), lambda s: predict(s, last)


def features(s):
    name, size, age = s.lower().split(' | ')
    ext = '.'+name.rsplit('.', 1)[-1]
    tags = set()
    signs = {'дубль': ('(1)', '(2)', 'копия'), 'оплата': ('чек', 'счёт', 'invoice', 'квитанция'), 'договор': ('договор',)}
    for tag, tokens in signs.items():
        if any(t in name for t in tokens):
            tags.add(tag)
    if ext in ('.apk', '.exe', '.msi'):
        tags.add('установщик')
    if ext in ('.mp4', '.mov', '.mkv'):
        tags.add('видео')
    if name.startswith(('снимок экрана', 'screenshot')):
        tags.add('скрин')
    return tags, int(size.split()[0]), int(age.split()[0])


def learn_files(rows):
    data = [(features(s), a) for s, a in rows]
    # Жадно берём самое частое однозначное условие. Пороги только между соседями.
    candidates = [(t, 0, 0, '') for t in sorted(set.union(*(x[0] for x, _ in data)))]
    for tag in ('скрин', 'видео', ''):
        for j in (1, 2):
            values = {x[j] for x, _ in data if not tag or tag in x[0]}
            for v in sorted(values):
                if v+1 in values:
                    candidates.extend([(tag, j, v, op) for op in ('>', '≤')])

    def match(x, c):
        t, j, v, op = c
        return (not t or t in x[0]) and (not j or (x[j] > v if op == '>' else x[j] <= v))

    def describe(c):
        t, j, v, op = c
        return t if not j else f'{t} {("", "МБ", "дни")[j]}{op}{v}'.strip()

    rules = []
    lines = ['Первое совпадение. Установщик = exe/apk/msi, дубль = (1)/(2)/копия, оплата = чек/счёт/invoice/квитанция. '
             'Видео = mp4/mov/mkv, скрин = Screenshot/Снимок экрана.']
    while len({a for x, a in data}) > 1:
        best = 0
        for c in candidates:
            found = [a for x, a in data if match(x, c)]
            if len(found) > best and len(set(found)) == 1:
                best, cond, label = len(found), c, found[0]
        if not best:
            break
        line = describe(cond)+' → '+label
        if len('\n'.join([*lines, line]).encode()) > 950:
            break
        lines.append(line)
        rules.append((cond, label))
        data = [(x, a) for x, a in data if not match(x, cond)]
    default = collections.Counter(a for x, a in data).most_common(1)[0][0]
    lines.append('Иначе → '+default)

    def predict(s):
        x = features(s)
        return next((a for c, a in rules if match(x, c)), default)
    return '\n'.join(lines), predict


def examples(rows):
    chosen = []
    seen = collections.Counter()
    pending = list(map(tuple, rows))
    while pending:
        s, a = min(pending, key=lambda p: (seen[p[1]], len(p[0])))
        pending.remove((s, a))
        line = s+' → '+a
        if len('\n'.join([*chosen, line]).encode()) <= 1024:
            chosen.append(line)
            seen[a] += 1
    return '\n'.join(chosen)
