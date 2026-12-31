#!/usr/bin/env python3
"""Battle Lab playtest bot worker: plays your bot in Battle Lab's map playtests from your own
machine. It connects out to Battle Lab (no inbound port, no HTTPS server of yours), asks for one
decision at a time, hands it to your bot, and sends your bot's action back.
Spec: docs/playtest-bot-worker.md. Python 3.8+, standard library only.

Your bot is either a command (one JSON request a line on its stdin, one JSON action a line on its
stdout; it keeps running between requests) or a local HTTP URL (each request POSTed to it, the
action as the reply body):

    export BATTLE_LAB_BOT_TOKEN=...          # or --token-file FILE (never on the command line)
    python3 playtest-bot-worker.py --bot NAME --cmd "python3 my_bot.py"
    python3 playtest-bot-worker.py --bot NAME --url http://127.0.0.1:9000/act

Options: --relay URL (default https://battlelab.tv), --parallel N (requests handled at once, default
1; each has its own copy of --cmd), --verbose.
"""
import argparse, concurrent.futures, json, os, secrets, shlex, subprocess, sys, threading, time, urllib.error, urllib.parse, urllib.request

VERSION = "3"
LATE_S = 5              # Battle Lab takes an answer a little after the deadline
POLL_WAIT = 20          # seconds the relay holds a poll open when there's nothing to do
PLACES_S = 60           # a --places-file older than this says nothing
MAX_LINE = 1 << 20      # the longest reply line read from the bot


def log(*a):
    print("playtest-bot-worker:", *a, file=sys.stderr, flush=True)


def read_token(path=None):
    if path:
        with open(path) as f:
            tok = f.read().strip()
    else:
        tok = os.environ.get("BATTLE_LAB_BOT_TOKEN", "").strip()
    if len(tok) < 16:
        raise SystemExit("playtest-bot-worker: set BATTLE_LAB_BOT_TOKEN (or --token-file) to your bot's token")
    return tok


class Relay:
    def __init__(self, base, bot, token, places_file=None):
        self.base, self.bot, self.token, self.places_file = base.rstrip("/"), bot, token, places_file

    def _post(self, path, body, timeout, **query):
        q = urllib.parse.urlencode({"bot": self.bot, **query})
        req = urllib.request.Request(f"{self.base}/playtest/api/bot/{path}?{q}", data=json.dumps(body).encode(), method="POST",
                                     headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json",
                                              "User-Agent": f"battle-lab-playtest-bot-worker/{VERSION}"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read() or b"{}")
            except ValueError:
                return e.code, {}

    def places(self):
        """The number in --places-file, or None: no file, not a whole number, or not written for PLACES_S."""
        try:
            if self.places_file and time.time() - os.stat(self.places_file).st_mtime <= PLACES_S:
                with open(self.places_file) as f:
                    n = int(f.read(20))
                return n if n >= 0 else None
        except (OSError, ValueError):
            pass
        return None

    def poll(self, slot=None):
        # slot: this thread's own name. If a request handed to it never arrives (a proxy on the way
        # retried the poll), Battle Lab hands it to the same slot again on its next poll.
        n = self.places()
        return self._post("poll", {}, POLL_WAIT + 15, wait=POLL_WAIT, **({"slot": slot} if slot else {}), **({"places": n} if n is not None else {}))

    def reply(self, rid, doc):
        return self._post("reply", doc, 10, id=rid)

    def answer(self, rid, doc, until, stop):
        """Send an answer until Battle Lab says it has it (or no longer wants it), or `until` (time.monotonic()): one lost on
        the way would cost your bot its turn. Sent twice, it counts once."""
        pause = 0.5
        while True:
            try:
                status, _ = self.reply(rid, doc)
                if status < 500 and status != 429:
                    return status == 200
                why = f"Battle Lab answered {status}"
            except (OSError, ValueError) as e:
                why = type(e).__name__
            if time.monotonic() + pause > until or stop.is_set():
                log(f"couldn't send the answer ({why})")
                return False
            log(f"sending the answer again in {pause} s ({why})")
            stop.wait(pause)
            pause = min(pause * 2, 5)


class CommandBot:
    """Your bot as a long-running command: a JSON line in, a JSON line out."""

    def __init__(self, cmd):
        self.cmd, self.p = cmd, None
        self.lines = None

    def _start(self):
        self.p = subprocess.Popen(shlex.split(self.cmd), stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
        import queue
        self.lines = queue.Queue()
        out = self.p.stdout

        def pump():
            for line in out:
                self.lines.put(line)
            self.lines.put(None)
        threading.Thread(target=pump, daemon=True).start()

    def ask(self, request, timeout):
        import queue
        if self.p is None or self.p.poll() is not None:
            self._start()
        while not self.lines.empty():   # a late answer to an earlier request: drop it
            self.lines.get_nowait()
        self.p.stdin.write(json.dumps(request) + "\n")
        self.p.stdin.flush()
        try:
            line = self.lines.get(timeout=max(0.1, timeout))
        except queue.Empty:
            raise TimeoutError("your bot didn't answer in time")
        if line is None:
            self.p = None
            raise RuntimeError("your bot's command exited")
        if len(line) > MAX_LINE:
            raise ValueError("your bot's answer is too long")
        return json.loads(line)


class UrlBot:
    """Your bot as a local HTTP URL: the request POSTed, the action as the reply."""

    def __init__(self, url):
        self.url = url

    def ask(self, request, timeout):
        req = urllib.request.Request(self.url, data=json.dumps(request).encode(), method="POST", headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=max(0.1, timeout)) as r:
            return json.loads(r.read(MAX_LINE + 1))


class Decisions:
    """The answers of the last questions, shared by the worker's threads: a question that comes again, even to another
    thread, while your bot still thinks or after its answer was lost, gets the same answer. Your bot isn't asked twice."""

    def __init__(self, keep=64):
        self.keep, self.lock, self.d = keep, threading.Lock(), {}

    def answer(self, rid, ask):
        with self.lock:
            f = self.d.get(rid)
            mine = f is None
            if mine:
                f = self.d[rid] = concurrent.futures.Future()
                while len(self.d) > self.keep:
                    self.d.pop(next(iter(self.d)))
        if mine:
            f.set_result(ask())
        return f.result()


def serve(relay, bot, stop, verbose=False, slot=None, decisions=None):
    """Poll, ask the bot, reply, until stop is set. 401 (wrong token or bot name) ends it."""
    backoff, decisions = 1, decisions or Decisions()
    while not stop.is_set():
        try:
            status, doc = relay.poll(slot)
        except (OSError, ValueError) as e:
            log(f"can't reach Battle Lab ({type(e).__name__}); retrying in {backoff} s")
            stop.wait(backoff)
            backoff = min(backoff * 2, 60)
            continue
        if status == 401:
            log("Battle Lab refused the token or bot name (401): check --bot and your token")
            stop.set()
            return False
        if status != 200:
            log(f"Battle Lab answered {status}; retrying in {backoff} s")
            stop.wait(backoff)
            backoff = min(backoff * 2, 60)
            continue
        backoff = 1
        req = doc.get("request")
        if not req:
            continue
        rid = req.pop("id")
        req.pop("again", None)
        t0, limit = time.monotonic(), req.get("deadline_ms", req.get("think_ms", 10000)) / 1000

        def ask():
            try:
                return {"action": bot.ask(req, limit)}
            except Exception as e:   # the bot's failure is a strike on the relay's side: say so, don't crash
                return {"error": f"{type(e).__name__}: {str(e)[:200]}"}
        out = decisions.answer(rid, ask)
        relay.answer(rid, out, max(t0 + limit, time.monotonic()) + LATE_S, stop)
        if verbose:
            log(f"{req.get('game')}: {out.get('action', out.get('error'))} in {int((time.monotonic() - t0) * 1000)} ms")
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(description="Play your bot in Battle Lab's map playtests from your own machine.")
    ap.add_argument("--bot", required=True, help="your bot's registered name")
    ap.add_argument("--relay", default=os.environ.get("BATTLE_LAB_RELAY", "https://battlelab.tv"))
    who = ap.add_mutually_exclusive_group(required=True)
    who.add_argument("--cmd", help="your bot as a command: a JSON request a line on stdin, a JSON action a line on stdout")
    who.add_argument("--url", help="your bot as a local HTTP URL: each request POSTed to it, the action as the reply")
    ap.add_argument("--token-file", help="a file holding your token (else BATTLE_LAB_BOT_TOKEN)")
    ap.add_argument("--parallel", type=int, default=1)
    ap.add_argument("--places-file", help="a file your server keeps up to date with the most games it can play at once right now")
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args(argv)
    relay = Relay(a.relay, a.bot, read_token(a.token_file), a.places_file)
    stop = threading.Event()
    run = secrets.token_hex(4)   # this process's slots: unique, so two machines never share one
    decisions = Decisions()
    threads = [threading.Thread(target=serve, args=(relay, CommandBot(a.cmd) if a.cmd else UrlBot(a.url), stop, a.verbose, f"{run}-{i}", decisions), daemon=True)
               for i in range(max(1, a.parallel))]
    for t in threads:
        t.start()
    log(f"playing {a.bot} for {a.relay} ({len(threads)} at once); Ctrl-C to stop")
    try:
        while any(t.is_alive() for t in threads):
            time.sleep(1)
    except KeyboardInterrupt:
        stop.set()
        return 0
    return 1   # every thread stopped: Battle Lab refused the token


if __name__ == "__main__":
    sys.exit(main())
