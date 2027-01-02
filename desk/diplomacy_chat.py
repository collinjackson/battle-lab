#!/usr/bin/env python3
"""Arena diplomacy in Twitch chat: follows the relay's diplomacy log (/exhibition-diplomacy.json,
server/diplomacy.py) and posts each entry to the channel's chat as the channel, prefixed with the
seat's name as the stream shows it (open press: a private message shows its recipients):

    [Copterbot → all] Whoever takes the east island next answers to me.
    [Copterbot → Honorbot] Keep off my cities and I'll keep off yours.
    [Pact] Honorbot pledges Copterbot (no captures)
    [Betrayal] Copterbot broke its pact with Honorbot

and a debate of the council, whose entries have a "tag":

    [Motion 3 · Copterbot] "Leave the island alone": Nobody lands there until day 9.
    [Against motion 3 · Honorbot] You only say that because you can't reach it.
    [Council] Motion 3, "Leave the island alone", fails: 22% yes, 78% no, by income.

Only the talk of the game on the stream is posted (Stream.game()), and only what is said while it's on: the rest is
dropped, never saved up. When nobody can say what the stream shows, nothing is posted.

Paced for Twitch: at most one line every PACE seconds (shared with anything else sent through the
same `say`, such as the model desk's picks). A debate goes before other chat. When too many lines
wait, pact lines are dropped first, then the oldest chat, then the oldest speeches; a motion or its
result only when it is stale. An entry older than STALE seconds (a backlog after a restart, or a
line that waited) is skipped. Lines stay under 400 chars.

  start(say, relay, state_path)    a background thread (the desk's process: desk_vm.py --diplomacy-chat)
  python3 desk/diplomacy_chat.py RELAY_URL [--dry]   follow from the terminal (--dry: print, don't post)
"""
import collections
import json
import sys
import threading
import time
import urllib.request
from pathlib import Path

import rated_desk

PACE = 2.5          # seconds between lines
POLL = 3.0
STALE = 180.0       # seconds: older entries are not posted
QUEUE_MAX = 10      # past this, lines are dropped (RANK)
LOOK = 10.0         # how often to ask what the stream shows
OLD = 120.0         # seconds: a League feed made longer ago says nothing about now
LINGER = 900.0      # seconds after a rated game: the stream's page may be minutes behind, then shows the result (web/rated.js)
TAGS = {"motion": "Motion", "second": "Second", "for": "For", "against": "Against", "change": "Change", "taken": "Change accepted",
        "kept": "Change refused", "call": "Vote"}
NUMBERED = {"motion": "Motion {}", "second": "Second for motion {}", "for": "For motion {}", "against": "Against motion {}", "change": "Change to motion {}",
            "taken": "Change to motion {} accepted", "kept": "Change to motion {} refused", "call": "Vote on motion {}"}
KEEP = 4


def rank(e):
    """What goes first when lines must be dropped: the lowest."""
    tag = e.get("tag")
    return KEEP if tag in ("motion", "result") else 3 if tag else {"pacts": 0, "message": 1}.get(e.get("event"), 2)


MAX_LEN = 400


def line(e):
    """The chat text for a diplomacy entry, or None."""
    text = " ".join(str(e.get("text") or "").split())
    if not text:
        return None
    name = e.get("name") or f"Player {e.get('pid')}"
    ev = e.get("event")
    if ev == "message":
        to = e.get("to")
        to = "all" if to in (None, "all") else ", ".join(to)
        tag = e.get("tag")
        what = TAGS.get(tag) if not isinstance(e.get("motion"), int) else NUMBERED.get(tag, "").format(e["motion"])
        out = f"[Council] {text}" if tag == "result" else f"[{what} · {name}] {text}" if tag in TAGS else f"[{name} → {to}] {text}"
    elif ev == "pacts":
        out = f"[Pact] {text}"
    elif ev == "betrayal":
        out = f"[Betrayal] {text}"
    elif ev == "result":
        out = f"[Result] {text}"
    else:
        return None
    return out if len(out) <= MAX_LEN else out[:MAX_LEN - 1] + "…"


class Stream:
    """The game on the stream, by the rules of its page (web/rated.js): a featured AWBW game, else a rated League game, else the Arena's own.
    The page doesn't report it, so this is careful: the Arena's own game counts only once no rated game could still be up."""

    def __init__(self, get, clock=time.time):
        self.get, self.clock = get, clock
        self.rated, self.busy = None, clock()      # the last rated game to show; when one may last have been up. At a start: now

    def game(self):
        """Its number as the relay has it, or None: another game, Battleground, or unknown."""
        mode = self.get("/stream-mode.json")
        now = self.clock()
        feed = self.get("/league/api/live.json")
        up = rated_desk.pick(feed)
        if up:
            self.rated = up["key"]
        if up or not 0 <= now - feed["at"] + OLD / 2 <= OLD * 1.5 or any(g["key"] == self.rated for g in feed["playing"]):
            self.busy = now
        if mode["mode"] == "featured":
            return str(mode["game"])
        if mode["mode"] != "arena" or now - self.busy < LINGER:
            return None
        own = self.get("/exhibition.json")
        return str(own["game"]) if own.get("live") and own.get("game") is not None else None


class Follower:
    def __init__(self, relay, say, state_path=None, clock=time.time, sleep=time.sleep, fetch=None, log=None, shown=None):
        self.relay = relay.rstrip("/")
        self.say, self.clock, self.sleep = say, clock, sleep
        self.state_path = Path(state_path) if state_path else None
        self.fetch = fetch or self._fetch
        self.log = log or (lambda *a: print("diplomacy_chat:", *a, file=sys.stderr, flush=True))
        self.shown = shown or Stream(self._get, clock).game
        self.on, self.since, self.looked = None, 0.0, -LOOK      # the game on the stream, from when, and when that was asked
        self.q = collections.deque()
        self.game, self.seq = None, None
        self.seen = {}      # game -> the last entry handled: a relay that starts up may name another game for a moment
        if self.state_path and self.state_path.exists():
            try:
                s = json.loads(self.state_path.read_text())
                self.game, self.seq = s.get("game"), s.get("seq")
            except ValueError:
                pass
        self.last_sent = 0.0
        self.sent = 0

    def _get(self, path):
        req = urllib.request.Request(self.relay + path, headers={"User-Agent": "battle-lab-diplomacy-chat/1"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.load(r)

    def _fetch(self, game, after=0):
        return self._get(f"/exhibition-diplomacy.json?game={game}&after={after}")

    def look(self):
        """Which game is on the stream now. A change, or not knowing, drops what waits."""
        now = self.clock()
        if now - self.looked < LOOK:
            return
        self.looked = now
        try:
            on = self.shown()
        except Exception as e:
            self.log(f"what the stream shows is unknown ({type(e).__name__}: {str(e)[:120]}); nothing posted")
            on = None
        if on != self.on:
            self.on, self.since = on, now
            self.q.clear()

    def _save(self):
        if self.state_path:
            tmp = self.state_path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"game": self.game, "seq": self.seq}))
            tmp.replace(self.state_path)

    def poll(self):
        """New entries of the game on the stream into the queue: those since it came on."""
        self.look()
        g = self.on
        if g is None:
            return
        if str(g) != str(self.game):
            # Another game: from where we were in it, a new one from its start (entries already too old are skipped below).
            self.seen[str(self.game)] = self.seq
            self.game, self.seq = g, self.seen.get(str(g), 0)
        if self.seq is None:
            self.seq = 0
        d = self.fetch(self.game, self.seq)
        if str(d.get("game")) != str(self.game):
            return
        new = [e for e in d.get("entries") or [] if e.get("seq", 0) > self.seq]
        now = self.clock()
        for e in sorted(new, key=lambda e: e["seq"]):
            self.seq = e["seq"]
            if now - (e.get("at") or now) > STALE or (e.get("at") or 0) < self.since or str(e.get("game", g)) != str(g):
                continue
            t = line(e)
            if t:
                self.q.append((rank(e), e.get("at") or now, t))
        while len(self.q) > QUEUE_MAX:
            low = min(r for r, _, _ in self.q)
            if low == KEEP:
                break
            del self.q[next(k for k, x in enumerate(self.q) if x[0] == low)]
        self._save()

    def send_one(self):
        if not self.q:
            return False
        wait = self.last_sent + PACE - self.clock()
        if wait > 0:
            self.sleep(wait)
        k = next((k for k, x in enumerate(self.q) if x[0] >= 3), 0)      # a debate goes before other chat, in its own order
        _, at, t = self.q[k]
        del self.q[k]
        if self.clock() - at > STALE:
            return True
        try:
            self.say(t)
            self.sent += 1
        except Exception as e:
            self.log(f"send failed ({type(e).__name__}: {str(e)[:200]}); line dropped")
        self.last_sent = self.clock()
        return True

    def run(self):
        last_poll = 0.0
        while True:
            try:
                if self.clock() - last_poll >= POLL:
                    last_poll = self.clock()
                    self.poll()
                if not self.send_one():
                    self.sleep(1.0)
            except Exception as e:
                self.log(f"{type(e).__name__}: {str(e)[:200]}; retrying")
                self.sleep(15.0)


def start(say, relay, state_path=None):
    f = Follower(relay, say, state_path)
    threading.Thread(target=f.run, name="diplomacy-chat", daemon=True).start()
    return f


def paced(say, gap=1.2):
    """`say` with a lock and at least `gap` seconds between sends, for every caller in the process."""
    lock = threading.Lock()
    last = [0.0]

    def send(*a, **k):
        with lock:
            w = last[0] + gap - time.time()
            if w > 0:
                time.sleep(w)
            try:
                return say(*a, **k)
            finally:
                last[0] = time.time()
    return send


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args:
        sys.exit(__doc__)
    if "--dry" in args:
        say = print
    else:
        import twitch_chat
        say = twitch_chat.say
    Follower([a for a in args if not a.startswith("--")][0], say).run()
