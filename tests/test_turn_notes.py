"""The public note on a playtest turn that ended early (server/turn_notes.py), and where it goes: the stored
game, the live one, a game from before notes, and the record's "cuts"."""
import asyncio, copy, gzip, json, sys
from pathlib import Path

from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "server"))
sys.path.insert(0, str(HERE))
import playtest as pt  # noqa: E402
import playtest_bots as pb  # noqa: E402
import turn_notes as tn  # noqa: E402
from test_playtest import game  # noqa: E402
from test_playtest_bots import ENTRY, USER, setup  # noqa: E402

SECRET = "SECRET https://x.invalid/?t=1"
START = {"width": 3, "terrain": [28, 29, 1, 33, 1, 1], "fog": False,
         "units": {"5": {"id": 5, "kind": "Lander", "x": 0, "y": 0}, "6": {"id": 6, "kind": "Cruiser", "x": 0, "y": 0}}}
UNLOAD = {"type": "move", "unit_id": 5, "path": [[1, 0], [0, 0]], "then": {"type": "unload", "cargo_id": 9, "to": [1, 0]}}


def row(kind="illegal", action=None, message=SECRET, **k):
    return {**pt.strike_row("0123456789", 0, "stub (A)", kind, message, seat="1", day=1, action=action, state={"gameState": SECRET}), **k}


def test_the_words_are_plain_and_never_the_bots_or_the_referees():
    sea = "tried to unload a unit at sea, which isn't allowed"
    shore = tn.DOES["unload"]
    for a, says in ((UNLOAD, sea), ({**UNLOAD, "path": [[0, 0], [0, 1]]}, sea), ({**UNLOAD, "path": [[0, 0], [1, 0]]}, shore), ({**UNLOAD, "path": []}, sea),
                    ({**UNLOAD, "path": None, "to": [1, 0]}, shore), ({**UNLOAD, "unit_id": 6}, shore), ({**UNLOAD, "path": [["x"]]}, shore), ({**UNLOAD, "path": [[9, 9]]}, shore),
                    ({"type": "build", "unit": SECRET}, "tried to build a unit where or when that isn't allowed"), ({"type": "power"}, "tried to use a CO power that wasn't ready"),
                    ({"type": "move", "then": {"type": SECRET}}, tn.NOT_ALLOWED), ({"type": "move", "then": {"type": [SECRET]}}, tn.NOT_ALLOWED), ({"type": SECRET}, tn.NOT_ALLOWED), (None, tn.NOT_ALLOWED), ([SECRET], tn.NOT_ALLOWED)):
        assert tn.why(row(action=a), START) == says, a
    assert tn.why(row(action=UNLOAD), START, hide=True) == tn.NOT_ALLOWED
    for kind, msg, says in (("late", "no answer in time", "didn't answer in time"), ("error", "status 500", "answered with an error"), ("error", "not an action", "sent an answer that isn't an action"),
                            ("error", "unreachable", "couldn't be reached"), ("error", SECRET, "couldn't be reached")):
        assert tn.why(row(kind, message=msg), START) == says


def test_a_strike_goes_on_its_own_turn_only():
    doc = {"turns": [{"day": d, "player": p, "start": copy.deepcopy(START), "steps": []} for d in (1, 2) for p in (1, 2)]}
    ref = lambda t, s=2: {"game": "x", "turn": t, "step": s}   # noqa: E731
    rows = [row(action=UNLOAD, ref=ref(0)), row("late", ref=ref(0)), row("late", seat="2", day=2), row("late", ref=ref(1)), row("late", ref=ref(99)), row("late", day=9), row("late", seat=None)]
    cuts, any_note = tn.annotate(doc, rows)
    assert any_note
    assert cuts == [{"turn": 0, "day": 1, "seat": "1"}, {"turn": 3, "day": 2, "seat": "2"}]
    assert doc["turns"][0]["cut"] == {"kind": "illegal", "why": "tried to unload a unit at sea, which isn't allowed", "step": 2}
    assert doc["turns"][3]["cut"] == {"kind": "late", "why": "didn't answer in time", "step": None} and "SECRET" not in json.dumps(doc)
    fog = {"turns": [{"day": 1, "player": 1, "start": {**START, "fog": True}, "steps": []}]}
    tn.annotate(fog, [row(action=UNLOAD)], live=True)
    assert fog["turns"][0]["cut"]["why"] == tn.NOT_ALLOWED
    tn.annotate(fog, [row(action=UNLOAD)])
    assert "at sea" in fog["turns"][0]["cut"]["why"]
    assert tn.noted(b"junk", rows) == (b"junk", []) and tn.annotate([], rows) == ([], False)


def test_a_replaced_move_is_noted_and_doesnt_cut_the_turn():
    def doc():
        return {"turns": [{"day": 1, "player": 1, "start": copy.deepcopy(START), "steps": []}]}
    def strike(did, steps):
        return {**pt.strike_row("0123456789", 0, "stub", "illegal", SECRET, seat="1", day=1, turn=0, step=steps, action=UNLOAD), "did": did, "story_step": steps}
    d = doc()
    for _ in range(2):   # noted again: the same notes, once
        assert tn.annotate(d, [strike("waited", 3), strike("ignored", None)]) == ([], True)
    why = "tried to unload a unit at sea, which isn't allowed"
    assert d["turns"][0]["swaps"] == [{"kind": "illegal", "why": why, "step": 3, "did": "waited", "at": 3, "unit": 5}, {"kind": "illegal", "why": why, "step": None, "did": "ignored", "at": None}]
    assert "cut" not in d["turns"][0]
    d = doc()
    cuts, _ = tn.annotate(d, [strike("waited", 1), strike("ended", 2)])
    assert len(cuts) == 1 and len(d["turns"][0]["swaps"]) == 1 and d["turns"][0]["cut"]["step"] == 2
    data, cuts = tn.noted(gzip.compress(json.dumps(doc()).encode()), [strike("waited", 1)])
    assert cuts == [] and json.loads(gzip.decompress(data))["turns"][0]["swaps"]


def test_notes_reach_the_replay_and_the_record(tmp_path):
    async def go():
        p, t, reg = setup(tmp_path)
        reg.upsert(ENTRY)
        doc = json.loads(gzip.decompress(game("1")))
        for x in doc["turns"]:
            x.setdefault("player", 1), x.setdefault("day", x["start"].get("day", 1))
        data, day, seat = gzip.compress(json.dumps(doc).encode()), doc["turns"][0]["day"], str(doc["turns"][0]["player"])
        rec, err = await p.create(USER, "1.1.1.1", {"map": "7", "bot": "stub", "games": 4, "cos": ["Andy", "Sami"]})
        assert err is None
        pid, stored = rec["id"], lambda n: json.loads(gzip.decompress(p.store.read_bytes(f"playtest/g/{pid}-{n}.json.gz")))
        s = p.get(pid)["slots"]
        mine = lambda n, **k: {**row("late", message="no answer in time"), "game": n, "seat": seat, "day": day, **k}   # noqa: E731
        want = [{"turn": 0, "day": day, "seat": seat}]

        # A hosted game: its strikes come with the game, live and at its end, before they're in the log.
        s[0].update(state="claimed", by="hosted", at=int(t[0]))
        assert (await p.progress(pid, 0, data, strikes=[mine(0)]))[0] and s[0]["cuts"] == want and stored(0)["turns"][0]["cut"]["why"] == "didn't answer in time"
        assert p.public(p.get(pid))["slots"][0]["cuts"] == want
        assert (await p.result(pid, 0, data, strikes=[mine(0)]))[0] and stored(0)["turns"][0]["cut"]["kind"] == "late"

        # A worker's: from the log, only this try's.
        s[1].update(state="claimed", by="offline", at=int(t[0]))
        await p.log_strikes(pid, 1, [mine(1, at=int(t[0]) - 500)])
        await p.progress(pid, 1, data)
        assert s[1]["cuts"] == [] and "cut" not in stored(1)["turns"][0]
        await p.log_strikes(pid, 1, [mine(1, at=int(t[0]) + 5)])
        await p.progress(pid, 1, data)
        assert s[1]["cuts"] == want
        assert (await p.result(pid, 1, data))[0] and stored(1)["turns"][0]["cut"] and "cut" not in json.dumps(p.public(p.get(pid))["slots"][2:])

        # Games from before notes: the record learns of them once, the route adds the notes, the stored game stays.
        s[2].update(state="done", by="hosted", at=int(t[0]), stats=s[0]["stats"])
        s[3].update(state="done", by="offline", at=int(t[0]), tries=1, stats=s[0]["stats"])   # played twice: whose strikes, nobody knows
        for n in (2, 3):
            p.store.write_bytes(f"playtest/g/{pid}-{n}.json.gz", data)
        await p.log_strikes(pid, 2, [mine(2, at=int(t[0]) - 500, kind="error"), mine(2, at=int(t[0]) + 1), mine(3, at=int(t[0]))])
        a = web.Application()
        pt.routes(a, p, lambda r: None, worker_token="w")
        async with TestClient(TestServer(a)) as c:
            pub = await (await c.get(f"/playtest/api/p/{pid}.json")).json()
            assert [x.get("cuts") for x in pub["slots"]] == [want, want, want, None] and "no answer in time" not in json.dumps(pub) and "cuts_from_log" not in json.dumps(pub)
            got = [(await (await c.get(f"/playtest/api/p/{pid}/game/{n}.json")).json())["turns"][0].get("cut") for n in range(4)]
            assert [x and x["kind"] for x in got] == ["late", "late", "late", None]
        assert "cut" not in stored(2)["turns"][0] and json.loads(p.store.read(f"playtest/p/{pid}.json"))["slots"][3]["cuts"] == []
    asyncio.run(go())


def test_a_connected_bot_is_late_or_unreachable(tmp_path, monkeypatch):
    async def go():
        p, t, reg = setup(tmp_path)
        monkeypatch.setattr(pb, "GRACE_S", 0.05)
        run = pb.HostedRunner(p, reg, "x", 0, None, pb.Tokens(), {}, {}, {}, log=lambda *a: None)
        e = {**ENTRY, "mode": "connect", "think_ms": 100}
        assert await run._ask_worker(e, None, {}) == (None, "unreachable")          # nobody ever polled
        run.conn("stub").polled = pb.time.time() - pb.HEALTH_TTL - 5
        assert await run._ask_worker(e, None, {}) == (None, "unreachable")          # gone a while
        run.conn("stub").polled = pb.time.time()
        assert await run._ask_worker(e, None, {}) == (None, "no answer in time")    # here, and slow
        ask = asyncio.ensure_future(run._ask_worker(e, None, {}))
        while not await run.poll(e, 0.02):
            pass
        run.conn("stub").polled = 0.0                                               # it took the request, then thought past HEALTH_TTL
        assert await ask == (None, "no answer in time") and not run.conn("stub").taken
    asyncio.run(go())
