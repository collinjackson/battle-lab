"""The CO step of a game (BotApi.setup, Playtests._co_step) and "Bot's choice" (server/co_pick.py)."""
import asyncio, json

import pytest

from test_bot_api import pytestmark, world  # noqa: F401  (sets the paths)
import co_pick, playtest

ALL = ["Andy", "Max", "Sami", "Jess", "Grit"]
TIERS = {"high_funds_min": 2000, "lists": {**{k: {"0": ["Grit"], "1": ["Max"], "2": ["Sami"], "3": ["Andy"], "4": ["Jess"]} for k in co_pick.LISTS},
                                          "High Funds": {"0": ["Max"], "1": ["Grit"], "2": ["Andy"], "3": ["Jess"], "4": ["Sami"]}}}
T2 = "Bot's choice: Tier 2"
OP = {"id": "operator", "login": "t"}


@pytest.fixture(autouse=True)
def lanes(monkeypatch):
    monkeypatch.setattr(playtest, "SESSION_LANES", 4)       # else the worker takes one such game at a time


def test_the_lists(tmp_path):
    std, high = {"funds": 1000, "fog": False}, {"funds": 2000, "fog": False}
    assert co_pick.offered(TIERS, 2, std, ALL) == ["Sami", "Andy", "Jess"] and co_pick.offered(TIERS, 2, high, ALL) == ["Andy", "Jess", "Sami"]
    assert co_pick.offered(TIERS, 0, std, ["Grit", "Jess"]) == ["Grit", "Jess"] and co_pick.default(["Max", "Andy"]) == "Andy" and co_pick.default(["Max", "Jess"]) == "Max"
    assert [co_pick.tier_of(x) for x in (T2, "Bot's choice: Tier 5", "Andy", None)] == [2, None, None, None]
    f = tmp_path / "t.json"
    assert co_pick.load(f) is None
    f.write_text(json.dumps({**TIERS, "note": "not kept"}))
    assert co_pick.load(f) == TIERS
    f.write_text(json.dumps({"high_funds_min": 2000, "lists": {"Standard": TIERS["lists"]["Standard"]}}))
    assert co_pick.load(f) is None


async def fresh(w, cos, bots=("caller", "greedy"), **more):
    for pid in list(w.p.recs):
        await w.p.cancel(pid)
    w.p.tiers = TIERS
    w.p.worker_seen({"greedy", "search", "outside", "outside2"})
    await w.bot.ok("GET", "/games")
    return await w.p.create(OP, "127.0.0.1", {"map": "7", "bots": list(bots), "games": 2, "cos": cos, **more})


async def claim(w):
    """The worker asks for a game, as the route does."""
    return await w.p.handed(await w.p.claim("offline", rules=("funds", "fog", "units"), bots=["greedy", "search", "outside", "outside2"]))


async def in_setup(w):
    for _ in range(200):
        g = next((g for g in (await w.bot.ok("GET", "/games"))["games"] if g["phase"] == "SETUP"), None)
        if g:
            return f"/games/{g['gameId']}", g
        await asyncio.sleep(0.02)
    raise AssertionError("no game in SETUP")


def co_of(c, p):
    return next(x["coId"] for x in c["players"] if x["playerId"] == p)


def test_a_fixed_co_goes_through_the_same_steps(tmp_path, monkeypatch):
    async def test(w):
        rec, err = await fresh(w, ["Max", "Sami"])
        assert err is None
        t = asyncio.ensure_future(claim(w))
        p, g = await in_setup(w)
        assert g["currentPlayerId"] is None
        o, c = await w.bot.ok("GET", p + "/observation"), await w.bot.ok("GET", p + "/cos")
        assert o["phase"] == "SETUP" and [x["coId"] for x in o["battlefield"]["players"]] == ["max", "sami"] and o["battlefield"]["currentPlayerId"] is None
        assert c["selectedCoId"] == "max" and not c["ready"] and co_of(c, "p2") == "sami" and [x["id"] for x in c["cos"] if x["available"]] == ["max"]
        v = c["version"]
        assert await w.bot.code("POST", p + "/co", {"expectedVersion": v, "coId": "sami"}) == (409, "BOT_CO_DISABLED")
        assert await w.bot.code("POST", p + "/co", {"expectedVersion": v, "coId": "nobody"}) == (400, "BOT_BAD_REQUEST")
        assert await w.bot.code("POST", p + "/ready", {"expectedVersion": v, "ready": 1}) == (400, "BOT_BAD_REQUEST")
        assert await w.bot.code("POST", p + "/ready", {"expectedVersion": v + 1, "ready": True}) == (409, "BOT_VERSION_CONFLICT")
        assert await w.bot.code("POST", p + "/options", {"expectedVersion": v, "query": "PRODUCTION", "args": {}}) == (409, "BOT_NOT_YOUR_TURN")
        c = await w.bot.ok("POST", p + "/co", {"expectedVersion": v, "coId": "max"})
        assert not t.done()
        assert (await w.bot.ok("POST", p + "/ready", {"expectedVersion": c["version"], "ready": True}))["ready"] is True
        job = await asyncio.wait_for(t, 2)
        assert job["cos"] == ["Max", "Sami"] and job["id"] == rec["id"] and "step" not in rec["slots"][0]
        assert await w.bot.code("POST", p + "/ready", {"expectedVersion": 1, "ready": True}) == (409, "BOT_GAME_ALREADY_STARTED")
        g = next(x for x in (await w.bot.ok("GET", "/games"))["games"] if p.endswith(x["gameId"]))
        assert g["phase"] == "PLAYING" and g["currentPlayerId"] is None
        assert all("cos" not in s for s in w.p.public(rec)["slots"])        # said once, for the set
    world(test, tmp_path, monkeypatch, setup_idle_s=5)


def test_a_bot_that_does_nothing(tmp_path, monkeypatch):
    async def test(w):
        w.runner.api.setup_idle_s, w.runner.api.setup_s = 0.5, 1.5
        await fresh(w, ["Max", "Sami"])
        t0 = asyncio.get_running_loop().time()
        assert (await claim(w))["cos"] == ["Max", "Sami"] and 0.4 < asyncio.get_running_loop().time() - t0 < 1.3
        rec, err = await fresh(w, [T2, "Max"])      # a choice: longer, then one of the strongest tier on offer
        assert err is None
        t0 = asyncio.get_running_loop().time()
        assert (await claim(w))["cos"] == ["Sami", "Max"] and asyncio.get_running_loop().time() - t0 > 1.4
        rec, _ = await fresh(w, [T2, "Max"])        # its last pick, though it never said ready
        t = asyncio.ensure_future(claim(w))
        p, _ = await in_setup(w)
        c = await w.bot.ok("GET", p + "/cos")
        assert await w.bot.code("POST", p + "/ready", {"expectedVersion": c["version"], "ready": True}) == (409, "BOT_CO_NOT_SELECTED")
        await w.bot.ok("POST", p + "/co", {"expectedVersion": c["version"], "coId": "jess"})
        assert (await asyncio.wait_for(t, 4))["cos"] == ["Jess", "Max"]
    world(test, tmp_path, monkeypatch, setup_idle_s=5)


def test_bots_choice_and_the_pairs_other_game(tmp_path, monkeypatch):
    """Ours plays the CO the API bot picked in the pair's other game, which comes first; a rerun has the same COs."""
    async def test(w):
        w.reg.doc["bots"]["caller"]["caps"]["at_once"] = 4
        rec, err = await fresh(w, ["Max", T2])       # player 2 is ours in game 0
        assert err is None
        t = asyncio.ensure_future(claim(w))
        p, g = await in_setup(w)
        assert g["playerId"] == "p2" and "-1-" in g["gameId"] and await claim(w) is None       # game 0 waits for this pick
        o, c = await w.bot.ok("GET", p + "/observation"), await w.bot.ok("GET", p + "/cos")
        assert [(x["coId"], x["co"] is None) for x in o["battlefield"]["players"]] == [("max", False), (None, True)]
        assert c["selectedCoId"] is None and {x["id"] for x in c["cos"] if x["available"]} == {"sami", "andy", "jess"}
        c = await w.bot.ok("POST", p + "/co", {"expectedVersion": c["version"], "coId": "sami"})
        c = await w.bot.ok("POST", p + "/co", {"expectedVersion": c["version"], "coId": "jess"})
        await w.bot.ok("POST", p + "/ready", {"expectedVersion": c["version"], "ready": True})
        job = await asyncio.wait_for(t, 2)
        assert (job["n"], job["cos"]) == (1, ["Max", "Jess"])
        w.runner.api.setup_idle_s = 0.2
        job = await asyncio.wait_for(claim(w), 3)
        assert (job["n"], job["cos"]) == (0, ["Max", "Jess"])
        assert w.p.public(rec)["cos"] == ["Max", T2] and [s["cos"] for s in w.p.public(rec)["slots"]] == [["Max", "Jess"]] * 2
        # The same again: only the CO that was played is on offer, even without the lists.
        for s in rec["slots"]:
            s["state"] = "done"
        rec["status"] = "done"
        w.p.tiers = None
        again, err = await w.p.create(OP, "127.0.0.1", {"rerun": rec["id"]})
        assert err is None and again["cos"] == ["Max", T2] and [s["cos"] for s in again["slots"]] == [["Max", "Jess"]] * 2
        assert (await claim(w))["cos"] == ["Max", "Jess"]
    world(test, tmp_path, monkeypatch, setup_idle_s=5)


def test_what_can_be_asked_for(tmp_path, monkeypatch):
    async def test(w):
        no = lambda x: x[1][1]      # noqa: E731
        assert "only one side" in no(await fresh(w, [T2, T2]))
        assert "bot API" in no(await fresh(w, [T2, "Max"], ("greedy", "search")))
        w.reg.doc["bots"]["caller"]["rules"]["cos"] = ["Grit", "Max"]
        assert "Tier 2 or weaker" in no(await fresh(w, [T2, "Max"]))
        rec, err = await fresh(w, ["Bot's choice: Tier 1", "Max"])
        assert err is None and w.p.offer_of(rec["cos"][0], {"funds": 1000, "fog": False}, ["caller", "greedy"]) == ["Max"]
        await w.p.cancel(rec["id"])
        w.reg.doc["bots"]["caller"]["rules"]["cos"] = None
        w.p.tiers = None
        assert "isn't available" in no(await w.p.create(OP, "127.0.0.1", {"map": "7", "bots": ["caller", "greedy"], "games": 2, "cos": [T2, "Max"]}))
    world(test, tmp_path, monkeypatch, setup_idle_s=5)


def test_a_bot_on_both_seats_picks_twice_and_neither_sees_the_other(tmp_path, monkeypatch):
    async def test(w):
        await fresh(w, [T2, "Bot's choice: Tier 0"], ("caller", "caller"))
        await w.runner.tick()
        while len(games := [g for g in (await w.bot.ok("GET", "/games"))["games"] if g["phase"] == "SETUP"]) < 2:
            await asyncio.sleep(0.02)
        ps = {g["playerId"]: f"/games/{g['gameId']}" for g in games}
        a = await w.bot.ok("GET", ps["p1"] + "/cos")
        a = await w.bot.ok("POST", ps["p1"] + "/co", {"expectedVersion": a["version"], "coId": "sami"})
        await w.bot.ok("POST", ps["p1"] + "/ready", {"expectedVersion": a["version"], "ready": True})
        b = await w.bot.ok("GET", ps["p2"] + "/cos")
        assert co_of(b, "p1") is None and "grit" in {x["id"] for x in b["cos"] if x["available"]}
        assert (await w.bot.ok("GET", ps["p2"] + "/observation"))["battlefield"]["players"][0]["coId"] is None
        b = await w.bot.ok("POST", ps["p2"] + "/co", {"expectedVersion": b["version"], "coId": "grit"})
        await w.bot.ok("POST", ps["p2"] + "/ready", {"expectedVersion": b["version"], "ready": True})
        p, o = await w.bot.turn()
        assert p == ps["p1"] and [x["coId"] for x in o["battlefield"]["players"]] == ["sami", "grit"]
        assert co_of(await w.bot.ok("GET", p + "/cos"), "p2") == "grit"
    world(test, tmp_path, monkeypatch, setup_idle_s=5)


def test_a_relay_replaced_during_the_step(tmp_path, monkeypatch):
    async def test(w):
        rec, _ = await fresh(w, [T2, "Max"])
        t = asyncio.ensure_future(claim(w))
        await in_setup(w)
        await w.p.close()
        assert await asyncio.wait_for(t, 3) is None         # not handed out
        q = playtest.Playtests(w.p.store, w.p.bin, terrain=w.p.terrain, cos=w.p.cos, units=w.p.unit_table if hasattr(w.p, "unit_table") else {})
        q.load()
        assert [s["state"] for s in q.recs[rec["id"]]["slots"]] == ["pending", "pending"]
    world(test, tmp_path, monkeypatch, setup_idle_s=5)


def test_a_deleted_bots_playtest_harms_no_other(tmp_path, monkeypatch):
    async def test(w):
        rec, err = await fresh(w, ["Max", T2])
        assert err is None
        del w.reg.doc["bots"]["caller"]
        assert not any(w.p._picks(rec, s["n"], i) for s in rec["slots"] for i in (0, 1))
        await w.p.claim("offline", rules=("funds", "fog", "units"), bots=["greedy", "search", "outside", "outside2"])      # no error
    world(test, tmp_path, monkeypatch, setup_idle_s=5)
