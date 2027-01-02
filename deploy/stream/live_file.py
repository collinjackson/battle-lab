#!/usr/bin/env python3
"""Publishes what the stream's page says about its game (window.__chatPlaysLive, a JSON string) as one small public file.

Runs on the stream machine beside the browser (battlelab-stream-live@.service) and reads the page through its DevTools port,
which is open on 127.0.0.1 only and only while that page shows (stream.sh). The page itself has no key and uploads nothing.
  live_file.py --url-file F     PUT to the address in F: a signed link that can write that one object, for 7 days at most
  live_file.py --out F          to a local file (tests)
A new text goes out at most every EVERY seconds. Whatever fails is tried again; nothing here touches the browser's page."""
import argparse, base64, gzip, json, os, socket, struct, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

PAGE = "https://battlelab.tv/chat-plays"
READ = "typeof window.__chatPlaysLive === 'string' && window.__chatPlaysLive.length <= 200000 ? window.__chatPlaysLive : null"
MAX, EVERY, LOOK = 200_000, 2.0, 1.0      # bytes; seconds between writes (Google allows about one a second for one object); between looks
HEADERS = {"Content-Type": "application/json", "Content-Encoding": "gzip", "Cache-Control": "public, max-age=1"}      # all signed


def checked(text):
    """The text as bytes, or None when it isn't the page's game."""
    try:
        d = json.loads(text)
        raw = text.encode()
    except (TypeError, ValueError):
        return None
    ok = isinstance(d, dict) and all(type(d.get(k)) in (int, float) for k in ("v", "at", "game", "n"))
    return raw if ok and len(raw) <= MAX else None


class Tab:
    """One page over the DevTools protocol: just enough WebSocket for a request and its answer."""

    def __init__(self, url, timeout=10, limit=4 * MAX):
        self.limit = limit      # bytes in one message
        u = urllib.parse.urlparse(url)
        self.s, self.n, self.buf = socket.create_connection((u.hostname, u.port), timeout), 0, b""
        key = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall(f"GET {u.path} HTTP/1.1\r\nHost: {u.netloc}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
        while b"\r\n\r\n" not in self.buf:
            self._more()
        head, self.buf = self.buf.split(b"\r\n\r\n", 1)
        if b" 101 " not in head.split(b"\r\n")[0]:
            raise OSError("DevTools refused the connection")

    def _more(self):
        b = self.s.recv(65536)
        if not b:
            raise OSError("DevTools closed the connection")
        self.buf += b

    def _take(self, n):
        while len(self.buf) < n:
            self._more()
        b, self.buf = self.buf[:n], self.buf[n:]
        return b

    def _send(self, op, data):
        mask = os.urandom(4)
        n = len(data)
        size = bytes([0x80 | n]) if n < 126 else b"\xfe" + struct.pack(">H", n) if n < 65536 else b"\xff" + struct.pack(">Q", n)
        self.s.sendall(bytes([0x80 | op]) + size + mask + bytes(b ^ mask[i % 4] for i, b in enumerate(data)))

    def _message(self):
        out = b""
        while True:
            a, b = self._take(2)
            n = b & 127
            n = struct.unpack(">H", self._take(2))[0] if n == 126 else struct.unpack(">Q", self._take(8))[0] if n == 127 else n
            if n > self.limit:
                raise OSError("DevTools sent too much")
            data, op = self._take(n), a & 15
            if op == 8:
                raise OSError("DevTools closed the connection")
            if op == 9:
                self._send(10, data)
            elif op in (0, 1, 2):
                out += data
                if a & 128:
                    return json.loads(out)

    def read(self, js):
        self.n += 1
        self._send(1, json.dumps({"id": self.n, "method": "Runtime.evaluate", "params": {"expression": js, "returnByValue": True, "silent": True}}).encode())
        while (m := self._message()).get("id") != self.n:
            pass
        if "error" in m:
            raise OSError("DevTools: " + str(m["error"].get("message"))[:100])
        return m["result"]["result"].get("value")

    def close(self):
        self.s.close()


def find(port, page):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/json/list", timeout=5) as r:
        tabs = json.load(r)
    return next((t["webSocketDebuggerUrl"] for t in tabs if t.get("type") == "page" and t.get("url", "").split("?")[0] == page), None)


def put(url, raw):
    with urllib.request.urlopen(urllib.request.Request(url, data=gzip.compress(raw, 6), headers=HEADERS, method="PUT"), timeout=10) as r:
        r.read()


def to_file(path, raw):
    t = Path(str(path) + ".new")
    t.write_bytes(raw)
    t.replace(path)


class Publisher:
    def __init__(self, write, log=print, clock=time.monotonic):
        self.write, self.log, self.clock = write, log, clock
        self.sent, self.at, self.wait, self.said = None, -1e9, EVERY, None

    def say(self, what):
        if what != self.said:      # each trouble once, and when it's over
            self.said = what
            self.log(what)

    def take(self, text):
        """Writes the page's text when it is new and a write is due."""
        if text is None or text == self.sent or self.clock() - self.at < self.wait:
            return
        raw = checked(text)
        if raw is None:
            return self.say("the page's text isn't a game; not published")
        self.at = self.clock()
        try:
            self.write(raw)
        except (OSError, ValueError) as e:      # never the address: it is the key
            code = getattr(e, "code", None)
            self.wait = min(60, self.wait * 2)
            return self.say(f"write failed ({'HTTP %d' % code if code else type(e).__name__})" + (": a new signed link is needed?" if code in (400, 403) else ""))
        self.sent, self.wait = text, EVERY
        self.say("publishing")


def main():
    ap = argparse.ArgumentParser()
    to = ap.add_mutually_exclusive_group(required=True)
    to.add_argument("--url-file"); to.add_argument("--out")
    ap.add_argument("--port", type=int, default=9333); ap.add_argument("--page", default=PAGE)
    a = ap.parse_args()
    write = (lambda raw: to_file(a.out, raw)) if a.out else (lambda raw: put(Path(a.url_file).read_text().strip(), raw))
    p, tab = Publisher(write, log=lambda x: print("live file:", x, flush=True)), None
    while True:
        try:
            if tab is None:
                at = find(a.port, a.page)
                tab = at and Tab(at)
                if not tab:
                    p.say("the page isn't showing")
            if tab:
                p.take(tab.read(READ))
        except (OSError, ValueError, KeyError) as e:
            p.say(f"no answer from the browser ({type(e).__name__})")
            if tab:
                tab.close()
            tab = None
        time.sleep(LOOK)


if __name__ == "__main__":
    sys.exit(main())
