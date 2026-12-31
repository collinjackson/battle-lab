"""Practice games: unranked games between a bot that connects over the bot API and Battle Lab's own bots, for as long as its owner's
switch at /bots is on. Each bot's page (/bots/NAME) has its results against each of ours, version by version. No rating, no list.

Off unless PRACTICE=1. PRACTICE=trial: only the operator sees it and puts bots on it, hidden ones too, in its own files.

How a set is made, played, counted and let go is the ladder's (server/ladder.py, whose class this extends). What differs:
  - opponents are ours only (CONFIG), the one met longest ago first;
  - a game the bot left (offline, or turned off) is "unfinished": neither won nor lost. One that failed for a reason of ours isn't counted;
  - a playtest somebody asked for never waits for a practice game: one in its way stops at once and isn't counted (_make_way);
  - no ratings, seasons, or replays of old games to compare versions;
  - the ladder's part of Cloud Run's month (LADDER_USD) is shared out by the day, so that a few busy bots don't use it up in the first week.
The records are playtests with "ladder": {"practice": true, "who", ...} on them, so everything that sets the ladder's games apart from people's playtests holds.

Store: playtest/practice.json {"config", "bots": {BOT ID: ladder.row(), its versions with "against": {OURS + variant: [won, drawn, lost, unfinished]}}, "sets", "recent"}.
Routes: GET /playtest/api/practice/NAME.json (404 while it's off). Operator (bearer EXHIBITION_TOKEN): GET and POST /playtest/admin/practice, a partial config."""
import asyncio, calendar, hmac, os, time

from aiohttp import web

import ladder as L
import playtest as P

OPEN = os.environ.get("PRACTICE", "0")      # "1": open; "trial": only the operator sees it; else off
KEYS = ("on", "ours", "per_day", "sets", "max_days", "pool", "cos")     # ladder.CONFIG's that mean something here
CONFIG = {**{k: L.CONFIG[k] for k in KEYS}, "ours": [{"bot": b} for b in ("greedy", "commanderwars-normal", "jakeman", "commanderwars-counterpoint", "search")]}


def paced(spent, month_usd, now):
    """Whether the month's money lasts, spent evenly: today's share is there from midnight (UTC)."""
    t = time.gmtime(now)
    return spent < month_usd * t.tm_mday / calendar.monthrange(t.tm_year, t.tm_mon)[1]


class Practice(L.Ladder):
    def __init__(self, pt, registry, clock=time.time, log=print, rng=None, on=OPEN):
        super().__init__(pt, registry, clock=clock, rng=rng, on=on, log=lambda m: log(m.replace("ladder:", "practice:", 1)))
        self.dir = "playtest/practice-trial" if self.trial else "playtest/practice"
        self.doc["config"] = {**CONFIG, "quiet_every": 0}

    def load(self):
        super().load()
        self.doc["config"] = {**CONFIG, **{k: v for k, v in self.config.items() if k in KEYS}, "quiet_every": 0}

    def heard(self, *a):
        pass        # no version is compared with itself here

    def joined(self, b):
        return super().joined(b and {**b, "ladder": b.get("practice")})

    def told(self, bot):
        return {**super().told(bot), "on": bool((bot.get("practice") or {}).get("on"))}

    def free(self, b):
        return [w for w in self.ours() if w.removeprefix(L.OURS) in P.CLOUD_BOTS]

    def _record(self, *a, **more):
        rec = super()._record(*a, practice=True, **more)
        rec["by"]["login"] = "practice"
        return rec

    async def _turn(self):
        return self.pt.opened.is_set()      # no seasons

    async def _make_way(self):
        """Stops the sets that keep a playtest somebody asked for waiting: they hold its bot's places, or Cloud Run's."""
        pt = self.pt
        asked = [r for r in pt.recs.values() if r["status"] in ("queued", "running") and not P.background(r) and any(s["state"] == "pending" for s in r["slots"])]
        if not asked:
            return False
        short = {b for r in asked for o in P.outside_of(r) if not pt._outside_free(o) for b in self.bots.housemates(o)}
        full = pt.cloud.in_flight() >= P.CLOUD_MAX and any(pt.cloud.plays(r) for r in asked)
        for pid in list(self.doc["sets"]):
            rec = pt.recs.get(pid)
            if rec and any(s["state"] == "claimed" for s in rec["slots"]) and (full or short & set(P.outside_of(rec))):
                await pt.cancel(pid)
                self.log(f"practice: {pid} stopped: a requested playtest needs its place")
        return full

    async def _start(self):
        if await self._make_way() or self.pt.cloud.in_flight() + 2 > P.CLOUD_MAX:
            return
        if paced(self.pt.cloud.ladder_usd(), P.LADDER_USD, self.clock()):
            await super()._start()

    async def _rate(self, rec, s):
        """Counts one game: here only for the version the bot played it as."""
        now, who = int(self.clock()), self.seats(rec, s["n"])
        me = next(w for w in who if not L.ours(w))
        i, r, said, left = who.index(me), self.row(me), s.get("versions") or {}, s["state"] != "done"
        winner = None if left else int((s.get("stats") or {}).get("winner") or 0) or None
        self._version(r, said.get(me), now)
        v = self._current(r)
        x = v.setdefault("against", {}).setdefault(who[1 - i], [0, 0, 0, 0])
        x[3 if left else 1 if winner is None else 0 if winner == i + 1 else 2] += 1
        v["games"] += 1
        r["games"] += 1
        r["recent"] = [{"id": rec["id"], "n": s["n"], "map": rec["map"]["name"], "at": now, "day": (s.get("stats") or {}).get("day") or s.get("live_day"), "winner": winner, "left": left,
                        "seats": [{"who": w, "co": rec["cos"][k], "version": (said.get(w) or {}).get("label")} for k, w in enumerate(who)]}, *r["recent"]][:L.KEPT_RECENT]
        self.log(f"practice: {rec['id']} game {s['n']}: {[self.name(w) for w in who]}, " + ("the bot left" if left else f"winner {winner}"))

    def page(self, name):
        """One bot's page, or None."""
        b = self.bots.named(name)
        if not b or not self.seen(b):
            return None
        r = self.doc["bots"].get(b["id"]) or self.fresh(b["id"])
        said, versions = r["said"], list(r["versions"])
        if said and not any(v["label"] == said["label"] for v in versions):
            versions.append({**said, "games": 0})
        order = {w: i for i, w in enumerate(self.ours()[::-1])}
        results = lambda v: [{"name": self.name(w), **dict(zip(("won", "drawn", "lost", "unfinished"), x))} for w, x in sorted((v.get("against") or {}).items(), key=lambda x: order.get(x[0], 99))]
        # The one it plays as now, or last played as, comes first.
        now = said["label"] if said else r["changes"][-1]["label"] if r["changes"] else None
        return {"name": self.name(b["id"]), "author": b.get("owner"), "source": b.get("source"), "on": self.joined(b), "state": self.api.state(b["name"]), "games": r["games"],
                "versions": [{**{k: v[k] for k in ("label", "note", "at", "games")}, "against": results(v)} for v in sorted(versions, key=lambda v: (v["label"] != now, -v["at"]))],
                "recent": [{**{k: g[k] for k in ("id", "n", "map", "at", "day", "winner", "left")}, "seats": [{"name": self.name(x["who"]), "co": x["co"], "version": x["version"], "ours": L.ours(x["who"])} for x in g["seats"]]} for g in r["recent"]]}

    def mine(self, b):
        """For its owner's /bots."""
        if not self.public_on or b.get("module"):
            return None
        r = self.doc["bots"].get(b["id"]) or {}
        return {"on": bool((b.get("practice") or {}).get("on")), "today": self.today(b["id"]), "games": r.get("games", 0), "version": (r.get("said") or {}).get("label")}


def routes(app, practice, worker_token=None):
    def answer(doc, status=200):
        return web.json_response(doc, status=status, headers={"Cache-Control": "no-store"})

    def operator(r):
        return bool(worker_token) and hmac.compare_digest(r.headers.get("Authorization", "").encode(), f"Bearer {worker_token}".encode())

    async def one(r):
        d = None
        if practice.public_on or practice.on and operator(r):
            await practice.bots.all()
            d = practice.page(r.match_info["name"])
        return answer(d) if d else answer({"error": "no such bot"}, 404)

    async def admin(r):
        if not operator(r):
            return answer({"error": "unauthorized"}, 401)
        if r.method == "POST":
            if not practice.on:
                return answer({"error": "PRACTICE isn't set"}, 409)
            try:
                body = await r.json()
                if not isinstance(body, dict) or set(body) - set(KEYS):
                    raise ValueError("a JSON object of: " + ", ".join(KEYS))
                cfg = L.clean_config(body, practice.config, practice.pt.cos)
            except ValueError as e:
                return answer({"error": str(e)}, 400)
            async with practice.lock:
                practice.doc["config"] = cfg
                await practice._save()
        return answer({"open": practice.public_on, "trial": practice.trial, "config": {k: practice.config[k] for k in KEYS}, "sets": practice.doc["sets"], "usd": practice.pt.cloud.ladder_usd()})

    app.router.add_get("/playtest/api/practice/{name}.json", one)
    app.router.add_get("/playtest/admin/practice", admin)
    app.router.add_post("/playtest/admin/practice", admin)
