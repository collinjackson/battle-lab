"""Signup for bots that prove their turns (server/proof_signup.py) and its routes on /bots. The checker's answer is made up here (tests/test_proofs.py has it)."""
import asyncio, base64, hashlib, json, os, socket, subprocess
from pathlib import Path

import pytest

from test_my_bots import ORIGIN, world
import league as G
import proof_signup as X
import proofs
import signup as S

C, C2 = "a" * 64, "b" * 64


def proving(test, tmp_path, on="1", url="http://checker", **config):
    async def go(w):
        w.p.opened.set()
        w.g = G.League(w.p, clock=w.bots.clock, log=w.logs.append, on="1")
        w.s = w.g.signup = w.runner.api.signup = S.Signup(w.p.store, w.bots, w.g, clock=w.bots.clock, log=w.logs.append, on="1", operators=["900"])
        await w.s.configure({"operator": "arena-workload@our-arena-1.iam.gserviceaccount.com", **config})
        p = proofs.Proofs(url=url, clock=w.bots.clock, log=w.logs.append)
        w.x = w.runner.api.proof_signup = X.ProofSignup(w.p.store, w.bots, p, w.s, log=w.logs.append, on=on)
        w.code, w.asked = None, []

        async def ask(expect, raw):
            w.asked.append((expect, raw))
            if w.code == "checker_down":
                return None
            return {"program": proofs.PROGRAM, **({"ok": True} if w.code is None else {"ok": False, "code": w.code})}
        p._ask = ask

        async def send(raw=b"\x00proof", uid="71", name="my-bot", **headers):
            s, d, _ = await w.call("POST", f"/playtest/api/my-bots/proof?name={name}", uid, raw, headers={"Origin": ORIGIN, "Content-Type": "application/octet-stream", **headers})
            return s, d
        w.send = send
        w.proof = lambda d, name="my-bot": next(b for b in d["bots"] if b["name"] == name)["proof"]
        await test(w)
    world(go, tmp_path)


def test_the_whole_way(tmp_path):
    async def test(w):
        await w.do("71", "add")
        assert (await w.mine("71"))["proofs"] is True and (await w.call("GET", "/playtest/api/my-bots"))[1]["proofs"] is False
        s, d, _ = await w.do("71", "prove", commitment=f" {C}\n")
        assert s == 200 and w.proof(d)["next"]["commitment"] == C and "request" not in json.dumps(d) and "dice" not in json.dumps(d)
        s, turn, h = await w.call("GET", "/playtest/api/my-bots/turn?name=my-bot", "71")
        assert s == 200 and turn["commitment"] == C and "turn.json" in h["Content-Disposition"] and h["Cache-Control"] == "no-store"
        for uid in (None, "72"):
            assert (await w.call("GET", "/playtest/api/my-bots/turn?name=my-bot", uid))[0] == 404
        # A proof that fails leaves the turn; another one may follow.
        w.code = "not_proven"
        s, d = await w.send()
        assert s == 200 and w.proof(d)["next"]["why"] == proofs.CODES["not_proven"] and not w.proof(d)["in"]
        w.code = None
        s, d = await w.send(b"good")
        assert s == 200 and w.proof(d) == {"in": {"commitment": C, "at": w.bots.clock()}, "next": None}
        assert w.asked[-1][0]["dice"] == turn["dice"] and w.asked[-1][1] == b"good"
        # Never in the league, whatever happens.
        assert not w.g.entrants() and not w.s.keep() and await w.s.entry() is None and w.s.public("my-bot") is None and not w.g.public()["rows"] and not w.g.page("my-bot")
        assert await w.send() == (409, {"error": proofs.CODES["already_used"]}) and (await w.do("71", "prove", commitment=C))[0] == 409
        # A new commitment: the old one stays until it is proven.
        s, d, _ = await w.do("71", "prove", commitment=C2)
        assert w.proof(d)["in"]["commitment"] == C and w.proof(d)["next"]["commitment"] == C2
        assert w.proof((await w.send())[1])["in"]["commitment"] == C2
        w.x.doc = {}
        w.x.load()
        assert w.proof(await w.mine("71"))["in"]["commitment"] == C2
        s, d, _ = await w.do("71", "unprove")
        assert w.proof(d) == {"in": None, "next": None} and C not in " ".join(w.logs)
    proving(test, tmp_path)


def test_who_and_what_is_refused(tmp_path):
    async def test(w):
        for uid, name in (("71", "my-bot"), ("72", "theirs")):
            await w.do(uid, "add", name)
        for bad in (None, "", "A" * 64, "sha256:" + C, 5):
            assert (await w.do("71", "prove", commitment=bad))[0] in (400, 409), bad
        await w.do("71", "prove", commitment=C)
        assert (await w.do("72", "prove", "theirs", commitment=C))[0] == 409 and (await w.do("72", "prove", "my-bot", commitment=C2))[0] == 404
        assert (await w.send(uid=None))[0] == 401 and (await w.send(uid="72"))[0] == 404
        assert (await w.send(Origin="https://evil.example"))[0] == 403 and (await w.send(**{"Content-Type": "text/plain"}))[0] == 403
        assert (await w.send(b"x" * (proofs.MAX_BYTES + 1)))[0] == 413 and not w.asked
        w.late[0] += 86401
        s, d = await w.send()
        assert w.proof(d)["next"]["over"] and w.proof(d)["next"]["why"] == proofs.CODES["expired"] and not w.asked
        await w.do("71", "hide")
        assert (await w.do("71", "prove"))[0] == 409
    proving(test, tmp_path)


def test_limits(tmp_path):
    async def test(w):
        await w.do("71", "add")
        for n in range(X.TURNS):
            assert (await w.do("71", "prove", commitment=C))[0] == 200
        assert (await w.do("71", "prove"))[0] == 429
        w.code = "checker_down"
        for _ in range(3):
            assert (await w.send())[0] == 200
        w.code = "not_a_receipt"
        for _ in range(X.UPLOADS):
            assert (await w.send())[0] == 200
        assert (await w.send())[0] == 429
        w.late[0] += 86400 - 3600
        w.code = None
        # Two at once: one is checked.
        gate = asyncio.Event()
        real = w.x.proofs.check

        async def slow(*a):
            await gate.wait()
            return await real(*a)
        w.x.proofs.check = slow
        await w.do("71", "prove")
        one = asyncio.create_task(w.send())
        while not w.x.busy:
            await asyncio.sleep(0.01)
        assert (await w.send())[0] == 409 and (await w.do("71", "prove", commitment=C2))[0] == 409 and (await w.do("71", "unprove"))[0] == 409
        gate.set()
        assert w.proof((await one)[1])["in"]["commitment"] == C and not w.x.busy
    proving(test, tmp_path)


@pytest.mark.parametrize("on, url, who", [("0", "http://checker", []), ("1", "", []), ("trial", "http://checker", ["71", "900"]), ("1", "http://checker", ["71", "72", "900"])])
def test_who_it_is_open_to(tmp_path, on, url, who):
    async def test(w):
        for uid in ("71", "72", "900"):
            await w.do(uid, "add", f"bot-{uid}")
            assert (await w.mine(uid))["proofs"] is (uid in who) and (await w.do(uid, "prove", f"bot-{uid}", commitment=uid.zfill(64)))[0] == (200 if uid in who else 409)
    proving(test, tmp_path, on=on, url=url, testers=["71"])


@pytest.mark.skipif("PROOF_CHECK" not in os.environ, reason="needs the built checker (tests/test_proofs.py)")
def test_a_real_proof_through_the_page(tmp_path):
    """A real turn and its proof, uploaded as an author would: the wrong files first."""
    files = Path(os.environ["PROOF_FILES"])
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    checker = subprocess.Popen([os.environ["PROOF_CHECK"]], env={"PORT": str(port)}, stdout=subprocess.DEVNULL)

    async def test(w):
        p = w.x.proofs
        del p._ask                      # the real one
        p.service.token = (None, 1 << 40)       # no metadata server here
        turn = json.loads((files / "turn.json").read_text())

        def request(bot, commitment):
            return turn, {"id": "1", "position": hashlib.sha256(base64.b64decode(turn["position"])).hexdigest(), "dice": turn["dice"], "seat": turn["seat"], "day": turn["day"],
                          "program": proofs.PROGRAM, "expires": 1 << 60, "used": False}
        p.request = request
        await w.do("71", "add")
        await w.do("71", "prove", commitment=turn["commitment"])
        raw = lambda f: (files / f).read_bytes()
        for _ in range(100):            # until it is up
            s, d = await w.send(b"")
            if w.proof(d)["next"]["why"] != proofs.CODES["checker_down"]:
                break
            await asyncio.sleep(0.05)
        for f, code in (("other-salt.proof", "wrong_commitment"), ("idle.proof", "wrong_turn")):
            s, d = await w.send(raw(f))
            assert s == 200 and not w.proof(d)["in"] and w.proof(d)["next"]["why"] == proofs.CODES[code], f
        s, d = await w.send(raw("turn.proof"))
        assert s == 200 and w.proof(d)["in"]["commitment"] == turn["commitment"] and not w.g.entrants()
        assert (await w.send(raw("turn.proof")))[1]["error"] == proofs.CODES["already_used"]
    try:
        proving(test, tmp_path, url=f"http://127.0.0.1:{port}")
    finally:
        checker.kill()
        checker.wait()
