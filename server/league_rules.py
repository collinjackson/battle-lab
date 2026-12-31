"""The league's rules (server/league.py): what a new version of a bot does to its rating and league, and seasons where every bot takes a
place. Ratings, matchmaking and leagues themselves are server/ladder.py's.

A new version is placed again: PLACEMENT games from its old rating with a wide ± (AGAIN_SPREAD), and where they leave it is its league,
up or down, even in the middle of a season. That is the only way down before a season's end. At most once in AGAIN_EVERY_S: a version that comes sooner
keeps the rating and league, its ± a little wider. Old games stay in the fit, as the version that played them. tools/league_sim.py"""
import ladder as L

AGAIN_EVERY_S = 7 * 86400
AGAIN_SPREAD = 200.0    # points a new version may be from the old one, one standard deviation
CAREFUL = 0.5           # standard errors a re-placed bot's rating has to be past a line to change its league


def replace(r, now):
    """A bot's game is the first of a new version: whether it is placed again. Call before stretch()."""
    if r["games"] < L.PLACEMENT or now - r.get("again", -AGAIN_EVERY_S) < AGAIN_EVERY_S:
        return False
    r.update(again=now, placed=False, need=r["played"] + L.PLACEMENT, was=r["league"])
    return True


def stretch(who, r, results, version, now):
    """ladder.stretch(), for a game at `now` that is the first of a version (or not)."""
    wide = version and replace(r, now)
    node = L.stretch(who, r, results, version=version)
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


def season_over(rows, there, names):
    """ladder.season_over() with every bot in the standings, Greedy among them. A re-placement under way goes on."""
    standings, out, leagues = L.season_over(rows, there, names, everyone=True)
    for w, r in out.items():
        old = rows[w]
        if not old["placed"] and old["games"] >= L.PLACEMENT:
            r["need"] = max(r["need"], old["need"] - old["played"])
        r["was"] = None
    return standings, out, leagues
