"""What a bot needs for each league: the one place that says it. server/practice.py applies it to bots on their authors' computers after each of their games, and
server/league_rules.py when a season ends. Whoever runs on the arena's machines has every check.

A bot rated high enough for a league whose check it hasn't done stays in the highest league it qualifies for, keeps its rating, and takes no place above."""

# From the lowest league up (server/league.py, CONFIG["leagues"]). Each check: what it takes, as a page says it.
NEEDS = {"C League": None, "B League": "commitment", "A League": "verified", "S League": "every_game"}
STEP = {"commitment": "Commit to your bot", "verified": "Get verified", "every_game": "Prove every game, or let us run it,"}
OPENS_WITH = 6      # bots that qualify for a league before it can open


def checks(run=False, committed=False, proven=False, every_game=False):
    """The checks a bot has done. run: on the arena's machines; proven: its random turns; every_game: every game fully."""
    if run:
        return {"commitment", "verified", "every_game"}
    return {k for k, v in (("commitment", committed or proven or every_game), ("verified", proven or every_game), ("every_game", every_game)) if v}


def may(league, done):
    """Whether a bot that has done these checks can be in the league. One that the table doesn't name takes every check there is."""
    need = NEEDS.get(league, "every_game")
    return need is None or need in done


def layout(bots, names, sizes, opens_with=OPENS_WITH):
    """A season's leagues: ({bot: league}, [{"name", "line"} from the top]). bots: {bot: (rating, its checks)}; names: the leagues there can be, from the lowest
    up; sizes(n, most): how many places each of them gets, from the top.
    They fill from the top, each with the best-rated bots that qualify for it. A league opens only with opens_with bots that do, and its line counts only those."""
    if not bots:
        return {}, [{"name": names[0], "line": None}]
    left = sorted(bots, key=lambda b: (-bots[b][0], b))
    most = next((i for i, name in enumerate(names) if i and sum(may(name, bots[b][1]) for b in left) < opens_with), len(names))
    places, to, leagues = sizes(len(left), most), {}, []
    for name, n in zip(names[:len(places)][::-1], places):
        fit = [b for b in left if may(name, bots[b][1])]
        if name == names[0]:
            fit, n = left, len(left)
        elif not fit:       # the ones that qualify are all in leagues above
            return layout(bots, names[:len(places) - 1], sizes, opens_with)
        to.update(dict.fromkeys(fit[:n], name))
        under = fit[n:n + 1]
        leagues.append({"name": name, "line": None if name == names[0] else round((bots[fit[:n][-1]][0] + bots[under[0]][0]) / 2) if under else round(bots[fit[-1]][0])})
        left = [b for b in left if b not in to]
    return to, leagues
