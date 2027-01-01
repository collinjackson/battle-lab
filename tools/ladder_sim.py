#!/usr/bin/env python3
"""The ladder's matchmaking, ratings, placement and seasons (server/ladder.py: choose, refit, place, season_over) on made-up bots, each
with a true rating that decides its games.

    uv run --no-project --with-requirements requirements.txt tools/ladder_sim.py [--runs 6] [--seasons 3] [--bots 5,12,30] [--keep 0.75] [--spread 120]
    ... tools/ladder_sim.py --placement [--runs 1000]     how often 6 and 10 placement games find a new bot's league

The bots are spread evenly over 1,100 to 2,500 points, each online two thirds of the time. During a season half of them bring a new
version, 60 points better or worse at random (one standard deviation)."""
import argparse, random, statistics, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import ladder as L

NAMES = L.CONFIG["leagues"]
TRUE = {"ours:greedy": L.FIXED, "ours:commanderwars-counterpoint": L.FIXED + 300, "ours:search": L.FIXED + 700}
START = {L.OURS + x["bot"]: x.get("start", L.FIXED) for x in L.CONFIG["ours"]}
LOOK, PAIR, DAYS = 1200, 3600, 30       # seconds between looks, a pair's length, a season


def median(v):
    return statistics.median(v) if v else 0


def play(true, rows, results, a, b, rng, version=()):
    """A pair of games."""
    for i in range(2):
        win = int(rng.random() < 1 / (1 + 10 ** ((true[b] - true[a]) / 400)))
        pair = tuple(L.stretch(x, rows[x], results, version=x in version and not i) for x in (a, b))
        was = results.get(pair, (0, 0, 0))
        results[pair] = [was[0] + win, was[1], was[2] + 1 - win]
        for x in (a, b):
            rows[x]["games"] += 1
            rows[x]["played"] += 1


def begin(rows, b):
    if not rows[b]["games"]:
        r = L.middle(rows)
        rows[b].update(r=r, start=[r, L.START_RD])


def at(leagues, r):
    return next(i for i, x in enumerate(leagues) if x["name"] == r["league"])


def run(n, seasons, rng, lo=1100, hi=2500):
    true = {**TRUE, **{f"b{i}": lo + (hi - lo) * i / (n - 1) for i in range(n)}}
    bots, rows = [w for w in true if not L.ours(w)], {w: L.row(w, START.get(w, L.FIXED)) for w in true}
    out, leagues, start_top = [], [{"name": NAMES[0], "line": None}], 0
    for season in range(seasons):
        busy, today, awake, results, pairs, was = {}, {}, {}, {}, 0, dict(true)
        o = {"games": 0, "far": 0, "asked": 0, "none": 0, "error": {}, "empty": 0, "up": 0, "wrong": 0}
        new = {b: rng.randrange(DAYS) for b in rng.sample(bots, n // 2)}
        for t in range(0, DAYS * 86400, LOOK):
            now, day = 10 ** 9 + (season * DAYS * 86400) + t, t // 86400
            if t % 86400 == 0:
                L.refit(rows, results)
                o["empty"] += sum(not today[b] for b in today)
                today = dict.fromkeys(bots, 0)
                o["error"][day] = median([abs(rows[b]["r"] - true[b]) for b in bots])
            if t % (4 * 3600) == 0:
                awake = {b: rng.random() < 2 / 3 for b in bots}
            ok = lambda b: awake[b] and busy.get(b, 0) <= t and today[b] + 2 <= L.CONFIG["per_day"]
            for b in sorted(bots, key=lambda b: (today[b], rng.random())):
                if not ok(b):
                    continue
                o["asked"] += 1
                begin(rows, b)
                who = L.choose(b, rows, [x for x in bots if x != b and ok(x)] + list(TRUE), now, rng)
                if not who:
                    o["none"] += 1
                    continue
                for x, y in ((b, who), (who, b)):
                    if x in today:
                        busy[x], today[x] = t + PAIR, today[x] + 2
                        rows[x]["met"] = [*rows[x]["met"], [y, now]][-30:]
                fresh = [x for x in (b, who) if new.get(x, 99) <= day]
                for x in fresh:
                    true[x] += rng.gauss(0, 60)
                    del new[x]
                o["games"] += 2
                o["far"] += 2 * (abs(true[b] - true[who]) > 400)
                play(true, rows, results, b, who, rng, fresh)
                pairs += 1
                if pairs % max(1, n // 5) == 0 or not all(L.ours(x) or rows[x]["placed"] for x in (b, who)):
                    L.refit(rows, results)
                for x in (b, who):
                    if not L.ours(x):
                        was_in = rows[x]["league"]
                        L.place(rows[x], leagues)
                        if was_in and rows[x]["league"] != was_in:
                            o["up"] += 1
                            o["wrong"] += true[x] < leagues[at(leagues, rows[x])]["line"]
        L.refit(rows, results)
        standings, after, names = L.season_over(rows, bots, NAMES)
        order = sorted(bots, key=lambda b: -true[b])
        o["error"]["end"] = median([abs(rows[b]["r"] - true[b]) for b in bots])
        o["off"] = statistics.mean([abs(order.index(x["who"]) - x["place"] + 1) for x in standings if x["place"]] or [0])
        o["inactive"] = n - sum(1 for x in standings if x["place"])
        o["leagues"], o["had"] = len(names), sum(1 for b in bots if rows[b]["league"])
        o["moved"] = sum(1 for x in standings if x["moved"])
        steady = [x for x in standings if true[x["who"]] == was[x["who"]] and x["league"]]
        o["steady"], o["steady_moved"] = len(steady), sum(1 for x in steady if x["moved"])
        o["sizes"] = [sum(rows[b]["league"] == x["name"] for b in bots) for x in leagues]
        o["top"], o["start_top"] = o["sizes"][0], start_top
        track = {b for b in bots if (x := L.outlook(rows[b], leagues)) and x["track"]}
        o["track"], o["kept"] = len(track), sum(1 for x in standings if x["who"] in track and x["moved"] == "down")
        o["down"] = sum(1 for x in standings if x["moved"] == "down")
        start_top = L.sizes(len(standings), len(NAMES))[0]
        out.append(o)
        rows, leagues = after, names
    return out


def placement(runs):
    """A new bot joins 30 rated ones, whose ratings are off by about 40 points."""
    for games, L.CAREFUL in ((g, c) for g in (6, 10) for c in (0, 0.5, 1)):
        L.PLACEMENT = games
        right, near, later, moves, high = 0, 0, 0, 0, 0
        for i in range(runs):
            rng = random.Random(i)
            true = {**TRUE, **{f"b{k}": 1100 + 1400 * k / 29 for k in range(30)}, "me": rng.uniform(1050, 2550)}
            rows, results = {w: L.row(w, START.get(w, L.FIXED)) for w in true}, {}
            for w, x in rows.items():
                if w not in ("me", L.ANCHOR):
                    r = true[w] + rng.gauss(0, 40)
                    x.update(r=r, rd=40.0, start=[r, 40.0], games=100, played=100, placed=True)
            order = sorted((w for w in true if w[0] == "b"), key=lambda w: -rows[w]["r"])
            lines, k = [], 0
            for name, size in zip(NAMES[::-1], L.sizes(30, 4)):
                k += size
                lines.append({"name": name, "line": (rows[order[k - 1]]["r"] + rows[order[k]]["r"]) / 2 if k < 30 else None})
            want = L.league_at(true["me"], lines)
            begin(rows, "me")
            first = None
            for k in range(20):
                who = L.choose("me", rows, [w for w in true if w != "me" and (L.ours(w) or rng.random() < 0.5)], 10 ** 9 + k * 10 ** 6, rng)
                rows["me"]["met"] = [*rows["me"]["met"], [who, 10 ** 9 + k * 10 ** 6]]
                play(true, rows, results, "me", who, rng)
                L.refit(rows, results)
                L.place(rows["me"], lines)
                if rows["me"]["placed"] and first is None:
                    first = at(lines, rows["me"])
            last = at(lines, rows["me"])
            right, near, later, moves, high = right + (first == want), near + (abs(first - want) <= 1), later + (last == want), moves + (last != first), high + (last < want)
        print(f"{games} placement games, placed by the rating less {L.CAREFUL} standard errors: the right league {100 * right / runs:.0f}%, at most one off {100 * near / runs:.1f}%; after 40 games {100 * later / runs:.0f}% right, {100 * high / runs:.0f}% too high ({100 * moves / runs:.0f}% were promoted)")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--runs", type=int, default=6)
    ap.add_argument("--seasons", type=int, default=3)
    ap.add_argument("--bots", default="5,12,30")
    ap.add_argument("--keep", type=float, default=L.KEEP)
    ap.add_argument("--spread", type=float, default=L.SEASON_SPREAD)
    ap.add_argument("--placement", action="store_true")
    a = ap.parse_args()
    if a.placement:
        return placement(a.runs)
    L.KEEP, L.SEASON_SPREAD = a.keep, a.spread
    for n in map(int, a.bots.split(",")):
        runs = [run(n, a.seasons, random.Random(i)) for i in range(a.runs)]
        for s in range(a.seasons):
            o = [r[s] for r in runs]
            t = lambda k: sum(x[k] for x in o)
            e = lambda d: statistics.mean(x["error"][d] for x in o)
            print(f"{n} bots, season {s + 1}: {t('games') / a.runs / n / DAYS:.1f} games a bot a day, over 400 apart {100 * t('far') / t('games'):.1f}%, a day without a game {100 * t('empty') / a.runs / n / (DAYS - 1):.1f}%; "
                  f"ratings off by {e(1):.0f} after a day, {e(3):.0f} after 3, {e(7):.0f} after 7, {e('end'):.0f} at the end; places off by {t('off') / a.runs:.1f}", flush=True)
            if t("had"):
                print(f"    leagues {o[0]['sizes']}; top league {t('start_top') / a.runs:.1f} bots at the start, {t('top') / a.runs:.1f} at the end; promotions {t('up') / a.runs:.1f}, {t('wrong') / a.runs:.1f} of them not really over the line; "
                      f"on track to go down {t('track') / a.runs:.1f}, {t('kept') / a.runs:.1f} of them did, of {t('down') / a.runs:.1f} that went down; next season {100 * t('moved') / t('had'):.0f}% change league", flush=True)


if __name__ == "__main__":
    main()
