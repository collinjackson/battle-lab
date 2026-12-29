"""Outside bots in map playtests, credits and the compute cap (server/playtest_bots.py), and one game
end to end: claim -> act v1 calls to a stand-in bot (tests/act_stub.py) -> a finished report."""
import asyncio, gzip, json, os, sys
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "server"))
sys.path.insert(0, str(HERE))
import app as appmod  # noqa: E402
import playtest as pt  # noqa: E402
import playtest_bots as pb  # noqa: E402
import act_stub  # noqa: E402
from test_playtest import MAP, CHECK, TERRAIN, game, make  # noqa: E402

TOKEN = "worker-token-for-tests"
BOT_TOKEN = "stub-bot-token-for-tests-0123456789"
ENTRY = {"name": "stub", "author": "Someone", "link": "https://example.com/stub", "endpoint": "https://stub.invalid",
         "rules": {"max_side": 20, "max_area": 200, "fog": False, "funds": [1000], "cos": ["Andy", "Sami"]},
         "caps": {"at_once": 2, "per_day": 10}, "think_ms": 2000}


def run(c):
    return asyncio.run(c)


def setup(tmp_path, allow_http=False, cap=30.0):
    p, t = make(tmp_path)
    reg = pb.Registry(p.store, pt.FUNDS, p.cos, pt.MAX_SIDE, pt.MAX_AREA, clock=lambda: t[0], log=lambda *a: None, allow_http=allow_http)
    p.bots, p.credits, p.budget = reg, pb.Credits(p.store, clock=lambda: t[0]), pb.Budget(p.store, cap=cap, clock=lambda: t[0])
    return p, t, reg


USER = {"id": "42", "login": "mapmaker"}


def test_entries_are_checked():
    ok = pb.clean_entry(ENTRY, pt.FUNDS, ["Andy", "Sami"], 40, 1000)
    assert ok["token_secret"] == "playtest-bot-stub" and ok["caps"] == {"at_once": 2, "per_day": 10} and ok["reply"] == "act"
    for bad in ({**ENTRY, "name": "Bad Name"}, {**ENTRY, "endpoint": "http://plain.example"}, {**ENTRY, "author": ""},
                {**ENTRY, "rules": {"funds": [1234]}}, {**ENTRY, "rules": {"cos": ["Nobody"]}}, {**ENTRY, "caps": {"at_once": 99}},
                {**ENTRY, "reply": "awbw"}, {**ENTRY, "token_secret": "no spaces"}):
        with pytest.raises(ValueError):
            pb.clean_entry(bad, pt.FUNDS, ["Andy", "Sami"], 40, 1000)
    assert pb.clean_entry({**ENTRY, "endpoint": "http://127.0.0.1:1"}, pt.FUNDS, ["Andy"] + ["Sami"], 40, 1000, allow_http=True)


def test_refusal_follows_the_bots_rules():
    e = pb.clean_entry(ENTRY, pt.FUNDS, ["Andy", "Sami", "Max"], 40, 1000)
    std = {"funds": 1000, "fog": False}
    assert pb.refusal(e, std, (10, 10), ["Andy", "Sami"]) is None
    assert "20 a side" in pb.refusal(e, std, (21, 5), ["Andy", "Andy"])
    assert "200 tiles" in pb.refusal(e, std, (15, 15), ["Andy", "Andy"])
    assert "fog" in pb.refusal(e, {"funds": 1000, "fog": True}, (5, 5), ["Andy", "Andy"])
    assert "funds" in pb.refusal(e, {"funds": 2000, "fog": False}, (5, 5), ["Andy", "Andy"])
    assert "Andy, Sami" in pb.refusal(e, std, (5, 5), ["Andy", "Max"])
    assert "isn't taking" in pb.refusal({**e, "enabled": False}, std, (5, 5), ["Andy", "Andy"])


def test_a_hidden_bot_is_off_the_list_and_for_the_operator_only(tmp_path):
    async def go():
        p, t, reg = setup(tmp_path)
        reg.upsert({**ENTRY, "hidden": True})
        assert reg.get("stub")["hidden"] and reg.public() == []
        rec, err = await p.create(USER, "1.1.1.1", {"map": "7", "bot": "stub"})
        assert err == (400, "No such bot.")
        rec, err = await p.create({"id": "operator", "login": "battle-lab-test"}, "1.1.1.1", {"map": "7", "bot": "stub", "games": 2})
        assert err is None and rec["bot"]["name"] == "stub" and rec["visibility"] == "unlisted"
        reg.upsert(ENTRY)
        assert not reg.get("stub")["hidden"] and [b["name"] for b in reg.public()] == ["stub"]
    asyncio.run(go())


def test_a_playtest_names_a_bot_within_its_rules_and_only_hosted_workers_take_it(tmp_path):
    async def go():
        p, t, reg = setup(tmp_path)
        reg.upsert(ENTRY)
        rec, err = await p.create(USER, "1.1.1.1", {"map": "7", "bot": "nobody"})
        assert err[0] == 400
        rec, err = await p.create(USER, "1.1.1.1", {"map": "7", "bot": "stub", "cos": ["Andy", "Max"]})
        assert err[0] == 400   # Max isn't on this test's CO list at all
        rec, err = await p.create(USER, "1.1.1.1", {"map": "7", "bot": "stub", "fog": True})
        assert err == (422, "stub doesn't play fog.")
        rec, err = await p.create(USER, "1.1.1.1", {"map": "7", "bot": "stub", "games": 2, "cos": ["Sami", "Andy"]})
        assert err is None and rec["bot"] == {"name": "stub", "author": "Someone", "link": "https://example.com/stub", "version": None}
        assert rec["feature"]["state"] == "off"
        assert await p.claim("stream", 5) is None and await p.claim("offline", rules=pt.ALL_RULES) is None
        assert await p.claim("hosted", rules=pt.ALL_RULES, bot="other") is None
        assert p.has_pending(bot="stub") and not p.has_pending()
        j = await p.claim("hosted", rules=pt.ALL_RULES, bot="stub")
        assert j["cos"] == ["Sami", "Andy"]
        ok, _ = await p.result(rec["id"], 0, game("1"))
        assert ok
        pub = p.public(p.get(rec["id"]))
        assert pub["bot"]["name"] == "stub" and pub["bot"]["author"] == "Someone"
        assert p.index[rec["id"]]["bot"] == "stub"
        await p.release("hosted")   # nothing claimed: no change
    run(go())


def test_credits_pay_for_big_runs_and_come_back_for_games_not_played(tmp_path):
    async def go():
        p, t, reg = setup(tmp_path)
        rec, err = await p.create(USER, "1.1.1.1", {"map": "7", "games": 20})
        assert err[0] == 402 and "12 credits" in err[1]
        rec, err = await p.create(USER, "1.1.1.1", {"map": "7", "games": 9})
        assert err[0] == 400
        assert p.credits.grant("MapMaker", 15, "league pool") == 15
        rec, err = await p.create(USER, "1.1.1.1", {"map": "7", "games": 20})
        assert err is None and rec["credits"] == 12 and len(rec["slots"]) == 20
        assert p.credits.balance("mapmaker") == 3
        # Two games played, then the operator cancels: 12 paid, 18 not played -> 12 back.
        for n in (0, 1):
            j = await p.claim("offline", rules=pt.ALL_RULES)
            assert j and j["id"] == rec["id"]
            await p.result(rec["id"], j["n"], game("1"))
        await p.cancel(rec["id"])
        assert p.credits.balance("mapmaker") == 15
        assert p.credits.all()["mapmaker"]["spent"] == 0
    run(go())


def test_big_runs_wait_behind_small_ones_and_for_the_monthly_cap(tmp_path):
    async def go():
        p, t, reg = setup(tmp_path, cap=0.08)
        p.credits.grant("mapmaker", 100)
        big, _ = await p.create(USER, "1.1.1.1", {"map": "7", "games": 10, "visibility": "unlisted"})
        small, _ = await p.create({"id": "43", "login": "other"}, "1.1.1.2", {"map": "7", "games": 2, "visibility": "unlisted"})
        j = await p.claim("cloudrun", rules=pt.ALL_RULES)
        assert j["id"] == small["id"]    # the smaller playtest first, though asked for later
        j = await p.claim("cloudrun", rules=pt.ALL_RULES)
        assert j["id"] == small["id"]
        j = await p.claim("cloudrun", rules=pt.ALL_RULES)
        assert j is None                   # 2 x 0.05 past the 0.08 cap: the big run waits
        assert p.public(p.get(big["id"]))["budget_wait"] > t[0]
        small2, _ = await p.create({"id": "44", "login": "third"}, "1.1.1.3", {"map": "7", "games": 2, "visibility": "unlisted"})
        assert (await p.claim("cloudrun", rules=pt.ALL_RULES))["id"] == small2["id"]   # small runs go on
        p.budget.clock = lambda: t[0] + 32 * 86400   # next month (claims kept: no time passes for them)
        assert (await p.claim("cloudrun", rules=pt.ALL_RULES))["id"] == small2["id"]
        assert (await p.claim("cloudrun", rules=pt.ALL_RULES))["id"] == big["id"]
    run(go())


def test_report_gives_each_seat_an_interval_and_says_when_it_cant_separate_them():
    lo, hi = pt.wilson(7, 10)
    assert 0.39 < lo < 0.40 and 0.89 < hi < 0.90
    s = pt.seats_of({"1": 6, "2": 4, "draw": 0}, 10)
    assert not s["separates"] and s["1"]["rate"] == 0.6
    s = pt.seats_of({"1": 75, "2": 25, "draw": 0}, 100)
    assert s["separates"] and s["1"]["lo"] > 0.6
    assert not pt.seats_of({"1": 0, "2": 0, "draw": 4}, 4)["separates"]


def test_operator_routes_register_bots_and_grant_credits(tmp_path):
    async def go():
        p, t, reg = setup(tmp_path)
        app = web.Application()
        pb.routes(app, reg, p.credits, worker_token=TOKEN)
        async with TestClient(TestServer(app)) as c:
            auth = {"Authorization": f"Bearer {TOKEN}"}
            assert (await c.post("/playtest/admin/bots", json=ENTRY)).status == 401
            assert (await c.post("/playtest/admin/credits", json={"login": "x", "add": 1})).status == 401
            r = await c.post("/playtest/admin/bots", json={**ENTRY, "endpoint": "http://x"}, headers=auth)
            assert r.status == 400
            r = await c.post("/playtest/admin/bots", json=ENTRY, headers=auth)
            assert r.status == 200 and (await r.json())["bot"]["name"] == "stub"
            pub = await (await c.get("/playtest/api/bots")).json()
            assert pub["bots"][0]["name"] == "stub" and "endpoint" not in pub["bots"][0] and "token_secret" not in pub["bots"][0]
            assert pub["bots"][0]["games"] == 0
            r = await c.post("/playtest/admin/credits", json={"login": "@MapMaker", "add": 30, "note": "league"}, headers=auth)
            assert (await r.json()) == {"ok": True, "login": "mapmaker", "balance": 30}
            assert (await (await c.get("/playtest/admin/credits?login=mapmaker", headers=auth)).json())["mapmaker"]["granted"] == 30
            r = await c.delete("/playtest/admin/bots?name=stub", headers=auth)
            assert (await r.json())["ok"] and reg.get("stub") is None
    run(go())


def test_start_turn_from_a_map():
    terrain = {"1": {"name": "Plain"}, "42": {"name": "Orange Star HQ", "building": "HQ"}, "39": {"name": "Orange Star Base", "building": "Base"},
               "47": {"name": "Blue Moon HQ", "building": "HQ"}, "44": {"name": "Blue Moon Base", "building": "Base"},
               "35": {"name": "Neutral Base", "building": "Base"}}
    units = {"Infantry": {"id": 1, "fuel": 99, "ammo": 0}, "Tank": {"id": 4, "fuel": 70, "ammo": 9}}
    cos = {"Andy": {"cop": {"PowerStars": 3}, "scop": {"PowerStars": 6}}, "Sasha": {"d2d": {"PropertyFundIncrease": 100}, "cop": {"PowerStars": 2}, "scop": {"PowerStars": 6}}}
    m = {"Terrain Map": [[42, 39, 1], [1, 35, 1], [47, 44, 1]],
         "Predeployed Units": [{"Unit ID": 4, "Unit X": 0, "Unit Y": 2, "Unit HP": 10, "Country Code": "os"},
                               {"Unit ID": 1, "Unit X": 1, "Unit Y": 1, "Unit HP": 10, "Country Code": "ge"}]}
    armies = [{"code": "os", "country": "Orange Star"}, {"code": "bm", "country": "Blue Moon"}]
    t = pb.start_turn(m, armies, ["Sasha", "Andy"], 2000, terrain, units, cos)
    gs = t["gameState"]
    p1, p2 = gs["players"]
    assert (p1["players_income"], p1["players_funds"], p2["players_funds"]) == (4200, 4200, 0)   # 2 properties x (2000 + Sasha's 100)
    assert (p2["players_co_max_power"], p2["players_co_max_spower"]) == (270000, 540000)
    owners = {(b["buildings_x"], b["buildings_y"]): b["buildings_players_id"] for col in gs["buildings"] for b in col}
    assert owners == {(0, 0): 1, (0, 1): 1, (1, 1): None, (2, 0): 2, (2, 1): 2}
    assert [(u["units_name"], u["units_players_id"]) for u in gs["units"]] == [("Tank", 1)]   # the Green Earth Infantry is a ghost
    assert gs["haunted"] == [[1, 1]]


def test_act_replies_are_shape_checked_and_awbw_waits_for_its_author():
    assert pb.parse_reply({"type": "end_turn", "extra": 1}) == {"type": "end_turn"}
    assert pb.parse_reply({"type": "power", "power": "S"}) == {"type": "power", "power": "S"}
    assert pb.parse_reply({"type": "power", "power": "X"}) is None
    assert pb.parse_reply({"type": "move", "unit_id": 3, "path": [[0, 0]], "then": {"type": "wait"}})["unit_id"] == 3
    assert pb.parse_reply(["end_turn"]) is None
    assert pb.parse_reply({"action": "Build"}, "awbw") is None   # no AWBW reply format yet
    b = pb.act_body({"state": {"gameState": {}}, "seed": 9, "bot": "x (A)", "player_id": 1, "powers": True, "dives": True, "banned": ["Stealth"]}, "g", 500)
    assert b == {"state": {"gameState": {}}, "game": "g", "powers": True, "dives": True, "banned": ["Stealth"], "think_ms": 500}


# ---------- end to end ----------

def _bin():
    for c in (os.environ.get("AWBW_REPLAY_BIN"), HERE.parent.parent / "libaw/target/release/awbw-replay"):
        if c and Path(c).exists() and b"MATCH_STORYBOARD" in Path(c).read_bytes():
            return str(c)
    return None


def _libaw_data():
    for d in (os.environ.get("LIBAW_WEB"), HERE.parent / "vendor/libaw", HERE.parent.parent / "libaw"):
        if d and (Path(d) / "data/units.json").exists():
            return Path(d) / "data"
    return None


@pytest.mark.skipif(not (_bin() and _libaw_data()), reason="needs awbw-replay with MATCH_STORYBOARD (libaw) and libaw's data")
def test_a_hosted_bot_plays_a_playtest_end_to_end(tmp_path, monkeypatch):
    data = _libaw_data()
    terrain = json.loads((data / "terrain.json").read_text())
    units = json.loads((data / "units.json").read_text())
    co_table = json.loads((data / "cos.json").read_text())
    # A made-up 6x3 map: each army an HQ and a Base, neutral cities between.
    tmap = [[42, 39, 1], [1, 1, 1], [34, 1, 34], [1, 1, 34], [1, 1, 1], [47, 44, 1]]
    m = {"Name": "Stub Field", "Author": "tests", "Terrain Map": tmap, "Predeployed Units": []}
    monkeypatch.setenv("PLAYTEST_BOT_TOKEN_STUB", BOT_TOKEN)
    monkeypatch.setattr(pt, "MAX_DAYS", 6)
    seen = []

    async def go():
        async def fetch(mid):
            return m
        p = pt.Playtests(appmod.LocalStore(tmp_path), _bin(), fetch_map=fetch, terrain=terrain, cos=list(co_table), log=lambda *a: None)
        reg = pb.Registry(p.store, pt.FUNDS, p.cos, pt.MAX_SIDE, pt.MAX_AREA, log=lambda *a: None, allow_http=True)
        p.bots, p.credits, p.budget = reg, pb.Credits(p.store), pb.Budget(p.store)
        async with TestServer(act_stub.make_app(BOT_TOKEN, seen, bad=1)) as stub:
            reg.upsert({**ENTRY, "endpoint": str(stub.make_url("")).rstrip("/")})
            rec, err = await p.create({"id": "operator", "login": "battle-lab-test"}, "127.0.0.1",
                                      {"map": "7", "bot": "stub", "games": 2, "cos": ["Andy", "Sami"]})
            assert err is None, err
            runner = pb.HostedRunner(p, reg, _bin(), 0, None, pb.Tokens(), terrain, units, co_table, log=lambda *a: None)
            relay = web.Application()
            relay.router.add_post("/playtest/hosted/{key}/act", runner.act)
            async with TestServer(relay, host="127.0.0.1") as rs:
                async with __import__("aiohttp").ClientSession() as http:
                    runner.http = http
                    runner.port = rs.port
                    tasks = await runner.tick()
                    assert len(tasks) == 2   # both games at once (at_once 2)
                    await asyncio.wait_for(asyncio.gather(*tasks), 120)
        done = p.get(rec["id"])
        assert done["status"] == "done", done
        rep = done["report"]
        assert rep["games"] == 2 and rep["seats"]["decided"] + rep["seats"]["draws"] == 2
        assert "strikes" not in rep and "strikes" not in json.dumps(p.public(done))
        # The one illegal answer is in the private strike log: the action, the engine's reason, the
        # legal choices, the turn file sent, and where it is in the stored game.
        log = p.strikes_of(rec["id"])
        assert len(log) == 1, log
        x = log[0]
        assert x["kind"] == "illegal" and x["action"] == {"type": "build", "at": [0, 0], "unit": "Infantry"} and x["message"]
        assert x["playtest"] == rec["id"] and x["game"] in (0, 1) and x["seat"] in ("1", "2") and x["bot"] in ("stub (A)", "stub (B)")
        assert x["legal"] > 0 and x["day"] >= 1 and x["state"]["gameState"] and x["ref"]["game"] == f"playtest/g/{rec['id']}-{x['game']}.json.gz"
        assert isinstance(x["ref"]["turn"], int) and x["ref"]["step"] == 0
        if b"MATCH_ILLEGAL_WAITS" in Path(_bin()).read_bytes():
            # An illegal build is ignored: the bot was asked again and its turn went on, with a build.
            assert x["did"] == "ignored" and x["story_step"] == 0
            turn = json.loads(gzip.decompress(p.store.read_bytes(x["ref"]["game"])))["turns"][x["ref"]["turn"]]
            assert turn["steps"][0]["type"] == "build", turn["steps"]
        assert done["slots"][x["game"]]["stats"]["strikes"] == 1   # kept in the private record only
        sg = json.loads(gzip.decompress(p.store.read_bytes(x["ref"]["game"])))
        assert "strikes" not in sg["meta"]
        # The replay says so in plain words. An older referee ended the turn, and the record says which.
        k, note = x["ref"]["turn"], {"kind": "illegal", "why": "tried to build a unit where or when that isn't allowed", "step": 0}
        said = {i: {key: t[key] for key in ("cut", "swaps") if key in t} for i, t in enumerate(sg["turns"]) if "cut" in t or "swaps" in t}
        went_on = x.get("did") == "ignored"
        assert said == {k: {"swaps": [{**note, "did": "ignored", "at": 0}]} if went_on else {"cut": note}}
        assert p.public(done)["slots"][x["game"]].get("cuts") == (None if went_on else [{"turn": k, "day": x["day"], "seat": x["seat"]}]) and x["message"] not in json.dumps(p.public(done))
        assert reg.doc["played"]["stub"] == 2 and reg.used_today("stub") == 2
        # Every request was act v1, with the token, the seat's view and nothing else.
        assert seen and all(set(b) == {"state", "game", "powers", "dives", "banned", "think_ms"} for b in seen)
        assert {b["game"].split("~")[0] for b in seen} == {f"playtest-{rec['id']}-0", f"playtest-{rec['id']}-1"}
        assert all(b["game"].split("~")[1] == pt.bot_tag(s["bot_seed"]) for b in seen for s in p.get(rec["id"])["slots"]
                   if b["game"].split("~")[0].endswith(f"-{s['n']}"))
        assert all(b["powers"] and b["think_ms"] == 2000 for b in seen)
        g = json.loads(gzip.decompress(p.store.read_bytes(f"playtest/g/{rec['id']}-0.json.gz")))
        assert g["format"] == "libaw-game" and g["meta"]["bot"]["name"] == "stub"
        assert g["meta"]["players"][0]["name"] == "stub (A)" and g["turns"][-1].get("over")
        assert any(st.get("type") == "build" for t in g["turns"] for st in t.get("steps") or [])
        g1 = json.loads(gzip.decompress(p.store.read_bytes(f"playtest/g/{rec['id']}-1.json.gz")))
        assert g1["meta"]["players"][0]["name"] == "stub (B)"   # seats swapped in the second game
    run(go())


@pytest.mark.skipif(not (_bin() and _libaw_data() and b"MATCH_ILLEGAL_WAITS" in Path(_bin()).read_bytes()), reason="needs awbw-replay with MATCH_ILLEGAL_WAITS (libaw) and libaw's data")
def test_a_hosted_game_notes_each_refused_action_where_it_happened(tmp_path, monkeypatch):
    """A unit told to capture a Plain waits there, or where it stands; the sixth illegal answer ends the turn."""
    terrain, units, co_table = (json.loads((_libaw_data() / f).read_text()) for f in ("terrain.json", "units.json", "cos.json"))
    m = {"Name": "Plain Field", "Author": "tests", "Terrain Map": [[42, 39, 1], [1, 1, 1], [1, 1, 1], [1, 1, 1], [47, 44, 1]],
         "Predeployed Units": [{"Unit ID": 1, "Unit X": 1, "Unit Y": 0, "Unit HP": 10, "Country Code": "os"},
                               {"Unit ID": 1, "Unit X": 3, "Unit Y": 0, "Unit HP": 10, "Country Code": "bm"}]}
    monkeypatch.setenv("PLAYTEST_BOT_TOKEN_STUB", BOT_TOKEN)
    monkeypatch.setattr(pt, "MAX_DAYS", 4)
    asked = {}

    async def act(r):
        body = await r.json()
        state = body["state"]
        gs = state["gameState"]
        me, day = int(gs["currentTurnPId"]), int(state["day"])
        turn = body["game"], day, me
        n = asked[turn] = asked.get(turn, 0) + 1
        u = next(u for u in act_stub._items(gs["units"]) if int(u["units_players_id"]) == me)
        x, y = int(u["units_x"]), int(u["units_y"])
        if day == 3:
            return web.json_response({"type": "build", "at": [0, 0], "unit": "Infantry"})
        if n > 1:
            return web.json_response({"type": "end_turn"})
        return web.json_response({"type": "move", "unit_id": int(u["units_id"]), "path": [[x, y], [x, y + 1]] if day == 1 else [[x, y]], "then": {"type": "capture"}})

    async def health(r):
        return web.json_response({"ok": True})

    async def go():
        async def fetch(mid):
            return m
        p = pt.Playtests(appmod.LocalStore(tmp_path), _bin(), fetch_map=fetch, terrain=terrain, cos=list(co_table), log=lambda *a: None)
        reg = pb.Registry(p.store, pt.FUNDS, p.cos, pt.MAX_SIDE, pt.MAX_AREA, log=lambda *a: None, allow_http=True)
        p.bots, p.credits, p.budget = reg, pb.Credits(p.store), pb.Budget(p.store)
        bot = web.Application()
        bot.router.add_post("/act", act)
        bot.router.add_get("/health", health)
        async with TestServer(bot) as stub:
            reg.upsert({**ENTRY, "at_once": 1, "endpoint": str(stub.make_url("")).rstrip("/")})
            rec, err = await p.create({"id": "operator", "login": "battle-lab-test"}, "127.0.0.1", {"map": "7", "bot": "stub", "games": 2, "cos": ["Andy", "Sami"]})
            assert err is None, err
            runner = pb.HostedRunner(p, reg, _bin(), 0, None, pb.Tokens(), terrain, units, co_table, log=lambda *a: None)
            relay = web.Application()
            relay.router.add_post("/playtest/hosted/{key}/act", runner.act)
            async with TestServer(relay, host="127.0.0.1") as rs, __import__("aiohttp").ClientSession() as http:
                runner.http, runner.port = http, rs.port
                await asyncio.wait_for(asyncio.gather(*await runner.tick()), 120)
        g = json.loads(gzip.decompress(p.store.read_bytes(f"playtest/g/{rec['id']}-0.json.gz")))
        turns = {(t["day"], str(t["player"])): t for t in g["turns"]}
        steps = lambda t: [s["type"] for s in t["steps"]]   # noqa: E731
        for seat in "12":
            walked, stood, ended = (turns[d, seat] for d in (1, 2, 3))
            assert [(n["did"], n["at"], n["why"]) for n in walked["swaps"]] == [("waited", 1, "tried a capture that isn't allowed")] and steps(walked) == ["move", "end"] and "cut" not in walked
            assert [(n["did"], n["at"]) for n in stood["swaps"]] == [("waited", 0)] and steps(stood) == ["end"] and "cut" not in stood
            assert [n["did"] for n in ended["swaps"]] == ["ignored"] * 5 and ended["cut"]["kind"] == "illegal" and steps(ended) == ["end"]
        assert [(c["day"], c["seat"]) for c in p.public(p.get(rec["id"]))["slots"][0]["cuts"]] == [(3, "1"), (3, "2")]
    run(go())


@pytest.mark.skipif(not (_bin() and _libaw_data() and b"MATCH_SEAMS" in Path(_bin()).read_bytes()), reason="needs awbw-replay with MATCH_SEAMS (libaw) and libaw's data")
def test_a_hosted_bot_may_attack_a_pipe_seam(tmp_path, monkeypatch):
    """AWBW lets units attack Pipe Seams, so the referee does (99 HP), and that costs no strike."""
    data = _libaw_data()
    terrain, units, co_table = (json.loads((data / f).read_text()) for f in ("terrain.json", "units.json", "cos.json"))
    # Each army's Tank starts beside the middle seam (113), its HQ behind it.
    m = {"Name": "Seam Field", "Author": "tests", "Terrain Map": [[42, 39, 1], [1, 1, 1], [1, 113, 1], [1, 1, 1], [47, 44, 1]],
         "Predeployed Units": [{"Unit ID": 4, "Unit X": 1, "Unit Y": 1, "Unit HP": 10, "Country Code": "os"},
                               {"Unit ID": 4, "Unit X": 3, "Unit Y": 1, "Unit HP": 10, "Country Code": "bm"}]}
    monkeypatch.setenv("PLAYTEST_BOT_TOKEN_STUB", BOT_TOKEN)
    monkeypatch.setattr(pt, "MAX_DAYS", 3)
    hits = []

    async def act(r):
        gs = (await r.json())["state"]["gameState"]
        flat = lambda v: [x for c in (v.values() if isinstance(v, dict) else v) for x in (c.values() if isinstance(c, dict) and "terrain_id" not in c else c if isinstance(c, list) else [c])]
        seam = [b for b in flat(gs["buildings"]) if int(b["terrain_id"]) == 113]
        us = [u for u in (gs["units"].values() if isinstance(gs["units"], dict) else gs["units"]) if u["units_players_id"] == gs["currentTurnPId"]]
        if seam and us and not int(us[0].get("units_moved") or 0):
            u = us[0]
            hits.append(int(seam[0]["buildings_capture"]))
            return web.json_response({"type": "move", "unit_id": u["units_id"], "path": [[u["units_x"], u["units_y"]]],
                                      "then": {"type": "attack_seam", "target": [2, 1]}})
        return web.json_response({"type": "end_turn"})

    async def go():
        async def fetch(mid):
            return m
        p = pt.Playtests(appmod.LocalStore(tmp_path), _bin(), fetch_map=fetch, terrain=terrain, cos=list(co_table), log=lambda *a: None)
        reg = pb.Registry(p.store, pt.FUNDS, p.cos, pt.MAX_SIDE, pt.MAX_AREA, log=lambda *a: None, allow_http=True)
        p.bots, p.credits, p.budget = reg, pb.Credits(p.store), pb.Budget(p.store)
        bot = web.Application()
        bot.router.add_post("/act", act)
        bot.router.add_get("/health", lambda r: _ok())
        async with TestServer(bot) as stub:
            reg.upsert({**ENTRY, "endpoint": str(stub.make_url("")).rstrip("/")})
            rec, err = await p.create({"id": "operator", "login": "battle-lab-test"}, "127.0.0.1", {"map": "7", "bot": "stub", "games": 2, "cos": ["Andy", "Sami"]})
            assert err is None, err
            runner = pb.HostedRunner(p, reg, _bin(), 0, None, pb.Tokens(), terrain, units, co_table, log=lambda *a: None)
            relay = web.Application()
            relay.router.add_post("/playtest/hosted/{key}/act", runner.act)
            async with TestServer(relay, host="127.0.0.1") as rs:
                async with __import__("aiohttp").ClientSession() as http:
                    runner.http, runner.port = http, rs.port
                    await asyncio.wait_for(asyncio.gather(*await runner.tick()), 120)
        assert p.get(rec["id"])["status"] == "done"
        assert p.strikes_of(rec["id"]) == []
        assert hits[0] == 99 and min(hits) < 99   # AWBW's seam HP, and a hit takes some of it
        g = json.loads(gzip.decompress(p.store.read_bytes(f"playtest/g/{rec['id']}-0.json.gz")))
        assert g["turns"][0]["start"]["seams"] is True
        assert any(st.get("action") == "AttackSeam" for t in g["turns"] for st in t.get("steps") or [])
    run(go())


async def _ok():
    return web.json_response({"ok": True})


@pytest.mark.skipif(not (_bin() and _libaw_data()), reason="needs awbw-replay with MATCH_STORYBOARD (libaw) and libaw's data")
def test_a_connect_mode_bot_plays_through_the_worker_end_to_end(tmp_path, monkeypatch):
    """The stand-in bot on stdin/stdout behind tools/playtest-bot-worker.py (a real subprocess, polling
    the relay's /playtest/api/bot routes): claim -> requests through the worker -> a finished report."""
    import subprocess
    data = _libaw_data()
    terrain = json.loads((data / "terrain.json").read_text())
    units = json.loads((data / "units.json").read_text())
    co_table = json.loads((data / "cos.json").read_text())
    m = {"Name": "Stub Field", "Author": "tests", "Terrain Map": [[42, 39, 1], [1, 1, 1], [34, 1, 34], [1, 1, 1], [47, 44, 1]], "Predeployed Units": []}
    monkeypatch.setenv("PLAYTEST_BOT_TOKEN_STUB", BOT_TOKEN)
    monkeypatch.setattr(pt, "MAX_DAYS", 4)

    async def go():
        async def fetch(mid):
            return m
        p = pt.Playtests(appmod.LocalStore(tmp_path), _bin(), fetch_map=fetch, terrain=terrain, cos=list(co_table), log=lambda *a: None)
        reg = pb.Registry(p.store, pt.FUNDS, p.cos, pt.MAX_SIDE, pt.MAX_AREA, log=lambda *a: None)
        p.bots, p.credits, p.budget = reg, pb.Credits(p.store), pb.Budget(p.store)
        entry = {**ENTRY, "mode": "connect", "caps": {"at_once": 1, "per_day": 10}}
        entry.pop("endpoint")
        reg.upsert(entry)
        rec, err = await p.create({"id": "operator", "login": "battle-lab-test"}, "127.0.0.1", {"map": "7", "bot": "stub", "games": 2})
        assert err is None, err
        runner = pb.HostedRunner(p, reg, _bin(), 0, None, pb.Tokens(), terrain, units, co_table, log=lambda *a: None)
        relay = web.Application()
        pb.routes(relay, reg, p.credits, worker_token=TOKEN, runner=runner)
        async with TestServer(relay, host="127.0.0.1") as rs:
            async with __import__("aiohttp").ClientSession() as http:
                runner.http = runner.tokens.http = http
                runner.port = rs.port
                async with http.post(str(rs.make_url("/playtest/api/bot/poll?bot=stub&wait=0")), headers={"Authorization": "Bearer wrong-token-0123456789"}) as r:
                    assert r.status == 401
                assert await runner.tick() == []   # no worker polling yet: the bot isn't up
                env = {**os.environ, "BATTLE_LAB_BOT_TOKEN": BOT_TOKEN}
                w = subprocess.Popen([sys.executable, "-I", str(HERE.parent / "tools/playtest-bot-worker.py"), "--bot", "stub",
                                      "--relay", str(rs.make_url("")).rstrip("/"), "--cmd", f"{sys.executable} -I {HERE / 'act_stub.py'} --stdio"],
                                     env=env, stderr=subprocess.PIPE)
                try:
                    for _ in range(100):
                        if runner.conn("stub").polled:
                            break
                        await asyncio.sleep(0.1)
                    for _ in range(2):   # at_once 1: one game, then the other
                        tasks = await runner.tick()
                        assert len(tasks) == 1
                        await asyncio.wait_for(asyncio.gather(*tasks), 120)
                finally:
                    w.terminate()
                    w.wait(10)
        done = p.get(rec["id"])
        assert done["status"] == "done", done
        assert done["report"]["games"] == 2 and "strikes" not in done["report"] and p.strikes_of(rec["id"]) == []
        g = json.loads(gzip.decompress(p.store.read_bytes(f"playtest/g/{rec['id']}-0.json.gz")))
        assert g["meta"]["calls"] > 4 and any(st.get("type") == "build" for t in g["turns"] for st in t.get("steps") or [])
    run(go())


def test_a_bot_per_seat_in_house_and_against_an_outside_bot(tmp_path):
    async def go():
        p, t, reg = setup(tmp_path)
        reg.upsert(ENTRY)
        # In-house vs in-house: the lineup, never featured; a worker playing both takes it.
        OP = {"id": "operator", "login": "op"}
        assert (await p.create(USER, "1.1.1.1", {"map": "7", "bots": ["flakbot", "learned"]}))[1][0] == 400   # variants: operator only
        mix, err = await p.create(OP, "1.1.1.1", {"map": "7", "games": 4, "bots": ["flakbot", "learned"]})
        assert err is None and mix["lineup"] == [{"house": "flakbot", "variant": "search", "name": "FlakBot 53"}, {"house": "learned"}] and mix["feature"]["state"] == "off"
        assert "bot" not in mix and pt.brain_of(mix) is None
        # Each seat's bot's rules hold: the Learned AI doesn't play fog.
        assert (await p.create(OP, "1.1.1.1", {"map": "7", "bots": ["search", "learned"], "fog": True}))[1][0] == 400
        assert (await p.create(USER, "1.1.1.1", {"map": "7", "bots": ["flakbot"]}))[1][0] == 400
        assert await p.claim("offline", rules=pt.ALL_RULES, bots=["search"]) is None
        j = await p.claim("offline", rules=pt.ALL_RULES, bots=["search", "learned"])
        assert [(x["id"], x["label"]) for x in j["lineup"]] == [("search", "FlakBot 53"), ("learned", "Learned AI")] and "bot" not in j
        # Each bot's wins over both seats: A wins game 0 as player 1, B wins game 1 as player 1 (swapped).
        for n, w in ((0, "1"), (1, "1"), (2, "2"), (3, "1")):
            if p.get(mix["id"])["slots"][n]["state"] != "claimed":
                p.get(mix["id"])["slots"][n].update(state="claimed", by="offline", at=int(t[0]))
            assert (await p.result(mix["id"], n, game(w)))[0]
        r = p.get(mix["id"])["report"]
        assert r["bots"]["A"]["label"] == "FlakBot 53" and r["bots"]["A"]["wins"] == 1 and r["bots"]["B"]["wins"] == 3
        assert r["bots"]["decided"] == 4 and "a_share" in r["bots"] and r["seats"]["1"]["wins"] == 3
        assert p.public(p.get(mix["id"]))["lineup"][1]["label"] == "Learned AI"
        # In-house vs an outside bot: the VM worker (bots naming "outside") plays it; the outside seat's
        # decisions go through outside_act to the bot's hosted path; HostedRunner never takes it.
        vs, err = await p.create(USER, "1.1.1.1", {"map": "7", "games": 2, "bots": ["stub", "flakbot"], "cos": ["Sami", "Andy"]})
        assert err is None and "bot" not in vs and vs["outside"]["name"] == "stub"
        assert (await p.create(USER, "1.1.1.1", {"map": "7", "bots": ["stub", "flakbot"], "fog": True}))[1] == (422, "stub doesn't play fog.")
        assert not p.has_pending(bot="stub") and await p.claim("hosted", rules=pt.ALL_RULES, bot="stub") is None
        assert await p.claim("offline", rules=pt.ALL_RULES, bots=["search"]) is None
        j = await p.claim("offline", rules=pt.ALL_RULES, bots=["search", "outside"])
        assert j["id"] == vs["id"] and j["lineup"][0] == {"kind": "outside", "name": "stub", "label": "stub"}
        assert reg.used_today("stub") == 1

        class Runner:
            async def ask(self, entry, body):
                assert entry["name"] == "stub" and body["game"] == f"playtest-{vs['id']}-{j['n']}~{pt.bot_tag(j['bot_seed'])}" and "seed" not in body and "bot_seed" not in body and body["think_ms"] == 2000
                return ({"type": "end_turn"}, None) if body["state"] else (None, "not an action")
        p.runner = Runner()
        assert await p.outside_act(vs["id"], j["n"], {"state": {"x": 1}}) == ({"type": "end_turn"}, None)
        assert (await p.outside_act(vs["id"], j["n"], {"state": None}))[0] is None
        assert (await p.result(vs["id"], j["n"], game("1")))[0]
        assert p.get(vs["id"])["slots"][j["n"]]["stats"]["strikes"] == 1 and reg.doc["played"]["stub"] == 1
        # The failed call is in the private strike log, never in the public record.
        log = p.strikes_of(vs["id"])
        assert [(x["kind"], x["message"], x["bot"], x["game"]) for x in log] == [("error", "not an action", "stub", j["n"])]
        assert "strikes" not in json.dumps(p.public(p.get(vs["id"])))
        assert p.public(p.get(vs["id"]))["lineup"][1]["awbw"] == "FlakBot"
        # Two different outside bots need a worker that plays two outside seats.
        reg.upsert({**ENTRY, "name": "stub2"})
        assert (await p.create(USER, "1.1.1.1", {"map": "7", "bots": ["stub", "stub2"]}))[1][0] == 503   # the worker heard from plays one outside seat
    run(go())


def test_strikes_are_operator_only_and_never_public(tmp_path):
    from test_playtest import game as one_game
    async def go():
        p, t, reg = setup(tmp_path)
        reg.upsert({**ENTRY, "awbw": "Stub_BOT"})
        assert reg.get("stub")["awbw"] == "Stub_BOT"
        with pytest.raises(ValueError):
            pb.clean_entry({**ENTRY, "awbw": "no spaces <b>"}, pt.FUNDS, p.cos, pt.MAX_SIDE, pt.MAX_AREA)
        rec, err = await p.create(USER, "1.1.1.1", {"map": "7", "bot": "stub", "games": 2, "cos": ["Andy", "Sami"]})
        assert err is None
        j = await p.claim("hosted", rules=pt.ALL_RULES, bot="stub")
        # A storyboard with a strike count (as the referee's meta has it): stored and served without it.
        doc = json.loads(gzip.decompress(one_game("1")))
        doc.setdefault("meta", {})["strikes"] = 3
        assert (await p.result(rec["id"], j["n"], gzip.compress(json.dumps(doc).encode())))[0]
        assert "strikes" not in json.loads(gzip.decompress(p.store.read_bytes(f"playtest/g/{rec['id']}-{j['n']}.json.gz")))["meta"]
        assert p.get(rec["id"])["slots"][j["n"]]["stats"]["strikes"] == 3
        old = p.get(rec["id"])
        old["report"] = {**(old["report"] or {}), "strikes": 3, "captured": []}   # a report kept from before
        pub = p.public(old)
        assert "strikes" not in pub["report"] and pub["lineup"][0]["awbw"] == "Stub_BOT"
        await p.log_strikes(rec["id"], 0, [pt.strike_row(rec["id"], 0, "stub (A)", "late", "no answer in time", seat="1", day=3, state={"gameState": {}})])
        a = web.Application()
        pt.routes(a, p, lambda r: None, worker_token=TOKEN)
        async with TestClient(TestServer(a)) as c:
            for h in ({}, {"Authorization": "Bearer wrong"}):
                assert (await c.get(f"/playtest/admin/strikes?id={rec['id']}", headers=h)).status == 401
            auth = {"Authorization": f"Bearer {TOKEN}"}
            r = await (await c.get(f"/playtest/admin/strikes?id={rec['id']}", headers=auth)).json()
            assert [x["kind"] for x in r["strikes"]] == ["late"] and r["strikes"][0]["state"] == {"gameState": {}}
            r = await (await c.get(f"/playtest/admin/strikes?id={rec['id']}&states=0", headers=auth)).json()
            assert "state" not in r["strikes"][0]
            # A worker's own referee reports the illegal answers it refused.
            r = await c.post(f"/playtest/admin/strikes?id={rec['id']}&n=1", headers=auth,
                             json={"strikes": [{"bot": "stub", "kind": "illegal", "message": "no such unit", "seat": "2", "day": 4,
                                                "turn": 7, "step": 2, "action": {"type": "end_turn"}, "legal": 12,
                                                "did": "waited", "story_step": 3},
                                               {"bot": "stub", "kind": "illegal", "did": "<b>", "story_step": "3", "turn": 7, "step": 2}]})
            assert (await r.json())["logged"] == 2
            said, odd = p.strikes_of(rec["id"])[-2:]
            assert (said["did"], said["story_step"]) == ("waited", 3) and "did" not in odd and "story_step" not in odd
            assert [x["ref"] for x in p.strikes_of(rec["id"])][-1] == {"game": f"playtest/g/{rec['id']}-1.json.gz", "turn": 7, "step": 2}
            pub = await (await c.get(f"/playtest/api/p/{rec['id']}.json")).text()
            assert "strikes" not in pub and "no answer in time" not in pub
            g = await c.get(f"/playtest/api/p/{rec['id']}/game/{j['n']}.json")
            assert "strikes" not in json.loads(await g.read())["meta"]
    run(go())


def test_monthly_topup():
    class S(dict):
        def read(self, k): return self.get(k)
        def write(self, k, v): self[k] = v
    t = [1796083200]   # 2026-12-01 UTC
    c = pb.Credits(S(), clock=lambda: t[0])
    assert c.set_monthly("Author", 100) == 100           # this month's fill happens at once
    assert c.spend("author", 30) == 70
    assert c.balance("author") == 70                       # same month: no refill
    assert c.grant("author", 50) == 120                    # manual grants still add
    t[0] += 40 * 86400                                     # next month
    assert c.balance("author") == 120                      # filled up to 100, never lowered
    assert c.spend("author", 110) == 10
    t[0] += 31 * 86400
    assert c.balance("author") == 100
    assert c.all()["author"]["log"][-1]["kind"] == "topup"
    assert c.set_monthly("author", 0) == 100 and "monthly" not in c.all()["author"]
    t[0] += 31 * 86400
    assert c.balance("author") == 100                      # stopped: no more top-ups


def test_operated_flag_only_for_connect_bots():
    base = {"name": "jm-test", "author": "someone", "mode": "connect"}
    assert pb.clean_entry({**base, "operated": True}, pt.FUNDS, ["Andy"], pt.MAX_SIDE, pt.MAX_AREA)["operated"] is True
    assert "operated" not in pb.clean_entry(base, pt.FUNDS, ["Andy"], pt.MAX_SIDE, pt.MAX_AREA)
    hosted = {**base, "mode": "hosted", "endpoint": "https://example.com", "operated": True}
    assert "operated" not in pb.clean_entry(hosted, pt.FUNDS, ["Andy"], pt.MAX_SIDE, pt.MAX_AREA)


def test_a_bots_own_free_games_and_price_per_game(tmp_path):
    """A registry entry may set its own free games and credits a game above them (a cheaper bot:
    16 free, half a credit a game); runs against it follow those, refunds included."""
    async def go():
        p, t, reg = setup(tmp_path)
        cheap = {**ENTRY, "name": "cheap", "free_games": 16, "credit_per_game": 0.5, "label": "Cheap AI",
                 "note": "Weaker, about 5 minutes a game.", "license": "LGPL-3.0"}
        e = reg.upsert(cheap)
        assert e["free_games"] == 16 and e["credit_per_game"] == 0.5 and e["label"] == "Cheap AI"
        assert "free_games" not in reg.upsert(ENTRY)   # the defaults aren't stored
        (pub,) = [b for b in reg.public() if b["name"] == "cheap"]
        assert (pub["free_games"], pub["credit_per_game"], pub["label"], pub["note"], pub["license"]) == (16, 0.5, "Cheap AI", "Weaker, about 5 minutes a game.", "LGPL-3.0")
        assert [b["free_games"] for b in reg.public() if b["name"] == "stub"] == [8]
        for bad in ({"free_games": 9}, {"free_games": 102}, {"credit_per_game": 0.3}, {"credit_per_game": 0}, {"credit_per_game": True}, {"label": "x" * 41}):
            with pytest.raises(ValueError):
                pb.clean_entry({**cheap, **bad}, pt.FUNDS, ["Andy", "Sami"], 40, 1000)
        assert pb.credit_cost(20) == 12 and pb.credit_cost(20, 16, 0.5) == 2 and pb.credit_cost(16, 16, 0.5) == 0 and pb.credit_cost(100, 16, 0.5) == 42
        # 16 games against it: free, with no credits at all; and not a big run (no wait behind smaller ones).
        rec, err = await p.create(USER, "1.1.1.1", {"map": "7", "games": 16, "bots": ["cheap", "flakbot"], "cos": ["Andy", "Sami"]})
        assert err is None and "credits" not in rec and rec["pricing"] == {"free_games": 16, "credit_per_game": 0.5} and not pt.big_run(rec)
        assert (await p.create(USER, "1.1.1.1", {"map": "7", "games": 16}))[1][0] == 402   # FlakBot alone: 8 free
        rec, err = await p.create(USER, "1.1.1.1", {"map": "7", "games": 20, "bots": ["cheap", "cheap"], "cos": ["Andy", "Sami"]})
        assert err[0] == 402 and "2 credits (half a credit a game above 16)" in err[1]
        p.credits.grant("mapmaker", 3)
        rec, err = await p.create(USER, "1.1.1.1", {"map": "7", "games": 20, "bots": ["cheap", "cheap"], "cos": ["Andy", "Sami"]})
        assert err is None and rec["credits"] == 2 and p.credits.balance("mapmaker") == 1 and pt.big_run(rec)
        await p.cancel(rec["id"])   # nothing played: both back (at most what it cost)
        assert p.credits.balance("mapmaker") == 3
    run(go())


def test_two_outside_bots_play_each_other_and_juggermasters_games_are_never_training_data(tmp_path):
    async def go():
        p, t, reg = setup(tmp_path)
        for name, mode in (("juggermaster", "connect"), ("commanderwars", "connect")):
            reg.upsert({**ENTRY, "name": name, "mode": mode, "author": f"{name} author"})
        both = {"map": "7", "games": 2, "bots": ["juggermaster", "commanderwars"], "cos": ["Andy", "Sami"]}
        # Only once the VM worker says it plays two outside seats; an older one never gets such a game.
        assert (await p.create(USER, "1.1.1.1", both))[1][0] == 503
        assert await p.claim("offline", rules=pt.ALL_RULES, bots=["search", "jakeman", "outside", "outside2"]) is None
        rec, err = await p.create(USER, "1.1.1.1", both)
        assert err is None and rec["no_train"] is True
        assert [x["author"] for x in p.public(rec)["lineup"]] == ["juggermaster author", "commanderwars author"]
        assert not p._fits(rec, "offline", {"search"}, 1)
        j = [await p.claim("offline", rules=pt.ALL_RULES, bots=["search", "jakeman", "outside", "outside2"]) for _ in range(2)]
        assert [x["swap"] for x in j] == [False, True] and all(x["no_train"] for x in j)
        # Each seat's request goes to the bot playing it, the seats swapped in game 1.
        asked = []

        class Runner:
            async def ask(self, entry, body):
                asked.append(entry["name"])
                return {"type": "end_turn"}, None
        p.runner = Runner()
        for n, seat in ((0, "1"), (0, "2"), (1, "1"), (1, "2")):
            assert (await p.outside_act(rec["id"], n, {"state": {}}, seat))[0]
        assert asked == ["juggermaster", "commanderwars", "commanderwars", "juggermaster"]
        assert await p.outside_act(rec["id"], 0, {"state": {}}) == (None, "no seat")
        # JuggerMaster against any other bot: labeled never to train on, in the record and the stored game.
        for other in ("jakeman", "flakbot", "juggermaster"):
            r, err = await p.create(USER, "1.1.1.1", {**both, "bots": ["juggermaster", other]})
            assert err is None and p.public(r)["no_train"] is True, other
        r, _ = await p.create(USER, "1.1.1.1", {**both, "bots": ["commanderwars", "jakeman"]})
        assert "no_train" not in p.public(r)
        assert (await p.result(rec["id"], 0, game("1")))[0]
        assert json.loads(gzip.decompress(p.store.read_bytes(f"playtest/g/{rec['id']}-0.json.gz")))["meta"]["no_train"] is True
        # Its author agreed to playtests only: never the Arena.
        with pytest.raises(ValueError, match="playtests only"):
            reg.upsert({**ENTRY, "name": "juggermaster", "mode": "connect", "arena": True})
    run(go())


def test_registered_bots_are_refused_on_team_maps(tmp_path):
    async def go():
        import test_playtest as tp
        p, t, reg = setup(tmp_path)
        p.map_check = lambda m: tp.FOUR
        reg.upsert({**ENTRY, "name": "juggermaster", "label": "JuggerMaster", "mode": "connect"})
        await p.claim("offline", rules=pt.ALL_RULES, bots=tp.OPEN)
        assert (await p.create(USER, "1.1.1.1", {"map": "7", "games": 2, "bots": ["flakbot", "juggermaster"], "cos": "Andy"}))[1] == (
            422, "JuggerMaster plays 1v1 only; this map has 4 players.")
    run(go())


def test_two_outside_bots_prices(tmp_path):
    assert pb.pricing([]) == (8, 1) and pb.pricing([{"free_games": 16, "credit_per_game": 0.5}]) == (16, 0.5)
    assert pb.pricing([{"free_games": 16, "credit_per_game": 0.5}, {"name": "x"}]) == (8, 1)


def test_an_operated_bots_job_says_so_and_its_label_names_it(tmp_path):
    async def go():
        p, t, reg = setup(tmp_path)
        reg.upsert({**ENTRY, "name": "cw", "mode": "connect", "operated": True, "label": "Commander Wars AI"})
        rec, err = await p.create(USER, "1.1.1.1", {"map": "7", "games": 2, "bots": ["cw", "flakbot"], "cos": ["Andy", "Sami"]})
        assert err is None and rec["outside"]["label"] == "Commander Wars AI"
        j = await p.claim("offline", rules=pt.ALL_RULES, bots=["search", "outside"])
        assert j["lineup"][0] == {"kind": "outside", "name": "cw", "label": "Commander Wars AI", "operated": True}
        assert "operated" not in p.public(p.get(rec["id"]))["lineup"][0]
    run(go())


def test_a_request_whose_poll_answer_was_lost_comes_again_to_the_same_slot(tmp_path):
    """2026-12-24: a poll's answer lost on the way (battlelab.tv's proxy retried the poll) cost
    JuggerMaster its end of turn. A slot that polls again without answering gets its request again;
    another slot doesn't, and once answered it's gone."""
    async def go():
        p, _, reg = setup(tmp_path)
        runner = pb.HostedRunner(p, reg, "", 0, None, pb.Tokens(), {}, {}, {}, log=lambda *a: None)
        entry = {**ENTRY, "mode": "connect", "think_ms": 5000}
        ask = asyncio.ensure_future(runner._ask_worker(entry, None, {"game": "g1", "state": {}}))
        first = await runner.poll(entry, 1, slot="a-0")
        assert first and first["game"] == "g1"
        assert await runner.poll(entry, 0.05, slot="b-0") is None          # someone else's slot: nothing
        again = await runner.poll(entry, 1, slot="a-0")                     # the same slot, unanswered
        assert again and again["id"] == first["id"]
        assert runner.answer(entry, first["id"], {"action": {"type": "end_turn"}})
        action, why = await ask
        assert action == {"type": "end_turn"} and why is None
        assert await runner.poll(entry, 0.05, slot="a-0") is None           # answered: not handed out again
        assert await runner.poll(entry, 0.05) is None                       # no slot: as before
    run(go())


def test_a_bots_token_is_read_without_the_runners_session(monkeypatch):
    """An instance that isn't the lease holder has no runner session, and must still know the bots' tokens."""
    import base64
    status, calls = [200], []

    class Res:
        def __init__(self, doc, st):
            self.doc, self.status = doc, st

        async def json(self):
            return self.doc

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

    class Http:
        def __init__(self, **k):
            pass

        def get(self, url, headers=None):
            calls.append(url)
            if "metadata" in url:
                return Res({"access_token": "x"}, 200)
            return Res({"payload": {"data": base64.b64encode(b"t" * 20).decode()}}, status[0])

        async def close(self):
            calls.append("closed")
    monkeypatch.setattr(pb, "ClientSession", Http)
    t = [0.0]
    toks, e = pb.Tokens(env={}, clock=lambda: t[0]), {"name": "stub", "token_secret": "s"}

    async def go():
        assert await toks.get(e) == "t" * 20 and calls[-1] == "closed"
        t[0], status[0] = 10_000, 503
        assert await toks.get(e) == "t" * 20    # a hiccup keeps the last good token
        status[0] = 403
        assert await toks.get(e) is None        # a refusal doesn't
    run(go())
