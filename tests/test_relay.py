import asyncio, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import relay  # noqa: E402
import app as appmod  # noqa: E402


def turn(n, nxt=None):
    acts = [{"action": "Move"}]
    if nxt:
        acts.append({"action": "NextTurn", "day": nxt[0], "nextPId": nxt[1]})
    return {"n": n, "actions": acts}


def test_stream_game():
    st = {"game": {"game_id": "1769874"}, "stats": {"historyTurns": 21, "fog": False}}
    assert relay.stream_game(st) == (1769874, 21, False)
    assert relay.stream_game({"stats": {"gameId": "5", "fog": True}}) == (5, 0, True)
    assert relay.stream_game({}) is None and relay.stream_game(None) is None


def test_walker_keeps_last_finished_and_resumes_from_in_progress():
    # AWBW: turns 0..2 finished, turn 3 in progress.
    game = {0: turn(0, (1, "b")), 1: turn(1, (2, "a")), 2: turn(2, (2, "b")), 3: turn(3)}
    asked = []
    async def fetch(p):
        asked.append((p["turn"], p["turnDay"], p["turnPId"], p["initial"])); return game[p["turn"]]
    async def sleep(_): pass
    w = relay.Walker(7)
    assert asyncio.run(w.walk(fetch, sleep)) is True
    assert w.finished[0] == 2 and w.cursor == (3, 2, "b")
    assert asked == [(0, 1, None, True), (1, 1, "b", False), (2, 2, "a", False), (3, 2, "b", False)]
    # Nothing new: one request (the turn still in progress), no new board.
    asked.clear()
    assert asyncio.run(w.walk(fetch, sleep)) is False and asked == [(3, 2, "b", False)]
    # Turn 3 ends: two requests (3, now finished, and 4, in progress).
    game[3] = turn(3, (3, "a")); game[4] = turn(4); asked.clear()
    assert asyncio.run(w.walk(fetch, sleep)) is True and w.finished[0] == 3 and len(asked) == 2


def test_walker_shows_the_final_turn_and_then_stops():
    # Turn 1 is the last: a resignation that ends the game, with no NextTurn.
    final = {"actions": [{"action": "Resign", "playerId": 5, "GameOver": {"winners": [6], "losers": [5], "message": "The game is over! B is the winner!"}}]}
    game = {0: turn(0, (1, "b")), 1: final}
    asked = []
    async def fetch(p):
        asked.append(p["turn"]); return game[p["turn"]]
    async def sleep(_): pass
    w = relay.Walker(7)
    assert asyncio.run(w.walk(fetch, sleep)) is True
    assert w.finished == (1, final) and w.over["winners"] == [6]
    asked.clear()
    assert asyncio.run(w.walk(fetch, sleep)) is False and asked == []   # nothing more fetched
    # An elimination by capture carries it one level down.
    assert relay.game_over({"actions": [{"action": "Capt", "eliminated": {"GameOver": {"winners": [1]}}}]}) == {"winners": [1]}
    assert relay.game_over({"actions": [{"action": "Capt"}]}) is None


def test_walker_stops_on_a_repeated_next_turn():
    async def fetch(p): return turn(p["turn"], (1, "a"))
    async def sleep(_): pass
    w = relay.Walker(7)
    assert asyncio.run(w.walk(fetch, sleep)) is True and w.finished[0] == 0 and w.cursor[0] == 1


R1 = {"market_id": 14508, "status": "resolved", "resolved_at": "2026-11-26T02:35:49Z", "results": [
    {"username": "quantbot", "pnl": 997, "via_api": True, "is_bot": False},
    {"username": "soccer152", "pnl": 86, "via_api": True, "is_bot": False},
    {"username": "chatter", "pnl": 50, "via_api": False, "is_bot": False},
    {"username": "The House", "pnl": -345, "via_api": False, "is_bot": True}]}
R2 = {"market_id": 14509, "status": "resolved", "resolved_at": "2026-11-26T03:30:00Z", "results": [
    {"username": "soccer152", "pnl": 1200, "via_api": True, "is_bot": False},
    {"username": "quantbot", "pnl": -100, "via_api": True, "is_bot": False},
    {"username": "The House", "pnl": 20, "via_api": False, "is_bot": True}]}
CANCELLED = {"market_id": 14510, "status": "cancelled", "results": []}


def test_season_rows_bots_only_house_apart():
    s = relay.season_rows([R1, R2, CANCELLED])
    assert [b["name"] for b in s["bots"]] == ["soccer152", "quantbot"]
    assert s["bots"][0] == {"name": "soccer152", "games": 2, "pnl": 1286.0, "won": 2, "best": 1200, "last": R2["resolved_at"]}
    assert s["bots"][1]["won"] == 1 and s["bots"][1]["pnl"] == 897.0
    assert s["house"] == {"name": "The House", "games": 2, "pnl": -325.0, "won": 1}
    assert s["markets"] == 2
    assert relay.season_rows([R1, R2], start=14509)["markets"] == 1


def test_season_once_per_market_and_persists(tmp_path):
    store = appmod.LocalStore(tmp_path)
    s = relay.Season(store, "season-1", 14508)
    assert s.add(R1) and not s.add(R1) and not s.add(None) and not s.add({"market_id": 14000, "status": "resolved"})
    s2 = relay.Season(store, "season-1", 14508)
    assert not s2.add(R1) and s2.add(R2)
    assert sorted(f.name for f in (tmp_path / "season-1").iterdir()) == ["14508.json", "14509.json"]
    # Another instance's row shows up on reload.
    other = relay.Season(store, "season-1", 14508)
    other.add({**R2, "market_id": 14511})
    s2.reload()
    assert 14511 in s2.ids and [r["market_id"] for r in s2.results] == [14508, 14509, 14511]
    assert s2.doc()["bots"][0]["name"] == "soccer152"


def test_app_serves_board_season_and_ws(tmp_path):
    from aiohttp.test_utils import TestClient, TestServer

    async def run():
        a = appmod.make_app(store=appmod.LocalStore(tmp_path), background=False)
        async with TestClient(TestServer(a)) as c:
            assert (await (await c.get("/board.json")).json()) == {"none": True, "age": None, "clock": None, "awbw": {"down": None}}
            hub = a["hub"]
            await hub.on_state({"last_result": R1, "game": {"game_id": "9"}, "stats": {"historyTurns": 3, "fog": True}})
            assert hub.target == (9, 3, True) and hub.want.is_set()
            season = await (await c.get("/season.json")).json()
            assert season["markets"] == 1 and season["bots"][0]["name"] == "quantbot"
            ws = await c.ws_connect("/ws")
            first, second = json.loads((await ws.receive()).data), json.loads((await ws.receive()).data)
            assert first["type"] == "board" and second["type"] == "season"
            assert json.loads((await ws.receive()).data)["type"] == "clock"
            assert json.loads((await ws.receive()).data) == {"type": "awbw", "awbw": {"down": None}}
            await hub.set_board({"game": 9, "fog": True})
            assert json.loads((await ws.receive()).data) == {"type": "board", "board": {"game": 9, "fog": True}, "age": 0}
            await ws.close()
            assert (await c.get("/")).status == 200
            r = await c.get("/season.json")
            assert r.headers["Access-Control-Allow-Origin"] == "*"
            h = await (await c.get("/health")).json()
            assert h["ok"] and h["season_markets"] == 1 and h["heard_s"] is not None
            assert "BATTLE_LAB_RELAY" in await (await c.get("/config.js")).text()
            assert (await c.get("/campaign")).status == 200
            r = await c.get("/practice?map=editor", allow_redirects=False)
            assert r.status == 302 and r.headers["Location"] == "/campaign?map=editor"
    asyncio.run(run())


def test_supervise_restarts_a_crashed_loop():
    runs = []
    async def boom():
        runs.append(1)
        if len(runs) < 2:
            raise RuntimeError("x")
        raise asyncio.CancelledError
    async def run():
        orig = asyncio.sleep
        async def fast(_): await orig(0)
        appmod.asyncio.sleep = fast
        try:
            await appmod.supervise("t", boom)
        except asyncio.CancelledError:
            pass
        finally:
            appmod.asyncio.sleep = orig
    asyncio.run(run())
    assert len(runs) == 2


def test_board_survives_a_restart(tmp_path):
    async def run():
        store = appmod.LocalStore(tmp_path)
        hub = appmod.Hub(store)
        await hub.set_board({"game": 5, "turn": 3})
        again = appmod.Hub(store)
        assert again.board == {"game": 5, "turn": 3} and again.board_at == hub.board_at
    asyncio.run(run())


def test_exhibition_leaderboard_survives_a_restart(tmp_path):
    # The feed sends its leaderboard only after a game or on reconnecting, so a relay restart
    # (a deploy) served the empty one until the next game ended (2026-11-29).
    lb = {"games": 35, "bots": [{"name": "Towerbot"}], "cos": [{"co": "Javier"}], "brains": [{"engine": "search AI"}]}

    async def run():
        store = appmod.LocalStore(tmp_path)
        assert appmod.Hub(store).exhibition_lb is None
        await appmod.Hub(store).exhibition_data(json.dumps({"type": "leaderboard", "leaderboard": lb}))
        assert appmod.Hub(store).exhibition_lb == lb
    asyncio.run(run())


def test_send_survives_a_viewer_leaving_mid_send(tmp_path):
    async def run():
        hub = appmod.Hub(appmod.LocalStore(tmp_path))
        got = []

        class Ws:
            def __init__(self, n): self.n = n
            async def send_str(self, msg):
                got.append(self.n)
                hub.clients.add(Ws(self.n + 10))   # someone joins while this send awaits
                await asyncio.sleep(0)
        hub.clients = {Ws(1), Ws(2)}
        await hub.send("x")
        assert sorted(got) == [1, 2]
    asyncio.run(run())


def test_clock_counts_from_a_seen_turn_change(tmp_path):
    async def run():
        hub = appmod.Hub(appmod.LocalStore(tmp_path))
        await hub.on_state({"game": {"game_id": 9}, "stats": {"currentTurnPid": 1}})
        assert hub.clock() == {"game": "9", "pid": "1", "elapsed": None, "left": None}   # joined mid-turn: unknown start
        await hub.on_state({"game": {"game_id": 9}, "stats": {"currentTurnPid": 2}})
        c = hub.clock()
        assert c["pid"] == "2" and 0 <= c["elapsed"] < 1
        again = appmod.Hub(appmod.LocalStore(tmp_path))                  # a restart keeps it
        assert again.clock()["pid"] == "2" and again.clock()["elapsed"] is not None
    asyncio.run(run())


def test_awbw_turn_clock_from_the_replay_and_the_live_feed():
    # AWBW writes times in US Eastern: 16:10:57 EST is 21:10:57 UTC.
    assert relay.awbw_time("2026-11-26 16:10:57") == 1795727457.0
    assert relay.awbw_time("bad") is None
    data = {"gameState": {"currentTurnPId": 7, "players": {"7": {"players_id": 7, "players_turn_start": "2026-11-26 16:10:57", "players_turn_clock": 746},
                                                            "8": {"players_id": 8, "players_turn_start": "2026-11-26 15:00:00", "players_turn_clock": 900}}}}
    assert relay.turn_clock(data) == (7, 1795727457.0, 746)
    assert relay.turn_clock({}) is None


def test_awbw_down_is_told_to_pages_once_and_cleared(tmp_path):
    import asyncio

    async def go():
        hub = appmod.Hub(appmod.LocalStore(tmp_path))
        sent = []
        async def send(m): sent.append(json.loads(m))
        hub.send = send
        await hub.set_awbw(False)
        await hub.set_awbw(False)   # still down: nothing new
        assert hub.awbw()["down"] == 0 and [m["type"] for m in sent] == ["awbw"]
        await hub.set_awbw(True)
        assert hub.awbw() == {"down": None} and sent[-1] == {"type": "awbw", "awbw": {"down": None}}
    asyncio.run(go())


def test_season_backfills_from_results(tmp_path):
    s = relay.Season(appmod.LocalStore(tmp_path), "season-1", 14508)
    s.add(R2)
    # /v1/results lists newest first; a game the push feed missed (R1) is filled in, in order.
    doc = {"games": [{**R2, "game_id": "1"}, CANCELLED, {**R1, "game_id": "2"}, {"market_id": 14000, "status": "resolved"}]}
    assert s.add_results(doc) == 2 and [r["market_id"] for r in s.results] == [14508, 14509, 14510]
    assert s.add_results(doc) == 0 and s.add_results(None) == 0 and s.add_results({"games": "x"}) == 0


def test_exhibition_event_passes_only_storyboards():
    sb = {"format": "libaw-storyboard", "version": 1, "start": {}, "steps": [], "game": 1}
    assert relay.exhibition_event(json.dumps({"type": "board", "board": sb})) == sb
    assert relay.exhibition_event(json.dumps({"type": "board", "board": {"none": True, "x": 1}})) == {"none": True}
    assert relay.exhibition_event(json.dumps({"type": "board", "board": {"steps": []}})) is None
    assert relay.exhibition_event(json.dumps({"type": "chatter", "board": sb})) is None
    assert relay.exhibition_event("not json") is None


def test_exhibition_chat_keeps_only_page_fields():
    line = {"game": 1, "turn": 2, "step": 3, "team": "A", "name": "Repairbot", "text": "Build a Tank.", "secret": "x"}
    got = relay.exhibition_chat(json.dumps({"type": "chat", "line": line}))
    assert got == {k: v for k, v in line.items() if k != "secret"}
    assert relay.exhibition_chat(json.dumps({"type": "chat", "line": {"text": " "}})) is None
    assert relay.exhibition_chat(json.dumps({"type": "board", "board": {}})) is None


def test_exhibition_leaderboard_keeps_only_its_tables():
    lb = {"games": 2, "bots": [{"name": "Repairbot", "registry": "search-ai"}], "cos": [], "brains": [{"engine": "search AI"}], "results": "private",
          "unranked": {"games": 1, "bots": [{"name": "Hostbot", "engine": "hosted", "registry": "hb", "games": 1, "wins": 0}]}}
    assert relay.exhibition_leaderboard(json.dumps({"type": "leaderboard", "leaderboard": lb})) == {k: lb[k] for k in ("games", "bots", "cos", "brains", "unranked")}
    assert relay.exhibition_leaderboard(json.dumps({"type": "chat", "line": {}})) is None


def test_exhibition_ingest_needs_the_token_and_rebroadcasts(tmp_path, monkeypatch):
    import gzip
    from aiohttp.test_utils import TestClient, TestServer
    sb = {"format": "libaw-storyboard", "game": 7, "turn": 1, "steps": [], "start": {}}
    line = {"game": 7, "turn": 1, "step": 0, "team": "A", "pid": 1, "name": "Fixbot", "text": "push east", "secret": "x"}
    events = [{"type": "board", "board": sb}, {"type": "chat", "line": line},
              {"type": "leaderboard", "leaderboard": {"games": 1, "bots": [], "cos": [], "brains": [], "log": "x"}}]
    body = "\n".join(json.dumps(e) for e in events)

    async def run():
        monkeypatch.setattr(appmod, "EXHIBITION_TOKEN", None)
        a = appmod.make_app(store=appmod.LocalStore(tmp_path), background=False)
        async with TestClient(TestServer(a)) as c:
            assert (await c.post("/exhibition/ingest", data=body)).status == 404   # off without a token
        monkeypatch.setattr(appmod, "EXHIBITION_TOKEN", "s3cret")
        a = appmod.make_app(store=appmod.LocalStore(tmp_path), background=False)
        async with TestClient(TestServer(a)) as c:
            assert (await c.post("/exhibition/ingest", data=body)).status == 401
            assert (await c.post("/exhibition/ingest", data=body, headers={"Authorization": "Bearer nope"})).status == 401
            ws = await c.ws_connect("/ws")
            kinds = [json.loads((await ws.receive()).data)["type"] for _ in range(5)]
            assert "exhibition" in kinds   # a pushed feed is announced like a pulled one
            auth = {"Authorization": "Bearer s3cret"}
            r = await c.post("/exhibition/ingest", data=gzip.compress(body.encode()), headers={**auth, "Content-Encoding": "gzip"})
            assert (await r.json()) == {"ok": True, "events": 3, "used": 3}
            assert json.loads((await ws.receive()).data) == {"type": "exhibition", "board": sb, "age": 0}
            got = json.loads((await ws.receive()).data)
            assert got["type"] == "exhibition_chat" and "secret" not in got["line"]
            # A resend after the feed reconnects doesn't double the chat.
            await c.post("/exhibition/ingest", data=body, headers=auth)
            chat = await (await c.get("/exhibition-chat.json")).json()
            assert chat["game"] == 7 and len(chat["lines"]) == 1 and chat["lines"][0]["text"] == "push east"
            assert (await (await c.get("/exhibition.json")).json())["game"] == 7
            assert "log" not in await (await c.get("/exhibition-leaderboard.json")).json()
            await ws.close()
    asyncio.run(run())


def test_exhibition_game_is_the_turns_so_far(tmp_path, monkeypatch):
    from aiohttp.test_utils import TestClient, TestServer
    seats = {"1": {"username": "Alpha", "engine": "search"}, "2": {"username": "Beta", "engine": "greedy"}}
    start = {"width": 2, "height": 1, "players": [{"id": 1, "co": "Andy", "team": "A"}, {"id": 2, "co": "Sami", "team": "B"}]}
    sb = lambda turn, steps, game=7: {"format": "libaw-storyboard", "game": game, "turn": turn, "day": 1 + turn // 2, "steps": steps,
                                      "start": start, "names": {"1": "Alpha", "2": "Beta"}, "exhibition": {"map": "Two Tiles", "seats": seats}}

    async def run():
        monkeypatch.setattr(appmod, "EXHIBITION_TOKEN", "s3cret")
        a = appmod.make_app(store=appmod.LocalStore(tmp_path), background=False)
        auth = {"Authorization": "Bearer s3cret"}
        async with TestClient(TestServer(a)) as c:
            assert (await (await c.get("/exhibition-game.json")).json())["turns"] == []
            for b in (sb(1, [{"type": "end"}]), sb(2, []), sb(2, [{"type": "end"}])):
                await c.post("/exhibition/ingest", data=json.dumps({"type": "board", "board": b}), headers=auth)
            r = await c.get("/exhibition-game.json")
            assert r.status == 200 and r.headers.get("Access-Control-Allow-Origin") == "*"
            g = await r.json()
            assert g["format"] == "libaw-game" and [t["turn"] for t in g["turns"]] == [1, 2]
            assert g["turns"][1]["steps"] == [{"type": "end"}], "each turn as its last board"
            assert g["meta"]["map"] == "Two Tiles" and g["meta"]["game"] == 7
            assert [(p["name"], p["brain"]) for p in g["meta"]["players"]] == [("Alpha", "search"), ("Beta", "greedy")]
            await c.post("/exhibition/ingest", data=json.dumps({"type": "board", "board": sb(1, [], game=8)}), headers=auth)
            assert [t["game"] for t in (await (await c.get("/exhibition-game.json")).json())["turns"]] == [8], "a new game starts over"
        # A restart: game 7's finished turn was kept, and comes back when its boards do.
        a = appmod.make_app(store=appmod.LocalStore(tmp_path), background=False)
        async with TestClient(TestServer(a)) as c:
            await c.post("/exhibition/ingest", data=json.dumps({"type": "board", "board": sb(3, [])}), headers=auth)
            g = await (await c.get("/exhibition-game.json")).json()
            assert [t["turn"] for t in g["turns"]] == [1, 2, 3]
    asyncio.run(run())


def test_arena_page_and_the_old_address_redirects(tmp_path):
    from aiohttp.test_utils import TestClient, TestServer

    async def run():
        a = appmod.make_app(store=appmod.LocalStore(tmp_path), background=False)
        async with TestClient(TestServer(a)) as c:
            r = await c.get("/arena")
            assert r.status == 200 and "Arena" in await r.text() and "libaw-arena" in await r.text()
            r = await c.get("/exhibition", allow_redirects=False)
            assert r.status == 301 and r.headers["Location"] == "/arena"
    asyncio.run(run())


def test_exhibition_reel_keeps_only_page_fields():
    sb = {"format": "libaw-storyboard", "game": 7, "turn": 3, "steps": [], "start": {}, "pick": [2, "x"], "captions": {"4": "x" * 500}}
    card = {"game": 7, "turn": 3, "headline": "Fixbot takes a City.", "name": "Fixbot", "secret": 1}
    got = relay.exhibition_reel(json.dumps({"type": "reel", "card": card, "reel": sb}))
    assert got[0] == {"game": 7, "turn": 3, "headline": "Fixbot takes a City.", "name": "Fixbot"}
    assert got[1]["pick"] == [2] and len(got[1]["captions"]["4"]) == 200 and got[1]["speakers"] == {}
    assert relay.exhibition_reel(json.dumps({"type": "reel", "card": card, "reel": {"steps": []}})) is None
    assert relay.exhibition_reel(json.dumps({"type": "chat", "line": {}})) is None


def test_exhibition_reels_are_kept_served_and_announced(tmp_path, monkeypatch):
    from aiohttp.test_utils import TestClient, TestServer
    sb = {"format": "libaw-storyboard", "game": 7, "turn": 1, "steps": [], "start": {}}
    reel = lambda g, t: {"type": "reel", "card": {"game": g, "turn": t, "headline": f"turn {t}"}, "reel": {**sb, "turn": t, "pick": [0]}}
    events = [{"type": "board", "board": sb}, reel(7, 1), reel(6, 9), reel(7, 2), reel(7, 2)]
    body = "\n".join(json.dumps(e) for e in events)

    async def run():
        monkeypatch.setattr(appmod, "EXHIBITION_TOKEN", "s3cret")
        a = appmod.make_app(store=appmod.LocalStore(tmp_path), background=False)
        async with TestClient(TestServer(a)) as c:
            ws = await c.ws_connect("/ws")
            for _ in range(5):
                await ws.receive()
            r = await c.post("/exhibition/ingest", data=body, headers={"Authorization": "Bearer s3cret"})
            assert (await r.json())["used"] == 4   # the old game's reel is dropped
            kinds = [json.loads((await ws.receive()).data) for _ in range(3)]
            assert [k["type"] for k in kinds] == ["exhibition", "exhibition_reel", "exhibition_reel"]   # turn 2 once
            assert "reel" not in kinds[1]
            cards = await (await c.get("/exhibition-reels.json")).json()
            assert cards["game"] == 7 and [x["turn"] for x in cards["cards"]] == [1, 2]
            doc = await (await c.get("/exhibition-reel.json?turn=2")).json()
            assert doc["turn"] == 2 and doc["pick"] == [0] and doc["card"]["headline"] == "turn 2"
            assert (await c.get("/exhibition-reel.json?turn=5")).status == 404
            await ws.close()
    asyncio.run(run())


def test_commentary_chunks_a_live_turn_and_ends_it_with_a_headline(tmp_path, monkeypatch):
    # The stream game's live commentary: a chunk per burst of moves, lines keyed by step, ahead of
    # the board (which goes out BOARD_DELAY s late); the next turn's board ends the last one.
    monkeypatch.setattr(appmod, "CAST_ON", True)
    monkeypatch.setattr(appmod, "GATHER", 0.01)
    monkeypatch.setattr(appmod, "BOARD_DELAY", 0.2)
    sb = lambda t, n, **k: {"format": "libaw-storyboard", "game": 9, "turn": t, "day": 3, "player": 1, "names": {"1": "Ann"},
                            "start": {"players": [{"id": 1, "co": "Andy"}]}, "steps": [{"type": "move"}] * n, **k}
    asked = []

    async def post(body):
        asked.append({k: body[k] for k in ("start", "said", "final", "context")} | {"n": len(body["storyboard"]["steps"])})
        st = body["start"]
        return {"card": {"headline": "Ann holds the line." if body["final"] else None}, "lines": {str(st): f"line at {st}"}}

    async def run():
        hub = appmod.Hub(appmod.LocalStore(tmp_path))
        hub.cast.post = post
        sent = []
        async def send(m): sent.append(json.loads(m))
        hub.send = send
        await hub.set_board(sb(4, 0, live=True))          # a new game: out at once
        assert hub.shown["turn"] == 4
        await hub.set_board(sb(4, 2, live=True))
        assert len(hub.shown["steps"]) == 0                # the board waits
        await asyncio.sleep(0.1)
        assert asked[0] == {"start": 0, "said": {}, "final": False, "context": [], "n": 2}
        assert [m["type"] for m in sent] == ["board", "commentary"]   # the line before its board
        await asyncio.sleep(0.2)
        assert len(hub.shown["steps"]) == 2
        await hub.set_board(sb(4, 3, live=True))
        await asyncio.sleep(0.1)
        assert asked[1]["start"] == 2 and asked[1]["said"] == {"0": "line at 0"}
        await hub.set_board(sb(5, 0, live=True))           # the next turn: turn 4 ends
        await asyncio.sleep(0.1)
        assert asked[2]["final"] and asked[2]["start"] == 3
        c = hub.cast.doc()["cards"][0]
        assert c["final"] and c["headline"] == "Ann holds the line." and c["lines"] == {"0": "line at 0", "2": "line at 2", "3": "line at 3"}
        assert "upto" not in c
        # A restart keeps it and asks nothing again.
        again = appmod.Cast(hub)
        assert again.doc()["cards"][0]["lines"] == c["lines"]
        await hub.set_board({"game": 9, "fog": True})     # fog: no commentary
        assert len(asked) == 3
    asyncio.run(run())


def test_app_serves_arena_season_files(tmp_path):
    import gzip
    from aiohttp.test_utils import TestClient, TestServer

    store = appmod.LocalStore(tmp_path)
    store.write_bytes("arena-season/0/standings.json", b'{"rows": []}')
    store.write_bytes("arena-season/0/games/9000000011.json", gzip.compress(b'{"format": "libaw-game", "turns": []}'))
    store.write_bytes("arena-season/0/transcripts/9000000011-1.json", b'{"entries": []}')
    store.write_bytes("arena-season/0/records/9000000011.json", b'{"format": "libaw-arena-referee-record"}')

    async def run():
        a = appmod.make_app(store=store, background=False)
        async with TestClient(TestServer(a)) as c:
            r = await c.get("/arena-season/0/standings.json")
            assert r.status == 200 and (await r.json()) == {"rows": []}
            assert r.headers["Access-Control-Allow-Origin"] == "*"
            r = await c.get("/arena-season/0/games/9000000011.json")
            assert r.status == 200 and (await r.json())["format"] == "libaw-game"   # sent gzipped, read plain
            assert (await c.get("/arena-season/0/transcripts/9000000011-1.json")).status == 200
            assert (await c.get("/arena-season/0/records/9000000011.json")).status == 200
            for bad in ("/arena-season/0/../secret.json", "/arena-season/0/games/x.json", "/arena-season/0/other.json",
                        "/arena-season/0/transcripts/9000000011-2.json", "/arena-season/A_B/standings.json",
                        "/arena-season/0/records/x.json"):
                assert (await c.get(bad)).status == 404, bad
    asyncio.run(run())


def test_a_card_keeps_the_co_with_the_barred_name_and_drops_the_word_elsewhere():
    word = "Fl" "ak"
    card = {"co": word, "headline": "Push", "lines": {"1": "Tanks roll east.", "2": word + "Bot thinks."}, "speakers": {"1": "Ann", "2": "Bo"}}
    pub = appmod.Cast._public(card)
    assert pub["co"] == word and pub["lines"] == {"1": "Tanks roll east."} and pub["speakers"] == {"1": "Ann"}
    assert appmod.Cast._public({**card, "co": word + "Bot"})["co"] is None


def test_stream_mode_beacon_and_expiry(tmp_path):
    from aiohttp.test_utils import TestClient, TestServer

    async def run():
        appmod.STREAM_MODE.clear(); appmod.STREAM_MODE["mode"] = "arena"
        a = appmod.make_app(store=appmod.LocalStore(tmp_path), background=False)
        async with TestClient(TestServer(a)) as c:
            assert (await (await c.get("/stream-mode.json")).json()) == {"mode": "arena"}
            r = await c.post("/stream-mode", data=json.dumps({"mode": "battleground", "game": "1781971", "market": 15400, "delay": 300}))
            assert r.status == 204 and r.headers["Access-Control-Allow-Origin"] == "*"
            d = await (await c.get("/stream-mode.json")).json()
            assert d["mode"] == "battleground" and d["game"] == "1781971" and d["market"] == 15400 and d["delay"] == 300
            since = d["since"]
            await c.post("/stream-mode", data=json.dumps({"mode": "battleground", "game": "1781971", "market": 15400}))
            assert (await (await c.get("/stream-mode.json")).json())["since"] == since   # a heartbeat keeps the segment's start
            assert (await c.post("/stream-mode", data="nope")).status == 400
            assert (await c.post("/stream-mode", data=json.dumps({"mode": "battleground", "game": "x"}))).status == 400
            assert appmod.stream_mode_now(now=d["at"] + appmod.STREAM_MODE_TTL + 1) == {"mode": "arena"}   # no beacon: the Arena
            await c.post("/stream-mode", data=json.dumps({"mode": "arena"}))
            assert (await (await c.get("/stream-mode.json")).json()) == {"mode": "arena"}
    asyncio.run(run())


def test_delayed_board_and_state(tmp_path):
    from aiohttp.test_utils import TestClient, TestServer

    async def run():
        a = appmod.make_app(store=appmod.LocalStore(tmp_path), background=False)
        hub = a["hub"]
        now = appmod.time.time()
        appmod.remember(hub.hist_board, {"game": 9, "turn": 1, "steps": [1]}, now - 400, same=lambda x, y: x.get("turn") == y.get("turn"))
        appmod.remember(hub.hist_board, {"game": 9, "turn": 1, "steps": [1, 2]}, now - 398, same=lambda x, y: x.get("turn") == y.get("turn"))
        appmod.remember(hub.hist_board, {"game": 9, "turn": 2, "steps": [1]}, now - 100, same=lambda x, y: x.get("turn") == y.get("turn"))
        assert len(hub.hist_board) == 2   # the same turn further along, within 5 s, replaced the first
        appmod.remember(hub.hist_state, {"game": {"game_id": "9"}, "n": 1}, now - 350, same=lambda x, y: True, every=4)
        async with TestClient(TestServer(a)) as c:
            b = await (await c.get("/board.json?delay=300")).json()
            assert b["turn"] == 1 and b["steps"] == [1, 2] and 95 <= b["age"] <= 105 and b["delay"] == 300
            assert (await (await c.get("/board.json?delay=60")).json())["turn"] == 2
            assert (await (await c.get("/board.json?delay=600")).json())["none"]
            assert (await (await c.get("/bg-state.json?delay=300")).json())["n"] == 1
            assert "n" not in await (await c.get("/bg-state.json?delay=360")).json()
        appmod.remember(hub.hist_board, {"game": 9, "turn": 3}, now + appmod.HIST_S, same=lambda x, y: False)
        assert len(hub.hist_board) == 1   # older than HIST_S: dropped
    asyncio.run(run())


def test_stream_config_off_by_default_and_skip_list(tmp_path):
    from aiohttp.test_utils import TestClient, TestServer

    async def run():
        appmod.STREAM_CONFIG.update(at=0.0, doc={})
        appmod.BG_TIME["segs"] = None
        a = appmod.make_app(store=appmod.LocalStore(tmp_path), background=False)
        hub = a["hub"]
        st = {"game": {"game_id": "9"}, "market": {"outcomes": [{"name": "Alice"}, {"name": "Bob"}], "metadata": {"players": [{"username": "Alice"}]}}}
        appmod.remember(hub.hist_state, st, appmod.time.time(), same=lambda x, y: True)
        async with TestClient(TestServer(a)) as c:
            d = await (await c.get("/stream-config.json")).json()
            assert (d["battleground"], d["game"], d["skip"], d["notable"], d["share"], d["room"]) == (False, "9", False, False, 0, True)
            hub.store.write("stream-config.json", json.dumps({"battleground": True, "skip": ["bob "]}))
            appmod.STREAM_CONFIG["at"] = 0.0
            d = await (await c.get("/stream-config.json")).json()
            assert (d["battleground"], d["skip"]) == (True, True) and "bob" not in json.dumps(d)   # the list itself is never served
            assert (await (await c.get("/bg-state.json")).json())["skip"] is True
            assert d["look"] is None
            for look, served in (("classic", "classic"), ("<b>", None)):   # the featured page's earlier look, without a deploy
                hub.store.write("stream-config.json", json.dumps({"look": look}))
                appmod.STREAM_CONFIG["at"] = 0.0
                assert (await (await c.get("/stream-config.json")).json())["look"] == served
    asyncio.run(run())


def test_tournament_stream_mode_on_and_off(tmp_path):
    """stream-config.json {"tournament": slug} turns the stream's tournament mode on; without it, off. Battleground
    stays off and its share untouched. Made-up players; no AWBW (background off, no fetch)."""
    from aiohttp.test_utils import TestClient, TestServer

    async def run():
        appmod.STREAM_CONFIG.update(at=0.0, doc={})
        appmod.BG_TIME["segs"] = None
        a = appmod.make_app(store=appmod.LocalStore(tmp_path), background=False)
        hub = a["hub"]
        hub.store.write("tournaments/test-cup.json", json.dumps({"name": "Test Cup", "players": ["Alpha", "Bravo"],
                                                                 "tiers": [{"tier": "T2", "map": {"id": 1, "name": "M"}}], "rules": {"fog": False}}))
        async with TestClient(TestServer(a)) as c:
            assert (await (await c.get("/tournament-stream.json")).json()) == {"on": False}
            hub.store.write("stream-config.json", json.dumps({"tournament": "test-cup"}))
            appmod.STREAM_CONFIG["at"] = 0.0
            cfg = await (await c.get("/stream-config.json")).json()
            assert cfg["tournament"] == "test-cup" and cfg["battleground"] is False and cfg["share"] == 0
            d = await (await c.get("/tournament-stream.json")).json()
            assert d["on"] and d["name"] == "Test Cup" and d["games"] == [] and d["featured"] is None
            hub.store.write("stream-config.json", json.dumps({"tournament": "../etc"}))
            appmod.STREAM_CONFIG["at"] = 0.0
            assert (await (await c.get("/tournament-stream.json")).json()) == {"on": False}
            assert (await (await c.get("/stream-mode.json")).json()) == {"mode": "arena"}
    asyncio.run(run())


def test_notable_players_only():
    st = {"market": {"status": "open", "outcomes": [{"name": "rip_"}, {"name": "Bob"}],
                     "metadata": {"players": [{"username": "rip_", "rating": 1200}, {"username": "Bob", "rating": 1650}]}}}
    assert appmod.notable(st, appmod.NOTABLE) == ["rip_"]
    assert appmod.notable(st, ["juggermaster_bot"]) == []
    assert appmod.notable(st, [], min_rating=1600) == ["Bob (rated 1650)"]
    assert appmod.notable({**st, "market": {**st["market"], "status": "resolved"}}, appmod.NOTABLE) == []


def test_battleground_time_cap(tmp_path):
    async def run():
        appmod.BG_TIME["segs"] = None
        hub = appmod.Hub(appmod.LocalStore(tmp_path))
        t = 1_000_000.0
        for k in range(0, 3600, 30):                       # an hour of beacons on one game
            await appmod.bg_time_add(hub, "9", t + k)
        await appmod.bg_time_add(hub, "10", t + 7200)      # a later segment, another game
        segs = await appmod.bg_segs(hub)
        assert len(segs) == 2 and segs[0][1] - segs[0][0] == 3570
        assert abs(appmod.bg_used(segs, t + 7200) - 3570) < 1
        assert appmod.bg_used(segs, t + 3570 + appmod.BG_WINDOW + 1) == 0     # out of the window
        appmod.BG_TIME["segs"] = None                       # read back from the store (a restart)
        assert len(await appmod.bg_segs(hub)) == 2
    asyncio.run(run())


def test_stream_picks_need_a_desk_key(tmp_path):
    from aiohttp.test_utils import TestClient, TestServer

    async def run():
        a = appmod.make_app(store=appmod.LocalStore(tmp_path), background=False)
        book = a["market"].book
        tok = book.new_token(book.account_for_bot("Claude", label="Sonnet 5.5"), "key")
        async with TestClient(TestServer(a)) as c:
            body = json.dumps({"game": "9", "side": "Alice", "price": 0.42, "reason": "Sami's capture speed"})
            assert (await c.post("/stream-picks", data=body)).status == 401
            assert (await c.post("/stream-picks", data=body, headers={"Authorization": "Bearer " + tok})).status == 204
            d = await (await c.get("/stream-picks.json?game=9")).json()
            assert d["picks"][0]["label"] == "Sonnet 5.5" and d["picks"][0]["side"] == "Alice"
            assert (await (await c.get("/stream-picks.json?game=8")).json()) == {"picks": []}
    asyncio.run(run())


def test_busy_betting_and_swings():
    import collections
    now = 1_800_000_000.0
    iso = lambda t: appmod.time.strftime("%Y-%m-%d %H:%M:%S", appmod.time.gmtime(t))

    def st(p, trades=()):
        return {"market": {"id": 1, "status": "open", "outcomes": [{"id": 1, "price": p}, {"id": 2, "price": 1 - p}]}, "trades": list(trades)}
    tr = lambda i, t, cost=100, bot=False, src=None: {"id": i, "outcome_id": 1, "cost": cost, "is_bot": bot, "source": src, "created_at": iso(t)}
    quiet = [tr(1, now - 60), tr(2, now - 60, bot=True), tr(3, now - 60, src="api"), tr(4, now - 3600)]
    assert appmod.busy(collections.deque([(now - 30, st(0.5, quiet))]), now=now) == []
    many = [tr(i, now - 100) for i in range(10, 18)]
    assert appmod.busy(collections.deque([(now - 300, st(0.5, many[:4])), (now, st(0.5, many[4:]))]), now=now) == ["8 bets in 10 min"]
    assert appmod.busy(collections.deque([(now, st(0.5, [tr(30, now - 10, cost=3500)]))]), now=now) == ["3,500 gold bet in 10 min"]
    assert appmod.busy(collections.deque([(now - 500, st(0.3)), (now, st(0.58))]), now=now) == ["odds swung 28 points"]
    assert appmod.busy(collections.deque([(now - 900, st(0.3)), (now, st(0.58))]), now=now) == []   # the swing was too long ago


def test_trade_notes_need_a_key(tmp_path):
    from aiohttp.test_utils import TestClient, TestServer

    async def run():
        a = appmod.make_app(store=appmod.LocalStore(tmp_path), background=False)
        book = a["market"].book
        tok = book.new_token(book.account_for_bot("trader"), "key")
        async with TestClient(TestServer(a)) as c:
            body = json.dumps({"market": 15400, "outcome": "Alice", "note": "her  income\nlead"})
            assert (await c.post("/trade-notes", data=body)).status == 401
            assert (await c.post("/trade-notes", data=body, headers={"Authorization": "Bearer " + tok})).status == 204
            d = await (await c.get("/trade-notes.json?market=15400")).json()
            assert d["notes"][0]["username"] == "trader" and d["notes"][0]["note"] == "her income lead"
    asyncio.run(run())


def test_diplomacy_is_logged_apart_from_the_chat_and_served(tmp_path, monkeypatch):
    from aiohttp.test_utils import TestClient, TestServer
    sb = {"format": "libaw-storyboard", "game": 9, "turn": 3, "steps": [], "start": {}}
    msg = {"kind": "diplomacy", "event": "message", "game": 9, "turn": 3, "day": 1, "pid": 2, "name": "Honorbot", "co": "Max",
           "to": ["Copterbot"], "to_pids": [1], "text": "Leave my cities alone and I'll leave yours.", "secret": "x"}
    pact = {"kind": "diplomacy", "event": "pacts", "game": 9, "turn": 3, "day": 1, "pid": 2, "name": "Honorbot", "co": "Max",
            "text": "Honorbot pledges Copterbot (no captures)", "pacts": [{"pid": 1, "name": "Copterbot", "terms": "no_capture"}]}
    body = "\n".join(json.dumps(e) for e in [{"type": "board", "board": sb}, {"type": "chat", "line": msg}, {"type": "chat", "line": pact}])

    async def run():
        monkeypatch.setattr(appmod, "EXHIBITION_TOKEN", "s3cret")
        auth = {"Authorization": "Bearer s3cret"}
        a = appmod.make_app(store=appmod.LocalStore(tmp_path), background=False)
        async with TestClient(TestServer(a)) as c:
            r = await c.post("/exhibition/ingest", data=body, headers=auth)
            assert (await r.json())["used"] == 3
            await c.post("/exhibition/ingest", data=body, headers=auth)   # a resend isn't kept twice
            assert (await (await c.get("/exhibition-chat.json")).json())["lines"] == []   # not the team chat
            d = await (await c.get("/exhibition-diplomacy.json")).json()
            assert d["game"] == 9 and [e["seq"] for e in d["entries"]] == [1, 2] and "secret" not in d["entries"][0]
            assert d["entries"][0]["to"] == ["Copterbot"] and d["entries"][1]["pacts"][0]["terms"] == "no_capture"
            assert [e["seq"] for e in (await (await c.get("/exhibition-diplomacy.json?game=9&after=1")).json())["entries"]] == [2]
            g = await (await c.get("/exhibition-diplomacy.json?games=1")).json()
            assert g["games"][0]["game"] == 9 and g["games"][0]["entries"] == 2
        # Kept across a restart (the store).
        a = appmod.make_app(store=appmod.LocalStore(tmp_path), background=False)
        async with TestClient(TestServer(a)) as c:
            d = await (await c.get("/exhibition-diplomacy.json?game=9")).json()
            assert len(d["entries"]) == 2
    asyncio.run(run())


def test_a_games_result_goes_in_the_index():
    import diplomacy
    class Mem:
        def __init__(self): self.d = {}
        def read(self, n): return self.d.get(n)
        def write(self, n, t): self.d[n] = t
    lg = diplomacy.Log(Mem())
    e = diplomacy.entry({"kind": "diplomacy", "event": "result", "game": 3, "day": 20, "pid": None, "text": "Game over, day 20: team A wins",
                         "result": {"cooperation": 0.5, "team_a_won": True, "survivors_n": 2}})
    assert lg.add(e)["seq"] == 1
    assert lg.games_doc()["games"][0]["result"]["team_a_won"] is True
