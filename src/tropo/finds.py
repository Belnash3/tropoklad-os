"""Находки: бесплатные нейросети, пробные периоды и раздачи. Приходят готовыми, сама система ничего не ищет.

Лент две: открытая из /etc/tropo/channels.txt и лента клуба по ключу. Формат в docs/FINDS.md.
Забирает их служба под бесправным пользователем, а агент не читает: чужой текст из сети не должен
попадать к тому, кто умеет менять систему.
"""

from __future__ import annotations

import ipaddress
import json
import re
import shlex
import sqlite3
import time
import urllib.request
from contextlib import closing, suppress
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

from .base import ETC, FINDS, STATE, TropoError, write_atomic

DB = FINDS / "finds.db"
WHY = FINDS / "state.json"     # чем кончился последний поход за открытой лентой: ok, offline или none, и когда она отвечала
CHANNELS = ETC / "channels.txt"
KINDS = {"free": "бесплатно", "trial": "пробный период", "giveaway": "раздача", "model": "открытая модель",
         "news": "новость"}
SCHEMA = """create table if not exists finds(
    url text primary key, title text not null, kind text not null, source text not null, ends text not null,
    note text not null, card integer, first real not null, last real not null, checked text not null);"""


def allowed(url: str) -> bool:
    """https откуда угодно, а http только со своего сервера в домашней сети."""
    u = urlsplit(url)
    if u.scheme == "https":
        return bool(u.hostname)
    try:
        return u.scheme == "http" and ipaddress.ip_address(u.hostname or "").is_private
    except ValueError:
        return False


def fetch(url: str, key: str = "", machine: str = "") -> str:
    """Скачать готовую ленту. Ключ идёт в заголовке: в адресе он попал бы в журналы и тексты ошибок."""
    if not allowed(url):
        raise TropoError("нужен адрес https")
    req = urllib.request.Request(url, headers={"User-Agent": "tropoklad-os"})
    if key:
        req.add_unredirected_header("Authorization", f"Bearer {key}")      # на чужой адрес ключ не уйдёт
    if machine:
        req.add_unredirected_header("X-Tropo-Machine", machine)
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read(5_000_000).decode("utf-8", "replace")


# Что сервис делает с перепиской, если об этом надо предупредить. Лента даёт слово слева, человек видит фразу справа.
# Кто отдаёт переписку посторонним, тому «Подключить» не положено: агент шлёт туда журналы компьютера.
PRIVACY = {"trains": "может учиться на том, что ему прислали"}


def in_bot(url: str) -> bool:
    """Ссылка ведёт в бота канала: какой это сервис, человек узнает там."""
    return urlsplit(url).hostname in ("t.me", "telegram.me")


def link(url: str) -> str:
    """Обычная ссылка без меток рекламы."""
    try:
        u = urlsplit(url.strip())
    except ValueError as e:                    # например, https://[ без закрывающей скобки
        raise TropoError(f"url не похож на обычную ссылку: {url[:80]}") from e
    if u.scheme not in ("http", "https") or not u.hostname or u.username:
        raise TropoError(f"url не похож на обычную ссылку: {url[:80]}")
    query = "&".join(p for p in u.query.split("&") if p and not p.lower().startswith(("utm_", "fbclid", "gclid")))
    return urlunsplit((u.scheme, u.netloc.lower(), u.path, query, ""))


def clean(raw: object, *, trusted: bool = False) -> dict:
    """Проверить одну находку. Ошибка объясняет автору ленты, что не так."""
    if not isinstance(raw, dict):
        raise TropoError("находка должна быть объектом JSON")
    for key in ("title", "url", "kind"):
        if not isinstance(raw.get(key), str) or not raw[key].strip():
            raise TropoError(f"нет поля {key}")
    if raw["kind"] not in KINDS:
        raise TropoError(f"kind бывает {', '.join(KINDS)}, а не {raw['kind']}")
    url, site = link(raw["url"]), raw.get("site")
    if site is not None and not isinstance(site, str):
        raise TropoError("site это ссылка на страницу сервиса")
    days = {k: str(raw.get(k) or "") for k in ("ends", "checked", "confirmed")}
    for key, day in days.items():
        if day and not re.fullmatch(r"\d{4}-\d\d-\d\d", day):
            raise TropoError(f"{key} пишется как 2026-12-31, а не {day[:30]}")
    if days["confirmed"]:
        try:
            date.fromisoformat(days["confirmed"])
        except ValueError:
            raise TropoError("Проверь дату confirmed.") from None
    api = raw.get("api") is True and bool(days["confirmed"])
    card = raw.get("card")
    if card not in (None, True, False):
        raise TropoError("card бывает true или false")

    def text(v: object, n: int) -> str:        # чужой текст: без управляющих символов терминала
        return " ".join(re.sub(r"[\x00-\x1f\x7f-\x9f\u200b-\u200f\u202a-\u202e\u2066-\u2069]", " ", str(v)).split())[:n]

    connect = raw.get("connect") if trusted else None
    if connect is not None:
        from .pantry import validate_url

        if not isinstance(connect, dict) or not isinstance(connect.get("url"), str):
            raise TropoError("В connect нужен адрес сервиса.")
        validate_url(connect["url"])
        model = connect.get("model")
        if not isinstance(model, str) or not model.isprintable() or not 1 <= len(model.strip()) <= 120 or "://" in model:
            raise TropoError("Проверь модель в connect.")
        name = text(raw["title"], 60).strip()
        if not name or "://" in name or not name.isprintable() or text(raw["url"], len(raw["url"])) != raw["url"]:
            raise TropoError("Проверь название и ссылку находки.")
        if days["ends"]:
            try:
                date.fromisoformat(days["ends"])
            except ValueError:
                raise TropoError("Проверь последний день находки.") from None
        privacy = connect.get("privacy") or ""
        if privacy and privacy not in PRIVACY:
            raise TropoError(f"privacy в connect бывает {', '.join(PRIVACY)}")
        connect = {"url": connect["url"], "model": model.strip()} | ({"warn": PRIVACY[privacy]} if privacy else {})
    return {"title": text(raw["title"], 160), "url": url, "site": link(site) if site else "",
            "kind": raw["kind"], **days, "note": text(raw.get("note") or "", 300),
            "card": None if card is None else int(card), "api": int(api), "connect": connect}


def read(text: str, *, club: bool = False) -> tuple[list[dict], list[str]]:
    """Разобрать ленту: что в ней и какие строки не подошли. Проверку руками и подключение берём только у клуба."""
    got, bad = [], []
    for i, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            continue
        try:
            item = clean(json.loads(line), trusted=club)
        except (ValueError, TropoError, RecursionError) as e:
            bad.append(f"строка {i}: {e}")
            continue
        got.append(item if club else item | {"checked": ""})
    return got, bad


def note_state(path: Path, state: str) -> None:
    """Запомнить, чем кончился поход за лентой и когда она отвечала в последний раз."""
    now = time.time()
    write_atomic(path, json.dumps({"state": state, "at": now, "ok": now if state == "ok" else read_state(path)["ok"]}))


def read_state(path: Path) -> dict:
    try:
        got = json.loads(path.read_text())
        return {"state": str(got["state"]), "ok": float(got.get("ok") or 0)}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {"state": "", "ok": 0.0}


def addresses() -> list[str]:
    lines = CHANNELS.read_text().splitlines() if CHANNELS.exists() else []
    return [url for url in (line.partition("#")[0].strip() for line in lines) if url]


def _open_feed() -> tuple[list[dict], list[str]]:
    got, bad = [], []
    for url in addresses():
        try:
            items, wrong = read(fetch(url))
        except (OSError, TropoError) as e:
            items, wrong = [], [str(e)]
        got += items
        bad += [f"{url}: {x}" for x in wrong]
    note_state(WHY, "none" if not addresses() else "offline" if bad and not got else "ok")
    return got, bad


def _club_feed() -> tuple[list[dict], list[str]]:
    """Ленту приносит служба tropo-club, ключ отсюда не виден."""
    from .club import LIST

    try:
        return read(LIST.read_text(), club=True)
    except FileNotFoundError:
        return [], []
    except (OSError, UnicodeError) as e:
        return [], [str(e)]


def _columns(con: sqlite3.Connection) -> set[str]:
    return {r[1] for r in con.execute("pragma table_info(finds)")}


def refresh() -> list[str]:
    """Забрать обе ленты. Служба зовёт это каждые пять минут."""
    FINDS.mkdir(parents=True, exist_ok=True)
    feeds = {"channels": _open_feed(), "club": _club_feed()}      # клуб последним: его проверка руками важнее
    now, said = time.time(), []
    with closing(sqlite3.connect(DB, timeout=30)) as con, con:
        con.executescript(SCHEMA)
        columns = _columns(con)
        for name in ("checked", "connect", "confirmed", "site"):
            if name not in columns:
                con.execute(f"alter table finds add column {name} text not null default ''")
        if "api" not in columns:
            con.execute("alter table finds add column api integer not null default 0")
        # До этой версии система искала сама. Найденное тогда больше никто не проверяет.
        con.execute("drop table if exists runs")
        con.execute("delete from finds where source not in ('channels','club')")
        for source, (got, bad) in feeds.items():
            new = 0
            for f in got:
                new += con.execute("select 1 from finds where url=?", (f["url"],)).fetchone() is None
                con.execute(
                    "insert into finds(url,title,kind,source,ends,note,card,first,last,checked,connect,confirmed,api,site) "
                    "values(:url,:title,:kind,:source,:ends,:note,:card,:now,:now,:checked,:connect,:confirmed,:api,:site) "
                    "on conflict(url) do update set title=:title, kind=:kind, source=:source, ends=:ends, note=:note, "
                    "card=:card, last=:now, checked=:checked, connect=:connect, confirmed=:confirmed, api=:api, site=:site",
                    {**f, "connect": json.dumps(f["connect"]) if f["connect"] else "", "source": source, "now": now})
            if not bad:                        # лента приходит целиком: чего в ней больше нет, то убрали нарочно
                con.execute("delete from finds where source=? and last<?", (source, now))
            said.append(f"{source}: принесла {len(got)}, новых {new}" + (f", ошибок {len(bad)}: {bad[0]}" if bad else ""))
    return said


MONTHS = ("января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября", "ноября", "декабря")
SILENT = 3600                  # лента молчит дольше часа: говорим, от какого числа список


SOON = "Находки ещё в разработке."


def note(empty: bool) -> str:
    """Что сказать под списком. Пустой объясняем, старый подписываем датой, со свежим молчим."""
    from . import club

    feed, own = read_state(WHY), club.state()
    if own in club.REFUSED:
        return club.REFUSED[own]
    late = [(name, got["ok"]) for name, got in (("Открытая лента", feed), ("Лента клуба", read_state(club.STATE)))
            if got["state"] == "offline"]
    if not empty:
        name, ok = min(late, key=lambda x: x[1], default=("", time.time()))
        if not name or not ok or time.time() - ok < SILENT:
            return ""
        day = time.localtime(ok)
        return (f"{name if len(late) == 1 else 'Лента'} не отвечает. "
                f"Здесь то, что пришло {day.tm_mday} {MONTHS[day.tm_mon - 1]} в {day.tm_hour}:{day.tm_min:02}.")
    if late:
        return "Лента сейчас не отвечает. Система попробует снова через пять минут."
    if closed():
        return SOON + (" Находки клуба приходят по ключу: tropo club" if club.address() else "")
    if not feed["state"]:
        return "Лента ещё не приходила. Первый раз система заберёт её через пару минут после подключения к интернету."
    if feed["state"] == "none" and own != "ok":
        return SOON + (" Находки клуба приходят по ключу: tropo club" if club.address() else "")
    return "Свежих находок сейчас нет. Новое появится само."


def closed() -> bool:
    """Ленты нет вовсе, ни открытой, ни клубной: ждать находок незачем."""
    from . import club, keys

    return not addresses() and not keys.connected(club.KEY) and club.state() not in club.REFUSED


def tidy() -> None:
    """После обновления: списки из ранних сборок, они больше не нужны. Правленые файлы pacman оставил бы рядом."""
    for path in (*ETC.glob("seek.txt*"), *ETC.glob("feeds.txt*"), FINDS / "seek.json", STATE / "seek-request"):
        path.unlink(missing_ok=True)


def fresh(days: int = 7, limit: int = 30, kind: str = "", *, url: str = "", api_only: bool = False) -> list[dict]:
    """Живые находки: сверху проверенные руками, затем подтверждённые, дальше новые. Просроченные не показываем."""
    if not DB.exists():
        return []
    with closing(sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=30)) as con:
        columns = _columns(con)
        if "checked" not in columns:  # только служба может обновить старую базу
            return []
        today = date.today()
        api = "api" if "api" in columns else "0"
        day = "confirmed" if "confirmed" in columns else "''"
        extra = f"and active<>'' and {api}=1 " if api_only else ""
        con.row_factory = sqlite3.Row
        rows = con.execute(
            f"select *, case when {day} > ? and {day} <= ? then {day} else '' end as active from finds "  # noqa: S608
            "where (first>? or checked<>'' or active<>'') and (ends='' or ends>=?) and (?='' or kind=?) and (?='' or url=?) "
            f"{extra}order by checked desc, (active<>'' and {api}=1) desc, ({api}=1)*coalesce(card,0.5), active desc, "
            "first desc, rowid desc limit ?",
            ((today - timedelta(days=7)).isoformat(), today.isoformat(), time.time() - days * 86400,
             today.isoformat(), kind, kind, url, url, limit)).fetchall()
    from . import pantry

    services = pantry.summary()["services"]
    connected = {item.get("origin") for item in services}
    sites = {site for item in services for site in item.get("sites", [])}
    result = _verified(rows)
    for row in result:
        row["connected"] = pantry.source_id(row["url"]) in connected
        if sites:
            try:
                page = row.get("site") or row["url"]
                row["connected"] |= not in_bot(page) and pantry.site_id(page) in sites
            except (ValueError, TypeError):
                row["connected"] = True
        row["confirmed"] = row.pop("active")
        row["api"] = bool(row["confirmed"] and row.get("api") == 1)
    return result


def _verified(rows: list[sqlite3.Row]) -> list[dict]:
    # По этому адресу уйдёт ключ человека, поэтому базе не верим, а сверяем с самой лентой клуба.
    from .club import LIST

    result = [dict(row) for row in rows]
    trusted = {}
    if any(row.get("connect") for row in result):
        try:
            lines = LIST.read_text().splitlines()
        except (OSError, UnicodeError):
            lines = []
        for line in lines:
            try:
                item = clean(json.loads(line), trusted=True)
                trusted[item["url"]] = item
            except (ValueError, TropoError, RecursionError):
                continue
    for row in result:
        item = trusted.get(row["url"])
        stored = row.pop("connect", "")
        if (item and item["connect"] and row["source"] == "club" and stored == json.dumps(item["connect"])
                and all(row[k] == item[k] for k in ("title", "ends"))):
            row["connect"] = item["connect"]
    return result


def connections(limit: int | None, url: str = "") -> list[dict]:
    if not DB.exists():
        return []
    try:
        with closing(sqlite3.connect(f"file:{DB}?mode=ro", uri=True)) as con:
            con.row_factory = sqlite3.Row
            rows = con.execute(
                "select * from finds where source='club' and connect<>'' and (ends='' or ends>=?) "
                "and (?='' or url=?) order by checked desc, first desc, rowid desc",
                (date.today().isoformat(), url, url)).fetchall()
    except sqlite3.Error:  # в том числе до обновления базы службой
        return []
    # Первыми те, кто переписку себе не берёт.
    return sorted((row for row in _verified(rows) if row.get("connect")), key=lambda row: "warn" in row["connect"])[:limit]


def form(url: str) -> dict:
    rows = connections(1, url) if url else []
    if not rows and url:
        items = fresh(limit=1, url=url)
        if items and items[0]["api"]:
            item = clean(items[0])
            name = item["title"].removesuffix(f": {KINDS['free']}").removesuffix(f": {KINDS['trial']}")
            return dict(name=name[:60].strip(), url="", model="", expires="", page=url)
    if not rows:
        raise TropoError("У этой находки нет подключения или она уже устарела.")
    row = rows[0]
    return dict(row["connect"], page=url, name=row["title"][:60].strip(), expires=row["ends"])


def welcome(*, replacements: bool = False) -> list[dict]:
    """Сначала проверенные подключения клуба, остальные места — открытой ленте."""
    from . import pantry

    choices = []
    services = pantry.summary()["services"]
    origins = {r.get("origin") for r in services}
    sites = {site for r in services for site in r.get("sites", [])}
    rows = connections(None)
    if replacements or len(rows) < 3 or services:
        rows.extend(fresh(api_only=True, limit=-1))
    # У старых ключей есть только отпечаток страницы. Восстановим сайт, если страница ещё в ленте.
    for row in rows:
        if pantry.source_id(row["url"]) in origins:
            with suppress(ValueError):
                if not in_bot(page := row.get("site") or row["url"]):
                    sites.add(pantry.site_id(page))
    for row in rows:
        if row["kind"] not in ("free", "trial"):
            continue
        try:
            item = clean(row)
            if not item["url"].startswith("https://") or item["url"] != row["url"]:
                continue
            if pantry.source_id(item["url"]) in origins:
                continue
            page = item["site"] or item["url"]
            ids = {pantry.source_id(page) if in_bot(page) else pantry.site_id(page)}
            if row.get("connect"):
                ids.add(pantry.site_id(row["connect"]["url"]))
            if ids & sites:
                continue
            data = form(item["url"])
            if replacements:
                sites.update(ids)
        except (TropoError, ValueError, TypeError):
            continue
        note = item["note"]
        if "карт" not in note.lower() and item["card"] is not None:      # не знаем, так и не пишем
            card = "Нужна карта" if item["card"] else "Карта не нужна"
            note = f"{note} · {card}" if note else card
        if item["kind"] == "trial" and "пробн" not in note.lower():
            note = "Пробный период · " + note
        choices.append(dict(data, note=note))
        if len(choices) == 3:
            break
    return choices


def command(row: dict) -> str:
    warn = row.get("connect", {}).get("warn")
    return "Подключить: tropo keys add --find " + shlex.quote(row["url"]) + (f" ({warn})" if warn else "")
