import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "desk"))
import model_desk as md  # noqa: E402


def order(i, t, market=7, side="buy"):
    return {"kind": "order", "id": f"o{i}", "market": market, "outcome": "Alice", "side": side, "amount": 299.4, "price": 0.4178, "t": t, "live": True}


def why(t, market=7, ours=0.58):
    return {"kind": "why", "market": market, "t": t, "ours": ours}


def test_reporter_posts_only_on_battleground_once_caught_up_one_a_minute():
    now = [1000.0]
    feed = [order(0, 900)]
    mode = {"mode": "arena"}
    said = []

    cfg = {"battleground": True, "skip": False}

    def get(url):
        return mode if url.endswith("/stream-mode.json") else cfg if url.endswith("/stream-config.json") else list(feed)

    r = md.BgReporter("trader", "https://feed.example/x", said.append, clock=lambda: now[0], get=get)
    assert r.tick() is None and r.seen == {"o0"}             # what was there at start is old news
    feed += [order(1, 1010), why(1010)]
    now[0] = 1040
    assert r.tick() is None and not r.queue                   # the Arena on screen: nothing queued
    mode.update(mode="battleground", market=7, delay=60, since=1072)
    feed += [order(2, 1050), why(1050.5, ours=0.66), order(3, 1052, market=8)]
    now[0] = 1075
    assert r.tick() is None                                   # o1 came before the segment; o2: the stream is 60 s behind
    now[0] = 1111
    assert r.tick() == "trader: 299 gold on Alice at 42% (its read: 66%)"
    feed += [order(4, 1112, side="sell")]
    now[0] = 1145
    assert r.tick() is None                                   # one line a minute
    now[0] = 1175
    assert r.tick() == "trader: sold its Alice shares at 42%"   # market 8's bet was skipped
    assert said == ["trader: 299 gold on Alice at 42% (its read: 66%)", "trader: sold its Alice shares at 42%"]
    cfg["battleground"] = False                               # the relay's switch off: nothing, whatever the beacon says
    feed += [order(5, 1180)]
    now[0] = 1300
    assert r.tick() is None and not r.queue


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
