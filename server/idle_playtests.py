"""Idle playtests: map playtests the stream shows when it has nothing else to show (off by default).

When no user's playtest and no Arena set waits, the stream (the Arena runner) asks the relay for an
idle playtest's game ({"worker": "stream", "idle": true} in POST /playtest/work/claim) and plays it.
This module queues those: small playtest sets of an outside bot that agreed to map playtests (today
JuggerMaster_BOT, by Eurgg) against an in-house bot, on maps people already playtested in public or on
generated maps. They are playtests, never Arena games:
  - no "arena" on the record, so the Arena's rules for outside bots (playtest_bots.arena_ok) never apply
    and nothing here needs or sets an entry's "arena": true; the runner records nothing of them, so
    they never reach the Arena leaderboard or ratings;
  - the stream shows them labeled "Map playtest", with the map and the bots credited ("JuggerMaster_BOT
    by Eurgg"; a generated map: "Generated with awbw-map-generator by Eurgg"): the relay stamps every
    board of such a game (Playtests.stream_tag, app.Hub.set_exhibition) with exhibition.playtest;
  - the stream's market may follow them as any stream game, and the in-house model desks may bet, but
    API bets from anyone else are refused on every playtest game (market.py, Book.place);
  - no training, ever: each record has "no_train": true, as do its stored games (meta.no_train), its
    jobs and its stream boards (exhibition.playtest.no_train). Anything that gathers games for
    training must skip them. The relay keeps their stream boards under playtest-turns/, never
    arena-turns/ (which tools/fit_house.py, the House model's fit, and deploy/predict read), and
    fit_house skips any no_train board it still finds.

Priority (Playtests.claim): an idle claim gets idle playtests only, and only while no user's
playtest has a game waiting, the month's compute cap isn't reached (each game counts
playtest_bots.GAME_USD["idle"], as the Arena's sets do), and every outside seat's bot keeps
"reserve_at_once" games at once and "reserve_per_day" games of its day free for users. The runner
asks after a user's featured game and an Arena set, so these come last.

Lineups: "lineups", [A, B] pairs taken in turn: exactly one outside bot (a registry name; enabled, not
hidden, inside its own rules) and one in-house bot ("flakbot", "search", "learned", "greedy"). Two
outside bots meeting is not supported yet: "later" keeps such pairs (e.g. ["commanderwars",
"juggermaster"]) but nothing schedules them. TODO(two outside bots): needs the operator to lift
playtest_bots.NEVER_PAIRED for the pair, a claim path (_fits) and a runner that play two outside
seats (playtest_worker.OutsideProxy is one seat), and the strike log per seat.

Maps (Collin's rule): any map of a finished PUBLIC playtest a user asked for (its newest such
playtest gives the COs and rules when the lineup plays them, else standard ones), and generated maps
the operator sends (tools/idle_maps.py posts tools/mapgen_nightly.py's batches). A map shown in the
last "window_sets" idle sets or "window_hours" hours (or the Arena's last sets) isn't picked again;
public maps come first, generated ones fill the gaps. With every map inside the window, nothing is
queued.

Store: playtest/idle.json {"config", "recent": [{"key", "at"}], "n"}; generated maps:
playtest/gen/KEY.json {"key", "name", "credit", "map_info", "check", "added"} and playtest/gen/index.json [keys].

Operator routes (bearer EXHIBITION_TOKEN):
  GET  /playtest/admin/idle        {"config", "recent", "n", "queued", "candidates": [{"key", "source"}]}
  POST /playtest/admin/idle        a partial config (CONFIG's keys); "tick": true queues a set now if one is due
  POST /playtest/admin/idle/maps   {"maps": [{"key", "name", "map_info", "seed"?}]}: generated maps to keep
"""
import asyncio, json, random, re, secrets, time

from aiohttp import web

import playtest as P

PATH = "playtest/idle.json"
GEN_INDEX = "playtest/gen/index.json"
GEN_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,79}$")
GEN_URL = "https://github.com/npiriou/awbw-map-generator"
GEN_CREDIT = "Generated with awbw-map-generator by Eurgg"
EVERY_S = 60
CONFIG = {
    "on": False,
    "lineups": [["juggermaster", "flakbot"], ["juggermaster", "learned"]],
    "later": [["commanderwars", "juggermaster"]],   # two outside bots: kept, never scheduled (see TODO above)
    "cos": ["Andy", "Max", "Sami", "Jess", "Grit", "Drake", "Eagle", "Kindle", "Rachel", "Sonja", "Koal", "Adder"],
    "ahead": 1,            # idle sets waiting at most
    "games": 2,            # a mirrored pair
    "max_days": 20,
    "window_sets": 8,      # a map comes back only after this many idle sets on other maps
    "window_hours": 24,    # ... and this many hours
    "reserve_at_once": 1,  # each outside bot's games at once kept free for users' playtests
    "reserve_per_day": 10, # ... and games of its day
}
HOUSE = {"flakbot": {"house": P.FLAKBOT}, "search": {"house": P.FLAKBOT, "variant": "search"},
         "learned": {"house": P.FLAKBOT, "variant": "learned"}, "greedy": {"house": "greedy"}}
STANDARD = {"funds": 1000, "fog": False, "banned": list(P.DEFAULT_BANS), "lab_units": []}


def house_spec(name):
    """The lineup entry of an in-house name, else None."""
    h = HOUSE.get(name)
    if not h:
        return None
    if h["house"] == P.FLAKBOT and "variant" not in h:
        return {"house": P.FLAKBOT, "variant": P.FLAKBOT_VARIANT}
    return dict(h)


def clean_config(body, base, cos_all, bots=None):
    """base updated with body's keys, checked (ValueError with what's wrong)."""
    import playtest_bots
    c = dict(base)
    if not isinstance(body, dict):
        raise ValueError("a JSON object")
    if "on" in body:
        if not isinstance(body["on"], bool):
            raise ValueError("on: true or false")
        c["on"] = body["on"]
    for k in ("lineups", "later"):
        if k not in body:
            continue
        lu = body[k]
        if not (isinstance(lu, list) and (lu or k == "later") and all(isinstance(x, list) and len(x) == 2 and all(isinstance(b, str) for b in x) for x in lu)):
            raise ValueError(f"{k}: a list of [A, B] bot pairs")
        for a, b in lu:
            outs = [x for x in (a, b) if x not in HOUSE]
            if k == "lineups":
                if len(outs) != 1:
                    raise ValueError("lineups: one outside bot and one in-house bot a pair (two outside bots: \"later\")")
                e = bots.get(outs[0]) if bots else None
                if not e:
                    raise ValueError(f"lineups: {outs[0]} isn't a registered bot")
                if not playtest_bots.paired_ok((a, b)):
                    raise ValueError(f"lineups: {a} and {b} never play each other")
            elif len(outs) != 2 or a == b:
                raise ValueError("later: pairs of two different outside bots")
        c[k] = [list(x) for x in lu]
    if "cos" in body:
        cs = body["cos"]
        if not (isinstance(cs, list) and cs and all(x in cos_all for x in cs)):
            raise ValueError("cos: CO names from the playtest list")
        c["cos"] = list(cs)
    for k, lo, hi in (("ahead", 0, 4), ("games", 2, 8), ("max_days", 5, P.MAX_DAYS), ("window_sets", 0, 100),
                      ("window_hours", 0, 24 * 14), ("reserve_at_once", 0, 8), ("reserve_per_day", 0, 200)):
        if k in body:
            v = body[k]
            if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi or (k == "games" and v % 2):
                raise ValueError(f"{k}: a whole number from {lo} to {hi}" + (" (even)" if k == "games" else ""))
            c[k] = v
    return c


def public_source(rec):
    """Whether a playtest's map may be an idle playtest's: a user's (not the operator's, not the relay's
    own sets), public, finished."""
    return (rec.get("status") == "done" and not P.background(rec) and P.visibility_of(rec) == "public"
            and str((rec.get("by") or {}).get("twitch_id")) != "operator")


class Idle:
    def __init__(self, pt, registry=None, arena=None, clock=time.time, log=print, rng=None):
        self.pt, self.bots, self.arena, self.clock, self.log = pt, registry, arena, clock, log
        self.rng = rng or random.Random()
        self.doc = {"config": dict(CONFIG), "recent": [], "n": 0}
        self.lock = asyncio.Lock()
        self._apply()

    @property
    def config(self):
        return self.doc["config"]

    def _apply(self):
        self.pt.idle_reserve = {"at_once": self.config["reserve_at_once"], "per_day": self.config["reserve_per_day"]}

    def load(self):
        try:
            d = json.loads(self.pt.store.read(PATH) or "null")
        except ValueError:
            d = None
        if isinstance(d, dict):
            self.doc = {"config": {**CONFIG, **(d.get("config") or {})}, "recent": [x for x in d.get("recent") or [] if isinstance(x, dict)],
                        "n": int(d.get("n") or 0)}
        self._apply()

    def save(self):
        self.pt.store.write(PATH, json.dumps(self.doc))

    def queued(self):
        return [r for r in self.pt.recs.values() if r.get("idle") and r["status"] in ("queued", "running")
                and any(s["state"] == "pending" for s in r["slots"])]

    # maps ----------------------------------------------------------------
    def gen_keys(self):
        try:
            k = json.loads(self.pt.store.read(GEN_INDEX) or "[]")
        except ValueError:
            k = []
        return [x for x in k if isinstance(x, str) and GEN_KEY.match(x)]

    def gen_map(self, key):
        try:
            return json.loads(self.pt.store.read(f"playtest/gen/{key}.json") or "null")
        except ValueError:
            return None

    def add_gen(self, items):
        """Keeps generated maps ({"key", "name", "map_info", "seed"?}) that pass the map check. Blocking.
        (kept keys, [(key, why)] refused)."""
        keys, kept, bad = self.gen_keys(), [], []
        for it in items:
            key = str((it or {}).get("key") or "")
            m = (it or {}).get("map_info")
            if not GEN_KEY.match(key) or not isinstance(m, dict) or not m.get("Terrain Map"):
                bad.append((key, "a key and a map_info"))
                continue
            check = self.pt.map_check(m)
            why = P.policy(check) if check else "the map check failed"
            if why:
                bad.append((key, why))
                continue
            seed = it.get("seed") if isinstance(it.get("seed"), int) else None
            doc = {"key": key, "name": str(it.get("name") or m.get("Name") or f"Generated map {key}")[:80],
                   "credit": {"text": GEN_CREDIT, "url": GEN_URL, **({"seed": seed} if seed is not None else {})},
                   "map_info": m, "added": int(self.clock()),
                   "check": {"width": check["width"], "height": check["height"],
                             "armies": [{"code": a["code"], "country": a["country"]} for a in check["armies"]]}}
            self.pt.store.write(f"playtest/gen/{key}.json", json.dumps(doc))
            kept.append(key)
            if key not in keys:
                keys.append(key)
        self.pt.store.write(GEN_INDEX, json.dumps(keys))
        return kept, bad

    def candidates(self):
        """[{"key", "kind": "public" | "gen", "source", "cos", "rules", "map"}]: public playtests' maps (the
        newest playtest of each) then generated maps. Blocking (store reads)."""
        out = {}
        for x in sorted(self.pt.index.values(), key=lambda x: -x["created"]):
            mid = (x.get("map") or {}).get("id")
            if not mid or str(mid) in out or x.get("visibility") != "public" or x.get("twitch_id") == "operator" or x.get("status") != "done":
                continue
            rec = self.pt.get(x["id"])
            if not rec or not public_source(rec) or not self.pt.map_of(rec):
                continue
            out[str(mid)] = {"key": str(mid), "kind": "public", "source": rec["id"], "cos": rec.get("cos"), "rules": P.rules_of(rec),
                             "map": {k: v for k, v in rec["map"].items()}}
        for key in self.gen_keys():
            g = self.gen_map(key)
            if not g or not g.get("check"):
                continue
            ch = g["check"]
            out["gen:" + key] = {"key": "gen:" + key, "kind": "gen", "source": None, "cos": None, "rules": None,
                                 "map": {"id": None, "gen": key, "name": g["name"], "author": "awbw-map-generator", "credit": g["credit"],
                                         "width": ch["width"], "height": ch["height"], "armies": ch["armies"]}}
        return list(out.values())

    def recent_keys(self):
        """Map keys shown inside the window: the last window_sets idle sets, those of the last window_hours,
        and the Arena's last sets (AWBW ids)."""
        cfg, now = self.config, self.clock()
        rec = self.doc["recent"]
        keys = {x["key"] for x in (rec[-cfg["window_sets"]:] if cfg["window_sets"] else [])}
        keys |= {x["key"] for x in rec if now - x.get("at", 0) < cfg["window_hours"] * 3600}
        if self.arena:
            keys |= {str(x) for x in self.arena.doc.get("recent", [])[-3:]}
        return keys

    def unplayable(self):
        """Queued idle sets with no game played yet whose in-house bot the stream doesn't play."""
        sb = self.pt.stream_bots
        if sb is None:
            return []
        return [r for r in self.queued() if all(s["state"] == "pending" for s in r["slots"])
                and any(P.variant_of(x) not in sb for x in P.lineup_of(r) if "house" in x)]

    def recent_maps(self, sets):
        """The map keys of the last `sets` idle sets and of every idle set with games still to play (an
        AWBW map's key is its id as a string): what the Arena's scheduler keeps off its own sets."""
        keys = {x["key"] for x in (self.doc["recent"][-sets:] if sets > 0 else [])}
        keys |= {str(r["idle"].get("key")) for r in self.queued() if isinstance(r.get("idle"), dict)}
        return keys

    # the scheduler -------------------------------------------------------
    def _fits(self, pair, rules, size, cos):
        import playtest_bots
        if not playtest_bots.paired_ok(pair):
            return "these two bots never play each other"
        need = P.needs({"rules": rules})
        outs = [b for b in pair if b not in HOUSE]
        if len(outs) != 1:
            return "one outside bot and one in-house bot"
        for b in pair:
            if b in HOUSE:
                v = P.variant_of(house_spec(b))
                if self.pt.stream_bots is not None and v not in self.pt.stream_bots:
                    return f"the stream doesn't play {v}"
                if not need <= set(P.HOUSE_BOTS[v]["rules"]):
                    return f"{b} doesn't play {sorted(need)}"
            else:
                e = self.bots.get(b) if self.bots else None
                if not e or e.get("hidden"):
                    return f"{b} isn't registered"
                why = playtest_bots.refusal(e, rules, size, cos)
                if why:
                    return why
        return None

    def _plan(self):
        """(record, None) or (None, why not). Blocking."""
        cfg = self.config
        cands = self.candidates()
        if not cands:
            return None, "no maps"
        recent = self.recent_keys()
        fresh = [c for c in cands if c["key"] not in recent]
        if not fresh:
            return None, "every map was shown inside the window"
        pub = [c for c in fresh if c["kind"] == "public"]
        gen = [c for c in fresh if c["kind"] == "gen"]
        self.rng.shuffle(pub)
        self.rng.shuffle(gen)
        lus = cfg["lineups"]
        for c in pub + gen:   # public maps first, generated ones fill the gaps
            m = c["map"]
            cos = c["cos"] if c["cos"] else [self.rng.choice(cfg["cos"]), self.rng.choice(cfg["cos"])]
            size = (m["width"], m["height"])
            for j in range(len(lus)):
                pair = lus[(self.doc["n"] + j) % len(lus)]
                for rules in ([c["rules"]] if c["rules"] else []) + [STANDARD]:
                    if self._fits(pair, rules, size, cos) is None:
                        return self._record(c, pair, cos, rules), None
        return None, "no lineup fits the maps"

    def _record(self, c, pair, cos, rules):
        import playtest_bots
        cfg = self.config
        lineup = [house_spec(b) or {"outside": b} for b in pair]
        rec = {"id": secrets.token_hex(5), "created": int(self.clock()), "status": "queued", "games": cfg["games"], "cos": list(cos),
               "rules": {k: rules[k] for k in ("funds", "fog", "banned", "lab_units")}, "visibility": "unlisted", "featurable": False,
               "idle": {"source": c["source"], "gen": c["map"].get("gen"), "key": c["key"]}, "no_train": True,
               "max_days": cfg["max_days"], "map": dict(c["map"]), "by": {"twitch_id": "operator", "login": "idle"},
               "slots": [{"n": n, "state": "pending", "by": None, "at": None, "tries": 0, "seed": secrets.randbelow(2**31),
                          "bot_seed": secrets.randbelow(2**31)} for n in range(cfg["games"])],
               "feature": {"state": "off", "game": None}, "started": None, "finished": None, "error": None, "report": None,
               "lineup": lineup}
        outs = [x["outside"] for x in lineup if "outside" in x]
        rec["outside"] = playtest_bots.credit_of(self.bots.get(outs[0]))
        return rec

    async def tick(self, force=False):
        cfg = self.config
        if not cfg["on"] and not force:
            return None
        if self.pt.budget and not self.pt.budget.open():
            return None
        for r in self.unplayable():
            # 2026-12-23: set 6a58bdb54e (JuggerMaster_BOT vs the learned AI, which the stream doesn't
            # play) sat queued for hours, and with "ahead": 1 no other idle set was made.
            self.log(f"idle playtests: set {r['id']} cancelled: the stream doesn't play its bots")
            await self.pt.cancel(r["id"])
        if len(self.queued()) >= cfg["ahead"]:
            return None
        async with self.lock:
            loop = asyncio.get_running_loop()
            rec, why = await loop.run_in_executor(None, self._plan)
            if not rec:
                self.log(f"idle playtests: nothing to schedule ({why})")
                return None
            await self.pt.add(rec)
            self.doc["recent"] = (self.doc["recent"] + [{"key": rec["idle"]["key"], "at": rec["created"]}])[-200:]
            self.doc["n"] += 1
            await loop.run_in_executor(None, self.save)
        self.log(f"idle playtests: set {rec['id']} on {rec['map']['name']} ({rec['idle']['key']}), "
                 + " vs ".join(P.label_of(x) for x in rec["lineup"]) + f", {' vs '.join(rec['cos'])}")
        return rec

    async def loop(self, every=EVERY_S):
        while True:
            try:
                await self.tick()
            except Exception as e:
                self.log(f"idle playtests: {type(e).__name__}: {e}")
            await asyncio.sleep(every)

    def status(self):
        return {**self.doc, "queued": [r["id"] for r in self.queued()]}


def routes(app, idle, worker_token=None):
    import hmac

    def operator(r):
        got = r.headers.get("Authorization", "")
        return bool(worker_token) and hmac.compare_digest(got.encode(), f"Bearer {worker_token}".encode())

    async def get(r):
        if not operator(r):
            return web.json_response({"error": "unauthorized"}, status=401)
        cands = await asyncio.get_running_loop().run_in_executor(None, idle.candidates)
        return web.json_response({**idle.status(), "candidates": [{"key": c["key"], "source": c["source"]} for c in cands]})

    async def post(r):
        if not operator(r):
            return web.json_response({"error": "unauthorized"}, status=401)
        try:
            body = await r.json()
        except Exception:
            return web.json_response({"error": "a JSON object"}, status=400)
        try:
            cfg = clean_config({k: v for k, v in body.items() if k != "tick"}, idle.config, idle.pt.cos, idle.bots)
        except (ValueError, AttributeError) as e:
            return web.json_response({"error": str(e)}, status=400)
        idle.doc["config"] = cfg
        idle._apply()
        await asyncio.get_running_loop().run_in_executor(None, idle.save)
        idle.log(f"idle playtests: config {json.dumps({k: cfg[k] for k in ('on', 'lineups', 'ahead', 'window_sets', 'window_hours')})}")
        rec = await idle.tick(force=True) if body.get("tick") is True else None
        return web.json_response({"ok": True, **idle.status(), "scheduled": rec["id"] if rec else None})

    async def maps(r):
        if not operator(r):
            return web.json_response({"error": "unauthorized"}, status=401)
        try:
            body = await r.json()
        except Exception:
            return web.json_response({"error": "a JSON object"}, status=400)
        items = body.get("maps") if isinstance(body, dict) else None
        if not isinstance(items, list) or len(items) > 100:
            return web.json_response({"error": "maps: a list of at most 100 {key, name, map_info}"}, status=400)
        kept, bad = await asyncio.get_running_loop().run_in_executor(None, idle.add_gen, items)
        return web.json_response({"ok": True, "kept": kept, "refused": [{"key": k, "why": w} for k, w in bad]})

    app.router.add_get("/playtest/admin/idle", get)
    app.router.add_post("/playtest/admin/idle", post)
    app.router.add_post("/playtest/admin/idle/maps", maps)
