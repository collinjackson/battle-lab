"""Why a bot's turn ended early, or what was done instead of a move it couldn't make, as the public replay says it.

The strike log (playtest/strikes/ID.jsonl, docs/playtest-bots.md) is the operator's: the referee's message, the
action, the turn file. A replay's turn gets only a short note made from it here: turn["cut"] =
{"kind": "illegal" | "late" | "error", "why": plain words after the bot's name, "step": the action's number in the
turn, or null}. A refused action that didn't end the turn is in turn["swaps"] instead: [{"kind", "why", "step",
"did": "waited" (the unit waits) | "ignored" (nothing happens), "at": the turn's steps by then, or null}]. A strike
with no "did" is from before moves were replaced, and ended the turn. Every word of "why" is this file's own: nothing the bot or the referee wrote is ever copied.
"""
import gzip, json

NOT_ALLOWED = "sent an action that isn't allowed"
SEA = {28, 33}                       # terrain ids: Sea and Reef, where only a Cruiser or a Carrier unloads
UNLOADS_AT_SEA = {"Cruiser", "Carrier"}
DOES = {"wait": "tried to move a unit where it can't go", "attack": "tried an attack that isn't allowed",
        "attack_seam": "tried an attack on a Pipe Seam that isn't allowed", "capture": "tried a capture that isn't allowed",
        "load": "tried to load a unit where that isn't allowed", "join": "tried to join two units that can't join",
        "supply": "tried a supply that isn't allowed", "hide": "tried to hide a unit that can't hide there",
        "unhide": "tried to unhide a unit that isn't hidden", "delete": "tried to delete a unit where that isn't allowed",
        "launch": "tried a missile launch that isn't allowed", "repair": "tried a repair that isn't allowed",
        "unload": "tried to unload a unit where that isn't allowed"}


def _dict(x):
    return x if isinstance(x, dict) else {}


def _at_sea(action, start):
    """Whether an unload was refused because the transport is at sea."""
    u = _dict(_dict(start.get("units")).get(str(action.get("unit_id"))))
    path = action.get("path")
    end = (path[-1] if path else None) if isinstance(path, list) else action.get("to")
    if end is None:
        end = [u.get("x"), u.get("y")]
    try:
        (x, y), w = (int(v) for v in end), int(start["width"])
        return bool(u) and u.get("kind") not in UNLOADS_AT_SEA and 0 <= x < w and y >= 0 and start["terrain"][y * w + x] in SEA
    except (KeyError, IndexError, TypeError, ValueError):
        return False


def why(row, start, hide=False):
    """The words after the bot's name. hide: a fog game still being played, so nothing about the action."""
    kind, msg, a = row.get("kind"), str(row.get("message") or ""), _dict(row.get("action"))
    if kind == "late":
        return "didn't answer in time"
    if kind != "illegal":
        return ("sent an answer that isn't an action" if msg in ("not an action", "reply too large") else
                "answered with an error" if msg.startswith("status ") else "couldn't be reached")
    if hide:
        return NOT_ALLOWED
    if a.get("type") == "build":
        return "tried to build a unit where or when that isn't allowed"
    if a.get("type") == "power":
        return "tried to use a CO power that wasn't ready"
    if a.get("type") != "move":
        return NOT_ALLOWED
    then = _dict(a.get("then")).get("type")
    if then == "unload" and _at_sea(a, start):
        return "tried to unload a unit at sea, which isn't allowed"
    return DOES.get(then, NOT_ALLOWED) if isinstance(then, str) else NOT_ALLOWED


def _turn_of(turns, row):
    """The index of a strike's turn: the referee's own number when it gave one, else its day and seat. None unless
    the turn there is that seat's on that day (the log also holds games that were started over)."""
    def fits(t):
        return isinstance(t, dict) and str(t.get("player")) == str(row.get("seat")) and t.get("day") == row.get("day")
    i = _dict(row.get("ref")).get("turn")
    if isinstance(i, int):
        return i if 0 <= i < len(turns) and fits(turns[i]) else None
    return next((k for k, t in enumerate(turns) if fits(t)), None)


def annotate(doc, rows, live=False):
    """Puts the notes on a game storyboard's turns, in place: (the turns cut short, [{"turn", "day", "seat"}]; whether
    there was any note)."""
    turns = doc.get("turns") if isinstance(doc, dict) else None
    out, seen = {}, set()
    for row in rows if isinstance(turns, list) else []:
        i = _turn_of(turns, row)
        if i is None or i in out:
            continue
        if i not in seen:   # a game noted before is noted afresh
            seen.add(i)
            turns[i].pop("swaps", None)
        start, ref, did = _dict(turns[i].get("start")), _dict(row.get("ref")), row.get("did")
        step, at = (x if isinstance(x, int) else None for x in (ref.get("step"), row.get("story_step", ref.get("story_step"))))
        note = {"kind": row.get("kind"), "why": why(row, start, live and bool(start.get("fog"))), "step": step}
        if did in ("waited", "ignored"):
            unit = _dict(row.get("action")).get("unit_id") if did == "waited" and not (live and start.get("fog")) else None
            turns[i].setdefault("swaps", []).append({**note, "did": did, "at": at, **({"unit": unit} if type(unit) is int else {})})
            continue
        turns[i]["cut"] = note
        out[i] = {"turn": i, "day": turns[i].get("day"), "seat": str(row.get("seat"))}
    return [out[i] for i in sorted(out)], bool(seen)


def noted(data, rows, live=False):
    """(a gzipped game storyboard with its notes, the turns cut short)."""
    if not rows:
        return data, []
    try:
        doc = json.loads(gzip.decompress(data))
    except (OSError, ValueError, EOFError):
        return data, []
    cuts, any_note = annotate(doc, rows, live)
    return (gzip.compress(json.dumps(doc, separators=(",", ":")).encode(), 6) if any_note else data), cuts
