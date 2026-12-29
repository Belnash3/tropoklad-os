"""Single-process coordinator. No remote shell or access to desktop credentials."""
import argparse
import asyncio
import contextlib
import json
import hashlib
import os
import re
import secrets
import sqlite3
import ssl
import time
from pathlib import Path

from aiohttp import web

HERE = Path(__file__).resolve().parent
SCHEMA = """
CREATE TABLE IF NOT EXISTS users(
 name TEXT PRIMARY KEY, digest TEXT UNIQUE, balance INTEGER NOT NULL CHECK(balance>=0),
 seen INTEGER DEFAULT 0, offer TEXT DEFAULT '', model TEXT DEFAULT '', heartbeat INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS messages(
 id INTEGER PRIMARY KEY, sender TEXT, recipient TEXT, body TEXT, created INTEGER);
CREATE INDEX IF NOT EXISTS thread ON messages(recipient,sender,id);
CREATE TABLE IF NOT EXISTS jobs(
 id INTEGER PRIMARY KEY, owner TEXT, worker TEXT, kind TEXT, model TEXT, payload TEXT,
 state TEXT, deadline INTEGER, result TEXT DEFAULT '', elapsed INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS pending ON jobs(state,deadline);
CREATE TABLE IF NOT EXISTS grants(
 name TEXT PRIMARY KEY, digest TEXT UNIQUE, until INTEGER, remaining INTEGER, requester TEXT);
CREATE TABLE IF NOT EXISTS receipts(
 name TEXT, op TEXT, nonce TEXT, fingerprint TEXT, response TEXT, PRIMARY KEY(name,op,nonce));
CREATE TABLE IF NOT EXISTS ledger(
 id INTEGER PRIMARY KEY, name TEXT, job INTEGER, event TEXT, delta INTEGER, created INTEGER,
 UNIQUE(job,event));
CREATE TABLE IF NOT EXISTS reads(name TEXT,peer TEXT,seen INTEGER,PRIMARY KEY(name,peer));
CREATE INDEX IF NOT EXISTS incoming ON messages(recipient,id);
"""


def database(path):
    db = sqlite3.connect(path)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


def digest(key):
    return hashlib.sha256(key.encode()).hexdigest()


def member(db, name):
    if not re.fullmatch(r"[a-z][a-z0-9_-]{1,23}", name):
        raise ValueError("Имя должно содержать 2–24 символа a-z, 0-9, _ или -")
    token = "user_" + secrets.token_urlsafe(32)
    db.execute("INSERT INTO users(name,digest,balance) VALUES(?,?,5)", (name, digest(token)))
    db.commit()
    return token


def require(ok, message="Неверный запрос"):
    if not ok:
        raise ValueError(message)


def field(data, key, limit=32):
    s = data.get(key)
    require(isinstance(s, str) and s.strip() and len(s.encode()) <= limit and "\x00" not in s)
    return s


def settle(db, job, state, result="", elapsed=0):
    recipient = job["worker"] if state == "done" else job["owner"]
    changed = db.execute(
        "UPDATE jobs SET state=?,payload='',result=?,elapsed=? WHERE id=? AND state IN ('waiting','running')",
        (state, result, elapsed, job["id"])).rowcount
    if changed:
        db.execute("INSERT INTO ledger(name,job,event,delta,created) VALUES(?,?,?,1,?)",
                   (recipient,job["id"],state,int(time.time())))
        db.execute("UPDATE users SET balance=balance+1 WHERE name=?", (recipient,))


def pause(db, me):
    db.execute("DELETE FROM grants WHERE name=?", (me,))
    db.execute("UPDATE users SET offer='',heartbeat=0,model='' WHERE name=?", (me,))
    for job in db.execute("SELECT * FROM jobs WHERE worker=? AND state IN ('waiting','running')", (me,)).fetchall():
        settle(db,job,"expired")


def expire(db, now):
    for row in db.execute("SELECT name FROM grants WHERE until<=?", (now,)).fetchall():
        pause(db,row["name"])

    for job in db.execute("SELECT * FROM jobs WHERE state IN ('waiting','running') AND deadline<=?", (now,)).fetchall():
        settle(db, job, "expired")


def dispatch(db, me, op, data, now):
    def one(sql, *args):
        return db.execute(sql, args).fetchone()

    def rows(sql, *args):
        return [dict(r) for r in db.execute(sql, args)]

    if op == "grant":
        limit = data.get("limit",1)
        require(type(limit) is int and 1 <= limit <= 20)
        peer = field(data, "requester")
        require(peer != me and one("SELECT 1 FROM users WHERE name=? AND digest IS NOT NULL",peer),
                "Выберите другого участника")
        require(not one("SELECT 1 FROM grants WHERE name=?",me),"Сначала отключите прежний сеанс")
        token = "worker_" + secrets.token_urlsafe(32)
        db.execute("INSERT INTO grants VALUES(?,?,?,?,?)",(me,digest(token),now+3600,limit,peer))
        return {"token":token}
    if op in ("chat", "send"):

        peer = data.get("peer", "")
        require(peer == "" or (isinstance(peer, str) and peer != me and one("SELECT 1 FROM users WHERE name=?", peer)))
        if op == "send":
            db.execute("INSERT INTO messages(sender,recipient,body,created) VALUES(?,?,?,?)",
                       (me, peer, field(data, "body", 4096), now))
            return {"id":one("SELECT last_insert_rowid()")[0]}
        db.execute("UPDATE users SET seen=? WHERE name=?", (now, me))
        messages = rows("""SELECT * FROM messages WHERE
            (recipient=? AND (?='' OR sender=?)) OR (recipient=? AND sender=? AND ?!='')
            ORDER BY id DESC LIMIT 100""", peer, peer, me, me, peer, peer)
        if messages and data.get("read") is True:
            db.execute("INSERT OR REPLACE INTO reads VALUES(?,?,?)",(me,peer,messages[0]["id"]))
        grant = one("SELECT until,remaining,requester FROM grants WHERE name=?",me)
        return dict(me=me, balance=one("SELECT balance FROM users WHERE name=?", me)[0],
                    grant=dict(grant) if grant else None,
                    ledger=rows("SELECT job,event,delta,created FROM ledger WHERE name=? ORDER BY id DESC LIMIT 20",me),
                    users=rows("""SELECT u.name,u.seen>? AS online,
                               CASE WHEN g.name IS NULL THEN '' ELSE u.offer END AS offer,
                               CASE WHEN g.name IS NULL THEN '' ELSE u.model END AS model,
                               (SELECT count(*) FROM messages m WHERE m.sender=u.name AND m.recipient=?
                                AND m.id>coalesce(r.seen,0)) AS unread
                               FROM users u LEFT JOIN reads r ON r.name=? AND r.peer=u.name
                               LEFT JOIN grants g ON u.name=g.name AND g.requester=? AND u.heartbeat>?
                               AND g.remaining>0 AND g.until>? AND NOT EXISTS
                               (SELECT 1 FROM jobs WHERE worker=u.name AND state IN ('running','waiting'))
                               WHERE u.name!=? AND u.digest IS NOT NULL ORDER BY u.name""",
                               now-20,me,me,me,now-15,now+150,me),
                    messages=messages[::-1],
                    jobs=rows("""SELECT id,worker,kind,model,state,result,elapsed FROM jobs
                              WHERE owner=? ORDER BY id DESC LIMIT 8""", me))
    if op == "submit":
        target = field(data, "worker")
        kind = field(data, "kind")
        require(kind in ("ai", "c") and target != me)
        model = field(data, "model", 128) if kind == "ai" else ""
        require(one("SELECT 1 FROM users WHERE name=? AND heartbeat>? AND offer=? AND model=?",
                    target, now-15, kind, model), "Исполнитель недоступен")
        require(one("""SELECT 1 FROM grants WHERE name=? AND requester=? AND remaining>0 AND until>?
                    AND NOT EXISTS(SELECT 1 FROM jobs WHERE worker=? AND state IN ('waiting','running'))""",
                    target,me,now+150,target), "Нет разрешения или узел занят")
        payload = field(data, "payload", 8192 if kind == "ai" else 32768)
        require(db.execute("UPDATE users SET balance=balance-1 WHERE name=? AND balance>0", (me,)).rowcount,
                "Недостаточно баллов")
        cur = db.execute("""INSERT INTO jobs(owner,worker,kind,model,payload,state,deadline)
                            VALUES(?,?,?,?,?,'waiting',?)""", (me, target, kind, model, payload, now+90))
        job_id = cur.lastrowid
        db.execute("INSERT INTO ledger(name,job,event,delta,created) VALUES(?,?,'reserve',-1,?)",(me,job_id,now))
        return {"id": job_id}
    if op == "take":
        kind = field(data, "kind")
        require(kind in ("ai", "c"))
        model = field(data, "model", 128) if kind == "ai" else ""
        grant = one("SELECT * FROM grants WHERE name=?", me)
        require(grant and grant["remaining"] and grant["until"]>now+150,"Сеанс завершён")
        db.execute("UPDATE users SET heartbeat=?,offer=?,model=? WHERE name=?", (now, kind, model, me))
        if one("SELECT 1 FROM jobs WHERE worker=? AND state='running'", me):
            return {}
        job = one("""SELECT id,kind,payload FROM jobs WHERE worker=? AND kind=? AND model=? AND state='waiting'
                     ORDER BY id LIMIT 1""", me, kind, model)
        if not job:
            return {}
        db.execute("UPDATE jobs SET state='running',deadline=? WHERE id=?", (now+150, job["id"]))
        db.execute("UPDATE grants SET remaining=remaining-1 WHERE name=?", (me,))
        return dict(job)
    if op == "pause":
        pause(db,me)
        return {}
    if op in ("cancel", "finish", "fail"):
        require(type(data.get("id")) is int and 0 < data["id"] < 2**63)
        job = one("SELECT * FROM jobs WHERE id=?", data["id"])
        require(job and job["owner" if op == "cancel" else "worker"] == me)
        if op == "cancel":
            require(job["state"] == "waiting", "Задание уже взято")
            settle(db, job, "cancelled")
        elif job["state"] == "running":
            if op == "finish":
                settle(db, job, "done", field(data, "result", 65536), now-job["deadline"]+150)
            else:
                settle(db, job, "failed")
        else:
            require(job["state"] in ("done", "failed", "expired"))
        return {}
    raise ValueError("Нет такой операции")


def application(db):
    app = web.Application(client_max_size=420000)
    limits = {}

    async def cleanup(_app):
        async def sweep():
            while True:
                with db:
                    expire(db,int(time.time()))
                await asyncio.sleep(5)
        task = asyncio.create_task(sweep())
        yield
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    app.cleanup_ctx.append(cleanup)

    async def api(request):
        token = request.headers.get("Authorization", "")
        if not token.startswith("Bearer "):
            raise web.HTTPUnauthorized()
        if request.content_type != "application/json":
            raise web.HTTPUnsupportedMediaType()
        op = request.match_info["op"]
        worker = token.startswith("Bearer worker_")
        try:
            data = await request.json()
            require(isinstance(data, dict))
            now = int(time.time())
            with db:
                db.execute("BEGIN IMMEDIATE")
                expire(db, now)
                query = ("SELECT name FROM grants WHERE digest=?" if worker else
                         "SELECT name FROM users WHERE digest=?")
                user = db.execute(query, (digest(token[7:]),)).fetchone()
                if not user:
                    raise web.HTTPUnauthorized()
                if op != "pause" and worker != (op in ("take","finish","fail")):
                    raise web.HTTPForbidden()
                me = user["name"]
                start, count = limits.get((me,worker), (now,0))
                if now-start >= 10:
                    start,count=now,0
                if count >= 40:
                    raise web.HTTPTooManyRequests()
                limits[me,worker]=start,count+1
                if op in ("submit","send"):
                    nonce=field(data,"nonce",64)
                    fingerprint=digest(json.dumps(data,sort_keys=True))
                    previous=db.execute("SELECT fingerprint,response FROM receipts WHERE name=? AND op=? AND nonce=?",
                                        (me,op,nonce)).fetchone()
                    if previous:
                        if previous["fingerprint"] != fingerprint:
                            raise web.HTTPConflict()
                        response=json.loads(previous["response"])
                    else:
                        response=dispatch(db,me,op,data,now)
                        db.execute("INSERT INTO receipts VALUES(?,?,?,?,?)",
                                   (me,op,nonce,fingerprint,json.dumps(response)))
                else:
                    response=dispatch(db, me, op, data, now)
            return web.json_response(response, headers={"Cache-Control": "no-store"})
        except (ValueError, RecursionError, UnicodeError) as exc:
            return web.json_response({"error": str(exc)[:120]}, status=400)

    async def page(request):
        return web.FileResponse(HERE / (request.path[1:] or "index.html"), headers={
            "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'",
            "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer"})

    for path in ("/", "/app.js", "/style.css"):
        app.router.add_get(path, page)
    app.router.add_post("/api/{op}", api)
    return app


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser()
    cli.add_argument("--db", type=Path, default=Path.home()/".local/state/tropo-community/pilot.sqlite")
    cli.add_argument("--add")
    cli.add_argument("--revoke")
    cli.add_argument("--host", default="127.0.0.1")
    cli.add_argument("--port", type=int, default=8765)
    cli.add_argument("--cert")
    cli.add_argument("--key")
    args = cli.parse_args()
    args.db.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    store = database(args.db)
    if args.add:
        print(member(store, args.add))
    elif args.revoke:
        with store:
            store.execute("UPDATE users SET digest=NULL WHERE name=?", (args.revoke,))
            dispatch(store, args.revoke, "pause", {}, int(time.time()))
    else:
        ctx = None
        if args.cert and args.key:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(args.cert, args.key)
        elif args.host != "127.0.0.1":
            cli.error("Для сетевого доступа задайте --cert и --key")
        web.run_app(application(store), host=args.host, port=args.port, ssl_context=ctx, access_log=None)
