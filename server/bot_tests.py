"""The connection test of a bot API bot (docs/bot-api.md, "Test your bot"): three short games against libaw's greedy bot, from
one busy position in the middle of a game. The second repeats the first with the same seeds; the third changes only botSeed.
What comes out: whether the bot connects and plays legal moves in time, and what it does with its seed.

Private to the bot's owner. A test is no playtest: it isn't listed, counted or kept in any result, and only the last one's
report stays (store playtest/bot-tests/BOT_ID.json, with the day's count).
  Owner: "Test connection" at /bots (server/my_bots.py, "do": "test"). With the bot's key: POST and GET PREFIX/test (bot_api.py).
"""
import asyncio, hashlib, json, os, secrets, tempfile, time

import bot_api

A_DAY, AT_ONCE = 10, 2          # tests of one bot in a UTC day; tests running at once, everyone's
DAY, DAYS = 10, 3               # the position's day, and the days played from it
COS = ("Andy", "Max", "Sami")   # the choice in the first game's CO step; the other games have the CO picked there
GAME_S = 15 * 60                # the most one game may take
LATE = 2                        # answers that never came: the test stops
KEPT = 8                        # different refusals reported

ARMIES = [{"code": "os", "country": "Orange Star"}, {"code": "bm", "country": "Blue Moon"}]
TILES = {".": 1, "^": 2, "f": 3, "=": 15, "c": 34, "C": 38, "B": 39, "A": 40, "H": 42, "d": 43, "b": 44, "a": 45, "h": 47}
# Made up for this test. Capitals: the bot's (Orange Star); d, b, a and h: the other side's.
FIELD = ("H.f.=.^.f.d",
         ".B=.=f..=..",
         "C.^.c...f.a",
         "=====.=====",
         "A.f...c.^.d",
         "..=..f=.=b.",
         "C.f.^.=.f.h")
# (unit, x, y, HP)
ARMY = {"os": (("Infantry", 4, 2, 10), ("Infantry", 3, 1, 7), ("Mech", 3, 4, 10), ("Tank", 4, 3, 8), ("Tank", 3, 5, 10), ("Artillery", 2, 3, 9),
               ("Recon", 5, 1, 6), ("Anti-Air", 2, 2, 10), ("B-Copter", 4, 5, 7)),
        "bm": (("Infantry", 6, 4, 10), ("Infantry", 7, 5, 6), ("Mech", 7, 2, 9), ("Tank", 6, 3, 10), ("Tank", 7, 1, 7), ("Artillery", 8, 3, 10),
               ("Recon", 5, 5, 5), ("Anti-Air", 8, 4, 8), ("B-Copter", 6, 1, 9))}
FUNDS = 9000

WHY = {"BOT_VERSION_CONFLICT": "The position had changed.", "BOT_OPTION_EXPIRED": "The option was from an earlier position, or never offered.",
       "BOT_NOT_YOUR_TURN": "It wasn't its turn.", "BOT_LEASE_EXPIRED": "It had no lease.", "BOT_WORKER_BUSY": "Another copy of the bot had the lease.",
       "BOT_IDEMPOTENCY_CONFLICT": "The submissionId was used for another decision.", "BOT_BAD_REQUEST": "A field was missing, unknown or misshapen.",
       "BOT_BAD_VERSION": "expectedVersion must be a whole number.", "BOT_BAD_TOOL_ARGUMENTS": "The args name an unknown unit, property or tile.",
       "BOT_UNIT_NOT_OWNED": "The unit is the other side's.", "BOT_ACTION_REJECTED": "A bot can't resign.", "BOT_PAUSED": "The game was paused.",
       "BOT_RATE_LIMITED": "Too many requests in a minute."}
PLAIN = ("BOT_SUBMISSION_BUSY", "BOT_GAME_NOT_ACTIVE")     # answers any correct bot gets now and then


class CantTest(Exception):
    def __init__(self, status, code, why):
        super().__init__(why)
        self.status, self.code = status, code


def position(terrain, units, co_table, co="Andy"):
    """The turn file the test starts from; co: the bot's."""
    import playtest_bots
    ids = {k: v["id"] for k, v in units.items()}
    grid = [[TILES[row[x]] for row in FIELD] for x in range(len(FIELD[0]))]
    placed = [(code, *u) for code, us in ARMY.items() for u in us]
    m = {"Terrain Map": grid, "Predeployed Units": [{"Country Code": code, "Unit ID": ids[kind], "Unit X": x, "Unit Y": y, "Unit HP": hp} for code, kind, x, y, hp in placed]}
    t = playtest_bots.start_turn(m, ARMIES, [co, "Andy"], 1000, terrain, units, co_table)
    gs = t["gameState"]
    t["day"] = DAY
    for p in gs["players"]:
        p["players_funds"], p["players_co_power"] = FUNDS, p["players_co_max_spower"] if p["players_id"] == 1 else 0
    for p in t["players"]:
        p["funds"] = FUNDS
    for u in gs["units"]:
        u["units_fuel"] = max(20, u["units_fuel"] // 2)
    for b in bot_api.cells(gs["buildings"]):
        if (b["buildings_x"], b["buildings_y"]) in ((4, 2), (6, 4)):    # both neutral cities, each half captured
            b["buildings_capture"] = 10
    return t


def told(action, state, terrain):
    """An action as the bot API words it: "ATTACK tank_4 to (5, 3), target recon_16"."""
    if action["type"] == "end_turn":
        return "END_TURN"
    acts = bot_api.actions_of(action, bot_api.Names(state, terrain))
    if acts[0]["type"] == "BUILD":
        return f"BUILD {acts[0]['unitType']} at {acts[0]['propertyId']}"
    if acts[0]["type"] == "ACTIVATE_POWER":
        return f"ACTIVATE_POWER {acts[0]['power']}"
    path, last = acts[0].get("path") or [], acts[-1]
    aim = last.get("targetId") or last.get("transportId")
    return f"{' + '.join(a['type'] for a in acts)} {acts[0].get('unitId')}" + (f" to ({path[-1]['x']}, {path[-1]['y']})" if len(path) > 1 else "") + (f", target {aim}" if aim else "")


class Play:
    """One of the test's games: every decision asked of the bot, in order."""

    def __init__(self, seed):
        self.seed, self.at, self.over, self.moves, self.late = seed, time.time(), None, [], 0
        self.proc = None

    def slot(self):
        """As BotApi._check reads a playtest's slot."""
        if self.over is None:
            return {"state": "claimed", "at": self.at}
        return {"state": "done", "stats": self.over} if self.over else {"state": "cancelled"}


def differ(a, b):
    """The first decision where two games part: None (they are the same), (index, "move") for another choice in the same position,
    or (index, "late") when nothing can be said, because an answer was late or the position isn't the same."""
    for i, (x, y) in enumerate(zip(a.moves, b.moves)):
        if x["position"] != y["position"] or None in (x["did"], y["did"]):
            return i, "late"
        if x["choice"] != y["choice"]:
            return i, "move"
    return None if len(a.moves) == len(b.moves) else (min(len(a.moves), len(b.moves)), "late")


def seed_report(plays):
    """What the three games say about the bot's seed. One short test: it shows what happened, and proves nothing more."""
    if len(plays) < 3:
        return {"result": "unknown"}
    again, other = differ(plays[0], plays[1]), differ(plays[0], plays[2])
    if again and again[1] == "move":
        x, y = plays[0].moves[again[0]], plays[1].moves[again[0]]
        return {"result": "changes", "day": x["day"], "moves": [x["did"], y["did"]]}
    if again or other and other[1] == "late":
        return {"result": "unknown"}
    return {"result": "uses" if other else "same"}


class Test:
    def __init__(self, entry, bot_id):
        self.entry, self.bot_id, self.at = entry, bot_id, int(time.time())
        self.plays, self.refusals, self.stopped = [], {}, None
        self.play = None
        self.co, self.steps = None, False       # what its first game's CO step came to, and whether it took part in one

    def refused(self, day, what, code):
        if code in PLAIN:
            return
        k = (what, code)
        if k in self.refusals or len(self.refusals) < KEPT:
            self.refusals.setdefault(k, {"day": day, "did": what, "code": code, "why": WHY.get(code, ""), "times": 0})["times"] += 1

    def report(self, state="running", why=None):
        moves = [m for p in self.plays for m in p.moves]
        done = [m for m in moves if m["did"] is not None]
        turns = {}
        for i, p in enumerate(self.plays):
            for m in p.moves:
                turns[(i, m["day"])] = turns.get((i, m["day"]), 0) + m["s"]
        kinds = sorted({k for m in done for k in m["kinds"]} - {"END_TURN", "MOVE", "WAIT"})
        out = {"at": self.at, "state": state, "game": len(self.plays), "games": 3, **({"why": why} if why else {}),
               "actions": len(done), "moves": sum(m["did"] != "END_TURN" for m in done), "kinds": kinds,
               "refused": list(self.refusals.values()), "late": sum(p.late for p in self.plays),
               "slowest": {"action": round(max((m["s"] for m in moves), default=0), 1), "actionLimit": bot_api.WORKER_ACTION_S,
                           "turn": round(max(turns.values(), default=0), 1), "turnLimit": bot_api.TURN_S}}
        if self.co:
            out["co"] = {"picked": self.co, "steps": self.steps}
        return {**out, "seed": seed_report(self.plays)} if state == "done" else out


class BotTests:
    def __init__(self, runner, store, clock=time.time, log=print):
        self.runner, self.store, self.clock, self.log = runner, store, clock, log
        self.running = {}       # bot name -> Test
        self.keys = {}          # a game's url key -> (Test, Play)
        self.kept = {}          # bot id -> {"day", "n", "last"}
        self.tasks = set()

    def busy(self, names):
        """Whether one of these bots is being tested: its account's place for a game is taken."""
        return any(n in self.running for n in names)

    # ---------- what is kept ----------
    def _read(self, bot_id):
        try:
            d = json.loads(self.store.read(f"playtest/bot-tests/{bot_id}.json") or "null")
        except ValueError:
            d = None
        return d if isinstance(d, dict) else {}

    async def _kept(self, bot_id):
        if bot_id not in self.kept:
            got = await asyncio.get_running_loop().run_in_executor(None, self._read, bot_id)
            self.kept.setdefault(bot_id, got)
        return self.kept[bot_id]

    async def _keep(self, bot_id):
        await asyncio.get_running_loop().run_in_executor(None, self.store.write, f"playtest/bot-tests/{bot_id}.json", json.dumps(self.kept[bot_id]))

    async def shown(self, bot):
        """The bot's running test, else its last one, else None."""
        t = self.running.get(bot["name"])
        return t.report() if t else (await self._kept(bot["id"])).get("last")

    # ---------- a test ----------
    async def start(self, bot):
        """Starts a test of this record's bot (api_bots), or says why not (CantTest)."""
        name, pt, api, today = bot["name"], self.runner.pt, self.runner.api, time.strftime("%Y-%m-%d", time.gmtime(self.clock()))
        await api._tables()
        kept = await self._kept(bot["id"])
        async with pt.lock:     # with a playtest's claims: the bot gets one or the other
            entry = self.runner.reg.get(name)
            if not pt.opened.is_set():
                raise CantTest(503, "BOT_INTERNAL_ERROR", "Battle Lab is restarting. Try again in a minute.")
            if not entry or not entry.get("enabled") or entry.get("mode") != "session":
                raise CantTest(409, "BOT_TEST_BUSY", f"{bot.get('label') or name} is turned off.")
            if not api.online(name):
                raise CantTest(409, "BOT_TEST_BUSY", f"{bot.get('label') or name} is offline. Start it, then test it.")
            mates = self.runner.api_bots.housemates(name)
            if self.busy(mates):
                raise CantTest(409, "BOT_TEST_BUSY", "A test is running already.")
            if pt.unfinished(name) or any(pt.playing(n) for n in mates):
                raise CantTest(409, "BOT_TEST_BUSY", "Your bot has a game. Test it when that's over.")
            if len(self.running) >= AT_ONCE:
                raise CantTest(503, "BOT_INTERNAL_ERROR", "Other bots are being tested. Try again in a few minutes.")
            if kept.get("day") == today and kept.get("n", 0) >= A_DAY:
                raise CantTest(429, "BOT_TEST_LIMIT", f"You can test a bot {A_DAY} times a day. Try again after 00:00 UTC.")
            t = self.running[name] = Test(entry, bot["id"])
            kept.update(day=today, n=(kept.get("n", 0) if kept.get("day") == today else 0) + 1)
        task = asyncio.ensure_future(self._run(name, t))
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return t.report()

    async def _run(self, name, t):
        state, why = "done", None
        try:
            await self._keep(t.bot_id)
            first, other = secrets.token_hex(8), secrets.token_hex(8)
            luck = secrets.randbelow(2 ** 63)       # the same dice in all three
            for seed in (first, first, other):
                await self._game(t, Play(seed), luck)
                if t.stopped:
                    break
        except Exception as e:
            self.log(f"bot test: {type(e).__name__}: {str(e)[:200]}")
            t.stopped = t.stopped or "The test failed on our side. Run it again."
        finally:
            if t.stopped:
                state, why = "stopped", t.stopped
            self.kept[t.bot_id]["last"] = t.report(state, why)
            self.running.pop(name, None)
            try:
                await self._keep(t.bot_id)
            except Exception as e:
                self.log(f"bot test: report: {type(e).__name__}: {str(e)[:120]}")

    async def _game(self, t, p, luck):
        r = self.runner
        t.plays.append(p)
        key = secrets.token_urlsafe(18)
        self.keys[key] = (t, p)
        fd, start = tempfile.mkstemp(prefix="bot-test-", suffix=".json")
        try:
            only = t.entry["rules"]["cos"]
            offer = [t.co] if t.co else [c for c in COS if only is None or c in only] or only[:1]
            begin = lambda cos: position(r.terrain, r.units, r.co_table, cos[1])
            t.co = (await r.api.setup({1: (t.entry, self.ctx(t, p), offer)}, {2: "Andy"}, begin, stop=lambda: bool(t.stopped)))[1]
            if t.stopped:
                return
            with os.fdopen(fd, "w") as f:
                json.dump(begin({1: t.co}), f)
            env = {**{k: v for k, v in os.environ.items() if not k.startswith("MATCH_")}, "MATCH_POWERS": "1", "MATCH_DIVES": "1", "MATCH_SEAMS": "1", "MATCH_BANS": ",".join(bot_api.BANS),
                   "MATCH_LAB_UNITS": "", "MATCH_ILLEGAL_WAITS": "1", "MATCH_HTTP_TIMEOUT": str(int(r.api.turn_s + 10)), "MATCH_SECRET": str(luck)}
            p.proc = await asyncio.create_subprocess_exec("nice", "-n", "10", r.bin, "--match", start, f"http://127.0.0.1:{r.port}/playtest/hosted/{key}#bot", "greedy", "1",
                                                          str(DAY + DAYS - 1), "1", stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, env=env)
            if t.stopped:       # meanwhile
                p.proc.kill()
            try:
                out, err = await asyncio.wait_for(p.proc.communicate(), GAME_S)
            except asyncio.TimeoutError:
                t.stopped = "A game took more than 15 minutes."
                return
            if t.stopped:
                return
            if p.proc.returncode:
                raise RuntimeError(f"referee exit {p.proc.returncode}: {err.decode(errors='replace')[-200:]}")
            lines = [json.loads(x) for x in out.decode().splitlines() if x.strip().startswith("{")]
            end = lines[-1] if lines else {}
            won = {"bot": 1, "greedy": 2}.get(end.get("winner"))
            p.over = {"winner": won, "reason": "" if won else "day limit", "day": end.get("days")}
        finally:
            if p.proc and p.proc.returncode is None:
                p.proc.kill()
            p.over = p.over or {}
            self.keys.pop(key, None)
            os.unlink(start)
            for s in list(r.api.seats.values()):
                if s.ctx.get("play") is p:
                    r.api._check(s)

    def ctx(self, t, p):
        api = self.runner.api
        return {"pid": f"test{t.at:x}", "n": len(t.plays) - 1, "at": p.at, "play": p, "test": t, "seeds": {1: p.seed, 2: p.seed}, "funds": 1000, "max_days": DAY + DAYS - 1,
                "lab_units": [], "deletes": False, "turn_s": api.turn_s, "action_s": api.worker_action_s}

    async def act(self, key, body):
        """The referee's request for the tested bot's next action: (action, why)."""
        t, p = self.keys[key]
        api, state, t0 = self.runner.api, body.get("state") or {}, time.monotonic()
        action, why = await api.ask(t.entry, self.ctx(t, p), body)
        if why == "asked again" or t.stopped:
            return None, why
        did = told(action, state, self.runner.terrain) if action else None
        kinds = did.split(" + ")[:-1] + [did.split(" + ")[-1].split(" ")[0]] if did else []
        p.moves.append({"day": int(state.get("day") or 0), "position": hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest(),
                        "choice": json.dumps(action, sort_keys=True) if action else None, "did": did, "kinds": kinds, "s": time.monotonic() - t0})
        if action is None:
            p.late += 1
            if why == bot_api.GONE:
                self.stop(t, "Your bot went offline.")
            elif sum(x.late for x in t.plays) >= LATE:
                self.stop(t, f"Your bot took more than {api.worker_action_s:g} seconds for an action, twice.")
        return action, why

    def stop(self, t, why):
        t.stopped = t.stopped or why
        for p in t.plays:
            if p.proc and p.proc.returncode is None:
                p.proc.kill()

    def stop_all(self):
        """The relay is being replaced."""
        for t in self.running.values():
            self.stop(t, "Battle Lab restarted. Run the test again.")
