"""A connect-mode bot whose worker says how many games its server has room for ("at_once_unsaid"), and "no place"."""
import asyncio, importlib.util, os, time
from pathlib import Path

import pytest

from test_playtest_bots import ENTRY, pb, pt, run, setup      # sets the paths

E = {**ENTRY, "mode": "connect", "caps": {"at_once": 8, "at_once_unsaid": 2, "per_day": 40}}
OP = {"id": "operator", "login": "t"}
WORK = {"rules": ("funds", "fog", "units"), "bots": ["search", "outside"]}


def world(tmp_path):
    p, t, reg = setup(tmp_path)
    p.runner = pb.HostedRunner(p, reg, "", 0, None, pb.Tokens(), {}, {}, {}, log=lambda *a: None)
    return p, t, reg, reg.upsert(E)


def test_the_entry():
    ok = lambda e: pb.clean_entry(e, pt.FUNDS, ["Andy", "Sami"], 40, 1000)["caps"]
    assert ok(E) == {"at_once": 8, "at_once_unsaid": 2, "per_day": 40}
    for bad in ({**E, "caps": {"at_once": 1, "at_once_unsaid": 2}}, {**ENTRY, "caps": {"at_once": 8, "at_once_unsaid": 2}}):
        with pytest.raises(ValueError):
            ok(bad)


def test_games_up_to_what_the_worker_says(tmp_path):
    async def go():
        p, t, reg, e = world(tmp_path)
        c = p.runner.conn("stub")
        assert p.at_once(e) == 2                                # it never polled
        for said, n in ((8, 8), (99, 8), (5, 5), (0, 0), (None, 2)):
            await p.runner.poll(e, 0, places=said)
            assert p.at_once(e) == n
        await p.runner.poll(e, 0, places=3)
        c.polled = time.time() - pb.PLACES_S - 1
        assert p.at_once(e) == 2                                # said too long ago
        await p.runner.poll(e, 0, places=3)
        _, err = await p.create(OP, "vm", {"map": "7", "bots": ["search", "stub"], "games": 8})
        assert err is None
        got = [await p.claim("offline", **WORK) for _ in range(4)]
        assert [bool(j) for j in got] == [True] * 3 + [False]
        await p.runner.poll(e, 0, places=2)                     # fewer than it plays: those go on, no new ones
        assert p.playing("stub") == 3 and await p.claim("offline", **WORK) is None
        await p.runner.poll(e, 0, places=8)
        assert await p.claim("offline", **WORK)
    run(go())


def test_no_place_puts_the_game_back(tmp_path):
    async def go():
        p, t, reg, e = world(tmp_path)
        await p.runner.poll(e, 0, places=1)
        rec, err = await p.create(OP, "vm", {"map": "7", "bots": ["search", "stub"], "games": 2})
        assert err is None
        for k in range(1, pt.NO_PLACE_FREE + 2):
            await p.runner.poll(e, 0, places=1)
            j = await p.claim("offline", **WORK)
            s = rec["slots"][j["n"]]
            ask = asyncio.ensure_future(p.outside_act(rec["id"], j["n"], {"state": {"x": 1}}))
            q = await p.runner.poll(e, 1, places=0)
            assert p.runner.answer(e, q["id"], {"action": {"error": "no place"}})
            assert await ask == (None, "no such game")          # its worker drops it, as a cancelled one
            assert (s["state"], s["no_place"], s["tries"]) == ("pending", k, max(0, k - pt.NO_PLACE_FREE)) and not s.get("strikes")
            assert p.strikes_of(rec["id"]) == [] and p.playing("stub") == 0
            await p.runner.poll(e, 0, places=1)
            other = await p.claim("offline", **WORK)            # not this one again at once
            assert other is None or other["n"] != j["n"]
            if other:
                await p.hand_back(rec["id"], [other["n"]])
                rec["slots"][other["n"]]["hold"] = 10 ** 12
            t[0] += pt.HOLD_S + 1
    run(go())


def test_the_workers_file(tmp_path):
    spec = importlib.util.spec_from_file_location("bot_worker", Path(__file__).resolve().parents[1] / "tools/playtest-bot-worker.py")
    w = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(w)
    f, asked = tmp_path / "places", []
    r = w.Relay("http://x", "stub", "t", str(f))
    r._post = lambda path, body, timeout, **q: asked.append(q.get("places"))
    r.poll()
    for text in ("8\n", "0", "many", "-1", ""):
        f.write_text(text)
        r.poll()
    f.write_text("8")
    os.utime(f, (time.time() - w.PLACES_S - 5,) * 2)
    r.poll()
    assert asked == [None, 8, 0, None, None, None, None] and w.Relay("http://x", "stub", "t").places() is None
