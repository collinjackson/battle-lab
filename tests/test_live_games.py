"""Live AWBW games (server/live_games.py): one follow per game, open from the first viewer until
shortly after the last leaves, at most MAX_GAMES at once; fog never shown."""
import asyncio, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import live_games  # noqa: E402
import relay  # noqa: E402
from live_games import LiveGames, Refused  # noqa: E402


class Viewer:
    def __init__(self):
        self.got, self.closed = [], False

    async def send(self, msg):
        self.got.append(json.loads(msg))

    async def close(self):
        self.closed = True


def games(**kw):
    started = []
    async def run(f):
        started.append(f.gid)
        await asyncio.Event().wait()   # follows until stopped
    lg = LiveGames(store=None, replays=None, run=run, **kw)
    return lg, started


def test_first_viewer_opens_one_follow_shared_by_the_rest():
    async def go():
        lg, started = games(linger=0.05)
        a, b = Viewer(), Viewer()
        f = lg.join("123", a)
        assert lg.join("0123", b) is f        # the same game, one follow
        await asyncio.sleep(0)
        assert started == ["123"]
        assert f.viewers == {a, b}
        lg.leave(f, a)
        await asyncio.sleep(0.1)
        assert "123" in lg.games and not f.task.done(), "one viewer still watching"
        lg.leave(f, b)
        assert "123" in lg.games, "it lingers a moment after the last viewer"
        await asyncio.sleep(0.1)
        assert "123" not in lg.games
        assert f.task.cancelled() or f.task.done(), "stopped: its AWBW connection closes"
    asyncio.run(go())


def test_a_viewer_back_within_the_linger_keeps_it():
    async def go():
        lg, started = games(linger=0.1)
        a = Viewer()
        f = lg.join("7", a)
        lg.leave(f, a)
        await asyncio.sleep(0.05)
        assert lg.join("7", a) is f and f.closer is None
        await asyncio.sleep(0.15)
        assert "7" in lg.games and not f.task.done()
        assert started == ["7"]
        lg.leave(f, a)
        await asyncio.sleep(0.15)
        assert "7" not in lg.games
        # A later viewer starts it afresh.
        g = lg.join("7", a)
        await asyncio.sleep(0)
        assert g is not f and started == ["7", "7"]
        lg.stop(g, "test")
    asyncio.run(go())


def test_at_most_max_games_then_busy_and_an_idle_one_makes_room():
    async def go():
        lg, started = games(max_games=5, linger=30)
        fs = {g: lg.join(g, Viewer()) for g in "12345"}
        try:
            lg.join("6", Viewer())
            assert False, "a sixth game is busy"
        except Refused as e:
            assert e.code == "busy"
        assert "6" not in lg.games and len(lg.games) == 5
        # Joining a game already followed is fine at the cap.
        lg.join("3", Viewer())
        # A game whose viewers left (still lingering) gives up its place.
        f = fs["2"]
        lg.leave(f, next(iter(f.viewers)))
        lg.join("6", Viewer())
        await asyncio.sleep(0)
        assert "2" not in lg.games and "6" in lg.games and len(lg.games) == 5
        assert f.task.cancelled() or f.task.done()
        for g in list(lg.games.values()):
            lg.stop(g, "test")
    asyncio.run(go())


def test_refusals_are_remembered_and_a_429_pauses_everything():
    async def go():
        lg, _ = games()
        lg.refuse("9", "fog", live_games.MSG["fog"], 60)
        try:
            lg.join("9", Viewer()); assert False
        except Refused as e:
            assert e.code == "fog"
        v = Viewer()
        f = lg.join("10", v)
        await lg.cool_off()
        assert v.got[-1]["code"] == "slow" and v.closed and not lg.games
        try:
            lg.join("11", Viewer()); assert False
        except Refused as e:
            assert e.code == "slow"
    asyncio.run(go())


def test_fog_is_anything_in_fog_array():
    assert not live_games.is_fog({"gameState": {"fog_array": ""}})
    assert not live_games.is_fog({"gameState": {"fog_array": []}})
    assert live_games.is_fog({"gameState": {"fog_array": [[0, 1]]}})
    assert live_games.is_fog({"gameState": {"fog_array": {"0": {"0": 1}}}})
    assert live_games.is_fog({"error": "no"}), "no board: never shown"
    assert live_games.turns_listed({"daySelector": ["1_11", "1_22", "2_11"]}) == [(1, 11), (1, 22), (2, 11)]


class FakeReplays:
    def __init__(self):
        self.kept = {}

    def turns(self, gid, extra=None):
        return dict(self.kept)

    def keep(self, gid, turns):
        self.kept.update(turns)


def turn(i, nxt=True, fog=""):
    acts = [{"action": "Build"}] + ([{"action": "NextTurn", "day": i // 2 + 1, "nextPId": 11 if i % 2 else 22}] if nxt else [])
    return {"gameState": {"fog_array": fog, "players": {}}, "actions": acts, "daySelector": ["1_11", "1_22", "2_11"]}


def test_a_fog_game_is_refused_after_one_request_and_nothing_sent():
    async def go():
        lg = LiveGames(store=None, replays=FakeReplays())
        calls = []
        f = live_games.Follow(lg, "5")
        async def fetch(payload):
            calls.append(payload)
            return turn(0, fog=[[1]])
        f.fetch = fetch
        v = Viewer(); f.viewers.add(v)
        try:
            await f.load(); assert False
        except Refused as e:
            assert e.code == "fog"
        assert len(calls) == 2, "the first turn, then the last listed (is it over?)"
        assert not any(m.get("type") == "game" for m in v.got)
    asyncio.run(go())


def test_a_game_over_for_days_is_refused_without_walking_it():
    async def go():
        lg = LiveGames(store=None, replays=FakeReplays())
        calls = []
        f = live_games.Follow(lg, "5")
        async def fetch(payload):
            calls.append(payload["turn"])
            if payload["turn"] == 2:
                return {**turn(2, nxt=False), "actions": [{"action": "Resign", "GameOver": {"winners": [11], "gameEndDate": "2026-01-02"}}]}
            return turn(payload["turn"])
        f.fetch = fetch
        try:
            await f.load(); assert False
        except Refused as e:
            assert e.code == "finished"
            assert live_games.refusal(e)["type"] == "not_live" and live_games.refusal(e)["reason"] == "over"
            assert "mirror" in e.message
        assert calls == [0, 2], "the first turn, then the last listed: no walk"
    asyncio.run(go())


def test_walker_resumes_after_kept_turns():
    w = relay.Walker(5)
    kept = {0: turn(0), 1: turn(1)}
    assert w.resume(kept) == 2
    assert w.cursor[0] == 2 and set(w.turns) == {0, 1}
    assert relay.Walker(5).resume({1: turn(1)}) == 0, "a gap at the start: walk from the start"


def test_ended_recently_is_by_awbws_date():
    import datetime
    today = datetime.date(2026, 11, 30)
    assert live_games.ended_recently({"gameEndDate": "2026-11-30"}, today)
    assert live_games.ended_recently({"gameEndDate": "2026-11-29"}, today)
    assert not live_games.ended_recently({"gameEndDate": "2026-11-28"}, today)
    assert not live_games.ended_recently({"gameEndDate": None}, today), "no date: the mirror's"
    assert not live_games.ended_recently({}, today)
    assert not live_games.ended_recently({"gameEndDate": "2026-12-05"}, today)


class Clock:
    """Time that passes only when somebody waits."""
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    async def sleep(self, s):
        self.t += s
        await asyncio.sleep(0)


class Awbw:
    """A stand-in for AWBW's replay API: a game of n turns, the last in progress (or over: the end's date)."""
    def __init__(self, n, over=None, fog=(), bad=()):
        self.n, self.over, self.fog, self.bad = n, over, fog, bad
        self.asked, self.at = [], []

    def turn(self, i):
        day = lambda j: (j // 2 + 1, 22 if j % 2 else 11)
        last = i == self.n - 1
        acts = [{"action": "Build"}]
        if not last:
            acts.append({"action": "NextTurn", "day": day(i + 1)[0], "nextPId": day(i + 1)[1]})
        elif self.over:
            acts.append({"action": "Resign", "GameOver": {"winners": [11], "gameEndDate": self.over}})
        return {"i": i, "gameState": {"fog_array": [[1]] if self.fog == "all" or i in self.fog else "", "players": {}},
                "actions": acts, "daySelector": [f"{day(j)[0]}_{day(j)[1]}" for j in range(self.n)]}

    def answer(self, p):
        if p["turn"] in self.bad:
            raise ValueError("no such turn")
        assert p["turn"] < self.n and (p["turn"] == 0 or (p["turnDay"], p["turnPId"]) == (p["turn"] // 2 + 1, 22 if p["turn"] % 2 else 11))
        return self.turn(p["turn"])


def follow_of(awbw, replays, clock, live=True, **kw):
    """A LiveGames over the stand-in, with its own pacer; storyboards are {"turn": i}."""
    lg = LiveGames(store=None, replays=replays, pacer=live_games.awbw_games.Pacer(gap=live_games.API_GAP, per_hour=live_games.PER_HOUR, clock=clock, sleep=clock.sleep), **kw)
    sb = lambda r: {"turn": r["i"], "start": {"fog": bool(r["gameState"]["fog_array"])}}
    lg.build_game = lambda gid, recs: [sb(r) for r in recs]
    lg.build_turn = sb

    class Follow(live_games.Follow):
        async def fetch(self, payload, history=False):
            async def go():
                if history:
                    lg.history_used(self.gid)
                awbw.asked.append(payload["turn"]); awbw.at.append(clock())
                return awbw.answer(payload)
            return await lg.pacer.run("awbw", go)

        async def follow_live(self):
            await asyncio.Event().wait()
    f = Follow(lg, "5")
    lg.games["5"] = f
    return lg, f


async def until(cond):
    for _ in range(4000):
        if cond():
            return
        await asyncio.sleep(0.001)
    assert cond()


def indices(msgs, history=True):
    """The turns a page has after these messages, by their number in the game."""
    out = []
    for m in msgs:
        if m["type"] == "game":
            out = list(m["game"]["turns"])
        elif m["type"] == "turns":
            out[m["from"]:] = m["turns"]
        elif m["type"] == "fill":
            out[m["at"]:m["at"]] = m["turns"]
    return [t["index"] for t in out]


def test_the_board_shows_after_two_requests_and_the_past_fills_in_newest_first():
    async def go():
        awbw, reps, clock = Awbw(12), FakeReplays(), Clock()
        lg, f = follow_of(awbw, reps, clock)
        v, old = Viewer(), Viewer()
        v.history = True
        f.viewers |= {v, old}
        task = asyncio.ensure_future(f.run())
        await until(lambda: any(m["type"] == "game" for m in v.got))
        first = next(m for m in v.got if m["type"] == "game")["game"]["turns"]
        assert [t["index"] for t in first] == [0, 11] and first[1]["gap"] == 10 and first[1]["live"]
        await until(lambda: indices(v.got) == list(range(12)))
        assert awbw.asked == [0, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1], "each once"
        assert min(b - a for a, b in zip(awbw.at, awbw.at[1:])) >= 3
        assert not any(t.get("gap") for t in f.doc["turns"])
        assert sorted(reps.kept) == list(range(11)), "the turn in progress isn't kept"
        # A page that doesn't take them keeps the places it has, and still gets what's new.
        assert indices(old.got) == [0, 11] and not any(m["type"] == "fill" for m in old.got)
        f.walker.current[1]["actions"].append({"action": "Build"})
        await f.refresh(11)
        assert old.got[-1]["type"] == "turns" and old.got[-1]["from"] == 1 and v.got[-1]["from"] == 11
        assert indices(old.got) == [0, 11] and indices(v.got) == list(range(12))
        # Another viewer costs nothing.
        late = Viewer(); f.viewers.add(late); await f.welcome(late)
        assert indices(late.got) == list(range(12)) and len(awbw.asked) == 12
        task.cancel()
    asyncio.run(go())


def test_turns_kept_before_a_restart_are_not_asked_for_again():
    async def go():
        awbw, reps, clock = Awbw(12), FakeReplays(), Clock()
        reps.kept = {i: awbw.turn(i) for i in (0, 1, 2, 5, 9, 10)}
        lg, f = follow_of(awbw, reps, clock)
        v = Viewer(); v.history = True; f.viewers.add(v)
        task = asyncio.ensure_future(f.run())
        await until(lambda: indices(v.got) == list(range(12)))
        assert awbw.asked == [0, 11, 8, 7, 6, 4, 3]
        task.cancel()
    asyncio.run(go())


def test_past_turns_stop_at_the_caps_and_with_no_viewer(monkeypatch):
    monkeypatch.setattr(live_games, "HISTORY_GAME_HOUR", 4)
    async def go():
        awbw, reps, clock = Awbw(30), FakeReplays(), Clock()
        lg, f = follow_of(awbw, reps, clock)
        v = Viewer(); v.history = True; f.viewers.add(v)
        task = asyncio.ensure_future(f.run())
        await until(lambda: len(indices(v.got)) == 6)
        await asyncio.sleep(0.05)
        assert awbw.asked == [0, 29, 28, 27, 26, 25], "what came is shown, then it waits for the hour"
        assert 3400 < lg.history_wait("5") <= 3600 and lg.history_wait("6") == 0
        monkeypatch.setattr(live_games, "HISTORY_HOUR", 4)
        assert lg.history_wait("6") > 3400, "every game together"
        clock.t += 3600
        assert lg.history_wait("5") == 0 == lg.history_wait("6")
        task.cancel()
        # Nobody watching (the moment before it stops): nothing more is asked.
        lg, f = follow_of(awbw, reps, clock)
        awbw.asked.clear()
        task = asyncio.ensure_future(f.run())
        await until(lambda: f.doc)
        await asyncio.sleep(0.05)
        assert awbw.asked == [0, 29]
        task.cancel()
    asyncio.run(go())


def test_fog_in_a_past_turn_ends_it_and_shows_nothing_of_it():
    async def go():
        awbw, reps, clock = Awbw(8, fog=(5,)), FakeReplays(), Clock()
        lg, f = follow_of(awbw, reps, clock)
        v = Viewer(); v.history = True; f.viewers.add(v)
        await f.run()
        assert v.got[-1]["reason"] == "fog" and v.closed
        assert 5 not in indices(v.got) and 5 not in reps.kept
        # Kept turns of a fog game (Battleground's are kept whole) are no way in, either.
        awbw, reps = Awbw(8), FakeReplays()
        reps.kept = {3: Awbw(8, fog="all").turn(3)}
        lg, f = follow_of(awbw, reps, clock)
        v = Viewer(); f.viewers.add(v)
        await f.run()
        assert v.got[-1]["reason"] == "fog" and not any(m["type"] == "game" for m in v.got)
    asyncio.run(go())


def test_a_past_turn_awbw_does_not_give_is_left_out():
    async def go():
        awbw, reps, clock = Awbw(6, bad=(3,)), FakeReplays(), Clock()
        lg, f = follow_of(awbw, reps, clock)
        v = Viewer(); v.history = True; f.viewers.add(v)
        task = asyncio.ensure_future(f.run())
        await until(lambda: indices(v.got) == [0, 1, 2, 4, 5])
        assert next(t for t in f.doc["turns"] if t["index"] == 4)["gap"] == 1
        assert awbw.asked == [0, 5, 4, 3, 2, 1]
        assert not task.done()
        task.cancel()
    asyncio.run(go())


def test_a_game_that_just_ended_shows_its_end_then_fills_in_and_makes_its_replay():
    import datetime
    async def go():
        made = []
        def on_finished(gid, turns, fog_ok):
            made.append((gid, sorted(turns), fog_ok))
            return True
        today = datetime.datetime.now(live_games.AWBW_TZ).date().isoformat()
        awbw, reps, clock = Awbw(4, over=today, fog="all"), FakeReplays(), Clock()
        lg, f = follow_of(awbw, reps, clock, on_finished=on_finished)
        kept = []
        keep = reps.keep
        reps.keep = lambda gid, turns: (kept.append(sorted(turns)), keep(gid, turns))
        v = Viewer(); v.history = True; f.viewers.add(v)
        await f.run()
        assert awbw.asked == [0, 3, 2, 1]
        assert kept[0] == [0] and all(3 not in k for k in kept[:-1]) and kept[-1] == [0, 1, 2, 3], "the end is kept last: it says the record is whole"
        assert made == [("5", [0, 1, 2, 3], True)]
        assert [m["replay"] for m in v.got if m["type"] == "over"] == [False, True] and v.closed
        assert indices(v.got) == [0, 1, 2, 3]
        # Its turns kept, all but the last: whole after two requests, and straight to the replay.
        awbw.asked.clear(); made.clear(); reps.kept.pop(3)
        lg, f = follow_of(awbw, reps, clock, on_finished=on_finished)
        v = Viewer(); f.viewers.add(v)
        await f.run()
        assert awbw.asked == [0, 3] and made and v.got[-1] == {"type": "finished"} and v.closed
    asyncio.run(go())


def test_a_live_game_that_ends_makes_its_replay_before_saying_so():
    async def go():
        lg = LiveGames(store=None, replays=FakeReplays(), on_finished=lambda gid, turns, fog_ok: gid == "5")
        assert await lg.finished("5", {0: {}}) is True
        assert await lg.finished("6") is False
        def boom(*a): raise RuntimeError("x")
        assert await LiveGames(store=None, replays=None, on_finished=boom).finished("5") is False
        assert await LiveGames(store=None, replays=None).finished("5") is False
    asyncio.run(go())


def test_refusals_say_what_kind():
    assert live_games.refusal(Refused("fog", "f")) == {"type": "not_live", "reason": "fog", "message": "f"}
    assert live_games.refusal(Refused("busy", "b")) == {"type": "error", "code": "busy", "message": "b"}


def test_a_game_with_no_turn_yet_says_it_has_not_started():
    async def go():
        lg = LiveGames(store=None, replays=FakeReplays())
        calls = []
        f = live_games.Follow(lg, "5")
        async def fetch(payload):
            calls.append(payload["turn"])
            return {"gameState": {"fog_array": "", "players": {}}, "actions": [], "daySelector": []}
        f.fetch = fetch
        try:
            await f.load(); assert False
        except Refused as e:
            assert e.code == "not_started" and "hasn’t started yet" in e.message
            assert live_games.refusal(e)["type"] == "error"
        assert calls == [0], "one request"
    asyncio.run(go())
