"""LEAGUE=games (server/league.py, server/league_live.py): before the league opens everyone sees the games between its listed bots, and no sign of any other."""
import gzip, hashlib, json, re
from urllib.parse import unquote

import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from test_bot_api import ADMIN
from test_league import KEY, entrant
from test_signup import OPERATOR, blocks, paste
from test_practice import ACCOUNT, pytestmark, rated  # noqa: F401
import app as appmod
import ladder as L
import league as G
import league_live
import playtest as PT
import practice as PR
import profiles
import signup as S

SECRET = ("kettle", "someone private", "teapot", "rehears", "stand-in", "stand in")      # parts of the made-up names below
KETTLE = {"id": "secret-kettle", "title": "Secret Kettle", "author": "Someone Private"}       # its names in the league; its record has another


def turn(day=3):
    return {"format": "libaw-storyboard", "version": 1, "day": day, "turn": day, "player": 1, "countries": {"1": "os", "2": "bm"}, "steps": [], "secret": "teapot", "names": {"1": "teapot", "2": "x"}, "game": 7000000441,
            "start": {"day": day, "width": 2, "height": 2, "terrain": [1, 1, 34, 1], "buildings": [[0, 1, {"owner": 1}]], "units": {}, "weather_seed": 7000000441}}


def site(test, tmp_path, monkeypatch, on="games", more=(), rate=True):
    """The League page's routes and the league's, with our bots in the list of ratings. more: other entrants that the operator configured."""
    async def go(w):
        variants = [x.removeprefix(L.OURS) for x in w.P.ours()]
        ours = [entrant(PR.LEAGUE_ID.get(v, v), "sealed" if v == "search" else "open", house=True, title=w.P.name(L.OURS + v), author="Battle Lab") for v in variants]
        g = w.g = G.League(w.p, clock=w.P.clock, log=w.logs.append, on=on)
        g.load()
        g.doc["config"].update(pool=w.P.config["pool"] if "pool" in w.P.config else L.CONFIG["pool"], entrants=G.clean_entrants([*ours, *more]), per_day=40, launches_day=400)
        g.signup = w.api.signup = w.signup = S.Signup(w.p.store, w.p.runner.api_bots, g, clock=w.P.clock, log=w.logs.append, on="1", operators=[])
        await w.signup.configure({"operator": OPERATOR})

        async def holds(owner="Stand In Owner"):
            """A held bot of the operator's, ready for the switch, whose record is hidden and has another name."""
            rec, _ = await w.change("add", "stand-in", "operator", owner=owner, hidden=True)
            await w.signup.submit(rec, paste(*blocks("secret-kettle", c="c")), "operator", held=True, ask="Someone Private", as_=KETTLE)
            e = await w.signup.entry()
            assert (await w.signup.entered({"id": e["id"], "attempt": e["attempt"], "status": "entered", "commitment": e["verified"]["commitment"]}))[0]
            assert set(g.held()) == {"secret-kettle"}
        w.holds, w.switch = holds, lambda on: w.signup.hold("secret-kettle", not on, "operator")
        w.api.league = g
        if not rate:
            w.P.public_on = False
        w.ours = {e["id"] for e in ours}
        w.live = league_live.Live(w.p, g, w.P, appmod.LIBAW_WEB, clock=w.P.clock)
        app = web.Application(client_max_size=1 << 20)
        G.routes(app, g, worker_token=ADMIN, token=KEY)
        league_live.routes(app, w.live, worker_token=ADMIN, session=lambda r: None)
        async with TestClient(TestServer(app)) as c:
            async def call(method, path, body=None, key=None, data=None):
                r = await c.request(method, path, json=body, data=data, headers={"Authorization": f"Bearer {key}"} if key else {})
                return r.status, r.headers, await r.read()

            async def feed():
                w.late[0] += league_live.FRESH_S
                s, _, b = await call("GET", "/league/api/live.json")
                return json.loads(b) if s == 200 else s

            async def job():
                return json.loads((await call("POST", "/league/work/claim", {"sealed": 2}, KEY))[2])["job"]

            async def end(j, winner=1, status="played"):
                q = f"?id={j['id']}&attempt={j['attempt']}&name="
                for name in ("replay", "record"):
                    data = json.dumps({"format": "libaw-game", "turns": [turn(1), turn(3)], "meta": {"game": 7000000441, "season": "teapot"}}).encode()
                    assert (await call("POST", f"/league/work/file{q}{name}.json", data=data, key=KEY))[0] == 200
                seats = {k: {"verified": True, "commitment": x["commitment"], "seconds": 660} for k, x in j["seats"].items() if x["kind"] == "sealed"}
                s, _, b = await call("POST", "/league/work/result", {"id": j["id"], "attempt": j["attempt"], "status": status, "winner": winner, "day": 12, "seats": seats}, KEY)
                assert s == 200, b

            async def progress(j):
                return (await call("POST", f"/league/work/progress?id={j['id']}&attempt={j['attempt']}", data=json.dumps({"turns": [turn(1), turn(3)]}).encode(), key=KEY))[0]
            w.call, w.feed, w.job, w.end, w.progress = call, feed, job, end, progress
            await test(w)
    rated(go, tmp_path, monkeypatch)


def clean(text):
    return not any(x in text.lower() for x in SECRET)


def replay(x):
    return re.fullmatch(r"/replay\?game=(%2Fleague%2Fapi%2Fwatch%2F[0-9a-f]{20}%2Freplay\.json)&kind=arena", x["href"]).group(1).replace("%2F", "/")


async def places(w):
    """What stays closed: the league's own pages and files."""
    out = {}
    ids = [*range(1, 12), G.REHEARSAL, G.REHEARSAL + 1]
    for p in ("league", "bot/search-ai", "bot/greedy", "bot/secret-kettle", f"season/{w.g.doc['season']}", *(f"game/{i}-1/{f}" for i in ids for f in ("replay", "record"))):
        out[p] = (await w.call("GET", f"/league/api/{p}.json"))[0]
    return {p for p, s in out.items() if s != 404}


def test_a_game_of_two_listed_bots_from_waiting_to_its_result(tmp_path, monkeypatch):
    async def test(w):
        await w.g.tick()
        d = await w.feed()
        assert d["next"] and not d["playing"] and not d["games"] and d["season"] is None and d["leagues"] == d["closed"] == d["seasons"] == [] and all(r["league"] is None for r in d["rows"])
        j = await w.job()
        assert j["trial"] is False
        d = await w.feed()
        assert d["playing"][0]["href"] is None and d["playing"][0]["day"] is None
        assert await w.progress(j) == 200
        g = (await w.feed())["playing"][0]
        s, h, b = await w.call("GET", replay(g))
        live = json.loads(b)
        assert s == 200 and h["Cache-Control"] == "no-store" and live["meta"]["live"] and clean(b.decode()) and "7000000441" not in b.decode()
        await w.end(j, winner=2)
        d = await w.feed()
        r = d["games"][0]
        assert not d["playing"] and r["winner"] == 2 and r["key"] == g["key"] and replay(r) == replay(g) and not {"id", "attempt", "round"} & set(r)
        s, h, b = await w.call("GET", replay(r))
        doc = json.loads(b)
        assert s == 200 and h["Cache-Control"] == "no-store" and doc["meta"]["over"] and len(doc["turns"]) == 2 and clean(b.decode()) and "7000000441" not in b.decode()
        assert set(doc["turns"][0]) <= {*G.TURN_KEYS, "names"} and [p["name"] for p in doc["meta"]["players"]] == [x["name"] for x in r["seats"]] == list(doc["turns"][0]["names"].values())
        assert not await places(w)
        assert w.g.health() and w.g.counts and not w.g.public_on
    site(test, tmp_path, monkeypatch)


def test_the_commitment_to_a_games_luck_is_there_from_the_start(tmp_path, monkeypatch):
    async def test(w):
        w.g.config["dice_from"] = 1
        await w.g.tick()
        said = {x["key"]: x["secret_sha256"] for x in (await w.feed())["next"]}
        j = await w.job()
        assert said and hashlib.sha256(bytes.fromhex(j["secret"])).hexdigest() in said.values() and len(set(said.values())) == len(said)
        assert await w.progress(j) == 200
        d = await w.feed()
        g = d["playing"][0]
        assert said[g["key"]] == g["secret_sha256"] and j["secret"] not in json.dumps(d)
        assert j["secret"].encode() not in (await w.call("GET", replay(g)))[2]
        await w.end(j, winner=2)
        d = await w.feed()
        assert d["games"][0]["secret_sha256"] == g["secret_sha256"] and j["secret"] not in json.dumps(d)
    site(test, tmp_path, monkeypatch)


def test_no_sign_of_an_entrant_that_isnt_listed(tmp_path, monkeypatch):
    """One the operator configured, one of a tester that chose our name, and one that is held: no name, count, gap or other answer."""
    more = [entrant("teapot-bot", "open", author="Someone Private"), entrant("greedy-two", "open", title="Greedy", author="Battle Lab")]

    async def test(w):
        seen = []
        for _ in range(4):
            await w.g.tick()
            assert all(x in w.ours or x == L.ANCHOR for g in w.g.doc["queue"].values() for x in g["who"])        # they aren't drawn with ours, nor with each other
            while j := await w.job():
                assert await w.progress(j) == 200
                seen.append(json.dumps(await w.feed()))
                await w.end(j)
            w.late[0] += 3600
        assert w.g.doc["games"] and w.g.waits() == ["greedy-two", "teapot-bot"]
        # A game with one of them, however it came to be there: waiting, played, over.
        g = next(iter(w.g.doc["games"]))
        put = {"id": 900, "attempt": 1, "who": ["teapot-bot", L.ANCHOR], "state": "waiting", "map": {"id": 7, "v": None, "name": "Teapot Field"}, "seats": [{"co": "Andy", "kind": "open"}] * 2, "since": int(w.P.clock()), "season": w.g.doc["season"], "at": 0, "round": 1}
        base = await w.feed()
        for state in ("waiting", "claimed"):
            w.g.doc["queue"]["900"] = {**put, "state": state}
            w.p.store.write_bytes(f"{w.g.dir}/g/900-1/live.json", gzip.compress(b"{}"))
            d = await w.feed()
            assert {**d, "at": 0} == {**base, "at": 0}
            if state == "claimed":
                assert await w.progress({"id": 900, "attempt": 1}) == 409
            assert (await w.call("GET", f"/league/api/watch/{w.g.code(900, 1)}/replay.json"))[0] == 404
        del w.g.doc["queue"]["900"]
        w.g.doc["games"] = [{**g, "id": 901, "map": "Teapot Field", "seats": [{**g["seats"][0], "who": "teapot-bot"}, g["seats"][1]]}, *w.g.doc["games"]]
        w.p.store.write_bytes(f"{w.g.dir}/g/901-1/replay.json", b"{}")
        d = await w.feed()
        assert clean(json.dumps(d)) and clean("".join(seen)) and len(d["games"]) >= len(base["games"]) - 1
        # Every code that isn't a game to be seen is the same answer.
        answers = {(s, b, h["Cache-Control"]) for s, h, b in [await w.call("GET", f"/league/api/watch/{c}/replay.json") for c in (w.g.code(900, 1), w.g.code(901, 1), w.g.code(2, 7), w.g.code(G.REHEARSAL, 1), "0" * 20, "1-1", "x")]}
        assert len(answers) == 1 and next(iter(answers))[0] == 404 and next(iter(answers))[2] == "no-store"
        assert not await places(w)
        names = [r["name"] for r in d["rows"]]
        assert names.count("Greedy") == 1
    site(test, tmp_path, monkeypatch, more=more)


def test_only_a_game_that_counted_is_a_result(tmp_path, monkeypatch):
    async def test(w):
        await w.g.tick()
        j = await w.job()
        assert await w.progress(j) == 200
        url = replay((await w.feed())["playing"][0])
        await w.end(j, None, "void")
        d = await w.feed()
        s, _, b = await w.call("GET", url)
        assert not d["games"] and not d["playing"] and (s, b) == (await w.call("GET", "/league/api/watch/" + "0" * 20 + "/replay.json"))[::2]
    site(test, tmp_path, monkeypatch)


def test_the_operators_switch_lists_a_held_bot(tmp_path, monkeypatch):
    async def test(w):
        async def play(n=3):
            said = []
            for _ in range(n):
                await w.g.tick()
                while j := await w.job():
                    shown = await w.progress(j)
                    said.append((j, shown, json.dumps(await w.feed())))
                    await w.end(j)
                w.late[0] += 3600
            return said
        await w.holds()
        before = await play()
        w.g.doc["queue"].clear()
        await w.g.rehearse("secret-kettle")
        rehearsed = await play(1)
        mine = [x for x in rehearsed if x[0]["id"] >= G.REHEARSAL]
        assert mine and all(shown == 409 for _, shown, _ in mine) and all(clean(t) for *_, t in [*before, *rehearsed])
        text = json.dumps(w.P.ratings()) + json.dumps(await w.feed())
        assert clean(text) and not await places(w) and w.g.waits() == [] and "secret-kettle" not in w.g.doc["bots"]
        # One switch.
        await w.switch(True)
        await w.g.tick()
        d = await w.feed()
        row = next(r for r in d["rows"] if r["name"] == "Secret Kettle")
        assert row["kind"] == "sealed" and row["page"] == "/bots/secret-kettle" and row["league"] is None and row["games"] == 0 and w.g.waits() == []
        after = await play(6)       # a pair a tick, and the others are being placed too
        assert any("Secret Kettle" in [s["name"] for s in g["seats"]] for *_, t in after for g in json.loads(t)["playing"])
        its = [(j, shown) for j, shown, _ in after if "secret-kettle" in [x["bot"] for x in j["seats"].values()]]
        assert its and all(shown == 200 for _, shown in its)
        d = await w.feed()
        row = next(r for r in d["rows"] if r["name"] == "Secret Kettle")
        assert row["games"] == len(its)
        text = (json.dumps([d, w.P.ratings()]) + after[-1][2]).lower()
        assert "stand" not in text and "owner" not in text and row["author"] == "Someone Private" and all(x["page"] == "/bots/secret-kettle" for g in d["games"] for x in g["seats"] if x["name"] == "Secret Kettle")
        g = next(g for g in d["games"] if "Secret Kettle" in [s["name"] for s in g["seats"]])
        assert (await w.call("GET", replay(g)))[0] == 200 and not await places(w)
        # And back.
        await w.switch(False)
        w.late[0] += 60
        await w.g.tick()
        assert clean(json.dumps(await w.feed())) and clean(json.dumps(w.P.ratings())) and (await w.call("GET", replay(g)))[0] == 404
    site(test, tmp_path, monkeypatch)


def test_a_bot_that_its_author_entered_is_rated_before_the_league_opens(tmp_path, monkeypatch):
    """The list and the results have it, without a place in a league; and nothing of a held bot."""
    async def test(w):
        await w.holds()
        rec, _ = await w.change("add", "My-Tank", None, account=ACCOUNT)
        await w.signup.submit(rec, paste(*blocks("my-tank", c="b")))
        assert "my-tank" not in w.g.listed()        # not before its test
        e = await w.signup.entry()
        assert (await w.signup.entered({"id": e["id"], "attempt": e["attempt"], "status": "entered", "commitment": e["verified"]["commitment"]}))[0] == 200
        assert "my-tank" in w.g.listed() and "secret-kettle" not in w.g.listed() and w.g.waits() == []
        row = lambda d: [r for r in d["rows"] if r["name"] == "My-Tank"]
        assert row(await w.feed())[0]["games"] == 0 and w.signup.mine(rec)["idle"] is None
        for _ in range(6):
            await w.g.tick()
            while j := await w.job():
                await w.progress(j)
                assert clean(json.dumps(await w.feed()))
                await w.end(j)
            w.late[0] += 3600
        d = await w.feed()
        r, = row(d)
        assert r["kind"] == "sealed" and r["page"] == "/bots/My-Tank" and r["league"] is None and r["rating"] and r["author"] == ACCOUNT["login"] and "hosted" in r["badges"]
        its = [g for g in d["games"] if "My-Tank" in [s["name"] for s in g["seats"]]]
        assert its and (await w.call("GET", replay(its[0])))[0] == 200 and not await places(w)
        # Hidden by its author: no more of it.
        await w.change("hide", "My-Tank", None, account=ACCOUNT)
        assert not row(await w.feed()) and not row(w.P.ratings()) and (await w.call("GET", replay(its[0])))[0] == 404 and "my-tank" not in w.g.listed()
    site(test, tmp_path, monkeypatch)


def test_no_sealed_game_begins_before_a_test_that_waits(tmp_path, monkeypatch):
    async def test(w):
        rec, _ = await w.change("add", "My-Tank", None, account=ACCOUNT)
        await w.signup.submit(rec, paste(*blocks("my-tank", c="b")))
        kinds = []
        for _ in range(4):
            await w.g.tick()
            while j := await w.job():
                kinds += [x["kind"] for x in j["seats"].values()]
                await w.end(j)
            w.late[0] += 60
        assert kinds and "sealed" not in kinds and w.signup.next_up()
        w.late[0] += 1800
        assert not w.signup.next_up()
        for _ in range(4):
            await w.g.tick()
            while j := await w.job():
                kinds += [x["kind"] for x in j["seats"].values()]
                await w.end(j)
            w.late[0] += 60
        assert "sealed" in kinds
    site(test, tmp_path, monkeypatch)


def test_back_to_ready_hides_the_games_and_changes_nothing(tmp_path, monkeypatch):
    async def test(w):
        await w.g.tick()
        while j := await w.job():
            await w.end(j)
        d = await w.feed()
        loaded = []
        for on in ("games", "ready"):
            g = G.League(w.p, clock=w.P.clock, log=w.logs.append, on=on)
            g.load()
            loaded.append(json.dumps(g.doc))
        url, had, rows = replay(d["games"][0]), loaded[0], w.P.ratings()
        assert loaded[1] == had and g.doc["games"] == w.g.doc["games"]
        g.signup, w.api.league, was = w.signup, g, w.g
        w.live = league_live.Live(w.p, g, w.P, appmod.LIBAW_WEB, clock=w.P.clock)
        d = w.live.doc()
        assert d["games"] == d["playing"] == d["next"] == [] and g.watch(url.split("/")[4]) is None and json.dumps(g.doc) == had and w.P.ratings() == rows
        assert was.watch(url.split("/")[4])
    site(test, tmp_path, monkeypatch)


def test_nothing_while_the_ratings_arent_public(tmp_path, monkeypatch):
    async def test(w):
        await w.g.tick()
        assert w.g.listed() == frozenset() and await w.feed() == 404 and not await places(w)
    site(test, tmp_path, monkeypatch, rate=False)


def test_ready_shows_no_game(tmp_path, monkeypatch):
    async def test(w):
        await w.g.tick()
        j = await w.job()
        assert await w.progress(j) == 409
        await w.end(j)
        d = await w.feed()
        assert d["games"] == d["playing"] == d["next"] == [] and "codes" not in w.g.doc and w.g.code(j["id"], 1) is None
    site(test, tmp_path, monkeypatch, on="ready")


def test_our_bots_are_committed_with_their_id_and_have_the_operators_pictures(tmp_path, monkeypatch):
    async def test(w):
        pages = profiles.Profiles(w.p, w.reg, w.P, w.g, w.signup, clock=w.P.clock)
        w.live.picture = pages.picture
        w.p.change_bots(w.p.records.plan({"greedy": {"picture": {"kind": "co", "name": "Andy"}}, "search": {"picture": {"kind": "unit", "name": "Anti-Air", "army": "os"}}}))
        rows = {r["name"]: r for r in (await w.feed())["rows"]}
        assert all(r["badges"][:2] == ["hosted", "committed"] for r in rows.values()) and rows["Greedy"]["badges"] == ["hosted", "committed", "open", "web"]
        assert rows["Greedy"]["picture"]["label"] == "Andy" and rows["FlakBot"]["picture"]["label"] == "Orange Star Anti-Air" and rows["Counterpoint"]["picture"] is None
        for name in rows:
            d = pages.page(name.lower().replace(" ", "-"))
            assert d["badges"] == rows[name]["badges"] and d["commitment"]["value"].startswith("sha256:") and d["picture"] == rows[name]["picture"] and d["author"] == rows[name]["author"] and not any(x["kind"] == "league" for x in d["parts"])
        # Without the league's games there is no entry that says so.
        w.g.counts = False
        assert not any("committed" in r["badges"] for r in w.P.ratings()["rows"])
    site(test, tmp_path, monkeypatch)


def test_one_of_ours_has_its_ranked_games_on_its_page(tmp_path, monkeypatch):
    """Those that the feed showed, and only those: none from before it did, none with a bot that isn't listed (now or then), and no page for an entry that isn't."""
    more = [entrant("teapot-bot", "open", author="Someone Private")]

    async def test(w):
        pages = profiles.Profiles(w.p, w.reg, w.P, w.g, w.signup, clock=w.P.clock)
        league = lambda: next((x for x in pages.page("greedy")["parts"] if x["kind"] == "league"), None)

        async def play(a, b):
            """Two games. Says whether everyone could see each."""
            maps, all_ = w.g._maps(), w.g.entrants()
            w.g.doc.update(season=L.month(w.P.clock()))
            w.g._queue(w.g._two(a, b, maps, all_))
            while j := await w.job():
                await w.end(j)
            w.late[0] += 3600
            return [g["public"] for g in w.g.doc["games"][:2]]
        await w.g.tick()
        w.g.doc["queue"].clear()
        w.g.config["on"] = True
        monkeypatch.setattr(w.g, "_pair", lambda *a, **k: None)
        ours = next(x for x in sorted(w.ours) if x != "greedy" and w.g.entrants()[x]["kind"] == "open")
        listed, w.g.listed = w.g.listed, frozenset
        assert await play(L.ANCHOR, ours) == [False, False] and league() is None        # before the feed
        w.g.listed = listed
        assert await play(L.ANCHOR, "teapot-bot") == [False, False] and league() is None and pages.page("teapot-bot") is None
        ratings = w.P.ratings()
        league()
        assert w.P.ratings() == ratings
        assert await play(L.ANCHOR, ours) == [True, True]
        source, was = pages.page(ours)["source"], pages.page(ours)["badges"]
        w.g.entrants()[ours]["source"] = "https://example.com/teapot"
        assert pages.page(ours)["source"] == source and pages.page(ours)["badges"] == was and clean(json.dumps(pages.page(ours)))
        x, d, feed = league(), pages.page("greedy"), await w.feed()
        assert len(x["recent"]) == 2 == x["record"]["all"]["won"] + x["record"]["all"]["lost"] and {g["replay"] for g in x["recent"]} <= {unquote(re.search("game=([^&]+)", g["href"]).group(1)) for g in feed["games"]}
        assert d["rating"]["league"] is None and not d.get("past") and d.get("outlook") is None and d["rating"]["rating"] == next(r["rating"] for r in feed["rows"] if r["name"] == "Greedy") and clean(json.dumps(d))
        # One that the operator let in, and then held again.
        await w.holds()
        await w.switch(True)
        assert await play(L.ANCHOR, "secret-kettle") == [True, True]
        assert len(league()["recent"]) == 4 and league()["recent"][0]["them"]["page"] == "/bots/secret-kettle" and "stand" not in json.dumps(pages.page("greedy")).lower()
        await w.switch(False)
        pages.passed = (None, {}, {})
        assert len(league()["recent"]) == 2 and clean(json.dumps(pages.page("greedy")))
    site(test, tmp_path, monkeypatch, more=more)


def test_twitch_chat_is_no_bot(tmp_path, monkeypatch):
    """The side that chat_plays.py makes has no page, and is in no list: not the playtest form's, the registered bots', the ratings' or the league's. Nobody can turn it on."""
    async def test(w):
        C = PT.CHAT
        pages, label = profiles.Profiles(w.p, w.reg, w.P, w.g, w.signup, clock=w.P.clock), PT.HOUSE_BOTS[C]["label"]
        for name in (C, label, L.OURS + C):
            assert all(pages.find(name, None, op) is None and pages.page(name, None, op) is None and pages.picture(name) is None for op in (False, True))
        assert C not in pages.house and not any(h["name"] == label or h["variant"] == C for h in pages.house.values())
        assert C not in PT.HOME_BOTS + PT.OPEN_BOTS and not any(f["variant"] == C for f in PT.FLAKBOTS.values())
        form = PT.house_bots(plays=PT.HOUSE_BOTS, home=PT.HOME_BOTS)
        assert form and not any(C == b["id"] or b["label"] == label for b in form)
        assert not any(label.lower() in (b["name"].lower(), str(b.get("label")).lower()) for b in w.reg.public())
        with pytest.raises(ValueError):
            w.p.set_home({C: True})
        assert not w.p.offers(C)
        await w.g.tick()
        feed = await w.feed()
        assert feed["rows"] and not any(r["name"] == label for r in feed["rows"])
        assert L.OURS + C not in w.P.ours() and C not in w.g.entrants() and not any(e["id"] == C for e in w.g.config["entrants"])
    site(test, tmp_path, monkeypatch)


@pytest.mark.parametrize("owner", ["Stand In Owner", S.HOUSE])
def test_an_entry_that_the_operator_lets_in_has_a_page(tmp_path, monkeypatch, owner):
    """A public page under the entry's own name and author, whatever that name is. Not a word of its record there, nor of how it runs, and no page while it is held."""
    for m in (S, profiles, league_live):
        monkeypatch.setattr(m, "NEVER_ARENA", re.compile("kettle", re.I))
    inside = ("stand-in", "stand in", "gs://", "bundle", "ann-bots-1", "projects/", "keyrings", "cryptokeys", "kms", "iam.googleapis", "workloadidentity", "123456789", "wip", "launch", OPERATOR.lower(), OPERATOR.split("@")[1].split(".")[0].lower())

    async def test(w):
        pages = profiles.Profiles(w.p, w.p.runner.api_bots.reg, w.P, w.g, w.signup, clock=w.P.clock)
        w.live.picture = pages.picture
        app = web.Application()
        profiles.routes(app, pages, worker_token=ADMIN, session=lambda r: None)
        async with TestClient(TestServer(app)) as c:
            async def page(name, key=None):
                async with c.get(f"/playtest/api/profile/{name}.json", headers={"Authorization": f"Bearer {key}"} if key else {}) as r:
                    return r.status, await r.text()
            nobody = (404, '{"error": "no such bot"}')

            async def gone():
                for name in ("secret-kettle", "Secret-Kettle", "stand-in"):
                    assert await page(name) == nobody, name
                assert pages.picture("secret-kettle") is None and clean(json.dumps([await w.feed(), pages.page("greedy"), w.P.ratings()]))
            await w.holds(owner)
            await w.change("profile", "stand-in", "operator", profile={"picture": {"kind": "co", "name": "Sami"}, "description": "Boils water."})
            await gone()
            await w.switch(True)
            s, text = await page("Secret-Kettle")
            d = json.loads(text)
            assert s == 200 and (d["name"], d["author"], d["about"], d["picture"]["label"]) == ("Secret Kettle", "Someone Private", "Boils water.", "Sami") and not d["hidden"] and not d["mine"] and d["source"] is None
            # It plays: its rating, games and versions are there, and the others' pages lead to it.
            games = 0
            for _ in range(60):
                await w.g.tick()
                while j := await w.job():
                    mine = [k for k, x in j["seats"].items() if x["bot"] == "secret-kettle"]
                    games += bool(mine)
                    await w.end(j, winner=int(mine[0]) if mine else 1)
                if games >= 6:
                    break
                w.late[0] += 3600
            assert games >= 6
            s, text = await page("secret-kettle")
            d = json.loads(text)
            (part,) = d["parts"]
            assert s == 200 and part["kind"] == "league" and part["record"]["all"]["won"] == games and len(part["recent"]) == games and d["rating"]["rating"] and d["rating"]["league"] is None and d["verified"] == {"kind": "sealed"}
            assert d["badges"] == ["hosted", "committed"] and len(d["versions"]) == 1 and d["sealed"]["commitment"] and part["recent"][0]["me"]["page"] == "/bots/secret-kettle" and part["recent"][0]["replay"]
            feed = await w.feed()
            row = next(r for r in feed["rows"] if r["name"] == "Secret Kettle")
            assert row["page"] == "/bots/secret-kettle" and row["picture"]["label"] == "Sami" and row["rating"] == d["rating"]["rating"]
            them = part["recent"][0]["them"]["page"].rsplit("/", 1)[1]
            assert "/bots/secret-kettle" in json.dumps(pages.page(them)["parts"]) or not pages.page(them)["parts"]
            everything = (text + (await page("secret-kettle", ADMIN))[1] + json.dumps([feed, pages.page(them), w.P.ratings()])).lower()
            everything = re.sub(r"data:image/png;base64,[a-z0-9+/=]+", "", everything)      # a picture could spell anything
            assert not [x for x in inside if x in everything]
            assert await page("stand-in") == nobody
            # Held again: nothing, its games with the others included.
            await w.switch(False)
            pages.passed = (None, {}, {})
            await gone()
    site(test, tmp_path, monkeypatch)


def test_every_bot_plays_one_rated_game_at_a_time(tmp_path, monkeypatch):
    """An author's and one the operator let in, here and at home. Its pair's second game is next until the first is over, however long that takes."""
    async def test(w):
        await w.holds(S.HOUSE)       # the operator's own record, but not one of the league's own bots
        await w.switch(True)
        rec, _ = await w.change("add", "My-Tank", None, account=ACCOUNT)
        await w.signup.submit(rec, paste(*blocks("my-tank", c="b")))
        e = await w.signup.entry()
        assert (await w.signup.entered({"id": e["id"], "attempt": e["attempt"], "status": "entered", "commitment": e["verified"]["commitment"]}))[0] == 200
        w.g.config["dice_from"], all_, maps, first = 1, w.g.entrants(), w.g._maps(), {}
        assert all_["secret-kettle"]["house"]
        w.g.doc.update(season=L.month(w.P.clock()), codes="00" * 16)
        for who in ("secret-kettle", "my-tank"):
            w.g._queue(w.g._two(who, L.ANCHOR, maps, all_))
            first[who] = w.g.doc["serial"] - 1
        ids = list(first.values())
        sworn = {n: (w.g.doc["queue"][str(n + 1)]["round"], w.g.doc["queue"][str(n + 1)]["secret"]) for n in ids}
        jobs = [await w.job(), await w.job()]
        assert [j["id"] for j in jobs] == ids and await w.job() is None        # one of each, side by side
        for j in jobs:
            assert await w.progress(j) == 200
        d = await w.feed()
        names = lambda games: sorted(x["name"] for g in games for x in g["seats"] if x["name"] in ("Secret Kettle", "My-Tank"))
        assert names(d["playing"]) == names(d["next"]) == ["My-Tank", "Secret Kettle"] and all(g["href"] for g in d["playing"])
        # An hour later it still waits, with the luck it was made with: nothing drops it or runs out.
        w.late[0] += 3500
        w.g.config["on"] = False
        await w.g.tick()
        w.g.config["on"] = True
        assert await w.job() is None and all(w.g.doc["queue"][str(n + 1)]["state"] == "waiting" for n in ids)
        await w.end(jobs[0])
        second = await w.job()
        assert second["id"] == ids[0] + 1 and (second["round"], second["secret"]) == sworn[ids[0]] and await w.job() is None
        # A game at home counts too, and the other way round.
        await w.end(jobs[1])
        with monkeypatch.context() as m:
            m.setattr(w.P, "finishing", lambda name: name == rec["name"])
            assert await w.job() is None
        assert w.P.away_game(w.signup.doc["bots"]["secret-kettle"]["bot"]) and not w.P.away_game(rec["id"])
        theirs = await w.job()
        assert theirs["id"] == ids[1] + 1 and w.P.away_game(rec["id"])
        # So do games between ours, whose bots may still meet several others at once (above).
        w.g._queue(w.g._two(L.ANCHOR, next(x for x in sorted(w.ours) if all_.get(x, {}).get("kind") == "open"), maps, all_))
        assert await w.job() is None        # the anchor is in My-Tank's game, and in Secret Kettle's
        await w.end(theirs)
        await w.end(second)
        last = await w.job()
        assert last["id"] == ids[1] + 2 and await w.job() is None
        await w.end(last)
        assert (await w.job())["id"] == ids[1] + 3
    site(test, tmp_path, monkeypatch)
