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


def test_a_game_that_just_ended_is_loaded_once_whole_fog_and_all_and_kept():
    import datetime
    async def go():
        made = []
        def on_finished(gid, turns, fog_ok):
            made.append((gid, sorted(turns), fog_ok))
            return True
        reps = FakeReplays()
        lg = LiveGames(store=None, replays=reps, on_finished=on_finished)
        today = datetime.datetime.now(live_games.AWBW_TZ).date().isoformat()
        calls = []
        def rec(i):
            r = turn(i, fog=[[1]])
            r["daySelector"] = ["1_11", "1_22", "2_11"]
            r["actions"][-1].update({"day": [1, 2, 2][i], "nextPId": [22, 11, 11][i]})
            return r
        async def fetch(payload):
            calls.append(payload["turn"])
            if payload["turn"] == 2:
                return {**turn(2, nxt=False, fog=[[1]]), "actions": [{"action": "Resign", "GameOver": {"winners": [11], "gameEndDate": today}}]}
            return rec(payload["turn"])
        f = live_games.Follow(lg, "5")
        f.fetch = fetch
        v = Viewer(); f.viewers.add(v); lg.games["5"] = f
        await f.run()
        assert calls == [0, 2, 1], "the first and last turns once each (reused by the walk), then the one between"
        assert made == [("5", [0, 1, 2], True)]
        assert sorted(reps.kept) == [0, 1, 2], "its turns are kept: never fetched again"
        assert v.got[-1] == {"type": "finished"} and v.closed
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
