"""One relay does the background work: a lease in the store (leader.json).

Cloud Run keeps an instance of a deleted revision alive while a long request (a WebSocket) is
open, up to the request timeout. Without a lease, each of those instances keeps polling AWBW and
writing its stale state to the store. So every background job (the AWBW and Battleground feeds,
live following, tournaments, the market's saves, ...) runs only on the instance that holds the
lease, and an instance that sees a NEWER revision holding it is deposed: it stops every job,
refuses store writes and AWBW requests, and closes its WebSockets so viewers reconnect to the
current revision (and the old instance, with no requests left, goes away).

The lease is {"revision", "rev", "instance", "expires"}, written only with a generation
precondition (store.read_gen / store.write_if), so two instances can never both win a round:
  - the holder renews it every RENEW s, for TTL s;
  - a newer revision takes it at once, but starts its jobs only TAKEOVER_WAIT s later (by then the
    older holder has renewed, seen it and stopped);
  - an expired lease (a crashed holder) goes to whoever asks next, at once;
  - a holder that can't renew for TTL - 1.5 RENEW s stops its jobs before anyone else may take over.
Deposition is final: an older revision never takes the lease back.

With no K_REVISION (a local run), there is no lease: the one process always leads.
"""
import asyncio
import json
import re
import time
import uuid

NAME = "leader.json"
TTL, RENEW, TAKEOVER_WAIT = 60.0, 15.0, 20.0


def revision_number(rev):
    """Cloud Run's revision number from K_REVISION (battle-lab-00116-xyz -> 116), else 0."""
    m = re.search(r"-(\d+)-[a-z0-9]+$", rev or "")
    return int(m.group(1)) if m else 0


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
                 ttl=TTL, renew=RENEW, takeover_wait=TAKEOVER_WAIT, executor=True):
        self.store, self.revision = store, revision
        self.rev = revision_number(revision)
        self.instance = instance or uuid.uuid4().hex[:12]
        self.log, self.clock, self.sleep = log, clock, sleep
        self.ttl, self.renew, self.takeover_wait = ttl, renew, takeover_wait
        self.step_down = 1.5 * renew   # with no renewal for ttl - step_down s, stop leading (before anyone may take over)
        self.executor = executor
        self.enabled = bool(revision)
        self.state = "starting"      # starting | follower | leader | deposed (final)
        self.held_until = 0.0        # the expiry of our last successful write of the lease
        self.lead_at = 0.0           # when a takeover may start its jobs
        self.jobs = []               # (name, make, supervised)
        self.tasks = {}
        self.on_deposed = []         # callbacks (sync or async), run once
        self.task = None
        self.started = False

    # -- what the rest of the relay asks ------------------------------------------------------
    def may_write(self):
        return self.state != "deposed"

    def leading(self):
        return self.state == "leader"

    def job(self, name, make, supervised=True):
        """A background job: started while leading, cancelled otherwise. make() -> coroutine."""
        self.jobs.append((name, make, supervised))
        if self.started and self.leading():
            self._start_job(name, make, supervised)

    def doc(self):
        return {"state": self.state, "revision": self.revision, "instance": self.instance,
                "jobs": sorted(self.tasks)}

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
        self.tasks = {}

    async def start(self):
        """Begin: with no lease, lead at once; otherwise run the lease loop."""
        self.started = True
        if not self.enabled:
            self.state = "leader"
            self._start_jobs()
            return
        self.log(f"lease: {self.revision} instance {self.instance} asking for the lease")
        self.task = asyncio.ensure_future(self.run())

    async def stop(self):
        if self.task:
            self.task.cancel()
        self._stop_jobs()
        if self.enabled and self.state == "leader":
            # Let the next instance take over at once rather than wait out the TTL.
            try:
                await self._io(self._release)
            except Exception:
                pass

    # -- the lease ------------------------------------------------------------------------------
    async def _io(self, fn, *a):
        if not self.executor:
            return fn(*a)
        return await asyncio.get_running_loop().run_in_executor(None, fn, *a)

    def _release(self):
        doc, gen = self.store.read_gen(NAME)
        if doc and json.loads(doc).get("instance") == self.instance:
            self.store.write_if(NAME, json.dumps({**json.loads(doc), "expires": 0}), gen)

    def _mine(self, now):
        return json.dumps({"revision": self.revision, "rev": self.rev, "instance": self.instance,
                           "expires": now + self.ttl})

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
                wait = min(wait, max(0.5, self.lead_at - self.clock()))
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
        if cur and cur.get("instance") == self.instance:
            if await self._io(self.store.write_if, NAME, self._mine(now), gen):
                self.held_until = now + self.ttl
        elif cur and int(cur.get("rev") or 0) > self.rev:
            return await self._depose(cur)
        elif cur is None or not held or int(cur.get("rev") or 0) < self.rev:
            if await self._io(self.store.write_if, NAME, self._mine(now), gen):
                self.held_until = now + self.ttl
                # An older revision still holding it gets one renewal to see us and stop.
                self.lead_at = now + self.takeover_wait if held else now
                self.log(f"lease: taken from {cur.get('revision')} ({cur.get('instance')})" if held and cur
                         else "lease: taken", "" if not held else f"; leading in {self.takeover_wait:.0f} s")
        else:
            self.held_until = 0.0   # another instance of our revision (or an equal one) holds it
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
            self.log("lost lease, stopping background work")
            self._stop_jobs()
        elif not want and self.state == "starting":
            self.state = "follower"

    async def _depose(self, cur):
        was = self.state
        self.state = "deposed"
        self._stop_jobs()
        self.log(f"lost lease, stopping background work: {cur.get('revision')} ({cur.get('instance')}) holds it"
                 f"{' (was leading)' if was == 'leader' else ''}; store writes and AWBW requests refused")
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
