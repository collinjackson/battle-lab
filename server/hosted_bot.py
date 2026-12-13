"""POST /practice/bot/search-ai: the practice page's Black Hole asks Search AI (a hosted act-v1 bot,
libaw-arena docs/act-v1.md) for one action. The relay adds the bot's bearer token, which only it
holds (env SEARCH_AI_TOKEN, from Secret Manager at deploy), so the page never has it. SEARCH_AI_URL
is the bot's endpoint (POST <url>/act). Without both the route answers 503 and the page plays
libaw's greedy bot instead.

Only the campaign's own maps are accepted: the state's terrain must hash to one of the maps in
campaign-maps.json (written at deploy from libaw by tools/campaign_maps.mjs) and hold the megabase
(libaw's terrain 1200/1201, which no AWBW map can have). Anything else, an AWBW ladder game say,
is refused (400, counted as "refused"), so the route can't be used to get moves for a real game.
The megabase is then translated for Search AI (an AWBW engine): walls as pipe, doors as bases.

The request is checked before it goes on (size, act-v1's keys and types); the bot gets 15 s. Every
request is logged with its outcome and latency (never the token or the body), and /practice/bot/stats
counts them, to watch the load on the bot's machine. No rate limit for now.
"""
import copy, hashlib, json, os, time
from pathlib import Path

from aiohttp import ClientSession, ClientTimeout, web

MAX_BODY = 2 * 1024 * 1024
TIMEOUT_S = float(os.environ.get("SEARCH_AI_TIMEOUT", "15"))
MAPS_FILE = Path(os.environ.get("CAMPAIGN_MAPS", Path(__file__).resolve().parent / "campaign-maps.json"))
WALL, DOOR = 1201, 1200   # libaw's megabase: no AWBW map has these
STATS = {"requests": 0, "ok": 0, "bad_request": 0, "refused": 0, "bot_error": 0, "timeout": 0, "unconfigured": 0, "ms_total": 0, "ms_max": 0}


def config():
    url = os.environ.get("SEARCH_AI_URL", "").strip().rstrip("/")
    token = os.environ.get("SEARCH_AI_TOKEN", "").strip()
    return (url, token) if url.startswith("https://") and token else (None, None)


def check(body):
    """An error message for a request that isn't act v1 (None when it's fine)."""
    if not isinstance(body, dict):
        return "body must be a JSON object"
    st = body.get("state")
    if not isinstance(st, dict) or not isinstance(st.get("gameState"), dict):
        return "state must be an AWBW-style turn file"
    if not isinstance(body.get("game"), str) or not 0 < len(body["game"]) <= 200:
        return "game must be a short string"
    for k in ("powers", "dives"):
        if not isinstance(body.get(k), bool):
            return f"{k} must be true or false"
    if not isinstance(body.get("banned"), list) or not all(isinstance(x, str) for x in body["banned"]):
        return "banned must be a list of unit names"
    if not isinstance(body.get("think_ms"), int) or not 0 < body["think_ms"] <= 60000:
        return "think_ms must be a number of milliseconds"
    return None


def _items(v):
    return list(v.values()) if isinstance(v, dict) else list(v) if isinstance(v, list) else []


def map_key(gs):
    """A map's identity: its size and terrain, building squares blanked (their owners change as the
    game goes) and listed. None when the terrain isn't readable."""
    try:
        cells, spots = {}, set()
        for col in _items(gs.get("terrain")):
            for c in _items(col):
                if c:
                    cells[(int(c["tiles_x"]), int(c["tiles_y"]))] = int(c["terrain_id"])
        for col in _items(gs.get("buildings")):
            for b in _items(col):
                if b:
                    spots.add((int(b["buildings_x"]), int(b["buildings_y"])))
        if not cells:
            return None
        w, h = max(x for x, _ in cells) + 1, max(y for _, y in cells) + 1
        if w * h > 10000:
            return None
        grid = [0 if (x, y) in spots else cells.get((x, y), -1) for y in range(h) for x in range(w)]
        return hashlib.sha256(json.dumps([w, h, grid, sorted(spots)]).encode()).hexdigest()
    except (KeyError, TypeError, ValueError):
        return None


_ALLOWED = None


def allowed():
    """The campaign maps' keys (from MAPS_FILE; none without it: then every map is refused)."""
    global _ALLOWED
    if _ALLOWED is None:
        try:
            doc = json.loads(MAPS_FILE.read_text())
            _ALLOWED = {k for k in (map_key(m) for m in doc.get("maps", [])) if k}
        except (OSError, ValueError):
            _ALLOWED = set()
    return _ALLOWED


def campaign_map(gs):
    """Whether a turn file's map is one of the campaign's (and has its megabase)."""
    ids = {int(c.get("terrain_id", 0)) for col in _items(gs.get("terrain")) for c in _items(col) if isinstance(c, dict)}
    return WALL in ids and DOOR in ids and map_key(gs) in allowed()


def for_awbw(state):
    """The state with the megabase as AWBW terrain: walls as horizontal pipe (nothing but a
    Piperunner crosses them; Black Hole can't build one), except walls beside a real pipe, which
    go as mountain so a Piperunner on that pipe can't ride into the megabase (no ground unit can
    reach them); doors as bases (Black Hole's while held)."""
    st = copy.deepcopy(state)
    gs = st["gameState"]
    cells = [c for col in _items(gs.get("terrain")) for c in _items(col) if isinstance(c, dict)]
    pipes = {(int(c["tiles_x"]), int(c["tiles_y"])) for c in cells if 101 <= int(c.get("terrain_id", 0)) <= 114}
    for c in cells:
        t = int(c.get("terrain_id", 0))
        if t == WALL:
            x, y = int(c["tiles_x"]), int(c["tiles_y"])
            beside = any((x + dx, y + dy) in pipes for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)))
            c["terrain_id"] = 2 if beside else 102
        elif t == DOOR:
            c["terrain_id"] = 92
    for col in _items(gs.get("buildings")):
        for b in _items(col):
            if isinstance(b, dict) and int(b.get("terrain_id", 0)) == DOOR:
                b["terrain_id"] = 92 if b.get("buildings_players_id") is not None else 35
    return st


def valid_action(a):
    return isinstance(a, dict) and a.get("type") in ("end_turn", "build", "power", "move")


def _log(outcome, ms, status=None):
    STATS["requests"] += 1
    STATS[outcome] += 1
    STATS["ms_total"] += ms
    STATS["ms_max"] = max(STATS["ms_max"], ms)
    print(f"practice bot search-ai {outcome}{f' {status}' if status else ''} {ms} ms (n={STATS['requests']})", flush=True)


async def search_ai(r):
    t0 = time.monotonic()
    ms = lambda: int((time.monotonic() - t0) * 1000)  # noqa: E731
    url, token = config()
    if not url:
        _log("unconfigured", ms())
        return web.json_response({"ok": False, "error": "Search AI isn't available"}, status=503)
    if (r.content_length or 0) > MAX_BODY:
        _log("bad_request", ms())
        return web.json_response({"ok": False, "error": "request too large"}, status=413)
    raw = await r.content.read(MAX_BODY + 1)
    if len(raw) > MAX_BODY:
        _log("bad_request", ms())
        return web.json_response({"ok": False, "error": "request too large"}, status=413)
    try:
        body = json.loads(raw)
    except ValueError:
        body = None
    bad = check(body)
    if bad:
        _log("bad_request", ms())
        return web.json_response({"ok": False, "error": bad}, status=400)
    if not campaign_map(body["state"]["gameState"]):
        _log("refused", ms())
        return web.json_response({"ok": False, "error": "Search AI plays only Battle Lab's campaign maps"}, status=400)
    body = {**body, "state": for_awbw(body["state"])}
    session = r.app.get("bot_session")
    own = session is None
    if own:
        session = ClientSession()
    try:
        async with session.post(f"{url}/act", data=json.dumps(body), timeout=ClientTimeout(total=TIMEOUT_S),
                                headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"}) as resp:
            if resp.status != 200:
                _log("bot_error", ms(), resp.status)
                return web.json_response({"ok": False, "error": f"Search AI answered {resp.status}"}, status=502)
            action = await resp.json(content_type=None)
    except TimeoutError:
        _log("timeout", ms())
        return web.json_response({"ok": False, "error": "Search AI took too long"}, status=504)
    except Exception:   # unreachable, bad JSON: never the token or the exception text (it may hold the URL)
        _log("bot_error", ms())
        return web.json_response({"ok": False, "error": "Search AI is unreachable"}, status=502)
    finally:
        if own:
            await session.close()
    if not valid_action(action):
        _log("bot_error", ms())
        return web.json_response({"ok": False, "error": "Search AI's answer isn't an action"}, status=502)
    _log("ok", ms())
    return web.json_response({"ok": True, "action": action, "ms": ms()}, headers={"Cache-Control": "no-store"})


async def stats(r):
    n = STATS["requests"]
    return web.json_response({**STATS, "ms_mean": round(STATS["ms_total"] / n) if n else 0, "configured": config()[0] is not None,
                              "campaign_maps": len(allowed())})


async def preflight(r):
    return web.Response(status=204)


def routes(app):
    app.router.add_post("/practice/bot/search-ai", search_ai)
    app.router.add_route("OPTIONS", "/practice/bot/search-ai", preflight)
    app.router.add_get("/practice/bot/stats", stats)
