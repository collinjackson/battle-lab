"""A fog game's board leaves the relay only as an AWBW spectator sees it (server/fog_view.py): hidden
units never reach a page, whether through /board.json, the stream's delayed /board.json?delay=, the
board socket, or Battleground's figures in /bg-state.json (what the desk's briefing reads)."""
import asyncio, copy, json, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import app as appmod  # noqa: E402
import fog_view  # noqa: E402
import relay  # noqa: E402

# libaw's terrain table, the tiles this fixture uses (data/terrain.json).
TABLE = {1: {"name": "Plain", "kind": "Plain"}, 34: {"name": "Neutral City", "kind": "Building", "building": "City"},
         35: {"name": "Neutral Base", "kind": "Building", "building": "Base"},
         111: {"name": "Missile Silo", "kind": "Building", "building": "Missile"}, 112: {"name": "Missile Silo Empty", "kind": "Plain"},
         133: {"name": "Neutral Com Tower", "kind": "Building", "building": "ComTower"},
         150: {"name": "Cobalt Ice Base", "kind": "Building", "building": "Base"},
         151: {"name": "Cobalt Ice City", "kind": "Building", "building": "City"},
         153: {"name": "Cobalt Ice HQ", "kind": "Building", "building": "HQ"},
         172: {"name": "Purple Lightning City", "kind": "Building", "building": "City"},
         174: {"name": "Purple Lightning HQ", "kind": "Building", "building": "HQ"}}

A, B = 4209066, 4209067
SECRET = ["202297784", "202297785", "Bomber", "Stealth", "Black Boat", "99123"]   # what the record has and no page may


def full_storyboard():
    """libaw's storyboard of a fog game's turn as AWBW's replay API gives it: every unit, hidden or not,
    the mover's funds, captures under way and the turn's actions."""
    units = {"202297784": {"id": 202297784, "kind": "Black Boat", "owner": A, "x": 1, "y": 0, "hp": {"lo": 91, "hi": 100}, "cargo": [],
                           "carried_by": None, "dived": False, "fuel": 57, "ammo": 0, "moved": False, "stunned": False},
             "202297785": {"id": 202297785, "kind": "Bomber", "owner": B, "x": 3, "y": 2, "hp": {"lo": 100, "hi": 100}, "cargo": [],
                           "carried_by": None, "dived": False, "fuel": 99, "ammo": 9, "moved": False, "stunned": False},
             "99123": {"id": 99123, "kind": "Stealth", "owner": B, "x": 2, "y": 2, "hp": {"lo": 100, "hi": 100}, "cargo": [],
                       "carried_by": None, "dived": True, "fuel": 60, "ammo": 6, "moved": False, "stunned": False}}
    buildings = [[0, 0, {"capture": 20, "owner": A, "terrain": 153}], [3, 0, {"capture": 20, "owner": A, "terrain": 150}],
                 [1, 1, {"capture": 10, "owner": B, "terrain": 172}], [2, 1, {"capture": 20, "owner": None, "terrain": 111}],
                 [3, 1, {"capture": 20, "owner": None, "terrain": 133}], [0, 2, {"capture": 20, "owner": A, "terrain": 151}],
                 [1, 2, {"capture": 12, "owner": B, "terrain": 174}]]
    return {"format": "libaw-storyboard", "version": 1, "day": 7, "player": A,
            "names": {str(A): "Ann", str(B): "Bo"}, "countries": {str(A): "ci", str(B): "pl"},
            "start": {"width": 4, "height": 3, "terrain": [1] * 12, "buildings": buildings, "units": units, "fog": True,
                      "partial": True, "day": 7, "current": A, "weather": "R", "weather_setting": "random", "powers": True,
                      "funds_per_property": 1000, "capture_limit": None, "unit_limit": 50, "banned": [], "campaign": None,
                      "move_override": {"202297785": 7}, "haunted": [], "lab_units": [], "quotas": [], "weather_seed": 1234,
                      "players": [{"id": A, "co": "Max", "team": str(A), "order": 1, "funds": 6000, "meter": 30000, "power": "N",
                                   "power_attack": 10, "cop_cost": 270000, "scop_cost": 540000, "eliminated": False},
                                  {"id": B, "co": "Von Bolt", "team": str(B), "order": 2, "funds": 12000, "meter": 90000, "power": "N",
                                   "power_attack": 0, "cop_cost": 450000, "scop_cost": 900000, "eliminated": False}]},
            "steps": [{"type": "move", "unit_id": 202297784, "path": [[1, 0], [2, 0]], "trapped": False},
                      {"type": "build", "unit": {"id": 202297786, "kind": "Bomber", "owner": A, "x": 3, "y": 0}},
                      {"type": "capture", "at": [1, 1], "capture": 10, "done": False, "new_owner": None}],
            "secret_extra": "Stealth at 2,2"}


def leaks(doc):
    text = json.dumps(doc)
    return [s for s in SECRET if s in text] + (["funds"] if any(p.get("funds") for p in (doc.get("start") or {}).get("players") or []) else [])


def test_a_spectator_sees_the_map_and_hqs_and_nothing_else():
    v = fog_view.spectator_board(full_storyboard(), TABLE)
    assert leaks(v) == []
    s = v["start"]
    assert s["units"] == {} and v["steps"] == [] and v["sight"] == [] and v["fogged"] and s["fog"]
    assert s["move_override"] == {} and s["weather_seed"] == 0 and "secret_extra" not in v
    owned = {(x, y): b["owner"] for x, y, b in s["buildings"] if b["owner"] is not None}
    assert owned == {(0, 0): A, (1, 2): B}                       # HQs keep their owners, nothing else does
    tiles = {(x, y): b["terrain"] for x, y, b in s["buildings"]}
    assert tiles[(3, 0)] == 35 and tiles[(1, 1)] == 34 and tiles[(0, 2)] == 34   # bases and cities neutral
    assert tiles[(2, 1)] == 112                                  # a silo shows empty, fired or not
    assert all(b["capture"] == 20 for _, _, b in s["buildings"])   # no capture under way shows
    assert [p["co"] for p in s["players"]] == ["Max", "Von Bolt"] and s["weather"] == "R" and v["day"] == 7


def test_anything_it_cannot_vouch_for_raises():
    sb = full_storyboard(); sb["start"]["terrain"][0] = 9999
    try:
        fog_view.spectator_board(sb, TABLE); raise AssertionError("unknown terrain passed")
    except ValueError:
        pass
    bad = fog_view.spectator_board(full_storyboard(), TABLE)
    for broken in ({**bad, "steps": [{"type": "move"}]}, {**bad, "sight": [[0, 0]]}, {**bad, "extra": 1},
                   {**bad, "start": {**bad["start"], "units": {"1": {}}}}):
        try:
            fog_view.check(broken, TABLE); raise AssertionError("check passed a leak")
        except ValueError:
            pass


def fog_record(i, nxt=None):
    acts = [{"action": "Move"}]
    if nxt:
        acts.append({"action": "NextTurn", "day": nxt[0], "nextPId": nxt[1]})
    return {"gameState": {"fog_array": [[1, 0], [0, 0]], "players": {}}, "actions": acts}


def test_the_relay_never_sends_hidden_units(tmp_path, monkeypatch):
    """Through the relay: the walker has a fog game's turns (everything in them), and every way a page
    can get the board (/board.json, ?delay=, the socket, the saved board) carries only the spectator's view."""
    from aiohttp.test_utils import TestClient, TestServer
    monkeypatch.setattr(appmod, "storyboard", lambda data: full_storyboard())
    monkeypatch.setattr(fog_view, "terrain_table", lambda path=None: TABLE)

    async def run():
        a = appmod.make_app(store=appmod.LocalStore(tmp_path), background=False)
        async with TestClient(TestServer(a)) as c:
            hub = a["hub"]
            ws = await c.ws_connect("/ws")
            for _ in range(4):
                await ws.receive()                                   # board, season, clock, awbw
            # Battleground doesn't say fog (its flag missing): the record's own fog_array decides.
            hub.target = (1770001, 2, False)
            w = hub.walker = relay.Walker(1770001)
            w.finished = (1, fog_record(1, (2, B))); w.turns = {0: fog_record(0, (1, B)), 1: w.finished[1]}
            w.current = (2, fog_record(2))
            await hub.show_walker()
            assert w.fog
            msg = json.loads((await ws.receive()).data)
            assert msg["type"] == "board" and msg["board"]["fogged"] and leaks(msg) == []
            now = await (await c.get("/board.json")).json()
            assert now["fogged"] and now["start"]["units"] == {} and leaks(now) == []
            hub.hist_board[-1] = (time.time() - 400, hub.hist_board[-1][1])   # as the stream's delayed view had it
            late = await (await c.get("/board.json?delay=300")).json()
            assert late["fogged"] and late["game"] == 1770001 and leaks(late) == []
            assert leaks(json.loads((tmp_path / "board.json").read_text())) == []
            # The live feed is left alone for a fog game.
            assert hub.target and w.fog
            await ws.close()
    asyncio.run(run())


def test_no_spectator_board_means_no_board(monkeypatch, tmp_path):
    def broken(data):
        sb = full_storyboard(); sb["start"]["terrain"][0] = 9999; return sb
    monkeypatch.setattr(appmod, "storyboard", broken)
    monkeypatch.setattr(fog_view, "terrain_table", lambda path=None: TABLE)

    async def run():
        hub = appmod.Hub(appmod.LocalStore(tmp_path))
        hub.target = (1770001, 1, True)
        w = hub.walker = relay.Walker(1770001)
        w.finished = (0, fog_record(0, (1, B))); w.turns = {0: w.finished[1]}
        await hub.show_walker()
        assert hub.board == {"game": 1770001, "turn": 0, "fog": True}
    asyncio.run(run())


BG_FOG = {"game": {"game_id": "1770001"}, "market": {"id": 5, "status": "open", "title": "Game #1770001: Ann vs Bo",
                                                    "metadata": {"fog": True}, "outcomes": [{"id": 1, "name": "Ann", "price": 0.6}, {"id": 2, "name": "Bo", "price": 0.4}]},
          "stats": {"gameId": "1770001", "day": 7, "fog": True, "currentTurnPid": str(A), "historyTurns": 12,
                    "players": [{"pid": str(A), "username": "Ann", "funds": 6000, "income": 9000, "unitCount": 11, "armyValue": 54000,
                                 "properties": 9, "incomeProperties": 9, "hqCapture": None, "coId": 7, "countriesId": 5,
                                 "coPower": 30000, "coMaxPower": 270000, "coMaxSpower": 540000, "coPowerOn": "N", "turnClock": 900, "order": 1},
                                {"pid": str(B), "username": "Bo", "funds": 12000, "income": 8000, "unitCount": 14, "armyValue": 99123,
                                 "properties": 8, "incomeProperties": 8, "hqCapture": 12, "coId": 30, "countriesId": 20,
                                 "coPower": 90000, "coMaxPower": 450000, "coMaxSpower": 900000, "coPowerOn": "N", "turnClock": 800, "order": 2}]}}
HIDDEN_STATS = ("funds", "income", "unitCount", "armyValue", "properties", "incomeProperties", "hqCapture")


def test_bg_state_of_a_fog_game_keeps_only_what_a_spectator_sees(tmp_path):
    from aiohttp.test_utils import TestClient, TestServer

    async def run():
        a = appmod.make_app(store=appmod.LocalStore(tmp_path), background=False)
        async with TestClient(TestServer(a)) as c:
            hub = a["hub"]
            appmod.remember(hub.hist_state, copy.deepcopy(BG_FOG), time.time() - 400, same=lambda x, y: True, every=4)
            for q in ("/bg-state.json", "/bg-state.json?delay=300"):
                st = await (await c.get(q)).json()
                assert st["market"]["outcomes"][0]["price"] == 0.6              # odds as before
                for p in st["stats"]["players"]:
                    assert not set(HIDDEN_STATS) & set(p), q
                    assert p["coId"] and p["username"]
                assert "99123" not in json.dumps(st)
            plain = copy.deepcopy(BG_FOG); plain["stats"]["fog"] = False
            assert fog_view.bg_state(plain) is plain                          # a game without fog: as it was
    asyncio.run(run())


def test_a_battleground_fog_game_never_makes_the_stream_battleground(tmp_path):
    """Battleground fog games are never featured: a beacon for one is refused and the stream reads as the Arena,
    whether the feed says fog or only the relay's board does."""
    from aiohttp.test_utils import TestClient, TestServer

    async def run():
        a = appmod.make_app(store=appmod.LocalStore(tmp_path), background=False)
        async with TestClient(TestServer(a)) as c:
            hub = a["hub"]
            appmod.remember(hub.hist_state, copy.deepcopy(BG_FOG), time.time(), same=lambda x, y: True, every=4)
            r = await c.post("/stream-mode", data=json.dumps({"mode": "battleground", "game": "1770001", "market": 5, "delay": 300}))
            assert r.status == 409
            assert (await (await c.get("/stream-mode.json")).json()) == {"mode": "arena"}
            # Not fog per the feed, but the relay's board is a fog game's: still never.
            plain = copy.deepcopy(BG_FOG); plain["stats"]["fog"] = False; plain["market"]["metadata"] = {}
            appmod.remember(hub.hist_state, plain, time.time(), same=lambda x, y: False)
            hub.board = {"game": 1770001, "turn": 3, "fog": True}
            assert (await c.post("/stream-mode", data=json.dumps({"mode": "battleground", "game": "1770001"}))).status == 409
            hub.board = fog_view.spectator_board({**full_storyboard(), "game": 1770001}, TABLE)
            assert (await c.post("/stream-mode", data=json.dumps({"mode": "battleground", "game": "1770001"}))).status == 409
            assert (await (await c.get("/stream-mode.json")).json()) == {"mode": "arena"}
            # A game without fog still can.
            hub.board = {"game": 1770001, "turn": 3, "start": {"fog": False}}
            assert (await c.post("/stream-mode", data=json.dumps({"mode": "battleground", "game": "1770001"}))).status == 204
            assert (await (await c.get("/stream-mode.json")).json())["mode"] == "battleground"
            # A segment already running ends when the game turns out to be fog.
            hub.board = {"game": 1770001, "turn": 4, "fog": True}
            assert (await (await c.get("/stream-mode.json")).json()) == {"mode": "arena"}
        appmod.STREAM_MODE.clear(); appmod.STREAM_MODE["mode"] = "arena"
    asyncio.run(run())


def test_an_arena_fog_game_streams_as_before(tmp_path):
    """The Arena's own bot games, fog or not, are untouched by the Battleground fog rules: every unit goes out."""
    from aiohttp.test_utils import TestClient, TestServer

    async def run():
        a = appmod.make_app(store=appmod.LocalStore(tmp_path), background=False)
        async with TestClient(TestServer(a)) as c:
            hub = a["hub"]
            ws = await c.ws_connect("/ws")
            while json.loads((await ws.receive()).data)["type"] != "awbw":
                pass
            arena = {**full_storyboard(), "game": "arena-77", "turn": 3}
            arena.pop("secret_extra")
            await hub.exhibition_data(json.dumps({"type": "board", "board": arena}))
            msg = json.loads((await ws.receive()).data)
            assert msg["type"] == "exhibition" and msg["board"]["start"]["fog"] and len(msg["board"]["start"]["units"]) == 3
            assert len(msg["board"]["steps"]) == 3 and "fogged" not in msg["board"]
            ex = await (await c.get("/exhibition.json")).json()
            assert len(ex["start"]["units"]) == 3 and "99123" in json.dumps(ex)
            await ws.close()
    asyncio.run(run())


def over_record(i):
    return {"gameState": {"fog_array": [[1, 0], [0, 0]], "players": {}},
            "actions": [{"action": "Resign", "GameOver": {"winners": [A], "losers": [B], "message": "Bo resigned", "gameEndDate": "2026-12-18"}}]}


def test_a_finished_fog_game_is_shown_whole_at_battlegrounds_turn_and_may_be_featured(tmp_path, monkeypatch):
    """AWBW's GameOver, fetched by the relay, says the fog game is over: nothing is hidden any more, so the whole
    board goes out (every unit, the turn's steps), at the turn Battleground's replay is on, and the stream may
    feature it. A fog game the relay hasn't seen end stays refused."""
    from aiohttp.test_utils import TestClient, TestServer
    monkeypatch.setattr(appmod, "storyboard", lambda data: full_storyboard())
    monkeypatch.setattr(fog_view, "terrain_table", lambda path=None: TABLE)

    async def run():
        a = appmod.make_app(store=appmod.LocalStore(tmp_path), background=False)
        async with TestClient(TestServer(a)) as c:
            hub = a["hub"]
            appmod.remember(hub.hist_state, copy.deepcopy(BG_FOG), time.time() - 400, same=lambda x, y: True, every=4)
            hub.target = (1770001, 1, True)
            w = hub.walker = relay.Walker(1770001)
            w.turns = {0: fog_record(0, (1, B)), 1: fog_record(1, (2, A)), 2: over_record(2)}
            # Not over yet as far as the relay knows: the spectator's board, and the stream refuses it.
            w.finished = (1, w.turns[1])
            await hub.show_walker()
            assert hub.board["fogged"] and hub.board["start"]["units"] == {}
            assert (await c.post("/stream-mode", data=json.dumps({"mode": "battleground", "game": "1770001"}))).status == 409
            # AWBW's GameOver is in: Battleground replays it, on turn 1.
            w.finished, w.over = (2, w.turns[2]), w.turns[2]["actions"][0]["GameOver"]
            await hub.show_walker()
            b = hub.board
            assert b["fog_replay"] and b["turn"] == 1 and "over" not in b and "fogged" not in b
            assert len(b["start"]["units"]) == 3 and len(b["steps"]) == 3 and "Stealth" in json.dumps(b)
            assert (await c.post("/stream-mode", data=json.dumps({"mode": "battleground", "game": "1770001"}))).status == 204
            assert (await (await c.get("/stream-mode.json")).json())["mode"] == "battleground"
            st = await (await c.get("/bg-state.json?delay=300")).json()
            assert st["fog_replay"] and st["stats"]["players"][0]["funds"] == 6000
            # Battleground reaches the end: the final turn, with the result.
            hub.target = (1770001, 5, True)
            await hub.show_walker()
            assert hub.board["turn"] == 2 and hub.board["over"]["winners"] == [A] and hub.board["fog_replay"]
        appmod.STREAM_MODE.clear(); appmod.STREAM_MODE["mode"] = "arena"
    asyncio.run(run())
