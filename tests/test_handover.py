"""One relay replacing another (server/lease.py, Playtests.reopen): a result that lands at any point of it is recorded
once, its game isn't played again, and a set that waited still waits. Nothing here contacts AWBW."""
import asyncio, gzip, json, sys
from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer

from test_playtest_bots import ENTRY, _bin, _libaw_data, game, run, setup
import app as appmod
import lease
import playtest as pt
import playtest_bots as pb

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import playtests_running  # noqa: E402

OP = {"id": "operator", "login": "op"}
WORKER = {"rules": pt.ALL_RULES, "bots": ["search", "outside"]}
ROW = {"seat": "1", "day": 1, "turn": 0, "step": 0, "kind": "no-answer", "message": "x"}


class Dies:
    """A store whose relay is gone after `left` more writes (None: never)."""
    def __init__(self, store, left=None):
        self.s, self.left, self.wrote = store, left, []

    def __getattr__(self, k):
        f = getattr(self.s, k)
        if k not in ("write", "write_bytes", "delete"):
            return f

        def op(name, *a):
            if self.left is not None:
                if self.left <= 0:
                    raise OSError("this relay is gone")
                self.left -= 1
            self.wrote.append((k, name))
            return f(name, *a)
        return op


def relay(store, like, t, fence=lambda: True):
    """Another relay on the same store, as app.py makes one: it has read the records, and isn't open."""
    s = lease.FencedStore(store, fence)
    q = pt.Playtests(s, "none", terrain=like.terrain, cos=like.cos, clock=lambda: t[0], log=lambda *a: None)
    q.bots = pb.Registry(s, pt.FUNDS, q.cos, pt.MAX_SIDE, pt.MAX_AREA, clock=lambda: t[0], log=lambda *a: None)
    q.budget = pb.Budget(s, cap=30.0, clock=lambda: t[0])
    q.refresh = [q.bots.load]
    q.hold()
    q.load()
    q.bots.load()
    return q


async def started(tmp_path):
    """A relay with a set of two (the relay's own runner plays game 0) and another set waiting."""
    p, t, reg = setup(tmp_path)
    reg.upsert({**ENTRY, "caps": {"at_once": 1, "per_day": 100}})
    two, err = await p.create(OP, "1.1.1.1", {"map": "7", "games": 2, "bot": "stub", "cos": ["Andy", "Sami"]})
    assert err is None, err
    t[0] += 5
    waits, err = await p.create(OP, "1.1.1.1", {"map": "7", "games": 2, "bot": "stub", "cos": ["Andy", "Sami"]})
    assert err is None, err
    j = await p.claim("hosted", rules=("funds",), bot="stub")
    assert (j["id"], j["n"]) == (two["id"], 0)
    return p, t, two["id"], waits["id"]


async def check(q, pid, waits, strikes=True):
    """The next relay has the result, plays the set's other game and not that one, and the waiting set is still there."""
    s = q.get(pid)["slots"]
    assert s[0]["state"] == "done" and s[0]["stats"]["winner"] == "2" and s[1]["state"] == "pending"
    assert q.store.list(pt.INBOX) == []
    assert [x["state"] for x in q.get(waits)["slots"]] == ["pending", "pending"]
    await q.release("hosted")
    j = await q.claim("hosted", rules=("funds",), bot="stub")
    assert (j["id"], j["n"]) == (pid, 1)
    assert json.loads(q.store.read(f"playtest/p/{pid}.json"))["slots"][0]["state"] == "done"
    assert not (json.loads(gzip.decompress(q.store.read_bytes(f"playtest/g/{pid}-0.json.gz"))).get("meta", {}).get("live"))


def test_a_result_after_the_new_relay_has_read_the_records(tmp_path):
    """2026-12-30: the old relay recorded it seconds after the new one had started, and the new one played it again."""
    async def go():
        p, t, pid, waits = await started(tmp_path)
        q = relay(p.store, p, t)
        assert (await p.result(pid, 0, game("2"), strikes=[]))[0]
        assert q.get(pid)["slots"][0]["state"] == "claimed"      # what it read as it started
        assert await q.claim("hosted", rules=("funds",), bot="stub") is None    # nothing before it leads
        await p.close()
        await q.reopen()
        await check(q, pid, waits)
    run(go())


@pytest.mark.parametrize("left", range(8))
def test_the_old_relay_dies_at_any_write_of_a_result(tmp_path, left):
    async def go():
        p, t, pid, waits = await started(tmp_path)
        store = p.store
        p.store = Dies(store, left)
        p.bots.store = p.budget.store = p.store
        try:
            ok = (await p.result(pid, 0, game("2"), strikes=[]))[0]
        except OSError:
            ok = False
        q = relay(store, p, t)
        await q.reopen()
        if left == 0:       # not even kept: whoever sent it had no answer and sends it again
            assert not ok and q.get(pid)["slots"][0]["state"] == "claimed"
            assert (await q.result(pid, 0, game("2"), strikes=[]))[0]
        else:               # sent again all the same, it changes nothing
            assert await q.result(pid, 0, game("1")) == (False, "no such game waiting")
        await check(q, pid, waits)
    run(go())


def test_the_writes_of_a_result_are_all_tried_above(tmp_path):
    async def go():
        p, t, pid, waits = await started(tmp_path)
        p.store = Dies(p.store)
        await p.result(pid, 0, game("2"), strikes=[])
        assert 3 <= len(p.store.wrote) < 8 and p.store.wrote[0][1].startswith(pt.INBOX) and p.store.wrote[-1][0] == "delete"
    run(go())


def test_a_result_being_recorded_as_the_old_relay_closes(tmp_path):
    """close() waits for it, so the new relay, which waits for close(), reads it."""
    async def go():
        p, t, pid, waits = await started(tmp_path)
        q, gate, inside = relay(p.store, p, t), asyncio.Event(), asyncio.Event()
        noted, loop = p._noted, asyncio.get_running_loop()

        def slow(*a):
            loop.call_soon_threadsafe(inside.set)
            asyncio.run_coroutine_threadsafe(gate.wait(), loop).result(10)
            return noted(*a)
        p._noted = slow
        r = asyncio.ensure_future(p.result(pid, 0, game("2"), strikes=[]))
        await inside.wait()
        c = asyncio.ensure_future(p.close())
        await asyncio.sleep(0.05)
        assert not c.done()
        gate.set()
        await c
        assert json.loads(p.store.read(f"playtest/p/{pid}.json"))["slots"][0]["state"] == "done"
        assert (await r)[0]
        await q.reopen()
        await check(q, pid, waits)
    run(go())


@pytest.mark.parametrize("fenced", [False, True])
def test_a_result_on_the_old_relay_after_it_closed(tmp_path, fenced):
    """A game that ended as its relay was replaced, or a worker whose request still went there."""
    async def go():
        p, t, pid, waits = await started(tmp_path)
        q = relay(p.store, p, t)
        await p.close()
        if fenced:
            p.store = lease.FencedStore(p.store, lambda: False)
        assert await p.result(pid, 0, game("2"), strikes=[ROW]) == (True, None)
        assert await p.fail(pid, 0, "x") is False and await p.claim("hosted", rules=("funds",), bot="stub") is None
        await q.reopen()
        await check(q, pid, waits)
        assert q.get(pid)["slots"][0].get("cuts") is not None
    run(go())


def test_a_result_that_comes_once_the_new_relay_plays_the_game_again(tmp_path):
    """The old relay kept it too late for reopen: the next look at the inbox records it, and the second try stops."""
    async def go():
        p, t, pid, waits = await started(tmp_path)
        q = relay(p.store, p, t)
        await p.close()
        await q.reopen()
        await q.release("hosted")
        assert (await q.claim("hosted", rules=("funds",), bot="stub"))["n"] == 0
        assert (await p.result(pid, 0, game("2"), strikes=[]))[0]
        await q.take_inbox()
        assert not (await q.progress(pid, 0, game("1")))[0] and not await q.fail(pid, 0, "stopped")
        await check(q, pid, waits)
    run(go())


def test_a_result_sent_to_the_new_relay_before_it_leads(tmp_path, monkeypatch):
    async def go():
        for hold_s in (5, 0.01):        # it leads while the request waits, or only after: the result is kept
            monkeypatch.setattr(pt, "HOLD_S", hold_s)
            p, t, pid, waits = await started(tmp_path / str(hold_s))
            q = relay(p.store, p, t)
            r = asyncio.ensure_future(q.result(pid, 0, game("2"), {"search": ("b", "2026-12-30")}, []))
            await asyncio.sleep(0.05)
            assert r.done() == (hold_s < 1)
            await p.close()
            await q.reopen()
            assert (await r)[0]
            assert q.get(pid)["slots"][0]["builds"]
            await check(q, pid, waits)
    run(go())


def test_a_bad_file_in_the_inbox_keeps_nothing_closed(tmp_path):
    async def go():
        p, t, pid, waits = await started(tmp_path)
        p.store.write(f"{pt.INBOX}0-junk.json", "junk")
        q = relay(p.store, p, t)
        await p.close()
        await q.reopen()
        assert q.opened.is_set() and q.get(pid)["slots"][0]["state"] == "claimed"
    run(go())


def test_two_apps_hand_over(tmp_path, monkeypatch):
    """The whole of it with the real app and lease: nothing changes on the new relay until the old one has stopped,
    requests wait for that, and a set asked for on the old relay meanwhile is there."""
    monkeypatch.setattr(appmod, "EXHIBITION_TOKEN", "tok")
    monkeypatch.setattr(lease, "WAIT_POLL", 0.05)

    async def go():
        store, auth = appmod.LocalStore(tmp_path), {"Authorization": "Bearer tok"}

        def make(rev):
            monkeypatch.setenv("K_REVISION", f"battle-lab-{rev:05d}-abc")
            a = appmod.make_app(store=store)
            a["leader"].renew, a["leader"].wait_poll = 0.3, 0.05
            keep = {"playtest-records"}     # only this job: no feeds, no games
            a.on_startup.append(lambda _: _only(a, keep))
            a.on_startup.insert(0, a.on_startup.pop())
            return a

        async def _only(a, keep):
            job = a["leader"].job
            a["leader"].job = lambda name, make_, supervised=True: job(name, make_, supervised) if name in keep else None
        old = make(1)
        async with TestClient(TestServer(old)) as c1:
            await asyncio.wait_for(old["playtest"].opened.wait(), 5)
            new = make(2)
            assert not new["playtest"].opened.is_set()
            rec = {"id": "0123456789", "created": 1, "status": "queued", "games": 1, "map": {"id": 7, "name": "x"}, "cos": ["Andy", "Sami"],
                   "by": {"login": "op", "twitch_id": "operator"}, "slots": [{"n": 0, "state": "pending", "tries": 0}], "feature": {"state": "off"}, "lineup": [{"house": "greedy"}] * 2}
            await old["playtest"].add(rec)      # after the new relay read the records
            async with TestClient(TestServer(new)) as c2:
                r = await asyncio.wait_for(c2.post("/playtest/work/cancel?id=0123456789", headers=auth), 10)
                assert r.status == 200          # it waited, and then knew the set
                assert new["playtest"].opened.is_set() and old["playtest"].closed and old["leader"].state == "deposed"
                r = await c1.post("/playtest/work/claim", json={"worker": "offline"}, headers=auth)
                assert r.status == 503
    run(go())


# ---------- the oldest set first ----------

def test_a_free_place_goes_to_the_oldest_set_whoever_plays_it(tmp_path):
    async def go():
        p, t, reg = setup(tmp_path)
        reg.upsert({**ENTRY, "caps": {"at_once": 1, "per_day": 100}})
        reg.upsert({**ENTRY, "name": "other"})
        p.runner = pb.HostedRunner(p, reg, "none", 0, None, pb.Tokens(), {}, {}, {}, log=lambda *a: None)

        async def new(**body):
            rec, err = await p.create(OP, "1.1.1.1", {"map": "7", "games": 2, "cos": ["Andy", "Sami"], **body})
            assert err is None, err
            t[0] += 1
            return rec["id"]
        hosted = lambda bot="stub": p.claim("hosted", rules=("funds",), bot=bot)     # noqa: E731
        assert await p.claim("offline", **WORKER) is None       # the VM worker is there
        old = await new(bots=["stub", "flakbot"])
        young = await new(bot="stub")
        other = await new(bot="other")
        assert await hosted() is None                           # the older set is first, though the relay asked first
        assert (await hosted("other"))["id"] == other           # and nobody else waits
        assert (await p.claim("offline", **WORKER))["id"] == old
        assert (await p.result(old, 0, game("1")))[0]
        assert await hosted() is None                           # its other game too
        t[0] += pt.KEEP_S - 60
        assert await p.claim("offline", rules=(), bots=["greedy"]) is None      # a worker heard from, but with no lane for it
        p.worker = {"bots": ["outside", "search", "teams"], "at": t[0]}
        assert await hosted() is None
        t[0] += 61                                              # long enough: one game passes, then it is kept again
        p.worker["at"] = t[0]
        j = await hosted()
        assert j["id"] == young
        assert (await p.result(young, j["n"], game("1")))[0]
        assert await hosted() is None
        assert (await p.claim("offline", **WORKER))["id"] == old
        assert (await p.result(old, 1, game("1")))[0]
        assert (await hosted())["id"] == young                  # nothing older is left
        assert (await p.result(young, 1, game("1")))[0]

        # The worker is gone: its older set holds nobody up, and is first again when it is back.
        old, young = await new(bots=["stub", "flakbot"]), await new(bot="stub")
        t[0] += pt.WORKER_FRESH + 1
        j = await hosted()
        assert j["id"] == young
        p.worker["at"] = t[0]
        assert (await p.result(young, j["n"], game("1")))[0]
        assert await hosted() is None
        # And the other way round: a younger set of the worker's waits for the relay's older one.
        assert (await p.claim("offline", **WORKER))["id"] == old
        await p.cancel(old)
        late = await new(bots=["stub", "flakbot"])
        assert await p.claim("offline", **WORKER) is None
        assert (await hosted())["id"] == young
        reg.upsert({**ENTRY, "caps": {"at_once": 2, "per_day": 100}})   # room for both
        assert (await p.claim("offline", **WORKER))["id"] == late
    run(go())


def test_a_set_that_cannot_start_keeps_no_place(tmp_path):
    async def go():
        p, t, reg = setup(tmp_path)
        for n in ("stub", "other"):
            reg.upsert({**ENTRY, "name": n, "caps": {"at_once": 1, "per_day": 100}})
        p.runner = pb.HostedRunner(p, reg, "none", 0, None, pb.Tokens(), {}, {}, {}, log=lambda *a: None)
        p.worker = {"bots": ["outside", "outside2", "search", "teams"], "at": t[0]}
        for body in ({"bots": ["stub", "other"]}, {"bot": "stub"}, {"bot": "other"}):
            rec, err = await p.create(OP, "1.1.1.1", {"map": "7", "games": 2, "cos": ["Andy", "Sami"], **body})
            assert err is None, err
            t[0] += 1
        assert await p.claim("hosted", rules=("funds",), bot="stub") is None
        reg.doc["bots"]["other"]["enabled"] = False         # the older set's other bot is off
        assert await p.claim("hosted", rules=("funds",), bot="stub")
    run(go())


# ---------- the deploy's check (tools/playtests_running.py) ----------

def fake_gcloud(recs, lost=0, torn=False, ls_ok=True):
    left = [lost]

    def go(cmd, *a):
        if cmd == "ls":
            return ls_ok, "".join(f"gs://b/playtest/p/{k}.json\n" for k in recs) if ls_ok else ""
        gone = left[0] > 0
        left[0] -= gone
        for i, (k, r) in enumerate(recs.items()):
            if gone and i == 0:
                continue        # replaced while it was copied
            Path(a[-1], f"{k}.json").write_text("{" if torn else json.dumps(r))
        return not gone, ""
    return go


def test_the_deploy_check(capsys):
    rec = lambda status, *st, **k: {"status": status, "slots": [{"state": x} for x in st], **k}     # noqa: E731
    done, own = rec("done", "done"), rec("running", "claimed", "pending", idle=True)
    ask = lambda run_, arg="gs://b": playtests_running.main([arg], run_, lambda s: None)     # noqa: E731
    assert ask(fake_gcloud({"a": done, "b": own})) == 0
    assert ask(fake_gcloud({"a": done, "b": rec("running", "claimed", "pending", ladder={"who": []})})) == 0
    assert ask(fake_gcloud({"a": done, "secretid": rec("running", "claimed", "pending", by={"login": "someone"})})) == 3
    assert ask(fake_gcloud({"a": rec("queued", "pending")})) == 3
    out = capsys.readouterr().out
    assert "1 games playing, 1 waiting" in out and "secretid" not in out and "someone" not in out
    assert ask(fake_gcloud({"a": done, "b": own}, lost=2)) == 0             # it tries again
    for bad in (dict(lost=99), dict(torn=True), dict(ls_ok=False)):         # and never says "none" for what it couldn't read
        assert ask(fake_gcloud({"a": done}, **bad)) == 4, bad
    assert ask(fake_gcloud({})) == 4 and ask(fake_gcloud({"a": {"status": "done"}})) == 4
    assert ask(lambda *a: (True, "")) == 4


def test_the_deploy_check_reads_what_the_relay_writes(tmp_path):
    async def go():
        p, t, pid, waits = await started(tmp_path)
        assert playtests_running.main([str(p.store.d)]) == 3
        await p.cancel(pid), await p.cancel(waits)
        assert playtests_running.main([str(p.store.d)]) == 0
    run(go())
