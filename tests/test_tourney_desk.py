"""desk/tourney_desk.py: one pick per tournament game, one result line. Made-up players; no network."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "desk"))
import tourney_desk as td  # noqa: E402


def game(gid, **kw):
    return {"awbw": gid, "players": [{"name": "Alpha", "co": "Sami"}, {"name": "Bravo", "co": "Max"}], "day": 4, "tier": "T2", "map": "Test Map",
            "board": {"Alpha": {"funds": 3000, "army": 20000, "units": 9, "props": 12, "co": "Sami", "power": "power ready"},
                      "Bravo": {"funds": 1000, "army": 15000, "units": 8, "props": 11, "co": "Max", "power": None}},
            "odds": {"Alpha": 0.6, "Bravo": 0.4}, "over": False, **kw}


def run(doc, st, calls):
    said, posted = [], []
    td.tick(doc, st, lambda g: calls.append(g["awbw"]) or ("Alpha", "Alpha has more army value and Sami's power is ready."),
            said.append, lambda g, w, r: posted.append((g["awbw"], w)))
    return said, posted


def test_one_pick_per_game_then_one_result_line():
    st, calls = {}, []
    doc = {"on": True, "name": "Test Cup", "games": [game(11), game(12, board=None)]}
    said, posted = run(doc, st, calls)
    assert calls == [11] and posted == [(11, "Alpha")]   # no board yet: no pick
    assert said == ["Test Cup: Alpha (Sami) vs Bravo (Max), day 4. Pick: Alpha. Alpha has more army value and Sami's power is ready."]
    assert run(doc, st, calls) == ([], []) and calls == [11]   # never twice
    doc["games"][0].update(over=True, winner="Bravo", day=9)
    said, _ = run(doc, st, calls)
    assert said == ["Bravo wins Alpha vs Bravo on day 9. The desk picked Alpha: wrong."]
    assert run(doc, st, calls)[0] == []


def test_off_fog_or_a_game_already_over_says_nothing():
    st, calls = {}, []
    assert run({"on": False}, st, calls) == ([], [])
    assert run({"on": True, "fog": True, "games": [game(11)]}, st, calls) == ([], [])
    assert run({"on": True, "games": [game(11, over=True, winner="Alpha")]}, st, calls) == ([], [])
    assert calls == []


def test_briefing_uses_board_figures_and_usernames():
    b = td.briefing("Test Cup", game(11))
    assert "Alpha (CO Sami): funds 3000, army value 20000, units 9, properties 12, power ready; board model's chance 60%" in b
    assert "Map: Test Map (tier T2)" in b and "Day 4" in b
