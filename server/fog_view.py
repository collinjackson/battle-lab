"""A fog-of-war game as an AWBW spectator sees it: the only board of a fog game that leaves the relay.

What the relay gets for a fog game is not a spectator's view. AWBW's replay API (load_replay.php)
returns the whole game: every unit, hidden or not, with `fog_array` holding the vision of the
player to move, not a spectator's (libaw's replay checker reads every unit from these records and
matches `fog_array` to the mover's vision; a cached fog-league record, game 1757162 day 4, lists all
9 enemy units outside the mover's sight). So nothing from those records reaches a page as it came.

Two views, chosen by the relay's stream-config.json ("fog_view"; MODES, default DEFAULT_MODE):

- "none": the spectator sees no tile. The map's terrain, every City, Base, Airport, Port, Com Tower
  and Lab neutral, every silo empty, each HQ and its owner with no capture under way, and `sight`:
  [] (the board shaded everywhere).
- "both": what every living player (every team) can see at once, by libaw's fog rules
  (`awbw-replay --vision`: unit vision, terrain, weather, CO powers, forests and reefs): `sight` is
  the intersection of their visions. Units on those tiles show, except dived Subs and hidden
  Stealths (never) and cargo (never); an enemy Sonja's HP stays "?". Properties on those tiles show
  their owner and capture; elsewhere as in "none". If any player's vision is missing, "none".

Both: the day, the weather, whose turn it is, the COs and power meters, who is eliminated, the
game's end once it's over. No steps (a turn's actions happen in and out of sight), no funds. Built
field by field from a whitelist, then checked again (`check`): anything it can't vouch for raises,
and the caller shows no board at all. Fail closed.
"""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Properties whose owner a spectator can't see in fog (libaw fog::player_view); an HQ keeps its owner.
HIDDEN_OWNER = {"City", "Base", "Airport", "Port", "ComTower", "Lab"}
MODES = ("none", "both")   # what a spectator sees in fog: nothing, or what every player sees at once
DEFAULT_MODE = "none"
# A visible unit's fields (an enemy's fuel and ammo show in AWBW; cargo never does).
UNIT_KEYS = ("id", "kind", "owner", "x", "y", "hp", "fuel", "ammo", "moved", "stunned")
# A player's fields a spectator may see (funds are hidden; the CO meter shows in fog, as on AWBW).
PLAYER_KEYS = ("id", "co", "team", "order", "eliminated", "power", "meter", "cop_cost", "scop_cost")
# The board's rules and turn: nothing about any unit or property.
START_KEYS = ("width", "height", "day", "current", "weather", "weather_setting", "fog", "powers", "dives", "deletes",
              "seams", "funds_per_property", "capture_limit", "unit_limit", "banned", "campaign")
DOC_KEYS = ("format", "version", "day", "player", "names", "countries", "game", "turn", "live", "own")

_TABLE = {}


def terrain_table(path=None):
    """libaw's terrain table ({id: {name, kind, building}}, data/terrain.json), as ints."""
    p = Path(path) if path else Path(os.environ.get("LIBAW_WEB", ROOT / "vendor/libaw")) / "data/terrain.json"
    if str(p) not in _TABLE:
        raw = json.loads(p.read_text())
        _TABLE[str(p)] = {int(k): v for k, v in raw.items()}
    return _TABLE[str(p)]


def _neutral(table):
    """{building kind: the neutral tile id of that kind} (the lowest id, as libaw's owned_tile picks)."""
    out = {}
    for tid in sorted(table):
        t = table[tid]
        if t.get("building") and str(t.get("name", "")).startswith("Neutral"):
            out.setdefault(t["building"], tid)
    return out


def _silo_empty(table):
    ids = [tid for tid in sorted(table) if "Missile Silo" in str(table[tid].get("name")) and "Empty" in str(table[tid].get("name"))]
    return ids[0] if ids else None


def _kind(table, tid):
    """A tile's building kind ("City", "HQ", "Missile" for a silo, ...), None for none. Unknown: raises."""
    t = table.get(int(tid))
    if t is None:
        raise ValueError(f"unknown terrain {tid}")
    return t.get("building") or ("Missile" if "Missile Silo" in str(t.get("name")) else None)


def both_sight(start, vision):
    """The tiles every living player (and so every team) sees: the intersection of their visions
    ({player id: per-tile counts, row-major}, from awbw-replay --vision). None if any is missing."""
    w, h = int(start["width"]), int(start["height"])
    living = [p for p in start.get("players") or [] if not p.get("eliminated")]
    if not living or not isinstance(vision, dict):
        return None
    grids = [vision.get(str(p["id"])) for p in living]
    if any(not isinstance(g, list) or len(g) != w * h for g in grids):
        return None
    return [[i % w, i // w] for i in range(w * h) if all(g[i] for g in grids)]


def spectator_board(sb, table, mode=DEFAULT_MODE, vision=None):
    """The storyboard sb (libaw's, of a fog game's turn, with everything in it) as an AWBW spectator
    sees it in `mode`. Raises ValueError if anything can't be judged."""
    s = sb.get("start")
    if not isinstance(s, dict) or not isinstance(s.get("terrain"), list) or not isinstance(s.get("buildings"), list):
        raise ValueError("no board")
    w, h = int(s["width"]), int(s["height"])
    sight = (both_sight(s, vision) if mode == "both" else None) or []
    seen = {(x, y) for x, y in sight}
    neutral, empty = _neutral(table), _silo_empty(table)

    def shown(x, y, tid, owner, capture):
        """(tile, owner, capture) as a spectator sees a property: in sight as it is; elsewhere neutral,
        silos empty, an HQ with its owner."""
        k = _kind(table, tid)
        if (x, y) in seen and k:
            return int(tid), (None if owner is None else int(owner)), int(capture if capture is not None else 20)
        if k in HIDDEN_OWNER:
            return neutral[k], None, 20
        if k == "HQ":
            if owner is None:
                raise ValueError("an HQ with no owner")
            return int(tid), int(owner), 20
        if k == "Missile":
            if empty is None:
                raise ValueError("no empty silo tile")
            return empty, None, 20   # whether a silo was fired can't be seen: every silo out of sight shows empty
        if owner is not None:
            raise ValueError(f"an owned {k or 'tile'} at no known kind")   # e.g. a Megabase: show nothing
        return int(tid), None, 20

    terrain = [int(t) if _kind(table, t) in ("HQ", None) else shown(i % w, i // w, t, None, 20)[0] for i, t in enumerate(s["terrain"])]
    if len(terrain) != w * h or any(_kind(table, t) == "HQ" for t in terrain):
        raise ValueError("terrain")
    buildings = []
    for b in s["buildings"]:
        x, y, info = int(b[0]), int(b[1]), b[2]
        tid, owner, cap = shown(x, y, info["terrain"], info.get("owner"), info.get("capture"))
        buildings.append([x, y, {"capture": cap, "owner": owner, "terrain": tid}])
    start = {k: s[k] for k in START_KEYS if k in s}
    players = []
    for p in s.get("players") or []:
        q = {k: p[k] for k in PLAYER_KEYS if k in p}
        q["funds"] = 0
        q["power_attack"] = 0
        players.append(q)
    sonja = {p.get("id") for p in s.get("players") or [] if p.get("co") == "Sonja"}
    units = {}
    for uid, u in (s.get("units") or {}).items():
        if not isinstance(u, dict) or u.get("dived") or u.get("carried_by") is not None or (int(u["x"]), int(u["y"])) not in seen:
            continue
        v = {k: u[k] for k in UNIT_KEYS if k in u}
        v.update({"cargo": [], "carried_by": None, "dived": False})
        if u.get("owner") in sonja:
            v["hp"] = {"lo": 1, "hi": 100}   # her opponents see "?"
        units[str(uid)] = v
    start.update({"terrain": terrain, "buildings": buildings, "players": players, "units": units, "fog": True, "partial": True,
                  "move_override": {}, "haunted": [], "lab_units": [], "quotas": [], "weather_seed": 0})
    doc = {k: sb[k] for k in DOC_KEYS if k in sb}
    doc.update({"start": start, "steps": [], "sight": sight, "fogged": True})
    if isinstance(sb.get("over"), dict):
        o = sb["over"]
        doc["over"] = {"winners": list(o.get("winners") or []), "losers": list(o.get("losers") or []), "message": o.get("message")}
    check(doc, table, sight if mode == "both" else [])
    return doc


def check(doc, table, sight=()):
    """Raise ValueError unless doc shows nothing a spectator can't see: nothing outside `sight` (the
    tiles every player sees; none in mode "none")."""
    s = doc.get("start") or {}
    seen = {(int(x), int(y)) for x, y in sight}
    if doc.get("steps") or not doc.get("fogged") or not s.get("fog") or {(int(x), int(y)) for x, y in doc.get("sight") or []} != seen \
            or not isinstance(doc.get("sight"), list):
        raise ValueError("a fogged board with steps or the wrong sight")
    for u in (s.get("units") or {}).values():
        if not isinstance(u, dict) or not {"x", "y"} <= set(u) or (int(u["x"]), int(u["y"])) not in seen or u.get("dived") or u.get("cargo") or u.get("carried_by") is not None \
                or set(u) - set(UNIT_KEYS) - {"cargo", "carried_by", "dived"}:
            raise ValueError("a unit out of sight, hidden or carried")
    if any(p.get("funds") for p in s.get("players") or []):
        raise ValueError("funds shown")
    for x, y, b in s.get("buildings") or []:
        k = _kind(table, b["terrain"])
        if (int(x), int(y)) in seen:
            continue
        if b.get("owner") is not None and k != "HQ":
            raise ValueError("an owner shown out of sight")
        if b.get("capture") != 20:
            raise ValueError("a capture shown out of sight")
        t = table.get(int(b["terrain"])) or {}
        if t.get("building") in HIDDEN_OWNER and not str(t.get("name", "")).startswith("Neutral"):
            raise ValueError("an owned tile shown out of sight")
    w = int(s.get("width") or 0)
    for i, tid in enumerate(s.get("terrain") or []):
        t = table.get(int(tid)) or {}
        if w and (i % w, i // w) not in seen and t.get("building") in HIDDEN_OWNER and not str(t.get("name", "")).startswith("Neutral"):
            raise ValueError("an owned tile shown")
    extra = set(doc) - set(DOC_KEYS) - {"start", "steps", "sight", "fogged", "over"}
    if extra:
        raise ValueError(f"unvetted fields {sorted(extra)}")
    return True


# Battleground's own figures that fog hides from a spectator: kept out of the relay's copy of its state
# (/bg-state.json) while its game is a fog game.
BG_PLAYER_KEYS = ("pid", "username", "order", "team", "coId", "countriesId", "eliminated", "coPower", "coMaxPower",
                  "coMaxSpower", "coPowerOn", "turnClock")


def bg_state(state):
    """Battleground's state with its board stats cut to what a spectator sees, if its game is a fog game."""
    st = (state or {}).get("stats") or {}
    if not st.get("fog"):
        return state
    keep = {k: st[k] for k in ("gameId", "day", "fog", "currentTurnPid", "historyTurns", "maxDays", "captureLimit") if k in st}
    keep["players"] = [{k: p[k] for k in BG_PLAYER_KEYS if k in p} for p in st.get("players") or []]
    return {**state, "stats": keep}
