"""Книга центра: люди, компьютеры, очередь заданий и баллы.

Здесь все правила. О том, что между центром и узлом есть сеть, этот файл не знает.
Каждая перемена это одна запись в SQLite: прошла целиком или не было ничего.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import threading
import time
import tomllib
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

BEAT = 20             # раз в столько секунд узел напоминает о себе
LEASE = 60            # столько молчит, и задание уходит другому
LONGEST = 15 * 60     # дольше одно задание не считают
PATIENCE = 10 * 60    # столько вопрос ждёт свободный компьютер, потом баллы возвращаются
KEEP = 60 * 60        # столько хранится ответ, потом центр его стирает
TRIES = 3             # столько раз задание выдаём, потом баллы возвращаются
MAX_WAIT = 25         # дольше запрос «подожду новостей» не висит
MAX_OPEN = 20         # столько вопросов человека ждут одновременно
MAX_PROMPT = 32_000   # знаков в вопросе
MAX_ANSWER = 200_000  # знаков в ответе
MAX_NODES = 20        # компьютеров у одного человека

SCHEMA = """
create table if not exists people(
    id integer primary key, name text not null unique, key text not null unique) strict;
create table if not exists nodes(
    id integer primary key, person integer not null references people, name text not null, key text not null unique,
    session text, share integer not null default 0, models text not null default '[]', unique(person, name)) strict;
create table if not exists jobs(
    id integer primary key, person integer not null references people, ask text not null, model text not null,
    own integer not null, price integer not null, prompt text, print text, at real not null,
    state text not null default 'queued' check(state in ('queued','running','done','failed','cancelled')),
    tries integer not null default 0, node integer references nodes, lease text unique, began real, until real,
    answer text, why text, ended real, unique(person, ask)) strict;
create index if not exists jobs_state on jobs(state);
-- Кто задание уже брал. declined: сам сказал, что не может.
create table if not exists tried(
    job integer not null references jobs, node integer not null references nodes, declined integer not null default 0,
    primary key(job, node)) strict;
create table if not exists moves(
    id integer primary key, at real not null, person integer not null references people, points integer not null,
    why text not null check(why in ('given','held','earned','back')), job integer references jobs) strict;
create index if not exists moves_person on moves(person);
-- Отложить баллы за задание можно один раз. Закончиться это может тоже один раз: или заработал узел,
-- или вернулось хозяину вопроса. Второй записи не даст сама база, даже если в коде ошибка.
create unique index if not exists moves_held on moves(job) where why = 'held';
create unique index if not exists moves_end on moves(job) where why in ('earned','back');
"""

# given   выдал хозяин центра
# held    отложено под вопрос
# earned  заработано ответом
# back    вопрос остался без ответа, вернулось

WHY = {
    "nobody": "Свободного компьютера с такой моделью не нашлось, баллы вернулись.",
    "tries": f"Задание {TRIES} раза не досчитали, баллы вернулись.",
    "unfinished": "Вопрос начинали считать, но не закончили, а другого компьютера вовремя не нашлось. Баллы вернулись.",
    "cancelled": "Вопрос отменён, баллы вернулись.",
    "erased": "Ответ хранился час и уже стёрт.",
}


class Refused(Exception):
    """Центр отказал. code для программы, text для человека."""

    def __init__(self, code: str, text: str, status: int = 409) -> None:
        super().__init__(text)
        self.code, self.text, self.status = code, text, status


def load_prices(path: Path) -> dict[str, int]:
    return {str(k): int(v) for k, v in tomllib.loads(path.read_text(encoding="utf-8"))["price"].items()}


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def _name(name: str) -> str:
    name = " ".join(name.split())
    if not name or len(name) > 60 or not name.isprintable():
        raise Refused("bad", "Имя пустое или длиннее 60 знаков.", 400)
    return name


class Book:
    def __init__(self, path: Path | str, prices: dict[str, int], now: Callable[[], float] = time.time) -> None:
        self.prices = prices
        self._now = now
        self._news = threading.Condition()     # и замок на базу, и звонок тем, кто ждёт новостей
        self._seen: dict[int, float] = {}      # когда узел звонил; после перезапуска центра узнаем заново
        Path(path).touch(mode=0o600)           # внутри вопросы людей, чужим её не читать
        self._con = sqlite3.connect(path, timeout=30, isolation_level=None, check_same_thread=False)
        self._con.row_factory = sqlite3.Row
        self._con.executescript("pragma foreign_keys=on; pragma secure_delete=on;" + SCHEMA)

    def close(self) -> None:
        with self._news:
            self._con.close()

    @contextmanager
    def _change(self) -> Iterator[sqlite3.Connection]:
        with self._news:
            self._con.execute("begin immediate")
            try:
                yield self._con
                self._con.execute("commit")
            except BaseException:
                if self._con.in_transaction:
                    self._con.execute("rollback")
                raise
            self._news.notify_all()

    def _one(self, sql: str, *args: Any) -> sqlite3.Row | None:
        with self._news:
            return self._con.execute(sql, args).fetchone()

    def _wait(self, wait: float, look: Callable[[], Any]) -> Any:
        """Смотреть, пока не появится ответ или не выйдет время. Заодно проверяем при каждой перемене в книге."""
        end = time.monotonic() + min(max(wait, 0), MAX_WAIT)
        with self._news:
            while (got := look()) is None and (left := end - time.monotonic()) > 0:
                self._news.wait(left)
        return got

    # --- хозяин центра ---

    def add_person(self, name: str) -> str:
        """Новый участник. Ключ показываем один раз, в базе только его отпечаток."""
        key = secrets.token_urlsafe(32)
        try:
            with self._change() as con:
                con.execute("insert into people(name,key) values(?,?)", (_name(name), _hash(key)))
        except sqlite3.IntegrityError as e:
            raise Refused("name_taken", f"Участник «{name}» уже есть.") from e
        return key

    def give(self, name: str, points: int) -> int:
        """Выдать баллы. Больше им взяться неоткуда: вопросы и ответы только перекладывают их между людьми."""
        if points <= 0:
            raise Refused("bad", "Выдать можно от одного балла.", 400)
        with self._change() as con:
            who = con.execute("select id from people where name=?", (_name(name),)).fetchone()
            if who is None:
                raise Refused("no_person", f"Участника «{name}» нет.", 404)
            self._move(con, who["id"], points, "given")
            return self._points(who["id"])

    def new_key(self, name: str) -> str:
        """Новый ключ участника взамен потерянного. Старый перестаёт работать сразу, баллы остаются."""
        key = secrets.token_urlsafe(32)
        with self._change() as con:
            if not con.execute("update people set key=? where name=?", (_hash(key), _name(name))).rowcount:
                raise Refused("no_person", f"Участника «{name}» нет.", 404)
        return key

    def forget(self, name: str, computer: str) -> None:
        """Отключить компьютер насовсем: украли, продали, потеряли ключ. Недосчитанное уходит другим."""
        with self._change() as con:
            node = con.execute("select nodes.id from nodes join people on people.id=person where people.name=? and nodes.name=?",
                               (_name(name), _name(computer))).fetchone()
            if node is None:
                raise Refused("no_node", f"Компьютера «{computer}» у участника «{name}» нет.", 404)
            self._drop(con, node["id"])
            con.execute("update jobs set node=null where node=?", (node["id"],))
            con.execute("delete from tried where node=?", (node["id"],))
            con.execute("delete from nodes where id=?", (node["id"],))

    def people(self) -> list[dict[str, Any]]:
        with self._news:
            return [{"name": r["name"], "points": self._points(r["id"]), "held": self._held(r["id"])}
                    for r in self._con.execute("select * from people order by id").fetchall()]

    # --- человек ---

    def person(self, key: str) -> int:
        who = self._one("select id from people where key=?", _hash(key))
        if who is None:
            raise Refused("key", "Ключ участника не подошёл.", 401)
        return int(who["id"])

    def add_node(self, person: int, name: str) -> dict[str, Any]:
        """Ещё один компьютер человека. Своим ключом он может только считать, тратить баллы не может."""
        name, key = _name(name), secrets.token_urlsafe(32)
        try:
            with self._change() as con:
                if con.execute("select count(*) from nodes where person=?", (person,)).fetchone()[0] >= MAX_NODES:
                    raise Refused("too_many", f"Больше {MAX_NODES} компьютеров подключить нельзя.")
                got = con.execute("insert into nodes(person,name,key) values(?,?,?)", (person, name, _hash(key)))
        except sqlite3.IntegrityError as e:
            raise Refused("name_taken", f"Компьютер «{name}» у тебя уже есть.") from e
        return {"id": got.lastrowid, "key": key}

    def me(self, person: int) -> dict[str, Any]:
        with self._news:
            nodes = self._con.execute("select * from nodes where person=? order by id", (person,)).fetchall()
            return {"name": self._con.execute("select name from people where id=?", (person,)).fetchone()["name"],
                    "points": self._points(person), "held": self._held(person),
                    "nodes": [{"id": n["id"], "name": n["name"], "on": self._on(n), "share": n["share"],
                               "models": json.loads(n["models"])} for n in nodes]}

    def ask(self, person: int, ask: str, model: str, prompt: str, own: bool = False) -> dict[str, Any]:
        """Задать вопрос. ask это номер, который придумал сам человек: повтор с тем же номером второй раз не спишет."""
        if model not in self.prices:
            raise Refused("model", f"Модели «{model}» в сети нет.", 400)
        if not ask or len(ask) > 64:
            raise Refused("bad", "Номер вопроса от 1 до 64 знаков.", 400)
        if not prompt.strip() or len(prompt) > MAX_PROMPT:
            raise Refused("bad", f"Вопрос пустой или длиннее {MAX_PROMPT} знаков.", 400)
        price = 0 if own else self.prices[model]
        mark = _hash(prompt)
        with self._change() as con:
            old = con.execute("select * from jobs where person=? and ask=?", (person, ask)).fetchone()
            if old is None:
                if con.execute("select count(*) from jobs where person=? and state in ('queued','running')",
                               (person,)).fetchone()[0] >= MAX_OPEN:
                    raise Refused("too_many", f"Уже ждут {MAX_OPEN} твоих вопросов. Дождись ответов.")
                if price > (have := self._points(person)):
                    raise Refused("points", f"Не хватает баллов: нужно {price}, есть {have}.")
                got = con.execute("insert into jobs(person,ask,model,own,price,prompt,print,at) values(?,?,?,?,?,?,?,?)",
                                  (person, ask, model, own, price, prompt, mark, self._now()))
                if price:
                    self._move(con, person, -price, "held", got.lastrowid)
                old = con.execute("select * from jobs where id=?", (got.lastrowid,)).fetchone()
            elif (old["model"], old["own"], old["print"] or mark) != (model, own, mark):
                raise Refused("ask_taken", "Под этим номером уже был другой вопрос. Возьми новый номер.")
            return {"id": old["id"], "price": old["price"], "ready": len(self._able(old))}

    def job(self, person: int, job: int, wait: float = 0) -> dict[str, Any]:
        """Что с вопросом. wait: подождать конца, но не дольше стольких секунд."""
        def look(last: bool = False) -> sqlite3.Row | None:
            row = self._con.execute("select * from jobs where id=? and person=?", (job, person)).fetchone()
            if row is None:
                raise Refused("no_job", "Такого вопроса у тебя нет.", 404)
            return row if last or row["ended"] is not None else None

        with self._news:
            row = self._wait(wait, look) or look(last=True)
        why = "erased" if row["state"] == "done" and row["answer"] is None else row["why"]
        return {"id": row["id"], "state": row["state"], "price": row["price"], "answer": row["answer"],
                "why": why, "text": WHY.get(why, "")}

    def cancel(self, person: int, job: int) -> None:
        """Передумать можно, пока никто не взялся. Дальше чужая работа уже идёт."""
        with self._change() as con:
            row = con.execute("select * from jobs where id=? and person=?", (job, person)).fetchone()
            if row is None:
                raise Refused("no_job", "Такого вопроса у тебя нет.", 404)
            if row["state"] == "running":
                raise Refused("running", "Вопрос уже считают, отменить поздно.")
            if row["state"] == "queued":
                self._fail(con, row, "cancelled")

    # --- узел ---

    def node(self, key: str) -> int:
        node = self._one("select id from nodes where key=?", _hash(key))
        if node is None:
            raise Refused("key", "Ключ компьютера не подошёл.", 401)
        return int(node["id"])

    def enter(self, node: int, share: int, models: list[str]) -> dict[str, Any]:
        """Узел готов считать. Прежний вход этого компьютера закрывается, недосчитанное уходит другим."""
        known = [m for m in dict.fromkeys(models) if m in self.prices]
        if not known:
            raise Refused("model", "Ни одной модели из списка сети на этом компьютере нет.", 400)
        session = secrets.token_hex(8)
        with self._change() as con:
            self._drop(con, node)
            con.execute("update nodes set session=?, share=?, models=? where id=?",
                        (session, _share(share), json.dumps(known), node))
            self._seen[node] = self._now()
        return {"session": session, "models": known, "beat": BEAT, "lease": LEASE}

    def take(self, node: int, session: str, wait: float = 0) -> dict[str, Any] | None:
        """Дать задание. Нет подходящего: подождать, но не дольше wait секунд."""
        def look() -> sqlite3.Row | None:
            me = self._session(node, session)
            # Прошлый ответ до узла не дошёл: отдаём то же задание, а не второе.
            mine = self._con.execute("select * from jobs where node=? and state='running'", (node,)).fetchone()
            if mine:
                return mine
            queue = self._con.execute(
                "select jobs.*, tried.node as mine from jobs left join tried on tried.job=jobs.id and tried.node=?"
                " where state='queued' and model in (select value from json_each(?)) and (person=?)=own"
                " and coalesce(declined,0)=0 order by id", (node, me["models"], me["person"])).fetchall()
            # Своё недосчитанное узел получает снова, только если больше некому. Иначе он один сорвёт вопрос три раза подряд.
            free = next((j for j in queue if j["mine"] is None or not self._fresh(j)), None)
            if free is None:
                return None
            now = self._now()
            with self._change() as con:
                con.execute("insert or ignore into tried(job,node) values(?,?)", (free["id"], node))
                con.execute("update jobs set state='running', tries=tries+1, node=?, lease=?, began=?, until=? where id=?",
                            (node, secrets.token_hex(16), now, now + LEASE, free["id"]))
            return self._con.execute("select * from jobs where id=?", (free["id"],)).fetchone()

        self._seen[node] = self._now()    # и до, и после: всё это время узел на связи
        job = self._wait(wait, look)
        self._seen[node] = self._now()
        return job and {"id": job["id"], "lease": job["lease"], "model": job["model"], "prompt": job["prompt"],
                        "seconds": LONGEST}

    def beat(self, node: int, session: str, share: int, lease: str | None = None) -> bool:
        """«Я на месте». С номером выдачи ещё и «считаю»: False значит, что это задание больше не нужно."""
        with self._news:
            me = self._session(node, session)
            self._seen[node] = now = self._now()
            if me["share"] != _share(share):
                with self._change() as con:
                    con.execute("update nodes set share=? where id=?", (_share(share), node))
            if lease is None:
                return True
            job = self._con.execute("select * from jobs where lease=? and node=? and state='running'",
                                    (lease, node)).fetchone()
            if job is None or now >= job["began"] + LONGEST:
                return False
            with self._change() as con:
                con.execute("update jobs set until=? where id=?", (min(now + LEASE, job["began"] + LONGEST), job["id"]))
            return True

    def answer(self, node: int, lease: str, text: str) -> int:
        """Принять ответ и начислить баллы. Тот же ответ ещё раз: то же самое в ответ, но баллы уже не двигаются."""
        if not text.strip() or len(text) > MAX_ANSWER:
            raise Refused("bad", f"Ответ пустой или длиннее {MAX_ANSWER} знаков.", 400)
        with self._change() as con:
            job = self._leased(con, node, lease)
            if job["state"] == "running":
                owner = con.execute("select person from nodes where id=?", (node,)).fetchone()["person"]
                con.execute("update jobs set state='done', answer=?, prompt=null, until=null, ended=? where id=?",
                            (text, self._now(), job["id"]))
                if job["price"]:
                    self._move(con, owner, job["price"], "earned", job["id"])
            return int(job["price"])

    def decline(self, node: int, lease: str) -> None:
        """Узел не справился с этим заданием. Больше оно к нему не придёт."""
        with self._change() as con:
            job = self._leased(con, node, lease)
            if job["state"] == "running":
                con.execute("update tried set declined=1 where job=? and node=?", (job["id"], node))
                self._requeue(con, job)

    def leave(self, node: int, session: str) -> None:
        """«Стоп». После ответа на этот вызов узел не получит ничего, пока не войдёт заново."""
        with self._change() as con:
            self._session(node, session)
            con.execute("update nodes set session=null where id=?", (node,))
            self._drop(con, node)
            self._seen.pop(node, None)

    # --- порядок ---

    def wake(self) -> None:
        """Центр поднялся. Пока он лежал, узлы не могли напомнить о себе: даём всем, кто считал, полный срок."""
        with self._change() as con:
            con.execute("update jobs set until=max(until, min(?, began+?)) where state='running'",
                        (self._now() + LEASE, LONGEST))

    def sweep(self) -> None:
        """Обход раз в секунду: забрать задания у пропавших, вернуть баллы за безнадёжные, стереть старые тексты."""
        now = self._now()
        with self._news:
            lost = self._con.execute("select * from jobs where state='running' and until<=?", (now,)).fetchall()
            old = self._con.execute("select * from jobs where state='queued' and at<=?", (now - PATIENCE,)).fetchall()
            stale = self._one("select 1 from jobs where print is not null and ended<=? limit 1", now - KEEP)
            if not (lost or old or stale):
                return
            with self._change() as con:
                for job in lost:
                    self._requeue(con, job)
                for job in old:
                    self._fail(con, job, "unfinished" if job["tries"] else "nobody")
                con.execute("update jobs set answer=null, print=null where print is not null and ended<=?", (now - KEEP,))

    def check(self) -> list[str]:
        """Сверить книгу саму с собой. Пустой список: каждый балл на месте."""
        bad = []
        with self._news:
            for job in self._con.execute("select * from jobs").fetchall():
                moves = self._con.execute("select * from moves where job=? order by id", (job["id"],)).fetchall()
                got = [(m["why"], m["points"]) for m in moves]
                want = []
                if job["price"]:
                    want = [("held", -job["price"])]
                    if job["ended"] is not None:
                        want.append(("earned" if job["state"] == "done" else "back", job["price"]))
                if got != want:
                    bad.append(f"задание {job['id']} ({job['state']}): в книге {got}, а должно быть {want}")
                earned = [m["person"] for m in moves if m["why"] == "earned"]
                if job["person"] in earned:
                    bad.append(f"задание {job['id']}: человек заработал на своём же вопросе")
                if (job["state"] in ("queued", "running")) != (job["ended"] is None):
                    bad.append(f"задание {job['id']}: состояние {job['state']} не сходится с временем конца")
            for p in self.people():
                if p["points"] < 0:
                    bad.append(f"у «{p['name']}» меньше нуля: {p['points']}")
            given = self._con.execute("select coalesce(sum(points),0) from moves where why='given'").fetchone()[0]
            have = sum(p["points"] + p["held"] for p in self.people())
            if given != have:
                bad.append(f"выдано {given}, а у людей вместе с отложенным {have}")
        return bad

    # --- внутреннее, замок уже взят ---

    def _move(self, con: sqlite3.Connection, person: int, points: int, why: str, job: int | None = None) -> None:
        con.execute("insert into moves(at,person,points,why,job) values(?,?,?,?,?)", (self._now(), person, points, why, job))

    def _points(self, person: int) -> int:
        return int(self._con.execute("select coalesce(sum(points),0) from moves where person=?", (person,)).fetchone()[0])

    def _held(self, person: int) -> int:
        return int(self._con.execute("select coalesce(sum(price),0) from jobs where person=? and ended is null",
                                     (person,)).fetchone()[0])

    def _on(self, node: sqlite3.Row) -> bool:
        return node["session"] is not None and self._now() - self._seen.get(node["id"], 0) < LEASE

    def _able(self, job: sqlite3.Row) -> list[int]:
        """Включённые компьютеры, которым это задание подходит."""
        nodes = self._con.execute("select * from nodes where session is not null and (person=?)=?",
                                  (job["person"], job["own"])).fetchall()
        return [n["id"] for n in nodes if self._on(n) and job["model"] in json.loads(n["models"])]

    def _fresh(self, job: sqlite3.Row) -> bool:
        """Есть ли среди них тот, кто это задание ещё не брал."""
        tried = {t["node"] for t in self._con.execute("select node from tried where job=?", (job["id"],))}
        return not tried.issuperset(self._able(job))

    def _session(self, node: int, session: str) -> sqlite3.Row:
        row = self._con.execute("select * from nodes where id=? and session=?", (node, session)).fetchone()
        if row is None:
            raise Refused("closed", "Этот вход закрыт: раздачу остановили или включили в другой копии программы.")
        return row

    def _leased(self, con: sqlite3.Connection, node: int, lease: str) -> sqlite3.Row:
        job = con.execute("select * from jobs where lease=? and node=?", (lease, node)).fetchone()
        if job is None:
            raise Refused("late", "Это задание уже забрали, ответ не нужен.")
        return job

    def _drop(self, con: sqlite3.Connection, node: int) -> None:
        for job in con.execute("select * from jobs where node=? and state='running'", (node,)).fetchall():
            self._requeue(con, job)

    def _requeue(self, con: sqlite3.Connection, job: sqlite3.Row) -> None:
        if job["tries"] >= TRIES:
            self._fail(con, job, "tries")
        else:
            con.execute("update jobs set state='queued', node=null, lease=null, began=null, until=null where id=?", (job["id"],))

    def _fail(self, con: sqlite3.Connection, job: sqlite3.Row, why: str) -> None:
        con.execute("update jobs set state=?, why=?, prompt=null, node=null, lease=null, began=null, until=null, ended=?"
                    " where id=?", ("cancelled" if why == "cancelled" else "failed", why, self._now(), job["id"]))
        if job["price"]:
            self._move(con, job["person"], job["price"], "back", job["id"])


def _share(share: int) -> int:
    if not 10 <= share <= 100:
        raise Refused("bad", "Доля от 10 до 100 процентов.", 400)
    return share
