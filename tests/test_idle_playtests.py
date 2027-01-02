"""Idle playtests (server/idle_playtests.py): map choice and spacing, idle-only priority, never an Arena
game, the no_train flag, the stream tag, and API bets refused on playtest games. No network."""
import asyncio, gzip, json, random, sys
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import arena_schedule as A  # noqa: E402
import idle_playtests as I  # noqa: E402
import market as mk  # noqa: E402
import playtest as pt  # noqa: E402
import playtest_bots as pb  # noqa: E402
from test_playtest import MAP, game  # noqa: E402
from test_playtest_bots import ENTRY, USER, setup  # noqa: E402

JM = {**ENTRY, "name": "juggermaster", "author": "Eurgg", "awbw": "JuggerMaster_BOT", "caps": {"at_once": 2, "per_day": 10}}
BOTS = ["search", "learned", "greedy", "outside"]
RULES = list(pt.ALL_RULES)


def run(c):
    return asyncio.run(c)


def idle(p, reg, **cfg):
    i = I.Idle(p, reg, clock=p.clock, log=lambda *x: None, rng=random.Random(1))
    i.doc["config"].update(on=True, cos=["Andy", "Sami"], lineups=[["juggermaster", "search"]], reserve_per_day=2, **cfg)
    i._apply()
    return i


async def public_playtest(p, t, mid, user=USER, ip="1.1.1.1", **body):
    rec, err = await p.create(user, ip, {"map": str(mid), "games": 2, "cos": ["Andy", "Sami"], **body})
    assert rec, err
    for _ in range(2):
        j = await p.claim("stream", game=int(t[0])) or await p.claim("offline")
        assert (await p.result(j["id"], j["n"], game()))[0]
    t[0] += 1
    return rec


def gen(i, key, name="Gen"):
    kept, bad = i.add_gen([{"key": key, "name": name, "map_info": {**MAP, "Name": name}, "seed": 5}])
    assert kept == [key] and not bad


def test_maps_public_playtests_then_generated_with_spacing(tmp_path):
    async def go():
        p, t, reg = setup(tmp_path)
        reg.upsert(JM)
        i = idle(p, reg, ahead=10, window_sets=2, window_hours=0)
        assert await i.tick() is None   # no maps yet
        # Public (not only featurable: feature off) counts; unlisted and the operator's don't.
        pub = await public_playtest(p, t, 7)
        p.get(pub["id"])["featurable"] = False   # public but not featurable: still fair game
        p._save(p.get(pub["id"]))
        await public_playtest(p, t, 9, user={"id": "43", "login": "b"}, ip="1.1.1.2", visibility="unlisted")
        assert [c["key"] for c in i.candidates()] == ["7"]
        gen(i, "2026-12-22-gen20-seed1")
        gen(i, "2026-12-22-gen20-seed2")
        got = []
        for _ in range(5):
            t[0] += 1
            r = await i.tick()
            got.append(r["idle"]["key"])
        assert got[0] == "7"   # public maps first
        for k in range(1, 5):
            assert got[k] not in got[max(0, k - 2):k]   # never inside the last window_sets sets
        first = p.get(next(r for r in p.recs.values() if r.get("idle") and r["idle"]["key"] == "7")["id"])
        assert first["idle"]["source"] == pub["id"] and first["cos"] == ["Andy", "Sami"]
        g = next(r for r in p.recs.values() if r.get("idle") and r["map"].get("gen"))
        assert g["map"]["id"] is None and g["map"]["credit"]["text"] == "Generated with awbw-map-generator by Eurgg"
        assert p.map_of(g)["Terrain Map"] == MAP["Terrain Map"]
    run(go())


def test_recent_maps_for_the_arena(tmp_path):
    """The Arena's scheduler keeps off these (arena_schedule.Arena.idle): the last sets' map keys and any
    queued idle set's; the job of a generated map's game names its key ("map_gen") for the runner's
    no-repeat rule."""
    async def go():
        p, t, reg = setup(tmp_path)
        reg.upsert(JM)
        i = idle(p, reg, ahead=1, window_sets=0, window_hours=0)
        gen(i, "2026-12-22-gen20-seed1")
        r = await i.tick()
        assert r["idle"]["key"] == "gen:2026-12-22-gen20-seed1"
        assert i.recent_maps(0) == {"gen:2026-12-22-gen20-seed1"}   # queued
        i.doc["recent"] = [{"key": "191084", "at": 0}, {"key": "5", "at": 0}]
        assert i.recent_maps(1) == {"5", "gen:2026-12-22-gen20-seed1"}
        j = await p.claim("stream", game=1, idle=True, bots=BOTS, rules=RULES)
        assert j and j["map_gen"] == "2026-12-22-gen20-seed1" and j["maps_id"] is None
        # The runner's avoid (its recent map keys, a generated map's as the job named it) skips the set.
        r2 = p.get(r["id"])
        assert await p.claim("stream", game=2, idle=True, bots=BOTS, rules=RULES, avoid=["2026-12-22-gen20-seed1"]) is None
        assert r2["idle"]["gen"] == "2026-12-22-gen20-seed1"
    run(go())


def test_window_in_hours_and_nothing_when_all_recent(tmp_path):
    async def go():
        p, t, reg = setup(tmp_path)
        reg.upsert(JM)
        i = idle(p, reg, ahead=10, window_sets=0, window_hours=6)
        gen(i, "g1")
        assert (await i.tick())["idle"]["key"] == "gen:g1"
        t[0] += 3600
        assert await i.tick() is None   # g1 was shown an hour ago
        t[0] += 6 * 3600
        assert (await i.tick())["idle"]["key"] == "gen:g1"
    run(go())


def test_never_an_arena_game(tmp_path):
    async def go():
        p, t, reg = setup(tmp_path)
        jm = reg.upsert(JM)
        assert jm["arena"] is False and not pb.arena_ok(jm)
        i = idle(p, reg)
        gen(i, "g1")
        rec = await i.tick()
        assert rec and not rec.get("arena") and rec["idle"] and rec["lineup"][0] == {"outside": "juggermaster"}
        # The Arena's claims never get it, nor any other worker.
        assert await p.claim("stream", game=1, arena=True, bots=BOTS, rules=RULES) is None
        assert await p.claim("stream", game=1) is None
        assert await p.claim("offline", rules=RULES, bots=BOTS) is None
        # The Arena scheduler still refuses JuggerMaster in its lineups.
        with pytest.raises(ValueError):
            A.clean_config({"lineups": [["juggermaster", "search"]]}, A.CONFIG, p.cos, reg)
        j = await p.claim("stream", game=2, idle=True, bots=BOTS, rules=RULES)
        assert j and j["idle"] and j["no_train"] and "arena" not in j
        assert j["credits"][0] == "JuggerMaster_BOT by Eurgg"
        assert j["map_credit"]["url"].endswith("npiriou/awbw-map-generator")
        # Its board is tagged as a playtest; the market it gets refuses API bets.
        tag = p.stream_tag(2)
        assert tag["label"] == "Map playtest" and tag["idle"] and tag["no_train"] and tag["id"] == rec["id"]
        assert p.stream_tag(999) is None
        # Played: its kept game says no_train, and nothing counts toward the Arena.
        assert (await p.result(j["id"], j["n"], game()))[0]
        doc = json.loads(gzip.decompress(p.store.read_bytes(f"playtest/g/{j['id']}-{j['n']}.json.gz")))
        assert doc["meta"]["no_train"] is True
        assert p.budget._doc()["games"] == {"idle": 1}
        assert p.public(p.get(rec["id"]))["no_train"] is True
        # Two outside bots can't be scheduled: only kept for later.
        with pytest.raises(ValueError):
            I.clean_config({"lineups": [["commanderwars", "juggermaster"]]}, I.CONFIG, p.cos, reg)
        assert I.clean_config({"later": [["commanderwars", "juggermaster"]]}, I.CONFIG, p.cos, reg)["later"]
    run(go())


def test_idle_only_when_nothing_else_waits(tmp_path):
    async def go():
        p, t, reg = setup(tmp_path)
        reg.upsert(JM)
        p.store.write("awbw/maps/7.json", json.dumps(MAP))
        i = idle(p, reg)
        gen(i, "g1")
        assert await i.tick()
        # A user's playtest waits: no idle game, whatever asks.
        u, _ = await p.create(USER, "1.1.1.1", {"map": "7", "games": 2})
        assert p.public(u)["queue_place"] == 1   # idle sets never stand ahead of a user's
        assert await p.claim("stream", game=1, idle=True, bots=BOTS, rules=RULES) is None
        j = await p.claim("stream", game=1)
        assert j["id"] == u["id"]   # the featured game first
        assert await p.claim("stream", game=2, idle=True, bots=BOTS, rules=RULES) is None
        j2 = await p.claim("offline")
        assert j2["id"] == u["id"]
        # Nothing of a user's waits now (both claimed): the idle game may go.
        j = await p.claim("stream", game=3, idle=True, bots=BOTS, rules=RULES)
        assert j and j["idle"]
    run(go())


def test_never_a_bot_kept_to_its_owner(tmp_path):
    async def go():
        p, t, reg = setup(tmp_path)
        reg.upsert({**JM, "playtests": "owner"})
        i = idle(p, reg)
        gen(i, "2026-12-22-gen20-seed1")
        t[0] += 1
        assert await i.tick() is None
        reg.upsert({**JM, "playtests": "anyone"})
        assert "playtests" not in reg.get("juggermaster") and await i.tick()
    run(go())


def test_only_bots_the_stream_plays(tmp_path):
    """2026-12-23: idle set 6a58bdb54e paired JuggerMaster_BOT with the learned AI, which the stream (bots
    search, greedy, outside) doesn't play: it was never claimed, and with "ahead": 1 nothing else was
    queued. Once the stream has said what it plays, such a set is cancelled and the lineup skipped."""
    async def go():
        p, t, reg = setup(tmp_path)
        reg.upsert(JM)
        i = idle(p, reg)
        i.doc["config"]["lineups"] = [["juggermaster", "learned"], ["juggermaster", "search"]]
        gen(i, "g1")
        gen(i, "g2")
        stuck = await i.tick()
        assert stuck["lineup"][1]["variant"] == "learned"   # the stream hasn't said yet
        assert await p.claim("stream", game=1, idle=True, bots=["search", "greedy", "outside"], rules=RULES) is None
        assert p.stream_bots == {"search", "greedy"}
        t[0] += 1
        r = await i.tick()
        assert p.get(stuck["id"])["status"] == "cancelled"
        assert r and r["lineup"][1]["variant"] == "search"
        j = await p.claim("stream", game=2, idle=True, bots=["search", "greedy", "outside"], rules=RULES)
        assert j and j["id"] == r["id"]
    run(go())


def test_reserve_keeps_room_for_users(tmp_path):
    async def go():
        p, t, reg = setup(tmp_path)
        reg.upsert({**JM, "caps": {"at_once": 1, "per_day": 10}})
        i = idle(p, reg)
        gen(i, "g1")
        assert await i.tick()
        # at_once 1 with one kept for users: never.
        assert await p.claim("stream", game=1, idle=True, bots=BOTS, rules=RULES) is None
        reg.upsert({**JM, "caps": {"at_once": 2, "per_day": 10}})
        assert await p.claim("stream", game=1, idle=True, bots=BOTS, rules=RULES)
        # The day's games: reserve_per_day stays for users.
        for _ in range(7):
            reg.count_game("juggermaster")
        assert reg.used_today("juggermaster") == 8
        assert await p.claim("stream", game=2, idle=True, bots=BOTS, rules=RULES) is None
    run(go())


def test_compute_cap_and_switch(tmp_path):
    async def go():
        p, t, reg = setup(tmp_path, cap=0.001)
        reg.upsert(JM)
        i = I.Idle(p, reg, clock=p.clock, log=lambda *x: None)
        gen(i, "g1")
        assert i.config["on"] is False and await i.tick() is None   # off by default
        i.doc["config"].update(on=True, cos=["Andy", "Sami"], lineups=[["juggermaster", "search"]], reserve_per_day=2)
        i._apply()
        assert await i.tick()
        assert await p.claim("stream", game=1, idle=True, bots=BOTS, rules=RULES)
        assert not p.budget.open()
        assert await p.claim("stream", game=2, idle=True, bots=BOTS, rules=RULES) is None
    run(go())


def test_stream_tag_on_a_users_featured_game(tmp_path):
    async def go():
        p, t, reg = setup(tmp_path)
        p.store.write("awbw/maps/7.json", json.dumps(MAP))
        u, _ = await p.create(USER, "1.1.1.1", {"map": "7", "games": 2})
        j = await p.claim("stream", game=77)
        tag = p.stream_tag(77)
        assert tag["id"] == u["id"] and tag["label"] == "Map playtest" and not tag.get("no_train") and not tag.get("idle")
    run(go())


def test_api_bets_refused_on_playtest_games_desks_allowed():
    t = [1_000_000.0]
    b = mk.Book(clock=lambda: t[0])
    alice = b.account_for_twitch("11", "alice")
    desk = b.account_for_bot("desk-a", label="Desk A")
    b.open_market(5, "Map playtest: A vs B", [("A", "JuggerMaster_BOT"), ("B", "FlakBot")],
                  metadata={"playtest": {"label": "Map playtest", "id": "abc", "credits": []}})
    oa = b.market["outcomes"][0]["id"]
    o, st = b.place(alice, {"side": "buy", "outcome_id": oa, "amount": 10}, "api")
    assert st == 403 and o["error"] == mk.PLAYTEST_API_REFUSED and "map playtest" in o["error"]
    o, st = b.place(alice, {"type": "limit", "side": "buy", "outcome_id": oa, "price": 40, "shares": 10}, "api")
    assert st == 403
    o, st = b.place(desk, {"side": "buy", "outcome_id": oa, "amount": 10}, "api")
    assert st == 200 and o["status"] == "filled"
    o, st = b.place(alice, {"side": "buy", "outcome_id": oa, "amount": 10}, "web")   # the page
    assert st == 200 and o["status"] == "filled"
    # An Arena game: API bets as always.
    b.resolve("A")
    b.open_market(6, "Arena game #6: A vs B", [("A", "A"), ("B", "B")])
    o, st = b.place(alice, {"side": "buy", "outcome_id": b.market["outcomes"][0]["id"], "amount": 10}, "api")
    assert st == 200 and o["status"] == "filled"


def test_market_follows_a_stamped_board():
    async def go():
        class Store:
            def __init__(self):
                self.d = {}
            def read(self, k):
                return self.d.get(k)
            def write(self, k, v):
                self.d[k] = v
        m = mk.Market(Store(), log=lambda *a: None)
        board = {"game": 9, "turn": 0, "exhibition": {"map": "Gen", "playtest": {"label": "Map playtest", "id": "abc", "credits": ["JuggerMaster_BOT by Eurgg", "FlakBot"]},
                                                     "seats": {"1": {"username": "JuggerMaster_BOT"}, "2": {"username": "FlakBot"}}},
                 "start": {"players": [{"id": 1, "team": "1"}, {"id": 2, "team": "2"}]}, "names": {"1": "JuggerMaster_BOT", "2": "FlakBot"}}
        await m.on_board(board)
        assert m.book.market["title"] == "Map playtest: JuggerMaster_BOT vs FlakBot"
        assert m.book.market["metadata"]["playtest"]["id"] == "abc"
    run(go())


def test_operator_routes(tmp_path):
    async def go():
        p, t, reg = setup(tmp_path)
        reg.upsert(JM)
        i = I.Idle(p, reg, clock=p.clock, log=lambda *x: None)
        app = web.Application()
        I.routes(app, i, worker_token="tok")
        H = {"Authorization": "Bearer tok"}
        async with TestClient(TestServer(app)) as c:
            assert (await c.get("/playtest/admin/idle")).status == 401
            r = await c.post("/playtest/admin/idle/maps", headers=H, json={"maps": [{"key": "g1", "name": "Gen", "map_info": MAP}, {"key": "bad key"}]})
            d = await r.json()
            assert d["kept"] == ["g1"] and d["refused"][0]["key"] == "bad key"
            r = await c.post("/playtest/admin/idle", headers=H, json={"cos": ["Andy", "Sami"], "lineups": [["juggermaster", "search"]],
                                                                      "reserve_per_day": 2, "tick": True})
            d = await r.json()
            assert r.status == 200 and d["config"]["on"] is False and d["scheduled"]
            assert (await c.post("/playtest/admin/idle", headers=H, json={"lineups": [["nobody", "search"]]})).status == 400
            d = await (await c.get("/playtest/admin/idle", headers=H)).json()
            assert d["candidates"] == [{"key": "gen:g1", "source": None}] and len(d["queued"]) == 1
        again = I.Idle(p, reg)
        again.load()
        assert again.doc["n"] == 1 and p.idle_reserve["per_day"] == 2
    run(go())


def test_relay_stamps_playtest_boards(tmp_path):
    import app as appmod
    hub = appmod.Hub(appmod.LocalStore(tmp_path))
    tags = {"5": {"label": "Map playtest", "id": "abc", "idle": True, "no_train": True, "credits": ["JuggerMaster_BOT by Eurgg", "FlakBot"],
                  "map_credit": {"text": I.GEN_CREDIT, "url": I.GEN_URL}},
            "6": {"label": "Map playtest", "id": "def", "credits": ["FlakBot", "FlakBot"]}}
    hub.playtest_of = lambda g: tags.get(str(g))
    d = hub.stamp_playtest({"game": 5, "exhibition": {"map": "Gen"}})
    ex = d["exhibition"]
    assert ex["playtest"]["no_train"] and ex["no_recap"] and ex["map_credit"]["text"] == I.GEN_CREDIT and ex["map"] == "Gen"
    d = hub.stamp_playtest({"game": 6, "exhibition": {"map": "M"}})
    assert d["exhibition"]["playtest"]["id"] == "def" and not d["exhibition"].get("no_recap")   # a user's featured game keeps its recap
    plain = {"game": 7, "exhibition": {"map": "M"}}
    assert hub.stamp_playtest(plain) is plain
    # Kept out of arena-turns/ (the House model's and the predict job's data); read back after a restart.
    hub._ex_turn_write({**hub.stamp_playtest({"game": 5, "exhibition": {}}), "turn": 3})
    hub._ex_turn_write({"game": 7, "turn": 1, "exhibition": {}})
    assert hub.store.list("arena-turns/5/") == [] and hub.store.list("playtest-turns/5/") == ["playtest-turns/5/0003.json"]
    assert hub.store.list("arena-turns/7/") == ["arena-turns/7/0001.json"]
    assert list(hub._ex_turns_read(5)) == [3]


def test_house_fit_skips_no_train_games():
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import fit_house
    assert fit_house.no_train({"exhibition": {"playtest": {"no_train": True}}})
    assert not fit_house.no_train({"exhibition": {"playtest": {"label": "Map playtest"}}})
    assert not fit_house.no_train({"exhibition": {}})
