"""A playtest's COs, and "Bot's choice": the player's bot picks its CO before the game (docs/bot-api.md, "COs").

A playtest's "cos" has one entry a player: a CO, or "Bot's choice: Tier N" for tier N and every weaker one (higher numbers).
The tiers are AWBW's own lists (https://awbw.amarriner.com/co_tiers.php), so they aren't in this repo: deploy/relay.sh puts them in
server/co-tiers.json. Without that file nobody can ask for a choice.
"""
import hashlib, json, pathlib, re

PATH = pathlib.Path(__file__).parent / "co-tiers.json"
CHOICE = re.compile(r"Bot's choice: Tier ([0-4])")
TIERS = ("0", "1", "2", "3", "4")
LISTS = ("Standard", "Fog of War", "High Funds", "High Funds Fog")
DEFAULT = "Andy"
STANDARD = {"funds": 1000, "fog": False}      # the rules of every rated game
RATED = (1, 2)       # the tiers that a rated pair may be for, drawn evenly (server/practice.py, "picks")


def tier_of(co):
    """The tier of a "Bot's choice" entry, else None."""
    m = CHOICE.fullmatch(co) if isinstance(co, str) else None
    return int(m[1]) if m else None


def choices(cos):
    return [i for i, c in enumerate(cos or ()) if tier_of(c) is not None]


def clean(doc):
    """The lists as this server keeps them ({"high_funds_min", "lists": {name: {"0": [CO, ...], ...}}}); ValueError when one is missing."""
    lists = {k: {t: [str(c) for c in doc["lists"][k][t]] for t in TIERS} for k in LISTS}
    if not all(all(v.values()) for v in lists.values()) or int(doc["high_funds_min"]) < 1:
        raise ValueError("an empty tier")
    return {"high_funds_min": int(doc["high_funds_min"]), "lists": lists}


def load(path=PATH):
    try:
        return clean(json.loads(pathlib.Path(path).read_text()))
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _rows(tiers, rules):
    """The list for these rules."""
    high = rules["funds"] >= tiers["high_funds_min"]
    return tiers["lists"][("High Funds Fog" if high else "Fog of War") if rules["fog"] else "High Funds" if high else "Standard"]


def offered(tiers, tier, rules, cos):
    """The COs of a tier and the weaker ones, strongest first, on the list for these rules; cos: those that can be played."""
    rows = _rows(tiers, rules)
    return [c for t in TIERS[tier:] for c in rows[t] if c in cos]


def choice(tier):
    """The "Bot's choice" entry of a tier."""
    return f"Bot's choice: Tier {tier}"


def default(offer):
    return DEFAULT if DEFAULT in offer else offer[0]


def drawn(tiers, rules, offer, seed):
    """What a bot plays that had a choice and picked nothing: one of the strongest tier on offer, drawn with the game's secret seed, so a relay that takes over draws the same."""
    for row in _rows(tiers, rules).values() if tiers else ():
        if best := sorted(c for c in row if c in offer):
            return best[int.from_bytes(hashlib.sha256(f"co/{seed}".encode()).digest()[:8], "big") % len(best)]
    return default(offer)


def order_of(cos, known):
    """A bot's own list of COs, the one to take first at the top, as kept; ValueError if it isn't one. known: the COs there are."""
    if not isinstance(cos, list) or not all(isinstance(c, str) and c in known for c in cos) or len(set(cos)) != len(cos):
        raise ValueError("The COs: different ones from the list.")
    return list(cos)


def preferred(order, offer):
    """The first of these COs on offer, or None: how our own bots pick, and a bot that can't be asked."""
    return next((c for c in order if c in offer), None)


if __name__ == "__main__":      # deploy/relay.sh: co_pick.py SOURCE OUT
    import sys
    pathlib.Path(sys.argv[2]).write_text(json.dumps(clean(json.loads(pathlib.Path(sys.argv[1]).read_text())), separators=(",", ":")))
