"""The operator's records of our bots (server/house_bots.py): what one can change, what it can't whatever it says, undo, a bad file, and that nobody else sees what they may cost."""
import asyncio, copy, gzip, json
from types import SimpleNamespace

import pytest
from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer

from test_my_bots import ADMIN, world
import app as appmod
import house_bots as HB
import league as LG
import playtest as pt
import profiles as PF
import signup as SU

H = {"Authorization": f"Bearer {ADMIN}", "Content-Type": "application/json"}
NEW = {"kind": "cloud", "name": "Spanner", "author": "claudepicks", "note": "Another one."}


@pytest.fixture(autouse=True)
def code():
    yield
    pt.use_records(HB.Records(None, pt.CODE_BOTS, pt.FLAKBOT, {pt.FLAKBOT_WAS: pt.FLAKBOT}, 5, None))


def relay(test, tmp_path, store=None):
    async def go(w):
        w.p.backend = "cloudrun"
        w.p.load()
        w.p.records.others = w.bots.not_ours
        app = web.Application()
        pt.routes(app, w.p, lambda r: None, worker_token=ADMIN)
        async with TestServer(app, host="127.0.0.1") as server:
            base = str(server.make_url("")).rstrip("/")

            async def post(body, headers=H):
                async with w.http.post(base + "/playtest/admin/house-bots", data=json.dumps(body), headers=headers) as r:
                    return r.status, await r.json()

            async def get(path, headers=None):
                async with w.http.get(base + path, headers=headers or {}) as r:
                    return r.status, await r.json()
            await test(SimpleNamespace(**{**vars(w), "post": post, "get": get, "offered": lambda: pt.house_bots(plays=w.p.plays(), home=w.p.home_on())}))
    world(go, tmp_path, store)


def plain(d):
    """A table without the switch that the code leaves out."""
    return {i: {k: v for k, v in h.items() if k != "on"} for i, h in d.items()}


def test_without_a_file_everything_is_as_the_code_says(tmp_path):
    async def go(w):
        assert (plain(pt.HOUSE_BOTS), plain(pt.FLAKBOTS)) == pt.CODE_BOTS and not w.p.home and not w.p.store.read(HB.NAME)
        assert pt.FORMER == {"FlakBot 53": "flakbot"} and [i for i, h in pt.HOUSE_BOTS.items() if not h.get("on", True)] == ["tinker"]
    relay(go, tmp_path)


def test_what_was_kept_elsewhere_is_taken_over(tmp_path):
    store, pic = appmod.LocalStore(tmp_path), {"kind": "co", "name": "Sami"}
    store.write("playtest/home-bots.json", '{"tinker": true, "greedy": true}')
    store.write("playtest/practice.json", json.dumps({"config": {"pictures": {"greedy": pic, "gone": pic}}}))

    async def go(w):
        assert w.p.home == {"tinker"} and pt.HOUSE_BOTS["greedy"]["picture"] == pic and "picture" not in pt.HOUSE_BOTS["jakeman"]
        assert (await w.post({"greedy": {"picture": None}}))[0] == 200 and "picture" not in pt.HOUSE_BOTS["greedy"]
        w.p.load()
        assert w.p.home == {"tinker"} and "picture" not in pt.HOUSE_BOTS["greedy"]       # the file counts from its first change on
    relay(go, tmp_path, store)


def test_a_new_name_at_once_and_the_old_one_leads_to_it(tmp_path):
    async def go(w):
        assert (await w.post({"flakbot": {"name": "Boom"}}, headers={}))[0] == 401
        s, d = await w.post({"tinker": {"name": "Spanner", "note": "Fixes things.", "version": "2", "on": True}, "flakbot": {"version": "53.2"}})
        assert s == 200 and [(c["n"], c["bot"], c["was"]) for c in d["changed"]] == [(1, "tinker", None), (2, "flakbot", None)]
        me = {b["id"]: b for b in w.offered()}
        assert me["tinker"]["label"] == "Spanner" and me["tinker"]["note"] == "Fixes things." and me["flakbot"]["label"] == "FlakBot"
        house = PF.house()
        assert house["spanner"]["variant"] == house["spanner"]["league"] == "tinker" and "tinker" not in house and house["flakbot"]["version"] == "53.2"
        assert [PF.Profiles.moved(n) for n in ("Tinker", "flakbot-53", "greedy")] == ["spanner", "flakbot", None]
        assert pt.name_now("Tinker") == pt.label_of({"house": "tinker"}) == "Spanner"
        assert (await w.get("/playtest/api/our-names.json"))[1] == {"tinker": "Spanner", "flakbot 53": "FlakBot", "search ai": "FlakBot", "search": "FlakBot", "learned ai": "FlakBot 13", "learned": "FlakBot 13", "greedy ai": "Greedy", "greedy": "Greedy"}
        assert any("house bot tinker: change 1: null -> " in t for t in w.logs) and json.loads(w.p.store.read("playtest/home-bots.json")) == {"tinker": True}
        again = pt.Playtests(w.p.store, "none", cos=["Andy", "Sami"], backend="cloudrun")
        again.load()
        assert pt.called("tinker") == "Spanner" and again.home == {"tinker"}
    relay(go, tmp_path)


def test_old_games_say_the_new_name_and_no_other_bots_changes(tmp_path):
    async def go(w):
        assert (await w.post({"flakbot": {"name": "Boom"}}))[0] == 200
        data = gzip.compress(b'{"a": "FlakBot 53 (A)", "b": "FlakBot 13 (B)", "c": "FlakBot resigns", "d": "FlakBot 530", "e": "my-FlakBot"}')
        for name in ("FlakBot 53", "FlakBot"):
            rec = {"lineup": [{"house": "flakbot", "variant": "search", "name": name}, {"house": "flakbot", "variant": "learned", "name": "FlakBot 13"}]}
            got = json.loads(gzip.decompress(pt.names_now(rec, data)))
            assert (got["a"], got["b"], got["c"], got["e"]) == ("Boom (A)", "FlakBot 13 (B)", "Boom resigns", "my-FlakBot")
            assert [pt.label_of(x) for x in rec["lineup"]] == ["Boom", "FlakBot 13"] and [pt.flakbot_id(x) for x in rec["lineup"]] == ["flakbot", "flakbot-13"]
        assert pt.names_now({"lineup": [{"house": "greedy"}] * 2}, data) is data
    relay(go, tmp_path)


def test_another_bot_and_taking_one_off(tmp_path):
    async def go(w):
        assert (await w.post({"wrench": {"name": "Spanner"}}))[0] == 400 and (await w.post({"wrench": NEW}))[0] == 400
        s, d = await w.post({"wrench": {**NEW, "version": "First version"}})
        assert s == 200 and not d["bots"]["wrench"]["on"] and d["bots"]["wrench"]["kind"] == "cloud" and "wrench" in pt.HOME_BOTS and not w.p.offers("wrench")
        assert (await w.post({"wrench": {"on": True}}))[0] == 200 and w.p.offers("wrench")
        shown = next(b for b in w.offered() if b["id"] == "wrench")
        assert shown["label"] == "Spanner" and shown["max_games"] == 8 and not shown["rules"]["fog"]
        assert pt.CloudExtra.can([{"house": "wrench"}, {"house": "flakbot", "variant": "search"}])
        w.p.worker_seen(["greedy", "jakeman", "learned"])
        assert w.p.offers("greedy") and (await w.post({"greedy": {"on": False}, "flakbot-13": {"on": False}}))[0] == 200 and not w.p.offers("greedy")
        assert [b["id"] for b in w.offered()] == ["flakbot", "jakeman", "wrench"]
        s, d = await w.post({"undo": 1})
        assert s == 409 and "changed since" in d["error"] and w.p.offers("wrench")
    relay(go, tmp_path)


def test_an_undone_addition_is_off_and_keeps_its_name(tmp_path):
    async def go(w):
        assert (await w.post({"wrench": {**NEW, "version": "1", "on": True}}))[0] == 200 and w.p.offers("wrench")
        assert (await w.post({"undo": 1}))[0] == 200 and not w.p.offers("wrench") and pt.label_of({"house": "wrench"}) == "Spanner"
    relay(go, tmp_path)


@pytest.mark.parametrize("bad", [
    {}, [], {"tinker": {}}, {"tinker": 1}, {"nobody": {"name": "X"}}, {"tinker": {"kind": "browser"}}, {"tinker": {"open": True}}, {"tinker": {"home": False}}, {"tinker": {"was": []}},
    {"tinker": {"rules": ["funds", "fog"]}}, {"learned": {"rules": ["funds", "fog"]}}, {"tinker": {"rules": "funds"}}, {"tinker": {"max_games": 9}}, {"tinker": {"max_games": True}}, {"tinker": {"lanes": 99}},
    {"tinker": {"minutes": 0}}, {"tinker": {"month_usd": 5.01}}, {"tinker": {"month_usd": -1}}, {"tinker": {"month_usd": float("nan")}}, {"greedy": {"month_usd": 1}}, {"tinker": {"link": "https://example.com"}},
    {"greedy": {"link": "javascript:alert(1)"}}, {"tinker": {"note": "file " + "ab" * 32}}, {"tinker": {"version": "sha256:" + "0" * 24}}, {"tinker": {"note": ""}}, {"tinker": {"note": "two\nlines"}},
    {"tinker": {"note": "x" * 201}}, {"tinker": {"on": "yes"}}, {"flakbot": {"on": False}}, {"flakbot": {"rules": ["funds"]}}, {"tinker": {"picture": {"kind": "co", "name": "Nobody"}}},
    {"tinker": {"picture": "https://example.com/x.png"}}, {"tinker": {"name": "FlakBot 53"}}, {"tinker": {"name": "FIakB0t"}}, {"tinker": {"name": "Greedy"}}, {"tinker": {"name": "my-bot"}},
    {"tinker": {"name": "JuggerMaster"}}, {"tinker": {"name": "new"}}, {"tinker": {"name": "<b>"}}, {"flakbot": {"name": "FlakBot 13"}}, {"flakbot-13": {"name": "FlakBot 53"}},
    {"Bad Id": {**NEW, "version": "1"}}, {"spy": {**NEW, "version": "1", "kind": "other"}}, {"spy": {**NEW, "version": "1", "rules": ["fog"]}}, {"spy": {**NEW, "version": "1", "kind": "browser"}},
    {"tinker": {"note": "Good."}, "greedy": {"name": "Tinker"}}, {"undo": False}, {"undo": "1"}, {"undo": 1}, {"undo": True}, {"undo": 1, "tinker": {"on": True}}], ids=str)
def test_a_bad_change_is_refused_and_changes_nothing(tmp_path, bad):
    async def go(w):
        assert (await w.do("71", "add"))[0] == 200       # an author's "my-bot"
        before = copy.deepcopy((pt.HOUSE_BOTS, pt.FLAKBOTS, pt.FORMER))
        s, d = await w.post(bad)
        assert s == 400 and d["error"] and (pt.HOUSE_BOTS, pt.FLAKBOTS, pt.FORMER) == before and not w.p.store.read(HB.NAME)
    relay(go, tmp_path)


def test_undo(tmp_path):
    async def go(w):
        for body in ({"tinker": {"name": "Spanner"}}, {"greedy": {"note": "One step."}}, {"tinker": {"note": "Fixes things."}}):
            assert (await w.post(body))[0] == 200
        s, d = await w.post({"undo": True})
        assert s == 200 and (d["would_undo"]["n"], d["would_undo"]["bot"]) == (3, "tinker") and len(w.p.records.doc["changes"]) == 3      # it only says
        assert (await w.post({"undo": 1}))[0] == 409 and pt.called("tinker") == "Spanner"
        s, d = await w.post({"undo": 2})
        assert s == 200 and d["changed"][0]["undoes"] == 2 and pt.HOUSE_BOTS["greedy"]["note"] == pt.CODE_BOTS[0]["greedy"]["note"]
        assert (await w.post({"tinker": {"name": None}}))[0] == 200 and pt.called("tinker") == "Tinker" and PF.Profiles.moved("spanner") == "tinker"
        assert (await w.post({"greedy": {"name": "Spanner"}}))[0] == 400        # a name it had is free to it, and to nobody else
        assert (await w.do("72", "add", name="Spanner", login="bob"))[0] != 200
    relay(go, tmp_path)


@pytest.mark.parametrize("raw,left", [("{", None), ('{"bots": []}', None), (json.dumps({"bots": {"greedy": {"note": "Kept."}, "tinker": {"rules": ["fog"], "on": True}, "spy": {"kind": "cloud", "name": "Spy", "on": True}}, "changes": []}), "Kept.")])
def test_a_bad_file_breaks_nothing(tmp_path, raw, left):
    async def go(w):
        assert (await w.post({"greedy": {"note": "Good."}}))[0] == 200
        w.p.store.write(HB.NAME, raw)
        w.p.load()
        assert pt.HOUSE_BOTS["greedy"]["note"] == (left or "Good.") and not w.p.home and pt.HOUSE_BOTS["tinker"]["rules"] == ("funds",) and any("ALERT" in t for t in w.logs)
        assert left is None or pt.label_of({"house": "spy"}) == "Spy" and not w.p.offers("spy")
        assert (w.p.store.read(HB.NAME + ".bad") or None) == (None if left else raw) and PF.house() and w.offered()
    relay(go, tmp_path)


def test_what_it_may_cost_is_for_the_operator_alone_and_holds(tmp_path):
    async def go(w):
        s, d = await w.post({"tinker": {"month_usd": 0.123, "on": True}})
        assert s == 200 and d["bots"]["tinker"]["month_usd"] == 0.123 and w.p.cloud.bot_spent("tinker") and not w.p.cloud.bot_room("tinker")
        for path in ("/playtest/api/me", "/playtest/api/recent", "/playtest/api/our-names.json"):
            s, d = await w.get(path)
            assert s == 200 and "month_usd" not in json.dumps(d) and "0.123" not in json.dumps(d), path
        assert "month_usd" not in json.dumps([w.offered(), PF.house(), pt.spec_public({"house": "tinker"}), pt.spec_public({"house": "tinker"}, job=True)])
        assert (await w.get("/playtest/admin/house-bots"))[0] == 401 and (await w.get("/playtest/admin/house-bots", H))[1]["changes"][0]["now"]["month_usd"] == 0.123
        assert (await w.post({"tinker": {"month_usd": None}}))[0] == 200 and w.p.cloud.bot_room("tinker") and w.p.cloud.home_room()
    relay(go, tmp_path)


def test_the_leagues_title_goes_with_the_name(tmp_path, monkeypatch):
    async def go(w):
        lg = LG.League(w.p)
        lg.on = True
        rows = [{"id": "search-ai", "title": "FlakBot", "house": True, "version": 2, "commitment": "c"}, {"id": "tinker", "title": "Tinker", "house": True}, {"id": "my-bot", "title": "my-bot"}]
        lg.doc["config"] = {**lg.config, "entrants": rows}
        su = lg.signup = SU.Signup(w.p.store, w.bots, lg, log=w.p.log)
        w.p.store.write(SU.NAME, json.dumps({"bots": {"tinker": {"id": "tinker", "bot": "b1", "account": None, "as": {"title": "Tinker", "author": "claudepicks"}}, "theirs": {"id": "theirs", "bot": "b2", "account": "71", "as": {"title": "Tinker", "author": "x"}}}}))
        su.load()
        monkeypatch.setattr(su, "entrants", lambda: [])
        entered = lambda: [x["as"]["title"] for x in su.doc["bots"].values()]
        w.p.retitle = lg.retitle
        titles = lambda: [e["title"] for e in lg.config["entrants"]]
        assert (await w.post({"flakbot": {"name": "Boom"}, "search": {"name": "Plain search"}}))[0] == 200 and titles() == ["Boom", "Tinker", "my-bot"]
        assert {**lg.config["entrants"][0], "title": "FlakBot"} == rows[0]
        assert (await w.post({"undo": 1}))[0] == 200 and titles() == ["FlakBot", "Tinker", "my-bot"]

        w.p.index["x"] = {"lineup": ["Tinker", "my-bot"]}
        assert (await w.post({"tinker": {"name": "Spanner"}}))[0] == 200 and titles() == ["FlakBot", "Spanner", "my-bot"] and entered() == ["Spanner", "Tinker"] and w.p.index["x"]["lineup"] == ["Spanner", "my-bot"]
        assert (await w.post({"undo": 4}))[0] == 200 and titles() == ["FlakBot", "Tinker", "my-bot"] and entered() == ["Tinker", "Tinker"] and w.p.index["x"]["lineup"] == ["Tinker", "my-bot"]

        def broken(doc):
            raise RuntimeError("the store is away")
        monkeypatch.setattr(w.p.records, "_write", broken)
        with pytest.raises(RuntimeError):
            await w.p.apply_bots(w.p.records.plan({"tinker": {"name": "Wrench"}}))
        assert titles() == ["FlakBot", "Tinker", "my-bot"] and entered() == ["Tinker", "Tinker"] and pt.called("tinker") == "Tinker"       # both or neither
    relay(go, tmp_path)


def test_chat_is_not_one_of_the_bots(tmp_path):
    """It is the other side of one game (server/chat_plays.py), in HOUSE_BOTS as the code has it and nowhere in the records."""
    chat = copy.deepcopy(pt.CODE_BOTS[0][pt.CHAT])

    async def go(w):
        assert pt.HOUSE_BOTS["chat"] == chat
        status, d = await w.get("/playtest/admin/house-bots", H)
        assert status == 200 and "chat" not in d["bots"] and {"flakbot", "greedy", "tinker"} <= set(d["bots"])
        for x in ({"name": "Talk"}, {"note": "Other."}, {"rules": ["funds"]}, {"on": True}, {"on": False}, {"picture": {"kind": "co", "name": "Sami"}}, NEW):
            status, d = await w.post({"greedy": {"note": "With it."}, "chat": x})
            assert status == 400 and "there is no" in d["error"], x
        assert pt.HOUSE_BOTS["chat"] == chat and pt.HOUSE_BOTS["greedy"]["note"] != "With it." and not w.p.store.read(HB.NAME)
    relay(go, tmp_path)


def test_no_bot_can_be_called_chat(tmp_path):
    async def go(w):
        for name in ("chat", "Chat", "CHAT"):
            for body in ({"spanner": {**NEW, "version": "1", "name": name}}, {"tinker": {"name": name}}, {"flakbot": {"name": name}}):
                status, d = await w.post(body)
                assert status == 400 and "could be taken for another bot" in d["error"], body
        assert (await w.post({"spanner": {**NEW, "version": "1"}}))[0] == 200
    relay(go, tmp_path)


def test_a_file_that_speaks_of_chat_changes_it_in_nothing(tmp_path):
    store, chat = appmod.LocalStore(tmp_path), copy.deepcopy(pt.CODE_BOTS[0][pt.CHAT])
    change = {"n": 1, "at": 1, "bot": "chat", "was": None, "now": {"name": "Talk"}}
    store.write(HB.NAME, json.dumps({"bots": {"chat": {"name": "Talk", "on": True, "was": ["Chat"]}, "greedy": {"note": "Kept."}}, "changes": [change]}))

    async def go(w):
        said = []
        w.p.records.log = said.append
        w.p.load()
        assert pt.HOUSE_BOTS["chat"] == chat and pt.HOUSE_BOTS["greedy"]["note"] == "Kept." and "Chat" not in pt.FORMER
        assert len(said) == 1 and "ALERT" in said[0] and "chat is no bot" in said[0]
        assert (await w.post({"undo": 1}))[0] == 400
        assert (await w.post({"greedy": {"note": "Again."}}))[0] == 200 and set(json.loads(store.read(HB.NAME))["bots"]) == {"greedy"}
        assert pt.HOUSE_BOTS["chat"] == chat
    relay(go, tmp_path, store)


def test_a_picture_of_chat_kept_elsewhere_is_left_there(tmp_path):
    store = appmod.LocalStore(tmp_path)
    store.write("playtest/practice.json", json.dumps({"config": {"pictures": {"chat": {"kind": "co", "name": "Sami"}}}}))

    async def go(w):
        assert pt.HOUSE_BOTS["chat"] == pt.CODE_BOTS[0]["chat"] and w.p.records.doc["bots"] == {}
    relay(go, tmp_path, store)


def kept(pid, *house):
    """A finished playtest of two of ours, as it is stored."""
    return {"id": pid, "created": 1, "status": "done", "games": 1, "cos": ["Andy", "Andy"], "map": {"id": 1, "name": "M"}, "lineup": [{"house": h} for h in house], "slots": [{"n": 0, "state": "done", "seed": 1}]}


def started(store):
    """A relay that starts on this store."""
    return appmod.make_app(store=store, background=False)["playtest"]


def test_a_relay_that_starts_again_knows_the_names_and_the_added_bots(tmp_path):
    store = appmod.LocalStore(tmp_path)
    store.write(HB.NAME, json.dumps({"bots": {"wrench": {**NEW, "version": "1"}, "greedy": {"name": "Grabby", "was": ["Greedy"]}}, "changes": []}))
    store.write("playtest/p/aaaaaaaaaa.json", json.dumps(kept("aaaaaaaaaa", "wrench", "greedy")))
    p = started(store)
    assert p.index["aaaaaaaaaa"]["lineup"] == ["Spanner", "Grabby"]


@pytest.mark.parametrize("raw", [None, "{"])
def test_a_bot_that_nothing_knows_any_more_stops_nothing(tmp_path, raw):
    store = appmod.LocalStore(tmp_path)
    if raw:
        store.write(HB.NAME, raw)
    store.write("playtest/p/aaaaaaaaaa.json", json.dumps(kept("aaaaaaaaaa", "wrench", "greedy")))
    p = started(store)
    assert p.index["aaaaaaaaaa"]["lineup"] == ["wrench", "Greedy"] and not pt.HOUSE_BOTS["wrench"]["on"] and not p.offers("wrench")
    p.change_bots(p.records.plan({"wrench": {**NEW, "version": "1"}}))       # the operator adds it again
    assert p.index["aaaaaaaaaa"]["lineup"] == ["Spanner", "Greedy"] and pt.label_of({"house": "wrench"}) == "Spanner" and "wrench" in json.loads(store.read(HB.NAME))["bots"]


PIC = {"kind": "co", "name": "Sami"}
CHANGES = {"name": {"greedy": {"name": "Grabby"}}, "name of a FlakBot": {"flakbot-13": {"name": "Thirteen"}}, "name of the default": {"flakbot": {"name": "Boom"}}, "author": {"tinker": {"author": "someone"}},
           "note": {"jakeman": {"note": "Another note."}}, "version": {"flakbot": {"version": "54"}}, "link": {"greedy": {"link": "https://example.com/x"}}, "games": {"tinker": {"max_games": 3}},
           "minutes and lanes": {"greedy": {"minutes": 9, "lanes": 3}}, "month": {"tinker": {"on": True, "month_usd": 1.25}}, "picture": {"greedy": {"picture": PIC}}, "cloud on": {"tinker": {"on": True}},
           "VM off": {"flakbot-13": {"on": False}}, "browser off": {"greedy": {"on": False}}, "added": {"wrench": {**NEW, "version": "1", "on": True}}, "rules": {"greedy": {"rules": ["funds"]}}}


async def answers(store, change=None, undo=False):
    """What a relay that starts on this store says of our bots, after this change if there is one."""
    async with TestServer(appmod.make_app(store=store, background=False), host="127.0.0.1") as server, ClientSession() as http:
        base, out = str(server.make_url("")).rstrip("/"), {}
        for body in ([change] if change else []) + ([{"undo": 1}] if undo else []):
            async with http.post(base + "/playtest/admin/house-bots", json=body, headers=H) as r:
                assert r.status == 200, await r.text()
        names = {"flakbot", "flakbot-13", "tinker", "greedy", "jakeman", "grabby", "thirteen", "boom", "spanner", "wrench"}
        for path in ("/playtest/admin/house-bots", "/playtest/api/recent", "/playtest/api/our-names.json", "/playtest/api/p/aaaaaaaaaa.json", "/playtest/api/p/bbbbbbbbbb.json", "/playtest/api/me", *(f"/playtest/api/profile/{n}.json" for n in sorted(names))):
            async with http.get(base + path, headers=H) as r:
                out[path] = r.status, await r.text()
        p = server.app["playtest"]
        out["offered"] = {b: p.offers(b) for b in pt.HOUSE_BOTS}
        out["tables"] = repr((pt.HOUSE_BOTS, pt.FLAKBOTS, sorted(p.home), pt.FORMER, sorted(pt.OUR_AUTHORS)))
        return out


def stored(tmp_path, monkeypatch):
    monkeypatch.setattr(appmod, "EXHIBITION_TOKEN", ADMIN)
    monkeypatch.setattr(pt.time, "time", lambda: 1798900000.0)
    store = appmod.LocalStore(tmp_path)
    store.write("playtest/p/aaaaaaaaaa.json", json.dumps(kept("aaaaaaaaaa", "tinker", "greedy")))
    store.write("playtest/p/bbbbbbbbbb.json", json.dumps({**kept("bbbbbbbbbb", "flakbot", "flakbot"), "lineup": [{"house": "flakbot", "name": "FlakBot"}, {"house": "flakbot", "name": "FlakBot 13"}]}))
    return store


@pytest.mark.parametrize("what", CHANGES)
def test_a_restart_changes_nothing_after_any_change(tmp_path, monkeypatch, what):
    store = stored(tmp_path, monkeypatch)

    async def go():
        first = await answers(store)
        before = await answers(store, CHANGES[what])
        assert before != first
        if what == "added":     # and it has a playtest since
            store.write("playtest/p/cccccccccc.json", json.dumps(kept("cccccccccc", "wrench", "greedy")))
            assert '"Spanner"' in (await answers(store))["/playtest/api/recent"][1]
            store.write("playtest/p/cccccccccc.json", "null")
        assert await answers(store) == before
        undone = await answers(store, undo=True)
        assert await answers(store) == undone
    asyncio.run(go())


@pytest.mark.parametrize("raw", [None, "{"])
def test_a_restart_without_either_copy_of_the_file(tmp_path, monkeypatch, raw):
    store = stored(tmp_path, monkeypatch)

    async def go():
        first = await answers(store)
        await answers(store, {"wrench": {**NEW, "version": "1", "on": True}, "greedy": {"name": "Grabby", "on": False}, "flakbot-13": {"name": "Thirteen"}})
        store.write("playtest/p/cccccccccc.json", json.dumps(kept("cccccccccc", "wrench", "greedy")))
        for name in (HB.NAME, HB.GOOD):
            if raw is None:
                (tmp_path / name).unlink()
            else:
                store.write(name, raw)
        now = await answers(store)
        assert now["/playtest/api/p/aaaaaaaaaa.json"] == first["/playtest/api/p/aaaaaaaaaa.json"] and now["/playtest/api/profile/greedy.json"][0] == 200
        assert '"wrench"' in now["/playtest/api/recent"][1] and not now["offered"]["wrench"] and "Grabby" not in now["/playtest/api/recent"][1]
        assert await answers(store) == now
    asyncio.run(go())
