import asyncio, gzip, json, sys, urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import app as appmod  # noqa: E402
import playtest as pt  # noqa: E402
import twitch_session as ts  # noqa: E402

# A tiny made-up terrain table: 1 plain, 2 Orange Star HQ, 3 Blue Moon HQ, 4 a neutral City, 5 OS City.
TERRAIN = {"1": {"name": "Plain"}, "2": {"name": "Orange Star HQ", "building": "HQ"}, "3": {"name": "Blue Moon HQ", "building": "HQ"},
           "4": {"name": "Neutral City", "building": "City"}, "5": {"name": "Orange Star City", "building": "City"}, "6": {"name": "Lab", "building": "Lab"}}
MAP = {"Name": "Test Map", "Author": "someone", "Terrain Map": [[2, 1], [4, 1], [3, 1]], "Predeployed Units": []}
LAB_MAP = {**MAP, "Name": "Lab Map", "Terrain Map": [[2, 6], [4, 1], [3, 1]]}
CHECK = {"ok": True, "width": 3, "height": 2, "errors": [], "armies": [
    {"code": "os", "country": "Orange Star", "hq": 1, "properties": 1, "units": 0},
    {"code": "bm", "country": "Blue Moon", "hq": 1, "properties": 1, "units": 0}]}


def board(day, current, city_owner, over=None):
    b = {"day": day, "start": {"day": day, "current": current, "funds_per_property": 1000,
                               "players": [{"id": 1}, {"id": 2}],
                               "buildings": [[0, 0, {"owner": 1, "terrain": 2}], [1, 0, {"owner": city_owner, "terrain": 4}],
                                             [2, 0, {"owner": 2, "terrain": 3}]]}}
    if over:
        b["over"] = over
    return b


def game(winner="1", last_day=3):
    turns = [board(1, 1, None), board(1, 2, None), board(2, 1, 1), board(2, 2, 2), board(3, 1, 1, {"winners": [winner], "message": "Bot wins"})]
    turns[-1]["steps"] = [{"type": "capture", "at": [2, 0], "capture": 0, "done": True, "new_owner": winner}]   # the Blue Moon HQ
    return gzip.compress(json.dumps({"format": "libaw-game", "turns": turns[: 2 * last_day - 1]}).encode())


def make(tmp_path, t=None):
    t = t or [1_000_000.0]
    async def fetch(mid):
        return MAP if mid == 7 else LAB_MAP if mid == 9 else None
    p = pt.Playtests(appmod.LocalStore(tmp_path), "awbw-replay", fetch_map=fetch, terrain=TERRAIN, cos=["Andy", "Sami", "No CO"],
                     clock=lambda: t[0], log=lambda *a: None)
    p.map_check = lambda m: CHECK
    return p, t


def test_the_form_offers_every_co_but_no_co(tmp_path):
    p = pt.Playtests(appmod.LocalStore(tmp_path), "awbw-replay", terrain=TERRAIN, cos=["Andy", "Flak", "No CO"])
    assert p.cos == ["Andy", "Flak"]


def test_map_ids_from_links():
    assert pt.map_id_of("https://awbw.amarriner.com/prevmaps.php?maps_id=58207") == 58207
    assert pt.map_id_of("58207") == 58207
    assert pt.map_id_of(" https://awbw.amarriner.com/design.php?maps_id=12&x=1 ") == 12
    assert pt.map_id_of("hello") is None


def test_policy():
    assert pt.policy(CHECK) is None
    assert pt.policy({**CHECK, "armies": CHECK["armies"] * 2}) == "This map has 4 players; playtests take 2-player maps only for now."
    assert "can't play" in pt.policy({**CHECK, "errors": ["terrain the engine doesn't know: 999"]})
    assert "up to" in pt.policy({**CHECK, "width": 50})
    no_hq = {**CHECK, "armies": [CHECK["armies"][0], {**CHECK["armies"][1], "hq": 0, "units": 0}]}
    assert "no HQ" in pt.policy(no_hq)
    # Lab maps: no HQ and no predeployed units, but Labs (AWBW maps 161635, 58631)
    lab_only = {**CHECK, "armies": [CHECK["armies"][0], {**CHECK["armies"][1], "hq": 0, "units": 0, "labs": 2}]}
    assert pt.policy(lab_only) is None


def test_stats_and_report():
    st = pt.game_stats(json.loads(gzip.decompress(game())), pt.terrain_kinds(TERRAIN))
    assert st["winner"] == "1" and st["day"] == 3 and st["reason"] == "HQ captured"
    assert st["series"]["1"] == {"1": [1, 1000, 0], "2": [1, 1000, 0]}
    assert st["series"]["2"] == {"1": [2, 2000, 0], "2": [1, 1000, 0]}
    assert st["captures"] == [[1, 0, 3, 4]]   # neutral -> 1 -> 2 -> 1
    rec = {"slots": [{"state": "done", "stats": st}, {"state": "done", "stats": {**st, "winner": None, "day": 5}}]}
    r = pt.report(rec, {4: "Neutral City"})
    assert r["wins"] == {"1": 1, "2": 0, "draw": 1} and r["first_player_rate"] == 0.5 and r["avg_day"] == 4.0
    assert r["contested"][0] == {"x": 1, "y": 0, "captures": 6, "terrain": "Neutral City"}
    assert r["captured"] == r["contested"]
    assert r["series"]["days"] == [1, 2, 3] and r["series"]["income"]["1"] == [1000, 2000, 2000]


def test_an_edited_map_is_fetched_again_and_old_copies_stay(tmp_path):
    """A map maker edits the map between playtests: the next playtest after MAP_FRESH plays the new
    version, a queued one keeps its own, and the replay page's copy (old games) is never replaced."""
    async def go():
        t = [1_000_000.0]
        live, calls = [MAP], []
        async def fetch(mid):
            calls.append(mid)
            return live[0]
        p = pt.Playtests(appmod.LocalStore(tmp_path), "awbw-replay", fetch_map=fetch, terrain=TERRAIN, cos=["Andy"],
                         clock=lambda: t[0], log=lambda *a: None)
        seen = []
        p.map_check = lambda m: seen.append(m["Name"]) or CHECK
        u = {"id": "op", "login": "op"}
        old, _ = await p.create(u, "1.2.3.4", {"map": "7", "games": 2})
        assert calls == [7] and old["map"]["v"] == pt.Playtests.map_version(MAP)
        edited = {**MAP, "Name": "Test Map v2"}
        live[0] = edited
        t[0] += pt.MAP_FRESH - 1                        # within the window: the copy is reused, AWBW isn't asked
        assert (await p.map_info(7))[0]["Name"] == "Test Map" and calls == [7]
        t[0] += 2                                       # past it: one fetch, the new version
        new, _ = await p.create(u, "1.2.3.4", {"map": "7", "games": 2})
        assert calls == [7, 7] and new["map"]["name"] == "Test Map v2" and new["map"]["v"] == pt.Playtests.map_version(edited)
        assert seen == ["Test Map", "Test Map v2"]      # the map check ran again on the new version
        assert (await p.map_info(7))[0]["Name"] == "Test Map v2" and calls == [7, 7]
        jobs = {j["id"]: j for j in [await p.claim("offline") for _ in range(4)] if j}
        assert jobs[old["id"]]["map"]["Name"] == "Test Map" and jobs[new["id"]]["map"]["Name"] == "Test Map v2"
        assert json.loads(p.store.read("awbw/maps/7.json"))["Name"] == "Test Map"   # the replay page's copy
        # AWBW down past the window: the kept copy stands in, and AWBW isn't asked again for an hour.
        live[0] = None
        t[0] += pt.MAP_FRESH + 1
        assert (await p.map_info(7))[0]["Name"] == "Test Map v2" and calls == [7, 7, 7]
        assert (await p.map_info(7))[0]["Name"] == "Test Map v2" and calls == [7, 7, 7]
    asyncio.run(go())


def test_queue_claims_results_and_limits(tmp_path):
    async def go():
        p, t = make(tmp_path)
        u = {"id": "42", "login": "ada"}
        rec, err = await p.create(u, "1.2.3.4", {"map": "https://awbw.amarriner.com/prevmaps.php?maps_id=7", "cos": ["Sami", "Andy"], "games": 2})
        assert err is None and rec["map"]["name"] == "Test Map" and rec["by"] == {"twitch_id": "42", "login": "ada"}
        assert json.loads(p.store.read("awbw/maps/7.json"))["Name"] == "Test Map"   # fetched once, kept
        assert (await p.create(u, "1.2.3.4", {"map": "7", "cos": ["Nobody", "Andy"]}))[1][0] == 400
        assert (await p.create(u, "1.2.3.4", {"map": "8"}))[1][0] == 502            # AWBW has no such map
        # Game 1 (slot 1) goes offline; slot 0 waits for the stream.
        j = await p.claim("offline")
        assert j["n"] == 1 and j["swap"] and j["cos"] == ["Sami", "Andy"] and j["map"]["Name"] == "Test Map"
        assert await p.claim("offline") is None
        js = await p.claim("stream", game=123)
        assert js["n"] == 0 and js["featured"] and p.get(rec["id"])["feature"] == {"state": "live", "game": 123}
        assert p.public(p.get(rec["id"]))["by"] == "ada"
        assert (await p.result(rec["id"], 1, game("2")))[0]
        assert (await p.result(rec["id"], 0, game("1")))[0]
        done = p.get(rec["id"])
        assert done["status"] == "done" and done["report"]["wins"] == {"1": 1, "2": 1, "draw": 0}
        assert rec["id"] not in p.recs and p.store.read_bytes(f"playtest/g/{rec['id']}-0.json.gz")
        # The rest of the day's allowance, then the daily limit.
        for _ in range(pt.DAILY - 1):
            assert (await p.create(u, "1.2.3.4", {"map": "7"}))[1] is None
        assert (await p.create(u, "5.6.7.8", {"map": "7"}))[1][0] == 429
        # A restart picks up what's still queued.
        again, _ = make(tmp_path, t)
        again.load()
        assert len(again.recs) == pt.DAILY - 1
    asyncio.run(go())


def test_feature_slot_goes_offline_after_the_wait_and_queue_cap(tmp_path):
    async def go():
        p, t = make(tmp_path)
        recs = []
        for i in range(pt.QUEUE_CAP):
            rec, err = await p.create({"id": str(i), "login": f"u{i}"}, f"ip{i}", {"map": "7", "games": 2})
            assert err is None
            recs.append(rec)
        assert (await p.create({"id": "x", "login": "x"}, "ipx", {"map": "7"}))[1][0] == 503
        a = await p.claim("offline")
        assert (a["id"], a["n"]) == (recs[0]["id"], 1)
        b = await p.claim("offline")
        assert (b["id"], b["n"]) == (recs[1]["id"], 1)       # the first's game 0 waits for the stream
        t[0] += pt.FEATURE_WAIT + 1
        c = await p.claim("offline")
        assert (c["id"], c["n"]) == (recs[0]["id"], 0) and not c["featured"]
        # A claim never answered goes back in the queue.
        t[0] += pt.CLAIM_TTL["offline"] + 1
        d = await p.claim("offline")
        assert d["id"] == recs[0]["id"]
        assert await p.fail(d["id"], d["n"], "boom")
    asyncio.run(go())


def test_session_cookie_and_back():
    c = ts.make_cookie("k", "42", "ada", now=1000)
    assert ts.read_cookie("k", c, now=1001) == {"id": "42", "login": "ada"}
    assert ts.read_cookie("other", c, now=1001) is None
    assert ts.read_cookie("k", c, now=1000 + ts.SESSION_DAYS * 86400 + 1) is None
    assert ts.read_cookie("k", c[:-1] + ("0" if c[-1] != "0" else "1"), now=1001) is None
    assert ts.back_of("/maps/playtest?id=abc") == "/maps/playtest?id=abc"
    assert ts.back_of("https://evil.example/maps/playtest") == "/maps/playtest"
    assert ts.back_of("//evil.example") == "/maps/playtest"


def test_routes_signin_redirect_and_closed_form(tmp_path):
    from aiohttp.test_utils import TestClient, TestServer
    async def go():
        a = appmod.make_app(store=appmod.LocalStore(tmp_path), background=False)
        async with TestClient(TestServer(a)) as c:
            me = await (await c.get("/playtest/api/me")).json()
            assert me["signin_ready"] is False and me["user"] is None and me["cap"] == pt.QUEUE_CAP
            r = await c.post("/playtest/api/new", json={"map": "7"})
            assert r.status == 401
            assert (await c.get("/playtest/api/p/0123456789.json")).status == 404
            assert (await c.post("/playtest/work/claim", json={"worker": "offline"})).status == 401
            assert (await c.get("/maps/playtest")).status == 200
    asyncio.run(go())


def test_twitch_start_redirects_with_fixed_callback(tmp_path, monkeypatch):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    async def go():
        a = web.Application()
        ts.setup(a, "k", "cid", "csecret", origin="https://battlelab.tv")
        async with TestClient(TestServer(a)) as c:
            r = await c.get("/auth/twitch/start?back=/maps/playtest", allow_redirects=False)
            assert r.status == 302
            loc = r.headers["Location"]
            assert loc.startswith("https://id.twitch.tv/oauth2/authorize?")
            assert "redirect_uri=https://battlelab.tv/auth/twitch/callback" in urllib.parse.unquote(loc) and "csecret" not in loc
            assert "bl_oauth=" in r.headers.get("Set-Cookie", "")
            bad = await c.get("/auth/twitch/callback?code=x&state=nope", allow_redirects=False)
            assert bad.status == 302 and bad.headers["Location"] == "/maps/playtest?signin=failed"
    asyncio.run(go())


def test_opt_out_keeps_game_one_off_the_stream(tmp_path):
    async def go():
        p, t = make(tmp_path)
        rec, err = await p.create({"id": "7", "login": "mapper"}, "ip7", {"map": "7", "games": 2, "feature": False})
        assert err is None and p.get(rec["id"])["feature"]["state"] == "off"
        assert await p.claim("stream", game=5) is None            # the stream never gets it
        a = await p.claim("offline")
        b = await p.claim("offline")
        assert sorted([a["n"], b["n"]]) == [0, 1] and not a["featured"] and not b["featured"]
        assert p.public(p.get(rec["id"]))["feature"]["state"] == "off"
    asyncio.run(go())


def test_high_funds_and_fog_options(tmp_path):
    async def go():
        p, t = make(tmp_path)
        u = {"id": "9", "login": "hf"}
        for bad in ({"funds": 5000}, {"funds": "lots"}, {"funds": True}, {"fog": "yes"}):
            assert (await p.create(u, "ip9", {"map": "7", **bad}))[1][0] == 400
        rec, err = await p.create(u, "ip9", {"map": "7", "games": 2, "funds": "1500", "fog": True})
        assert err is None and (rec["rules"]["funds"], rec["rules"]["fog"]) == (1500, True)
        assert (p.public(p.get(rec["id"]))["rules"]["funds"], p.public(p.get(rec["id"]))["rules"]["fog"]) == (1500, True)
        # Both games, seats swapped, carry the same rules (the mirrored set); the stream's too.
        assert await p.claim("offline") is None and await p.claim("stream", game=1, rules=["funds"]) is None   # old workers
        a = await p.claim("offline", rules=["funds", "fog"])
        b = await p.claim("stream", game=1, rules=["funds", "fog"])
        assert (a["n"], a["swap"], b["n"], b["swap"]) == (1, True, 0, False)
        assert all((j["funds"], j["fog"]) == (1500, True) for j in (a, b))
        # Default: standard funds, no fog; a record from before the options reads the same.
        rec2, _ = await p.create(u, "ip9", {"map": "7", "games": 2})
        std = {"funds": 1000, "fog": False, "banned": ["Stealth", "Black Bomb"], "lab_units": []}
        assert rec2["rules"] == std
        old = {k: v for k, v in rec2.items() if k != "rules"}
        assert pt.rules_of(old) == std and p.public(old)["rules"] == std
    asyncio.run(go())


def test_income_scales_with_funds_per_property():
    doc = json.loads(gzip.decompress(game()))
    for tb in doc["turns"]:
        tb["start"]["funds_per_property"] = 3000
    st = pt.game_stats(doc, pt.terrain_kinds(TERRAIN))
    assert st["series"]["2"] == {"1": [2, 6000, 0], "2": [1, 3000, 0]}


def test_visibility_levels(tmp_path):
    async def go():
        p, t = make(tmp_path)
        u = {"id": "42", "login": "ada"}
        assert (await p.create(u, "ip1", {"map": "7", "visibility": "secret"}))[1][0] == 400
        pub, _ = await p.create(u, "ip1", {"map": "7", "games": 2})
        unl, _ = await p.create(u, "ip1", {"map": "7", "games": 2, "feature": False})   # the old opt-out
        assert (pub["visibility"], pub["feature"]["state"]) == ("public", "waiting")
        assert (unl["visibility"], unl["feature"]["state"]) == ("unlisted", "off")
        p.limits = (pt.today(t[0]), {"user": {}, "ip": {}})
        prv, _ = await p.create(u, "ip1", {"map": "7", "games": 2, "visibility": "private"})
        assert (prv["visibility"], prv["feature"]["state"]) == ("private", "off")
        assert [pt.listed(r) for r in (pub, unl, prv)] == [True, False, False]
        # Only the public one is offered to the stream.
        js = await p.claim("stream", game=9)
        assert js["id"] == pub["id"] and await p.claim("stream", game=10) is None
        # Old records: unlisted if kept off the stream, else public.
        assert pt.visibility_of({"feature": {"state": "off"}}) == "unlisted" and pt.visibility_of({"feature": {"state": "done"}}) == "public"
        assert pt.may_see(prv, u) and not pt.may_see(prv, None) and not pt.may_see(prv, {"id": "7", "login": "eve"})
        assert pt.may_see(prv, None, operator=True) and pt.may_see(unl, None)
    asyncio.run(go())


def test_private_playtest_routes_404_for_others(tmp_path):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    async def go():
        p, t = make(tmp_path)
        users = {"ada": {"id": "42", "login": "ada"}, "eve": {"id": "7", "login": "eve"}}
        a = web.Application()
        pt.routes(a, p, lambda r: users.get(r.headers.get("X-Test-User")), worker_token="tok", signin_ready=lambda: True)
        async with TestClient(TestServer(a)) as c:
            async def new(user, vis):
                r = await c.post("/playtest/api/new", json={"map": "7", "games": 2, "visibility": vis}, headers={"X-Test-User": user})
                return (await r.json())["id"]
            prv, unl = await new("ada", "private"), await new("ada", "unlisted")
            for n in (0, 1):
                assert (await p.result(prv, n, game("1")))[0] and (await p.result(unl, n, game("1")))[0]
            for path in (f"/playtest/api/p/{prv}.json", f"/playtest/api/p/{prv}/game/0.json"):
                assert (await c.get(path)).status == 404                                       # signed out
                assert (await c.get(path, headers={"X-Test-User": "eve"})).status == 404        # someone else
                ok = await c.get(path, headers={"X-Test-User": "ada"})                          # the requester
                assert ok.status == 200 and "public" not in ok.headers.get("Cache-Control", "")
                assert (await c.get(path, headers={"Authorization": "Bearer tok"})).status == 200   # the operator
            got = await (await c.get(f"/playtest/api/p/{prv}.json", headers={"X-Test-User": "ada"})).json()
            assert got["visibility"] == "private" and got["report"]["games"] == 2
            for path in (f"/playtest/api/p/{unl}.json", f"/playtest/api/p/{unl}/game/1.json"):
                assert (await c.get(path)).status == 200                                       # unlisted: the link is enough
    asyncio.run(go())


def test_operator_tests_skip_the_daily_limits(tmp_path):
    async def go():
        p, t = make(tmp_path)
        op = {"id": "operator", "login": "battle-lab-test"}
        for _ in range(pt.DAILY + 1):
            assert (await p.create(op, "vm", {"map": "7", "games": 2}))[1] is None
    asyncio.run(go())


def test_mine_and_recent_lists(tmp_path):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    async def go():
        p, t = make(tmp_path)
        ada, eve = {"id": "42", "login": "ada"}, {"id": "7", "login": "eve"}
        ids = {}
        for who, vis in ((ada, "public"), (ada, "unlisted"), (eve, "private"), (eve, "public")):
            t[0] += 10
            p.limits = (pt.today(t[0]), {"user": {}, "ip": {}})
            rec, err = await p.create(who, "ip", {"map": "7", "games": 2, "visibility": vis})
            assert err is None
            ids[(who["login"], vis)] = rec["id"]
        rec, _ = await p.create(ada, "ip", {"map": "7", "games": 2, "visibility": "private"})
        ids[("ada", "private")] = rec["id"]
        recent = [x["id"] for x in p.recent()]
        assert recent == [ids[("eve", "public")], ids[("ada", "public")]]   # public only, newest first
        assert all(x["visibility"] == "public" and "twitch_id" not in x for x in p.recent())
        mine = p.mine(ada)
        assert [x["id"] for x in mine] == [ids[("ada", "private")], ids[("ada", "unlisted")], ids[("ada", "public")]]
        assert mine[0]["map"]["name"] == "Test Map" and mine[0]["rules"]["funds"] == 1000
        # Restarted: the lists come back from the store.
        again, _ = make(tmp_path, t)
        again.load()
        assert [x["id"] for x in again.recent()] == recent and len(again.mine(eve)) == 2
        users = {"ada": ada, "eve": eve}
        a = web.Application()
        pt.routes(a, p, lambda r: users.get(r.headers.get("X-Test-User")), worker_token="tok", signin_ready=lambda: True)
        async with TestClient(TestServer(a)) as c:
            assert (await c.get("/playtest/api/mine")).status == 401
            got = await (await c.get("/playtest/api/mine", headers={"X-Test-User": "eve"})).json()
            assert sorted(x["id"] for x in got["playtests"]) == sorted([ids[("eve", "private")], ids[("eve", "public")]])
            rc = await (await c.get("/playtest/api/recent", headers={"X-Test-User": "ada"})).json()
            assert [x["id"] for x in rc["playtests"]] == recent
    asyncio.run(go())


def test_unit_bans_and_lab_units(tmp_path):
    async def go():
        p, t = make(tmp_path)
        op = {"id": "operator", "login": "t"}
        for bad in ({"banned": ["Zeppelin"]}, {"banned": "Bomber"}, {"banned": list(pt.UNITS)}, {"lab_units": ["Nope"]}):
            assert (await p.create(op, "ip", {"map": "7", **bad}))[1][0] == 400
        rec, err = await p.create(op, "ip", {"map": "7", "games": 2, "banned": ["Bomber", "Stealth", "Bomber"], "lab_units": ["Tank"]})
        assert err is None and rec["rules"]["banned"] == ["Bomber", "Stealth"]
        assert rec["rules"]["lab_units"] == []                       # no Lab on the map: ignored
        lab, _ = await p.create(op, "ip", {"map": "9", "games": 2, "lab_units": ["Mega Tank", "Neotank"]})
        assert lab["rules"]["lab_units"] == ["Neotank", "Mega Tank"]
        dflt, _ = await p.create(op, "ip", {"map": "9", "games": 2, "lab_units": []})
        assert dflt["rules"]["lab_units"] == [] and pt.needs(dflt) == set()   # the default: a standard playtest
        assert pt.needs(rec) == {"units"} and pt.needs(lab) == {"units"}
    asyncio.run(go())


def test_units_jobs_and_gating(tmp_path):
    async def go():
        p, t = make(tmp_path)
        op = {"id": "operator", "login": "t"}
        rec, _ = await p.create(op, "ip", {"map": "9", "games": 2, "banned": ["Bomber"], "lab_units": ["Neotank"], "visibility": "unlisted"})
        assert await p.claim("offline") is None and await p.claim("offline", rules=["funds", "fog"]) is None
        a = await p.claim("offline", rules=["funds", "fog", "units"])
        b = await p.claim("offline", rules=["funds", "fog", "units"])
        assert {a["n"], b["n"]} == {0, 1}
        assert all((j["banned"], j["lab_units"]) == (["Bomber"], ["Neotank"]) for j in (a, b))
    asyncio.run(go())


def test_operator_test_playtests_stay_out_of_recent(tmp_path):
    async def go():
        p, t = make(tmp_path)
        op = {"id": "operator", "login": "battle-lab-test"}
        a, _ = await p.create(op, "vm", {"map": "7", "games": 2})
        assert a["visibility"] == "unlisted"
        b, _ = await p.create(op, "vm", {"map": "7", "games": 2, "visibility": "public"})
        assert b["visibility"] == "public" and p.recent() == []
    asyncio.run(go())


def test_map_route_says_whether_there_is_a_lab(tmp_path):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    async def go():
        p, t = make(tmp_path)
        a = web.Application()
        pt.routes(a, p, lambda r: {"id": "1", "login": "a"} if r.headers.get("X-Test-User") else None, worker_token="tok", signin_ready=lambda: True)
        async with TestClient(TestServer(a)) as c:
            assert (await c.get("/playtest/api/map?m=9")).status == 401
            h = {"X-Test-User": "a"}
            assert (await (await c.get("/playtest/api/map?m=9", headers=h)).json())["lab"] is True
            assert (await (await c.get("/playtest/api/map?m=7", headers=h)).json())["lab"] is False
            assert (await c.get("/playtest/api/map?m=8", headers=h)).status == 502
    asyncio.run(go())


def test_browser_games_and_signed_out_maps_wait_for_their_setting(tmp_path, monkeypatch):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    async def go():
        p, t = make(tmp_path)
        asked, fetch = [], p.fetch_map
        async def counted(mid):
            asked.append(mid)
            return await fetch(mid)
        p.fetch_map = counted
        a = web.Application()
        pt.routes(a, p, lambda r: {"id": "1", "login": "a"} if r.headers.get("X-Test-User") else None, worker_token="tok", signin_ready=lambda: True)
        async with TestClient(TestServer(a)) as c:
            async def get(url, **h):
                r = await c.get(f"/playtest/api/{url}", headers=h)
                return r.status, await r.json()
            user = {"X-Test-User": "a"}
            assert (await get("me"))[1]["local_bots"] == [] and "local" not in (await get("map?m=7&full=1", **user))[1]
            assert (await get("map?m=7&full=1"))[0] == 401       # off: as it was
            monkeypatch.setattr(pt, "LOCAL", True)
            assert {b["id"] for b in (await get("me"))[1]["local_bots"]} == set(pt.OPEN_BOTS)
            n = len(asked)
            t[0] += pt.MAP_FRESH + 1
            st, d = await get("map?m=7&full=1")     # the copy we have, however old
            assert st == 200 and d["local"] == {"v": pt.Playtests.map_version(MAP), "problem": None, "map": {"Terrain Map": MAP["Terrain Map"], "Predeployed Units": []}}
            assert "local" not in (await get("map?m=7"))[1]
            st, d = await get("map?m=9&full=1")
            assert st == 401 and "Sign in" in d["error"] and len(asked) == n     # AWBW wasn't asked
            p.store.write("awbw/maps/11.json", json.dumps(MAP))       # a replay's copy will do
            st, d = await get("map?m=11&full=1")
            assert st == 200 and d["local"]["v"] == pt.Playtests.map_version(MAP) and len(asked) == n
            assert (await get("map?m=9&full=1", **user))[0] == 200 and asked[-1] == 9
            assert (await c.post("/playtest/api/new", json={"map": "7", "games": 2})).status == 401       # our servers still need an account
    asyncio.run(go())


def test_signed_out_map_lookups_are_limited_before_anything_is_read(tmp_path, monkeypatch):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    monkeypatch.setattr(pt, "LOCAL", True)
    now = [0.0]
    monkeypatch.setattr(pt.GuestMaps.__init__, "__defaults__", (lambda: now[0],))
    async def go():
        p, t = make(tmp_path)
        p.store.write("awbw/maps/11.json", json.dumps(MAP))
        reads, read, busy, most = [], p.store.read, [0], [0]
        p.store.read = lambda k: reads.append(k) or read(k)
        checked = p.checked
        async def slow(*a):
            busy[0] += 1
            most[0] = max(most[0], busy[0])
            await asyncio.sleep(0.02)
            busy[0] -= 1
            return await checked(*a)
        p.checked = slow
        a = web.Application()
        pt.routes(a, p, lambda r: {"id": "1", "login": "a"} if r.headers.get("X-Test-User") else None, worker_token="tok", signin_ready=lambda: True)
        async with TestClient(TestServer(a)) as c:
            async def get(ip, **h):
                r = await c.get("/playtest/api/map?m=11&full=1", headers={"X-Forwarded-For": ip, **h})
                return r.status, r.headers.get("Retry-After"), await r.json()
            for _ in range(pt.GuestMaps.EACH):      # one address
                now[0] += 1
                assert (await get("1.1.1.1"))[0] == 200
            now[0] += 1
            n = len(reads)
            st, wait, d = await get("1.1.1.1")
            assert st == 429 and 500 < int(wait) <= 600 and "Try again in" in d["error"] and len(reads) == n
            assert (await get("1.1.1.1", **{"X-Test-User": "a"}))[0] == 200      # not for people who are signed in
            now[0] += 1
            got = await asyncio.gather(*(get(f"2.2.2.{i}") for i in range(12)))      # everyone together, by made-up addresses
            assert sorted(x[0] for x in got) == [200] * pt.GuestMaps.ALL + [429] * (12 - pt.GuestMaps.ALL)
            assert {x[1] for x in got if x[0] == 429} == {"1"} and most[0] <= pt.GuestMaps.AT_ONCE
            now[0] += 600
            assert (await get("1.1.1.1"))[0] == 200
        g = pt.GuestMaps(clock=lambda: now[0])
        for i in range(3 * g.ADDRESSES):
            now[0] += 1
            assert g.wait(str(i)) == 0
        assert len(g.by) == g.ADDRESSES
    asyncio.run(go())


def test_map_route_names_the_seats_and_refuses_four_players(tmp_path):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    four = {**CHECK, "armies": CHECK["armies"] + [{"code": "ge", "country": "Green Earth", "hq": 1}, {"code": "yc", "country": "Yellow Comet", "hq": 1}]}
    async def go():
        p, t = make(tmp_path)
        runs = []
        p.map_check = lambda m: runs.append(m["Name"]) or (four if m["Name"] == "Lab Map" else CHECK)
        a = web.Application()
        pt.routes(a, p, lambda r: {"id": "1", "login": "a"}, worker_token="tok", signin_ready=lambda: True)
        async with TestClient(TestServer(a)) as c:
            d = await (await c.get("/playtest/api/map?m=https://awbw.amarriner.com/prevmaps.php?maps_id=7")).json()
            assert d["name"] == "Test Map" and d["author"] == "someone" and d["problem"] is None
            assert d["armies"] == [{"code": "os", "country": "Orange Star"}, {"code": "bm", "country": "Blue Moon"}]
            await c.get("/playtest/api/map?m=7")
            assert runs == ["Test Map"]   # checked once
            d = await (await c.get("/playtest/api/map?m=9")).json()
            assert len(d["armies"]) == 4 and d["problem"] == "This map has 4 players; playtests take 2-player maps only for now."
            r = await c.post("/playtest/api/new", json={"map": "9", "games": 2})
            assert r.status == 422 and (await r.json())["error"] == d["problem"]
            assert (await c.get("/playtest/api/map?m=hello")).status == 400
    asyncio.run(go())


def test_progress_then_result_and_cancel(tmp_path):
    async def go():
        p, t = make(tmp_path)
        op = {"id": "operator", "login": "t"}
        rec, _ = await p.create(op, "ip", {"map": "7", "games": 2})
        j = await p.claim("offline")
        live = gzip.compress(json.dumps({"format": "libaw-game", "turns": [board(1, 1, None)], "meta": {"live": True, "day": 1, "odds": {"1": 0.64, "2": 0.36, "x": "y"}}}).encode())
        assert (await p.progress(rec["id"], 1 - j["n"], live))[0] is False      # not claimed
        assert (await p.progress(rec["id"], j["n"], live))[0]
        assert p.public(p.get(rec["id"]))["slots"][j["n"]]["live_day"] == 1
        assert p.public(p.get(rec["id"]))["slots"][j["n"]]["live_odds"] == {"1": 0.64, "2": 0.36}
        assert json.loads(gzip.decompress(p.store.read_bytes(f"playtest/g/{rec['id']}-{j['n']}.json.gz")))["meta"]["live"]
        assert (await p.result(rec["id"], j["n"], game("1")))[0]
        assert (await p.progress(rec["id"], j["n"], live))[0] is False          # a late snapshot never replaces the result
        assert "meta" not in json.loads(gzip.decompress(p.store.read_bytes(f"playtest/g/{rec['id']}-{j['n']}.json.gz")))
        assert await p.cancel(rec["id"])
        c = p.get(rec["id"])
        assert c["status"] == "cancelled" and [s["state"] for s in c["slots"]].count("cancelled") == 1
        assert await p.claim("offline") is None
    asyncio.run(go())


def test_game_counts_mirrored_pairs_and_daily_cost(tmp_path):
    async def go():
        p, t = make(tmp_path)
        u = {"id": "8", "login": "eight"}
        for bad in (3, 5, 10, 0, True, "x"):
            assert (await p.create(u, "ip", {"map": "7", "games": bad}))[1][0] == 400
        rec, err = await p.create(u, "ip", {"map": "7", "games": 8})
        assert err is None and len(rec["slots"]) == 8 and p.left_today("8") == pt.DAILY - 2   # 8 games count as 2
        assert [x["swap"] for x in p.public(rec)["slots"]] == [False, True] * 4                 # seats mirrored in pairs
        six, _ = await p.create(u, "ip", {"map": "7", "games": "6"})
        assert len(six["slots"]) == 6 and p.left_today("8") == pt.DAILY - 4
        four, _ = await p.create(u, "ip", {"map": "7"})
        assert len(four["slots"]) == 4 and p.left_today("8") == pt.DAILY - 5                    # the default: 4, counts 1
        for _ in range(pt.DAILY - 6):
            assert (await p.create(u, "ip2", {"map": "7", "games": 2}))[1] is None
        err = (await p.create(u, "ip2", {"map": "7", "games": 8}))[1]
        assert err[0] == 429 and "1 left" in err[1]                                              # 1 left: 8 games won't fit
        assert (await p.create(u, "ip2", {"map": "7", "games": 4}))[1] is None
        op = {"id": "operator", "login": "battle-lab-test"}
        assert (await p.create(op, "vm", {"map": "7", "games": 8}))[1] is None                  # the operator: no limit
    asyncio.run(go())


def test_job_of_a_claimed_game(tmp_path):
    async def go():
        p, t = make(tmp_path)
        op = {"id": "operator", "login": "battle-lab-test"}
        rec, _ = await p.create(op, "vm", {"map": "7", "games": 4})
        assert await p.job_of(rec["id"], 1) is None                 # not claimed yet
        j = await p.claim("offline")
        got = await p.job_of(rec["id"], j["n"])
        assert got == j and got["map"]["Name"] == "Test Map"
        assert await p.job_of(rec["id"], 9) is None and await p.job_of("0000000000", 1) is None
    asyncio.run(go())


def test_cloudrun_backend_claims_and_starts_one_execution_per_playtest(tmp_path):
    async def go():
        p, t = make(tmp_path)
        p.backend = "cloudrun"
        op = {"id": "operator", "login": "battle-lab-test"}
        a, _ = await p.create(op, "vm", {"map": "7", "games": 8, "visibility": "unlisted"})   # unlisted: no stream game
        b, _ = await p.create(op, "vm", {"map": "7", "games": 4, "visibility": "unlisted", "fog": True})
        assert await p.claim("offline") is None                     # the VM worker gets nothing
        runs = []
        async def run(pid, ns):
            runs.append((pid, ns))
            return f"executions/{pid}"
        cr = pt.CloudRunner(p, run, max_games=10, log=lambda *x: None)
        await cr.tick()
        assert runs == [(a["id"], list(range(8))), (b["id"], [0, 1])] and cr.in_flight() == 10
        await cr.tick()
        assert len(runs) == 2                                        # full: nothing more until games finish
        assert (await p.result(a["id"], 3, game("1")))[0]
        await cr.tick()
        assert runs[-1] == (b["id"], [2]) and cr.in_flight() == 10
        assert await p.job_of(b["id"], 2) is not None
        # A failed start puts the games back in the queue.
        async def broken(pid, ns):
            raise RuntimeError("403")
        assert (await p.result(a["id"], 4, game("1")))[0]
        await pt.CloudRunner(p, broken, max_games=10, log=lambda *x: None).tick()
        s = p.get(b["id"])["slots"][3]
        assert s["state"] == "pending" and s["tries"] == 1
    asyncio.run(go())


def test_house_bots_flakbot_public_variants_operator_only(tmp_path):
    async def go():
        p, t = make(tmp_path)
        u, op = {"id": "42", "login": "ada"}, {"id": "operator", "login": "battle-lab-test"}
        # The default (nothing picked) is FlakBot, played by its current variant (the search AI); it may be featured.
        d, err = await p.create(u, "1.2.3.4", {"map": "7", "games": 2})
        assert err is None and d["lineup"] == [{"house": "flakbot", "variant": pt.FLAKBOT_VARIANT, "name": "FlakBot 53"}] * 2
        assert pt.brain_of(d) == "search" and d["feature"]["state"] == "waiting"
        f, err = await p.create(u, "1.2.3.4", {"map": "7", "games": 2, "bots": ["flakbot", "flakbot"], "visibility": "unlisted"})
        assert err is None and f["lineup"] == d["lineup"]
        # The variants are the operator's only.
        assert (await p.create(u, "1.2.3.4", {"map": "7", "bot": "learned"}))[1][0] == 400
        assert (await p.create(op, "op", {"map": "7", "bot": "learned", "fog": True}))[1][0] == 400
        assert (await p.create(op, "op", {"map": "7", "bot": "learned", "banned": []}))[1][0] == 400
        ln, err = await p.create(op, "op", {"map": "7", "games": 2, "bot": "learned", "funds": 2000})
        assert err is None and pt.brain_of(ln) == "learned" and ln["feature"]["state"] == "off" and "bot" not in ln
        g, err = await p.create(op, "op", {"map": "7", "games": 2, "bot": "greedy", "banned": ["Bomber"]})
        assert err is None and pt.brain_of(g) == "greedy"
        assert (await p.create(u, "1.2.3.4", {"map": "7", "bot": "nope"}))[1][0] == 400
        # A worker from before the choice (no "bots") gets only the search AI's games; the job names the variant.
        j = await p.claim("offline", rules=pt.ALL_RULES)
        assert j["id"] == d["id"] and j["bot"] == "search" and j["lineup"][0] == {"kind": "house", "id": "search", "label": "FlakBot 53", "note": pt.FLAKBOTS["flakbot"]["note"]}
        await p.claim("offline", rules=pt.ALL_RULES); await p.claim("offline", rules=pt.ALL_RULES)
        assert await p.claim("offline", rules=pt.ALL_RULES) is None
        t[0] += pt.FEATURE_WAIT + 1
        assert (await p.claim("stream", game=1, bots=["learned", "greedy"])) is None
        j = await p.claim("offline", rules=pt.ALL_RULES, bots=["greedy"])
        assert j["id"] == g["id"] and j["bot"] == "greedy" and j["banned"] == ["Bomber"]
        j = await p.claim("offline", rules=pt.ALL_RULES, bots=["learned"])
        assert j["id"] == ln["id"] and j["bot"] == "learned" and j["funds"] == 2000 and j["lineup"][0]["label"] == "Learned AI"
        # The page sees FlakBot, never the variant; lists carry the labels; a record from before is FlakBot (search).
        pub = p.public(p.get(d["id"]))
        assert pub["lineup"][0]["id"] == "flakbot" and pub["lineup"][0]["label"] == "FlakBot 53"
        assert {x["id"]: x["lineup"] for x in p.recent()} == {d["id"]: ["FlakBot 53", "FlakBot 53"]}   # operator runs aren't listed
        old = {k: v for k, v in p.get(d["id"]).items() if k != "lineup"}
        assert pt.lineup_of(old) == [{"house": "flakbot", "variant": "search"}] * 2 and pt.brain_of({"bot": {"name": "x"}}) is None
        assert [(b["id"], b["label"]) for b in pt.house_bots()] == [("flakbot", "FlakBot 53")]
    asyncio.run(go())


def test_cloudrun_backend_leaves_vm_only_bots_to_the_vm(tmp_path):
    async def go():
        p, t = make(tmp_path)
        p.backend = "cloudrun"
        u = {"id": "operator", "login": "op"}
        s, _ = await p.create(u, "1.2.3.4", {"map": "7", "games": 2, "visibility": "unlisted"})
        ln, _ = await p.create(u, "1.2.3.4", {"map": "7", "games": 2, "bot": "learned"})
        # The VM worker gets the learned games only; Cloud Run gets the search AI's only.
        j = await p.claim("offline", rules=pt.ALL_RULES, bots=["search", "learned", "greedy"])
        assert j["id"] == ln["id"]
        assert await p.claim("offline", rules=pt.ALL_RULES, bots=["search"]) is None
        c = await p.claim("cloudrun", rules=pt.ALL_RULES, bots=pt.CLOUD_BOTS)
        assert c["id"] == s["id"]
        c = await p.claim("cloudrun", rules=pt.ALL_RULES, bots=pt.CLOUD_BOTS)
        assert c["id"] == s["id"]
        assert await p.claim("cloudrun", rules=pt.ALL_RULES, bots=pt.CLOUD_BOTS) is None
    asyncio.run(go())


def test_seeds_luck_and_bot_split_shown_when_done_and_rerun(tmp_path):
    async def go():
        p, t = make(tmp_path)
        u = {"id": "42", "login": "ada"}
        rec, err = await p.create(u, "ip", {"map": "7", "games": 2, "seeds": [10, 20], "feature": False})
        assert err is None and [(s["seed"], s["bot_seed"]) for s in rec["slots"]] == [(10, 20), (11, 21)]
        assert rec["feature"]["state"] == "off"
        assert (await p.create(u, "ip", {"map": "7", "games": 2, "seeds": [1]}))[1][0] == 400
        assert (await p.create(u, "ip", {"map": "7", "games": 2, "seeds": [[1, 2]]}))[1][0] == 400
        assert (await p.create(u, "ip", {"map": "7", "games": 2, "seeds": [-1, 2]}))[1][0] == 400
        half, _ = await p.create(u, "ip", {"map": "7", "games": 2, "seeds": [None, 5]})   # a blank field: random
        assert [s["bot_seed"] for s in half["slots"]] == [5, 6] and half["slots"][1]["seed"] == (half["slots"][0]["seed"] + 1) % pt.SEED_MAX
        assert (await p.cancel(half["id"]))
        j = await p.claim("offline")
        assert j["seed"] == 10 + j["n"] and j["bot_seed"] == 20 + j["n"]
        # Bots Battle Lab runs on every seat: every game's seeds show from the start (queued, playing, done).
        assert [s["seeds"] for s in p.public(p.get(rec["id"]))["slots"]] == [{"luck": 10, "bot": 20}, {"luck": 11, "bot": 21}]
        assert (await p.result(rec["id"], j["n"], game("1")))[0]
        pub = p.public(p.get(rec["id"]))["slots"]
        assert pub[j["n"]]["seeds"] == {"luck": 10 + j["n"], "bot": 20 + j["n"]} and pub[1 - j["n"]]["seeds"]["luck"] == 11 - j["n"]
        # A bot its author runs (connect mode, not operated by Battle Lab) on a seat: seeds wait until each game is done.
        class Reg:
            def __init__(self, e): self.e = e
            def get(self, name): return self.e
        out_rec = {**p.get(rec["id"]), "lineup": [{"outside": "theirs"}, {"outside": "theirs"}]}
        p.bots = Reg({"name": "theirs", "mode": "connect"})
        pub = p.public(out_rec)["slots"]
        assert "seeds" in pub[j["n"]] and "seeds" not in pub[1 - j["n"]] and p.self_run(out_rec)
        p.bots = Reg({"name": "theirs", "mode": "connect", "operated": True})   # run on Battle Lab's VM
        assert not p.self_run(out_rec) and all("seeds" in s for s in p.public(out_rec)["slots"])
        p.bots = Reg({"name": "theirs", "mode": "hosted"})
        assert not p.self_run(out_rec)
        p.bots = Reg(None)   # no longer registered: treated as self-run
        assert p.self_run(out_rec)
        p.bots = None
        assert (await p.create(u, "ip", {"rerun": rec["id"]}))[1] == (400, "That playtest isn't finished yet.")
        j2 = await p.claim("offline")
        assert (await p.result(rec["id"], j2["n"], game("2")))[0]
        again, err = await p.create(u, "ip", {"rerun": rec["id"], "visibility": "private"})
        assert err is None and again["rerun_of"] == rec["id"] and again["visibility"] == "private"
        assert [(s["seed"], s["bot_seed"]) for s in again["slots"]] == [(10, 20), (11, 21)]
        assert again["map"]["id"] == 7 and again["cos"] == rec["cos"] and again["feature"]["state"] == "off"
        # Someone else can't rerun a private one.
        assert (await p.create({"id": "7", "login": "bob"}, "ip2", {"rerun": again["id"]}))[1][0] == 404
        # An outside bot's game key carries a one-way hash of the bot seed only.
        k = pt.game_key("abc", 1, {"seed": 5, "bot_seed": 6})
        assert k.startswith("playtest-abc-1~") and k.split("~")[1] == pt.bot_tag(6) != pt.bot_tag(5)
        assert pt.game_key("zzz", 0, {"seed": 99, "bot_seed": 6}).split("~")[1] == pt.bot_tag(6)
        # A slot from before the split: one seed for both.
        assert pt.slot_seeds({"seed": 3}) == (3, 3)
        # The Arena's sets never show seeds.
        arena = {**p.get(rec["id"]), "arena": {"source": None}}
        assert all("seeds" not in s for s in p.public(arena)["slots"])
    asyncio.run(go())


def test_luck_secret_depends_on_the_luck_seed_and_the_private_key_only(tmp_path):
    p, _ = make(tmp_path)
    a = p.luck_secret(555001)
    assert a == p.luck_secret(555001) != p.luck_secret(555002) and 0 <= a < 2**64
    again, _ = make(tmp_path)                       # a restarted relay: the same key from the store
    assert again.luck_secret(555001) == a
    other, _ = make(tmp_path / "x") if (tmp_path / "x").mkdir() is None else (None, None)
    assert other.luck_secret(555001) != a           # another key: another secret


# ---------- ghost units, with the real map check ----------

def _real_bin():
    import os
    for c in (os.environ.get("AWBW_REPLAY_BIN"), Path(__file__).resolve().parents[2] / "libaw/target/release/awbw-replay"):
        if c and Path(c).exists() and b"ghost_units" in Path(c).read_bytes():
            return str(c)
    return None


def test_ghost_units_are_not_players(tmp_path):
    """A predeployed unit of a country owning no property (a ghost: AWBW removes it at the start) is no
    seat: the lookup names the property owners only, and the map stays a 2-player map (libaw's haunted.rs map)."""
    import pytest
    b = _real_bin()
    if not b:
        pytest.skip("needs libaw's awbw-replay with --map-check ghost_units (AWBW_REPLAY_BIN)")
    terrain = json.loads((Path(b).parents[2] / "data/terrain.json").read_text())
    t = {v["name"]: int(k) for k, v in terrain.items()}
    plain, sea = t["Plain"], t["Sea"]
    ghost = {"Name": "Haunted", "Author": "test", "Size X": 5, "Size Y": 3,
             "Terrain Map": [[t["Orange Star HQ"], t["Orange Star Base"], plain], [t["Neutral Base"], t["Neutral Airport"], t["Neutral Port"]],
                             [t["Neutral City"], plain, sea], [t["Orange Star Base"], t["Neutral Base"], t["Neutral Lab"]],
                             [t["Blue Moon HQ"], t["Blue Moon Base"], plain]],
             "Predeployed Units": [{"Unit ID": 1, "Unit X": x, "Unit Y": y, "Unit HP": 10, "Country Code": c}
                                   for x, y, c in [(0, 1, "os"), (1, 0, "ge"), (1, 1, "ge"), (1, 2, "js"), (2, 0, "ge"), (4, 1, "bm")]]}
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    async def go():
        async def fetch(mid):
            return ghost
        p = pt.Playtests(appmod.LocalStore(tmp_path), b, fetch_map=fetch, terrain=TERRAIN, cos=["Andy"], log=lambda *a: None)
        a = web.Application()
        pt.routes(a, p, lambda r: {"id": "1", "login": "a"}, worker_token="tok", signin_ready=lambda: True)
        async with TestClient(TestServer(a)) as c:
            d = await (await c.get("/playtest/api/map?m=5")).json()
            assert [x["code"] for x in d["armies"]] == ["os", "bm"] and d["problem"] is None, d
    asyncio.run(go())


# ---------- end reasons, army value and series that don't mix finished games ----------

KINDS = pt.terrain_kinds({**TERRAIN, "7": {"name": "Lab", "building": "Lab"}})
COSTS = {"Infantry": 1000, "Tank": 7000}


def ended(steps, buildings=None, winners=("1",), units=None, capture_limit=None, day=3):
    """A storyboard whose last turn ends on steps."""
    first = board(1, 1, None)
    first["start"]["units"] = units or {}
    last = board(day, 1, 1, {"winners": list(winners), "losers": [], "message": "Bot (B) wins" if winners else "Day limit (30): a draw"})
    if buildings:
        last["start"]["buildings"] = buildings
    last["start"]["capture_limit"] = capture_limit
    last["steps"] = steps
    return {"turns": [first, last]}


def test_end_reasons_come_from_the_last_action():
    cap = lambda x, y: [{"type": "move", "path": [[x, y]]}, {"type": "capture", "at": [x, y], "capture": 0, "done": True, "new_owner": "1"}]
    assert pt.game_stats(ended(cap(2, 0)), KINDS)["reason"] == "HQ captured"   # tile 3: Blue Moon HQ
    lab = [[0, 0, {"owner": 1, "terrain": 7}], [2, 0, {"owner": 2, "terrain": 7}]]
    assert pt.game_stats(ended(cap(2, 0), lab), KINDS)["reason"] == "last Lab captured"
    city = [[1, 0, {"owner": None, "terrain": 4}]]
    assert pt.game_stats(ended(cap(1, 0), city, capture_limit=2), KINDS)["reason"] == "property count reached"
    fire = [{"type": "fire", "attacker": {"at": [0, 0]}, "defender": {"at": [1, 0], "hp": {"hi": 0, "lo": 0}}}]
    assert pt.game_stats(ended(fire), KINDS)["reason"] == "all units destroyed"
    st = pt.game_stats(ended([{"type": "end"}], winners=()), KINDS)
    assert st["winner"] is None and st["reason"] == "day limit"


def test_army_value_is_cost_times_displayed_hp():
    units = {"1": {"kind": "Tank", "owner": 1, "hp": {"hi": 55}},   # 6 HP: 4200
             "2": {"kind": "Infantry", "owner": 1, "hp": {"hi": 100}},
             "3": {"kind": "Infantry", "owner": 2, "hp": {"hi": 10}, "carried_by": 9}}
    st = pt.game_stats(ended([], units=units), KINDS, COSTS)
    assert st["series"]["1"] == {"1": [1, 1000, 5200], "2": [1, 1000, 100]}
    assert st["v"] == pt.STATS_V


def test_series_average_only_while_every_game_is_played():
    def stats(days, p1):
        return {"winner": "1", "day": days, "series": {str(d): {"1": [p1, p1 * 1000, d * 100], "2": [2, 2000, d * 50]} for d in range(1, days + 1)}}
    old = {"winner": None, "day": 4, "series": {str(d): {"1": [9, 9000], "2": [9, 9000]} for d in range(1, 5)}}   # kept from before army value
    rec = {"slots": [{"n": 0, "state": "done", "stats": stats(30, 4)}, {"n": 1, "state": "done", "stats": stats(15, 6)}]}
    sr = pt.report(rec)["series"]
    assert sr["days"] == list(range(1, 16)) and sr["all_days"] == 30   # no day where only the long game counts
    assert sr["properties"]["1"][0] == 5.0 and sr["army"]["2"][-1] == 750
    g = {x["n"]: x for x in sr["games"]}
    assert g[0]["days"][-1] == 30 and g[1]["days"][-1] == 15 and g[1]["army"]["1"][-1] == 1500
    # A report with a game kept from before army value: no army average, that game without its own army line.
    rec["slots"].append({"n": 2, "state": "done", "stats": old})
    sr = pt.report(rec)["series"]
    assert "army" not in sr and sr["days"] == [1, 2, 3, 4] and "army" not in sr["games"][2] and "army" in sr["games"][0]


def test_old_stats_are_made_again_from_the_stored_game(tmp_path):
    p, _ = make(tmp_path)
    p.costs = COSTS
    doc = ended([{"type": "capture", "at": [2, 0], "capture": 0, "done": True, "new_owner": "1"}],
                units={"1": {"kind": "Tank", "owner": 1, "hp": {"hi": 100}}})
    p.store.write_bytes("playtest/g/abcdef0123-0.json.gz", gzip.compress(json.dumps(doc).encode()))
    stale = {"winner": "1", "day": 3, "reason": "Bot (B) wins", "strikes": 2, "series": {"1": {"1": [1, 1000], "2": [1, 1000]}}}
    rec = {"id": "abcdef0123", "status": "done", "created": 1, "slots": [{"n": 0, "state": "done", "stats": stale}], "feature": {"state": "off"}}
    assert p.stale(rec)
    p.restat(rec)
    st = rec["slots"][0]["stats"]
    assert st["reason"] == "HQ captured" and st["strikes"] == 2 and st["series"]["1"]["1"][2] == 7000
    assert not p.stale(rec) and rec["report"]["series"]["army"]["1"] == [7000, 0]
    assert json.loads(p.store.read("playtest/p/abcdef0123.json"))["slots"][0]["stats"]["v"] == pt.STATS_V


# ---------- cross-bot playtests with the open bots ----------

U = {"id": "42", "login": "ada"}
OPEN = ["search", "greedy", "jakeman", "commanderwars-normal", "commanderwars-counterpoint", "learned", "outside"]


def test_open_bots_are_offered_while_the_worker_plays_them(tmp_path):
    async def go():
        p, t = make(tmp_path)
        ask = {"map": "7", "games": 2, "bots": ["flakbot", "jakeman"]}
        rec, err = await p.create(U, "1.1.1.1", ask)
        assert err == (503, "JakeMan isn't available right now. Try again later.")
        await p.claim("offline", rules=pt.ALL_RULES, bots=OPEN)
        offered = pt.house_bots(plays=p.plays())
        assert [b["id"] for b in offered] == ["flakbot", "flakbot-13", *pt.OPEN_BOTS]   # never a variant's own id
        assert all(b["link"].startswith("https://github.com/") and b["license"] and b["author"] for b in offered[2:])
        rec, err = await p.create(U, "1.1.1.1", ask)
        assert err is None and rec["lineup"] == [{"house": "flakbot", "variant": "search", "name": "FlakBot 53"}, {"house": "jakeman"}] and rec["feature"]["state"] == "off"
        assert (await p.create(U, "1.1.1.1", {**ask, "bots": ["flakbot", "learned"]}))[1] == (400, "No such bot.")
        pub = p.public(rec)
        assert pub["lineup"][0]["id"] == "flakbot" and "variant" not in json.dumps(pub["lineup"])
        assert pub["lineup"][1]["link"] == "https://github.com/collinjackson/defendpeace-rs" and pub["lineup"][1]["license"] == "MIT"
        assert "compare the two bots" in pub["caveat"]
        # A restarted relay remembers what the worker plays; a worker gone quiet takes its bots off the form.
        q, _ = make(tmp_path, t)
        q.load()
        assert q.plays("jakeman")
        t[0] += pt.WORKER_FRESH + 1
        assert not p.plays() and (await p.create(U, "1.1.1.1", ask))[1][0] == 503
        # Not Cloud Run's nor the stream's: the VM worker's, with the open bot's id.
        p.backend = "cloudrun"
        assert await p.claim("cloudrun", rules=pt.ALL_RULES, bots=pt.CLOUD_BOTS) is None
        assert await p.claim("stream", game=1, rules=pt.ALL_RULES) is None
        j = await p.claim("offline", rules=pt.ALL_RULES, bots=OPEN)
        assert [x["id"] for x in j["lineup"]] == ["search", "jakeman"]
    asyncio.run(go())


def test_a_bot_that_cant_play_the_rules_is_refused_with_the_reason(tmp_path):
    async def go():
        p, t = make(tmp_path)
        await p.claim("offline", rules=pt.ALL_RULES, bots=OPEN)
        op = {"id": "operator", "login": "operator"}   # may name the learned variant, which plays no fog and no changed units
        assert (await p.create(op, None, {"map": "7", "bots": ["jakeman", "learned"], "fog": True}))[1] == (400, "Learned AI doesn't play fog. Turn fog off or pick another bot.")
        assert (await p.create(op, None, {"map": "7", "bots": ["jakeman", "learned"], "banned": ["Bomber"]}))[1][0] == 400
        assert (await p.create(U, "1.1.1.1", {"map": "7", "bots": ["jakeman", "greedy"], "fog": True}))[1] is None
        pt.HOUSE_BOTS["jakeman"]["max_side"] = 2   # the map is 3x2
        try:
            assert (await p.create(U, "1.1.1.1", {"map": "7", "bots": ["jakeman", "flakbot"]}))[1] == (400, "JakeMan plays maps up to 2 a side and 1,000 tiles; this one is 3x2.")
        finally:
            del pt.HOUSE_BOTS["jakeman"]["max_side"]
        rec, err = await p.create(U, "1.1.1.1", {"map": "7", "games": 2, "bots": ["jakeman", "flakbot"], "funds": 2000, "banned": ["Bomber"]})
        assert err is None
    asyncio.run(go())


def test_cross_bot_wins_are_counted_by_bot_and_by_seat(tmp_path):
    async def go():
        p, t = make(tmp_path)
        await p.claim("offline", rules=pt.ALL_RULES, bots=OPEN)
        rec, _ = await p.create(U, "1.1.1.1", {"map": "7", "games": 4, "bots": ["jakeman", "greedy"]})
        for _ in range(4):
            assert await p.claim("offline", rules=pt.ALL_RULES, bots=OPEN)
        # JakeMan (A) is player 1 in games 0 and 2, player 2 in 1 and 3; it wins every game.
        for n, w in enumerate("1212"):
            assert (await p.result(rec["id"], n, game(w)))[0]
        r = p.public(p.get(rec["id"]))["report"]
        assert r["bots"]["A"]["wins"] == 4 and r["bots"]["B"]["wins"] == 0
        assert r["bots"]["A"]["as"] == {"1": {"wins": 2, "games": 2}, "2": {"wins": 2, "games": 2}}
        assert r["bots"]["B"]["as"] == {"1": {"wins": 0, "games": 2}, "2": {"wins": 0, "games": 2}}
        assert r["wins"] == {"1": 2, "2": 2, "draw": 0}   # the map favored nobody
        # A mirror's report has no bots section.
        m, _ = await p.create(U, "1.1.1.1", {"map": "7", "games": 2, "bots": ["jakeman", "jakeman"]})
        for n in range(2):
            await p.claim("offline", rules=pt.ALL_RULES, bots=OPEN); await p.result(m["id"], n, game("1"))
        assert "bots" not in p.public(p.get(m["id"]))["report"] and p.public(p.get(m["id"]))["caveat"] == pt.CAVEAT
    asyncio.run(go())


def failed_game(seat="1", kind="illegal", day=2):
    doc = json.loads(gzip.decompress(game("1", 2)))
    doc["meta"] = {"bot_fault": {"seat": seat, "bot": "whatever", "kind": kind, "day": day}}
    return gzip.compress(json.dumps(doc).encode())


def test_a_failing_bot_ends_its_game_and_is_never_charged_to_the_map(tmp_path):
    async def go():
        p, t = make(tmp_path)
        await p.claim("offline", rules=pt.ALL_RULES, bots=OPEN)
        rec, _ = await p.create(U, "1.1.1.1", {"map": "7", "games": 2, "bots": ["flakbot", "jakeman"]})
        for _ in range(2):
            await p.claim("offline", rules=pt.ALL_RULES, bots=OPEN)
        assert not (await p.result(rec["id"], 1, failed_game(kind="bored")))[0]
        assert (await p.result(rec["id"], 1, failed_game()))[0]   # game 1 is swapped: player 1 is JakeMan
        assert not (await p.result(rec["id"], 1, game("1")))[0]   # over: nothing replaces it
        assert (await p.result(rec["id"], 0, game("1")))[0]
        pub = p.public(p.get(rec["id"]))
        assert pub["status"] == "done" and pub["slots"][1]["state"] == "fault" and pub["slots"][1]["fault"]["text"] == "JakeMan made an illegal move on day 2"
        assert "winner" not in pub["slots"][1] and pub["report"]["games"] == 1 and pub["report"]["wins"] == {"1": 1, "2": 0, "draw": 0}
        assert pub["report"]["bots"]["A"]["as"]["2"]["games"] == 0
        assert pub["error"] == "1 of 2 games stopped because a bot failed, and counts for neither side."
        assert p.store.read_bytes(f"playtest/g/{rec['id']}-1.json.gz")   # its replay, as far as it got
        assert await p.claim("offline", rules=pt.ALL_RULES, bots=OPEN) is None   # not played again
        # Every game stopped: no report at all.
        rec, _ = await p.create(U, "1.1.1.1", {"map": "7", "games": 2, "bots": ["jakeman", "flakbot"]})
        for n, kind in enumerate(("timeout", "crash")):
            await p.claim("offline", rules=pt.ALL_RULES, bots=OPEN)
            assert (await p.result(rec["id"], n, failed_game(str(n + 1), kind)))[0]
        pub = p.public(p.get(rec["id"]))
        assert pub["status"] == "failed" and pub["report"] is None
        assert [s["fault"]["text"] for s in pub["slots"]] == ["JakeMan ran out of compute on day 2", "JakeMan crashed on day 2"]
    asyncio.run(go())


# ---------- more than two armies ----------

FOUR = {**CHECK, "armies": CHECK["armies"] + [{"code": "ge", "country": "Green Earth", "hq": 1}, {"code": "yc", "country": "Yellow Comet", "hq": 1}]}
THREE = {**FOUR, "armies": FOUR["armies"][:3]}


def team_make(tmp_path, check=FOUR):
    p, t = make(tmp_path)
    p.map_check = lambda m: check if m["Name"] == "Lab Map" else CHECK   # map 9
    return p, t


def team_game(winners, out=None, days=2, n=4):
    """A storyboard of an n-player game: player k owns k properties; `out` {player: day} are gone from that day."""
    turns = []
    for d in range(1, days + 1):
        for cur in range(1, n + 1):
            gone = {k for k, x in (out or {}).items() if x <= d}
            turns.append({"day": d, "start": {"day": d, "current": cur, "funds_per_property": 1000,
                                              "players": [{"id": k, "team": "x", "eliminated": k in gone} for k in range(1, n + 1)],
                                              "buildings": [[x, k, {"owner": k, "terrain": 4}] for k in range(1, n + 1) if k not in gone for x in range(k)]}})
    turns[-1]["over"] = {"winners": [str(w) for w in winners], "message": None}
    return gzip.compress(json.dumps({"format": "libaw-game", "turns": turns, "meta": {}}).encode())


def test_teams_are_split_by_where_the_armies_are():
    terrain = {"1": {"name": "Plain"}, **{str(i): {"name": f"{c} HQ", "building": "HQ"} for i, c in ((2, "Orange Star"), (3, "Blue Moon"), (4, "Green Earth"), (5, "Yellow Comet"))}}
    def grid(at):   # {(x, y): terrain id} on a 10x6 map
        return {"Terrain Map": [[at.get((x, y), 1) for y in range(6)] for x in range(10)]}
    # Two on the left, two on the right, whatever their turn order.
    assert pt.suggest_teams(grid({(0, 0): 2, (9, 0): 3, (0, 5): 4, (9, 5): 5}), FOUR["armies"], terrain) == ["1", "2", "1", "2"]
    assert pt.suggest_teams(grid({(0, 0): 2, (0, 5): 3, (9, 0): 4, (9, 5): 5}), FOUR["armies"], terrain) == ["1", "1", "2", "2"]
    assert pt.suggest_teams(grid({(0, 0): 2, (9, 0): 3, (0, 5): 4}), THREE["armies"], terrain) == ["1", "2", "3"]   # odd: free for all
    assert pt.suggest_teams(grid({}), FOUR["armies"], terrain) == ["1", "2", "1", "2"]   # nowhere to be found: alternating
    assert pt.teams_in([2, 1, "1", 2], 4) == ["1", "2", "2", "1"]   # the first player's side is side 1
    assert pt.teams_in([4, 2, 1, 2], 4) == ["1", "2", "3", "2"]
    for bad in ([1, 1, 1, 1], [1, 2], [1, 2, 5, 1], [0, 1, 1, 1], "1221", [1, 2, True, 2], None):
        assert pt.teams_in(bad, 4) is None


def test_a_team_playtest_from_request_to_report(tmp_path):
    async def go():
        p, t = team_make(tmp_path)
        ask = {"map": "9", "games": 2, "bots": ["flakbot", "jakeman"], "teams": [1, 2, 2, 1], "cos": ["Andy", "Sami", "Andy", "Sami"]}
        # An older worker plays no such games: 2-player maps only.
        await p.claim("offline", rules=["funds", "fog", "units"], bots=OPEN)
        assert (await p.create(U, "1.1.1.1", ask))[1] == (422, "This map has 4 players; playtests take 2-player maps only for now.")
        await p.claim("offline", rules=pt.ALL_RULES, bots=OPEN)
        assert (await p.create(U, "1.1.1.1", {**ask, "teams": [1, 1, 1, 1]}))[1][0] == 400
        assert (await p.create(U, "1.1.1.1", {**ask, "teams": [1, 2, 3, 4]}))[1] == (400, "With more than two sides, one bot plays them all.")
        assert (await p.create(U, "1.1.1.1", {**ask, "cos": ["Andy", "Sami"]}))[1] == (400, "Pick a CO for each of the map's 4 players.")
        rec, err = await p.create(U, "1.1.1.1", ask)
        assert err is None and rec["teams"] == ["1", "2", "2", "1"] and rec["feature"]["state"] == "off" and rec["featurable"] is False
        # The VM worker's only, one such game at a time.
        p.backend = "cloudrun"
        assert await p.claim("cloudrun", rules=pt.ALL_RULES, bots=pt.CLOUD_BOTS) is None and await p.claim("stream", game=1, rules=pt.ALL_RULES) is None
        j = await p.claim("offline", rules=pt.ALL_RULES, bots=OPEN)
        assert j["teams"] == ["1", "2", "2", "1"] and j["cos"] == ask["cos"] and j["swap"] is False
        assert await p.claim("offline", rules=pt.ALL_RULES, bots=OPEN) is None
        one, _ = await p.create(U, "1.1.1.1", {"map": "7", "games": 2, "bots": ["jakeman", "greedy"]})
        assert (await p.claim("offline", rules=pt.ALL_RULES, bots=OPEN))["id"] == one["id"]   # a 1v1 set isn't held up
        # FlakBot (A) is team 1 in game 0, team 2 in game 1 and wins both; Blue Moon (player 2) falls first in game 0.
        assert (await p.result(rec["id"], 0, team_game([1, 4], {2: 2})))[0]
        assert (await p.claim("offline", rules=pt.ALL_RULES, bots=OPEN))["swap"] is True
        assert (await p.result(rec["id"], 1, team_game([2, 3])))[0]
        pub = p.public(p.get(rec["id"])); r = pub["report"]
        assert pub["teams"] == ["1", "2", "2", "1"] and r["wins"] == {"1": 1, "2": 1, "draw": 0}
        assert r["bots"]["A"]["wins"] == 2 and r["bots"]["A"]["as"] == {"1": {"wins": 1, "games": 1}, "2": {"wins": 1, "games": 1}}
        assert r["series"]["properties"] == {"1": [5, 5], "2": [5, 4]}   # players 1 and 4; 2 and 3 (2 gone in one game)
        two = r["players"][1]
        assert (two["player"], two["team"], two["out"], two["first_out"], two["out_day"]) == (2, "2", 1, 1, 2)
        assert [x["first_out"] for x in r["players"]] == [0, 1, 0, 0] and "place" not in two
        # A rerun keeps the teams.
        again, err = await p.create(U, "1.1.1.1", {"rerun": rec["id"]})
        assert err is None and again["teams"] == rec["teams"] and again["cos"] == rec["cos"]
    asyncio.run(go())


def test_a_free_for_all_reports_every_seat_and_its_finishing_order(tmp_path):
    async def go():
        p, t = team_make(tmp_path, THREE)
        await p.claim("offline", rules=pt.ALL_RULES, bots=OPEN)
        rec, err = await p.create(U, "1.1.1.1", {"map": "9", "games": 2, "bots": ["jakeman", "jakeman"]})
        assert err is None and rec["teams"] == ["1", "2", "3"] and rec["cos"] == ["Andy"] * 3
        await p.claim("offline", rules=pt.ALL_RULES, bots=OPEN)
        assert (await p.result(rec["id"], 0, team_game([1], {3: 1, 2: 2}, n=3)))[0]     # 3 goes first, then 2
        await p.claim("offline", rules=pt.ALL_RULES, bots=OPEN)
        assert (await p.result(rec["id"], 1, team_game([2], n=3)))[0]                   # the day limit: 2 wins, 3 owns more than 1
        r = p.public(p.get(rec["id"]))["report"]
        assert r["wins"] == {"1": 1, "2": 1, "3": 0, "draw": 0} and "bots" not in r
        assert [x["place"] for x in r["players"]] == [2.0, 1.5, 2.5]
        assert set(r["series"]["properties"]) == {"1", "2", "3"} and r["seats"]["3"]["wins"] == 0
        assert r["seats"]["separates"] is False and "first_share" not in r["seats"]
    asyncio.run(go())


def test_many_sides_separate_when_one_wins_far_more_than_its_share():
    assert pt.seats_of({"1": 18, "2": 1, "3": 1, "draw": 0}, 20)["separates"] is True
    assert pt.seats_of({"1": 3, "2": 2, "3": 3, "draw": 0}, 8)["separates"] is False


def test_a_team_games_failing_bot_is_named_by_its_seat(tmp_path):
    async def go():
        p, t = team_make(tmp_path)
        await p.claim("offline", rules=pt.ALL_RULES, bots=OPEN)
        rec, _ = await p.create(U, "1.1.1.1", {"map": "9", "games": 2, "bots": ["flakbot", "jakeman"], "teams": [1, 2, 2, 1]})
        await p.claim("offline", rules=pt.ALL_RULES, bots=OPEN)
        assert not (await p.result(rec["id"], 0, failed_game("5")))[0]
        assert (await p.result(rec["id"], 0, failed_game("3")))[0]
        assert "JakeMan" in p.public(rec)["slots"][0]["fault"]["text"]
    asyncio.run(go())


def test_a_long_games_claim_lasts_while_its_progress_comes(tmp_path):
    async def go():
        p, t = team_make(tmp_path)
        rec, _ = await p.create({"id": "operator", "login": "operator"}, None, {"map": "9", "games": 2, "bots": ["jakeman", "jakeman"]})
        await p.claim("offline", rules=pt.ALL_RULES, bots=OPEN)
        for _ in range(4):
            t[0] += pt.CLAIM_TTL["offline"] - 60
            assert (await p.progress(rec["id"], 0, team_game([], days=1)))[0]
            await p.claim("offline", rules=pt.ALL_RULES, bots=OPEN)
            assert rec["slots"][0]["state"] == "claimed" and rec["slots"][0]["tries"] == 0
        t[0] += pt.CLAIM_TTL["offline"] + 60
        assert (await p.claim("offline", rules=pt.ALL_RULES, bots=OPEN))["n"] == 0   # gone quiet: back in the queue
    asyncio.run(go())


def test_a_resigned_or_timed_out_game_says_so():
    last = lambda msg: {"start": {}, "steps": [], "over": {"winners": ["1"], "message": msg}}
    assert pt.end_reason(last("JakeMan (1) resigns"), ["1"], {}) == "resignation"
    assert pt.end_reason(last("Greedy (B1) + Greedy (B2) resign"), ["1"], {}) == "resignation"
    assert pt.end_reason(last("Day limit (30): most properties"), ["1"], {}) == "Day limit (30): most properties"
    assert pt.end_reason(last("Day limit (30): a draw"), [], {}) == "day limit"
    assert pt.end_reason(last(None), ["1"], {}) == "all units destroyed"


def test_the_ported_bots_are_refused_on_a_map_with_ghost_units(tmp_path):
    async def go():
        p, t = make(tmp_path)
        p.kinds = {**p.kinds, 4: "Base"}
        ghost = {"Unit X": 1, "Unit Y": 0, "Unit HP": 10, "Country Code": "wn"}
        m = {**MAP, "Predeployed Units": [ghost]}
        assert pt.ghosts(m, CHECK["armies"], p.kinds) and not pt.ghosts(MAP, CHECK["armies"], p.kinds)
        assert not pt.ghosts({**MAP, "Predeployed Units": [{**ghost, "Country Code": "os"}]}, CHECK["armies"], p.kinds)
        async def fetch(mid):
            return m
        p.fetch_map = fetch
        await p.claim("offline", rules=pt.ALL_RULES, bots=OPEN)
        assert (await p.create(U, "1.1.1.1", {"map": "7", "games": 2, "bots": ["jakeman", "greedy"]}))[1] == (
            400, "JakeMan doesn't play maps with ghost units on a Base, Airport or Port.")
        assert (await p.create(U, "1.1.1.1", {"map": "7", "games": 2, "bots": ["flakbot", "greedy"]}))[1] is None
    asyncio.run(go())


def test_two_flakbots_by_name_with_their_builds_private(tmp_path):
    async def go():
        p, t = make(tmp_path)
        ask = {"map": "7", "games": 2, "bots": ["flakbot", "flakbot-13"]}
        await p.claim("offline", rules=pt.ALL_RULES, bots=[b for b in OPEN if b != "learned"])
        assert (await p.create(U, "1.1.1.1", ask))[1] == (503, "FlakBot 13 isn't available right now. Try again later.")
        await p.claim("offline", rules=pt.ALL_RULES, bots=OPEN)
        assert [(b["id"], b["label"], b.get("default", False)) for b in pt.house_bots(plays=OPEN)][:2] == [("flakbot", "FlakBot 53", True), ("flakbot-13", "FlakBot 13", False)]
        assert (await p.create(U, "1.1.1.1", {**ask, "fog": True}))[1] == (400, "FlakBot 13 doesn't play fog. Turn fog off or pick another bot.")
        rec, err = await p.create(U, "1.1.1.1", ask)
        assert err is None and rec["feature"]["state"] == "off"
        j = await p.claim("offline", rules=pt.ALL_RULES, bots=OPEN)
        assert [(x["id"], x["label"]) for x in j["lineup"]] == [("search", "FlakBot 53"), ("learned", "FlakBot 13")]
        await p.claim("offline", rules=pt.ALL_RULES, bots=OPEN)
        old, new = pt.builds_in("search:aaaaaaaaaaaa:2026-12-20,learned:bbbbbbbbbbbb:2026-12-24"), pt.builds_in("search:cccccccccccc:2026-12-25,learned:bbbbbbbbbbbb:2026-12-24,junk,other:abcdefab:2026-12-24")
        assert set(new) == {"search", "learned"}
        assert (await p.result(rec["id"], 0, game("1"), old))[0]
        t[0] += 60
        assert (await p.result(rec["id"], 1, game("1"), new))[0]
        pub = p.public(p.get(rec["id"]))
        # Two builds of FlakBot 53: only the newest one's game counts, and only dates are public.
        assert pub["report"]["games"] == 1 and pub["report"]["other_build"] == 1 and pub["report"]["built"] == {"A": "2026-12-25", "B": "2026-12-24"}
        assert "cccccccc" not in json.dumps(pub) and "learned" not in json.dumps(pub) and p.get(rec["id"])["slots"][1]["builds"]["search"][0] == "cccccccccccc"
        assert [x["id"] for x in pub["lineup"]] == ["flakbot", "flakbot-13"]
        assert p.rerun_body(U, {"rerun": rec["id"]})[0]["bots"] == ["flakbot", "flakbot-13"]
        # A record from before the names still says FlakBot.
        assert pt.spec_public({"house": "flakbot", "variant": "search"})["label"] == "FlakBot"
    asyncio.run(go())


def test_long_games_leave_a_lane_and_take_turns(tmp_path):
    async def go():
        p, t = make(tmp_path)
        p.backend = "cloudrun"
        claim = lambda: p.claim("offline", rules=pt.ALL_RULES, bots=OPEN)
        await claim()
        ask = lambda ip, *b: p.create({"id": ip, "login": ip}, ip, {"map": "7", "games": 4, "bots": list(b)})
        a, _ = await ask("1.1.1.1", "flakbot", "jakeman"); t[0] += 1
        b, _ = await ask("1.1.1.2", "flakbot-13", "greedy"); t[0] += 1
        q, _ = await ask("1.1.1.3", "jakeman", "greedy")
        assert [(j := await claim())["id"], (await claim())["id"]] == [a["id"], q["id"]]   # one long game, then a quick one
        assert (await p.result(a["id"], 0, game("1")))[0]
        assert (await claim())["id"] == b["id"]   # the other long set's turn
        assert [(await claim())["id"] for _ in range(3)] == [q["id"]] * 3
        assert (await p.result(b["id"], 0, game("1")))[0]
        assert (await claim())["id"] == a["id"]
    asyncio.run(go())


def test_a_set_too_long_for_the_worker_is_refused_with_what_fits(tmp_path):
    async def go():
        p, t = team_make(tmp_path, {**FOUR, "width": 50, "height": 50})
        await p.claim("offline", rules=pt.ALL_RULES, bots=OPEN)
        ask = lambda g, b: p.create(U, "1.1.1.1", {"map": "9", "games": g, "bots": [b, b]})
        assert (await ask(8, "flakbot"))[1] == (400, "8 games here would take about 7 hours; the limit is 4. Pick 4 games or a faster bot.")
        assert (await ask(8, "greedy"))[1] is None
    asyncio.run(go())


def edited(m, **kw):
    t = [list(c) for c in m["Terrain Map"]]
    t[0][0] = 2 if t[0][0] != 2 else 3
    return {**m, "Terrain Map": t, **kw}


async def finish(p, rec):
    for _ in rec["slots"]:
        j = await p.claim("offline")
        assert (await p.result(rec["id"], j["n"], game("1")))[0]


def test_a_rerun_plays_the_original_map_unless_the_latest_is_asked_for(tmp_path):
    async def go():
        p, t = make(tmp_path)
        now, asks = [MAP], []

        async def fetch(mid):
            asks.append(mid)
            return now[0]
        p.fetch_map = fetch
        u = {"id": "42", "login": "ada"}
        rec, err = await p.create(u, "ip", {"map": "7", "games": 2, "visibility": "unlisted"})
        assert err is None
        await finish(p, rec)
        now[0], n = edited(MAP), len(asks)
        t[0] += pt.MAP_FRESH + 1
        # The original, without asking AWBW at all.
        same, err = await p.create(u, "ip", {"rerun": rec["id"]})
        assert err is None and same["map"]["v"] == rec["map"]["v"] and p.map_of(same) == MAP and len(asks) == n
        assert p.rerun_note(same) is None and p.rerun_note(rec) is None
        # The latest, by choice; the page then says so. An unlisted playtest's id (its link) stays out of it.
        new, err = await p.create(u, "ip", {"rerun": rec["id"], "map_version": "latest"})
        assert err is None and p.map_of(new) == now[0] and len(asks) == n + 1 and p.rerun_note(new) == {}
        p.get(rec["id"])["visibility"] = "public"
        assert p.rerun_note(new) == {"id": rec["id"]}
        assert (await p.create(u, "ip", {"rerun": rec["id"], "map_version": "x"}))[1][0] == 400
        # The form sends the whole request and names what it repeats; another map isn't a rerun.
        for x in (same, new):
            await p.cancel(x["id"])
        form, err = await p.create(u, "ip", {"map": "7", "games": 2, "rerun_of": rec["id"]})
        assert err is None and form["rerun_of"] == rec["id"] and p.map_of(form) == MAP
        other, err = await p.create(u, "ip", {"map": "9", "games": 2, "rerun_of": rec["id"]})
        assert err is None and "rerun_of" not in other
    asyncio.run(go())


def test_a_rerun_whose_original_map_is_gone_plays_the_latest_and_says_so(tmp_path):
    async def go():
        p, t = make(tmp_path)
        u = {"id": "42", "login": "ada"}
        rec, _ = await p.create(u, "ip", {"map": "7", "games": 2, "visibility": "unlisted"})
        await finish(p, rec)
        p.get(rec["id"])["visibility"] = "public"
        new = edited(MAP)

        async def fetch(mid):
            return new
        p.fetch_map = fetch
        for f in (f"playtest/maps/7/{rec['map']['v']}.json", "awbw/maps/7.json"):
            (tmp_path / f).unlink()
        t[0] += pt.MAP_FRESH + 1
        assert p.original_map(rec) == (None, rec["map"]["v"])
        again, err = await p.create(u, "ip", {"rerun": rec["id"]})
        assert err is None and p.map_of(again) == new and p.rerun_note(again) == {"id": rec["id"]}
    asyncio.run(go())


def test_a_new_name_or_date_is_no_edit():
    assert pt.same_board(MAP, {**MAP, "Name": "x", "Published Date": "y"}) and not pt.same_board(MAP, edited(MAP))


def test_the_map_lookup_and_the_page_say_the_map_changed(tmp_path):
    from aiohttp.test_utils import TestClient, TestServer

    async def go():
        p, t = make(tmp_path)
        u = {"id": "42", "login": "ada"}
        rec, _ = await p.create(u, "ip", {"map": "7", "games": 2, "visibility": "unlisted"})
        await finish(p, rec)
        p.get(rec["id"])["visibility"] = "public"
        from aiohttp import web
        app = web.Application()
        pt.routes(app, p, lambda r: u, worker_token="w" * 20)
        async with TestClient(TestServer(app)) as c:
            async def look():
                return await (await c.get(f"/playtest/api/map?m=7&rerun={rec['id']}")).json()
            assert "rerun" not in await look()
            new = edited(MAP)

            async def fetch(mid):
                return new
            p.fetch_map = fetch
            t[0] += pt.MAP_FRESH + 1
            d = await look()
            assert d["rerun"]["changed"] and d["rerun"]["original"]["id"] == 7 and "rerun" not in d["rerun"]["original"]
            x, _ = await p.create(u, "ip", {"rerun": rec["id"], "map_version": "latest"})
            assert (await (await c.get(f"/playtest/api/p/{x['id']}.json")).json())["rerun_map_changed"] == {"id": rec["id"]}
            assert "rerun_map_changed" not in await (await c.get(f"/playtest/api/p/{rec['id']}.json")).json()
    asyncio.run(go())
