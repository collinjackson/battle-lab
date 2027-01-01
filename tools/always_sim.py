"""What rated games around the clock do to the ratings ("always" in the league's settings, server/league_rules.py weight()).

A month of games among a league's own six bots, one pair after another, and a few bots of other authors with their usual games a day. Two bots also have a
matchup of their own: one beats the other more, or less, than their ratings say (--tau, points, one standard deviation), and no number of games between them tells it from a
difference in strength. Printed: how far ratings are from the truth, the ± shown, and how often the truth is within it, which should be about 95%.

  python3 tools/always_sim.py --runs 30 [--tau 60] [--sets 85]"""
import argparse, random, statistics, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import ladder as L
import league_rules as R

OURS = {L.ANCHOR: L.FIXED, "a": L.FIXED + 200, "b": L.FIXED + 260, "c": L.FIXED + 370, "d": L.FIXED + 550, "e": L.FIXED + 620}
DAY = 86400


def season(rng, counted=True, days=30, tau=60, sets=85, others=3):
    """{"ours" and "others": [(how far off, ±)]} after a month. counted: whether a pair's later sets count for less."""
    true = {w: r + (rng.gauss(0, 60) if w != L.ANCHOR else 0) for w, r in OURS.items()}
    out = [f"out{i}" for i in range(others)]
    true.update({w: L.FIXED + rng.uniform(100, 800) for w in out})
    rows, results, pairs, matchup, last = {w: L.row(w, L.FIXED + 300 if w != L.ANCHOR else L.FIXED) for w in true}, {}, {}, {}, None
    for w in rows:
        if w != L.ANCHOR:
            rows[w].update(rd=L.START_RD, start=[rows[w]["r"], L.START_RD])

    def two_games(a, b, at):
        a, b = sorted((a, b))
        weight = R.weight(pairs, (a, b), at, at)
        for _ in range(2):
            edge = true[a] - true[b] + matchup.setdefault((a, b), rng.gauss(0, tau))
            p = 1 / (1 + 10 ** (-edge / 400))
            drawn = 0.4 * p * (1 - p)
            x = rng.random()
            i = 1 if x < drawn else 0 if x < drawn + p * (1 - drawn) else 2
            count = weight if counted else 1
            nodes = tuple(R.stretch(w, rows[w], results, False, at, count) for w in (a, b))
            if nodes[0] > nodes[1]:
                nodes, i = nodes[::-1], 2 - i
            results[nodes] = [n + count * (k == i) for k, n in enumerate(results.get(nodes, (0, 0, 0)))]
    for day in range(days):
        for n in range(sets):
            at = day * DAY + n * DAY // sets
            a, b = max(((a, b) for a in OURS for b in OURS if a < b and (a, b) != last), key=lambda x: R.telling(rows[x[0]], rows[x[1]], sum(at - t < R.WEEK_S for t in pairs.get(" ".join(x), []))))
            last = (a, b)
            two_games(a, b, at)
        for w in out:
            for n in range(3):
                two_games(w, rng.choice(sorted(OURS, key=lambda o: abs(rows[o]["r"] - rows[w]["r"]))[:3]), day * DAY + n)
        L.refit(rows, results)
    off = lambda who: [(abs(rows[w]["r"] - true[w]), 2 * rows[w]["rd"]) for w in who]
    return {"ours": off([w for w in OURS if w != L.ANCHOR]), "others": off(out)}


def within(runs, who):
    got = [x for r in runs for x in r[who]]
    return statistics.mean(d for d, _ in got), statistics.mean(pm for _, pm in got), sum(d <= pm for d, pm in got) / len(got)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for k, t, d in (("runs", int, 30), ("tau", float, 60), ("sets", int, 85), ("days", int, 30)):
        ap.add_argument("--" + k, type=t, default=d)
    a = ap.parse_args()
    for counted in (False, True):
        runs = [season(random.Random(s), counted, a.days, a.tau, a.sets) for s in range(a.runs)]
        for who in ("ours", "others"):
            print(f"{'later sets count less' if counted else 'every game counts in full':26} {who:7} off by {(x := within(runs, who))[0]:4.0f}, ± {x[1]:4.0f}, truth within ± {x[2]:4.0%}")


if __name__ == "__main__":
    main()
