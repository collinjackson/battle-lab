import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "desk"))
import model_desk as md  # noqa: E402


import datetime as dt


def iso(t):
    return dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def trade(i, t, name="trader", shares=716.6, cost=299.4):
    return {"id": i, "username": name, "is_bot": False, "source": "api", "outcome_id": 1, "outcome_name": "Alice",
            "shares": shares, "cost": cost, "price_at_trade": 0.41, "created_at": iso(t)}


def test_reporter_posts_real_battleground_trades_only_on_battleground_caught_up_one_a_minute():
    T0 = 1_800_000_000
    now = [T0 + 1000.0]
    trades = [trade(1, T0 + 900)]
    mode = {"mode": "arena"}
    cfg = {"battleground": True, "skip": False}
    notes = {"notes": [{"username": "Trader", "outcome": "Alice", "note": "income lead", "at": T0 + 1051}]}
    said = []

    def get(url):
        if url.endswith("/stream-mode.json"):
            return mode
        if url.endswith("/stream-config.json"):
            return cfg
        if "/trade-notes.json" in url:
            return notes
        return {"market": {"id": 7}, "trades": list(reversed(trades))}

    r = md.BgReporter("trader", said.append, clock=lambda: now[0], get=get)
    assert r.tick() is None and r.seen == {1}                     # what was there at start is old news
    trades += [trade(2, T0 + 1010)]
    now[0] = T0 + 1040
    assert r.tick() is None and not r.queue                       # the Arena on screen
    mode.update(mode="battleground", market=7, delay=60, since=T0 + 1072)
    trades += [trade(3, T0 + 1050), trade(4, T0 + 1052, name="someone")]
    now[0] = T0 + 1075
    assert r.tick() is None                                       # 2 came before the segment; 3: the stream is 60 s behind
    now[0] = T0 + 1111
    assert r.tick() == "trader: 299 gold on Alice at 42% (income lead)"
    trades += [trade(5, T0 + 1112, shares=-500, cost=-250)]
    now[0] = T0 + 1145
    assert r.tick() is None                                       # one line a minute
    now[0] = T0 + 1175
    assert r.tick() == "trader: sold Alice for 250 gold at 50%"
    cfg["battleground"] = False                                   # the switch off: nothing, whatever the beacon says
    trades += [trade(6, T0 + 1180)]
    now[0] = T0 + 1300
    assert r.tick() is None and not r.queue
    assert said == ["trader: 299 gold on Alice at 42% (income lead)", "trader: sold Alice for 250 gold at 50%"]


def test_battleground_reasons_stay_respectful():
    assert md.respectful("A careless push leaves the HQ open") == ""
    assert md.respectful("That was a blunder") == ""
    assert md.respectful("He should have built a Tank") == ""
    assert md.respectful("Sami's capture speed on this city-heavy map") == "Sami's capture speed on this city-heavy map"


def test_rounds_arena_every_seat_battleground_only_keyed_seats(monkeypatch, tmp_path):
    monkeypatch.setattr(md, "LOG", tmp_path / "desk.jsonl")
    sent, asked = [], []
    keys = {"arena-desk-claude": "a1", "arena-desk-gpt": "a2", "arena-desk-gemini": "a3", "bg-desk-gpt": "b2"}
    monkeypatch.setattr(md, "keychain", lambda s: keys.get(s, ""))

    def http(method, url, body=None, headers=None, timeout=60):
        if method == "POST":
            sent.append((url, body, headers["Authorization"]))
            return 200, {"status": "filled"}
        if url.endswith("/v1/me"):
            return 200, {"account": {"balance": 500}}
        if url.endswith("cos.json"):
            return 200, {"Sami": {"id": 8}}
        return 200, {"entries": []}
    monkeypatch.setattr(md, "http", http)

    def ask(api_key, model, system, user):
        asked.append(system)
        return {"outcome_id": 1, "gold": 50, "reason": "A careless move" if "AWBW Battleground" in system else "Grit's range"}, 0.001
    monkeypatch.setattr(md, "ask", ask)
    m = {"id": 5, "title": "Game #1: A vs B", "outcomes": [{"id": 1, "name": "A", "price": 0.5}, {"id": 2, "name": "B", "price": 0.5}],
         "metadata": {"map_name": "M"}}
    picks = md.round_("k", {"market": m}, [], md.Budget(), True)
    assert len(picks) == 3 and all(u.startswith(md.MARKET) for u, _, _ in sent) and sent[0][1]["note"] == "Grit's range"
    sent.clear()
    st = {"market": m, "stats": {"day": 3, "players": [{"username": "A", "coId": 8, "order": 1}]}}
    picks = md.round_("k", st, [], md.Budget(), True, venue="battleground")
    assert len(picks) == 1 and picks[0]["seat"] == "gpt" and picks[0]["reason"] == ""   # the disrespectful reason is dropped
    assert sent == [(md.BG_API + "/v1/orders", {"side": "buy", "outcome_id": 1, "amount": 50, "market_id": 5, "id": "desk-bg-gpt-5"}, "Bearer b2")]


def test_show_picks_post_to_the_relay_with_no_order(monkeypatch, tmp_path):
    monkeypatch.setattr(md, "LOG", tmp_path / "desk.jsonl")
    sent = []
    monkeypatch.setattr(md, "keychain", lambda s: {"arena-desk-claude": "a1"}.get(s, ""))

    def http(method, url, body=None, headers=None, timeout=60):
        if method == "POST":
            sent.append((url, body))
            return 204, None
        return 200, {"Sami": {"id": 8}} if url.endswith("cos.json") else {}
    monkeypatch.setattr(md, "http", http)
    monkeypatch.setattr(md, "ask", lambda *a: ({"outcome_id": 2, "gold": 80, "reason": "Sami's capture speed"}, 0.0))
    m = {"id": 5, "title": "Game #9: A vs B", "outcomes": [{"id": 1, "name": "A", "price": 0.6}, {"id": 2, "name": "B", "price": 0.4}], "metadata": {}}
    picks = md.round_("k", {"market": m, "game": {"game_id": "9"}, "stats": {}}, [], md.Budget(), False, venue="show")
    assert len(picks) == 1
    assert sent == [(md.RELAY + "/stream-picks", {"game": "9", "side": "B", "price": 0.4, "reason": "Sami's capture speed"})]


def test_fog_game_picks_see_only_the_spectators_board(monkeypatch, tmp_path):
    """A fog game: the seats are told it's fog with partial information, and read only the fogged board and
    the COs' meters, never Battleground's funds, unit counts or army values, even if the relay sent them."""
    monkeypatch.setattr(md, "LOG", tmp_path / "desk.jsonl")
    monkeypatch.setattr(md, "_COS", {})
    monkeypatch.setattr(md, "keychain", lambda s: {"arena-desk-claude": "a1"}.get(s, ""))
    monkeypatch.setattr(md, "http", lambda method, url, body=None, headers=None, timeout=60:
                        (204, None) if method == "POST" else (200, {"Max": {"id": 7}, "Von Bolt": {"id": 30}} if url.endswith("cos.json") else {}))
    asked = []
    monkeypatch.setattr(md, "ask", lambda key, model, system, user: (asked.append(user), ({"outcome_id": 1, "gold": 40, "reason": "Max's HQ is far from the front"}, 0.0))[1])
    m = {"id": 5, "title": "Game #9: Ann vs Bo", "metadata": {"fog": True, "map_name": "Fog Isle"},
         "outcomes": [{"id": 1, "name": "Ann", "price": 0.6}, {"id": 2, "name": "Bo", "price": 0.4}]}
    stats = {"day": 7, "fog": True, "players": [
        {"username": "Ann", "coId": 7, "order": 1, "funds": 61234, "income": 9123, "unitCount": 17, "armyValue": 54321, "properties": 13,
         "coPower": 3000, "coMaxPower": 270000},
        {"username": "Bo", "coId": 30, "order": 2, "funds": 12345, "income": 8123, "unitCount": 14, "armyValue": 99123, "properties": 11}]}
    board = {"fogged": True, "day": 7, "player": 1, "names": {"1": "Ann", "2": "Bo"}, "sight": [], "steps": [],
             "start": {"width": 4, "height": 3, "weather": "R", "fog": True, "units": {},
                       "buildings": [[0, 0, {"owner": 1, "terrain": 153, "capture": 20}], [1, 2, {"owner": 2, "terrain": 174, "capture": 20}],
                                     [3, 0, {"owner": None, "terrain": 35, "capture": 20}]]}}
    md.round_("k", {"market": m, "game": {"game_id": "9"}, "stats": stats, "board": board}, [], md.Budget(), False, venue="show")
    (user,) = asked
    assert "fog-of-war game" in user and "partial information" in user
    assert "every tile in fog" in user and "No units in sight." in user and "Ann at (0, 0)" in user and "Bo at (1, 2)" in user
    assert "CO Max" in user and "power meter 3000" in user
    for hidden in ("61234", "9123", "54321", "99123", "12345", "funds 6", "units 17", "properties 13"):
        assert hidden not in user, hidden


def test_fog_briefing_lists_only_the_boards_units_and_properties_in_sight():
    board = {"fogged": True, "day": 7, "player": 1, "names": {"1": "Ann", "2": "Bo"}, "sight": [[1, 0], [1, 1]], "steps": [],
             "start": {"width": 4, "height": 3, "weather": "C", "fog": True,
                       "units": {"5": {"kind": "Tank", "owner": 2, "x": 1, "y": 0, "hp": {"lo": 70, "hi": 70}}},
                       "buildings": [[1, 1, {"owner": 2, "terrain": 172, "capture": 10}], [0, 0, {"owner": 1, "terrain": 153, "capture": 20}]]}}
    text = "\n".join(md.fog_board_lines(board))
    assert "2 tiles that every player can see" in text and "Bo Tank at (1, 0) 7 HP" in text
    assert "(1, 1) Bo, being captured (10 left)" in text and "HQs: Ann at (0, 0)" in text
