"""Bots that prove their turns (server/proofs.py). The checker is a stand-in here; with PROOF_CHECK (the built proof-check of
libaw-zkbench's realturn/receipt) and PROOF_FILES (its tests/files) the last test uses the real one."""
import asyncio, base64, hashlib, json, os, socket, subprocess, sys, time
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer

sys.path.insert(0, str(Path(__file__).parent.parent / "server"))
import proofs as X

C = "a" * 64


class Checker:
    def __init__(self, answer, status=200):
        self.answer, self.status, self.asked = answer, status, []

    async def __aenter__(self):
        async def check(r):
            n, raw = int(r.headers["X-Expect-Bytes"]), await r.read()
            self.asked.append((json.loads(raw[:n]), raw[n:]))
            return web.Response(status=self.status, text=self.answer if isinstance(self.answer, str) else json.dumps(self.answer))
        app = web.Application()
        app.router.add_post("/check", check)
        self.server = TestServer(app, host="127.0.0.1")
        await self.server.start_server()
        self.url = f"http://127.0.0.1:{self.server.port}"
        return self

    async def __aexit__(self, *_):
        await self.server.close()


def proofs(url, now=1_800_000_000):
    p = X.Proofs(url=url, clock=lambda: p.now, log=lambda *_: None)
    p.now = now
    p.service.token = (None, 1 << 40)       # no metadata server here
    return p


@pytest.mark.parametrize("c", [None, "", "A" * 64, "a" * 63, "a" * 65, "a" * 64 + "\n", "sha256:" + "a" * 64, 7, ["a" * 64]])
def test_commitment_is_exact(c):
    with pytest.raises(ValueError):
        X.fields({"commitment": c})
    assert X.fields({"commitment": C, "more": 1}) == {"commitment": C}


def test_every_request_is_fresh_and_whole():
    p = proofs("http://x")
    dice = set()
    for _ in range(300):
        r, k = p.request("tank-rush", C)
        assert hashlib.sha256(base64.b64decode(r["position"])).hexdigest() == k["position"]
        assert r["dice"] == k["dice"] and len(r["dice"]) == 80 and int(r["dice"][:64], 16) and r["dice"].endswith("0" * 16) and r["expires"] == k["expires"] == (p.now + 86400) * 1000
        dice.add(r["dice"])
    assert len(dice) == 300 and len({x["position"] for x in p.turns}) == len(p.turns) > 20
    assert not X.Proofs(url="").on and p.on


def test_what_the_checker_says():
    async def go():
        good = {"ok": True, "program": X.PROGRAM}
        for answer, status, want in ((good, 200, None), ({**good, "program": "b" * 64}, 200, "checker_down"), ({"ok": False, "program": X.PROGRAM, "code": "not_proven"}, 200, "not_proven"),
                                     ({"ok": False, "program": X.PROGRAM, "code": "expired"}, 200, "checker_down"), ({"ok": "yes", "program": X.PROGRAM}, 200, "checker_down"),
                                     (good, 500, "checker_down"), ("[]", 200, "checker_down"), ("no", 200, "checker_down"), ("x" * 200000, 200, "checker_down")):
            async with Checker(answer, status) as c:
                p = proofs(c.url)
                r, k = p.request("tank-rush", C)
                assert await p.check(k, C, b"proof") == want, answer
                assert c.asked == [({"commitment": C, "position": k["position"], "dice": k["dice"], "seat": k["seat"], "day": k["day"], "qualify": True}, b"proof")]
        assert await p.check(k, C, b"proof") == "checker_down"      # it's closed
    asyncio.run(go())


def test_refused_without_asking():
    async def go():
        async with Checker({"ok": True, "program": X.PROGRAM}) as c:
            p = proofs(c.url)
            _, k = p.request("tank-rush", C)
            assert await p.check(k, C, b"x" * (X.MAX_BYTES + 1)) == "too_big"
            assert await p.check({**k, "used": True}, C, b"x") == "already_used"
            assert await p.check({**k, "program": "b" * 64}, C, b"x") == "wrong_program"
            p.now += 86400
            assert await p.check(k, C, b"x") == "expired" and not c.asked
    asyncio.run(go())


@pytest.mark.skipif("PROOF_CHECK" not in os.environ, reason="needs the built checker")
def test_with_the_real_checker():
    files = Path(os.environ["PROOF_FILES"])
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    run = subprocess.Popen([os.environ["PROOF_CHECK"]], env={"PORT": str(port)}, stdout=subprocess.DEVNULL)

    async def go():
        p = proofs(f"http://127.0.0.1:{port}")
        r = json.loads((files / "turn.json").read_text())
        k = {"id": "1", "position": hashlib.sha256(base64.b64decode(r["position"])).hexdigest(), "dice": r["dice"], "seat": r["seat"], "day": r["day"], "program": X.PROGRAM, "expires": 1 << 60, "used": False}
        raw = (files / "turn.proof").read_bytes()
        for _ in range(100):
            if (got := await p.check(k, r["commitment"], raw)) != "checker_down":
                break
            await asyncio.sleep(0.05)
        assert got is None
        _, other = p.request("tank-rush", r["commitment"])
        assert await p.check(other, r["commitment"], raw) == "wrong_turn"
        assert await p.check(k, C, raw) == "wrong_commitment"
        assert await p.check(k, r["commitment"], raw[:100000] + bytes([raw[100000] ^ 1]) + raw[100001:]) == "not_proven"
        assert await p.check(k, r["commitment"], raw[:-1]) == "not_a_receipt"
        assert await p.check(k, r["commitment"], b"") == "not_a_receipt"
    try:
        asyncio.run(go())
    finally:
        run.kill()
        run.wait()


def test_many_checks_in_a_day_are_warned_of(monkeypatch):
    async def go():
        said, now = [], [1798800000]
        p = X.Proofs(url="http://checker", clock=lambda: now[0], log=said.append)

        async def ask(expect, raw):
            return {"program": X.PROGRAM, "ok": True}
        p._ask = ask
        monkeypatch.setattr(X, "MANY", 3)
        for _ in range(2):
            assert await p._verdict({}, b"") is None
        now[0] += 86400         # another day starts again
        for _ in range(7):
            await p._verdict({}, b"")
        assert said == ["WARNING: proofs: 3 checks today", "WARNING: proofs: 6 checks today"]
    asyncio.run(go())
