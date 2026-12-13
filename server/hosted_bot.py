"""POST /practice/bot/search-ai: the practice page's Black Hole asks Search AI (a hosted act-v1 bot,
libaw-arena docs/act-v1.md) for one action. The relay adds the bot's bearer token, which only it
holds (env SEARCH_AI_TOKEN, from Secret Manager at deploy), so the page never has it. SEARCH_AI_URL
is the bot's endpoint (POST <url>/act). Without both the route answers 503 and the page plays
libaw's greedy bot instead.

The request is checked before it goes on (size, act-v1's keys and types); the bot gets 15 s. Every
request is logged with its outcome and latency (never the token or the body), and /practice/bot/stats
counts them, to watch the load on the bot's machine. No rate limit for now.
"""
import json, os, time

from aiohttp import ClientSession, ClientTimeout, web

MAX_BODY = 2 * 1024 * 1024
TIMEOUT_S = float(os.environ.get("SEARCH_AI_TIMEOUT", "15"))
STATS = {"requests": 0, "ok": 0, "bad_request": 0, "bot_error": 0, "timeout": 0, "unconfigured": 0, "ms_total": 0, "ms_max": 0}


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
    return web.json_response({**STATS, "ms_mean": round(STATS["ms_total"] / n) if n else 0, "configured": config()[0] is not None})


async def preflight(r):
    return web.Response(status=204)


def routes(app):
    app.router.add_post("/practice/bot/search-ai", search_ai)
    app.router.add_route("OPTIONS", "/practice/bot/search-ai", preflight)
    app.router.add_get("/practice/bot/stats", stats)
