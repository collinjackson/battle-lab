"""The model desk on rated League games (desk/rated_desk.py). No model is called and no relay asked."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "desk"))
import model_desk as md  # noqa: E402
import rated_desk as rd  # noqa: E402


def row(key, rating=1000, kind="open", **more):
    return {"key": key, "name": key.upper(), "kind": kind, "rating": rating, "pm": 80, "games": 9, "provisional": False, **more}


ROWS = [row("a"), row("b", 1100, "sealed"), row("c", 800), row("new", None), row("out", 1600, "own")]


def game(key, a, b, **more):
    two = [next(r for r in ROWS if r["key"] == k) for k in (a, b)]
    return {"key": key, "map": "Small Field", "day": 1, "href": f"/replay?game=%2Fplaytest%2Fapi%2Fp%2F{key}%2Fgame%2F0.json&kind=arena",
            "seats": [{"key": r["key"], "name": r["name"], "rating": r["rating"], "co": "Andy"} for r in two], **more}


def feed(*playing, games=(), **more):
    return {"rows": ROWS, "playing": list(playing), "next": [], "games": list(games), **more}


def turn(day):
    return {"day": day, "start": {"players": [{"id": 1, "funds": 1000}, {"id": 2, "funds": 2000}], "units": {"1": {"owner": 1, "kind": "Tank"}, "2": {"owner": 1, "kind": "Tank", "hp": {"lo": 45, "hi": 50}}},
                                  "buildings": [[0, 0, {"owner": 2, "terrain": 34}], [1, 0, {"terrain": 34}]]}}


def say(pct, one="one", two="two"):
    return {"side_1_win_pct": pct, "for_side_1": one, "for_side_2": two}


class World:
    """A relay, three models and a clock."""
    def __init__(self, monkeypatch, tmp_path, **more):
        self.now, self.feed, self.day, self.said, self.asked, self.posts, self.kept = [1_800_000_000.0], feed(), 1, {}, [], [], {}
        monkeypatch.setattr(md, "keychain", lambda s: s if s.startswith("arena-desk-") else "")
        monkeypatch.setattr(md, "http", self.http)
        monkeypatch.setattr(md, "ask", self.ask)
        self.make = lambda: rd.Rated(md, "key", log=tmp_path / "rated.jsonl", clock=lambda: self.now[0], get=self.get, **more)
        self.r = self.make()

    def get(self, path):
        if path == "/league/api/live.json":
            return self.feed
        if path.startswith("/stream-picks.json?game="):
            return {"picks": list(self.kept.get(path.split("=")[1], {}).values())}
        assert path.startswith("/playtest/api/p/"), path
        return {"turns": [turn(self.day)]}

    def http(self, method, url, body=None, headers=None, timeout=60):
        assert (method, url) == ("POST", md.RELAY + "/stream-picks"), url        # no market, no order, no other address
        self.posts.append(body)
        self.kept.setdefault(body["game"], {})[headers["Authorization"]] = body
        return 204, None

    def ask(self, api_key, model, system, user, schema=None, max_tokens=3000):
        seat = next(s for s, m, _ in md.SEATS if m == model)
        self.asked.append((seat, user, max_tokens))
        x = self.said.get(seat, say({"claude": 70, "gpt": 40, "gemini": 60}[seat], f"{seat} for 1", f"{seat} for 2"))
        if isinstance(x, Exception):
            raise x
        return x, 0.003

    def tick(self, later=12):
        self.now[0] += later
        self.r.tick()


def test_the_game_is_the_one_the_pages_pick():
    """As tests/rated.test.mjs has it for web/rated-core.js."""
    far, near, first, outside = game("1", "b", "c"), game("2", "a", "b"), game("3", "new", "c"), game("4", "out", "c")
    of = lambda *g, **more: (rd.pick(feed(*g, **more)) or {}).get("key")
    assert [of(far, near), of(far, near, first), of(far, near, first, outside), of(game("z", "a", "b"), game("y", "b", "a"))] == ["2", "3", "4", "y"]
    assert of({**outside, "href": None}) is None and of({**outside, "seats": [outside["seats"][0], {**outside["seats"][1], "key": "not in the list"}]}) is None
    assert of(far, outside, featured="1") == "1" and of(far, outside, featured=None) is None and of() is None
    assert [rd.number(k) for k in ("record", "league:ca9076945a7d92246ab4", "home:82a221ce37-1")] == ["95422934456", "90565547803", "98673791705"]


def test_one_round_a_game_then_who_was_right(monkeypatch, tmp_path):
    w = World(monkeypatch, tmp_path)
    w.said["gpt"] = say(40, "no", "More\n  units")
    w.feed = feed(game("k", "a", "b"), games=[game("old", "b", "c", winner=1, day=12)])
    for _ in range(5):
        w.tick()
    assert [a[0] for a in sorted(w.asked)] == ["claude", "gemini", "gpt"] and all(a[2] == rd.MAX_TOKENS for a in w.asked)
    user = w.asked[0][1]
    assert 'side 1: "A", CO Andy, rating 1000 ±80' in user and "B beat C on Small Field, day 12" in user and "funds" not in user      # day 1
    odds, picks = w.posts[:3], w.posts[3:]
    assert {(p["game"], p["side"], p["price"]) for p in odds} == {(rd.number("k:odds"), "A", 0.6)} and sorted(p["reason"] for p in odds) == ["40", "60", "70"]
    assert sorted((p["side"], p["price"], p["reason"]) for p in picks) == [("A", 0.1, "gemini for 1"), ("A", 0.6, "claude for 1"), ("B", 1.0, "More units")]
    assert {p["game"] for p in picks} == {rd.number("k")}
    w.posts.clear()
    w.feed = feed(games=[game("k", "a", "b", winner=2)])
    w.tick()
    assert w.r.record == {"claude": (0, 1, -120), "gpt": (1, 1, 300), "gemini": (0, 1, -20)} and not w.r.picks
    assert sorted((p["game"], p["side"], p["reason"]) for p in w.posts) == [(rd.number("record"), "0 of 1", "-120"), (rd.number("record"), "0 of 1", "-20"), (rd.number("record"), "1 of 1", "+300")]
    again = w.make()      # a restart
    assert again.record == w.r.record and again.done == {"k"} and round(again.today(), 4) == 0.009
    w.r = again
    w.feed = feed(game("k", "a", "b"))
    w.tick()
    assert len(w.asked) == 3


def test_a_late_start_says_its_day_a_draw_and_a_vanished_game_count_for_nobody(monkeypatch, tmp_path):
    w = World(monkeypatch, tmp_path)
    w.day, w.feed = 7, feed(game("k", "a", "b"))
    w.tick()
    assert w.posts[-1]["reason"].startswith("From day 7: ") and "start of day 7" in w.asked[0][1]
    w.feed = feed(game("h", "b", "c"), games=[game("k", "a", "b", winner=None)])
    w.tick()
    assert w.r.record == {} and set(w.r.picks) == {"h"}
    w.feed, before = feed(), len(w.posts)      # one of its bots was hidden
    w.tick()
    w.tick(rd.GONE_S + 1)
    assert not w.r.picks and w.r.record == {} and len(w.posts) == before


def test_the_days_limit(monkeypatch, tmp_path):
    w = World(monkeypatch, tmp_path)
    monkeypatch.setattr(md, "ask", lambda *a, **k: (say(60), 0.0135))
    for i in range(40):
        w.feed = feed(game(f"k{i}", "a", "b"))
        w.tick()
    assert w.r.today() <= rd.CAP_USD <= 0.5 and len(w.r.done) == 12
    w.r = w.make()
    w.feed = feed(game("later", "a", "b"))
    w.tick()
    assert "later" not in w.r.done      # a restart forgets nothing
    w.tick(86400)
    assert "later" in w.r.done


def test_a_key_over_its_limit_costs_nothing_and_is_tried_again(monkeypatch, tmp_path):
    w = World(monkeypatch, tmp_path)
    w.said = {s: RuntimeError(f'{m}: HTTP 403: {{"error": "Key limit exceeded"}}') for s, m, _ in md.SEATS}
    w.feed = feed(game("k", "a", "b"))
    for _ in range(10):
        w.tick()
    assert len(w.asked) == 3 and w.r.today() == 0 and not w.posts
    w.said = {}
    w.tick(rd.REFUSED_S)
    assert len(w.posts) == 6


def test_one_model_that_fails_and_unusable_answers(monkeypatch, tmp_path):
    w = World(monkeypatch, tmp_path)
    w.said = {"claude": RuntimeError("m: empty reply (length)"), "gemini": say(60, "fine", "See https://example.test")}
    w.feed = feed(game("k", "a", "b"))
    for _ in range(4):
        w.tick()
    assert len(w.asked) == 3 * rd.TRIES and not w.posts and round(w.r.today(), 4) == round(rd.TRIES * (rd.LOST_USD + 0.006), 4)      # one answer makes no odds
    w.said["gemini"] = say(50)
    w.feed = feed(game("two", "a", "b"))
    w.tick()
    assert [(p["side"], p["price"]) for p in w.posts[2:]] == [("B", 0.35), ("A", 0.35)] and len(w.posts) == 4
    w.said["gpt"] = ValueError("not JSON")
    w.feed = feed(game("h", "a", "b"))
    for _ in range(6):
        w.tick()
    assert len(w.asked) == 3 + 6 * rd.TRIES and len(w.posts) == 4


def test_what_the_relay_lost_is_sent_again(monkeypatch, tmp_path):
    w = World(monkeypatch, tmp_path)
    w.feed = feed(game("k", "a", "b"))
    w.tick()
    w.feed = feed(game("h", "a", "b"), games=[game("k", "a", "b", winner=1)])
    w.tick()
    w.tick(rd.AGAIN_S)
    was, n = json.dumps(w.kept, sort_keys=True), len(w.posts)
    w.tick(rd.AGAIN_S)
    assert len(w.posts) == n
    w.kept.pop(rd.number("h")), w.kept.pop(rd.number("record"))
    w.tick(rd.AGAIN_S)
    kept = {k: v for k, v in json.loads(was).items() if k != rd.number("k")}
    assert {k: v for k, v in w.kept.items() if k != rd.number("k")} == kept and len(w.asked) == 6


def test_the_relay_takes_the_picks_and_the_records(tmp_path):
    import asyncio
    import app as appmod
    from aiohttp.test_utils import TestClient, TestServer

    async def run():
        a = appmod.make_app(store=appmod.LocalStore(tmp_path), background=False)
        book = a["market"].book
        tok = book.new_token(book.account_for_bot("Claude", label="Sonnet 5.5"), "key")
        async with TestClient(TestServer(a)) as c:
            for key, body in (("league:x", {"side": "A", "price": 50 / rd.MAX_STAKE, "reason": "From day 7: " + "r" * 130}), ("record", {"side": "7 of 11", "price": 7 / 11, "reason": "+120"})):
                assert (await c.post("/stream-picks", json={"game": rd.number(key), **body}, headers={"Authorization": "Bearer " + tok})).status == 204
                got = (await (await c.get(f"/stream-picks.json?game={rd.number(key)}")).json())["picks"][0]
                assert {k: got[k] for k in body} == body and got["label"] == "Sonnet 5.5" and got["username"] == "Claude"
    asyncio.run(run())


def test_the_board_is_told_from_day_4():
    g, f = game("k", "a", "b"), feed(game("k", "a", "b"))
    assert "funds" not in rd.briefing(g, f, turn(3)) and "The board" not in rd.briefing(g, f, None)
    assert "The board at the start of day 4:\n  A: 2 units (2 Tank), army worth 10500, 0 properties\n" in rd.briefing(g, f, turn(4)) and "funds" not in rd.briefing(g, f, turn(4))


def test_the_picks_and_the_result_are_told_in_chat_in_order(monkeypatch, tmp_path):
    said = []
    monkeypatch.setattr(md, "chat_say", lambda t: said.append(t))
    monkeypatch.setattr(md, "seat_say", lambda seat, t: said.append(f"[{seat}] {t}"))
    w = World(monkeypatch, tmp_path, chat=True)
    w.said["gpt"] = say(50, "no", "why")
    w.tick()
    assert not w.r.showing and not said
    w.feed = feed(game("k", "a", "b"))
    w.tick()
    assert w.r.showing and said == ["Rated game on Small Field: A vs B.", "[claude] 120 gold on A at 60%: claude for 1", "[gpt] 120 gold on B at 40%: why", "[gemini] 20 gold on A at 60%: gemini for 1"]
    w.tick()
    assert len(said) == 4
    said.clear()
    w.r = w.make()                                                       # a restart: nothing is told twice, and the result still comes
    w.tick()
    assert not said
    w.feed = feed(game("m", "b", "c"), games=[game("k", "a", "b", winner=2)])
    w.tick()
    assert not said                                                      # the stream still plays the end, so the next game's picks wait too
    w.tick(rd.RESULT_LATE_S)
    assert said[0] == "B beat A. Picks: Claude -120, GPT +180, Gemini -20." and said[1].startswith("Rated game") and len(said) == 5
    said.clear()
    w.feed = feed(games=[game("m", "b", "c", winner=None)])
    w.tick(); w.tick(rd.RESULT_LATE_S)
    assert said == ["B and C drew, so every stake goes back."]


def test_without_chat_nothing_is_said(monkeypatch, tmp_path):
    monkeypatch.setattr(md, "chat_say", lambda t: 1 / 0)
    w = World(monkeypatch, tmp_path)
    w.feed = feed(game("k", "a", "b"))
    w.tick(); w.tick()
    assert w.r.picks and not w.r.lines


def test_each_side_always_has_somebody():
    import itertools
    for c in itertools.product((1, 5, 20, 49, 50, 51, 60, 95, 99), repeat=3):
        for turn in range(3):
            odds, bets = rd.book(dict(zip("abc", c)), turn)
            assert {side for side, _ in bets.values()} == {1, 2} and len(bets) == 3 and 5 <= odds <= 95, (c, bets)
            for s, x in zip("abc", c):
                side, gold = bets[s]
                assert 10 <= gold <= rd.MAX_STAKE and rd.won(gold, odds if side == 1 else 100 - odds) <= rd.MAX_WIN, (c, odds, bets)
                assert not (x > odds and side == 2 or x < odds and side == 1) or odds in (5, 95)
    assert rd.book({"a": 70}) == (None, {})
    assert [rd.won(50, None), rd.won(60, 75), rd.won(60, 25)] == [50, 20, 180]


def test_picks_from_before_the_odds_count_at_even_money(monkeypatch, tmp_path):
    old = {"at": "2027-01-02T00:44:05+00:00", "what": "pick", "key": "k", "seat": "gpt", "side": 1, "name": "A", "gold": 40, "reason": "x", "day": 1}
    (tmp_path / "rated.jsonl").write_text(json.dumps(old) + "\n")
    w = World(monkeypatch, tmp_path)
    w.feed = feed(game("k", "a", "b"))
    w.tick(rd.AGAIN_S)
    assert [p["game"] for p in w.posts] == [rd.number("k")]
    w.feed = feed(games=[game("k", "a", "b", winner=1)])
    w.tick()
    assert w.r.record == {"gpt": (1, 1, 40)}
