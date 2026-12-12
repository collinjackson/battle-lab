import asyncio, gzip, io, json, sys, zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import awbw_games  # noqa: E402
from awbw_games import AwbwGames, Pacer, Refused  # noqa: E402
import app as appmod  # noqa: E402


class Clock:
    def __init__(self):
        self.t = 1000.0
        self.slept = []

    def __call__(self):
        return self.t

    async def sleep(self, s):
        self.slept.append(round(s, 3))
        self.t += s


def test_pacer_spaces_requests_per_host_and_caps_the_hour():
    c = Clock()
    p = Pacer(gap=3.0, per_hour=3, clock=c, sleep=c.sleep)
    async def go():
        async def req():
            c.t += 0.5   # the request itself takes half a second
            return "ok"
        for host in ("a", "a", "b", "a"):
            await p.run(host, req)
    asyncio.run(go())
    # a; a again 3 s after the first ended; b at once; the fourth waits for the hour to free a slot.
    assert c.slept[0] == 3.0
    assert len(c.slept) == 2 and c.slept[1] > 3000
    assert p.room() == 0


class FakeStore(appmod.LocalStore):
    pass


def php_s(s):
    b = s.encode()
    return f's:{len(b)}:"{s}";'


def php_arr(items):
    return f"a:{len(items)}:{{" + "".join(k + v for k, v in items) + "}"


def snapshot(day, turn_pid, units=""):
    players = php_arr([("i:0;", 'O:10:"awbwPlayer":6:{' + php_s("id") + "i:11;" + php_s("users_id") + "i:1;"
                        + php_s("countries_id") + "i:1;" + php_s("co_id") + "i:1;" + php_s("order") + "i:1;"
                        + php_s("funds") + "i:0;}"),
                       ("i:1;", 'O:10:"awbwPlayer":6:{' + php_s("id") + "i:22;" + php_s("users_id") + "i:2;"
                        + php_s("countries_id") + "i:2;" + php_s("co_id") + "i:2;" + php_s("order") + "i:2;"
                        + php_s("funds") + "i:0;}")])
    return ('O:8:"awbwGame":8:{' + php_s("id") + "i:5;" + php_s("name") + php_s("Test") + php_s("maps_id") + "i:9;"
            + php_s("turn") + f"i:{turn_pid};" + php_s("day") + f"i:{day};" + php_s("fog") + php_s("N")
            + php_s("players") + players + php_s("buildings") + "a:0:{}}")


def action_line(pid, day, actions):
    arr = php_arr([(f"i:{i};", php_s(json.dumps(a))) for i, a in enumerate(actions)])
    return f"p:{pid};d:{day};a:" + php_arr([("i:0;", f"i:{pid};"), ("i:1;", f"i:{day};"), ("i:2;", arr)])


def replay_zip(finished):
    end = {"action": "End", "updatedInfo": {"event": "NextTurn", "nextPId": 22, "nextFunds": {"global": 0}, "day": 1}}
    last = ({"action": "Resign", "Resign": {"action": "Resign", "playerId": 22, "message": "bob has resigned!"},
             "GameOver": {"day": 1, "gameEndDate": "2026-11-01", "winners": [11], "losers": [22], "message": "The game is over! alice is the winner!"}}
            if finished else {"action": "Build", "newUnit": {"global": {"units_id": 1}}})
    g = "\n".join([snapshot(1, 11), snapshot(1, 22)]) + "\n"
    a = "\n".join([action_line(11, 1, [end]), action_line(22, 1, [last])]) + "\n"
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("5", gzip.compress(g.encode()))
        z.writestr("a5", gzip.compress(a.encode()))
    return b.getvalue()


def test_zip_reader_and_actions():
    import awbw_zip
    _, states, turns = awbw_zip.read_zip(replay_zip(True))
    assert len(states) == 2 and len(turns) == 2 and awbw_zip.finished(turns)
    _, _, t2 = awbw_zip.read_zip(replay_zip(False))
    assert not awbw_zip.finished(t2)
    w = awbw_zip.Viewer(4100011)
    # A composite action becomes its Move and then the act; views pick the viewer's copy.
    a = {"action": "Load", "Move": {"action": "Move", "unit": {"global": {"units_id": 3}}, "paths": {"global": [{"x": 1, "y": 1}]}, "discovered": []},
         "Load": {"action": "Load", "loaded": {"4100011": 3, "4100022": ""}, "transport": {"4100011": 4, "4100022": ""}}}
    out = awbw_zip.api_actions(a, w)
    assert out == [{"action": "Move", "unit": {"units_id": 3}, "path": [{"x": 1, "y": 1}], "discovered": None},
                   {"action": "Load", "loadedId": 3, "transportId": 4}]


def make(tmp_path, responses):
    """An AwbwGames whose outbound requests come from `responses` (url or 'api' -> list)."""
    c = Clock()
    g = AwbwGames(FakeStore(tmp_path), bin_="true", pacer=Pacer(gap=3.0, per_hour=60, clock=c, sleep=c.sleep))
    asked = []
    async def get(gid, url, host, what):
        asked.append(url)
        return responses[url]
    g._get = get
    def build(gid, recs, meta):   # libaw's part, faked: the storyboard is just the meta
        data = gzip.compress(json.dumps({"format": "libaw-game", "meta": meta, "n": len(recs)}).encode())
        g.store.write_bytes(f"replays/awbw-{gid}.json.gz", data)
        return data
    g._build = build
    return g, asked


async def until_done(g, gid, tries=500):
    for _ in range(tries):
        st, body = await g.lookup(gid)
        if st != 202:
            return st, body
        await asyncio.sleep(0.01)
    raise AssertionError("still fetching")


MAP = {"Name": "Tiny", "Terrain Map": [[1, 1], [1, 1]]}


def test_a_finished_game_from_the_mirror_is_fetched_once(tmp_path):
    g, asked = make(tmp_path, {awbw_games.MIRROR.format(gid=5): (200, replay_zip(True), "application/zip"),
                               awbw_games.AWBW_MAP.format(mid=9): (200, json.dumps(MAP).encode(), "application/json")})
    async def go():
        st, body = await until_done(g, "5")
        assert st == 200
        doc = json.loads(gzip.decompress(body))
        assert doc["meta"]["result"] == "alice wins." and doc["meta"]["map"] == "Tiny"
        # Names from the record's own messages: AWBW isn't asked for them.
        assert [p["name"] for p in doc["meta"]["players"]] == ["alice", "bob"]
        g.ready.clear()
        assert (await g.lookup("5"))[0] == 200          # from the store
    asyncio.run(go())
    # The mirror once, and AWBW only for the map (once a map); never for the game.
    assert asked == [awbw_games.MIRROR.format(gid=5), awbw_games.AWBW_MAP.format(mid=9)]
    assert (tmp_path / "awbw/raw/5.zip").exists()


def test_a_game_the_mirror_has_unfinished_is_refused_and_awbw_is_not_asked(tmp_path):
    g, asked = make(tmp_path, {awbw_games.MIRROR.format(gid=5): (200, replay_zip(False), "application/zip")})
    async def go():
        st, body = await until_done(g, "5")
        assert st == 409 and body["error"] == "not_finished"
        # Remembered across restarts (the ledger): asking again fetches nothing.
        g.refused.clear()
        assert (await g.lookup("5"))[0] == 409
    asyncio.run(go())
    assert asked == [awbw_games.MIRROR.format(gid=5)]
    assert not (tmp_path / "replays/awbw-5.json.gz").exists()


def test_a_game_not_on_the_mirror_is_not_available_yet(tmp_path):
    g, asked = make(tmp_path, {awbw_games.MIRROR.format(gid=7): (404, b"", "text/html")})
    async def go():
        st, body = await until_done(g, "7")
        assert st == 404 and body["error"] == "not_available" and "mirror" in body["message"]
        g.refused.clear()
        assert (await g.lookup("7"))[0] == 404            # the negative cache: no second fetch
        # After it lapses the mirror is asked again (it may have the game by then).
        led = json.loads((tmp_path / "awbw/fetched/7.json").read_text())
        led["retry_after"] = 0
        (tmp_path / "awbw/fetched/7.json").write_text(json.dumps(led))
        g.refused.clear()
        assert (await until_done(g, "7"))[0] == 404
    asyncio.run(go())
    assert asked == [awbw_games.MIRROR.format(gid=7)] * 2


def test_bad_ids_and_a_full_queue(tmp_path):
    g, _ = make(tmp_path, {})
    async def go():
        assert (await g.lookup("12a"))[0] == 400
        g.queue.extend(str(i) for i in range(awbw_games.MAX_QUEUE))
        for i in range(awbw_games.MAX_QUEUE):
            g.jobs[str(i)] = {"status": "queued", "message": ""}
        st, body = await g.lookup("999")
        assert st == 503 and body["error"] == "busy"
    asyncio.run(go())


# The relay's own copy (replays/awbw-relay-ID.json.gz) -------------------------------------------
import replays as replays_mod  # noqa: E402


def api_turn(i, over=False):
    acts = [{"action": "Build"}]
    if over:
        acts.append({"action": "Resign", "GameOver": {"day": 2, "gameEndDate": "2026-11-29", "winners": [11], "losers": [22]}})
    else:
        acts.append({"action": "NextTurn", "day": 1 + (i + 1) // 2, "nextPId": 22 if i % 2 == 0 else 11})
    players = {"0": {"players_id": 11, "players_order": 1, "users_username": "alice", "co_name": "Andy"},
               "1": {"players_id": 22, "players_order": 2, "users_username": "bob", "co_name": "Max"}}
    return {"gameState": {"fog_array": "", "players": players}, "actions": acts, "day": 1 + i // 2}


def with_relay(tmp_path, responses, kept):
    g, asked = make(tmp_path, responses)
    reps = replays_mod.Replays(g.store, "true")
    def build(gid, extra=None, fog_ok=False):   # libaw's part, faked
        recs = reps.turns(gid, extra)
        idx = sorted(recs)
        doc = {"format": "libaw-game", "turns": replays_mod.with_gaps([{} for _ in idx], idx)}
        missing = sum(t.get("gap", 0) for t in doc["turns"])
        if missing:
            doc["missing"] = missing
        return doc
    reps.build = build
    reps.keep(5, kept)
    g.replays = reps
    return g, asked, reps


def test_a_battleground_or_followed_game_is_served_from_the_relays_copy_not_the_mirror(tmp_path):
    g, asked, _ = with_relay(tmp_path, {}, {0: api_turn(0), 1: api_turn(1), 2: api_turn(2, over=True)})
    async def go():
        st, body = await g.lookup("5")
        assert st == 200 and body.final
        doc = json.loads(gzip.decompress(body))
        assert doc["relay"] and doc["meta"]["result"] == "alice wins." and doc["meta"]["finished"] == "2026-11-29"
        assert [p["name"] for p in doc["meta"]["players"]] == ["alice", "bob"]
        g.own_ready.clear()
        assert (await g.lookup("5"))[0] == 200, "kept in the store"
        assert g.available("5")
    asyncio.run(go())
    assert asked == [], "neither the mirror nor AWBW asked"
    assert (tmp_path / "replays/awbw-relay-5.json.gz").exists()


def test_an_unfinished_record_is_never_served_as_a_replay(tmp_path):
    g, asked, _ = with_relay(tmp_path, {awbw_games.MIRROR.format(gid=5): (404, b"", "text/html")},
                             {0: api_turn(0), 1: api_turn(1)})
    async def go():
        st, body = await until_done(g, "5")
        assert st == 404 and body["error"] == "not_available"
        assert not g.available("5")
    asyncio.run(go())
    assert asked == [awbw_games.MIRROR.format(gid=5)]


def test_a_copy_with_turns_missing_waits_for_the_mirror_and_gives_way_to_it(tmp_path):
    g, asked, _ = with_relay(tmp_path, {awbw_games.MIRROR.format(gid=5): (404, b"", "text/html")},
                             {0: api_turn(0), 2: api_turn(2, over=True)})
    async def go():
        st, body = await until_done(g, "5")
        assert st == 200 and not body.final, "the mirror lacks it: the relay's copy, gaps and all"
        assert json.loads(gzip.decompress(body))["missing"] == 1
        # The mirror gets it: its copy replaces the relay's.
        g.responses = None
        led = json.loads((tmp_path / "awbw/fetched/5.json").read_text()); led["retry_after"] = 0
        (tmp_path / "awbw/fetched/5.json").write_text(json.dumps(led)); g.refused.clear()
        async def get(gid, url, host, what):
            asked.append(url)
            return {awbw_games.MIRROR.format(gid=5): (200, replay_zip(True), "application/zip"),
                    awbw_games.AWBW_MAP.format(mid=9): (200, json.dumps(MAP).encode(), "application/json")}[url]
        g._get = get
        st, body = await until_done(g, "5")
        assert st == 200 and body.final and json.loads(gzip.decompress(body))["meta"]["map"] == "Tiny"
    asyncio.run(go())


def test_a_game_that_ends_while_followed_becomes_the_relays_copy(tmp_path):
    g, asked, reps = with_relay(tmp_path, {}, {0: api_turn(0), 1: api_turn(1)})
    assert not g.available("5")
    assert g.ended("5", {2: api_turn(2, over=True)}) is True
    async def go():
        st, body = await g.lookup("5")
        assert st == 200 and body.final
    asyncio.run(go())
    assert asked == []


def test_build_streams_records_to_libaw_and_puts_the_games_fields_first(tmp_path):
    # A stand-in for libaw's --game-storyboard -: reads one record a line, prints a storyboard.
    fake = tmp_path / "fake-libaw"
    fake.write_text("#!/usr/bin/env python3\nimport sys, json\nassert sys.argv[1:] == ['--game-storyboard', '-']\n"
                    "n = sum(1 for l in sys.stdin if l.strip())\nprint(json.dumps({'format': 'libaw-game', 'turns': list(range(n))}))\n")
    fake.chmod(0o755)
    g = AwbwGames(FakeStore(tmp_path), bin_=str(fake))
    data = g._build(7, ({"day": i} for i in range(3)), {"kind": "awbw"})
    doc = json.loads(gzip.decompress(data))
    assert list(doc)[:3] == ["game", "source", "meta"] and doc["game"] == 7 and doc["turns"] == [0, 1, 2]
    assert g.store.read_bytes("replays/awbw-7.json.gz") == data


def test_build_reports_libaw_rejecting_the_game(tmp_path):
    fake = tmp_path / "fake-libaw"
    fake.write_text("#!/usr/bin/env python3\nimport sys\nsys.stdin.read()\nsys.exit('bad turn 2')\n")
    fake.chmod(0o755)
    g = AwbwGames(FakeStore(tmp_path), bin_=str(fake))
    import pytest
    with pytest.raises(RuntimeError, match="bad turn 2"):
        g._build(7, [{"day": 1}], {})
