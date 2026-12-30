"""An outside bot's cap on games at once (caps.at_once) counts its games in every playtest, whoever plays them: the
relay itself, the VM worker or the stream. The rest wait, and a game's place is given back however it ends."""
import asyncio, json

import pytest
from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer

from test_playtest_bots import BOT_TOKEN, ENTRY, _bin, _libaw_data, game, run, setup
import act_stub
import app as appmod
import playtest as pt
import playtest_bots as pb

WORKER = {"rules": pt.ALL_RULES, "bots": ["search", "outside"]}


@pytest.mark.skipif(not (_bin() and _libaw_data()), reason="needs awbw-replay with MATCH_STORYBOARD (libaw) and libaw's data")
def test_a_third_game_waits_then_plays_with_no_lost_turns(tmp_path, monkeypatch):
    data = _libaw_data()
    terrain, units, cos = (json.loads((data / f"{n}.json").read_text()) for n in ("terrain", "units", "cos"))
    m = {"Name": "Stub Field", "Author": "tests", "Terrain Map": [[42, 39, 1], [1, 1, 1], [34, 1, 34], [1, 1, 34], [1, 1, 1], [47, 44, 1]], "Predeployed Units": []}
    monkeypatch.setenv("PLAYTEST_BOT_TOKEN_STUB", BOT_TOKEN)
    monkeypatch.setattr(pt, "MAX_DAYS", 5)
    most, now = [0], set()

    async def go():
        async def fetch(mid):
            return m
        p = pt.Playtests(appmod.LocalStore(tmp_path), _bin(), fetch_map=fetch, terrain=terrain, cos=list(cos), log=lambda *a: None)
        reg = pb.Registry(p.store, pt.FUNDS, p.cos, pt.MAX_SIDE, pt.MAX_AREA, log=lambda *a: None, allow_http=True)
        p.bots, p.credits, p.budget = reg, pb.Credits(p.store), pb.Budget(p.store)

        async def act(r):       # the bot's server: it plays two games at once, and a third gets no answer
            g = (await r.json())["game"]
            now.add(g)
            most[0] = max(most[0], len(now))
            return web.json_response(act_stub.pick((await r.json())["state"])) if len(now) <= 2 else web.json_response({"error": "busy"}, status=503)
        bot = web.Application(client_max_size=8 << 20)
        bot.router.add_post("/act", act)
        bot.router.add_get("/health", lambda r: _ok())
        async with TestServer(bot) as stub:
            url = str(stub.make_url("")).rstrip("/")
            reg.upsert({**ENTRY, "endpoint": url})      # at_once 2
            reg.upsert({**ENTRY, "name": "other", "endpoint": url + "/other", "caps": {"at_once": 1, "per_day": 10}})
            runner = p.runner = pb.HostedRunner(p, reg, _bin(), 0, None, pb.Tokens(), terrain, units, cos, log=lambda *a: None)
            runner.up = lambda e: _true()
            op = {"id": "operator", "login": "battle-lab-test"}
            # One game against an in-house bot, played by the VM worker, then a set of two by the relay: three in all.
            vs, err = await p.create(op, "1.1.1.1", {"map": "7", "games": 2, "bots": ["stub", "flakbot"], "cos": ["Andy", "Sami"]})
            assert err is None, err
            j = await p.claim("offline", **WORKER)
            assert j["id"] == vs["id"]
            now.add("the worker's")
            two, err = await p.create(op, "1.1.1.1", {"map": "7", "games": 2, "bot": "stub", "cos": ["Andy", "Sami"]})
            assert err is None, err
            relay = web.Application()
            relay.router.add_post("/playtest/hosted/{key}/act", runner.act)
            async with TestServer(relay, host="127.0.0.1") as rs, ClientSession() as http:
                runner.http, runner.port = http, rs.port
                first = await runner.tick()
                assert len(first) == 1 and p.playing("stub") == 2
                pub = p.public(p.get(two["id"]))
                assert [s["state"] for s in pub["slots"]] == ["claimed", "pending"]
                assert pub["notice"] == "stub plays 2 games at a time on Battle Lab. The rest wait here until one ends."
                assert await runner.tick() == []
                await asyncio.wait_for(asyncio.gather(*first), 120)
                now.discard(next(x for x in now if x != "the worker's"))
                # Its place is free again, so the third plays.
                last = await runner.tick()
                assert len(last) == 1
                assert "notice" not in p.public(p.get(two["id"]))
                await asyncio.wait_for(asyncio.gather(*last), 120)
        done = p.get(two["id"])
        assert done["status"] == "done" and [s["stats"]["strikes"] for s in done["slots"]] == [0, 0] and p.strikes_of(two["id"]) == []
        assert most[0] == 2 and p.playing("stub") == 1
    run(go())


async def _ok():
    return web.json_response({"ok": True})


async def _true():
    return True


def test_a_full_bot_holds_nobody_else_up(tmp_path):
    async def go():
        p, t, reg = setup(tmp_path)
        reg.upsert({**ENTRY, "caps": {"at_once": 1, "per_day": 10}})
        reg.upsert({**ENTRY, "name": "other"})
        runner = p.runner = pb.HostedRunner(p, reg, "none", 0, None, pb.Tokens(), {}, {}, {}, log=lambda *a: None)
        runner.up, runner.tokens.get, played = (lambda e: _true()), (lambda e: _true()), []

        async def play(key):
            played.append(runner.games[key].entry["name"])
        runner.play = play
        op = {"id": "operator", "login": "op"}
        for body in ({"bots": ["stub", "flakbot"]}, {"bot": "stub"}, {"bots": ["stub", "flakbot"]}, {"bot": "other"}, {"bots": ["flakbot", "flakbot"]}):
            assert (await p.create(op, "1.1.1.1", {"map": "7", "games": 2, "cos": ["Andy", "Sami"], **body}))[1] is None
        assert (await p.claim("offline", **WORKER))["lineup"][0]["name"] == "stub"      # its one place
        await asyncio.gather(*await runner.tick())
        assert played == ["other", "other"]
        for _ in range(2):
            assert [x["kind"] for x in (await p.claim("offline", **WORKER))["lineup"]] == ["house", "house"]    # past the waiting stub games
        assert await p.claim("offline", **WORKER) is None
    run(go())


def test_every_ending_gives_the_place_back(tmp_path):
    async def go():
        p, t, reg = setup(tmp_path)
        reg.upsert({**ENTRY, "caps": {"at_once": 1, "per_day": 100}})
        p.runner = pb.HostedRunner(p, reg, "none", 0, None, pb.Tokens(), {}, {}, {}, log=lambda *a: None)
        op = {"id": "operator", "login": "op"}

        async def start():
            rec, err = await p.create(op, "1.1.1.1", {"map": "7", "games": 2, "bots": ["stub", "flakbot"], "cos": ["Andy", "Sami"]})
            assert err is None, err
            assert (await p.claim("offline", **WORKER))["id"] == rec["id"] and p.playing("stub") == 1
            return rec["id"]
        pid = await start()
        assert (await p.result(pid, 0, game("1")))[0] and p.playing("stub") == 0        # played
        await p.cancel(pid)
        pid = await start()
        assert await p.cancel(pid) and p.playing("stub") == 0                           # cancelled
        pid = await start()
        assert await p.fail(pid, 0, "worker error") and p.playing("stub") == 0          # its worker failed: back in the queue
        assert (await p.claim("offline", **WORKER))["id"] == pid
        # Its worker dies without a word. While it asks for moves the game is alive, however long it takes.
        p.runner.ask = lambda e, b: _move()
        for _ in range(4):
            t[0] += pt.OUTSIDE_TTL - 10
            assert (await p.outside_act(pid, 0, {"state": {"x": 1}}))[0] and await p.claim("offline", **WORKER) is None
        t[0] += pt.OUTSIDE_TTL + 10
        assert (await p.claim("offline", **WORKER))["id"] == pid and p.playing("stub") == 1
        # A restart doesn't count the time since the record was last saved as silence.
        t[0] += pt.OUTSIDE_TTL + 10
        back = pt.Playtests(p.store, "none", terrain=p.terrain, cos=p.cos, clock=p.clock, log=lambda *a: None)
        back.load()
        back._expire(t[0])
        assert back.get(pid)["slots"][0]["state"] == "claimed"
        # The stream, and more than two armies, may be silent for longer.
        s = p.get(pid)["slots"][0]
        for by, teams in (("stream", None), ("offline", {"A": ["1"]})):
            s.update(state="claimed", by=by, at=int(t[0]), heard=int(t[0]))
            p.get(pid)["teams"] = teams
            p._expire(t[0] + pt.OUTSIDE_SLOW_TTL - 10)
            assert s["state"] == "claimed"
            p._expire(t[0] + pt.OUTSIDE_SLOW_TTL + 10)
            assert s["state"] != "claimed"
        p.get(pid)["teams"] = None
        await p.cancel(pid)

        # A relay game that crashes, and a relay that restarts in the middle of one.
        rec, err = await p.create(op, "1.1.1.1", {"map": "7", "games": 2, "bot": "stub", "cos": ["Andy", "Sami"]})
        assert err is None and await p.claim("hosted", rules=("funds",), bot="stub")
        assert await p.claim("hosted", rules=("funds",), bot="stub") is None        # the set's other game waits
        await p.fail(rec["id"], 0, "referee exit 1")
        assert p.playing("stub") == 0 and await p.claim("hosted", rules=("funds",), bot="stub")
        q = pt.Playtests(p.store, "none", terrain=p.terrain, cos=p.cos, clock=p.clock, log=lambda *a: None)
        q.load()
        q.bots = reg
        assert q.playing("stub") == 1       # counted from the records, before and after
        await q.release("hosted")           # HostedRunner.loop's first step
        assert q.playing("stub") == 0 and (await q.claim("hosted", rules=("funds",), bot="stub"))["id"] == rec["id"]
        # The cap is the registry's: raised, the next game starts at once.
        assert not q._outside_free("stub")
        reg.upsert({**ENTRY, "caps": {"at_once": 4, "per_day": 100}})
        assert q._outside_free("stub")
    run(go())


async def _move():
    return {"type": "end_turn"}, None
