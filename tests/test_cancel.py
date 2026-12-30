"""Cancelling a playtest: who may, what happens to its games on every path, and what still counts toward the day."""
import asyncio, json, sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import playtest as pt  # noqa: E402
import playtest_bots as pb  # noqa: E402
import test_bot_api as ba  # noqa: E402
import twitch_session as ts  # noqa: E402
from test_playtest import game, make  # noqa: E402
from test_playtest_bots import ENTRY, run, setup  # noqa: E402

ADA, BOB, OP = {"id": "42", "login": "ada"}, {"id": "7", "login": "bob"}, {"id": "operator", "login": "t"}
SECRET, TOKEN, ORIGIN = "s" * 32, "worker-token-0123456789", "https://battlelab.tv"
VM = {"rules": ("funds", "fog", "units"), "bots": ["search", "outside", "outside2"]}


def states(p, rec):
    return [s["state"] for s in p.get(rec["id"])["slots"]]


def server(test, p):
    async def go():
        app = web.Application()
        pt.routes(app, p, ts.setup(app, SECRET, log=lambda *a: None), worker_token=TOKEN, signin_ready=lambda: True)
        async with TestServer(app, host="127.0.0.1") as s, ClientSession() as http:
            base = str(s.make_url("")).rstrip("/")

            async def call(method, path, user=None, headers=None, data=None):
                h = {**({"Cookie": f"{ts.COOKIE}={ts.make_cookie(SECRET, user['id'], user['login'])}"} if user else {}), **(headers or {})}
                async with http.request(method, base + path, headers=h, data=data) as r:
                    return r.status, await r.json(content_type=None) if r.content_type == "application/json" else None

            async def cancel(rec, user=None, **headers):
                h = {k: v for k, v in {"Origin": ORIGIN, "Content-Type": "application/json", **{k.replace("_", "-"): v for k, v in headers.items()}}.items() if v}
                return await call("POST", f"/playtest/api/p/{rec['id'] if isinstance(rec, dict) else rec}/cancel", user, h, "{}")
            await test(SimpleNamespace(call=call, cancel=cancel))
    run(go())


def test_only_the_requester_and_the_operator_and_only_from_this_site(tmp_path):
    p, _ = make(tmp_path)

    async def test(w):
        rec, _ = await p.create(ADA, "ip", {"map": "7", "games": 2, "visibility": "private"})
        open_, _ = await p.create(ADA, "ip", {"map": "7", "games": 2})
        assert (await w.cancel(rec))[0] == 401
        assert await w.cancel(rec, BOB) == await w.cancel("0123456789", BOB) == (404, {"error": "no such playtest"})     # as if it weren't there
        assert (await w.cancel(open_, BOB))[0] == 403
        # Another site, a subdomain, a plain form, no Origin at all.
        for bad in ({"Origin": "https://evil.example"}, {"Origin": "https://x.battlelab.tv"}, {"Origin": None}, {"Sec_Fetch_Site": "same-site"}, {"Sec_Fetch_Site": "cross-site"}, {"Content_Type": "text/plain"}):
            assert (await w.cancel(rec, ADA, **bad))[0] == 403
        assert (await w.call("GET", f"/playtest/api/p/{open_['id']}/cancel", ADA))[0] == 405
        assert states(p, rec) == states(p, open_) == ["pending"] * 2
        # The page offers it to nobody else.
        page = lambda u, h=None: w.call("GET", f"/playtest/api/p/{open_['id']}.json", u, h)   # noqa: E731
        op = {"Authorization": f"Bearer {TOKEN}"}
        assert (await page(ADA))[1]["can_cancel"] is True
        assert all("can_cancel" not in d for d in [(await page(None))[1], (await page(BOB))[1], (await page(None, op))[1]])
        assert await w.cancel(rec, ADA) == (200, {"ok": True}) and p.get(rec["id"])["status"] == "cancelled"
        assert await w.call("POST", f"/playtest/api/p/{open_['id']}/cancel", None, op) == (200, {"ok": True})
        assert "can_cancel" not in (await page(ADA))[1]
    server(test, p)


def test_twice_or_after_the_end_is_harmless(tmp_path):
    p, _ = make(tmp_path)

    async def test(w):
        rec, _ = await p.create(ADA, "ip", {"map": "7", "games": 2})
        got = await asyncio.gather(*[w.cancel(rec, ADA) for _ in range(5)])
        assert sorted(len(d) for _, d in got) == [1, 2, 2, 2, 2] and {s for s, _ in got} == {200}
        assert await w.cancel(rec, ADA) == (200, {"ok": True, "message": "This playtest was already canceled."})
        assert p.left_today("42") == pt.DAILY       # given back once
        end, _ = await p.create(ADA, "ip", {"map": "7", "games": 2, "visibility": "unlisted"})
        for _ in range(2):
            j = await p.claim("offline")
            assert (await p.result(j["id"], j["n"], game()))[0]
        before = json.dumps(p.get(end["id"]))
        assert await w.cancel(end, ADA) == (200, {"ok": True, "message": "This playtest has already finished."})
        assert json.dumps(p.get(end["id"])) == before and p.left_today("42") == pt.DAILY - 1
        # While one relay takes over from another nothing changes, and it says to try again.
        rec, _ = await p.create(ADA, "ip", {"map": "7", "games": 2})
        p.hold()
        old, pt.HOLD_S = pt.HOLD_S, 0.05
        try:
            assert (await w.cancel(rec, ADA))[0] == 503
        finally:
            pt.HOLD_S = old
        assert p.get(rec["id"])["status"] == "queued"
    server(test, p)


def test_finished_games_stay_and_the_rest_are_never_played_or_recorded(tmp_path):
    p, _ = make(tmp_path)

    async def test(w):
        rec, _ = await p.create(ADA, "ip", {"map": "7", "games": 4, "visibility": "unlisted"})
        done, playing = await p.claim("offline"), await p.claim("offline")
        assert (await p.result(rec["id"], done["n"], game()))[0]
        assert (await p.progress(rec["id"], playing["n"], game(last_day=2)))[0]
        report = json.dumps(p.get(rec["id"])["report"])
        assert await w.cancel(rec, ADA) == (200, {"ok": True})
        after = p.get(rec["id"])
        assert sorted(states(p, rec)) == ["cancelled"] * 3 + ["done"] and json.dumps(after["report"]) == report and after["report"]["games"] == 1
        # The worker plays on: nothing it sends is taken.
        saved = p.store.read(f"playtest/p/{rec['id']}.json")
        assert (await p.progress(rec["id"], playing["n"], game()))[0] is False
        assert (await p.result(rec["id"], playing["n"], game()))[0] is False
        assert await p.fail(rec["id"], playing["n"], "x") is False
        assert await p.job_of(rec["id"], playing["n"]) is None and await p.claim("offline") is None
        # Nor what it left for the next relay during a handover.
        p._keep_result(p._inbox_name(rec["id"], playing["n"]), rec["id"], playing["n"], game(), None, None)
        await p.reopen()
        assert p.store.read(f"playtest/p/{rec['id']}.json") == saved and p.store.list(pt.INBOX) == []
        replay = lambda n: w.call("GET", f"/playtest/api/p/{rec['id']}/game/{n}.json")   # noqa: E731
        assert (await replay(done["n"]))[0] == 200 and await replay(playing["n"]) == (410, {"error": "This game was canceled."})
    server(test, p)


def test_only_started_games_count_toward_the_day(tmp_path):
    async def go():
        p, t = make(tmp_path)
        left = lambda: p.left_today("42")   # noqa: E731

        async def ask(games, start=0, back=False):
            rec, err = await p.create(ADA, "ip", {"map": "7", "games": games, "visibility": "unlisted"})
            assert err is None, err
            for _ in range(start):
                j = await p.claim("offline")
                assert j["id"] == rec["id"]
                if back:
                    await p.fail(j["id"], j["n"], "the worker stopped")
            await p.cancel(rec["id"], requester=True)
            return rec
        await ask(4)
        assert left() == 10
        await ask(8)
        assert left() == 10
        await ask(4, 1)                     # one started: it counts as a set of one
        assert left() == 9
        await ask(8, 3)                     # three of eight: a small set
        assert left() == 8
        await ask(8, 5)                     # five: still a big one
        assert left() == 6
        await ask(4, 1, back=True)          # started, then back in the queue when it was cancelled
        assert left() == 5
        p.limits = None                     # another relay reads the same
        assert left() == 5
        # Yesterday's request gives nothing back today.
        rec, _ = await p.create(ADA, "ip", {"map": "7", "games": 2})
        t[0] += 86400
        today, _ = await p.create(ADA, "ip", {"map": "7", "games": 2})
        await p.cancel(rec["id"], requester=True)
        assert left() == 9
        await p.cancel(today["id"])         # the operator's cancel counts the same
        assert left() == 10
    run(go())


def test_asking_and_cancelling_ends_too(tmp_path):
    async def go():
        p, _ = make(tmp_path)
        n = 0
        while n < 100:
            rec, err = await p.create(ADA, f"ip{n}", {"map": "7", "games": 2})
            if err:
                break
            await p.cancel(rec["id"], requester=True)
            n += 1
        assert n == 2 * pt.DAILY and err[0] == 429
        for n in range(pt.IP_DAILY):        # one address, many accounts
            rec, err = await p.create({"id": f"u{n}", "login": "u"}, "one", {"map": "7", "games": 2})
            assert not err
            await p.cancel(rec["id"], requester=True)
        assert (await p.create({"id": "u", "login": "u"}, "one", {"map": "7", "games": 2}))[1][0] == 429
    run(go())


def test_a_big_runs_credits(tmp_path):
    async def go():
        for requester, balance in ((True, 10), (False, 12)):
            p, _, _ = setup(tmp_path / str(requester))
            p.credits.grant("ada", 12)
            rec, err = await p.create(ADA, "ip", {"map": "7", "games": 20, "visibility": "unlisted"})
            assert err is None and p.credits.balance("ada") == 0
            for k in range(10):
                j = await p.claim("offline")
                if k < 9:
                    assert (await p.result(j["id"], j["n"], game()))[0]
            await p.cancel(rec["id"], requester=requester)
            # 9 played and one being played: the requester pays for 10, 2 of them past the free 8; the operator's cancel for 9.
            assert p.credits.balance("ada") == (10 if requester else 11)
    run(go())


def test_a_bots_places_and_its_day(tmp_path):
    async def go():
        p, _, reg = setup(tmp_path)
        reg.upsert({**ENTRY, "caps": {"at_once": 1, "per_day": 10}})
        name = ENTRY["name"]
        runner = p.runner = pb.HostedRunner(p, reg, "none", 0, None, pb.Tokens(), {}, {}, {}, log=lambda *a: None)
        asked, answer = asyncio.Event(), asyncio.Event()

        async def ask(entry, body, **kw):
            asked.set()
            await answer.wait()
            return None, "no answer in time"
        runner.ask = ask
        first, err = await p.create(ADA, "ip", {"map": "7", "games": 4, "bots": ["flakbot", name]})
        assert err is None, err
        second, _ = await p.create(BOB, "ip", {"map": "7", "games": 2, "bots": ["flakbot", name]})
        j = await p.claim("offline", **VM)
        assert j["id"] == first["id"] and p.playing(name) == 1 and await p.claim("offline", **VM) is None
        turn = asyncio.ensure_future(p.outside_act(j["id"], j["n"], {"state": {"gameState": {"day": 3}}}))
        await asked.wait()
        await p.cancel(first["id"], requester=True)
        assert p.playing(name) == 0 and (await p.claim("offline", **VM))["id"] == second["id"]     # its place is free
        answer.set()
        assert (await turn)[0] is None and p.strikes_of(first["id"]) == []       # not its strike
        assert (await p.outside_act(j["id"], j["n"], {"state": {}})) == (None, "no such game")
        assert (await p.result(j["id"], j["n"], game()))[0] is False
        assert reg.used_today(name) == 2 and reg.doc["played"].get(name, 0) == 0   # started: the cancelled one and Bob's
    run(go())


def test_the_streams_game_and_a_cloud_run_task(tmp_path):
    async def go():
        p, _ = make(tmp_path)
        rec, _ = await p.create(ADA, "ip", {"map": "7", "games": 2})
        assert (await p.claim("stream", 9001))["n"] == 0
        await p.cancel(rec["id"], requester=True)
        assert p.get(rec["id"])["feature"]["state"] == "offline" and (await p.result(rec["id"], 0, game()))[0] is False
        p.backend = "cloudrun"
        rec, _ = await p.create(ADA, "ip", {"map": "7", "games": 2, "visibility": "unlisted"})
        started = []

        async def run_job(pid, ns):
            started.append((pid, ns))
            await p.cancel(pid, requester=True)         # as its tasks start
        c = pt.CloudRunner(p, run_job, log=lambda *a: None)
        await c.tick()
        assert started == [(rec["id"], [0, 1])] and c.in_flight() == 0
        assert [await p.job_of(rec["id"], n) for n in (0, 1)] == [None, None]     # a task that asks now plays nothing
        await c.tick()
        assert len(started) == 1
    run(go())


@pytest.mark.skipif(ba.pytestmark.args[0], reason="needs awbw-replay with --legal (libaw) and libaw's data")
def test_a_game_the_relay_plays_stops_and_a_bot_api_seat_is_aborted(tmp_path, monkeypatch):
    async def test(w):
        task = await w.start()
        for _ in range(200):
            if any(g["phase"] == "PLAYING" for g in (await w.bot.ok("GET", "/games"))["games"]):
                break
            await asyncio.sleep(0.05)
        (g,), proc = (await w.bot.ok("GET", "/games"))["games"], next(iter(w.runner.games.values())).proc
        assert w.p.playing("caller") == 1 and w.runner.running("caller") == 1 and proc.returncode is None
        await w.p.cancel(w.pid, requester=True)
        assert all(s.over["reason"] == "ABORTED" and s.over["winner"] is None for s in w.api.seats.values())
        await asyncio.wait_for(task, 1.5)       # at once, not at play()'s next look
        assert proc.returncode is not None and w.p.playing("caller") == 0 and w.runner.running("caller") == 0
        o = await w.bot.ok("GET", f"/games/{g['gameId']}/observation")
        assert o["phase"] == "GAME_OVER" and o["endReason"] == "ABORTED"
        assert w.p.strikes_of(w.pid) == [] and w.reg.doc["played"].get("caller", 0) == 0
        assert [s["state"] for s in w.p.get(w.pid)["slots"]] == ["cancelled"] * 2 and await w.runner.tick() == []
    ba.world(test, tmp_path, monkeypatch)
