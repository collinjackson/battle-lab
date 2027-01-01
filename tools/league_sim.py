#!/usr/bin/env python3
"""Whether bringing out new versions often gains anything in the league (server/league_rules.py). Every bot here keeps the same strength
all along; a third never update, a third "update" every week, and a third as soon as they may once their rating is down.

    uv run --no-project --with-requirements requirements.txt tools/league_sim.py [--runs 10] [--seasons 3] [--bots 30] [--per-day 4] [--every 7] [--spread 200] [--careful 0.5]"""
import argparse, random, statistics, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import ladder as L
import league_rules as R

NAMES = L.CONFIG["leagues"]
KINDS = ("never", "weekly", "when down")
DAY, DOWN = 86400, 60       # "when down": this many points under the best rating it has had this season


def run(n, seasons, per_day, rng):
    true = {L.ANCHOR: L.FIXED, **{f"b{i}": L.FIXED - 400 + 1400 * i / (n - 1) + rng.uniform(-20, 20) for i in range(n)}}
    kind = {b: KINDS[(i + rng.randrange(3)) % 3] for i, b in enumerate(b for b in true if b != L.ANCHOR)}
    rows, leagues, now, out = {w: L.row(w) for w in true}, [{"name": NAMES[0], "line": None}], 10 ** 9, []
    for season in range(seasons):
        results, best, tally = {}, {}, {k: {"n": 0, "high": 0, "low": 0, "off": [], "days_high": 0, "days_low": 0, "days": 0, "best": []} for k in KINDS}
        for day in range(30):
            today, late = dict.fromkeys(true, 0), set()
            for b, k in kind.items():
                r = rows[b]
                if r["games"] >= L.PLACEMENT and now - r.get("again", -10 ** 9) >= R.AGAIN_EVERY_S and (k == "weekly" or k == "when down" and r["r"] < best.get(b, 0) - DOWN):
                    late.add(b)
            for step in range(per_day // 2):
                now += DAY // (per_day // 2)
                for b in rng.sample(sorted(kind), n):
                    if today[b] + 2 > per_day:
                        continue
                    r = rows[b]
                    if not r["games"]:
                        m = L.middle(rows)
                        r.update(r=m, start=[m, L.START_RD])
                    who = R.choose(b, rows, [x for x in true if x != b and (x == L.ANCHOR or today[x] + 2 <= per_day)], now, rng)
                    if not who:
                        continue
                    for x, y in ((b, who), (who, b)):
                        today[x] += 2
                        rows[x]["met"] = [*rows[x]["met"], [y, now]][-30:]
                    for i in range(2):
                        win = int(rng.random() < 1 / (1 + 10 ** ((true[who] - true[b]) / 400)))
                        pair = tuple(R.stretch(x, rows[x], results, x in late, now) for x in (b, who))
                        late -= {b, who}
                        was = results.get(pair, (0, 0, 0))
                        results[pair] = [was[0] + win, 0, was[2] + 1 - win]
                        for x in (b, who):
                            rows[x]["games"] += 1
                            rows[x]["played"] += 1
                L.refit(rows, results)
                for x in rows.values():
                    R.place(x, leagues)
            for b, k in kind.items():
                r, t = rows[b], tally[k]
                best[b] = max(best.get(b, 0), r["r"]) if r["games"] >= 20 else 0
                if r["league"] and len(leagues) > 1:
                    at, want = next(i for i, x in enumerate(leagues) if x["name"] == r["league"]), L.league_at(true[b], leagues)
                    t["days"] += 1
                    t["days_high"] += at < want
                    t["days_low"] += at > want
        for b, k in kind.items():
            tally[k]["off"].append(rows[b]["r"] - true[b])
        standings, after, names = R.season_over(rows, list(kind), NAMES)
        order = sorted(true, key=lambda b: -true[b])
        for x in standings:
            if x["who"] in kind and x["place"]:
                tally[kind[x["who"]]]["best"].append(order.index(x["who"]) + 1 - x["place"])
        out.append(tally)
        rows, leagues = after, names
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for k, t, d in (("runs", int, 10), ("seasons", int, 3), ("bots", int, 30), ("per-day", int, 4), ("every", float, 7), ("spread", float, R.AGAIN_SPREAD), ("careful", float, R.CAREFUL)):
        ap.add_argument("--" + k, type=t, default=d)
    a = ap.parse_args()
    R.AGAIN_EVERY_S, R.AGAIN_SPREAD, R.CAREFUL = a.every * DAY, a.spread, a.careful
    runs = [run(a.bots, a.seasons, a.per_day, random.Random(i)) for i in range(a.runs)]
    print(f"{a.bots} bots, {a.per_day} games a day, placed again at most every {a.every:g} days, spread {a.spread:g}, careful {a.careful:g}; seasons 2 to {a.seasons}")
    for k in KINDS:
        t = [s[k] for r in runs for s in r[1:]]
        off, places, days = [x for y in t for x in y["off"]], [x for y in t for x in y["best"]], sum(y["days"] for y in t)
        print(f"  {k:>9}: at the season's end {statistics.mean(off):+.0f} points from its true rating (one bot in three is {statistics.pstdev(off):.0f} or more off), {statistics.mean(places):+.2f} places; "
              f"days in too high a league {100 * sum(y['days_high'] for y in t) / days:.0f}%, too low {100 * sum(y['days_low'] for y in t) / days:.0f}%", flush=True)


if __name__ == "__main__":
    main()
