"""Названия программ после распознавания голоса: «поставь фаерфакс» становится «поставь Firefox».

Меняет только имя и только там, где есть команда. Удаление строже: нужно точное совпадение, иначе снесли бы не то.
"""
import re
from functools import lru_cache

NAMES = {
    "Steam": ("стим",), "Telegram": ("телеграм", "телеграмм"), "Discord": ("дискорд",),
    "Firefox": ("файрфокс", "фаерфокс", "файерфокс", "мозилла файрфокс"), "Chrome": ("хром", "гугл хром"),
    "VLC": ("ви эл си", "ви эль си", "вэ эл си"), "OBS": ("о бэ эс", "о би эс", "обс", "обээс студио"),
    "GIMP": ("гимп", "гимб"), "LibreOffice": ("либре офис", "либра офис"), "Krita": ("крита",), "Blender": ("блендер",),
    "Audacity": ("аудасити", "одасити", "аудэсити"), "Kdenlive": ("кденлайв", "кей ден лайв", "кденлив", "кденайв"),
    "Thunderbird": ("тандерберд", "сандерберд", "тандербёрд"), "qBittorrent": ("кубитторрент", "кью бит торрент"),
    "Spotify": ("спотифай", "спотифи"), "Zoom": ("зум",), "Viber": ("вайбер", "вибер"),
    "WhatsApp": ("ватсап", "вацап", "вотсап", "ватсапп"), "Wi-Fi": ("вай фай", "ви фи", "вайфи"),
    "Bluetooth": ("блютуз", "блютус", "блю тус"), "Inkscape": ("инкскейп", "инскейп", "инкскип"),
    "Chromium": ("хромиум", "кромиум"), "Skype": ("скайп",), "Signal": ("сигнал",), "Slack": ("слэк", "слак"),
    "Element": ("элемент",), "Teams": ("тимс", "майкрософт тимс"), "Brave": ("брейв",), "Opera": ("опера",),
    "Vivaldi": ("вивальди",), "Edge": ("эдж", "майкрософт эдж"), "Tor Browser": ("тор браузер",),
    "Яндекс Браузер": ("яндекс браузер",),
    "Visual Studio Code": ("ви эс код", "вэ эс код", "вижуал студио код", "vs code"), "PyCharm": ("пайчарм",),
    "IntelliJ IDEA": ("интеллиджей идея", "интелиджей айдиа"), "Sublime Text": ("саблайм текст",),
    "Notepad++": ("ноутпад плюс плюс", "нотепад плюс плюс"), "Vim": ("вим",), "Emacs": ("имакс", "эмакс"),
    "VirtualBox": ("виртуал бокс", "вирчуал бокс"), "Docker": ("докер",), "FileZilla": ("файлзилла",),
    "KeePassXC": ("кипасс икс си", "ки пас икс це"), "Bitwarden": ("битварден", "битворден"),
    "AnyDesk": ("энидеск", "анидеск"), "TeamViewer": ("тим вьювер", "тим вьюер"), "7-Zip": ("семь зип", "севен зип"),
    "WinRAR": ("винрар",), "OnlyOffice": ("онли офис",), "Word": ("ворд", "майкрософт ворд"),
    "Excel": ("эксель", "иксель"), "PowerPoint": ("пауэр пойнт", "повер поинт"), "Photoshop": ("фотошоп",),
    "Illustrator": ("иллюстратор",), "Figma": ("фигма",), "DaVinci Resolve": ("давинчи резолв",), "Shotcut": ("шоткат",),
    "HandBrake": ("хэндбрейк",), "Lutris": ("лутрис",), "Wine": ("вайн",),
}
_WORD = re.compile(r"\w+\+*")
_JOIN = re.compile(r'[ \t\u2010\u2011\u2013-]*')
_DELETE = [
    'удали', 'удалить', 'удаляй', 'снеси', 'снести', 'сотри', 'стереть', 'убери', 'убрать', 'деинсталлируй',
    'деинсталлировать'
]
_ACTION = [
    'поставь', 'установить', 'установи', 'поставить', 'переустанови', 'переустановить', 'обнови', 'обновить',
    'открой', 'открыть', 'закрой', 'закрыть', 'запускай', 'запусти', 'запустить', 'перезапусти', 'перезапустить',
    'скачай', 'скачать', 'найди', 'найти', 'покажи', 'показать', 'включи', 'включить', 'выключи', 'выключить',
    'отключи', 'отключить', 'подключи', 'подключить', 'подключись', 'подключиться', 'настрой', 'настроить',
    'проверь', 'проверить', 'почини', 'исправь', 'верни', 'вернуть', 'откати', 'останови', 'остановить', 'загрузи',
    'загрузить', 'добавь', 'добавить', 'активируй', 'обновляй', 'перейди', 'работает', 'перезагрузи', 'обновление',
    'настройки', 'восстанови', 'разверни', 'сверни', 'заверши', 'переключись', 'запускается', 'открывается',
    'сломался', 'пропал', 'нет', 'нужен', 'нужна', 'нужно', 'хочу', 'поставим', 'ставь', 'выключай', 'включай'
]
_VERBS = set(_ACTION + _DELETE)
_PREFIX = sorted(_VERBS, key=len, reverse=True)
_SKIP = {
    'мне', 'пожалуйста', 'программу', 'приложение', 'пакет', 'браузер', 'клиент', 'игру', 'плеер', 'сеть', 'мой',
    'на', 'по', 'к', 'ко', 'в', 'из', 'для', 'через', 'у', 'с', 'со'
}
_AFTER = _SKIP | {'и', 'или', 'сейчас', 'потом', 'заново'}
_STOP = {
    'стимул', 'стимула', 'стимулы', 'стимулом', 'стимулу', 'ведро', 'ведра', 'критика', 'критику', 'критики',
    'офис', 'офиса', 'офисе', 'дискотека', 'дискотеку'
}
# Телеграмма от бабушки это не программа: без команды рядом не трогаем.
_PAPER = {'телеграмма', 'телеграмму', 'телеграммы', 'телеграмме', 'телеграммой'}
_COMMON = {'Signal', 'Element', 'Opera', 'Zoom', 'Blender', 'Chrome', 'Krita', 'Illustrator'}
_STATUS = {'работает', 'запускается', 'открывается', 'тормозит', 'завис', 'пропал', 'вылетает'}
_SOUND = str.maketrans('ёэыеозбвгдж', 'ииииаспфктш', 'ьъ')


def _sound(s):
    return re.sub(r'(.)\1+', r'\1', s.translate(_SOUND))


def _forms(s):
    yield s
    if not re.fullmatch('[а-яё]{3,}', s):
        return
    if s.endswith('а'):
        endings = 'у ы е ой'
        s = s[:-1]
    elif s.endswith('й'):
        endings = 'я ю е ем'
        s = s[:-1]
    elif s[-1] in 'еиоуыэюя':
        return
    else:
        endings = 'а у е ом ы'
    for end in endings.split():
        yield s + end


@lru_cache(maxsize=4)
def _index(items):
    exact, sounds, near = {}, {}, {}
    for name, variants in items:
        for alias in (name, *variants):
            key = ''.join(_WORD.findall(alias.lower()))
            for form in _forms(key):
                exact.setdefault(form, set()).add(name)
            code = _sound(key)
            sounds.setdefault(code, set()).add(name)
            if len(code) >= 3:
                near.setdefault(len(code), set()).add((code, name))
    return exact, sounds, near


def _neighbors(code, near, strict=False):
    # Одна вставка, потеря или замена звука.
    choices = set()
    n = len(code)
    for size in (n - 1, n, n + 1):
        for other, name in near.get(size, ()):
            if not strict and other[0] != code[0]:
                continue
            a, b = (code, other) if n <= size else (other, code)
            i = 0
            while i < len(a) and a[i] == b[i]:
                i += 1
            # При замене пропускаем букву в обеих строках.
            if a[i + (n == size):] == b[i+1:]:
                choices.add(name)
    return choices


def _match(s, tables, active, danger):
    exact, sounds, near = tables
    if s in exact:
        if not active and (s in _PAPER or (exact[s] & _COMMON and re.search('[а-я]', s))):
            return 0, ()
        if danger:
            code = _sound(s)
            if (sounds.get(code, set()) | _neighbors(code, near, strict=True)) - exact[s]:
                return 0, ()
        return 4, exact[s]
    if not active or danger:
        return 0, ()
    code = _sound(s)
    if len(code) < 3:
        return 0, ()
    if code in sounds:
        return 3, sounds[code]
    if len(code) < 6:
        return 0, ()
    choices = _neighbors(code, near)
    if not choices and len(code) >= 7 and code[0] == 'ф':
        # Начальное «в» или звук от конца предыдущего слова.
        choices.update(sounds.get(code[1:], ()))
        if code[1] == 'и':
            choices.update(sounds.get(code[2:], ()))
    return 2, choices


def fix(text: str, names: dict[str, tuple[str, ...]] = NAMES) -> str:
    """Для длинного текста вне режима команд сохраняем исходную строку."""
    if not text or len(text) > 500 or not names:
        return text
    tables = _index(tuple((k, tuple(v)) for k, v in names.items()))
    tokens = list(_WORD.finditer(text))
    if len(tokens) > 64:
        return text
    words = [m[0].lower() for m in tokens]
    edits = []
    active = danger = False
    i = 0
    while i < len(tokens):
        w = words[i]
        if i and re.search('[.!?;\n]', text[tokens[i-1].end():tokens[i].start()]):
            active = danger = False
        if w in _VERBS:
            active, danger = True, w in _DELETE
            i += 1
            continue
        start = tokens[i].start()
        # Граница глагола может пройти посередине слова «удалите».
        prefix = next((v for v in _PREFIX if w.startswith(v) and len(w) > len(v)), '')
        if prefix:
            active, danger = True, prefix in _DELETE
        best = None
        key = ''
        for j in range(i, min(len(words), i+5)):
            if j > i and (not _JOIN.fullmatch(text[tokens[j-1].end():tokens[j].start()])
                          or words[j] in _VERBS):
                break
            key += words[j][len(prefix) if j == i else 0:]
            if key in _STOP or len(key) > 32:
                break
            if j > i and best and words[j] in {'и', 'у', 'а', 'с', 'в', 'на'}:
                break
            right = words[j+1:j+3]
            if right and re.search(r'[.!?;]', text[tokens[j].end():tokens[j+1].start()]):
                right = []
            status = bool(right and right[0] in _STATUS)
            if len(right) == 2 and right[0] == 'не':
                status = right[1] in _STATUS
            score, hits = _match(key, tables, active or status, danger)
            if hits and hits & _COMMON and right and not status and right[0] not in _AFTER:
                continue
            if j > i and w in _SKIP and words[i+1] in tables[0] and score < 4:
                break
            if hits and (not best or score >= best[0]):
                best = score, hits, j
        if best and len(best[1]) == 1:
            _, hits, i = best
            value = next(iter(hits))
            if prefix:
                value = text[start:start+len(prefix)] + ' ' + value
            edits.append((start, tokens[i].end(), value))
        elif (prefix and w == prefix + 'те') or (active and w in _SKIP):
            i += 1
            continue
        active = active and (w == 'и' or (best is not None and words[i+1:i+2] == ['и']))
        i += 1
    for start, end, value in reversed(edits):
        text = text[:start] + value + text[end:]
    return text
