"""The workshop page's static files on this machine only (tools/workshop.sh). Keeps nothing and logs nothing."""
import gzip, json, os, re, sys
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

HERE = Path(__file__).resolve().parent.parent
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".wasm": "application/wasm",
         ".svg": "image/svg+xml", ".ts": "text/plain; charset=utf-8", ".txt": "text/plain; charset=utf-8", ".mp3": "audio/mpeg"}

# AWBW maps for this machine only: ID.json files of map_info in var/maps (never in the repo), and a second folder of them in WORKSHOP_MAPS.
MAPS = [HERE / "var/maps", *([Path(os.environ["WORKSHOP_MAPS"])] if os.environ.get("WORKSHOP_MAPS") else [])]
# As deploy/web.sh sends it: a worker doesn't have its page's policy.
# The compiler loads parts of itself from data: addresses.
WORKER = "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'"


def map_info(mid):
    f = next((d / f"{mid}.json" for d in MAPS if (d / f"{mid}.json").is_file()), None)
    return json.loads(f.read_bytes()) if f else None


def relay(path, query):
    """(status, answer) of the relay's routes that the page uses, or None."""
    if path == "/league/api/open.json":   # for the site's menu (web/nav.js)
        return 200, {"open": False}
    if path == "/playtest/api/map":
        mid = re.search(r"\d{1,7}$", (parse_qs(query).get("m") or [""])[0])
        m = map_info(mid[0]) if mid else None
        if not m:
            return 502, {"error": "This local copy doesn't have that map."}
        return 200, {"id": int(mid[0]), "name": m["Name"], "author": m["Author"], "local": {"v": "local", "problem": None, "map": {k: m.get(k) or [] for k in ("Terrain Map", "Predeployed Units")}}}


@lru_cache(maxsize=64)
def packed(path, mtime):
    return gzip.compress(Path(path).read_bytes(), 6)


live = b""


class Page(BaseHTTPRequestHandler):
    def do_GET(self):
        path = unquote(urlsplit(self.path).path)
        if path == "/":
            self.send_response(302); self.send_header("Location", "/bots/tutorial"); self.end_headers(); return
        if path in ("/bots/tutorial", "/bots/write"):
            path = "/workshop.html"
        if path == "/chat-plays":   # docs/chat-plays.md
            path = "/chat-plays.html"
        if path in ("/chat-plays/control.json", "/chat-plays/live.json"):
            f = HERE / "var/chat-plays/control.json"
            body = live if path.endswith("live.json") else f.read_bytes() if f.is_file() else b""
            self.send_response(200 if body else 404); self.send_header("Content-Type", "application/json"); self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body); return
        answer = relay(path, urlsplit(self.path).query)
        if answer:
            body = json.dumps(answer[1]).encode()
            self.send_response(answer[0]); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(body))); self.end_headers()
            self.wfile.write(body); return
        base, rel = (HERE / "vendor", path[1:]) if path.startswith(("/libaw/", "/workshop/")) else (HERE / "web", path[1:])
        f = (base / rel).resolve()
        if not f.is_relative_to(base) or not f.is_file():
            self.send_response(404); self.send_header("Content-Length", "0"); self.end_headers(); return
        zipped = f.suffix in TYPES and f.suffix != ".mp3" and "gzip" in self.headers.get("Accept-Encoding", "")
        body = packed(str(f), f.stat().st_mtime) if zipped else f.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", TYPES.get(f.suffix, "application/octet-stream"))
        self.send_header("Cache-Control", "no-cache")
        if f.name in ("workshop-compile.js", "workshop-play.js", "chat-plays-worker.js"):
            self.send_header("Content-Security-Policy", WORKER + (" data:" if "compile" in f.name else ""))
        if zipped:
            self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(body)))
        try:
            self.end_headers()
            self.wfile.write(body)
        except ConnectionError:   # the page went away
            pass

    def do_POST(self):
        global live
        size = int(self.headers.get("Content-Length") or 0)
        if self.path == "/chat-plays/live.json" and size < 1_000_000 and self.headers.get("Origin", "").split("//")[-1] == self.headers.get("Host"):   # this copy's ?host=1&test=1, for its viewers' page
            live = self.rfile.read(size); self.send_response(204); self.send_header("Content-Length", "0"); self.end_headers(); return
        # Else the anonymous count of a visit (web/visit.js)
        self.send_response(204 if self.path == "/analytics/visit" else 404); self.send_header("Content-Length", "0"); self.end_headers()

    def log_message(self, *args):
        pass


port = int(sys.argv[1])
start = sys.argv[2] if len(sys.argv) > 2 else "/bots/tutorial"
print(f"Open http://localhost:{port}{start}   (Ctrl-C stops it)", flush=True)
try:
    ThreadingHTTPServer(("127.0.0.1", port), Page).serve_forever()
except KeyboardInterrupt:
    pass
