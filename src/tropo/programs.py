"""Поиск приложений в местном каталоге AppStream."""

import gzip
import re
import xml.etree.ElementTree as ET
import zlib
from dataclasses import dataclass
from pathlib import Path

from .base import sh

CATALOG = Path("/usr/share/swcatalog/xml")
LANG = "{http://www.w3.org/XML/1998/namespace}lang"
PACKAGE = re.compile(r"[a-z0-9][a-z0-9@._+-]{0,80}")
_SKIP = {"поставь", "поставить", "установи", "установить", "install", "мне", "пожалуйста",
         "программу", "программа", "программку", "приложение", "пакет", "для", "чтобы"}
_END = re.compile(r"(?:ировать|овать|ать|ить|ения|ами|ого|ой|ая|ое|ый|ые|ов|ом|ам|ах|ия|ие|ую|[ауеыояиюь])$")
_ALIASES = {
    "монтаж": ("монтир", "видеомонтаж", "видеоредактор", "video editor", "video editing", "videoeditor"),
    "рисован": ("рисовать", "drawing", "painting", "paint", "растровый редактор"),
    "музык": ("аудиоплеер", "музыкальный проигрыватель", "music player", "audio player", "musicplayer"),
    "браузер": ("web browser",),
}
# Как люди называют программы по-русски. В каталоге этих слов нет.
_SAME = {
    "телеграм": "telegram-desktop", "телеграмм": "telegram-desktop", "телега": "telegram-desktop", "телегу": "telegram-desktop",
    "дискорд": "discord", "фаерфокс": "firefox", "файрфокс": "firefox", "мозила": "firefox", "мозилу": "firefox",
    "хромиум": "chromium", "влс": "vlc", "обс": "obs-studio", "obs": "obs-studio", "спотифай": "spotify-launcher",
    "spotify": "spotify-launcher", "блендер": "blender", "гимп": "gimp", "крита": "krita", "криту": "krita",
    "кденлайв": "kdenlive", "стим": "steam", "steam": "steam",
    "либреофис": "libreoffice-fresh", "libreoffice": "libreoffice-fresh", "тандерберд": "thunderbird",
}
# Самой программы в репозиториях Arch нет, но есть чем заменить. Только показываем, выбирает человек.
_OFFICE, _BROWSER, _PHOTO = ("libreoffice-fresh",), ("chromium", "firefox"), ("gimp", "krita")
_NEAR = {
    "офис": _OFFICE, "ворд": _OFFICE, "эксель": _OFFICE, "word": _OFFICE, "excel": _OFFICE, "office": _OFFICE,
    "хром": _BROWSER, "гугл хром": _BROWSER, "chrome": _BROWSER, "google chrome": _BROWSER,
    "яндекс браузер": _BROWSER, "яндекс": _BROWSER, "фотошоп": _PHOTO, "photoshop": _PHOTO,
    "майнкрафт": ("prismlauncher",), "minecraft": ("prismlauncher",),
}
# При прочих равных сначала то, что знают и хвалят, а не первое по алфавиту.
_GOOD = {"ark", "audacity", "blender", "calibre", "chromium", "elisa", "firefox", "gimp", "gnome-clocks", "haruna", "inkscape",
         "kate", "kcalc", "kdenlive", "keepassxc", "krita", "libreoffice-fresh", "obs-studio", "okular", "qbittorrent",
         "shotcut", "skanpage", "spectacle", "telegram-desktop", "thunderbird", "vlc"}


def _order(hit):
    return hit.rank != 0, hit.rank == 4, hit.package not in _GOOD, hit.rank, hit.package


def _stem(word):
    if not re.fullmatch("[а-я]{4,}", word):
        return word
    stem = _END.sub("", word)
    if stem == "рис":
        return "рисован"
    return "монтаж" if stem == "монт" else stem


def _plain(text):
    text = re.sub(r"<[^>]*>|(?:[a-z]+://|www\.)\S+|[*~`\[\]]", " ", text, flags=re.I)
    return " ".join(text.split())


@dataclass(frozen=True)
class Program:
    package: str
    name: str
    summary: str
    rank: int

    def line(self):
        same = self.package.casefold() == self.name.casefold()          # «vlc — VLC — …» читается как заикание
        return " — ".join((self.package, *(() if same else (self.name,)), self.summary))


def _fields(component, tag):
    values = []
    for node in component.findall(tag):
        lang = node.get(LANG, 'en')[:2]
        if lang not in ('en', 'ru'):
            continue
        pieces = (part.text for part in node.iter() if part.text and part.get(LANG, lang)[:2] in ('en', 'ru'))
        if text := ' '.join(pieces).strip():
            values.append((lang != 'ru', text))
    return [text for _, text in sorted(values)]


def _match(component, query, patterns, packages, near):
    if component.get('type', 'desktop-application') not in ('desktop-application', 'desktop', 'console-application'):
        return
    package = (component.findtext('pkgname') or '').strip()
    if package not in packages or not PACKAGE.fullmatch(package):
        return
    names = _fields(component, 'name') or [package]
    titles = [package, *(name.casefold() for name in names)]
    summaries = _fields(component, 'summary')
    descriptions = _fields(component, 'description')
    fields = [' '.join(titles), ' '.join(summaries), ' '.join(_fields(component, 'keywords')), ' '.join(descriptions)]
    if near:
        if package not in near:
            return
        rank = 1
    elif query in titles:
        rank = 0
    else:
        rank = 1
        for pattern in patterns:
            for index, field in enumerate(fields, 1):
                if pattern.search(field):
                    rank = max(rank, index)
                    break
            else:
                return
    summary = (summaries or descriptions or [''])[0]
    return Program(package, _plain(names[0])[:70], _plain(summary)[:140], rank)


def _patterns(words):
    stems = {_stem(word) for word in words}
    if 'музык' in stems:
        stems.discard('слуш')
    if 'монтаж' in stems:
        stems.discard('виде')
    for stem in stems:
        variants = [stem, *_ALIASES.get(stem, ())]
        terms = [re.escape(v) + (r'\b' if v.isascii() else '') for v in variants]
        yield re.compile(r'(?<!\w)(?:' + '|'.join(terms) + ')', re.I)


def _keep(best, hit):
    if hit.package in best and best[hit.package].rank <= hit.rank:
        return
    best[hit.package] = hit
    if len(best) > 5:
        del best[max(best, key=lambda name: _order(best[name]))]


def windowed(package: str) -> bool:
    """Программа с окном из официального хранилища: есть в каталоге и лежит в core или extra."""
    repos = sh('pacman', '-Sl', 'core', 'extra', errors=False)
    if not repos.ok or not any(line.split()[1:2] == [package] for line in repos.out.splitlines()):
        return False
    for path in sorted(CATALOG.glob('*.xml.gz')):
        try:
            with gzip.open(path) as stream:
                for _, node in ET.iterparse(stream):
                    if node.tag != 'component':
                        continue
                    if (node.get('type') in ('desktop-application', 'desktop')
                            and (node.findtext('pkgname') or '').strip() == package):
                        return True
                    node.clear()
        except (OSError, EOFError, ET.ParseError, zlib.error, LookupError, ValueError):
            continue
    return False


def search(text: str) -> list[Program] | None:
    """None означает, что каталог или база пакетов недоступны."""
    words = [w for w in re.findall(r"[\w@.+-]+", text.casefold()) if w not in _SKIP]
    if not words:
        return []
    query = ' '.join(words)
    near = _NEAR.get(query, ())
    known = query in _SAME
    if known:
        query = _SAME[query]
        words = [query]
    patterns = list(_patterns(words))
    files = sorted(CATALOG.glob('*.xml.gz'))
    if not files:
        return None
    repos = sh('pacman', '-Sl', errors=False)
    if not repos.ok:
        return None
    packages = {parts[1] for line in repos.out.splitlines() if len(parts := line.split()) >= 2
                and parts[0] in {'core', 'extra', 'multilib'}}
    if known and query not in packages:
        return []                                   # похожие по описанию тут только запутают
    best = {}
    valid = False
    for path in files:
        hits = {}
        try:
            with gzip.open(path) as stream:
                events = ET.iterparse(stream, events=('start', 'end'))
                _, root = next(events)
                if root.tag != 'components':
                    continue
                for event, node in events:
                    if event == 'end' and node.tag == 'component':
                        hit = _match(node, query, patterns, packages, near)
                        if hit:
                            _keep(hits, hit)
                        root.clear()
        except (OSError, EOFError, ET.ParseError, zlib.error, LookupError, ValueError):
            continue
        valid = True
        for hit in hits.values():
            _keep(best, hit)
    if not valid:
        return None
    if query in packages and PACKAGE.fullmatch(query):
        best.setdefault(query, Program(query, query, 'Пакет Arch', 0))
    for package in near:
        if package in packages:
            best.setdefault(package, Program(package, package, 'Пакет Arch', 1))
    return sorted(best.values(), key=_order)[:5]
