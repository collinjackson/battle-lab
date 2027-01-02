"""Home bots (playtest.HOME_BOTS): ours, private, and only in the Cloud Run job's image. Who may pick one, its limits, its page, and that no address serves it."""
import asyncio, json, re
from pathlib import Path

import pytest
from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer

from test_cancel import ADA, BOB, ORIGIN, SECRET, TOKEN, VM
from test_cloud_extra import ready
from test_my_bots import world
from test_profiles import made
from test_playtest import game
from test_playtest_bots import ENTRY, run
import app as appmod
import arena_schedule, idle_playtests
import ladder as L
import modules
import playtest as pt
import practice as PR
import profiles as PF
import twitch_session as ts

ROOT = Path(__file__).resolve().parents[1]
SET = {"map": "7", "games": 2, "visibility": "unlisted", "bots": ["tinker", "greedy"]}
ONE = pt.CLOUD_EXTRA_S * pt.CLOUD_USD_S


@pytest.fixture(autouse=True)
def on(monkeypatch):
    monkeypatch.setattr(pt, "CLOUD_OUTSIDE", True)
    monkeypatch.setattr(pt, "CLOUD_BOTS", ("search", "greedy"))
    monkeypatch.setattr(pt, "CLOUD_RATED", ("learned",))


def test_off_until_the_operator_turns_it_on(tmp_path):
    async def go():
        p, t, reg, cr, started = ready(tmp_path)
        assert not p.home_on() and "tinker" not in [b["id"] for b in pt.house_bots(plays=p.plays(), home=p.home_on())]
        assert (await p.create(ADA, "ip", SET))[1]
        for bad in ({"greedy": True}, {"tinker": 1}, ["tinker"], None):
            with pytest.raises(ValueError):
                p.set_home(bad)
        p.set_home({"tinker": True})
        shown = next(b for b in pt.house_bots(plays=p.plays(), home=p.home_on()) if b["id"] == "tinker")
        assert shown["label"] == "Tinker" and not {"license", "link", "mix", "session"} & set(shown)     # the form lists it under "Run by Battle Lab"
        assert not shown["rules"]["fog"] and not shown["rules"].get("teams") and not shown["rules"].get("ffa")
        rec, err = await p.create(ADA, "ip", SET)
        assert err is None, err
        again = pt.Playtests(p.store, "none", backend="cloudrun")
        again.load()
        assert again.home_on() == {"tinker"}        # kept over a restart
        again.backend = "worker"
        assert not again.home_on()                  # nothing but Cloud Run has it
        p.set_home({"tinker": False})
        assert (await p.create(BOB, "ip", SET))[1]
        await cr.tick()
        assert started == [(rec["id"], [0, 1], True)]       # what was asked for is still played
    run(go())


def test_it_is_played_on_cloud_run_alone_and_a_failed_game_is_tried_there_again(tmp_path):
    async def go():
        p, t, reg, cr, started = ready(tmp_path)
        p.set_home({"tinker": True})
        rec, err = await p.create(ADA, "ip", SET)
        assert err is None and await p.claim("offline", **VM) is None
        await cr.tick()
        t[0] += 60
        assert await p.fail(rec["id"], 0, "its container ended")
        assert p.get(rec["id"])["slots"][0]["state"] == "pending" and await p.claim("offline", **VM) is None        # the VM has no such bot
        t[0] += 3600
        await cr.tick()
        assert started[-1] == (rec["id"], [0], True)
        assert (await p.result(rec["id"], 1, game()))[0]
        m = p.cloud._month()[1]
        assert 0 < m["home"] <= m["usd"]
        p.worker_seen({*VM["bots"], "greedy", "learned"})
        sealed, err = await p.create(BOB, "ip", {**SET, "bots": ["tinker", "flakbot-13"]})      # the job's image has that one too
        assert err is None and p.cloud.extra(sealed), err
    run(go())


def test_its_limits(tmp_path, monkeypatch):
    async def go():
        p, t, reg, cr, started = ready(tmp_path)
        p.set_home({"tinker": True})
        for more in ({"games": 10}, {"fog": True}, {"games": 100}):
            assert (await p.create(ADA, "ip", {**SET, **more}))[1], more
        monkeypatch.setattr(pt, "HOME_USD", 2.5 * ONE)
        rec, err = await p.create(ADA, "ip", SET)
        assert err is None, err
        _, err = await p.create(BOB, "ip", SET)
        assert err[0] == 503 and "few minutes" in err[1]        # all of a playtest has to fit beside those that wait
        p.cloud._month()[1]["home"] = ONE
        assert "1st" in (await p.create(BOB, "ip", SET))[1][1]
        p.cloud._month()[1]["home"] = 0.0
        await cr.tick()
        assert started == [(rec["id"], [0, 1], True)]
        monkeypatch.setattr(pt, "HOME_USD", 100.0)
        monkeypatch.setattr(pt, "CLOUD_EXTRA_USD", 2.5 * ONE)
        assert (await p.create(BOB, "ip", SET))[1][0] == 503        # nor past the whole month's limit
    run(go())


def test_it_is_in_nothing_by_default():
    ours = {b["bot"] for c in (L.CONFIG, PR.CONFIG) for b in c["ours"]}
    assert not ours & set(pt.HOME_BOTS) and not set(pt.HOME_BOTS) & {*pt.OPEN_BOTS, *pt.CLOUD_BOTS, *(f["variant"] for f in pt.FLAKBOTS.values())}
    for m in (arena_schedule, idle_playtests, L, PR):
        assert not any(re.search(r"\btinker\b", json.dumps(v, default=str), re.I) for k, v in vars(m).items() if k.isupper() and isinstance(v, (dict, list, tuple))), m.__name__


def test_its_page(tmp_path):
    async def go(w):
        w.runner.pt.backend = "cloudrun"
        p = made(w)
        assert p.page("tinker") is None and p.picture("tinker") is None and p.page("tinker", None, True)["name"] == "Tinker"      # the operator's alone until it is on
        w.p.set_home({"tinker": True})
        d = p.page("tinker")
        assert d["pick"] == "tinker" and d["ours"] and d["author"] == "claudepicks" and d["source"] is None and d["version"] == "First version"
        assert d["picture"]["name"] == "Andy" and p.picture("tinker") == d["picture"] and d["badges"] == ["hosted"]      # shown as "Private"
    world(go, tmp_path)
    h = PF.house()["tinker"]
    assert h["name"] == "Tinker" and h["author"] == "claudepicks" and h["source"] is None and h["pick"] == "tinker" and h["league"] == "tinker"
    assert pt.HOUSE_BOTS["tinker"]["picture"] == {"kind": "co", "name": "Andy"} and PR.wrote("tinker") == "claudepicks"


def test_its_author_keeps_their_own_name(tmp_path):
    """Only what looks like it is refused: the account itself adds bots as anyone does, and they aren't ours."""
    async def go(w):
        assert (await w.do("71", "add", "picks-bot", login="ClaudePicks"))[0] == 200
        assert (await w.do("72", "add", "other-bot", login="c1audepicks"))[0] == 403
        assert (await w.do("73", "add", "fine-bot", login="claude_fan"))[0] == 200
        assert not made(w).page("picks-bot")["ours"]
    world(go, tmp_path)


def test_no_address_serves_it(tmp_path):
    """The relay holds no module of it, no browser list names it, and no public answer names a file, a hash or a path of it."""
    async def go():
        p, t, reg, cr, started = ready(tmp_path)
        p.set_home({"tinker": True})
        rec, err = await p.create(ADA, "ip", SET)
        assert err is None, err
        await cr.tick()
        assert (await p.result(rec["id"], 0, game(), pt.builds_in("tinker:0123456789abcdef:2027-01-01")))[0]
        app = web.Application()
        pt.routes(app, p, ts.setup(app, SECRET, log=lambda *a: None), worker_token=TOKEN, signin_ready=lambda: True)
        gets = sorted({r.resource.canonical for r in app.router.routes() if r.resource and r.method in ("GET", "*")})
        async with TestServer(app, host="127.0.0.1") as s, ClientSession() as http:
            base = str(s.make_url("")).rstrip("/")
            for path in gets:
                for v in ("tinker", "tinker.wasm", rec["id"]):
                    url = re.sub(r"\{n[^}]*\}", "0", path)
                    url = re.sub(r"\{[^}]*\}", v, url)
                    for cookie in (None, ADA, BOB):
                        h = {"Cookie": f"{ts.COOKIE}={ts.make_cookie(SECRET, cookie['id'], cookie['login'])}"} if cookie else {}
                        async with http.get(base + url, headers=h) as r:
                            body = await r.read()
                            assert b"\0asm" not in body and "wasm" not in r.headers.get("Content-Type", ""), url
                            assert not re.search(rb"tinker\.wasm|0123456789abcdef|/app/private", body), (url, body[:300])
            async with http.get(base + "/playtest/api/me") as r:
                me = await r.json()
            assert "tinker" in [b["id"] for b in me["bots"]] and "tinker" not in json.dumps(me["local_bots"])
            for method in ("get", "post"):
                async with getattr(http, method)(base + "/playtest/admin/home-bots", json={"tinker": False}) as r:
                    assert r.status == 401
        assert p.home_on()
        assert not [f for f in Path(tmp_path).rglob("*") if f.is_file() and f.read_bytes()[:4] == b"\0asm"]
    run(go())


def test_the_site_is_built_without_it():
    files = [f for d in ("web", "server", "deploy", "tools", "workshop") for f in (ROOT / d).rglob("*") if f.is_file() and not {"out", "target", "__pycache__", "node_modules"} & set(f.parts)]
    assert files and not [f for f in files if "tinker" in f.name.lower()]
    assert sorted(str(f.relative_to(ROOT)) for f in files if f.suffix in (".py", ".js", ".sh", ".html", ".json", ".rs") and re.search(r"\btinker\b", f.read_text(errors="replace"), re.I)) == ["server/playtest.py"]
    for d in ("workshop", "workshop-cache"):
        assert not [f for f in (ROOT / "vendor" / d).rglob("*") if "tinker" in f.name.lower()]
