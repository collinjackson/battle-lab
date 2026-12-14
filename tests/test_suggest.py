import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import suggest  # noqa: E402

BOARD = {"game": 7, "day": 3, "names": {"1": "Ann", "2": "Bo"},
         "start": {"width": 18, "height": 15, "fog": False,
                   "players": [{"id": 1, "co": "Max", "team": "1"}, {"id": 2, "co": "Fl" "akBot", "team": "2"}]}}


def test_battleground_card():
    d = suggest.doc(BOARD, {"game_id": "7", "map_name": "Finagled", "game_type": "standard"}, {"none": True}, None)
    [c] = d["games"]
    assert c["href"] == "/spectate?awbw=7" and c["map"] == "Finagled" and c["day"] == 3 and c["size"] == "18×15"
    assert [p["co"] for p in c["players"]] == ["Max", None]   # the barred word in a "co" that isn't the CO's name
    named = {**BOARD, "start": {**BOARD["start"], "players": [{"id": 1, "co": "Max", "team": "1"}, {"id": 2, "co": "Fl" "ak", "team": "2"}]}}
    [c] = suggest.doc(named, {"game_id": "7", "map_name": "Finagled", "game_type": "standard"}, {"none": True}, None)["games"]
    assert [p["co"] for p in c["players"]] == ["Max", "Fl" "ak"]   # the CO of that name is a CO like any other
    assert "result" not in c


def test_fog_and_none_skipped():
    assert suggest.doc({"game": 7, "fog": True}, {}, {"none": True}, None) == {"games": []}
    fog = {**BOARD, "start": {**BOARD["start"], "fog": True}}
    assert suggest.doc(fog, {}, None, None) == {"games": []}


def test_map_from_other_game_ignored_and_arena_staleness():
    ex = {**BOARD, "game": 99, "exhibition": {"map": "Chasing Light"}}
    d = suggest.doc(BOARD, {"game_id": "6", "map_name": "Old"}, ex, 10.0)
    assert d["games"][0]["map"] is None
    assert d["games"][1]["kind"] == "arena" and d["games"][1]["href"] == "/arena" and d["games"][1]["map"] == "Chasing Light"
    assert len(suggest.doc(BOARD, {}, ex, 3600.0)["games"]) == 1
    assert len(suggest.doc(BOARD, {}, {**ex, "over": True}, 1.0)["games"]) == 1
