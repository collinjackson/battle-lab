#!/usr/bin/env python3
"""Fit the House model (server/house.py) from a local folder of Arena turns.

    python3 tools/fit_house.py DATA_DIR [--units PATH] [--terrain PATH] [--folds 5]

DATA_DIR holds the relay's Arena turns as DATA_DIR/GAME/NNNN.json (libaw storyboards, as kept
under arena-turns/ in the relay's store); a sample is enough (e.g. every 3rd turn of each game
plus its last turn). The data stays out of git. A game counts only if its last turn carries
`over` (the result), and only if it isn't marked no_train (no_train()); a draw (no winners) is a 50/50 target. Each turn is a training row; its
target is 1/len(winning teams) for each winning team, 0 for the others.

Evaluation is by game: k-fold over games (never splitting a game's turns), reporting out-of-fold
log loss (cross-entropy over teams) and Brier (summed over teams and halved, so for two teams it is
the binary Brier of one side) against an even split, overall, for 1v1 maps and for Golden Eye, and a calibration
table by deciles. Then it fits on every game and prints COEF for server/house.py.

Standard library only (Newton's method on a few coefficients).
"""

import argparse
import json
import math
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))
import house  # noqa: E402

ONE_V_ONE = ("Caustic Finale", "A Hope Forlorn", "Amber Valley", "Brush With Death", "Celeste",
             "What if: AIRPORTS")


def group(map_name):
    m = map_name or ""
    if m.startswith("Golden Eye"):
        return "golden_eye"
    if m.startswith(ONE_V_ONE):
        return "1v1"
    return "other"


def no_train(board):
    """Whether a kept board says its game must never be trained on (exhibition.playtest.no_train, or
    exhibition.no_train): idle playtests' games (server/idle_playtests.py)."""
    ex = (board or {}).get("exhibition") or {}
    return bool(ex.get("no_train") or (ex.get("playtest") or {}).get("no_train"))


def load(data_dir, units, terrain):
    """Rows: (game, group, {team: features}, {team: target})."""
    rows, games = [], 0
    for gdir in sorted(Path(data_dir).iterdir()):
        files = sorted(gdir.glob("*.json"))
        if not files:
            continue
        last = json.loads(files[-1].read_text())
        over = last.get("over")
        if not isinstance(over, dict):
            continue                                  # unfinished: no result to learn from
        if no_train(last):
            continue                                  # a game never to train on (an idle playtest: server/idle_playtests.py)
        g = group((last.get("exhibition") or {}).get("map"))
        games += 1
        for f in files:
            b = last if f == files[-1] else json.loads(f.read_text())
            b = {k: v for k, v in b.items() if k != "over"}   # the model never sees the result
            team_of, _ = house._teams(house._state(b))
            won = {team_of.get(house._pid(w)) for w in over.get("winners") or []} - {None}
            feats, _ = house.team_features(b, units, terrain)
            if len(feats) < 2:
                continue
            won = (won & set(feats)) or set(feats)
            target = {t: (1.0 / len(won) if t in won else 0.0) for t in feats}
            rows.append((gdir.name, g, {t: [f[k] for k in house.FEATURES] for t, f in feats.items()}, target))
    return rows, games


def probs(w, feats):
    s = {t: sum(a * b for a, b in zip(w, x)) for t, x in feats.items()}
    m = max(s.values())
    e = {t: math.exp(v - m) for t, v in s.items()}
    z = sum(e.values())
    return {t: v / z for t, v in e.items()}


def fit(rows, l2=1e-3, iters=30):
    """Conditional logit with soft targets; rows weighted so each game counts the same."""
    n = len(house.FEATURES)
    per_game = {}
    for r in rows:
        per_game[r[0]] = per_game.get(r[0], 0) + 1
    w = [0.0] * n
    for _ in range(iters):
        grad = [0.0] * n
        hess = [[0.0] * n for _ in range(n)]
        for game, _, feats, target in rows:
            wt = 1.0 / per_game[game]
            p = probs(w, feats)
            mean = [sum(p[t] * x[i] for t, x in feats.items()) for i in range(n)]
            for t, x in feats.items():
                d = [x[i] - mean[i] for i in range(n)]
                for i in range(n):
                    grad[i] += wt * (target[t] - p[t]) * x[i]
                    for j in range(n):
                        hess[i][j] += wt * p[t] * d[i] * d[j]
        for i in range(n):
            grad[i] -= l2 * len(per_game) * w[i]
            hess[i][i] += l2 * len(per_game)
        step = solve(hess, grad)
        w = [a + b for a, b in zip(w, step)]
        if max(abs(s) for s in step) < 1e-8:
            break
    return w


def solve(a, b):
    n = len(b)
    m = [row[:] + [b[i]] for i, row in enumerate(a)]
    for c in range(n):
        piv = max(range(c, n), key=lambda r: abs(m[r][c]))
        m[c], m[piv] = m[piv], m[c]
        if abs(m[c][c]) < 1e-12:
            continue
        for r in range(n):
            if r != c:
                f = m[r][c] / m[c][c]
                m[r] = [x - f * y for x, y in zip(m[r], m[c])]
    return [m[i][n] / m[i][i] if abs(m[i][i]) > 1e-12 else 0.0 for i in range(n)]


def clamp(p):
    return house._clamp(p)


def score(preds):
    """preds: [(group, p, target)]. Log loss (cross-entropy over teams) and Brier (summed over
    teams), each vs the even split, per group."""
    out = {}
    for name in ("all", "1v1", "golden_eye", "other"):
        sel = [x for x in preds if name == "all" or x[0] == name]
        if not sel:
            continue
        ll = br = ll0 = br0 = 0.0
        for _, p, y in sel:
            k = len(p)
            ll -= sum(y[t] * math.log(p[t]) for t in p)
            ll0 -= sum(y[t] * math.log(1.0 / k) for t in p)
            br += sum((p[t] - y[t]) ** 2 for t in p)
            br0 += sum((1.0 / k - y[t]) ** 2 for t in p)
        n = len(sel)
        # Brier halved: for two teams it is the usual binary Brier score of one side
        out[name] = {"n": n, "logloss": ll / n, "logloss_even": ll0 / n, "brier": br / n / 2, "brier_even": br0 / n / 2}
    return out


def calibration(preds, groups=("1v1", "golden_eye")):
    """Deciles of predicted probability, every (team, turn) pair counted (draws as 0.5)."""
    pts = [(p[t], y[t]) for g, p, y in preds if g in groups for t in p]
    bins = [[] for _ in range(10)]
    for p, y in pts:
        bins[min(int(p * 10), 9)].append((p, y))
    return [(i / 10, (i + 1) / 10, len(b), sum(p for p, _ in b) / len(b), sum(y for _, y in b) / len(b))
            for i, b in enumerate(bins) if b]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("data_dir")
    ap.add_argument("--units", default=str(ROOT / "vendor/libaw/data/units.json"))
    ap.add_argument("--terrain", default=str(ROOT / "vendor/libaw/data/terrain.json"))
    ap.add_argument("--folds", type=int, default=5)
    ap.add_argument("--train", default="eval", help="'eval' (only 1v1 + Golden Eye games, the default) or 'all'")
    args = ap.parse_args()
    units = json.loads(Path(args.units).read_text())
    terrain = json.loads(Path(args.terrain).read_text())
    rows, games = load(args.data_dir, units, terrain)
    if args.train == "eval":
        rows = [r for r in rows if r[1] != "other"]
    print(f"{games} finished games, {len(rows)} turns, {len({r[0] for r in rows})} games used", file=sys.stderr)

    fold = lambda game: zlib.crc32(game.encode()) % args.folds   # noqa: E731
    preds = []
    for k in range(args.folds):
        w = fit([r for r in rows if fold(r[0]) != k])
        preds += [(g, clamp(probs(w, f)), y) for game, g, f, y in rows if fold(game) == k]
    sc = score(preds)
    print(json.dumps(sc, indent=1))
    print("calibration (1v1 + Golden Eye, out-of-fold): lo hi n mean_pred mean_outcome")
    for lo, hi, n, mp, my in calibration(preds):
        print(f"  {lo:.1f}-{hi:.1f} {n:6d} {mp:.3f} {my:.3f}")
    w = fit(rows)
    print("COEF = {")
    for k, v in zip(house.FEATURES, w):
        print(f'    "{k}": {v:.4f},')
    print("}")


if __name__ == "__main__":
    main()
