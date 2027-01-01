"""The bot API (server/bot_api.py, docs/bot-api.md): a bot of registry mode "session" plays by picking from the
legal actions it is offered. Games go through libaw's real referee; the bot here is a few lines."""
import asyncio, copy, gzip, io, json, os, re, sys, time, urllib.error, urllib.request
from pathlib import Path
from types import SimpleNamespace

import pytest
from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer

from test_playtest_bots import _bin, _libaw_data, run  # noqa: F401  (sets the paths)
import app as appmod
import bot_api
import playtest as pt
import playtest_bots as pb

ADMIN = "operator-token-for-tests"
FIELD = {"Name": "Session Field", "Author": "tests", "Terrain Map": [[42, 39, 1], [1, 34, 1], [34, 1, 34], [1, 34, 1], [1, 44, 47]], "Predeployed Units": []}
pytestmark = pytest.mark.skipif(not (_bin() and b"--legal" in Path(_bin()).read_bytes() and _libaw_data()), reason="needs awbw-replay with --legal (libaw) and libaw's data")


class Bot:
    """A client: `call` gives (status, body, headers)."""

    def __init__(self, http, base, key):
        self.http, self.base, self.key, self.n = http, base, key, 0

    async def call(self, method, path, body=None, key=None, raw=None):
        async with self.http.request(method, self.base + path, data=raw if raw is not None else None if body is None else json.dumps(body),
                                     headers={"Authorization": f"Bearer {key or self.key}", "Content-Type": "application/json"}) as r:
            return r.status, await r.json(), r.headers

    async def ok(self, *a, **kw):
        status, doc, _ = await self.call(*a, **kw)
        assert status == 200, (a, status, doc)
        return doc

    async def code(self, *a, **kw):
        status, doc, _ = await self.call(*a, **kw)
        return status, doc.get("error", {}).get("code")

    async def turn(self, but=()):
        """The next game waiting for this bot's move: (path, observation)."""
        for _ in range(400):
            for g in (await self.ok("GET", "/games"))["games"]:
                if g["phase"] == "PLAYING" and g["currentPlayerId"] == g["playerId"] and g["gameId"] not in but:
                    p = f"/games/{g['gameId']}"
                    return p, await self.ok("GET", p + "/observation")
            await asyncio.sleep(0.05)
        raise AssertionError("no turn came")

    async def lease(self, p, worker="w1"):
        l = await self.ok("POST", p + "/lease", {"workerId": worker})
        return {"workerId": worker, "generation": l["generation"]}

    def decision(self, version, lease, **choice):
        self.n += 1
        return {"submissionId": f"s-{self.n}", "expectedVersion": version, **lease, **choice}

    async def options(self, p, version, query, **args):
        out, cursor = [], 0
        while cursor is not None:
            d = await self.ok("POST", p + "/options", {"expectedVersion": version, "query": query, "args": {**args, "cursor": cursor}})
            assert len(d["options"]) <= 24 and d["version"] == version
            out, cursor = out + d["options"], d["nextCursor"]
        return out

    async def end(self, p, o, lease):
        return await self.ok("POST", p + "/actions", self.decision(o["version"], lease, operation="END_TURN"))

    async def play(self, done, turns=10 ** 6):
        """Whole turns: capture or walk on with every unit, build, end the turn."""
        while turns and not done():
            games = (await self.ok("GET", "/games"))["games"]
            g = next((g for g in games if g["phase"] == "PLAYING" and g["currentPlayerId"] == g["playerId"]), None)
            if not g:
                await asyncio.sleep(0.05)
                continue
            turns -= 1
            p = f"/games/{g['gameId']}"
            o, lease, tried = await self.ok("GET", p + "/observation"), await self.lease(p), set()
            while o["phase"] == "PLAYING" and o["battlefield"]["currentPlayerId"] == o["playerId"]:
                b, pick = o["battlefield"], None
                for u in b["units"]:
                    if u["ownerId"] == o["playerId"] and not u["hasActed"] and u["id"] not in tried:
                        tried.add(u["id"])
                        best = {"CAPTURE": 0, "ATTACK": 1, "WAIT": 2}
                        opts = [x for x in await self.options(p, o["version"], "UNIT", unitId=u["id"]) if x["actions"][-1]["type"] in best]
                        pick = min(opts, key=lambda x: (best[x["actions"][-1]["type"]], -len(x["actions"][0].get("path", []))), default=None)
                        if pick:
                            break
                pick = pick or next((x for x in await self.options(p, o["version"], "PRODUCTION") if x["actions"][0]["unitType"] == "INFANTRY"), None)
                sub = self.decision(o["version"], lease, **({"optionId": pick["optionId"]} if pick else {"operation": "END_TURN"}))
                d = await self.ok("POST", p + "/actions", sub)
                assert d["committedVersion"] == d["observation"]["version"] > o["version"] and d["duplicate"] is False and "runtime" not in d["observation"]
                o = d["observation"]


def world(test, tmp_path, monkeypatch, days=3, games=2, **tune):
    """Runs test(w) beside a relay with the session bot "caller" on both seats of a playtest, claimed once it is online.
    w: .bot, .other (another bot's client), .p, .pid, .api, .start() -> the game's task."""
    data = _libaw_data()
    terrain, units, cos = (json.loads((data / f).read_text()) for f in ("terrain.json", "units.json", "cos.json"))
    monkeypatch.setattr(pt, "MAX_DAYS", days)

    async def go():
        async def fetch(mid):
            return FIELD
        p = pt.Playtests(appmod.LocalStore(tmp_path), _bin(), fetch_map=fetch, terrain=terrain, cos=list(cos), log=lambda *a: None)
        reg = pb.Registry(p.store, pt.FUNDS, p.cos, pt.MAX_SIDE, pt.MAX_AREA, log=lambda *a: None)
        p.bots, p.credits, p.budget = reg, pb.Credits(p.store), pb.Budget(p.store)
        runner = p.runner = pb.HostedRunner(p, reg, _bin(), 0, None, pb.Tokens(), terrain, units, cos, log=lambda *a: None)
        keys = [(await runner.api_bots.change("add", name, "test", owner="Someone"))[1] for name in ("caller", "other")]
        rec, err = await p.create({"id": "operator", "login": "t"}, "127.0.0.1", {"map": "7", "bot": "caller", "games": games, "cos": ["Andy", "Sami"]})
        assert err is None, err
        for k, v in {"setup_idle_s": 0.2, **tune}.items():      # a bot that takes no part in the CO step holds up no test
            assert hasattr(runner.api, k)
            setattr(runner.api, k, v)
        relay = web.Application()
        pb.routes(relay, reg, p.credits, worker_token=ADMIN, runner=runner)
        async with TestServer(relay, host="127.0.0.1") as rs, ClientSession() as http:
            runner.http, runner.port = http, rs.port
            base = str(rs.make_url("")).rstrip("/") + bot_api.PREFIX
            tasks = []

            async def start():
                await w.bot.ok("GET", "/games")
                got = await runner.tick()
                assert len(got) == 1
                tasks.extend(got)
                return got[0]
            w = SimpleNamespace(bot=Bot(http, base, keys[0]), other=Bot(http, base, keys[1]), p=p, pid=rec["id"], api=runner.api, runner=runner, reg=reg, start=start)
            try:
                await asyncio.wait_for(test(w), 120)
            finally:
                for g in runner.games.values():
                    g.abort = "the test is over"
                for s in w.api.seats.values():
                    if s.mine:
                        s.fut.set_result(None)
                await asyncio.gather(*tasks, return_exceptions=True)
    run(go())


def test_entry():
    e = pb.clean_entry({"name": "caller", "author": "A", "mode": "session"}, pt.FUNDS, ["Andy"], 40, 1000)
    assert e["endpoint"] is None and e["token_secret"] == "playtest-bot-caller"
    for more in ({"rules": {"fog": True}}, {"arena": True}):
        with pytest.raises(ValueError):
            pb.clean_entry({"name": "caller", "author": "A", "mode": "session", **more}, pt.FUNDS, ["Andy"], 40, 1000)


def test_games_wait_for_the_bot_then_play_to_the_end(tmp_path, monkeypatch):
    async def test(w):
        assert await w.runner.tick() == []      # it has never called
        assert w.p.recs[w.pid]["rules"]["banned"] == pt.unit_list(list(bot_api.BANS))
        for _ in range(2):
            t = await w.start()
            await asyncio.gather(w.bot.play(t.done), t)
        rec = w.p.get(w.pid)
        assert rec["status"] == "done" and w.p.strikes_of(w.pid) == []
        g = json.loads(gzip.decompress(w.p.store.read_bytes(f"playtest/g/{w.pid}-0.json.gz")))
        kinds = {s.get("type") for t in g["turns"] for s in t.get("steps") or []}
        assert {"build", "capture"} <= kinds
        listed = (await w.bot.ok("GET", "/games"))["games"]
        assert len(listed) == 4 and {x["phase"] for x in listed} == {"GAME_OVER"} and {x["runtime"]["status"] for x in listed} == {"COMPLETE"}
        o = await w.bot.ok("GET", f"/games/{listed[0]['gameId']}/observation")
        assert o["endReason"] and o["phase"] == "GAME_OVER"
        p = f"/games/{listed[0]['gameId']}"
        assert await w.bot.code("POST", p + "/lease", {"workerId": "w1"}) == (409, "BOT_GAME_NOT_ACTIVE")
        assert await w.bot.code("POST", p + "/options", {"expectedVersion": o["version"], "query": "POWER", "args": {}}) == (409, "BOT_GAME_NOT_ACTIVE")
    world(test, tmp_path, monkeypatch)


def test_keys_and_other_bots_games(tmp_path, monkeypatch):
    async def test(w):
        assert await w.bot.code("GET", "/me", key="not-a-key-0123456789") == (401, "BOT_INVALID_KEY")
        me = (await w.bot.ok("GET", "/me"))["bot"]
        assert me["enabled"] is True and me["maxGames"] == 1 and me["username"] == "caller"
        await w.start()
        p, o = await w.bot.turn()
        assert (await w.other.ok("GET", "/games"))["games"] == []
        for method, path, body in (("GET", "/observation", None), ("POST", "/lease", {"workerId": "w1"}), ("GET", "/submissions/x", None)):
            assert await w.other.code(method, p + path, body) == (404, "BOT_GAME_NOT_FOUND")
        assert await w.bot.code("GET", "/nothing") == (404, "BOT_ROUTE_NOT_FOUND")
        assert await w.bot.code("GET", p + "/submissions/never-sent") == (404, "BOT_SUBMISSION_NOT_FOUND")
    world(test, tmp_path, monkeypatch)


def test_records_and_keys(tmp_path, monkeypatch):
    async def test(w):
        url = w.bot.base.removesuffix(bot_api.PREFIX) + "/playtest/admin/api-bots"

        async def admin(token=ADMIN, **body):
            async with w.bot.http.request("POST" if body else "GET", url, json=body or None, headers={"Authorization": f"Bearer {token}"}) as r:
                return r.status, await r.json()
        denied = lambda key=None: w.bot.code("GET", "/games", key=key)
        assert (await admin(token="wrong"))[0] == 401
        kept = w.p.store.read("playtest/api-bots.json")
        assert w.bot.key not in kept and "sha256" in kept and w.bot.key not in w.p.store.read("playtest/bots.json")
        status, doc = await admin()
        assert status == 200 and "sha256" not in json.dumps(doc)
        b = next(b for b in doc["bots"] if b["name"] == "caller")
        assert b["owner"] == "Someone" and b["enabled"] is True and b["key"]["hint"] == w.bot.key[-4:] and [x["what"] for x in b["log"]] == ["add"]
        assert (await w.bot.ok("GET", "/me"))["bot"]["id"] == b["id"]
        # A new key ends the old one at once.
        status, doc = await admin(do="rotate", name="caller", by="someone")
        old, w.bot.key = w.bot.key, doc["key"]
        assert status == 200 and await denied(old) == (401, "BOT_INVALID_KEY")
        await w.bot.ok("GET", "/games")
        # Off: refused, and no game starts for it.
        await admin(do="off", name="caller")
        assert await denied() == (401, "BOT_INVALID_KEY") and await w.runner.tick() == []
        await admin(do="on", name="caller")
        await w.bot.ok("GET", "/games")
        status, doc = await admin(do="revoke", name="caller")
        assert "key" not in doc and doc["bot"]["key"] is None and await denied() == (401, "BOT_INVALID_KEY")
        assert [(x["what"], x["by"]) for x in doc["bot"]["log"]] == [("add", "test"), ("rotate", "someone"), ("off", "operator"), ("on", "operator"), ("revoke", "operator")]
        for body in ({"do": "add", "name": "caller", "owner": "X"}, {"do": "add", "name": "new"}, {"do": "off", "name": "nobody"}, {"do": "sell", "name": "caller"}):
            assert (await admin(**body))[0] == 400
        # Another instance reads the same records; one that can't be read is never written over.
        assert (await type(w.runner.api_bots)(w.p.store, w.reg).all()).keys() == w.runner.api_bots.bots.keys()
        w.p.store.write("playtest/api-bots.json", "{half")
        with pytest.raises(ValueError):
            await w.runner.api_bots.change("on", "caller", "test")
        assert w.p.store.read("playtest/api-bots.json") == "{half"
    world(test, tmp_path, monkeypatch)


def test_a_submission_is_played_once(tmp_path, monkeypatch):
    async def test(w):
        await w.start()
        p, o = await w.bot.turn()
        lease = await w.bot.lease(p)
        inf = next(x for x in await w.bot.options(p, o["version"], "PRODUCTION") if x["actions"][0]["unitType"] == "INFANTRY")
        assert inf["cost"] == 1000
        sub = w.bot.decision(o["version"], lease, optionId=inf["optionId"])
        # The same request many times at once, as after a lost answer.
        got = await asyncio.gather(*[w.bot.ok("POST", p + "/actions", sub) for _ in range(6)])
        assert sorted(d["duplicate"] for d in got) == [False] + [True] * 5
        assert {d["committedVersion"] for d in got} == {o["version"] + 1}
        after = got[0]["observation"]["battlefield"]
        assert len([u for u in after["units"] if u["ownerId"] == "p1"]) == 1
        assert after["players"][0]["funds"] == o["battlefield"]["players"][0]["funds"] - 1000
        r = await w.bot.ok("GET", f"{p}/submissions/{sub['submissionId']}")
        assert (r["status"], r["committedVersion"], r["version"]) == ("COMMITTED", o["version"] + 1, o["version"] + 1)
        await w.bot.ok("DELETE", p + "/lease", lease)
        assert (await w.bot.ok("POST", p + "/actions", sub))["duplicate"] is True    # a confirmation needs no lease
        for other in ({**sub, "optionId": "opt_x"}, {**sub, "expectedVersion": 99}, {**{k: v for k, v in sub.items() if k != "optionId"}, "operation": "END_TURN"}):
            assert await w.bot.code("POST", p + "/actions", other) == (409, "BOT_IDEMPOTENCY_CONFLICT")
        # The end of a turn too: sent again, it doesn't end the next one.
        lease, o = await w.bot.lease(p), got[0]["observation"]
        end = w.bot.decision(o["version"], lease, operation="END_TURN")
        d = await w.bot.ok("POST", p + "/actions", end)
        assert d["observation"]["battlefield"]["currentPlayerId"] == "p2" and d["observation"]["battlefield"]["players"][1]["funds"] > 0
        q, o2 = await w.bot.turn()
        assert q != p and o2["playerId"] == "p2"
        await w.bot.end(q, o2, await w.bot.lease(q))
        _, o3 = await w.bot.turn()
        d = await w.bot.ok("POST", p + "/actions", end)
        assert d["duplicate"] is True and d["observation"]["version"] == o3["version"] and d["observation"]["battlefield"]["currentPlayerId"] == "p1"
    world(test, tmp_path, monkeypatch)


def test_two_different_submissions_for_one_position(tmp_path, monkeypatch):
    async def test(w):
        await w.start()
        p, o = await w.bot.turn()
        lease = await w.bot.lease(p)
        build = (await w.bot.options(p, o["version"], "PRODUCTION"))[0]
        got = await asyncio.gather(*[w.bot.call("POST", p + "/actions", w.bot.decision(o["version"], lease, **x)) for x in ({"optionId": build["optionId"]}, {"operation": "END_TURN"})])
        assert sorted(s for s, _, _ in got)[0] == 200 and sorted(s for s, _, _ in got)[1] in (409, 429)
        after = await w.bot.ok("GET", p + "/observation")
        built, ended = len(after["battlefield"]["units"]), after["battlefield"]["currentPlayerId"] == "p2"
        assert after["version"] == o["version"] + 1 and (built, ended) in ((1, False), (0, True))
    world(test, tmp_path, monkeypatch)


def test_stale_versions_and_illegal_choices(tmp_path, monkeypatch):
    async def test(w):
        await w.start()
        p, o = await w.bot.turn()
        lease, v = await w.bot.lease(p), o["version"]
        old = (await w.bot.options(p, v, "PRODUCTION"))[0]["optionId"]
        act = lambda **k: w.bot.code("POST", p + "/actions", w.bot.decision(k.pop("version", v), lease, **k))
        assert await act(version=v + 1, operation="END_TURN") == (409, "BOT_VERSION_CONFLICT")
        assert await act(optionId="opt_made_up") == (409, "BOT_OPTION_EXPIRED")
        assert await act(operation="RESIGN") == (409, "BOT_ACTION_REJECTED")
        assert await act(operation="WIN") == (400, "BOT_BAD_REQUEST")
        assert await act(operation="END_TURN", optionId=old) == (400, "BOT_BAD_REQUEST")
        assert await act(operation="END_TURN", action={"type": "end_turn"}) == (400, "BOT_BAD_REQUEST")
        assert await act(version="7", operation="END_TURN") == (400, "BOT_BAD_VERSION")
        inf = next(x for x in await w.bot.options(p, v, "PRODUCTION") if x["actions"][0]["unitType"] == "INFANTRY")
        d = await w.bot.ok("POST", p + "/actions", w.bot.decision(v, lease, optionId=inf["optionId"]))
        v = d["observation"]["version"]
        assert await act(version=v - 1, optionId=old) == (409, "BOT_VERSION_CONFLICT")
        assert await act(optionId=old) == (409, "BOT_OPTION_EXPIRED")       # another version's option
        q = lambda **b: w.bot.code("POST", p + "/options", {"expectedVersion": v, **b})
        assert await q(expectedVersion=v - 1, query="POWER", args={}) == (409, "BOT_VERSION_CONFLICT")
        assert await q(query="EVERYTHING", args={}) == (400, "BOT_BAD_REQUEST")
        assert await q(query="UNIT", args={}) == (409, "BOT_BAD_TOOL_ARGUMENTS")
        assert await q(query="POWER", args={"destination": {"x": 0, "y": 0}}) == (409, "BOT_BAD_TOOL_ARGUMENTS")
        assert await q(query="POWER", args={"cursor": 100001}) == (409, "BOT_BAD_TOOL_ARGUMENTS")
        mine = d["observation"]["battlefield"]["units"][0]["id"]
        assert await q(query="UNIT", args={"unitId": mine, "destination": {"x": 99, "y": 0}}) == (409, "BOT_BAD_TOOL_ARGUMENTS")
        assert await w.bot.code("POST", p + "/options", raw="[1]") == (400, "BOT_BAD_REQUEST")
        assert await w.bot.code("POST", p + "/options", raw=json.dumps({"x": "y" * (257 << 10)})) == (413, "PAYLOAD_TOO_LARGE")
        await w.bot.end(p, d["observation"], lease)
        q2, o2 = await w.bot.turn()
        assert await w.bot.code("POST", q2 + "/options", {"expectedVersion": o2["version"], "query": "UNIT", "args": {"unitId": mine}}) == (409, "BOT_UNIT_NOT_OWNED")
        assert await act(version=v + 1, operation="END_TURN") == (409, "BOT_NOT_YOUR_TURN")
        assert w.p.strikes_of(w.pid) == []
    world(test, tmp_path, monkeypatch)


def test_leases(tmp_path, monkeypatch):
    async def test(w):
        await w.start()
        p, o = await w.bot.turn()
        now = [w.api.clock()]
        w.api.clock = lambda: now[0]
        a = await w.bot.lease(p, "one")
        assert await w.bot.lease(p, "one") == a                            # renewed, same generation
        assert (await w.bot.ok("GET", p + "/observation"))["runtime"]["status"] == "THINKING"
        assert await w.bot.code("POST", p + "/lease", {"workerId": "two"}) == (409, "BOT_WORKER_BUSY")
        now[0] += 50
        assert (await w.bot.ok("POST", p + "/heartbeat", a))["expiresAt"] == int((now[0] + 60) * 1000)
        now[0] += 61
        end = w.bot.decision(o["version"], a, operation="END_TURN")
        assert await w.bot.code("POST", p + "/actions", end) == (409, "BOT_LEASE_EXPIRED")
        b = await w.bot.lease(p, "two")                                    # taken over
        assert b["generation"] > a["generation"]
        assert await w.bot.code("POST", p + "/actions", end) == (409, "BOT_WORKER_BUSY")
        await w.bot.ok("POST", p + "/pause", {})
        assert await w.bot.code("POST", p + "/lease", {"workerId": "two"}) == (409, "BOT_PAUSED")
        assert (await w.bot.ok("POST", p + "/resume", {}))["runtime"]["status"] == "WAITING"
        assert await w.bot.code("POST", p + "/heartbeat", b) == (409, "BOT_LEASE_EXPIRED")
        c = await w.bot.lease(p, "one")
        assert (await w.bot.ok("POST", p + "/actions", {**end, **c}))["duplicate"] is False     # the refused decision, under a new lease
        assert await w.bot.ok("DELETE", p + "/lease", c) == {"ok": True}
    world(test, tmp_path, monkeypatch)


def test_a_new_client_goes_on_mid_turn(tmp_path, monkeypatch):
    async def test(w):
        await w.start()
        p, o = await w.bot.turn()
        inf = next(x for x in await w.bot.options(p, o["version"], "PRODUCTION") if x["actions"][0]["unitType"] == "INFANTRY")
        sub = w.bot.decision(o["version"], await w.bot.lease(p), optionId=inf["optionId"])
        lost = asyncio.ensure_future(w.bot.call("POST", p + "/actions", sub))
        while (await w.bot.call("GET", f"{p}/submissions/{sub['submissionId']}"))[0] == 404:
            await asyncio.sleep(0.01)
        lost.cancel()       # played, and the client never sees the answer
        async with ClientSession() as http:
            again = Bot(http, w.bot.base, w.bot.key)
            again.n = 100
            d = await again.ok("POST", p + "/actions", sub)
            assert len(d["observation"]["battlefield"]["units"]) == 1
            await again.end(p, d["observation"], await again.lease(p))
    world(test, tmp_path, monkeypatch)


def test_a_silent_bots_turn_ends_with_a_strike(tmp_path, monkeypatch):
    async def test(w):
        t = await w.start()
        p, o = await w.bot.turn()
        assert o["rules"]["turnTimeLimitSeconds"] == 1
        await asyncio.sleep(1.3)
        o2 = await w.bot.ok("GET", p + "/observation")
        assert o2["version"] > o["version"] and o2["battlefield"]["currentPlayerId"] == "p2"
        assert await w.bot.code("POST", p + "/actions", w.bot.decision(o["version"], await w.bot.lease(p), operation="END_TURN")) == (409, "BOT_NOT_YOUR_TURN")
        await asyncio.gather(w.bot.play(t.done), t)     # the game goes on
        assert w.p.get(w.pid)["slots"][0]["state"] == "done"
        assert [s["kind"] for s in w.p.strikes_of(w.pid)] == ["late"], w.p.strikes_of(w.pid)
    world(test, tmp_path, monkeypatch, days=2, turn_s=1)


def test_a_workers_game_gives_the_bot_its_turns_time(tmp_path, monkeypatch):
    async def test(w):
        """A game with another bot in the other seat, as the playtest worker plays it (Playtests.outside_act)."""
        await w.p.cancel(w.pid)
        rec, err = await w.p.create({"id": "operator", "login": "t"}, "127.0.0.1", {"map": "7", "bots": ["caller", "other"], "games": 2, "cos": ["Andy", "Sami"]})
        assert err is None, err
        assert await w.p.claim("offline", rules=("units",), bots=["greedy", pt.OUTSIDE, pt.OUTSIDE2]) is None    # neither bot is online
        await w.bot.ok("GET", "/games"), await w.other.ok("GET", "/games")
        job = await w.p.handed(await w.p.claim("offline", rules=("units",), bots=["greedy", pt.OUTSIDE, pt.OUTSIDE2]))
        start = pb.start_turn(job["map"], rec["map"]["armies"], job["cos"], 1000, w.runner.terrain, w.runner.units, w.runner.co_table)
        asked = asyncio.ensure_future(w.p.outside_act(rec["id"], 0, {"state": start, "player_id": 1, "powers": True, "banned": job["banned"]}, "1"))
        p, o = await w.bot.turn()
        assert o["rules"]["turnTimeLimitSeconds"] == 1 and [g["currentPlayerId"] for g in (await w.other.ok("GET", "/games"))["games"]] in (["p1"], [None])
        assert await asked == (None, "no answer in time")
        assert [s["kind"] for s in w.p.strikes_of(rec["id"])] == ["late"]
        # The worker's word on the result ends it for the bot too, and a request still open is no strike.
        w.api.turn_s = 30
        asked = asyncio.ensure_future(w.p.outside_act(rec["id"], 0, {"state": start, "player_id": 1, "powers": True, "banned": job["banned"]}, "1"))
        await w.bot.turn()
        await w.p.fail(rec["id"], 0, "stopped")
        o = await w.bot.ok("GET", p + "/observation")
        assert (o["phase"], o["winnerId"], o["endReason"]) == ("GAME_OVER", None, "ABORTED")
        assert (await asked)[0] is None and len(w.p.strikes_of(rec["id"])) == 1
    world(test, tmp_path, monkeypatch, turn_s=1)


def test_the_request_budget(tmp_path, monkeypatch):
    async def test(w):
        for _ in range(5):
            await w.bot.ok("GET", "/games")
        status, doc, headers = await w.bot.call("GET", "/games")
        assert (status, doc["error"]["code"]) == (429, "BOT_RATE_LIMITED") and 1 <= int(headers["Retry-After"]) <= 60
        await w.other.ok("GET", "/games")       # another bot's budget is its own
    world(test, tmp_path, monkeypatch, per_minute=5)


def test_requests_held_open(tmp_path, monkeypatch):
    """A bot's own flood is turned away; other bots don't notice."""
    monkeypatch.setattr(bot_api, "AT_ONCE", 3)
    monkeypatch.setattr(bot_api, "BODY_S", 0.5)

    async def test(w):
        await w.start()
        p, _ = await w.bot.turn()

        async def slow():
            yield b"{"
            await asyncio.sleep(30)
        held = [asyncio.create_task(w.bot.code("POST", p + "/lease", raw=slow())) for _ in range(3)]
        await asyncio.sleep(0.2)
        status, doc, headers = await w.bot.call("GET", "/games")
        assert (status, doc["error"]["code"], headers["Retry-After"]) == (429, "BOT_RATE_LIMITED", "1")
        await w.other.ok("GET", "/games")
        assert await asyncio.gather(*held) == [(400, "BOT_BAD_REQUEST")] * 3
        await w.bot.ok("GET", "/games")
    world(test, tmp_path, monkeypatch)


def test_previews(tmp_path, monkeypatch):
    async def test(w):
        await w.start()
        p, o = await w.bot.turn()
        inf = next(x for x in await w.bot.options(p, o["version"], "PRODUCTION") if x["actions"][0]["unitType"] == "INFANTRY")
        v = (await w.bot.ok("POST", p + "/preview", {"expectedVersion": o["version"], "optionId": inf["optionId"]}))["preview"]
        assert v["estimated"] is True and len(v["projectedBattlefield"]["units"]) == 1 and v["actions"] == inf["actions"]
        assert (await w.bot.ok("GET", p + "/observation"))["battlefield"]["units"] == []       # nothing was played
    world(test, tmp_path, monkeypatch)


def test_choosing_a_co_is_closed(tmp_path, monkeypatch):
    async def test(w):
        await w.start()
        p, o = await w.bot.turn()
        c = await w.bot.ok("GET", p + "/cos")
        assert c["selectedCoId"] == "andy" and c["ready"] is True and {"sturm-awbw", "vonbolt"} <= {x["id"] for x in c["cos"]}
        assert await w.bot.code("POST", p + "/co", {"expectedVersion": c["version"], "coId": "max"}) == (409, "BOT_GAME_ALREADY_STARTED")
        assert await w.bot.code("POST", p + "/ready", {"expectedVersion": c["version"], "ready": True}) == (409, "BOT_GAME_ALREADY_STARTED")
    world(test, tmp_path, monkeypatch)


def test_von_bolt_has_no_free_power():
    data = _libaw_data()
    terrain, units, cos = (json.loads((data / f).read_text()) for f in ("terrain.json", "units.json", "cos.json"))
    start = pb.start_turn(FIELD, [{"code": "os", "country": "Orange Star"}, {"code": "bm", "country": "Blue Moon"}], ["Von Bolt", "No CO"], 1000, terrain, units, cos)
    a, b = start["gameState"]["players"]
    assert a["players_co_max_power"] == a["players_co_max_spower"] == 10 * pb.STAR and b["players_co_max_spower"] == 0

    async def powers(meter):
        a["players_co_power"] = meter
        api = bot_api.BotApi(None, None, None, _bin(), terrain, units, cos)
        return [x["power"] for x in (await api._legal({"state": start, "powers": True}))["actions"] if x["type"] == "power"]
    assert run(powers(0)) == [] and run(powers(10 * pb.STAR)) == ["S"]


USER = {"id": "5", "login": "someone"}


def test_names_and_owners(tmp_path, monkeypatch):
    async def test(w):
        async def add(name, owner="Someone", **kw):
            try:
                await w.runner.api_bots.change("add", name, "test", owner=owner, **kw)
            except ValueError as e:
                return str(e)
        for name in ("flakbot-54", "f1akb0t", "juggermaster2", "greedy", "greedy-", "0ther", "jake-man", "Caller", "x", "a" * 32, "<b>", "a b", "\u0430bc"):
            assert await add(name), name
        for owner in ("", "a\nb", "a\u202eb", "x" * 61):
            assert await add("fine", owner), owner
        assert await add("fine", hidden="yes") and w.reg.get("fine") is None
        assert await add("fine", "<img src=x>") is None     # shown as text (web/map-playtest.js el())
    world(test, tmp_path, monkeypatch)


def test_anyone_may_pick_a_bot_that_is_online(tmp_path, monkeypatch):
    async def test(w):
        w.p.worker_bots = None
        ask = lambda **kw: w.p.create(USER, "10.0.0.1", {"map": "7", "bot": "other", "games": 2, "cos": "Andy", **kw})
        listed = lambda: {b["name"]: b for b in w.reg.public()}
        assert listed()["other"]["up"] is False and listed()["other"]["note"] == "By Someone. Runs on its owner's computer, unranked."
        assert "offline" in (await ask())[1][1]
        await w.other.ok("GET", "/me")
        assert listed()["other"]["up"] is True and listed()["caller"]["up"] is False
        rec, err = await ask()
        assert err is None and w.p.public(rec)["lineup"][0]["session"] is True and "notice" not in w.p.public(rec)
        assert set(bot_api.BANS) <= set(rec["rules"]["banned"])
        # Its day: games played and waiting count.
        w.reg.doc["bots"]["other"]["caps"]["per_day"] = 3
        assert (await ask())[1][0] == 429
        w.reg.doc["bots"]["other"]["caps"]["per_day"] = 20
        monkeypatch.setattr(pt, "SESSION_QUEUE", 1)
        assert (await ask())[1][0] == 503
        monkeypatch.setattr(pt, "SESSION_QUEUE", 9)
        await w.runner.api_bots.change("hide", "other", "test")
        assert "other" not in listed() and (await ask())[1] == (400, "No such bot.")
        await w.runner.api_bots.change("show", "other", "test")
        assert (await ask())[1] is None
        await w.runner.api_bots.change("off", "other", "test")
        assert "other" not in listed() and "offline" in (await ask())[1][1]
    world(test, tmp_path, monkeypatch)


def test_a_bot_that_goes_away(tmp_path, monkeypatch):
    async def test(w):
        later = [0]
        w.api.clock = w.p.clock = lambda: time.time() + later[0]
        # Both seats: the game ends, and the other one waits.
        t = await w.start()
        p, _ = await w.bot.turn()
        later[0] = 100          # quiet, but it may be thinking
        await asyncio.sleep(2.2)
        assert not t.done()
        later[0] = bot_api.GONE_S + 1
        await asyncio.wait_for(t, 15)
        rec = w.p.get(w.pid)
        assert [s["state"] for s in rec["slots"]] == ["failed", "pending"]
        assert w.p.public(rec)["notice"] == "caller went offline during a game. caller is offline. Games wait up to an hour for it to come back."
        await w.p.drop_offline()
        assert rec["slots"][1]["state"] == "pending"
        later[0] = pt.SESSION_WAIT_S + 60
        await w.p.drop_offline()
        rec = w.p.get(w.pid)
        assert rec["status"] == "failed" and w.pid not in w.p.recs
        assert rec["error"] == "2 of 2 games couldn't be played. caller went offline during a game. caller stayed offline."
        o = await w.bot.ok("GET", p + "/observation")
        assert (o["phase"], o["endReason"]) == ("GAME_OVER", "ABORTED")
        # One seat, in a game the worker plays. One such game at a time.
        await w.other.ok("GET", "/me")
        sets = [(await w.p.create({"id": "operator", "login": "t"}, "", {"map": "7", "bots": [b, "greedy"], "games": 2, "cos": "Andy"}))[0] for b in ("caller", "other")]
        claim = lambda: w.p.claim("offline", rules=("units",), bots=["greedy", pt.OUTSIDE])
        job = await claim()
        assert job and await claim() is None
        start = pb.start_turn(job["map"], sets[0]["map"]["armies"], job["cos"], 1000, w.runner.terrain, w.runner.units, w.runner.co_table)
        asked = asyncio.ensure_future(w.p.outside_act(job["id"], 0, {"state": start, "player_id": 1, "powers": True, "banned": job["banned"]}))
        await w.bot.turn()
        await w.runner.api_bots.change("off", "caller", "test")     # turned off: gone at once
        assert await asyncio.wait_for(asked, 10) == (None, bot_api.GONE)
        assert w.p.get(job["id"])["slots"][0]["state"] == "failed"
        assert await w.p.outside_act(job["id"], 0, {"state": start}) == (None, "no such game")
        assert (await claim())["id"] == sets[1]["id"]
    world(test, tmp_path, monkeypatch)


# Every action there is, on one board. Columns, as a map file's: a silo at (2, 0), a Pipe Seam at (4, 1), sea from x = 6.
YARD = {"Name": "Yard", "Author": "tests", "Predeployed Units": [],
        "Terrain Map": [[42, 1, 34, 39], [34, 1, 1, 1], [111, 1, 1, 1], [1, 1, 1, 1], [1, 113, 1, 1], [1, 1, 1, 47], [28] * 4, [28] * 4, [28] * 4]}
YARD_UNITS = [("Infantry", 1, 0, 1), ("Infantry", 1, 0, 2), ("Tank", 1, 3, 1), ("Tank", 1, 3, 2), ("APC", 1, 1, 2), ("Mech", 1, 1, 3), ("Sub", 1, 7, 0), ("Sub", 1, 8, 3),
              ("Stealth", 1, 2, 3), ("Stealth", 1, 5, 0), ("Black Boat", 1, 6, 0), ("Tank", 2, 4, 2), ("Infantry", 1, 1, 2), ("APC", 1, 3, 3)]


def yard(terrain, units, cos):
    m = {**YARD, "Predeployed Units": [{"Country Code": ("os", "bm")[p - 1], "Unit X": x, "Unit Y": y, "Unit ID": units[k]["id"]} for k, p, x, y in YARD_UNITS]}
    state = pb.start_turn(m, [{"code": "os", "country": "Orange Star"}, {"code": "bm", "country": "Blue Moon"}], ["Andy", "Sami"], 1000, terrain, units, cos)
    u = state["gameState"]["units"]
    u[4]["units_cargo1_units_id"] = u[12]["units_id"]       # the last Infantry rides in the APC
    u[7]["units_sub_dive"] = u[9]["units_sub_dive"] = "Y"
    u[0]["units_hit_points"] = u[3]["units_hit_points"] = u[9]["units_hit_points"] = 5
    state["gameState"]["players"][0].update(players_co_power=10 ** 6, players_funds=30000)
    return state


def test_every_action_moving_and_standing_still(tmp_path, monkeypatch):
    async def test(w):
        await w.p.cancel(w.pid)
        rec, err = await w.p.create({"id": "operator", "login": "t"}, "127.0.0.1", {"map": "7", "bots": ["caller", "greedy"], "games": 2, "cos": ["Andy", "Sami"]})
        assert err is None, err
        await w.bot.ok("GET", "/games")
        job = await w.p.handed(await w.p.claim("offline", rules=("units",), bots=["greedy", pt.OUTSIDE]))
        state = yard(w.runner.terrain, w.runner.units, w.runner.co_table)
        asked = asyncio.ensure_future(w.p.outside_act(job["id"], 0, {"state": state, "player_id": 1, "powers": True, "banned": []}))
        p, o = await w.bot.turn()
        seat = next(iter(w.api.seats.values()))
        seat.ctx.update(banned=[], deletes=True, dives=True, seams=True)
        b, v, native = o["battlefield"], o["version"], {}
        at = {u["id"]: (u["x"], u["y"]) for u in b["units"]}
        riding = next(u["cargo"] for u in b["units"] if u["type"] == "APC")
        mine = [u["id"] for u in b["units"] if u["ownerId"] == "p1" and u["id"] not in riding]
        groups = [(i, x) for i in mine for x in await w.bot.options(p, v, "UNIT", unitId=i)]
        groups += [(None, x) for q in ("PRODUCTION", "POWER") for x in await w.bot.options(p, v, q)]
        tile = lambda c: (c["x"], c["y"])
        near = lambda a, c: abs(a[0] - c[0]) + abs(a[1] - c[1]) == 1
        got = {}
        for uid, x in groups:
            acts = x["actions"]
            kinds, last = [a["type"] for a in acts], acts[-1]
            whole = kinds[0] in ("ATTACK", "ATTACK_STRUCTURE", "LOAD", "JOIN", "BUILD", "ACTIVATE_POWER", "DELETE_UNIT")
            assert len(kinds) == 1 or (len(kinds) == 2 and kinds[0] == "MOVE" and kinds[1] != "MOVE" and not whole), kinds
            assert kinds != ["MOVE"]
            path = [tile(c) for c in acts[0].get("path", [])]
            if path:
                assert path[0] == at[uid] and acts[0]["unitId"] == uid and all(near(a, c) for a, c in zip(path, path[1:]))
            end = path[-1] if path else at.get(uid)
            fields = set(last) - {"type"}
            k = last["type"]
            if k in ("ATTACK", "ATTACK_STRUCTURE"):
                assert fields == {"unitId", "path", "targetId"}
                assert near(end, at[last["targetId"]] if k == "ATTACK" else next((s["x"], s["y"]) for s in b["structures"] if s["id"] == last["targetId"]))
            elif k == "LOAD":
                assert fields == {"unitId", "transportId", "path"} and end == at[last["transportId"]]
            elif k == "JOIN":
                assert fields == {"unitId", "targetId", "path"} and end == at[last["targetId"]]
            elif k == "UNLOAD":
                assert fields == {"transportId", "unitId", "to"} and last["transportId"] == uid and last["unitId"] in riding and near(end, tile(last["to"]))
            elif k == "LAUNCH_MISSILE":
                assert fields == {"unitId", "target"} and end == (2, 0) and set(last["target"]) == {"x", "y"}
            elif k == "BLACK_BOAT_REPAIR":
                assert fields == {"unitId", "targetId"} and near(end, at[last["targetId"]])
            elif k == "BUILD":
                assert fields == {"propertyId", "unitType"} and x["cost"] > 0
            elif k == "ACTIVATE_POWER":
                assert fields == {"power"} and last["power"] in ("COP", "SCOP")
            else:
                assert fields == {"unitId"} and last["unitId"] == uid
            moving = len(path) > 1
            if (k, moving) not in got:
                got[k, moving] = x["actions"]
        both = {"ATTACK", "ATTACK_STRUCTURE", "WAIT", "CAPTURE", "SUPPLY", "UNLOAD", "DIVE", "SURFACE", "CLOAK", "DECLOAK", "BLACK_BOAT_REPAIR"}
        want = {(k, m) for k in both for m in (True, False)} | {("LOAD", True), ("JOIN", True), ("LAUNCH_MISSILE", True), ("BUILD", False), ("ACTIVATE_POWER", False), ("DELETE_UNIT", False)}
        assert set(got) == want, (want - set(got), set(got) - want)
        # A preview says the same, for each of them.
        for acts in got.values():
            uid = next((i for i, x in groups if x["actions"] == acts), None)
            again = await w.bot.options(p, v, "UNIT", unitId=uid) if uid else [x for q in ("PRODUCTION", "POWER") for x in await w.bot.options(p, v, q)]
            oid = next(x["optionId"] for x in again if x["actions"] == acts)
            assert (await w.bot.ok("POST", p + "/preview", {"expectedVersion": v, "optionId": oid}))["preview"]["actions"] == acts
        # What it is submitted as is what it said.
        i, x = next((i, x) for i, x in groups if x["actions"][-1]["type"] == "UNLOAD" and len(x["actions"]) == 2)
        oid = next(y["optionId"] for y in await w.bot.options(p, v, "UNIT", unitId=i) if y["actions"] == x["actions"])
        sent = asyncio.ensure_future(w.bot.call("POST", p + "/actions", w.bot.decision(v, await w.bot.lease(p), optionId=oid)))
        action, why = await asked
        assert why is None and action["then"]["type"] == "unload" and action["then"]["to"] == list(tile(x["actions"][1]["to"])) and action["path"] == [list(tile(c)) for c in x["actions"][0]["path"]]
        sent.cancel()
    world(test, tmp_path, monkeypatch)


def test_what_an_enemy_transport_carries(tmp_path, monkeypatch):
    """Without fog its cargo is listed, marked, and never a target. In fog the state comes without it, and nothing hints at it."""
    async def test(w):
        await w.p.cancel(w.pid)
        rec, err = await w.p.create({"id": "operator", "login": "t"}, "127.0.0.1", {"map": "7", "bots": ["caller", "greedy"], "games": 2, "cos": ["Andy", "Sami"]})
        assert err is None, err
        await w.bot.ok("GET", "/games")
        job = await w.p.handed(await w.p.claim("offline", rules=("units",), bots=["greedy", pt.OUTSIDE]))
        state = yard(w.runner.terrain, w.runner.units, w.runner.co_table)
        u = state["gameState"]["units"]
        # Mine: an APC with the Mech inside. Theirs: the APC beside my Tank at (3, 2), with an Infantry whose own x and y are old.
        u[4]["units_cargo1_units_id"] = u[5]["units_id"]
        u[13]["units_cargo1_units_id"] = u[12]["units_id"]
        for x in (u[12], u[13]):
            x["units_players_id"] = u[11]["units_players_id"]
        for x in (u[5], u[12]):
            x["units_carried"] = "Y"
        asked = asyncio.ensure_future(w.p.outside_act(job["id"], 0, {"state": state, "player_id": 1, "powers": True, "banned": []}))
        p, o = await w.bot.turn()
        seat, v = next(iter(w.api.seats.values())), o["version"]
        units = {x["id"]: x for x in o["battlefield"]["units"]}
        key = lambda i: bot_api.unit_key(u[i])
        assert len(units) == len(u)
        mine, mech, theirs, inf = (units[key(i)] for i in (4, 5, 13, 12))
        assert mine["cargo"] == [mech["id"]] and mech["carriedBy"] == mine["id"] and mech["cargo"] == []
        assert theirs["cargo"] == [inf["id"]] and inf["carriedBy"] == theirs["id"] and (inf["x"], inf["y"]) == (theirs["x"], theirs["y"]) == (3, 3)
        assert {i for i, x in units.items() if "carriedBy" in x} == {mech["id"], inf["id"]}
        assert not {"submerged", "cloaked", "combatAttackBonus"} & (set(inf) | set(theirs)) and "cargo" not in inf and "cargo" not in units[key(11)]
        # A target is what stands on the tile: the APC, never who is inside.
        got = [x for i, c in units.items() if c["ownerId"] == "p1" and "carriedBy" not in c for x in await w.bot.options(p, v, "UNIT", unitId=i)]
        targets = {a["targetId"] for x in got for a in x["actions"] if a["type"] == "ATTACK"}
        assert theirs["id"] in targets and not targets & {mech["id"], inf["id"]}
        status, doc = (await w.bot.call("POST", p + "/options", {"expectedVersion": v, "query": "UNIT", "args": {"unitId": inf["id"]}}))[:2]
        assert status == 409 and doc["error"]["code"] == "BOT_UNIT_NOT_OWNED"
        # A bot written before this, such as the guide's, decides the same with and without the new units and fields.
        monkeypatch.setenv("BATTLE_LAB_BOT_KEY", "k")
        guide, offers = {"__name__": "guide"}, {i: await w.bot.options(p, v, "UNIT", unitId=i) for i, c in units.items() if c["ownerId"] == "p1"}
        exec(GUIDE.split("## A whole bot")[1].split("```python\n")[1].split("```")[0], guide)
        guide["options"] = lambda game, version, query, **args: offers[args["unitId"]] if query == "UNIT" else []
        before = copy.deepcopy(o)
        before["battlefield"]["units"] = [{k: x for k, x in c.items() if k != "carriedBy" and (k != "cargo" or c["ownerId"] == "p1")} for c in before["battlefield"]["units"] if c["id"] != inf["id"]]
        picks = []
        for seen in (o, before):
            passed, chosen = set(), []
            while x := guide["choose"]("/games/g", seen, passed):
                chosen.append(x["optionId"])
            picks.append(chosen)
        assert picks[0] == picks[1] and picks[0]
        # What a move leads to says the same.
        oid = next(x["optionId"] for x in got if x["actions"][-1]["type"] == "WAIT" and len(x["actions"]) == 2)
        after = (await w.bot.ok("POST", p + "/preview", {"expectedVersion": v, "optionId": oid}))["preview"]["projectedBattlefield"]
        assert next(x for x in after["units"] if x["id"] == inf["id"])["carriedBy"] == theirs["id"]
        # The view in fog has neither the unit nor its id. An id without its unit, or a passenger without its transport, isn't passed on either.
        def hidden(cargo, gone):
            fog = copy.deepcopy(state)
            fog["gameState"]["units"][13]["units_cargo1_units_id"] = cargo
            del fog["gameState"]["units"][gone]
            b = bot_api.board(fog, 1, 1, seat.ctx, w.api.tables)["units"]
            assert not any(x["ownerId"] == "p2" and ("cargo" in x or "carriedBy" in x) for x in b) and inf["id"] not in [x["id"] for x in b]
        hidden(0, 12), hidden(u[12]["units_id"], 12), hidden(u[12]["units_id"], 13)
        asked.cancel()
    world(test, tmp_path, monkeypatch)


GUIDE = (Path(__file__).resolve().parent.parent / "docs/bot-api.md").read_text()


def test_the_guides_bot_plays(tmp_path, monkeypatch):
    """The whole bot at the end of docs/bot-api.md, run as its reader would, in both seats."""
    async def test(w):
        script = tmp_path / "bot.py"
        script.write_text(GUIDE.split("## A whole bot")[1].split("```python\n")[1].split("```")[0])
        env = {**os.environ, "BATTLE_LAB_BOT_URL": w.bot.base, "BATTLE_LAB_BOT_KEY": w.bot.key}
        proc = await asyncio.create_subprocess_exec(sys.executable, str(script), env=env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        try:
            while not w.api.online("caller"):
                await asyncio.sleep(0.1)
            got = await w.runner.tick()
            await asyncio.wait_for(asyncio.gather(*got), 90)
            lines = [(await asyncio.wait_for(proc.stdout.readline(), 15)).decode() for _ in range(2)]
        finally:
            proc.kill()
            await proc.wait()
        assert all(re.match(r"bl-\S+-p[12] (won|lost|no winner) ", x) for x in lines), lines
        rec = w.p.get(w.pid)
        assert rec["slots"][0]["state"] == "done" and w.p.strikes_of(w.pid) == []
        g = json.loads(gzip.decompress(w.p.store.read_bytes(f"playtest/g/{w.pid}-0.json.gz")))
        assert {"build", "capture"} <= {s.get("type") for t in g["turns"] for s in t.get("steps") or []}
    world(test, tmp_path, monkeypatch, days=4)


def test_a_rerun_of_the_guides_bot_repeats_move_for_move(tmp_path, monkeypatch):
    """The guide's bot on both seats, then the set again: the same luck, the same botSeed for each seat, the same games."""
    async def test(w):
        script = tmp_path / "bot.py"
        script.write_text(GUIDE.split("## A whole bot")[1].split("```python\n")[1].split("```")[0])
        env = {**os.environ, "BATTLE_LAB_BOT_URL": w.bot.base, "BATTLE_LAB_BOT_KEY": w.bot.key}
        proc = await asyncio.create_subprocess_exec(sys.executable, str(script), env=env, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)

        async def play(pid):
            for _ in range(2):
                await asyncio.wait_for(asyncio.gather(*await w.runner.tick()), 60)
            rec = w.p.get(pid)
            assert rec["status"] == "done" and w.p.strikes_of(pid) == []
            games = [json.loads(gzip.decompress(w.p.store.read_bytes(f"playtest/g/{pid}-{n}.json.gz")))["turns"] for n in range(2)]
            # Between games of the set the bots swap seats; a seat's seed goes with the game and the player.
            seeds = {(int(g["gameId"].split("-")[2]), g["playerId"]): g["botSeed"] for g in (await w.bot.ok("GET", "/games"))["games"] if g["gameId"].startswith(f"bl-{pid}-")}
            return rec, games, seeds
        try:
            while not w.api.online("caller"):
                await asyncio.sleep(0.1)
            rec, first, seeds = await play(w.pid)
            again, err = await w.p.create({"id": "operator", "login": "t"}, "127.0.0.1", {"rerun": w.pid})
            assert err is None, err
            _, second, same = await play(again["id"])
        finally:
            proc.kill()
            await proc.wait()
        assert len(seeds) == 4 == len(set(seeds.values())) and seeds == same and all(re.fullmatch(r"[0-9a-f]{16}", x) for x in seeds.values())
        assert first[0] != first[1] and first == second
        # Nothing of the seeds themselves, nor the tag they are made from.
        tags = {pt.bot_tag(x) for s in rec["slots"] for x in pt.slot_seeds(s)}
        assert not tags & set(seeds.values())
        o = await w.bot.ok("GET", f"/games/{(await w.bot.ok('GET', '/games'))['games'][0]['gameId']}/observation")
        assert o["botSeed"] in seeds.values()
    world(test, tmp_path, monkeypatch, days=4)


def test_a_bots_seeds_are_not_public_while_it_plays(tmp_path, monkeypatch):
    async def test(w):
        t = await w.start()
        p, o = await w.bot.turn()
        assert o["botSeed"] == w.p.seat_seeds(w.p.recs[w.pid]["slots"][0])[int(o["playerId"][1])]
        assert all("seeds" not in s for s in w.p.public(w.p.recs[w.pid])["slots"])
        assert not t.done()
    world(test, tmp_path, monkeypatch)


def test_the_guides_bot_reads_a_plain_move_with_or_without_its_wait(monkeypatch):
    monkeypatch.setenv("BATTLE_LAB_BOT_KEY", "k")
    bot = {"__name__": "guide"}
    exec(GUIDE.split("## A whole bot")[1].split("```python\n")[1].split("```")[0], bot)
    step = {"type": "MOVE", "unitId": "u", "path": [{"x": 0, "y": 0}, {"x": 1, "y": 0}]}
    seen = {"playerId": "p1", "version": 1, "battlefield": {"units": [{"id": "u", "ownerId": "p1", "x": 0, "y": 0, "hasActed": False}],
                                                            "properties": [{"x": 5, "y": 0, "ownerId": None}]}}
    wait, new = {"type": "WAIT", "unitId": "u"}, {"type": "SOMETHING_NEW", "unitId": "u"}
    attack = {"type": "ATTACK", "unitId": "u", "path": step["path"], "targetId": "e"}
    for offered, chosen in (([[wait], [step, wait]], 1), ([[wait], [step]], 1), ([[wait], [step, new], [new]], None), ([[step, wait], [attack]], 1), ([[step], [step, {"type": "ATTACK", "unitId": "u", "targetId": "e"}]], 1)):
        opts = [{"optionId": str(i), "actions": a} for i, a in enumerate(offered)]
        bot["options"] = lambda game, version, query, **args: opts if query == "UNIT" else []
        pick = bot["choose"]("/games/g", seen, set())
        assert (pick and int(pick["optionId"])) == chosen, offered


def test_the_guides_bot_waits_out_the_request_limit(monkeypatch):
    """Over the limit it waits as often as it's told to; a server that can't be reached ends it."""
    monkeypatch.setenv("BATTLE_LAB_BOT_KEY", "k")
    bot = {"__name__": "guide"}
    exec(GUIDE.split("## A whole bot")[1].split("```python\n")[1].split("```")[0], bot)
    limit, waits = 25, []

    def urlopen(request, timeout):
        if len(waits) < limit:
            raise urllib.error.HTTPError(request.full_url, 429, "", {"Retry-After": "3"}, io.BytesIO(b"{}"))
        return io.BytesIO(b'{"games": []}')
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(time, "sleep", waits.append)
    assert bot["call"]("GET", "/games") == {"games": []} and waits == [3] * limit

    def lost(request, timeout):
        raise OSError
    waits.clear()
    monkeypatch.setattr(urllib.request, "urlopen", lost)
    with pytest.raises(SystemExit):
        bot["call"]("GET", "/games")
    assert waits == [1, 2, 4, 8, 15, 15, 15, 15, 15, 15]


def test_the_guide_names_everything():
    code = Path(bot_api.__file__).read_text()
    for name in {*re.findall(r'"(BOT_[A-Z_]+|PAYLOAD_TOO_LARGE)"', code)} - {"BOT_CO_DISABLED"} | {*re.findall(r'"type": "([A-Z_]+)"', code)} | {*bot_api.UNIT.values(), *bot_api.PROPERTY.values(), *bot_api.REASON.values()}:
        assert f"`{name}`" in GUIDE, name
    for n in (bot_api.PER_MINUTE, f"{bot_api.AT_ONCE} at once", f"{bot_api.TURN_S:g} seconds", f"{bot_api.GONE_S} seconds"):
        assert str(n) in GUIDE, n
