"""The league (server/league.py, server/league_rules.py): who plays, what a result has to show, new versions, money and seasons. The runner is played by the test."""
import asyncio, calendar, hashlib, json, random
from types import SimpleNamespace

import pytest
from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer

from test_bot_api import ADMIN, FIELD
from test_playtest_bots import _bin, _libaw_data, run
import app as appmod
import ladder as L
import league as G
import league_rules as R
import playtest as pt

JAN, DAY = calendar.timegm((2027, 1, 10, 12, 0, 0)), 86400
SHA = "a" * 64
KEY = "league-key"


def entrant(name, kind="open", **more):
    return {"id": name, "title": name.title(), "author": name, "kind": kind, "version": 1, "commitment" if kind == "sealed" else "sha256": SHA, **more}


FOUR = [entrant("greedy", house=True, author="Battle Lab"), entrant("ann"), entrant("bob", "sealed"), entrant("cat", "sealed")]


def world(test, tmp_path, entrants=FOUR, on="1", at=JAN, **config):
    data = _libaw_data()
    terrain, units, cos = (json.loads((data / f).read_text()) for f in ("terrain.json", "units.json", "cos.json"))

    async def go():
        late, logs = [0], []
        clock = lambda: at + late[0]
        p = pt.Playtests(appmod.LocalStore(tmp_path), _bin(), fetch_map=None, terrain=terrain, cos=list(cos), backend="cloudrun", log=lambda *a: None, clock=clock)
        p.kept_map = lambda mid: (FIELD, None) if mid == 7 else (None, None)
        g = G.League(p, clock=clock, log=logs.append, rng=random.Random(1), on=on)
        g.load()
        g.doc["config"].update(pool=[7], entrants=G.clean_entrants(entrants), **config)
        relay = web.Application(client_max_size=1 << 20)
        G.routes(relay, g, worker_token=ADMIN, token=KEY)
        async with TestServer(relay) as rs, ClientSession() as http:
            async def call(method, path, body=None, key=None, data=None):
                async with http.request(method, rs.make_url("/league" + path), json=body, data=data, headers={"Authorization": f"Bearer {key}"} if key else {}) as r:
                    return r.status, await r.json()

            async def claim(sealed=2):
                return (await call("POST", "/work/claim", {"sealed": sealed}, KEY))[1]["job"]

            async def play(job, winner=1, **more):
                seats = {k: {"verified": True, "commitment": x["commitment"], "seconds": 660} for k, x in job["seats"].items() if x["kind"] == "sealed"}
                return await call("POST", "/work/result", {"id": job["id"], "attempt": job["attempt"], "status": "played", "winner": winner, "day": 12, "seats": seats, **more}, KEY)

            async def win(who, sealed=2):
                """Plays out what waits: this bot wins its games."""
                n = 0
                while job := await claim(sealed):
                    names = [x["bot"] for x in job["seats"].values()]
                    s, d = await play(job, names.index(who) + 1 if who in names else 1)
                    assert s == 200, d
                    n += 1
                return n

            async def version(name, v, **more):
                g.doc["config"]["entrants"] = [{**e, "version": v, **more} if e["id"] == name else e for e in g.config["entrants"]]
            await asyncio.wait_for(test(SimpleNamespace(g=g, p=p, late=late, logs=logs, call=call, claim=claim, play=play, win=win, version=version, clock=clock)), 60)
    run(go())


# ---------- rules alone ----------

LINES = [{"name": "A", "line": 1100}, {"name": "B", "line": 800}, {"name": "C", "line": None}]


def placed(rating, league, **more):
    return {**L.row("x", rating), "rd": 30.0, "games": 60, "played": 60, "placed": True, "league": league, "stretches": [{"node": "x#0", "games": 60, "spread": 0}], **more}


def test_a_new_version_is_placed_again_once_a_week():
    r = placed(1150, "A")
    R.stretch("x", r, {}, True, JAN)
    assert not r["placed"] and r["need"] == 66 and r["stretches"][-1]["spread"] == R.AGAIN_SPREAD and r["league"] == "A"
    r.update(r=600.0, rd=80.0, played=65)
    R.place(r, LINES)
    assert not r["placed"] and r["league"] == "A"
    r["played"] = 66
    R.place(r, LINES)
    assert r["placed"] and r["league"] == "C"      # two leagues down, in the middle of a season
    R.stretch("x", r, {}, True, JAN + 6 * DAY)      # too soon: it keeps the league and the rating
    assert r["placed"] and r["stretches"][-1]["spread"] == L.NEW_VERSION
    R.stretch("x", r, {}, True, JAN + 7 * DAY)
    assert not r["placed"] and r["need"] == 72
    up = placed(750, "C")
    R.stretch("x", up, {}, True, JAN)
    up.update(r=1200.0, played=66)
    R.place(up, LINES)
    assert up["league"] == "A"


def test_a_rating_near_the_line_changes_no_league():
    for rating, league in ((1090, "A"), (1055, "B"), (1110, "A"), (1145, "A")):
        r = placed(1150, "A")
        R.stretch("x", r, {}, True, JAN)
        r.update(r=float(rating), rd=60.0, played=66)
        R.place(r, LINES)
        assert r["league"] == league, rating
    r = placed(1000, "B")
    R.place(r, LINES)
    assert r["league"] == "B"
    r["r"] = 700.0
    R.place(r, LINES)
    assert r["league"] == "B"       # without a new version nobody goes down in a season


def test_a_season_ends_in_the_middle_of_a_placement():
    rows = {"ours:greedy": {**placed(800, "C"), "rd": 0.0}, **{f"b{i}": placed(500 + 60 * i, "B") for i in range(13)}}
    R.stretch("b3", rows["b3"], {}, True, JAN)
    rows["b3"]["played"] = 62
    standings, after, leagues = R.season_over(rows, list(rows), L.CONFIG["leagues"])
    assert after["b3"]["need"] == 4 and after["b4"]["need"] == L.AGAIN and len(standings) == 14 and len(leagues) == 2
    assert after["ours:greedy"]["r"] == 800 and after["ours:greedy"]["rd"] == 0 and any(x["who"] == "ours:greedy" and x["place"] for x in standings)


def test_leagues_by_what_a_bot_has_done():
    A, B, C = "A League", "B League", "C League"
    lines = [{"name": A, "line": 1100}, {"name": B, "line": 800}, {"name": C, "line": None}]
    r = {**L.row("x", 1200), "rd": 30.0, "games": 6, "played": 6}
    R.settle(r, lines, False, played=True)
    assert r["league"] == B       # new: B at most
    r["games"] = r["played"] = 20
    R.settle(r, lines, False, played=True)
    assert r["league"] == A
    r["updates"] = [JAN, JAN + 10 * DAY]
    R.settle(r, lines, False)
    assert r["league"] == A
    r["updates"].append(JAN + 20 * DAY)
    R.settle(r, lines, False)
    assert r["league"] == B
    # Short of games: no league until three more, then its old one while its rating fits.
    for rating, league in ((790, B), (600, C), (1200, B)):
        x = {**r, "history": [[JAN + i, 0, 0, i] for i in range(9)], "r": float(rating)}
        R.settle(x, lines, True)
        assert x["league"] is None and x["away"] == 0
        R.settle(x, lines, True, played=True)
        R.settle(x, lines, True, played=True)
        assert x["league"] is None
        R.settle(x, lines, True, played=True)
        assert x["league"] == league and x["away"] is None and x["begin"] == JAN + 6, rating
    # The next season: what it finished this one in, and its updates begin anew.
    rows = {f"b{i:02}": {**placed(500 + 30 * i, A if i > 9 else B), "updates": [JAN]} for i in range(20)}
    after = R.season_over(rows, list(rows), L.CONFIG["leagues"])[1]
    assert after["b19"]["ended"] == A and after["b19"]["updates"] == [] and after["b00"]["ended"] == B


def test_ready_is_the_league_itself_unseen(tmp_path):
    async def test(w):
        assert w.g.counts and not w.g.public_on and not w.g.trial
        for path in ("/api/league.json", "/api/bot/ann.json", "/api/season/2027-01.json"):
            assert (await w.call("GET", path))[0] == 404
        await w.g.tick()
        job = await w.claim()
        assert job["trial"] is False
        await w.play(job, 1)
        assert w.p.store.read("playtest/league.json") and w.p.store.read("playtest/league-trial.json") is None
        opened = G.League(w.p, on="1")
        opened.load()
        assert opened.public_on and opened.doc["results"] == w.g.doc["results"] and opened.doc["results"]
    world(test, tmp_path, on="ready")


def test_days_without_matchmaking_are_ours(tmp_path):
    async def test(w):
        await w.g.tick()
        await w.win("ann")
        bot = lambda: w.g.doc["bots"]["ann"]
        w.g.doc["config"]["on"] = False
        for _ in range(3):
            w.late[0] += 60
            await w.g.tick()
        there, looked = list(bot()["days"].values())[-1]
        assert there == looked >= 120
        w.g.doc["config"]["on"] = True
        w.g.doc["config"]["entrants"] = [{**e, "off": True} if e["id"] == "ann" else e for e in w.g.config["entrants"]]
        w.late[0] += 60
        await w.g.tick()
        assert list(bot()["days"].values())[-1][0] == there and list(bot()["days"].values())[-1][1] > looked
    world(test, tmp_path)


def test_the_operators_list():
    assert G.clean_entrants(FOUR) == FOUR
    for bad in ({**FOUR[1], "id": "Ann"}, {**FOUR[2], "commitment": "x"}, {**FOUR[1], "version": 0}, {**FOUR[1], "title": "a\nb"}, entrant("juggermaster"), {**FOUR[1], "author": "JuggerMaster_BOT"}, {**FOUR[1], "source": "javascript:x"}, {**FOUR[1], "x": 1}):
        with pytest.raises(ValueError):
            G.clean_entrants([bad])
    with pytest.raises(ValueError):
        G.clean_entrants([FOUR[1], FOUR[1]])


# ---------- on a relay ----------

def test_off_by_default(tmp_path):
    async def test(w):
        assert G.OPEN == "0"
        await w.g.tick()
        assert w.g.doc["queue"] == {} and w.p.store.read("playtest/league.json") is None
        for path in ("/api/league.json", "/api/bot/ann.json", "/api/season/2027-01.json", "/api/game/1-1/replay.json"):
            assert (await w.call("GET", path))[0] == 404
        assert (await w.call("POST", "/work/claim", {"sealed": 2}, KEY))[0] == 409 and (await w.call("POST", "/work/claim", {"sealed": 2}, ADMIN))[0] == 401
        assert (await w.call("GET", "/admin", key=KEY))[0] == 401       # the runner's key is good for its own work only
    world(test, tmp_path, on="0")


def test_from_placement_to_a_league(tmp_path):
    async def test(w):
        for _ in range(3):
            await w.g.tick()
            await w.win("ann")
        d = (await w.call("GET", "/api/bot/ann.json"))[1]
        assert d["games"] == 6 and d["rating"] > 900 and d["league"] == "C League" and d["placement"] is None and d["versions"][0]["label"] == "v1"
        assert w.g.today(L.OURS + "greedy") == 18       # everyone's first games are against the one whose rating is known
        await w.g.tick()
        assert w.g.doc["queue"] == {}       # 6 games a day
        d = (await w.call("GET", "/api/league.json"))[1]
        assert d["rows"][0]["name"] == "Ann" and {x["name"] for x in d["rows"]} == {"Ann", "Bob", "Cat", "Greedy"} and next(x for x in d["rows"] if x["id"] == "greedy")["rating"] == 800
        assert (await w.call("GET", "/api/bot/nobody.json"))[0] == 404
        g = G.League(w.p, clock=w.clock, on="1")
        g.load()
        assert g.doc["bots"] == json.loads(json.dumps(w.g.doc["bots"]))
    world(test, tmp_path)


def test_a_game_with_a_seat_that_isnt_verified_is_void_and_played_once_more(tmp_path):
    async def test(w):
        await w.g.tick()
        w.g.doc["queue"] = {k: {**g, "state": "waiting"} for k, g in w.g.doc["queue"].items() if any(x["kind"] == "sealed" for x in g["seats"])}
        assert await w.claim(sealed=0) is None
        job = await w.claim()
        seat = next(k for k, x in job["seats"].items() if x["kind"] == "sealed")
        assert (await w.play(job, seats={}))[0] == 200 and w.g.doc["games"] == []
        again = await w.claim()
        assert (again["id"], again["attempt"], again["round"]) == (job["id"], 2, job["round"])
        assert (await w.play(job))[0] == 409        # the first try's result, late
        assert (await w.play(again, seats={seat: {"verified": True, "commitment": "b" * 64, "seconds": 5}}))[0] == 200
        assert w.g.doc["games"] == [] and str(job["id"]) not in w.g.doc["queue"] and w.g.doc["results"] == []
        for bad in ({"winner": 3}, {"status": "won"}, {"status": "forfeit", "winner": None}, {"seats": {"1": {"seconds": -5}}}):
            other = await w.claim()
            assert (await w.play(other, **bad))[0] == 409, bad
            w.g.doc["queue"][str(other["id"])]["state"] = "waiting"
        other = await w.claim()
        assert (await w.play(other, winner=2, status="forfeit"))[0] == 200 and w.g.doc["games"][0]["forfeit"] == 1
        assert (await w.play(other, winner=2))[0] == 409 and len(w.g.doc["games"]) == 1      # taken once
    world(test, tmp_path)


def test_a_new_version_and_the_same_one_sealed_again(tmp_path):
    async def test(w):
        for _ in range(3):
            await w.g.tick()
            await w.win("bob")
        w.late[0] += DAY
        await w.version("bob", 1, commitment="b" * 64)
        await w.g.tick()
        await w.win("bob")
        d = (await w.call("GET", "/api/bot/bob.json"))[1]
        assert d["placement"] is None and len(d["versions"]) == 1       # sealed again for a new loader: nothing changes
        await w.version("bob", 2, note="Builds more Infantry.")
        while (await w.call("GET", "/api/bot/bob.json"))[1]["games"] < 10:
            await w.g.tick()
            await w.win("ann")
        d = (await w.call("GET", "/api/bot/bob.json"))[1]
        assert d["placement"] == [2, 6] and d["league"] == "C League" and [v["label"] for v in d["versions"]] == ["v2", "v1"] and "Infantry" not in str(d["versions"]) and d["rating"]
        assert d["opponents"][0]["won"] >= 6        # its old games stay
    world(test, tmp_path)


def test_one_authors_bots_never_meet_but_ours_do(tmp_path):
    async def test(w):
        for who in w.g.entrants():
            w.g.row(who).update(games=60, played=60, placed=True)
        for _ in range(30):
            w.late[0] += DAY
            await w.g.tick()
            for g in w.g.doc["queue"].values():
                assert set(g["who"]) != {"dan", "dora"}
                seen.add(frozenset(g["who"]))
            w.g.doc["queue"] = {}
        assert frozenset(("jake", "ours:greedy")) in seen
    seen = set()
    world(test, tmp_path, entrants=[entrant("greedy", house=True, author="Us"), entrant("jake", house=True, author="Us"), entrant("dan", author="Dee"), entrant("dora", author="dee")])


def test_money(tmp_path):
    async def test(w):
        g = w.g
        await g.tick()
        assert len(g.doc["queue"]) == 6
        await w.win("ann")
        assert g.doc["spent"]["usd"] == pytest.approx(4 * 660 / 3600 * 0.12, abs=1e-5)
        g.doc["queue"] = {}
        # January 10: 22 days left, $1.00 a day. What is left of a day isn't lost: it is shared by the days that follow.
        g.config["usd_month"] = 22.0
        g.doc["spent"].update(usd=0.97, before=0.0)
        assert g.affords(1) is False and g.affords(0)
        g.doc["spent"]["usd"] = 0.9
        assert g.affords(1)
        await g.tick()
        assert g.doc["queue"] and sum(x["kind"] == "sealed" for x in [s for q in g.doc["queue"].values() for s in q["seats"]]) == 4
        g.doc["queue"] = {}
        g.doc["spent"]["usd"] = 1.0
        for w_ in g.doc["bots"].values():
            w_["today"] = 0
        await g.tick()
        assert g.doc["queue"] and all(x["kind"] == "open" for q in g.doc["queue"].values() for x in q["seats"])     # open bots go on
        g.doc["queue"] = {}
        g.doc["spent"].update(usd=21.5, before=0.0, day="x")
        w.late[0] = 21 * DAY        # the 31st: no pair that could go past the month's limit if its seats lasted as long as they can
        assert not g.affords(1) and g.spent()["before"] == 21.5
        w.late[0] = 22 * DAY
        assert g.spent()["usd"] == 0 and g.affords(2)
    world(test, tmp_path)


def test_a_runner_that_is_never_heard_of_again(tmp_path):
    async def test(w):
        await w.g.tick()
        jobs = []
        while job := await w.claim():
            jobs.append(job)
        w.late[0] += G.CLAIM_S + 1
        await w.g.tick()
        assert (await w.claim())["attempt"] == 2 and w.g.doc["spent"]["usd"] == pytest.approx(0.36 * sum(x["kind"] == "sealed" for j in jobs for x in j["seats"].values())) and jobs
    world(test, tmp_path)


def test_seats_and_the_days_ceiling(tmp_path):
    async def test(w):
        g = w.g
        await g.tick()
        two = [q for q in g.doc["queue"].values()]
        both, one = two[0], two[2]
        both.update(who=["bob", "cat"], id=1)
        one.update(who=["bob", "ann"])
        g.doc["queue"] = {str(q["id"]): q for q in (both, one)}
        assert await w.claim(sealed=1) is None      # the first in line needs two seats: a later game doesn't take the free one
        assert (await w.claim(sealed=2))["id"] == 1 and g.doc["spent"]["launches"] == 2
        del g.doc["queue"]["1"]
        g.config["launches_day"] = 2
        assert await w.claim() is None and not g.affords(1) and g.affords(0)
        w.late[0] += DAY
        assert (await w.claim())["id"] == one["id"] and not g.affords(1)
        assert (await w.call("POST", "/work/claim", {"sealed": 1, "open": 1}, KEY))[0] == 400
        one.update(state="waiting", who=["ann", "ours:greedy"])
        assert (await w.call("POST", "/work/claim", {"sealed": 2, "open": False}, KEY))[1]["job"] is None and (await w.claim(0))["id"] == one["id"]
    world(test, tmp_path)


def test_the_days_money_holds_by_itself(tmp_path):
    """Every sealed seat lasts as long as it can, though all before were short, and two machines run at once: to the end of the month."""
    async def test(w):
        g, top = w.g, G.SEAT_MAX_S
        days, shares, most, two, early = [], [], 0, 0, 0
        while g.spent()["month"] == "2027-01":
            g.doc["seat_s"] = [60] * 40
            running, idle = [], 0
            while running or idle < 5:         # rounds with open bots' games only
                for x in g.doc["bots"].values():
                    x["today"] = 0
                await g.tick()
                while (free := 2 - g.under_way()) and (job := await w.claim(free)):
                    if any(x["kind"] == "sealed" for x in job["seats"].values()):
                        running.append(job)
                    else:
                        assert (await w.play(job))[0] == 200
                most, two = max(most, g.under_way()), max(two, len(running))
                if not running:
                    idle += 1
                    continue
                j, idle = running.pop(0), 0
                seats = {k: {"verified": True, "commitment": x["commitment"], "seconds": top} for k, x in j["seats"].items() if x["kind"] == "sealed"}
                assert (await w.play(j, seats=seats))[0] == 200
            s = g.spent()
            days.append(s["usd"] - s["before"])
            shares.append(g.share())
            assert 0 < days[-1] <= shares[-1] + 1e-6 and s["usd"] <= g.config["usd_month"]
            early += s["launches"] < g.config["launches_day"]
            g.doc["queue"] = {}
            w.late[0] += DAY
        assert most == two == 2 and early == len(days) == 22
        assert shares == sorted(shares) and max(days) > shares[0]       # what a day leaves goes to those that follow
    world(test, tmp_path, usd_month=22.0, launches_day=500)


def test_games_out_of_money_dont_hold_up_open_bots(tmp_path):
    async def test(w):
        g = w.g
        await g.tick()
        assert any(x["kind"] == "sealed" for q in g.doc["queue"].values() for x in q["seats"])
        g.doc["spent"]["usd"] = g.share()
        g.config["pairs"] = 1
        for x in g.doc["bots"].values():
            x["today"] = 0
        await g.tick()
        job = await w.claim()
        assert job and all(x["kind"] == "open" for x in job["seats"].values())
    world(test, tmp_path)


def test_a_settled_bot_starts_fewer_games(tmp_path):
    async def test(w):
        g, all_ = w.g, w.g.entrants()
        g.row("ann").update(placed=True, rd=30.0, games=90, played=90)
        assert g.starts("ann", all_["ann"])
        g._count("ann", 2)
        assert not g.starts("ann", all_["ann"]) and g.ready("ann", all_["ann"])      # but it can be picked
        g.row("ann")["rd"] = 31.0
        assert g.starts("ann", all_["ann"])
    world(test, tmp_path)


def test_how_games_end_is_kept(tmp_path):
    async def test(w):
        assert w.g.config["max_days"] == 30
        await w.g.tick()
        for limit, winner, standing in ((True, 2, {"1": [23, 136640], "2": [26, 85730]}), (True, 1, {"1": [30, 9000], "2": [12, 100]}), (True, None, {"1": [20, 5], "2": [20, 9]}), (False, 1, {}), (True, 1, {"1": "x"})):
            job = await w.claim()
            assert (await w.play(job, winner=winner, limit=limit, standing=standing))[0] == 200
        d = (await w.call("GET", "/admin", key=ADMIN))[1]
        assert d["limits"] == {"games": 5, "limit": 4, "draws": 1, "smaller_army_won": 1, "army_known": 2}
        assert d["ends"][0][2:] == [12, True, 2, [23, 26], [136640, 85730]] and d["ends"][3][5:] == [None, None]
        games = (await w.call("GET", "/api/league.json"))[1]["games"]
        assert [g["limit"] for g in games] == [{"props": None}, None, {"props": [20, 20]}, {"props": [30, 12]}, {"props": [23, 26]}]
    world(test, tmp_path)


def test_an_author_pays_only_for_their_own_bot(tmp_path):
    """Bob's author did enter it; cat is ours. In their games both machines count toward everyone's month, and only bob's toward its author's part."""
    async def test(w):
        w.g.account = {"bob": "71"}.get
        await w.g.tick()
        w.g.doc["queue"] = {}
        all_ = w.g.entrants()
        for a, b in (("bob", "cat"), ("bob", "ann"), ("cat", "ann")):
            w.g._queue(w.g._two(a, b, w.g._maps(), all_))
        while job := await w.claim():
            assert (await w.play(job))[0] == 200
        s = w.g.spent()
        assert s["launches"] == 8 and s["usd"] == pytest.approx(8 * w.g.usd(660)) and s["accounts"] == s["today"] == {"71": pytest.approx(4 * w.g.usd(660))}
    world(test, tmp_path)


async def one_sealed(w):
    """A claimed game with a sealed bot, alone in the queue; and that bot's seat."""
    await w.g.tick()
    k, g = next((k, g) for k, g in w.g.doc["queue"].items() if any(x["kind"] == "sealed" for x in g["seats"]))
    w.g.doc["queue"] = {k: {**g, "state": "waiting"}}
    job = await w.claim()
    return job, next(int(k) for k, x in job["seats"].items() if x["kind"] == "sealed")


def test_a_bot_that_gives_no_answer_loses(tmp_path):
    async def test(w):
        job, seat = await one_sealed(w)
        # The other bot wins though the silent one's loader signed nothing; but a sealed winner needs its own transcript.
        assert (await w.play(job, winner=seat, status="forfeit", unsigned=True, seats={}))[0] == 200
        assert w.g.doc["games"] == [] and w.g.doc["queue"][str(job["id"])]["attempt"] == 2
        assert (await w.play(await w.claim(), winner=3 - seat, status="forfeit", unsigned=True, seats={}))[0] == 200
        g = (await w.call("GET", "/api/league.json"))[1]["games"][0]
        assert (g["winner"], g["forfeit"], g["unsigned"]) == (3 - seat, seat, True)
        assert (await w.play(job, winner=3 - seat, status="forfeit", seats={}))[0] == 409       # taken once
    world(test, tmp_path)


def test_a_seat_lost_twice_loses(tmp_path):
    for i, (first, second, counts) in enumerate(((0, 0, True), (0, 1, False), (0, None, False), (None, 0, False))):
        async def test(w):
            job, seat = await one_sealed(w)
            who = lambda x: None if x is None else seat if x == 0 else 3 - seat
            assert (await w.play(job, status="void", winner=None, lost=who(first), seats={}))[0] == 200
            assert w.g.doc["games"] == [] and w.g.doc["queue"][str(job["id"])]["attempt"] == 2      # nobody loses the first time
            assert (await w.play(await w.claim(), status="void", winner=None, lost=who(second), seats={}))[0] == 200
            assert [(g["winner"], g["forfeit"], g["unsigned"]) for g in w.g.doc["games"]] == ([(3 - seat, seat, True)] if counts else []) and str(job["id"]) not in w.g.doc["queue"]
        world(test, tmp_path / str(i))


def test_a_bot_that_loses_two_machines_in_a_season_is_paused(tmp_path):
    async def test(w):
        job, seat = await one_sealed(w)
        for attempt in (1, 2):
            assert w.g.doc["paused"] == {}
            assert (await w.play(job, status="void", winner=None, lost=seat, seats={}))[0] == 200
            job = await w.claim()
        name = w.g.doc["games"][0]["seats"][seat - 1]["who"]
        assert list(w.g.doc["paused"]) == [name] and w.g.health() == "paused" and any("is paused" in x for x in w.logs)
        await w.g.tick()
        assert not any(name in g["who"] for g in w.g.doc["queue"].values()) and w.g.doc["queue"]       # the others play on
        admin = lambda b: w.call("POST", "/admin", b, ADMIN)
        assert (await admin({"resume": ["nobody"]}))[0] == 400
        d = (await admin({"resume": [name]}))[1]
        assert d["paused"] == {} and d["lost"] == {} and w.g.health() == "ok"
        # One lost machine in each of two seasons pauses nobody.
        w.g._count_lost(name, {"season": "2027-01", "id": 90, "attempt": 1})
        w.g._count_lost(name, {"season": "2027-02", "id": 91, "attempt": 1})
        assert w.g.doc["paused"] == {} and len(w.g.doc["lost"][name]) == 1
    world(test, tmp_path)


def test_a_stop_of_the_referee_is_nobodys_loss(tmp_path):
    async def test(w):
        job, seat = await one_sealed(w)
        open_ = 3 - seat
        for n, more in enumerate(({"fault": open_}, {"fault": open_, "lost": seat})):        # of any bot, an open one too; and "fault" goes before "lost"
            assert w.g.doc["paused"] == {}
            assert (await w.play(job, status="void", winner=None, seats={}, **more))[0] == 200
            assert not w.g.doc["games"] and all(x.get("fault") for v in w.g.doc["lost"].values() for x in v)
            who = job["seats"][str(open_)]["bot"] if n == 0 else who
            again = await w.claim()
            assert n or (again["id"], again["attempt"]) == (job["id"], 2)
            job = again
        assert len(w.g.doc["paused"]) == 1 and w.g.health() == "paused" and next(iter(w.g.doc["paused"])).removeprefix(L.OURS) == who.removeprefix(L.OURS)
        assert all(not r["games"] for r in w.g.doc["bots"].values())
        # A machine lost and a fault are counted apart; and a lost machine, then a fault, is no forfeit.
        w.g.doc.update(paused={}, lost={})
        w.g._count_lost("bob", {"season": "2027-01", "id": 90, "attempt": 1})
        w.g._count_lost("bob", {"season": "2027-01", "id": 91, "attempt": 1}, True)
        assert w.g.doc["paused"] == {}
    world(test, tmp_path)


def test_a_loss_on_fuel(tmp_path):
    async def test(w):
        await w.g.tick()
        f = lambda **more: {"limit": 10, "lost": True, "used": {"1": 11}, **more}
        job = await w.claim()
        for bad in (5, f(limit="x"), f(lost=1), f(used={"3": 1}), f(used={"1": -1})):
            assert (await w.play(job, winner=2, fuel=bad))[0] == 409
        assert (await w.play(job, winner=None, fuel=f()))[0] == 409
        assert (await w.play(job, winner=2, fuel=f()))[0] == 200
        assert (await w.play(await w.claim(), winner=2, fuel=f(lost=False)))[0] == 200
        assert [g["fuel"] for g in (await w.call("GET", "/api/league.json"))[1]["games"]] == [False, True]
    world(test, tmp_path)


def test_turns_without_an_answer(tmp_path):
    async def test(w):
        await w.g.tick()
        job = await w.claim()
        for bad in (5, {"3": 1}, {"1": 0}, {"1": True}, {"1": "5"}, {"1": 1001}):
            assert (await w.play(job, late=bad))[0] == 409
        for bad in ({"failed": "no_answer"}, {"failed": "<b>", "status": "forfeit"}):
            assert (await w.play(job, **bad))[0] == 409
        assert (await w.play(job, winner=2, late={"2": 5}))[0] == 200       # the winner's count too
        assert (await w.play(await w.claim(), winner=2, status="forfeit", failed="no_answer"))[0] == 200
        assert (await w.call("GET", "/api/league.json"))[1]["games"][1]["late"] == {"2": 5}
        assert any(g["late"] == {"2": 5} for r in w.g.doc["bots"].values() for g in r["recent"])
        for g in w.g.doc["games"][1:]:      # a game from before
            del g["late"], g["failed"]
        assert [(g["late"], g["failed"]) for g in (await w.call("GET", "/api/league.json"))[1]["games"]] == [({}, "no_answer"), ({}, None)]
    world(test, tmp_path)


def test_a_loss_on_time(tmp_path):
    async def test(w):
        await w.g.tick()
        t = lambda **more: {"limit_ms": 3_600_000, "lost": True, "used_ms": {"1": 3_612_000, "2": 40_000}, **more}
        job = await w.claim()
        for bad in (5, t(limit_ms=0), t(lost="yes"), t(used_ms={"3": 1}), t(used_ms={"1": -1})):
            assert (await w.play(job, winner=2, time=bad))[0] == 409
        assert (await w.play(job, winner=None, time=t()))[0] == 409      # a loss on time has a loser
        assert (await w.play(job, winner=2, time=t()))[0] == 200
        assert (await w.play(await w.claim(), winner=1, time=t(lost=False)))[0] == 200
        assert (await w.play(await w.claim(), winner=1))[0] == 200
        assert [g["time"] for g in (await w.call("GET", "/api/league.json"))[1]["games"]] == [None, None, 60]
        assert w.g.doc["games"][2]["time"]["used_ms"]["1"] == 3_612_000 and w.g.doc["games"][2]["forfeit"] is None
    world(test, tmp_path)


def test_files(tmp_path):
    async def test(w):
        await w.g.tick()
        job = await w.claim()
        q = f"?id={job['id']}&attempt=1&name="
        assert (await w.call("POST", f"/work/file{q}replay.json", key=KEY, data=b'{"a": 1}'))[0] == 200
        for path, key, status in ((q + "replay.json", ADMIN, 401), (q + "../x.json", KEY, 400), ("?id=999&attempt=1&name=record.json", KEY, 409)):
            assert (await w.call("POST", "/work/file" + path, key=key, data=b"{}"))[0] == status, path
        assert await w.call("GET", f"/api/game/{job['id']}-1/replay.json") == (200, {"a": 1})
        assert (await w.call("GET", f"/api/game/{job['id']}-1/record.json"))[0] == 404
    world(test, tmp_path)


def test_a_new_season(tmp_path):
    async def test(w):
        for _ in range(3):
            await w.g.tick()
            await w.win("ann")
        for r in w.g.doc["bots"].values():
            r["played"] = 25
        w.late[0] += DAY
        await w.g.tick()
        job = await w.claim()
        w.late[0] += 21 * DAY       # into February, with a game still being played
        w.g.doc["queue"][str(job["id"])]["since"] = w.clock()
        await w.g.tick()
        assert w.g.doc["season"] == "2027-01" and list(w.g.doc["queue"]) == [str(job["id"])]        # those that wait aren't played
        await w.play(job)
        await w.g.tick()
        assert w.g.doc["season"] == "2027-02" and w.g.doc["queue"]
        d = (await w.call("GET", "/api/season/2027-01.json"))[1]
        assert d["rows"][0]["name"] == "Ann" and d["rows"][0]["place"] == 1 and "Greedy" in {x["name"] for x in d["rows"]}
        assert (await w.call("GET", "/api/bot/ann.json"))[1]["past"][0]["season"] == "2027-01" and (await w.call("GET", "/api/bot/bob.json"))[1]["placement"] == [0, 2]
    world(test, tmp_path)


def test_a_trial_and_the_operators_route(tmp_path):
    async def test(w):
        assert (await w.call("GET", "/api/league.json"))[0] == 404 and (await w.call("GET", "/api/league.json", key=ADMIN))[0] == 200
        assert (await w.call("POST", "/admin", {"per_day": 4}))[0] == 401
        s, d = await w.call("POST", "/admin", {"per_day": 4, "usd_month": 20}, ADMIN)
        assert s == 200 and d["config"]["per_day"] == 4 and d["config"]["usd_month"] == 20 and len(d["config"]["entrants"]) == 4 and d["config"]["pool"] == [7]
        for bad in ({"usd_month": -1}, {"nope": 1}, {"entrants": [{}]}, {"pairs": 1.5}):
            assert (await w.call("POST", "/admin", bad, ADMIN))[0] == 400, bad
        assert w.p.store.read("playtest/league.json") is None and w.p.store.read("playtest/league-trial.json")
    world(test, tmp_path, on="trial")


def test_a_map_with_pipe_seams_isnt_used(tmp_path):
    async def test(w):
        assert [m["id"] for m in w.g._maps()] == [7]
        seam = {**FIELD, "Terrain Map": [[113 if t == 1 else t for t in col] for col in FIELD["Terrain Map"]]}
        w.g.maps.clear()
        w.p.kept_map = lambda mid: (seam, None)
        assert w.g._maps() == []
        n = w.g.doc["serial"] + 1
        for first, used in ((n + 1, []), (n, [7]), (0, [])):
            w.g.config["seams_from"] = first
            assert [m["id"] for m in w.g._maps()] == used
    world(test, tmp_path)


def test_seams_can_be_attacked_from_a_published_game_on(tmp_path):
    async def test(w):
        await w.g.tick()
        job = await w.claim()
        assert job["seams"] is False
        w.g.config["seams_from"] = job["id"] + 1
        assert w.g.seams(job["id"]) is False and w.g.seams(job["id"] + 1) and w.g.seams(G.REHEARSAL + 1)
        for bad in (-1, 1.5, True, G.REHEARSAL + 1):
            assert (await w.call("POST", "/admin", {"seams_from": bad}, ADMIN))[0] == 400, bad
    world(test, tmp_path)


def test_a_games_secret_is_committed_to_and_shown_to_nobody(tmp_path):
    async def test(w):
        await w.g.tick()
        old = await w.claim()
        assert "secret" not in old and "secret_sha256" not in w.g.public()["next"][0]
        for bad in (-1, 1.5, True, G.REHEARSAL + 1):
            assert (await w.call("POST", "/admin", {"dice_from": bad}, ADMIN))[0] == 400, bad
        w.g.config["dice_from"] = w.g.doc["serial"] + 1
        while (job := old) or (job := await w.claim()):
            old = None
            await w.play(job)
        w.late[0] += DAY
        await w.g.tick()
        q = list(w.g.doc["queue"].values())
        assert len({g["secret"] for g in q}) == len(q) >= 2 and all(len(bytes.fromhex(g["secret"])) == 32 for g in q)
        w.g.load()      # what the store has, as after a restart
        assert list(w.g.doc["queue"].values()) == q
        said = {x["id"]: x["secret_sha256"] for x in (await w.call("GET", "/api/league.json"))[1]["next"]}
        assert said == {g["id"]: hashlib.sha256(bytes.fromhex(g["secret"])).hexdigest() for g in q}
        job = await w.claim()
        mine = w.g.doc["queue"][str(job["id"])]["secret"]
        assert job["secret"] == mine and job["seed_of"] == f"league/{job['id']}"

        async def everywhere():
            pages = [await w.call("GET", "/api/league.json"), *[await w.call("GET", f"/api/bot/{x}.json") for x in ("ann", "bob", "cat", "greedy")], await w.call("GET", "/admin", key=ADMIN), await w.call("POST", "/admin", {"per_day": 6}, ADMIN)]
            assert all(s == 200 for s, _ in pages)
            return json.dumps(pages) + "".join(w.logs)
        assert mine not in await everywhere() and said[job["id"]] in await everywhere()
        # Void: played again with the same secret. Then it counts, and what was committed to stays with it.
        assert (await w.play(job, status="void", winner=None))[0] == 200
        again = await w.claim()
        while again["id"] != job["id"]:
            await w.play(again)
            again = await w.claim()
        assert again["attempt"] == 2 and again["secret"] == mine and again["round"] == job["round"]
        await w.play(again)
        d = (await w.call("GET", "/api/league.json"))[1]
        assert next(g for g in d["games"] if g["id"] == job["id"])["secret_sha256"] == said[job["id"]] and mine not in await everywhere()
    world(test, tmp_path)


def test_a_void_attempts_record_waits_for_the_games_end(tmp_path):
    async def test(w):
        await w.g.tick()
        job = await w.claim()
        address = f"/api/game/{job['id']}-1/record.json"
        put = lambda n: w.call("POST", f"/work/file?id={job['id']}&attempt={n}&name=record.json", key=KEY, data=b'{"draw": 1}')
        assert (await put(1))[0] == 200 and (await w.call("GET", address))[0] == 404
        await w.play(job, status="void", winner=None)
        assert (await w.call("GET", address))[0] == 404
        while (again := await w.claim())["id"] != job["id"]:
            await w.play(again)
        assert again["attempt"] == 2 and (await put(2))[0] == 200 and (await w.call("GET", address))[0] == 404
        await w.play(again)
        for n in (1, 2):
            assert await w.call("GET", f"/api/game/{job['id']}-{n}/record.json") == (200, {"draw": 1})
    world(test, tmp_path)


def test_a_waiting_game_without_a_secret_goes(tmp_path):
    async def test(w):
        await w.g.tick()
        old = set(w.g.doc["queue"])
        w.g.config["dice_from"] = 1
        await w.g.tick()
        q = w.g.doc["queue"]
        assert old and q and not old & set(q) and all("secret" in g for g in q.values())
        await w.g.tick()
        assert w.g.doc["queue"] == q
    world(test, tmp_path)


def test_a_rehearsal_has_a_secret_too(tmp_path):
    async def test(w):
        assert w.g.drawn(G.REHEARSAL + 1) == {}
        w.g.config["dice_from"] = 51
        assert w.g.drawn(50) == {} and len(w.g.drawn(51)["secret"]) == 64 and w.g.drawn(G.REHEARSAL + 1)
        w.g.held = lambda: {"dan": {**entrant("dan", "sealed"), "house": False}}
        await w.g.rehearse("dan")
        q = w.g.doc["rehearsals"]["queue"]
        assert len(q) == 2 and all(len(g["secret"]) == 64 for g in q.values())
        d = json.dumps(await w.call("GET", "/admin", key=ADMIN))
        assert all(g["secret"] not in d and w.g.sworn(g)["secret_sha256"] in d for g in q.values())
    world(test, tmp_path)


def test_the_runner_says_how_it_is(tmp_path):
    async def test(w):
        say = lambda **d: w.call("POST", "/work/state", d, KEY)
        assert w.g.health() == "ok"
        w.late[0] = G.SILENT_S + 1
        assert w.g.health() == "silent"
        assert (await say(notes=["sealed/ is behind"]))[0] == 200 and w.g.health() == "behind"
        assert (await say())[0] == 200 and w.g.health() == "ok"
        assert (await say(problem="another libaw"))[0] == 200 and w.g.health() == "stopped" and any("another libaw" in x for x in w.logs)
        d = (await w.call("GET", "/admin", key=ADMIN))[1]
        assert d["health"] == "stopped" and d["runner"]["problem"] == "another libaw"
        assert (await say(problem=5))[0] == 400 and (await w.call("POST", "/work/state", {}, ADMIN))[0] == 401
        w.g.doc["config"]["on"] = False
        assert w.g.health() == "off"
    world(test, tmp_path)


def test_a_bot_far_from_all_others_still_plays_every_day():
    rows = {w: placed(r, "C") for w, r in (("top", 2200), ("a", 1400), ("b", 1150), ("c", 800))}
    now, rng = 10 ** 9, random.Random(1)
    ask = lambda who="top": R.choose(who, rows, list(rows), now, rng)
    rows["top"]["met"] = [["c", now - 9 * 86400], ["a", now - 3600]]
    assert L.choose("top", rows, list(rows), now, rng) is None and ask() is None and ask("a") == "b"      # it has just played; the others go on as before
    now += R.LONELY_S
    assert ask() == "a"                         # the first 200 points past the limit that have anyone (a: 800 away, b: 1050)
    rows["b"]["r"] = 1410
    assert ask() == "b"                         # as near: the one it met longest ago
    rows["top"]["met"] += [["b", now]]
    assert ask() is None


def test_a_claimed_game_whose_answer_was_lost_is_offered_again(tmp_path):
    async def test(w):
        await w.g.tick()
        ask = lambda **more: w.call("POST", "/work/claim", {"sealed": 2, **more}, KEY)
        w.g.busy = lambda g: False      # all are ours here, and would wait for each other
        a = (await ask(have=[]))[1]["job"]
        n, id_ = w.g.spent()["launches"], f"{a['id']}-{a['attempt']}"
        w.late[0] += G.UNHEARD_S
        b = (await ask(have=[id_]))[1]["job"]
        assert b["id"] != a["id"]
        w.late[0] += G.UNHEARD_S
        again = (await ask(have=[f"{b['id']}-1"]))[1]["job"]
        assert (again["id"], again["attempt"], again["seats"]) == (a["id"], 1, a["seats"]) and w.g.spent()["launches"] == n + sum(x["kind"] == "sealed" for x in b["seats"].values())
        assert (await w.play(again))[0] == 200 and (await ask(have="x"))[0] == 400
    world(test, tmp_path)


def test_a_bot_is_not_given_a_map_it_finds_too_big(tmp_path):
    async def test(w):
        most = {"bob": 28}
        w.g.signup = SimpleNamespace(largest=most.get)
        maps = [{"id": i, "v": "1", "name": f"M{i}"} for i in range(4)]
        w.p.sizes.update({0: (30, 20), 1: (20, 29), 2: (28, 28), 3: (40, 20)})
        two = lambda a, b: w.g._two(a, b, maps, {a: {"kind": "open"}, b: {"kind": "open"}})
        for a, b in (("bob", "ann"), ("ann", "bob")):
            assert {two(a, b)[0]["map"]["id"] for _ in range(20)} == {2}
        assert {two("ann", "cat")[0]["map"]["id"] for _ in range(60)} == {0, 1, 2, 3}
        most["ann"] = 20
        assert two("bob", "ann") is None
        w.g.signup = None
    world(test, tmp_path)


def test_a_bot_goes_round_the_maps(tmp_path):
    async def test(w):
        w.g._maps = lambda: [{"id": i, "v": "1", "name": f"M{i}"} for i in range(5)]
        maps, now = w.g._maps(), []
        w.g.row("bob")["recent"] = [{"map": f"M{i}"} for i in (3, 3, 1, 1, 0, 0, 4, 4)]
        w.g.doc["recent"] = [2, 1, 0, 4]
        assert w.g._pair("bob", maps, w.g.entrants())[0]["map"]["id"] == 2      # the league has just had it, but this bot hasn't
        w.g.row("bob")["recent"] = []
        assert w.g._pair("bob", maps, w.g.entrants())[0]["map"]["id"] == 3
    world(test, tmp_path)


def test_a_pair_for_a_tier_where_each_bot_picks_and_then_plays_the_others(tmp_path):
    async def test(w):
        import co_pick
        w.p.tiers = {"high_funds_min": 2000, "lists": {k: {"0": ["Grit"], "1": ["Hawke"], "2": ["Kindle", "Max"], "3": ["Andy", "Sami"], "4": ["Adder", "Jess"]} for k in co_pick.LISTS}}
        orders = {"bob": ["Jess", "Max"], "cat": []}
        w.g.signup = SimpleNamespace(largest=lambda who: None, order_of=lambda name: orders.get(name) or [], ready=None)
        all_, maps = {G.who_of(e): e for e in FOUR}, [{"id": 7, "v": None, "name": "Field"}]
        cos = lambda games: [{x: g["seats"][i]["co"] for i, x in enumerate(g["who"])} for g in games]

        w.p.practice = SimpleNamespace(config={"picks": False, "prefer": ["Grit", "Hawke", "Kindle"]})
        old = w.g._two(L.ANCHOR, "bob", maps, all_)
        assert all("tier" not in g for g in old) and [x["co"] for x in old[0]["seats"]] == [x["co"] for x in old[1]["seats"]]      # as before: a seat keeps its CO

        w.p.practice.config["picks"] = True
        seen, drawn = set(), set()
        for _ in range(60):
            games = w.g._two(L.ANCHOR, "bob", maps, all_)
            tier = games[0]["tier"]
            seen.add(tier)
            assert games[1]["tier"] == tier and games[0]["who"] == games[1]["who"][::-1]
            first, second = cos(games)
            assert first == {L.ANCHOR: {1: "Hawke", 2: "Kindle"}[tier], "bob": "Jess"} and second == {L.ANCHOR: first["bob"], "bob": first[L.ANCHOR]}
            games = w.g._two("cat", "ann", maps, all_)      # without an order: one of the strongest tier on offer
            assert all(c in w.p.tiers["lists"]["Standard"][str(games[0]["tier"])] for g in cos(games) for c in g.values())
            assert [x["co"] for x in games[0]["seats"]] == [x["co"] for x in games[1]["seats"]]
            drawn.add(tuple(x["co"] for x in games[0]["seats"]))
        assert seen == {1, 2} and len(drawn) == 5
        w.p.tiers = None
        assert "tier" not in w.g._two(L.ANCHOR, "bob", maps, all_)[0]
    world(test, tmp_path)
