"""Your bots (server/my_bots.py, server/api_bots.py, web/bots.html): people add bots for the bot API and manage their keys."""
import asyncio, base64, hashlib, json, re, time
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import pytest
from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer

from test_playtest_bots import run  # noqa: F401  (sets the paths)
import api_bots
import app as appmod
import bot_api
import my_bots
import playtest as pt
import playtest_bots as pb
import twitch_session

ADMIN, SECRET, ORIGIN = "operator-token-for-tests", "cookie-secret-for-tests", "https://battlelab.tv"
WEB = Path(__file__).resolve().parent.parent / "web"


def world(test, tmp_path, store=None):
    async def go():
        logs, late = [], [0]
        clock = lambda: 1798545600 + 3600 + late[0]       # 01:00 UTC
        p = pt.Playtests(store or appmod.LocalStore(tmp_path), "none", fetch_map=None, terrain={}, cos=["Andy", "Sami"], log=lambda *a: logs.append(" ".join(map(str, a))), clock=clock)
        reg = pb.Registry(p.store, pt.FUNDS, p.cos, pt.MAX_SIDE, pt.MAX_AREA, log=p.log, clock=clock)
        p.bots, p.credits, p.budget = reg, pb.Credits(p.store), pb.Budget(p.store)
        runner = p.runner = pb.HostedRunner(p, reg, "none", 0, None, pb.Tokens(), {}, {}, {}, log=p.log)
        runner.api_bots.clock = runner.api.clock = clock
        app = web.Application()
        session = twitch_session.setup(app, SECRET, log=p.log)
        pb.routes(app, reg, p.credits, worker_token=ADMIN, runner=runner, session=session)
        async with TestServer(app, host="127.0.0.1") as server, ClientSession() as http:
            base = str(server.make_url("")).rstrip("/")

            async def call(method, path, uid=None, body=None, login=None, headers=None, **kw):
                h = {**({"Cookie": f"{twitch_session.COOKIE}={twitch_session.make_cookie(SECRET, uid, login or f'user{uid}')}"} if uid else {}), **(headers or {})}
                async with http.request(method, base + path, data=body, headers={k: v for k, v in h.items() if v is not None}, **kw) as r:
                    return r.status, await r.json(), r.headers

            async def do(uid, what, name="my-bot", login=None, headers=None, **body):
                return await call("POST", "/playtest/api/my-bots", uid, json.dumps({"do": what, "name": name, **body}), login, {"Origin": ORIGIN, "Content-Type": "application/json", **(headers or {})})

            async def admin(**body):
                s, d, _ = await call("POST", "/playtest/admin/api-bots", None, json.dumps(body), headers={"Authorization": f"Bearer {ADMIN}", "Content-Type": "application/json"})
                return s, d

            async def me(key):
                return (await call("GET", "/playtest/api/bot/v1/me", headers={"Authorization": f"Bearer {key}"}))[0]

            async def mine(uid):
                return (await call("GET", "/playtest/api/my-bots", uid))[1]
            await test(SimpleNamespace(base=base, http=http, p=p, reg=reg, bots=runner.api_bots, runner=runner, call=call, do=do, admin=admin, me=me, mine=mine, logs=logs, late=late, session=session))
    run(go())


def test_a_bot_from_sign_in_to_delete(tmp_path):
    async def test(w):
        s, d, h = await w.call("GET", "/playtest/api/my-bots")
        assert (s, d["user"], d["bots"]) == (200, None, []) and h["Cache-Control"] == "no-store"
        s, d, h = await w.do("71", "add", login="ann")
        key = d["key"]
        assert s == 200 and h["Cache-Control"] == "no-store" and len(key) > 40 and [b["name"] for b in d["bots"]] == ["my-bot"]
        assert w.reg.get("my-bot")["author"] == "ann" and w.reg.public()[0]["name"] == "my-bot"
        assert "key" not in {k for k in await w.mine("71") if k == "key"} and (await w.mine("71"))["bots"][0]["state"] == "down"
        assert await w.me(key) == 200 and (await w.mine("71"))["bots"][0]["state"] == "up"
        assert (await w.mine("72"))["bots"] == []

        s, d, _ = await w.do("71", "rotate", login="ann2")       # their Twitch login has changed
        assert await w.me(key) == 401 and await w.me(d["key"]) == 200 and w.reg.get("my-bot")["author"] == "ann2"
        keys = [key, d["key"]]
        for what, now in (("off", 401), ("on", 200), ("hide", 200), ("show", 200)):
            assert (await w.do("71", what))[0] == 200 and await w.me(keys[1]) == now, what
            assert w.reg.get("my-bot")["hidden"] is (what == "hide")
        assert (await w.do("71", "delete"))[1]["bots"] == [] and await w.me(keys[1]) == 401 and w.reg.public() == []
        assert (await w.do("71", "on"))[0] == 404
        # Its name is still theirs, and nobody else's.
        assert (await w.do("72", "add"))[0] == 400 and (await w.do("72", "add", "mybot"))[0] == 400
        s, d, _ = await w.do("71", "add", hidden=True)
        assert s == 200 and await w.me(d["key"]) == 200 and w.reg.public() == []
        keys.append(d["key"])
        # Keys are kept as hashes, and in no log.
        kept = "".join(f.read_text() for f in tmp_path.rglob("*") if f.is_file()) + "".join(w.logs)
        assert not any(k in kept or k[5:] in kept for k in keys) and hashlib.sha256(keys[2].encode()).hexdigest() in kept
    world(test, tmp_path)


def test_only_the_owner_and_only_from_this_site(tmp_path):
    async def test(w):
        key = (await w.do("71", "add"))[1]["key"]
        assert (await w.admin(do="add", name="by-hand", owner="user72"))[0] == 200
        for what in ("rotate", "hide", "show", "on", "off", "delete"):
            for uid, name in (("72", "my-bot"), ("72", "by-hand"), ("operator", "by-hand")):       # someone else's; one of no account, whatever its author says
                assert (await w.do(uid, what, name))[0] == 404, (what, uid, name)
            assert (await w.do(None, what))[0] == 401
        assert (await w.do("71", "revoke"))[0] == 400 and (await w.do("71", "block"))[0] == 400
        for bad in ({"Origin": None}, {"Origin": "null"}, {"Origin": "https://evil.example"}, {"Origin": "https://x.battlelab.tv"}, {"Origin": "http://battlelab.tv"},
                    {"Origin": "https://battlelab.tv.evil.example"}, {"Sec-Fetch-Site": "same-site"}, {"Sec-Fetch-Site": "cross-site"}, {"Content-Type": "text/plain"}):
            s, d, h = await w.do("71", "delete", headers=bad)
            assert s == 403 and "Access-Control-Allow-Origin" not in h, bad
        # A cookie with another account's id in it, signed with nothing we know.
        forged = twitch_session.make_cookie("guess", "71", "user71")
        assert (await w.do(None, "delete", headers={"Cookie": f"{twitch_session.COOKIE}={forged}"}))[0] == 401
        assert (await w.do("71", "add", "other", owner="Someone else", account="72", caps={"at_once": 8}))[0] == 200
        assert w.reg.get("other")["author"] == "user71" and w.reg.get("other")["caps"]["at_once"] == 1 and await w.me(key) == 200
        for body in ("[]", "{", json.dumps({"do": "add", "name": 5}), json.dumps({"do": "add", "name": "abc", "hidden": "no"}), json.dumps({"do": ["add"], "name": "abc"}), json.dumps({"do": "add", "name": "a" * 9000})):
            assert (await w.call("POST", "/playtest/api/my-bots", "71", body, headers={"Origin": ORIGIN, "Content-Type": "application/json"}))[0] == 400, body[:40]
        assert (await w.call("POST", "/playtest/admin/api-bots", "71", "{}"))[0] == 401
        assert twitch_session.back_of("/bots") == "/bots" and twitch_session.back_of("//evil.example/bots") == "/maps/playtest"
    world(test, tmp_path)


def test_limits_hold_when_requests_come_together(tmp_path, monkeypatch):
    async def test(w):
        got = await asyncio.gather(*(w.do("71", "add", f"seven-{c}") for c in "abcdefgh"))
        assert sorted(s for s, _, _ in got) == [200] * 3 + [409] * 5 and len((await w.mine("71"))["bots"]) == 3
        assert len(w.reg.doc["bots"]) == 3
        await w.do("71", "off", next(d["bots"][0]["name"] for s, d, _ in got if s == 200))
        assert (await w.do("71", "add", "one-more"))[0] == 409      # an off one counts
        await w.do("71", "delete", (await w.mine("71"))["bots"][0]["name"])
        assert (await w.do("71", "add", "one-more"))[0] == 429      # a slot, but no more today
        w.late[0] += 86400
        assert (await w.do("71", "add", "one-more"))[0] == 200
        got = await asyncio.gather(*(w.do("71", "rotate", "one-more") for _ in range(14)))
        assert sorted(s for s, _, _ in got) == [200] * 10 + [429] * 4
        # Everyone together.
        monkeypatch.setattr(api_bots, "ALL_NEW", 5)
        w.late[0] += 86400
        got = await asyncio.gather(*(w.do(str(100 + i), "add", f"crowd-{chr(97 + i)}") for i in range(12)))
        assert sorted(s for s, _, _ in got) == [200] * 5 + [429] * 7
        # One name, asked for by many.
        w.late[0] += 86400
        got = await asyncio.gather(*(w.do(str(200 + i), "add", "wanted") for i in range(6)))
        assert sorted(s for s, _, _ in got) == [200] + [400] * 5
        monkeypatch.setattr(api_bots, "NAMES", 1)
        await w.do(w.bots.named("wanted")["account"], "delete", "wanted")
        assert (await w.do(w.bots.named("wanted")["account"], "add", "wanted-2"))[0] == 409
        monkeypatch.setattr(api_bots, "CHANGES", 3)
        got = [(await w.do("300", what, "busy"))[0] for what in ("add", "hide", "show", "hide")]
        assert got == [200, 200, 200, 429]
        got = [(await w.do("301", "on", "nothing"))[0] for _ in range(32)]
        assert got == [404] * 30 + [429] * 2
    world(test, tmp_path)


def test_limits_hold_across_two_relays(tmp_path):
    """The write is refused if the file changed since it was read: two processes can't pass a limit together."""
    async def test(w):
        def another():
            r = pb.Registry(w.p.store, pt.FUNDS, w.p.cos, pt.MAX_SIDE, pt.MAX_AREA, log=lambda *a: None)
            return api_bots.ApiBots(w.p.store, r, clock=w.bots.clock, log=lambda *a: None)
        two = [another() for _ in range(3)]
        got = await asyncio.gather(*(two[i % 3].change("add", f"relay-{c}", None, account={"id": "71", "login": "ann"}) for i, c in enumerate("abcdef")), return_exceptions=True)
        assert sum(isinstance(g, tuple) for g in got) <= 3
        assert sum(b.get("account") == "71" for b in json.loads(w.p.store.read(api_bots.NAME))["bots"].values()) == sum(isinstance(g, tuple) for g in got) > 0
    world(test, tmp_path)


def test_names(tmp_path, monkeypatch):
    def refused(name, others=()):
        return api_bots.name_taken(name, others)
    for name in ("flakbot-9", "f1akb0t", "jugg3rmaster", "creed-fish", "commanderwars-x", "battle-lab", "battlelab-dev", "the-admin", "officia1", "verified-bot", "mod-bot", "staff", "suppo-rt", "support-1"):
        assert (refused(name) or name.startswith("suppo-")), name
    for name in ("modern-bot", "flagstaff", "corner-bot", "sturm", "infantry-rush", "raccoon", "grape", "my-bot-2", "tycoon", "scrap-heap", "class-act", "assault"):
        assert refused(name) is None, name
    assert refused("mybot", ["my-bot"]) and refused("bum-bot", ["burn-bot"]) and refused("vvar-bot", ["war-bot"])
    monkeypatch.setattr(api_bots, "SLURS", {api_bots._mark(api_bots.skeleton("badword"))})
    monkeypatch.setattr(api_bots, "SLUR_WORDS", {api_bots._mark(api_bots.skeleton("rude"))})
    assert all(refused(n) == "Pick another name" for n in ("badword", "my-badwords", "b4dw0rd", "b-a-d-word", "so-rude", "rude", "r-u-d-e")) and refused("crude-oil") is None
    assert "badword" not in refused("badword")

    async def test(w):
        for name in ("Greedy", "OUTSIDE", "x", "a" * 32, "<b>", "a b", "a\n", "../x", "\u0430bc", "outside", "outside2", "bot", "arena", "greedy", "search", ""):
            assert (await w.do("71", "add", name))[0] == 400, name
        assert w.bots.bots == {} and w.reg.doc["bots"] == {}
    world(test, tmp_path)


def test_the_operator_can_turn_off_block_and_close(tmp_path):
    async def test(w):
        key = (await w.do("71", "add"))[1]["key"]
        await w.do("71", "add", "second")
        for what in ("off", "revoke"):
            assert (await w.admin(do=what, name="my-bot"))[0] == 200 and await w.me(key) == 401
            for mine in ("on", "rotate"):
                assert (await w.do("71", mine))[0] == 403
            assert (await w.mine("71"))["bots"][0]["held"] is True
            assert (await w.admin(do="on", name="my-bot"))[0] == 200 and (await w.do("71", "off"))[0] == 200 and (await w.do("71", "on"))[0] == 200
        key = (await w.do("71", "rotate"))[1]["key"]
        assert await w.me(key) == 200
        # Deleting a bot that was turned off doesn't bring it back.
        await w.admin(do="off", name="second")
        assert (await w.do("71", "delete", "second"))[0] == 200 and (await w.do("71", "add", "second"))[0] == 403

        assert (await w.admin(do="block", name="my-bot")) == (200, {"ok": True, "account": "71"}) and await w.me(key) == 401
        for what in ("on", "rotate", "hide", "delete"):
            assert (await w.do("71", what))[0] == 403
        assert (await w.do("71", "add", "third"))[0] == 403
        assert (await w.admin(do="unblock", account="71"))[0] == 200 and await w.me(key) == 401
        assert (await w.do("71", "on"))[0] == 200 and await w.me(key) == 200 and w.bots.named("second")["held"] == "bot"
        assert (await w.admin(do="block", account="99"))[0] == 200 and (await w.do("99", "add", "early"))[0] == 403
        await w.admin(do="add", name="by-hand", owner="x")
        assert (await w.admin(do="block", name="by-hand"))[0] == 400 and (await w.admin(do="block", name="nobody"))[0] == 400

        assert (await w.admin(do="close")) == (200, {"ok": True, "closed": True}) and (await w.mine("5"))["open"] is False
        assert (await w.do("5", "add", "late"))[0] == 403 and (await w.do("71", "hide"))[0] == 200
        assert (await w.admin(do="add", name="by-hand-2", owner="x"))[0] == 200
        assert (await w.admin(do="open"))[0] == 200 and (await w.do("5", "add", "late"))[0] == 200
        s, d, _ = await w.call("GET", "/playtest/admin/api-bots", headers={"Authorization": f"Bearer {ADMIN}"})
        assert d["closed"] is False and set(d["blocked"]) == {"99"} and "sha256" not in json.dumps(d)
    world(test, tmp_path)


def rec(pid, *bots, state="claimed", by="offline"):
    line = [{"outside": b} for b in bots]
    return {"id": pid, "created": 1, "status": "running", "lineup": line, "rules": {}, "map": {}, "feature": {"state": "no"},
            "slots": [{"n": 0, "state": state, "by": by, "at": 1798549200, "tries": 0, "seed": 1}], **({"bot": {"name": bots[0]}} if len(set(bots)) == 1 else {})}


def test_an_account_plays_one_game_at_a_time(tmp_path):
    async def test(w):
        for name in ("one", "two"):
            assert await w.me((await w.do("71", "add", name))[1]["key"]) == 200
        assert await w.me((await w.do("72", "add", "their"))[1]["key"]) == 200
        await w.admin(do="add", name="by-hand", owner="user71")
        free = lambda: {n: w.p._outside_free(n) for n in ("one", "two", "their")}
        assert all(free().values())
        w.p.recs = {"a": rec("a", "one", "their")}
        assert free() == {"one": False, "two": False, "their": False} and w.p.account_free("by-hand")
        w.p.recs = {"a": rec("a", "one", "one", by="hosted"), "b": rec("b", "two", "two", state="pending", by=None)}
        assert free() == {"one": False, "two": False, "their": True}
        assert await w.p.claim("hosted", rules=("funds", "fog", "units"), bot="two") is None and w.p.recs["b"]["slots"][0]["state"] == "pending"
        del w.p.recs["a"]
        try:
            await w.p.claim("hosted", rules=("funds", "fog", "units"), bot="two")
        except Exception:
            pass        # this record has no map to hand out
        assert w.p.recs["b"]["slots"][0]["state"] == "claimed"
        w.p.recs = {"b": rec("b", "one", "two", state="pending")}       # two of one account's: one game
        assert w.p.account_free("one") and w.p.account_free("two")
    world(test, tmp_path)


def test_a_hidden_bot_is_its_owners(tmp_path):
    async def test(w):
        assert await w.me((await w.do("71", "add", hidden=True))[1]["key"]) == 200
        names = lambda d: [(b["name"], b.get("hidden")) for b in d["bots"]]
        assert names((await w.call("GET", "/playtest/api/bots", "71"))[1]) == [("my-bot", True)]
        assert names((await w.call("GET", "/playtest/api/bots", "72"))[1]) == names((await w.call("GET", "/playtest/api/bots"))[1]) == []

        async def ask(uid):
            return (await w.p.create({"id": uid, "login": "x"}, "10.0.0.1", {"map": "7", "bot": "my-bot", "games": 2}))[1]
        assert await ask("72") == (400, "No such bot.")
        got = []

        async def fetch(mid):
            got.append(mid)
            raise ValueError("map wanted")
        w.p.map_info = fetch
        assert await ask("71") == (502, "map wanted") and got        # past the bots
    world(test, tmp_path)


def test_waiting_games_of_a_deleted_bot_end(tmp_path):
    async def test(w):
        await w.do("71", "add")
        w.p.recs = {"b": rec("b", "my-bot", "my-bot", state="pending", by=None)}
        dropped = []

        async def drop(r, slots, why):
            dropped.append(why)
        w.p._drop = drop
        await w.p.drop_offline()
        assert dropped == []
        await w.do("71", "delete")
        await w.p.drop_offline()
        assert dropped == ["my-bot was deleted by its owner."]
    world(test, tmp_path)


def test_source_links():
    for ok in ("https://github.com/you/your-bot", "https://github.com/you/bot.git", " https://gitlab.com/group/sub/bot/ ", "https://codeberg.org/a_b/c", "https://bitbucket.org/a/b",
               "https://git.sr.ht/~you/bot", "https://sr.ht/~you/bot", "https://GitHub.com/You/Bot"):
        assert api_bots.source_link(ok) == ok.strip().rstrip("/"), ok
    assert api_bots.source_link("") is api_bots.source_link(None) is api_bots.source_link("  ") is None
    for bad in ("http://github.com/a/b", "github.com/a/b", "javascript:alert(1)", "data:text/html,x", "//github.com/a/b", "https://evil.example/a/b", "https://github.com.evil.example/a/b",
                "https://evil.example/https://github.com/a/b", "https://me:pw@github.com/a/b", "https://github.com@evil.example/a/b", "https://github.com:444/a/b", "https://gist.github.com/a/b",
                "https://github.com/a", "https://github.com/a/b?x=1", "https://github.com/a/b#x", "https://github.com/a/b/releases/download/v1/x.exe", "https://github.com/a/b/raw/main/x.exe",
                "https://gitlab.com/a/b/-/archive/x.zip", "https://gitlab.com/a/b/raw/main/x", "https://github.com/login/device", "https://github.com/LOGIN/oauth", "https://gitlab.com/users/sign_in",
                "https://github.com/a/..", "https://gitlab.com/a/../b", "https://github.com/../x/y", "https://github.com/a//b", "https://github.com/a/b\\c", "https://github.com/a/%2e%2e",
                'https://github.com/a/b"onclick=x', "https://github.com/a/<b>", "https://github.com/a/b c", "https://github.com/a/b\nc", "https://github.com/a/\u0431ot", "https://g\u0131thub.com/a/b",
                "https://github.com/a/\u202eb", "https://sr.ht/you/bot", "https://github.com/a/" + "b" * 200):
        with pytest.raises(ValueError):
            api_bots.source_link(bad)


def test_a_source_link_is_its_owners_and_leaves_no_copy(tmp_path):
    link, other = "https://github.com/ann/my-bot", "https://codeberg.org/ann/my-bot"

    async def test(w):
        shown = lambda: w.reg.public()[0]["link"]
        old = lambda: pt.spec_public({"outside": "my-bot"}, credit)["link"]
        assert (await w.do("71", "add", source="https://evil.example/x"))[0] == 400 and w.bots.bots == {}
        s, d, _ = await w.do("71", "add", source=link)
        assert s == 200 and d["bots"][0]["source"] == shown() == link and "verified" not in json.dumps(w.reg.public())
        credit = pb.credit_of(w.reg.get("my-bot"))
        assert credit["link"] is None and credit["session"] and old() == link       # a playtest keeps no copy
        assert (await w.do("72", "details", source=other))[0] == 404 and (await w.do(None, "details", source=other))[0] == 401
        assert (await w.do("71", "details", source=["x"]))[0] == (await w.do("71", "details", source="http://github.com/a/b"))[0] == 400 and shown() == link
        assert (await w.do("71", "details", source=other))[0] == 200 and shown() == old() == other
        await w.do("71", "hide"), await w.do("71", "show"), await w.do("71", "rotate")
        assert shown() == other
        assert (await w.do("71", "details", source=""))[1]["bots"][0]["source"] is None and shown() is old() is None
        # The operator sees and clears them; its "off" also keeps a new one away.
        await w.do("71", "details", source=link)
        d = (await w.call("GET", "/playtest/admin/api-bots", headers={"Authorization": f"Bearer {ADMIN}"}))[1]
        assert d["bots"][0]["source"] == link
        await w.admin(do="off", name="my-bot")
        assert (await w.admin(do="details", name="my-bot", source=""))[0] == 200 and old() is None and (await w.do("71", "details", source=link))[0] == 403
        assert (await w.admin(do="on", name="my-bot"))[0] == 200 and (await w.do("71", "details", source=link))[0] == 200 and old() == link
        await w.admin(do="block", name="my-bot")
        assert old() is None and w.reg.get("my-bot")["link"] is None and w.bots.named("my-bot")["source"] == link       # kept, and not shown
        await w.bots.line_up()      # a relay starting
        assert old() is None
        await w.admin(do="unblock", name="my-bot")
        assert old() == link and w.bots.named("my-bot")["enabled"] is False
        await w.do("71", "on")
        assert old() == link and (await w.do("71", "delete"))[0] == 200 and old() is None
        assert (await w.do("71", "add"))[1]["bots"][0]["source"] is None
        assert (await w.admin(do="add", name="by-hand", owner="x", source=other))[0] == 200 and w.reg.get("by-hand")["link"] == other
        assert (await w.admin(do="add", name="by-hand-2", owner="x", source="ftp://x"))[0] == 400
        with pytest.raises(ValueError):
            w.reg.check({"name": "raw", "author": "x", "mode": "session", "link": "https://evil.example/"})
    world(test, tmp_path)


def test_a_contact_is_private(tmp_path):
    async def test(w):
        me = "ann#1234 <b>"
        s, d, _ = await w.do("71", "add", contact=me)
        assert s == 200 and d["bots"][0]["contact"] == me and (await w.mine("71"))["bots"][0]["contact"] == me
        key = d["key"]
        everything = json.dumps([w.reg.doc, w.reg.public(["my-bot"]), pb.credit_of(w.reg.get("my-bot")), w.logs, w.bots.named("my-bot")["log"], await w.mine("72")])
        for path in ("/playtest/api/bots", "/playtest/api/my-bots", "/playtest/api/bot/v1/me"):
            for uid in (None, "72"):
                everything += json.dumps((await w.call("GET", path, uid, headers={"Authorization": f"Bearer {key}"}))[1])
        assert "ann#" not in everything
        d = (await w.call("GET", "/playtest/admin/api-bots", headers={"Authorization": f"Bearer {ADMIN}"}))[1]
        assert d["bots"][0]["contact"] == me
        # Each detail changes alone; only by its owner.
        assert (await w.do("72", "details", contact="x"))[0] == 404
        b = (await w.do("71", "details", source="https://github.com/ann/bot"))[1]["bots"][0]
        assert b["contact"] == me and b["source"]
        b = (await w.do("71", "details", contact=""))[1]["bots"][0]
        assert b["contact"] is None and b["source"] and "contact" not in w.bots.named("my-bot")
        for bad in ("a" * 81, "a\nb", "a\u202eb"):
            assert (await w.do("71", "details", contact=bad))[0] == 400
        assert (await w.do("71", "details", contact=5))[0] == 400
        # A bot we turned off: its owner may still take the contact back.
        await w.do("71", "details", contact=me)
        await w.admin(do="off", name="my-bot")
        assert (await w.do("71", "details", contact="", source="https://github.com/ann/bot"))[0] == 200
        await w.do("71", "details", contact=me)
        await w.do("71", "delete")
        assert "ann#" not in w.p.store.read(api_bots.NAME) and "contact" not in w.bots.named("my-bot")
    world(test, tmp_path)


def test_renaming(tmp_path):
    async def test(w):
        async def to(uid, name, new):
            s, d, _ = await w.do(uid, "rename", name, to=new)
            return s, d.get("error")
        link = "https://github.com/ann/bot"
        key = (await w.do("71", "add", "first-bot", source=link, contact="ann#1", hidden=True))[1]["key"]
        before = dict(w.bots.named("first-bot"))
        assert await w.me(key) == 200
        for _ in range(18):
            w.reg.count_game("first-bot")
        w.reg.count_played("first-bot")
        assert await to("71", "first-bot", "second-bot") == (200, None)
        b = w.bots.named("second-bot")
        kept = lambda x: {k: v for k, v in x.items() if k not in ("name", "was", "updated", "log")}
        assert kept(b) == kept(before) and b["was"] == ["first-bot"] and w.bots.named("first-bot") is None
        assert await w.me(key) == 200 and [x["name"] for x in (await w.mine("71"))["bots"]] == ["second-bot"] and (await w.mine("71"))["bots"][0]["state"] == "up"
        assert w.reg.used_today("second-bot") == 18 and w.reg.doc["played"] == {"second-bot": 1}
        new, old = w.reg.get("second-bot"), w.reg.get("first-bot")
        assert new["enabled"] and new["hidden"] and new["caps"]["per_day"] == 60 and new["token_secret"].endswith("second-bot") and not old["enabled"] and old["hidden"]
        # Its old name: nobody else's, near misses too. Its own again, with the day's games.
        for name in ("first-bot", "firstbot", "f1rst-bot", "secondbot"):
            s, d, _ = await w.do("72", "add", name)
            assert s == 400 and "too close" in d["error"], name
        await w.do("72", "add", "bobs-bot")
        assert (await to("72", "bobs-bot", "first-bot"))[0] == 400 and (await to("72", "second-bot", "x-bot"))[0] == 404
        # Dashes only, back again, and no more today. A refused rename isn't counted.
        assert (await to("71", "second-bot", "second-bot"))[0] == 400
        for bad in ("Second_bot", "x", "flakbot-9", "greedy", "bobsbot", "", "a b"):
            assert (await to("71", "second-bot", bad))[0] == 400, bad
        assert await to("71", "second-bot", "secondbot") == (200, None) and await to("71", "secondbot", "first-bot") == (200, None)
        assert w.bots.named("first-bot")["was"] == ["second-bot", "secondbot"] and w.reg.get("first-bot")["enabled"] and w.reg.used_today("first-bot") == 18
        assert (await to("71", "first-bot", "third-bot"))[0] == 429
        w.late[0] += 86400
        # A changed source link shows on the old names' playtests too.
        await w.do("71", "details", "first-bot", source="")
        assert not w.reg.get("second-bot").get("link") and "first-bot" not in pt.SOURCES and "second-bot" not in pt.SOURCES
        # A name of its own that another of its bots had, or a deleted one.
        assert (await w.do("71", "add", "secondbot"))[0] == 200 and "secondbot" not in w.bots.named("first-bot")["was"] and w.reg.get("secondbot")["enabled"]
        await w.do("71", "delete", "secondbot")
        assert await to("71", "first-bot", "secondbot") == (200, None)
        assert [b["name"] for b in w.bots.bots.values() if b.get("account") == "71"] == ["secondbot"] and await w.me(key) == 200
        # One Battle Lab turned off keeps its name, and so does a deleted one.
        await w.admin(do="off", name="secondbot")
        assert (await to("71", "secondbot", "fresh"))[0] == 403
        assert await w.admin(do="rename", name="secondbot", to="by-hand-name") == (200, {"ok": True, "bot": api_bots.shown(w.bots.named("by-hand-name"))})
        assert w.bots.named("by-hand-name")["log"][-1]["by"] == "operator" and (await w.admin(do="rename", name="by-hand-name", to="bobs-bot"))[0] == 400 and (await w.admin(do="rename", name="nobody", to="new"))[0] == 400
        assert (await w.do("5", "add", "secondbot"))[0] == 400
    world(test, tmp_path)


def test_one_name_for_two_renames(tmp_path):
    async def test(w):
        for uid in ("71", "72", "73"):
            await w.do(uid, "add", f"bot-of-{uid}")
        got = await asyncio.gather(*(w.do(uid, "rename", f"bot-of-{uid}", to="wanted") for uid in ("71", "72")), w.do("73", "add", "wanted"))
        assert sorted(s for s, _, _ in got) == [200, 400, 400] and sum(b["name"] == "wanted" for b in w.bots.bots.values()) == 1
        # Two relays, each with its own view of the records.
        def another():
            r = pb.Registry(w.p.store, pt.FUNDS, w.p.cos, pt.MAX_SIDE, pt.MAX_AREA, log=lambda *a: None)
            return api_bots.ApiBots(w.p.store, r, clock=w.bots.clock, log=lambda *a: None)
        two = [(another(), b) for b in list(w.bots.bots.values()) if b["name"] != "wanted"][:2]
        got = await asyncio.gather(*(a.rename(b["name"], "prize", None, account={"id": b["account"], "login": "x"}) for a, b in two), return_exceptions=True)
        assert sum(isinstance(g, dict) for g in got) == 1 and sum(b["name"] == "prize" for b in json.loads(w.p.store.read(api_bots.NAME))["bots"].values()) == 1
    world(test, tmp_path)


def test_no_rename_during_a_playtest(tmp_path):
    async def test(w):
        key = (await w.do("71", "add"))[1]["key"]
        assert await w.me(key) == 200
        r = w.p.recs["r1"] = rec("r1", "my-bot", state="pending")
        for state in ("pending", "claimed"):
            r["slots"][0]["state"] = state
            s, d, _ = await w.do("71", "rename", to="new-name")
            assert s == 409 and "game being played or waiting" in d["error"]
            assert (await w.do("72", "rename", to="new-name"))[0] == 404     # said to its owner only
        r["slots"][0]["state"] = "done"
        w.runner.api.seats["g"] = seat = SimpleNamespace(bot="my-bot", over={}, updated=0)
        # A playtest can't be added between the check and the change.
        await w.p.lock.acquire()
        asked = asyncio.ensure_future(w.do("71", "rename", to="new-name"))
        await asyncio.sleep(0.1)
        assert not asked.done()
        w.p.lock.release()
        assert (await asked)[0] == 200 and seat.bot == "new-name"
        del w.runner.api.seats["g"]
    world(test, tmp_path)


def test_the_page():
    script = (WEB / "bots.js").read_text()
    for page in ((WEB / f).read_text() for f in ("bot.html", "bots.html")):        # a bot's own page has its owner's controls, its key too
        inline = re.findall(r"<script>(.*?)</script>", page, re.S)
        policy = re.search(r'http-equiv="Content-Security-Policy" content="([^"]+)"', page).group(1)
        assert len(inline) == 1 and f"'sha256-{base64.b64encode(hashlib.sha256(inline[0].encode()).digest()).decode()}'" in policy and "unsafe" not in policy
        assert not re.search(r"\son[a-z]+=", page)
    assert "innerHTML" not in script and "Storage" not in script and "console" not in script
    assert "ull request" not in page + script and all("nofollow ugc noopener" in f for f in (script, (WEB / "map-playtest.js").read_text()))
    vercel = (WEB.parent / "deploy/web.sh").read_text()
    assert "web/bots.html" in vercel and "web/bots.css" in vercel and '"/(bots|bots.html|bots/new)"' in vercel
    assert re.search(r'"/bots/\(\(\?!new\$\|guide\$\)\[\^/\]\+\)", "headers": \[\{ "key": "Content-Security-Policy", "value": "frame-ancestors \'self\'" \}, \{ "key": "X-Frame-Options", "value": "SAMEORIGIN" \}', vercel)


def test_a_name_keeps_its_capitals_and_is_one_name_in_any_case(tmp_path):
    async def test(w):
        def shown(d):
            return [b["name"] for b in d["bots"]]

        def renames():
            return w.bots.doc["today"]["accounts"]["71"].get("renames", 0)
        # A bot from before capitals.
        s, d, _ = await w.do("71", "add", "tankbot-098", login="ann")
        rec = w.bots.named("tankbot-098")
        assert s == 200 and shown(d) == ["tankbot-098"] and "label" not in rec and await w.me(d["key"]) == 200
        key = d["key"]
        w.reg.count_game("tankbot-098")
        w.p.unfinished = lambda name: True      # a game: only the capitals can change
        assert (await w.do("71", "rename", "tankbot-098", login="ann", to="TankBot-99"))[0] == 409
        s, d, _ = await w.do("71", "rename", "tankbot-098", login="ann", to="TankBot-098")
        assert s == 200 and shown(d) == ["TankBot-098"] and renames() == 0 and await w.me(key) == 200
        rec = w.bots.named("TANKBOT-098")
        assert (rec["name"], rec["label"], rec.get("was")) == ("tankbot-098", "TankBot-098", [])
        assert list(w.reg.doc["bots"]) == ["tankbot-098"] and w.reg.used_today("tankbot-098") == 1
        (e,) = w.reg.public()
        assert (e["name"], e["label"]) == ("tankbot-098", "TankBot-098") and pt.OUTSIDE_NAMES["tankbot-098"] == "TankBot-098"
        s, me, _ = await w.call("GET", "/playtest/api/bot/v1/me", headers={"Authorization": f"Bearer {key}"})
        assert (me["bot"]["username"], me["bot"]["displayName"]) == ("tankbot-098", "TankBot-098")
        s, d, _ = await w.do("71", "rename", "TankBot-098", login="ann", to="TankBot-098")
        assert s == 400 and "already" in d["error"]
        del w.p.unfinished
        # The page sends the name it shows, and any case does.
        for what in ("hide", "show", "off", "on"):
            assert (await w.do("71", what, "TankBot-098", login="ann"))[0] == 200
        assert w.bots.owns("71", "TankBot-098") and w.bots.housemates("TankBot-098") == {"tankbot-098"}
        # Nobody else has it in any case, nor one that looks like it.
        for n in ("TANKBOT-098", "tankbot-098", "TankBot-O98", "TankBot-o9B"):
            assert (await w.do("72", "add", n))[0] == 400, n
        assert (await w.do("72", "off", "TankBot-098"))[0] == 404
        # A real rename counts, and the old name stays theirs in any case.
        s, d, _ = await w.do("71", "rename", "tankbot-098", login="ann", to="Tank-Rush")
        assert s == 200 and shown(d) == ["Tank-Rush"] and renames() == 1 and w.reg.used_today("tank-rush") == 1
        assert w.bots.named("tank-rush")["was"] == ["tankbot-098"] and w.bots.named_before("TankBot-098") and pt.OUTSIDE_NAMES["tankbot-098"] == "TankBot-098"
        assert (await w.do("72", "add", "TankBot-098"))[0] == 400
        s, d, _ = await w.do("71", "rename", "tank-rush", login="ann", to="tankbot-098")
        assert s == 200 and shown(d) == ["tankbot-098"] and "label" not in w.bots.named("tankbot-098") and "tankbot-098" not in pt.OUTSIDE_NAMES
        # Deleted, and added again with capitals.
        await w.do("71", "delete", "TANKBOT-098", login="ann")
        s, d, _ = await w.do("71", "add", "TankBot-098", login="ann")
        assert s == 200 and shown(d) == ["TankBot-098"] and len([b for b in w.bots.bots.values()]) == 1
        # The operator's requests, and an account blocked by a bot of its.
        assert (await w.admin(do="off", name="TankBot-098"))[1]["bot"]["name"] == "tankbot-098"
        assert (await w.admin(do="block", name="TANKBOT-098")) == (200, {"ok": True, "account": "71"})
    world(test, tmp_path)


def test_names_that_capitals_make_look_alike(tmp_path):
    for a, b in (("Iris", "lris"), ("BoIt", "bolt"), ("B0lt", "BOlt"), ("Bolt", "8olt"), ("5tar", "STAR"), ("Zed", "2ed"), ("Gnu", "6nu")):
        assert api_bots.name_taken(a, [b]) and api_bots.name_taken(b, [a]), (a, b)
    for n in ("FlakBot", "FIakBot-9", "JakeMan", "My-Mod", "MyMod", "SupportBot"):
        assert api_bots.name_taken(n, []), n
    # A capital starting a word gets nothing innocent refused, whoever the bot's own old name belongs to.
    for n in ("Modern-Art", "RoboDevJ-098", "RoboDev", "DevBot", "TankBot"):
        assert api_bots.name_taken(n, []) is None, n
    assert pb.bot_id("TankBot-098") == "tankbot-098" and pb.bot_id(None) == ""
    for n in ("\u212aelvin", "Zo\u00eb", "a b", "-Bot", "Bot\n"):
        with pytest.raises(ValueError):
            pb.Registry(appmod.LocalStore(tmp_path), pt.FUNDS, ["Andy"], pt.MAX_SIDE, pt.MAX_AREA).check({"name": n, "author": "-", "mode": "session"})


def test_the_practice_switch(tmp_path):
    import practice
    async def test(w):
        await w.do("71", "add")
        assert (await w.mine("71"))["practice"] is None and (await w.do("71", "practice", on=True))[0] == 409
        for on, open_ in (("0", False), ("trial", False), ("1", True)):
            w.runner.api.practice = practice.Practice(w.p, w.reg, clock=w.p.clock, on=on)
            d = await w.mine("71")
            assert bool(d["practice"]) is open_ and bool(d["bots"][0]["practice"]) is open_
            assert (await w.do("71", "practice", on=True))[0] == (200 if open_ else 409), on
        d = await w.mine("71")
        assert d["practice"] == {"per_day": 12, "authors": False} and d["bots"][0]["practice"] == {"on": True, "today": 0, "games": 0, "version": None, "waits": {"why": "offline", "from": None}} and d["ladder"] is None
        assert (await w.do("72", "practice", on=False))[0] == 404 and (await w.do("71", "practice", on="yes"))[0] == 400
        await w.do("71", "practice", on=False), await w.do("71", "hide")
        s, d, _ = await w.do("71", "practice", on=True)
        assert s == 409 and "practice games and results are public" in d["error"]
    world(test, tmp_path)


def test_the_ladders_switch(tmp_path):
    import ladder
    async def test(w):
        await w.do("71", "add")
        assert (await w.mine("71"))["ladder"] is None and (await w.do("71", "ladder", on=True))[0] == 409      # no ladder here
        for on, open_ in (("0", False), ("trial", False), ("1", True)):
            w.runner.api.ladder = ladder.Ladder(w.p, w.reg, clock=w.p.clock, on=on)
            d = await w.mine("71")
            assert bool(d["ladder"]) is open_ and bool(d["bots"][0]["ladder"]) is open_
            assert (await w.do("71", "ladder", on=True))[0] == (200 if open_ else 409), on
        d = await w.mine("71")
        assert d["ladder"] == {"per_day": 12} and d["bots"][0]["ladder"] == {"on": True, "today": 0, "rating": None, "pm": None, "league": None, "placement": [0, 6], "games": 0, "version": None}
        assert (await w.do("72", "ladder", on=False))[0] == 404 and (await w.do("71", "ladder", on="yes"))[0] == 400
        assert (await w.do("71", "ladder", on=False))[1]["bots"][0]["ladder"]["on"] is False
        await w.do("71", "hide")
        s, d, _ = await w.do("71", "ladder", on=True)
        assert s == 409 and "hidden" in d["error"]
    world(test, tmp_path)


def test_the_order_of_its_cos_is_its_owners(tmp_path):
    async def test(w):
        import co_pick
        await w.do("71", "add", login="ann")
        for bad in (None, "Andy", ["Nobody"], ["Andy", "Andy"], [1]):
            assert (await w.do("71", "cos", cos=bad))[0] == 400, bad
        assert (await w.do("72", "cos", cos=["Andy"]))[0] == 404
        s, d, _ = await w.do("71", "cos", cos=["Sami", "Andy"])
        assert s == 200 and d["bots"][0]["cos"] == ["Sami", "Andy"] and d["co_tiers"] is None
        assert "Sami" not in json.dumps([w.reg.public(), w.reg.get("my-bot")])        # nobody else is told
        assert (await w.do("71", "profile", description="A bot."))[1]["bots"][0]["cos"] == ["Sami", "Andy"]
        w.p.tiers = {"high_funds_min": 2000, "lists": {k: {"0": ["Grit"], "1": ["Hawke"], "2": ["Sami"], "3": ["Max"], "4": ["Andy"]} for k in co_pick.LISTS}}
        w.runner.api.practice = SimpleNamespace(config={"picks": True}, limits=lambda: None, mine=lambda b: None, rating_trial=False, modules_on=False, public_on=False, doc={"bots": {}})
        w.runner.api.practice.rates = lambda uid: False
        assert (await w.mine("71"))["co_tiers"] == [{"tier": 1, "cos": []}, {"tier": 2, "cos": ["Sami"]}, {"tier": 3, "cos": []}, {"tier": 4, "cos": ["Andy"]}]
        w.runner.api.practice = None
        assert (await w.do("71", "cos", cos=[]))[1]["bots"][0]["cos"] == []
        await w.do("71", "cos", cos=["Andy"])
        await w.do("71", "delete")
        assert (await w.do("71", "add"))[1]["bots"][0]["cos"] == []
    world(test, tmp_path)


def test_the_largest_map(tmp_path):
    import practice
    async def test(w):
        await w.do("71", "add")
        w.bots.bots[next(iter(w.bots.bots))].pop("largest")       # as one added before there was a setting
        assert (await w.mine("71"))["bots"][0]["largest"] == 40 and w.reg.get("my-bot")["rules"]["max_side"] == 40
        assert (await w.do("71", "details", contact="ann"))[1]["bots"][0]["largest"] == 40
        # The least is the pool's largest map, whichever way round it is; one that isn't in the store isn't played.
        size = {1: (18, 18), 2: (20, 25), 3: (23, 19)}
        w.p.kept_map = lambda mid: ({"Terrain Map": [[1] * size[mid][1]] * size[mid][0]}, None) if mid in size else (None, None)
        w.runner.api.practice = practice.Practice(w.p, w.reg, clock=w.p.clock, on="1")
        w.runner.api.practice.doc["config"] = {**w.runner.api.practice.config, "pool": [1, 2, 3, 4]}
        sides = lambda: w.mine("71")
        with mock.patch.object(my_bots, "SIDES_S", 0):
            assert (await sides())["map_sides"] == [25, 40] and "map_sides" not in await w.mine(None)
            for bad in (24, 41, 0, -1, 28.5, "28", True, [28]):
                s, d, _ = await w.do("71", "largest", largest=bad)
                assert s == 400 and "from 25 to 40" in d["error"], bad
            assert (await w.do("71", "largest"))[0] == 400 and (await w.do("72", "largest", largest=28))[0] == 404 and (await w.do("71", "details", contact="ann", largest=28))[0] == 400
            s, d, _ = await w.do("71", "largest", largest=28)
            assert s == 200 and d["bots"][0]["largest"] == 28
            rules = {"funds": 1000, "fog": False}
            refused = lambda size: pb.refusal(w.reg.get("my-bot"), rules, size, ["Andy", "Sami"])
            assert refused((28, 20)) is None and refused((28, 28)) is None and refused((20, 29)) == "my-bot plays maps up to 28 a side and 1,000 tiles; this one is 20x29."
            assert w.reg.public()[0]["rules"]["max_side"] == 28
            # Nothing else that is saved changes it, nor does a restart.
            for what, more in (("details", {"contact": "x", "source": ""}), ("games", {"games": 2}), ("profile", {"description": "Hi."}), ("hide", {}), ("show", {}), ("rotate", {}), ("off", {}), ("on", {}), ("practice", {"on": True})):
                assert (await w.do("71", what, **more))[0] == 200 and w.reg.get("my-bot")["rules"]["max_side"] == 28, what
            await w.bots.line_up()
            assert (await w.do("71", "rename", to="best-bot"))[1]["bots"][0]["largest"] == 28 and w.reg.get("best-bot")["rules"]["max_side"] == 28
            # A larger map joins the pool: the bot keeps its number, and its other settings can still be saved.
            size[4] = (30, 30)
            d = await sides()
            assert d["map_sides"] == [30, 40] and d["bots"][0]["largest"] == 28 and (await w.do("71", "details", "best-bot", contact="y"))[0] == 200
            assert (await w.do("71", "largest", "best-bot", largest=None))[1]["bots"][0]["largest"] == 40
            # With "add" too. A deleted bot's name used again doesn't bring the old number back.
            assert (await w.do("71", "add", "small", largest=31))[1]["bots"][1]["largest"] == 31
            await w.do("71", "delete", "small")
            assert (await w.do("71", "add", "small"))[1]["bots"][1]["largest"] == 40
            assert (await w.do("71", "add", "other", largest=29))[0] == 400 and w.reg.get("other") is None
            # The store doesn't answer: the last answer serves on.
            def down(mid):
                raise OSError("down")
            w.p.kept_map = down
            assert (await sides())["map_sides"] == [30, 40]
    world(test, tmp_path)


def test_the_largest_map_of_a_bot_that_runs_here(tmp_path):
    async def test(w):
        for n in (None, 28):
            await w.bots.change("add", f"here-{n}", None, account={"id": "71", "login": "ann"}, module=True, largest=n)
            assert w.reg.get(f"here-{n}")["rules"] == {**w.reg.get(f"here-{n}")["rules"], "max_side": n or 40, "fog": True, "funds": sorted(pt.FUNDS)}
        w.reg.upsert({**w.reg.get("here-28"), "module": "a" * 64, "version": "v2"})        # a version passed (modules.Modules.enter)
        await w.bots.change("details", "here-28", None, account={"id": "71", "login": "ann"}, contact="x")
        assert w.reg.get("here-28")["rules"]["max_side"] == 28 and w.reg.get("here-28")["version"] == "v2"
        with pytest.raises(ValueError):
            await w.bots.change("largest", "here-28", None, largest=41)
    world(test, tmp_path)


def test_playtests_for_its_owner_only(tmp_path):
    async def test(w):
        s, d, _ = await w.do("71", "add")
        assert await w.me(d["key"]) == 200 and d["playtest_choice"] is True and d["bots"][0]["playtests"] == "anyone" and "playtests" not in next(iter(w.bots.bots.values()))
        names = lambda d: [(b["name"], b.get("playtests")) for b in d["bots"]]
        offered = lambda *uid: w.call("GET", "/playtest/api/bots", *uid)
        assert names((await offered("72"))[1]) == names((await offered())[1]) == [("my-bot", None)]
        for bad in (None, "me", True, ["owner"], {}):
            assert (await w.do("71", "playtests", playtests=bad))[0] == 400, bad
        assert (await w.do("71", "add", "other", playtests="me"))[0] == 400 and w.reg.get("other") is None
        assert (await w.do("72", "playtests", playtests="owner"))[0] == 404
        s, d, _ = await w.do("71", "playtests", playtests="owner")
        assert s == 200 and d["bots"][0]["playtests"] == "owner" and not d["bots"][0]["hidden"]
        assert names((await offered("71"))[1]) == [("my-bot", "owner")] and names((await offered("72"))[1]) == names((await offered())[1]) == []

        async def fetch(mid):
            raise ValueError("map wanted")
        w.p.map_info, w.p.plays = fetch, lambda *bots: True

        async def ask(uid, **body):
            return (await w.p.create({"id": uid, "login": "x"}, "10.0.0.1", body or {"map": "7", "bot": "my-bot", "games": 2}))[1]
        no, past = (403, "Only its author can playtest my-bot."), (502, "map wanted")
        assert await ask("72") == await ask("72", map="7", bots=["greedy", "my-bot"]) == await ask("72", map="7", bots=["my-bot", "greedy"]) == no
        assert await ask("71") == await ask("operator") == past
        # A rerun of one that was asked for before is a new playtest.
        old = {**rec("0123456789", "my-bot", state="done"), "status": "done", "map": {"id": 7}, "cos": ["Andy", "Sami"], "visibility": "public", "by": {"twitch_id": "72"}, "rules": {"funds": 1000, "fog": False, "banned": [], "lab_units": []}}
        old["slots"].append({**old["slots"][0], "n": 1, "seed": 2})
        w.p.recs[old["id"]] = old
        assert await ask("72", rerun=old["id"]) == no and await ask("71", rerun=old["id"]) == past
        # Hidden comes first: nothing is said of it.
        await w.do("71", "hide")
        assert await ask("72") == (400, "No such bot.")
        await w.do("71", "show")
        # Nothing else that is saved changes it, nor does a restart.
        for what, more in (("details", {"contact": "x"}), ("games", {"games": 2}), ("largest", {"largest": None}), ("profile", {"description": "Hi."}), ("rotate", {}), ("off", {}), ("on", {})):
            assert (await w.do("71", what, **more))[1]["bots"][0]["playtests"] == w.reg.get("my-bot")["playtests"] == "owner", what
        await w.bots.line_up()
        del w.p.recs[old["id"]]
        assert (await w.do("71", "rename", to="best-bot"))[1]["bots"][0]["playtests"] == w.reg.get("best-bot")["playtests"] == "owner"
        assert (await w.do("71", "playtests", "best-bot", playtests="anyone"))[1]["bots"][0]["playtests"] == "anyone" and len((await offered())[1]["bots"]) == 1
        # With "add" too. A deleted bot's name used again starts from what is said then.
        assert (await w.do("71", "add", "small", playtests="owner"))[1]["bots"][1]["playtests"] == "owner" and w.reg.get("small")["playtests"] == "owner"
        await w.do("71", "delete", "small")
        assert (await w.do("71", "add", "small"))[1]["bots"][1]["playtests"] == "anyone" and "playtests" not in w.reg.get("small")
    world(test, tmp_path)


def test_playtests_of_a_bot_that_runs_here_for_its_owner_only(tmp_path):
    async def test(w):
        await w.bots.change("add", "here", None, account={"id": "71", "login": "ann"}, module=True, playtests="owner")
        w.reg.upsert({**w.reg.get("here"), "module": "a" * 64, "version": "v2"})        # a version passed (modules.Modules.enter)
        assert w.reg.get("here")["playtests"] == "owner" and w.reg.public() == [] and [b["module"] for b in w.reg.public({"here"})] == ["a" * 64]      # the browser's list is this one too
    world(test, tmp_path)
