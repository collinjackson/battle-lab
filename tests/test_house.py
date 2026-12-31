import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import house  # noqa: E402

UNITS = {"Infantry": {"cost": 1000}, "Tank": {"cost": 7000}, "Md.Tank": {"cost": 16000}}
TERRAIN = {"1": {"name": "Plain"}, "34": {"name": "Neutral City", "building": "City"},
           "35": {"name": "HQ", "building": "HQ"}, "36": {"name": "Base", "building": "Base"},
           "111": {"name": "Missile Silo", "building": "Missile"}}


def unit(i, kind, owner, hp=100):
    return {"id": i, "kind": kind, "owner": owner, "hp": {"hi": hp, "lo": hp}, "x": i, "y": 0, "carried_by": None}


def board(units=(), buildings=(), players=None, day=5, max_days=20, current=None):
    players = players or [{"id": 1, "team": "A", "funds": 0}, {"id": 2, "team": "B", "funds": 0}]
    b = {"game": 1, "day": day,
         "exhibition": {"map": "Celeste", "max_days": max_days, "rules": {"max_days": max_days}},
         "start": {"day": day, "players": players,
                   "units": {str(u["id"]): u for u in units}, "buildings": list(buildings)}}
    if current is not None:
        b["start"]["current"] = current
    return b


def city(x, owner, terrain=34):
    return [x, 9, {"owner": owner, "terrain": terrain, "capture": 20}]


def ok(p):
    assert math.isclose(sum(p.values()), 1.0, abs_tol=1e-9)
    assert all(0.0 < v < 1.0 for v in p.values())


def test_even_board_is_even():
    b = board([unit(1, "Tank", 1), unit(2, "Tank", 2)], [city(0, 1), city(1, 2)])
    p = house.win_probs(b, UNITS, TERRAIN)
    assert set(p) == {"A", "B"}
    ok(p)
    assert math.isclose(p["A"], 0.5, abs_tol=1e-9)


def test_bigger_army_and_more_properties_lead():
    b = board([unit(1, "Md.Tank", 1), unit(2, "Tank", 1), unit(3, "Infantry", 2, hp=40)],
              [city(0, 1), city(1, 1), city(2, 1), city(3, 2)])
    p = house.win_probs(b, UNITS, TERRAIN)
    ok(p)
    assert p["A"] > 0.9
    assert p["A"] <= 1 - house.EPS + 1e-9 and p["B"] >= house.EPS - 1e-9   # clamped


def test_hp_counts_and_non_properties_ignored():
    full = board([unit(1, "Tank", 1), unit(2, "Tank", 2, hp=30)])
    assert house.win_probs(full, UNITS, TERRAIN)["A"] > 0.5
    silo = board([unit(1, "Tank", 1), unit(2, "Tank", 2)], [city(0, 1, terrain=111), city(1, 1, terrain=1)])
    assert math.isclose(house.win_probs(silo, UNITS, TERRAIN)["A"], 0.5, abs_tol=1e-9)


def test_property_lead_counts_more_near_the_day_limit():
    args = ([unit(1, "Tank", 1), unit(2, "Tank", 2)], [city(0, 1), city(1, 1), city(2, 2)])
    early = house.win_probs(board(*args, day=2), UNITS, TERRAIN)["A"]
    late = house.win_probs(board(*args, day=19), UNITS, TERRAIN)["A"]
    assert 0.5 < early < late


def test_teams_aggregate_and_eliminated_players_count_for_nothing():
    players = [{"id": 1, "team": "A", "funds": 0}, {"id": 2, "team": "B", "funds": 0},
               {"id": 3, "team": "B", "funds": 0}, {"id": 4, "team": "A", "funds": 0, "eliminated": True}]
    b = board([unit(1, "Tank", 1), unit(2, "Tank", 2), unit(3, "Tank", 3), unit(4, "Md.Tank", 4)],
              [city(0, 1), city(1, 2), city(2, 3), city(3, 4)], players=players)
    p = house.win_probs(b, UNITS, TERRAIN)
    ok(p)
    assert set(p) == {"A", "B"} and p["B"] > 0.7
    assert house.team_members(b) == {"A": ["1", "4"], "B": ["2", "3"]}


def test_whole_team_eliminated_gets_the_floor():
    players = [{"id": 1, "team": "A"}, {"id": 2, "team": "B", "eliminated": True}]
    p = house.win_probs(board([unit(1, "Tank", 1)], players=players), UNITS, TERRAIN)
    assert math.isclose(p["B"], house.EPS) and math.isclose(p["A"], 1 - house.EPS)


def test_three_teams_and_no_team_field():
    players = [{"id": 1}, {"id": 2}, {"id": 3}]
    b = board([unit(1, "Tank", 1), unit(2, "Tank", 2), unit(3, "Infantry", 3)], players=players)
    p = house.win_probs(b, UNITS, TERRAIN)
    ok(p)
    assert set(p) == {"1", "2", "3"}
    assert math.isclose(p["1"], p["2"]) and p["3"] < p["1"]


def test_finished_board_returns_the_result():
    b = board([unit(1, "Tank", 1)])
    b["over"] = {"winners": ["2"], "losers": ["1"]}
    p = house.win_probs(b, UNITS, TERRAIN)
    assert math.isclose(p["B"], 1 - house.EPS)
    b["over"] = {"winners": [], "losers": []}
    assert math.isclose(house.win_probs(b, UNITS, TERRAIN)["A"], 0.5)


def test_missing_fields_and_bare_state():
    b = board()
    p = house.win_probs(b["start"], UNITS, TERRAIN)          # the state on its own, no exhibition
    assert math.isclose(p["A"], 0.5)
    messy = {"start": {"players": [{"id": 1, "team": "A"}, {"id": "2", "team": "B"}, "junk", {"team": "C"}],
                       "units": {"9": {"kind": "Nope", "owner": 2}, "8": {"owner": None}, "7": "x",
                                 "6": {"kind": "Tank", "owner": "1", "hp": None}},
                       "buildings": [[0, 0, {"owner": 1}], [1], None, [2, 0, {"terrain": 34, "owner": 2}]]}}
    p = house.win_probs(messy, UNITS, TERRAIN)
    ok(p)
    assert set(p) == {"A", "B"}
    assert house.win_probs({}, UNITS, TERRAIN) == {}
    assert house.win_probs({"start": {"players": []}}, None, None) == {}


def test_players_still_to_move_today_count_their_income():
    # Day 1, turn 1 of AABB: only player 1 has been paid. Read as is, team A looked ~97% to win.
    players = [{"id": 1, "team": "A", "funds": 2000, "order": 1}, {"id": 2, "team": "A", "funds": 0, "order": 2},
               {"id": 3, "team": "B", "funds": 0, "order": 3}, {"id": 4, "team": "B", "funds": 0, "order": 4}]
    hqs = [city(0, 1, 35), city(1, 1, 36), city(2, 2, 35), city(3, 2, 36),
           city(4, 3, 35), city(5, 3, 36), city(6, 4, 35), city(7, 4, 36)]
    b = board(buildings=hqs, players=players, day=1, current=1)
    b["start"]["funds_per_property"] = 1000
    assert math.isclose(house.win_probs(b, UNITS, TERRAIN)["A"], 0.5, abs_tol=1e-9)
    # Turn 3: players 1 and 2 have spent their pay, player 3 holds it, player 4 is still owed it.
    b = board([unit(1, "Infantry", 1), unit(2, "Infantry", 1), unit(3, "Infantry", 2), unit(4, "Infantry", 2)],
              hqs, [dict(p, funds=f) for p, f in zip(players, (0, 0, 2000, 0))], day=1, current=3)
    b["start"]["funds_per_property"] = 1000
    raw = {t: f["_raw"] for t, f in house.team_features(b, UNITS, TERRAIN)[0].items()}
    assert (raw["A"]["army"], raw["A"]["funds"], raw["B"]["funds"]) == (4000, 0, 4000)
    # An eliminated player is owed nothing; a bare state (no current player) adds nothing.
    b["start"]["players"][3]["eliminated"] = True
    assert house.team_features(b, UNITS, TERRAIN)[0]["B"]["_raw"]["funds"] == 2000
    b["start"]["players"][3]["eliminated"] = False
    b["start"].pop("current")
    assert house.team_features(b, UNITS, TERRAIN)[0]["B"]["_raw"]["funds"] == 2000


def test_a_starting_board_is_even_whatever_the_later_side_was_given():
    # Many maps give the side that moves later an extra Infantry: it read as 84% to win before a move.
    hqs = [city(0, 1, 35), city(1, 2, 35)]
    start = lambda day: board([unit(1, "Infantry", 2)], hqs, day=day, current=1)   # noqa: E731
    assert math.isclose(house.win_probs(start(1), UNITS, TERRAIN)["B"], 0.5, abs_tol=1e-9)
    by_day = [house.win_probs(start(d), UNITS, TERRAIN)["B"] for d in range(1, 12)]
    assert by_day == sorted(by_day) and by_day[1] < 0.75    # a lead counts more each day


def test_a_lead_counts_in_full_from_full_day():
    st = {"day": house.FULL_DAY}
    assert house.early({}, st) == house.early({}, {"day": 30}) == house.early({}, {}) == 1.0
    assert house.early({"day": 1}, {}) == 0.0 and 0 < house.early({}, {"day": 4}) < 1
    # From there on the odds are the coefficients' own.
    b = board([unit(1, "Tank", 1), unit(2, "Infantry", 2)], [city(0, 1), city(1, 2)], day=house.FULL_DAY)
    z = house.COEF["asset"] + house.COEF["asset_t"] * house.FULL_DAY / 20
    p = 1 / (1 + math.exp(-z * math.log(8000 / 2000)))
    assert math.isclose(house.win_probs(b, UNITS, TERRAIN)["A"], house.EPS + (1 - 2 * house.EPS) * p, abs_tol=1e-9)


def test_an_eliminated_side_loses_even_on_day_one():
    players = [{"id": 1, "team": "A"}, {"id": 2, "team": "B", "eliminated": True}]
    p = house.win_probs(board([unit(1, "Tank", 1)], players=players, day=1), UNITS, TERRAIN)
    assert math.isclose(p["B"], house.EPS)
