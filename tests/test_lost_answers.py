"""An error on the way between a bot and the relay, or in the relay, never costs the bot a turn (2026-12-30: the proxy in
front of the relay answered 500 to a bot's move, the relay asked again, and the bot took that for a refusal)."""
import asyncio, importlib.util, json, threading
from pathlib import Path

import pytest
from aiohttp import ClientSession, web
from aiohttp.test_utils import TestClient, TestServer

from test_playtest_bots import ENTRY, run, setup
import playtest_bots as pb

spec = importlib.util.spec_from_file_location("bot_worker", Path(__file__).resolve().parent.parent / "tools/playtest-bot-worker.py")
bw = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bw)
TOKEN = "a-token-long-enough-1"
MOVE = {"type": "move", "unit_id": 3, "path": [[0, 0]], "then": {"type": "wait"}}


def relay(tmp_path, monkeypatch, tok=TOKEN):
    monkeypatch.setenv("PLAYTEST_BOT_TOKEN_STUB", tok)
    p, _, reg = setup(tmp_path)
    entry = reg.upsert({**ENTRY, "mode": "connect", "think_ms": 5000})
    runner = pb.HostedRunner(p, reg, "", 0, None, pb.Tokens(), {}, {}, {}, log=lambda *a: None)
    app = web.Application()
    pb.routes(app, reg, p.credits, worker_token="op", runner=runner)
    return app, runner, entry


@pytest.mark.parametrize("fault", ["before", "after", "poll", "many"])
def test_a_proxy_that_fails_costs_nothing(tmp_path, monkeypatch, fault):
    """before: the reply never reached the relay; after: only the relay's word that it had it was lost; poll: the request
    was lost on its way to the bot; many: three failures in a row. The bot is asked once for each decision."""
    async def go():
        app, runner, entry = relay(tmp_path, monkeypatch)
        asked, left = [], {"reply": 3 if fault == "many" else 0 if fault == "poll" else 1, "poll": 1 if fault == "poll" else 0}
        async with TestServer(app) as up, ClientSession() as http:
            async def through(r):
                what = r.path.rsplit("/", 1)[-1]
                body = await r.read()
                async def send():
                    async with http.post(up.make_url(r.path_qs), data=body, headers={"Authorization": r.headers["Authorization"]}) as a:
                        return a.status, await a.read()
                if left[what] and fault != "poll":
                    left[what] -= 1
                    if fault == "after":
                        assert (await send())[0] == 200
                    return web.Response(status=500, text="proxy")
                status, out = await send()
                if left[what] and json.loads(out).get("request"):
                    left[what] -= 1
                    return web.Response(status=502, text="proxy")
                return web.Response(status=status, body=out, content_type="application/json")
            proxy = web.Application()
            proxy.router.add_post("/playtest/api/bot/{what}", through)

            class Bot:
                def ask(self, req, timeout):
                    asked.append(req)
                    return MOVE if len(asked) == 1 else {"type": "end_turn"}
            async with TestServer(proxy) as px:
                stop = threading.Event()
                monkeypatch.setattr(bw, "POLL_WAIT", 1)
                t = threading.Thread(target=bw.serve, args=(bw.Relay(str(px.make_url("")), "stub", TOKEN), Bot(), stop, False, "a-0"), daemon=True)
                t.start()
                try:
                    assert await runner._ask_worker(entry, None, {"game": "g", "state": {"n": 1}}) == (MOVE, None)
                    assert await runner._ask_worker(entry, None, {"game": "g", "state": {"n": 2}}) == ({"type": "end_turn"}, None)
                finally:
                    stop.set()
                    await asyncio.get_running_loop().run_in_executor(None, t.join, 10)
        assert [x["state"]["n"] for x in asked] == [1, 2] and all("again" not in x and "id" not in x for x in asked)
    run(go())


def test_a_request_handed_out_again_says_so_and_an_answer_counts_once(tmp_path, monkeypatch):
    """For a worker that doesn't send its answer again: the same id and "again" tell a repeat from a refusal."""
    async def go():
        app, runner, entry = relay(tmp_path, monkeypatch)
        auth = {"Authorization": f"Bearer {TOKEN}"}
        async with TestClient(TestServer(app)) as c:
            poll = lambda: c.post("/playtest/api/bot/poll?bot=stub&wait=1&slot=a", headers=auth)     # noqa: E731
            ask = asyncio.ensure_future(runner._ask_worker(entry, None, {"game": "g", "state": {}}))
            one = (await (await poll()).json())["request"]
            two = (await (await poll()).json())["request"]
            assert "again" not in one and two["again"] is True and two["id"] == one["id"]
            for _ in range(2):
                r = await c.post(f"/playtest/api/bot/reply?bot=stub&id={one['id']}", json={"action": MOVE}, headers=auth)
                assert r.status == 200 and (await r.json())["ok"]
            assert await ask == (MOVE, None)
            ask = asyncio.ensure_future(runner._ask_worker(entry, None, {"game": "g", "state": {}}))
            three = (await (await poll()).json())["request"]
            assert three["id"] != one["id"] and "again" not in three        # a new decision, or a refused one asked anew
            ask.cancel()
            assert (await c.post("/playtest/api/bot/reply?bot=stub&id=nope", json={}, headers=auth)).status == 409
    run(go())


def test_a_token_that_cannot_be_read_is_not_a_wrong_one(tmp_path, monkeypatch):
    """A 401 ends the bot's worker for good."""
    async def go():
        app, runner, entry = relay(tmp_path, monkeypatch)
        monkeypatch.delenv("PLAYTEST_BOT_TOKEN_STUB")

        async def none(e):
            return None
        good, runner.tokens.get = runner.tokens.get, none
        auth = {"Authorization": f"Bearer {TOKEN}"}
        async with TestClient(TestServer(app)) as c:
            assert (await c.post("/playtest/api/bot/poll?bot=stub&wait=0", headers=auth)).status == 503
            runner.tokens.get = good
            monkeypatch.setenv("PLAYTEST_BOT_TOKEN_STUB", TOKEN)
            assert (await c.post("/playtest/api/bot/poll?bot=stub&wait=0", headers=auth)).status == 200
            assert (await c.post("/playtest/api/bot/poll?bot=stub&wait=0", headers={"Authorization": "Bearer wrong"})).status == 401
    run(go())


def test_the_relays_own_error_is_no_strike(tmp_path):
    async def go():
        p, _, reg = setup(tmp_path)
        runner = pb.HostedRunner(p, reg, "", 0, None, pb.Tokens(), {}, {}, {}, log=lambda *a: None)
        g = runner.games["k"] = pb.Game({**ENTRY, "mode": "connect"}, "-", {"id": "0123456789", "n": 0, "seed": 1})

        async def breaks(*a):
            raise RuntimeError("ours")
        runner._ask_worker = breaks
        app = web.Application()
        app.router.add_post("/playtest/hosted/{key}/act", runner.act)
        async with TestClient(TestServer(app, host="127.0.0.1")) as c:
            assert (await c.post("/playtest/hosted/k/act", json={"state": {}})).status == 503
        assert g.failed == 0 and not g.fails and "the relay failed" in g.abort      # play() stops the game: it goes back in the queue
    run(go())
