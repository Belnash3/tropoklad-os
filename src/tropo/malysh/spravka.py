"""Местная справка о Тропоклад OS: ответы лежат в системе, ни ключ, ни сеть не нужны.

Ищем статью по словам вопроса: терпим опечатки, другую раскладку и разговорные слова (spravka_slova.json).
Как об этом спрашивают люди, лежит в spravka_frazy.json: статья тем ближе, чем чаще слово вопроса встречается в её фразах.
Точный вопрос из справки отвечает сам. Похожие статьи отдаём нейросети, а без неё показываем человеку на выбор.
"""
import json
import math
import re
from functools import cache
from pathlib import Path

HERE = Path(__file__).parent
ASKS = re.compile(r"\?|\b(?:как\w*|где|куда|откуда|почему|зачем|что|чем|можно|можешь|нельзя|сколько|кто|нужно ли|надо ли)\b",
                  re.IGNORECASE)
WORD = re.compile(r"[а-я]+|[a-z\[\];',.]+|[0-9]+")
WIFI = re.compile(r"\b(?:wi[\s-]*fi|вай[\s-]+фа[йи][а-я]*)\b")
EN, RU = "qwertyuiop[]asdfghjkl;'zxcvbnm,.", "йцукенгшщзхъфывапролджэячсмитьбю"
LAYOUT = str.maketrans(EN + RU, RU + EN)


def _near(a: str, b: str) -> bool:
    """Одна буква лишняя, пропущена, не та или две соседние переставлены."""
    if len(a) < len(b):
        a, b = b, a
    if len(a) - len(b) > 1:
        return False
    i = 0
    while i < len(b) and a[i] == b[i]:
        i += 1
    if len(a) > len(b):
        return a[i + 1:] == b[i:]
    return a[i + 1:] == b[i + 1:] or (a[i:i + 2] == b[i:i + 2][::-1] and a[i + 2:] == b[i + 2:])


def _grams(word: str) -> set[str]:
    word = f"^{word}$"
    return {word[i:i + 3] for i in range(len(word) - 2)}


class Book:
    def __init__(self, rows: list[dict], words: dict, phrases: dict[str, list[str]] | None = None):
        self.stop, self.ends, self.keep = set(words["stop"].split()), words["ends"].split(), set(words["keep"].split())
        self.phrases = [(re.compile(rf"\b(?:{many})\b"), one) for one, many in words["phrases"].items()]
        groups = [group.split() for group in words["same"]]
        self.forms = {self.stem(w): self.stem(group[0]) for group in groups for w in group}
        self.answers = {row["id"]: row for row in rows}
        self.docs, self.exact, count = [], {}, {}
        for row in rows:
            often = {}
            asked = [self._field(q) for q in row["voprosy"]]
            for field in asked + [self._field(q) for q in (phrases or {}).get(row["id"], ())]:
                for word in field:
                    often[word] = often.get(word, 0) + 1
            for word in often:
                count[word] = count.get(word, 0) + 1
            for question in asked:             # на один и тот же вопрос две статьи: сами не отвечаем
                self.exact[question] = None if self.exact.get(question, row["id"]) != row["id"] else row["id"]
            self.docs.append((row["id"], often))
        self.weight = {word: int(100 * math.log(1 + len(rows) / n)) for word, n in count.items()}
        self.forms = {form: word for form, word in self.forms.items() if word in count}
        self.grams = {}
        for form in self.forms:
            pieces = _grams(form)
            for piece in pieces:
                self.grams.setdefault(piece, []).append((form, len(pieces)))

    def stem(self, word: str) -> str:
        if word not in self.keep and len(word) > 3 and "а" <= word[-1] <= "я":
            for end in self.ends:
                if len(word) >= len(end) + 3 and word.endswith(end):
                    return word[:-len(end)]
        return word

    def _tokens(self, text: str):
        text = WIFI.sub("wifi", text.casefold().replace("ё", "е"))
        for pattern, one in self.phrases:
            text = pattern.sub(one, text)
        for part in WORD.findall(text):
            word = part.strip("[];',.")
            if len(word) >= 2 and word not in self.stop:
                yield word, part

    def _field(self, text: str) -> frozenset[str]:
        return frozenset(self.forms.setdefault(key, key) for key in (self.stem(word) for word, _ in self._tokens(text)))

    def _match(self, word: str, raw: str) -> dict[str, int]:
        """На какие слова справки похоже это слово и насколько, из ста."""
        key, other = self.stem(word), raw.translate(LAYOUT)
        if key in self.forms:
            return {self.forms[key]: 100}
        if other in self.stop:
            return {}
        other = self.stem(other)
        if other in self.forms:
            return {self.forms[other]: 100}
        found = {}
        for one in (key, other):
            if not 3 <= len(one) <= 40:
                continue
            pieces, hits = _grams(one), {}
            for piece in pieces:
                for item in self.grams.get(piece, ()):
                    hits[item] = hits.get(item, 0) + 1
            for (form, size), n in hits.items():
                like = 200 * n // (len(pieces) + size)
                if like < 65 and max(len(one), len(form)) >= 4 and len(form) >= 3 and one[0] == form[0] and _near(one, form):
                    like = 65
                if like >= 65:
                    found[self.forms[form]] = max(found.get(self.forms[form], 0), like)
        best = max(found.values(), default=0)
        return {w: n for w, n in found.items() if n >= best - 7}

    def search(self, text: str, limit: int = 5) -> list[dict]:
        weights = {}
        for word, raw in dict.fromkeys(self._tokens(text[:400])):
            for known, like in self._match(word, raw).items():
                weights[known] = max(weights.get(known, 0), like * self.weight[known])
        if not weights.keys() - {"не", "нет", "без"}:
            return []

        found = []
        for name, often in self.docs:
            # Второе и третье повторение слова во фразах уже почти ничего не добавляют.
            if value := sum(n * often[word] // (often[word] + 2) for word, n in weights.items() if word in often):
                found.append((-value, len(found), name))
        return [self.answers[name] for _, _, name in sorted(found)[:limit]]

    def answer(self, text: str) -> str | None:
        name = self.exact.get(self._plain(text)) if len(text) <= 200 else None
        return self.answers[name]["otvet"] if name else None

    def _plain(self, text: str) -> frozenset[str]:
        words = [self.stem(word) for word, _ in self._tokens(text)]
        return frozenset(self.forms.get(word, word) for word in words)


@cache
def book() -> Book:
    return Book(*(json.loads((HERE / f"spravka{part}.json").read_text(encoding="utf-8")) for part in ("", "_slova", "_frazy")))


def asks(text: str) -> bool:
    """Похоже на вопрос. С просьбой сделать справка не поможет."""
    return bool(ASKS.search(text))
