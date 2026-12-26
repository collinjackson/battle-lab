"""The law book (server/council.py): only known fields get out, a newer rev replaces an older one, kept over a restart
(the made-up book of tests/fixtures/council-book.json)."""
import asyncio
import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
import app as appmod  # noqa: E402
import council  # noqa: E402
import diplomacy  # noqa: E402

BOOK = json.loads((ROOT / "tests/fixtures/council-book.json").read_text())
LIVE = json.loads((ROOT / "tests/fixtures/council-sessions.json").read_text())   # motions debated live
AUTH = {"Authorization": "Bearer s3cret"}


def push(d):
    return json.dumps({"type": "council", "doc": d})


def test_a_whole_book_passes_unchanged():
    assert council.clean(BOOK) == BOOK
    assert council.clean({**BOOK, "game": "7"}) == BOOK
    assert council.clean(LIVE) == LIVE


def test_unknown_fields_are_dropped_everywhere():
    def spoil(x):
        if isinstance(x, dict):
            return {**{k: spoil(v) for k, v in x.items()}, "leak": "LEAK", "note": {"text": "LEAK"}}
        return [spoil(v) for v in x] + ["LEAK", {"leak": "LEAK"}, None, 5] if isinstance(x, list) else x
    d = copy.deepcopy(BOOK)
    for law in d["laws"]:   # a property is a pair: a list with more in it isn't one
        law["lever"] = law["lever"] and {**law["lever"], "property": None}
    got = council.clean(spoil(d))
    assert "LEAK" not in json.dumps(got)
    assert got["documents"] == BOOK["documents"] and got["groups"] == BOOK["groups"] and got["laws"] == d["laws"]


def test_wrong_types_never_pass():
    for path in (("rules", "voters"), ("laws", 0, "text"), ("laws", 0, "by"), ("laws", 0, "status"), ("proposals", 0, "votes"), ("proposals", 2, "rule"),
                 ("documents", 0, "owner"), ("documents", 0, "versions", 0, "text"), ("groups", 0, "members"), ("laws", 0, "lever"), ("day",)):
        for bad in ({"x": "LEAK"}, ["LEAK"], [["LEAK"]], "LEAK LEAK" if path[-1] not in ("text",) else {"LEAK": 1}):
            d = at = copy.deepcopy(BOOK)
            for k in path[:-1]:
                at = at[k]
            at[path[-1]] = bad
            assert "LEAK" not in json.dumps(council.clean(d)), (path, bad)
    for bad in (None, [], {}, {**BOOK, "format": 2}, {**BOOK, "rev": True}, {**BOOK, "game": "x"}, {**BOOK, "game": None}):
        assert council.clean(bad) is None
    assert council.clean({"format": 1, "game": 7, "rev": 1})["laws"] == []


def test_text_secret_ballots_and_versions():
    d = copy.deepcopy(BOOK)
    d["laws"][0]["text"] = "a\x00b\u202ec\nd <b>x</b>"
    d["documents"][0]["versions"] = [{"n": i, "by": None, "day": 1, "text": "one\n\ntwo\x07"} for i in range(1, 31)]
    d["rules"]["ballots"] = "secret"
    got = council.clean(d)
    assert got["laws"][0]["text"] == "a b c d <b>x</b>"          # plain text: the page never reads it as HTML
    assert [v["n"] for v in got["documents"][0]["versions"]] == list(range(21, 31)) and got["documents"][0]["versions"][0]["text"] == "one\n\ntwo"


def test_a_secret_ballot_gives_only_its_closed_totals():
    d = copy.deepcopy(BOOK)
    for p in d["proposals"]:                                     # the data carries names and weights all the same
        p["ballots"] = "secret"
        p["votes"] = [{"pid": 104, "name": "Voter X", "co": "Voter X", "yes": True, "weight": 77777}]
    d["proposals"][0].update(ballots=None, status="open")        # one that doesn't say follows the rule now
    d["proposals"][1]["status"] = "odd"
    d["rules"]["ballots"] = "secret"
    got = council.clean(d)
    for text in (json.dumps(got), json.dumps(council.brief(got))):
        assert "77777" not in text and "Voter X" not in text
    for p, was in zip(got["proposals"], BOOK["proposals"]):
        closed = p["status"] in ("passed", "failed")
        assert p["votes"] is None and [p[k] for k in ("yes", "no", "could_vote", "heads")] == ([was[k] for k in ("yes", "no", "could_vote", "heads")] if closed else [None] * 4)
    d = copy.deepcopy(BOOK)
    d["rules"]["ballots"] = "secret"                             # the rule changed since: a vote keeps its own
    assert council.clean(d)["proposals"] == BOOK["proposals"]


def test_the_lineup_never_says_which_bot_uses_which_model():
    lineup = lambda x: council.clean({**BOOK, "models": x}).get("models")
    assert lineup(["Model C", "model b", "Model A", "Model C"]) == ["Model A", "model b", "Model C"]      # sorted, no repeats
    for bad in (None, [], "Model A", {"101": "Model A"}, [{"pid": 101, "model": "Model A"}], [["Nell", "Model A"]], ["Model A", {"pid": 101}],
                ["Nell: Model A"], ["Nell=Model A"], ["Nell - Model A"], ["Nell, Model A"], ["Model A (Nell)"], ["Model A"] * 17, [101]):
        assert "models" not in council.clean({**BOOK, "models": bad}), bad

    def tag(x):
        if isinstance(x, dict):
            return {**{k: tag(v) for k, v in x.items()}, **{k: "SECRET-7B" for k in ("model", "Model", "models", "model_name", "llm")}}
        return [tag(v) for v in x] if isinstance(x, list) else x
    got = council.clean(tag(BOOK))
    assert "SECRET-7B" not in json.dumps(got) and "SECRET-7B" not in json.dumps(council.brief(got)) and "models" not in council.brief(council.clean(BOOK))
    seat = {"pid": 101, "name": "Andy"}
    for event in diplomacy.EVENTS:
        e = diplomacy.entry(tag({"kind": "diplomacy", "event": event, "game": 7, "text": "hi", **seat, "pacts": [{**seat, "terms": "both"}], "dropped": [seat], "victims": [seat],
                                 "result": {"cooperation": 0.5, "winners": [seat]}}))
        assert e and "SECRET-7B" not in json.dumps(e), event
    assert diplomacy.entry({"kind": "diplomacy", "event": "pacts", "game": 7, "text": "x", "pacts": [{**seat, "terms": "both"}]})["pacts"] == [{**seat, "terms": "both"}]


def test_a_debate_lets_nothing_else_out():
    def spoil(x):
        if isinstance(x, dict):
            return {**{k: spoil(v) for k, v in x.items()}, "leak": "LEAK", "votes_so_far": {"text": "LEAK"}}
        return [spoil(v) for v in x] + ["LEAK", {"leak": "LEAK"}, None, 5] if isinstance(x, list) else x
    got = council.clean(spoil(LIVE))
    assert "LEAK" not in json.dumps(got) and "LEAK" not in json.dumps(council.brief(got))
    assert [p.get("session") and p["session"]["debate"] for p in got["proposals"]] == [p.get("session") and p["session"]["debate"] for p in LIVE["proposals"]]
    assert got["queue"] == LIVE["queue"] and got["groups"] == LIVE["groups"]
    for path in (("stage",), ("ended",), ("chair",), ("seconded_by",), ("debate",), ("debate", 0, "side"), ("debate", 0, "text"), ("debate", 0, "seq"),
                 ("amendment",), ("amendment", "accepted"), ("amendment", "by"), ("amendment", "seq"), ("amendment", "lever"), ("original",)):
        for bad in ({"x": "LEAK"}, ["LEAK"], "LEAK LEAK" if path[-1] != "text" else {"LEAK": 1}):
            d = copy.deepcopy(LIVE)
            at = d["proposals"][-2]["session"]
            for k in path[:-1]:
                at = at[k]
            at[path[-1]] = bad
            assert "LEAK" not in json.dumps(council.clean(d)), (path, bad)
    d = copy.deepcopy(LIVE)
    d["proposals"][-1]["session"]["debate"] = [{"pid": 1, "name": "A", "side": "for", "day": 1, "seq": i, "text": "x" * 900} for i in range(99)]
    d["queue"] = d["queue"] * 40
    d["proposals"][-2]["ballots"] = d["proposals"][-1]["ballots"] = "secret"     # a secret ballot has no roll call, open or closed
    got = council.clean(d)
    assert len(got["proposals"][-1]["session"]["debate"]) == council.SPEECHES and len(got["proposals"][-1]["session"]["debate"][0]["text"]) == council.SPEECH and len(got["queue"]) == council.QUEUE
    assert got["proposals"][-2]["votes"] is None and got["proposals"][-2]["yes"] == LIVE["proposals"][-2]["yes"]
    assert got["proposals"][-1]["votes"] is None and got["proposals"][-1]["yes"] is None and '"weight"' not in json.dumps(council.brief(got))


def test_who_suggested_it():
    d = copy.deepcopy(LIVE)
    d["laws"] = copy.deepcopy(BOOK["laws"])
    law, p = d["laws"][0], d["proposals"][0]
    law["suggested_by"] = p["suggested_by"] = {"name": " Reader\n\u0007 One ", "leak": "LEAK"}
    got = council.clean(d)
    assert got["laws"][0]["suggested_by"] == got["proposals"][0]["suggested_by"] == {"name": "Reader One"} and "LEAK" not in json.dumps(got)
    assert sum("suggested_by" in x for x in got["laws"] + got["proposals"]) == 2       # absent on everything else
    p["suggested_by"] = {"name": "x" * 99}
    assert council.clean(d)["proposals"][0]["suggested_by"] == {"name": "x" * 30}
    for bad in (None, "LEAK", ["LEAK"], {"name": {"x": "LEAK"}}, {"name": " "}, {"pid": 5}):
        p["suggested_by"] = bad
        got = council.clean(d)
        assert "suggested_by" not in got["proposals"][0] and "LEAK" not in json.dumps(got), bad


def test_event_and_size():
    assert council.event('{"type": "board"}') is None and council.event("") is None
    assert council.event(json.dumps({"type": "chat", "line": {"text": "council", "council": 1}})) is None
    assert council.event(push(BOOK)) == BOOK
    assert council.event(push({"format": 1})) is False
    assert council.event(push({**BOOK, "x": "y" * council.MAX_BYTES})) is False


def test_council_news_is_one_line_of_text():
    e = diplomacy.entry({"kind": "diplomacy", "event": "vote", "game": 7, "turn": 3, "day": 1, "pid": 101, "name": "Andy", "co": "Andy", "text": "puts to\nthe vote",
                         "to": ["x"], "pacts": [{"leak": 1}], "result": {"leak": 1}, "leak": 1})
    assert e == {"kind": "diplomacy", "event": "vote", "game": 7, "turn": 3, "day": 1, "pid": 101, "name": "Andy", "co": "Andy", "text": "puts to the vote"}
    assert diplomacy.entry({"kind": "diplomacy", "event": "group", "game": 7, "text": "x", "name": {"leak": 1}}) == {"kind": "diplomacy", "event": "group", "game": 7, "text": "x"}
    assert diplomacy.entry({"kind": "diplomacy", "event": "doc", "game": 7, "text": " "}) is None
    assert diplomacy.entry({"kind": "diplomacy", "event": "other", "game": 7, "text": "x"}) is None


def test_ingest_keep_and_serve(tmp_path, monkeypatch):
    from aiohttp.test_utils import TestClient, TestServer
    monkeypatch.setattr(appmod, "EXHIBITION_TOKEN", "s3cret")

    async def get(c, q=""):
        r = await c.get("/exhibition-council.json" + q)
        assert r.status == 200 and r.headers["Access-Control-Allow-Origin"] == "*"
        return await r.json()

    async def run():
        a = appmod.make_app(store=appmod.LocalStore(tmp_path), background=False)
        async with TestClient(TestServer(a)) as c:
            assert await get(c) == {"none": True} and await get(c, "?game=7") == {"none": True}
            assert (await c.post("/exhibition/ingest", data=push(BOOK))).status == 401
            for d, used in ((BOOK, 1), ({**BOOK, "rev": 30, "laws": []}, 1), ({**BOOK, "laws": []}, 1), ({**BOOK, "rev": None}, 0)):
                assert (await (await c.post("/exhibition/ingest", data=push(d), headers=AUTH)).json())["used"] == used
            assert await get(c) == BOOK and await get(c, "?game=7") == BOOK      # an older or equal rev changes nothing
            assert await get(c, "?game=7&have=31") == {"game": 7, "rev": 31, "same": True}
            b = await get(c, "?brief=1")
            assert b["open"]["id"] == 8 and b["law"]["id"] == 4 and "laws" not in b and "documents" not in b
            assert (await c.get("/exhibition-council.json?game=../x")).status == 400
            newer = {**BOOK, "rev": 32, "day": 10}
            await c.post("/exhibition/ingest", data=push(newer) + "\n" + push({**BOOK, "game": 8, "rev": 1}), headers=AUTH)
            assert (await get(c, "?game=7"))["day"] == 10 and (await get(c))["game"] == 8
            line = {"kind": "diplomacy", "event": "vote", "game": 7, "day": 9, "text": "New law 4, \"Press person_one\" (4 to 0)"}
            assert (await (await c.post("/exhibition/ingest", data=json.dumps({"type": "chat", "line": line}), headers=AUTH)).json())["used"] == 1
            assert (await (await c.get("/exhibition-diplomacy.json?game=7")).json())["entries"][0]["event"] == "vote"
            for path in ("/laws", "/laws/7", "/laws/7/doc/1", "/laws.js", "/laws-core.js"):
                assert (await c.get(path)).status == 200
        a = appmod.make_app(store=appmod.LocalStore(tmp_path), background=False)    # a restart
        async with TestClient(TestServer(a)) as c:
            assert (await get(c, "?game=7"))["day"] == 10 and (await get(c))["game"] == 8
            await c.post("/exhibition/ingest", data=push(BOOK), headers=AUTH)       # an old book sent late
            assert (await get(c, "?game=7"))["rev"] == 32
    asyncio.run(run())


def test_a_failed_save_is_tried_again_and_a_damaged_file_is_replaced():
    class Store:
        d, fail = {"council/7.json": "{"}, 1

        def read(self, name):
            return self.d.get(name)

        def write(self, name, text):
            if self.fail:
                self.fail -= 1
                raise OSError("429")
            self.d[name] = text
    st = Store()
    b = council.Books(st, save_s=60, log=lambda *a: None)
    assert b.put(BOOK) and not b.put(BOOK)
    b.save(); b.save()
    b.timer and b.timer.cancel()
    assert json.loads(st.d["council/7.json"]) == BOOK and json.loads(st.d["council/index.json"]) == [7]


def test_a_motion_in_line_shows_its_text_and_when_it_is_due():
    q = {"title": "Two Roads", "by": {"pid": 1, "name": "Andy", "co": "Andy"}, "day": 2, "kind": "document", "text": "Settle who takes which side."}
    got = council.clean({**copy.deepcopy(LIVE), "queue": [q], "next_at": 1798252000})
    assert got["queue"] == [q] and got["next_at"] == 1798252000
    for bad in ("soon", None, {"x": 1}, True, -5):
        assert council.clean({**copy.deepcopy(LIVE), "queue": [q], "next_at": bad}).get("next_at") in (None,), bad
    assert "next_at" not in council.clean({**copy.deepcopy(LIVE), "queue": [], "next_at": 1798252000})
    odd = council.clean({**copy.deepcopy(LIVE), "queue": [{**q, "text": {"x": 1}, "kind": ["y"], "leak": "LEAK"}]})["queue"][0]
    assert set(odd) == {"title", "by", "day"}

