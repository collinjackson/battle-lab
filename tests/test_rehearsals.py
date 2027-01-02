"""A bot that is ready but held out of the league: rehearsals on the ranked path, nothing public, and one switch into placement games."""
import calendar, json, time

import pytest

from test_league import ADMIN, FOUR, KEY, entrant, world
import ladder as L
import league as G

NAME = "secret-kettle"


class Signup:
    """server/signup.py's part that the league uses, with one bot."""

    def __init__(self):
        self.on_hold, self.left = True, 0
        self.doc = {"bots": {}}

    def tests_left(self):
        return self.left

    def largest(self, who):
        return None

    async def ready(self):
        return True

    def under_way(self):
        return 0

    def next_up(self):
        return False

    def entrants(self, held=False):
        return [entrant(NAME, "sealed", title="Secret Kettle", author="Someone Private", commitment="sha256:" + "e" * 64, note="secret note")] if held is self.on_hold else []

    def public(self, name):
        return None


OPEN = [e for e in FOUR if e["kind"] == "open"]


async def public(w):
    """Every public answer of the league, as one text."""
    out = []
    ids = {str(x) for x in (*range(1, 9), *range(G.REHEARSAL, G.REHEARSAL + 6))}
    for path in ["/api/league.json", f"/api/bot/{NAME}.json", "/api/bot/greedy.json", "/api/bot/ann.json", *(f"/api/season/{s}.json" for s in w.g.doc["seasons"]),
                 *(f"/api/game/{i}-{a}/{f}.json" for i in ids for a in (1, 2) for f in ("replay", "record", "transcript-1", "transcript-2"))]:
        s, d = await w.call("GET", path)
        out.append(json.dumps(d))
        assert path != f"/api/bot/{NAME}.json" and "/game/5" not in path or s == 404, path
    return "\n".join(out) + w.g.health()


async def ask(w, name=NAME, key=ADMIN):
    return await w.call("POST", "/admin", {"rehearse": name}, key)


def test_a_held_bot_is_never_drawn_and_its_name_is_nowhere(tmp_path):
    async def test(w):
        w.g.signup = Signup()
        for _ in range(6):
            await w.g.tick()
            while job := await w.claim():
                assert NAME not in json.dumps(job)
                await w.play(job)
            w.late[0] += 3600
        assert w.g.doc["games"] and NAME not in json.dumps(w.g.doc)
        s, d = await ask(w)
        assert s == 200 and len(d["rehearsals"]["queue"]) == 2 and d["held"] == [NAME]
        w.g.doc["queue"].clear()
        while job := await w.claim():
            q = f"/work/file?id={job['id']}&attempt={job['attempt']}&name=record.json"
            assert (await w.call("POST", q, {"who": NAME}, KEY))[0] == 200
            assert "kettle" not in (await public(w)).lower() and "private" not in (await public(w)).lower()
            await w.play(job)
        text = (await public(w)).lower()
        assert "kettle" not in text and "someone private" not in text and "secret" not in text and "rehears" not in text
        r = w.g.doc["rehearsals"]
        assert [x["good"] for x in r["games"]] == [True, True] and not r["queue"] and NAME not in w.g.doc["bots"] and not any(NAME in g["who"] for g in w.g.doc["queue"].values())
        assert NAME not in json.dumps([w.g.doc["results"], w.g.doc["games"], w.g.doc["ends"], w.g.doc["queue"]])
        w.late[0] += 31 * 86400                 # a season's end keeps it out of the standings too
        w.g.doc["queue"].clear()
        await w.g.tick()
        assert w.g.doc["seasons"] and "kettle" not in (await public(w)).lower()
    world(test, tmp_path, OPEN)


def test_a_rehearsal_is_a_ranked_game_but_for_its_rating(tmp_path):
    async def test(w):
        w.g.signup = Signup()
        await ask(w)
        a, b = await w.claim(), await w.claim()
        assert a["seats"]["1"]["bot"] == b["seats"]["2"]["bot"] == NAME and a["seats"]["1"]["commitment"] == "sha256:" + "e" * 64 and a["seats"]["2"]["kind"] == "open"
        assert a["maps_id"] == 7 and a["max_days"] == w.g.config["max_days"] and a["seats"]["1"]["co"] in w.g.config["cos"] and a["round"] and a["trial"] is True and a["id"] > G.REHEARSAL
        before = json.dumps([w.g.doc["bots"], w.g.doc["results"], w.g.doc["ends"]])
        spent = w.g.spent()["usd"]
        assert (await w.play(a))[0] == 200 and (await w.play(a))[0] == 409
        assert json.dumps([w.g.doc["bots"], w.g.doc["results"], w.g.doc["ends"]]) == before and w.g.spent()["usd"] > spent and w.g.spent()["launches"] == 2
        assert (await w.play(b, seats={"2": {"verified": False, "commitment": "x", "seconds": 5}}))[0] == 200       # a check that fails: not good, and once more
        r = w.g.doc["rehearsals"]
        assert r["games"][0]["good"] is False and [g["attempt"] for g in r["queue"].values()] == [2]
        assert await w.claim() is None          # its starts for today are used up
        w.late[0] += 86400
        c = await w.claim()
        assert c["id"] == b["id"] and c["attempt"] == 2 and c["seed_of"] == b["seed_of"]
        await w.play(c, status="void", winner=None, reason="x")
        assert not r["queue"] and len(r["games"]) == 3 and not w.g.doc["paused"] and not w.g.doc["lost"]
    world(test, tmp_path, OPEN, per_day=0)


def test_a_rehearsal_changes_no_count_on_a_public_page(tmp_path):
    async def test(w):
        await w.g.tick()
        while job := await w.claim():
            assert (await w.play(job))[0] == 200
        w.g.signup = Signup()
        w.g.doc["queue"].clear()
        there = {e["id"]: (who, e) for who, e in w.g.entrants().items()}
        # The Games column of the list, each page's record by opponent, and what the profiles are made from (League.facing()).
        seen = lambda: json.dumps([w.g.public(), *([w.g.page(i), w.g.facing(*x)] for i, x in there.items()), w.g.doc["bots"]])
        before = seen()
        assert any(r["games"] for r in w.g.public()["rows"]) and any(w.g.page(i)["opponents"] for i in there) and '"public"' in before
        await ask(w)
        for _ in range(2):
            job = await w.claim()
            assert job["id"] > G.REHEARSAL and (await w.play(job))[0] == 200
        assert len(w.g.doc["rehearsals"]["games"]) == 2 and seen() == before and NAME not in before and "Kettle" not in before
    world(test, tmp_path, OPEN)


def test_rehearsals_take_nothing_from_the_league(tmp_path):
    async def test(w):
        assert (await ask(w))[0] == 400
        w.g.signup = Signup()
        assert (await ask(w, key=KEY))[0] == 401 and (await ask(w, key=None))[0] == 401 and (await ask(w, "ann"))[0] == 400
        assert (await w.call("POST", "/admin", {"rehearse": NAME, "on": False}, ADMIN))[0] == 400
        assert (await ask(w))[0] == 200 and (await ask(w))[0] == 400
        await w.g.tick()
        job = await w.claim()
        assert job["id"] < G.REHEARSAL
        w.g.doc["queue"] = {k: g for k, g in w.g.doc["queue"].items() if g["state"] == "waiting"}
        assert w.g.doc["queue"] and all(j["id"] < G.REHEARSAL for j in [await w.claim(0)] if j)
    world(test, tmp_path)

    async def test(w):
        w.g.signup = Signup()
        w.g.doc["config"]["usd_month"] = 0
        assert (await ask(w))[0] == 400 and not w.g.doc["rehearsals"]["queue"]
    (tmp_path / "2").mkdir()
    world(test, tmp_path / "2", OPEN)


def test_one_switch_and_it_plays_its_placement_games(tmp_path):
    async def test(w):
        w.g.signup = s = Signup()
        await ask(w)
        while (job := await w.claim()) and job["id"] > G.REHEARSAL:
            await w.play(job)
        s.on_hold = False
        await w.g.tick()
        assert any(NAME in g["who"] for g in w.g.doc["queue"].values()) and (await w.call("GET", f"/api/bot/{NAME}.json"))[1]["placement"] == [0, L.PLACEMENT]
        assert (await ask(w))[0] == 400
        for _ in range(12):
            while job := await w.claim():
                await w.play(job)
            w.late[0] += 86400 // 4
            await w.g.tick()
        r = w.g.doc["bots"][NAME]
        assert r["placed"] and r["league"] and r["games"] >= L.PLACEMENT
        s.on_hold = True                        # and back: nothing new
        await w.g.tick()
        assert not any(NAME in g["who"] for g in w.g.doc["queue"].values()) and (await w.call("GET", f"/api/bot/{NAME}.json"))[0] == 404
        while job := await w.claim():
            assert NAME not in [x["bot"] for x in job["seats"].values()]
            await w.play(job)
    world(test, tmp_path, OPEN)


def test_games_leave_starts_and_money_for_tests(tmp_path):
    async def test(w):
        g, two = w.g, Signup()
        two.left = 2
        for signup, most in ((None, 8), (two, 8 - 2 * G.TEST_STARTS)):
            g.signup = signup
            w.late[0] += 86400
            g.doc["queue"].clear()
            for _ in range(6):
                await g.tick()
                while job := await w.claim():
                    await w.play(job)
            assert g.spent()["launches"] == most
        assert g.affords(1) and not g.affords(1, g.for_tests())
        # Starts to spare, and money for a test but not for a game too; once today's tests are over, the game may have it.
        g.doc["queue"].clear()
        g.doc["config"].update(launches_day=100, usd_month=31.0)
        g.doc["seat_s"], usual = [360], g.usd(360)
        t = time.gmtime(g.clock())
        share = 31.0 / (calendar.monthrange(t.tm_year, t.tm_mon)[1] - t.tm_mday + 1)
        g.spent().update(before=0.0, usd=share - 5 * usual)
        assert g.affords(1) and not g.affords(1, g.for_tests())
        await g.tick()
        assert not any(x["kind"] == "sealed" for q in g.doc["queue"].values() for x in q["seats"])
        with pytest.raises(ValueError, match="money or starts"):
            await g.rehearse(NAME)
        two.left = 0
        assert g.affords(1, g.for_tests())
        # Near the month's limit too: a test's machine could run for hours, and there is room left for that.
        two.left = 2
        g.spent().update(before=30.0 - 4 * g.usd(G.SEAT_MAX_S), usd=30.0 - 4 * g.usd(G.SEAT_MAX_S))
        g.doc["config"]["usd_month"] = 30.0
        assert g.affords(1) and not g.affords(1, g.for_tests())
    world(test, tmp_path, launches_day=8)


def test_a_bot_being_placed_meets_greedy_once():
    import league_rules as R, ladder as L
    def row(games, r, met=()):
        return {**L.row("x"), "games": games, "played": games, "r": r, "rd": 100.0, "met": [list(m) for m in met]}
    G, now = L.ANCHOR, 1_800_000_000
    rows = {"new": row(2, 800.0, [(G, now - 60)]), G: row(50, 800.0), "strong": row(20, 1200.0)}
    assert R.choose("new", rows, [G, "strong"], now) == "strong"
    assert R.choose("new", rows, [G], now) is None                                  # the other is busy: wait for it
    assert R.choose("new", rows, [G], now + R.PLACING_WAIT_S) == G                  # but not for ever
    rows["strong"]["games"] = 0
    assert R.choose("new", rows, [G], now) == G                                     # nobody else has a rating yet


def test_a_newcomer_doesnt_wait_for_a_bot_it_can_never_meet(tmp_path):
    async def test(w):
        all_, maps, now = w.g.entrants(), [{"id": 1, "v": "1", "name": "one"}], int(w.g.clock())
        for x in ("dan", "ann"):
            w.g.row(x).update(games=20, played=20, r=1100.0, placed=True)
        w.g.row("dora").update(games=2, played=2, met=[[L.ANCHOR, now - 60]])
        assert "ann" in w.g._pair("dora", maps, all_)[0]["who"]
        w.g.doc["queue"]["1"] = {"who": ["ann", "x"]}
        assert w.g._pair("dora", maps, all_) is None                            # ann is busy: worth a wait
        w.g.doc["paused"]["ann"] = {}
        assert L.ANCHOR in w.g._pair("dora", maps, all_)[0]["who"]              # paused, and dan is the same author's
        w.g.doc["queue"].clear()
    world(test, tmp_path, [entrant("greedy", house=True, author="Us"), entrant("ann"), entrant("dan", author="Dee"), entrant("dora", author="dee")])
