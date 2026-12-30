"""Games with outside and open bots on Cloud Run (playtest.CloudExtra): who plays what, the month's limit, and the VM as the fallback."""
import asyncio, json

import pytest

from test_playtest_bots import ENTRY, game, run, setup
from test_cancel import ADA, BOB, VM
import playtest as pt
import playtest_bots as pb

NAME = ENTRY["name"]


@pytest.fixture(autouse=True)
def on(monkeypatch):
    monkeypatch.setattr(pt, "CLOUD_OUTSIDE", True)
    monkeypatch.setattr(pt, "CLOUD_BOTS", ("search", "greedy"))


def ready(tmp_path, at_once=4):
    p, t, reg = setup(tmp_path)
    reg.upsert({**ENTRY, "caps": {"at_once": at_once, "per_day": 60}})
    p.runner = pb.HostedRunner(p, reg, "none", 0, None, pb.Tokens(), {}, {}, {}, log=lambda *a: None)
    p.worker_seen({*VM["bots"], "greedy"})
    p.backend, started = "cloudrun", []

    async def job(pid, ns, extra=False):
        started.append((pid, ns, extra))
    return p, t, reg, pt.CloudRunner(p, job, log=lambda *a: None), started


def test_a_set_starts_together_and_its_time_is_counted(tmp_path):
    async def go():
        p, t, reg, cr, started = ready(tmp_path)
        a, err = await p.create(ADA, "ip", {"map": "7", "games": 4, "visibility": "unlisted", "bots": ["greedy", NAME]})
        assert err is None, err
        assert await p.claim("offline", **VM) is None       # the VM leaves it to Cloud Run
        await cr.tick()
        assert started == [(a["id"], [0, 1, 2, 3], True)] and p.playing(NAME) == 4 and reg.used_today(NAME) == 4
        t[0] += 600
        assert (await p.result(a["id"], 0, game()))[0]
        got = json.loads(p.store.read(f"playtest/compute/cloud-{p.cloud._month()[0]}.json"))
        assert got == {"usd": round(620 * pt.CLOUD_USD_S, 6), "games": 1, "seconds": 620}
        await p.cancel(a["id"], requester=True)
        assert p.cloud._month()[1]["games"] == 4 and p.cloud.in_flight() == 0
    run(go())


def test_the_limit_sends_them_to_the_vm(tmp_path, monkeypatch):
    async def go():
        p, t, reg, cr, started = ready(tmp_path)
        one = pt.CLOUD_EXTRA_S * pt.CLOUD_USD_S
        monkeypatch.setattr(pt, "CLOUD_EXTRA_USD", 2.5 * one)
        a, _ = await p.create(ADA, "ip", {"map": "7", "games": 4, "visibility": "unlisted", "bots": ["greedy", NAME]})
        await cr.tick()
        assert started == [(a["id"], [0, 1], True)]         # a third could take the month past the limit
        assert "busy" not in (p.public(p.get(a["id"])).get("notice") or "")
        j = await p.claim("offline", **{**VM, "bots": [*VM["bots"], "greedy"]})
        assert (j["id"], j["n"]) == (a["id"], 2)            # the VM goes on with the rest
        p.cloud._month()[1]["usd"] = 2 * one
        assert "busy" in p.public(p.get(a["id"]))["notice"] and p.get(a["id"])["status"] == "running"
        s, _ = await p.create(BOB, "ip", {"map": "7", "games": 2, "visibility": "unlisted", "bots": ["greedy", "greedy"]})
        await cr.tick()
        assert len(started) == 1
    run(go())


def test_a_failed_start_costs_nothing_and_a_failed_game_moves_to_the_vm(tmp_path):
    async def go():
        p, t, reg, cr, started = ready(tmp_path)
        a, _ = await p.create(ADA, "ip", {"map": "7", "games": 2, "visibility": "unlisted", "bots": ["greedy", NAME]})

        async def broken(pid, ns, extra=False):
            raise RuntimeError("403")
        await pt.CloudRunner(p, broken, log=lambda *a: None).tick()
        s = p.get(a["id"])["slots"]
        assert [x["state"] for x in s] == ["pending"] * 2 and reg.used_today(NAME) == 0 and not any(x.get("tries") for x in s) and p.cloud._month()[1]["games"] == 0
        caps = {**VM, "bots": [*VM["bots"], "greedy"]}
        assert (await p.claim("offline", **caps))["id"] == a["id"]
        t[0] += pt.CLOUD_REST_S
        await cr.tick()
        assert started == [(a["id"], [1], True)]
        await p.fail(a["id"], 1, "exhibit exited")
        assert p.cloud._month()[1]["games"] == 1 and p.get(a["id"])["slots"][1]["state"] == "pending"
        await cr.tick()
        assert len(started) == 1 and (await p.claim("offline", **caps))["n"] == 1
    run(go())


def test_off_nothing_changes(tmp_path, monkeypatch):
    async def go():
        monkeypatch.setattr(pt, "CLOUD_OUTSIDE", False)
        p, t, reg, cr, started = ready(tmp_path)
        a, _ = await p.create(ADA, "ip", {"map": "7", "games": 2, "visibility": "unlisted", "bots": ["greedy", NAME]})
        await cr.tick()
        assert started == [] and (await p.claim("offline", **{**VM, "bots": [*VM["bots"], "greedy"]}))["id"] == a["id"]
        assert "busy" not in (p.public(p.get(a["id"])).get("notice") or "")
    run(go())


def test_a_sets_files_are_written_once_as_it_starts(tmp_path):
    """Google takes about one write a second to a file."""
    async def go():
        p, t, reg, cr, started = ready(tmp_path)
        a, err = await p.create(ADA, "ip", {"map": "7", "games": 4, "visibility": "unlisted", "bots": ["greedy", NAME]})
        assert err is None, err
        wrote, write = [], p.store.write
        p.store.write = lambda name, text: (wrote.append(name), write(name, text))
        await cr.tick()
        assert started and len(wrote) == len(set(wrote)), wrote
        kept = json.loads(p.store.read(f"playtest/p/{a['id']}.json"))
        assert [s["state"] for s in kept["slots"]] == ["claimed"] * 4
        wrote.clear()
        await p.cancel(a["id"], requester=True)
        assert sum(n.startswith("playtest/compute/cloud-") for n in wrote) == 1
    run(go())


def test_games_upload_at_once_and_hold_nobody_up(tmp_path):
    async def go():
        import threading
        p, t, reg, cr, started = ready(tmp_path)
        a, _ = await p.create(ADA, "ip", {"map": "7", "games": 2, "visibility": "unlisted", "bots": ["greedy", NAME]})
        await cr.tick()
        both, go_on, write = threading.Barrier(3), threading.Event(), p.store.write_bytes

        def slow(name, data):
            both.wait(5); go_on.wait(5); write(name, data)
        p.store.write_bytes = slow
        ups = [asyncio.create_task(p.progress(a["id"], n, game(), [])) for n in (0, 1)]
        await asyncio.get_running_loop().run_in_executor(None, both.wait, 5)     # both are writing at the same time
        assert await asyncio.wait_for(p.claim("offline", **VM), 2) is None       # and the lock is free
        assert (await asyncio.wait_for(p.cancel(a["id"], requester=True), 2)) is not None
        go_on.set()
        assert [ok for ok, _ in await asyncio.gather(*ups)] == [False, False]    # stopped meanwhile
        assert all(s["state"] == "cancelled" and "live_day" not in s for s in p.get(a["id"])["slots"])
    run(go())


def test_a_refused_write_is_tried_again_off_the_event_loop(monkeypatch):
    import app

    class Busy(Exception):
        pass

    class Blob:
        left, tries = 0, 0

        def upload_from_string(self, *a, **k):
            Blob.tries += 1
            if Blob.left:
                Blob.left -= 1
                raise Busy()
    s = app.GcsStore.__new__(app.GcsStore)
    s.TooManyRequests, s._blob = Busy, lambda name: Blob()
    monkeypatch.setattr(app.time, "sleep", lambda x: None)
    Blob.left = 3
    s.write("a", "{}")
    assert Blob.tries == 4
    Blob.left = 9
    with pytest.raises(Busy):
        s.write("a", "{}")

    async def on_the_loop():
        Blob.left, Blob.tries = 1, 0
        with pytest.raises(Busy):
            s.write("a", "{}")
        assert Blob.tries == 1
    run(on_the_loop())
