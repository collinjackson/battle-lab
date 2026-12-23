"""The Arena's games from map playtests: a scheduler that queues bot vs bot playtests for the stream.

The Arena (Battle Lab's /exhibition page and the stream, with its market and leaderboard) shows one
bot vs bot game at a time, played by the Arena runner. The runner already plays a user's featured
playtest game between its own games (server/playtest.py, worker "stream"). This module gives it
the rest of its games the same way: it queues small playtests ("arena" sets) that only the stream
claims, so each becomes an Arena game, with the market and leaderboard every Arena game gets. Nothing
here makes a market: the market follows whatever game the Arena feed shows (server/market.py).

Which maps (and nothing else):
  - a map whose playtest its requester made public, the choice that says it "may be featured on the
    stream" (rec["featurable"]; records from before the flag: public visibility). The newest such
    playtest of a map gives its COs and rules (when the lineup's bots play them; else standard ones);
  - the Arena's own pool: AWBW map ids the operator lists ("pool"). Their map_info must already be
    in the store (awbw/maps/ID.json); the operator may send it ("maps") from a copy they keep. This
    module never fetches a map from AWBW.

Which bots: "lineups" ([A, B] pairs) of in-house variants (playtest.HOUSE_BOTS: search, greedy,
learned) and registered outside bots whose registry entry says "arena": true (playtest_bots.arena_ok;
false unless set; bots whose authors agreed to playtests only can never get it). Two different
outside bots never meet, and an outside bot never plays itself. A set is GAMES games, the seats
swapped every other game, so each bot plays both sides.

The queue: arena sets wait behind every user's playtest. Only the stream claims them (with
"arena": true in its claim), after any user's featured game; the VM worker, Cloud Run and the
relay's hosted runner never do, so a user's playtest never waits for one. They never count toward
the users' queue cap. Each game claimed adds playtest_bots.GAME_USD["arena"] to the month's compute
estimate, and none is queued or claimed once the month's cap is reached.

The switch: nothing is scheduled until the operator turns it on ({"on": true}). The runner has its
own switch for whether it asks for these games at all.

Store: playtest/arena.json {"config": {...}, "recent": [map ids], "n": sets scheduled}.

Operator routes (bearer EXHIBITION_TOKEN):
  GET  /playtest/admin/arena            {"config", "recent", "n", "queued": [ids], "candidates": [...]}
  POST /playtest/admin/arena            a partial config (CONFIG's keys), and "maps": {id: map_info}
                                        to keep for pool maps; "tick": true queues a set now if one is due
"""
import asyncio, json, random, secrets, time

from aiohttp import web

import playtest as P

PATH = "playtest/arena.json"
EVERY_S = 60
CONFIG = {
    "on": False,
    # [A, B] pairs, taken in turn, one per set; as the Arena's own rotation: search vs greedy twice for
    # every search mirror.
    "lineups": [["search", "greedy"], ["search", "greedy"], ["search", "search"]],
    "pool": [],          # AWBW map ids of the Arena's own maps
    "cos": ["Andy", "Max", "Sami", "Jess", "Grit", "Drake", "Eagle", "Kindle", "Rachel", "Sonja", "Koal", "Adder"],
    "ahead": 2,          # sets waiting at most (each GAMES games): enough to never leave the stream idle
    "games": 2,
    "max_days": 20,      # the Arena's 1v1 day limit
    "no_repeat": 3,      # a map comes back only after this many sets on other maps (when there are enough)
}
STANDARD = {"funds": 1000, "fog": False, "banned": list(P.DEFAULT_BANS), "lab_units": []}


def clean_config(body, base, cos_all, bots=None):
    """base updated with body's keys, checked (ValueError with what's wrong)."""
    c = dict(base)
    if not isinstance(body, dict):
        raise ValueError("a JSON object")
    if "on" in body:
        if not isinstance(body["on"], bool):
            raise ValueError("on: true or false")
        c["on"] = body["on"]
    if "lineups" in body:
        lu = body["lineups"]
        if not (isinstance(lu, list) and lu and all(isinstance(x, list) and len(x) == 2 and all(isinstance(b, str) for b in x) for x in lu)):
            raise ValueError("lineups: a list of [A, B] bot pairs")
        import playtest_bots
        for a, b in lu:
            if not playtest_bots.paired_ok((a, b)):
                raise ValueError(f"lineups: {a} and {b} never play each other")
            outs = [x for x in (a, b) if x not in P.HOUSE_BOTS]
            for o in outs:
                if not playtest_bots.arena_ok(bots.get(o) if bots else None):
                    raise ValueError(f"lineups: {o} isn't an in-house bot or a registered bot allowed in the Arena")
            if len(outs) == 2:
                raise ValueError("lineups: two outside bots can't meet (or one play itself)")
        c["lineups"] = [list(x) for x in lu]
    if "pool" in body:
        p = body["pool"]
        if not (isinstance(p, list) and all(isinstance(x, int) and not isinstance(x, bool) and 0 < x < 10**7 for x in p)):
            raise ValueError("pool: AWBW map ids")
        c["pool"] = sorted(set(p))
    if "cos" in body:
        cs = body["cos"]
        if not (isinstance(cs, list) and cs and all(x in cos_all for x in cs)):
            raise ValueError("cos: CO names from the playtest list")
        c["cos"] = list(cs)
    for k, lo, hi in (("ahead", 0, 6), ("games", 2, 8), ("max_days", 5, P.MAX_DAYS), ("no_repeat", 0, 20)):
        if k in body:
            v = body[k]
            if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi or (k == "games" and v % 2):
                raise ValueError(f"{k}: a whole number from {lo} to {hi}" + (" (even)" if k == "games" else ""))
            c[k] = v
    return c


def featurable(rec):
    """Whether a playtest's requester let its map be featured: public (the form's "may be featured on
    the stream"), a user's (not the operator's tests, not an Arena set), and finished."""
    return (rec.get("status") == "done" and not rec.get("arena") and rec.get("featurable", True) is not False
            and P.visibility_of(rec) == "public" and str((rec.get("by") or {}).get("twitch_id")) != "operator")


class Arena:
    def __init__(self, pt, registry=None, clock=time.time, log=print, rng=None):
        self.pt, self.bots, self.clock, self.log = pt, registry, clock, log
        self.rng = rng or random.Random()
        self.doc = {"config": dict(CONFIG), "recent": [], "n": 0}
        self.lock = asyncio.Lock()
        self.idle = None   # server/idle_playtests.Idle, whose sets' maps the Arena's avoid too (app wiring)

    @property
    def config(self):
        return self.doc["config"]

    def load(self):
        try:
            d = json.loads(self.pt.store.read(PATH) or "null")
        except ValueError:
            d = None
        if isinstance(d, dict):
            self.doc = {"config": {**CONFIG, **(d.get("config") or {})}, "recent": list(d.get("recent") or []), "n": int(d.get("n") or 0)}

    def save(self):
        self.pt.store.write(PATH, json.dumps(self.doc))

    def queued(self):
        """The Arena's sets with games still to play."""
        return [r for r in self.pt.recs.values() if r.get("arena") and r["status"] in ("queued", "running")
                and any(s["state"] == "pending" for s in r["slots"])]

    # maps ----------------------------------------------------------------
    def _map(self, mid):
        return self.pt.kept_map(mid)[0]

    def candidates(self):
        """[{"id", "source", "cos", "rules", "map"}]: the featurable maps (the newest playtest of each)
        and the pool's, those whose map_info the store has. Blocking (store reads)."""
        out = {}
        for x in sorted(self.pt.index.values(), key=lambda x: -x["created"]):
            mid = (x.get("map") or {}).get("id")
            if not mid or mid in out or x.get("visibility") != "public" or x.get("twitch_id") == "operator" or x.get("status") != "done":
                continue
            rec = self.pt.get(x["id"])
            if not rec or not featurable(rec):
                continue
            out[mid] = {"id": mid, "source": rec["id"], "cos": rec.get("cos"), "rules": P.rules_of(rec), "map": rec["map"]}
        for mid in self.config["pool"]:
            if mid not in out:
                out[mid] = {"id": mid, "source": None, "cos": None, "rules": None, "map": None}
        return [c for c in out.values() if self._map(c["id"])]

    def _map_entry(self, c):
        """The record's "map" (name, author, size, armies): the source playtest's, else from a map check."""
        if c["map"]:
            return c["map"]
        m, v = self.pt.kept_map(c["id"])
        check = self.pt.map_check(m)
        if P.policy(check):
            return None
        return {"id": c["id"], **({"v": v} if v else {}), "name": str(m.get("Name") or f"Map {c['id']}")[:80], "author": str(m.get("Author") or "")[:40] or None,
                "width": check["width"], "height": check["height"],
                "armies": [{"code": a["code"], "country": a["country"]} for a in check["armies"]]}

    # lineups -------------------------------------------------------------
    def _spec(self, name):
        if name in P.HOUSE_BOTS:
            return {"house": name}
        return {"outside": name}

    def _fits(self, pair, rules, size, cos):
        """Why this pair can't play these rules (a sentence), or None."""
        import playtest_bots
        if not playtest_bots.paired_ok(pair):
            return "these two bots never play each other"
        need = P.needs({"rules": rules})
        for b in pair:
            if b in P.HOUSE_BOTS:
                if not need <= set(P.HOUSE_BOTS[b]["rules"]):
                    return f"{b} doesn't play {sorted(need)}"
            else:
                e = self.bots.get(b) if self.bots else None
                if not playtest_bots.arena_ok(e):
                    return f"{b} isn't allowed in the Arena"
                why = playtest_bots.refusal(e, rules, size, cos)
                if why:
                    return why
        return None

    # the scheduler -------------------------------------------------------
    def _plan(self):
        """(record, None) for the next set, or (None, why not). Blocking (store reads, a map check)."""
        cfg = self.config
        cands = self.candidates()
        if not cands:
            return None, "no maps"
        keep = min(cfg["no_repeat"], len(cands) - 1)
        recent = set(self.doc["recent"][-keep:]) if keep > 0 else set()
        # The idle playtests' last sets show their maps on the same stream (2026-12-23: idle set
        # 4f6f5b729c then Arena set b431ba9464 both on Dawn of Thought, four games of it in 100 minutes).
        shown = self.idle.recent_maps(cfg["no_repeat"]) if self.idle else set()
        fresh = ([c for c in cands if c["id"] not in recent and str(c["id"]) not in shown]
                 or [c for c in cands if c["id"] not in recent] or cands)
        self.rng.shuffle(fresh)
        lus = cfg["lineups"]
        for c in fresh:
            m = self._map_entry(c)
            if not m:
                continue
            cos = c["cos"] if c["cos"] else [self.rng.choice(cfg["cos"]), self.rng.choice(cfg["cos"])]
            size = (m["width"], m["height"])
            for j in range(len(lus)):
                pair = lus[(self.doc["n"] + j) % len(lus)]
                # The requester's rules when the pair plays them, else standard ones.
                for rules in ([c["rules"]] if c["rules"] else []) + [STANDARD]:
                    if self._fits(pair, rules, size, cos) is None:
                        return self._record(c, m, pair, cos, rules), None
        return None, "no lineup fits the maps"

    def _record(self, c, m, pair, cos, rules):
        import playtest_bots
        cfg = self.config
        now = int(self.clock())
        lineup = [self._spec(b) for b in pair]
        rec = {"id": secrets.token_hex(5), "created": now, "status": "queued", "games": cfg["games"], "cos": list(cos),
               "rules": {k: rules[k] for k in ("funds", "fog", "banned", "lab_units")}, "visibility": "unlisted", "featurable": False,
               "arena": {"source": c["source"], "pool": c["id"] in cfg["pool"]}, "max_days": cfg["max_days"],
               "map": m, "by": {"twitch_id": "operator", "login": "arena"},
               "slots": [{"n": n, "state": "pending", "by": None, "at": None, "tries": 0, "seed": secrets.randbelow(2**31),
                          "bot_seed": secrets.randbelow(2**31)} for n in range(cfg["games"])],
               "feature": {"state": "off", "game": None}, "started": None, "finished": None, "error": None, "report": None,
               "lineup": lineup}
        outs = [x["outside"] for x in lineup if "outside" in x]
        if outs:
            rec["outside"] = playtest_bots.credit_of(self.bots.get(outs[0]))
        return rec

    async def tick(self, force=False):
        """Queue one set if the switch is on, fewer than "ahead" wait and the month's compute lasts.
        The new record, or None."""
        cfg = self.config
        if not cfg["on"] and not force:
            return None
        if self.pt.budget and not self.pt.budget.open():
            return None
        if len(self.queued()) >= cfg["ahead"]:
            return None
        async with self.lock:
            loop = asyncio.get_running_loop()
            rec, why = await loop.run_in_executor(None, self._plan)
            if not rec:
                self.log(f"arena: nothing to schedule ({why})")
                return None
            await self.pt.add(rec)
            self.doc["recent"] = (self.doc["recent"] + [rec["map"]["id"]])[-20:]
            self.doc["n"] += 1
            await loop.run_in_executor(None, self.save)
        self.log(f"arena: set {rec['id']} on {rec['map']['name']} ({rec['map']['id']}"
                 + (f", playtest {rec['arena']['source']}" if rec["arena"]["source"] else ", pool") + "), "
                 + " vs ".join(P.label_of(x) for x in rec["lineup"]) + f", {' vs '.join(rec['cos'])}")
        return rec

    async def loop(self, every=EVERY_S):
        while True:
            try:
                await self.tick()
            except Exception as e:
                self.log(f"arena: {type(e).__name__}: {e}")
            await asyncio.sleep(every)

    def status(self):
        return {**self.doc, "queued": [r["id"] for r in self.queued()]}


def routes(app, arena, worker_token=None):
    import hmac

    def operator(r):
        got = r.headers.get("Authorization", "")
        return bool(worker_token) and hmac.compare_digest(got.encode(), f"Bearer {worker_token}".encode())

    async def get(r):
        if not operator(r):
            return web.json_response({"error": "unauthorized"}, status=401)
        cands = await asyncio.get_running_loop().run_in_executor(None, arena.candidates)
        return web.json_response({**arena.status(), "candidates": [{"id": c["id"], "source": c["source"]} for c in cands]})

    async def post(r):
        if not operator(r):
            return web.json_response({"error": "unauthorized"}, status=401)
        try:
            body = await r.json()
        except Exception:
            return web.json_response({"error": "a JSON object"}, status=400)
        try:
            cfg = clean_config({k: v for k, v in body.items() if k not in ("maps", "tick")}, arena.config, arena.pt.cos, arena.bots)
        except (ValueError, AttributeError) as e:
            return web.json_response({"error": str(e)}, status=400)
        maps = body.get("maps") or {}
        if not isinstance(maps, dict) or not all(str(k).isdigit() and isinstance(v, dict) and v.get("Terrain Map") for k, v in maps.items()):
            return web.json_response({"error": "maps: {AWBW map id: its map_info}"}, status=400)
        loop = asyncio.get_running_loop()
        for k, v in maps.items():
            if not arena.pt.store.read(f"awbw/maps/{int(k)}.json"):   # never replaces a kept copy
                await loop.run_in_executor(None, arena.pt.store.write, f"awbw/maps/{int(k)}.json", json.dumps(v))
        arena.doc["config"] = cfg
        await loop.run_in_executor(None, arena.save)
        arena.log(f"arena: config {json.dumps({k: cfg[k] for k in ('on', 'lineups', 'pool', 'ahead')})}")
        rec = await arena.tick(force=True) if body.get("tick") is True else None
        return web.json_response({"ok": True, **arena.status(), "scheduled": rec["id"] if rec else None})

    app.router.add_get("/playtest/admin/arena", get)
    app.router.add_post("/playtest/admin/arena", post)
