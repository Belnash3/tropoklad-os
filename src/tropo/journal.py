"""Память агента: что поменял, зачем и чем кончилось.

Лежит на отдельном подтоме, поэтому откат системы её не стирает.
"""

from __future__ import annotations

import json
import sqlite3
import time
from contextlib import closing

from .base import STATE, TropoError

Row = sqlite3.Row

DB = STATE / "journal.db"

SCHEMA = """
create table if not exists changes(
    id integer primary key, at real not null, by text not null, goal text not null, why text not null,
    steps text not null, pre integer, post integer, status text not null, note text not null default '',
    units text not null default '{}');
create table if not exists upgrades(
    id integer primary key, boot text, baseline text, ended real, warning text);
create table if not exists tweaks(name text primary key, at real not null, status text not null, change integer);
"""

# started  начато и не закончено (например, пропало питание)
# done     сделано и проверено
# reverted стало хуже или не вышло, агент сам вернул как было
# offered  агенту нельзя самому, ждёт человека
# accepted человек согласился, выполнено отдельным изменением
# undone   отменил человек
STATUS = {"refused": "отказано", "started": "не закончено", "done": "сделано", "reverted": "вернул назад", "offered": "ждёт тебя",
          "declined": "ты отказался", "accepted": "ты согласился", "undone": "отменено"}
LIVE = "status in ('done','started') and pre is not null"      # след в системе остался, есть что отменять


def _open(write: bool = False) -> sqlite3.Connection:
    if write:
        STATE.mkdir(parents=True, exist_ok=True)
        con = sqlite3.connect(DB, timeout=30)
        con.executescript(SCHEMA)
    elif DB.exists():
        con = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=30)
    else:
        con = sqlite3.connect(":memory:")
        con.executescript(SCHEMA)
    con.row_factory = sqlite3.Row
    return con


def add(by: str, goal: str, why: str, steps: list, pre: int | None, status: str) -> int:
    if by.startswith("crew/"):
        goal, why = "Поручение бригаде", ""
    with closing(_open(True)) as con, con:
        cur = con.execute(
            "insert into changes(at,by,goal,why,steps,pre,status) values(?,?,?,?,?,?,?)",
            (time.time(), by, goal, why, json.dumps(steps, ensure_ascii=False), pre, status))
        return int(cur.lastrowid or 0)


def finish(cid: int, status: str, post: int | None = None, note: str = "", units: dict[str, bool] | None = None) -> None:
    with closing(_open(True)) as con, con:
        con.execute("update changes set status=?, post=coalesce(?,post), note=?, units=coalesce(?,units) where id=?",
                    (status, post, note, json.dumps(units) if units is not None else None, cid))
        if status in ('done', 'reverted'):
            con.execute('update upgrades set ended=? where id=?', (time.time(), cid))


def track(cid, boot, baseline):
    with closing(_open(True)) as con, con:
        con.execute('insert into upgrades(id, boot, baseline) values(?,?,?)', (cid, boot, json.dumps(baseline)))


def upgrades(*, latest_done: bool = False):
    with closing(_open()) as con:
        if not con.execute("select 1 from sqlite_master where name='upgrades'").fetchone():
            return []
        if latest_done:
            return con.execute("select * from upgrades join changes using(id) "
                               "where status='done' order by upgrades.id desc limit 1").fetchall()
        return con.execute('select * from upgrades join changes using(id) order by id desc').fetchall()


def checked(cid, warning):
    with closing(_open(True)) as con, con:
        con.execute('update upgrades set warning=? where id=?', (warning, cid))


def explain(cid: int, why: str) -> None:
    """Дописать, зачем это сделано, когда стало известно только в конце."""
    with closing(_open(True)) as con, con:
        con.execute("update changes set why=? where id=?", (why, cid))


def get(cid: int | None = None) -> sqlite3.Row:
    """Изменение по номеру, без номера последнее. Брошенное на полпути тоже считается: файлы оно уже тронуло."""
    with closing(_open()) as con:
        row = con.execute("select * from changes where id=?", (cid,)).fetchone() if cid is not None else con.execute(
            f"select * from changes where {LIVE} order by id desc limit 1").fetchone()  # noqa: S608
    if row is None:
        raise TropoError("Отменять нечего: сделанных изменений нет." if cid is None else
                         f"Изменения {cid} нет. Список: tropo changes")
    return row


def recent(limit: int = 20, status: str | None = None) -> list[sqlite3.Row]:
    with closing(_open()) as con:
        if status:
            return con.execute("select * from changes where status=? order by id desc limit ?", (status, limit)).fetchall()
        return con.execute("select * from changes order by id desc limit ?", (limit,)).fetchall()


def done_after(cid: int) -> list[sqlite3.Row]:
    """Что сделано после изменения cid, начиная с последнего."""
    with closing(_open()) as con:
        return con.execute(f"select * from changes where {LIVE} and id>? order by id desc", (cid,)).fetchall()  # noqa: S608


def snapshots() -> dict[int, tuple[str, sqlite3.Row]]:
    """Какой снимок к какому изменению относится."""
    with closing(_open()) as con:
        rows = con.execute("select * from changes where pre is not null").fetchall()
    return {r["pre"]: ("перед изменением", r) for r in rows} | {r["post"]: ("после изменения", r) for r in rows if r["post"]}


def tweak_status() -> dict[str, str]:
    with closing(_open()) as con:
        return {r["name"]: r["status"] for r in con.execute("select name,status from tweaks")}


def set_tweak(name: str, status: str, change: int | None = None) -> None:
    with closing(_open(True)) as con, con:
        con.execute("insert or replace into tweaks values(?,?,?,?)", (name, time.time(), status, change))


def tweak_undone(cid: int) -> None:
    """Человек отменил приколюшку: больше её не ставим."""
    with closing(_open(True)) as con, con:
        con.execute("update tweaks set status='undone' where change=?", (cid,))


def rolled_back(num: int) -> None:
    """Систему вернули к снимку num: всё, что агент делал после него, отменено."""
    with closing(_open(True)) as con, con:
        con.execute("update tweaks set status='undone' where change in "
                    "(select id from changes where status='done' and pre>=?)", (num,))
        con.execute(f"update changes set status='undone', note='полный откат' where {LIVE} and pre>=?", (num,))  # noqa: S608


def by_author(author: str) -> list[sqlite3.Row]:
    with closing(_open()) as con:
        return con.execute("select * from changes where by=? order by id", (author,)).fetchall()
