"""A fog-of-war game as an AWBW spectator sees it: the only board of a fog game that leaves the relay.

What the relay gets for a fog game is not a spectator's view. AWBW's replay API (load_replay.php)
returns the whole game: every unit, hidden or not, with `fog_array` holding the vision of the
player to move, not a spectator's (libaw's replay checker reads every unit from these records and
matches `fog_array` to the mover's vision; a cached fog-league record, game 1757162 day 4, lists all
9 enemy units outside the mover's sight). So nothing from those records reaches a page as it came.

A spectator of a fog game owns nothing, so they see no tile: no unit, and no property out of sight
(libaw's fog rules, `fog::player_view`, for a viewer with no units and no properties). What they do
see, and all the board here keeps:

- the map's terrain, with every City, Base, Airport, Port, Com Tower and Lab shown neutral, and
  every missile silo shown empty (whether one was fired can't be seen);
- each HQ and its owner (AWBW shows those through fog), with no capture under way;
- the day, the weather, whose turn it is, the players' COs and power meters (shown to everyone in a
  fog game), who is eliminated, and the game's end once it's over;
- `sight`: [], so the board is shaded everywhere (libaw's viewer, docs/storyboard.md).

No units, no steps (every action of a turn is a unit's or reveals one: a capture, a build, a
supply), no funds. Built field by field from a whitelist, then checked again (`check`): anything
it can't vouch for raises, and the caller shows no board at all. Fail closed.
"""
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Properties whose owner a spectator can't see in fog (libaw fog::player_view); an HQ keeps its owner.
HIDDEN_OWNER = {"City", "Base", "Airport", "Port", "ComTower", "Lab"}
SIGHT = []   # the tiles an AWBW spectator sees in a fog game: none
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


def spectator_board(sb, table):
    """The storyboard sb (libaw's, of a fog game's turn, with everything in it) as an AWBW spectator
    sees it. Raises ValueError if anything can't be judged."""
    s = sb.get("start")
    if not isinstance(s, dict) or not isinstance(s.get("terrain"), list) or not isinstance(s.get("buildings"), list):
        raise ValueError("no board")
    w, h = int(s["width"]), int(s["height"])
    neutral, empty = _neutral(table), _silo_empty(table)

    def shown(tid, owner):
        """(tile, owner) as a spectator sees a property: neutral, silos empty, an HQ as it is."""
        k = _kind(table, tid)
        if k in HIDDEN_OWNER:
            return neutral[k], None
        if k == "HQ":
            if owner is None:
                raise ValueError("an HQ with no owner")
            return int(tid), int(owner)
        if k == "Missile":
            if empty is None:
                raise ValueError("no empty silo tile")
            return empty, None   # whether a silo was fired can't be seen: every silo shows empty
        if owner is not None:
            raise ValueError(f"an owned {k or 'tile'} at no known kind")   # e.g. a Megabase: show nothing
        return int(tid), None

    terrain = [shown(t, None)[0] if _kind(table, t) not in ("HQ", None) else int(t) for t in s["terrain"]]
    if len(terrain) != w * h or any(_kind(table, t) == "HQ" for t in terrain):
        raise ValueError("terrain")
    buildings = []
    for b in s["buildings"]:
        x, y, info = int(b[0]), int(b[1]), b[2]
        tid, owner = shown(info["terrain"], info.get("owner"))
        buildings.append([x, y, {"capture": 20, "owner": owner, "terrain": tid}])
    start = {k: s[k] for k in START_KEYS if k in s}
    players = []
    for p in s.get("players") or []:
        q = {k: p[k] for k in PLAYER_KEYS if k in p}
        q["funds"] = 0
        q["power_attack"] = 0
        players.append(q)
    start.update({"terrain": terrain, "buildings": buildings, "players": players, "units": {}, "fog": True, "partial": True,
                  "move_override": {}, "haunted": [], "lab_units": [], "quotas": [], "weather_seed": 0})
    doc = {k: sb[k] for k in DOC_KEYS if k in sb}
    doc.update({"start": start, "steps": [], "sight": list(SIGHT), "fogged": True})
    if isinstance(sb.get("over"), dict):
        o = sb["over"]
        doc["over"] = {"winners": list(o.get("winners") or []), "losers": list(o.get("losers") or []), "message": o.get("message")}
    check(doc, table)
    return doc


def check(doc, table):
    """Raise ValueError unless doc shows nothing a spectator can't see."""
    s = doc.get("start") or {}
    if doc.get("steps") or s.get("units") or doc.get("sight") != SIGHT or not doc.get("fogged") or not s.get("fog"):
        raise ValueError("a fogged board with units, steps or sight")
    if any(p.get("funds") for p in s.get("players") or []):
        raise ValueError("funds shown")
    for x, y, b in s.get("buildings") or []:
        k = _kind(table, b["terrain"])
        if b.get("owner") is not None and k != "HQ":
            raise ValueError("an owner shown out of sight")
        if b.get("capture") != 20:
            raise ValueError("a capture shown")
    for tid in [t for t in s.get("terrain") or []] + [b[2]["terrain"] for b in s.get("buildings") or []]:
        t = table.get(int(tid)) or {}
        if t.get("building") in HIDDEN_OWNER and not str(t.get("name", "")).startswith("Neutral"):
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
