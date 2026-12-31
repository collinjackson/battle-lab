"""The board and Battleground's game: it stays on the last turn when the game ends, retries AWBW ever
more slowly, and /health says when it's behind. Nothing here contacts AWBW."""
import asyncio, json, sys, time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import app as appmod  # noqa: E402
import relay  # noqa: E402


@pytest.fixture
def hub(tmp_path, monkeypatch):
    monkeypatch.setattr(appmod, "storyboard", lambda d: {"day": d["day"], "steps": [], "start": {}})
    monkeypatch.setattr(appmod, "BOARD_DELAY", 0)
    monkeypatch.setattr(appmod.live_games, "is_fog", lambda d: False)
    return appmod.Hub(appmod.LocalStore(tmp_path))


def state(game, turns):
    return {"game": {"game_id": game}, "stats": {"historyTurns": turns}}


def over_walker(game, last):
    w = relay.Walker(game)
    w.turns = {n: {"day": n // 2 + 1} for n in range(last + 1)}
    w.finished, w.over = (last, w.turns[last]), {"winners": [1]}
    return w


def test_the_board_stays_at_the_end_when_battlegrounds_count_goes_back_to_zero(hub):
    async def go():
        hub.walker, hub.board = over_walker(5, 25), {"game": 5, "turn": 25, "day": 13, "steps": [1]}
        await hub.on_state(state(5, 0))
        await hub.show_walker()
        assert hub.board["turn"] == 25 and hub.board["over"] and hub.moved_at is None
        # A game Battleground replays still starts where Battleground is.
        hub.walker = over_walker(6, 25)
        await hub.on_state(state(6, 3))
        await hub.show_walker()
        assert hub.board["game"] == 6 and hub.board["turn"] == 3 and "over" not in hub.board
    asyncio.run(go())


def test_a_hanging_api_is_asked_ever_more_slowly_and_the_board_catches_up(hub, monkeypatch):
    asked, waits, up = [], [], [False]
    real = asyncio.sleep

    async def sleep(s):
        waits.append(s)
        if len(waits) == 6:
            up[0] = True
        await real(0)
    monkeypatch.setattr(appmod.asyncio, "sleep", sleep)

    class Res:
        status = 200

        async def __aenter__(self):
            asked.append(1)
            if not up[0]:
                raise asyncio.TimeoutError()
            return self

        async def __aexit__(self, *a):
            return False

        def raise_for_status(self):
            pass

        async def json(self, content_type=None):
            return {"day": 1, "actions": []}

    class Http:
        def post(self, *a, **k):
            return Res()

    async def go():
        monkeypatch.setattr(relay, "MIN_GAP", 0)
        t = asyncio.ensure_future(hub.awbw_loop(Http()))
        await hub.on_state(state(9, 1))
        for _ in range(4000):
            await real(0.001)
            if hub.board.get("game") == 9 and hub.moved_at is None:      # the board shows first, then it has caught up
                break
        t.cancel()
        assert hub.board["game"] == 9 and hub.moved_at is None and hub.walk_fails == 0 and hub.awbw()["down"] is None
        backoff = [w for w in waits if w >= 30]
        assert backoff == [30, 60, 120, 240, 300, 300][:len(backoff)] and len(backoff) >= 5
        assert len(asked) == len(backoff) + 1   # one request a try
    asyncio.run(go())


def test_health_says_when_the_board_is_behind_but_not_when_all_is_quiet(tmp_path):
    from aiohttp.test_utils import TestClient, TestServer

    async def go():
        a = appmod.make_app(store=appmod.LocalStore(tmp_path), background=False)
        async with TestClient(TestServer(a)) as c:
            hub = a["hub"]
            hub.board_at = time.time() - 9999          # an old board, and no game moving
            assert (await c.get("/health")).status == 200
            hub.target, hub.moved_at, hub.walk_fails = (9, 4, False), time.time() - 600, 2
            assert (await c.get("/health")).status == 200
            hub.moved_at -= 400
            r = await c.get("/health")
            doc = await r.json()
            assert r.status == 503 and not doc["ok"] and "game 9 moved 17 min ago" in doc["problem"]
            hub.moved_at = None
            hub.recaps.failed = {"battleground": [time.time()] * 3}
            assert "battleground recaps have failed 3 times" in (await (await c.get("/health")).json())["problem"]
    asyncio.run(go())
