#!/usr/bin/env python3
"""Carries a bot of the bot API into the stream's game ("Chat plays", docs/chat-plays.md).

The page says what it asks in window.__chatPlaysAsk. This program, on the stream machine beside the browser, reads that through the
browser's DevTools port (127.0.0.1 only), sends it to the relay, and hands the answer over with window.__chatPlaysAnswer(id, text).
  chat_bot.py --token-file F --relay URL [--port 9333] [--page URL]     (the relay's own address: an answer can take 5 minutes, which a proxy may cut off)
The token opens the relay's /playtest/chat/ routes for that one game and nothing else. The page never sees it.

It can run two expressions in the page and no others: READ, a constant, and call()'s, whose two arguments are a question's id
(32 hex digits, the one just read) and one of four answers, made here from the relay's reply and written as a JSON string.
It keeps nothing: started again, it goes on from what the page asks."""
import argparse, base64, binascii, json, re, sys, threading, time, urllib.error, urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))      # python3 -I leaves it out
from live_file import PAGE, Tab, find  # noqa: E402

MAX = 3_000_000      # characters of a question: the last one has the whole game
READ = f"typeof window.__chatPlaysAsk === 'string' && window.__chatPlaysAsk.length <= {MAX} ? window.__chatPlaysAsk : null"
LOOK, AGAIN, ALIVE, TIMEOUT, OLD = 0.5, 3.0, 120, 340, 90      # seconds: between looks; before a failed request goes again; between signs of life; for one answer; a page that stopped
PID, ID = re.compile(r"[0-9a-f]{10}"), re.compile(r"[0-9a-f]{32}")


def asked(text):
    """What the page says: {"playtest", "ask": None or {"id", "kind", ...}}; None when it isn't that."""
    try:
        d = json.loads(text)
    except (TypeError, ValueError):
        return None
    if not isinstance(d, dict) or d.get("v") != 1 or not PID.fullmatch(str(d.get("playtest"))) or type(d.get("at")) not in (int, float):
        return None
    a = d.get("ask")
    if a is not None and not (isinstance(a, dict) and ID.fullmatch(str(a.get("id"))) and a.get("kind") in ("act", "over")):
        return None
    return {"playtest": d["playtest"], "at": d["at"], "ask": a}


def answer_of(doc):
    """The relay's reply to an action as one of the page's answers, else None."""
    if not isinstance(doc, dict) or len(doc) != 1:
        return None
    if isinstance(doc.get("action"), dict):
        return {"action": doc["action"]}
    return {"late": True} if doc.get("late") is True else {"gone": True} if doc.get("gone") is True else None


def call(qid, answer):
    """The one expression that gives the page something."""
    if not ID.fullmatch(qid):
        raise ValueError("not a question's id")
    # A JSON string is a JavaScript string: ensure_ascii leaves no character that ends a line or the string.
    return f"typeof window.__chatPlaysAnswer === 'function' && window.__chatPlaysAnswer({json.dumps(qid)}, {json.dumps(json.dumps(answer))}) === true"


class Relay:
    def __init__(self, base, token):
        self.base, self.token = base.rstrip("/"), token

    def post(self, path, data, timeout=30):
        """(status, answer); status 0 when there was none."""
        req = urllib.request.Request(f"{self.base}/playtest/chat/{path}", data=data, method="POST",
                                     headers={"Authorization": "Bearer " + self.token, "Content-Type": "application/json", "User-Agent": "battlelab-chat-plays/1"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                status, raw = r.status, r.read(1_000_000)
        except urllib.error.HTTPError as e:
            status, raw = e.code, e.read(10_000)
        except (OSError, ValueError):
            return 0, None
        try:
            return status, json.loads(raw)
        except ValueError:
            return status, None


class Carrier:
    """One question at a time: step() is given what the page says, and gives back (id, answer) once there is one."""

    def __init__(self, relay, log=print, clock=time.monotonic, wall=time.time):
        self.relay, self.log, self.clock, self.wall = relay, log, clock, wall
        self.job, self.opened, self.alive, self.said = None, None, -1e9, None      # job: {"id", "answer"}, worked on by a thread

    def say(self, what):
        if what != self.said:
            self.said = what
            self.log(what)

    def step(self, page):
        if not page or self.wall() - page["at"] / 1000 > OLD:
            return None
        pid, q = page["playtest"], page["ask"]
        if self.opened != pid or self.clock() - self.alive > ALIVE:
            if q and q["kind"] == "over":
                self.opened = pid
            elif self.clock() - self.alive > AGAIN:
                self.alive = self.clock()
                status, doc = self.relay.post(f"open?id={pid}", b"")
                if status == 200:
                    self.opened = pid
                    self.say(f"playing {pid}")
                else:
                    self.opened = None
                    if status == 409 and q and q["kind"] == "act":
                        return q["id"], {"gone": True}      # the page asks again later
                    self.say(f"the relay doesn't give out {pid}: {status} {(doc or {}).get('error', '') if isinstance(doc, dict) else ''}")
        if not q:
            self.job = None
            return None
        if self.opened != pid:
            return None      # the page counts the bot as offline after a while
        if not self.job or self.job["id"] != q["id"]:
            self.job = {"id": q["id"], "answer": None}
            threading.Thread(target=self._work, args=(self.job, pid, q), daemon=True).start()
        return (q["id"], self.job["answer"]) if self.job["answer"] else None

    def _work(self, job, pid, q):
        handed = None
        while self.job is job:
            if q["kind"] == "act":
                status, doc = self.relay.post(f"act?id={pid}&ask={q['id']}" + (f"&handed={handed}" if handed else ""), json.dumps(q.get("body")).encode(), TIMEOUT)
                got = answer_of(doc) if status == 200 else None
                if status == 0:
                    handed = "?"
                elif status == 503 and isinstance(doc, dict) and "handed" in doc:
                    handed = "1" if doc["handed"] else "0"
                elif status == 409:
                    self.opened = self.job = None      # taken back meanwhile: open it again
                    return
            else:
                got = self._over(pid, q.get("story"))
                status = 200 if got else 0
            if got:
                job["answer"] = got
                return
            self.say(f"no answer from the relay ({status}): again")
            time.sleep(AGAIN)

    def _over(self, pid, story):
        """The end: the result, or that there is none. What the relay refuses for good isn't sent again."""
        try:
            raw = base64.b64decode(story, validate=True) if isinstance(story, str) else None
        except (ValueError, binascii.Error):
            raw = None
        status, _ = self.relay.post(f"result?id={pid}", raw, 120) if raw else self.relay.post(f"stop?id={pid}", b"")
        if status == 409:
            self.relay.post(f"stop?id={pid}", b"")
        self.log(f"{pid} is over: {'result' if raw else 'no result'} ({status})")
        return {"kept": True} if status in (200, 409) else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--token-file", required=True); ap.add_argument("--relay", required=True)
    ap.add_argument("--port", type=int, default=9333); ap.add_argument("--page", default=PAGE)
    a = ap.parse_args()
    log = lambda x: print("chat bot:", x, flush=True)      # noqa: E731
    c, tab = Carrier(Relay(a.relay, Path(a.token_file).read_text().strip()), log=log), None
    while True:
        try:
            if tab is None:
                at = find(a.port, a.page)
                tab = at and Tab(at, limit=2 * MAX)
            if tab:
                page = asked(tab.read(READ))
                out = c.step(page)
                if out and not tab.read(call(*out)):      # the page drops its question once it has the answer; a page loaded again asks the same and gets the same
                    c.say("the page didn't take an answer")
        except (OSError, ValueError, KeyError) as e:
            c.say(f"no answer from the browser ({type(e).__name__})")
            if tab:
                tab.close()
            tab = None
        time.sleep(LOOK)


if __name__ == "__main__":
    sys.exit(main())
