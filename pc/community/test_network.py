import asyncio
import uuid
import unittest

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

import hub
import worker


class Network(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db = hub.database(":memory:")
        self.keys = {n:hub.member(self.db, n) for n in ("anya","boris","third")}
        self.client = TestClient(TestServer(hub.application(self.db)))
        await self.client.start_server()

    async def asyncTearDown(self):
        await self.client.close()
        self.db.close()

    async def call(self, name, op, status=200, **args):
        if op in ("submit","send"):
            args.setdefault("nonce",uuid.uuid4().hex)
        r = await self.client.post("/api/"+op, headers={"Authorization":"Bearer "+self.keys.get(name,"x")}, json=args)
        self.assertEqual(r.status,status)
        if status == 200:
            return await r.json()

    async def test_privacy(self):
        await self.call("bad","chat",401)
        await self.call("anya","send",body="everyone")
        await self.call("anya","send",body="private",peer="boris")
        for a,b,want in [("third","","everyone"),("anya","boris","private"),("boris","anya","private")]:
            self.assertEqual([m["body"] for m in (await self.call(a,"chat",peer=b))["messages"]],[want])
        self.assertFalse((await self.call("third","chat",peer="boris"))["messages"])

    async def issue(self,name="boris",limit=1):
        self.keys[name+"-pc"]=(await self.call(name,"grant",requester="anya",limit=limit))["token"]

    async def task(self):
        if not self.db.execute("SELECT 1 FROM grants WHERE name='boris'").fetchone():
            await self.issue(limit=5)
        await self.call("boris-pc","take",kind="ai",model="small")
        return (await self.call("anya","submit",kind="ai",model="small",worker="boris",payload="test"))["id"]

    async def test_payment(self):
        i = await self.task()
        await self.issue("third")
        self.assertFalse(await self.call("third-pc","take",kind="ai",model="small"))
        self.assertEqual((await self.call("boris-pc","take",kind="ai",model="small"))["id"],i)
        await self.call("third-pc","finish",400,id=i,result="fake")
        await asyncio.gather(*(self.call("boris-pc","finish",id=i,result="ok") for _ in range(3)))
        self.assertEqual((await self.call("anya","chat"))["balance"],4)
        self.assertEqual((await self.call("boris","chat"))["balance"],6)
        self.assertEqual((await self.call("third","chat"))["jobs"],[])

    async def test_refund(self):
        for action in ("cancel","fail","pause","expiry"):
            i = await self.task()
            if action == "cancel":
                await self.call("anya","cancel",id=i)
            else:
                await self.call("boris-pc","take",kind="ai",model="small")
                if action == "expiry":
                    self.db.execute("UPDATE jobs SET deadline=0")
                    self.db.commit()
                    await self.call("boris-pc","finish",id=i,result="late")
                else:
                    await self.call("boris-pc",action,id=i)
            self.assertEqual((await self.call("anya","chat"))["balance"],5)
            self.assertEqual((await self.call("boris","chat"))["balance"],5)

    async def test_loopback(self):
        fake = web.Application()
        async def generate(req):
            data = await req.json()
            return web.json_response({"response":data["model"] + ":" + data["prompt"]})
        fake.router.add_post("/api/generate", generate)
        from types import SimpleNamespace
        from unittest.mock import patch
        async with TestServer(fake) as ollama:
            original = worker.aiohttp.ClientSession.post
            def route(session,url,**kw):
                if str(url).startswith("http://127.0.0.1:11434/"):
                    self.assertNotIn("headers",kw)
                    url = ollama.make_url("/api/generate")
                return original(session,url,**kw)
            await self.task()
            args = SimpleNamespace(url=str(self.client.make_url("/")), ca=None, model="small", limit=1)
            with patch.object(worker.aiohttp.ClientSession,"post",route):
                await worker.work(args,self.keys["boris-pc"])
            self.assertEqual((await self.call("anya","chat"))["jobs"][0]["result"],"small:test")

    def test_isolation(self):
        with self.assertRaises(ValueError):
            worker.compiler("untrusted/tag", "test")
        cmd = worker.compiler("sha256:"+"a"*64,"test")
        for flag in ("--network=none","--read-only","--pull=never","--cap-drop=ALL","--cpus=1"):
            self.assertIn(flag,cmd)

    async def test_unread_and_retry(self):
        msg=dict(peer="boris",body="hello",nonce="same")
        a,b=await asyncio.gather(*(self.call("anya","send",**msg) for _ in range(2)))
        self.assertEqual(a,b)
        await self.call("anya","send",409,peer="boris",body="changed",nonce="same")
        state=await self.call("boris","chat")
        self.assertEqual(state["users"][0]["unread"],1)
        state=await self.call("boris","chat",peer="anya",read=True)
        self.assertEqual(state["users"][0]["unread"],0)
        self.assertEqual(len(state["messages"]),1)

    async def test_replay_and_scope(self):
        await self.issue()
        await self.call("boris-pc","chat",403)
        await self.call("boris-pc","grant",403)
        await self.call("boris","take",403,kind="c")
        await self.call("boris-pc","take",kind="c")
        args=dict(kind="c",payload="int i;",worker="boris",nonce="test")
        await self.call("third","submit",400,**args)
        a,b=await asyncio.gather(*(self.call("anya","submit",**args) for _ in range(2)))
        self.assertEqual(a,b)
        await self.call("boris-pc","take",kind="c")
        await self.call("boris-pc","finish",id=a["id"],result="ok")
        await self.call("boris-pc","take",400,kind="c")
        self.assertEqual(await self.call("anya","submit",**args),a)
        self.assertEqual((await self.call("anya","chat"))["balance"],4)
        self.assertEqual((await self.call("boris","chat"))["balance"],6)
        self.assertEqual(self.db.execute("SELECT count(*) FROM ledger").fetchone()[0],2)

    async def test_revoke_running(self):
        i=await self.task()
        await self.call("boris-pc","take",kind="ai",model="small")
        await self.call("boris","pause")
        await self.call("boris-pc","finish",401,id=i,result="late")
        self.assertEqual((await self.call("anya","chat"))["balance"],5)
        self.assertEqual((await self.call("boris","chat"))["balance"],5)

    async def test_grant_expiry(self):
        await self.task()
        with self.db:
            self.db.execute("UPDATE grants SET until=0")
            hub.expire(self.db,1)
        await self.call("boris-pc","take",401,kind="c")
        self.assertEqual((await self.call("anya","chat"))["balance"],5)
