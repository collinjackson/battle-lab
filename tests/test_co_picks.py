"""Rated home pairs for a tier, where each bot picks its own CO in each game (server/practice.py, "picks"; server/co_pick.py)."""
import asyncio, json

from test_ladder import ADMIN, L, pytestmark, world  # noqa: F401
from test_practice import rated
import co_pick
import playtest as pt

ALL = ["Andy", "Max", "Sami", "Jess", "Grit", "Adder", "Kindle"]
TIERS = {"high_funds_min": 2000, "lists": {k: {"0": ["Grit"], "1": ["Hawke"], "2": ["Kindle", "Max", "Sami"], "3": ["Andy"], "4": ["Adder", "Jess"]} for k in co_pick.LISTS}}
STD = {"funds": 1000, "fog": False}
T2, T4 = "Bot's choice: Tier 2", "Bot's choice: Tier 4"


def test_a_bot_that_picks_nothing_gets_one_of_the_strongest_tier():
    offer = co_pick.offered(TIERS, 2, STD, ALL)
    got = [co_pick.drawn(TIERS, STD, offer, n) for n in range(300)]
    assert {c: got.count(c) > 60 for c in got} == {"Kindle": True, "Max": True, "Sami": True} and got == [co_pick.drawn(TIERS, STD, offer, n) for n in range(300)]
    assert {co_pick.drawn(TIERS, STD, [c for c in offer if c not in TIERS["lists"]["Standard"]["2"]], n) for n in range(20)} == {"Andy"}
    assert co_pick.drawn(None, STD, ["Max", "Andy"], 1) == "Andy"
    assert co_pick.preferred(["Grit", "Andy", "Adder"], offer) == "Andy" and co_pick.preferred([], offer) is None


def picks(test, tmp_path, monkeypatch, **more):
    async def go(w):
        w.p.tiers, w.p.cos = TIERS, [*ALL]
        w.P.doc["config"].update(picks=True, prefer=["Grit", "Sami", "Andy", "Jess"])
        await w.ask()
        await test(w)
    rated(go, tmp_path, monkeypatch, **more)


async def setup_of(bot):
    for _ in range(300):
        if g := next((g for g in (await bot.ok("GET", "/games"))["games"] if g["phase"] == "SETUP"), None):
            return f"/games/{g['gameId']}"
        await asyncio.sleep(0.02)
    raise AssertionError("no game in SETUP")


def test_each_picks_in_each_game_and_neither_is_told(tmp_path, monkeypatch):
    async def test(w):
        ann, bot = w.ids["ann-bot"], w.bots["ann-bot"]
        monkeypatch.setattr(w.P.rng, "choice", lambda v, f=w.P.rng.choice: 2 if tuple(v) == co_pick.RATED else f(v))
        await w.go()
        (rec,) = w.p.recs.values()
        assert rec["cos"] == [T2, T2] and rec["ladder"]["picks"] and rec["ladder"]["rated"]
        mine = []
        w.p.runner.api.setup_s = 3
        for n, want in ((0, "max"), (1, None)):
            t = asyncio.ensure_future(w.claim())
            g = await setup_of(bot)
            a = await bot.ok("GET", g + "/cos")
            me = int(a["playerId"][1:])
            them = next(x for x in a["players"] if x["playerId"] != a["playerId"])
            assert them["coId"] is None and them["ready"] and {x["id"] for x in a["cos"] if x["available"]} == {"kindle", "max", "sami", "andy", "adder", "jess"}
            o = await bot.ok("GET", g + "/observation")
            assert [x["coId"] for x in o["battlefield"]["players"]] == [None, None] and "sami" not in json.dumps(o).lower()
            live = json.loads(json.dumps(w.p.get(rec["id"])["slots"][n]))
            assert "cos" not in live
            if want:
                a = await bot.ok("POST", g + "/co", {"expectedVersion": a["version"], "coId": want})
            await (bot.ok("POST", g + "/ready", {"expectedVersion": a["version"], "ready": True}) if want else asyncio.sleep(0))
            job = await asyncio.wait_for(t, 10)
            assert job["cos"][2 - me] == "Sami"     # ours: the first on its list that is on offer
            mine.append(job["cos"][me - 1])
            await w.play(job, me)
            await w.P._settle()
        assert mine[0] == "Max" and mine[1] in ("Kindle", "Max", "Sami")
        r = w.P.doc["bots"][ann]
        assert [next(s["co"] for s in g["seats"] if s["who"] == ann) for g in r["recent"]] == mine[::-1] and all(next(s["co"] for s in g["seats"] if s["who"] != ann) == "Sami" for g in r["recent"])
        by = (await w.get("/playtest/api/practice/ann-bot.json"))[1]
        assert "Bot's choice" not in json.dumps(by["recent"])
    picks(test, tmp_path, monkeypatch)


def test_a_game_played_again_keeps_its_cos(tmp_path, monkeypatch):
    async def test(w):
        await w.go()
        (rec,) = w.p.recs.values()
        job = await w.claim()
        await w.p.hand_back(job["id"], [job["n"]])
        again = await w.claim()
        assert again["n"] == job["n"] and again["cos"] == job["cos"] and all(c in ALL for c in job["cos"])
    picks(test, tmp_path, monkeypatch)


def test_off_and_sets_that_began_before(tmp_path, monkeypatch):
    async def test(w):
        w.P.doc["config"]["picks"] = False
        await w.go()
        (rec,) = w.p.recs.values()
        assert all(co_pick.tier_of(c) is None for c in rec["cos"]) and "picks" not in rec["ladder"]
        w.P.doc["config"]["picks"] = True
        job = await w.claim()
        assert job["cos"] == rec["cos"]
    picks(test, tmp_path, monkeypatch)


def test_a_bot_that_plays_few_cos(tmp_path, monkeypatch):
    async def test(w):
        two, real = [w.ids["ann-bot"], L.ANCHOR], w.p.bots.get
        only = lambda cos: monkeypatch.setattr(w.p.bots, "get", lambda n: {**real(n), "rules": {**real(n)["rules"], "cos": cos}} if real(n) and n == "ann-bot" else real(n))
        only(["Jess"])
        assert {tuple(w.P._cos(two, STD)) for _ in range(40)} == {(co_pick.choice(t),) * 2 for t in co_pick.RATED}
        only(["Andy", "Grit"])
        assert T4 not in {w.P._cos(two, STD)[0] for _ in range(40)}
        only(["Grit"])
        assert all(c in w.P.config["cos"] for _ in range(10) for c in w.P._cos(two, STD))
        w.p.tiers = None
        assert co_pick.tier_of(w.P._cos(two, STD)[0]) is None
    picks(test, tmp_path, monkeypatch)


def test_the_setting(tmp_path, monkeypatch):
    async def test(w):
        post = lambda body: w.http.post(w.root + "/playtest/admin/practice", json=body, headers={"Authorization": "Bearer " + ADMIN})
        for bad in ({"picks": 1}, {"prefer": ["Nobody"]}, {"prefer": ["Max", "Max"]}, {"prefer": "Max"}):
            async with post(bad) as r:
                assert r.status == 400, bad
        async with post({"picks": False, "prefer": ["Max"]}) as r:
            c = (await r.json())["config"]
            assert r.status == 200 and c["picks"] is False and c["prefer"] == ["Max"]
        async with post({"per_day": 8}) as r:
            c = (await r.json())["config"]
            assert c["picks"] is False and c["prefer"] == ["Max"] and c["per_day"] == 8
    picks(test, tmp_path, monkeypatch)


def test_a_module_goes_by_its_owners_order(tmp_path, monkeypatch):
    async def test(w):
        (ann,) = [b for b in w.P.bots.bots.values() if b["name"] == "ann-bot"]
        monkeypatch.setattr(w.p, "session_bots", lambda rec: [])        # as for a module: nobody here takes part in the CO step
        monkeypatch.setattr(w.P.rng, "choice", lambda v, f=w.P.rng.choice: 2 if tuple(v) == co_pick.RATED else f(v))
        ann["cos"] = ["Grit", "Jess", "Max"]
        await w.go()
        (rec,) = w.p.recs.values()
        assert all(sorted(s["cos"]) == ["Jess", "Sami"] for s in rec["slots"])
        assert w.P.order_of("ann-bot") == ["Grit", "Jess", "Max"] and w.P.order_of(None) == ["Grit", "Sami", "Andy", "Jess"] and w.P.order_of("nobody") == []
    picks(test, tmp_path, monkeypatch)
