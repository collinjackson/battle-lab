"""One relay does the background work: a lease in the store (leader.json).

Cloud Run keeps an instance of a deleted revision alive while a long request (a WebSocket) is
open, up to the request timeout. Without a lease, each of those instances keeps polling AWBW and
writing its stale state to the store. So every background job (the AWBW and Battleground feeds,
live following, tournaments, the market's saves, ...) runs only on the instance that holds the
lease, and an instance that sees a NEWER revision holding it is deposed: it stops every job,
refuses store writes and AWBW requests, and closes its WebSockets so viewers reconnect to the
current revision (and the old instance, with no requests left, goes away).

Cloud Run also swaps instances within one revision: it starts a second one, sends it every request,
and leaves the first alive with no traffic. The one with the traffic must then do the work.

The lease is {"revision", "rev", "instance", "expires", "served"}, written only with a generation
precondition (store.read_gen / store.write_if), so two instances can never both win a round:
  - the holder renews it every RENEW s, for TTL s, with the time it last served a request ("served");
  - a newer revision takes it at once;
  - an instance of the same revision takes it once the holder has served nothing for QUIET s while
    this one has been serving for that long and still is;
  - an expired lease (a crashed holder) goes to whoever asks next, at once;
  - a holder that can't renew for TTL - 1.5 RENEW s stops its jobs before its lease expires, by a
    timer of its own (a store request that hangs can't delay it).
Whoever takes a lease that hasn't expired writes "from" (the old holder) and starts its jobs only
when the old holder has written "stopped" (its jobs have ended), or when the old holder's lease
would have expired, by when it has stopped by itself. So two instances never work at once.

Deposition is final: the old instance's state in memory is stale, so it never takes the lease back.
If requests do come back to an instance deposed by its own revision, it calls on_stranded (the relay
exits, and Cloud Run starts a fresh instance).

With no K_REVISION (a local run), there is no lease: the one process always leads.
"""
import asyncio
import json
import re
import time
import uuid

NAME = "leader.json"
TTL, RENEW, WAIT_POLL = 60.0, 15.0, 3.0   # WAIT_POLL: how often a new holder looks for "stopped"
QUIET = 20.0          # a holder without a request for this long, while we get them, has lost its traffic
FOLLOW = 5.0          # how often an instance that gets requests but doesn't lead looks at the lease
IO_TIMEOUT = 10.0     # one store request of the lease's
CLOSE_S = 5.0         # how long a deposed holder's on_closing may take: well inside its lease, which the new holder waits out
ALARM = 120.0         # /health fails when the instance answering hasn't led for this long


def revision_number(rev):
    """Cloud Run's revision number from K_REVISION (battle-lab-00116-xyz -> 116), else 0."""
    m = re.search(r"-(\d+)-[a-z0-9]+$", rev or "")
    return int(m.group(1)) if m else 0


class Heard:
    """When requests reached this instance. Cloud Run may move every request to a new instance while this one still plays games
    (within one revision too, minutes after a deploy), so an answer that is late here may have gone there."""
    GAP_S, MOST_S = 5.0, 100.0      # a silence longer than this may be such a move; the most a late answer is waited for because of one

    def __init__(self, clock=time.monotonic, sleep=asyncio.sleep):
        self.clock, self.sleep = clock, sleep
        self.on = False         # whether another instance can get our requests at all (Leader.enabled)
        self.last = clock()
        self.back = None        # when requests last came again after a silence

    def request(self):
        now = self.clock()
        if now - self.last > self.GAP_S:
            self.back = now
        self.last = now

    def sure(self, until):
        """Whether an answer sent by `until` would have come here: requests have come since then, and not just after a silence."""
        now = self.clock()
        return (not self.on or now > until + self.MOST_S
                or self.last > until and (self.back is None or now - self.back > self.GAP_S))

    async def late(self, fut, until):
        """fut hasn't ended by `until`: whether it is late, once that is sure. False: it has ended after all."""
        while not fut.done() and not self.sure(until):
            await self.sleep(0.25)
        return not fut.done()


class Fenced(RuntimeError):
    """A deposed instance tried to write the store or ask AWBW."""


class FencedStore:
    """The store, with writes refused once the instance is deposed (reads always go through)."""
    def __init__(self, store, may_write):
        self._store, self._may_write = store, may_write

    def __getattr__(self, name):
        return getattr(self._store, name)

    def _check(self, name):
        if not self._may_write():
            raise Fenced(f"store write refused (deposed): {name}")

    def write(self, name, text):
        self._check(name); return self._store.write(name, text)

    def write_bytes(self, name, data):
        self._check(name); return self._store.write_bytes(name, data)

    def delete(self, name):
        self._check(name); return self._store.delete(name)


class Leader:
    """The lease, and the background jobs that run only while this instance holds it."""
    def __init__(self, store, revision=None, instance=None, log=print, clock=time.time, sleep=asyncio.sleep,
                 ttl=TTL, renew=RENEW, wait_poll=WAIT_POLL, quiet=QUIET, executor=True):
        self.store, self.revision = store, revision
        self.rev = revision_number(revision)
        self.instance = instance or uuid.uuid4().hex[:12]
        self.log, self.clock, self.sleep = log, clock, sleep
        self.ttl, self.renew, self.wait_poll, self.quiet = ttl, renew, wait_poll, quiet
        self.step_down = 1.5 * renew   # with no renewal for ttl - step_down s, stop leading (before anyone may take over)
        self.executor = executor
        self.enabled = bool(revision)
        self.state = "starting"      # starting | follower | leader | deposed (final)
        self.held_until = 0.0        # the expiry of our last successful write of the lease
        self.lead_at = 0.0           # when a takeover may start its jobs
        self.waiting_for = None      # the old holder, until it has stopped or its lease is over
        self.born = self.not_leading_since = clock()
        self.heard = Heard()
        self.heard.on = self.enabled
        self.served = None           # when we last got a request
        self.serving_since = None    # ... and since when they have come without a gap of `quiet` s
        self.deposed_by = None
        self.jobs = []               # (name, make, supervised)
        self.tasks = {}
        self.ending = []             # cancelled jobs that may not have ended yet
        self.on_deposed = []         # callbacks (sync or async), run once
        self.on_closing = []         # async callbacks, run while store writes still go through: before we say we stopped
        self.on_stranded = []        # callbacks (sync), once: deposed by our own revision, yet still getting requests
        self.task = self.watch = None
        self.started = False

    # -- what the rest of the relay asks ------------------------------------------------------
    def may_write(self):
        return self.state != "deposed"

    def leading(self):
        return self.state == "leader"

    def saw_request(self):
        """A request reached this instance (every one but /health and its own)."""
        self.heard.request()
        now = self.clock()
        if self.served is None or now - self.served > self.quiet:
            self.serving_since = now
        self.served = now
        if self.state == "deposed" and self.on_stranded and self.deposed_by == self.rev and now - self.serving_since > self.quiet:
            cbs, self.on_stranded = self.on_stranded, []
            self.log("lease: deposed, but requests still come here: starting afresh")
            for cb in cbs:
                cb()

    def not_leading_s(self):
        """Seconds since this instance last led (0 while leading)."""
        return 0 if self.leading() else self.clock() - self.not_leading_since

    def job(self, name, make, supervised=True):
        """A background job: started while leading, cancelled otherwise. make() -> coroutine."""
        self.jobs.append((name, make, supervised))
        if self.started and self.leading():
            self._start_job(name, make, supervised)

    def doc(self):
        return {"state": self.state, "revision": self.revision, "instance": self.instance,
                "jobs": sorted(self.tasks), "not_leading_s": round(self.not_leading_s())}

    # -- jobs -----------------------------------------------------------------------------------
    def _start_job(self, name, make, supervised):
        t = self.tasks.get(name)
        if t and not t.done():
            return
        self.tasks[name] = asyncio.ensure_future(supervise(name, make, self.log) if supervised else make())

    def _start_jobs(self):
        for name, make, supervised in self.jobs:
            self._start_job(name, make, supervised)

    def _stop_jobs(self):
        for t in self.tasks.values():
            t.cancel()
        self.ending = [t for t in self.ending + list(self.tasks.values()) if not t.done()]
        self.tasks = {}

    async def _ended(self, timeout):
        """Wait for cancelled jobs to end; whether they all have."""
        if self.ending:
            _, left = await asyncio.wait(self.ending, timeout=timeout)
            if left:
                self.log(f"lease: {len(left)} job(s) still ending")
            return not left
        return True

    async def _closing(self):
        """Let writes under way end (CLOSE_S at most) before our writes are refused and the next holder reads the store."""
        for cb in self.on_closing:
            try:
                await asyncio.wait_for(cb(), CLOSE_S)
            except Exception as e:
                self.log("lease: closing failed:", type(e).__name__, e)

    async def start(self):
        """Begin: with no lease, lead at once; otherwise run the lease loop."""
        self.started = True
        if not self.enabled:
            self.state = "leader"
            self._start_jobs()
            return
        self.log(f"lease: {self.revision} instance {self.instance} asking for the lease")
        self.task = asyncio.ensure_future(self.run())
        self.watch = asyncio.ensure_future(self._watch())

    async def _watch(self):
        """Stop the jobs in time whatever the store does: a tick may be stuck in a request."""
        while self.state != "deposed":
            await asyncio.sleep(min(1.0, self.renew / 4))
            if self.state == "leader":
                self._settle(self.clock())

    async def stop(self):
        for t in (self.task, self.watch):
            if t:
                t.cancel()
        if self.state != "deposed":
            await self._closing()
        self._stop_jobs()
        if self.enabled and self.state == "leader" and await self._ended(5):
            # Let the next instance take over at once rather than wait out the TTL.
            try:
                await self._io(self._release)
            except Exception:
                pass

    # -- the lease ------------------------------------------------------------------------------
    async def _io(self, fn, *a):
        if not self.executor:
            return fn(*a)
        return await asyncio.wait_for(asyncio.get_running_loop().run_in_executor(None, fn, *a), IO_TIMEOUT)

    def _release(self):
        doc, gen = self.store.read_gen(NAME)
        if doc and json.loads(doc).get("instance") == self.instance:
            self.store.write_if(NAME, json.dumps({**json.loads(doc), "expires": 0}), gen)

    def _mine(self, now, **more):
        return json.dumps({"revision": self.revision, "rev": self.rev, "instance": self.instance,
                           "expires": now + self.ttl, "served": self.served or self.born, **more})

    def _has_traffic(self, cur, now):
        """Requests come to us and no longer to the holder (of our own revision)."""
        return (self.served is not None and now - self.served < self.quiet / 2 and now - self.serving_since > self.quiet
                and isinstance(cur.get("served"), (int, float)) and now - cur["served"] > self.quiet)

    def _say_stopped(self):
        """Tell the new holder that our jobs have ended."""
        for _ in range(5):   # it may be renewing at the same moment
            raw, gen = self.store.read_gen(NAME)
            cur = json.loads(raw) if raw else {}
            if cur.get("from") != self.instance or cur.get("stopped"):
                return
            if self.store.write_if(NAME, json.dumps({**cur, "stopped": True}), gen):
                return

    async def run(self):
        while self.state != "deposed":
            try:
                await self.tick()
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.log("lease: tick failed:", type(e).__name__, e)
                self._settle(self.clock())
            if self.state == "deposed":
                return
            wait = self.renew
            if self.lead_at > self.clock():
                wait = min(wait, self.wait_poll)
            elif self.state == "follower" and self.served is not None and self.clock() - self.served < self.quiet:
                wait = min(wait, FOLLOW)
            await self.sleep(wait)

    async def tick(self):
        """One round: read the lease, renew or take it if we may, then lead, follow or step aside."""
        if self.state == "deposed":
            return
        raw, gen = await self._io(self.store.read_gen, NAME)
        now = self.clock()
        try:
            cur = json.loads(raw) if raw else None
        except ValueError:
            cur = None
        if not isinstance(cur, dict):
            cur = None
        held = cur is not None and cur.get("expires", 0) > now
        newer = int((cur or {}).get("rev") or 0) - self.rev
        if cur and cur.get("instance") == self.instance:
            if cur.get("stopped") and self.waiting_for:
                self.lead_at, self.waiting_for = now, None
            more = {"from": self.waiting_for} if self.waiting_for and now < self.lead_at else {}
            if await self._io(self.store.write_if, NAME, self._mine(now, **more), gen):
                self.held_until = now + self.ttl
        elif cur and newer > 0:
            return await self._depose(cur)
        elif cur and held and cur.get("from") == self.instance:
            return await self._depose(cur)   # our own revision's new instance, which has the traffic
        elif not held or newer < 0 or self._has_traffic(cur, now):
            old = cur.get("instance") if held else None
            # Before the write: it may succeed even if we never hear back.
            self.lead_at, self.waiting_for = (cur["expires"], old) if held else (now, None)
            if await self._io(self.store.write_if, NAME, self._mine(now, **({"from": old} if held else {})), gen):
                self.held_until = now + self.ttl
                self.log(f"lease: taken from {cur.get('revision')} ({old})"
                         f"{', which has lost its traffic' if newer == 0 else ''}; leading when it has stopped" if held else "lease: taken")
        else:
            if self.held_until:   # it was ours and another instance has it now: its state is newer than ours
                return await self._depose(cur)
        self._settle(now)

    def _settle(self, now):
        """Lead only while our hold is fresh and any takeover wait is over."""
        want = self.held_until - self.step_down > now and now >= self.lead_at
        if want and self.state != "leader":
            self.state = "leader"
            self.log(f"lease: leading ({self.revision}, instance {self.instance}); starting background work")
            self._start_jobs()
        elif not want and self.state == "leader":
            self.state = "follower"
            self.not_leading_since = self.clock()
            self.log("lost lease, stopping background work")
            self._stop_jobs()
        elif not want and self.state == "starting":
            self.state = "follower"

    async def _depose(self, cur):
        await self._closing()
        was = self.state
        if was == "leader":
            self.not_leading_since = self.clock()
        self.state, self.deposed_by = "deposed", int(cur.get("rev") or 0)
        self.serving_since = self.served = None
        self._stop_jobs()
        self.log(f"lost lease, stopping background work: {cur.get('revision')} ({cur.get('instance')}) holds it"
                 f"{' (was leading)' if was == 'leader' else ''}; store writes and AWBW requests refused")
        # While we were still waiting for the holder before us, it may be working: then say nothing,
        # and whoever took the lease waits for our expiry, which is later than that holder's.
        clear = self.waiting_for is None or self.clock() >= self.lead_at
        if await self._ended(self.step_down) and clear:
            try:
                await self._io(self._say_stopped)
            except Exception as e:   # the new holder waits for our lease's end instead
                self.log("lease: could not say we stopped:", type(e).__name__, e)
        for cb in self.on_deposed:
            try:
                r = cb()
                if asyncio.iscoroutine(r):
                    await r
            except Exception as e:
                self.log("lease: on_deposed failed:", type(e).__name__, e)


async def supervise(name, make, log=print):
    """Run a background loop forever: if it ever raises, log it and start it again."""
    while True:
        try:
            await make()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log(f"{name}: crashed ({type(e).__name__}: {e}); restarting in 5 s")
        await asyncio.sleep(5)
