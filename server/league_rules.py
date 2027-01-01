"""The league's rules (server/league.py): what a new version of a bot does to its rating and league, and seasons where every bot takes a
place. Ratings, matchmaking and leagues themselves are server/ladder.py's.

A new version is placed again: PLACEMENT games from its old rating with a wide ± (AGAIN_SPREAD), and where they leave it is its league,
up or down, even in the middle of a season. That is the only way down before a season's end. At most once in AGAIN_EVERY_S: a version that comes sooner
keeps the rating and league, its ± a little wider. Old games stay in the fit, as the version that played them. tools/league_sim.py

A bot with nobody near its rating still plays: choose()."""
import random

import ladder as L
import league_needs as N

AGAIN_EVERY_S = 7 * 86400
AGAIN_SPREAD = 200.0    # points a new version may be from the old one, one standard deviation
LONELY_S = 20 * 3600
PLACING_MORE = 6        # games past its daily limit that a bot may be given to place another
PLACING_WAIT_S = 3 * 3600
WEEK_S = 7 * 86400
CAREFUL = 0.5           # standard errors a re-placed bot's rating has to be past a line to change its league


def choose(who, rows, free, now, rng=random):
    """ladder.choose(), but a bot that has gone LONELY_S without a game meets whoever is in the first 200 points past the usual limit that has
    anyone, the one it met longest ago first: 2 games a day for a bot far above or below the rest, where the ladder gives it 4 a week."""
    if L.new(who, rows[who]):
        # Greedy says little about a strong bot, so a bot being placed meets it once, unless no other has a rating yet or none has been free for a while.
        met = rows[who]["met"]
        others = [x for x in rows if x not in (who, L.ANCHOR) and not L.new(x, rows[x])]
        there = [x for x in free if x in others]
        if others and any(x == L.ANCHOR for x, _ in met) and (there or now - max(at for _, at in met) < PLACING_WAIT_S):
            free = there
    other = L.choose(who, rows, free, now, rng)
    me, there = rows[who], [x for x in free if x != who and not L.new(x, rows[x])]
    met = dict(sorted(me["met"], key=lambda m: m[1]))
    if other or L.new(who, me) or not there or now - max(met.values(), default=0) < LONELY_S:
        return other
    band = lambda x: max(0, int(abs(rows[x]["r"] - me["r"]) - L.NEAR[-1])) // 200
    return min(there, key=lambda x: (band(x), met.get(x, 0), rng.random()))


def weight(pairs, two, at, now):
    """What a game counts for in the ratings while ours play around the clock ("always" in the league's settings): 1 for a pair's first set of two in WEEK_S, 1/2 for its second,
    1/3 for its third. The same two bots repeat much of the same game, so a hundred sets tell little more about either than a few; counted in full, they would make a ± too
    small (tools/always_sim.py). pairs: {"A B": [when each of its sets was made]}, brought up to date here; at: when this game's was."""
    key = " ".join(sorted(two))
    sets = pairs[key] = [x for x in pairs.get(key, []) if now - x < WEEK_S or x == at]
    if at not in sets:
        sets.append(at)
    return 1 / (sets.index(at) + 1)


def telling(a, b, n):
    """How much a game of these two would say about their ratings: more for a wide ± and close ratings, less the more sets (n) they had this week."""
    p = 1 / (1 + 10 ** ((b["r"] - a["r"]) / 400))
    return (a["rd"] ** 2 + b["rd"] ** 2) * p * (1 - p) / (1 + n)


def replace(r, now):
    """A bot's game is the first of a new version: whether it is placed again. Call before stretch()."""
    if r["games"] < L.PLACEMENT or now - r.get("again", -AGAIN_EVERY_S) < AGAIN_EVERY_S:
        return False
    r.update(again=now, placed=False, need=r["played"] + L.PLACEMENT, was=r["league"])
    return True


def stretch(who, r, results, version, now, count=1):
    """ladder.stretch(), for a game at `now` that is the first of a version (or not)."""
    wide = version and replace(r, now)
    node = L.stretch(who, r, results, version=version, count=count)
    if wide and len(r["stretches"]) > 1:
        r["stretches"][-1]["spread"] = AGAIN_SPREAD
    return node


def place(r, leagues):
    """ladder.place(), and where a re-placement ends: in the league its rating is in, but in its old one while the rating is within CAREFUL
    standard errors of that one's lines."""
    at = next((i for i, x in enumerate(leagues) if x["name"] == r.get("was")), None)
    if r["placed"] or at is None:
        return L.place(r, leagues)
    if r["played"] < r["need"]:
        return
    off = CAREFUL * r["rd"]
    up, down = L.league_at(round(r["r"] - off), leagues), L.league_at(round(r["r"] + off), leagues)
    r.update(placed=True, was=None, league=leagues[up if up < at else down if down > at else at]["name"])


def facts(r):
    """What a bot that runs on the arena's machines has done for a league. r: its row; "ended": the league it finished the last season in."""
    return N.facts(run=True, games=r["games"], last=r.get("ended"), updates=r.get("updates", ()))


def settle(r, leagues, owed, played=False, moved=False):
    """place() among the leagues that the bot qualifies for (league_needs.py): it moves down when it no longer does for its own, and has none while it plays
    too little, until it has played BACK games again. owed: whether it's short of games now; played: whether this is after a game of its own; moved: or of others, which can
    move its rating too."""
    f = facts(r)
    can = [x for x in leagues if N.may(x["name"], f)]
    fits = lambda off=0.0: can[L.league_at(round(r["r"] + off * r["rd"]), can)]["name"]
    if r.get("away") is not None:
        r["away"] += played
        if r["away"] >= N.BACK:
            names = [x["name"] for x in can]
            old = r.pop("old", None)
            r.update(away=None, begin=r["history"][-N.BACK][0], league=old if old in names and names.index(old) >= names.index(fits(CAREFUL)) else fits())
        return
    if r["placed"] and r["league"] and owed:
        r.update(away=0, old=r["league"], league=None)
        return
    for k in ("league", "was"):
        if r.get(k) and not any(x["name"] == r[k] for x in can):
            r[k] = fits()
    if played or moved:
        place(r, can)


def season_over(rows, there, names, others=None, opens_with=N.OPENS_WITH):
    """ladder.season_over() with every bot in the standings, Greedy among them. A re-placement under way goes on. others: {bot: (rating, its league_needs.facts())} of the
    bots on their authors' computers, which take places in the leagues they qualify for."""
    lay = lambda ratings: N.layout({**(others or {}), **{w: (r, facts({**rows[w], "ended": rows[w]["league"], "updates": []})) for w, r in ratings.items()}}, names, L.sizes, opens_with)
    standings, out, leagues = L.season_over(rows, there, names, everyone=True, lay=lay)
    for w, r in out.items():
        old = rows[w]
        if not old["placed"] and old["games"] >= L.PLACEMENT:
            r["need"] = max(r["need"], old["need"] - old["played"])
        r["was"] = None
        r["ended"] = old["league"] if old["played"] >= L.ACTIVE else None
        r["updates"] = []
    return standings, out, leagues
