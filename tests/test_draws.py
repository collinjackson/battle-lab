"""Drawn rated games: in the results, the record and the day's limit, and nowhere in a rating, its ±, a placement or a league's minimum (server/ladder.py, Ratings)."""
import copy, json

import ladder as L
import practice as PR
import league_rules as R
from test_league import DAY, JAN, KEY, entrant, world
from test_practice import GREEDY, pytestmark, rated  # noqa: F401

THREE = [entrant("greedy", house=True, author="Battle Lab"), entrant("ann"), entrant("bob", "sealed")]


def numbers(g):
    """All of a league that a draw has to leave alone."""
    keep = ("r", "rd", "games", "played", "need", "placed", "league", "stretches", "history")
    return copy.deepcopy(({w: {k: r[k] for k in keep} for w, r in g.doc["bots"].items()}, g.doc["results"], g.doc.get("pairs")))


async def until(w, n, winner=1):
    for _ in range(n):
        while not (job := await w.claim()):
            await w.g.tick()
            w.late[0] += 3600
        assert (await w.play(job, winner=winner))[0] == 200
    return job


def test_a_draw_moves_nothing_in_the_league(tmp_path):
    async def test(w):
        g = w.g
        await until(w, 14)
        g.doc["config"]["always"] = True        # a draw isn't one of the pair's sets that count for less either
        before, games = numbers(g), len(g.doc["games"])
        while not (job := await w.claim()):
            await g.tick()
            w.late[0] += 3600
        today = {k: g.today(k) for k in g.doc["bots"]}
        assert (await w.play(job, winner=None, limit=True, standing={"1": [20, 5], "2": [20, 9]}))[0] == 200
        after = numbers(g)
        assert after[:2] == before[:2] and not after[2] and {k: g.today(k) for k in today} == today
        two = [x["who"] for x in g.doc["games"][0]["seats"]]
        assert len(g.doc["games"]) == games + 1 and g.doc["games"][0]["winner"] is None and all(x is None or x[0] == x[1] for x in g.doc["games"][0]["rated"])
        for a, b in (two, two[::-1]):
            r = g.doc["bots"][a]
            assert r["against"][b][1] == 1 and r["recent"][0]["id"] == job["id"] and sum(v["n"][1] for v in r["tally"]["versions"].values()) == 1
        # Written and read again: the same, and a win goes on from there.
        g.load()
        assert numbers(g)[:2] == before[:2]
        await until(w, 1)
        assert sum(r["games"] for r in g.doc["bots"].values()) == 30 and g.doc["pairs"]
    world(test, tmp_path, entrants=THREE, per_day=40, settled_day=0)


def test_no_rating_from_draws(tmp_path):
    async def test(w):
        await until(w, 12, None)
        d = (await w.call("GET", "/api/league.json"))[1]
        assert all(x["rating"] is None and x["games"] == 0 and x["placement"] == [0, 6] for x in d["rows"] if x["id"] != "greedy") and w.g.doc["results"] == [] and len(d["games"]) == 12
        assert sum(w.g.today(x) for x in ("ann", "bob")) or w.g.doc["bots"]["ann"]["day"]
        await w.g.anew("ann")       # deleted and made again
        assert not w.g.doc["bots"]["ann"]["recent"]
    world(test, tmp_path, entrants=THREE, per_day=40)


def test_a_new_version_that_begins_with_a_draw(tmp_path):
    """Its first game that counts is the one that places it again; the update itself is noted at once."""
    async def test(w):
        g = w.g
        await until(w, 24)
        for x in list(g.doc["queue"]):
            del g.doc["queue"][x]
        r = g.doc["bots"]["ann"]
        assert r["placed"] and len(r["stretches"]) == 1
        await w.version("ann", 2)
        w.late[0] += DAY
        while not (job := await w.claim()) or "ann" not in [x["bot"] for x in job["seats"].values()]:
            if job:
                await w.play(job, winner=None)
            await g.tick()
            w.late[0] += 3600
        need, rd = r["need"], r["rd"]
        await w.play(job, winner=None)
        r = g.doc["bots"]["ann"]
        assert r["fresh"] and len(r["updates"]) == 1 and r["placed"] and (r["need"], r["rd"], len(r["stretches"])) == (need, rd, 1)
        while g.doc["bots"]["ann"].get("fresh"):
            await until(w, 1)
        r = g.doc["bots"]["ann"]
        assert not r["placed"] and r["need"] == r["played"] + 5 and len(r["stretches"]) == 2 and r["stretches"][-1]["spread"] == R.AGAIN_SPREAD and len(r["updates"]) == 1 and r["rd"] > rd
    world(test, tmp_path, entrants=THREE, per_day=40, settled_day=0)


def season(draws, half=1):
    """A stored league as the code that counted draws wrote it. half: what each game counted for."""
    def bot(who, r, n, drawn):
        return {**L.row(who, r), "games": n, "played": n, "placed": True, "league": "C League", "history": [[JAN + i, 900, 300, i + 1] for i in range(n)], "stretches": [{"node": f"{who}#0", "games": n * half, "spread": 30.0}],
                "recent": [{"id": 9, "at": JAN + n - 1 - i, "winner": None, "rated": [[900, 950], None]} for i in range(drawn)], "changes": [{"label": "v1", "at": JAN, "to": JAN, "start": None, "end": [900, 300]}]}
    a, b = bot("a", 800, 8 + draws, draws), bot("b", 900, 5 + draws, draws)
    a["against"], b["against"], greedy = {"b": [5, draws, 0], L.ANCHOR: [2, 0, 1]}, {"a": [0, draws, 5]}, L.row(L.ANCHOR)
    greedy.update(games=3, played=3, against={"a": [1, 0, 2]})
    return {"greedy": L.FIXED, "leagues": [{"name": "C League", "line": None}], "bots": {"a": a, "b": b, L.ANCHOR: greedy}, "games": copy.deepcopy(a["recent"]),
            "results": [["a#0", "b#0", [5 * half, draws * half, 0]], ["a#0", L.ANCHOR, [2 * half, 0, half]]]}


def test_past_draws_come_out():
    for half in (1, 0.5):
        old, never = season(2, half), season(0, half)
        kept = copy.deepcopy(old)
        new = L.undrawn(old)
        L.refit(never["bots"], {(a, b): x for a, b, x in never["results"]})
        assert old == kept and L.undrawn(new) is new and L.undrawn(json.loads(json.dumps(new))) == new      # doing it again, here or on another relay, changes nothing
        for w, r in new["bots"].items():
            want = never["bots"][w]
            assert all(abs(r[k] - want[k]) < 0.1 for k in ("r", "rd")) and (r["games"], r["played"], len(r["history"])) == (want["games"], want["played"], len(want["history"]) if w != L.ANCHOR else 0)
            assert [s["games"] for s in r["stretches"]] == [s["games"] for s in want["stretches"]]
        a, b = new["bots"]["a"], new["bots"]["b"]
        assert new["bots"][L.ANCHOR]["r"] == L.FIXED and a["against"]["b"] == [5, 2, 0] and a["placed"] and a["changes"][0]["end"] == list(L.shown(a))
        assert not b["placed"] and b["league"] is None and b["changes"][0]["end"] is None       # five games aren't six
        assert new["games"][0]["rated"] == a["recent"][0]["rated"] == [[900, 900], None]


def test_a_file_that_cannot_be_put_right_is_left_alone(tmp_path):
    logs, bad = [], season(1)
    bad["bots"]["b"]["stretches"] = []       # a result of a stretch that nobody has
    kept = copy.deepcopy(bad)
    assert L.tidy(bad, L.undrawn, logs.append) is bad and bad == kept and "stay as they are" in logs[0]
    got = L.fit({"x": (800, 0), "y": (800, 350.0)}, [], {("x", "y"): [1, 9, 2]})
    assert got == L.fit({"x": (800, 0), "y": (800, 350.0)}, [], {("x", "y"): [1, 0, 2]})      # and its draws say nothing anyway


def test_draws_of_a_bot_from_home(tmp_path, monkeypatch):
    async def test(w):
        ann, n = w.ids["ann-bot"], L.PLACEMENT
        await w.ask()
        await w.games("d")
        assert w.row() is None and w.P.rating(w.P.bot(ann))["games"] == 0 and w.P.today(ann) == 2
        await w.games("wlwlwwl"[:n - 1])
        x = copy.deepcopy(w.row())
        await w.games("d")
        assert {k: v for k, v in w.row().items() if k != "looked"} == {k: v for k, v in x.items() if k != "looked"} and w.P.rating(w.P.bot(ann))["rating"] is None
        await w.games("w")
        x, r = copy.deepcopy(w.row()), w.P.doc["bots"][ann]
        points = len(r["history"])
        await w.games("d")
        assert w.row()["games"] == n and (w.row()["r"], w.row()["rd"], w.row()["results"], w.row()["times"]) == (x["r"], x["rd"], x["results"], x["times"]) and len(r["history"]) == points
        now = r["recent"][0]["rated"]
        assert r["recent"][0]["winner"] is None and [a for a in now if a] and all(a is None or a[0] == a[1] for a in now) and sum(v["n"][1] for v in r["tally"]["versions"].values()) == 3
        # A new version that begins with a draw: the next game is its first.
        await w.P._count_rated(ann, GREEDY, 1, True, True, update=True)
        assert w.row()["fresh"] == "update" and len(w.row()["updates"]) == 1 and len(w.row()["stretches"]) == 1
        await w.P._count_rated(ann, GREEDY, 1, False, True)
        await w.P._count_rated(ann, GREEDY, 0, False, True)
        x = w.row()
        assert "fresh" not in x and len(x["updates"]) == 1 and len(x["stretches"]) == 2 and x["stretches"][-1]["spread"] == R.AGAIN_SPREAD and x["again"] == n + L.PLACEMENT
    rated(test, tmp_path, monkeypatch)


def test_past_draws_of_a_bot_from_home(tmp_path, monkeypatch):
    async def test(w):
        ann = w.ids["ann-bot"]
        await w.ask()
        await w.games("wlwlwwl")
        want = copy.deepcopy(w.row())
        r, x = w.P.doc["bots"][ann], w.row()
        x["results"] = [[a, b, [n[0], n[1] + (i == 0) * 2, n[2]]] for i, (a, b, n) in enumerate(x["results"])]      # as if two more had been drawn, and counted
        x["games"] += 2
        x["stretches"][0]["games"] += 2
        x.update(r=x["r"] + 40, rd=x["rd"] - 20)
        await w.P._save()
        w.P.load()
        assert w.row()["anchors"] is None
        await w.P._moved()
        x = w.row()
        assert (x["games"], x["results"], x["stretches"]) == (want["games"], want["results"], want["stretches"]) and abs(x["r"] - want["r"]) < 0.1 and abs(x["rd"] - want["rd"]) < 0.1
        assert PR.Practice._undrawn(w.P.doc) is w.P.doc
    rated(test, tmp_path, monkeypatch)
