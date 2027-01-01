"""The League page's feed (server/league_live.py): what is in it, and that nothing is that its viewer may not see."""
import gzip, json
from types import SimpleNamespace

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from test_bot_api import ADMIN
from test_league import entrant, FOUR, KEY, world
from test_practice import pytestmark, rated  # noqa: F401
import app as appmod
import league as G
import league_live


class Nobody:
    """Practice games, all off."""
    rating_on = rating_trial = False
    public_on = True
    doc = {"sets": {}, "bots": {}}
    bots = SimpleNamespace(bots={}, of=lambda uid: [], all=None)
    ours = staticmethod(lambda: [])
    rates = staticmethod(lambda uid: False)

    def __init__(self):
        async def all_():
            pass
        self.bots.all = all_

    @staticmethod
    def _shown(rating, pm, games, placement=None):
        return {"rating": rating, "pm": pm, "games": games, "placement": placement, "provisional": False}


def turn(day=3, owner=1):
    return {"countries": {"1": "os", "2": "bm"}, "start": {"day": day, "width": 2, "height": 2, "terrain": [1, 1, 34, 1], "buildings": [[0, 1, {"owner": owner}]], "units": {}}}


async def asked(live, test, uid=None):
    """test(get): get(path, uid, key) -> (status, the answer)."""
    site = web.Application()
    who = {"uid": uid}
    league_live.routes(site, live, worker_token=ADMIN, session=lambda r: who["uid"] and {"id": who["uid"]})
    async with TestClient(TestServer(site)) as c:
        async def get(path="live", uid=None, key=None):
            who["uid"] = uid
            r = await c.get(f"/league/api/{path}.json", headers={"Authorization": f"Bearer {key}"} if key else {})
            assert r.headers["Cache-Control"] == "no-store"
            return r.status, await r.json()
        await test(get)


def league(test, tmp_path, **more):
    async def go(w):
        w.live = league_live.Live(w.p, w.g, Nobody(), appmod.LIBAW_WEB, clock=w.clock)
        await asked(w.live, lambda get: test(w, get))
    world(go, tmp_path, **more)


def test_a_league_game_from_waiting_to_its_result(tmp_path):
    async def test(w, get):
        await w.g.tick()
        status, d = await get()
        assert status == 200 and (await get("open")) == (200, {"open": True})
        assert d["playing"] == d["games"] == [] and 0 < len(d["next"]) <= league_live.NEXT and {x["name"] for x in d["rows"]} == {"Greedy", "Ann", "Bob", "Cat"}
        assert [x["name"] for x in d["closed"]] == ["B League", "A League", "S League"] and d["leagues"] and d["mine"] is False
        assert [x["name"] for x in d["rows"] if x.get("fixed")] == ["Greedy"]
        job = await w.claim()
        assert not (await get())[1]["playing"]     # the same answer for a few seconds
        w.late[0] += league_live.FRESH_S
        g = (await get())[1]["playing"][0]
        assert g["day"] is None and g["href"] is None and g["board"].startswith("data:image/png;base64,") and [s["name"] for s in g["seats"]] == [x["title"] for x in job["seats"].values()]
        start = g["board"]
        path, body = f"/work/progress?id={job['id']}&attempt=1", gzip.compress(json.dumps({"turns": [turn(1), turn(3)], "meta": {"secret": "x"}}).encode())
        assert (await w.call("POST", path, data=body))[0] == 401
        assert (await w.call("POST", path, data=b"x", key=KEY))[0] == 409
        assert (await w.call("POST", path, data=body, key=KEY))[0] == 200
        assert (await w.call("POST", "/work/progress?id=999&attempt=1", data=body, key=KEY))[0] == 409
        w.late[0] += league_live.FRESH_S
        g = (await get())[1]["playing"][0]
        assert g["day"] == 3 and g["board"] != start and f"{job['id']}-1" in g["href"]
        status, doc = await w.call("GET", f"/api/game/{job['id']}-1/replay.json")
        assert status == 200 and doc["meta"]["live"] and doc["meta"]["day"] == 3 and "secret" not in json.dumps(doc) and [p["name"] for p in doc["meta"]["players"]] == [s["name"] for s in g["seats"]]
        assert g["scene"]["w"] == 2 and g["scene"]["t"] == [1, 1, 34, 1] and [c for _, c in g["scene"]["o"]] == ["os"]
        await w.play(job, 1)
        assert (await w.call("GET", f"/api/game/{job['id']}-1/replay.json"))[0] == 410      # the runner sent no replay
        assert (await w.call("POST", path, data=body, key=KEY))[0] == 409
        w.late[0] += league_live.FRESH_S
        d = (await get())[1]
        assert not d["playing"] and d["games"][0]["winner"] == 1 and "before" not in d["games"][0]["seats"][0] and not w.live.turns
        for _ in range(12):     # until somebody is placed: a game then says what it did to the rating
            while job := await w.claim():
                await w.play(job, 1)
            w.late[0] += 86400
            await w.g.tick()
        d = (await get())[1]
        seats = [s for g in d["games"] for s in g["seats"] if "before" in s]
        assert seats and all(type(s["before"]) is type(s["after"]) is int for s in seats) and len(d["games"]) <= league_live.GAMES
    league(test, tmp_path)


def test_who_follows_a_void_game_is_told_it_is_over(tmp_path):
    async def test(w, get):
        await w.g.tick()
        job = await w.claim()
        body, page = json.dumps({"turns": [turn()]}).encode(), f"/api/game/{job['id']}-1/replay.json"
        assert (await w.call("POST", f"/work/progress?id={job['id']}&attempt=1", data=body, key=KEY))[0] == 200
        assert (await w.call("POST", f"/work/file?id={job['id']}&attempt=1&name=replay.json", data=body, key=KEY))[0] == 200      # the runner sends what there is
        assert (await w.play(job, None, status="void"))[0] == 200
        assert (await w.call("GET", page))[0] == 410
    league(test, tmp_path)


def test_the_arenas_game_only_of_bots_that_may_be_named(tmp_path):
    def board(seats=(("house", None), ("open", None)), ex=None, **more):
        return {"game": 5, "turn": 9, "day": 4, **turn(4), "start": {**turn(4)["start"], "players": [{"id": i + 1, "co": "Andy"} for i in range(len(seats))]},
                "exhibition": {"map": "Field", "seats": {str(i + 1): {"bot": b, "registry": r, "name": f"Bot{i}", "engine": ["search AI", "greedy AI"][i % 2]} for i, (b, r) in enumerate(seats)}, **(ex or {})}, **more}

    async def test(w, get):
        now = []
        w.live.arena = lambda: now[0]
        for b, at, shown in ((board(), 0, True), (board((("hosted", "search-ai"), ("open", None))), 0, True), (board((("hosted", "someone"), ("open", None))), 0, False), (board((("hosted", None), ("open", None))), 0, False),
                             (board((("house", None),) * 4), 0, False), (board(ex={"playtest": {"id": "x"}}), 0, False), (board(over=True), 0, False), (board(), league_live.ARENA_OLD_S + 1, False), ({"none": True}, 0, False), ({}, 0, False), (board(start=None), 0, False)):
            now[:] = [(b, w.clock() - at)]
            w.late[0] += league_live.FRESH_S
            now[:] = [(b, w.clock() - at)]
            a = (await get())[1]["arena"]
            assert bool(a) is shown, (b, at)
            if a:
                assert (a["day"], a["href"], a["map"]) == (4, "/arena", "Field") and [(s["name"], s["engine"]) for s in a["seats"]] == [("Bot0", "FlakBot 53"), ("Bot1", "Greedy")] and a["board"].startswith("data:image/png") and a["scene"]["turn"] == 9
    league(test, tmp_path)


def test_the_arenas_bots_have_the_leagues_names():
    kind = lambda engine, bot="open", registry=None: league_live.kind_of({"bot": bot, "registry": registry, "engine": engine})
    assert [kind(x) for x in ("search AI", "learned AI", "greedy AI", "JakeMan \u00b7 DefendPeace port", "Commander Wars AI \u00b7 port", "Counterpoint \u00b7 CW port")] == ["FlakBot 53", "FlakBot 13", "Greedy", "JakeMan", "Commander Wars Normal", "Counterpoint"]
    assert kind("verified", "hosted", "search-ai") == "FlakBot 53" and kind("another AI") == "another AI"


def test_a_bot_that_is_held_or_leaves_while_it_plays_isnt_shown(tmp_path):
    async def test(w, get):
        await w.g.tick()
        job = await w.claim()
        path, page = f"/work/progress?id={job['id']}&attempt=1", f"/api/game/{job['id']}-1/replay.json"
        body = json.dumps({"turns": [{**turn(), "names": {"1": "a path", "2": "x"}}]}).encode()
        assert (await w.call("POST", path, data=body, key=KEY))[0] == 200
        names = {x["title"] for x in job["seats"].values()}
        assert set((await w.call("GET", page))[1]["turns"][0]["names"].values()) == names      # ours, whatever the runner calls them
        gone = next(x["bot"] for x in job["seats"].values() if x["bot"] != "greedy")
        w.g.doc["config"]["entrants"] = [e for e in w.g.config["entrants"] if e["id"] != gone]
        assert (await w.call("POST", path, data=body, key=KEY))[0] == 409 and (await w.call("GET", page))[0] == 410
        assert not (await get())[1]["playing"]
    league(test, tmp_path)


def test_a_league_that_isnt_open_shows_nothing(tmp_path):
    for on in ("0", "trial"):
        async def test(w, get):
            await w.g.tick()
            for path in ("live", "open"):
                for uid, key in ((None, None), ("77", None), (None, ADMIN)):
                    assert (await get(path, uid, key))[0] == 404
            if on == "trial" and (job := await w.claim()):
                assert (await w.call("POST", f"/work/progress?id={job['id']}&attempt=1", data=json.dumps({"turns": [turn()]}).encode(), key=KEY))[0] == 409
                assert not w.live.turns and not list(tmp_path.rglob("live.json*"))
        league(test, tmp_path / on, on=on)


def test_held_bots_and_rehearsals_are_never_in_it(tmp_path):
    async def test(w, get):
        held = {**entrant("secret-bot", "sealed"), "bot": "x"}
        async def ready():
            return True
        w.g.signup = SimpleNamespace(entrants=lambda held=False, h=held: [h] if held else [], ready=ready, under_way=lambda: 0, tests_left=lambda: 0, public=lambda i: None, unlisted=lambda name: None)
        w.g.doc["config"].update(entrants=G.clean_entrants([FOUR[0], FOUR[1]]), per_day=0)
        await w.g.rehearse("secret-bot")
        job = await w.claim()
        assert job["id"] > G.REHEARSAL
        assert (await w.call("POST", f"/work/progress?id={job['id']}&attempt=1", data=json.dumps({"turns": [turn()]}).encode(), key=KEY))[0] == 409
        d = (await get())[1]
        assert "secret" not in json.dumps(d).lower() and d["playing"] == d["next"] == []
        # Nor is a game in the league's own queue with a bot that isn't in its list.
        w.g.doc["queue"]["5"] = {"id": 5, "attempt": 1, "who": ["secret-bot", "ann"], "state": "claimed", "map": {"id": 7, "v": None, "name": "Field"}, "seats": [{"co": "Andy", "kind": "sealed"}, {"co": "Andy", "kind": "open"}], "since": 0, "season": "2027-01", "at": 0, "round": 1}
        w.late[0] += league_live.FRESH_S
        d = (await get())[1]
        assert "secret" not in json.dumps(d).lower() and not d["playing"]
    league(test, tmp_path)


def hide_in(w, n, bot="secret-bot"):
    w.g.doc["queue"][str(n)] = {"id": n, "attempt": 1, "who": [bot, "ann"], "state": "claimed", "map": {"id": 7, "v": None, "name": "Field"}, "seats": [{"co": "Andy", "kind": "sealed"}, {"co": "Andy", "kind": "open"}], "since": 0, "season": "2027-01", "round": None}
    w.g.days[f"{n}-1"] = 9


def test_the_featured_game_is_one_that_everyone_sees(tmp_path):
    async def test(w, get):
        async def look(**who):
            w.late[0] += league_live.FRESH_S
            return (await get(**who))[1]
        await w.g.tick()
        assert "featured" not in await look()       # off unless ARENA_RATED=1
        w.live.arena_rated = True
        job = await w.claim()
        assert (await look())["featured"] is None       # nothing to watch before its first turn
        assert (await w.call("POST", f"/work/progress?id={job['id']}&attempt=1", data=json.dumps({"turns": [turn()]}).encode(), key=KEY))[0] == 200
        before = await look()
        assert before["featured"] == before["playing"][0]["key"]
        # A hidden bot's game, which nobody may know of, changes nothing in the answer, and never takes the place of the game that ends.
        hide_in(w, 900)
        bare = lambda d: {k: v for k, v in d.items() if k != "at"}
        assert bare(await look()) == bare(before)
        assert (await look(key=ADMIN))["featured"] == before["featured"]
        del w.g.doc["queue"][str(job["id"])]
        after = await look()
        assert after["featured"] is None and after["playing"] == [] and "secret" not in json.dumps(after)
        assert (await look(key=ADMIN))["featured"] is None
    league(test, tmp_path)


def test_which_game_is_featured(tmp_path):
    live = league_live.Live(SimpleNamespace(), SimpleNamespace(), Nobody(), appmod.LIBAW_WEB, arena_rated=True)
    row = lambda key, kind, rating, provisional=False: {"key": key, "kind": kind, "rating": rating, "provisional": provisional}
    rows = [row("a", "open", 1000), row("b", "sealed", 1100), row("c", "open", 800), row("new", "sealed", None), row("out", "own", 1600)]
    rating = {r["key"]: r["rating"] for r in rows}
    game = lambda key, x, y, href="/replay": {"key": key, "href": href, "seats": [{"key": k, "rating": rating[k]} for k in (x, y)]}
    pick = lambda *games: live.feature({"rows": rows, "playing": list(games)})
    far, near, first, outside = game("1", "b", "c"), game("2", "a", "b"), game("3", "new", "c"), game("4", "out", "c")
    assert pick(far) == "1" and pick(outside, far) == "1"       # never away from a game that goes on
    assert pick(near, outside, first) == "4" and pick() is None
    assert pick(far, near) == "2" and pick() is None and pick(far, near, first) == "3" and pick() is None
    assert pick(game("z", "a", "b"), game("y", "b", "a")) == "y" and pick({**outside, "href": None}) is None


def home(test, tmp_path, monkeypatch, **more):
    async def go(w):
        off = SimpleNamespace(public_on=False, games_on=False, doc={"queue": {}, "games": [], "leagues": [], "seasons": [], "season": None}, config=G.CONFIG, days={})
        w.live = league_live.Live(w.p, off, w.P, appmod.LIBAW_WEB, clock=w.P.clock)
        await asked(w.live, lambda get: test(w, get))
    rated(go, tmp_path, monkeypatch, **more)


def test_rated_practice_games_and_no_other_playtest(tmp_path, monkeypatch):
    async def test(w, get):
        await w.change("practice", "bob-bot", None, on=True, account={"id": "88", "login": "bob"})      # without a rating
        await w.ask()
        await w.go()
        while not (job := await w.claim()) or w.ids["ann-bot"] not in w.p.get(job["id"])["ladder"]["who"]:
            assert job, w.logs
        w.late[0] += league_live.FRESH_S
        status, d = await get()
        assert status == 200 and len(d["playing"]) == 1 and "ann-bot" in [s["name"] for s in d["playing"][0]["seats"]] and "bob-bot" not in json.dumps(d)
        assert d["playing"][0]["day"] is None and d["playing"][0]["href"] is None and d["season"] is None and d["leagues"] == d["closed"] == []
        rec = w.p.get(job["id"])
        ok, why = await w.p.progress(rec["id"], job["n"], gzip.compress(json.dumps({"turns": [turn(4)], "meta": {}}).encode()))
        assert ok, why
        w.late[0] += league_live.FRESH_S
        g = (await get())[1]["playing"][0]
        assert g["day"] == 4 and rec["id"] in g["href"] and set(w.live.turns) == {(rec["id"], job["n"])}
        assert (await get(uid="77"))[1]["mine"] is True and (await get(uid="99"))[1]["mine"] is False and (await get())[1]["mine"] is False
        rec["ladder"].pop("rated")      # a set that counts for nothing
        w.late[0] += league_live.FRESH_S
        assert not (await get())[1]["playing"]
    home(test, tmp_path, monkeypatch)


def test_results_say_what_they_did_to_the_rating(tmp_path, monkeypatch):
    async def test(w, get):
        await w.ask()
        await w.games("wwlwww" + "w")
        w.late[0] += league_live.FRESH_S
        d = (await get())[1]
        me = [next(s for s in g["seats"] if s["name"] == "ann-bot") for g in d["games"]]
        assert len(me) == 7 and [("before" in s) for s in me].count(True) == 1 and next(s for s in me if "before" in s)["after"] == d["rows"][[x["name"] for x in d["rows"]].index("ann-bot")]["rating"]
        assert w.ids["ann-bot"] not in json.dumps(d) and '"77"' not in json.dumps(d)
        await w.change("hide", "ann-bot", "test")
        w.late[0] += league_live.FRESH_S
        assert "ann-bot" not in json.dumps((await get())[1])
    home(test, tmp_path, monkeypatch)


def test_a_trials_answer_is_its_testers_own(tmp_path, monkeypatch):
    async def test(w, get):
        await w.change("hide", "ann-bot", "test")
        await w.ask(hidden_ok=True)
        await w.go()
        assert await w.claim()
        for path in ("live", "open"):
            assert (await get(path, "77"))[0] == (await get(path, "66"))[0] == 200
            assert (await get(path))[0] == (await get(path, "88"))[0] == 404        # right after a tester's
        assert "ann-bot" in json.dumps((await get(uid="77"))[1]) and "ann-bot" not in json.dumps((await get(uid="66"))[1]) and not (await get(uid="66"))[1]["playing"]
    home(test, tmp_path, monkeypatch, provisional="trial", testers=["77", "66"])
