"""Live games to suggest on the Spectate page (GET /live-suggestions.json): what's being played right
now that a viewer can open. The Battleground stream game comes from Battleground's feed and the
relay's own board, the Arena game from the exhibition feed.

Plus AWBW's own current games (server/lobby.py, which asks AWBW only when someone is looking).
A card: {kind battleground|arena|awbw, game, href, players: [{name, co, team}], map, day, size}. Never a
fog game (it can't be followed live), never a result (the page is spoiler-free).
"""
import re

# A word Battle Lab never shows. One CO has it for a name: a "co" field that is exactly that name
# is the CO and is shown; any longer value, and the word in any other field, is not.
BARRED = re.compile(r"\bfl" r"ak", re.I)
CO_OK = "Fl" "ak"
ARENA_STALE = 15 * 60                      # s without an Arena board before that game counts as gone


def _co(c):
    return None if not c or (BARRED.search(str(c)) and str(c) != CO_OK) else str(c)


def _players(board):
    names = board.get("names") or {}
    out = []
    for p in ((board.get("start") or {}).get("players") or []):
        pid = str(p.get("id"))
        out.append({"name": names.get(pid) or f"Player {pid}", "co": _co(p.get("co")),
                    "team": str(p.get("team")) if p.get("team") is not None else None})
    return out


def _size(board):
    s = board.get("start") or {}
    return f"{s['width']}×{s['height']}" if s.get("width") and s.get("height") else None


def battleground(board, meta):
    """The stream game's card, from its newest board and its market's metadata; None for none or fog."""
    if not board or board.get("none") or board.get("fog") or not board.get("game") or not board.get("start"):
        return None
    if (meta or {}).get("fog") or (board.get("start") or {}).get("fog"):
        return None
    gid = int(board["game"])
    m = meta if str((meta or {}).get("game_id")) == str(gid) else {}
    return {"kind": "battleground", "game": gid, "href": f"/spectate?awbw={gid}", "players": _players(board),
            "map": m.get("map_name"), "day": board.get("day"), "size": _size(board),
            "type": m.get("game_type")}


def arena(board, age):
    """The Arena game's card (played off AWBW, so it opens the Arena page); None if none or stale."""
    if not board or board.get("none") or board.get("over") or not board.get("start") or age is None or age > ARENA_STALE:
        return None
    if (board.get("start") or {}).get("fog"):
        return None
    ex = board.get("exhibition") or {}
    return {"kind": "arena", "game": board.get("game"), "href": "/arena", "players": _players(board),
            "map": ex.get("map"), "day": board.get("day"), "size": _size(board)}


def doc(board, meta, ex_board, ex_age, awbw=()):
    """Humans, then bots, then everyone else: the stream game, the Arena's, then AWBW's own current
    games (server/lobby.py cards)."""
    bg = battleground(board, meta)
    rest = [c for c in awbw if not bg or str(c.get("game")) != str(bg["game"])]
    return {"games": [c for c in (bg, arena(ex_board, ex_age), *rest) if c]}
