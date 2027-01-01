"""Rated games for open-source bots that run on Battle Lab (server/practice.py with server/modules.py, RATED_MODULES=1): the switch, versions, badges,
what the sandbox costs, and whose fault a failure is. GitHub and the sandbox are test_modules.py's stand-ins."""
import hashlib, json

import pytest

from test_ladder import JAN, L, pytestmark  # noqa: F401
from test_modules import MOD, SHA, Box, Host
from test_practice import ACCOUNT, ALL, rated
import modules as md
import playtest as pt
from api_bots import Refusal

NAME = "tank-bot"


def here(test, tmp_path, monkeypatch, on=True, config=ALL, join=True, **more):
    """As rated(), with tank-bot of ann's account, whose module passed its checks. w.turn(job): one of its decisions in a game."""
    monkeypatch.setattr(md, "RATED_ON", on)

    async def go(w):
        w.host, w.box, m = Host(), Box(), w.runner.modules
        w.m, m.github, m.clock = m, await w.host.start(), w.p.clock
        m.sandbox = md.Sandbox(await w.box.start())
        m.sandbox.METADATA = "http://127.0.0.1:1/none"
        m.on, m.cap = True, 10.0
        try:
            w.key = w.ids["ann-bot"]
            rec, _ = await w.change("add", NAME, None, account=ACCOUNT, module=True)
            w.ids["ann-bot"] = w.tank = rec["id"]        # w.games() plays this one's
            del w.bots["ann-bot"]

            async def version(tag="v1", code=None):
                w.host.wasm = code or w.host.wasm
                sub = await m.submit(w.P.bot(w.tank), md.fields({**MOD, "tag": tag}))
                if t := await m.tick():
                    await t
                return sub

            async def switch(on=True, **kw):
                await w.change("practice", NAME, None, on=on, rated=on, account=ACCOUNT, module_ok=w.P.modules_on, **kw)

            async def turn(job):
                return await w.p.outside_act(job["id"], job["n"], {"state": {}, "player_id": 1})
            w.version, w.switch, w.turn = version, switch, turn
            w.mine = lambda: next((r for r in w.P.ratings()["rows"] if r["name"] == NAME), None)
            await version()
            if join:
                await switch()
            await test(w)
        finally:
            await w.host.server.close()
            await w.box.server.close()
    rated(go, tmp_path, monkeypatch, config=config, **more)


def test_it_is_placed_and_listed_as_verified(tmp_path, monkeypatch):
    async def test(w):
        await w.go()
        (rec,) = w.p.recs.values()
        assert rec["ladder"]["rated"] and sorted(map(L.ours, rec["ladder"]["who"])) == [False, True] and len(rec["slots"]) == 2
        job = await w.claim()
        assert job and await w.claim() is None      # one game at a time
        assert await w.turn(job) == ({"type": "end_turn"}, None)
        assert w.m.rated_spent("77") == w.m.rated_spent() > 0
        await w.play(job, 1)
        await w.P._settle()
        await w.games("wwlww")
        d = (await w.get(f"/playtest/api/practice/{NAME}.json"))[1]
        assert d["rating"]["placement"] is None and d["rating"]["games"] == 6 and d["state"] == "up" and d["on"]
        assert [(v["label"], v["games"]) for v in d["versions"]] == [("v1", 6)] and d["versions"][0]["commitment"]["value"] == "sha256:" + SHA
        row = w.mine()
        assert row["badges"] == ["hosted", "committed", "open", "web"] and row["repo"] == MOD["repo"] and row["submitted"] and row["version"] == "v1", row
        assert [x["how"] for x in d["log"]] == ["open"] * len(d["log"]) and d["log"], d["log"]
        assert w.tank not in json.dumps((await w.get("/playtest/api/ratings.json"))[1])
    here(test, tmp_path, monkeypatch)


def test_off_it_is_not_there_and_its_results_come_back(tmp_path, monkeypatch):
    async def test(w):
        await w.games("wwwwww")
        was = w.mine()
        assert was["rating"]
        w.P.modules_on = False
        await w.go()
        assert w.p.recs == {} and w.mine() is None and w.P.mine(w.P.bot(w.tank)) is None and (await w.get(f"/playtest/api/practice/{NAME}.json"))[0] == 404
        with pytest.raises(Refusal, match="runs on Battle Lab"):
            await w.switch()
        await w.change("practice", NAME, None, on=False, account=ACCOUNT)        # off is always allowed
        w.P.modules_on = True
        await w.switch()
        assert w.mine()["rating"] == was["rating"] and w.mine()["games"] == 6
    here(test, tmp_path, monkeypatch)


def test_by_default(tmp_path, monkeypatch):
    async def test(w):
        await w.go()
        assert not w.P.modules_on and w.p.recs == {} and w.mine() is None
    here(test, tmp_path, monkeypatch, on=False, join=False)


def test_a_new_version_waits_for_its_checks_and_for_the_next_pair(tmp_path, monkeypatch):
    async def test(w):
        await w.games("wwwwww")
        await w.go()
        job = await w.claim()
        w.box.verdict = {"ok": False, "why": "it failed"}
        await w.version("v2", b"\0asm\1\0\0\0 broken")
        assert w.mine()["version"] == "v1"
        w.box.verdict = {"ok": True, "games": 7, "heaviest_turn_fuel": 5}
        code = b"\0asm\1\0\0\0 better"
        await w.version("v3", code)
        new = hashlib.sha256(code).hexdigest()
        assert w.mine()["version"] == "v3"
        w.box.calls.clear()
        seen = []
        async def call(path, sha, *a):
            seen.append(sha)
            return {"action": {"type": "end_turn"}, "fault": None}
        monkeypatch.setattr(w.m.sandbox, "call", call)
        await w.turn(job)
        assert seen == [SHA]        # who is playing doesn't change
        await w.play(job, 1)
        await w.P._settle()
        job = await w.claim()
        await w.turn(job)
        assert seen == [SHA, SHA]   # nor in the pair's second game
        await w.play(job, 1)
        await w.P._settle()
        d = (await w.get(f"/playtest/api/practice/{NAME}.json"))[1]
        assert [(v["label"], v["games"]) for v in d["versions"]] == [("v3", 0), ("v1", 8)]
        await w.go()
        job = await w.claim()
        await w.turn(job)
        assert seen[-1] == new
        await w.play(job, 1)
        await w.P._settle()
        d = (await w.get(f"/playtest/api/practice/{NAME}.json"))[1]
        assert [(v["label"], v["games"]) for v in d["versions"]] == [("v3", 1), ("v1", 8)]
    here(test, tmp_path, monkeypatch, config={**ALL, "per_day": 40})


def test_our_sandbox_failing_is_not_a_strike(tmp_path, monkeypatch):
    async def test(w):
        await w.go()
        job = await w.claim()
        s = w.p.get(job["id"])["slots"][job["n"]]
        w.box.down = True
        assert await w.turn(job) == (None, "no such game")      # its worker stops
        assert s["state"] == "pending" and not s.get("strikes")
        w.box.down = False
        w.late[0] += 3600
        await w.P.tick()
        job = await w.claim()
        assert job and (await w.turn(job))[0]
        w.box.move = {"action": None, "fault": "fuel"}      # its own doing
        assert (await w.turn(job)) == (None, "out of fuel")
        assert w.p.get(job["id"])["slots"][job["n"]]["strikes"] == 1
    here(test, tmp_path, monkeypatch)


def test_a_slow_one_has_so_much_time_for_a_game(tmp_path, monkeypatch):
    async def test(w):
        await w.go()
        job = await w.claim()
        await w.turn(job)
        s, n = w.p.get(job["id"])["slots"][job["n"]], len(w.box.calls)
        s["sandbox_s"] = md.GAME_S
        assert (await w.turn(job))[1] == "it used up its time for the game" and s["strikes"] == 1 and len(w.box.calls) == n
    here(test, tmp_path, monkeypatch)


def test_slow_to_start_is_its_own_doing(tmp_path, monkeypatch):
    """The relay waits longer than the sandbox lets a module take, so the sandbox's word on it ("slow") comes, and that is a strike."""
    async def test(w):
        assert md.RATED_ACT_S > 30 + 8 + 5       # runner/src/main.rs: COMPILE and ACT
        asked = []
        real = w.m.sandbox.call

        async def call(path, sha, module, body, limit):
            asked.append(limit)
            return {"action": {"type": "end_turn"}, "fault": "slow"} if limit > 38 else None
        monkeypatch.setattr(w.m.sandbox, "call", call)
        await w.go()
        job = await w.claim()
        s = w.p.get(job["id"])["slots"][job["n"]]
        assert (await w.turn(job))[0] is None and s["strikes"] == 1 and s["state"] == "claimed" and not s.get("no_place") and asked == [md.RATED_ACT_S]
        monkeypatch.setattr(w.m.sandbox, "call", real)
    here(test, tmp_path, monkeypatch)


def test_no_repository_named_like_our_author(tmp_path, monkeypatch):
    async def test(w):
        bad = md.fields({**MOD, "repo": "https://github.com/F1akIntelligence/x", "tag": "v9"})
        with pytest.raises(md.Problem, match="named like the author"):
            await w.m.submit(w.P.bot(w.tank), bad)
    here(test, tmp_path, monkeypatch)


def test_what_it_costs(tmp_path, monkeypatch):
    async def test(w):
        b, month, pair = w.P.bot(w.tank), w.m._month(), 2 * md.GAME_S * md.USD_S
        part, own = w.m.cap * md.RATED_PART, w.m.cap * md.ACCOUNT_PART
        for all_, mine, whole, room in ((0, 0, 0, None), (own, own - pair - .01, own, None), (own, own - pair + .01, own, "share"), (part - pair + .01, 0, part, "month"), (0, 0, w.m.cap, "month")):
            w.m.usd[month], w.m.rated_usd[month] = whole, {"all": all_, "accounts": {"77": mine}}
            assert w.m.rated_room("77") == room
            await w.go()
            assert bool(w.p.recs) == (room is None), room
            if not room:
                w.m.on = False      # nothing new while this one is put away
                for pid in list(w.p.recs):
                    await w.p.cancel(pid)
                await w.P.tick()
                w.m.on = True
            else:
                assert w.P.waits(b) == {"why": {"share": "share", "month": "budget"}[room], "from": 1801440000}      # February 1
        # Placement doesn't wait for a day's share of the month's money, and others do.
        w.m.usd[month], w.m.rated_usd[month] = 4, {"all": 4, "accounts": {}}
        assert w.P._day_lasts(b)
        monkeypatch.setattr(w.P, "_placing", lambda b: False)
        assert not w.P._day_lasts(b) and w.P.waits(b)["why"] == "budget" and w.P.waits(b)["from"] > w.p.clock()
        w.m.on = False
        assert w.P.waits(b) == {"why": "closed", "from": None}
    here(test, tmp_path, monkeypatch)


def test_the_cap_reached_loses_nothing(tmp_path, monkeypatch):
    async def test(w):
        await w.games("w")
        assert w.row()["games"] == 1 and w.p.recs
        w.m.usd[w.m._month()] = w.m.cap
        await w.p.drop_offline()
        await w.P.tick()
        await w.P.tick()
        assert w.p.recs == {} and w.row()["games"] == 1 and w.row()["results"][0][2] == [1, 0, 0]
        assert w.P.waits(w.P.bot(w.tank))["why"] == "budget" and w.mine()["games"] == 1
        w.late[0] += 31 * 86400     # the next month
        await w.go()
        assert len(w.p.recs) == 1
    here(test, tmp_path, monkeypatch)


def test_one_at_a_time_of_those_that_run_here(tmp_path, monkeypatch):
    async def test(w):
        rec, _ = await w.change("add", "jet-bot", None, account={"id": "99", "login": "cat"}, module=True)
        w.host.wasm = b"\0asm\1\0\0\0 jet"
        await w.m.submit(rec, md.fields({**MOD, "tag": "v5"}))
        await (await w.m.tick())
        await w.change("practice", "jet-bot", None, on=True, rated=True, account={"id": "99", "login": "cat"}, module_ok=True)
        met = set()
        for _ in range(2):
            await w.go()
            await w.go()
            (rec,) = w.p.recs.values()
            met |= {x for x in rec["ladder"]["who"] if not L.ours(x)}
            await w.win(w.tank)
            await w.P._settle()
        assert len(met) == 2        # and they take turns
    here(test, tmp_path, monkeypatch)


@pytest.mark.parametrize("trick", ["delete", "off", "switch", "withdrawn", "version", "RATED_MODULES=0"])
def test_leaving_in_the_middle(tmp_path, monkeypatch, trick):
    async def test(w):
        await w.go()
        job = await w.claim()
        await w.turn(job)
        if trick == "withdrawn":
            await w.m.withdraw(SHA, "the operator")
            assert (await w.turn(job))[0] is None
            await w.P.tick()
            await w.P.tick()
            assert w.p.recs == {} and (w.row() or {}).get("games", 0) == 0       # counts for nobody
            return
        if trick == "RATED_MODULES=0":
            w.P.modules_on = False
            await w.P.tick()
        elif trick == "version":
            await w.version("v2", b"\0asm\1\0\0\0 two")
        else:
            await (w.change("practice", NAME, None, on=False, account=ACCOUNT) if trick == "switch" else w.change(trick, NAME, None, account=ACCOUNT))
        got = await w.turn(job)
        await w.P.tick()
        assert got[0], got      # it is played to its end, and counts: no switch drops a loss
        await w.play(job, 1)
        await w.P.tick()
        assert w.row()["games"] == 1
        assert bool(w.p.recs) == (trick == "version")      # the pair's other game isn't played
    here(test, tmp_path, monkeypatch)


def test_a_rating_does_not_cross_over(tmp_path, monkeypatch):
    async def test(w):
        await w.games("w")
        w.late[0] += 86400
        await w.change("delete", NAME, None, account=ACCOUNT)
        with pytest.raises(Refusal, match="has played rated games on Battle Lab"):
            await w.change("add", NAME, None, account=ACCOUNT)
        again, _ = await w.change("add", NAME, None, account=ACCOUNT, module=True)
        assert again["id"] == w.tank
        # And a bot from home, whose results nobody could check, doesn't become a verified one.
        w.P.doc["bots"][w.key] = {**w.P.doc["bots"][w.tank]}
        await w.change("delete", "ann-bot", None, account=ACCOUNT)
        with pytest.raises(Refusal, match="from your computer"):
            await w.change("add", "ann-bot", None, account=ACCOUNT, module=True)
    here(test, tmp_path, monkeypatch)


def test_it_meets_flakbot_13_on_cloud_run_alone(tmp_path, monkeypatch):
    async def test(w):
        w.P.doc["config"]["ours"] = [{"bot": "learned"}]
        assert L.OURS + "learned" not in w.P.free(w.P.bot(w.tank))
        monkeypatch.setattr(pt, "CLOUD_RATED", ("learned",))
        assert L.OURS + "learned" in w.P.free(w.P.bot(w.tank))
        monkeypatch.setattr(w.P, "free", lambda b: [L.OURS + "learned"])
        await w.go()
        (rec,) = w.p.recs.values()
        assert rec["ladder"]["rated"] and [x["name"] for x in rec["lineup"] if "house" in x] == ["FlakBot 13"] and w.p.cloud.plays(rec)
        vm, cloud = {"rules": pt.ALL_RULES, "bots": ["search", "learned", "greedy", pt.OUTSIDE]}, {"rules": pt.ALL_RULES, "bots": pt.CLOUD_BOTS + pt.CLOUD_RATED + (pt.OUTSIDE,)}
        assert await w.p.claim("offline", **vm) is None
        with monkeypatch.context() as m:
            m.setattr(w.p.cloud, "room", lambda: False)     # the month's limit is reached: it waits
            assert await w.p.claim("offline", **vm) is None and await w.p.claim("cloudrun", **cloud) is None
        job = await w.p.claim("cloudrun", **cloud)
        assert job["id"] == rec["id"] and await w.turn(job) == ({"type": "end_turn"}, None)
    here(test, tmp_path, monkeypatch)
