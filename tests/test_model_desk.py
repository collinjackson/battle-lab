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
    assert "every tile in fog, no units visible" in user and "Ann at (0, 0)" in user and "Bo at (1, 2)" in user
    assert "CO Max" in user and "power meter 3000" in user
    for hidden in ("61234", "9123", "54321", "99123", "12345", "funds 6", "units 17", "properties 13"):
        assert hidden not in user, hidden


# ---------- the average open ----------

def test_average_open_two_and_more_outcomes():
    est = {"claude": {1: 0.62, 2: 0.38}, "gpt": {1: 0.56, 2: 0.44}, "gemini": {1: 0.40, 2: 0.60}}
    p = md.median_open(est, [1, 2])
    assert abs(p[1] - 1.58 / 3) < 1e-9 and abs(p[2] - 1.42 / 3) < 1e-9
    est3 = {"a": {1: 0.5, 2: 0.3, 3: 0.2}, "b": {1: 0.2, 2: 0.5, 3: 0.3}, "c": {1: 0.4, 2: 0.4, 3: 0.2}}
    p = md.median_open(est3, [1, 2, 3])     # averages 1.1/3, 1.2/3, 0.7/3: already sum to 1
    assert abs(sum(p.values()) - 1) < 1e-9 and abs(p[1] - 1.1 / 3) < 1e-9 and abs(p[3] - 0.7 / 3) < 1e-9
    est4 = {"a": {1: 0.6, 2: 0.3, 3: 0.1}, "b": {1: 0.5, 2: 0.2, 3: 0.3}, "c": {1: 0.3, 2: 0.6, 3: 0.1}}
    p = md.median_open(est4, [1, 2, 3])     # averages 1.4/3, 1.1/3, 0.5/3: already sum to 1
    assert abs(sum(p.values()) - 1) < 1e-9 and abs(p[1] - 1.4 / 3) < 1e-9
    assert md.parse_estimate({"estimates": [{"outcome_id": 1, "win_pct": 120}, {"outcome_id": 2, "win_pct": 30}]}, [1, 2]) == \
        {1: 99 / 129, 2: 30 / 129}
    try:
        md.parse_estimate({"estimates": [{"outcome_id": 1, "win_pct": 60}]}, [1, 2])
        assert False
    except ValueError:
        pass


def test_seat_direction_against_the_open():
    price = {1: 0.55, 2: 0.45}
    assert md.seat_side({1: 0.62, 2: 0.38}, price) == 1     # above the price on side 1: buys it
    assert md.seat_side({1: 0.40, 2: 0.60}, price) == 2     # below: buys the other side
    assert md.seat_side({1: 0.55, 2: 0.45}, price) == 1     # a seat at the open backs its favorite
    assert md.seat_side({1: 0.4495, 2: 0.5505}, {1: 0.45, 2: 0.55}) == 2
    assert md.seat_side({1: 0.556, 2: 0.444}, price) == 1


def desk_env(monkeypatch, tmp_path, estimates, open_status=200):
    """A fake relay and models: each seat's estimate as given, then a bet."""
    monkeypatch.setattr(md, "LOG", tmp_path / "desk.jsonl")
    monkeypatch.setattr(md, "keychain", lambda s: {"arena-desk-claude": "a1", "arena-desk-gpt": "a2", "arena-desk-gemini": "a3"}.get(s, ""))
    sent, asked = [], []

    def http(method, url, body=None, headers=None, timeout=60):
        if method == "POST" and url.endswith("/admin/open"):
            sent.append(("open", body, headers["Authorization"]))
            return open_status, {} if open_status == 200 else {"error": "the game has moved on"}
        if method == "POST":
            sent.append(("order", body, headers["Authorization"]))
            return 200, {"status": "filled"}
        return 200, {"entries": []}
    monkeypatch.setattr(md, "http", http)
    seat_of = {model: seat for seat, model, _ in md.SEATS}

    def ask(api_key, model, system, user, schema=None):
        seat = seat_of[model]
        asked.append((seat, (schema or md.SCHEMA)["name"], user))
        if schema is md.SCHEMA_EST:
            e = estimates[seat]
            if e is None:
                raise RuntimeError("HTTP 500")
            return {"estimates": [{"outcome_id": 1, "win_pct": e}, {"outcome_id": 2, "win_pct": 100 - e}]}, 0.001
        if schema is md.SCHEMA_BET:
            return {"gold": 60, "reason": "Grit's range on this map"}, 0.001
        return {"outcome_id": 1, "gold": 50, "reason": "the win model undersells A"}, 0.001
    monkeypatch.setattr(md, "ask", ask)
    m = {"id": 5, "title": "Arena game #1: A vs B", "outcomes": [{"id": 1, "name": "A", "price": 0.5}, {"id": 2, "name": "B", "price": 0.5}],
         "metadata": {"map_name": "M"}}
    return {"market": m, "model": [{"outcome_id": 1, "p": 0.5}, {"outcome_id": 2, "p": 0.5}]}, sent, asked


def test_round_opens_at_the_average_and_every_seat_bets(monkeypatch, tmp_path):
    st, sent, asked = desk_env(monkeypatch, tmp_path, {"claude": 62, "gpt": 55, "gemini": 40})
    picks = md.round_("k", st, [], md.Budget(), True, open_bearer="op")
    kind, body, auth = sent[0]
    assert kind == "open" and auth == "Bearer op" and body["by"] == "desks" and body["seats"] == 3
    avg = (0.62 + 0.55 + 0.40) / 3
    assert abs(body["probs"]["1"] - avg) < 1e-9 and abs(body["probs"]["2"] - (1 - avg)) < 1e-9
    by = {p["seat"]: p for p in picks}
    # The average is no seat's own number, so all three bet, and not all on one side.
    assert by["claude"]["side"] == "A" and by["gpt"]["side"] == "A" and by["gemini"]["side"] == "B"
    assert not any(p.get("skipped") for p in picks)
    assert abs(by["claude"]["price"] - avg) < 1e-9 and abs(by["gemini"]["price"] - (1 - avg)) < 1e-9
    orders = [b for k, b, _ in sent if k == "order"]
    assert [(o["outcome_id"], o["id"]) for o in orders] == [(1, "desk-claude-5"), (1, "desk-gpt-5"), (2, "desk-gemini-5")]
    # 3 estimates + 3 bets; estimates see no market price.
    assert [a[1] for a in asked].count("desk_estimate") == 3 and [a[1] for a in asked].count("desk_bet") == 3
    assert all("price " not in u for _, n, u in asked if n == "desk_estimate")
    said = []
    monkeypatch.setattr(md, "chat_say", said.append)
    monkeypatch.setattr(md, "seat_say", lambda seat, text: said.append(f"<{seat}> {text}"))
    md.chat_picks(st["market"], picks)
    assert said[1] == "Opening odds by Claude, GPT and Gemini: A 52%."


def test_a_seat_exactly_at_the_open_backs_its_favorite(monkeypatch, tmp_path):
    st, sent, asked = desk_env(monkeypatch, tmp_path, {"claude": 70, "gpt": 55, "gemini": 40})
    picks = md.round_("k", st, [], md.Budget(), True, open_bearer="op")
    by = {p["seat"]: p for p in picks}
    assert not by["gpt"].get("skipped") and by["gpt"]["gold"] > 0 and by["gpt"]["side"] == "A"
    assert any("tiebreak" in u for _, n, u in asked if n == "desk_bet")
    assert by["claude"]["side"] == "A" and by["gemini"]["side"] == "B"


def test_round_falls_back_to_the_win_model_open(monkeypatch, tmp_path):
    # A seat's estimate fails: no open, every seat bets against the price as before.
    st, sent, asked = desk_env(monkeypatch, tmp_path, {"claude": 62, "gpt": None, "gemini": 40})
    picks = md.round_("k", st, [], md.Budget(), True, open_bearer="op")
    assert not [s for s in sent if s[0] == "open"] and len(picks) == 3 and all(not p.get("skipped") for p in picks)
    assert all(p["price"] == 0.5 and "estimate" not in p for p in picks)
    # The relay refuses the open: the same.
    st, sent, asked = desk_env(monkeypatch, tmp_path, {"claude": 62, "gpt": 55, "gemini": 40}, open_status=409)
    picks = md.round_("k", st, [], md.Budget(), True, open_bearer="op")
    assert len(picks) == 3 and all(p["price"] == 0.5 for p in picks) and [a[1] for a in asked].count("desk_pick") == 3
    # No operator bearer: no estimates at all.
    st, sent, asked = desk_env(monkeypatch, tmp_path, {"claude": 62, "gpt": 55, "gemini": 40})
    md.round_("k", st, [], md.Budget(), True)
    assert [a[1] for a in asked] == ["desk_pick"] * 3


def test_estimates_count_against_the_days_calls(monkeypatch, tmp_path):
    st, sent, asked = desk_env(monkeypatch, tmp_path, {"claude": 62, "gpt": 55, "gemini": 40})
    monkeypatch.setattr(md, "MAX_CALLS", 4)
    md.round_("k", st, [], md.Budget(), True, open_bearer="op")
    assert len(asked) == 4   # 3 estimates, then one bet (budget: the 4th call is the first bet)


def test_seat_lines_from_their_own_account_or_prefixed(monkeypatch):
    import twitch_chat as tc
    sent = []
    monkeypatch.setattr(tc, "_signed", {})
    monkeypatch.setattr(tc, "_keychain_get", lambda item=None: {"user_id": "9", "refresh_token": "r"} if item in (None, tc.ITEM, "battlelab-twitch-chat-claude") else None)
    monkeypatch.setattr(tc, "access_token", lambda item=None: tc._toks.setdefault(item or tc.ITEM, {}).update(user_id="100" if (item or tc.ITEM) == tc.ITEM else "7") or "t")
    monkeypatch.setattr(tc, "_helix", lambda method, path, body=None, item=None: (sent.append((item, body)), (200, {"data": [{"is_sent": True}]}))[1])
    tc.say("60 gold on A", seat="claude", label="Claude")
    tc.say("40 gold on B", seat="gpt", label="GPT")
    tc.say("New game on M")
    assert sent == [("battlelab-twitch-chat-claude", {"broadcaster_id": "100", "sender_id": "7", "message": "60 gold on A"}),
                    (tc.ITEM, {"broadcaster_id": "100", "sender_id": "100", "message": "[GPT] 40 gold on B"}),
                    (tc.ITEM, {"broadcaster_id": "100", "sender_id": "100", "message": "New game on M"})]


def test_house_bots_named_as_viewers_see_them():
    assert md.house_names("brain: search AI vs Learned AI; research AI") == "brain: FlakBot (a search bot) vs FlakBot 13 (a neural-network bot); research AI"
    old, new = ({"title": f"Map playtest: {n} vs FlakBot 13", "winning_outcome": {"name": n}} for n in ("FlakBot 53", "FlakBot"))
    assert md.records([old, new]) == {"FlakBot": "2-0", "FlakBot 13": "0-2"}


def test_no_win_model_before_the_game_starts():
    m = {"title": "Arena game #1: A vs B", "outcomes": [{"id": 1, "name": "A", "price": 0.4}, {"id": 2, "name": "B", "price": 0.6}], "metadata": {"map_name": "M"}}
    st = {"market": m, "phase": "prematch", "model": [{"outcome_id": 1, "p": 0.137}, {"outcome_id": 2, "p": 0.863}],
          "stats": {"day": 1, "maxDays": 20, "players": [{"username": "A", "team": "1", "co": "Andy", "funds": 3000, "unitCount": 0, "properties": 3},
                                                         {"username": "B", "team": "2", "co": "Max", "funds": 0, "unitCount": 1, "properties": 3}]}}
    results = [{"title": "Arena game #0: A vs B", "winning_outcome": {"name": "A"}}]
    for prices in (True, False):
        for phase in ("prematch", "live"):      # its first day under way: still a starting board
            text = md.briefing(dict(st, phase=phase), results, prices=prices)
            assert "win model" not in text and "13.7" not in text and "86.3" not in text
            assert ("price 40.0c" in text) == prices
            assert "CO Max): funds 0, units 1, properties 3" in text and "A 1-0" in text
    live = md.briefing(dict(st, phase="live", stats=dict(st["stats"], day=6)), results)
    assert "outcome_id 2: B: price 60.0c, win model 86.3c" in live
    assert "extra starting unit" in md.SYSTEM_EST and "extra starting unit" in md.SYSTEM_BET


def test_gemini_seat_and_the_log_says_which_briefing(monkeypatch, tmp_path):
    assert dict((s, m) for s, m, _ in md.SEATS)["gemini"] == "google/gemini-helium"
    st, sent, asked = desk_env(monkeypatch, tmp_path, {"claude": 62, "gpt": 55, "gemini": 40})
    st["phase"] = "prematch"
    picks = md.round_("k", st, [], md.Budget(), True, open_bearer="op")
    assert [p["brief"] for p in picks] == [2, 2, 2] and all("win model" not in u for _, _, u in asked)
