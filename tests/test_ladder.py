"""The unverified ladder (server/ladder.py): who plays whom, what a game is worth, leagues and seasons, versions, and what people see.
Bots here are made up. Games are ordinary playtests that a worker claims; the tests stand in for the worker."""
import asyncio, calendar, gzip, json, random, re
from types import SimpleNamespace

import pytest
from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer

from test_bot_api import ADMIN, FIELD, Bot, pytestmark  # noqa: F401  (sets the paths)
from test_playtest_bots import _bin, _libaw_data, run
import api_bots
import app as appmod
import bot_api
import ladder as L
import playtest as pt
import playtest_bots as pb
from practice import Practice, routes as practice_routes

JAN = calendar.timegm((2027, 1, 10, 12, 0, 0))
FEB = calendar.timegm((2027, 2, 1, 0, 0, 0))
OURS = ("greedy", "search", "commanderwars-counterpoint")
NEAR = {"pool": [7], "ours": [{"bot": "greedy"}]}


def world(test, tmp_path, monkeypatch, bots=("ann-bot", "bob-bot"), on="1", config=None, at=JAN, join=True, practice="0", provisional="0"):
    """w: .L the ladder, .P practice, .p the playtests, .bots {name: Bot}, .ids, .late (seconds to add to the clock), .tick(), .claim()."""
    data = _libaw_data()
    terrain, units, cos = (json.loads((data / f).read_text()) for f in ("terrain.json", "units.json", "cos.json"))
    for k, v in {"CLOUD_OUTSIDE": True, "CLOUD_BOTS": OURS, "SESSION_LANES": 8}.items():
        monkeypatch.setattr(pt, k, v)

    async def go():
        late, logs = [0], []
        clock = lambda: at + late[0]
        p = pt.Playtests(appmod.LocalStore(tmp_path), _bin(), fetch_map=None, terrain=terrain, cos=list(cos), backend="cloudrun", log=lambda *a: logs.append(" ".join(map(str, a))), clock=clock)
        reg = pb.Registry(p.store, pt.FUNDS, p.cos, pt.MAX_SIDE, pt.MAX_AREA, log=p.log, clock=clock)
        p.load()
        p.bots, p.credits, p.budget = reg, pb.Credits(p.store), pb.Budget(p.store)
        runner = p.runner = pb.HostedRunner(p, reg, _bin(), 0, None, pb.Tokens(), terrain, units, cos, log=p.log)
        runner.api_bots.clock = runner.api.clock = clock
        runner.api.started = at - 10 ** 6
        runner.api.setup_idle_s = 0.05
        lad = p.ladder = runner.api.ladder = L.Ladder(p, reg, clock=clock, log=p.log, rng=random.Random(1), on=on)
        lad.load()
        prac = p.practice = runner.api.practice = Practice(p, reg, clock=clock, log=p.log, rng=random.Random(1), on=practice, provisional=provisional)
        prac.load()
        if config is not None:
            lad.doc["config"] = {**L.CONFIG, "quiet_every": 0, "sets": 10, **config}
        monkeypatch.setattr(p, "kept_map", lambda mid: (FIELD, None) if mid == 7 else (None, None))
        relay = web.Application()
        pb.routes(relay, reg, p.credits, worker_token=ADMIN, runner=runner)
        L.routes(relay, lad, worker_token=ADMIN)
        practice_routes(relay, prac, worker_token=ADMIN)
        async with TestServer(relay, host="127.0.0.1") as rs, ClientSession() as http:
            runner.http, runner.port = http, rs.port
            root = str(rs.make_url("")).rstrip("/")
            w = SimpleNamespace(L=lad, P=prac, p=p, reg=reg, runner=runner, api=runner.api, change=runner.api_bots.change, logs=logs, late=late, bots={}, ids={}, http=http, root=root)

            async def add(name, owner=None, join=True):
                rec, key = await w.change("add", name, "test", owner=owner or name.split("-")[0])
                w.bots[name], w.ids[name] = Bot(http, root + bot_api.PREFIX, key), rec["id"]
                if join:
                    await w.change("ladder", name, "test", on=True)

            async def online(*names):
                for n in names or w.bots:
                    await w.bots[n].ok("GET", "/me")

            async def tick(*names):
                await online(*names)
                await lad.tick()

            async def claim(worker="cloudrun"):
                job = await p.claim(worker, rules=("funds", "fog", "units"), bots=[*OURS, pt.OUTSIDE, pt.OUTSIDE2])
                return job and await p.handed(job)

            async def get(path):
                async with http.get(root + path) as r:
                    return r.status, await r.json()

            async def play(job, winner=1):
                monkeypatch.setattr(pt, "game_stats", lambda *a, **kw: {"winner": winner, "day": 9})
                monkeypatch.setattr(p, "_noted", lambda rec, s, data, strikes: (data, []))
                monkeypatch.setattr(pt, "report", lambda *a, **kw: {})
                ok, why = await p.result(job["id"], job["n"], gzip.compress(json.dumps({"meta": {}, "turns": [{"day": 1, "steps": []}]}).encode()))
                assert ok, why

            async def win(who):
                """Plays out what is queued; the bot of this id wins its games, else player 1."""
                while job := await claim():
                    seats = L.Ladder.seats(p.get(job["id"]), job["n"])
                    await play(job, seats.index(who) + 1 if who in seats else 1)
            for f in (add, online, tick, claim, get, play, win):
                setattr(w, f.__name__, f)
            for name in bots:
                await add(name, join=join)
            await asyncio.wait_for(test(w), 100)
    run(go())


def rows(*rated):
    """{id: row} of placed bots at these ratings: b0, b1..."""
    return {f"b{i}": {**L.row(f"b{i}", r), "rd": 30.0, "games": 60, "played": 60, "placed": True, "league": "C"} for i, r in enumerate(rated)}


# ---------- rules alone ----------

def test_who_meets_whom():
    now, rng = 10 ** 9, random.Random(1)
    r = {**rows(800, 950, 1150, 1300), L.ANCHOR: {**L.row(L.ANCHOR), "games": 9}}
    pick = lambda who, free: L.choose(who, r, free, now, rng)
    assert pick("b0", ["b1", "b2", "b3"]) == "b1"       # within 200
    assert pick("b0", ["b2", "b3"]) == "b2"             # then 400 at most
    r["b0"]["met"] = [["b1", now - 50], [L.ANCHOR, now - 90]]
    assert pick("b0", ["b1", "b2", L.ANCHOR]) == L.ANCHOR      # the one it met longest ago
    assert pick("b0", ["b3"]) is None and pick("b0", []) is None
    r["b0"]["met"] = [["b3", now - L.ALONE_S]]
    assert pick("b0", ["b3"]) == "b3"                   # nobody near for days: one pair with the nearest
    # A new bot: from the middle, whoever its results are nearest to. Two new ones never meet.
    assert L.middle(r) == 950
    r["n"] = L.row("n", 950)
    assert pick("n", ["b0", "b1", "b3"]) == "b1"
    r["n"].update(r=1290.0, games=2)
    assert pick("n", ["b0", "b1", "b3"]) == "b3"
    r["m"] = L.row("m")
    assert pick("n", ["m"]) is None and pick("b1", ["m"]) is None


def test_ratings_come_out_right_and_greedy_stays_put():
    rng, true = random.Random(2), {L.ANCHOR: 800, "a": 1000, "b": 1200}
    r, results = {w: L.row(w) for w in true}, {}
    for _ in range(150):
        for x, y in ((L.ANCHOR, "a"), ("a", "b"), (L.ANCHOR, "b")):
            won = rng.random() < 1 / (1 + 10 ** ((true[y] - true[x]) / 400))
            pair = (L.stretch(x, r[x], results), L.stretch(y, r[y], results))
            old = results.get(pair, (0, 0, 0))
            results[pair] = [old[0] + won, 0, old[2] + (not won)]
    L.refit(r, results)
    assert r[L.ANCHOR]["r"] == 800 and abs(r["a"]["r"] - 1000) < 90 and abs(r["b"]["r"] - 1200) < 90 and 5 < r["a"]["rd"] < 60
    before = dict(r["a"])
    L.stretch("a", r["a"], results, version=True)       # a new version: the same place, less sure
    L.refit(r, results)
    assert len(r["a"]["stretches"]) <= L.KEPT_STRETCHES and abs(r["a"]["r"] - before["r"]) < 5 and r["a"]["rd"] > before["rd"] + 20


def test_an_old_file_moves_to_the_new_scale():
    old = {"season": "2027-01", "leagues": [{"name": "B", "line": 1600}, {"name": "C", "line": None}], "config": {"ours": [{"bot": "greedy"}, {"bot": "search", "start": 2200}]}, "ends": [[1, "2027-01", 20, True, 1, [9, 8], [1500, 1400]]],
           "bots": {"x": {**L.row("x", 1500), "r": 1700.5, "rd": 90.0, "stretches": [{"node": "x#0", "games": 7, "spread": 30.0, "r": 1700.5}, {"node": "x#1", "games": 0, "spread": 30.0}], "history": [[1500, 1690, 180, 7]],
                          "changes": [{"label": "v1", "at": 1500, "start": None, "end": [1690, 180]}, {"label": "v2", "at": 1600}], "recent": [{"id": "g", "at": 1500, "rated": [[1680, 1690], None]}, {"id": "h"}],
                          "rated": {"r": 1710.0, "rd": 80.0, "games": 6, "stretches": [], "results": [], "anchors": {L.ANCHOR: [1500.0, 0.0]}, "committed": {"r": 0.0, "rd": 350.0, "stretches": [], "anchors": {L.ANCHOR: [1500.0, 0.0]}}}}},
           "games": [{"id": "g", "rated": [[1680, 1690], None]}], "results": [["x#0", L.ANCHOR, [5, 0, 2]]]}
    new, by = L.rescale(json.loads(json.dumps(old))), L.FIXED - 1500
    b, was = new["bots"]["x"], old["bots"]["x"]
    assert new["greedy"] == L.FIXED and [x["line"] for x in new["leagues"]] == [1600 + by, None] and [x.get("start") for x in new["config"]["ours"]] == [None, 2200 + by]
    assert (b["r"], b["rd"], b["start"]) == (1700.5 + by, 90.0, [1500 + by, 350.0]) and [x.get("r") for x in b["stretches"]] == [1700.5 + by, None] and b["history"] == [[1500, 1690 + by, 180, 7]]
    assert b["changes"] == [{"label": "v1", "at": 1500, "start": None, "end": [1690 + by, 180]}, {"label": "v2", "at": 1600}] and b["recent"][0]["rated"] == new["games"][0]["rated"] == [[1680 + by, 1690 + by], None]
    assert b["rated"]["r"] == 1710.0 + by and b["rated"]["anchors"] == {L.ANCHOR: [1500.0 + by, 0.0]} == b["rated"]["committed"]["anchors"]
    assert new["ends"] == old["ends"] and new["results"] == old["results"] and b["games"] == was["games"]
    assert L.rescale(json.loads(json.dumps(new))) == new        # once
    with pytest.MonkeyPatch.context() as m:
        m.setattr(L, "FIXED", 1500)
        assert L.rescale(json.loads(json.dumps(new))) == {**old, "greedy": 1500}       # and back


LINES = [{"name": "A", "line": 1100}, {"name": "B", "line": 800}, {"name": "C", "line": None}]


def test_leagues_go_up_and_never_down_in_a_season():
    r = {**L.row("x"), "r": 1000.0, "rd": 100.0, "games": 5, "played": 5}
    L.place(r, LINES)
    assert not r["placed"] and L.outlook(r, LINES) is None
    r.update(games=6, played=6)
    L.place(r, LINES)
    assert (r["placed"], r["league"]) == (True, "B") and L.outlook(r, LINES) == {"line": 800, "next": {**LINES[0], "at": 1300}, "track": None}
    r.update(r=1150.0, rd=30.0)
    L.place(r, LINES)
    assert r["league"] == "B"           # over the line, but not by more than its ±60
    r["r"] = 1160.0
    L.place(r, LINES)
    assert r["league"] == "A" and L.outlook(r, LINES)["next"] is None
    r["r"] = 1045.0
    assert L.outlook(r, LINES)["track"] is None
    r["r"] = 700.0
    L.place(r, LINES)
    assert r["league"] == "A" and L.outlook(r, LINES)["track"] == "C"
    # Just over a line after its placement games isn't enough for a new bot; one of an earlier season is where its rating is.
    for games, league in ((6, "C"), (80, "B")):
        r = {**L.row("x"), "r": 820.0, "rd": 100.0, "played": 6, "games": games}
        L.place(r, LINES)
        assert r["league"] == league
    r = {**L.row("x"), "games": 6, "played": 6}
    L.place(r, LINES[2:])
    assert r["league"] == "C" and L.outlook(r, LINES[2:]) == {"line": None, "next": None, "track": None}


def test_the_bar_is_full_exactly_when_a_bot_moves_up():
    rng = random.Random(3)
    for _ in range(4000):
        r = {**L.row("x"), "r": rng.uniform(600, 1300), "rd": rng.choice([0.2, 12.3, 31.9, 60.0, rng.uniform(1, 150)]), "placed": True, "league": rng.choice("ABC")}
        before, (rating, pm) = L.outlook(r, LINES), L.shown(r)
        was = r["league"]
        L.place(r, LINES)
        full = bool(before["next"]) and rating >= before["next"]["at"]
        assert full == (r["league"] < was)
        after = L.outlook(r, LINES)
        assert not after["next"] or rating < after["next"]["at"]       # so no page ever shows a full bar
        # Downward by the same margin, and only a lower league.
        assert bool(after["track"]) == (after["line"] is not None and rating <= after["line"] - max(pm, 1)) and (not after["track"] or after["track"] > r["league"])


def test_anothers_game_can_move_a_bot_up(tmp_path, monkeypatch):
    async def test(w):
        ann, bob = w.ids["ann-bot"], w.ids["bob-bot"]
        await w.add("cat-bot", join=False)
        cat = w.ids["cat-bot"]
        job, rec = await begin(w)
        w.L.row(cat).update(r=1200.0, rd=20.0, league="C")
        w.L.doc["leagues"] = LINES
        for x in (ann, bob):
            w.L.row(x)["league"] = "C"
        await w.play(job)
        await w.L._settle()
        assert w.L.doc["bots"][cat]["league"] == "A" and w.L.doc["bots"][cat]["played"] == 60
    world(test, tmp_path, monkeypatch, config=NEAR)


def test_the_sizes_of_leagues():
    assert [len(L.sizes(n, 4)) for n in (11, 12, 19, 20, 27, 28)] == [1, 2, 2, 3, 3, 4]      # as docs/bot-api.md says
    assert [L.sizes(n, 4) for n in (0, 5, 11, 12, 20, 30, 41)] == [[0], [5], [11], [6, 6], [7, 7, 6], [8, 8, 7, 7], [11, 10, 10, 10]]


def test_a_season_ends():
    r = rows(*range(1700, 500, -100))      # 12 bots
    r["idle"] = {**r["b0"], "r": 1400.0, "played": 19}
    r["away"] = {**r["b0"], "r": 9.0, "played": 0}
    r["left"] = {**r["b0"], "r": 750.0}
    r["b9"]["league"] = r["b0"]["league"] = "B"
    r[L.ANCHOR] = {**L.row(L.ANCHOR), "games": 9, "played": 9}
    names = ["C", "B", "A", "S"]
    table, after, leagues = L.season_over(r, [f"b{i}" for i in range(12)] + ["idle", "away"], names)
    got = {x["who"]: (x["place"], x["next"], x["moved"]) for x in table}
    assert got["b0"] == (1, "B", None) and got["b3"] == (4, "B", "up") and got["b9"] == (10, "C", "down") and got["left"] == (11, None, None)
    assert got["idle"] == (None, None, None) and "away" not in got and L.ANCHOR not in got
    assert [x["name"] for x in leagues] == ["B", "C"] and leagues[1]["line"] is None and after["b5"]["r"] > leagues[0]["line"] > after["b6"]["r"]
    for x in after.values():
        assert (x["played"], x["against"], x["stretches"], x["league"], x["placed"]) == (0, {}, [], None, False)
    assert after["b0"]["r"] < 1700 and after["b11"]["r"] > 600 and after["b0"]["r"] > after["b1"]["r"] and after["b0"]["rd"] > 100 and after["b0"]["need"] == L.AGAIN
    assert after[L.ANCHOR]["r"] == 800 and after[L.ANCHOR]["rd"] == 0 and r["b0"]["played"] == 60       # what it was given is as it was
    assert L.season_over(rows(800, 900), ["b0", "b1"], names)[2] == [{"name": "C", "line": None}]


def test_the_operators_settings():
    c = L.clean_config({"per_day": 4, "ours": [{"bot": "search", "start": 1400}], "leagues": ["A", "B"]}, L.CONFIG, ["Andy"])
    assert c["per_day"] == 4 and c["leagues"] == ["A", "B"] and c["ours"] == [{"bot": "search", "start": 1400}]
    for bad in ([], {"x": 1}, {"on": 1}, {"per_day": True}, {"per_day": 99}, {"leagues": ["A", "A"]}, {"leagues": []}, {"pool": ["7"]}, {"cos": ["Nobody"]},
                {"ours": [{"bot": "nobody"}]}, {"ours": [{"bot": "greedy"}, {"bot": "greedy"}]}, {"ours": [{"bot": "greedy", "start": "1"}]}):
        with pytest.raises(ValueError):
            L.clean_config(bad, L.CONFIG, ["Andy"])
    assert L.CONFIG["leagues"] == ["C League", "B League", "A League", "S League"]
    assert all(x["bot"] in pt.HOUSE_BOTS and not pb.NEVER_ARENA.search(x["bot"]) for x in L.CONFIG["ours"])


def test_version_headers():
    assert L.version_in({}) == (None, None)
    assert L.version_in({"Bot-Version": "v0.4.1", "Bot-Version-Note": " Buys  Anti-Air. "}) == ({"label": "v0.4.1", "note": "Buys Anti-Air."}, None)
    for bad in ("", " ", "a" * 41, "<b>", "v 1", "-x", "\u00e9"):
        v, wrong = L.version_in({"Bot-Version": bad})
        assert v is None and "up to 40" in wrong
    for bad in ("x" * 301, "caf\u00e9", "a\x07b"):
        v, wrong = L.version_in({"Bot-Version": "1", "Bot-Version-Note": bad})
        assert v == {"label": "1", "note": None} and "300" in wrong


# ---------- on a relay ----------

def test_off_by_default(tmp_path, monkeypatch):
    async def test(w):
        assert L.OPEN == "0"
        await w.tick()
        assert w.p.recs == {} and w.p.store.read("playtest/ladder.json") is None
        for path in ("", "/ann-bot", "/season/2026-12"):
            assert (await w.get(f"/playtest/api/ladder{path}.json"))[0] == 404
        assert "ladder" not in await w.bots["ann-bot"].ok("GET", "/me")
    world(test, tmp_path, monkeypatch, on="0", config=NEAR)


def test_a_pair_from_the_match_to_the_rating(tmp_path, monkeypatch):
    async def test(w):
        ann = w.ids["ann-bot"]
        await w.tick()
        assert w.p.recs == {}       # nobody has joined
        await w.change("ladder", "ann-bot", "test", on=True)
        await w.L.tick()
        assert len(w.p.recs) == 1 and w.L.today(ann) == 2
        rec = next(iter(w.p.recs.values()))
        assert set(rec["ladder"]["who"]) == {ann, L.ANCHOR} and rec["ladder"]["season"] == "2027-01" and rec["games"] == 2 and rec["no_train"] and rec["visibility"] == "unlisted"
        for worker in ("offline", "stream", "hosted"):
            assert await w.claim(worker) is None
        await w.tick()
        assert len(w.p.recs) == 1       # one pair at a time
        assert w.L.seats(rec, 0) == w.L.seats(rec, 1)[::-1]
        a = await w.claim()
        assert a["cos"] == rec["cos"]
        await w.play(a, w.L.seats(rec, a["n"]).index(ann) + 1)
        await w.win(ann)
        await w.L._settle()
        r = w.L.doc["bots"][ann]
        assert (r["games"], r["played"], r["against"], r["placed"]) == (2, 2, {L.ANCHOR: [2, 0, 0]}, False) and r["r"] > 800
        s, d = await w.get("/playtest/api/ladder.json")
        assert s == 200 and d["season"] == "2027-01" and [(x["name"], x["rating"], x["placement"]) for x in d["rows"]] == [("ann-bot", None, [2, 6])] and [x["name"] for x in d["ours"]] == ["Greedy"]
        for _ in range(2):
            await w.tick()
            await w.win(ann)
        await w.L._settle()
        s, d = await w.get("/playtest/api/ladder/ANN-bot.json")
        assert s == 200 and d["rating"] > 900 and d["pm"] > 50 and d["placement"] is None and d["games"] == 6 and d["opponents"][0]["won"] == 6 and d["versions"][0]["label"] is None
        assert d["league"] == "C League" and d["outlook"] == {"line": None, "next": None, "track": None}
        assert ann not in json.dumps(d) and ann not in json.dumps((await w.get("/playtest/api/ladder.json"))[1])
        assert (await w.bots["ann-bot"].ok("GET", "/me"))["ladder"] == {"on": True, "version": None}
        assert (await w.get("/playtest/api/ladder/bob-bot.json"))[0] == 404       # never on it
    world(test, tmp_path, monkeypatch, join=False, config=NEAR)


def test_the_daily_limit_and_one_owner(tmp_path, monkeypatch):
    async def test(w):
        await w.add("bob-two", owner="Bob")
        a, b, c = (w.L.bot(w.ids[n]) for n in ("ann-bot", "bob-bot", "bob-two"))
        await w.online()
        assert w.L.same_owner(b, c) and not w.L.same_owner(a, b)
        assert w.L.same_owner({"account": "1", "owner": "x"}, {"account": "1", "owner": "y"}) and not w.L.same_owner({"account": "1", "owner": "x"}, {"account": "2", "owner": "x"})
        for x in w.ids.values():
            w.L.row(x).update(games=60, played=60, placed=True, rd=40.0)
        assert w.ids["bob-two"] not in w.L.free(b) and w.ids["ann-bot"] in w.L.free(b)
        for _ in range(4):
            w.late[0] += 60
            await w.tick()
            await w.win(None)
        await w.L._settle()
        assert all(w.L.today(i) == 4 for i in w.ids.values()) and all({w.ids["bob-bot"], w.ids["bob-two"]} != {x["who"] for x in g["seats"]} for g in w.L.doc["games"])
        w.late[0] += 86400
        assert w.L.today(w.ids["ann-bot"]) == 0
    world(test, tmp_path, monkeypatch, config={**NEAR, "per_day": 4})


def test_who_isnt_matched(tmp_path, monkeypatch):
    async def test(w):
        ann = w.ids["ann-bot"]
        ready = lambda: w.L.ready(w.L.bot(ann))
        assert not ready()         # it has never called
        await w.online()
        assert ready()
        w.late[0] += 3600
        assert not ready()         # offline
        await w.online()
        for do, back in (("off", "on"), ("hide", "show")):
            await w.change(do, "ann-bot", "test")
            assert not ready(), do
            await w.change(back, "ann-bot", "test")
            await w.online()
            assert ready(), back
        await w.change("ladder", "ann-bot", "test", on=False)
        assert not ready()
        # Playtests-only bots never join, and one that got the switch somehow isn't matched either.
        for m in (pb, api_bots):
            monkeypatch.setattr(m, "NEVER_ARENA", re.compile("only-playtests"))
        await w.add("only-playtests", join=False)
        with pytest.raises(ValueError):
            await w.change("ladder", "only-playtests", "test", on=True)
        w.L.bot(w.ids["only-playtests"])["ladder"] = {"on": True}
        await w.online("only-playtests")
        assert not w.L.joined(w.L.bot(w.ids["only-playtests"]))
    world(test, tmp_path, monkeypatch, config=NEAR)


def test_playtests_people_ask_for_come_first(tmp_path, monkeypatch):
    async def test(w):
        await w.tick()
        rec = next(iter(w.p.recs.values()))
        mine = {**rec, "id": "asked", "created": rec["created"] + 50, "slots": [dict(s) for s in rec["slots"]], "by": {"twitch_id": "5", "login": "someone"}}
        del mine["ladder"]
        w.p.recs["asked"] = mine
        assert sorted([rec, mine], key=w.p.turn_of)[0] is mine
        assert (await w.claim())["id"] == "asked"
        w.p.recs.pop(rec["id"])
        w.L.doc["sets"].clear()
        await w.online()
        assert not w.L.ready(w.L.bot(w.ids["ann-bot"]))     # someone's game waits for it
    world(test, tmp_path, monkeypatch, bots=("ann-bot",), config=NEAR)


def test_the_ladders_part_of_the_month(tmp_path, monkeypatch):
    async def test(w):
        await w.tick()
        rec = next(iter(w.p.recs.values()))
        month = w.p.cloud._month()[1]
        assert w.p.cloud.plays(rec) and w.p.cloud.ladder_room()
        month["ladder"] = pt.LADDER_USD - 0.01
        assert not w.p.cloud.ladder_room() and w.p.cloud.room() and not w.p.cloud.plays(rec)
        month.update(ladder=0, usd=pt.CLOUD_EXTRA_USD - 0.01)
        assert not w.p.cloud.ladder_room()
        await w.p.drop_waiting(rec["id"], "test")
        await w.tick()
        await w.tick()
        assert not w.p.recs and w.L.today(w.ids["ann-bot"]) == 0        # what was never played isn't counted
    world(test, tmp_path, monkeypatch, bots=("ann-bot",), config=NEAR)


async def begin(w):
    """A pair between ann-bot and bob-bot, its first game claimed."""
    for n in w.ids.values():
        w.L.row(n).update(games=60, played=60, placed=True, rd=40.0, league="C League")
    free = w.L.free
    w.L.free = lambda b: [x for x in free(b) if not L.ours(x)]
    await w.tick()
    job = await w.claim()
    return job, w.p.recs[job["id"]]


def test_going_offline_is_a_loss_and_the_next_game_is_dropped(tmp_path, monkeypatch):
    async def test(w):
        ann, bob = w.ids["ann-bot"], w.ids["bob-bot"]
        job, rec = await begin(w)
        assert set(rec["ladder"]["who"]) == {ann, bob}
        w.late[0] += bot_api.GONE_S + 1
        await w.online("bob-bot")
        assert w.api.gone("ann-bot") and not w.api.gone("bob-bot")
        await w.p.give_up(job["id"], job["n"], "ann-bot")
        await w.L.tick()
        g = w.L.doc["games"][0]
        seat = [x["who"] for x in g["seats"]].index(ann) + 1
        assert (g["forfeit"], g["winner"]) == (seat, 3 - seat) and w.L.doc["bots"][ann]["against"] == {bob: [0, 0, 1]} and w.L.doc["bots"][bob]["against"] == {ann: [1, 0, 0]}
        # The other game isn't played: nobody loses it, and it isn't counted for the day.
        await w.L.tick()
        assert w.p.recs == {} and w.L.doc["sets"] == {} and len(w.L.doc["games"]) == 1 and w.L.today(bob) == 1
    world(test, tmp_path, monkeypatch, config=NEAR)


def test_turning_the_switch_off_lets_a_game_go_on(tmp_path, monkeypatch):
    async def test(w):
        job, rec = await begin(w)
        await w.change("ladder", "ann-bot", "test", on=False)
        await w.tick()
        assert [s["state"] for s in w.p.get(rec["id"])["slots"]].count("claimed") == 1
        await w.play(job)
        await w.tick()
        assert len(w.L.doc["games"]) == 1 and w.p.recs == {} and w.L.doc["games"][0]["forfeit"] is None
        assert (await w.get("/playtest/api/ladder/ann-bot.json"))[1]["on"] is False      # its page stays
        assert [x["name"] for x in (await w.get("/playtest/api/ladder.json"))[1]["rows"]] == ["bob-bot"]
    world(test, tmp_path, monkeypatch, config=NEAR)


@pytest.mark.parametrize("how", ["both", "held", "cloud", "ours", "no place"])
def test_what_isnt_the_bots_doing_is_nobodys_loss(tmp_path, monkeypatch, how):
    async def test(w):
        job, rec = await begin(w)
        s = rec["slots"][job["n"]]
        if how == "both":
            w.late[0] += bot_api.GONE_S + 1
            await w.p.give_up(job["id"], job["n"], "ann-bot")
        elif how == "held":
            await w.change("off", "ann-bot", "operator")
            await w.p.give_up(job["id"], job["n"], "ann-bot")
        elif how == "no place":
            await w.p.no_place(job["id"], job["n"])
            assert s["state"] == "pending" and "gone" not in s
        elif how == "cloud":
            await w.p.fail(job["id"], job["n"], "the machine stopped")
            assert s["state"] == "pending"      # played again
        else:
            seed = s["seed"]
            assert (await w.p.fault(job["id"], job["n"], {"seat": 1, "kind": "crash", "day": 3}, None))[0]
            assert s["state"] == "pending" and s["seed"] != seed
            for _ in range(pt.TRIES - 1):
                s.update(state="claimed", by="cloudrun", at=int(w.p.clock()))
                await w.p.fault(job["id"], job["n"], {"seat": 1, "kind": "crash", "day": 3}, None)
            assert s["state"] != "pending"      # void, in the end
        await w.L._settle()
        assert w.L.doc["games"] == [] and all(r["against"] == {} for r in w.L.doc["bots"].values())
    world(test, tmp_path, monkeypatch, config=NEAR)


def test_the_first_game_stays_rated_when_the_second_is_void(tmp_path, monkeypatch):
    async def test(w):
        job, rec = await begin(w)
        await w.play(job)
        await w.p.drop_waiting(rec["id"], "test")
        await w.L._settle()
        assert len(w.L.doc["games"]) == 1 and w.L.doc["sets"] == {}
    world(test, tmp_path, monkeypatch, config=NEAR)


def test_a_relay_restarted_in_the_middle_of_a_game(tmp_path, monkeypatch):
    kept = {}

    async def first(w):
        job, _ = await begin(w)
        await w.L._save()
        kept.update(job=job, ids=dict(w.ids))

    async def second(w):
        job, ann = kept["job"], kept["ids"]["ann-bot"]
        rec = w.p.recs[job["id"]]
        assert rec["slots"][job["n"]]["state"] == "claimed" and list(w.L.doc["sets"]) == [rec["id"]]
        w.api.started = w.api.clock()       # a new relay has heard from nobody yet
        await w.L.bots.all()
        assert not w.api.gone("ann-bot")
        await w.L.tick()
        assert rec["slots"][job["n"]]["state"] == "claimed" and w.L.doc["games"] == []
        await w.play(job)
        for _ in range(3):
            await w.L._settle()
        assert len(w.L.doc["games"]) == 1 and w.L.doc["bots"][ann]["games"] == 61     # counted once
    world(first, tmp_path, monkeypatch, config=NEAR)
    world(second, tmp_path, monkeypatch, bots=())
    world(lambda w: _counted_once(w), tmp_path, monkeypatch, bots=())


async def _counted_once(w):
    await w.L.bots.all()
    await w.L._settle()
    assert len(w.L.doc["games"]) == 1


def test_a_restart_between_the_ladders_note_and_the_game(tmp_path, monkeypatch):
    async def test(w):
        async def stopped(rec):
            raise RuntimeError("the relay stopped")
        real, w.p.add = w.p.add, stopped
        with pytest.raises(RuntimeError):
            await w.tick()
        w.p.add = real
        old = list(w.L.doc["sets"])
        assert len(old) == 1
        w.late[0] += 700
        await w.tick()
        assert len(w.L.doc["sets"]) == 1 and list(w.L.doc["sets"]) != old and next(iter(w.L.doc["sets"])) in w.p.recs      # let go of, and another begun
    world(test, tmp_path, monkeypatch, bots=("ann-bot",), config=NEAR)


def test_a_new_season(tmp_path, monkeypatch):
    async def test(w):
        ann, bob = w.ids["ann-bot"], w.ids["bob-bot"]
        job, rec = await begin(w)
        w.L.row(ann).update(r=1200.0, start=[1200.0, 40.0])
        w.late[0] = FEB - JAN + 60
        await w.tick()
        # The game under way goes on and counts for January; the pair's other one isn't begun, and neither is any other.
        assert w.L.doc["season"] == "2027-01" and [s["state"] for s in w.p.get(rec["id"])["slots"]].count("claimed") == 1 and not any(s["state"] == "pending" for r in w.p.recs.values() for s in r["slots"])
        await w.play(job, w.L.seats(rec, job["n"]).index(ann) + 1)
        await w.tick()
        d = w.L.doc
        assert d["season"] == "2027-02" and d["seasons"] == ["2027-01"] and d["games"][0]["season"] == "2027-01"
        assert d["bots"][ann]["played"] == 0 and d["bots"][ann]["games"] == 61 and d["bots"][ann]["past"] == [{"season": "2027-01", "place": 1, "of": 2, "league": "C League"}]
        s, old = await w.get("/playtest/api/ladder/season/2027-01.json")
        assert s == 200 and [(x["name"], x["place"], x["games"]) for x in old["rows"]] == [("ann-bot", 1, 61), ("bob-bot", 2, 61)] and old["rows"][0]["versions"] == [{"label": None, "games": 1}] and ann not in json.dumps(old)
        assert (await w.get("/playtest/api/ladder/season/2026-11.json"))[0] == 404 and (await w.get("/playtest/api/ladder.json"))[1]["seasons"] == ["2027-01"]
        await w.tick()
        assert w.L.doc["seasons"] == ["2027-01"] and [r["ladder"]["season"] for r in w.p.recs.values()] == ["2027-02"]
        await w.p.drop_waiting(next(iter(w.p.recs)), "test")
        await w.runner.api_bots.rename("ann-bot", "ann-two", "test")
        assert (await w.get("/playtest/api/ladder/season/2027-01.json"))[1]["rows"][0]["name"] == "ann-two"
        # A bot that was deleted or hidden since keeps its line, not its name.
        await w.change("hide", "bob-bot", "test")
        await w.change("delete", "ann-two", "test")
        s, old = await w.get("/playtest/api/ladder/season/2027-01.json")
        assert [(x["name"], x["author"]) for x in old["rows"]] == [("a bot that left", None)] * 2 and "ann" not in json.dumps(old) and "bob" not in json.dumps(old)
    world(test, tmp_path, monkeypatch, config=NEAR)


@pytest.mark.parametrize("stop", ["before the standings", "after the standings", "after both"])
def test_a_restart_at_midnight_ends_the_season_once(tmp_path, monkeypatch, stop):
    async def first(w):
        await w.L.bots.all()
        w.L.doc["season"] = "2027-01"
        for n, r in (("ann-bot", 1100.0), ("bob-bot", 900.0)):
            w.L.row(w.ids[n]).update(r=r, rd=40.0, games=60, played=60, placed=True)
        await w.L._save()
        writes, real = [], w.p.store.write

        def write(name, text, *a, **kw):
            if name.startswith("playtest/ladder"):
                if len(writes) == ("before the standings", "after the standings", "after both").index(stop):
                    raise RuntimeError("the relay stopped")
                writes.append(name)
            return real(name, text, *a, **kw)
        monkeypatch.setattr(w.p.store, "write", write)
        if stop == "after both":
            await w.L._turn()
        else:
            with pytest.raises(RuntimeError):
                await w.L._turn()
            assert w.L.doc["season"] == "2027-01"

    async def second(w):
        await w.L.bots.all()
        assert await w.L._turn() and await w.L._turn()
        d = w.L.doc
        assert d["season"] == "2027-02" and d["seasons"] == ["2027-01"]
        theirs = [x for k, x in d["bots"].items() if not L.ours(k)]
        assert sorted(x["r"] for x in theirs) == [1000 - 100 * L.KEEP, 1000 + 100 * L.KEEP] and all(len(x["past"]) == 1 for x in theirs)      # pulled back once
        assert [x["place"] for x in json.loads(w.p.store.read("playtest/ladder/season-2027-01.json"))["standings"]] == [1, 2]
    world(first, tmp_path, monkeypatch, config=NEAR, at=FEB + 5)
    world(second, tmp_path, monkeypatch, bots=(), at=FEB + 30)


def test_versions(tmp_path, monkeypatch):
    async def test(w):
        bot, ann = w.bots["ann-bot"], w.ids["ann-bot"]

        async def say(path="/me", **h):
            async with w.http.get(bot.base + path, headers={"Authorization": f"Bearer {bot.key}", **{k.replace("_", "-"): v for k, v in h.items()}}) as r:
                return (await r.json()).get("ladder")
        assert await say(Bot_Version="v1", Bot_Version_Note="First.") == {"on": True, "version": "v1"}
        assert (await say(Bot_Version="<b>x</b>"))["problem"].startswith("Bot-Version")
        await say(Bot_Version="v1")
        await w.L.tick()
        job = await w.claim()
        w.L.said(w.L.bot(ann), {"Bot-Version": "v2"}, True)         # in the middle of a game: it counts from the next one
        await w.play(job)
        await w.L._settle()
        r = w.L.doc["bots"][ann]
        assert [(v["label"], v["note"], v["games"], v["season"]) for v in r["versions"]] == [("v1", "First.", 1, {"2027-01": 1})]
        had = len(r["stretches"])
        await w.win(None)
        await w.L._settle()
        assert [v["label"] for v in r["versions"]] == ["v1", "v2"] and len(r["stretches"]) == had + 1 and r["stretches"][-1]["spread"] == L.NEW_VERSION
        d = (await w.get("/playtest/api/ladder/ann-bot.json"))[1]
        assert d["version"] == "v2" and {(v["label"], v["games"]) for v in d["versions"]} == {("v1", 1), ("v2", 1)}
        assert [next(x for x in g["seats"] if x["name"] == "ann-bot")["version"] for g in d["recent"]] == ["v2", "v1"]
        await say("/games")
        assert w.L.told(w.L.bot(ann))["version"] is None      # no header: not given
    world(test, tmp_path, monkeypatch, bots=("ann-bot",), config=NEAR)


def test_the_same_version_playing_differently(tmp_path, monkeypatch):
    async def test(w):
        ann = w.ids["ann-bot"]
        r = w.L.row(ann)
        r.update(versions=[{"label": "v1", "note": None, "at": 1, "games": 5, "season": {}, "quiet": []}], games=40, said={"label": "v1", "note": None, "at": 1},
                 check={"label": "v1", "game": "g", "at": 10, "again": False, "varies": False})
        w.p.store.write(f"playtest/ladder/{ann}.json", json.dumps({"label": "v1", "first": {"p1": "a", "p2": "b"}, "again": None}))

        async def replay(answers, label="v1"):
            w.L.answers[("again", 0, ann)] = (0, answers)
            await w.L._compare({"id": "again"}, {"n": 0, "state": "done", "versions": {ann: {"label": label}}}, ann)
            return r["versions"][0]["quiet"], r["check"]["again"], r["check"]["varies"]
        assert await replay({"p1": "a", "p2": "b", "p3": "z"}) == ([], False, False)
        assert await replay({"p1": "a", "p2": "X"}, "v2") == ([], False, False)          # another version may play as it likes
        assert await replay({"p1": "a", "p2": "X"}) == ([], True, False)                  # once isn't enough
        assert await replay({"p1": "a", "p2": "X"}) == ([JAN], False, False)
        assert await replay({"p1": "a", "p2": "X"}) == ([JAN], False, False)              # noted once
        assert await replay({"p1": "Y", "p2": "X"}) == ([JAN], True, False)
        assert await replay({"p1": "Z", "p2": "X"}) == ([JAN], False, True)               # random moves: nothing is said
    world(test, tmp_path, monkeypatch, bots=("ann-bot",), config=NEAR)


def test_only_bots_that_use_the_seed_are_compared(tmp_path, monkeypatch):
    async def test(w):
        ann = w.ids["ann-bot"]
        for uses, kept in ((None, False), ("ignores", False), ("uses", True)):
            if uses:
                w.p.store.write(f"playtest/bot-tests/{ann}.json", json.dumps({"last": {"seed": {"result": uses}}}))
            w.L.answers[("g", 0, ann)] = (5, {"p": "a"})
            w.L.row(ann)
            await w.L._keep_answers({"id": "g", "ladder": {"who": [ann, L.ANCHOR]}}, {"n": 0, "at": 5, "versions": {ann: {"label": "v1"}}})
            assert bool(w.L.doc["bots"][ann]["check"]) is kept
    world(test, tmp_path, monkeypatch, bots=("ann-bot",), config=NEAR)


def test_the_operators_route(tmp_path, monkeypatch):
    async def test(w):
        async def admin(body=None, token=ADMIN):
            async with w.http.request("POST" if body else "GET", w.root + "/playtest/admin/ladder", data=json.dumps(body) if body else None, headers={"Authorization": f"Bearer {token}"}) as r:
                return r.status, await r.json()
        assert (await admin(token="x"))[0] == 401 and (await admin({"sets": 99}))[0] == 400
        s, d = await admin({"on": False})
        assert s == 200 and d["config"]["on"] is False
        await w.tick()
        assert w.p.recs == {}
        await admin({"on": True})
        await w.tick()
        assert w.p.recs
    world(test, tmp_path, monkeypatch, config=NEAR)


def test_a_real_turn_and_a_bot_turned_off_in_the_middle(tmp_path, monkeypatch):
    """Through the bot API, as Cloud Run's worker plays it: the bot's answer is kept, and turning the whole bot off loses the game."""
    async def test(w):
        ann, bot = w.ids["ann-bot"], w.bots["ann-bot"]
        await w.tick()
        job = await w.claim()
        rec = w.p.recs[job["id"]]
        me = w.L.seats(rec, job["n"]).index(ann) + 1
        start = pb.start_turn(job["map"], rec["map"]["armies"], job["cos"], 1000, w.runner.terrain, w.runner.units, w.runner.co_table)
        ask = lambda: asyncio.ensure_future(w.p.outside_act(rec["id"], job["n"], {"state": start, "player_id": 1, "powers": True, "banned": job["banned"]}, "1"))
        assert job["n"] == 0
        if me == 1:
            asked = ask()
            p, o = await bot.turn()
            await bot.end(p, o, await bot.lease(p))
            action, why = await asyncio.wait_for(asked, 10)
            assert action and why is None and len(w.L.answers[(rec["id"], 0, ann)][1]) == 1
        asked = ask()
        await bot.turn()
        await w.change("off", "ann-bot", "test", account=None)
        w.L.bot(ann).pop("held", None)      # as its owner does it
        assert (await asyncio.wait_for(asked, 10))[0] is None
        await w.L.tick()
        assert w.L.doc["bots"][ann]["against"] == {L.ANCHOR: [0, 0, 1]} and w.L.doc["games"][0]["forfeit"] == me and w.p.recs == {}
    world(test, tmp_path, monkeypatch, bots=("ann-bot",), config=NEAR)


def test_a_trial_that_only_the_operator_sees(tmp_path, monkeypatch):
    async def test(w):
        await w.change("hide", "ann-bot", "test")
        await w.change("ladder", "ann-bot", "test", on=True)        # the operator may; its owner may not
        await w.tick()
        await w.win(w.ids["ann-bot"])
        await w.L._settle()
        assert len(w.L.doc["games"]) == 2
        for path in (".json", "/ann-bot.json", "/season/2027-01.json"):
            assert (await w.get("/playtest/api/ladder" + path))[0] == 404
        async with w.http.get(w.root + "/playtest/api/ladder/ann-bot.json", headers={"Authorization": f"Bearer {ADMIN}"}) as r:
            assert r.status == 200 and (await r.json())["games"] == 2
        assert "ladder" not in await w.bots["ann-bot"].ok("GET", "/me") and w.L.limits() is None and w.L.mine(w.L.bot(w.ids["ann-bot"])) is None
        await w.L._save()
        assert w.p.store.read("playtest/ladder.json") is None and w.p.store.read("playtest/ladder-trial.json")
        # Off again: what waits isn't played.
        await w.tick()
        assert w.p.recs
        w.L.on = False
        assert await w.claim() is None
    world(test, tmp_path, monkeypatch, bots=("ann-bot",), on="trial", join=False, config=NEAR)


def test_an_open_ladder_takes_no_hidden_bot_from_a_trial(tmp_path, monkeypatch):
    async def test(w):
        await w.change("hide", "ann-bot", "test")
        await w.change("ladder", "ann-bot", "test", on=True)
        await w.tick()
        assert w.p.recs == {} and (await w.get("/playtest/api/ladder.json"))[1]["rows"] == [] and (await w.get("/playtest/api/ladder/ann-bot.json"))[0] == 404
        with pytest.raises(ValueError):
            await w.change("ladder", "ann-bot", "test", on=True, account={"id": "1", "login": "x"})
    world(test, tmp_path, monkeypatch, bots=("ann-bot",), join=False, config=NEAR)


def test_a_bot_that_finds_every_map_too_big_waits(tmp_path, monkeypatch):
    async def test(w):
        big = {**FIELD, "Terrain Map": [*FIELD["Terrain Map"], *[[1, 1, 1]] * 25]}
        pool, looked = {1: big, 2: big, 3: big, 7: FIELD}, []
        w.p.kept_map = lambda mid: (looked.append(mid), (pool.get(mid), None))[1]
        w.P.doc["config"].update(pool=[1, 2, 3, 7], sets=10)
        await w.change("practice", "ann-bot", "test", on=True)
        b = (await w.change("largest", "ann-bot", "test", largest=28))[0]
        assert len(w.P._maps()) == 4
        seen = {w.P._pair(b, w.P._maps())["map"]["id"] for _ in range(20)}
        assert seen == {7}, "mostly larger maps"
        w.P.doc["config"]["pool"] = [1, 2, 3]
        w.p.sizes.clear()
        assert w.P.waits(b) != {"why": "maps", "from": None}        # not known yet
        await w.online()
        await w.P.tick()
        assert not w.P.doc["sets"] and w.P.waits(b) == {"why": "maps", "from": None}
        n = len(looked)
        await w.P.tick()
        assert len(looked) == n         # the maps aren't read again each time
        b = (await w.change("largest", "ann-bot", "test", largest=None))[0]
        await w.P.tick()
        assert [s["a"] == b["id"] or s["b"] == b["id"] for s in w.P.doc["sets"].values()] == [True] and w.P.waits(b) is None
    world(test, tmp_path, monkeypatch, bots=("ann-bot",), config=NEAR, join=False, practice="1")


def test_a_map_too_big_for_a_bot(tmp_path, monkeypatch):
    async def test(w):
        b = w.L.bots.named("ann-bot")
        maps = [{"id": i, "v": "1", "name": str(i), "author": None, "width": x, "height": 20, "armies": []} for i, x in ((1, 30), (2, 28))]
        mids = lambda: {w.L._pair(b, maps)["map"]["id"] for _ in range(20)}
        assert mids() == {1, 2}
        await w.change("largest", "ann-bot", "test", largest=28)
        assert mids() == {2}
        maps.pop()
        assert w.L._pair(b, maps) is None
    world(test, tmp_path, monkeypatch, bots=("ann-bot",), config=NEAR)


def test_a_bot_kept_to_its_owner_plays_its_rated_games_and_what_was_asked_for(tmp_path, monkeypatch):
    async def test(w):
        monkeypatch.setattr(w.p, "plays", lambda *bots: True)
        monkeypatch.setattr(w.p, "_begin_step", lambda rec, s: None)        # no CO step
        await w.online()
        rec, why = await w.p.create({"id": "72", "login": "t"}, "10.0.0.1", {"map": "7", "bots": ["ann-bot", "greedy"], "games": 2, "cos": ["Andy", "Sami"], "visibility": "private"})
        assert not why, why
        b = (await w.change("playtests", "ann-bot", "test", playtests="owner"))[0]
        await w.online()
        seen = []
        for _ in range(2):
            job = await w.claim()
            seen.append(job["id"])
            await w.play(job)
        assert seen == [rec["id"]] * 2 and w.p.get(rec["id"])["status"] == "done"
        assert (await w.p.create({"id": "72", "login": "t"}, "10.0.0.1", {"map": "7", "bots": ["ann-bot", "greedy"], "games": 2, "cos": ["Andy", "Sami"]}))[1][0] == 403
        await w.tick()
        assert [b["id"] in (s["a"], s["b"]) for s in w.L.doc["sets"].values()] == [True]
    world(test, tmp_path, monkeypatch, bots=("ann-bot",), config=NEAR)
