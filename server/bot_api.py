"""The bot API (docs/bot-api.md; its design: docs/bot-api-operator.md): an outside bot of registry mode "session" plays playtests by reading its
position, asking for its legal choices and submitting one by id. BotApi.ask is this mode's side of
playtest_bots.HostedRunner: it holds the referee's request open until the bot answers it here.

Routes, all with the bot's key (api_bots.py) as a bearer token: /playtest/api/bot/v1/..."""

# Bots sealed for ranked play get this same API from libaw-arena's sealed/runner. That repo's CI compares the two
# (sealed/runner/tests/parity.py and games.py) at a fixed commit of this one. After a change here that a bot can
# see, make it there too, and move the pinned commit in .github/workflows/sealed-runner.yml.
import asyncio, copy, hmac, json, math, os, re, secrets, time
from collections import OrderedDict, deque
from urllib.parse import unquote

from aiohttp import web

PREFIX = "/playtest/api/bot/v1"
TURN_S = float(os.environ.get("PLAYTEST_SESSION_TURN_S", "300"))     # the worker waits 330 s for one answer: keep this under it
# What a playtest with a session bot bans unless its request says otherwise.
BANS = ("Black Bomb", "Mega Tank", "Piperunner", "Stealth", "Carrier")
ONLINE_S = 90
GONE_S = 330            # a bot in a game that has asked nothing for this long is gone, and the game ends
GONE = "went offline"
LEASE_S, HEARTBEAT_S = 60, 15
# A game's CO step (BotApi.setup): how long it waits for a bot that has a choice or has begun the step, and for one that does nothing.
SETUP_S, SETUP_IDLE_S = 30, 5
SETTLE_S = 20           # how long a submission waits to answer with the next position
PER_MINUTE = 240        # for each game the bot may play at once
AT_ONCE = 8             # requests of one bot open at once
BODY_S = 15             # how long a request may take to send its body
PAGE, MAX_CURSOR = 24, 100000
KEPT_OPTIONS, KEPT_RECEIPTS, KEPT_GAMES = 256, 1000, 20
MAX_BODY = 256 << 10
LEGAL_TIMEOUT_S = 20

UNIT = {"Infantry": "INFANTRY", "Mech": "MECH", "Recon": "RECON", "Tank": "TANK", "Md.Tank": "MD_TANK", "Neotank": "NEOTANK",
        "Mega Tank": "MEGATANK", "APC": "APC", "Artillery": "ARTILLERY", "Rocket": "ROCKETS", "Anti-Air": "ANTI_AIR",
        "Missile": "MISSILES", "Piperunner": "PIPERUNNER", "T-Copter": "T_COPTER", "B-Copter": "B_COPTER", "Fighter": "FIGHTER",
        "Bomber": "BOMBER", "Stealth": "STEALTH", "Black Bomb": "BLACK_BOMB", "Lander": "LANDER", "Cruiser": "CRUISER", "Sub": "SUB",
        "Battleship": "BATTLESHIP", "Carrier": "CARRIER", "Black Boat": "BLACK_BOAT"}
MOVES = {"F": "INFANTRY", "B": "MECH", "W": "TIRES", "T": "TREADS", "A": "AIR", "S": "SHIPS", "L": "TRANSPORT", "P": "PIPE"}
PROPERTY = {"City": "CITY", "Base": "BASE", "Airport": "AIRPORT", "Port": "PORT", "HQ": "HQ", "ComTower": "COM_TOWER", "Lab": "LAB", "Megabase": "MEGABASE"}
GROUND = {"Plain": "PLAINS", "Mountain": "MOUNTAIN", "Forest": "WOODS", "River": "RIVER", "Road": "ROAD", "Sea": "SEA", "Shoal": "SHOAL"}
CO_ID = {"Von Bolt": "vonbolt", "Sturm": "sturm-awbw"}
POWER = {"N": "NONE", "Y": "COP", "S": "SCOP"}
WEATHER = {"C": "CLEAR", "R": "RAIN", "S": "SNOW"}
REASON = {"HQ captured": "HQ_CAPTURED", "last Lab captured": "LAB_CAPTURED", "Megabase captured": "HQ_CAPTURED", "all units destroyed": "ANNIHILATION",
          "property count reached": "CAPTURE_LIMIT", "resignation": "RESIGNATION"}
METER = 10              # a turn file's power meter counts ten to one of the API's


class Refused(Exception):
    def __init__(self, status, code, retry=None):
        super().__init__(code)
        self.status, self.code, self.retry = status, code, retry


def bad(code="BOT_BAD_REQUEST"):
    return Refused(400, code)


def no(code):
    return Refused(409, code)


# ---------- the position ----------

def flat(v):
    """A turn file's list or id-keyed object as a list."""
    return [x for x in (v.values() if isinstance(v, dict) else v or []) if x is not None]


def cells(v):
    """A turn file's columns of tiles or buildings as one list."""
    return [c for col in flat(v) for c in flat(col)]


def tile_type(tid, terrain):
    t = terrain.get(str(tid)) or {}
    b, name = t.get("building"), str(t.get("name") or "")
    if b in PROPERTY:
        return PROPERTY[b]
    if b == "PipeSeam":
        return "PIPE_SEAM"
    if b == "Missile":
        return "MISSILE_SILO"
    if name == "Missile Silo Empty":
        return "EMPTY_MISSILE_SILO"
    if "Rubble" in name:
        return "PIPE_RUBBLE"
    if "Pipe" in name:
        return "PIPE"
    if name == "Reef" or name.endswith("Bridge") or name == "Teleport Tile":
        return {"Reef": "REEF", "Teleport Tile": "TELEPORTER"}.get(name, "BRIDGE")
    return GROUND.get(t.get("kind"), "PLAINS")


def co_id(name):
    return CO_ID.get(name) or re.sub(r"[^a-z0-9]+", "", str(name).lower())


def _effects(d):
    """libaw's numbers for one of a CO's abilities, by unit type, in per cent."""
    out = {}
    for inc in d.get("PowerIncreases") or []:
        where = inc.get("ConditionalTerrain")
        if where:
            out.setdefault("terrainAttack", {})[GROUND.get(where, where.upper())] = round(100 * (inc.get("PowerIncrease") or 0))
        for key, src in (("attack", "PowerIncrease"), ("defense", "DefenseIncrease")):
            n = round(100 * (inc.get(src) or 0))
            if n and not where:
                names = list(UNIT) if "all" in inc["AffectedUnits"] else inc["AffectedUnits"]
                row = out.setdefault(key, {})
                for u in names:
                    row[UNIT[u]] = row.get(UNIT[u], 0) + n
    if d.get("LuckRange"):
        out["luck"] = {"goodMax": d["LuckRange"].get("y", 9), "badMax": -d["LuckRange"].get("x", 0)}
    if d.get("UnitPriceMultiplier"):
        out["unitCostMultiplier"] = d["UnitPriceMultiplier"]
    if d.get("PropertyFundIncrease"):
        out["incomePerPropertyBonus"] = d["PropertyFundIncrease"]
    return out


def co_doc(name, table):
    c = table.get(name) or {}
    def power(k, label):
        stars = (c.get(k) or {}).get("PowerStars")
        return {"name": label, "nameZh": label, "stars": stars, **_effects(c[k])} if stars else None
    return {"description": f"{name}, with AWBW's abilities", "d2d": _effects(c.get("d2d") or {}), "cop": power("cop", "CO Power"), "scop": power("scop", "Super CO Power")}


class Tables:
    """What the API says about units, terrain and COs, from libaw's data."""

    def __init__(self, terrain, units, cos, reference):
        self.terrain, self.cos = terrain, cos
        self.damage = {"baseDamage": {UNIT[a]: {slot: {UNIT[d]: n for d, n in row.items()} for slot, row in v.items()} for a, v in reference["damage"].items()},
                       "weaponSlots": {"1": "main weapon, uses ammo", "2": "second weapon, no ammo"},
                       "note": "Per cent of 100 HP at full strength, before COs, terrain and luck."}
        carries = reference["carries"]
        self.units = []
        for name, u in units.items():
            armed = name in reference["damage"]
            c = carries.get(name) or {"room": 0, "kinds": []}
            self.units.append({"type": UNIT[name], "movement": u["move"], "movementType": "SEA_SUB" if name == "Sub" else MOVES[u["move_type"]],
                               "minRange": u["range"][0] if armed else 0, "maxRange": u["range"][1] if armed else 0, "cost": u["cost"],
                               "canCapture": name in ("Infantry", "Mech"), "cargoCapacity": c["room"], "cargoTypes": [UNIT[k] for k in c["kinds"]]})
        self.no_ammo = {n for n, u in units.items() if not u["ammo"]}

    def catalog(self, names, allowed):
        out = []
        for n in names:
            ok = allowed is None or n in allowed
            out.append({"id": co_id(n), "name": n, "nameZh": n, "baseTier": None, "tags": [], **co_doc(n, self.cos),
                        "available": ok, **({} if ok else {"reason": "BOT_CO_DISABLED"})})
        return out


def unit_key(u):
    return f"{UNIT[u['units_name']].lower()}_{u['units_id']}"


def board(state, viewer, current, ctx, tables):
    """A turn file as the API's battlefield, seen by player number `viewer`."""
    gs = state["gameState"]
    ids = {}
    for c in cells(gs["terrain"]):
        ids[(int(c["tiles_x"]), int(c["tiles_y"]))] = c["terrain_id"]
    props, structures = [], []
    for b in cells(gs.get("buildings")):
        x, y = int(b["buildings_x"]), int(b["buildings_y"])
        ids[(x, y)] = b["terrain_id"]
        t = tile_type(b["terrain_id"], tables.terrain)
        key = f"{t.lower().replace('_', '') if t == 'COM_TOWER' else t.lower()}_{x}_{y}"
        if t in PROPERTY.values():
            own = b.get("buildings_players_id")
            props.append({"id": key, "x": x, "y": y, "type": t, "ownerId": f"p{own}" if own else None,
                          "captureProgress": 20 - int(b.get("buildings_capture") or 0), "productionDisabled": False})
        elif t == "PIPE_SEAM":
            structures.append({"id": key, "x": x, "y": y, "type": t, "hp": int(b.get("buildings_capture") or 0)})
    w, h = max(x for x, _ in ids) + 1, max(y for _, y in ids) + 1
    tiles = [[tile_type(ids.get((x, y), 1), tables.terrain) for x in range(w)] for y in range(h)]
    players, sonja = [], set()
    for p in sorted(flat(gs["players"]), key=lambda p: int(p["players_id"])):
        pid, name = int(p["players_id"]), p["co_name"]
        c = tables.cos.get(name) or {}
        if name == "Sonja" and pid != viewer:
            sonja.add(pid)
        cost, base = int(p.get("players_co_max_spower") or 0), (c.get("scop") or {}).get("PowerStars", 0) * 90000
        players.append({"id": f"p{pid}", "coId": co_id(name), "funds": int(p["players_funds"]), "powerMeter": int(p.get("players_co_power") or 0) // METER,
                        "powerState": POWER.get(p.get("players_co_power_on"), "NONE"), "powerUses": round((cost / base - 1) * 5) if base and cost > base else 0,
                        "teamId": None, "eliminated": p.get("players_eliminated") == "Y", "co": co_doc(name, tables.cos)})
    raw = flat(gs["units"])
    names = {int(u["units_id"]): unit_key(u) for u in raw}
    aboard = lambda u: [int(c) for c in (u.get("units_cargo1_units_id") or 0, u.get("units_cargo2_units_id") or 0) if int(c) in names]
    carrier = {c: u for u in raw for c in aboard(u)}
    units = []
    for u in raw:
        own, kind = int(u["units_players_id"]), u["units_name"]
        mine, cargo, by = own == viewer, [names[c] for c in aboard(u)], carrier.get(int(u["units_id"]))
        if u.get("units_carried") == "Y" and not by and not mine:
            continue    # inside something the viewer can't see
        moved, dived = int(u.get("units_moved") or 0), u.get("units_sub_dive") in ("Y", "D")
        units.append({"id": unit_key(u), "type": UNIT[kind], "ownerId": f"p{own}", "x": int((by or u)["units_x"]), "y": int((by or u)["units_y"]),
                      "hp": None if own in sonja else 10 * math.ceil(float(u["units_hit_points"])), "fuel": int(u["units_fuel"]),
                      "ammo": -1 if kind in tables.no_ammo else int(u["units_ammo"]), "hasActed": moved != 0, "ghost": False, "stunned": moved < 0,
                      "cannotAttackThisTurn": False, "infantryLockedNextTurn": False,
                      # Fog leaves an enemy's cargo out of the state; an empty enemy transport looks the same, so that neither API has to know about fog.
                      **({"cargo": cargo} if mine or cargo else {}), **({"carriedBy": unit_key(by)} if by else {}),
                      **({"submerged": dived and kind == "Sub", "cloaked": dived and kind == "Stealth", "combatAttackBonus": 0, "combatDefenseBonus": 0} if mine else {})})
    seen = sorted({t for row in tiles for t in row})
    stars = {}
    for tid in ids.values():
        stars.setdefault(tile_type(tid, tables.terrain), (tables.terrain.get(str(tid)) or {}).get("defense", 0))
    return {"day": int(state.get("day") or 1), "currentPlayerId": f"p{current}", "viewerPlayerId": f"p{viewer}",
            "map": {"width": w, "height": h, "tiles": tiles, "keyLabPropertyIds": []},
            "rules": {"weather": WEATHER.get(((gs.get("gameWeather") or {}).get("code")), "CLEAR"), "incomePerProperty": ctx["funds"],
                      "unitLimit": int(gs.get("unit_limit") or 50), "disabledUnitTypes": [UNIT[b] for b in ctx["banned"] if b in UNIT], "powersEnabled": ctx["powers"],
                      "unitCapsRule": "STANDARD", "labUnitTypes": [UNIT[b] for b in ctx["lab_units"] if b in UNIT], "allowOoziumProduction": False,
                      "captureLimit": None, "daysLimit": ctx["max_days"]},
            "players": players, "units": units, "properties": props, "structures": structures,
            "damageReference": tables.damage, "unitReference": tables.units, "terrainReference": [{"type": t, "defenseStars": stars[t]} for t in seen]}


# ---------- a legal action as the API's action list ----------

class Names:
    """The ids of a position's units, properties and seams, by the engine's id and by tile."""

    def __init__(self, state, terrain):
        gs = state["gameState"]
        raw = flat(gs["units"])
        self.unit = {int(u["units_id"]): unit_key(u) for u in raw}
        self.owner = {unit_key(u): int(u["units_players_id"]) for u in raw}
        self.id = {k: i for i, k in self.unit.items()}
        riding = {int(u.get(f"units_cargo{i}_units_id") or 0) for u in raw for i in (1, 2)}
        self.kind = {int(u["units_id"]): u["units_name"] for u in raw}
        self.at = {(int(u["units_x"]), int(u["units_y"])): unit_key(u) for u in raw if int(u["units_id"]) not in riding}
        self.place = {}
        for b in cells(gs.get("buildings")):
            x, y = int(b["buildings_x"]), int(b["buildings_y"])
            t = tile_type(b["terrain_id"], terrain)
            self.place[(x, y)] = f"{'comtower' if t == 'COM_TOWER' else t.lower()}_{x}_{y}"


def xy(p):
    return {"x": p[0], "y": p[1]}


def actions_of(a, names):
    """What an option does, in order (docs/bot-api.md, Actions). An attack, a load or a join is one action that carries its
    path; anything else after a move follows a MOVE."""
    if a["type"] == "build":
        return [{"type": "BUILD", "propertyId": names.place[tuple(a["at"])], "unitType": UNIT[a["unit"]]}]
    if a["type"] == "power":
        return [{"type": "ACTIVATE_POWER", "power": POWER[a["power"]]}]
    then, k = a["then"], a["then"]["type"]
    u, path = {"unitId": names.unit[a["unit_id"]]}, {"path": [xy(p) for p in a["path"]]}
    end, target = tuple(a["path"][-1]), tuple(then.get("target") or ())
    if k == "attack":
        return [{"type": "ATTACK", **u, **path, "targetId": names.at[target]}]
    if k == "attack_seam":
        return [{"type": "ATTACK_STRUCTURE", **u, **path, "targetId": names.place[target]}]
    if k == "load":
        return [{"type": "LOAD", **u, "transportId": names.at[end], **path}]
    if k == "join":
        return [{"type": "JOIN", **u, "targetId": names.at[end], **path}]
    sub = names.kind[a["unit_id"]] == "Sub"
    what = {"wait": lambda: {"type": "WAIT", **u}, "capture": lambda: {"type": "CAPTURE", **u},
            "supply": lambda: {"type": "SUPPLY", **u}, "delete": lambda: {"type": "DELETE_UNIT", **u},
            "hide": lambda: {"type": "DIVE", **u} if sub else {"type": "CLOAK", **u},
            "unhide": lambda: {"type": "SURFACE", **u} if sub else {"type": "DECLOAK", **u},
            "launch": lambda: {"type": "LAUNCH_MISSILE", **u, "target": xy(target)},
            "repair": lambda: {"type": "BLACK_BOAT_REPAIR", **u, "targetId": names.at[target]},
            # unitId is the passenger here, not the unit the option is for.
            "unload": lambda: {"type": "UNLOAD", "transportId": u["unitId"], "unitId": names.unit[then["cargo_id"]], "to": xy(then["to"])}}[k]
    return ([{"type": "MOVE", **u, **path}] if len(a["path"]) > 1 else []) + [what()]


# ---------- one seat of one game ----------

class Seat:
    def __init__(self, entry, ctx, player, now):
        self.bot, self.ctx, self.player = entry["name"], ctx, player
        self.id = f"bl-{ctx['pid']}-{ctx['n']}-{int(ctx['at']):x}-p{player}"
        # Past any version (and lease) this game had before a relay restart: a position takes over 0.1 s.
        self.version = self.generation = max(1, int((now - ctx["at"]) * 10))
        self.state = None
        self.fut = None             # the referee's open request: it is this seat's turn
        self.settling = False       # a submission is in, and the position after it isn't here yet
        self.shown = False          # that in-between state was read by the bot
        self.changed = asyncio.Event()
        self.turn_started = self.deadline = None
        self.lease = None           # (worker, until)
        self.paused = False
        self.over = None            # {"winner": "p1" | None, "reason", "at"}
        self.setup = None           # the Setup under way: the game hasn't begun
        self.begun = True           # False from the end of its CO step to its first turn
        self.receipts = OrderedDict()   # submission id -> (decision, committed version)
        self.options = OrderedDict()    # option id -> legal action, of this version
        self.option_ids = {}
        self.legal = None           # the task listing this version's legal actions
        self.updated = now

    def touch(self, now):
        self.updated = now
        self.changed.set()

    def bump(self):
        self.version += 1
        self.options.clear()
        self.option_ids.clear()
        self.legal = None

    @property
    def mine(self):
        return self.over is None and self.fut is not None and not self.fut.done()

    def current(self):
        """The player shown as moving; None before this seat's first turn, after a CO step."""
        return self.player if self.mine else 3 - self.player if self.begun and not self.setup else None

    def holder(self, now):
        return self.lease[0] if self.lease and self.lease[1] > now else None


class Side:
    """One player's CO before a game: picked by a bot of this API from `offer`, or fixed (offer None)."""
    def __init__(self, co, offer=None):
        self.offer, self.co, self.ready, self.steps = offer, co, offer is None, False

    @property
    def known(self):
        return self.offer is None or len(self.offer) == 1


class Setup:
    def __init__(self, sides):
        self.sides, self.since = sides, time.monotonic()

    def begun(self, s):
        """The bot of this seat takes part in the step."""
        self.sides[s.player].steps = True
        if "test" in s.ctx:
            s.ctx["test"].steps = True


class BotApi:
    def __init__(self, pt, registry, bots, bin_path, terrain, units, co_table, clock=time.time, log=print):
        self.pt, self.reg, self.bots, self.bin = pt, registry, bots, bin_path
        self.terrain, self.units, self.co_table, self.clock, self.log = terrain, units, co_table, clock, log
        self.turn_s, self.settle_s, self.per_minute = TURN_S, SETTLE_S, PER_MINUTE
        self.setup_s, self.setup_idle_s = SETUP_S, SETUP_IDLE_S
        self.seats = {}         # game id -> Seat
        self.seen = {}          # bot -> time of its last request
        self.requests = {}      # bot -> times of its requests in the last minute
        self.open = {}          # bot -> its requests being answered now
        self.records = {}       # bot -> its api_bots record, as of its last request
        self.procs = asyncio.Semaphore(2)
        self.tables = None
        self.league = self.signup = self.proof_signup = None      # server/league.py's League, server/signup.py's Signup, server/proof_signup.py's (all optional): how a bot gets into ranked play, on /bots
        self.ladder = self.practice = None      # server/ladder.py's Ladder, server/practice.py's Practice (optional): each keeps the version a bot says it is
        self.heard = None       # the lease's Heard (HostedRunner.listen_to): whether requests still come to this relay
        self.started = clock()  # nobody is gone for what this relay hasn't been up to hear

    # the referee's side ---------------------------------------------------
    def online(self, name):
        """Whether the bot may play now: it called lately, and nobody has turned it off since."""
        b = self._record(name)
        return bool(b and b["enabled"] and b["key"]) and self.clock() - self.seen.get(name, 0) < ONLINE_S

    def _record(self, name):
        return next((b for b in self.bots.bots.values() if b["name"] == name), None)

    def silent(self, name):
        """Seconds since the bot's last request."""
        return self.clock() - max(self.seen.get(name, 0), self.started)

    def gone(self, name):
        """Whether a game shouldn't wait for this bot any more: silent, or turned off."""
        b = self._record(name)
        return self.silent(name) >= GONE_S or bool(b and not (b["enabled"] and b["key"]))

    def renamed(self, name, to):
        """Its connection goes on under the new name: when it called, its requests this minute, its finished games."""
        for d in (self.seen, self.requests, self.records):
            if name in d:
                d[to] = d[name]
        self.seen.pop(name, None)
        for s in self.seats.values():
            if s.bot == name:
                s.bot = to

    def state(self, name):
        """For the public list: "off" (turned off: not listed), "up" or "down"."""
        b = self._record(name)
        return "off" if b and not (b["enabled"] and b["key"]) else "up" if self.online(name) else "down"

    async def ask(self, entry, ctx, body):
        """One referee request, answered by the bot's submission: (contract action, None), or (None, why).
        ctx: {"pid", "n", "at" (when this play of the game was claimed), "funds", "max_days", "lab_units",
        "deletes", "turn_s"}; body: the referee's request."""
        state = body.get("state")
        if not isinstance(state, dict) or not isinstance(state.get("gameState"), dict):
            return None, "no position"
        await self._tables()
        player = int(state["gameState"]["currentTurnPId"])
        ctx = {**ctx, "powers": bool(body.get("powers")), "dives": bool(body.get("dives")), "seams": bool(body.get("seams")),
               "banned": [str(b) for b in body.get("banned") or []]}
        now = self.clock()
        s = Seat(entry, ctx, player, now)
        if s.id in self.seats:
            s = self.seats[s.id]
            if s.mine:              # the same request again: the first one's caller is gone
                s.fut.set_result(None)
        else:
            self.seats[s.id] = s
            self._forget(entry["name"])
        for other in self.seats.values():   # the other seat is asked: this game's last submission ended a turn
            if other is not s and other.settling and (other.ctx["pid"], other.ctx["n"]) == (ctx["pid"], ctx["n"]):
                other.settling, other.deadline = False, None
                other.touch(now)
        s.begun = True
        if s.state is not None and (not s.settling or s.shown):
            s.bump()
        s.state, s.settling, s.shown, s.ctx = state, False, False, ctx
        if s.deadline is None:      # a new turn
            s.turn_started, s.deadline = now, time.monotonic() + ctx["turn_s"]
        fut = s.fut = asyncio.get_running_loop().create_future()
        s.touch(now)
        until = time.monotonic() + max(0.01, s.deadline - time.monotonic())
        while not fut.done():
            left, silent = until - time.monotonic(), self.silent(entry["name"]) - GONE_S
            if self.heard and (left <= 0 or silent >= 0):
                # Its answer, or its calls, may be going to the relay after this one.
                if not await self.heard.late(fut, until if left <= 0 else time.monotonic() - silent):
                    break
            gone = self.gone(entry["name"])
            if left <= 0 or gone:
                fut.cancel()
                s.bump()
                s.deadline = None
                s.touch(self.clock())
                return None, GONE if gone else "no answer in time"
            await asyncio.wait({fut}, timeout=min(left, 2))
        action = fut.result()
        return (action, None) if action else (None, "asked again")

    async def setup(self, bots, cos, position, stop=lambda: False, spare=None, hidden=None):
        """The CO step of a game about to begin. bots: {player: (entry, ctx, offer)} for the seats a bot of this API plays, offer
        the COs it may pick from; cos: {player: CO} for the others; position(cos): the starting position with those COs, by
        player. {player: CO} for everyone once each bot is ready or its time is up: its last pick, else the only CO on offer,
        else spare[player], else Andy, else the first. hidden: {player: (CO, offer)} for a side that has picked from an offer too, which the
        other isn't told before the game begins. stop(): the game isn't to begin after all."""
        import co_pick
        await self._tables()
        sides = {**{p: Side(co) for p, co in cos.items()}, **{p: Side(offer[0] if len(offer) == 1 else None, offer) for p, (_, _, offer) in bots.items()}}
        for p, (co, offer) in (hidden or {}).items():
            sides[p] = Side(co if len(offer) == 1 else None, offer)
            sides[p].ready = True
        game, seats, picks = Setup(sides), {}, lambda: {p: x.co or co_pick.default(x.offer) for p, x in sides.items()}
        state = position(picks())
        for p, (entry, ctx, _) in bots.items():
            s = seats[p] = Seat(entry, {"powers": True, "dives": True, "seams": True, "banned": [], **ctx}, p, self.clock())
            s.state, s.setup, s.begun = state, game, False
            self.seats[s.id] = s
            self._forget(entry["name"])
        def waits(p):
            x, took = sides[p], time.monotonic() - game.since
            return not x.ready and self.online(seats[p].bot) and took < (self.setup_s if x.steps or not x.known else self.setup_idle_s)
        while any(waits(p) for p in seats) and not stop():
            for s in seats.values():
                self._check(s)
            if any(s.over for s in seats.values()):
                break
            await asyncio.sleep(0.2)
        got = {**{p: x.co or (spare or {}).get(p) or co_pick.default(x.offer) for p, x in sides.items()}, **{p: co for p, (co, _) in (hidden or {}).items()}}
        state = position(got)
        for s in seats.values():
            s.setup = None
            if not s.over:
                s.state = state
                s.bump()
                s.touch(self.clock())
        return got

    def _forget(self, bot):
        """Finished games past the last KEPT_GAMES are dropped."""
        mine = [s for s in self.seats.values() if s.bot == bot]
        for s in mine:
            self._check(s)
        for s in sorted((s for s in mine if s.over), key=lambda s: -s.updated)[KEPT_GAMES:]:
            self.seats.pop(s.id, None)

    def _check(self, s):
        """Whether the playtest still plays this game; if not, the seat's result."""
        if s.over:
            return
        rec = None if "play" in s.ctx else self.pt.get(s.ctx["pid"])
        slot = s.ctx["play"].slot() if "play" in s.ctx else rec["slots"][s.ctx["n"]] if rec else {}
        if slot.get("state") == "claimed" and slot.get("at") == s.ctx["at"]:
            return
        st = (slot.get("stats") or {}) if slot.get("state") == "done" else {}
        why = str(st.get("reason") or "")
        drawn = not st.get("winner") or why.lower().startswith("day limit")
        reason = ("DAY_LIMIT" if drawn else REASON.get(why)) if st else "ABORTED"
        if s.mine:
            s.fut.set_result(None)
        if not s.settling or s.shown:
            s.bump()
        s.over = {"winner": f"p{st['winner']}" if st.get("winner") else None, "reason": reason, "day": st.get("day")}
        s.settling, s.lease = False, None
        s.touch(self.clock())

    async def _settled(self, s):
        """Waits, a while at most, for the position after a submission."""
        end = time.monotonic() + self.settle_s
        while s.settling and time.monotonic() < end:
            self._check(s)
            if not s.settling:
                return
            s.changed.clear()
            try:
                await asyncio.wait_for(s.changed.wait(), 0.25)
            except asyncio.TimeoutError:
                pass
        if s.settling:
            s.shown = True

    # libaw ----------------------------------------------------------------
    async def _legal(self, req):
        async with self.procs:
            p = await asyncio.create_subprocess_exec("nice", "-n", "10", self.bin, "--legal", stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
            try:
                out, err = await asyncio.wait_for(p.communicate(json.dumps(req).encode()), LEGAL_TIMEOUT_S)
            finally:
                if p.returncode is None:
                    p.kill()
            if p.returncode:
                raise RuntimeError(f"--legal: {err.decode(errors='replace')[-200:]}")
            return json.loads(out)

    async def _tables(self):
        if self.tables is None:
            self.tables = Tables(self.terrain, self.units, self.co_table, await self._legal({"tables": True}))
        return self.tables

    def _request(self, s, **more):
        c = s.ctx
        return {"state": s.state, "powers": c["powers"], "dives": c["dives"], "seams": c["seams"], "deletes": c["deletes"],
                "banned": c["banned"], "lab_units": c["lab_units"], **more}

    async def _choices(self, s):
        if s.legal is None:
            s.legal = asyncio.ensure_future(self._legal(self._request(s)))
        task = s.legal
        try:
            return (await asyncio.shield(task))["actions"]
        except Exception:
            if s.legal is task:
                s.legal = None
            raise

    # the bot's side -------------------------------------------------------
    async def _bot(self, r):
        """The caller's registry entry, by its key (api_bots)."""
        got = r.headers.get("Authorization", "")
        bot = await self.bots.by_key(got[7:]) if got.startswith("Bearer ") and len(got) < 600 else None
        entry = self.reg.get(bot["name"]) if bot else None
        if not entry or entry.get("mode") != "session" or not entry.get("enabled"):
            raise Refused(401, "BOT_INVALID_KEY")
        self.records[bot["name"]] = bot
        return entry

    def _count(self, name, games=1):
        now, q = self.clock(), self.requests.setdefault(name, deque())
        while q and now - q[0] >= 60:
            q.popleft()
        # While it's tested the script reading the result asks with the same key, about a busy position.
        if len(q) >= self.per_minute * max(games, 2 if self.pt.runner and self.pt.runner.tests.busy((name,)) else 1):
            raise Refused(429, "BOT_RATE_LIMITED", max(1, math.ceil(q[0] + 60 - now)))
        q.append(now)

    async def handle(self, r):
        try:
            entry = await self._bot(r)
            before, now = self.seen.get(entry["name"]), self.clock()
            self.seen[entry["name"]] = now      # a bot over its budget is still online
            self.reg.health[entry["name"]] = (now, True)
            for x in filter(None, (self.ladder, self.practice)):
                x.said(self.records[entry["name"]], r.headers, r.method == "GET" and r.path in (PREFIX + "/me", PREFIX + "/games"))
            self._count(entry["name"], entry["caps"]["at_once"])
            if self.open.get(entry["name"], 0) >= AT_ONCE:
                raise Refused(429, "BOT_RATE_LIMITED", 1)
            self.open[entry["name"]] = self.open.get(entry["name"], 0) + 1
            try:
                doc = await self._route(r, entry, before)
            finally:
                self.open[entry["name"]] -= 1
            return web.json_response(doc, headers={"Cache-Control": "no-store"})
        except Refused as e:
            return web.json_response({"error": {"code": e.code}}, status=e.status,
                                     headers={"Cache-Control": "no-store", **({"Retry-After": str(e.retry)} if e.retry else {})})
        except Exception as e:
            self.log(f"bot api: {r.method} {type(e).__name__}: {str(e)[:200]}")
            return web.json_response({"error": {"code": "BOT_INTERNAL_ERROR"}}, status=503, headers={"Cache-Control": "no-store", "Retry-After": "2"})

    async def _route(self, r, entry, before):
        parts = [unquote(x) for x in r.rel_url.raw_path[len(PREFIX):].strip("/").split("/")]
        m = r.method
        if parts == ["me"] and m == "GET":
            b = self.records[entry["name"]]
            return {"schemaVersion": 1, "bot": {"id": b["id"], "username": entry["name"], "displayName": entry.get("awbw") or entry.get("label") or entry["name"],
                                                "enabled": True, "maxGames": entry["caps"]["at_once"], "version": len(b["log"]), "createdAt": b["created"] * 1000, "updatedAt": b["updated"] * 1000,
                                                "lastSeenAt": int(before * 1000) if before else None}, **{k: x.told(b) for k, x in (("ladder", self.ladder), ("practice", self.practice)) if x and x.public_on}}
        if parts == ["games"] and m == "GET":
            self._forget(entry["name"])
            mine = sorted((s for s in self.seats.values() if s.bot == entry["name"]), key=lambda s: (s.over is not None, -s.updated))[:KEPT_GAMES]
            return {"schemaVersion": 1, "games": [{"gameId": s.id, "phase": self._phase(s), "version": s.version, "playerId": f"p{s.player}",
                                                   "currentPlayerId": self._current(s), "day": self._day(s), "botSeed": s.ctx["seeds"][s.player], "runtime": self._runtime(s)} for s in mine]}
        if parts == ["test"] and m in ("GET", "POST"):
            return await self._test(m, entry)
        if len(parts) < 3 or parts[0] != "games":
            raise Refused(404, "BOT_ROUTE_NOT_FOUND")
        what = (m, *parts[2:])
        f = {("GET", "observation"): self.observation, ("GET", "cos"): self.cos, ("POST", "co"): self.co, ("POST", "ready"): self.ready,
             ("POST", "options"): self.query, ("POST", "preview"): self.preview, ("POST", "lease"): self.take_lease, ("DELETE", "lease"): self.drop_lease,
             ("POST", "heartbeat"): self.heartbeat, ("POST", "actions"): self.submit, ("POST", "pause"): self.pause, ("POST", "resume"): self.resume}.get(what)
        receipt = len(parts) == 4 and m == "GET" and parts[2] == "submissions"
        if not f and not receipt:
            raise Refused(404, "BOT_ROUTE_NOT_FOUND")
        s = self.seats.get(parts[1])
        if not s or s.bot != entry["name"]:
            raise Refused(404, "BOT_GAME_NOT_FOUND")
        self._check(s)
        if receipt:
            return self.receipt(s, parts[3])
        body = {} if m == "GET" else await self._body(r)
        try:
            return await f(s, body, entry)
        except Refused as e:
            if "test" in s.ctx:
                s.ctx["test"].refused(self._day(s), self._tried(s, m, "/".join(parts[2:]), body), e.code)
            raise

    def _tried(self, s, method, what, body):
        """What a refused request of a bot being tested asked for, for its report."""
        a = s.options.get(body.get("optionId")) if isinstance(body.get("optionId"), str) else None
        if what == "actions" and a:
            import bot_tests
            return bot_tests.told(plain(a), s.state, self.terrain)
        if what == "actions":
            return "END_TURN" if body.get("operation") == "END_TURN" else "a submission with an optionId it wasn't offered" if "optionId" in body else "a submission"
        return f"{method} .../{what}"

    async def _test(self, method, entry):
        """POST and GET /test: the connection test (server/bot_tests.py) of the caller."""
        import bot_tests
        tests, bot = self.pt.runner.tests, self.records[entry["name"]]
        if method == "POST":
            try:
                await tests.start(bot)
            except bot_tests.CantTest as e:
                raise Refused(e.status, e.code, 60 if e.status == 503 else None)
        return {"schemaVersion": 1, "test": await tests.shown(bot)}

    async def _body(self, r):
        if (r.content_length or 0) > MAX_BODY:
            raise Refused(413, "PAYLOAD_TOO_LARGE")
        raw = bytearray()
        try:
            async with asyncio.timeout(BODY_S):
                while chunk := await r.content.read(65536):
                    raw += chunk
                    if len(raw) > MAX_BODY:
                        raise Refused(413, "PAYLOAD_TOO_LARGE")
        except TimeoutError:
            raise bad()
        try:
            doc = json.loads(bytes(raw) or b"{}")
        except (ValueError, RecursionError):
            doc = None
        if not isinstance(doc, dict):
            raise bad()
        return doc

    # what a seat looks like
    def _phase(self, s):
        return "GAME_OVER" if s.over else "SETUP" if s.setup else "PLAYING"

    def _current(self, s):
        return (s.over["winner"] or f"p{s.player}") if s.over else f"p{s.current()}" if s.current() else None

    def _day(self, s):
        return (s.over or {}).get("day") or int(s.state.get("day") or 1)

    def _runtime(self, s):
        now = self.clock()
        status = "COMPLETE" if s.over else "PAUSED" if s.paused else "THINKING" if s.mine and s.holder(now) else "WAITING"
        return {"botId": self.records[s.bot]["id"], "gameId": s.id, "playerId": f"p{s.player}", "connected": self.online(s.bot), "status": status, "updatedAt": int(s.updated * 1000)}

    def _observe(self, s):
        o = s.over or {}
        b = board(s.state, s.player, s.current(), s.ctx, self.tables)
        b["currentPlayerId"], b["day"] = self._current(s), self._day(s)
        for p in b["players"] if s.setup else ():
            if not s.setup.sides[int(p["id"][1:])].known:
                p["coId"] = p["co"] = None
        return {"schemaVersion": 1, "gameId": s.id, "version": s.version, "phase": self._phase(s), "playerId": f"p{s.player}", "botSeed": s.ctx["seeds"][s.player],
                "turnStartedAt": int(s.turn_started * 1000) if s.turn_started else None, "remainingClockSeconds": None,
                "winnerId": o.get("winner"), "winnerTeamId": None, "endReason": o.get("reason"),
                "rules": {"ruleset": "AWBW", "allowResign": False, "allowDrawOffers": False, "turnTimeLimitSeconds": int(s.ctx["turn_s"]), "clockInitialSeconds": None,
                          "clockIncrementSeconds": 0, "dailyRandomWeather": False, "fogOfWar": False}, "battlefield": b}

    async def observation(self, s, body, entry):
        await self._settled(s)
        return {**self._observe(s), "runtime": self._runtime(s)}

    async def cos(self, s, body, entry):
        """The COs on offer ("available") and who has which; a CO the other side is still picking isn't told before the game begins."""
        sides = s.setup.sides if s.setup else {int(p["players_id"]): Side(p["co_name"]) for p in flat(s.state["gameState"]["players"])}
        mine = sides[s.player]
        if s.setup:
            s.setup.begun(s)
        players = [{"playerId": f"p{p}", "coId": co_id(x.co) if x.co and (x is mine or x.known) else None, "ready": x.ready} for p, x in sorted(sides.items())]
        return {"schemaVersion": 1, "gameId": s.id, "version": s.version, "phase": self._phase(s), "playerId": f"p{s.player}",
                "selectedCoId": co_id(mine.co) if mine.co else None, "ready": mine.ready, "players": players,
                "cos": self.tables.catalog(self.pt.cos, mine.offer if s.setup else entry["rules"]["cos"])}

    def _picking(self, s, version):
        """This seat's side of the CO step, at this version."""
        if s.over:
            raise no("BOT_GAME_NOT_ACTIVE")
        if not s.setup:
            raise no("BOT_GAME_ALREADY_STARTED")
        s.setup.begun(s)
        if version != s.version:
            raise no("BOT_VERSION_CONFLICT")
        return s.setup.sides[s.player]

    async def co(self, s, body, entry):
        version, want = self._version(self._fields(body, "expectedVersion", "coId")), body.get("coId")
        side = self._picking(s, version)
        name = next((c for c in self.pt.cos if co_id(c) == want), None)
        if not name:
            raise bad()
        if name not in side.offer:
            raise no("BOT_CO_DISABLED")
        if "test" in s.ctx:
            s.ctx["test"].chose = True
        if name != side.co:
            side.co, side.ready = name, False
            s.bump()
        return await self.cos(s, body, entry)

    async def ready(self, s, body, entry):
        version, on = self._version(self._fields(body, "expectedVersion", "ready")), body.get("ready")
        side = self._picking(s, version)
        if not isinstance(on, bool):
            raise bad()
        if on and not side.co:
            raise no("BOT_CO_NOT_SELECTED")
        if on != side.ready:
            side.ready = on
            s.bump()
        return await self.cos(s, body, entry)

    # checks
    def _fields(self, body, *names):
        if set(body) - set(names):
            raise bad()
        return body

    def _whole(self, v, code="BOT_BAD_REQUEST"):
        if isinstance(v, bool) or not isinstance(v, int) or not 0 <= v < 2 ** 53:
            raise bad(code)
        return v

    def _version(self, body):
        return self._whole(body.get("expectedVersion"), "BOT_BAD_VERSION")

    def _name(self, v):
        if not isinstance(v, str) or not 1 <= len(v) <= 128 or any(ord(c) < 32 or ord(c) == 127 for c in v):
            raise bad()
        return v

    def _turn(self, s, version):
        """It is this seat's turn, at this version."""
        if s.over:
            raise no("BOT_GAME_NOT_ACTIVE")
        if s.settling:
            raise Refused(429, "BOT_SUBMISSION_BUSY", 1)
        if not s.mine:
            raise no("BOT_NOT_YOUR_TURN")
        if version != s.version:
            raise no("BOT_VERSION_CONFLICT")

    # leases
    def _holds(self, s, body):
        worker, gen = self._name(body.get("workerId")), self._whole(body.get("generation"))
        if s.over:
            raise no("BOT_GAME_NOT_ACTIVE")
        if s.paused:
            raise no("BOT_PAUSED")
        held = s.holder(self.clock())
        if held and held != worker:
            raise no("BOT_WORKER_BUSY")
        if not held or gen != s.generation:
            raise no("BOT_LEASE_EXPIRED")
        return worker

    def _renew(self, s, worker):
        until = self.clock() + LEASE_S
        s.lease = (worker, until)
        return {"schemaVersion": 1, "workerId": worker, "generation": s.generation, "expiresAt": int(until * 1000), "heartbeatSeconds": HEARTBEAT_S}

    async def take_lease(self, s, body, entry):
        worker = self._name(self._fields(body, "workerId").get("workerId"))
        if s.over:
            raise no("BOT_GAME_NOT_ACTIVE")
        if s.paused:
            raise no("BOT_PAUSED")
        held = s.holder(self.clock())
        if held and held != worker:
            raise no("BOT_WORKER_BUSY")
        if not held:
            s.generation += 1
        return self._renew(s, worker)

    async def heartbeat(self, s, body, entry):
        return self._renew(s, self._holds(s, self._fields(body, "workerId", "generation")))

    async def drop_lease(self, s, body, entry):
        self._holds(s, self._fields(body, "workerId", "generation"))
        s.lease = None
        return {"ok": True}

    async def pause(self, s, body, entry):
        self._fields(body)
        if s.over:
            raise no("BOT_GAME_NOT_ACTIVE")
        s.paused, s.lease = True, None
        s.updated = self.clock()
        return {"schemaVersion": 1, "runtime": self._runtime(s)}

    async def resume(self, s, body, entry):
        self._fields(body)
        if s.over:
            raise no("BOT_GAME_NOT_ACTIVE")
        s.paused, s.lease = False, None
        s.updated = self.clock()
        return {"schemaVersion": 1, "runtime": self._runtime(s)}

    # choices
    async def query(self, s, body, entry):
        version = self._version(self._fields(body, "expectedVersion", "query", "args"))
        q, args = body.get("query"), body.get("args", {})
        allowed = {"UNIT": {"unitId", "destination", "cursor"}, "PRODUCTION": {"propertyId", "cursor"}, "POWER": {"cursor"}}.get(q if isinstance(q, str) else None)
        if allowed is None or not isinstance(args, dict):
            raise bad()
        if set(args) - allowed:
            raise no("BOT_BAD_TOOL_ARGUMENTS")
        self._turn(s, version)
        names = Names(s.state, self.terrain)
        cursor = args.get("cursor", 0)
        if isinstance(cursor, bool) or not isinstance(cursor, int) or not 0 <= cursor <= MAX_CURSOR:
            raise no("BOT_BAD_TOOL_ARGUMENTS")
        to = args.get("destination")
        if to is not None:
            if not isinstance(to, dict) or set(to) != {"x", "y"} or any(isinstance(v, bool) or not isinstance(v, int) for v in to.values()):
                raise no("BOT_BAD_TOOL_ARGUMENTS")
            if (to["x"], to["y"]) not in {(int(c["tiles_x"]), int(c["tiles_y"])) for c in cells(s.state["gameState"]["terrain"])}:
                raise no("BOT_BAD_TOOL_ARGUMENTS")
        if q == "UNIT":
            uid = args.get("unitId")
            if not isinstance(uid, str) or uid not in names.id:
                raise no("BOT_BAD_TOOL_ARGUMENTS")
            if names.owner[uid] != s.player:
                raise no("BOT_UNIT_NOT_OWNED")
            want = lambda a: a["type"] == "move" and a["unit_id"] == names.id[uid] and (to is None or a["path"][-1] == [to["x"], to["y"]])
        elif q == "PRODUCTION":
            place = args.get("propertyId")
            if place is not None and place not in names.place.values():
                raise no("BOT_BAD_TOOL_ARGUMENTS")
            want = lambda a: a["type"] == "build" and (place is None or names.place[tuple(a["at"])] == place)
        else:
            want = lambda a: a["type"] == "power"
        legal = await self._choices(s)
        self._turn(s, version)      # it may have passed meanwhile
        hits = [(i, a) for i, a in enumerate(legal) if want(a)]
        page = [{"optionId": self._offer(s, i, a), "actions": actions_of(a, names), **({"cost": a["cost"]} if "cost" in a else {})} for i, a in hits[cursor:cursor + PAGE]]
        return {"schemaVersion": 1, "version": s.version, "options": page, "nextCursor": cursor + PAGE if cursor + PAGE < len(hits) else None}

    def _offer(self, s, i, a):
        oid = s.option_ids.get(i)
        if oid is None or oid not in s.options:
            oid = s.option_ids[i] = "opt_" + secrets.token_urlsafe(12)
            s.options[oid] = a
        s.options.move_to_end(oid)
        while len(s.options) > KEPT_OPTIONS:
            s.options.popitem(last=False)
        return oid

    def _option(self, s, oid):
        a = s.options.get(oid) if isinstance(oid, str) else None
        if a is None:
            raise no("BOT_OPTION_EXPIRED")
        s.options.move_to_end(oid)
        return a

    async def preview(self, s, body, entry):
        version = self._version(self._fields(body, "expectedVersion", "optionId"))
        if not isinstance(body.get("optionId"), str):
            raise bad()
        self._turn(s, version)
        a = self._option(s, body["optionId"])
        doc = {"actions": actions_of(a, Names(s.state, self.terrain))}
        if "damage" in a:
            span = lambda v: {"min": v[0], "max": v[1]} if v else None
            doc.update({"attackDamage": span(a["damage"]), "counterDamage": span(a["counter"])} if a["damage"] else {"enemyHpUnknown": True})
        else:
            after = (await self._legal(self._request(s, after=plain(a))))["state"]
            doc.update(projectedBattlefield=board(after, s.player, s.player, s.ctx, self.tables), estimated=True)
        return {"schemaVersion": 1, "version": version, "preview": doc}

    # submissions
    async def submit(self, s, body, entry):
        self._fields(body, "submissionId", "expectedVersion", "workerId", "generation", "optionId", "operation")
        sid, version = self._name(body.get("submissionId")), self._version(body)
        self._name(body.get("workerId")), self._whole(body.get("generation"))
        if ("optionId" in body) == ("operation" in body):
            raise bad()
        choice = body.get("optionId", body.get("operation"))
        if not isinstance(choice, str) or len(choice) > 256 or ("operation" in body and choice not in ("END_TURN", "RESIGN")):
            raise bad()
        decision = (version, "optionId" in body, choice)
        old = s.receipts.get(sid)
        if old:
            if old[0] != decision:
                raise no("BOT_IDEMPOTENCY_CONFLICT")
            await self._settled(s)
            return self._confirm(s, sid, old[1], True)
        self._holds(s, body)
        self._turn(s, version)
        if choice == "RESIGN" and "operation" in body:
            raise no("BOT_ACTION_REJECTED")
        action = plain(self._option(s, choice)) if "optionId" in body else {"type": "end_turn"}
        # Nothing awaited from the checks to here: one position takes one submission.
        s.fut.set_result(action)
        s.bump()
        s.receipts[sid] = (decision, s.version)
        while len(s.receipts) > KEPT_RECEIPTS:
            s.receipts.popitem(last=False)
        if action["type"] == "end_turn":
            s.deadline = None
        else:
            s.settling, s.shown = True, False
        s.touch(self.clock())
        committed = s.version
        if s.settling:
            await self._settled(s)
            return self._confirm(s, sid, committed, False)
        # The board as the opponent's turn begins (its income, repairs and supplies), even if that turn is over by now.
        then = copy.copy(s)
        then.fut = None
        then.state = (await self._legal(self._request(then, after=action)))["state"]
        if s.version == committed and not s.over:
            s.state = then.state
        return self._confirm(then, sid, committed, False)

    def _confirm(self, s, sid, committed, again):
        return {"schemaVersion": 1, "submissionId": sid, "committedVersion": committed, "duplicate": again, "observation": self._observe(s)}

    def receipt(self, s, sid):
        got = s.receipts.get(sid)
        if not got:
            raise Refused(404, "BOT_SUBMISSION_NOT_FOUND")
        return {"schemaVersion": 1, "submissionId": sid, "status": "COMMITTED", "committedVersion": got[1], "version": s.version}


def plain(a):
    """A listed action as the referee takes it."""
    return {k: v for k, v in a.items() if k not in ("cost", "damage", "counter")}


def routes(app, api):
    app.router.add_route("*", PREFIX + "/{tail:.*}", api.handle)
