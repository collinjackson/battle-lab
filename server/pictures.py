"""The pictures a bot's author can pick from, for its profile (server/profiles.py): AWBW's CO portraits, units, buildings and terrain. There are no uploads
and no image addresses: a picture is {"kind", "name"[, "army"][, "set"][, "on"]}, each of them on a list here, and the page loads it from AWBW when it's shown (web/bot-picture.js)."""

KINDS = ("co", "unit", "building", "terrain")
UNITS = ("Infantry", "Mech", "Recon", "APC", "Tank", "Md.Tank", "Neotank", "Mega Tank", "Artillery", "Rocket", "Anti-Air", "Missile", "Piperunner", "B-Copter", "T-Copter", "Fighter",
         "Bomber", "Stealth", "Black Bomb", "Battleship", "Carrier", "Cruiser", "Sub", "Lander", "Black Boat")
BUILDINGS = ("HQ", "City", "Base", "Airport", "Port", "Lab", "Com Tower")
TERRAIN = ("Plain", "Mountain", "Wood", "Road", "Bridge", "River", "Sea", "Reef", "Shoal", "Pipe", "Pipe Seam", "Missile Silo", "Teleport Tile")
ARMIES = {"os": "Orange Star", "bm": "Blue Moon", "ge": "Green Earth", "yc": "Yellow Comet", "bh": "Black Hole", "rf": "Red Fire", "gs": "Grey Sky", "bd": "Brown Desert",
          "ab": "Amber Blossom", "js": "Jade Sun", "ci": "Cobalt Ice", "pc": "Pink Cosmos", "tg": "Teal Galaxy", "pl": "Purple Lightning", "ar": "Acid Rain", "wn": "White Nova",
          "aa": "Azure Asteroid", "ne": "Noir Eclipse", "sc": "Silver Claw", "uw": "Umber Wilds"}

SETS = ("aw2", "ds")        # AWBW's two sets of CO portraits. A picture without one shows the first that there is
TWO = ("Adder", "Andy", "Colin", "Drake", "Eagle", "Flak", "Grit", "Hachi", "Hawke", "Jess", "Kanbei", "Lash", "Max", "Nell", "Olaf", "Sami", "Sensei", "Sonja")        # the COs with a portrait in both, checked once (2027-01-01)


# The terrain that a unit can stand on in its picture ("on"); the first is the one it has without an "on" (the page knows that one too, web/bot-picture.js).
# No Teleport Tile: it is black, like the units' outlines.
LAND = ("Plain", "Wood", "Road", "Bridge", "Shoal", "Missile Silo")
ON = {u: tuple(t for t in TERRAIN if t != "Teleport Tile") if u in ("B-Copter", "T-Copter", "Fighter", "Bomber", "Stealth", "Black Bomb")
      else ("Sea", "Reef", "Shoal") if u in ("Lander", "Black Boat") else ("Sea", "Reef") if u in ("Battleship", "Carrier", "Cruiser", "Sub")
      else (*LAND, "Mountain", "River") if u in ("Infantry", "Mech") else ("Plain", "Pipe", "Pipe Seam") if u == "Piperunner" else LAND for u in UNITS}


def which(v):
    """(CO, set) of a picture that is a CO's portrait, else None. The set only tells two apart where there are two."""
    return (v["name"], v.get("set", SETS[0]) if v["name"] in TWO else SETS[0]) if isinstance(v, dict) and v.get("kind") == "co" and "name" in v else None


def spare(had, cos, choose):
    """A CO's portrait for a bot without a picture, by choose(list): of a CO that none of these pictures (had) shows; else a portrait that none shows; else any. None without COs."""
    all_ = [{"kind": "co", "name": c, **s} for c in sorted(cos) for s in ({}, *([{"set": "ds"}] if c in TWO else ()))]
    taken = {x for v in had if (x := which(v))}
    names = {n for n, _ in taken}
    some = [v for v in all_ if v["name"] not in names] or [v for v in all_ if which(v) not in taken] or all_
    return dict(choose(some)) if some else None


def choices(cos):
    """What the picker offers. cos: every CO's name."""
    return {"co": sorted(cos), "two": [c for c in TWO if c in cos], "unit": UNITS, "building": BUILDINGS, "terrain": TERRAIN, "on": ON, "armies": ARMIES}


def clean(v, cos):
    """A picture as kept, or None for the plain default; ValueError for anything that isn't on the lists."""
    if v is None:
        return None
    wrong = ValueError("Pick a picture from the list.")
    if not isinstance(v, dict) or not all(isinstance(x, str) for x in v.values()) or v.get("kind") not in KINDS:
        raise wrong
    colored = v["kind"] in ("unit", "building")
    if set(v) - {"co": {"set"}, "unit": {"on"}}.get(v["kind"], set()) != {"kind", "name", *(("army",) if colored else ())} or v["name"] not in choices(cos)[v["kind"]] or colored and v["army"] not in ARMIES or v.get("set", SETS[0]) not in SETS or "on" in v and v["on"] not in ON[v["name"]]:
        raise wrong
    return dict(v)


def shown(v, cos):
    """A kept picture for a page, with its name in words; None if it isn't offered any more. A unit whose terrain isn't has its usual one."""
    if isinstance(v, dict) and v.get("kind") == "unit" and "on" in v and v["on"] not in ON.get(v.get("name"), ()):
        v = {k: x for k, x in v.items() if k != "on"}
    try:
        v = clean(v, cos)
    except ValueError:
        return None
    on = v and v.get("on")
    return v and {**v, "label": " ".join(filter(None, (ARMIES.get(v.get("army")), v["name"], on and f"on {'the' if on == 'Sea' else 'a'} {on}")))}
