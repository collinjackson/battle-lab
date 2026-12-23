import asyncio, json, random, sys
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import arena_schedule as A  # noqa: E402
import playtest as pt  # noqa: E402
import playtest_bots as pb  # noqa: E402
from test_playtest import MAP, game  # noqa: E402
from test_playtest_bots import ENTRY, USER, setup  # noqa: E402

OP = {"id": "operator", "login": "battle-lab-test"}


def run(c):
    return asyncio.run(c)


def arena(p, reg, **cfg):
    a = A.Arena(p, reg, clock=p.clock, log=lambda *x: None, rng=random.Random(1))
    a.doc["config"].update(on=True, **cfg)
    return a


def test_only_featurable_maps_and_the_pool(tmp_path):
    async def go():
        p, t, reg = setup(tmp_path)
        a = arena(p, reg)
        assert await a.tick() is None   # no maps yet
        # A user's public playtest (featurable), an unlisted one, and the operator's test.
        pub, _ = await p.create(USER, "1.1.1.1", {"map": "7", "games": 2, "cos": ["Sami", "Sami"]})
        unl, _ = await p.create({"id": "43", "login": "b"}, "1.1.1.2", {"map": "9", "games": 2, "visibility": "unlisted"})
        assert pub["featurable"] and not unl["featurable"]
        assert a.candidates() == []   # not finished yet
        for _ in range(4):
            j = await p.claim("stream", game=1) or await p.claim("offline")
            assert (await p.result(j["id"], j["n"], game()))[0]
        assert [c["id"] for c in a.candidates()] == [7]
        # The pool: only a map the store has (never fetched).
        a.doc["config"]["pool"] = [9, 555]
        assert sorted(c["id"] for c in a.candidates()) == [7, 9]
        rec = await a.tick()
        assert rec and rec["arena"] and rec["by"]["twitch_id"] == "operator" and rec["visibility"] == "unlisted"
        assert rec["max_days"] == 20 and len(rec["slots"]) == 2
        if rec["map"]["id"] == 7:
            assert rec["cos"] == ["Sami", "Sami"] and rec["arena"]["source"] == pub["id"]   # the requester's COs
    run(go())


def test_arena_sets_never_hold_up_users(tmp_path):
    async def go():
        p, t, reg = setup(tmp_path)
        p.store.write("awbw/maps/7.json", json.dumps(MAP))
        a = arena(p, reg, pool=[7], ahead=2)
        r1 = await a.tick()
        t[0] += 1
        r2 = await a.tick()
        assert r1 and r2 and await a.tick() is None   # "ahead" sets at most
        assert p.waiting() == 0   # never in the users' queue count
        # No worker but the stream asking for Arena games gets one.
        assert await p.claim("offline", rules=pt.ALL_RULES, bots=["search", "greedy", "learned"]) is None
        assert await p.claim("cloudrun", rules=pt.ALL_RULES, bots=["search", "greedy"]) is None
        assert await p.claim("stream", game=1) is None   # an old runner: featured games only
        # A user's playtest: its featured game 0 goes to the stream first, the rest to the VM worker.
        t[0] += 1
        u, _ = await p.create(USER, "1.1.1.1", {"map": "7", "games": 2})
        assert p.public(u).get("queue_place") == 1   # the Arena's sets don't stand ahead
        j = await p.claim("stream", game=2, arena=True, bots=["search", "greedy"], rules=list(pt.ALL_RULES))
        assert j["id"] == u["id"] and j["n"] == 0
        j = await p.claim("offline")
        assert j["id"] == u["id"]
        j = await p.claim("stream", game=3, arena=True, bots=["search", "greedy"], rules=list(pt.ALL_RULES))
        assert j["id"] == r1["id"] and j["arena"] and j["max_days"] == 20 and j["map_author"] == "someone"
        assert [x["id"] for x in j["lineup"]] == ["search", "greedy"]
        assert p.get(r1["id"])["slots"][0]["game"] == 3
        assert p.public(p.get(r1["id"]))["slots"][0]["arena_game"] == 3
        # Played: the set's record finishes as any playtest's.
        assert (await p.result(r1["id"], 0, game("1")))[0]
        # The Arena's compute counts against the month's cap.
        assert p.budget._doc()["games"].get("arena") == 1
    run(go())


def test_compute_cap_stops_arena_games(tmp_path):
    async def go():
        p, t, reg = setup(tmp_path, cap=0.001)
        p.store.write("awbw/maps/7.json", json.dumps(MAP))
        a = arena(p, reg, pool=[7])
        assert await a.tick()
        assert await p.claim("stream", game=1, arena=True, bots=["search", "greedy"], rules=list(pt.ALL_RULES))
        assert not p.budget.open()
        assert await a.tick() is None   # nothing more queued
        assert await p.claim("stream", game=2, arena=True, bots=["search", "greedy"], rules=list(pt.ALL_RULES)) is None
    run(go())


def test_avoid_and_no_repeat(tmp_path):
    async def go():
        p, t, reg = setup(tmp_path)
        for mid in (7, 8, 9):
            p.store.write(f"awbw/maps/{mid}.json", json.dumps({**MAP, "Name": f"M{mid}"}))
        a = arena(p, reg, pool=[7, 8, 9], ahead=6, no_repeat=2)
        got = []
        for _ in range(6):
            t[0] += 1
            got.append((await a.tick())["map"]["id"])
        for i in range(2, 6):
            assert got[i] not in got[i - 2:i]
        # The runner's recent maps are skipped.
        j = await p.claim("stream", game=1, arena=True, bots=["search", "greedy"], rules=list(pt.ALL_RULES), avoid=[got[0]])
        assert j["maps_id"] != got[0]
    run(go())


def test_arena_sets_keep_off_the_idle_sets_maps(tmp_path):
    """2026-12-23: idle set 4f6f5b729c, then Arena set b431ba9464, both on Dawn of Thought (191084):
    the Arena's scheduler didn't know the idle sets' maps. It now keeps off the last no_repeat idle
    sets' maps and any idle set still queued, unless nothing else is left."""
    class FakeIdle:
        def __init__(self, keys):
            self.keys, self.asked = keys, []

        def recent_maps(self, sets):
            self.asked.append(sets)
            return set(self.keys)

    async def go():
        p, t, reg = setup(tmp_path)
        for mid in (7, 8, 9):
            p.store.write(f"awbw/maps/{mid}.json", json.dumps({**MAP, "Name": f"M{mid}"}))
        a = arena(p, reg, pool=[7, 8, 9], ahead=6, no_repeat=1)
        a.idle = FakeIdle({"7", "8"})
        for _ in range(3):
            t[0] += 1
            r = await a.tick()
            assert r["map"]["id"] == 9   # 7 and 8 are the idle sets' maps
            a.doc["recent"] = []          # (only the idle sets' maps in the way)
        assert a.idle.asked == [1, 1, 1]
        a.idle = FakeIdle({"7", "8", "9"})
        t[0] += 1
        assert (await a.tick())["map"]["id"] in (7, 8, 9)   # every map shown: still a set
    run(go())


def test_outside_bots_need_the_arena_flag(tmp_path):
    async def go():
        p, t, reg = setup(tmp_path)
        p.store.write("awbw/maps/7.json", json.dumps(MAP))
        reg.upsert(ENTRY)
        assert reg.get("stub")["arena"] is False   # off unless set
        with pytest.raises(ValueError):
            A.clean_config({"lineups": [["stub", "search"]]}, A.CONFIG, p.cos, reg)
        reg.upsert({**ENTRY, "arena": True})
        cfg = A.clean_config({"lineups": [["stub", "search"]], "pool": [7]}, A.CONFIG, p.cos, reg)
        with pytest.raises(ValueError):
            A.clean_config({"lineups": [["stub", "stub"]]}, A.CONFIG, p.cos, reg)
        a = arena(p, reg)
        a.doc["config"].update(cfg, on=True, cos=["Andy", "Sami"])
        rec = await a.tick()
        assert rec["lineup"] == [{"outside": "stub"}, {"house": "search"}] and rec["outside"]["name"] == "stub"
        # The stream gets it only when it plays outside seats, and only while the flag holds.
        assert await p.claim("stream", game=1, arena=True, bots=["search"], rules=list(pt.ALL_RULES)) is None
        reg.upsert({**ENTRY, "arena": False})
        assert await p.claim("stream", game=1, arena=True, bots=["search", "outside"], rules=list(pt.ALL_RULES)) is None
        reg.upsert({**ENTRY, "arena": True})
        j = await p.claim("stream", game=1, arena=True, bots=["search", "outside"], rules=list(pt.ALL_RULES))
        assert j and j["lineup"][0]["kind"] == "outside"
        # The flag taken away mid-game: the relay stops passing its moves on.
        p.runner = object()
        reg.upsert({**ENTRY, "arena": False})
        assert await p.outside_act(j["id"], j["n"], {}) == (None, "not allowed in the Arena")
    run(go())


def test_playtest_only_bots_can_never_get_the_flag():
    with pytest.raises(ValueError):
        pb.clean_entry({**ENTRY, "name": "juggermaster", "arena": True}, pt.FUNDS, ["Andy", "Sami"], 40, 1000)
    e = pb.clean_entry({**ENTRY, "name": "juggermaster"}, pt.FUNDS, ["Andy", "Sami"], 40, 1000)
    assert e["arena"] is False and not pb.arena_ok({**e, "arena": True})
    ok = pb.clean_entry({**ENTRY, "arena": True}, pt.FUNDS, ["Andy", "Sami"], 40, 1000)
    assert pb.arena_ok(ok) and not pb.arena_ok({**ok, "hidden": True}) and not pb.arena_ok({**ok, "enabled": False})
    with pytest.raises(ValueError):
        pb.clean_entry({**ENTRY, "arena": "yes"}, pt.FUNDS, ["Andy"], 40, 1000)


def test_switch_off_schedules_nothing(tmp_path):
    async def go():
        p, t, reg = setup(tmp_path)
        p.store.write("awbw/maps/7.json", json.dumps(MAP))
        a = A.Arena(p, reg, clock=p.clock, log=lambda *x: None)
        a.doc["config"]["pool"] = [7]
        assert a.config["on"] is False and await a.tick() is None
    run(go())


def test_operator_routes(tmp_path):
    async def go():
        p, t, reg = setup(tmp_path)
        a = A.Arena(p, reg, clock=p.clock, log=lambda *x: None)
        app = web.Application()
        A.routes(app, a, worker_token="tok")
        H = {"Authorization": "Bearer tok"}
        async with TestClient(TestServer(app)) as c:
            assert (await c.get("/playtest/admin/arena")).status == 401
            assert (await c.post("/playtest/admin/arena", json={"on": True})).status == 401
            r = await c.post("/playtest/admin/arena", headers=H, json={"pool": [7], "maps": {"7": MAP}, "tick": True})
            d = await r.json()
            assert r.status == 200 and d["config"]["pool"] == [7] and d["config"]["on"] is False and d["scheduled"]
            assert json.loads(p.store.read("awbw/maps/7.json"))["Name"] == MAP["Name"]
            assert (await c.post("/playtest/admin/arena", headers=H, json={"lineups": [["nobody", "search"]]})).status == 400
            d = await (await c.get("/playtest/admin/arena", headers=H)).json()
            assert d["candidates"] == [{"id": 7, "source": None}] and len(d["queued"]) == 1
        again = A.Arena(p, reg)
        again.load()
        assert again.config["pool"] == [7] and again.doc["n"] == 1
    run(go())
