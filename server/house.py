"""The House: a small, public win-probability model for Arena games.

win_probs(board, units_table, terrain_table) reads one Arena board (a libaw storyboard turn, or its
"start" state on its own) and returns {team_key: probability}, summing to 1. The Arena Market's
market maker is repriced to these numbers at each turn end, so the model aims to be calibrated
rather than sharp: a handful of features per team, scored linearly and turned into probabilities
with a softmax over the teams (a conditional logit, so any number of teams of any size works).

team_key is players[].team when a board has teams (Arena boards do: "A", "B"), else the player's
id as a string. team_members(board) maps each team_key to its player ids.

Features, per team (a team's seats are summed; eliminated players count for nothing):
  asset        log(army value + funds + 1000), army value = sum of unit cost x hp/100
               (hp is libaw's 0-100, the mean of hi and lo). Funds count the day's income of
               players still to move this day (funds_per_property x their income properties):
               a board is read as a turn starts, when the player to move has just been paid and
               the players after it have not, so without it the earlier seats look richer (every
               map opened near 97% for the first team).
  props        log(1 + properties owned), properties = HQ, City, Base, Airport, Port, Com Tower, Lab
  units        log(1 + units owned)
  asset_t      asset x (day / max_days)
  props_t      props x (day / max_days)   (later in the game, and near the day limit, where most
                                           properties wins, the same lead is worth more)
Only differences between teams matter (softmax), so a feature common to every team cancels.

Every feature is scaled by early(): 0 on day 1, full from day FULL_DAY. What a board shows in the first
days is mostly turn order (who has built this turn, and the extra starting unit many maps give the later
player), not who is winning: unscaled, that one Infantry put the second side above 80% before a move.

Standard library only. Coefficients below were fit by tools/fit_house.py (see COEF_NOTE).
"""

import math

# --- fitted coefficients (tools/fit_house.py; see COEF_NOTE) -------------------------------
FEATURES = ("asset", "props", "units", "asset_t", "props_t")
# Fit 2026-12-13 by tools/fit_house.py on the Arena's finished games, sampled every 3rd turn plus
# each game's last turn, trained on the 1v1 maps and Golden Eye only (165 games, 3,327 turns: 95
# 1v1 games, 2 of them draws, and 70 Golden Eye; draws as 50/50; each game weighted the same).
# Past games ran to day 30; the blitz rotation's day 20 enters only through day / max_days.
# 5-fold holdout by game (out of fold), log loss / Brier vs an even split:
#   all      0.372 / 0.120   (even 0.693 / 0.247)
#   1v1      0.413 / 0.130   (even 0.693 / 0.243)
#   Golden   0.340 / 0.113   (even 0.693 / 0.250)
# Calibration is close in the middle and a little underconfident at the ends (0.1-0.2: predicted
# 0.15, happened 0.05; 0.8-0.9: predicted 0.86, happened 0.95), which suits a market maker.
COEF = {
    "asset": 3.6076,
    "props": 2.4459,
    "units": 2.3790,
    "asset_t": 1.4575,
    "props_t": 0.7595,
}
COEF_NOTE = "fit 2026-12-13, 165 Arena games (1v1 + Golden Eye), 3,327 turns; holdout log loss 0.372, Brier 0.120"

# early(), added 2026-12-31 with COEF as it was. FULL_DAY was chosen on Arena games before 2026-12-23;
# log loss on 706 later ones, before -> after: turn 1 1.041 -> 0.693, rest of days 1-2 0.750 -> 0.694,
# days 3-5 0.772 -> 0.702, days 6-9 0.594 -> 0.591, the same from day 8 on.
FULL_DAY = 8

EPS = 0.02           # each team keeps at least about this much (spread over the other teams)
DEFAULT_MAX_DAYS = 20
PROPERTY_KINDS = frozenset({"HQ", "City", "Base", "Airport", "Port", "ComTower", "Lab"})
INCOME_KINDS = frozenset({"HQ", "City", "Base", "Airport", "Port", "Megabase"})   # libaw's is_income_property


def _state(board):
    if not isinstance(board, dict):
        return {}
    s = board.get("start")
    return s if isinstance(s, dict) else board


def _num(v, default=0.0):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return default
    return f if math.isfinite(f) else default


def _pid(v):
    """A player id as a string ("1"), or None."""
    if v is None or v is False:
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    s = str(v).strip()
    return s if s and s not in ("0", "None") else None


def _teams(state):
    """{pid: team_key} and the set of eliminated pids, from players[]."""
    team_of, out = {}, set()
    for p in state.get("players") or []:
        if not isinstance(p, dict):
            continue
        pid = _pid(p.get("id"))
        if pid is None:
            continue
        t = p.get("team")
        team_of[pid] = str(t) if t not in (None, "") else pid
        if p.get("eliminated"):
            out.add(pid)
    return team_of, out


def team_members(board):
    """{team_key: [player ids as strings]}."""
    team_of, _ = _teams(_state(board))
    out = {}
    for pid, t in team_of.items():
        out.setdefault(t, []).append(pid)
    return out


def _hp(u):
    hp = u.get("hp")
    if isinstance(hp, dict):
        hi, lo = hp.get("hi"), hp.get("lo")
        vals = [_num(x, None) for x in (hi, lo) if _num(x, None) is not None]
        h = sum(vals) / len(vals) if vals else 100.0
    else:
        h = _num(hp, 100.0)
    return min(max(h, 0.0), 100.0)


def _cost(kind, units_table):
    row = (units_table or {}).get(kind) if kind is not None else None
    return _num(row.get("cost"), 0.0) if isinstance(row, dict) else 0.0


def _building_kind(terrain, terrain_table):
    row = (terrain_table or {}).get(str(terrain)) if terrain is not None else None
    return row.get("building") if isinstance(row, dict) else None


def _day_frac(board, state):
    ex = board.get("exhibition") if isinstance(board, dict) else None
    ex = ex if isinstance(ex, dict) else {}
    rules = ex.get("rules") if isinstance(ex.get("rules"), dict) else {}
    max_days = _num(ex.get("max_days") or rules.get("max_days"), 0.0) or DEFAULT_MAX_DAYS
    day = _num(state.get("day") if state.get("day") is not None else board.get("day"), 1.0)
    return min(max(day / max_days, 0.0), 1.0)


def early(board, state):
    """How much a lead counts on this day: 0 on day 1, rising evenly to 1 on FULL_DAY and after. A board
    that doesn't say its day counts in full."""
    day = state.get("day") if state.get("day") is not None else board.get("day")
    return min(max((_num(day, FULL_DAY) - 1) / (FULL_DAY - 1), 0.0), 1.0)


def _still_to_move(state, eliminated):
    """Player ids (strings) after the current player in this day's turn order: not yet paid today."""
    players = [p for p in state.get("players") or [] if isinstance(p, dict) and _pid(p.get("id")) is not None]
    cur = _pid(state.get("current"))
    order = sorted(range(len(players)), key=lambda i: (_num(players[i].get("order"), i), i))
    pids = [_pid(players[i].get("id")) for i in order]
    if cur not in pids:
        return set()
    return {pid for pid in pids[pids.index(cur) + 1:] if pid not in eliminated}


def team_features(board, units_table, terrain_table):
    """{team_key: {feature: value}} for the teams on the board, plus the set of teams out of the
    game (every player eliminated). Raw per-team numbers are under "_raw"."""
    state = _state(board)
    team_of, eliminated = _teams(state)
    raw = {t: {"army": 0.0, "funds": 0.0, "props": 0, "units": 0} for t in set(team_of.values())}

    def team(owner):
        pid = _pid(owner)
        if pid is None or pid in eliminated:
            return None
        t = team_of.get(pid)
        if t is None:            # an owner missing from players[]: its own team
            t = team_of[pid] = pid
            raw[t] = {"army": 0.0, "funds": 0.0, "props": 0, "units": 0}
        return t

    for p in state.get("players") or []:
        if isinstance(p, dict):
            t = team(p.get("id"))
            if t is not None:
                raw[t]["funds"] += max(_num(p.get("funds")), 0.0)
    units = state.get("units") or {}
    for u in (units.values() if isinstance(units, dict) else units):
        if not isinstance(u, dict):
            continue
        t = team(u.get("owner"))
        if t is not None:
            raw[t]["army"] += _cost(u.get("kind"), units_table) * _hp(u) / 100.0
            raw[t]["units"] += 1
    unpaid = _still_to_move(state, eliminated)
    per_prop = max(_num(state.get("funds_per_property"), 1000.0), 0.0)
    for b in state.get("buildings") or []:
        info = b[2] if isinstance(b, (list, tuple)) and len(b) >= 3 else b
        if not isinstance(info, dict):
            continue
        kind = _building_kind(info.get("terrain"), terrain_table)
        t = team(info.get("owner")) if kind in PROPERTY_KINDS or kind in INCOME_KINDS else None
        if t is None:
            continue
        if kind in PROPERTY_KINDS:
            raw[t]["props"] += 1
        if kind in INCOME_KINDS and _pid(info.get("owner")) in unpaid:
            raw[t]["funds"] += per_prop

    out_teams = {t for t in raw if all(pid in eliminated for pid, tt in team_of.items() if tt == t)}
    frac, e = _day_frac(board, state), early(board, state)
    feats = {}
    for t, r in raw.items():
        if t in out_teams:
            continue
        asset = math.log(r["army"] + r["funds"] + 1000.0)
        feats[t] = {
            "asset": asset * e,
            "props": math.log1p(r["props"]) * e,
            "units": math.log1p(r["units"]) * e,
            "asset_t": asset * frac * e,
            "props_t": math.log1p(r["props"]) * frac * e,
            "_raw": dict(r, frac=frac),
        }
    return feats, out_teams


def _softmax(scores):
    m = max(scores.values())
    e = {t: math.exp(s - m) for t, s in scores.items()}
    z = sum(e.values())
    return {t: v / z for t, v in e.items()}


def _clamp(p):
    """Mix toward uniform so every team keeps at least EPS/(K-1); still sums to 1."""
    k = len(p)
    if k < 2:
        return {t: 1.0 for t in p}
    eps = EPS / (k - 1)
    return {t: eps + (1.0 - k * eps) * v for t, v in p.items()}


def win_probs(board, units_table, terrain_table, coef=None):
    """{team_key: probability} for the board, summing to 1 (empty if the board has no players)."""
    coef = COEF if coef is None else coef
    state = _state(board)
    team_of, _ = _teams(state)
    teams = sorted(set(team_of.values()))
    if not teams:
        return {}
    over = board.get("over") if isinstance(board, dict) else None
    if isinstance(over, dict):           # finished: the result, kept inside the clamp
        won = {team_of.get(_pid(w)) for w in over.get("winners") or []} - {None}
        won = won or set(teams)          # a draw: even
        return _clamp({t: (1.0 / len(won) if t in won else 0.0) for t in teams})
    feats, out_teams = team_features(board, units_table, terrain_table)
    if not feats:
        return _clamp({t: 1.0 / len(teams) for t in teams})
    scores = {t: sum(coef.get(k, 0.0) * f[k] for k in FEATURES) for t, f in feats.items()}
    p = _softmax(scores)
    p.update({t: 0.0 for t in teams if t not in p})
    for t in out_teams:
        p.setdefault(t, 0.0)
    return _clamp(p)
