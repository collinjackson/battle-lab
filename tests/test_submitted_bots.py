"""The page of submitted bots (server/submitted_bots.py): who may open it, what it says, and its actions. The page itself is
in tests/submitted-bots.test.mjs."""
import json, re

import pytest

from test_my_bots import ADMIN, ORIGIN, SECRET, rec, world
from test_modules import MOD, SHA, WASM, lab
import submitted_bots as sb
import twitch_session

ME, DATA = "900", sb.AT + "/data"
ALL = (sb.AT, sb.AT + "/page.js", DATA)


@pytest.fixture(autouse=True)
def operator(monkeypatch):
    monkeypatch.setenv("OPERATOR_TWITCH_IDS", f"{ME} 901")


async def ask(w, method, path, uid=None, body=None, **headers):
    h = {**({"Cookie": f"{twitch_session.COOKIE}={twitch_session.make_cookie(SECRET, uid, 'boss' if uid == ME else f'user{uid}')}"} if uid else {}), **headers}
    async with w.http.request(method, w.base + path, data=body, headers=h) as r:
        return r.status, await r.text(), r.headers


async def act(w, uid, do, key, to=None, **headers):
    s, text, _ = await ask(w, "POST", DATA, uid, json.dumps({"do": do, "id": key, **({} if to is None else {"to": to})}), **{"Origin": ORIGIN, "Content-Type": "application/json", **headers})
    return s, json.loads(text) if s != 404 else text


async def seen(w):
    s, text, h = await ask(w, "GET", DATA, ME)
    assert s == 200 and h["Cache-Control"] == "no-store" and "Access-Control-Allow-Origin" not in h
    return {b["name"]: b for b in json.loads(text)["bots"]}


def test_everyone_else_gets_a_404(tmp_path):
    async def test(w):
        await w.do("71", "add", contact="ann#1234", source="https://github.com/ann/bot")
        bot = w.bots.named("my-bot")["id"]
        nowhere = await ask(w, "GET", "/playtest/api/admin/nothing")
        forged = {"Cookie": f"{twitch_session.COOKIE}={twitch_session.make_cookie('guess', ME, 'boss')}"}
        # Nobody, someone, a bot's owner, a name that isn't an id, a cookie we didn't sign, and the operator's token.
        for uid, headers in ((None, {}), ("72", {}), ("71", {}), ("boss", {}), ("9000", {}), (None, forged), (None, {"Authorization": f"Bearer {ADMIN}"})):
            for path in ALL:
                for method in ("GET", "POST", "PUT", "DELETE", "OPTIONS"):
                    s, text, h = await ask(w, method, path, uid, **headers)
                    assert (s, text) == nowhere[:2] and "Allow" not in h, (uid, method, path)
            for do in sb.BOT_DO + sb.VERSION_DO:
                assert (await act(w, uid, do, bot, "stolen", **headers)) == (404, nowhere[1])
        assert w.bots.named("my-bot")["enabled"] and not w.bots.doc.get("blocked")
        for path in ALL:
            s, _, h = await ask(w, "GET", path, ME)
            assert s == 200 and h["Cache-Control"] == "no-store" and "frame-ancestors 'none'" in h["Content-Security-Policy"] and h["X-Frame-Options"] == "DENY"
            assert (await ask(w, "PUT", path, ME))[0] == 404
        assert not DATA.endswith(".json")       # app.cors would open it to every site
        assert (await seen(w))["my-bot"]["contact"] == "ann#1234" and "ann#" not in "".join(w.logs)
    world(test, tmp_path)


def test_nobody_without_the_setting(tmp_path, monkeypatch):
    assert sb.operators(" 12  34\n") == {"12", "34"}
    assert sb.operators(None) == sb.operators("") == sb.operators("boss operator None ١٢") == frozenset()
    monkeypatch.delenv("OPERATOR_TWITCH_IDS")

    async def test(w):
        for uid in (None, ME, "operator", "None", ""):
            assert (await ask(w, "GET", DATA, uid))[0] == 404
    world(test, tmp_path)


def test_what_it_says_and_does(tmp_path):
    async def test(w):
        key = (await w.do("71", "add", login="ann", contact="ann#1234", source="https://github.com/ann/bot"))[1]["key"]
        w.late[0] = 100
        await w.do("72", "add", "newer", hidden=True)
        await w.admin(do="add", name="by-hand", owner="Someone")
        await w.do("71", "rename", to="renamed", login="ann")
        assert await w.me(key) == 200
        w.reg.count_game("renamed"); w.reg.count_played("renamed")
        bots = await seen(w)
        assert list(bots)[-1] == "renamed" and set(bots) == {"renamed", "newer", "by-hand"}
        b = bots["renamed"]
        assert (b["was"], b["owner"], b["source"], b["contact"], b["state"], b["today"], b["played"], b["hidden"], b["blocked"]) == (["my-bot"], "ann", "https://github.com/ann/bot", "ann#1234", "up", 1, 1, False, False)
        assert b["seen"] == w.bots.clock() and bots["newer"]["seen"] is None and bots["newer"]["hidden"] and not bots["by-hand"]["account"]
        text = json.dumps(bots)
        assert key not in text and "sha256" not in text and '"71"' not in text

        for do, field, now in (("off", "enabled", False), ("on", "enabled", True), ("hide", "hidden", True), ("show", "hidden", False), ("block", "blocked", True), ("unblock", "blocked", False)):
            s, d = await act(w, ME, do, b["id"])
            assert s == 200 and next(x for x in d["bots"] if x["id"] == b["id"])[field] is now, do
            if do in ("block", "unblock"):     # the link is kept on record, and shown to others only while the account isn't blocked
                assert w.bots.named("renamed")["source"] == b["source"] and w.reg.get("renamed")["link"] == (None if do == "block" else b["source"])
            if do == "off":
                assert (await w.do("71", "on", "renamed"))[0] == 403        # its owner can't
        assert w.bots.named("renamed")["log"][-1]["by"] == "boss"
        assert (await act(w, ME, "block", bots["by-hand"]["id"]))[0] == 400 and (await act(w, ME, "off", "bot-gone"))[0] == 409
        # Nothing about ranked games, nothing else, and only from the page itself.
        for do in ("approve", "delete", "rotate", "revoke", "add", "close", None, ["off"]):
            assert (await act(w, ME, do, b["id"]))[0] == 400, do
        for bad in ({"Origin": "https://evil.example"}, {"Origin": "null"}, {"Sec-Fetch-Site": "same-site"}, {"Content-Type": "text/plain"}):
            assert (await act(w, ME, "off", bots["newer"]["id"], **bad))[0] == 403
        for body in ("[]", "{", "5", "x" * 5000):
            assert (await ask(w, "POST", DATA, ME, body, **{"Origin": ORIGIN, "Content-Type": "application/json"}))[0] == 400
        assert (await seen(w))["newer"]["enabled"]
    world(test, tmp_path)


def test_asking_for_a_proof(tmp_path):
    class Games:
        asked = []

        def admin(self, bot):
            return [{"game": "proof-1", "bot": bot}]

        async def ask(self, game, turn, by):
            if turn == "9":
                raise ValueError("Its bot's turns are 0, 2.")
            self.asked.append((game, turn, by))

    async def test(w):
        await w.do("71", "add")
        assert (await act(w, ME, "ask-proof", "proof-1", "2"))[0] == 409 and (await seen(w))["my-bot"]["proofs"] == []     # no such games here
        w.runner.api.proof_games = Games()
        b = (await seen(w))["my-bot"]
        assert b["proofs"] == [{"game": "proof-1", "bot": b["id"]}]
        assert (await act(w, "71", "ask-proof", "proof-1", "2"))[0] == 404      # its author can't
        assert (await act(w, ME, "ask-proof", "proof-1"))[0] == 400 and (await act(w, ME, "ask-proof", "proof-1", "9")) == (400, {"error": "Its bot's turns are 0, 2."})
        assert (await act(w, ME, "ask-proof", "proof-1", " 2 "))[0] == 200 and Games.asked == [("proof-1", "2", "boss")]
    world(test, tmp_path)


def test_renaming(tmp_path):
    async def test(w):
        key = (await w.do("71", "add", "RoboDevJ-098", login="ann"))[1]["key"]
        await w.do("72", "add", "other-bot")
        bot = w.bots.named("robodevj-098")["id"]
        mine = lambda d: d["bots"][0]
        assert mine(await w.mine("71"))["renamed"] is None
        # The owner's own three renames today are used up; ours don't need one.
        for to in ("one-bot", "two-bot", "three-bot"):
            assert (await w.do("71", "rename", w.bots.bots[bot]["name"], to=to))[0] == 200
        assert (await w.do("71", "rename", "three-bot", to="four-bot"))[0] == 429 and mine(await w.mine("71"))["renamed"] is None
        spent = json.dumps(w.bots.doc["today"])
        w.reg.count_game("three-bot"); w.reg.count_played("three-bot")
        s, d = await act(w, ME, "rename", bot, " Tank-Rush ")
        b = next(x for x in d["bots"] if x["id"] == bot)
        assert s == 200 and b["name"] == "Tank-Rush" and b["was"][-1] == "three-bot" and (b["today"], b["played"]) == (1, 1)
        assert json.dumps(w.bots.doc["today"]) == spent and await w.me(key) == 200
        assert mine(await w.mine("71"))["renamed"] == {"from": "three-bot", "at": w.bots.clock()} and "boss" not in json.dumps(await w.mine("71"))
        # The owner's checks: taken, look-alike, reserved, not a name. The old name is still only theirs.
        for to in ("other-bot", "0therbot", "Official-Bot", "x y", "<b>", "", "Tank-Rush"):
            s, d = await act(w, ME, "rename", bot, to)
            assert s == 400 and d["error"], to
        assert (await act(w, ME, "rename", bot))[0] == 400 and (await w.do("72", "add", "three-bot"))[0] == 400
        # Not during its games, but for its capitals.
        w.p.recs["0123456789"] = rec("0123456789", "tank-rush")
        s, d = await act(w, ME, "rename", bot, "faster-bot")
        assert s == 400 and "Tank-Rush has a game being played or waiting" in d["error"]
        assert (await act(w, ME, "rename", bot, "TANK-rush"))[0] == 200 and mine(await w.mine("71"))["renamed"]["from"] == "Tank-Rush"
        del w.p.recs["0123456789"]
        # Its owner renames it again: that name is their own.
        w.late[0] = 86400
        assert mine((await w.do("71", "rename", "tank-rush", to="my-own"))[1])["renamed"] is None
    world(test, tmp_path)


def test_renaming_a_bot_that_runs_here(tmp_path):
    async def test(w):
        await w.do("71", "add", module=MOD)
        bot = w.bots.named("my-bot")["id"]
        s, d = await act(w, ME, "rename", bot, "new-name")
        assert s == 400 and "being checked" in d["error"]
        await w.check()
        s, d = await act(w, ME, "rename", bot, "New-Name")
        b = d["bots"][0]
        assert s == 200 and b["name"] == "New-Name" and b["state"] == "up" and b["versions"][0]["playing"] and w.reg.get("new-name")["module"] == SHA
        await w.modadmin(do="approve", name="new-name", sha256=SHA, how="x")
        s, d = await act(w, ME, "rename", bot, "another")
        assert s == 400 and "approved for ranked games" in d["error"]
    lab(test, tmp_path)


def test_public_playtests_only(tmp_path):
    async def test(w):
        await w.do("71", "add")
        await w.do("71", "rename", to="ReNamed")

        def put(pid, bot, vis="public", by="5", at=1):
            w.p.index[pid] = {"id": pid, "created": at, "visibility": vis, "twitch_id": by, "bot": None, "lineup": [bot, "FlakBot 53"], "map": {"name": f"map {pid}"}}
        put("old", "my-bot")
        put("new", "ReNamed", at=9)
        put("secret1", "renamed", "private", "71")
        put("secret2", "renamed", "unlisted")
        put("secret3", "renamed", by="operator")
        put("other", "somebody")
        b = (await seen(w))["ReNamed"]      # as its owner typed it
        assert b["playtests"] == [{"id": "new", "map": "map new", "created": 9}, {"id": "old", "map": "map old", "created": 1}] and "secret" not in json.dumps(b)
    world(test, tmp_path)


def test_versions(tmp_path):
    async def test(w):
        await w.do("71", "add", module=MOD, login="ann", contact="ann#1")
        v = (await seen(w))["my-bot"]["versions"][0]
        assert (v["status"], v["tag"], v["repo"], v["playing"], v["approved"]) == ("queued", "v1", MOD["repo"], False, None) and "account" not in v
        w.box.verdict = {"ok": False, "code": "fuel", "against": "greedy", "day": 3}
        await w.check()
        v = (await seen(w))["my-bot"]["versions"][0]
        assert v["status"] == "failed" and "day 3" in v["why"]
        w.host.wasm, w.box.down = WASM + b"2", True
        await w.do("71", "version", module=MOD)
        for _ in range(3):
            await w.check()
        v = (await seen(w))["my-bot"]["versions"]
        assert {x["status"] for x in v} == {"error", "failed"}
        wrong = next(x for x in v if x["status"] == "error")
        assert (await act(w, "71", "retry", wrong["id"]))[0] == 404
        w.box.down, w.box.verdict = False, {"ok": True}
        assert (await act(w, ME, "retry", wrong["id"]))[0] == 200 and await w.check()
        b = (await seen(w))["my-bot"]
        assert b["state"] == "up" and [x["id"] for x in b["versions"] if x["playing"]] == [wrong["id"]]
        s, d = await act(w, ME, "withdraw", wrong["id"])
        assert s == 200 and {x["id"]: x["status"] for x in d["bots"][0]["versions"]}[wrong["id"]] == "withdrawn" and w.reg.public() == []
        assert (await act(w, ME, "off", wrong["id"]))[0] == 409 and (await act(w, ME, "approve", wrong["id"]))[0] == 400
    lab(test, tmp_path)


def test_nothing_public_leads_there():
    root = sb.HERE.parent
    page, script = (sb.HERE / "submitted_bots.html").read_text(), (sb.HERE / "submitted_bots.js").read_text()
    assert "<script>" not in page and not re.search(r"\son[a-z]+=", page) and "innerHTML" not in script and "console" not in script
    assert "noopener noreferrer nofollow" in script and "admin/bots" not in (root / "deploy/web.sh").read_text()
    for f in (root / "web").iterdir():
        assert f.suffix not in (".html", ".js") or "api/admin" not in f.read_text(), f.name
