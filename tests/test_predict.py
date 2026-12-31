import asyncio, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import app as appmod  # noqa: E402
import predict as pr  # noqa: E402

from aiohttp import web  # noqa: E402
from aiohttp.test_utils import TestClient, TestServer  # noqa: E402


def leb(n):
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        out.append(b | (0x80 if n else 0))
        if not n:
            return bytes(out)


def name(s):
    return leb(len(s)) + s.encode()


def section(i, body):
    return bytes([i]) + leb(len(body)) + body


def module(imports=(), exports=(("memory", 2), ("predict_alloc", 0), ("predict", 0))):
    m = b"\0asm\x01\0\0\0"
    if imports:
        m += section(2, leb(len(imports)) + b"".join(name(a) + name(b) + b"\x00\x00" for a, b in imports))
    m += section(7, leb(len(exports)) + b"".join(name(n) + bytes([k]) + leb(0) for n, k in exports))
    return m


def test_check_module():
    assert pr.check_module(module()) is None
    assert "may import nothing" in pr.check_module(module(imports=[("wasi_snapshot_preview1", "clock_time_get")]))
    assert "predict_alloc" in pr.check_module(module(exports=[("memory", 2), ("predict", 0)]))
    assert pr.check_module(b"hello") == "not a WebAssembly module"
    assert pr.check_module(module()[:-3]) is not None


def run(tmp_path, user, ready=True):
    t = [1_800_000_000.0]
    p = pr.Predict(appmod.LocalStore(tmp_path), log=lambda *a: None, clock=lambda: t[0])
    p.load()
    a = web.Application()
    pr.routes(a, p, lambda r: user, worker_token="tok", signin_ready=lambda: ready)
    return a, p, t


def test_upload_flow_and_worker_routes(tmp_path):
    async def go():
        a, p, t = run(tmp_path, {"id": "42", "login": "someone"})
        async with TestClient(TestServer(a)) as c:
            r = await c.post("/predict/api/submit?name=my-model&note=hi", data=module())
            d = await r.json()
            assert r.status == 200 and d["name"] == "my-model" and len(d["sha256"]) == 64
            assert d["submitted"].endswith("Z") and "twitch_id" not in d
            # the same module again, a bad name, a module with imports
            assert (await c.post("/predict/api/submit?name=again", data=module())).status == 409
            assert (await c.post("/predict/api/submit?name=Bad Name", data=module(exports=[("memory", 2), ("predict_alloc", 0), ("predict", 0), ("x", 0)]))).status == 400
            r = await c.post("/predict/api/submit?name=sneaky", data=module(imports=[("env", "now")]))
            assert r.status == 400 and "import nothing" in (await r.json())["error"]
            me = await (await c.get("/predict/api/me")).json()
            assert me["user"]["login"] == "someone" and len(me["uploads"]) == 1 and me["left_today"] == 2
            # the scoring job
            assert (await c.get("/predict/work/uploads.json")).status == 401
            h = {"Authorization": "Bearer tok"}
            ups = await (await c.get("/predict/work/uploads.json", headers=h)).json()
            assert ups[0]["wasm"].startswith("uploads/") and "twitch_id" not in ups[0]
            w = await c.get(f"/predict/work/wasm/{ups[0]['sha256']}.wasm", headers=h)
            assert await w.read() == module()
            assert (await c.post("/predict/work/results", json={"nope": 1}, headers=h)).status == 400
            doc = {"format": "libaw-predict-results", "entrants": [{"name": "uniform"}], "games": [{"id": 1}]}
            assert (await c.post("/predict/work/results", json=doc, headers=h)).status == 200
            got = await (await c.get("/predict/api/results.json")).json()
            assert got["entrants"][0]["name"] == "uniform"
        # kept across a restart
        p2 = pr.Predict(appmod.LocalStore(tmp_path))
        p2.load()
        assert p2.results["games"] == [{"id": 1}] and p2.uploads[0]["name"] == "my-model"
    asyncio.run(go())


def test_upload_needs_signin_and_daily_limit(tmp_path):
    async def go():
        a, p, t = run(tmp_path, None)
        async with TestClient(TestServer(a)) as c:
            assert (await c.post("/predict/api/submit?name=x1", data=module())).status == 401
            assert (await (await c.get("/predict/api/results.json")).json())["entrants"] == []
        a, p, t = run(tmp_path, {"id": "7", "login": "u"}, ready=False)
        async with TestClient(TestServer(a)) as c:
            assert (await c.post("/predict/api/submit?name=x1", data=module())).status == 401
        a, p, t = run(tmp_path, {"id": "7", "login": "u"})
        async with TestClient(TestServer(a)) as c:
            for i in range(3):
                m = module(exports=[("memory", 2), ("predict_alloc", 0), ("predict", 0), (f"v{i}", 0)])
                assert (await c.post(f"/predict/api/submit?name=m{i}", data=m)).status == 200
            m = module(exports=[("memory", 2), ("predict_alloc", 0), ("predict", 0), ("v9", 0)])
            assert (await c.post("/predict/api/submit?name=m9", data=m)).status == 429
            assert (await c.post("/predict/api/submit?name=uniform", data=module())).status in (409, 429)
    asyncio.run(go())


def test_desk_counts_only_its_own_odds(tmp_path):
    """A bet isn't a prediction: the desk buys what looks underpriced, so only its stated odds count."""
    import json
    import subprocess
    import sys
    from pathlib import Path
    root = Path(__file__).resolve().parent.parent
    board = {"names": {"1": "Ann", "2": "Bob"}, "sides": [{"key": "A", "players": [1]}, {"key": "B", "players": [2]}],
             "day": 1, "player": 1, "state": {}}
    (tmp_path / "boards.jsonl").write_text("".join(json.dumps({"game": g, "turn": 1, "board": board}) + "\n" for g in (11, 12)))
    bet = {"seat": "gpt", "side": "Ann", "price": 0.1, "gold": 100}
    (tmp_path / "desk.jsonl").write_text(json.dumps({**bet, "game": "Arena game #11: Ann vs Bob"}) + "\n" + json.dumps(
        {**bet, "game": "Arena game #12: Ann vs Bob", "estimate": {"Ann": 0.3, "Bob": 0.7}}) + "\n")
    old = {"entrant": "desk: gpt", "game": "9", "turn": 1, "probs": {"A": 0.5, "B": 0.5}}
    (tmp_path / "old.json").write_text(json.dumps({"predictions": [old, {**old, "game": "10", "stated": True}]}))
    subprocess.run([sys.executable, str(root / "tools/predict_exhibition.py"), "--boards", str(tmp_path / "boards.jsonl"),
                    "--desk", str(tmp_path / "desk.jsonl"), "--prior", str(tmp_path / "old.json"), "--out", str(tmp_path / "out.json")], check=True)
    got = {p["game"]: p["probs"] for p in json.loads((tmp_path / "out.json").read_text())["predictions"] if p["entrant"] == "desk: gpt"}
    assert set(got) == {"10", "12"}
    assert got["12"] == {"A": 0.3, "B": 0.7}


def test_new_odds_are_scored_apart_from_the_old(tmp_path):
    """From 2026-12-31 the desk (its log's "brief": 2) and the market maker are new entries; the old rows stay."""
    import subprocess
    root = Path(__file__).resolve().parent.parent
    board = {"names": {"1": "Ann", "2": "Bob"}, "sides": [{"key": "A", "players": [1]}, {"key": "B", "players": [2]}], "day": 1, "player": 1,
             "state": {"day": 1, "players": [{"id": 1, "team": "A", "funds": 0}, {"id": 2, "team": "B", "funds": 0}]}}
    (tmp_path / "boards.jsonl").write_text("".join(json.dumps({"game": g, "turn": 1, "board": board}) + "\n" for g in (11, 12)))
    rec = {"seat": "gemini", "side": "Ann", "estimate": {"Ann": 0.3, "Bob": 0.7}}
    (tmp_path / "desk.jsonl").write_text(json.dumps({**rec, "game": "Arena game #11: Ann vs Bob"}) + "\n" +
                                         json.dumps({**rec, "brief": 2, "game": "Arena game #12: Ann vs Bob"}) + "\n")
    old = [{"entrant": e, "game": "9", "turn": 1, "probs": {"A": 0.2, "B": 0.8}, "stated": True} for e in ("house", "desk: gemini", "desk-2: gpt")]
    (tmp_path / "old.json").write_text(json.dumps({"predictions": old}))
    subprocess.run([sys.executable, str(root / "tools/predict_exhibition.py"), "--boards", str(tmp_path / "boards.jsonl"), "--desk", str(tmp_path / "desk.jsonl"),
                    "--prior", str(tmp_path / "old.json"), "--out", str(tmp_path / "out.json")], check=True)
    out = json.loads((tmp_path / "out.json").read_text())
    got = {}
    for p in out["predictions"]:
        got.setdefault(p["entrant"], set()).add(p["game"])
    assert got == {"house": {"9"}, "house-2": {"11", "12"}, "desk: gemini": {"9", "11"}, "desk-2: gemini": {"12"}, "desk-2: gpt": {"9"}}
    assert all(p in out["predictions"] for p in old)
    at = {e["name"]: e["submitted"][:10] for e in out["entrants"]}
    assert at == {"house": "2026-12-14", "house-2": "2026-12-31", "desk: gemini": "2026-12-23", "desk-2: gemini": "2026-12-31", "desk-2: gpt": "2026-12-31"}
    page = (root / "web/predict.js").read_text()
    assert all(f"'{n}'" in page or f"  {n}:" in page for n in at) and "Gemini (Hydrogen, to Dec 31)" in page
