"""Practice games (server/practice.py): only against ours, counted by version and opponent, off by default. The world is test_ladder.py's."""
import json, math, random
from types import SimpleNamespace

import pytest

from test_bot_api import Bot
from test_ladder import ADMIN, JAN, L, pytestmark, world  # noqa: F401
import api_bots
import bot_api
import league_needs as N
import one_bot
import playtest as pt
import practice as PR

GREEDY = L.ANCHOR
ONE = {"pool": [7], "ours": [{"bot": "greedy"}]}


def practice(test, tmp_path, monkeypatch, bots=("ann-bot",), on="1", config=ONE, join=True, ladder="0", provisional="0"):
    async def go(w):
        w.P.doc["config"].update(sets=10, **config)
        if join:
            for name in bots:
                await w.change("practice", name, "test", on=True)

        async def tick():
            await w.online()
            await w.P.tick()
        w.go = tick
        await test(w)
    world(go, tmp_path, monkeypatch, bots=bots, on=ladder, practice=on, join=False, provisional=provisional)


def test_a_months_money_is_shared_out_by_the_day():
    day = 86400
    first = JAN - 9 * day       # January 1, noon
    assert PR.paced(0, 5, first) and PR.paced(0.64, 5, first) and not PR.paced(0.65, 5, first)      # four days' worth on the first
    assert not PR.paced(2.5, 5, first + 11 * day) and PR.paced(2.5, 5, first + 12 * day) and not PR.paced(5, 5, first + 30 * day)


def test_off_by_default(tmp_path, monkeypatch):
    async def test(w):
        assert PR.OPEN == "0"
        await w.go()
        assert w.p.recs == {} and w.p.store.read("playtest/practice.json") is None and (await w.get("/playtest/api/practice/ann-bot.json"))[0] == 404
        assert "practice" not in await w.bots["ann-bot"].ok("GET", "/me") and w.P.limits() is None and w.P.mine(w.P.bot(w.ids["ann-bot"])) is None
    practice(test, tmp_path, monkeypatch, on="0")


def test_results_by_version_and_opponent(tmp_path, monkeypatch):
    async def test(w):
        ann = w.ids["ann-bot"]
        for n, label in ((1, "v1"), (3, "v2")):
            for _ in range(n):
                await w.go()
                for who in w.ids.values():
                    w.P.said(w.P.bot(who), {L.VERSION: label, L.NOTE: "Buys less."}, True)
                assert all(rec["ladder"]["practice"] and sum(map(L.ours, rec["ladder"]["who"])) == 1 for rec in w.p.recs.values()) and len(w.p.recs) == 2      # never one another
                await w.win(ann)
                await w.P._settle()
        d = (await w.get("/playtest/api/practice/ANN-bot.json"))[1]
        assert [(v["label"], v["games"], v["note"]) for v in d["versions"]] == [("v2", 6, "Buys less."), ("v1", 2, "Buys less.")]
        for v in d["versions"]:
            assert sum(x["won"] for x in v["against"]) == v["games"] and all(x["lost"] == x["drawn"] == x["unfinished"] == 0 for x in v["against"])
        assert {x["name"] for v in d["versions"] for x in v["against"]} == {"Greedy", "FlakBot 53", "Counterpoint"}
        assert d["on"] and d["games"] == 8 and len(d["recent"]) == 8 and not {"rating", "league", "pm"} & set(d) and ann not in json.dumps(d)
        assert w.P.mine(w.P.bot(ann)) == {"on": True, "today": 8, "games": 8, "version": "v2", "waits": {"why": "day", "from": JAN // N.DAY * N.DAY + N.DAY}} and (await w.bots["ann-bot"].ok("GET", "/me"))["practice"]["on"]
        await w.go()
        assert w.p.recs == {}       # its games for the day are played
        assert w.L.doc["bots"] == {} and w.p.store.read("playtest/ladder.json") is None and w.p.store.read("playtest/practice.json")
    practice(test, tmp_path, monkeypatch, bots=("ann-bot", "bob-bot"), config={"pool": [7], "per_day": 8, "ours": [{"bot": b} for b in ("greedy", "commanderwars-counterpoint", "search")]})


def test_a_bot_that_leaves_neither_wins_nor_loses(tmp_path, monkeypatch):
    async def test(w):
        await w.go()
        job = await w.claim()
        w.late[0] += bot_api.GONE_S + 1
        await w.p.give_up(job["id"], job["n"], "ann-bot")
        await w.P.tick()
        await w.P.tick()
        assert w.p.recs == {} and w.P.today(w.ids["ann-bot"]) == 1      # the other game isn't played
        d = (await w.get("/playtest/api/practice/ann-bot.json"))[1]
        assert d["versions"][0]["against"] == [{"name": "Greedy", "won": 0, "drawn": 0, "lost": 0, "unfinished": 1}] and d["recent"][0]["left"] and d["recent"][0]["winner"] is None and d["state"] != "up"
    practice(test, tmp_path, monkeypatch)


def test_the_switch(tmp_path, monkeypatch):
    async def test(w):
        await w.go()
        job = await w.claim()
        await w.change("practice", "ann-bot", "test", on=False)
        await w.go()
        await w.play(job, w.P.seats(w.p.get(job["id"]), job["n"]).index(GREEDY) + 1)
        await w.go()
        d = (await w.get("/playtest/api/practice/ann-bot.json"))[1]
        assert w.p.recs == {} and not d["on"] and d["versions"][0]["against"][0]["lost"] == 1       # its page stays
        await w.change("hide", "ann-bot", "test")
        assert (await w.get("/playtest/api/practice/ann-bot.json"))[0] == 404
    practice(test, tmp_path, monkeypatch)


def test_money(tmp_path, monkeypatch):
    async def test(w):
        monkeypatch.setattr(w.p.cloud, "ladder_usd", lambda: pt.LADDER_USD * (10 + PR.AHEAD) / 31)       # January 10: all of its share so far, and of the days ahead
        await w.go()
        assert w.p.recs == {}
        w.late[0] += 86400
        await w.go()
        assert len(w.p.recs) == 1
        assert await w.claim("offline") is None and await w.claim("stream") is None
        w.P.on = False
        assert await w.claim() is None      # switched off: what waits isn't played
    practice(test, tmp_path, monkeypatch)


def test_beside_a_ladder(tmp_path, monkeypatch):
    async def test(w):
        await w.change("ladder", "ann-bot", "test", on=True)
        w.L.doc["config"].update(pool=[7], ours=[{"bot": "greedy"}])
        for _ in range(2):
            await w.online()
            await w.L.tick()
            await w.P.tick()
            await w.win(w.ids["ann-bot"])
        await w.L._settle()
        await w.P._settle()
        n = [x.doc["bots"][w.ids["ann-bot"]]["games"] for x in (w.L, w.P)]
        assert min(n) >= 2 and n[0] == len(w.L.doc["games"]) and w.L.doc["bots"][w.ids["ann-bot"]]["r"] > 800
    practice(test, tmp_path, monkeypatch, ladder="1")


def test_the_operators_route_and_a_trial(tmp_path, monkeypatch):
    async def test(w):
        assert (await w.get("/playtest/admin/practice"))[0] == 401 and (await w.get("/playtest/api/practice/ann-bot.json"))[0] == 404 and w.P.limits() is None
        auth = {"Authorization": f"Bearer {ADMIN}"}
        async with w.http.get(w.root + "/playtest/api/practice/ann-bot.json", headers=auth) as r:
            assert r.status == 200
        for body, status in (({"per_day": 4}, 200), ({"leagues": ["C"]}, 400), ({"ours": [{"bot": "nobody"}]}, 400),
                             ({"pictures": {"greedy": {"kind": "co", "name": "Andy"}, "jakeman": {"kind": "unit", "name": "Tank", "army": "os"}}}, 200), ({"pictures": {"jakeman": None}}, 200),
                             ({"pictures": {"ann-bot": None}}, 400), ({"pictures": {"greedy": {"kind": "co", "name": "http://x"}}}, 400), ({"pictures": []}, 400)):
            async with w.http.post(w.root + "/playtest/admin/practice", headers=auth, json=body) as r:
                assert r.status == status, body
        assert w.P.config["per_day"] == 4 and w.p.store.read("playtest/practice.json") is None and w.p.store.read("playtest/practice-trial.json")
        await w.go()
        w.P.load()
        assert w.P.config["pictures"] == {"greedy": {"kind": "co", "name": "Andy"}}
        assert len(w.P.doc["sets"]) == 1 and w.P.config["per_day"] == 4      # a restart in the middle of a set
        await w.win(w.ids["ann-bot"])
        await w.P._settle()
        assert w.P.doc["bots"][w.ids["ann-bot"]]["games"] == 2
    practice(test, tmp_path, monkeypatch, on="trial")


def test_a_requested_playtest_never_waits_for_practice(tmp_path, monkeypatch):
    async def test(w):
        ann = w.ids["ann-bot"]
        async def ask():
            rec, err = await w.p.create({"id": "operator", "login": "t"}, "test", {"map": "7", "bots": ["greedy", "ann-bot"], "games": 2, "cos": ["Andy", "Max"]})
            assert err is None, err
            return rec["id"]
        await w.go()
        job = await w.claim()
        held = w.p.playing("ann-bot")
        assert job and held and w.reg.used_today("ann-bot") == 0       # none of the games people can ask for
        pid = await ask()
        if w.p.at_once(w.reg.get("ann-bot")) > held:
            assert (await w.claim())["id"] == pid                      # asked for later, played first
        await w.go()
        assert job["id"] not in w.p.recs and w.p.playing("ann-bot") <= 1
        assert (await w.p.outside_act(job["id"], job["n"], {"state": {}}))[1] == "no such game"        # its worker stops
        await w.claim()
        await w.go()
        assert set(w.p.recs) == {pid} and w.P.today(ann) == 0 and not (w.P.doc["bots"][ann]["games"])   # nothing counted, and none begun beside it
        await w.p.cancel(pid)
        await w.go()
        assert len(w.p.recs) == 1 and next(iter(w.p.recs.values()))["ladder"]["practice"]
        # Cloud Run is full: the same, for a playtest without the bot.
        job = await w.claim()
        monkeypatch.setattr(pt, "CLOUD_MAX", w.p.cloud.in_flight())
        rec, err = await w.p.create({"id": "operator", "login": "t"}, "test", {"map": "7", "bots": ["greedy", "greedy"], "games": 2, "cos": ["Andy", "Max"]})
        assert err is None, err
        await w.go()
        assert job["id"] not in w.p.recs and set(w.p.recs) == {rec["id"]}
    practice(test, tmp_path, monkeypatch)


# ratings ---------------------------------------------------------------------
ALL = {"pool": [7], "ours": [{"bot": b} for b in ("greedy", "commanderwars-counterpoint", "search")]}
ACCOUNT = {"id": "77", "login": "ann"}


def rated(test, tmp_path, monkeypatch, provisional="1", testers=(), config=ALL):
    """ann-bot and ann-two are one account's, bob-bot another's; only ann-bot's owner asks for a rating."""
    async def go(w):
        w.api.signup = SimpleNamespace(operators=frozenset(), doc={"bots": {}}, config={"testers": list(testers), "exempt": []}, mine=lambda b: {"id": b["name"], "in": None})
        for name, uid in (("ann-bot", "77"), ("ann-two", "77"), ("bob-bot", "88")):
            rec, key = await w.change("add", name, None, account={"id": uid, "login": name.split("-")[0]})
            w.bots[name], w.ids[name] = Bot(w.http, w.root + bot_api.PREFIX, key), rec["id"]
        w.ask = lambda name="ann-bot", **more: w.change("practice", name, None, on=True, rated=True, account=ACCOUNT, **more)
        w.row = lambda: w.P.doc["bots"].get(w.ids["ann-bot"], {}).get("rated")

        async def play(results):
            """ann-bot's games: "w", "l" or "d" for each."""
            for c in results:
                if not w.p.recs:
                    await w.go()
                job = await w.claim()
                assert job, w.logs
                me = w.P.seats(w.p.get(job["id"]), job["n"]).index(w.ids["ann-bot"]) + 1
                await w.play(job, {"w": me, "l": 3 - me, "d": None}[c])
                await w.P._settle()
        w.games = play
        await test(w)
    practice(go, tmp_path, monkeypatch, bots=(), config=config, join=False, provisional=provisional)


def test_a_rating_from_practice_games(tmp_path, monkeypatch):
    async def test(w):
        ann = w.ids["ann-bot"]
        await w.ask()
        assert w.P.bot(ann)["practice"] == {"on": True, "rated": JAN}
        before = w.P.anchors()
        await w.games("wwlw")
        d = (await w.get("/playtest/api/practice/ann-bot.json"))[1]
        assert d["rating"] == {"rating": None, "pm": None, "games": 4, "placement": [4, 6], "provisional": False}
        await w.games("dlw")
        d = (await w.get("/playtest/api/practice/ann-bot.json"))[1]["rating"]
        assert d["placement"] is None and 800 < d["rating"] < 1600 and d["pm"] > 200 and d["provisional"] and d["games"] == 6
        assert w.P.mine(w.P.bot(ann))["rating"] == d and (await w.bots["ann-bot"].ok("GET", "/me"))["practice"]["rating"] == d
        assert w.P.anchors() == before and set(w.P.doc["bots"]) == {ann}        # ours aren't moved
        status, all_ = await w.get("/playtest/api/ratings.json")
        assert status == 200 and [(x["name"], x["kind"]) for x in all_["rows"] if x["kind"] != "own"] == [("FlakBot 53", "sealed"), ("Counterpoint", "open"), ("Greedy", "open")]
        assert next(x for x in all_["rows"] if x["kind"] == "own") == {"kind": "own", "badges": [], "name": "ann-bot", "author": w.P.bot(ann)["owner"], "page": "/bots/ann-bot", "version": None, **{k: v for k, v in d.items() if k != "needs"}} and d["needs"] is None and d["league"] is None
        assert [x["rating"] for x in all_["rows"]] == sorted((x["rating"] for x in all_["rows"]), reverse=True) and ann not in json.dumps(all_) and '"77"' not in json.dumps(all_)
        assert w.L.doc["bots"] == {}
    rated(test, tmp_path, monkeypatch)


def test_ours_being_unsure_is_part_of_it():
    def one(sd):
        x = {"stretches": [{"node": "a#0", "games": 9, "spread": 30}], "results": [["a#0", L.OURS + "jakeman", [4, 0, 4]]]}
        PR.Practice._refit(x, {GREEDY: [800.0, 0.0], L.OURS + "jakeman": [1200.0, sd]})
        return x
    sure, unsure = one(0.0), one(107.0)
    assert abs(unsure["rd"] - math.hypot(sure["rd"], 107)) < 15 and abs(sure["r"] - unsure["r"]) < 30


def test_one_game_at_a_time_and_opponents_near_it(tmp_path, monkeypatch):
    async def test(w):
        await w.ask()
        await w.change("games", "ann-bot", "test", games=4)
        met = []
        for _ in range(4):
            await w.go()
            (rec,) = w.p.recs.values()
            assert rec["ladder"]["rated"]
            met.append(next(x for x in rec["ladder"]["who"] if L.ours(x)))
            job = await w.claim()
            assert await w.claim() is None      # the pair's other game waits
            for _ in range(2):
                await w.play(job, w.P.seats(rec, job["n"]).index(w.ids["ann-bot"]) + 1)
                await w.P._settle()
                job = await w.claim()
        assert met.count(GREEDY) <= 1 and met[-1] == L.OURS + "search", met
    rated(test, tmp_path, monkeypatch, config={**ALL, "per_day": 20})


def test_leaving_loses_and_skipping_gets_the_same_one(tmp_path, monkeypatch):
    async def test(w):
        await w.ask()
        await w.go()
        (rec,) = w.p.recs.values()
        other = next(x for x in rec["ladder"]["who"] if L.ours(x))
        w.late[0] += L.AWAY_S + 1      # offline before the first game: nothing to count, and the same opponent again
        await w.P.tick()
        await w.P.tick()
        assert w.p.recs == {} and w.row() is None
        await w.go()
        (rec,) = w.p.recs.values()
        assert other in rec["ladder"]["who"]
        job = await w.claim()
        w.late[0] += bot_api.GONE_S + 1
        await w.p.give_up(job["id"], job["n"], "ann-bot")
        await w.P.tick()
        d = (await w.get("/playtest/api/practice/ann-bot.json"))[1]
        x = d["versions"][0]["against"][0]
        assert w.row()["games"] == 1 and w.row()["results"][0][2] == [0, 0, 1] and (x["lost"], x["unfinished"]) == (1, 0)
        assert d["recent"][0]["left"] and d["recent"][0]["seats"][d["recent"][0]["winner"] - 1]["ours"]
        # A game that we stop counts for nobody.
        await w.P.tick()
        await w.go()
        job = await w.claim()
        await w.p.cancel(job["id"])
        await w.P.tick()
        assert w.row()["games"] == 1
    rated(test, tmp_path, monkeypatch)


def test_nobody_is_rated_without_asking(tmp_path, monkeypatch):
    async def test(w):
        ann = w.P.bot(w.ids["ann-bot"])
        await w.change("practice", "ann-bot", None, on=True, account=ACCOUNT)        # the switch as it was before there were ratings
        await w.games("ww")
        assert w.row() is None and "rating" not in (await w.get("/playtest/api/practice/ann-bot.json"))[1] and "rating" not in (await w.bots["ann-bot"].ok("GET", "/me"))["practice"]
        await w.go()        # a pair begun before its owner asked doesn't count
        await w.ask()
        await w.games("ww")
        assert w.row() is None
        await w.games("l")
        assert w.row()["games"] == 1 and w.P.doc["bots"][ann["id"]]["games"] == 5
        with pytest.raises(api_bots.Refusal, match="Only bob-bot's owner"):
            await w.change("practice", "bob-bot", "operator", on=True, rated=True)
        assert "practice" not in w.P.bot(w.ids["bob-bot"])
        await w.change("practice", "ann-bot", None, on=False, account=ACCOUNT)
        await w.ask("ann-two")
        assert w.P.asked(w.P.bot(w.ids["ann-two"])) and not w.P.asked(w.P.bot(w.ids["ann-bot"]))
    rated(test, tmp_path, monkeypatch)


def test_ours_have_their_league_ratings_once_placed(tmp_path, monkeypatch):
    async def test(w):
        await w.ask()
        await w.games("wlwlwl")
        old, games = dict(w.row()), w.row()["results"]
        rows = {"commanderwars-counterpoint": {"games": 6, "r": 1400.0, "rd": 90.0}, "search-ai": {"games": 5, "r": 900.0, "rd": 90.0}}
        league = w.api.league = SimpleNamespace(config={"entrants": [], "inactive_days": 14, "active_games": 10}, public_on=True, games_on=False, counts=True, doc={"bots": rows, "season": "2027-01", "leagues": [{"name": "C League", "line": None}]}, entrants=lambda: {"ann-bot": {"id": "ann-bot"}}, _line=lambda who, e: {"rating": league.at}, at=None, public=lambda: {"rows": []})
        now = w.P.anchors()
        assert now[L.OURS + "commanderwars-counterpoint"] == [1400.0, 90.0] and now[L.OURS + "search"] == [1305.0, 137.0] and now[GREEDY] == [800.0, 0.0]
        await w.P.tick()
        assert w.row()["r"] > old["r"] + 20 and w.row()["results"] == games and w.row()["games"] == 6      # worked out again, from the same games
        # Verified and placed in the league: no rating here any more.
        w.api.signup.mine = lambda b: {"id": "ann-bot", "in": {"version": 1}}
        ann = w.P.bot(w.ids["ann-bot"])
        assert w.P.rating(ann) and w.P.rated(ann)
        league.at = 1000
        assert w.P.rating(ann) is None and not w.P.rated(ann) and w.P.mine(ann)["verified"] == "ann-bot" and w.P.ratings()["rows"] == []
    rated(test, tmp_path, monkeypatch)


def test_a_trial_is_for_testers(tmp_path, monkeypatch):
    async def test(w):
        await w.change("hide", "ann-bot", "test")
        with pytest.raises(api_bots.Refusal, match="hidden"):
            await w.change("practice", "ann-bot", None, on=True, account=ACCOUNT)
        await w.ask(hidden_ok=True)
        await w.games("wwlwlw")
        bot = lambda name: w.P.bot(w.ids[name])
        assert w.P.rates("77") and not w.P.rates("88") and not w.P.rates(None) and "rated" in w.P.mine(bot("ann-bot")) and "rated" not in w.P.mine(bot("bob-bot"))
        for path in ("/playtest/api/practice/ann-bot.json", "/playtest/api/ratings.json"):
            assert (await w.get(path))[0] == 404, path
            async with w.http.get(w.root + path, headers={"Authorization": f"Bearer {ADMIN}"}) as r:
                assert r.status == 200, path
        assert w.P.page("ann-bot", "77")["rating"]["games"] == 6 and w.P.page("ann-bot", "88") is None and w.P.page("ann-bot") is None
        assert [x["name"] for x in w.P.ratings("77")["rows"] if x["kind"] == "own"] == ["ann-bot"] and not [x for x in w.P.ratings("88")["rows"] if x["kind"] == "own"]
        await w.change("show", "ann-bot", "test")
        status, d = await w.get("/playtest/api/practice/ann-bot.json")      # listed: its results, without a rating
        assert status == 200 and "rating" not in d and "rated" not in json.dumps(d)
    rated(test, tmp_path, monkeypatch, provisional="trial", testers=["77"])


def test_off_there_are_no_ratings(tmp_path, monkeypatch):
    async def test(w):
        assert PR.PROVISIONAL == "0"
        await w.ask()
        await w.games("ww")
        d = (await w.get("/playtest/api/practice/ann-bot.json"))[1]
        assert w.row() is None and "rating" not in d and (await w.get("/playtest/api/ratings.json"))[0] == 404 and "rated" not in w.P.mine(w.P.bot(w.ids["ann-bot"]))
    rated(test, tmp_path, monkeypatch, provisional="0")


def test_commitments(tmp_path, monkeypatch):
    async def test(w):
        zk, seal = "ab" * 32, "sha256:" + "cd" * 32
        assert L.commitment_in(f" {zk} ") == {"value": zk, "kind": "proof"} and L.commitment_in(seal)["kind"] == "sealed" and not any(map(L.commitment_in, ("", None, zk[1:], zk.upper(), "md5:" + zk, zk + "\n<b>")))
        ann, bot = w.ids["ann-bot"], lambda: w.P.bot(w.ids["ann-bot"])
        row = lambda: w.P.doc["bots"][ann]
        await w.ask()
        say = lambda connecting=True, **h: w.P.said(bot(), {k.replace("_", "-"): v for k, v in h.items()}, connecting)
        await w.go()        # its own calls here give no version
        say(Bot_Version="v1")
        await w.games("w")
        say(Bot_Version="v1", Bot_Commitment=zk)
        at = row()["said"]["commitment"]["at"]
        await w.games("w")          # the pair's other game began after it was given: it has it
        w.late[0] += 60
        say(False, Bot_Version="v1")                # a request without the header changes nothing
        say(Bot_Version="v1", Bot_Commitment=zk)
        assert row()["said"]["commitment"] == {"value": zk, "kind": "proof", "at": at}
        d = (await w.get("/playtest/api/practice/ann-bot.json"))[1]
        assert [(v["label"], v["games"], v.get("commitment", {}).get("value")) for v in d["versions"]] == [("v1", 1, zk), ("v1", 1, None)]      # another version, and the first stays as it was
        assert w.P.told(bot())["commitment"] == zk
        say(Bot_Commitment="nonsense", Bot_Version="v1")
        assert row()["said"]["commitment"]["value"] == zk and "Bot-Commitment" in w.P.told(bot())["problem"]
        # Set at /bots: with the version the bot gives, or none.
        await w.P.commit(bot(), seal)
        assert row()["said"]["commitment"] == {"value": seal, "kind": "sealed", "at": at + 60} and row()["said"]["label"] == "v1" and w.P.mine(bot())["commitment"]["value"] == seal
        say(Bot_Version="v1")
        assert row()["said"]["commitment"]["value"] == seal
        await w.P.commit(bot(), zk)
        assert row()["said"]["commitment"]["at"] == at      # when we first had it
        with pytest.raises(ValueError):
            await w.P.commit(bot(), "x")
        await w.P.commit(bot(), "")
        await w.go()
        say(Bot_Version="v1")
        assert "commitment" not in row()["said"]
        n = len(row()["changes"])
        await w.games("ww")
        assert len(row()["changes"]) == n + 1 and "commitment" not in row()["changes"][-1] and len(row()["versions"]) == 2
    rated(test, tmp_path, monkeypatch)


def test_what_a_league_needs():
    f, all_, last = N.facts, list(N.TABLE), {"last": "A League"}
    may = lambda x: [N.may(name, x) for name in all_]
    assert all_ == L.CONFIG["leagues"]
    assert [may(x) for x in (f(), f(committed=True), f(proven=True), f(every_game=True, **last), f(run=True, **last))] == [[True, False, False, False], [True, True, False, False], [True, True, True, False], [True] * 4, [True] * 4]
    assert not N.may("Another League", f(proven=True)) and N.may("Another League", f(run=True))
    # Climbing: a new bot gets B at most, A takes 20 games, S a season finished in A or S.
    assert may(f(run=True, games=6)) == may(f(run=True, games=19)) == [True, True, False, False] and may(f(run=True, games=20)) == may(f(run=True, last="B League")) == [True, True, True, False]
    assert N.missing("A League", f(games=12)) == ["8 more rated games", "get verified"] and N.missing("A League", f(run=True, games=19)) == ["1 more rated game"]
    assert N.missing("S League", f(run=True)) == ["finish a season in A League or S League"]
    # Updates: one in 7 days, two in a season, one in a season.
    at = [JAN + d * N.DAY for d in (0, 7, 14)]
    assert [may(f(run=True, updates=at[:n], **last)) for n in range(4)] == [[True] * 4, [True] * 4, [True, True, True, False], [True, True, False, False]]
    assert may(f(run=True, updates=[JAN, JAN + 6 * N.DAY], **last)) == [True, False, True, False]
    assert N.allowance("A League", at[:1], JAN) == {"league": "A League", "left": 1, "most": 2, "per": "season"} and N.allowance("B League", at[:1], at[1])["left"] == 1 and N.allowance("B League", at[:1], JAN + 60)["left"] == 0 and N.allowance("C League", at, JAN) is None


def test_staying_active():
    now, day = JAN + 40 * N.DAY, lambda n: N.day_of(JAN + n * N.DAY)
    days = lambda there, down=(): {day(n): [0, 0] if n in down else [86400 if n in there else 0, 86400] for n in range(41)}
    times = lambda *ns: [JAN + n * N.DAY for n in ns]
    owed = lambda d, t, **more: N.owed({"days": d, "begin": JAN}, t, now, **more)
    assert owed(days(range(41)), times(*range(28, 38))) == 0
    assert owed(days(()), times(*range(30, 39))) == 1 and owed(days(()), []) == 10       # it wasn't there
    assert owed(days(range(41)), times(2, 3, 4)) == 0        # it was there, and we had no games for it
    assert owed(days((), down=range(20, 41)), times(*range(10, 20))) == 0       # our side was down
    ten = times(26, 26, 26, 26, 26, 30, 30, 30, 30, 30)
    assert owed(days(()), ten) == 0 and owed(days(()), ten, ahead=3) == 5      # the author hears of it before
    assert N.owed({"days": days(()), "begin": now - 5 * N.DAY}, [], now) == 0        # it began, or came back, lately
    r = {}
    N.seen(r, True, JAN)
    N.seen(r, True, JAN + 20)
    N.seen(r, False, JAN + 40)
    N.seen(r, True, JAN + 4000)       # a longer gap was ours
    assert r["days"] == {N.day_of(JAN): [320, 340]}


def test_places_go_to_bots_that_qualify():
    names, run, none = L.CONFIG["leagues"], N.facts(run=True, last="A League"), N.facts()
    # The strongest two aren't verified: they take places in C, and the lines above are the others'.
    bots = {"x0": (1800, none), "x1": (1700, none), **{f"b{i:02}": (1300 - 10 * i, run) for i in range(18)}}
    to, leagues = N.layout(bots, names, L.sizes)
    sizes = {n: sum(v == n for v in to.values()) for n in names}
    assert [x["name"] for x in leagues] == ["A League", "B League", "C League"]
    assert to["x0"] == to["x1"] == "C League" and to["b00"] == leagues[0]["name"] and len(to) == 20 and sizes[leagues[0]["name"]] == L.sizes(20, 4)[0]
    assert all(x["line"] is None or x["line"] < 1300 for x in leagues)
    # With too few that qualify, a league doesn't open.
    few = {**{f"x{i:02}": (1800 - i, none) for i in range(15)}, **{f"b{i}": (1200 - i, run) for i in range(5)}}
    assert [x["name"] for x in N.layout(few, names, L.sizes)[1]] == ["C League"]
    assert [x["name"] for x in N.layout({**few, "b5": (300, run)}, names, L.sizes)[1]] == ["B League", "C League"]
    assert N.layout({}, names, L.sizes) == ({}, [{"name": "C League", "line": None}])
    # Everyone verified: as it always was.
    all_ = {f"b{i:02}": (1300 - 10 * i, run) for i in range(28)}
    to, leagues = N.layout(all_, names, L.sizes)
    assert [sum(v == x["name"] for v in to.values()) for x in leagues] == L.sizes(28, 4)
    committed = {k: (r, N.facts(committed=True)) for k, (r, _) in all_.items()}
    assert {x["name"] for x in N.layout(committed, names, L.sizes)[1]} == {"B League", "C League"}


def test_a_home_bots_league(tmp_path, monkeypatch):
    async def test(w):
        ann, zk, badge = w.ids["ann-bot"], "ab" * 32, set()
        w.api.proven = lambda who: {"proven": 6, "asked": 6} if who in badge else None
        lines = [{"name": "A League", "line": 1000}, {"name": "B League", "line": 900}, {"name": "C League", "line": None}]
        w.api.league = SimpleNamespace(config={"entrants": [], "inactive_days": 14, "active_games": 10}, public_on=True, games_on=False, counts=True, doc={"bots": {}, "season": "2027-01", "leagues": lines}, entrants=lambda: {}, public=lambda: {"rows": []})
        show = lambda: w.P.rating(w.P.bot(ann))
        await w.ask()
        await w.games("wwwwww")
        assert show()["rating"] > 1300 and show()["league"] == "C League" and show()["needs"] == {"league": "B League", "steps": ["4 more rated games against Battle Lab’s bots", "commit to your bot"]}
        await w.P.commit(w.P.bot(ann), zk)
        for _ in range(3):
            await w.go()
            await w.P.commit(w.P.bot(ann), zk)      # its calls here give no version
            await w.games("ww")
        x = w.row()
        assert x["games"] == 12 and x["committed"]["games"] == 6 and show()["league"] == "B League" and show()["needs"] == {"league": "A League", "steps": ["8 more rated games", "get verified"]}
        # The proofs' icon: up after its next game, and down when it's gone, but not in the middle of one.
        w.P.config["per_day"] = 40
        badge.add(ann)
        x["games"] = 20
        await w.P.tick()
        assert show()["league"] == "B League"
        await w.games("w")
        assert show()["league"] == "A League" and show()["needs"] is None
        job = await w.claim()
        badge.clear()
        await w.P.tick()
        assert show()["league"] == "A League"
        await w.play(job, w.P.seats(w.p.get(job["id"]), job["n"]).index(ann) + 1)
        await w.P.tick()
        assert show()["league"] == "B League"
        rows = w.P.ratings()["rows"]
        assert [r["league"] for r in rows if r["kind"] == "own"] == ["B League"] and "needs" not in rows[0]
        # Places at a season's end: once it has played enough. A new season places it again.
        assert w.P.placed() == {}
        x["played"] = L.ACTIVE
        assert w.P.placed() == {"own:" + ann: (x["r"], N.facts(committed=True, games=x["games"], last="B League", ours=x["games"] - 8))}
        w.api.league.doc.update(season="2027-02", leagues=lines[2:])
        await w.P.tick()
        assert show()["league"] == "C League" and x["played"] == 0 and show()["needs"] is None
        # The league isn't open: no leagues.
        w.api.league.public_on = False
        await w.P.tick()
        assert show()["league"] is None
    rated(test, tmp_path, monkeypatch, config={**ALL, "per_day": 40})


@pytest.mark.parametrize("trick", ["off and on", "off", "hide and show", "hide", "disable and enable", "disable", "new key", "rename", "delete", "delete and add", "another bot's on"])
@pytest.mark.parametrize("leaves", [True, False])
def test_no_switch_drops_a_loss_or_starts_placement_over(tmp_path, monkeypatch, trick, leaves):
    async def test(w):
        ann, name, switch = w.ids["ann-bot"], ["ann-bot"], lambda do, who="ann-bot", **k: w.change(do, who, None, account=ACCOUNT, **k)
        off = lambda: switch("practice", on=False)

        async def do():
            for step in {"off and on": (off, w.ask), "off": (off,), "hide and show": (lambda: switch("hide"), lambda: switch("show")), "hide": (lambda: switch("hide"),),
                         "disable and enable": (lambda: switch("off"), lambda: switch("on")), "disable": (lambda: switch("off"),), "new key": (lambda: switch("rotate"),),
                         "delete": (lambda: switch("delete"),), "delete and add": (lambda: switch("delete"), lambda: switch("add"), w.ask), "another bot's on": (lambda: w.ask("ann-two"),)}[trick]:
                await step()
        await w.ask()
        await w.games("ll")
        assert w.row()["games"] == 2
        job = None
        while not job:
            await w.go()
            job = await w.claim()
        if trick == "rename":       # not during a game
            with pytest.raises(ValueError):
                await w.p.runner.api_bots.rename("ann-bot", "ann-new", "ann", account=ACCOUNT)
        else:
            await do()
        if leaves:
            w.late[0] += bot_api.GONE_S + 1
            await w.p.give_up(job["id"], job["n"], "ann-bot")
        else:
            await w.play(job, 2 - w.P.seats(w.p.get(job["id"]), job["n"]).index(ann))
        await w.P.tick()
        await w.P._settle()
        assert w.row()["games"] == 3 and sum(x[2][2] for x in w.row()["results"]) == 3, w.row()
        if trick == "rename":
            await w.p.drop_waiting(job["id"], "test")       # the pair's other game
            await w.p.runner.api_bots.rename("ann-bot", "ann-new", "ann", account=ACCOUNT)
            assert w.row()["games"] == 3
        assert w.P._now(w.P.row(ann)) is None and w.row()["games"] < L.PLACEMENT
    rated(test, tmp_path, monkeypatch, config={**ALL, "per_day": 20})


@pytest.mark.parametrize("full", [False, True])
def test_a_requested_playtest_waits_for_a_rated_game(tmp_path, monkeypatch, full):
    async def test(w):
        await w.ask()
        await w.go()
        job = await w.claim()
        if full:        # Cloud Run has no place left, and the playtest is somebody else's
            monkeypatch.setattr(pt, "CLOUD_MAX", w.p.cloud.in_flight())
        rec, err = await w.p.create({"id": "operator", "login": "t"}, "test", {"map": "7", "bots": ["greedy", "greedy" if full else "ann-bot"], "games": 2, "cos": ["Andy", "Max"]})
        assert err is None, err
        await w.go()
        assert set(w.p.recs) == {job["id"], rec["id"]} and (full or await w.claim() is None)
        await w.play(job, 2 - w.P.seats(w.p.get(job["id"]), job["n"]).index(w.ids["ann-bot"]))
        await w.P._settle()
        assert w.row()["games"] == 1 and w.row()["results"][0][2] == [0, 0, 1]
        assert full or (await w.claim())["id"] == rec["id"]        # its turn, before the pair's other game
    rated(test, tmp_path, monkeypatch)


def test_games_with_proofs(tmp_path, monkeypatch):
    async def test(w):
        ann = w.ids["ann-bot"]
        assert not await w.P.add_proven("bot-gone", "g1", "greedy", "win") and not w.P.rated(w.P.bot(ann))
        await w.ask()
        assert w.P.rated(w.P.bot(ann)) and w.row() is None
        before = w.P.anchors()
        for g, other, result in (("g1", "greedy", "win"), ("g1", "greedy", "win"), ("g2", "jakeman", "loss")):
            assert await w.P.add_proven(ann, g, other, result)
        w.P.load()      # a restart
        assert await w.P.add_proven(ann, "g2", "jakeman", "loss")
        for on in (False, True):        # off and on again: the games from before still count
            await w.change("practice", "ann-bot", None, on=on, rated=on, account=ACCOUNT)
            assert await w.P.add_proven(ann, "g3", "search", "draw")
        x = w.row()
        assert x["games"] == x["committed"]["games"] == 2 and {b: n for _, b, n in x["results"]} == {GREEDY: [1, 0, 0], L.OURS + "jakeman": [0, 0, 1]}      # the draw is proven, and not rated
        assert w.P.anchors() == before and set(w.P.doc["bots"]) == {ann}
        with pytest.raises(ValueError):
            await w.P.add_proven(ann, "g4", "nobody", "win")
        assert all("proven" not in r for r in w.P.ratings()["rows"])
        w.api.proven = lambda who: {"proven": 6, "asked": 6} if who == ann else None
        assert [r.get("proven") for r in w.P.ratings()["rows"] if r["kind"] == "own"] == [{"proven": 6, "asked": 6}] and w.P.page("ann-bot")["proven"]["proven"] == 6
    rated(test, tmp_path, monkeypatch)


def test_one_bot_of_an_owner_in_rated_games(tmp_path, monkeypatch):
    async def test(w):
        bot = lambda name="ann-bot": w.P.bot(w.ids[name])
        line = lambda: next((x for x in w.P.ratings()["rows"] if x["name"] == "ann-bot"), None)
        paused = []

        async def rest(ids, by):
            paused.append(ids)
        w.api.signup.rest = rest
        await w.ask()
        await w.games("wlwlwl")
        await w.go()
        job = await w.claim()       # a game it's playing when the other bot is turned on
        rating = line()["rating"]
        await w.ask("ann-two")
        await one_bot.only(w.P.bots, bot("ann-two"))
        assert paused == [[w.ids["ann-bot"]]] and not w.P.asked(bot()) and w.P.asked(bot("ann-two")) and w.P.idle(bot()) and bot()["practice"]["idle"] == int(w.P.clock())
        assert line()["rating"] == rating and not line()["inactive"] and line()["league"] is None
        await w.play(job, 1)
        await w.P._settle()
        assert w.row()["games"] == 7        # it counts
        w.late[0] += 16 * 86400
        w.row()["days"] = {N.day_of(w.P.clock() - n * N.DAY): [0, 86400] for n in range(17)}        # turned off, while we were there
        assert line()["inactive"] and w.P.placed() == {}
        await w.ask()
        await one_bot.only(w.P.bots, bot())
        assert w.P.asked(bot()) and not w.P.asked(bot("ann-two")) and line()["inactive"]        # until it has played again
        w.api.signup.config["exempt"] = ["ann-two"]
        await w.ask("ann-two")
        await one_bot.only(w.P.bots, bot("ann-two"))
        assert w.P.asked(bot()) and w.P.asked(bot("ann-two"))
    rated(test, tmp_path, monkeypatch)


def test_a_bot_gives_only_so_many_new_commitments_a_day(tmp_path, monkeypatch):
    async def test(w):
        bot = lambda: w.P.bot(w.ids["ann-bot"])
        await w.ask()
        for n in range(200):
            w.P.said(bot(), {"Bot-Version": "v1", "Bot-Commitment": f"{n:064x}"}, True)
        kept = w.P.doc["bots"][w.ids["ann-bot"]]["commitments"]
        assert len(kept) == PR.COMMITMENTS and "more than" in w.P.told(bot())["problem"]
        w.P.said(bot(), {"Bot-Version": "v1", "Bot-Commitment": f"{0:064x}"}, True)     # one it has
        assert "problem" not in w.P.told(bot())
        with pytest.raises(ValueError, match="new commitments a day"):
            await w.P.commit(bot(), f"{999:064x}")
        w.late[0] += 86400
        await w.P.commit(bot(), f"{999:064x}")
    rated(test, tmp_path, monkeypatch)


def test_a_commitment_is_one_bots(tmp_path, monkeypatch):
    async def test(w):
        zk, bot = "ab" * 32, lambda name: w.P.bot(w.ids[name])
        await w.ask()
        await w.P.commit(bot("ann-bot"), zk)
        await w.P.commit(bot("ann-bot"), "")
        await w.P.commit(bot("ann-bot"), zk)        # its own, again
        for text in (zk, "sha256:" + zk):
            with pytest.raises(ValueError, match="^Another bot has used that commitment") as e:
                await w.P.commit(bot("bob-bot"), text)
            assert "ann" not in str(e.value)
        w.P.said(bot("bob-bot"), {"Bot-Version": "v1", "Bot-Commitment": zk}, True)
        assert "another bot has used" in w.P.told(bot("bob-bot"))["problem"] and "commitment" not in w.P.told(bot("bob-bot"))
        await w.change("delete", "ann-bot", None, account=ACCOUNT)
        assert one_bot.taken(w.P.bots, bot("bob-bot"), zk) and not one_bot.taken(w.P.bots, bot("ann-two"), zk)       # the account's own deleted bot
    rated(test, tmp_path, monkeypatch)


def test_the_history_of_versions(tmp_path, monkeypatch):
    async def test(w):
        bot, zk = lambda: w.P.bot(w.ids["ann-bot"]), "ab" * 32
        say = lambda **h: w.P.said(bot(), {k.replace("_", "-"): v for k, v in h.items()}, True)
        await w.ask()
        for _ in range(3):
            await w.go()        # its own calls here give no version
            say(Bot_Version="v1", Bot_Version_Note="First.")
            await w.games("wl")
        first = list(L.shown(w.row()))
        await w.go()
        say(Bot_Version="v2", Bot_Commitment=zk)
        await w.games("ww")
        status, d = await w.get("/playtest/api/practice/ann-bot.json")
        two, one = d["log"]
        assert (one["label"], one["note"], one["won"], one["lost"], one["drawn"], one["unfinished"]) == ("v1", "First.", 3, 3, 0, 0) and one["start"] is None and one["end"] == first and one["commitment"] is None
        assert (two["label"], two["won"], two["lost"]) == ("v2", 2, 0) and two["start"] == first and two["end"] == list(L.shown(w.row())) and two["commitment"]["value"] == zk and two["how"] is None
        assert sum(x["won"] + x["lost"] for x in one["against"]) == 6
        # A version that began before these were kept has all its results all the same.
        r = w.P.doc["bots"][w.ids["ann-bot"]]
        for k in ("against", "start", "end", "how", "to"):
            del r["changes"][-1][k]
        await w.go()
        say(Bot_Version="v2", Bot_Commitment=zk)
        await w.games("l")
        two = (await w.get("/playtest/api/practice/ann-bot.json"))[1]["log"][0]
        assert (two["label"], two["won"], two["lost"]) == ("v2", 2, 1)
    rated(test, tmp_path, monkeypatch)


def test_updates_and_time_away_from_home(tmp_path, monkeypatch):
    monkeypatch.setitem(N.TABLE["B League"], "ours", 0)
    async def test(w):
        ann = w.ids["ann-bot"]
        bot = lambda: w.P.bot(ann)
        lines = [{"name": "B League", "line": 900}, {"name": "C League", "line": None}]
        w.api.league = SimpleNamespace(config={"entrants": [], "inactive_days": 14, "active_games": 10}, public_on=True, games_on=False, counts=True, doc={"bots": {}, "season": "2027-01", "leagues": lines}, entrants=lambda: {}, public=lambda: {"rows": []})
        w.P.config["per_day"] = 60
        show = lambda: w.P.rating(bot())

        async def pairs(n, c, results="ww"):
            for _ in range(n):
                await w.go()
                await w.P.commit(bot(), c * 64)
                await w.games(results)
        await w.ask()
        await pairs(3, "a")
        x = w.row()
        assert show()["league"] == "B League" and not x.get("updates") and w.P.mine(bot())["updates"] == {"league": "B League", "left": 1, "most": 1, "per": "week"}
        # Another commitment is an update: placed again, in its league until that's done.
        await pairs(1, "b", "ll")
        assert len(x["updates"]) == 1 and x["again"] == 12 and show()["league"] == "B League" and w.P.mine(bot())["updates"]["left"] == 0 and x["stretches"][-1]["spread"] == PR.R.AGAIN_SPREAD
        lines[0]["line"] = round(x["committed"]["r"])
        await pairs(2, "b", "ll")
        assert x["again"] is None and show()["league"] == "C League"        # down, in the middle of a season
        # One more within the week: no B until the next season, however well it does.
        await pairs(3, "c")
        lines[0]["line"] = round(x["r"]) - 300
        await w.P.tick()
        assert len(x["updates"]) == 2 and show()["league"] == "C League" and "wait for next season" in show()["needs"]["steps"][0]
        # Away: no league, and a wider ± as it goes on.
        for d in range(20):
            w.late[0] += 86400
            x["days"][N.day_of(w.P.clock())] = [0, 86400]
        pm = 2 * x["rd"]
        await w.P.tick()
        assert x["away"] == 0 and show()["league"] is None and show()["inactive"] and show()["pm"] > pm and show()["back"] == 3 and w.P.placed() == {}
        await pairs(1, "c")
        assert show()["inactive"]
        await w.go()
        await w.games("w")
        assert not show()["inactive"] and show()["league"] == "C League"
    rated(test, tmp_path, monkeypatch)


def test_ours_are_placed_before_the_league_opens(tmp_path, monkeypatch):
    async def test(w):
        rows = {"commanderwars-counterpoint": {"games": 6, "r": 1400.0, "rd": 150.0}, "search-ai": {"games": 7, "r": 1500.0, "rd": 140.0}, "ours:greedy": {"games": 30, "r": 800.0, "rd": 0.0}, "someone": {"games": 9, "r": 1800.0, "rd": 60.0}}
        w.api.league = SimpleNamespace(config={"entrants": [], "inactive_days": 14, "active_games": 10}, public_on=False, games_on=False, counts=True, doc={"bots": rows, "season": "2027-01", "leagues": [{"name": "C League", "line": None}]}, entrants=lambda: {})
        got = {r["name"]: r for r in (await w.get("/playtest/api/ratings.json"))[1]["rows"]}
        assert got["Counterpoint"]["rating"] == 1400 and got["Counterpoint"]["pm"] == 300 and got["Counterpoint"]["games"] == 6 and got["Counterpoint"]["league"] is None and got["Counterpoint"]["page"] == "/bots/counterpoint"
        assert got["Greedy"]["games"] == 30 and "someone" not in got        # only ours, until the league opens
        await w.ask()
        await w.games("wlwlwl")
        assert w.P.rating(w.P.bot(w.ids["ann-bot"]))["league"] is None
        w.api.league.counts = False     # a trial's games say nothing
        assert w.P.anchors()[L.OURS + "commanderwars-counterpoint"] == [1146.0, 108.0]
    rated(test, tmp_path, monkeypatch)


def test_ratings_start_over_when_they_open(tmp_path, monkeypatch):
    async def test(w):
        async def post(body):
            async with w.http.post(w.root + "/playtest/admin/practice", json=body, headers={"Authorization": f"Bearer {ADMIN}"}) as r:
                return r.status
        await w.ask()
        await w.games("wlwlwl")
        r, played, recent = w.P.doc["bots"][w.ids["ann-bot"]], w.P.doc["bots"][w.ids["ann-bot"]]["games"], list(w.P.doc["recent"])
        assert r["rated"]["games"] == 6 and await post({"start_over": True}) == (200 if w.P.rating_trial else 400)
        if w.P.rating_trial:
            assert "rated" not in r and r["games"] == played and w.P.doc["recent"] == recent and all(c.get("end") is None for c in r["changes"]) and w.P.rated(w.P.bot(w.ids["ann-bot"]))
            await w.go()
            await w.games("w")
            assert r["rated"]["games"] == 1
        else:
            assert r["rated"]["games"] == 6
    rated(test, tmp_path / "trial", monkeypatch, provisional="trial", testers=["77"])
    rated(test, tmp_path / "open", monkeypatch)


def test_why_a_bot_waits(tmp_path, monkeypatch):
    async def test(w):
        bot, spent = lambda: w.P.bot(w.ids["ann-bot"]), [0.0]
        w.p.cloud.ladder_usd = lambda: spent[0]
        waits = lambda: w.P.mine(bot())["waits"]
        assert waits() is None      # it isn't turned on
        await w.ask()
        assert waits() == {"why": "offline", "from": None}
        await w.online()
        assert waits() is None
        # Today's money is used up: a bot on its way to a rating plays all the same.
        spent[0] = pt.LADDER_USD * (10 + PR.AHEAD) / 31      # January 10
        await w.games("wlwlwl")
        assert w.row()["games"] == 6
        await w.go()
        assert not w.P.doc["sets"] and waits() == {"why": "budget", "from": JAN // N.DAY * N.DAY + N.DAY}
        spent[0] = pt.LADDER_USD
        assert waits() == {"why": "budget", "from": JAN // N.DAY * N.DAY + 22 * N.DAY}        # nor for a new bot, once the month's is
        spent[0] = 0.0
        w.P.config["per_day"] = 6
        x = waits()
        assert x["why"] == "day" and 0 < x["from"] - w.P.clock() <= 86400 and x["from"] % 86400 == 0
        w.P.config["per_day"] = 12
        w.P.config["sets"] = 0
        assert waits() == {"why": "line", "from": None}
    rated(test, tmp_path, monkeypatch)


def test_requested_playtests_hold_up_a_rated_game_only_so_long(tmp_path, monkeypatch):
    async def test(w):
        async def ask(n=2):
            rec, err = await w.p.create({"id": "operator", "login": "t"}, "test", {"map": "7", "bots": ["greedy", "ann-bot"], "games": n, "cos": ["Andy", "Max"]})
            assert err is None, err
            return rec["id"]
        say = lambda pid: w.p.public(w.p.get(pid)).get("notice") or ""
        mine = lambda: [p for p, r in w.p.recs.items() if r.get("ladder")]
        bot = lambda: w.P.bot(w.ids["ann-bot"])
        async def at_once(job):
            return job
        w.p.handed = at_once        # no CO step
        await w.ask()
        asked = [await ask(), await ask()]
        await w.go()
        assert not mine() and not w.P.due(bot())
        job = await w.claim()
        assert job["id"] == asked[0]        # what people ask for comes first
        w.late[0] += PR.TURN_S - 60
        await w.go()
        assert not mine()
        w.late[0] += 60
        await w.go()
        (pid,) = mine()                     # until its rated game has waited long enough
        assert w.p.get(job["id"])["slots"][job["n"]]["state"] == "claimed" and "plays a rated game next" in say(asked[1])
        await w.play(job)
        job = await w.claim()
        assert job["id"] == pid and "is finishing a rated game" in say(asked[1])
        await w.go()
        assert pid in w.p.recs and not await w.claim()      # played to its end, and nothing beside it
        await w.play(job, 1)
        await w.go()
        assert w.row()["games"] == 1 and "rated" not in say(asked[1])
        job = await w.claim()
        assert job["id"] in asked           # then theirs again, before the pair's second game
        await w.play(job)
        w.late[0] += PR.TURN_S
        await w.go()
        assert (await w.claim())["id"] == pid
    rated(test, tmp_path, monkeypatch)


def test_many_requested_games_do_not_end_a_bots_rated_day(tmp_path, monkeypatch):
    async def test(w):
        await w.ask()
        for _ in range(w.reg.get("ann-bot")["caps"]["per_day"]):
            w.reg.count_game("ann-bot")
        await w.go()
        assert not w.p.recs
        w.late[0] += PR.TURN_S
        await w.go()
        assert len(w.p.recs) == 1 and (await w.claim())["id"] in w.p.recs
        # An unrated bot's practice games still leave room for what people ask for.
        await w.change("practice", "bob-bot", "test", on=True)
        for _ in range(w.reg.get("bob-bot")["caps"]["per_day"]):
            w.reg.count_game("bob-bot")
        w.late[0] += 2 * PR.TURN_S
        await w.go()
        assert not any(w.ids["bob-bot"] in r["ladder"]["who"] for r in w.p.recs.values())
    rated(test, tmp_path, monkeypatch)


def test_a_rated_bot_from_home_never_meets_the_same_one_twice_running():
    ours = {GREEDY: 800, L.OURS + "normal": 1000, L.OURS + "counterpoint": 1080, L.OURS + "jakeman": 1175, L.OURS + "search": 1395}

    def meets(rating, pairs, there=ours, rated=True, games=9, met=(), results=()):
        me, now, met = {**L.row("me"), "r": rating, "rd": 100, "games": games, "rated": {"results": [["me#0", L.OURS + w, n] for w, n in results]}}, [1000], [list(x) for x in met]
        p = SimpleNamespace(rated=lambda b: rated, _placing=lambda b: rated and games < L.PLACEMENT, clock=lambda: now[0], rng=random.Random(5))
        for _ in range(pairs):
            now[0] += 3600
            who = PR.Practice._choose(p, {"id": "me"}, {"me": {**me, "met": [list(x) for x in met]}, **{w: {**L.row(w), "r": float(r), "games": 9} for w, r in there.items()}}, list(there))
            if who:
                met.append([who, now[0]])
        return [w.removeprefix(L.OURS) for w, _ in met]
    for rating in (1550, 1900, 2600):       # however far above ours: its two nearest in turn, with no wait
        assert meets(rating, 6) == ["search", "jakeman"] * 3
    assert meets(500, 4) == ["greedy", "normal"] * 2 and meets(1100, 4) == ["counterpoint", "jakeman"] * 2
    # before it has a rating: the same, and Greedy once
    assert meets(1550, 3, games=0) == ["search", "jakeman", "search"] and meets(700, 4, games=0) == ["greedy", "normal", "counterpoint", "normal"]
    assert meets(1550, 1, met=[(L.OURS + "search", 1), (L.OURS + "search", 2)], games=4)[-1] == "jakeman"
    # and after a pair it won whole, the strongest: not after a split one, and not once it has its rating
    won = {"rating": 1180, "pairs": 1, "met": [(L.OURS + "normal", 1)], "results": [("normal", [2, 0, 0])]}
    assert meets(**won, games=2)[-1] == "search" and meets(**won, games=6)[-1] == "jakeman" and meets(**{**won, "results": [("normal", [1, 0, 1])]}, games=2)[-1] == "jakeman"
    # only when nobody else can play
    assert meets(1550, 3, there={L.OURS + "search": 1395}) == ["search"] * 3 and meets(1550, 1, there={}) == []
    assert meets(700, 2, there={GREEDY: 800}, games=0) == ["greedy"] * 2
    assert len(meets(2400, 4, rated=False)) <= 1        # a bot that plays for no rating: as before


def test_flakbot_13_is_listed_with_its_league_rating_and_meets_no_ones_bot(tmp_path, monkeypatch):
    async def test(w):
        rows = {"learned-ai": {"games": 6, "r": 1200.0, "rd": 150.0}}
        entry = {"id": "learned-ai", "title": "FlakBot 13", "author": "flakintelligence", "kind": "sealed", "version": 1, "commitment": "ab" * 32, "house": True}
        w.api.league = SimpleNamespace(config={"entrants": [entry], "inactive_days": 14, "active_games": 10}, public_on=False, games_on=False, counts=True, doc={"bots": rows, "season": "2027-01", "leagues": [{"name": "C League", "line": None}]}, entrants=lambda: {})

        async def names():
            return {r["name"]: r for r in (await w.get("/playtest/api/ratings.json"))[1]["rows"]}
        assert "FlakBot 13" not in await names()        # until the operator adds it to "ours"
        w.P.doc["config"]["ours"] = [*w.P.doc["config"]["ours"], {"bot": "learned"}]
        for n in (0, 2):        # from its first game, as any new bot; and it changes nothing for the others
            rows["learned-ai"]["games"] = n
            x = (await names())["FlakBot 13"]
            assert (x["rating"], x["games"], x["placement"], x["provisional"], x["kind"]) == (None, n, [n, 6], False, "sealed") and L.OURS + "learned" not in w.P.anchors()
        rows.pop("learned-ai")
        assert (await names())["FlakBot 13"]["placement"] == [0, 6]
        rows["learned-ai"] = {"games": 6, "r": 1200.0, "rd": 150.0}
        x = (await names())["FlakBot 13"]
        assert (x["rating"], x["pm"], x["games"], x["kind"], x["author"], x["page"]) == (1200, 300, 6, "sealed", "flakintelligence", "/bots/flakbot-13") and "committed" in x["badges"]
        assert L.OURS + "learned" not in w.P.free(w.P.bot(w.ids["ann-bot"]))     # Cloud Run doesn't play it
        monkeypatch.setattr(pt, "CLOUD_RATED", ("learned",))
        assert L.OURS + "learned" in w.P.free(w.P.bot(w.ids["ann-bot"])) and w.P.anchors()[L.OURS + "learned"] == [1200.0, 150.0]
        # a break in the league is one here too: no new pair, and everything else as it was
        ann, w13 = w.ids["ann-bot"], L.OURS + "learned"
        await w.P._count_rated(ann, w13, 0, "1")
        x = w.P.doc["bots"][ann]["rated"]
        before = (x["r"], x["rd"], w.P._against_ours(x))
        assert before[2] == 1 and "off" not in (await names())["FlakBot 13"]
        entry["off"] = True
        others = w.P.free(w.P.bot(ann))
        assert others and w13 not in others and w13 in w.P.ours() and w.P.anchors()[w13] == [1200.0, 150.0]
        x = (await names())["FlakBot 13"]
        assert x["off"] and (x["rating"], x["games"], x["page"]) == (1200, 6, "/bots/flakbot-13")
        await w.P._refitted(w.P._group(ann), w.P.anchors())
        x = w.P.doc["bots"][ann]["rated"]
        assert (x["r"], x["rd"], w.P._against_ours(x)) == before
        entry.pop("off")
        assert w13 in w.P.free(w.P.bot(ann))
    rated(test, tmp_path, monkeypatch)


def test_nobody_elses_bot_can_look_like_it_is_by_our_bots_author(tmp_path, monkeypatch):
    async def test(w):
        add = lambda name, login, uid: w.change("add", name, None, account={"id": uid, "login": login})
        for login in ("fl4kintelligence", "FlakInte11igence", "flak_intelligence"):
            with pytest.raises(api_bots.Refusal, match="too close"):
                await add("copy-bot", login, "99")
        assert (await add("fair-bot", "flak_fan", "99"))[0]["owner"] == "flak_fan"
        # Its own account can: it is that author's bot then, with no more rights than anyone's.
        assert (await add("real-bot", "flakintelligence", "55"))[0]["owner"] == PR.wrote("search-ai") == PR.wrote("learned-ai") == pt.FLAKBOT_AUTHOR
        assert PR.wrote("greedy") == "hevol-awbw"
    rated(test, tmp_path, monkeypatch)


def test_flakbot_13_plays_bots_from_home_on_cloud_run_alone(tmp_path, monkeypatch):
    async def test(w):
        monkeypatch.setattr(pt, "CLOUD_RATED", ("learned",))
        w.P.doc["config"]["ours"] = [{"bot": "learned"}]
        monkeypatch.setattr(w.P, "free", lambda b: [L.OURS + "learned"])
        await w.ask()
        await w.go()
        (pid,) = w.p.recs
        rec = w.p.recs[pid]
        assert rec["ladder"]["rated"] and {pt.variant_of(x) for x in rec["lineup"] if "house" in x} == {"learned"} and [x["name"] for x in rec["lineup"] if "house" in x] == ["FlakBot 13"]
        vm = {"rules": pt.ALL_RULES, "bots": ["search", "learned", "outside"]}
        assert w.p.cloud.plays(rec) and await w.p.claim("offline", **vm) is None
        asked = {**rec, "ladder": None}     # the same game, asked for by somebody
        assert not w.p.cloud.plays(asked) and w.p._fits(asked, "offline", {"learned"}, 1)
        monkeypatch.setattr(w.p.cloud, "room", lambda: False)       # the month's limit is reached: it waits, and the VM's other build never stands in
        assert not w.p.cloud.plays(rec) and await w.p.claim("offline", **vm) is None
        assert await w.p.claim("cloudrun", rules=pt.ALL_RULES, bots=pt.CLOUD_BOTS + pt.CLOUD_RATED + (pt.OUTSIDE,)) is None
        monkeypatch.undo()
        monkeypatch.setattr(pt, "CLOUD_OUTSIDE", True)
        monkeypatch.setattr(pt, "CLOUD_RATED", ("learned",))
        job = await w.p.claim("cloudrun", rules=pt.ALL_RULES, bots=pt.CLOUD_BOTS + pt.CLOUD_RATED + (pt.OUTSIDE,))
        assert job["id"] == pid
    rated(test, tmp_path, monkeypatch)


def test_games_with_proofs_and_ours_share_a_days_limit_and_never_overlap(tmp_path, monkeypatch):
    async def test(w):
        ann, g = w.ids["ann-bot"], SimpleNamespace(n=0, on=False)
        w.api.proof_games = SimpleNamespace(today=lambda who: g.n if who == ann else 0, playing=lambda who: g.on and who == ann)
        bot = lambda: w.P.bot(ann)
        assert w.P.refuses(bot()) is None       # not rated: proof games' own limit alone
        await w.ask()
        g.on = True
        await w.go()
        assert not w.p.recs and w.P.waits(bot()) is None        # none of ours beside one of those
        g.on = False
        await w.go()
        (pid,) = w.p.recs
        g.on = True
        assert not await w.claim()
        g.on = False
        job = await w.claim()
        assert job["id"] == pid and w.P.refuses(bot()) == "playing"
        await w.play(job)
        assert w.P.refuses(bot()) is None
        per_day = w.P.config["per_day"]
        g.n = per_day - w.P.today(ann)
        assert w.P.today(ann) == per_day and w.P.refuses(bot()) == "day" and w.P.mine(bot())["today"] == per_day
        await w.play(await w.claim())
        await w.go()
        assert not w.P.doc["sets"] and w.P.waits(bot())["why"] == "day"
    rated(test, tmp_path, monkeypatch)


def test_a_bot_rated_by_games_with_proofs_alone_stays_listed_when_they_are_off(tmp_path, monkeypatch):
    async def test(w):
        await w.ask()
        ann = w.ids["ann-bot"]
        for i in range(6):
            assert await w.P.add_proven(ann, f"g{i}", "greedy", "loss" if i % 2 else "win")
        own = lambda: [r["name"] for r in w.P.ratings()["rows"] if r["kind"] == "own"]
        assert own() == ["ann-bot"] and w.P.mine(w.P.bot(ann))["proofs"] is False
        w.api.proven = lambda who: {"proven": 6, "asked": 6}
        assert w.P.mine(w.P.bot(ann))["proofs"] is True
        await w.change("practice", "ann-bot", "test", on=False)
        assert own() == ["ann-bot"]
        await w.change("hide", "ann-bot", "test")
        assert own() == []
    rated(test, tmp_path, monkeypatch)
