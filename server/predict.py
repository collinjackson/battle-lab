"""Win-chance models (/predict, unlisted, an experiment): who predicts AWBW games best.

Models are sandboxed WebAssembly modules (docs/predict-abi.md) scored on games that
finished after they were entered. The scoring runs elsewhere (libaw-arena's `arena predict score`, in
a nightly job); this relay only keeps and serves its results, and takes uploads.

Public, no sign-in:
  GET  /predict/api/results.json   the latest results (entrants, scores, calibration, game ids)
Signed in with Twitch (the session cookie, server/twitch_session.py):
  GET  /predict/api/me             {"signin_ready", "user", "uploads": [your entries], "left_today"}
  POST /predict/api/submit?name=NAME[&note=TEXT]   body: the .wasm module (at most MAX_BYTES)
        -> {"name", "sha256", "submitted"}. The module must import nothing and export memory,
        predict_alloc and predict (checked here by reading its sections; the scorer checks again).
        The upload time is the submission time: only games that finish after it count.
The scoring job (bearer EXHIBITION_TOKEN):
  GET  /predict/work/uploads.json  every upload's entry (no Twitch ids)
  GET  /predict/work/wasm/SHA.wasm one uploaded module
  POST /predict/work/results       a results document (JSON) -> kept as predict/results.json

Uploaded modules stay private in the relay's store (predict/uploads/SHA.wasm); only their names,
sha256, submission times and scores are shown.
"""
import asyncio
import hashlib
import hmac
import json
import re
import time

from aiohttp import web

MAX_BYTES = 8 << 20
DAILY = 3                 # uploads per Twitch account per UTC day
MAX_PER_ACCOUNT = 10
NAME = re.compile(r"^[a-z0-9][a-z0-9_-]{1,31}$")
RESERVED = ("uniform", "asset-share", "income-share", "income-share-turn", "income-share-history", "house", "house-2")


def _json(doc, status=200, cache="no-store"):
    return web.json_response(doc, status=status, headers={"Cache-Control": cache, "Access-Control-Allow-Origin": "*"})


def _leb(b, i):
    n = shift = 0
    while True:
        x = b[i]
        i += 1
        n |= (x & 0x7F) << shift
        shift += 7
        if not x & 0x80:
            return n, i


def _name(b, i):
    n, i = _leb(b, i)
    return b[i:i + n].decode("utf-8", "replace"), i + n


def check_module(b):
    """None if b looks like a model module (no imports; exports memory, predict_alloc, predict), else
    why not. Reads only the module's section headers, its import and export sections."""
    if len(b) < 8 or b[:4] != b"\0asm" or b[4:8] != b"\x01\0\0\0":
        return "not a WebAssembly module"
    i, exports = 8, {}
    try:
        while i < len(b):
            sid = b[i]
            size, j = _leb(b, i + 1)
            end = j + size
            if end > len(b):
                return "truncated module"
            if sid == 2:
                count, _ = _leb(b, j)
                if count:
                    m, k = _name(b, _leb(b, j)[1])
                    f, _ = _name(b, k)
                    return f"imports {m}.{f}: a model may import nothing"
            elif sid == 7:
                count, k = _leb(b, j)
                for _ in range(count):
                    nm, k = _name(b, k)
                    kind = b[k]
                    _, k = _leb(b, k + 1)
                    exports[nm] = kind
            i = end
    except (IndexError, ValueError):
        return "unreadable module"
    for nm, kind in (("memory", 2), ("predict_alloc", 0), ("predict", 0)):
        if exports.get(nm) != kind:
            return f"no exported {'memory' if kind == 2 else 'function'} {nm}"
    return None


def utc_now(clock=time.time):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(clock()))


class Predict:
    def __init__(self, store, log=print, clock=time.time):
        self.store, self.log, self.clock = store, log, clock
        self.uploads = []
        self.results = None
        self.lock = asyncio.Lock()

    def load(self):
        try:
            self.uploads = json.loads(self.store.read("predict/uploads.json") or "[]")
        except ValueError:
            self.uploads = []
        try:
            self.results = json.loads(self.store.read("predict/results.json") or "null")
        except ValueError:
            self.results = None

    def public(self, e):
        return {k: e.get(k) for k in ("name", "author", "sha256", "submitted", "kind", "note", "via")}

    def left_today(self, uid):
        day = utc_now(self.clock)[:10]
        return max(0, DAILY - sum(1 for e in self.uploads if e.get("twitch_id") == uid and e["submitted"][:10] == day))

    async def submit(self, user, name, note, body):
        name = (name or "").strip().lower()
        if not NAME.match(name):
            return None, (400, "Name: 2 to 32 lowercase letters, digits, - or _.")
        if len(body) > MAX_BYTES:
            return None, (413, f"At most {MAX_BYTES >> 20} MiB.")
        why = check_module(body)
        if why:
            return None, (400, why)
        sha = hashlib.sha256(body).hexdigest()
        loop = asyncio.get_running_loop()
        async with self.lock:
            if name in RESERVED or any(e["name"] == name and e.get("twitch_id") != user["id"] for e in self.uploads):
                return None, (409, "That name is taken.")
            if any(e["sha256"] == sha for e in self.uploads):
                return None, (409, "That module was already entered.")
            mine = [e for e in self.uploads if e.get("twitch_id") == user["id"]]
            if len(mine) >= MAX_PER_ACCOUNT:
                return None, (429, f"At most {MAX_PER_ACCOUNT} models per account.")
            if not self.left_today(user["id"]):
                return None, (429, f"At most {DAILY} uploads a day.")
            if any(e["name"] == name for e in mine):
                name = f"{name}-{len([e for e in mine if e['name'].startswith(name)]) + 1}"   # a new version is a new entrant
            await loop.run_in_executor(None, self.store.write_bytes, f"predict/uploads/{sha}.wasm", body)
            e = {"name": name, "author": user["login"], "twitch_id": user["id"], "sha256": sha, "submitted": utc_now(self.clock),
                 "kind": "entry", "via": "upload", "note": (note or "").strip()[:140], "wasm": f"uploads/{sha}.wasm"}
            self.uploads.append(e)
            await loop.run_in_executor(None, self.store.write, "predict/uploads.json", json.dumps(self.uploads))
        self.log(f"predict: {user['login']} entered {name} ({sha[:12]})")
        return self.public(e), None

    async def set_results(self, doc):
        if not isinstance(doc, dict) or doc.get("format") != "libaw-predict-results":
            return False
        self.results = doc
        await asyncio.get_running_loop().run_in_executor(None, self.store.write, "predict/results.json", json.dumps(doc))
        return True


def routes(app, pr, session, worker_token=None, signin_ready=lambda: False):
    def worker_ok(r):
        got = r.headers.get("Authorization", "")
        return bool(worker_token) and hmac.compare_digest(got.encode(), f"Bearer {worker_token}".encode())

    async def results(r):
        if not pr.results:
            return _json({"format": "libaw-predict-results", "entrants": [], "games": [], "generated": None}, cache="public, max-age=60")
        return _json(pr.results, cache="public, max-age=60")

    async def me(r):
        u = session(r)
        return _json({"signin_ready": signin_ready(), "user": {"login": u["login"]} if u else None,
                      "uploads": [pr.public(e) for e in pr.uploads if u and e.get("twitch_id") == u["id"]],
                      "left_today": pr.left_today(u["id"]) if u else None, "daily": DAILY, "max_bytes": MAX_BYTES})

    async def submit(r):
        u = session(r)
        if not u or not signin_ready():
            return _json({"error": "Sign in with Twitch first." if not u else "Uploads aren't open yet."}, 401)
        body = await r.content.read(MAX_BYTES + 1)
        e, err = await pr.submit(u, r.query.get("name"), r.query.get("note"), body)
        if err:
            return _json({"error": err[1]}, err[0])
        return _json(e)

    async def work_uploads(r):
        if not worker_ok(r):
            return _json({"error": "unauthorized"}, 401)
        return _json([{**pr.public(e), "wasm": e["wasm"]} for e in pr.uploads])

    async def work_wasm(r):
        if not worker_ok(r):
            return _json({"error": "unauthorized"}, 401)
        sha = r.match_info["sha"]
        if not re.fullmatch(r"[0-9a-f]{64}", sha):
            raise web.HTTPNotFound()
        data = await asyncio.get_running_loop().run_in_executor(None, pr.store.read_bytes, f"predict/uploads/{sha}.wasm")
        if not data:
            raise web.HTTPNotFound()
        return web.Response(body=data, content_type="application/wasm")

    async def work_results(r):
        if not worker_ok(r):
            return _json({"error": "unauthorized"}, 401)
        try:
            doc = await r.json()
        except Exception:
            doc = None
        if not await pr.set_results(doc):
            return _json({"error": "not a libaw-predict-results document"}, 400)
        return _json({"ok": True, "entrants": len(doc.get("entrants") or []), "games": len(doc.get("games") or [])})

    app.router.add_get("/predict/api/results.json", results)
    app.router.add_get("/predict/api/me", me)
    app.router.add_post("/predict/api/submit", submit)
    app.router.add_get("/predict/work/uploads.json", work_uploads)
    app.router.add_get("/predict/work/wasm/{sha}.wasm", work_wasm)
    app.router.add_post("/predict/work/results", work_results)
