"""Bots' profiles (server/profiles.py): what an author may write and pick, who may change and see it, what the operator can clear, and the record (server/tally.py)."""
import json, re
from pathlib import Path
from types import SimpleNamespace

import pytest
from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer

from test_ladder import pytestmark as needs_libaw
from test_my_bots import ADMIN, world
from test_practice import rated
from test_signup import ranked
from test_submitted_bots import ME, act, seen
import api_bots
import ladder as L
import league as G
import pictures
import playtest as P
import profiles as PF
import signup as S
import tally
import twitch_session
from practice import Practice, routes as practice_routes

TANK = {"kind": "unit", "name": "Tank", "army": "os"}


def made(w, practice=None, league=None, signup=None):
    league = league or G.League(w.p, on="0")
    signup = signup or S.Signup(w.p.store, w.runner.api_bots, league, on="0")
    practice = practice or Practice(w.p, w.reg, on="0")
    return PF.Profiles(w.p, w.reg, practice, league, signup, clock=w.runner.api_bots.clock)


# ---------- a portrait for a new bot ----------

def test_the_one_to_draw():
    cos, seen = ["Andy", "Sami", "Javier"], lambda had: {(v["name"], v.get("set")) for i in range(6) if (v := pictures.spare(had, cos, lambda l: l[i % len(l)]))}
    co = lambda n, **s: {"kind": "co", "name": n, **s}
    assert seen([]) == {("Andy", None), ("Andy", "ds"), ("Javier", None), ("Sami", None), ("Sami", "ds")}
    assert seen([TANK, None, co("Sami", set="ds"), co("Gone")]) == {("Andy", None), ("Andy", "ds"), ("Javier", None)}       # a CO that nobody has, in either set
    every = [co("Andy"), co("Sami", set="ds"), co("Javier", set="ds")]
    assert seen(every) == {("Andy", "ds"), ("Sami", None)}      # then the other portrait of one. Javier has only one
    assert seen([*every, co("Andy", set="ds"), co("Sami", set="aw2")]) == seen([])      # all are taken
    assert pictures.spare([], [], min) is None and all(pictures.clean(v, cos) == v for v in [pictures.spare([], cos, lambda l: l[n]) for n in range(5)])


def other(w):
    """The records as a relay that starts now reads them."""
    return api_bots.ApiBots(w.p.store, w.reg, clock=w.bots.clock, log=w.logs.append)


def test_a_new_bot_has_a_portrait_until_its_owner_says_otherwise(tmp_path):
    async def test(w):
        about = lambda n="my-bot": w.bots.named(n)["profile"]
        b = (await w.do("71", "add"))[1]["bots"][0]
        mine = about()
        assert mine["auto"] and mine["picture"]["kind"] == "co" and b["picture"] == {**mine["picture"], "label": mine["picture"]["name"]} and b["picture_drawn"] and "auto" not in json.dumps(b)
        again = other(w)
        await again.portraits()
        await again.all()
        assert again.named("my-bot")["profile"] == mine     # the same after a restart
        assert (await w.do("71", "profile", description="Builds Tanks."))[0] == 200 and about() == {**mine, "description": "Builds Tanks."}
        # Hidden, private and ones that run here, and an account that may not write: nothing of it is theirs.
        await w.do("72", "add", "hid-bot", hidden=True)
        await w.bots.change("add", "code-bot", None, account={"id": "73", "login": "dan"}, private=True)
        await w.bots.change("add", "wasm-bot", None, account={"id": "74", "login": "cat"}, module=True)
        await w.do("75", "add", "loud-bot")
        await w.bots.unwrite(True, "x", "75")
        s, d, _ = await w.do("75", "add", "mute-bot")
        assert s == 200, d
        made_ = [about(n) for n in ("my-bot", "hid-bot", "code-bot", "wasm-bot", "mute-bot")]
        assert all(x["auto"] for x in made_) and len({json.dumps(x["picture"]) for x in made_[:3]}) == 3        # two COs, one of them Tinker's: three portraits are left
        assert {x["picture"]["name"] for x in made_[:1]} == {"Sami"}
        await w.admin(do="add", name="plain-bot", owner="someone")
        assert "profile" not in w.bots.named("plain-bot")       # the operator's
        # Any picture that the owner saves is theirs, the same one too. None stays none.
        d = (await w.do("71", "profile", picture=mine["picture"]))[1]["bots"][0]
        assert about() == {"picture": mine["picture"], "description": "Builds Tanks."} and not d["picture_drawn"]
        assert (await w.do("71", "profile", picture=None))[1]["bots"][0]["picture"] is None and about() == {"plain": True, "description": "Builds Tanks."}
        for do in ("off", "on", "hide", "show"):
            await w.do("71", do)
        await w.do("71", "profile", description="")
        await other(w).portraits()
        w.late[0] += 3600
        assert (await w.mine("71"))["bots"][0]["picture"] is None and about() == {"plain": True}
        assert (await w.do("71", "profile", picture=TANK))[0] == 200 and about() == {"picture": TANK}
    world(test, tmp_path)


def test_bots_from_before_get_one_once(tmp_path):
    async def test(w):
        names = ("old-bot", "older-bot", "has-bot", "none-bot", "hid-bot", "off-bot", "gone-bot", "held-bot", "bad-bot")
        for i, n in enumerate(names):
            assert (await w.do(str(80 + i), "add", n))[0] == 200, n
        await w.admin(do="add", name="plain-bot", owner="someone")
        await w.do("82", "profile", "has-bot", picture=TANK)
        await w.do("83", "profile", "none-bot", description="No picture.", picture=None)

        def before(doc, now):
            for b in doc["bots"].values():
                p = {k: v for k, v in (b.get("profile") or {}).items() if k != "plain"}
                b.pop("profile", None)
                if not p.get("auto") and p:
                    b["profile"] = p
        await w.bots._write(before)
        for uid, do, n in (("84", "hide", "hid-bot"), ("85", "off", "off-bot"), ("86", "delete", "gone-bot")):
            await w.do(uid, do, n)
        await w.admin(do="off", name="held-bot")
        await w.admin(do="block", name="bad-bot")
        one, two = other(w), other(w)
        await one.portraits()
        kept = w.p.store.read(api_bots.NAME)
        about = {b["name"]: b.get("profile") for b in one.bots.values()}
        assert all(about.pop(n)["auto"] for n in ("old-bot", "older-bot")) and about.pop("has-bot") == {"picture": TANK} and about.pop("none-bot") == {"description": "No picture."} and not any(about.values())
        assert one.named("old-bot")["profile"]["picture"] != one.named("older-bot")["profile"]["picture"]
        for x in (one, two, other(w)):      # again, by one that read the file before the first had written, and after a restart
            await x.portraits()
        assert w.p.store.read(api_bots.NAME) == kept
    world(test, tmp_path)


def test_the_picker_names_only_who_everyone_sees(tmp_path, monkeypatch):
    async def test(w):
        sami, ds = {"kind": "co", "name": "Sami"}, {"kind": "co", "name": "Sami", "set": "ds"}
        p = made(w)
        ours = p.portraits()
        assert ours == {"Andy": ["Tinker"]} or ours == {}       # only once it has a page
        for uid, n in (("71", "my-bot"), ("72", "bob-bot"), ("73", "Cat-Bot")):
            await w.do(uid, "add", n)
            await w.do(uid, "profile", n, picture=ds if uid == "73" else sami)
        await w.admin(do="add", name="inner-name", owner="someone")
        await w.admin(do="profile", name="inner-name", profile={"picture": sami})
        assert p.portraits() == {**ours, "Sami": ["bob-bot", "my-bot"], "Sami/ds": ["Cat-Bot"]}        # the operator's isn't named
        await w.do("71", "hide")
        await w.do("73", "delete", "Cat-Bot")
        assert p.portraits() == {**ours, "Sami": ["bob-bot"]}
        with monkeypatch.context() as m:        # in the league under another name
            m.setattr(p.signup, "doc", {**p.signup.doc, "bots": {"stand-by": {"bot": w.bots.named("bob-bot")["id"], "as": {"title": "Stand By"}}}})
            m.setattr(p.signup, "let_in", lambda name: {"picture": sami})
            assert p.portraits() == ours
        await w.admin(do="block", name="bob-bot")
        assert p.portraits() == ours
        monkeypatch.setitem(P.HOUSE_BOTS["greedy"], "picture", sami)
        assert p.portraits() == {**ours, "Sami": ["Greedy"]}
    world(test, tmp_path)


# ---------- what an author gives ----------

def test_a_description_is_plain_text():
    d = api_bots.description
    assert d("  Builds\tTanks.\n\nThen  more. ") == "Builds Tanks. Then more." and d("") is None and d(" \n\u200b") is None
    assert d("a\u202eb\u2066c\x00d\x1be\ufefff\u2028g") == "abcdef g"       # turned around, unseen, control
    assert d("<b>x</b> https://example.com") == "<b>x</b> https://example.com"      # kept as typed: the page only ever shows it as text
    assert d("z" + "\u0335" * 50) == "z" + "\u0335" * 2
    assert d("x" * 280) and d("\U0001f600" * 280)
    with pytest.raises(ValueError, match="281 characters"):
        d("x" * 281)


def test_a_picture_is_one_of_the_lists():
    cos = ["Andy", "Sami"]
    for v in ({"kind": "co", "name": "Sami"}, TANK, {"kind": "building", "name": "Com Tower", "army": "uw"}, {"kind": "terrain", "name": "Reef"}, {"kind": "co", "name": "Sami", "set": "aw2"}, {"kind": "co", "name": "Sami", "set": "ds"}):
        assert pictures.clean(v, cos) == v
    assert pictures.clean(None, cos) is None and pictures.shown({"kind": "co", "name": "Gone"}, cos) is None and pictures.shown(TANK, cos)["label"] == "Orange Star Tank"
    assert pictures.shown({"kind": "co", "name": "Sami", "set": "ds"}, cos) == {"kind": "co", "name": "Sami", "set": "ds", "label": "Sami"}
    assert set(pictures.TWO) >= {"Flak", "Sami"} and pictures.choices(cos)["two"] == [c for c in pictures.TWO if c in cos]       # only COs that are offered
    for v in ("Sami", "", 5, [], {}, {"kind": "co"}, {"kind": "co", "name": "Nobody"}, {"kind": "co", "name": "../x"}, {"kind": "co", "name": "Sami", "army": "os"}, {"kind": "unit", "name": "Tank"}, {**TANK, "army": "xx"}, {**TANK, "name": "Reef"},
              {"kind": "url", "name": "https://example.com/x.png"}, {**TANK, "src": "https://example.com/x.png"}, {"kind": "co", "name": ["Sami"]}, {"kind": ["co"], "name": "Sami"},
              *({"kind": "co", "name": "Sami", "set": s} for s in ("", "AW2", "ds/", "../ds", "dor", None, 1, ["ds"])), {**TANK, "set": "aw2"}, {"kind": "terrain", "name": "Reef", "set": "ds"}):
        with pytest.raises(ValueError):
            pictures.clean(v, cos)


def test_a_unit_stands_on_terrain_that_it_can_be_on():
    cos, sub, heli = ["Andy"], {"kind": "unit", "name": "Sub", "army": "bm"}, {"kind": "unit", "name": "B-Copter", "army": "bm"}
    label = lambda v: pictures.shown(v, cos)["label"]
    assert [label(v) for v in (TANK, {**TANK, "on": "Road"}, {**sub, "on": "Reef"}, {**heli, "on": "Sea"})] == ["Orange Star Tank", "Orange Star Tank on a Road", "Blue Moon Sub on a Reef", "Blue Moon B-Copter on the Sea"]
    assert pictures.clean({**TANK, "on": "Road"}, cos) == {**TANK, "on": "Road"} and "on" not in pictures.shown(TANK, cos)
    for v in (*({**TANK, "on": x} for x in ("Sea", "Mountain", "Pipe", "Lava", "", "../x", None, 1, ["Road"])), {**sub, "on": "Plain"}, {"kind": "co", "name": "Andy", "on": "Plain"}, {"kind": "terrain", "name": "Reef", "on": "Plain"},
              {"kind": "building", "name": "HQ", "army": "os", "on": "Plain"}, {**TANK, "name": "Nobody", "on": "Plain"}):
        with pytest.raises(ValueError):
            pictures.clean(v, cos)
    assert pictures.shown({**TANK, "on": "Lava"}, cos) == {**TANK, "label": "Orange Star Tank"}       # kept from when it was offered
    on = pictures.choices(cos)["on"]
    assert list(on) == list(pictures.UNITS) and all(set(x) <= set(pictures.TERRAIN) and len(set(x)) == len(x) for x in on.values())
    js = (Path(__file__).resolve().parent.parent / "web/bot-picture.js").read_text()       # the page has the usual one itself, for a picture without "on"
    ships = set(re.findall(r"'([^']+)'", re.search(r"const SHIPS = new Set\((.*?)\)", js)[1]))
    assert {u: x[0] for u, x in on.items()} == {u: "Sea" if u in ships else "Plain" for u in pictures.UNITS}


def test_only_the_owner_changes_it(tmp_path):
    async def test(w):
        await w.do("71", "add", login="ann")
        s, d, _ = await w.do("71", "profile", description="Builds Tanks.", picture=TANK)
        b = d["bots"][0]
        assert s == 200 and b["description"] == "Builds Tanks." and b["picture"] == {**TANK, "label": "Orange Star Tank"} and d["max_description"] == 280
        for uid, status in (("72", 404), (None, 401)):
            assert (await w.do(uid, "profile", description="Mine now"))[0] == status
        assert (await w.do("71", "profile", description="x", headers={"Origin": "https://evil.example"}))[0] == 403
        for bad in ({"description": "x" * 281}, {"description": 5}, {"picture": {"kind": "co", "name": "Nobody"}}, {"picture": "https://example.com/x.png"}, {}):
            assert (await w.do("71", "profile", **bad))[0] == 400, bad
        assert (await w.do("71", "profile", description=""))[1]["bots"][0]["description"] is None
        b = (await w.mine("71"))["bots"][0]
        assert b["picture"]["name"] == "Tank"      # one without the other
        assert (await w.do("71", "profile", picture={**TANK, "on": "Sea"}))[0] == 400
        b = (await w.do("71", "profile", picture={**TANK, "on": "Wood"}))[1]["bots"][0]
        assert b["picture"] == {**TANK, "on": "Wood", "label": "Orange Star Tank on a Wood"} and w.bots.named("my-bot")["profile"]["picture"] == {**TANK, "on": "Wood"}
        await w.do("71", "delete")
        b = (await w.do("71", "add"))[1]["bots"][0]
        assert b["picture"]["label"] in ("Andy", "Sami") and b["picture_drawn"] and b["description"] is None      # the name used again starts anew
    world(test, tmp_path)


def test_edits_a_day(tmp_path):
    async def test(w):
        await w.do("71", "add")
        for n in range(api_bots.PROFILES):
            w.late[0] += 60 if n % 10 == 0 else 0
            assert (await w.do("71", "profile", description=str(n)))[0] == 200
        w.late[0] += 60
        assert (await w.do("71", "profile", description="more"))[0] == 429 and (await w.do("71", "hide"))[0] == 200
        w.late[0] += 86400
        await w.bots.change("profile", "my-bot", None, account={"id": "71", "login": "ann"}, profile={"description": "more"})
    world(test, tmp_path)


def test_the_operator_clears_and_stops(tmp_path, monkeypatch):
    monkeypatch.setenv("OPERATOR_TWITCH_IDS", ME)

    async def test(w):
        await w.do("71", "add")
        await w.do("71", "add", "other-bot")
        await w.do("71", "profile", description="Rubbish", picture=TANK)
        bot = w.bots.named("my-bot")["id"]
        b = (await seen(w))["my-bot"]
        assert (b["description"], b["picture"], b["unwritten"]) == ("Rubbish", "Orange Star Tank", False)
        for what in ("clear-description", "clear-picture", "profile-off"):
            assert (await act(w, "71", what, bot))[0] == 404
        assert (await act(w, ME, "clear-description", bot))[0] == 200 and w.bots.named("my-bot")["profile"] == {"picture": TANK}
        assert (await act(w, ME, "clear-picture", bot))[0] == 200 and w.bots.named("my-bot")["profile"] == {"plain": True}
        assert (await act(w, ME, "profile-off", bot))[0] == 200 and (await seen(w))["other-bot"]["unwritten"]
        for name in ("my-bot", "other-bot"):
            s, d, _ = await w.do("71", "profile", name, description="Again")
            assert s == 403 and "turned off" in d["error"]
        assert (await w.mine("71"))["unwritten"] and (await w.do("71", "hide"))[0] == 200
        assert (await act(w, ME, "profile-on", bot))[0] == 200 and (await w.do("71", "profile", description="Again"))[0] == 200
    world(test, tmp_path)


# ---------- who sees a page ----------

def test_the_operator_describes_bots_without_an_account(tmp_path):
    async def test(w):
        await w.do("71", "add")
        await w.admin(do="add", name="plain-bot", owner="someone")
        said = lambda name: w.bots.named(name).get("profile")
        await w.admin(do="profile", name="plain-bot", profile={"picture": TANK, "description": "Ours."})
        assert said("plain-bot") == {"picture": TANK, "description": "Ours."}
        await w.admin(do="profile", name="my-bot", profile={"description": "Not its owner's."})
        await w.admin(do="profile", name="plain-bot", profile={"picture": {"kind": "co", "name": "Nobody"}})
        assert set(said("my-bot")) == {"picture", "auto"} and said("plain-bot")["picture"] == TANK
    world(test, tmp_path)


def test_hidden_bots_and_others_without_a_page(tmp_path):
    async def test(w):
        await w.do("71", "add", login="ann", contact="ann#1234")
        await w.do("71", "profile", login="ann", description="Builds Tanks.", picture=TANK)
        await w.do("71", "cos", login="ann", cos=["Sami", "Andy"])
        p = made(w)
        d = p.page("MY-bot")
        assert "Sami" not in json.dumps([d, p.page("my-bot", "72")])        # the order of its COs is its owner's alone
        assert d["name"] == "my-bot" and d["author"] == "ann" and d["about"] == "Builds Tanks." and d["parts"] == [] and d["rating"] is None and not d["mine"]
        assert p.picture("my-bot") == d["picture"] and d["picture"]["label"] == "Orange Star Tank" and p.picture("nobody") is p.picture("flakbot") is None
        assert not {"71", "ann#1234"} & set(json.dumps(d).replace('"', " ").split())
        await w.me((await w.do("71", "rotate", login="ann"))[1]["key"])
        assert p.page("my-bot")["pick"] == "my-bot"
        await w.do("71", "playtests", login="ann", playtests="owner")
        d = p.page("my-bot")
        assert d["pick"] is None and d["state"] == "up" and not d["hidden"] and d["about"] == "Builds Tanks."       # its page stays, without a Playtest button
        await w.do("71", "playtests", login="ann", playtests="anyone")
        await w.do("71", "hide")
        assert p.page("my-bot") is None and p.page("my-bot", "72") is None and p.picture("my-bot") is None
        d = p.page("my-bot", "71")
        assert d["hidden"] and d["mine"] and d["pick"] is None and p.page("my-bot", None, True)["hidden"]
        await w.do("71", "show")
        await w.admin(do="off", name="my-bot")
        assert p.page("my-bot") is None and p.page("my-bot", "71") is None      # turned off by us
        await w.admin(do="on", name="my-bot")
        assert p.page("my-bot")
        await w.admin(do="block", name="my-bot")
        assert p.page("my-bot") is None
        # Bots that only play playtests have none, whoever asks.
        await w.admin(do="add", name="juggernaut-x", owner="someone")
        await w.admin(do="add", name="plain-name", owner="JuggerFan")
        for name in ("juggernaut-x", "plain-name", "nobody", "search", "learned", "guide", "../my-bot"):
            assert p.page(name) is None and p.page(name, None, True) is None, name
        assert p.page("flakbot")["pick"] == P.FLAKBOT and p.page("flakbot-13")["pick"] is None and p.page("greedy")["source"].startswith("https://")
        assert [p.page(n)["badges"] for n in ("flakbot", "flakbot-13", "greedy", "jakeman")] == [["hosted"]] * 2 + [["hosted", "open", "web"]] * 2
        # Over the relay, to a visitor and its owner.
        await w.do("72", "add", "bob-bot", hidden=True)
        app = web.Application()
        session = twitch_session.setup(app, "s", log=w.p.log)
        PF.routes(app, p, worker_token=ADMIN, session=session)
        async with TestServer(app) as server, ClientSession() as http:
            async def get(path, **headers):
                async with http.get(server.make_url(path), headers=headers) as r:
                    return r.status, await r.json()
            at, mine = "/playtest/api/profile/bob-bot.json", {"Cookie": f"{twitch_session.COOKIE}={twitch_session.make_cookie('s', '72', 'bob')}"}
            assert await get(at) == await get("/playtest/api/profile/nobody.json") == (404, {"error": "no such bot"})
            assert (await get(at, **mine))[1]["hidden"] and (await get(at, Authorization=f"Bearer {ADMIN}"))[0] == 200
            s, d = await get("/playtest/api/pictures")
            assert s == 200 and "bob-bot" not in json.dumps(d["used"]) and d["co"] == ["Andy", "Sami"] and len(d["unit"]) == 25 and d["armies"]["os"] == "Orange Star"
    world(test, tmp_path)


def test_public_playtests_only(tmp_path):
    async def test(w):
        for uid, name in (("71", "my-bot"), ("72", "bob-bot")):
            await w.do(uid, "add", name)

        def add(n, lineup, visibility="public", status="done", by="5"):
            w.p.index[str(n)] = {"id": str(n), "created": n, "status": status, "games": 2, "map": {"id": 1, "name": f"Map {n}"}, "visibility": visibility, "by": "x", "bot": None, "lineup": lineup, "twitch_id": by}
        add(1, ["my-bot", "FlakBot"])
        add(2, ["my-bot", "bob-bot"])
        add(3, ["my-bot", "FlakBot"], "unlisted")
        add(4, ["my-bot", "FlakBot"], "private")
        add(5, ["FlakBot", "JuggerMaster_BOT"])
        add(6, ["my-bot", "FlakBot"], by="operator")
        add(7, ["my-bot", "FlakBot"], status="running")
        p = made(w)
        ids = lambda name: [x["id"] for x in p.page(name)["playtests"]]
        assert ids("my-bot") == ["2", "1"] and ids("flakbot") == ["1"] and p.page("my-bot")["playtests"][0]["bots"][1] == {"name": "bob-bot", "page": "/bots/bob-bot"}
        await w.do("72", "hide", "bob-bot")
        w.late[0] += PF.FRESH_S
        assert ids("my-bot") == ["1"]
    world(test, tmp_path)


# ---------- the record ----------

def test_a_tally():
    row = {"games": 0}
    tally.add(row, 0, 100, "v1", None, "greedy", 1, "Field", "Max", 12, seconds=36)
    row["games"] = 1
    tally.add(row, 2, 200, "v1", None, "greedy", 2, "Field", "Max", 8, "time")
    tally.add(row, 1, 300, "v2", "ab", "jakeman", 1, "Moor", "Andy", 20)
    tally.add(row, 0, 400, "v2", "ab", "jakeman")       # with proofs: no map, seat or CO
    r = tally.record(row, lambda w: {"name": w})
    a = r["all"]
    assert [a[k] for k in tally.RESULTS] == [2, 1, 1, 0] and a["win_day"] == 12 and a["turn_s"] == 3 and a["lost_by"] == {"time": 1} and r["since"] is None
    assert [(x["name"], x["won"]) for x in a["by"]["seat"]] == [("1", 1), ("2", 0)] and [x["name"] for x in a["by"]["map"]] == ["Field", "Moor"]
    assert [(v["label"], v["won"], v["lost"]) for v in r["versions"]] == [("v2", 1, 0), ("v1", 1, 1)]
    for n in range(tally.KEPT + 5):
        tally.add(row, 0, 500 + n, f"w{n}", None, "greedy")
    r = tally.record(row, lambda w: {"name": "An unlisted bot"})
    assert len(r["versions"]) == tally.KEPT and r["all"]["won"] == 2 + tally.KEPT + 5 and len(r["all"]["by"]["opponent"]) == 1
    late = {"games": 40}
    tally.add(late, 0, 900)
    assert late["tally"]["since"] == 900


@needs_libaw
def test_practice_games_and_their_rating(tmp_path, monkeypatch):
    async def test(w):
        await w.ask()
        p = made(w, w.P)
        ann, rows = w.ids["ann-bot"], lambda: w.P.doc["bots"][w.ids["ann-bot"]]

        async def games(results, label):
            for c in results:
                await w.go()        # its requests say nothing of a version
                w.P.said(w.P.bot(ann), {L.VERSION: label}, True)
                await w.games(c)
        await games("wwlw", "v1")
        d = p.page("ann-bot")
        assert d["rating"]["placement"] == [4, 6] and d["parts"][0]["history"] == []
        w.late[0] += 60
        await games("dlwl", "v2")
        d = p.page("ann-bot")
        (part,) = d["parts"]
        r = part["record"]
        assert part["kind"] == "practice" and [r["all"][k] for k in tally.RESULTS] == [4, 1, 3, 0] and r["all"]["win_day"] == 9 and sum(x["won"] + x["drawn"] + x["lost"] for x in r["all"]["by"]["seat"]) == 8
        assert sum(x["won"] for v in r["versions"] for x in v["by"]["co"]) == 4 and {v["label"] for v in r["versions"]} == {"v1", "v2"} and d["rating"]["games"] == 7
        assert len(rows()["history"]) == 2 and part["history"][-1][1:] == [d["rating"]["rating"], d["rating"]["pm"], 7] and all(x["page"].startswith("/bots/") for x in r["all"]["by"]["opponent"])
        g = part["recent"][0]
        assert g["result"] == "lost" and g["me"]["name"] == "ann-bot" and g["them"]["page"] and g["replay"].startswith("/playtest/api/p/") and ann not in json.dumps(d)
        # The other side of them, for ours.
        assert p.page("greedy")["fixed"] and p.page("greedy")["rating"]["rating"] == 800 and not p.page("flakbot")["fixed"] and not d["fixed"]
        # One of ours on a break says so, before the league opens too (Practice.on_break()).
        fb = lambda: p.page("flakbot")
        had = fb()["rating"]
        with monkeypatch.context() as m:
            m.setattr(w.P, "on_break", lambda who: who == L.OURS + "search")
            assert fb()["off"] is True and fb()["rating"] == had and not p.page("greedy").get("off")
        assert not fb().get("off")
        name = g["them"]["page"].removeprefix("/bots/")
        ours = p.page(name)["parts"][0]
        assert ours["recent"][0]["result"] == "won" and ours["record"]["all"]["by"]["opponent"][0]["name"] == "ann-bot" and ours["history"] == []
        # Counted again from the stored games, for a bot that played before records were kept: the same.
        had = rows().pop("tally")
        await w.P._settle()
        new = rows()["tally"]
        assert tally.merged(new["versions"].values()) == tally.merged(had["versions"].values()) and set(new["versions"]) == set(had["versions"])
        await w.change("hide", "ann-bot", "test")
        w.late[0] += PF.FRESH_S
        assert p.page("ann-bot") is None and "ann-bot" not in json.dumps(p.page(name))
    rated(test, tmp_path, monkeypatch)


@needs_libaw
def test_a_hidden_bots_results_are_for_its_owner_alone(tmp_path, monkeypatch):
    async def test(w):
        await w.ask()
        await w.games("wwlwlw")
        p, ann = made(w, w.P), w.ids["ann-bot"]
        app = web.Application()
        session = twitch_session.setup(app, "s", log=w.p.log)
        PF.routes(app, p, worker_token=ADMIN, session=session)
        practice_routes(app, w.P, worker_token=ADMIN, session=session)
        cookie = lambda uid: {"Cookie": f"{twitch_session.COOKIE}={twitch_session.make_cookie('s', uid, 'x')}"}
        everyone = {"out": {}, "stranger": cookie("88"), "owner": cookie("77"), "operator": {"Authorization": f"Bearer {ADMIN}"}}
        async with TestServer(app) as server, ClientSession() as http:
            async def get(path, who):
                async with http.get(server.make_url("/playtest/api/" + path), headers=everyone[who]) as r:
                    return r.status, await r.json()
            there = (await get("profile/ann-bot.json", "out"))[1]
            other = there["parts"][0]["recent"][0]["them"]["page"].removeprefix("/bots/")
            assert "ann-bot" in json.dumps([(await get(f"profile/{other}.json", "out"))[1], (await get("ratings.json", "out"))[1]])
            await w.change("hide", "ann-bot", "test")
            w.late[0] += PF.FRESH_S
            for who in everyone:
                own = who in ("owner", "operator")
                for path in ("profile/ann-bot.json", "practice/ann-bot.json"):
                    s, d = await get(path, who)
                    assert s == (200 if own else 404) and (own or d == {"error": "no such bot"}), (who, path)
                    if own:
                        assert d["rating"]["games"] == 6 and not d.get("playing") and not d.get("on")
                if own:
                    d = (await get("profile/ann-bot.json", who))[1]
                    assert d["hidden"] and d["parts"][0]["record"] == there["parts"][0]["record"] and len(d["parts"][0]["recent"]) == 6 and d["pick"] is None and d["playtests"] == []
                # Nobody finds it anywhere else, its owner neither.
                for path in (f"profile/{other}.json", "ratings.json"):
                    s, d = await get(path, who)
                    assert s == 200 and "ann-bot" not in json.dumps(d), (who, path)
            await w.change("off", "ann-bot", "test")        # turned off by us: as before, nobody's
            assert [(await get("profile/ann-bot.json", who))[0] for who in everyone] == [404] * 4
            assert not w.P.joined(w.P.bot(ann))
    rated(test, tmp_path, monkeypatch)


@needs_libaw
def test_ratings_in_a_trial_are_for_testers(tmp_path, monkeypatch):
    async def test(w):
        await w.ask()
        await w.games("wwlwlw")
        p = made(w, w.P)
        monkeypatch.setattr(w.P, "committed", lambda b: True)
        for uid, operator, sees in ((None, False, False), ("88", False, False), ("77", False, True), (None, True, True)):
            d = p.page("ann-bot", uid, operator)
            assert bool(d["rating"]) == bool(d["parts"][0]["history"]) == sees and d["badges"] == (["committed"] if sees else []) and d["parts"][0]["record"]["all"]["won"] == 4, uid
            assert all(bool(x["end"]) == sees for x in d["parts"][0]["log"]) and bool(p.page("flakbot", uid, operator)["rating"]) == sees, uid
        link = "https://github.com/ann/bot"
        w.P.bot(w.ids["ann-bot"]).update(source=link, repo={"link": link, "ok": True, "at": 0})
        assert p.page("ann-bot")["badges"] == ["open"] and p.page("ann-bot", "77")["badges"] == ["committed", "open"]
        await w.change("hide", "ann-bot", "test")
        assert p.page("ann-bot") is None and p.page("ann-bot", "88") is None and p.page("ann-bot", "77")["rating"]
        await w.P.start_over()      # the trial is over: no rating and no chart of it, and the games stay
        d = p.page("ann-bot", "77")
        assert d["rating"]["rating"] is None and d["parts"][0]["history"] == [] and d["parts"][0]["record"]["all"]["won"] == 4
    rated(test, tmp_path, monkeypatch, provisional="trial", testers=["77"])


def test_the_league(tmp_path):
    async def test(w):
        await w.do("71", "add", login="ann")
        await w.passes()
        w.g.doc["season"] = L.month(w.g.clock())
        ours = {"id": "greedy", "title": "Greedy", "author": "Battle Lab", "kind": "open", "version": 1, "sha256": "a" * 64, "house": True}
        w.g.doc["config"]["entrants"] = [ours]

        async def game(n, winner, **more):
            seats = [{"kind": "sealed", "co": "Max", "version": 1, "note": None, "commitment": "x"}, {"kind": "open", "co": "Andy", "version": 1, "note": None, "sha256": "y"}]
            g = {"id": n, "attempt": 1, "who": ["my-bot", L.ANCHOR], "seats": seats, "map": {"name": "Field"}, "season": w.g.doc["season"], "round": 1}
            w.g.doc["queue"][str(n)] = g
            await w.g._rate(g, {"status": "played", "winner": winner, "day": 10, **more})
        p = made(w, league=w.g, signup=w.s)
        for n in range(6):
            await game(n + 1, 1 if n < 4 else 2, time={"limit_ms": 3_600_000, "lost": n == 5, "used_ms": {"1": 50_000, "2": 1000}})
        d = p.page("my-bot")
        a = d["parts"][0]["record"]["all"]
        assert d["verified"] == {"kind": "sealed"} and d["badges"] == ["hosted", "committed"] and d["rating"]["rating"] > 800 and d["parts"][0]["kind"] == "league" and (a["won"], a["lost"], a["turn_s"], a["lost_by"]) == (4, 2, 5, {"time": 1})
        assert d["sealed"]["commitment"] and a["by"]["opponent"][0] == {"name": "Greedy", "page": "/bots/greedy", "won": 4, "drawn": 0, "lost": 2, "unfinished": 0} and d["parts"][0]["recent"][0]["time"] == 60
        assert p.page("greedy")["parts"][0]["record"]["all"]["by"]["opponent"][0]["page"] == "/bots/my-bot"
        # Its id in the league stays when it's renamed: both lead to it.
        await w.bots.rename("my-bot", "Other-Name", None, account={"id": "71", "login": "ann"})
        assert p.page("my-bot")["name"] == p.page("other-name")["name"] == "Other-Name" and p.page("greedy")["parts"][0]["recent"][0]["them"] == {"name": "Other-Name", "page": "/bots/Other-Name", "co": "Max"}
        # Held out of the league: not a word of it, and its old games don't name it.
        await w.s.hold("my-bot", True, "boss")
        d = p.page("other-name")
        assert d["parts"] == [] and d["badges"] == [] and d["verified"] is None and d["rating"] is None and p.page("my-bot") is None and "sealed" not in d
        text = json.dumps([p.page("greedy"), w.g.page("greedy")])
        assert "my-bot" not in text and "Other-Name" not in text and "An unlisted bot" in text
    ranked(test, tmp_path, league="1")
