import asyncio, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import app as appmod  # noqa: E402
import campaign_board as cb  # noqa: E402


def run(n=3):
    return {"mission": "hard-rain", "log": [[{"type": "end_turn"}, i] for i in range(n)]}


def body(run_, day=13, name="Ada"):
    return json.dumps({"run": run_, "day": day, "name": name}).encode()


def board(tmp_path, verdict, t=None):
    t = t or [1_000_000.0]
    async def verify(r):
        return verdict(r)
    return cb.Board(appmod.LocalStore(tmp_path), verify, clock=lambda: t[0], log=lambda *a: None), t


def test_a_replayed_win_on_the_claimed_day_is_kept(tmp_path):
    b, _ = board(tmp_path, lambda r: {"ok": True, "won": True, "day": 13})
    st, rep = asyncio.run(b.submit(body(run(), 13)))
    assert (st, rep["ok"], rep["rank"], rep["name"], rep["day"]) == (200, True, 1, "Ada", 13)
    top = asyncio.run(b.top("hard-rain"))
    assert [(e["rank"], e["name"], e["day"]) for e in top] == [(1, "Ada", 13)]


def test_the_page_is_never_trusted(tmp_path):
    # The replay says day 14 (or a loss, or won't replay): nothing is kept, whatever the page claims.
    for verdict in ({"ok": True, "won": True, "day": 14}, {"ok": True, "won": False, "day": 13}, {"ok": False, "error": "x"}):
        b, _ = board(tmp_path, lambda r, v=verdict: v)
        st, rep = asyncio.run(b.submit(body(run(), 13)))
        assert st == 422 and not rep["ok"]
        assert asyncio.run(b.top("hard-rain")) == []
    for bad in (b"nope", json.dumps({"run": run(), "day": "13"}).encode(), json.dumps({"run": {"mission": "x", "log": []}, "day": 3}).encode(),
                json.dumps({"day": 3}).encode(), body(run(), 0), body(run(), True)):
        b, _ = board(tmp_path, lambda r: {"ok": True, "won": True, "day": 3})
        assert asyncio.run(b.submit(bad))[0] == 400
    b, _ = board(tmp_path, lambda r: (_ for _ in ()).throw(RuntimeError("down")))
    assert asyncio.run(b.submit(body(run())))[0] == 503


def test_the_rules_revision_goes_to_the_verifier_and_a_stale_run_is_told_why(tmp_path):
    # The page's revision is passed on (only a whole number; nothing else of the run but mission and log).
    seen = []
    b, _ = board(tmp_path, lambda r: (seen.append(r), {"ok": True, "won": True, "day": 13})[1])
    asyncio.run(b.submit(body(dict(run(), revision=2, extra="x"))))
    asyncio.run(b.submit(body(run(4))))
    asyncio.run(b.submit(body(dict(run(5), revision="2"))))
    asyncio.run(b.submit(body(dict(run(6), revision=True))))
    assert [sorted(r) for r in seen] == [["log", "mission", "revision"], ["log", "mission"], ["log", "mission"], ["log", "mission"]]
    assert seen[0]["revision"] == 2
    # The same game has the same id with or without it (no second entry for one run).
    st, rep = asyncio.run(b.submit(body(run())))
    assert st == 409
    # A run from before the rules changed: refused, with the reason, and nothing kept.
    b, _ = board(tmp_path / "s", lambda r: {"ok": False, "stale": True, "error": "played under another revision of the mission's rules"})
    st, rep = asyncio.run(b.submit(body(run())))
    assert (st, rep["ok"], rep["stale"]) == (422, False, True)
    assert "rules changed" in rep["error"] and "Reload" in rep["error"] and "still yours" in rep["error"]
    assert asyncio.run(b.top("hard-rain")) == []
    # Any other failure to replay stays the plain refusal.
    b, _ = board(tmp_path / "t", lambda r: {"ok": False, "error": "x"})
    assert asyncio.run(b.submit(body(run())))[1] == {"ok": False, "error": "the run didn't replay"}


def test_fewest_days_then_earliest_and_no_repeats(tmp_path):
    days = {1: 13, 2: 12, 3: 12, 4: 14}   # the replayed day, by the record's length
    b, t = board(tmp_path, lambda r: {"ok": True, "won": True, "day": days[len(r["log"])]})
    async def go():
        out = []
        for i, (day, name) in enumerate([(13, "Slow"), (12, "Fast1"), (12, "Fast2"), (14, "Last")]):
            t[0] += 10
            out.append(await b.submit(body(run(i + 1), day, name)))
        again = await b.submit(body(run(2), 12, "Dup"))
        return out, again
    out, again = asyncio.run(go())
    assert [o[1]["rank"] for o in out] == [1, 1, 2, 4]
    assert again[0] == 409
    t[0] += 10
    top = asyncio.run(b.top("hard-rain"))
    assert [(e["name"], e["day"]) for e in top] == [("Fast1", 12), ("Fast2", 12), ("Slow", 13), ("Last", 14)]


def test_names_are_short_clean_and_filtered(tmp_path):
    assert cb.clean_name(None) == "anonymous" and cb.clean_name("") == "anonymous" and cb.clean_name("   ") == "anonymous"
    assert cb.clean_name("  Ada   Lovelace ") == "Ada Lovelace"
    assert cb.clean_name("x" * 60) == "x" * cb.NAME_MAX
    assert cb.clean_name("<b>hi</b> http://x.y") == "bhib httpxy"   # no markup or links survive
    assert cb.clean_name("Sussex") == "Sussex" and cb.clean_name("Grass") == "Grass" and cb.clean_name("Torpedo") == "Torpedo"
    for bad in ("fuuuck", "n1gger", "S e x", "Ass", "p0rn fan", "Moby Dick"):
        assert cb.clean_name(bad) == "anonymous", bad


def test_the_operator_can_hide_an_entry(tmp_path):
    b, t = board(tmp_path, lambda r: {"ok": True, "won": True, "day": 12})
    a = asyncio.run(b.submit(body(run(1), 12, "Rude")))[1]
    t[0] += 10
    asyncio.run(b.submit(body(run(2), 12, "Nice")))
    t[0] += 10
    assert [e["name"] for e in asyncio.run(b.top("hard-rain"))] == ["Rude", "Nice"]
    appmod.LocalStore(tmp_path).write("campaign-board/hidden.json", json.dumps([a["id"]]))
    t[0] += 10
    assert [(e["rank"], e["name"]) for e in asyncio.run(b.top("hard-rain"))] == [(1, "Nice")]
    # The entry is kept, and nothing personal is: ids, names, days and times only.
    doc = json.loads(appmod.LocalStore(tmp_path).read("campaign-board/hard-rain.json"))
    assert len(doc["entries"]) == 2 and all(set(e) == {"id", "name", "day", "at"} for e in doc["entries"])


def test_verification_rate_is_capped(tmp_path):
    b, _ = board(tmp_path, lambda r: {"ok": False})
    codes = [asyncio.run(b.submit(body(run(i + 1))))[0] for i in range(cb.RATE + 2)]
    assert codes[-1] == 429 and codes[0] == 422
