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

PACE = 2.5          # seconds between lines
POLL = 3.0
STALE = 180.0       # seconds: older entries are not posted
QUEUE_MAX = 10      # past this, lines are dropped (RANK)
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


class Follower:
    def __init__(self, relay, say, state_path=None, clock=time.time, sleep=time.sleep, fetch=None, log=None):
        self.relay = relay.rstrip("/")
        self.say, self.clock, self.sleep = say, clock, sleep
        self.state_path = Path(state_path) if state_path else None
        self.fetch = fetch or self._fetch
        self.log = log or (lambda *a: print("diplomacy_chat:", *a, file=sys.stderr, flush=True))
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

    def _fetch(self, game=None, after=0):
        q = f"?game={game}&after={after}" if game is not None else ""
        req = urllib.request.Request(self.relay + "/exhibition-diplomacy.json" + q, headers={"User-Agent": "battle-lab-diplomacy-chat/1"})
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.load(r)

    def _save(self):
        if self.state_path:
            tmp = self.state_path.with_suffix(".tmp")
            tmp.write_text(json.dumps({"game": self.game, "seq": self.seq}))
            tmp.replace(self.state_path)

    def poll(self):
        """New entries into the queue. The newest game is followed; its entries from where we were."""
        d = self.fetch()
        g = d.get("game")
        if g is None:
            return
        if str(g) != str(self.game):
            # Another game: from where we were in it, a new one from its start (entries already too old are skipped below).
            self.seen[str(self.game)] = self.seq
            self.game, self.seq = g, self.seen.get(str(g), 0)
        if self.seq is None:
            self.seq = 0
        new = [e for e in d.get("entries") or [] if e.get("seq", 0) > self.seq]
        now = self.clock()
        for e in sorted(new, key=lambda e: e["seq"]):
            self.seq = e["seq"]
            if now - (e.get("at") or now) > STALE:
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
        sys.path.insert(0, str(Path(__file__).parent))
        import twitch_chat
        say = twitch_chat.say
    Follower([a for a in args if not a.startswith("--")][0], say).run()
