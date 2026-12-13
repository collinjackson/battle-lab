import asyncio, json, sys
from pathlib import Path

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import hosted_bot  # noqa: E402

TOKEN = "s3cret-token-for-tests-only-0123456789"
BODY = {"state": {"gameState": {"currentTurnPId": 2}}, "game": "practice-1", "powers": False, "dives": False, "banned": [], "think_ms": 10000}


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
