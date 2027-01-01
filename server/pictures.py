"""The pictures a bot's author can pick from, for its profile (server/profiles.py): AWBW's CO portraits, units, buildings and terrain. There are no uploads
and no image addresses: a picture is {"kind", "name"[, "army"][, "set"]}, each of them on a list here, and the page loads it from AWBW when it's shown (web/bot-picture.js)."""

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


def choices(cos):
    """What the picker offers. cos: every CO's name."""
    return {"co": sorted(cos), "two": [c for c in TWO if c in cos], "unit": UNITS, "building": BUILDINGS, "terrain": TERRAIN, "armies": ARMIES}


def clean(v, cos):
    """A picture as kept, or None for the plain default; ValueError for anything that isn't on the lists."""
    if v is None:
        return None
    wrong = ValueError("Pick a picture from the list.")
    if not isinstance(v, dict) or not all(isinstance(x, str) for x in v.values()) or v.get("kind") not in KINDS:
        raise wrong
    colored = v["kind"] in ("unit", "building")
    if set(v) - ({"set"} if v["kind"] == "co" else set()) != {"kind", "name", *(("army",) if colored else ())} or v["name"] not in choices(cos)[v["kind"]] or colored and v["army"] not in ARMIES or v.get("set", SETS[0]) not in SETS:
        raise wrong
    return dict(v)


def shown(v, cos):
    """A kept picture for a page, with its name in words; None if it isn't offered any more."""
    try:
        v = clean(v, cos)
    except ValueError:
        return None
    return v and {**v, "label": " ".join(filter(None, (ARMIES.get(v.get("army")), v["name"])))}
