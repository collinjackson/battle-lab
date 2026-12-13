import asyncio, json, os, shutil, subprocess, sys
from pathlib import Path

import pytest

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import hosted_bot  # noqa: E402

TOKEN = "s3cret-token-for-tests-only-0123456789"
def turn(rows, buildings=()):
    """A turn file's gameState: rows of terrain ids, buildings [(x, y, terrain_id, owner)]."""
    terrain = {str(x): {str(y): {"tiles_x": x, "tiles_y": y, "terrain_id": t} for y, t in enumerate(col)} for x, col in enumerate(zip(*rows))}
    cols = {}
    for x, y, t, o in buildings:
        cols.setdefault(str(x), {})[str(y)] = {"buildings_x": x, "buildings_y": y, "terrain_id": t, "buildings_players_id": o}
    return {"currentTurnPId": 2, "terrain": terrain, "buildings": cols}


CAMPAIGN = turn([[1, 1201, 1201, 1201, 1], [3, 1201, 1201, 1201, 3], [3, 1200, 1200, 1200, 3], [1, 1, 42, 1, 1]],
                [(1, 2, 1200, 2), (2, 2, 1200, 2), (3, 2, 1200, 2), (2, 3, 42, 1)])
AWBW = turn([[1, 2, 3, 1, 1], [3, 28, 28, 1, 3], [3, 1, 39, 1, 3], [1, 1, 42, 1, 1]], [(2, 2, 39, 1), (2, 3, 42, 1)])


@pytest.fixture(autouse=True)
def campaign_maps(tmp_path, monkeypatch):
    f = tmp_path / "campaign-maps.json"
    f.write_text(json.dumps({"maps": [{"terrain": CAMPAIGN["terrain"], "buildings": CAMPAIGN["buildings"]}]}))
    monkeypatch.setattr(hosted_bot, "MAPS_FILE", f)
    monkeypatch.setattr(hosted_bot, "_ALLOWED", None)


BODY = {"state": {"gameState": CAMPAIGN}, "game": "practice-1", "powers": False, "dives": False, "banned": [], "think_ms": 10000}


def run(coro):
    return asyncio.run(coro)


async def with_bot(handler, fn, monkeypatch):
    """A fake hosted bot (handler for POST /act) and the relay route pointed at it."""
    bot = web.Application()
    bot.router.add_post("/act", handler)
    async with TestServer(bot) as bs:
        monkeypatch.setenv("SEARCH_AI_URL", "https://bot.invalid")
        monkeypatch.setenv("SEARCH_AI_TOKEN", TOKEN)
        app = web.Application()
        hosted_bot.routes(app)
        # The route posts to SEARCH_AI_URL; point it at the fake (http) by patching config.
        monkeypatch.setattr(hosted_bot, "config", lambda: (str(bs.make_url("")).rstrip("/"), TOKEN))
        async with TestClient(TestServer(app)) as c:
            return await fn(c)


def test_forwards_with_the_token_and_never_echoes_it(monkeypatch):
    seen = {}

    async def act(r):
        seen["auth"] = r.headers.get("Authorization")
        seen["body"] = await r.json()
        return web.json_response({"type": "end_turn"})

    async def go(c):
        r = await c.post("/practice/bot/search-ai", data=json.dumps(BODY), headers={"Content-Type": "text/plain"})
        return r.status, await r.text()

    status, text = run(with_bot(act, go, monkeypatch))
    assert status == 200 and json.loads(text)["action"] == {"type": "end_turn"}
    assert seen["auth"] == f"Bearer {TOKEN}" and seen["body"]["game"] == "practice-1"
    assert TOKEN not in text
    # The bot gets AWBW terrain: walls as pipe, doors as Black Hole bases.
    gs = seen["body"]["state"]["gameState"]
    ids = {c["terrain_id"] for col in gs["terrain"].values() for c in col.values()}
    assert 1200 not in ids and 1201 not in ids and {102, 92} <= ids
    assert gs["buildings"]["1"]["2"]["terrain_id"] == 92


def test_only_the_campaigns_maps_are_accepted(monkeypatch):
    """An AWBW map (a ladder game, say) never reaches Search AI; nor a megabase on another map."""
    calls = []

    async def act(r):
        calls.append(1)
        return web.json_response({"type": "end_turn"})

    other = json.loads(json.dumps(CAMPAIGN))
    other["terrain"]["0"]["3"]["terrain_id"] = 28   # same megabase, one square different

    async def go(c):
        out = []
        for gs in (AWBW, other, {**CAMPAIGN, "terrain": {}}):
            r = await c.post("/practice/bot/search-ai", data=json.dumps({**BODY, "state": {"gameState": gs}}))
            out.append((r.status, (await r.json())["error"]))
        out.append((await c.get("/practice/bot/stats")).status)
        stats = await (await c.get("/practice/bot/stats")).json()
        return out, stats

    out, stats = run(with_bot(act, go, monkeypatch))
    assert [o[0] for o in out[:3]] == [400, 400, 400] and not calls
    assert all("campaign" in o[1] for o in out[:3])
    assert stats["refused"] >= 3 and stats["campaign_maps"] == 1


@pytest.mark.skipif(not shutil.which("node") or not (Path(os.environ.get("LIBAW", Path(__file__).resolve().parents[2] / "libaw")) / "web/pkg/libaw_wasm.js").exists(),
                    reason="needs node and libaw's web/pkg")
def test_the_real_campaign_maps(tmp_path, monkeypatch):
    """tools/campaign_maps.mjs from libaw: its maps are accepted and hold the megabase."""
    libaw = Path(os.environ.get("LIBAW", Path(__file__).resolve().parents[2] / "libaw"))
    out = tmp_path / "maps.json"
    subprocess.run(["node", str(Path(__file__).resolve().parents[1] / "tools/campaign_maps.mjs"), str(libaw), str(out)], check=True, capture_output=True)
    monkeypatch.setattr(hosted_bot, "MAPS_FILE", out)
    monkeypatch.setattr(hosted_bot, "_ALLOWED", None)
    maps = json.loads(out.read_text())["maps"]
    assert len(hosted_bot.allowed()) == 4   # Hard Rain (area in play, whole map), the free game, the bonus mission
    assert all(hosted_bot.campaign_map(m) for m in maps)
    assert not hosted_bot.campaign_map(AWBW)


def test_bad_requests_are_refused_before_the_bot(monkeypatch):
    calls = []

    async def act(r):
        calls.append(1)
        return web.json_response({"type": "end_turn"})

    async def go(c):
        out = []
        for body in ["not json", json.dumps({**BODY, "state": "x"}), json.dumps({**BODY, "think_ms": "soon"}), "x" * (hosted_bot.MAX_BODY + 10)]:
            r = await c.post("/practice/bot/search-ai", data=body)
            out.append((r.status, await r.text()))
        return out

    out = run(with_bot(act, go, monkeypatch))
    assert [s for s, _ in out] == [400, 400, 400, 413] and not calls
    assert all(TOKEN not in t for _, t in out)


def test_timeout_and_errors_answer_without_the_token(monkeypatch):
    monkeypatch.setattr(hosted_bot, "TIMEOUT_S", 0.3)

    async def slow(r):
        await asyncio.sleep(2)
        return web.json_response({"type": "end_turn"})

    async def go(c):
        r = await c.post("/practice/bot/search-ai", data=json.dumps(BODY))
        return r.status, await r.text()

    status, text = run(with_bot(slow, go, monkeypatch))
    assert status == 504 and TOKEN not in text

    async def broken(r):
        return web.Response(status=401, text=f"bad token {TOKEN}")

    status, text = run(with_bot(broken, go, monkeypatch))
    assert status == 502 and TOKEN not in text

    async def nonsense(r):
        return web.json_response({"hello": 1})

    status, text = run(with_bot(nonsense, go, monkeypatch))
    assert status == 502


def test_unconfigured_is_503(monkeypatch):
    monkeypatch.delenv("SEARCH_AI_URL", raising=False)
    monkeypatch.delenv("SEARCH_AI_TOKEN", raising=False)

    async def go():
        app = web.Application()
        hosted_bot.routes(app)
        async with TestClient(TestServer(app)) as c:
            r = await c.post("/practice/bot/search-ai", data=json.dumps(BODY))
            s = await (await c.get("/practice/bot/stats")).json()
            return r.status, s

    status, s = run(go())
    assert status == 503 and s["configured"] is False and s["unconfigured"] >= 1


def test_walls_beside_a_pipe_go_as_mountain():
    """A Piperunner on the campaign's pipe can't ride into the megabase in Search AI's view: the
    walls beside a pipe go as mountain, the rest as pipe; doors as bases."""
    cell = lambda x, y, t: {"tiles_x": x, "tiles_y": y, "terrain_id": t}  # noqa: E731
    gs = {"terrain": {"0": {"0": cell(0, 0, hosted_bot.WALL), "1": cell(0, 1, hosted_bot.WALL), "2": cell(0, 2, hosted_bot.DOOR)},
                      "1": {"0": cell(1, 0, 114), "1": cell(1, 1, 1), "2": cell(1, 2, 1)}}, "buildings": {}}
    out = hosted_bot.for_awbw({"gameState": gs})["gameState"]["terrain"]
    assert [out["0"][k]["terrain_id"] for k in "012"] == [2, 102, 92]
    assert gs["terrain"]["0"]["0"]["terrain_id"] == hosted_bot.WALL, "the request's own state is untouched"
