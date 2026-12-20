"""Tournament events for a chat bot (Com Tower), sent over HTTPS with a shared secret.

A tournament (server/tournament.py, /t/<slug>) changes as its games are set up and played. Every
LOOP_EVERY s this looks at each tournament whose definition says "announce": true and posts what's
new, one JSON event per request, to TOURNAMENT_EVENTS_URL with "Authorization: Bearer
<TOURNAMENT_EVENTS_SECRET>" (Secret Manager: battle-lab-tournament-events). Without both, nothing
is sent and nothing is recorded.

Events (each has v, id, type, slug, tournament, page, at):

  schedule        games: [{key, players, tier, map}]   when announcing starts, and again if
                  the schedule changes before it's locked (updated: true)
  game_ready      a game got its AWBW id: key, players, first (who took AWBW's first seat, when
                  known; null while either seat is open), tier, cos ({tier: [CO]}; empty lists when the
                  definition names no COs), tier_list, map, rules, awbw_id,
                  join_url, watch_url, and password (secret: for the two players' DMs only)
  game_finished   key, players, winner (or null and draw: true), days, replay_url, awbw_url
  standings       rows: [{rank, name, wins, losses, draws, left}], after each result
  final           rows, once every game is finished, drawn or cancelled

Ids are stable (slug, type, game, what changed), so the receiver can drop repeats: delivery is at
least once. Events wait in an outbox in the store (tournament-feed/<slug>.json, private like
tournament-secrets/) until the receiver answers 2xx, in order. When announcing starts on a
tournament already under way, games already finished are recorded as seen, not announced.

Passwords only ever go into the request body. Logs name the event's type, tournament and game.
"""
import asyncio, hashlib, json, os, time

LOOP_EVERY = 60          # s between looks
POST_TIMEOUT = 15        # s per delivery attempt
SITE = os.environ.get("TOURNAMENT_SITE", "https://battlelab.tv").rstrip("/")
TIER_ORDER = ["T0", "T1", "T2", "T3", "T4"]
DONE = ("finished", "draw", "cancelled")


def log(*a):
    print(time.strftime("%H:%M:%S"), "tournament-feed:", *a, flush=True)


def _h(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True).encode()).hexdigest()[:12]


def allowed_cos(tier, co_tiers):
    """COs a Tn game allows, by tier: {tier: [CO]} for tier n and every weaker one; T0 never. {} for an unknown tier."""
    if tier not in TIER_ORDER or tier == "T0":
        return {}
    return {t: list((co_tiers or {}).get(t) or []) for t in TIER_ORDER[TIER_ORDER.index(tier):]}


def _abs(url):
    if not url:
        return None
    return url if url.startswith("http") else SITE + url


def _map(m):
    m = m or {}
    return {"name": m.get("name") or (str(m["id"]) if m.get("id") else None), "url": m.get("url"), "id": m.get("id")}


def _rows(standings):
    return [{k: r.get(k, 0) for k in ("rank", "name", "wins", "losses", "draws", "left")} for r in standings or []]


def _result(g):
    """A finished game's result signature, or None while it's open."""
    if g.get("winner"):
        return f"w:{g['winner']}"
    if g.get("status") == "draw":
        return "draw"
    return None


class Feed:
    def __init__(self, store, tournaments, url=None, secret=None, post=None, clock=time.time):
        """post(url, headers, body) -> HTTP status (awaitable); default: aiohttp."""
        self.store, self.t, self.clock = store, tournaments, clock
        self.url = (url or "").strip() or None
        self.secret = (secret or "").strip() or None
        self.post = post or self._aiohttp_post
        self._http = None
        self.lock = asyncio.Lock()

    @property
    def configured(self):
        return bool(self.url and self.secret and self.url.startswith(("https://", "http://localhost", "http://127.0.0.1")))

    # Storage ---------------------------------------------------------------------------------
    def _name(self, slug):
        return f"tournament-feed/{slug}.json"

    def load(self, slug):
        try:
            t = self.store.read(self._name(slug))
            return json.loads(t) if t else None
        except Exception as e:
            log(slug, "state unreadable:", type(e).__name__)
            return None

    def save(self, slug, st):
        self.store.write(self._name(slug), json.dumps(st, indent=1, sort_keys=True))

    # What's new ------------------------------------------------------------------------------
    def _doc(self, slug):
        """The page's document, without counting as a page view (a view speeds up AWBW polling)."""
        viewed = getattr(self.t, "viewed", None)
        had = viewed.get(slug) if isinstance(viewed, dict) else None
        try:
            return self.t.doc(slug)
        finally:
            if isinstance(viewed, dict):
                if had is None:
                    viewed.pop(slug, None)
                else:
                    viewed[slug] = had

    def events_for(self, slug):
        """New events for one tournament (appended to its outbox and saved). [] unless announcing."""
        d = self.t.definition(slug)
        if not d or not d.get("announce"):
            return []
        doc = self._doc(slug)
        if not doc:
            return []
        st = self.load(slug)
        first_look = st is None
        st = st or {"games": {}, "outbox": []}
        base = {"v": 1, "slug": slug, "tournament": doc.get("name") or slug, "page": f"{SITE}/t/{slug}"}
        out = []

        def ev(kind, ident, **data):
            e = {**base, "id": f"{slug}:{kind}:{ident}", "type": kind, "at": int(self.clock()), **data}
            out.append(e)

        games = doc.get("games") or []
        sched = [{"key": g["key"], "players": list(g["players"]), "tier": g.get("tier"), "map": _map(g.get("map"))}
                 for g in games if g.get("status") != "cancelled"]
        sh = _h(sched)
        if st.get("schedule") != sh:
            ev("schedule", sh, games=sched, updated=bool(st.get("schedule")))
            st["schedule"] = sh

        pw = None
        changed_result = False
        for g in games:
            seen = st["games"].setdefault(g["key"], {})
            res = _result(g)
            if first_look and res:
                seen["ready"], seen["done"] = g.get("awbw"), res       # under way already: not announced
                continue
            # Not while AWBW says there's no such game (a mistyped id): its DMs would carry a dead link.
            if g.get("awbw") and seen.get("ready") != g["awbw"] and not res and g.get("status") not in ("cancelled", "not_found"):
                if pw is None:
                    pw = self.t.passwords(slug) if hasattr(self.t, "passwords") else {}
                gid = int(g["awbw"])
                ev("game_ready", f"{g['key']}:{gid}", key=g["key"], players=list(g["players"]), first=g.get("actual_first"),
                   tier=g.get("tier"), cos=allowed_cos(g.get("tier"), doc.get("co_tiers")),
                   tier_list=doc.get("tier_list") or "standard", map=_map(g.get("map")),
                   rules=doc.get("rules") or {}, awbw_id=gid, join_url=g.get("awbw_url"),
                   watch_url=_abs(g.get("replay_url")), password=pw.get(g["key"]))
                seen["ready"] = g["awbw"]
            if res and seen.get("done") != res:
                a, b = g["players"]
                w = g.get("winner")
                ev("game_finished", f"{g['key']}:{res}", key=g["key"], players=[a, b], winner=w,
                   loser=(b if w == a else a) if w else None, draw=res == "draw", days=g.get("days"),
                   tier=g.get("tier"), map=_map(g.get("map")), replay_url=_abs(g.get("replay_url")),
                   awbw_url=g.get("awbw_url"))
                seen["done"] = res
                changed_result = True
        if changed_result:
            rows = _rows(doc.get("standings"))
            ev("standings", _h(rows), rows=rows)
        live = [g for g in games if g.get("status") != "cancelled"]
        if live and all(g.get("status") in DONE or _result(g) for g in live) and not st.get("final"):
            if not first_look:
                ev("final", _h(_rows(doc.get("standings"))), rows=_rows(doc.get("standings")))
            st["final"] = True
        st["outbox"] = (st.get("outbox") or []) + out
        if out or first_look:
            self.save(slug, st)
        for e in out:
            log(slug, "queued", e["type"], e.get("key") or "")
        return out

    # Delivery --------------------------------------------------------------------------------
    async def _aiohttp_post(self, url, headers, body):
        import aiohttp
        if self._http is None or self._http.closed:
            self._http = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=POST_TIMEOUT))
        async with self._http.post(url, data=body, headers=headers) as r:
            await r.read()
            return r.status

    async def deliver(self, slug):
        """Send the outbox in order; stop at the first failure (kept for the next look). Returns sent."""
        loop = asyncio.get_running_loop()
        st = await loop.run_in_executor(None, self.load, slug)
        if not st or not st.get("outbox"):
            return 0
        sent = 0
        headers = {"Authorization": f"Bearer {self.secret}", "Content-Type": "application/json"}
        while st["outbox"]:
            e = st["outbox"][0]
            try:
                status = await self.post(self.url, headers, json.dumps(e))
            except Exception as ex:
                log(slug, "send failed", e["type"], e.get("key") or "", type(ex).__name__)
                break
            if 200 <= status < 300:
                st["outbox"].pop(0)
                sent += 1
                log(slug, "sent", e["type"], e.get("key") or "")
            elif 400 <= status < 500 and status not in (401, 403, 408, 429):
                st["outbox"].pop(0)        # the receiver refuses this one for good: don't block the rest
                log(slug, "refused", e["type"], e.get("key") or "", status)
            else:
                log(slug, "send failed", e["type"], e.get("key") or "", status)
                break
        await loop.run_in_executor(None, self.save, slug, st)
        return sent

    async def once(self):
        if not self.configured:
            return 0
        loop = asyncio.get_running_loop()
        n = 0
        for slug in await loop.run_in_executor(None, self.t.slugs):
            async with self.lock:
                try:
                    await loop.run_in_executor(None, self.events_for, slug)
                    n += await self.deliver(slug)
                except Exception as e:
                    log(slug, type(e).__name__, str(e)[:200])
        return n

    async def run(self):
        if not self.configured:
            log("off (TOURNAMENT_EVENTS_URL / TOURNAMENT_EVENTS_SECRET unset)")
            return
        log("on")
        while True:
            await self.once()
            await asyncio.sleep(LOOP_EVERY)

    async def close(self):
        if self._http is not None and not self._http.closed:
            await self._http.close()


def attach(app):
    """Start the feed with the app, when the app has tournaments (app["tournaments"])."""
    async def start(app):
        t = app.get("tournaments")
        if t is None:
            return
        f = Feed(app["hub"].store, t, url=os.environ.get("TOURNAMENT_EVENTS_URL"),
                 secret=os.environ.get("TOURNAMENT_EVENTS_SECRET"))
        app["tournament_feed"] = f
        if app.get("leader") is not None:
            # Events go out from the lease holder only (server/lease.py): never twice, never from a stale relay.
            if f.configured:
                app["leader"].job("tournament-feed", f.run)
            else:
                await f.run()   # logs that it's off and returns
        else:
            app["tournament_feed_task"] = asyncio.create_task(f.run())

    async def stop(app):
        task = app.get("tournament_feed_task")
        if task:
            task.cancel()
        f = app.get("tournament_feed")
        if f:
            await f.close()

    app.on_startup.append(start)
    app.on_cleanup.append(stop)
