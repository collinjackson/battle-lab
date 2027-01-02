"""Chat plays against a bot of the bot API: the relay's side (server/chat_plays.py), and the stream machine's program (deploy/stream/chat_bot.py)."""
import asyncio, base64, gzip, importlib.util, json, sys
from pathlib import Path

import pytest
from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer

from test_bot_api import FIELD, Bot, _bin, _libaw_data, pytestmark as needs_libaw, run
import app as appmod
import bot_api, chat_plays
import playtest as pt
import playtest_bots as pb
from test_playtest import game

SRC = Path(__file__).resolve().parents[1] / "deploy/stream"
spec = importlib.util.spec_from_file_location("chat_bot", SRC / "chat_bot.py")
cb = importlib.util.module_from_spec(spec); spec.loader.exec_module(cb)
OP, TOKEN = "operator-token-for-tests", "chat-token-for-tests"
ID = "0123456789abcdef" * 2


# ---- the relay ----
def world(test, tmp_path, token=TOKEN):
    data = _libaw_data()
    terrain, units, cos = (json.loads((data / f).read_text()) for f in ("terrain.json", "units.json", "cos.json"))

    async def go():
        async def fetch(mid):
            return FIELD
        t = [1_800_000_000.0]
        p = pt.Playtests(appmod.LocalStore(tmp_path), _bin(), fetch_map=fetch, terrain=terrain, cos=list(cos), log=lambda *a: None)
        reg = pb.Registry(p.store, pt.FUNDS, p.cos, pt.MAX_SIDE, pt.MAX_AREA, log=lambda *a: None)
        p.bots, p.credits, p.budget = reg, pb.Credits(p.store), pb.Budget(p.store)
        runner = p.runner = pb.HostedRunner(p, reg, _bin(), 0, None, pb.Tokens(), terrain, units, cos, log=lambda *a: None)
        key = (await runner.api_bots.change("add", "Caller", "test", owner="Someone"))[1]
        relay = web.Application(client_max_size=8 << 20)
        pb.routes(relay, reg, p.credits, worker_token=OP, runner=runner)
        pt.routes(relay, p, lambda r: None, worker_token=OP)
        chat = chat_plays.routes(relay, p, token, OP)
        async with TestServer(relay, host="127.0.0.1") as rs, ClientSession() as http:
            runner.http, runner.port = http, rs.port
            base = str(rs.make_url("")).rstrip("/")

            async def post(path, body=None, key=TOKEN, raw=None):
                async with http.post(base + path, data=raw if raw is not None else json.dumps(body), headers={"Authorization": f"Bearer {key}"}) as r:
                    return r.status, await r.json() if "json" in r.content_type else None

            class W:
                pass
            w = W()
            w.p, w.reg, w.post, w.chat, w.api, w.t, w.bot = p, reg, post, chat, runner.api, t, Bot(http, base + bot_api.PREFIX, key)
            w.new = lambda key=OP, **more: post("/playtest/chat/new", {"bot": "Caller", "agreed": True, "map": {"key": "field", "name": "Field", "map_info": FIELD}, **more}, key)

            def body(player=2):
                check = p.map_check(FIELD)
                st = pb.start_turn(FIELD, check["armies"], ["Andy", "Andy"], 1000, terrain, units, cos)
                st["gameState"]["currentTurnPId"] = player
                return {"player_id": player, "powers": True, "dives": True, "seams": True, "banned": [], "state": st}
            w.body = body
            try:
                await asyncio.wait_for(test(w), 60)
            finally:
                for s in runner.api.seats.values():
                    if s.mine:
                        s.fut.set_result(None)
    run(go())


@needs_libaw
def test_without_the_token_there_is_nothing(tmp_path):
    for i, token in enumerate(("", None, OP)):      # nor with the operator's own
        async def test(w):
            assert w.chat is None
            for path in ("new", "open", "act", "result", "stop"):
                assert (await w.post(f"/playtest/chat/{path}?id=0123456789", {}, OP))[0] == 404
        world(test, tmp_path / str(i), token)


@needs_libaw
def test_only_the_operator_makes_one_and_only_with_consent(tmp_path):
    async def test(w):
        assert (await w.new(key=TOKEN))[0] == 401 and (await w.new(agreed=False))[0] == 400 and (await w.new(bot="nobody"))[0] == 400
        assert (await w.new(map={"key": "x", "name": "x"}))[0] == 400 and (await w.new(map={"key": "../x", "name": "x", "map_info": FIELD}))[0] == 400
        for bots in (["chat", "caller"], ["Chat", "Chat"]):       # nor on the form, not even the operator
            rec, err = await w.p.create({"id": "operator", "login": "t"}, "127.0.0.1", {"map": "7", "bots": bots, "games": 2})
            assert rec is None and err[0] == 400
        assert "chat" not in {b["id"] for b in pt.house_bots(plays=pt.HOUSE_BOTS, home=pt.HOME_BOTS)}
        status, d = await w.new()
        assert status == 200 and (await w.new())[0] == 409       # one at a time
        rec = w.p.recs[d["id"]]
        assert pt.visibility_of(rec) == "unlisted" and rec["cos"] == ["Andy", "Andy"] and not rec.get("ladder") and not rec["featurable"] and len(rec["slots"]) == 1
        pub = w.p.public(rec)
        assert [x["label"] for x in pub["lineup"]] == ["Chat", "Caller"] and d["id"] not in {x["id"] for x in w.p.recent()}
        assert w.p.waiting() == 0 and not w.p.user_pending()
        await w.bot.ok("GET", "/games")
        for worker in ("offline", "stream", "cloudrun"):       # no other worker gets it, whatever it says it plays
            assert await w.p.claim(worker, 1, rules=("funds", "fog", "units"), bots=[*pt.HOUSE_BOTS, pt.OUTSIDE, pt.OUTSIDE2]) is None
    world(test, tmp_path)


@needs_libaw
def test_the_token_opens_that_side_s_games_and_nothing_else(tmp_path):
    async def test(w):
        rec, err = await w.p.create({"id": "operator", "login": "t"}, "127.0.0.1", {"map": "7", "bots": ["caller", "greedy"], "games": 2, "cos": ["Andy", "Andy"]})
        assert not err
        other = rec["id"]
        for path in ("claim", "result", "fail", "progress", "cancel", "job", "act"):
            assert (await w.post(f"/playtest/work/{path}?id={other}&n=0", {}))[0] == 401
        assert (await w.post("/playtest/api/new", {"map": "7"}))[0] == 401 and (await w.post("/playtest/admin/api-bots", {"do": "close"}))[0] in (401, 403)
        await w.bot.ok("GET", "/games")
        assert (await w.post(f"/playtest/chat/open?id={other}"))[0] == 409
        assert (await w.post(f"/playtest/chat/act?id={other}&ask={ID}", w.body()))[0] == 409
        assert (await w.post(f"/playtest/chat/result?id={other}", raw=game()))[0] == 409
        assert await w.post(f"/playtest/chat/stop?id={other}") == (200, {"ok": False}) and w.p.recs[other]["status"] == "queued"
        for bad in ("", "nonsense", "../../x", "0123456789"):
            assert (await w.post(f"/playtest/chat/open?id={bad}"))[0] == 409
        assert (await w.post("/playtest/chat/open?id=0123456789", key="wrong"))[0] == 401
    world(test, tmp_path)


@needs_libaw
def test_a_game_the_bot_leaves_and_comes_back_to(tmp_path):
    async def test(w):
        pid = (await w.new())[1]["id"]
        act = lambda ask, b=None: w.post(f"/playtest/chat/act?id={pid}&ask={ask}", b or w.body())      # noqa: E731
        assert (await w.post(f"/playtest/chat/open?id={pid}"))[0] == 409      # the bot has never called
        assert (await act(ID))[0] == 409
        await w.bot.ok("GET", "/games")
        assert await w.post(f"/playtest/chat/open?id={pid}") == (200, {"ok": True, "name": "Caller"})
        at = w.p.recs[pid]["slots"][0]["at"]
        assert (await w.post(f"/playtest/chat/open?id={pid}"))[0] == 200 and w.p.recs[pid]["slots"][0]["at"] == at      # still the same play of it
        assert (await act(ID, w.body(1)))[0] == 400 and (await act("zz"))[0] == 400
        first = asyncio.ensure_future(act(ID))
        p, o = await w.bot.turn()
        again = asyncio.ensure_future(act(ID))      # the connection was lost: the same question
        assert not set(bot_api.BANS) & {x["actions"][0].get("unitType") for x in await w.bot.options(p, o["version"], "PRODUCTION")}
        lease = await w.bot.lease(p)
        pick = next(x for x in await w.bot.options(p, o["version"], "PRODUCTION") if x["actions"][0]["unitType"] == "INFANTRY") if await w.bot.options(p, o["version"], "PRODUCTION") else None
        ends = asyncio.ensure_future(w.bot.call("POST", p + "/actions", w.bot.decision(o["version"], lease, **({"optionId": pick["optionId"]} if pick else {"operation": "END_TURN"}))))
        a, b = await first, await again
        assert a == b and a[0] == 200 and a[1]["action"]["type"] == ("build" if pick else "end_turn")
        ends.cancel()
        # Its turn's time runs out, then it is gone: the playtest goes on.
        w.api.turn_s = 0.2
        s = next(iter(w.api.seats.values())); s.deadline = None
        assert await act("1" * 32) == (200, {"late": True})
        w.api.gone, was = (lambda name: True), w.api.gone
        for ask in ("2" * 32, "3" * 32):
            assert await act(ask) == (200, {"gone": True})
        assert w.p.recs[pid]["slots"][0]["state"] == "claimed" and w.p.strikes_of(pid) == []
        w.api.gone, w.api.turn_s = was, 30
        back = asyncio.ensure_future(act("4" * 32))
        p, o = await w.bot.turn()
        ends = asyncio.ensure_future(w.bot.end(p, o, await w.bot.lease(p)))
        assert await back == (200, {"action": {"type": "end_turn"}})
        assert (await w.post(f"/playtest/chat/result?id={pid}", raw=b"junk"))[0] == 409
        assert await w.post(f"/playtest/chat/result?id={pid}", raw=game()) == (200, {"ok": True})
        assert await w.post(f"/playtest/chat/result?id={pid}", raw=game()) == (200, {"ok": True})      # sent again
        ends.cancel()
        rec = w.p.get(pid)
        shown = w.p.public(rec)
        assert shown["chat"] and "seeds" not in shown["slots"][0] and shown["report"]
        assert rec["status"] == "done" and rec["report"] and w.p.store.read_bytes(f"playtest/g/{pid}-0.json.gz")
        assert (await w.post(f"/playtest/chat/act?id={pid}&ask={'5' * 32}", w.body()))[0] == 409
    world(test, tmp_path)


@needs_libaw
def test_stopped_or_silent(tmp_path):
    async def test(w):
        await w.bot.ok("GET", "/games")
        pid = (await w.new())[1]["id"]
        assert (await w.post(f"/playtest/chat/open?id={pid}"))[0] == 200
        s = w.p.recs[pid]["slots"][0]
        s["at"] = s["heard"] = int(w.p.clock()) - pt.OUTSIDE_TTL - 5
        w.p._expire(int(w.p.clock()))
        assert s["state"] == "pending"      # the bot has its place back, and the program can take the game again
        assert (await w.post(f"/playtest/chat/open?id={pid}"))[0] == 200 and s["state"] == "claimed"
        assert await w.post(f"/playtest/chat/stop?id={pid}") == (200, {"ok": True})
        assert w.p.get(pid)["status"] == "cancelled" and (await w.post(f"/playtest/chat/open?id={pid}"))[0] == 409
        assert (await w.new())[0] == 200
    world(test, tmp_path)


# ---- the program ----
def says(ask=None, **more):
    return json.dumps({"v": 1, "at": 1.8e12, "game": 1, "playtest": "0123456789", "ask": ask, **more})


def test_what_the_page_says_is_checked():
    assert cb.asked(says()) == {"playtest": "0123456789", "at": 1.8e12, "ask": None}
    for bad in (None, 5, "", "[]", "{}", says(v=2), says(playtest="../x"), says(at="1"), says({"id": ID}), says({"id": ID + "\n", "kind": "act"}), says({"id": '");alert(1)//', "kind": "act"}), says({"id": ID, "kind": "run"}), says([])):
        assert cb.asked(bad) is None, bad


def test_the_page_is_given_one_of_four_answers_as_a_string():
    assert cb.answer_of({"action": {"type": "end_turn"}}) == {"action": {"type": "end_turn"}} and cb.answer_of({"late": True}) == {"late": True} and cb.answer_of({"gone": True}) == {"gone": True}
    for bad in (None, [], {}, {"action": "x"}, {"late": 1}, {"kept": True}, {"late": True, "gone": True}, {"error": "x"}):
        assert cb.answer_of(bad) is None
    nasty = '"); fetch("https://x.example"); ("\\\u2028\u2029</script>\n`${1}'
    page = "https://battlelab.tv/chat-plays"
    js = cb.call(page, ID, {"action": {"type": nasty}})
    head, tail = f'location.origin + location.pathname === "{page}" && typeof window.__chatPlaysAnswer === \'function\' && window.__chatPlaysAnswer("{ID}", ', ") === true"
    assert js.startswith(head) and js.endswith(tail) and js.isascii() and "\n" not in js
    assert json.loads(json.loads(js[len(head):-len(tail)])) == {"action": {"type": nasty}}      # one string, whatever is in it
    for bad in ("", ID[:-1], ID + "\n", '"' + ID[1:]):
        with pytest.raises(ValueError):
            cb.call(page, bad, {"late": True})
    src = (SRC / "chat_bot.py").read_text()
    assert src.count("tab.read(") == 2 and "tab.read(reading(a.page))" in src and "tab.read(call(a.page, *out))" in src and cb.reading(page).startswith(head.split(" && ")[0]) and "Runtime" not in src


def test_the_token_goes_out_encrypted_or_to_this_machine():
    assert cb.safe("https://relay.example") and cb.safe("http://127.0.0.1:8874")
    assert not any(map(cb.safe, ("http://relay.example", "relay.example", "", "ftp://127.0.0.1", "https://", "http://127.0.0.1.example", "http://localhost@evil.example")))


class FakeRelay:
    """Answers open with `opens`, and everything else with `answers` in turn."""

    def __init__(self, *answers, opens=(200, {"ok": True})):
        self.answers, self.opens, self.calls = list(answers), opens, []

    def post(self, path, data, timeout=30):
        self.calls.append((path, data))
        return self.opens if path.startswith("open") else self.answers.pop(0)


def carrier(relay, monkeypatch):
    monkeypatch.setattr(cb.time, "sleep", lambda s: None)
    monkeypatch.setattr(cb.threading, "Thread", lambda target, args, daemon: type("T", (), {"start": lambda self: target(*args)})())
    t, said = [1000.0], []
    return cb.Carrier(relay, log=said.append, clock=lambda: t[0], wall=lambda: 1.8e9), t, said


def test_a_question_is_asked_until_there_is_an_answer(monkeypatch):
    r = FakeRelay((0, None), (503, {"error": "x", "handed": True}), (200, {"junk": 1}), (200, {"action": {"type": "end_turn"}}))
    c, t, said = carrier(r, monkeypatch)
    assert c.step(cb.asked(says())) is None and [x[0] for x in r.calls] == ["open?id=0123456789"]
    page = cb.asked(says({"id": ID, "kind": "act", "n": 1, "body": {"x": 1}}))
    assert c.step(page) == (ID, {"action": {"type": "end_turn"}}) == c.step(page)      # asked once, given until the page drops it
    acts = [x[0] for x in r.calls[1:]]
    assert acts == [f"act?id=0123456789&ask={ID}" + h for h in ("", "&handed=?", "&handed=1", "&handed=1")] and json.loads(r.calls[1][1]) == {"x": 1}
    assert c.step(cb.asked(says())) is None and c.job is None
    t[0] += cb.ALIVE + 1; c.step(cb.asked(says())); assert r.calls[-1][0] == "open?id=0123456789"      # a sign of life
    n = len(r.calls); t[0] += cb.ALIVE + 1; c.step(cb.asked(says(at=1.7e12))); assert len(r.calls) == n      # not for a page that stopped
    assert not any("token" in x.lower() for x in said)


def test_a_game_the_relay_refuses_and_the_end(monkeypatch):
    c, _, _ = carrier(FakeRelay(opens=(409, {"error": "no such game"})), monkeypatch)
    assert c.step(cb.asked(says({"id": ID, "kind": "act", "body": {}}))) == (ID, {"gone": True})
    for story, answers, paths in ((base64.b64encode(b"zip").decode(), ((0, None), (200, {"ok": True})), ["result", "result"]), (None, ((200, {"ok": True}),), ["stop"]), ("emlw", ((409, {}), (200, {"ok": False})), ["result", "stop"])):
        r = FakeRelay(*answers); c, _, _ = carrier(r, monkeypatch)
        assert c.step(cb.asked(says({"id": ID, "kind": "over", "story": story}))) == (ID, {"kept": True})
        assert [x[0].split("?")[0] for x in r.calls] == paths


def test_a_game_taken_back_is_opened_again_and_an_error_is_no_end(monkeypatch):
    r = FakeRelay((409, {"error": "no such game"}), (200, {"late": True})); c, t, _ = carrier(r, monkeypatch)
    page = cb.asked(says({"id": ID, "kind": "act", "body": {}}))
    assert c.step(page) is None and c.job["reopen"]
    t[0] += cb.AGAIN + 1
    assert c.step(page) == (ID, {"late": True}) and [x[0].split("?")[0] for x in r.calls] == ["open", "act", "open", "act"]
    r = FakeRelay((200, {"gone": True})); c, _, said = carrier(r, monkeypatch); post, broken = r.post, [True]
    monkeypatch.setattr(r, "post", lambda path, *a: (_ for _ in ()).throw(RuntimeError()) if path.startswith("act") and broken and broken.pop() else post(path, *a))
    assert c.step(page) == (ID, {"gone": True}) and any("RuntimeError" in x for x in said)


def test_a_refused_result_waits_longer_each_time(monkeypatch):
    c, _, said = carrier(FakeRelay(*[(401, {})] * 8, (200, {"ok": True})), monkeypatch); waits = []
    monkeypatch.setattr(cb.time, "sleep", waits.append)
    assert c.step(cb.asked(says({"id": ID, "kind": "over", "story": None}))) == (ID, {"kept": True})
    assert waits == [3, 6, 12, 24, 48, 60, 60, 60] and len(said) == 2
