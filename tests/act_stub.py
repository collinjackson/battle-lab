"""A stand-in hosted bot for tests and for bot authors trying the wire: a tiny act v1 server
(libaw-arena docs/act-v1.md). It refuses /act without its token (401), and plays the simplest legal
game there is: an Infantry from each free Base it owns while funds last, then it ends its turn.

    python3 tests/act_stub.py PORT TOKEN      # GET /health, POST /act on http://127.0.0.1:PORT
    python3 tests/act_stub.py --stdio         # for tools/playtest-bot-worker.py --cmd

make_app(token, log, bad) is what tests/test_playtest_bots.py runs. log, a list, gets each request body;
the first `bad` requests get an illegal answer (a build on the HQ at 0,0), for the strike log.
"""
import sys


def _items(v):
    return list(v.values()) if isinstance(v, dict) else list(v) if isinstance(v, list) else []


def pick(state):
    """build or end_turn for the player to move, from an AWBW-style turn file."""
    gs = state.get("gameState") or {}
    me = int(gs.get("currentTurnPId") or 0)
    funds = next((int(p.get("players_funds") or 0) for p in _items(gs.get("players")) if int(p.get("players_id") or 0) == me), 0)
    taken = {(int(u.get("units_x", -1)), int(u.get("units_y", -1))) for u in _items(gs.get("units")) if isinstance(u, dict)}
    bases = []
    for col in _items(gs.get("buildings")):
        for b in _items(col) if isinstance(col, (list, dict)) and not (isinstance(col, dict) and "buildings_x" in col) else [col]:
            if isinstance(b, dict) and str(b.get("buildings_players_id")) == str(me):
                bases.append(b)
    for b in bases:
        xy = (int(b["buildings_x"]), int(b["buildings_y"]))
        if funds >= 1000 and xy not in taken and int(b.get("terrain_id", 0)) in BASES:
            return {"type": "build", "at": list(xy), "unit": "Infantry"}
    return {"type": "end_turn"}


def _bases():
    """Owned Base terrain ids, from libaw's data/terrain.json (LIBAW_WEB, vendor/libaw or ../libaw)."""
    import json, os
    from pathlib import Path
    here = Path(__file__).resolve().parent.parent
    for d in (os.environ.get("LIBAW_WEB"), here / "vendor/libaw", here.parent / "libaw"):
        f = Path(d or "/nonexistent") / "data/terrain.json"
        if f.exists():
            t = json.loads(f.read_text())
            return {int(k) for k, v in t.items() if v.get("building") == "Base" and not str(v.get("name", "")).startswith("Neutral")}
    return {39, 44, 49, 54}   # Orange Star, Blue Moon, Green Earth, Yellow Comet


BASES = _bases()


def make_app(token, log=None, bad=0):
    from aiohttp import web   # here, so --stdio needs only the standard library
    left = [bad]

    async def health(r):
        return web.json_response({"ok": True, "name": "act-stub"})

    async def act(r):
        if r.headers.get("Authorization") != f"Bearer {token}":
            return web.json_response({"error": "unauthorized"}, status=401)
        body = await r.json()
        if log is not None:
            log.append(body)
        if left[0] > 0:
            left[0] -= 1
            return web.json_response({"type": "build", "at": [0, 0], "unit": "Infantry"})
        return web.json_response(pick(body.get("state") or {}))

    app = web.Application(client_max_size=8 << 20)
    app.router.add_get("/health", health)
    app.router.add_post("/act", act)
    return app


def stdio():
    """The same bot on stdin/stdout, for tools/playtest-bot-worker.py --cmd: a request a line in, an action a line out."""
    import json
    for line in sys.stdin:
        if line.strip():
            print(json.dumps(pick(json.loads(line).get("state") or {})), flush=True)


if __name__ == "__main__":
    if sys.argv[1:] == ["--stdio"]:
        stdio()
    else:
        from aiohttp import web
        web.run_app(make_app(sys.argv[2]), host="127.0.0.1", port=int(sys.argv[1]))
