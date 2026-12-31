"""One relay does the background work (server/lease.py): instances of different revisions share a
store; only the lease holder runs jobs, a newer revision deposes an older one within one renewal,
and a crashed holder's lease expires so another instance takes over. Nothing here contacts AWBW."""
import asyncio, json, sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import lease  # noqa: E402
import app as appmod  # noqa: E402
import awbw_games  # noqa: E402


class FakeStore:
    """An in-memory store with GCS-style generations (0: the object must not exist)."""
    def __init__(self):
        self.d, self.gen, self.n, self.fail = {}, {}, 0, False

    def read(self, name):
        return self.d.get(name)

    def write(self, name, text):
        self.n += 1; self.d[name] = text; self.gen[name] = self.n

    def read_gen(self, name):
        if self.fail:
            raise OSError("store down")
        return self.d.get(name), self.gen.get(name, 0)

    def write_if(self, name, text, gen):
        if self.fail:
            raise OSError("store down")
        if self.gen.get(name, 0) != gen:
            return False
        self.write(name, text)
        return True


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def leader(store, rev, inst, clock, polls):
    """A Leader whose one job counts its polls in polls[inst] (as the AWBW walker would poll)."""
    ld = lease.Leader(store, revision=f"battle-lab-{rev:05d}-abc", instance=inst, clock=clock, executor=False,
                      log=lambda *a: polls.setdefault("log", []).append((inst, " ".join(map(str, a)))))

    async def poll():
        while True:
            polls[inst] = polls.get(inst, 0) + 1
            await asyncio.sleep(0.01)
    ld.job("awbw", poll)
    return ld


def test_revision_number():
    assert lease.revision_number("battle-lab-00116-xyz") == 116
    assert lease.revision_number("battle-lab-00099-a1b") == 99
    assert lease.revision_number(None) == 0 and lease.revision_number("local") == 0


def test_newer_revision_takes_over_and_older_stops():
    async def run():
        store, clock, polls = FakeStore(), Clock(), {}
        old, new = leader(store, 104, "old", clock, polls), leader(store, 105, "new", clock, polls)
        old.started = new.started = True
        await old.tick()
        assert old.leading() and "awbw" in old.tasks
        await asyncio.sleep(0.03)
        assert polls.get("old", 0) > 0 and "new" not in polls
        # The new revision starts: it takes the lease but waits for the old one to stop.
        clock.t += 5
        await new.tick()
        assert json.loads(store.d[lease.NAME])["instance"] == "new"
        assert not new.leading() and new.may_write()
        # The old one's next renewal sees a newer revision: it stops everything, for good.
        clock.t += lease.RENEW
        await old.tick()
        assert old.state == "deposed" and not old.tasks and not old.may_write()
        assert any("lost lease, stopping background work" in m for i, m in polls["log"] if i == "old")
        n_old = polls["old"]
        clock.t += lease.WAIT_POLL   # it said so: no need to wait for its lease's end
        await new.tick()
        assert new.leading()
        await asyncio.sleep(0.03)
        assert polls["old"] == n_old and polls["new"] > 0
        # Deposition is final: even an expired lease isn't taken back by the older revision.
        clock.t += 10 * lease.TTL
        await old.tick()
        assert old.state == "deposed" and not old.tasks
        # A deposed instance's store refuses writes.
        fs = lease.FencedStore(store, old.may_write)
        with pytest.raises(lease.Fenced):
            fs.write("tournaments/t.json", "{}")
        assert fs.read(lease.NAME) is not None   # reads still go through
        await new.stop()
    asyncio.run(run())


def test_older_revision_starting_late_never_works():
    async def run():
        store, clock, polls = FakeStore(), Clock(), {}
        new, old = leader(store, 110, "new", clock, polls), leader(store, 109, "old", clock, polls)
        new.started = old.started = True
        await new.tick()
        await old.tick()
        assert old.state == "deposed" and "old" not in polls
        await new.stop()
    asyncio.run(run())


def test_crashed_leader_expires_and_another_takes_over():
    async def run():
        store, clock, polls = FakeStore(), Clock(), {}
        a, b = leader(store, 120, "a", clock, polls), leader(store, 120, "b", clock, polls)
        a.started = b.started = True
        await a.tick()
        await b.tick()
        assert a.leading() and b.state == "follower"   # the same revision: b waits for the lease to expire
        a._stop_jobs()   # a "crashes": no more renewals
        clock.t += lease.TTL - 1
        await b.tick()
        assert b.state == "follower"
        clock.t += 2
        await b.tick()
        assert b.leading()
        # a comes back: someone else holds the lease and has the newer state, so a is done.
        await a.tick()
        assert a.state == "deposed" and not a.tasks and not a.may_write()
        await b.stop()
    asyncio.run(run())


def test_holder_that_cannot_renew_steps_down_before_expiry():
    async def run():
        store, clock, polls = FakeStore(), Clock(), {}
        a = leader(store, 130, "a", clock, polls)
        a.started = True
        await a.tick()
        assert a.leading()
        store.fail = True
        for _ in range(3):
            clock.t += lease.RENEW
            try:
                await a.tick()
            except OSError:
                a._settle(clock())
        # Stepped down before its lease could expire, so nobody else ever overlaps with it.
        assert a.state == "follower" and not a.tasks
        assert clock.t < a.held_until
        store.fail = False
        clock.t += lease.RENEW
        await a.tick()   # its own lease: renewed, leading again
        assert a.leading()
        await a.stop()
    asyncio.run(run())


def test_two_instances_running_only_newer_polls():
    """The real loops, at a fast clock: the older revision stops within one renewal of the newer starting."""
    async def run():
        store, polls = FakeStore(), {}
        mk = lambda rev, inst: lease.Leader(store, revision=f"battle-lab-{rev:05d}-x", instance=inst, executor=False,
                                            ttl=0.6, renew=0.1, wait_poll=0.03, log=lambda *a: None)
        old, new = mk(200, "old"), mk(201, "new")
        for ld, inst in ((old, "old"), (new, "new")):
            async def poll(inst=inst):
                while True:
                    polls[inst] = polls.get(inst, 0) + 1
                    await asyncio.sleep(0.005)
            ld.job("awbw", poll)
        await old.start()
        await asyncio.sleep(0.05)
        assert old.leading()
        await new.start()
        await asyncio.sleep(0.12)           # one renewal period
        assert old.state == "deposed"
        n_old = polls["old"]
        await asyncio.sleep(0.15)
        assert new.leading() and polls["old"] == n_old and polls.get("new", 0) > 0
        await new.stop()
        await old.stop()
    asyncio.run(run())


def test_local_store_compare_and_swap(tmp_path):
    s = appmod.LocalStore(tmp_path)
    assert s.read_gen("leader.json") == (None, 0)
    assert s.write_if("leader.json", "a", 0)
    assert not s.write_if("leader.json", "b", 0)     # it exists now
    text, g = s.read_gen("leader.json")
    assert text == "a"
    assert s.write_if("leader.json", "c", g)
    assert not s.write_if("leader.json", "d", g)     # stale generation
    assert s.read("leader.json") == "c"


def test_background_loops_are_leader_jobs(tmp_path):
    """Every polling loop is registered with the lease, and none runs before this instance leads."""
    async def run():
        a = appmod.make_app(store=appmod.LocalStore(tmp_path), background=False)
        await appmod.start_background(a)
        names = {n for n, _, _ in a["leader"].jobs}
        assert {"battleground", "awbw", "live", "season", "results", "recaps", "tournaments", "market"} <= names
        assert not a["leader"].tasks
        await a["http"].close()
    asyncio.run(run())


def test_deposed_relay_sends_viewers_away_and_refuses_writes(tmp_path):
    from aiohttp.test_utils import TestClient, TestServer

    async def run():
        a = appmod.make_app(store=appmod.LocalStore(tmp_path), background=False)
        async with TestClient(TestServer(a)) as c:
            ws = await c.ws_connect("/ws")
            for _ in range(4):
                await ws.receive()   # board, season, clock, awbw
            await a["leader"]._depose({"revision": "battle-lab-00999-z", "instance": "z"})
            msg = await ws.receive()
            assert json.loads(msg.data)["type"] == "reconnect"
            assert (await ws.receive()).type.name in ("CLOSE", "CLOSED")
            # A socket opened afterwards is sent away at once; so is a live game's.
            ws2 = await c.ws_connect("/ws")
            assert json.loads((await ws2.receive()).data)["type"] == "reconnect"
            ws3 = await c.ws_connect("/awbw-live/1770001")
            assert json.loads((await ws3.receive()).data)["type"] == "reconnect"
            assert not a["live"].games
            # Store writes and AWBW requests are refused.
            with pytest.raises(lease.Fenced):
                a["hub"].store.write("board.json", "{}")
            with pytest.raises(RuntimeError):
                await a["live"].pacer.run("awbw.amarriner.com", lambda: None)
            with pytest.raises(RuntimeError):
                await a["awbw"].pacer.run("awbw.amarriner.com", lambda: None)
            h = await (await c.get("/health")).json()
            assert h["leader"]["state"] == "deposed"
    asyncio.run(run())


def working(ld):
    return [t for t in list(ld.tasks.values()) + ld.ending if not t.done()]


def test_the_instance_with_the_traffic_takes_over_within_one_revision():
    """2026-12-25: Cloud Run started a second instance of the revision and sent it every request; the
    first kept the lease, so for half an hour the instance serving the site did no background work."""
    async def run():
        store, clock, polls = FakeStore(), Clock(), {}
        a, b = leader(store, 156, "a", clock, polls), leader(store, 156, "b", clock, polls)
        a.started = b.started = True
        await a.tick()
        a.saw_request()
        took = None
        for s in range(1, 200):   # a second at a time: every request goes to b
            clock.t += 1
            b.saw_request()
            if s % 15 == 0:
                await a.tick()
            if s % 3 == 0:
                await b.tick()
            await asyncio.sleep(0)
            assert not (working(a) and working(b)), s
            if b.leading():
                took = s
                break
        assert took and took <= 45
        assert a.state == "deposed" and not a.may_write()
        # Requests coming back to the old one, for good: it asks to be started afresh, once.
        calls = []
        a.on_stranded.append(lambda: calls.append(1))
        for _ in range(100):
            clock.t += 1
            a.saw_request()
        assert calls == [1]
        await b.stop()
    asyncio.run(run())


def test_no_takeover_while_the_holder_still_serves_or_nobody_does():
    async def run():
        store, clock, polls = FakeStore(), Clock(), {}
        a, b = leader(store, 156, "a", clock, polls), leader(store, 156, "b", clock, polls)
        a.started = b.started = True
        await a.tick()
        for s in range(1, 300):   # both get requests; then neither does
            clock.t += 1
            if s < 150:
                a.saw_request(); b.saw_request()
            if s % 15 == 0:
                await a.tick(); await b.tick()
        assert a.leading() and b.state == "follower" and b.may_write()
        await a.stop()
    asyncio.run(run())


def test_a_holder_whose_store_hangs_is_waited_out():
    """The old holder never sees that it lost the lease: the new one starts only after its lease would have
    ended, and the old one's own timer has stopped it by then."""
    async def run():
        store, clock, polls = FakeStore(), Clock(), {}
        for rev in (156, 157):   # the same revision (with the traffic), or a newer one
            store.d.clear(); store.gen.clear()
            a, b = leader(store, 156, "a", clock, polls), leader(store, rev, "b", clock, polls)
            a.started = b.started = True
            await a.tick()
            end = a.held_until
            b.served, b.serving_since = clock.t, clock.t - 100
            store.d[lease.NAME] = json.dumps({**json.loads(store.d[lease.NAME]), "served": clock.t - 100})
            await b.tick()
            assert json.loads(store.d[lease.NAME])["from"] == "a" and not b.leading()
            while not b.leading():
                clock.t += 1
                a._settle(clock())   # its timer (_watch); its ticks are stuck
                await asyncio.sleep(0)
                await b.tick()
                assert not (working(a) and working(b))
            assert end <= clock.t <= end + 1
            await b.stop()
    asyncio.run(run())


def test_a_third_instance_waits_for_the_first_even_when_the_second_never_started():
    async def run():
        store, clock, polls = FakeStore(), Clock(), {}
        a, b, c = (leader(store, r, i, clock, polls) for r, i in ((1, "a"), (2, "b"), (3, "c")))
        a.started = b.started = c.started = True
        await a.tick()
        end = a.held_until
        clock.t += 1
        await b.tick(); await c.tick(); await b.tick()   # b, still waiting for a, is deposed by c
        assert b.state == "deposed" and "stopped" not in json.loads(store.d[lease.NAME])
        while not c.leading():
            clock.t += 1
            a._settle(clock())
            await asyncio.sleep(0)
            await c.tick()
            assert not (working(a) and working(c))
        assert clock.t >= end
        await c.stop()
    asyncio.run(run())


def test_health_fails_when_the_serving_instance_does_not_lead(tmp_path):
    from aiohttp.test_utils import TestClient, TestServer

    async def run():
        a = appmod.make_app(store=appmod.LocalStore(tmp_path), background=False)
        async with TestClient(TestServer(a)) as c:
            assert (await c.get("/health")).status == 200
            ld = a["leader"]
            assert ld.served is None   # /health isn't traffic
            ld.state, ld.not_leading_since = "follower", ld.clock() - 100
            assert (await c.get("/health")).status == 200   # a deploy's hand-over
            ld.not_leading_since -= 30
            r = await c.get("/health")
            doc = await r.json()
            assert r.status == 503 and doc["ok"] is False and "lease" in doc["problem"]
            await c.get("/season.json")
            assert ld.served is not None
            ld.state = "leader"
    asyncio.run(run())


def test_an_answer_is_late_only_where_requests_still_come():
    """2026-12-31: minutes after a deploy Cloud Run sent every request to a new instance for a minute and a half while the
    first still played: a bot's answer went to the new one, and the first would have ended its turn."""
    async def run():
        clock = Clock()

        async def sleep(s):
            clock.t += s
        h = lease.Heard(clock, sleep)
        fut = asyncio.get_running_loop().create_future()
        assert await h.late(fut, clock.t - 1)               # no lease (a local run): late is late
        h.on, end = True, clock.t + 10
        for _ in range(11):
            clock.t += 1
            h.request()
        assert h.sure(end) and await h.late(fut, end)       # requests kept coming, the answer didn't
        end = clock.t + 10                                  # now they stop
        clock.t += 60
        assert not h.sure(end)
        h.request()                                         # back: the bot gets a moment to say it again
        assert not h.sure(end)
        for _ in range(6):
            clock.t += 1
            h.request()
        assert h.sure(end)
        end, t = clock.t + 10, clock.t
        assert await h.late(fut, end) and clock.t - t <= 10 + h.MOST_S + 1   # never without end

        async def answered(_):
            fut.set_result(1)
        h.sleep = answered
        assert await h.late(fut, clock.t) is False          # it came meanwhile
    asyncio.run(run())


def test_our_own_referees_calls_are_not_traffic(tmp_path):
    from aiohttp.test_utils import TestClient, TestServer

    async def run():
        app = appmod.make_app(store=appmod.make_store(str(tmp_path)), background=False)
        async with TestClient(TestServer(app)) as c:
            await c.post("/playtest/hosted/none", json={})
            assert app["leader"].served is None
            await c.get("/exhibition.json")
            assert app["leader"].served is not None
        assert app["playtest_runner"].heard is app["leader"].heard is app["playtest_runner"].api.heard
    asyncio.run(run())
