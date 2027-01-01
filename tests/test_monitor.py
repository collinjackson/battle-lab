"""The outage checker's arena check (deploy/monitor/monitor.py), replayed on 2027-01-01's boards: the
Arena played a free-for-all without a market for an hour, and the check, which read the market, said
"no board change for 65 min" while 477 turns went out."""
import asyncio, json, sys, time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "deploy" / "monitor"), str(ROOT / "server")]
import app as appmod  # noqa: E402
import monitor  # noqa: E402

DAY = json.loads((ROOT / "tests/fixtures/arena-2027-01-01.json").read_text())


class Arena:
    """The relay's /exhibition.json at a made-up time, from a list of [second, kind] boards."""

    def __init__(self, monkeypatch, boards, now=0):
        self.boards, self.now = boards, now
        monkeypatch.setattr(monitor.time, "time", lambda: self.now)

    def fetch(self):
        past = [(t, k) for t, k in self.boards if t <= self.now]
        if not past:
            return {"none": True, "moved_s": None}
        t, kind = past[-1]
        return {"game": 1, "turn": len(past), "moved_s": self.now - t, **({"over": {"winners": ["1"]}} if kind == "over" else {}),
                **({"prematch": {"seconds": 120, "starts_at": t + 120}} if kind == "announced" else {})}

    def sleep(self, s):
        self.now += s

    def check(self, at):
        self.now = at
        return monitor.check_arena(self.fetch, self.sleep)


def first_alarm(arena, start, end):
    """When a monitor run every 5 minutes from `start` first fails, or None."""
    for at in range(start, end, 300):
        if arena.check(at):
            return arena.now
    return None


def test_the_day_itself_is_no_outage(monkeypatch):
    a = Arena(monkeypatch, DAY["boards"])
    assert [a.check(t) for t in DAY["runs"]] == [None] * len(DAY["runs"])
    assert all(first_alarm(a, s, 6200) is None for s in range(0, 300, 20))


@pytest.mark.parametrize("stop", [1600, 2400, 3900, 5000])   # mid-game, at any point between two runs
def test_a_real_freeze_is_seen_in_six_to_eight_minutes(monkeypatch, stop):
    boards = [b for b in DAY["boards"] if b[0] <= stop]
    for phase in range(0, 300, 20):
        at = first_alarm(Arena(monkeypatch, boards), phase, 9000)
        assert at and 360 <= at - boards[-1][0] <= 430


def test_slow_turns_pauses_and_a_switched_off_arena_are_no_freeze(monkeypatch):
    slow = [[0, "move"], [330, "move"], [660, "over"], [1200, "announced"], [1330, "move"], [1660, "move"], [1990, "move"]]
    for phase in range(0, 300, 10):
        assert first_alarm(Arena(monkeypatch, slow), phase, 1900) is None
    frozen = Arena(monkeypatch, [[0, "move"]])
    assert frozen.check(2000)
    monkeypatch.setenv("ARENA_OFF", "1")
    assert frozen.check(2000) is None


def test_no_first_move_and_no_next_game_are_told(monkeypatch):
    assert "no first move" in Arena(monkeypatch, [[0, "announced"]]).check(500)
    assert Arena(monkeypatch, [[0, "announced"]]).check(200) is None
    assert "no new game after" in Arena(monkeypatch, [[0, "over"]]).check(700)
    monkeypatch.setattr(monitor.time, "time", time.time)
    assert monitor.check_arena(lambda: {"none": True, "moved_s": 700})
    assert monitor.check_arena(lambda: {"none": True, "moved_s": None}) is None   # no feed set up
    assert monitor.check_arena(lambda: {"none": True, "age": None}) is None       # an older relay


def test_a_run_asks_the_board_and_not_the_market(monkeypatch, capsys):
    """The free-for-all: the market's state is an hour old, the board a second."""
    board = {"game": 2, "turn": 9, "age": 1.0, "moved_s": 1.0}
    old = {"market": {"title": "the last game", "status": "resolved"}, "phase": None, "updated_at": "2020-01-01T00:00:00Z"}
    monkeypatch.setattr(monitor, "get", lambda url, *a, **k: board if url.endswith("/exhibition.json") else old)
    monkeypatch.setattr(monitor, "check_stream", lambda: None)
    monitor.main()
    assert "monitor: ok arena" in capsys.readouterr().out
    board["moved_s"] = 900
    monitor.main()
    assert "monitor: FAIL arena: no new move in game 2, turn 9 for 15 min" in capsys.readouterr().out

    def down(url, *a, **k):
        if url.endswith("/exhibition.json"):
            raise TimeoutError("slow")
        return old
    monkeypatch.setattr(monitor, "get", down)
    monitor.main()
    out = capsys.readouterr().out
    assert "monitor: skip arena" in out and "FAIL" not in out


def test_the_relay_says_when_the_board_last_moved(tmp_path, monkeypatch):
    """A board sent again (the runner reconnecting) is no move; a step, a turn and the end are."""
    async def run():
        monkeypatch.setattr(appmod, "EXHIBITION_TOKEN", "x")
        hub = appmod.Hub(appmod.LocalStore(tmp_path))
        base = {"format": "libaw-storyboard", "start": {}, "game": 7, "exhibition": {"no_market": True, "no_recap": True}}

        async def moved(**kw):
            hub.exhibition_moved = time.time() - 500
            await hub.exhibition_data(json.dumps({"type": "board", "board": {**base, **kw}}))
            return hub.exhibition_moved_s() < 100
        one = {"type": "end"}
        assert await moved(turn=1, steps=[], prematch={"starts_at": 1})
        assert await moved(turn=1, steps=[])
        assert await moved(turn=1, steps=[one])
        assert not await moved(turn=1, steps=[one])
        assert hub.exhibition_age() < 100
        assert await moved(turn=2, steps=[one])
        assert await moved(turn=2, steps=[one], over={"winners": ["1"]})
        monkeypatch.setattr(appmod, "EXHIBITION_TOKEN", "")
        monkeypatch.setattr(appmod, "EXHIBITION_FEED", "")
        assert hub.exhibition_moved_s() is None
    asyncio.run(run())
