import asyncio, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import app as appmod  # noqa: E402
import tournament as tm  # noqa: E402

from aiohttp import web  # noqa: E402
from aiohttp.test_utils import TestClient, TestServer  # noqa: E402

EXAMPLE = json.loads((Path(__file__).resolve().parent.parent / "docs/tournament-example.json").read_text())


def setup(tmp_path, fetch=None, key="k"):
    store = appmod.LocalStore(tmp_path)
    store.write("tournaments/ex.json", json.dumps(EXAMPLE))
    t = [1_800_000_000.0]
    tour = tm.Tournaments(store, fetch=fetch, key=key, clock=lambda: t[0])
    return store, tour, t


TIERS = [{"tier": "T1"}, {"tier": "T2"}, {"tier": "T3"}, {"tier": "T4", "fill": True}]


def check(n, max_games=4):
    names = [f"p{i}" for i in range(n)]
    games = tm.make_schedule({"players": names, "tiers": TIERS, "max_games": max_games})
    pairs = [frozenset(g["players"]) for g in games]
    assert len(set(pairs)) == len(pairs)                       # one game per pairing
    for p in names:
        mine = [g for g in games if p in g["players"]]
        assert len(mine) <= max_games
        assert {"T1", "T2", "T3"} <= {g["tier"] for g in mine}  # at least one of each required tier
        firsts = sum(g["first"] == p for g in mine)
        assert abs(2 * firsts - len(mine)) <= 1                # first in half their games
    return games, names


def test_scheduler_constraints():
    g4, _ = check(4)
    assert len(g4) == 6                                        # everyone plays everyone: 3 games each
    g5, names = check(5)
    assert len(g5) == 10                                       # a full round robin, 4 games each
    assert all(sum(g["first"] == p for g in g5) == 2 for p in names)
    g6, names = check(6)
    assert len(g6) == 12                                       # 4 each, every player skips one opponent
    for p in names:
        mine = [g for g in g6 if p in g["players"]]
        assert sorted(g["tier"] for g in mine) == ["T1", "T2", "T3", "T4"]
        assert sum(g["first"] == p for g in mine) == 2
    for n in (7, 8):
        check(n)
    assert tm.make_schedule({"players": ["a", "b"], "tiers": TIERS}) == []   # can't give each a T1, T2 and T3


def test_example_and_toggle():
    games = tm.schedule(EXAMPLE)
    assert len(games) == 10
    out = {**EXAMPLE, "players": [p if not isinstance(p, dict) or p["name"] != "player-four" else {**p, "playing": False}
                                  for p in EXAMPLE["players"]]}
    games = tm.schedule(out)
    assert len(games) == 6 and not any("player-four" in g["players"] for g in games)


def test_standings_tiebreak():
    ps = tm.players_of(EXAMPLE)
    games = tm.schedule(EXAMPLE)
    def win(a, b, w, days):
        g = next(g for g in games if set(g["players"]) == {a, b})
        g.update(winner=w, days=days, status="finished")
    win("player-one", "player-two", "player-one", 12)
    win("player-one", "player-four", "player-four", 10)
    win("player-three", "player-two", "player-three", 9)
    rows = {r["name"]: r for r in tm.standings(ps, games)}
    assert rows["player-one"]["wins"] == 1 and rows["player-one"]["losses"] == 1 and rows["player-one"]["left"] == 2
    order = [r["name"] for r in tm.standings(ps, games)]
    # Three on one win: player-four beat player-one (head-to-head); then fewest days in wins (9 < 12).
    assert order[:3] == ["player-four", "player-three", "player-one"]
    # Head-to-head beats days.
    games[:] = tm.schedule(EXAMPLE)
    win("player-one", "player-two", "player-two", 30)
    win("player-one", "player-three", "player-one", 5)
    order = [r["name"] for r in tm.standings(ps, games)]
    assert order[:2] == ["player-two", "player-one"]


def rec(listed, players=(("11", "player-one", 1), ("22", "player-two", 2)), actions=None):
    return {"gameState": {"players": [{"players_id": pid, "users_username": n, "co_name": "Andy", "players_order": o} for pid, n, o in players]},
            "daySelector": [f"{d}_{p}" for d, p in listed], "actions": actions or []}


def test_poll_with_fake_awbw(tmp_path):
    calls = []
    script = []
    async def fetch(payload):
        calls.append(payload)
        return script.pop(0)
    store, tour, t = setup(tmp_path, fetch)
    assert tour.set_game("ex", {"players": ["player-two", "player-one"], "awbw": "https://awbw.amarriner.com/game.php?games_id=1234567"})[0] == 200
    async def go():
        script.append(rec([(1, 11), (1, 22), (2, 11)]))
        assert await tour.poll_once() == 1
        assert calls[-1]["turn"] == 0 and calls[-1]["gameId"] == 1234567
        g = next(g for g in tour.doc("ex")["games"] if g.get("awbw"))
        assert g["status"] == "in_progress" and g["day"] == 2 and g["replay_url"] == "/spectate?awbw=1234567"
        assert await tour.poll_once() == 0            # not due: at most one request every 10 minutes
        t[0] += tm.POLL_VIEWED
        script.append({"actions": [{"action": "Resign", "GameOver": {"winners": [22], "day": 2}}]})
        assert await tour.poll_once() == 1
        assert calls[-1] == {"gameId": 1234567, "turn": 2, "turnDay": 2, "turnPId": 11, "initial": False}
        d = tour.doc("ex")
        g = next(g for g in d["games"] if g.get("awbw"))
        assert g["status"] == "finished" and g["winner"] == "player-two" and g["days"] == 2
        assert d["standings"][0]["name"] == "player-two"
        t[0] += 10 * tm.POLL_IDLE
        assert await tour.poll_once() == 0            # finished: never asked again
        # Kept across restarts.
        again = tm.Tournaments(store, fetch=fetch)
        assert next(g for g in again.doc("ex")["games"] if g.get("awbw"))["winner"] == "player-two"
    asyncio.run(go())


def test_poll_idle_is_slower_and_429_cools_off(tmp_path):
    mode = {"429": False}
    async def fetch(payload):
        if mode["429"]:
            raise tm.RateLimited()
        return rec([(1, 11), (1, 22)])
    store, tour, t = setup(tmp_path, fetch)
    tour.set_game("ex", {"players": ["player-one", "player-two"], "awbw": 7654321})
    async def go():
        assert await tour.poll_once() == 1            # never checked: due
        t[0] += tm.POLL_VIEWED
        assert await tour.poll_once() == 0            # nobody viewing: POLL_IDLE between requests
        t[0] += tm.POLL_IDLE - tm.POLL_VIEWED
        assert await tour.poll_once() == 1
        tour.doc("ex")                                # a viewer
        t[0] += tm.POLL_VIEWED
        mode["429"] = True
        assert await tour.poll_once() == 1
        t[0] += tm.POLL_VIEWED
        assert await tour.poll_once() == 0            # cooling off after the 429
        t[0] += tm.COOL_OFF
        tour.doc("ex")
        assert await tour.poll_once() == 1
    asyncio.run(go())


def test_one_turn_game_over_from_first_request(tmp_path):
    async def fetch(payload):
        return rec([(1, 11)], actions=[{"action": "Resign", "GameOver": {"winners": [11], "day": 1}}])
    store, tour, t = setup(tmp_path, fetch)
    tour.set_game("ex", {"players": ["player-one", "player-two"], "awbw": 1111111})
    asyncio.run(tour.poll_once())
    g = next(g for g in tour.doc("ex")["games"] if g.get("awbw"))
    assert g["winner"] == "player-one"


def test_routes_and_key(tmp_path):
    store, tour, t = setup(tmp_path)
    async def go():
        a = web.Application()
        tm.routes(a, tour)
        async with TestClient(TestServer(a)) as c:
            r = await c.get("/tournament/ex.json")
            d = await r.json()
            assert r.status == 200 and len(d["games"]) == 10 and d["tiebreak"]
            assert d["co_tiers"]["T0"][0] == "Colin"
            assert (await c.get("/tournament/nope.json")).status == 404
            body = {"players": ["player-one", "player-two"], "awbw": 1234567}
            assert (await c.post("/tournament/ex/game", json=body)).status == 401
            assert (await c.post("/tournament/ex/game", json=body, headers={"Authorization": "Bearer x"})).status == 401
            r = await c.post("/tournament/ex/game", json=body, headers={"Authorization": "Bearer k"})
            assert r.status == 200
            bad = {**body, "players": ["player-one", "nobody"]}
            assert (await c.post("/tournament/ex/game", json=bad, headers={"Authorization": "Bearer k"})).status == 404
            r = await c.post("/tournament/ex/game", json={**body, "winner": "PLAYER-TWO"}, headers={"Authorization": "Bearer k"})
            assert (await r.json())["game"]["winner"] == "player-two"
            assert tour.state("ex").get("locked")             # a game has begun: the schedule is locked
            r = await c.post("/tournament/ex/game", json={**body, "awbw": None}, headers={"Authorization": "Bearer k"})
            assert (await r.json())["game"] == {}
            assert not tour.state("ex").get("locked")         # nothing begun: unlocked again
            assert (await c.get("/tournament/key-check", headers={"Authorization": "Bearer k"})).status == 200
    asyncio.run(go())


def test_no_key_means_no_operator_api(tmp_path):
    store, tour, t = setup(tmp_path, key=None)
    async def go():
        a = web.Application()
        tm.routes(a, tour)
        async with TestClient(TestServer(a)) as c:
            assert (await c.post("/tournament/ex/game", json={})).status == 404
    asyncio.run(go())


def test_passwords_operator_only_and_creator(tmp_path):
    store, tour, t = setup(tmp_path)
    async def go():
        a = web.Application()
        tm.routes(a, tour)
        async with TestClient(TestServer(a)) as c:
            assert (await c.get("/tournament/ex/secrets.json")).status == 401
            r = await c.get("/tournament/ex/secrets.json", headers={"Authorization": "Bearer k"})
            pw = (await r.json())["passwords"]
            assert len(pw) == 10 and all(len(v) == 8 for v in pw.values())
            r = await c.get("/tournament/ex/secrets.json", headers={"Authorization": "Bearer k"})
            assert (await r.json())["passwords"] == pw              # made once, kept
            text = await (await c.get("/tournament/ex.json")).text()
            assert not any(v in text for v in pw.values())          # never in the public doc
            d = json.loads(text)
            g = d["games"][0]
            assert g["creator"] == g["first"]
            other = [p for p in g["players"] if p != g["first"]][0]
            r = await c.post("/tournament/ex/game", json={"players": g["players"], "creator": other}, headers={"Authorization": "Bearer k"})
            assert r.status == 200 and not tour.state("ex").get("locked")   # a creator alone doesn't lock
            d = await (await c.get("/tournament/ex.json")).json()
            assert next(x for x in d["games"] if x["key"] == g["key"])["creator"] == other
    asyncio.run(go())


def test_cancelled_games_and_dropped_player(tmp_path):
    store, tour, t = setup(tmp_path)
    g = tour.doc("ex")["games"][0]
    assert tour.set_game("ex", {"players": g["players"], "cancelled": True})[0] == 200
    d = tour.doc("ex")
    assert next(x for x in d["games"] if x["key"] == g["key"])["status"] == "cancelled"
    rows = {r["name"]: r for r in d["standings"]}
    assert all(rows[p]["left"] == 3 for p in g["players"])     # 4 games, one cancelled: not counted
    # A player who drops out: their games are cancelled, the rest of the schedule stays as it was.
    before = [x["key"] for x in d["games"]]
    out = {**EXAMPLE, "players": [p if not isinstance(p, dict) or p["name"] != "player-four" else {**p, "dropped": True}
                                  for p in EXAMPLE["players"]]}
    store.write("tournaments/ex.json", json.dumps(out))
    t[0] += tm.DEF_TTL + 1
    d = tour.doc("ex")
    assert [x["key"] for x in d["games"]] == before
    assert all(x["status"] == "cancelled" for x in d["games"] if "player-four" in x["players"])
    assert {r["name"]: r for r in d["standings"]}["player-four"]["left"] == 0


def test_awbw_seat_overrides_planned_first(tmp_path):
    async def fetch(payload):
        return rec([(1, 22), (1, 11)], players=(("22", "player-two", 1), ("11", "player-one", 2)))
    store, tour, t = setup(tmp_path, fetch)
    tour.set_game("ex", {"players": ["player-one", "player-two"], "awbw": 2222222})
    asyncio.run(tour.poll_once())
    g = next(g for g in tour.doc("ex")["games"] if g.get("awbw"))
    assert g["actual_first"] == "player-two" and g["first"] in ("player-one", "player-two")


def test_tier_list_from_definition(tmp_path):
    store, tour, t = setup(tmp_path)
    hf = {**EXAMPLE, "rules": {**EXAMPLE["rules"], "tier_list": "hf"}}
    store.write("tournaments/hf.json", json.dumps(hf))
    d = tour.doc("hf")
    assert d["tier_list"] == "hf" and d["co_tiers"] is None        # no default High Funds list: "to come"
    store.write("tournaments/hf2.json", json.dumps({**hf, "co_tiers": {"T1": ["Hawke"], "T2": ["Max"]}}))
    assert tour.doc("hf2")["co_tiers"] == {"T1": ["Hawke"], "T2": ["Max"]}
    assert tour.doc("ex")["tier_list"] == "standard" and tour.doc("ex")["co_tiers"]["T1"][0] == "Hawke"


def test_five_players_three_tiers_one_repeat_each_and_fixed():
    names = ["player-a", "player-b", "player-c", "player-d", "player-e"]
    three = [{"tier": "T1"}, {"tier": "T2"}, {"tier": "T3"}]
    for fixed in ([], [{"players": ["player-a", "player-d"], "tier": "T2"}], [{"players": ["player-e", "player-b"], "tier": "T3"}]):
        games = tm.make_schedule({"players": names, "tiers": three, "max_games": 4, "fixed": fixed})
        assert len(games) == 10
        for p in names:
            mine = sorted(g["tier"] for g in games if p in g["players"])
            assert len(mine) == 4 and set(mine) == {"T1", "T2", "T3"}   # all three, so exactly one repeat
        for t in ("T1", "T2", "T3"):
            assert {p for g in games if g["tier"] == t for p in g["players"]} == set(names)   # each tier covers everyone
        for f in fixed:
            assert next(g for g in games if set(g["players"]) == set(f["players"]))["tier"] == f["tier"]
    # 4 players, 3 tiers: one of each.
    games = tm.make_schedule({"players": names[:4], "tiers": three})
    assert all(sorted(g["tier"] for g in games if p in g["players"]) == ["T1", "T2", "T3"] for p in names[:4])


def test_reschedule_keeps_begun_games_and_waiting(tmp_path):
    async def fetch(payload):
        return {"error": "no such game"}            # AWBW: no turns yet (nobody joined)
    store, tour, t = setup(tmp_path, fetch)
    four = {**EXAMPLE, "tiers": EXAMPLE["tiers"] + [{"tier": "T4", "fill": True, "map": {"id": 1, "name": "X"}}], "fixed": []}
    store.write("tournaments/ex.json", json.dumps(four))
    g = next(g for g in tour.doc("ex")["games"] if g["tier"] == "T2")
    tour.set_game("ex", {"players": g["players"], "awbw": 5550123})
    assert any(x["tier"] == "T4" for x in tour.state("ex")["locked"])
    asyncio.run(tour.poll_once())
    assert tour.doc("ex")["games"][[x["key"] for x in tour.doc("ex")["games"]].index(g["key"])]["status"] == "not_started"
    # The definition drops T4: a reschedule without pinning the begun game's tier may be refused; pinned, it goes through.
    three = {**EXAMPLE, "fixed": [{"players": g["players"], "tier": "T2"}]}
    store.write("tournaments/ex.json", json.dumps(three))
    status, out = tour.reschedule("ex")
    assert status == 200 and out["locked"] and not any(x["tier"] == "T4" for x in out["games"])
    d = tour.doc("ex")
    assert next(x for x in d["games"] if x["key"] == g["key"])["awbw"] == 5550123
    assert next(x for x in d["games"] if x["key"] == g["key"])["tier"] == "T2"
    # A week on, still no turns: not found.
    t[0] += tm.WAITING_FOR + tm.POLL_IDLE
    asyncio.run(tour.poll_once())
    assert next(x for x in tour.doc("ex")["games"] if x["key"] == g["key"])["status"] == "not_found"


def test_map_json_only_for_the_tournaments_maps(tmp_path):
    store, tour, t = setup(tmp_path)
    asked = []
    async def get_map(mid):
        asked.append(mid)
        return {"Name": "M", "Terrain Map": [[1, 2, 3], [4, 5, 6]], "Predeployed Units": []}   # 2 wide, 3 tall
    tour.get_map = get_map
    async def go():
        a = web.Application()
        tm.routes(a, tour)
        async with TestClient(TestServer(a)) as c:
            r = await c.get("/tournament/ex/map/128505.json")
            assert r.status == 200 and (await r.json())["rows"] == [[1, 4], [2, 5], [3, 6]]
            assert (await c.get("/tournament/ex/map/999.json")).status == 404   # not this tournament's
            assert asked == [128505]
    asyncio.run(go())


WAITING_HTML = (Path(__file__).resolve().parent / "fixtures/awbw-gameswait-waiting.html").read_text()
NO_REPLAY = {"err": True, "message": "Replay file does not exist for loading replay"}   # AWBW: waiting, or no such game
# The waiting page with its table but not this game (assumed shape for a started game or an unknown id).
NOT_LISTED_HTML = '<table><tr><td class=bordertitle align=left colspan=3><b>Games Waiting to Start</b> (0)</td></tr></table>'


def test_waiting_page_parse():
    assert tm.waiting_on_page(WAITING_HTML, 1234567) is True
    assert tm.waiting_on_page(WAITING_HTML, 123456) is False        # another game's anchor isn't this one
    assert tm.waiting_on_page(NOT_LISTED_HTML, 1234567) is False
    assert tm.waiting_on_page("<html>maintenance</html>", 1234567) is None
    assert tm.waiting_on_page(None, 1234567) is None


def waiting_setup(tmp_path, page):
    calls = []
    async def fetch(payload):
        calls.append(("replay", payload["gameId"]))
        return page["replay"]
    async def fetch_page(url):
        calls.append(("page", url))
        return page["html"]
    store = appmod.LocalStore(tmp_path)
    store.write("tournaments/ex.json", json.dumps(EXAMPLE))
    t = [1_800_000_000.0]
    tour = tm.Tournaments(store, fetch=fetch, key="k", clock=lambda: t[0], fetch_page=fetch_page)
    return store, tour, t, calls


def status_of(tour, gid):
    return next(g for g in tour.doc("ex")["games"] if g.get("awbw") == gid)["status"]


def test_waiting_game_creator_left_is_not_started(tmp_path):
    page = {"html": WAITING_HTML, "replay": NO_REPLAY}
    store, tour, t, calls = waiting_setup(tmp_path, page)
    tour.set_game("ex", {"players": ["player-one", "player-two"], "awbw": 1234567})
    t[0] += tm.WAITING_FOR * 2                           # long after the id was set: still waiting, not lost
    tour.doc("ex")
    assert asyncio.run(tour.poll_once()) == 1 and calls == [("page", tm.WAIT_PAGE.format(gid=1234567))]
    assert status_of(tour, 1234567) == "not_started"
    assert asyncio.run(tour.poll_once()) == 0            # one request a game per POLL_VIEWED
    t[0] += tm.POLL_VIEWED
    tour.doc("ex")
    asyncio.run(tour.poll_once())
    assert calls[-1][0] == "page" and status_of(tour, 1234567) == "not_started"
    # It starts: the page stops listing it, the next poll asks the replay API.
    page.update(html=NOT_LISTED_HTML, replay=rec([(1, 11), (1, 22)]))
    for _ in range(2):
        t[0] += tm.POLL_VIEWED
        tour.doc("ex")
        assert asyncio.run(tour.poll_once()) == 1
    assert [c[0] for c in calls[-2:]] == ["page", "replay"] and status_of(tour, 1234567) == "in_progress"


def test_mistyped_id_is_still_not_found(tmp_path):
    page = {"html": NOT_LISTED_HTML, "replay": NO_REPLAY}
    store, tour, t, calls = waiting_setup(tmp_path, page)
    tour.set_game("ex", {"players": ["player-one", "player-two"], "awbw": 9999999})
    asyncio.run(tour.poll_once())
    assert status_of(tour, 9999999) == "pending"         # not on the waiting page: started, or no such game
    t[0] += tm.POLL_VIEWED
    tour.doc("ex")
    asyncio.run(tour.poll_once())
    assert [c[0] for c in calls] == ["page", "replay"] and status_of(tour, 9999999) == "not_found"
    # A page that can't be read changes nothing.
    page["html"] = "<html>maintenance</html>"
    t[0] += tm.POLL_VIEWED
    tour.doc("ex")
    asyncio.run(tour.poll_once())
    assert calls[-1][0] == "page" and status_of(tour, 9999999) == "not_found"


def test_stale_instance_never_drops_ids(tmp_path):
    # Two relay instances on one store (a deploy's old revision still running): neither writes back a stale copy.
    async def fetch(payload):
        return NO_REPLAY
    store, a, t = setup(tmp_path, fetch)
    b = tm.Tournaments(store, fetch=fetch, key="k", clock=lambda: t[0])
    a.set_game("ex", {"players": ["player-one", "player-two"], "awbw": 1111111})
    b.doc("ex")                                          # b caches the state with one id
    a.set_game("ex", {"players": ["player-one", "player-three"], "awbw": 2222222})
    asyncio.run(b.poll_once())                           # b polls and saves
    b.set_game("ex", {"players": ["player-two", "player-three"], "awbw": 3333333})
    ids = {e["awbw"] for e in json.loads(store.read("tournament-state/ex.json"))["games"].values()}
    assert ids == {1111111, 2222222, 3333333}
    t[0] += tm.STATE_TTL + 1
    assert {g.get("awbw") for g in a.doc("ex")["games"]} >= {1111111, 2222222, 3333333}


def test_reschedule_keeps_ids_by_pairing_and_refuses_tier_moves(tmp_path):
    store, tour, t = setup(tmp_path)
    games = tour.doc("ex")["games"]
    for i, g in enumerate(games[:3]):
        tour.set_game("ex", {"players": g["players"], "awbw": 4000000 + i})
    ids = {g["key"]: 4000000 + i for i, g in enumerate(games[:3])}
    # Same definition: every id stays with its pairing.
    status, out = tour.reschedule("ex")
    assert status == 200 and "warnings" not in out
    assert {g["key"]: g.get("awbw") for g in tour.doc("ex")["games"] if g.get("awbw")} == ids
    # The tiers' order changes, so begun games would move tier: refused, ids untouched.
    store.write("tournaments/ex.json", json.dumps({**EXAMPLE, "tiers": list(reversed(EXAMPLE["tiers"])), "fixed": []}))
    new = {g["key"]: g["tier"] for g in tm.schedule({**EXAMPLE, "tiers": list(reversed(EXAMPLE["tiers"])), "fixed": []})}
    old = {g["key"]: g["tier"] for g in games}
    moving = [k for k in ids if new.get(k) != old[k]]
    assert moving                                        # the test needs at least one begun game to move
    status, out = tour.reschedule("ex")
    assert status == 409 and "force=1" in out["error"]
    assert {g["key"]: g["tier"] for g in tour.doc("ex")["games"]} == old
    # Forced: ids kept, the moved games warn of the tier their AWBW game was made with.
    status, out = tour.reschedule("ex", force=True)
    assert status == 200 and out["warnings"]
    d = {g["key"]: g for g in tour.doc("ex")["games"]}
    assert {k: d[k].get("awbw") for k in ids} == ids
    for k in moving:
        assert d[k]["tier_warning"] == {"created_as": old[k]} and d[k]["tier"] == new[k]
    assert not any("tier_warning" in d[k] for k in ids if k not in moving)


def test_reschedule_route_force(tmp_path):
    store, tour, t = setup(tmp_path)
    g = tour.doc("ex")["games"][0]
    tour.set_game("ex", {"players": g["players"], "awbw": 4100000})
    store.write("tournaments/ex.json", json.dumps({**EXAMPLE, "players": [p for p in EXAMPLE["players"]
                                                   if (p if isinstance(p, str) else p["name"]) not in g["players"][:1]], "fixed": []}))
    async def go():
        app = web.Application()
        tm.routes(app, tour)
        async with TestClient(TestServer(app)) as c:
            h = {"Authorization": "Bearer k"}
            r = await c.post("/tournament/ex/reschedule", headers=h)
            assert r.status == 409                       # the begun game's pairing is gone
            r = await c.post("/tournament/ex/reschedule?force=1", headers=h)
            assert r.status == 200
    asyncio.run(go())
    assert tour.state("ex")["games"][g["key"]]["awbw"] == 4100000   # kept, for if the pairing comes back
