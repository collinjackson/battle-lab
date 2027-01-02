"""Rated games around the clock ("always" in the league's settings): who plays, one game at a time, what it costs, what it leaves for others, and what it does to ratings."""
import copy, json, random, sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_bot_api import ADMIN
from test_league import DAY, FOUR, JAN, entrant, world
from test_league_games import site
from test_league_live import Nobody
from test_practice import ALL, pytestmark, rated  # noqa: F401
import app as appmod
import ladder as L
import league as G
import league_live
import league_needs as N
import league_rules as R
import playtest as PL

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import always_sim  # noqa: E402

OURS = [entrant("greedy", house=True), *(entrant(x, house=True) for x in ("jake", "count", "normal")), entrant("flak-a", "sealed", house=True), entrant("flak-b", "sealed", house=True)]
LISTED = frozenset(G.who_of(e) for e in OURS)
CONFIG = {"always": True, "launches_day": 200}


def house(test, tmp_path, entrants=OURS, listed=LISTED, **config):
    async def go(w):
        w.g.listed = lambda: listed
        w.runs = lambda: [g for g in w.g.doc["queue"].values() if g.get("always")]
        await test(w)
    world(go, tmp_path, entrants=entrants, **{**CONFIG, **config})


def names(job):
    return {x["bot"] for x in job["seats"].values()}


def test_a_day(tmp_path):
    """A day of it with a runner that takes what our records say: what is played, started and paid."""
    async def test(w):
        g, rng, jobs, end = w.g, random.Random(4), [], JAN + DAY
        w.late[0] = DAY // 2        # midnight
        while w.clock() < end + DAY // 2:
            await g.tick()
            job = await w.claim()
            if not job:
                w.late[0] += 30
                continue
            assert await w.claim() is None      # one at a time
            sealed = [x for x in job["seats"].values() if x["kind"] == "sealed"]
            took = rng.randint(600, 1000) if sealed else rng.randint(240, 480)
            assert ("turn_s" in job) == (not sealed)
            w.late[0] += took + 30
            seats = {k: {"verified": True, "commitment": x["commitment"], "seconds": took} for k, x in job["seats"].items() if x["kind"] == "sealed"}
            assert (await w.play(job, rng.choice((1, 2)), seats=seats))[0] == 200
            jobs.append((names(job), len(sealed)))
        s, per_bot = g.doc["spent"], {b: sum(b in two for two, _ in jobs) for b in ("flak-a", "flak-b")}
        print(len(jobs), "games;", sum(n for _, n in jobs), "machines;", round(s["always"], 2), "dollars;", per_bot)
        assert 100 < len(jobs) < 200 and s["always"] == s["usd"] < 2.0 and all(n <= 50 for n in per_bot.values()) and s["always_launches"] <= 100
        again = sum(a == b for (a, _), (b, _) in zip(jobs, jobs[1:]))
        assert again <= 3, again        # the same two never play twice running, but where there is nothing else
        assert len({frozenset(two) for two, _ in jobs}) >= 12 and sum(n > 0 for _, n in jobs) > 20
        assert all(r["today"] == 0 for r in g.doc["bots"].values())     # none of it is counted toward the games that others may have with them
        for w_ in LISTED - {L.ANCHOR}:
            assert g.doc["bots"][w_]["rd"] > 50       # dozens of games in a day, and the ± still says what they can't tell
    house(test, tmp_path)


def test_off_and_on_again(tmp_path):
    async def test(w):
        g = w.g
        assert G.CONFIG["always"] is False
        await g.tick()
        assert len(w.runs()) == 4 and len({frozenset(x["who"]) for x in w.runs()}) == 2 and sum(any(s["kind"] == "sealed" for s in x["seats"]) for x in w.runs()) == 2
        job = await w.claim()
        s, d = await w.call("POST", "/admin", {"always": False}, ADMIN)
        assert s == 200 and g.config["always"] is False
        await g.tick()
        assert [x["id"] for x in w.runs()] == [job["id"]] and (await w.play(job))[0] == 200       # the one that has begun counts
        assert not w.runs() and sum(r["games"] for r in g.doc["bots"].values()) == 2
        for bad in ({"always": 1}, {"turn_s": 31}, {"always_usd": "x"}):
            assert (await w.call("POST", "/admin", bad, ADMIN))[0] == 400
    house(test, tmp_path)


def test_others_come_first_and_are_left_their_part(tmp_path):
    async def test(w):
        g = w.g
        await g.tick()
        # Others' pairs are made as ever, ours start none of their own, and what waits for a pair of theirs goes before our games, though it came later.
        mine = [x for x in g.doc["queue"].values() if not x.get("always")]
        assert mine and all("out" in x["who"] for x in mine)
        job = await w.claim()
        assert "out" in names(job) and "turn_s" not in job
        g.doc["queue"] = {k: x for k, x in g.doc["queue"].items() if x.get("always") or x["state"] == "claimed"}
        assert await w.claim() is None      # a game that everyone sees has just begun
        g.seen = lambda who: False
        assert await w.claim(0)             # one that nobody sees holds nothing up
    house(test, tmp_path, entrants=[*OURS, entrant("out", "sealed")], listed=LISTED | {"out"})


def test_money_and_starts(tmp_path):
    async def test(w):
        g, room = w.g, lambda *who: g.always_room(list(who))
        w.late[0] = DAY // 2 + 6 * 3600     # six in the morning: a third of the day's share is there
        s = g.spent()
        assert room("flak-a") and room()
        s.update(always=0.6)       # 40 dollars over 21 days is 1.90 a day
        assert not room("flak-a") and room()
        w.late[0] += 12 * 3600
        assert room("flak-a")
        s.update(always=40 - 0.7)
        assert not room("flak-a")           # the month's part, were its machines to last as long as they can
        s.update(always=0.0, bots={"flak-a": 49})
        assert not room("flak-a") and room("flak-b")
        s.update(bots={}, always_launches=99)
        assert not room("flak-a")
        s.update(always_launches=0, launches=199)
        assert not room("flak-a")
        s.update(launches=0)
        g._for_authors = lambda: 199
        assert not room("flak-a")           # those starts may be needed for others
        g._for_authors = lambda: 0
        g.signup = SimpleNamespace(largest=lambda who: None, tests_left=lambda: 99, doc={"bots": {}})
        assert not room("flak-a")
        g.signup = None
        s.update(always=3.0, always_before=1.0)
        w.late[0] += DAY
        assert g.spent()["always_before"] == 3.0 and g.spent()["bots"] == {}
    house(test, tmp_path)


def test_no_machine_for_ours_while_a_test_waits(tmp_path):
    async def test(w):
        async def ready():
            return True
        g = w.g
        await g.tick()
        g.signup = SimpleNamespace(largest=lambda who: None, next_up=lambda: True, ready=ready, entrants=lambda held=False: [], doc={"bots": {}}, tests_left=lambda: 0, under_way=lambda: 0)
        job = await w.claim()
        assert job and all(x["kind"] == "open" for x in job["seats"].values())
        await w.play(job)
        job = await w.claim()
        assert job and all(x["kind"] == "open" for x in job["seats"].values())
    house(test, tmp_path)


def test_nobody_but_our_listed_bots(tmp_path):
    """A bot of ours that isn't in the list, one that takes a break, and another author's: none is ever in one of these games."""
    more = [entrant("kept-back", house=True), entrant("resting", house=True, off=True), entrant("ann")]

    async def test(w):
        for _ in range(60):
            await w.g.tick()
            assert all(set(x["who"]) <= LISTED for x in w.runs())
            await w.play(await w.claim())
            w.late[0] += 400
        assert w.g.doc["bots"].get("kept-back", {"games": 0})["games"] == 0
    house(test, tmp_path, entrants=[*OURS, *more], listed=LISTED | {"ann", "resting"}, per_day=0)


def test_a_held_bot_is_in_none(tmp_path, monkeypatch):
    async def test(w):
        await w.holds()
        w.g.config.update(always=True)
        await w.g.tick()
        runs = [x for x in w.g.doc["queue"].values() if x.get("always")]
        assert runs and all(set(x["who"]) <= {G.who_of(e) for e in w.g.config["entrants"]} for x in runs) and "kettle" not in json.dumps(runs)
        assert "kettle" not in json.dumps(await w.feed()).lower() and not any("kettle" in x for x in w.g.regulars())
    site(test, tmp_path, monkeypatch)


# ---------- ratings ----------

def test_what_a_set_counts_for():
    pairs = {}
    assert [R.weight(pairs, two, at, at) for two, at in ((("a", "b"), 1), (("b", "a"), 1), (("a", "b"), 2), (("a", "c"), 3), (("a", "b"), 4), (("b", "a"), 4))] == [1, 1, 1 / 2, 1, 1 / 3, 1 / 3]
    late = 2 + R.WEEK_S
    assert R.weight(pairs, ("a", "b"), late, late) == 1 / 2        # a week later only the last of them is left


def test_ratings_are_the_same_until_a_game_counts_for_less(tmp_path):
    """Games so far, and all games with the setting off, give exactly the ratings they gave; turning it on or off moves nobody."""
    async def test(w):
        g = w.g
        got = lambda: {k: (r["r"], r["rd"]) for k, r in g.doc["bots"].items()}
        for i in range(12):
            g.doc["bots"] = {k: {**r, "today": 0} for k, r in g.doc["bots"].items()}
            await g.tick()
            while job := await w.claim():
                await w.play(job, 1 + i % 2)
        assert "pairs" not in g.doc and all(type(n) is int for _, _, x in g.doc["results"] for n in x)
        before, rows, results = got(), copy.deepcopy(g.doc["bots"]), {(a, b): x for a, b, x in g.doc["results"]}
        g.config["always"] = True
        await g.tick()
        assert got() == before
        L.refit(rows, results)
        assert all(before[k] == pytest.approx((r["r"], r["rd"]), abs=0.05) for k, r in rows.items())
        for i in range(40):
            await g.tick()
            await w.play(await w.claim(), 1 + i % 2)
            w.late[0] += 300
        assert any(x != int(x) for _, _, n in g.doc["results"] for x in n)
        on = got()
        g.config["always"] = False
        await g.tick()
        assert got() == on          # they keep what they counted for
    house(test, tmp_path, always=False, settled_day=6)


def test_no_rematch_around_the_clock_after_a_pair_of_its_own(tmp_path, monkeypatch):
    """Two of ours that had a pair while that was off: the next around the clock is another, whether those games wait or are over."""
    async def test(w):
        g = w.g
        await g.tick()
        (own,) = {frozenset(x["who"]) for x in g.doc["queue"].values()}
        g.config["always"] = True
        monkeypatch.setattr(R, "telling", lambda a, b, n: float({id(a), id(b)} == {id(g.row(x)) for x in own}))       # that pair has most to tell
        for over in (False, True):
            if over:
                g.doc["queue"] = {}
            assert frozenset(g._always(g._maps(), g.entrants())[0]["who"]) != own
    house(test, tmp_path, always=False, pairs=1)


def test_a_new_versions_games_count_in_full_again(tmp_path):
    async def test(w):
        for i in range(60):
            await w.g.tick()
            await w.play(await w.claim(), 1 + i % 2)
            w.late[0] += 300
        pairs = w.g.doc["pairs"]
        assert max(map(len, pairs.values())) > 2
        await w.version("jake", 2)
        while True:
            await w.g.tick()
            job = await w.claim()
            await w.play(job)
            if "jake" in names(job):
                break
        assert [len(x) for k, x in pairs.items() if "jake" in k.split()] == [1]
    house(test, tmp_path)


def test_simulated_months():
    """Two bots' matchup isn't their strength: counted in full, a month of this gives a ± that is too small; counted as it is, the truth is within it."""
    runs = {c: [always_sim.season(random.Random(s), c) for s in range(12)] for c in (False, True)}
    for who in ("ours", "others"):
        full, less = always_sim.within(runs[False], who), always_sim.within(runs[True], who)
        assert less[2] >= 0.9 > full[2] and less[0] < full[0] + 20


# ---------- the Arena ----------

def test_a_team_game_now_and_then():
    now, board = [1000.0], [{}]
    league = SimpleNamespace(config={"always": True})
    pt = SimpleNamespace(recs={})
    practice = Nobody()
    live = league_live.Live(pt, league, practice, appmod.LIBAW_WEB, clock=lambda: now[0], arena=lambda: (board[0], now[0]), arena_rated=True)
    team = lambda n, seats=4, day=1, **more: {"game": n, "day": day, "exhibition": {"seats": {str(i): {} for i in range(seats)}}, **more}
    row = lambda k: {"key": k, "kind": "open", "rating": 1000, "provisional": False}
    game = lambda k: {"key": k, "href": "/replay", "seats": [{"key": x, "rating": 1000} for x in "ab"]}
    look = lambda *keys: live.feature({"rows": [row("a"), row("b")], "playing": [game(k) for k in keys]})
    board[0] = team(1)
    assert look("x") == "x" and not live.holds()        # too soon
    now[0] += league_live.TEAM_S
    assert look("x") == "x" and not live.holds()        # that one began long ago
    board[0] = team(2, seats=16)
    assert not live.holds()
    board[0] = team(3, day=9)
    assert not live.holds()
    board[0] = team(4)
    assert live.holds() and look("x") == "x"            # what is on the board is played out, and no other begins
    board[0] = team(4, day=3)
    now[0] += 300
    assert look() is None and live.team() == "on"
    now[0] += 3000
    board[0] = team(4, day=20)
    assert look("y") is None and live.holds()           # to its end, whatever begins meanwhile
    board[0] = team(4, day=21, over=True)
    assert not live.holds() and look("y") == "y"
    board[0] = team(5)
    assert not live.holds() and look("y") == "y"
    now[0] += league_live.TEAM_S
    board[0] = team(6)
    assert live.holds()
    league.config["always"] = False
    assert not live.holds() and look("y") == "y"


# ---------- bots on their authors' computers ----------

def test_home_bots_are_spread_over_the_day(tmp_path, monkeypatch):
    async def test(w):
        league = w.api.league = SimpleNamespace(config={"always": False}, counts=False, public_on=False, games_on=False, doc={"bots": {}})
        P, ann, bob = w.P, w.P.bot(w.ids["ann-bot"]), w.P.bot(w.ids["bob-bot"])
        await w.ask()
        ann = P.bot(w.ids["ann-bot"])
        row = P.row(ann["id"])
        met = lambda b, ago: P.row(b["id"]).update(met=[[L.ANCHOR, P.clock() - ago]])
        met(ann, 60)
        assert not P._spread(ann)
        league.config["always"] = True
        assert not P._spread(ann)           # its first games come quicker
        row["rated"] = {"games": L.PLACEMENT}
        assert P._spread(ann) and P._rests(ann)
        w.late[0] += 86400 - P.clock() % 86400      # a day begins
        H, day = 3600, lambda n, there, looked=24: row["rated"].setdefault("days", {}).update({N.day_of(P.clock() - n * 86400): [there * 3600, looked * 3600]})
        met(ann, 2 * H)
        assert P._rests(ann)                # 12 games a day: a pair every 3 hours at most
        met(ann, 3 * H + 1)
        assert not P._spread(ann) and not P._rests(ann)
        # Always there, or unknown: what is left of its games over what is left of the day.
        day(1, 24)
        assert P._gap(ann) == 3 * H
        w.late[0] += 12 * H
        assert P._gap(ann) == 1.5 * H
        row.update(today=8, day=PL.today(P.clock()))
        assert P._gap(ann) == 4.5 * H
        w.late[0] += 12 * H
        # There for 4 hours on its days, and not on each: its games fit in that, without the turns of all.
        row["rated"]["days"].clear()
        day(1, 4), day(2, 0), day(3, 4)
        assert P._gap(ann) == 0.5 * H
        met(ann, 0.5 * H + 1), met(bob, 60)
        assert not P._spread(ann)
        day(0, 2, 2)
        assert P._gap(ann) == 0.25 * H
        day(0, 9, 9)                        # there longer than it used to be
        assert P._gap(ann) == 0.75 * H / 6
        day(1, 4, 4)                        # we looked for 4 hours only, and it was there
        assert P._gap(ann) == 0.75 * H / 6
        row["rated"]["days"].clear()
        # A turn for all of them, where one is there all day.
        met(ann, 3 * H + 1)
        met(bob, 1800)
        assert P._spread(ann)               # one pair an hour for all of them
        met(bob, 3601)
        assert not P._spread(ann) and not P._spread({**ann, "module": {"x": 1}})
    rated(test, tmp_path, monkeypatch, config={**ALL, "per_day": 12})
