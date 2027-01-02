"""Ranked signup (server/signup.py): what may be pasted, who sees what, the runner's side, limits, and how an entered bot reaches the league."""
import asyncio, json, re

import pytest

from test_my_bots import ADMIN, ORIGIN, world
from test_submitted_bots import ME, act, ask, seen
import league as G
import playtest as P
import signup as S

KEY, LOADER = "league-key", S.LOADERS[0]
OPERATOR = "arena-workload@our-arena-1.iam.gserviceaccount.com"
hx = lambda c: "sha256:" + c * 64
paste = lambda *both: "\n".join(map(json.dumps, both))


def blocks(name="my-bot", n=1, c="a", project="ann-bots-1", loader=LOADER, **more):
    at = f"{name}-v{n}"
    return ({"name": name, "version": n, "verified": {"sealed": True, "commitment": hx(c), "ciphertext": hx({"a": "1", "b": "2", "c": "3"}.get(c, "4")), "loader": loader, "since": "2026-12-28"}},
            {"name": name, "version": n, "launch": {"bundle": f"gs://{project}-{at}/bundle", "kms_key": f"projects/{project}/locations/us-central1/keyRings/sealed/cryptoKeys/{at}",
                                                    "wip": f"//iam.googleapis.com/projects/123456789/locations/global/workloadIdentityPools/{at}/providers/{at}"}})


def ranked(test, tmp_path, on="1", league="trial", **config):
    async def go(w):
        w.p.opened.set()
        w.g = G.League(w.p, clock=w.bots.clock, log=w.logs.append, on=league)
        w.s = S.Signup(w.p.store, w.bots, w.g, clock=w.bots.clock, log=w.logs.append, on=on, operators=[ME])
        w.g.signup = w.runner.api.signup = w.s
        w.runner.api.league = w.g
        await w.s.configure({"operator": OPERATOR, **config})

        async def enter(uid="71", name="my-bot", raw=None, **more):
            s, d, _ = await w.do(uid, "enter", name, blocks=raw or paste(*blocks(**{"name": name, **more})))
            return s, d.get("error") or next(x for x in d["bots"] if x["name"] == name)["ranked"]

        async def told(e, status, **more):
            return (await w.s.entered({"id": e["id"], "attempt": e["attempt"], "status": status, **({"commitment": e["verified"]["commitment"]} if status == "entered" else {}), **more}))[0]

        async def passes(**more):
            s, d = await enter(**more)
            assert s == 200, d
            e = await w.s.entry()
            assert await told(e, "entered", launches=1, seconds=600) == 200
            return e
        w.enter, w.told, w.passes = enter, told, passes
        w.ranked = lambda uid="71", name="my-bot": _ranked(w, uid, name)
        await test(w)
    world(go, tmp_path)


async def _ranked(w, uid, name):
    return next(x for x in (await w.mine(uid))["bots"] if x["name"] == name)["ranked"]


def test_the_whole_way(tmp_path):
    async def test(w):
        await w.do("71", "add", login="ann")
        assert (await w.mine("71"))["signup"] == {"operator": OPERATOR, "per_day": 3} and (await w.call("GET", "/playtest/api/my-bots"))[1]["signup"] is None
        assert (await w.enter())[1]["next"]["state"] == "received" and not w.g.entrants()
        e = await w.s.entry()
        a, b = blocks()
        assert (e["bot"], e["version"], e["verified"], e["launch"], e["attempt"]) == ("my-bot", 1, a["verified"], b["launch"], 1) and e["owner"].startswith("u-") and "71" != e["owner"] and "ann" not in json.dumps(e["owner"])
        assert (await w.ranked())["next"]["state"] == "checking" and await w.s.entry() is None and w.s.keep() == [hx("a")]
        assert await w.told(e, "testing") == 200 and (await w.ranked())["next"]["state"] == "testing"
        assert (await w.enter(n=2, c="b"))[0] == 409      # one test at a time
        for _ in range(2):      # said twice, paid once
            assert await w.told(e, "entered", launches=1, seconds=3600) == 200
        assert w.g.spent()["usd"] == pytest.approx(.12) and w.g.spent()["launches"] == 1
        r = await w.ranked()
        assert r["in"]["version"] == 1 and not r["next"]
        x = w.g.entrants()["my-bot"]
        assert (x["author"], x["kind"], x["version"], x["commitment"]) == ("ann", "sealed", 1, hx("a"))
        page = w.g.page("my-bot")
        assert page["sealed"]["ciphertext"] == hx("1") and "ann-bots-1" not in json.dumps([page, w.g.public()])
        # Turned off for the bot API, or with a new key: a sealed bot plays on, and can be entered.
        await w.do("71", "off")
        await w.do("71", "rotate")
        assert w.g.entrants()["my-bot"]["version"] == 1 and "off" not in w.g.entrants()["my-bot"]
        assert (await w.enter(n=2, c="c"))[0] == 200 and (await w.s.entry())["version"] == 2
        await w.told({"id": "2", "attempt": 1}, "failed", code="slow")
        # Paused, renamed, back.
        await w.do("71", "pause")
        assert w.g.entrants()["my-bot"]["off"]
        await w.do("71", "resume")
        assert "off" not in w.g.entrants()["my-bot"]
        await w.bots.rename("my-bot", "Other-Name", None, account={"id": "71", "login": "ann"})
        assert w.g.entrants()["my-bot"]["title"] == "Other-Name" and (await w.ranked(name="Other-Name"))["id"] == "my-bot"
        # The old version plays until the new one is in.
        assert (await w.do("71", "enter", "Other-Name", blocks=paste(*blocks(n=2, c="b"))))[0] == 200
        assert w.g.entrants()["my-bot"]["version"] == 1 and len(w.s.keep()) == 2
        await w.told(await w.s.entry(), "entered")
        assert w.g.entrants()["my-bot"]["version"] == 2 and w.s.keep() == [hx("b")]
        await w.do("71", "withdraw", "Other-Name")
        assert not w.g.entrants() and not w.s.keep()
        assert "ann-bots-1" not in " ".join(w.logs) and hx("a") not in " ".join(w.logs)
        w.s.doc = {}
        w.s.load()
        assert w.s.doc["bots"]["my-bot"]["top"] == 2
    ranked(test, tmp_path)


def test_only_what_the_kit_prints(tmp_path):
    a, b = blocks()
    good = lambda p, q, **k: S.sealed_blocks(paste(p, q), "my-bot", 1798545600, **k)
    assert good(a, b) == good(b, a) == (1, a["verified"], b["launch"])
    whole = "Project {ann-bots-1}? [y/N] y\nPublic:\n" + json.dumps(a, indent=2) + "\nPrivate:\n" + json.dumps(b, indent=2) + "\nDone.\n"
    assert S.sealed_blocks(whole, "my-bot", 1798545600)[0] == S.sealed_blocks(whole * 2, "my-bot", 1798545600)[0] == 1
    V, X = a["verified"], b["launch"]
    bad = [({**a, "version": v}, {**b, "version": v}) for v in (0, True, 1.0, "1", 10**9)] + [({**a, "x": 1}, b), (a, {**b, "x": 1}), (a, {**b, "version": 2}), (a, {**b, "version": True}), (a, {**b, "name": "other"}), ([], b), ({}, {})]
    bad += [({**a, "verified": {**V, k: v}}, b) for k, v in (("sealed", 1), ("commitment", "a" * 64), ("commitment", hx("A")), ("commitment", hx("a") + "\n"), ("ciphertext", None), ("loader", hx("c")), ("since", "2027-01-05"), ("since", "yesterday"), ("since", "2026-13-01"), ("more", 1))]
    bad += [(a, {**b, "launch": {**X, k: v}}) for k, v in (("bundle", "gs://ann-bots-1-my-bot-v1/other"), ("bundle", "gs://ann-bots-1-my-bot-v2/bundle"), ("bundle", X["bundle"] + "\n"), ("bundle", "gs://$(id)-my-bot-v1/bundle"), ("bundle", 5),
        ("kms_key", X["kms_key"].replace("ann-bots-1", "bob-bots-1")), ("kms_key", X["kms_key"] + "/x"), ("wip", X["wip"].replace("123456789", "x")), ("wip", X["wip"] + "\n"), ("more", "x"))]
    for p, q in bad:
        with pytest.raises(S.Refusal) as e:
            good(p, q)
        assert "$(" not in str(e.value) and "bob" not in str(e.value)
    for text in ("", "{", "null", "x" * 9999, json.dumps(a), json.dumps(b), paste(a, b)[:-1], paste(a, b)[1:], paste(a, b, blocks(n=2)[0]), paste(a, b).replace('"version": 1,', '"version": 1, "version": 1,'), '{"verified":' * 500, None, 5):
        with pytest.raises(S.Refusal):
            S.sealed_blocks(text, "my-bot", 1798545600)
    ours = blocks(project="our-arena-1")
    with pytest.raises(S.Refusal):
        good(*ours, ours="our-arena-1")
    assert good(*ours, ours="our-arena-1", allow=[hx("a")])[0] == 1
    # A later version of ours may keep an earlier one's key, bucket and pool, all three of the same version. Nobody else's may.
    def kept(project, n=2, k=1, **other):
        (p, _), (_, q) = blocks(n=n, project=project), blocks(n=k, project=project)
        return p, {**q, "version": n, "launch": {**q["launch"], **other}}
    assert good(*kept("our-arena-1"), ours="our-arena-1", allow=[hx("a")])[0] == 2
    wip = blocks(n=2, project="our-arena-1")[1]["launch"]["wip"]
    for p, q, allow in ((*kept("our-arena-1"), []), (*kept("our-arena-1", 1, 2), [hx("a")]), (*kept("our-arena-1", wip=wip), [hx("a")]), (*kept("ann-bots-1"), [hx("a")])):
        with pytest.raises(S.Refusal):
            good(p, q, ours="our-arena-1", allow=allow)


def test_what_an_owner_may_not_enter(tmp_path):
    async def test(w):
        for uid, name in (("71", "my-bot"), ("71", "second"), ("72", "theirs"), ("73", "greedy-2"), ("74", "x" * 25)):
            await w.do(uid, "add", name)
        assert (await w.do("72", "enter", "my-bot", blocks="{}"))[0] == 404
        await w.passes()
        why = lambda got: (got[0], got[1][:22])
        assert (await w.enter())[1] == "Version 1 is already in."
        assert (await w.enter(c="b"))[0] == 409                                     # another bot under the same number
        assert (await w.enter("72", "theirs"))[1].startswith("Another bot has used")       # the same commitment
        a, b = blocks("theirs", c="b")
        c = blocks("theirs", c="b")[0]
        c["verified"]["ciphertext"] = hx("1")
        assert (await w.enter("72", "theirs", raw=paste(c, b)))[0] == 409
        w.g.doc["config"]["entrants"] = [{"id": "greedy-2", "commitment": None}, {"id": "z", "commitment": "c" * 64}]
        assert "another bot called" in (await w.enter("73", "greedy-2"))[1]
        assert (await w.enter("72", "theirs", c="c"))[0] == 409
        assert (await w.enter("74", "x" * 25))[0] == 409
        await w.do("71", "hide", "second")
        assert "hidden" in (await w.enter("71", "second", c="b"))[1]
        # A hidden bot, or a blocked account's, isn't in the league.
        await w.do("71", "hide")
        assert "my-bot" not in w.g.entrants()
        await w.do("71", "show")
        assert "my-bot" in w.g.entrants()
        await w.bots.block(True, "boss", uid="71")
        assert "my-bot" not in w.g.entrants() and w.s.public("my-bot") is None and (await w.enter(n=2, c="b"))[0] in (403, 409)
    ranked(test, tmp_path)


def test_every_approved_loader_will_do():
    assert len(S.LOADERS) == len(set(S.LOADERS)) == 3
    for x in S.LOADERS:
        assert S.sealed_blocks(paste(*blocks(loader=x)), "my-bot", 1798761600)[1]["loader"] == x


def test_a_loader_change_is_the_same_version(tmp_path, monkeypatch):
    async def test(w):
        await w.do("71", "add")
        await w.passes()
        assert (await w.enter(loader=hx("d")))[0] == 400
        monkeypatch.setattr(S.sealed_blocks, "__defaults__", ((LOADER, hx("d")), None, ()))
        await w.passes(loader=hx("d"))
        assert w.g.entrants()["my-bot"]["version"] == 1 and w.s.public("my-bot")["loader"] == hx("d")
    ranked(test, tmp_path)


def test_failures_and_silence(tmp_path):
    async def test(w):
        await w.do("71", "add")
        await w.enter()
        e = await w.s.entry()
        assert await w.told(e, "failed", code="nonsense") == 400 and await w.told(e, "entered", commitment=hx("b")) == 400 and await w.told({**e, "id": "99"}, "testing") == 409
        assert await w.told(e, "failed", code="slow", reason="<b>90 s</b>", seconds=60) == 200
        n = (await w.ranked())["next"]
        assert n["state"] == "failed" and n["reason"] == S.CODES["slow"] and n["launch"] is None and not w.s.keep()
        assert await w.told(e, "entered") == 409
        # Our fault: once more, then it failed, and neither counts against the owner.
        await w.enter()
        e = await w.s.entry()
        for _ in range(2):
            assert await w.told(e, "retry") == 200
        e = await w.s.entry()
        assert e["attempt"] == 2
        w.late[0] += S.SILENT_S + 1      # the runner died
        assert await w.s.entry() is None
        assert "on our side" in (await w.ranked())["next"]["reason"] and w.s.doc["tests"]["owners"]["71"] == 1
        assert w.g.spent()["usd"] == pytest.approx(.12 * 3 + .12 / 60, abs=1e-5)
    ranked(test, tmp_path)


def test_limits(tmp_path):
    async def test(w):
        for uid, name in (("71", "my-bot"), ("71", "second"), ("72", "theirs")):
            await w.do(uid, "add", name)
        await w.enter()
        await w.enter("71", "second", c="b")
        await w.enter("72", "theirs", c="c")
        assert w.s.tests_left() == 3
        one, two = await w.s.entry(), await w.s.entry()
        assert (one["bot"], two["bot"]) == ("my-bot", "theirs") and one["owner"] != two["owner"] and await w.s.entry() is None       # one at a time per owner
        await w.told(one, "failed", code="start")
        await w.told(two, "failed", code="start")
        assert (await w.s.entry())["bot"] == "second"
        await w.told({"id": "2", "attempt": 1}, "failed", code="start")
        s, why = await w.enter()
        assert s == 429 and "2 tests a day" in why
        assert (await w.enter("72", "theirs", c="c"))[0] == 200 and await w.s.entry() is None and (await w.ranked("72", "theirs"))["waits"] == {"why": "tests", "ahead": 0, "from": P.today(w.g.clock() + 86400)}     # 3 a day in all
        assert w.s.tests_left() == 0
        w.late[0] += 86400
        assert w.s.tests_left() == 3
        assert (await w.s.entry())["bot"] == "theirs"
        await w.enter()
        w.g.doc["config"]["usd_month"] = 0
        assert await w.s.entry() is None and (await w.ranked())["waits"] == {"why": "budget", "ahead": 0, "from": None}
        for _ in range(S.ASKED):
            await w.enter(raw="{}")
        assert (await w.enter())[1].startswith("Too many tries")
    ranked(test, tmp_path, per_owner=2, per_day=3)


def test_why_a_test_waits_and_until_when(tmp_path):
    async def test(w):
        g, day = w.g, lambda n: P.today(w.g.clock() + n * 86400)
        while P.today(g.clock())[8:] != "02":        # most of a month is left
            w.late[0] += 86400
        for uid, name, c in (("71", "one", "a"), ("72", "two", "b"), ("73", "three", "c")):
            await w.do(uid, "add", name)
            await w.enter(uid, name, c=c)
            w.late[0] += 1
        assert (await w.ranked("71", "one"))["waits"] is None
        assert (await w.ranked("72", "two"))["waits"] == {"why": "line", "ahead": 1, "from": day(0)}
        assert (await w.ranked("73", "three"))["waits"] == {"why": "tests", "ahead": 2, "from": day(1)}       # 2 a day, and both go to those ahead
        # A test starts only if the day's share holds even if its two machines last as long as they can.
        top, share = 2 * g.usd(G.SEAT_MAX_S), g.share()
        g.doc["spent"]["usd"] = share - top + 0.01
        assert await w.s.entry() is None and (await w.ranked("71", "one"))["waits"] == {"why": "budget", "ahead": 0, "from": day(1)}
        g.doc["spent"]["usd"] = share - top
        assert (await w.s.entry())["bot"] == "one" and g.under_way() == 2
        assert await w.s.entry() is None        # there is room again if the one under way takes less than its longest
        assert (await w.ranked("72", "two"))["waits"] == {"why": "line", "ahead": 1, "from": day(0)}
        # So much is spent that the days' shares have to grow first.
        left = round(g.config["usd_month"] / g.share())
        g.doc["spent"]["usd"] = g.config["usd_month"] - (left - 3) * top
        got, n = (await w.ranked("72", "two"))["waits"], g.test_from()
        assert left > 4 and n == 3 and g.share(n) >= top - 1e-9 > g.share(n - 1) and got == {"why": "budget", "ahead": 0, "from": day(n)}
        g.doc["spent"].update(usd=0.0, launches=g.config["launches_day"])
        assert (await w.ranked("72", "two"))["waits"] == {"why": "budget", "ahead": 0, "from": day(1)}
    ranked(test, tmp_path, per_owner=2, per_day=2)


def test_games_leave_the_next_test_its_longest(tmp_path):
    async def test(w):
        g, seat = w.g, w.g.usd(G.SEAT_MAX_S)
        g.doc["seat_s"] = [60] * 40
        g.spent()["usd"] = g.share() - 2 * seat         # only what a test may take is left
        assert not g.room(1) and g.room(0)
        await w.do("71", "add", "my-bot")
        await w.enter()
        assert (await w.s.entry())["bot"] == "my-bot"
        g.doc["spent"]["usd"] = g.share() - 4 * seat
        assert not g.room(1)                            # that test's machines, and the next test's
        w.s.doc["tests"]["all"] = w.s.config["per_day"]
        g.config["launches_day"] = 3                    # and it may still start two of these
        assert g.room(1) and not g.room(2)
        g.config["launches_day"] = 200
        assert g.room(2) and not g.room(3)              # it was the day's last
    ranked(test, tmp_path)


def test_a_restart_keeps_the_games_that_wait(tmp_path, monkeypatch):
    """The bots' records are read on first use. Until then every bot that is in looks gone, and the league must not act on that."""
    async def test(w):
        await w.do("71", "add")
        await w.passes()
        g, job = w.g, {"state": "waiting", "attempt": 1, "since": 0, "season": G.L.month(w.g.clock()), "who": ["my-bot", "my-bot"], "id": 7, "seats": [{"kind": "sealed"}, {"kind": "open"}]}
        g.doc["config"]["on"] = False
        g.doc["queue"]["7"] = job
        b = w.bots
        def restart():
            b.doc, b.bots, b.read_at, b.loaded = {"bots": {}}, {}, None, False
        restart()
        assert "my-bot" not in g.entrants()
        read = b._read
        def broken():
            raise OSError("no")
        monkeypatch.setattr(b, "_read", broken)
        await g.tick()
        assert "7" in g.doc["queue"] and await g.claim(2) is None        # the store can't be read: nothing is decided
        monkeypatch.setattr(b, "_read", read)
        restart()
        await g.tick()
        assert "7" in g.doc["queue"] and "my-bot" in g.entrants()
        await w.do("71", "withdraw")
        await g.tick()
        assert "7" not in g.doc["queue"]        # really gone: dropped, as before
    ranked(test, tmp_path)


def test_a_test_is_paid_for_though_its_bot_was_withdrawn_meanwhile(tmp_path):
    async def test(w):
        await w.do("71", "add", login="ann")
        await w.enter()
        e = await w.s.entry()
        await w.told(e, "testing")
        await w.do("71", "withdraw")
        for _ in range(2):      # said twice, paid once
            assert await w.told(e, "entered", launches=1, seconds=3600) == 409
        assert w.g.spent()["usd"] == pytest.approx(.12) and w.g.spent()["launches"] == 1 and not w.g.entrants()
    ranked(test, tmp_path)


def test_a_withdrawn_version_is_still_told(tmp_path):
    async def test(w):
        await w.do("71", "add")
        assert (await w.ranked())["withdrawn"] is None
        await w.enter()
        await w.do("71", "withdraw")
        assert (await w.ranked())["withdrawn"] is None          # it never was in: the same version may come again
        await w.passes()
        assert (await w.ranked())["withdrawn"] is None
        await w.do("71", "withdraw")
        assert (await w.ranked())["withdrawn"] == 1 and (await w.enter())[0] == 409
        assert (await w.enter(n=2, c="b"))[1]["withdrawn"] is None
    ranked(test, tmp_path, per_owner=50, per_day=50)


def test_off_and_trial(tmp_path):
    async def off(w):
        await w.do("71", "add")
        assert (await w.mine("71"))["signup"] is None and (await w.enter())[0] == 409 and await w.s.entry() is None
        assert (await w.do("71", "pause"))[0] == 409
    ranked(off, tmp_path / "off", on="0")

    async def trial(w):
        for uid in ("71", "72", ME):
            await w.do(uid, "add", f"bot-{uid}")
        assert [bool((await w.mine(u))["signup"]) for u in ("71", "72", ME)] == [True, False, True]
        assert (await w.enter("72", "bot-72"))[0] == 409 and (await w.enter("71", "bot-71"))[0] == 200
        w.s.on = False      # turned off: a bot that is in stays, and its owner can still take it out
        assert (await w.do("71", "withdraw", "bot-71"))[0] == 200
    ranked(trial, tmp_path / "trial", on="trial", testers=["71"])

    async def no_league(w):
        assert not w.s.on
    ranked(no_league, tmp_path / "none", league="0")


def test_the_runner_and_the_operator(tmp_path, monkeypatch):
    monkeypatch.setenv("OPERATOR_TWITCH_IDS", ME)

    async def test(w):
        from aiohttp import web
        from aiohttp.test_utils import TestClient, TestServer
        app = web.Application()
        S.routes(app, w.s, worker_token=ADMIN, token=KEY)
        await w.do("71", "add")
        await w.enter()
        async with TestClient(TestServer(app)) as c:
            async def post(path, body, key):
                async with c.post(path, json=body, headers={"Authorization": f"Bearer {key}"}) as r:
                    return r.status, await r.json()
            for key in ("", "x", ADMIN):
                assert (await post("/league/work/entry", {}, key))[0] == 401
            for key in ("", "x", KEY):
                assert (await post("/playtest/admin/ranked", {"per_day": 1}, key))[0] == 401
            s, d = await post("/league/work/entry", {}, KEY)
            assert s == 200 and d["entry"]["bot"] == "my-bot" and d["keep"] == [hx("a")]
            for body, code in (([], 400), ({"id": "1", "attempt": 1, "status": "won"}, 400), ({"id": "1", "attempt": 2, "status": "testing"}, 409), ({"id": "1", "attempt": 1, "status": "entered", "commitment": hx("a"), "code": None, "reason": None, "launches": 1, "seconds": 600.5}, 200)):
                assert (await post("/league/work/entered", body, KEY))[0] == code, body
            for bad in ({"operator": "ann@example.com"}, {"testers": ["ann"]}, {"per_day": True}, {"per_day": 51}, {"allow": ["x"]}, {"held": 1}, []):
                assert (await post("/playtest/admin/ranked", bad, ADMIN))[0] == 400, bad
            s, d = await post("/playtest/admin/ranked", {"per_day": 4}, ADMIN)
            assert s == 200 and d["config"]["per_day"] == 4 and d["bots"][0]["plays"] and "launch" not in json.dumps(d) and "ann-bots" not in json.dumps(d)
            # The operator enters only the operator's own bots.
            both = paste(*blocks("house-bot", c="b", project="our-arena-1"))
            go = {"do": "enter", "name": "house-bot", "blocks": both, "about": {"note": "Our port of a bot.", "source": "https://github.com/x/y/tree/abc"}}
            assert (await post("/playtest/admin/ranked", {**go, "name": "my-bot"}, ADMIN))[0] == 404
            await w.admin(do="add", name="house-bot", owner="Battle Lab", hidden=True)       # not in the playtest form's list
            assert (await post("/playtest/admin/ranked", go, ADMIN))[0] == 400
            await post("/playtest/admin/ranked", {"allow": [hx("b")]}, ADMIN)
            assert (await post("/playtest/admin/ranked", {**go, "about": {"title": "x"}}, ADMIN))[0] == 400
            s, d = await post("/playtest/admin/ranked", go, ADMIN)
            assert s == 200, d
            await w.told(await w.s.entry(), "entered")
            # Its next version under the same key. The runner keeps the one before, in case it goes back.
            await post("/playtest/admin/ranked", {"allow": [hx("b"), hx("d")]}, ADMIN)
            (p, _), (_, q) = blocks("house-bot", 2, "d", project="our-arena-1"), blocks("house-bot", project="our-arena-1")
            s, d = await post("/playtest/admin/ranked", {**go, "blocks": paste(p, {**q, "version": 2})}, ADMIN)
            assert s == 200, d
            await w.told(await w.s.entry(), "entered")
            assert w.g.entrants()["house-bot"]["version"] == 2 and w.s.keep() == [hx("a"), hx("b"), hx("d")]
            assert w.g.entrants()["house-bot"]["house"] and "house" not in w.g.entrants()["my-bot"]
            assert w.g.entrants()["house-bot"]["note"] == "Our port of a bot." and w.g.page("house-bot")["source"].endswith("abc")
        # The operator's page shows the private block and can block.
        r = (await seen(w))["my-bot"]
        assert r["ranked"]["plays"] and r["ranked"]["in"]["launch"]["bundle"].startswith("gs://ann-bots-1")
        assert (await act(w, "71", "rank-block", r["id"]))[0] == 404
        s, d = await act(w, ME, "rank-block", r["id"])
        assert s == 200 and next(b for b in d["bots"] if b["name"] == "my-bot")["ranked"]["blocked"] and "my-bot" not in w.g.entrants()
        assert (await w.enter(n=2, c="c"))[0] == 403 and (await w.ranked())["blocked"]
        await act(w, ME, "rank-unblock", r["id"])
        assert "my-bot" in w.g.entrants()
        # Held: ready, and nowhere to be seen.
        await w.s.hold("my-bot", True, "op")
        assert [e["id"] for e in w.s.entrants(held=True)] == ["my-bot"] and w.g.held().keys() == {"my-bot"} and w.s.keep()
        assert "my-bot" not in w.g.entrants() and w.s.public("my-bot") is None and not w.g.page("my-bot")
        await w.s.hold("my-bot", False, "op")
        assert "my-bot" in w.g.entrants() and not w.g.held()
        for name in ("my-bot", "other"):        # it isn't held, or isn't there
            with pytest.raises(ValueError):
                await w.s.hold(name, False, "op")
    ranked(test, tmp_path)


def test_a_held_bot_and_its_switch(tmp_path, monkeypatch):
    monkeypatch.setenv("OPERATOR_TWITCH_IDS", ME)
    monkeypatch.setattr(S, "NEVER_ARENA", re.compile("only-"))

    async def test(w):
        from aiohttp import web
        from aiohttp.test_utils import TestClient, TestServer
        app = web.Application()
        S.routes(app, w.s, worker_token=ADMIN, token=KEY)
        G.routes(app, w.g, worker_token=ADMIN, token=KEY)
        for name in ("secret-kettle", "only-kettle"):
            await w.admin(do="add", name=name, owner="Someone Private", hidden=True)
        async with TestClient(TestServer(app)) as c:
            async def post(path, body, key=ADMIN):
                async with c.post(path, json=body, headers={"Authorization": f"Bearer {key}"}) as r:
                    return r.status, await r.json()

            async def public():
                out = []
                for path in ("/league/api/league.json", "/league/api/bot/secret-kettle.json", "/league/api/bot/only-kettle.json"):
                    async with c.get(path) as r:
                        out.append(await r.text())
                return "".join(out).lower() + json.dumps([w.reg.public(), await w.mine("71"), await w.mine(None)]).lower()
            enter = lambda name, n=1, c="a", **more: post("/playtest/admin/ranked", {"do": "enter", "name": name, "blocks": paste(*blocks(name, n, c)), **more})
            # A reserved name: held, by the operator, or not at all.
            assert (await enter("only-kettle"))[0] == 409 and (await enter("only-kettle", held=False))[0] == 409 and (await enter("only-kettle", held="yes"))[0] == 409
            assert (await enter("only-kettle", held=True, ask="Someone Private"))[0] == 200
            await w.told(await w.s.entry(), "entered")
            assert (await enter("secret-kettle", c="b", held=True))[0] == 200
            assert (await act(w, ME, "league-on", w.bots.named("secret-kettle")["id"]))[0] == 400       # not tested yet
            await w.told(await w.s.entry(), "entered")
            assert not w.g.entrants() and set(w.g.held()) == {"secret-kettle", "only-kettle"} and "kettle" not in await public() and "someone private" not in await public()
            # No token lets it in: not the config, not the entry's routes, not the runner's.
            for path, body in (("/playtest/admin/ranked", {"held": False}), ("/playtest/admin/ranked", {"do": "league-on", "name": "secret-kettle"}), ("/playtest/admin/ranked", {"do": "resume", "name": "secret-kettle"}), ("/league/admin", {"held": []})):
                await post(path, body)
            assert not w.g.entrants()
            key = w.bots.named("secret-kettle")["id"]
            for uid, headers in ((None, {"Authorization": f"Bearer {ADMIN}"}), ("71", {})):
                assert (await act(w, uid, "league-on", key, **headers))[0] == 404
            # Nor another site's page, with the operator signed in.
            for bad in ({"Origin": "https://evil.example"}, {"Origin": "null"}, {"Origin": ""}, {"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site"}, {"Content-Type": "text/plain"}, {"Content-Type": "application/x-www-form-urlencoded"}):
                for do in ("league-on", "league-off"):
                    assert (await act(w, ME, do, key, **bad))[0] == 403
            assert not w.g.entrants() and (await seen(w))["only-kettle"]["ranked"]["ask"] == "Someone Private"
            # The switch, there and back. Shown with a stand-in, never the real one.
            assert (await act(w, ME, "league-on", key))[0] == 200
            assert set(w.g.entrants()) == {"secret-kettle"} and "only-kettle" not in await public()
            assert (await act(w, ME, "league-off", key))[0] == 200 and not w.g.entrants()
            # Withdrawn, it starts held again.
            other = w.bots.named("only-kettle")
            await act(w, ME, "league-on", other["id"])
            assert set(w.g.entrants()) == {"only-kettle"}
            await post("/playtest/admin/ranked", {"do": "withdraw", "name": "only-kettle"})
            assert (await enter("only-kettle", 2, "c"))[0] == 409 and (await enter("only-kettle", 2, "c", held=True))[0] == 200
            await w.told(await w.s.entry(), "entered")
            assert not w.g.entrants()
        # Nor through an ordinary bot that is renamed, or an author's.
        await w.do("71", "add")
        await w.passes(c="d")
        assert "my-bot" in w.g.entrants()
        w.bots.bots[w.bots.named("my-bot")["id"]].update(name="only-x", label=None)
        assert "my-bot" not in w.g.entrants()
        assert (await w.do("71", "enter", "only-x", blocks=paste(*blocks(n=2, c="b"))))[0] in (404, 409)
    ranked(test, tmp_path, league="1", per_owner=50, per_day=50)


def test_an_entry_with_its_own_name(tmp_path, monkeypatch):
    """A league entry can have its own name, title and author, apart from its record's."""
    monkeypatch.setenv("OPERATOR_TWITCH_IDS", ME)

    async def test(w):
        from aiohttp import web
        from aiohttp.test_utils import TestClient, TestServer
        app = web.Application()
        S.routes(app, w.s, worker_token=ADMIN, token=KEY)
        G.routes(app, w.g, worker_token=ADMIN, token=KEY)
        await w.admin(do="add", name="stand-by", owner="Battle Lab", hidden=True)
        was, name = {"id": "tin-kettle", "title": "Tin_Kettle", "author": "Someone Private"}, "tin-kettle"
        async with TestClient(TestServer(app)) as c:
            async def enter(n=1, x="a", as_=was, **more):
                async with c.post("/playtest/admin/ranked", json={"do": "enter", "name": "stand-by", "as": as_, "blocks": paste(*blocks(name, n, x)), **more}, headers={"Authorization": f"Bearer {ADMIN}"}) as r:
                    return r.status

            async def public():
                out = []
                for path in ("/league/api/league.json", f"/league/api/bot/{name}.json", "/league/api/bot/stand-by.json"):
                    async with c.get(path) as r:
                        out.append(await r.text())
                return ("".join(out) + json.dumps([w.reg.public(), await w.mine("71"), await w.mine(None)])).lower()
            hints = lambda text: [x for x in ("kettle", "stand-by", "someone private") if x in text]
            assert await enter() == 400 and await enter(held=False) == 400 and not w.s.doc["bots"]
            for bad in ({**was, "id": "Tin"}, {**was, "title": ""}, {**was, "author": 1}, {**was, "x": "y"}, {"id": name}, []):
                assert await enter(held=True, as_=bad) == 400
            assert await enter(held=True, ask="Someone Private") == 200 and w.s.doc["bots"][name]["held"] and not hints(await public())
            e = await w.s.entry()
            assert e["bot"] == name and not hints(await public()) and await w.told(e, "entered") == 200
            assert not w.g.entrants() and set(w.g.held()) == {name} and not hints(await public())
            row = (await seen(w))["stand-by"]["ranked"]
            assert (row["title"], row["owner"], row["held"]) == ("Tin_Kettle", "Someone Private", True)
            # The next version, held too; never in by this route.
            assert await enter(2, "b", as_=None) == 200 and await w.told(await w.s.entry(), "entered") == 200 and not w.g.entrants()
            assert await enter(3, "c", as_={**was, "id": "other"}, held=True) == 409
            # Only the signed-in operator's switch shows it, with its author.
            key = w.bots.named("stand-by")["id"]
            assert (await act(w, "71", "league-on", key))[0] == 404 and not w.g.entrants()
            assert (await act(w, ME, "league-on", key))[0] == 200
            x = w.g.entrants()[name]
            assert (x["title"], x["author"], x["house"]) == ("Tin_Kettle", "Someone Private", True)
            gh = "https://github.com/example/stand-by"
            w.bots.named("stand-by").update(source=gh, repo={"link": gh, "ok": True, "at": 0})
            assert w.g.entrants()[name]["repo"] is True and not hints(json.dumps([{k: v for k, v in r.items() if k not in ("id", "name", "author", "entry", "page")} for r in w.g.public()["rows"]]).lower())       # the record's link isn't told
            assert (await act(w, ME, "league-off", key))[0] == 200 and not w.g.entrants() and not hints(await public())
    ranked(test, tmp_path, league="1", per_owner=50, per_day=50)


def test_an_author_gets_what_an_operator_gets(tmp_path):
    """Once signup is open to all: the same answers, and so the same page (web/bots.js draws nothing else), at every step."""
    async def test(w):
        seen_, whose = {}, {"71": ("my-bot", "a", "b"), ME: ("our-bot", "d", "e")}
        assert not {"71"} & w.s.operators and ME in w.s.operators
        for uid, (name, c, c2) in whose.items():
            got = seen_[uid] = []

            of = str.maketrans("abde", "1267")

            def plain(d):
                t = json.dumps(d, sort_keys=True)
                for a, b in ((name, "BOT"), (hx(c), "C1"), (hx(c2), "C2"), (hx(c.translate(of)), "E1"), (hx(c2.translate(of)), "E2"), (f"login-{uid}", "WHO")):
                    t = t.replace(a, b)
                return t

            async def step(what, do=None, **more):
                if do:
                    s, d, _ = await w.do(uid, do, name, **more)
                    got.append((what, s, d.get("error")))
                m = await w.mine(uid)
                x = next((x for x in m["bots"] if x["name"] == name), {})
                got.append((what, plain(m["signup"]), plain(x.get("ranked")), x.get("hidden"), x.get("held")))
            mark = lambda n, k: [{**b, "verified": {**b["verified"], "ciphertext": hx(k.translate(of))}} if "verified" in b else b for b in blocks(name, n, k)]
            good, two = paste(*mark(1, c)), paste(*mark(2, c2))
            await step("made", "add", login=f"login-{uid}")
            await step("one block", "enter", blocks=json.dumps(mark(1, c)[0]))
            await step("pasted", "enter", blocks=good)
            e = await w.s.entry()
            await step("checking")
            await w.told(e, "testing")
            await step("testing")
            await step("too early", "enter", blocks=two)
            await w.told(e, "failed", code="slow")
            await step("failed")
            await step("again", "enter", blocks=good)
            await w.told(await w.s.entry(), "entered")
            await step("in")
            for do in ("pause", "resume", "withdraw"):
                await step(do, do)
            await step("the same version", "enter", blocks=good)
            await step("a new one", "enter", blocks=two)
            await step("out", "withdraw")
            assert (await w.do(uid, "pause", "our-bot" if uid == "71" else "my-bot"))[0] == 404     # nobody's but one's own
        assert seen_["71"] == seen_[ME] and [x[1] for x in seen_["71"] if len(x) == 3] == [200, 400, 200, 409, 200, 200, 200, 200, 409, 200, 200]
    ranked(test, tmp_path, league="1", per_day=20)


def test_an_entry_whose_offer_was_lost_is_offered_again(tmp_path):
    async def test(w):
        await w.do("71", "add")
        await w.enter()
        e = await w.s.entry()
        assert await w.s.entry() is None
        for _ in range(2):
            w.late[0] += S.UNHEARD_S
            assert await w.s.entry() == e and await w.s.entry() is None
        assert w.s.doc["tests"]["all"] == w.s.doc["tests"]["owners"]["71"] == 1       # one test
        assert await w.told(e, "testing") == 200
        w.late[0] += S.UNHEARD_S
        assert await w.s.entry() is None        # it has it
        assert await w.told(e, "entered") == 200
    ranked(test, tmp_path)


def test_one_bot_of_an_account_in_the_league(tmp_path):
    async def test(w):
        for name in ("my-bot", "second"):
            await w.do("71", "add", name)
        await w.passes()
        await w.passes(name="second", c="b")
        assert w.g.entrants()["my-bot"]["off"] and "off" not in w.g.entrants()["second"]
        await w.do("71", "resume", "my-bot")
        assert "off" not in w.g.entrants()["my-bot"] and w.g.entrants()["second"]["off"]
        # A new version of the one that's paused leaves the other playing.
        await w.passes(name="second", n=2, c="c")
        assert "off" not in w.g.entrants()["my-bot"] and w.g.entrants()["second"]["off"]
        await w.s.configure({"exempt": ["second"]})
        await w.do("71", "resume", "second")
        assert not [x for x in w.g.entrants().values() if x.get("off")]
        # What a bot had before stays its own, also once it's out.
        await w.do("71", "withdraw", "second")
        await w.do("72", "add", "theirs")
        assert (await w.enter("72", "theirs", c="b")) == (409, "Another bot has used that commitment or file. Run `seal` on your own bot.")
    ranked(test, tmp_path)


def test_an_account_has_its_part_of_the_money(tmp_path):
    async def test(w):
        for uid, login in (("71", "ann"), ("72", "bob")):
            await w.do(uid, "add", login=login, name=f"{login}-bot")
        g = w.g
        await w.passes(name="ann-bot")
        assert g.spent()["accounts"] == g.spent()["today"] == {"71": pytest.approx(.02)} and g.over("71") is None and g.over(None) is None
        g.bill("71", 8 * 3600)
        assert g.over("71") is None
        g.bill("71", 3600)
        assert g.over("71") == "day" and not g.ready("ann-bot", g.entrants()["ann-bot"]) and (await w.ranked(name="ann-bot"))["idle"]["why"] == "share"
        # Its tests wait too, and others' don't.
        assert (await w.enter(name="ann-bot", n=2, c="b"))[0] == 200 and await w.s.entry() is None
        assert (await w.ranked(name="ann-bot"))["waits"]["why"] == "share"
        await w.enter("72", "bob-bot", c="c")
        assert (await w.s.entry())["bot"] == "bob-bot"
        w.late[0] += 86400
        assert g.over("71") is None and g.spent()["accounts"]["71"] > 1
        g.bill("71", 60 * 3600)
        w.late[0] += 86400
        assert g.over("71") == "month"
        g.doc["spent"]["month"] = "2020-01"
        assert g.over("71") is None and "accounts" not in g.spent()
    ranked(test, tmp_path)


def test_a_bot_that_will_be_sealed_has_no_key_until_its_author_asks(tmp_path):
    async def test(w):
        s, d, _ = await w.do("71", "add", login="ann", private=True)
        b = d["bots"][0]
        assert s == 200 and "key" not in d and b["key"] is None and b["private"] is True and b["enabled"] and b["ranked"]["in"] is None
        await w.passes()
        assert "my-bot" in w.g.entrants() and (await w.ranked())["in"]["version"] == 1
        s, d, _ = await w.do("71", "rotate")
        assert s == 200 and d["key"] and "private" not in d["bots"][0] and "my-bot" in w.g.entrants()
        w.s.on = False
        assert (await w.do("72", "add", login="bob", name="bob-bot", private=True))[0] == 409 and not (await w.mine("72"))["bots"]
    ranked(test, tmp_path)
