"""The featured game (server/featured.py), with a stand-in for libaw's storyboards and made-up players."""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
import featured  # noqa: E402


def build(rec):
    if rec.get("bad"):
        raise RuntimeError("no")
    return {"player": rec["gameState"]["currentTurnPId"], "day": rec["day"], "names": {"1": "FlakBot", "2": "ann"},
            "start": {"players": [{"id": 1}, {"id": 2}]}, "steps": [{} for _ in rec["actions"]]}


def rec(pid, n=0, **k):
    return {"day": 1, "gameState": {"currentTurnPId": pid, "fog_array": "", "players": {}, **k}, "actions": [{}] * n}


class T:
    def __init__(self):
        self.now, self.sent = 1000.0, []

        async def send(m):
            self.sent.append(json.loads(m)["board"])
        self.f = featured.Featured(build, send, clock=lambda: self.now)

    def __call__(self, *events):
        async def run(fn, *a):
            return fn(*a)

        async def go():
            return [await self.f.take(e, run) for e in events]
        return asyncio.run(go())


GAME = {"type": "game", "game": 7, "map": "Atoll", "maps_id": 5, "title": "Big", "names": {"1": "Nell"}}


def test_a_game_from_start_to_end():
    t = T()
    assert t({"type": "turn", "game": 7, "turn": 0, "record": rec(1)}) == [False]     # its names come first
    assert t.f.on() is None
    t(GAME, {"type": "turn", "game": 7, "turn": 0, "record": rec(1)}, {"type": "acts", "game": 7, "turn": 0, "actions": [{}, {}]})
    b = t.f.doc()
    assert t.f.on() == 7 and b["names"] == {"1": "Nell", "2": "ann"} and len(b["steps"]) == 2 and b["live"]
    assert b["exhibition"]["no_market"] and b["exhibition"]["no_recap"]
    t({"type": "next", "game": 7, "turn": 1, "pid": 2, "at": 990})
    assert t.f.doc()["exhibition"]["awbw"]["waiting"] == {"pid": 2, "at": 990}
    t({"type": "turn", "game": 7, "turn": 1, "record": rec(2)})
    n = len(t.sent)
    t({"type": "acts", "game": 7, "turn": 0, "actions": [{}] * 3})                     # an earlier turn completed: no new board
    assert len(t.sent) == n and [len(x["steps"]) for x in t.f.last_round()] == [3]
    assert t.f.have() == {"game": 7, "turns": {"0": 3, "1": 0}}
    t({"type": "over", "game": 7, "over": {"winners": [2]}})
    assert t.f.doc()["over"]["winners"] == [2] and not t.f.doc()["live"]
    t.now += featured.OVER_S + 1
    t(GAME)                                                                          # a heartbeat doesn't bring it back
    assert t.f.on() is None and t.f.doc() == {"none": True}


def test_quiet_feed_off_and_fog():
    t = T()
    t(GAME, {"type": "turn", "game": 7, "turn": 0, "record": rec(1)})
    t.now += featured.QUIET_S + 1
    assert t.f.on() is None
    t(GAME)
    assert t.f.on() == 7
    t({"type": "off"})
    assert t.f.on() is None and t.f.have() == {"game": None, "turns": {}}
    assert t(GAME, {"type": "turn", "game": 7, "turn": 0, "record": rec(1, fog_array={"1": {}})}) == [True, False]
    assert t.f.on() is None


def test_turns_kept():
    t = T()
    t(GAME, *[{"type": "turn", "game": 7, "turn": i, "record": rec(1, 1)} for i in range(featured.KEPT + 5)])
    assert len(t.f.recs) == featured.KEPT and len(t.f.last_round()) == 2


def test_the_feed_needs_its_token(tmp_path, monkeypatch):
    import app as A
    from aiohttp.test_utils import TestClient, TestServer
    monkeypatch.setattr(A, "EXHIBITION_TOKEN", "t")
    monkeypatch.setenv("STORE", str(tmp_path))

    async def go():
        async with TestClient(TestServer(A.make_app(background=False))) as c:
            assert (await c.post("/featured/ingest", data="{}")).status == 401
            r = await c.post("/featured/ingest", data=json.dumps(GAME), headers={"Authorization": "Bearer t"})
            d = await r.json()
            assert d["ok"] and d["have"]["game"] == 7 and d["on"] is False
            assert (await (await c.get("/stream-config.json")).json())["feature"] is None
    asyncio.run(go())
