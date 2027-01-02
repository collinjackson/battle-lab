"""What a bot needs for each league: the one place that says it. server/practice.py applies it to bots on their authors' computers, server/league.py to those that
run on the arena's machines, after each of their games and as a season ends (layout()).

A bot rated high enough for a league that it doesn't qualify for stays in the highest one it does, keeps its rating, and takes no place above. All of this goes by
bot, not by version: an update is placed again, but what the bot has done stays done. One that is deleted and made again is a new bot."""
import math, time

OURS = 10           # rated games against bots we run, for B League and up: two accounts can't make a rating between them
# From the lowest league up (server/league.py, CONFIG["leagues"]). "check": what shows who picks its moves; "games": rated games it must have, "ours": against bots we run; "after": it must have
# finished the last season in one of these; "updates": how many a "season", or a "week", before it moves down until the next season.
TABLE = {
    "C League": {},
    "B League": {"check": "commitment", "ours": OURS, "updates": (1, "week")},
    "A League": {"check": "verified", "games": 20, "ours": OURS, "updates": (2, "season")},
    "S League": {"check": "every_game", "games": 20, "ours": OURS, "updates": (1, "season"), "after": ("A League", "S League")},
}
STEP = {"commitment": "commit to your bot", "verified": "get verified", "every_game": "let us run it, or prove every game"}
OPENS_WITH = 6      # bots that qualify for a league before it can open
# A bot that had a league keeps it with GAMES rated games in its last DAYS days (league settings "active_games", "inactive_days"); BACK more bring it back; its
# author is told WARN days before.
GAMES, DAYS, BACK, WARN = 10, 14, 3, 3
DAY = 86400


def facts(run=False, committed=False, proven=False, every_game=False, games=99, last=None, updates=(), ours=99):
    """What a bot has done. run: on the arena's machines; proven: its random turns; every_game: every game fully; games: rated ones; ours: those of them against bots we run; last: the league it finished the
    last season in; updates: when this season's were."""
    checks = {k for k, v in (("commitment", committed or proven or every_game or run), ("verified", proven or every_game or run), ("every_game", every_game or run)) if v}
    return {"checks": checks, "games": games, "ours": ours, "last": last, "updates": list(updates)}


def over(league, updates):
    """Whether these are more updates than the league allows."""
    most, per = (TABLE.get(league) or {}).get("updates") or (math.inf, "season")
    times = sorted(updates)
    return len(times) > most if per == "season" else any(b - a < 7 * DAY for a, b in zip(times, times[most:]))


def allowance(league, updates, now):
    """{"league", "left", "most", "per"} of a league that limits updates, for its author; or None."""
    most, per = (TABLE.get(league) or {}).get("updates") or (None, None)
    used = len(updates) if per == "season" else sum(now - t < 7 * DAY for t in updates)
    return most and {"league": league, "left": max(0, most - used), "most": most, "per": per}


def missing(league, f):
    """What a bot still has to do for a league, in order, as its page says it. One that the table doesn't name takes every check there is."""
    need, out = TABLE.get(league, {"check": "every_game"}), []
    if (n := need.get("games", 0) - f["games"]) > 0:
        out.append(f"{n} more rated game{'s' if n > 1 else ''}")
    if (k := need.get("ours", 0) - f["ours"]) > 0:
        out.append(f"{k} more rated game{'s' if k > 1 else ''} against Battle Lab’s bots")
    if need.get("after") and f["last"] not in need["after"]:
        out.append("finish a season in " + " or ".join(need["after"]))
    if need.get("check") and need["check"] not in f["checks"]:
        out.append(STEP[need["check"]])
    if over(league, f["updates"]):
        out.append("wait for next season: it was updated too often in this one")
    return out


def may(league, f):
    return not missing(league, f)


def next_step(leagues, at, rating, f):
    """{"league", "steps"}: the next league up that the rating reaches and that the bot doesn't qualify for yet, or None. leagues: the season's, from the top; at: its own."""
    names = [y["name"] for y in leagues]
    above = leagues[:names.index(at)] if at in names else []
    y = next((y for y in above[::-1] if (y["line"] is None or rating >= y["line"]) and missing(y["name"], f)), None)
    return y and {"league": y["name"], "steps": missing(y["name"], f)}


# staying active -----------------------------------------------------------

day_of = lambda t: time.strftime("%Y-%m-%d", time.gmtime(t))


def seen(r, there, now):
    """Notes on a bot's record whether it was there to play, every time the matchmaker looks: "days" {day: [seconds it was there, seconds we looked]}. Whether to save it."""
    last, days = r.get("looked") or now, r.setdefault("days", {})
    gone = max(0, min(now - last, 300))     # a longer gap was ours
    d = days.setdefault(day_of(now), [0, 0])
    d[0] += gone if there else 0
    d[1] += gone
    for k in sorted(days)[:-3 * DAYS]:
        del days[k]
    save = int(now // 600) != int(last // 600)
    r["looked"] = now
    return save


def owed(r, times, now, ahead=0, games=GAMES, window=DAYS):
    """How many rated games a bot is short of staying active, 0 if none. times: when its rated games ended; r: its record (seen()), "begin": when it began, or came back.
    A day counts only if the bot wasn't there for most of it or played: not if it was there and we had no game for it, nor if we weren't there. ahead: as it will be
    in this many days, if it plays nothing."""
    begin = r.get("begin") or min(times, default=now)
    played, counted, t = {day_of(x) for x in times}, 0, now
    while counted < window - ahead:
        t -= DAY
        if day_of(t) < day_of(begin):
            return 0
        there, looked = r.get("days", {}).get(day_of(t), (0, 0))
        counted += looked >= DAY / 2 and (day_of(t) in played or there < looked / 2)
    return max(0, games - sum(day_of(x) >= day_of(t) for x in times))


def spread(days):
    """How far a bot may have moved in this many days away: a season's worth (ladder.SEASON_SPREAD) in 30."""
    return 120.0 * math.sqrt(max(0, days) / 30)


def layout(bots, names, sizes, opens_with=OPENS_WITH):
    """A season's leagues: ({bot: league}, [{"name", "line"} from the top]). bots: {bot: (rating, its facts())}; names: the leagues there can be, from the lowest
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
