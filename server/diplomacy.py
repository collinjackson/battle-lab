"""Arena diplomacy log: free-for-all bots' messages, pacts and broken pacts, one list per game.

The Arena runner sends them as team-chat lines with "kind": "diplomacy" (open press: private
messages are public here, marked from A to B):
    {"kind": "diplomacy", "event": "message" | "pacts" | "betrayal" | "result" | "vote" | "group" | "doc", "game", "turn", "day", "pid",
     "name", "co", "text", "to": "all" | [names], "to_pids", "pacts": [{"pid", "name", "terms"}], "dropped",
     "victims", "result": {"cooperation", "team_a_won", "winners", "survivors", "survivors_n", ...}}
A vote, group or doc entry (the council's, server/council.py) is a line of text and who it's from, nothing else.
A message may have a "tag" (TAGS): what it is in a debate of the council, such as the motion, a word against or the result,
and then "motion", the motion's number.
A game's result entry also goes in the index row, so ?games=1 is the table for tuning the knob.
They're kept apart from the team chat, numbered per game, saved to the store (diplomacy/GAME.json,
and diplomacy/index.json listing the games), and served as /exhibition-diplomacy.json.
"""
import json
import threading
import time

from lease import Fenced

KEYS = ("kind", "event", "game", "turn", "day", "pid", "name", "co", "text", "to", "to_pids", "pacts", "dropped", "victims", "result", "tag", "motion")
LINES = ("vote", "group", "doc")       # the council's news: one line of text each
LINE_KEYS = ("kind", "event", "game", "turn", "day", "pid", "name", "co", "text")
EVENTS = ("message", "pacts", "betrayal", "result") + LINES
TAGS = ("motion", "second", "for", "against", "change", "taken", "kept", "call", "result")   # a message's part in a council debate
GAMES_KEPT = 200   # in the index; each game's own file stays


def unnamed(x):
    """Without any field that says which AI model a bot uses: that's kept back while a game is on (server/council.py)."""
    if isinstance(x, dict):
        return {k: unnamed(v) for k, v in x.items() if "model" not in str(k).lower() and str(k).lower() != "llm"}
    return [unnamed(v) for v in x] if isinstance(x, list) else x


def entry(m):
    """The fields kept of a team-chat line that is a diplomacy entry, or None."""
    if not isinstance(m, dict) or m.get("kind") != "diplomacy" or m.get("event") not in EVENTS:
        return None
    e = unnamed({k: m[k] for k in KEYS if k in m})
    if not isinstance(e.get("text"), str) or not e["text"].strip() or e.get("game") is None:
        return None
    if e["event"] in LINES:
        e = {k: e[k] for k in LINE_KEYS if isinstance(e.get(k), (str, int))}
        for k in ("name", "co"):
            if k in e:
                e[k] = str(e[k])[:60]
        e["text"] = " ".join(e["text"].split())
    e["text"] = e["text"][:400]
    if e.get("to") is not None and e["to"] != "all":
        if not isinstance(e["to"], list):
            return None
        e["to"] = [str(x)[:60] for x in e["to"][:15]]
    for k in ("pacts", "dropped", "victims", "to_pids"):
        if k in e and not isinstance(e[k], list):
            del e[k]
    if e.get("tag") not in TAGS or e["event"] != "message":
        e.pop("tag", None)
    if "tag" not in e or not isinstance(e.get("motion"), int) or isinstance(e["motion"], bool) or not 0 < e["motion"] < 10**6:
        e.pop("motion", None)
    if "result" in e and not isinstance(e["result"], dict):
        del e["result"]
    return e


SAVE_S = 2.0   # GCS takes about one write a second per object, and a turn's chat comes in a burst


class Saver:
    """Saves what changed (`dirty`, object names; _text(name) is an object's text) within save_s, and again what failed."""

    def __init__(self, store, save_s=SAVE_S, log=print):
        self.store, self.save_s, self.log = store, save_s, log
        self.dirty = set()   # object names to save
        self.saving = threading.Lock()   # one save at a time, so an older list never lands last
        self.timer = None
        self.lock = threading.Lock()

    def _later(self, s):
        if self.timer is None:
            self.timer = threading.Timer(s, self.save)
            self.timer.daemon = True
            self.timer.start()

    def save(self):
        """Write what changed since the last save; what fails is tried again. Blocking."""
        with self.saving:
            self._save()

    def _save(self):
        with self.lock:
            if self.timer:
                self.timer.cancel()
            self.timer = None
            docs = {n: self._text(n) for n in self.dirty}
            self.dirty = set()
        for n, text in docs.items():
            try:
                self.store.write(n, text)
            except Fenced:
                return   # deposed: the current instance keeps the log
            except Exception as ex:
                self.log(f"{n} not saved ({type(ex).__name__}); again soon")
                with self.lock:
                    self.dirty.add(n)
                    self._later(5 * self.save_s)


class Log(Saver):
    def __init__(self, store, save_s=SAVE_S, log=print):
        super().__init__(store, save_s, log)
        self.games = {}   # str(game) -> [entries, each with "seq"]
        self.index = None

    def _text(self, name):
        return json.dumps(self.index if name == "diplomacy/index.json" else self.games[name[10:-5]])

    def _load(self, game):
        g = str(game)
        if g not in self.games:
            try:
                self.games[g] = json.loads(self.store.read(f"diplomacy/{g}.json") or "[]")
            except Exception:
                self.games[g] = []
            for k in list(self.games)[:-4]:   # memory: the newest few games
                if k != g and f"diplomacy/{k}.json" not in self.dirty:
                    del self.games[k]
        return self.games[g]

    def add(self, e):
        """Adds an entry (not one already kept: the runner resends a game's chat on reconnecting).
        The entry with its seq, or None. It's saved within save_s (call off the event loop: it may read)."""
        with self.lock:
            lst = self._load(e["game"])
            if any({k: v for k, v in x.items() if k not in ("seq", "at")} == e for x in lst):
                return None
            e = {**e, "seq": (lst[-1]["seq"] if lst else 0) + 1, "at": round(time.time(), 1)}
            lst.append(e)
            idx = self._index()
            row = next((r for r in idx if str(r["game"]) == str(e["game"])), None)
            if row is None:
                row = {"game": e["game"], "entries": 0}
                idx.append(row)
            row.update(entries=len(lst), day=e.get("day"), betrayals=sum(1 for x in lst if x.get("event") == "betrayal"))
            if e.get("event") == "result" and e.get("result"):
                row["result"] = e["result"]   # the cooperation knob and the outcome, for tuning
            del idx[:-GAMES_KEPT]
            self.dirty |= {f"diplomacy/{e['game']}.json", "diplomacy/index.json"}
            self._later(self.save_s)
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
