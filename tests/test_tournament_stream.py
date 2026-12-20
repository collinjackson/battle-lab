"""The stream's tournament mode (server/tournament_stream.py). Made-up players; nothing contacts AWBW."""
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import house  # noqa: E402
import tournament_stream as ts  # noqa: E402

UNITS = {"Infantry": {"cost": 1000}, "Tank": {"cost": 7000}}
TERRAIN = {"34": {"building": "City"}, "35": {"building": "Base"}}


def sb(day, a_units, b_units, over=None):
    units = {}
    for i, (owner, kind) in enumerate([(1, k) for k in a_units] + [(2, k) for k in b_units]):
        units[str(i)] = {"id": i, "kind": kind, "owner": owner, "hp": {"hi": 100, "lo": 91}}
    d = {"game": 0, "turn": day, "day": day, "names": {"1": "Alpha", "2": "Bravo"},
         "start": {"day": day, "current": 1, "funds_per_property": 1000,
                   "players": [{"id": 1, "co": "Sami", "funds": 3000, "team": "1", "meter": 0, "cop_cost": 90000, "scop_cost": 270000, "power": "N"},
                               {"id": 2, "co": "Max", "funds": 1000, "team": "2", "meter": 270000, "cop_cost": 270000, "scop_cost": 540000, "power": "N"}],
                   "units": units, "buildings": [[0, 0, {"terrain": 34, "owner": 1}], [1, 0, {"terrain": 35, "owner": 2}]]}}
    if over:
        d["over"] = over
    return d


class FakeTournaments:
    def __init__(self, games, fog=False):
        self.games, self.fog = games, fog

    def doc(self, slug):
        if slug != "winter-test":
            return None
        return {"name": "Winter Test Cup", "rules": {"fog": self.fog}, "games": self.games}


def game(gid, a, b, status="in_progress", **kw):
    return {"awbw": gid, "players": [a, b], "status": status, "tier": "T2", "map": {"name": "Test Map"},
            "awbw_players": [{"name": a, "co": "Sami"}, {"name": b, "co": "Max"}], **kw}


def live_with(**games):
    return SimpleNamespace(games={gid: SimpleNamespace(sbs=dict(enumerate(s))) for gid, s in games.items()})


def stream(games, live, clock=lambda: 1000.0, fog=False):
    return ts.TournamentStream(FakeTournaments(games, fog), live,
                               features=lambda b: house.team_features(b, UNITS, TERRAIN),
                               odds=lambda b: house.win_probs(b, UNITS, TERRAIN), clock=clock)


def test_off_without_a_slug_or_tournament():
    s = stream([], live_with())
    assert s.doc(None) == {"on": False}
    assert s.doc("no-such") == {"on": False}


def test_fog_tournament_shows_nothing():
    d = stream([game(11, "Alpha", "Bravo")], live_with(), fog=True).doc("winter-test")
    assert d["on"] and d["fog"] and d["games"] == [] and d["featured"] is None


def test_live_games_only_with_board_figures_and_odds():
    games = [game(11, "Alpha", "Bravo"), game(12, "Charlie", "Delta", status="not_started"),
             game(13, "Echo", "Foxtrot", status="cancelled"), game(14, "Golf", "Hotel")]
    d = stream(games, live_with(**{"11": [sb(1, ["Infantry"], ["Infantry"]), sb(2, ["Tank"], ["Infantry"])]})).doc("winter-test")
    assert d["name"] == "Winter Test Cup"
    assert [g["awbw"] for g in d["games"]] == [11, 14]
    g = d["games"][0]
    assert g["followed"] and g["day"] == 2 and g["players"][0] == {"name": "Alpha", "co": "Sami"}
    assert g["board"]["Alpha"]["army"] == 6685 and g["board"]["Alpha"]["props"] == 1 and g["board"]["Alpha"]["funds"] == 3000
    assert g["board"]["Bravo"]["power"] == "power ready"
    assert g["odds"]["Alpha"] > g["odds"]["Bravo"]
    assert not d["games"][1]["followed"] and "odds" not in d["games"][1]
    assert d["featured"] == 11   # a followed game ranks before one with no board yet


def test_featured_prefers_closest_odds_then_latest_day():
    live = live_with(**{"11": [sb(3, ["Tank", "Tank"], ["Infantry"])], "14": [sb(2, ["Infantry"], ["Infantry"])]})
    d = stream([game(11, "Alpha", "Bravo"), game(14, "Alpha", "Bravo")], live).doc("winter-test")
    assert d["featured"] == 14


def test_just_ended_game_is_featured_then_dropped():
    now = [1000.0]
    over = {"winners": [2], "losers": [1]}
    live = live_with(**{"11": [sb(5, ["Infantry"], ["Tank"], over=over)], "14": [sb(2, ["Infantry"], ["Infantry"])]})
    s = stream([game(11, "Alpha", "Bravo"), game(14, "Charlie", "Delta")], live, clock=lambda: now[0])
    d = s.doc("winter-test")
    g = next(g for g in d["games"] if g["awbw"] == 11)
    assert g["over"] and g["winner"] == "Bravo" and d["featured"] == 11
    now[0] += ts.JUST_ENDED + 1
    del live.games["11"]   # the follow stops at the game's end; the tournament's state still says in progress
    d = s.doc("winter-test")
    assert d["featured"] == 14 and next(g for g in d["games"] if g["awbw"] == 11)["over"]   # not looped as if live
    now[0] += ts.ENDED_KEPT
    assert [g["awbw"] for g in s.doc("winter-test")["games"]] == [14]


def test_finished_by_tournament_state_without_a_follow():
    d = stream([game(11, "Alpha", "Bravo", status="finished", winner="Alpha")], live_with()).doc("winter-test")
    assert d["games"][0]["over"] and d["games"][0]["winner"] == "Alpha"
    assert d["featured"] == 11
