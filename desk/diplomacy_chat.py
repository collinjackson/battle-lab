#!/usr/bin/env python3
"""Arena diplomacy in Twitch chat: follows the relay's diplomacy log (/exhibition-diplomacy.json,
server/diplomacy.py) and posts each entry to the channel's chat as the channel, prefixed with the
seat's name as the stream shows it (open press: a private message shows its recipients):

    [Copterbot → all] Whoever takes the east island next answers to me.
    [Copterbot → Honorbot] Keep off my cities and I'll keep off yours.
    [Pact] Honorbot pledges Copterbot (no captures)
    [Betrayal] Copterbot broke its pact with Honorbot

Paced for Twitch: at most one line every PACE seconds (shared with anything else sent through the
same `say`, such as the model desk's picks); in a burst pact lines go first, then the oldest; an
entry older than STALE seconds (a backlog after a restart) is skipped. Lines stay under 400 chars.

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
QUEUE_MAX = 10      # past this, pact lines are dropped, then the oldest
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
        out = f"[{name} → {to}] {text}"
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
            # A new game: from its start (entries already too old are skipped below).
            self.game, self.seq = g, 0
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
                self.q.append((e.get("event"), t))
        while len(self.q) > QUEUE_MAX:
            i = next((k for k, (ev, _) in enumerate(self.q) if ev == "pacts"), 0)
            del self.q[i]
        self._save()

    def send_one(self):
        if not self.q:
            return False
        wait = self.last_sent + PACE - self.clock()
        if wait > 0:
            self.sleep(wait)
        _, t = self.q.popleft()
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
