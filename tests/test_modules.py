"""Open-source bots that run on Battle Lab (server/modules.py): fetching from GitHub, the checks' queue, limits, cost, the
public record, and one playtest's moves. GitHub and the sandbox are stand-ins here; the real sandbox has its own tests
(libaw-arena runner/)."""
import asyncio, gzip, hashlib, json, os, socket
from pathlib import Path

import pytest
from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer

from test_playtest_bots import _bin, _libaw_data, run  # noqa: F401  (sets the paths)
from test_my_bots import ADMIN, world
import app as appmod
import modules as md
import playtest as pt
import playtest_bots as pb

WASM = b"\0asm\1\0\0\0 a module"
MOD = {"repo": "https://github.com/ann/tank-rush", "tag": "v1", "file": "tank-rush.wasm"}
SHA = hashlib.sha256(WASM).hexdigest()


class Host:
    """GitHub's API, site and file host on one local port; `bend` changes what it says."""

    def __init__(self):
        self.asked, self.bend, self.wasm, self.queries = [], {}, WASM, {}

    async def start(self):
        app = web.Application()
        app.router.add_route("*", "/{path:.*}", self.serve)
        self.server = TestServer(app, host="127.0.0.1")
        await self.server.start_server()
        self.at = f"127.0.0.1:{self.server.port}"
        return md.GitHub(f"http://{self.at}/api", f"http://{self.at}", self.at, "http")

    async def serve(self, r):
        p = r.path
        self.asked.append((p, dict(r.headers)))
        self.queries[p] = r.query_string
        if p in self.bend:
            x = self.bend[p]
            return x() if callable(x) else web.json_response(x)
        if p == "/api/repos/ann/tank-rush":
            return web.json_response({"private": False, "license": {"spdx_id": "GPL-3.0"}})        # the default branch's: not what counts
        if p == "/api/repos/ann/tank-rush/license":
            return web.json_response({"path": "LICENSE", "license": {"spdx_id": "MIT"}})
        if p.startswith("/api/repos/ann/tank-rush/releases/tags/v"):
            return web.json_response({"draft": False, "assets": [{"name": "tank-rush.wasm", "digest": "sha256:" + hashlib.sha256(self.wasm).hexdigest()}]})
        if p.startswith("/api/repos/ann/tank-rush/commits/refs/tags/v"):
            return web.Response(text="a" * 40)
        if p.startswith("/ann/tank-rush/releases/download/v"):
            return web.Response(status=302, headers={"Location": f"http://{self.at}/file?sig=a%2Fb"})
        if p == "/file":
            return web.Response(body=self.wasm)
        return web.Response(status=404)


class Box:
    """The sandbox service."""

    def __init__(self):
        self.has, self.puts, self.calls, self.verdict, self.move, self.down = set(), 0, [], {"ok": True, "games": 7, "heaviest_turn_fuel": 5}, {"action": {"type": "end_turn"}, "fault": None}, False

    async def start(self):
        app = web.Application(client_max_size=1 << 24)
        app.router.add_route("*", "/{path:.*}", self.serve)
        self.server = TestServer(app, host="127.0.0.1")
        await self.server.start_server()
        return str(self.server.make_url("")).rstrip("/")

    async def serve(self, r):
        if self.down:
            return web.Response(status=503)
        if r.method == "PUT":
            assert hashlib.sha256(await r.read()).hexdigest() == r.path.split("/")[-1]
            self.has.add(r.path.split("/")[-1])
            self.puts += 1
            return web.json_response({"ok": True})
        sha = r.headers["X-Module"]
        if sha not in self.has:
            return web.json_response({"need": sha}, status=409)
        self.calls.append((r.path, await r.json()))
        return web.json_response(self.verdict if r.path == "/check" else self.move)


def lab(test, tmp_path):
    async def inner(w):
        w.host, w.box = Host(), Box()
        m = w.m = w.runner.modules
        m.github, m.clock = await w.host.start(), w.bots.clock
        m.sandbox = md.Sandbox(await w.box.start())
        m.sandbox.METADATA = "http://127.0.0.1:1/none"
        m.on = True

        async def check():
            t = await m.tick()
            if t:
                await t
            return bool(t)
        w.check = check

        async def modadmin(**body):
            s, d, _ = await w.call("POST" if body else "GET", "/playtest/admin/modules", None, json.dumps(body) if body else None, headers={"Authorization": f"Bearer {ADMIN}", "Content-Type": "application/json"})
            return s, d
        w.modadmin = modadmin
        try:
            await test(w)
        finally:
            await w.host.server.close()
            await w.box.server.close()
    world(inner, tmp_path)


def test_from_a_release_to_a_playtest(tmp_path):
    async def test(w):
        s, d, _ = await w.do("71", "add", module=MOD, login="ann")
        assert s == 200 and "key" not in d and "notice" not in d, d
        b = d["bots"][0]
        assert b["key"] is None and b["state"] == "down" and b["module"]["last"]["status"] == "queued" and b["module"]["playing"] is None
        assert w.reg.public() == []     # not offered before it passes
        assert "hasn't passed" in pb.refusal(w.reg.get("my-bot"), {"funds": 1000}, (10, 10), ["Andy", "Andy"])
        # Only fixed addresses, no cookies or tokens; the redirect's own address as given.
        assert [p for p, _ in w.host.asked] == ["/api/repos/ann/tank-rush", "/api/repos/ann/tank-rush/releases/tags/v1", "/api/repos/ann/tank-rush/commits/refs/tags/v1", "/api/repos/ann/tank-rush/license", "/ann/tank-rush/releases/download/v1/tank-rush.wasm", "/file"]
        assert w.host.queries["/api/repos/ann/tank-rush/license"] == "ref=" + "a" * 40      # at the release, not the default branch
        assert not any({"Cookie", "Authorization"} & set(h) for _, h in w.host.asked)
        assert await w.check() and w.box.calls == [("/check", {})] and w.box.puts == 1
        b = (await w.mine("71"))["bots"][0]
        assert b["state"] == "up" and b["module"]["playing"]["sha256"] == SHA
        e = w.reg.get("my-bot")
        assert (e["module"], e["version"], e["license"], e["link"], e["arena"]) == (SHA, "v1", "MIT", MOD["repo"], False)
        pub = w.reg.public()[0]
        assert pub["up"] and pub["note"] == "Submitted by ann. Open source, runs on Battle Lab." and pb.arena_ok(e) is False
        # Its moves: by hash, through the same shape check as every outside bot's.
        assert await w.runner.ask(e, {"state": {}}) == ({"type": "end_turn"}, None)
        for said, why in (({"action": {"type": "end_turn"}, "fault": "fuel"}, "out of fuel"), ({"action": {"type": "end_turn"}, "fault": "<script>"}, "the module failed"),
                          ({"action": {"type": "end_turn"}, "fault": ["x"]}, "the module failed"), ({"action": "x"}, "not an action"), ({"action": {"type": "nuke"}}, "not an action")):
            w.box.move = said
            assert await w.runner.ask(e, {}) == (None, why)
        # The public record, and the module itself as a download.
        s, d, _ = await w.call("GET", "/playtest/api/hosted-bots")
        assert [(m["bot"], m["commit"], m["sha256"], m["approved"]) for m in d["modules"]] == [("my-bot", "a" * 40, SHA, None)] and "71" not in json.dumps(d)
        async with w.http.get(w.base + d["modules"][0]["wasm"]) as r:
            assert await r.read() == WASM and r.headers["Content-Disposition"].startswith("attachment") and r.headers["X-Content-Type-Options"] == "nosniff" and "sandbox" in r.headers["Content-Security-Policy"]
        for p in ("0" * 64, "..%2f..%2fapi-bots"):
            async with w.http.get(f"{w.base}/playtest/api/hosted-bots/{p}.wasm") as r:
                assert r.status == 404
        # Deleted: it plays no more, and what it played can still be rerun.
        assert (await w.do("71", "delete"))[1]["bots"] == [] and w.reg.public() == [] and len(w.m.public()) == 1
        s, d, _ = await w.do("71", "add")
        assert s == 200, d
        assert d["key"] and "module" not in w.reg.get("my-bot")
        assert "module" not in (await w.mine("71"))["bots"][0]
    lab(test, tmp_path)


def test_what_github_can_say(tmp_path):
    async def test(w):
        api, dl = "/api/repos/ann/tank-rush", "/ann/tank-rush/releases/download/v1/tank-rush.wasm"
        big = b"x" * (md.MAX_MODULE + 1)

        for bend, says in (({api: lambda: web.Response(status=404)}, "no public repository"), ({api: {"private": True}}, "no public repository"), ({api + "/license": lambda: web.json_response({}, status=403)}, "in a few minutes"),
                           ({api: lambda: web.Response(status=301, headers={"Location": "http://169.254.169.254/"})}, "has moved"), ({api: lambda: web.Response(text="<html>")}, "isn't answering"),
                           ({api + "/releases/tags/v1": {"assets": []}}, "no file with that name"), ({api + "/releases/tags/v1": []}, "no file with that name"),
                           ({api + "/commits/refs/tags/v1": lambda: web.Response(text="<b>hello</b>")}, "isn't answering"),
                           ({dl: lambda: web.Response(status=302, headers={"Location": "http://169.254.169.254/computeMetadata/v1/"})}, "isn't answering"),
                           ({dl: lambda: web.Response(status=302, headers={"Location": f"http://{w.host.at}@evil.example/file"})}, "isn't answering"),
                           ({dl: lambda: web.Response(status=302, headers={"Location": "/file"})}, "isn't answering"),
                           ({dl: lambda: web.Response(body=WASM)}, "isn't answering"),
                           ({"/file": lambda: web.Response(status=302, headers={"Location": f"http://{w.host.at}/file"})}, "isn't answering"),
                           ({"/file": lambda: web.Response(body=big)}, "over 8 MB"), ({"/file": lambda: web.Response(body=WASM + b"!")}, "changed while")):
            w.host.bend = bend
            with pytest.raises(md.Problem) as e:
                await w.m.github.fetch(MOD)
            assert says in str(e.value) and "<" not in str(e.value), (bend, str(e.value))
        # Its owner sees why and can try again with the same name; no bot was added, and nothing was counted or stored.
        s, d, _ = await w.do("71", "add", module=MOD)
        assert s == 400 and "changed while" in d["error"] and (await w.mine("71"))["bots"] == [] and w.m.doc["subs"] == {} and w.bots.named("my-bot") is None
        w.host.bend = {}
        assert (await w.do("71", "add", module=MOD))[1]["bots"][0]["module"]["last"]["status"] == "queued"
    lab(test, tmp_path)


@pytest.mark.parametrize("bad", [{"repo": "https://evil.example/ann/x"}, {"repo": "https://github.com/ann/.."}, {"repo": "https://github.com/ann/x/../../y"}, {"repo": "https://github.com@evil.example/a/b"},
                                 {"repo": "http://github.com/ann/x"}, {"repo": "https://github.com/ann/x?y"}, {"repo": "https://github.com/ann/x\n"[:-1] + "%2f"}, {"tag": "../../x"}, {"tag": "v1/../x"}, {"tag": ""}, {"tag": "a" * 81},
                                 {"file": "x.exe"}, {"file": "a/b.wasm"}, {"file": "..wasm"}, {"file": "x.wasm?y=.wasm"}, {"tag": ["v1"]}])
def test_a_submission_is_made_of_plain_parts(bad):
    with pytest.raises(md.Problem):
        md.fields({**MOD, **bad})


def test_the_license_is_read_at_the_release(tmp_path):
    async def test(w):
        api = "/api/repos/ann/tank-rush"
        at = lambda path, spdx: web.json_response({"path": path, "license": {"spdx_id": spdx}})
        none, root = (lambda: web.Response(status=404)), lambda *names: [{"name": n, "type": "file"} for n in ("Cargo.toml", *names)] + [{"name": "LICENSES", "type": "dir"}]

        async def gives(one, names=()):
            w.host.bend = {api + "/license": one, api + "/contents/": root(*names)}
            try:
                return (await w.m.github.fetch(MOD))[1]["license"]
            except md.Problem as e:
                assert "<" not in str(e)
                return str(e)
        for x in md.LICENSES:
            if " " not in x:
                assert await gives(lambda: at("LICENSE.md", x)) == x
        # Two files, as Rust projects have them: GitHub names one of them, or neither.
        for one in (lambda: at("LICENSE-APACHE", "Apache-2.0"), lambda: at("LICENSE-MIT", "MIT"), lambda: at("LICENSE-MIT", "NOASSERTION"), none):
            for names in (("LICENSE-MIT", "LICENSE-APACHE"), ("license-mit.txt", "LICENSE-APACHE-2.0.md")):
                assert await gives(one, names) == "MIT OR Apache-2.0"
        assert await gives(lambda: at("LICENSE-MIT", "MIT"), ["LICENSE-MIT"]) == "MIT" and await gives(lambda: at("UNLICENSE", "Unlicense"), ["UNLICENSE"]) == "Unlicense"
        assert await gives(lambda: at("COPYING.LESSER", "LGPL-3.0"), ["COPYING", "COPYING.LESSER"]) == "LGPL-3.0"
        for one, names in ((lambda: at("LICENSE-MIT", "MIT"), ("LICENSE-MIT", "LICENSE-COMMERCIAL")), (none, ("LICENSE-MIT", "LICENSE-APACHE", "LICENSE")), (lambda: at("LICENSE-GPL", "GPL-3.0"), ("LICENSE-MIT", "LICENSE-GPL")),
                           (lambda: at("LICENSE-MIT", "BUSL-1.1"), ("LICENSE-MIT", "LICENSE-APACHE"))):
            assert "more than one license file" in await gives(one, names) and "Apache-2.0" in await gives(one, names)
        # None, one that GitHub can't name, and one that isn't taken.
        assert await gives(none) == "No license found in ann/tank-rush at v1. Add a LICENSE file (GitHub can add one for you) and make a new release."
        for one in (lambda: at("LICENSE", "NOASSERTION"), lambda: at("LICENSE", None), lambda: at("LICENSE", "<b>"), lambda: web.json_response({"path": "LICENSE", "license": None})):
            said = await gives(one)
            assert said.startswith("GitHub can't tell which license ann/tank-rush at v1 has. Use one of these") and "AGPL-3.0" in said
        assert (await gives(none, ["LICENSE-MINE"])).startswith("GitHub can't tell")
        assert (await gives(lambda: at("LICENSE", "BUSL-1.1"))).startswith("We can't take the license of ann/tank-rush at v1, BUSL-1.1. Use one of these, in one LICENSE file, and make a new release: MIT, ")
        # GitHub down, or out of patience with us: never "no license".
        for bad in (lambda: web.Response(status=403), lambda: web.Response(status=429), lambda: web.Response(status=500), lambda: web.Response(text="<html>"), lambda: web.json_response([]), lambda: web.json_response({"license": {}})):
            assert await gives(bad) == "GitHub isn't answering. Try again in a few minutes."
        for bad in (lambda: web.Response(status=403), lambda: web.Response(status=502), none, {"message": "?"}):
            w.host.bend = {api + "/license": none, api + "/contents/": bad}
            with pytest.raises(md.Problem) as e:
                await w.m.github.fetch(MOD)
            assert str(e.value) == md.BUSY
    lab(test, tmp_path)


def test_each_version_has_its_own_license(tmp_path):
    async def test(w):
        at = lambda spdx: {"/api/repos/ann/tank-rush/license": {"path": "LICENSE", "license": {"spdx_id": spdx}}}
        # An old page still sends one: it's ignored, whatever it says.
        for typed in ("Proprietary", "GPL-3.0"):
            s, d, _ = await w.do("71", "add" if typed == "Proprietary" else "version", module={**MOD, "license": typed})
            if typed == "Proprietary":
                assert s == 200 and d["bots"][0]["module"]["last"]["license"] == "MIT" and d["finds_license"] is True and "MIT" in d["licenses"]
                await w.check()
                w.host.bend, w.host.wasm = at("ISC"), WASM + b"2"
            else:
                m = d["bots"][0]["module"]
                assert (m["playing"]["license"], m["last"]["license"]) == ("MIT", "ISC")
        # A refused version changes nothing.
        before = json.dumps(w.m.doc["subs"])
        w.host.bend, w.host.wasm = {"/api/repos/ann/tank-rush/license": lambda: web.Response(status=404), "/api/repos/ann/tank-rush/contents/": []}, WASM + b"3"
        s, d, _ = await w.do("71", "version", module={**MOD, "tag": "v2"})
        assert s == 400 and d["error"].startswith("No license found in ann/tank-rush at v2.") and json.dumps(w.m.doc["subs"]) == before
        # One submitted before keeps what its owner picked.
        for x in w.m.doc["subs"].values():
            x["license"] = "MIT OR Apache-2.0"
        assert (await w.mine("71"))["bots"][0]["module"]["playing"]["license"] == "MIT OR Apache-2.0" and w.m.public()[0]["license"] == "MIT OR Apache-2.0"
        # Nor does one of ours that is refused leave a bot behind.
        s, d = await w.modadmin(do="submit", name="our-bot", owner="Battle Lab", module=MOD)
        assert s == 400 and "No license found" in d["error"] and w.bots.named("our-bot") is None
    lab(test, tmp_path)


def test_one_account_cant_use_up_what_github_allows(tmp_path):
    async def test(w):
        w.host.bend = {"/api/repos/ann/tank-rush/license": lambda: web.Response(status=404), "/api/repos/ann/tank-rush/contents/": []}
        api = lambda: sum(p.startswith("/api/") for p, _ in w.host.asked)
        for _ in range(md.HOURLY):
            assert "No license" in (await w.do("71", "add", module=MOD))[1]["error"]
        assert api() == 5 * md.HOURLY < 30
        s, d, _ = await w.do("71", "add", module=MOD)
        assert s == 400 and d["error"] == "You can try 4 times an hour. Try again in 60 minutes." and api() == 5 * md.HOURLY
        assert "No license" in (await w.do("72", "add", "bob-bot", module=MOD))[1]["error"]      # others still can
        # A name that is taken, or 3 versions today: nobody asks GitHub.
        w.late[0] += 3600
        w.host.bend = {}
        assert (await w.do("71", "add", module=MOD))[0] == 200
        n = api()
        assert (await w.do("72", "add", "my-bot", module=MOD))[0] == 400 and api() == n
        w.m.doc["today"]["accounts"]["71"] = md.PER_ACCOUNT
        s, d, _ = await w.do("71", "version", module=MOD)
        assert s == 400 and "3 versions a day" in d["error"] and api() == n
    lab(test, tmp_path)


def test_githubs_limit_is_said_and_logged(tmp_path):
    async def test(w):
        import time
        said, path = [], "/api/repos/ann/tank-rush"
        w.m.log = said.append
        no = lambda status, **h: lambda: web.Response(status=status, headers={k.replace("_", "-"): str(v) for k, v in h.items()})
        for i, (at, answer, minutes) in enumerate(((path, no(403, X_RateLimit_Remaining=0, X_RateLimit_Reset=int(time.time()) + 1190), "20 minutes"), (path + "/license", no(429, X_RateLimit_Remaining=0), "60 minutes"),
                                                   (path + "/commits/refs/tags/v1", no(403, Retry_After=30), "1 minute"), (path, no(403, X_RateLimit_Remaining=0, X_RateLimit_Reset="<b>"), "60 minutes"))):
            w.host.bend = {at: answer}
            s, d, _ = await w.do("71", "add", module=MOD)
            assert s == 400 and d["error"] == f"Too many submissions are asking GitHub right now. Try again in {minutes}." and (await w.mine("71"))["bots"] == []
            assert len([x for x in said if "GITHUB LIMIT reached" in x]) == i + 1
        # A plain no is something else.
        w.host.bend, w.late[0] = {path: no(403, X_RateLimit_Remaining=12)}, 3600
        assert (await w.do("71", "add", module=MOD))[1]["error"] == md.BUSY and len(said) == 4
    lab(test, tmp_path)


def test_a_module_of_one_of_ours_leaves_no_bot_behind(tmp_path):
    async def test(w):
        from types import SimpleNamespace
        w.runner.api.league = SimpleNamespace(config={"entrants": [{"id": "greedy", "sha256": SHA}]}, public_on=False)
        s, d, _ = await w.do("71", "add", module=MOD)
        assert s == 400 and d["error"] == "Another bot has used that module." and w.bots.named("my-bot") is None and w.m.doc["subs"] == {}
    lab(test, tmp_path)


def test_failures_are_our_words_only(tmp_path):
    async def test(w):
        await w.do("71", "add", module=MOD)
        w.box.verdict = {"ok": False, "code": "fuel", "against": "greedy", "day": 3, "note": "<img src=x>"}
        await w.check()
        last = (await w.mine("71"))["bots"][0]["module"]["last"]
        assert last["status"] == "failed" and last["why"] == "It ran out of its budget for one decision (2 billion fuel). It was playing the greedy example bot, day 3."
        for i, said in enumerate(({"ok": False, "code": "<img>", "against": "<img>", "day": "<img>"}, {"ok": "yes", "code": None}, {"ok": True, "code": "<img>"}, {})):
            w.late[0] = 86400 * (i + 1)
            w.host.wasm = WASM + bytes([i])
            assert (await w.do("71", "version", module=MOD))[0] == 200
            w.box.verdict = said
            await w.check()
            assert w.m.of(w.bots.named("my-bot"))[-1]["code"] == "crashed"
            assert "<img" not in json.dumps(await w.mine("71")) + json.dumps((await w.modadmin())[1])
        assert w.reg.public() == []
        # A sandbox that is down: tried 3 times, then left for us.
        w.late[0] += 86400
        w.host.wasm = WASM + b"z"
        await w.do("71", "version", module=MOD)
        w.box.down = True
        for _ in range(3):
            assert await w.check()
        assert not await w.check() and (await w.mine("71"))["bots"][0]["module"]["last"]["status"] == "error"
        w.box.down, w.box.verdict = False, {"ok": True}
        assert (await w.modadmin(do="retry", name="my-bot"))[1]["versions"] == 1 and await w.check() and w.reg.get("my-bot")["module"]
    lab(test, tmp_path)


def test_limits_and_the_bot_limit(tmp_path):
    async def test(w):
        for i in range(3):
            w.host.wasm = WASM + bytes([i])
            assert (await w.do("71", "add" if not i else "version", module={**MOD, "tag": f"v{i}"}))[0] == 200
        assert [s["status"] for s in w.m.of(w.bots.named("my-bot"))] == ["dropped", "dropped", "queued"]     # a newer version replaces a waiting one
        s, d, _ = await w.do("71", "version", module=MOD)
        assert s == 400 and "3 versions a day" in d["error"]
        # Key bots and hosted ones share the limit of 3.
        w.late[0] = 86400
        w.host.wasm = WASM + b"9"
        assert (await w.do("71", "add", "two"))[0] == 200 and (await w.do("71", "add", "three", module=MOD))[0] == 200
        assert (await w.do("71", "add", "four", module=MOD))[0] == 409 and (await w.do("71", "add", "four"))[0] == 409
        assert (await w.do("71", "rotate", "three"))[0] == 409 and (await w.do("71", "version", "two", module=MOD))[0] == 404
        assert (await w.do("72", "version", "three", module=MOD))[0] == 404
        assert (await w.do("73", "add", "six", module=MOD))[1]["error"] == "Another bot has used that module."
        # Everyone's together.
        w.m.doc["today"]["all"] = md.PER_DAY
        assert "Too many versions" in (await w.do("72", "add", "five", module=MOD))[1]["error"]
        w.late[0] = 2 * 86400
        # One at a time; the same module twice is refused; a held bot can't submit.
        assert "same module" in (await w.do("71", "version", "three", module=MOD))[1]["error"]
        await w.admin(do="off", name="three")
        assert (await w.do("71", "version", "three", module=MOD))[0] == 403 and w.reg.get("three")["enabled"] is False
        # Without the sandbox's address none of this is offered.
        w.m.on = False
        assert (await w.mine("71"))["modules"] is False and (await w.do("73", "add", "seven", module=MOD))[0] == 400
    lab(test, tmp_path)


def test_a_playtest_keeps_the_version_it_was_asked_for_with(tmp_path):
    async def test(w):
        await w.do("71", "add", module=MOD)
        await w.check()
        rec = {"bot": pb.credit_of(w.reg.get("my-bot"))}
        w.host.wasm = WASM + b"2"
        await w.do("71", "version", module={**MOD, "tag": "v2"})
        await w.check()
        now = w.reg.get("my-bot")
        assert (now["version"], now["module"] != SHA) == ("v2", True)
        old = w.m.pinned(now, rec)
        assert (old["version"], old["module"]) == ("v1", SHA) and pb.credit_of(old) == rec["bot"]
        assert await w.m.ask(old, {}) == ({"type": "end_turn"}, None)
        await w.modadmin(do="withdraw", sha256=SHA)
        assert await w.m.ask(old, {}) == (None, "withdrawn") and (await w.m.ask(now, {}))[0]
        # An operator's delete, then the owner uses the name again: no old version comes back.
        await w.admin(do="delete", name="my-bot")
        w.host.wasm = WASM + b"3"
        m = (await w.do("71", "add", module=MOD))[1]["bots"][0]["module"]
        assert m["playing"] is None and m["last"]["sha256"] == hashlib.sha256(WASM + b"3").hexdigest()
        w.late[0] += 86400
        w.host.bend = {"/file": lambda: web.Response(status=404)}
        # Tries that fetch nothing are limited too.
        for _ in range(md.FETCHES + 1):
            w.late[0] += 1200
            s, d, _ = await w.do("71", "version", module=MOD)
        assert s == 400 and "Too many tries" in d["error"]
    lab(test, tmp_path)


def test_the_months_money(tmp_path):
    async def test(w):
        await w.do("71", "add", module=MOD)
        await w.check()
        assert 0 < w.m.spent() < 0.01 and w.reg.public()[0]["up"]
        w.m.charge(10 / md.USD_S)
        await w.m.flush()
        again = md.Modules(w.p.store, w.reg, "http://x", clock=w.m.clock)
        await again.load()
        assert again.spent() == pytest.approx(w.m.spent()) and not again.open()
        assert not w.m.open() and w.reg.public()[0]["up"] is False and (await w.mine("71"))["bots"][0]["state"] == "down"
        assert w.p._outside_free("my-bot") is False
        w.host.wasm = WASM + b"2"
        assert (await w.do("71", "version", module=MOD))[1]["bots"][0]["module"]["last"]["status"] == "queued"
        assert not await w.check()      # it waits for next month
        w.late[0] = 40 * 86400
        assert w.m.open() and await w.check()
    lab(test, tmp_path)


def test_approval_and_withdrawal_are_the_operators(tmp_path):
    async def test(w):
        await w.do("71", "add", module=MOD)
        assert (await w.modadmin(do="approve", name="my-bot", sha256=SHA))[0] == 400      # not passed yet
        await w.check()
        s, _, _ = await w.call("POST", "/playtest/admin/modules", "71", json.dumps({"do": "approve", "name": "my-bot", "sha256": SHA}), headers={"Content-Type": "application/json"})
        assert s == 401
        s, d = await w.modadmin(do="approve", name="my-bot", sha256=SHA, how="attested")
        assert d["entry"] == {"name": "my-bot", "repo": MOD["repo"], "commit": "a" * 40, "wasm": MOD["repo"] + "/releases/download/v1/tank-rush.wasm", "sha256": SHA}
        assert w.m.public()[0]["approved"] and w.reg.get("my-bot")["arena"] is False        # ranked games are bots.json's, by hand
        assert (await w.modadmin(do="withdraw", sha256=SHA))[1]["versions"] == 1
        assert w.m.public() == [] and w.reg.public() == [] and w.reg.get("my-bot")["module"] is None
        assert "withdrew" in (await w.do("71", "version", module=MOD))[1]["error"]
    lab(test, tmp_path)


def test_renaming_a_bot_that_runs_here(tmp_path):
    async def test(w):
        await w.do("71", "add", module=MOD)
        s, d, _ = await w.do("71", "rename", to="tank-rush")
        assert s == 409 and "being checked" in d["error"]
        await w.check()
        assert (await w.do("71", "rename", to="tank-rush"))[0] == 200
        b = (await w.mine("71"))["bots"][0]
        assert b["name"] == "tank-rush" and b["state"] == "up" and b["module"]["playing"]["sha256"] == SHA
        assert [e["name"] for e in w.reg.public()] == ["tank-rush"] and w.reg.get("tank-rush")["module"] == SHA and w.m.public()[0]["bot"] == "tank-rush"
        await w.modadmin(do="approve", name="tank-rush", sha256=SHA, how="attested")
        s, d, _ = await w.do("71", "rename", "tank-rush", to="tank-rush-2")
        assert s == 409 and "ranked" in d["error"]
    lab(test, tmp_path)


BOX = [os.environ.get(k) for k in ("BOT_RUNNER_BIN", "BOT_RUNNER_MODULE")]     # libaw-arena's runner/, built, and a real bot's module


@pytest.mark.skipif(not (all(BOX) and _bin() and _libaw_data()), reason="needs the real sandbox and awbw-replay")
@pytest.mark.parametrize("fog", [False, True])
def test_a_real_module_plays_a_real_playtest(tmp_path, monkeypatch, fog):
    data = _libaw_data()
    terrain, units, cos = (json.loads((data / f"{n}.json").read_text()) for n in ("terrain", "units", "cos"))
    m = {"Name": "Stub Field", "Author": "tests", "Terrain Map": [[42, 39, 1], [1, 1, 1], [34, 1, 34], [1, 1, 34], [1, 1, 1], [47, 44, 1]], "Predeployed Units": []}
    monkeypatch.setattr(pt, "MAX_DAYS", 8)
    wasm = Path(BOX[1]).read_bytes()

    async def go():
        async def fetch(mid):
            return m
        p = pt.Playtests(appmod.LocalStore(tmp_path), _bin(), fetch_map=fetch, terrain=terrain, cos=list(cos), log=print)
        reg = pb.Registry(p.store, pt.FUNDS, p.cos, pt.MAX_SIDE, pt.MAX_AREA, log=print)
        p.bots, p.credits, p.budget = reg, pb.Credits(p.store), pb.Budget(p.store)
        runner = p.runner = pb.HostedRunner(p, reg, _bin(), 0, None, pb.Tokens(), terrain, units, cos, log=print)
        s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
        box = await asyncio.create_subprocess_exec(BOX[0], env={"PORT": str(port), "BOT_RUNNER_DEV": "1"})
        host = Host()
        try:
            await asyncio.sleep(1)
            mods, host.wasm = runner.modules, wasm
            mods.github, mods.sandbox, mods.on = await host.start(), md.Sandbox(f"http://127.0.0.1:{port}"), True
            mods.sandbox.METADATA = "http://127.0.0.1:1/none"
            await runner.api_bots.change("add", "tank-rush", None, account={"id": "71", "login": "ann"}, module=True)
            await mods.submit(runner.api_bots.named("tank-rush"), MOD)
            await (await mods.tick())
            assert mods.playing("tank-rush"), mods.doc
            rec, err = await p.create({"id": "72", "login": "bob"}, "127.0.0.1", {"map": "7", "bot": "tank-rush", "games": 2, "cos": ["Andy", "Sami"], "fog": fog})
            assert err is None, err
            relay = web.Application()
            relay.router.add_post("/playtest/hosted/{key}/act", runner.act)
            async with TestServer(relay, host="127.0.0.1") as rs, ClientSession() as http:
                runner.http, runner.port = http, rs.port
                for _ in range(2):      # one game at once
                    tasks = await runner.tick()
                    assert len(tasks) == 1
                    await asyncio.wait_for(asyncio.gather(*tasks), 120)
        finally:
            box.kill()
            await box.wait()
            await host.server.close()
        done = p.get(rec["id"])
        assert done["status"] == "done" and p.strikes_of(rec["id"]) == [], (done, p.strikes_of(rec["id"]))
        assert p.public(done)["bot"]["module"] == hashlib.sha256(wasm).hexdigest() and 0 < mods.spent() < 0.02
        g = json.loads(gzip.decompress(p.store.read_bytes(f"playtest/g/{rec['id']}-0.json.gz")))
        assert any(t.get("steps") for t in g["turns"]) and g["meta"]["bot"]["module"] == hashlib.sha256(wasm).hexdigest()
    run(go())


def test_an_answer_that_is_too_long_or_not_an_object(tmp_path):
    async def test(w):
        for said in (b"{\"action\":\"" + b"x" * (1 << 18), b"[1]", b"nope", b"\xff\xfe"):
            async def any_answer(r, said=said):
                return web.Response(body=said)
            app = web.Application(client_max_size=1 << 24)
            app.router.add_route("*", "/{x:.*}", any_answer)
            async with TestServer(app) as srv:
                assert await md.Sandbox(str(srv.make_url(""))).call("/act", SHA, None, {}, 5) is None
        big = {"action": {"type": "end_turn", "pad": "y" * 60000}}      # a whole answer, in however many pieces it comes
        app = web.Application()

        async def slow(r):
            out = web.StreamResponse()
            await out.prepare(r)
            for piece in (json.dumps(big)[:9].encode(), json.dumps(big)[9:].encode()):
                await out.write(piece)
                await asyncio.sleep(0.05)
            return out
        app.router.add_post("/act", slow)
        async with TestServer(app) as srv:
            assert await md.Sandbox(str(srv.make_url(""))).call("/act", SHA, None, {}, 5) == big
    lab(test, tmp_path)


def test_downloads_have_limits(tmp_path, monkeypatch):
    async def test(w):
        w.host.wasm = WASM + b"x" * 90_000
        sha, n = hashlib.sha256(w.host.wasm).hexdigest(), len(w.host.wasm)
        monkeypatch.setattr(md, "CLIENT_BYTES", 2 * n)
        monkeypatch.setattr(md, "ALL_BYTES", 5 * n)
        await w.do("71", "add", module=MOD, login="ann", contact="ann#1")
        await w.check()
        url = f"{w.base}/playtest/api/hosted-bots/{sha}.wasm"

        async def get(addr, **h):
            async with w.http.get(url, headers={"X-Forwarded-For": addr, **h}) as r:
                return r.status, r.headers, await r.read()
        s, h, raw = await get("9.9.9.9")
        assert s == 200 and raw == w.host.wasm and h["Cache-Control"] == "public, max-age=86400"
        assert h["CDN-Cache-Control"] == "public, max-age=604800" and h["Vercel-Cache-Tag"] == f"module-{sha[:12]}"
        assert (await get("9.9.9.9", **{"If-None-Match": h["ETag"]}))[0] == 304      # costs nothing
        # An invented first address doesn't help: the last is the one Google saw.
        assert (await get("1.1.1.1, 9.9.9.9"))[0] == 200
        s, h, _ = await get("2.2.2.2, 9.9.9.9")
        assert s == 429 and 0 < int(h["Retry-After"]) <= 86400 and h["Cache-Control"] == "no-store" and "CDN-Cache-Control" not in h
        assert (await get("2001:db8::1"))[0] == (await get("2001:db8::2"))[0] == 200 and (await get("2001:db8::3"))[0] == 429    # one /64
        assert (await get("8.8.8.8"))[0] == 200 and (await get("7.7.7.7"))[0] == 429     # everyone's
        d = md.Downloads(lambda: 86400 * 3 + 60.0)
        assert d.refuse("7.7.7.7", n) is None
        d.sending = md.SENDS
        assert d.refuse("7.7.7.7", n) == 5
        d.clock, d.sending = (lambda: 86400 * 4 + 1.0), 0
        assert d.refuse("7.7.7.7", 2 * n) is None and d.refuse("x", 2 * n) is None and d.refuse("y", n) == 86399
        # The operator sees who submitted it; nobody else does.
        s, d = await w.modadmin()
        assert (d["subs"][0]["twitch"], d["subs"][0]["contact"]) == ("ann", "ann#1")
        assert "ann#1" not in json.dumps((await w.call("GET", "/playtest/api/hosted-bots"))[1])
    lab(test, tmp_path)


def test_a_bot_of_battle_labs_own(tmp_path):
    async def test(w):
        s, d = await w.modadmin(do="submit", name="house-bot", owner="Battle Lab", hidden=True, module=MOD)
        assert s == 200 and d["sha256"] == SHA, d
        assert await w.check()
        e = w.reg.get("house-bot")
        assert (e["module"], e["author"], e["hidden"], e["arena"]) == (SHA, "Battle Lab", True, False)
        listed = lambda: w.call("GET", "/playtest/api/hosted-bots")
        assert (await listed())[1] == {"modules": []}       # a hidden bot isn't on a public list
        w.reg.upsert({**e, "hidden": False})
        assert [x["bot"] for x in (await listed())[1]["modules"]] == ["house-bot"]
        w.reg.upsert(e)
        w.host.wasm = WASM + b"2"
        assert (await w.modadmin(do="submit", name="house-bot", module={**MOD, "tag": "v2"}))[0] == 200
        assert await w.check() and w.reg.get("house-bot")["version"] == "v2"
        # Never over a person's bot, nor a bot with a key.
        w.host.wasm = WASM + b"3"
        await w.do("71", "add", module=MOD)
        s, d = await w.modadmin(do="submit", name="my-bot", owner="Battle Lab", module=MOD)
        assert s == 400 and "somebody" in d["error"]
        await w.admin(do="add", name="keyed", owner="Battle Lab")
        assert (await w.modadmin(do="submit", name="keyed", module=MOD))[0] == 400
        assert (await w.modadmin(do="submit", name="x-bot", owner="Battle Lab", module={**MOD, "repo": "http://evil"}))[0] == 400 and not w.reg.get("x-bot")
    lab(test, tmp_path)
