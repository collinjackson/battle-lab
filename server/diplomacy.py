"""Arena diplomacy log: free-for-all bots' messages, pacts and broken pacts, one list per game.

The Arena runner sends them as team-chat lines with "kind": "diplomacy" (open press: private
messages are public here, marked from A to B):
    {"kind": "diplomacy", "event": "message" | "pacts" | "betrayal" | "result", "game", "turn", "day", "pid",
     "name", "co", "text", "to": "all" | [names], "to_pids", "pacts": [{"pid", "name", "terms"}], "dropped",
     "victims", "result": {"cooperation", "team_a_won", "winners", "survivors", "survivors_n", ...}}
A game's result entry also goes in the index row, so ?games=1 is the table for tuning the knob.
They're kept apart from the team chat, numbered per game, saved to the store (diplomacy/GAME.json,
and diplomacy/index.json listing the games), and served as /exhibition-diplomacy.json.
"""
import json
import threading
import time

KEYS = ("kind", "event", "game", "turn", "day", "pid", "name", "co", "text", "to", "to_pids", "pacts", "dropped", "victims", "result")
EVENTS = ("message", "pacts", "betrayal", "result")
GAMES_KEPT = 200   # in the index; each game's own file stays


def entry(m):
    """The fields kept of a team-chat line that is a diplomacy entry, or None."""
    if not isinstance(m, dict) or m.get("kind") != "diplomacy" or m.get("event") not in EVENTS:
        return None
    e = {k: m[k] for k in KEYS if k in m}
    if not isinstance(e.get("text"), str) or not e["text"].strip() or e.get("game") is None:
        return None
    e["text"] = e["text"][:400]
    if e.get("to") is not None and e["to"] != "all":
        if not isinstance(e["to"], list):
            return None
        e["to"] = [str(x)[:60] for x in e["to"][:15]]
    for k in ("pacts", "dropped", "victims", "to_pids"):
        if k in e and not isinstance(e[k], list):
            del e[k]
    if "result" in e and not isinstance(e["result"], dict):
        del e["result"]
    return e


class Log:
    def __init__(self, store):
        self.store = store
        self.games = {}   # str(game) -> [entries, each with "seq"]
        self.lock = threading.Lock()
        self.index = None

    def _load(self, game):
        g = str(game)
        if g not in self.games:
            try:
                self.games[g] = json.loads(self.store.read(f"diplomacy/{g}.json") or "[]")
            except Exception:
                self.games[g] = []
            for k in list(self.games)[:-4]:   # memory: the newest few games
                if k != g:
                    del self.games[k]
        return self.games[g]

    def add(self, e):
        """Adds an entry (not one already kept: the runner resends a game's chat on reconnecting).
        The entry with its seq, or None. Saves the game's list (call off the event loop)."""
        with self.lock:
            lst = self._load(e["game"])
            if any({k: v for k, v in x.items() if k not in ("seq", "at")} == e for x in lst[-300:]):
                return None
            e = {**e, "seq": (lst[-1]["seq"] if lst else 0) + 1, "at": round(time.time(), 1)}
            lst.append(e)
            self.store.write(f"diplomacy/{e['game']}.json", json.dumps(lst))
            idx = self._index()
            row = next((r for r in idx if str(r["game"]) == str(e["game"])), None)
            if row is None:
                row = {"game": e["game"], "entries": 0}
                idx.append(row)
            row.update(entries=len(lst), day=e.get("day"), betrayals=sum(1 for x in lst if x.get("event") == "betrayal"))
            if e.get("event") == "result" and e.get("result"):
                row["result"] = e["result"]   # the cooperation knob and the outcome, for tuning
            del idx[:-GAMES_KEPT]
            self.store.write("diplomacy/index.json", json.dumps(idx))
            return e

    def _index(self):
        if self.index is None:
            try:
                self.index = json.loads(self.store.read("diplomacy/index.json") or "[]")
            except Exception:
                self.index = []
        return self.index

    def doc(self, game=None, after=0):
        """A game's entries after seq `after` (the newest game in the log without one)."""
        with self.lock:
            if game is None:
                idx = self._index()
                game = idx[-1]["game"] if idx else None
            if game is None:
                return {"game": None, "entries": [], "seq": 0}
            lst = self._load(game)
            return {"game": game, "entries": [x for x in lst if x["seq"] > after], "seq": lst[-1]["seq"] if lst else 0}

    def games_doc(self):
        with self.lock:
            return {"games": list(reversed(self._index()))}
