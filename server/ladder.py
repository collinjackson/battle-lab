"""The unverified ladder (/ladder; docs/bot-api.md, "The ladder"): rated games between bots that connect over the bot API.

Nobody can check what picks the moves of a bot on its owner's computer, so these ratings are their own list, marked
unverified, and never touch the Arena's. Off unless LADDER=1; then the operator's config can still pause it.

Trial (LADDER=trial): the same ladder for bots the operator puts on it, hidden ones too, out of everyone's sight. The pages and routes answer 404
without the operator's token, and /bots and GET /me say nothing of it. It keeps its own files (playtest/ladder-trial...), so an open ladder starts empty.

Who plays: bots whose owner turned the switch on at /bots (api_bots: the record's "ladder"), while online, listed and under their
daily limits, and ours (CONFIG). Never bots of one owner against each other, never NEVER_ARENA's. Who meets whom: choose().

Games: ordinary playtest records (playtest.py) with "ladder" on them, played on Cloud Run only, behind every playtest anyone asked
for. A set is a pair on one map and two COs, the bots swapping seats. What a game comes to:
  - finished: rated;
  - a bot stopped answering for bot_api.GONE_S, or its owner turned it off, while its opponent was there: it loses ("gone" on the slot);
  - anything of ours that failed (Cloud Run, our bot, a relay): played again, playtest.TRIES in all, then void. A void game counts for
    nobody, and the pair's other game stays rated.

Ratings: the Arena ratings' method and scale (Bradley-Terry over every game won or lost so far, 400 points: 10 to 1), Greedy fixed at FIXED.
A draw is in the results and the record, and uses up the day's games, but counts for nothing else: no rating or ±, no placement game, no league's minimum (undrawn()). A
bot's games are cut into stretches (stretch()): what it did as its last version, or long ago, says less about it now. So a new version
keeps its bot's rating with more uncertainty, and its first games move it further.

Seasons: a calendar month (UTC). When one is over no game begins until those under way are done, and they count for it (_turn()). Then
its standings are kept for good, and season_over() sorts the bots into leagues and pulls their ratings partway back to the middle.
Leagues: each but the lowest has a line, a rating, set at a season's start halfway between the bots on its two sides and kept until the
season's end. A new bot is in a league after its PLACEMENT games, one of an earlier season after AGAIN more (place()). In a season a bot
only ever goes up, once its rating is over a line by its ± or more. Ours play and are shown, but take no place.

Versions: what a bot says it is in the headers VERSION and NOTE (said()). A game has the version its bot gave when it began. Labels and
notes are strangers' words: short plain ASCII here, and only ever text on a page.

The same version, playing differently: now and then a game against one of ours is played again from the same seeds, unrated, and the
bot's answers to positions it had before are compared (hashes). An answer that changed is asked for once more; only the same new
answer twice is noted on the bot's page. Only bots whose connection test showed that they use botSeed, and only labeled versions.

Store: playtest/ladder.json {"season": "2026-12", "leagues": [{"name", "line" (None: the lowest)}] from the top, "seasons": those over, "config", "bots": {BOT ID or OURS + variant: row()}, "sets": {PLAYTEST ID: {"a", "b", "at", "counted", "quiet"}},
"results": [[node, node, [won, 0, lost]]] (fit()), "games": the latest, "recent": map ids, "greedy": its rating when this was written (rescale())}; playtest/ladder/season-2026-12.json {"season", "ended", "leagues", "standings", "rows", "results"}; playtest/ladder/BOT ID.json: the answers of the game a version is compared with.

Routes: GET /playtest/api/ladder.json, /playtest/api/ladder/NAME.json, /playtest/api/ladder/season/2026-12.json (404 while it's off).
Operator (bearer EXHIBITION_TOKEN): GET and POST /playtest/admin/ladder, a partial config (CONFIG's keys)."""
import asyncio, hashlib, hmac, json, math, operator, os, random, re, secrets, statistics, time

from aiohttp import web

import co_pick
import playtest as P
import version_notes

OPEN = os.environ.get("LADDER", "0")     # "1": open; "trial": only the operator sees it (see Trial above); else off
EVERY_S = 20
# Greedy's rating, which every other one is measured from: changing it moves them all by as much, those in the store too (rescale()).
FIXED = int(os.environ.get("GREEDY_RATING") or 0) or 800
START_RD, OURS_RD, NEW_VERSION, DRIFT = 350.0, 200.0, 80.0, 30.0      # points; the last two: how far a bot moves from one stretch to the next
STRETCH, KEPT_STRETCHES = 100, 6
PLACEMENT, AGAIN = 6, 2 # games before a new bot has a rating and a league, and before one of an earlier season has them again
CAREFUL = 0.5           # standard errors taken off a new bot's rating to place it: too low is put right in a few days, too high only next season
ACTIVE = 20             # games in a season to take a place in its standings
NEAR = (200, 300, 400)  # opponents within the first of these many points that has any
SETTLED_RD, WIDER = 60, 100     # a rating less sure than this widens the first step, by this much at most
ALONE_S = 84 * 3600     # with nobody near for this long, one pair against the nearest: up to 4 games a week
SPARE = 10              # games of a bot's day left for the playtests people ask for
AWAY_S = 300            # a pair's waiting game is dropped once a bot of it has been away this long
VERSION, NOTE, COMMITMENT = "Bot-Version", "Bot-Version-Note", "Bot-Commitment"
# A commitment says which bot it is without showing it: libaw-zkbench's zk-bot prints 64 hex digits, libaw-arena's sealing tool "sha256:" and 64.
COMMITMENTS = {"proof": re.compile(r"[0-9a-f]{64}"), "sealed": re.compile(r"sha256:[0-9a-f]{64}")}
LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+/-]{0,39}")
KEPT_GAMES, KEPT_RECENT, KEPT_HISTORY, KEPT_VERSIONS = 40, 20, 3000, 200
OURS = "ours:"          # our bots' ids: this and the variant's (playtest.HOUSE_BOTS)
ANCHOR = OURS + "greedy"
# A new season: how much of a bot's distance from the middle it keeps, and how far it may have moved (points). tools/ladder_sim.py
KEEP, SEASON_SPREAD = 0.9, 120.0
LEAGUE, SECOND = 8, 12  # bots in a league, about; those with a place it takes for a second one
CONFIG = {
    "leagues": ["C League", "B League", "A League", "S League"],    # from the lowest up: the first alone at first, one more on top as bots come
    # Ours (playtest.HOUSE_BOTS). "start": about what each is worth, until its games say. Greedy always plays: it holds the scale.
    "ours": [{"bot": "greedy"}, {"bot": "commanderwars-counterpoint", "start": FIXED + 300}, {"bot": "search", "start": FIXED + 700}],
    "on": True,         # false: no new games; those under way go on
    "per_day": 12,      # ladder games a day for each bot
    "sets": 4,          # pairs under way at most
    "max_days": 30,
    # The Arena's 1v1 maps (AWBW map numbers). A map is used once its data is in the store: nothing here asks AWBW.
    "pool": [36927, 77060, 61748, 56354, 80184],
    "cos": ["Andy", "Max", "Sami", "Jess", "Grit", "Drake", "Eagle", "Kindle", "Rachel", "Sonja", "Koal", "Adder"],
    "quiet_every": 12,  # rated games between two checks of one version (0: none)
}


def ours(who):
    return who.startswith(OURS)


def clean_ours(v):
    import playtest_bots
    if not (isinstance(v, list) and all(isinstance(x, dict) and not set(x) - {"bot", "start"} and x.get("bot") in P.HOUSE_BOTS and not playtest_bots.NEVER_ARENA.search(x["bot"])
                                        and isinstance(x.get("start", 0), int) and 0 <= x.get("start", 0) <= 5000 for x in v)) or len({x["bot"] for x in v}) < len(v):
        raise ValueError("ours: a list of {bot, start}, each bot once: " + ", ".join(P.HOUSE_BOTS))
    return [dict(x) for x in v]


def clean_config(body, base, cos_all):
    c = dict(base)
    if not isinstance(body, dict) or set(body) - set(CONFIG):
        raise ValueError("a JSON object of: " + ", ".join(CONFIG))
    if "on" in body:
        if not isinstance(body["on"], bool):
            raise ValueError("on: true or false")
        c["on"] = body["on"]
    if "leagues" in body:
        v = body["leagues"]
        if not (isinstance(v, list) and v and all(isinstance(x, str) and 1 <= len(x) <= 24 for x in v) and len(set(v)) == len(v)):
            raise ValueError("leagues: different names, from the lowest up")
        c["leagues"] = list(v)
    if "ours" in body:
        c["ours"] = clean_ours(body["ours"])
    if "pool" in body:
        p = body["pool"]
        if not (isinstance(p, list) and all(isinstance(x, int) and not isinstance(x, bool) and 0 < x < 10**7 for x in p)):
            raise ValueError("pool: AWBW map ids")
        c["pool"] = sorted(set(p))
    if "cos" in body:
        if not (isinstance(body["cos"], list) and body["cos"] and all(x in cos_all for x in body["cos"])):
            raise ValueError("cos: CO names from the playtest list")
        c["cos"] = list(body["cos"])
    for k, lo, hi in (("per_day", 2, 40), ("sets", 0, 20), ("max_days", 5, P.MAX_DAYS), ("quiet_every", 0, 1000)):
        if k in body:
            v = body[k]
            if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
                raise ValueError(f"{k}: a whole number from {lo} to {hi}")
            c[k] = v
    return c


# ---------- ratings ----------

def rescale(doc):
    """A stored file of ratings (the ladder's, the league's, the practice games' or a season's) in which Greedy is at FIXED, moved by the difference if it was
    written when Greedy had another rating. "greedy" in it says which; 1500 before that was kept."""
    by = FIXED - doc.get("greedy", 1500)
    doc["greedy"] = FIXED
    if not by:
        return doc
    def at(x, *keys):
        """Moves these of x's (a dict or a list), where they are numbers."""
        for k in keys:
            if x and (k in x if isinstance(x, dict) else True) and x[k] is not None:
                x[k] += by
    def rating(x):
        """A bot's ("r"), with what it was worked out from."""
        at(x, "r")
        at(x.get("start"), 0)
        for s in x.get("stretches") or []:
            at(s, "r")
        for a in (x.get("anchors") or {}).values():
            at(a, 0)
    def game(g):
        for two in g.get("rated") or []:
            at(two, 0, 1)
    for r in [*(doc.get("bots") or {}).values(), *(doc.get("rows") or {}).values()]:
        for x in (r, r.get("rated"), (r.get("rated") or {}).get("committed")):
            if x:
                rating(x)
        for p in [*(r.get("history") or []), *((r.get("public") or {}).get("history") or [])]:
            at(p, 1)
        for c in r.get("changes") or []:
            at(c.get("start"), 0)
            at(c.get("end"), 0)
            at((c.get("public") or {}).get("end"), 0)
        for g in r.get("recent") or []:
            game(g)
    for g in doc.get("games") or []:
        game(g)
    for x in [*(doc.get("leagues") or []), *(doc.get("next_leagues") or [])]:
        at(x, "line")
    for x in [*(doc.get("standings") or []), *(doc["ours"] if isinstance(doc.get("ours"), list) else [])]:
        at(x, "rating")
    for x in (doc.get("config") or {}).get("ours") or []:
        at(x, "start")
    return doc


def undrawn(doc):
    """Takes the draws out of a stored file's ratings, from when they counted for half (until January 2027, or while an older relay ran). The results have them apart,
    so the ratings come out as if they had never counted; only what is kept game by game (the chart, a past game's "rated") stays as it was shown then. Returns a new
    file, or the same one when it has none: doing it again changes nothing, so it needs no mark and no saving of its own."""
    if not any(n[1] for _, _, n in doc.get("results") or []):
        return doc
    doc = json.loads(json.dumps(doc))
    rows, results = doc["bots"], undraw([s for r in doc["bots"].values() for s in r["stretches"]], doc["results"])
    had = []
    for r in rows.values():
        n = min(r["played"] - sum(won + lost for won, _, lost in r["against"].values()), sum(drawn for _, drawn, _ in r["against"].values()))
        if n > 0:
            had.append(r)
            r["played"] -= n
            r["games"] -= n
            if r["placed"] and r["played"] < r["need"]:
                r.update(placed=False, league=None)
            undraw_history(r)
    for g in doc.get("games") or []:
        undraw_game(g)
    refit(rows, {(a, b): x for a, b, x in results})
    for r in had:
        if r["changes"] and r["changes"][-1].get("end"):
            r["changes"][-1]["end"] = list(shown(r)) if r["games"] >= PLACEMENT else None
    return {**doc, "results": results}


def tidy(doc, how, log):
    """how(doc), or the file as it is if that fails: then its draws still say nothing in the ratings (fit()), and the next start tries again."""
    try:
        return how(doc)
    except Exception as e:
        log(f"ratings: past games stay as they are: {type(e).__name__}: {str(e)[:200]}")
        return doc


def undraw(stretches, results):
    """The results without their draws, which come off the stretches they were counted in."""
    at = {s["node"]: s for s in stretches}
    for a, b, (_, drawn, _) in results:
        for s in (at[n] for n in (a, b) if n in at):
            s["games"] = max(0, round(s["games"] - drawn, 4))
    return [[a, b, [won, 0, lost]] for a, b, (won, _, lost) in results if won or lost]


def undraw_game(g):
    if g["winner"] is None and g.get("rated"):
        g["rated"] = [two and [two[0], two[0]] for two in g["rated"]]


def undraw_history(r):
    """Takes the drawn ones of the bot's latest games out of its chart."""
    gone = {g["at"] for g in r["recent"] if g["winner"] is None}
    out, n = [], 0
    for p in r["history"]:
        n += p[0] in gone
        if p[0] not in gone:
            out.append([*p[:3], p[3] - n])
    r["history"] = out
    for g in r["recent"]:
        undraw_game(g)


Q = math.log(10) / 400


def fit(first, links, results, start=None, sure=None):
    """The likeliest ratings given every result, and how sure they are: {node: (rating, standard error)}. A node is a bot over a stretch
    of its games. first: {node: (rating, spread)}, what is known of it without games (spread 0: fixed); links: [(node, node after it,
    how far they may be apart)]; results: {(node, node): [won, drawn, lost]}, whose draws say nothing here; start: ratings to begin the search from;
    sure: the nodes whose standard error is wanted (None: all), the slowest part with many."""
    r = {n: (start or {}).get(n, m) if sd else m for n, (m, sd) in first.items()}
    for a, b, _ in links:
        r[b] = (start or {}).get(b, r[a])
    free = [n for n in r if first.get(n, (0, 1))[1]]
    at = {n: i for i, n in enumerate(free)}
    for _ in range(30):
        slope, h = [0.0] * len(free), [[0.0] * len(free) for _ in free]
        def pull(n, m, force, stiff):
            """force pushes n up and m down; stiff: how hard their distance resists."""
            for x, y, f in ((n, m, force), (m, n, -force)):
                if x in at:
                    slope[at[x]] += f
                    h[at[x]][at[x]] += stiff
                    if y in at:
                        h[at[x]][at[y]] -= stiff
        for n, (m, sd) in first.items():
            if sd:
                slope[at[n]] += (m - r[n]) / sd ** 2
                h[at[n]][at[n]] += 1 / sd ** 2
        for a, b, sd in links:
            pull(b, a, (r[a] - r[b]) / sd ** 2, 1 / sd ** 2)
        for (a, b), (won, _, lost) in results.items():
            p, n = 1 / (1 + 10 ** ((r[b] - r[a]) / 400)), won + lost
            pull(a, b, Q * (won - n * p), Q * Q * n * p * (1 - p))
        low = _cholesky(h)
        step = _back(low, _forward(low, slope))
        for n, d in zip(free, step):
            r[n] += max(-400.0, min(400.0, d))
        if max(map(abs, step), default=0) < 0.1:
            break
    def error(n):
        e = [0.0] * len(free)
        e[at[n]] = 1.0
        return math.sqrt(sum(x * x for x in _forward(low, e)))
    return {n: (r[n], 0.0 if n not in at else error(n) if sure is None or n in sure else None) for n in r}


def _cholesky(a):
    low = []
    for i, line in enumerate(a):
        row_ = []
        for j in range(i):
            row_.append((line[j] - sum(map(operator.mul, row_, low[j]))) / low[j][j])
        row_.append(math.sqrt(line[i] - sum(x * x for x in row_)))
        low.append(row_)
    return low


def _forward(low, b):
    out = []
    for line, x in zip(low, b):
        out.append((x - sum(map(operator.mul, line, out))) / line[-1])
    return out


def _back(low, b):
    out = list(b)
    for i in range(len(b) - 1, -1, -1):
        out[i] /= low[i][i]
        for j in range(i):
            out[j] -= low[i][j] * out[i]
    return out


def row(who, start=FIXED):
    """A bot with no games. start: what it may be worth. games: all that were won or lost; played: this season's of them; need: how many of those until it is placed;
    "against" (with draws) and "stretches" are this season's too; "fresh": a new version has only drawn so far, so its first game that counts is still to come."""
    rd = 0.0 if who == ANCHOR else OURS_RD if ours(who) else START_RD
    return {"r": float(start), "rd": rd, "start": [start, rd], "league": None, "need": PLACEMENT, "placed": False, "past": [], "games": 0, "played": 0, "against": {}, "stretches": [],
            "history": [], "changes": [], "versions": [], "recent": [], "said": None, "day": None, "today": 0, "met": [], "check": None}


def stretch(who, r, results, version=False, count=1):
    """The node that the bot's next game counts for. A stretch ends after STRETCH games or with a new version, and how far the bot may have
    moved in between is the link's spread. Past KEPT_STRETCHES the oldest two become one. count: what the game counts for (league_rules.weight)."""
    if who == ANCHOR:
        return who
    old = r["stretches"]
    if not old or version or old[-1]["games"] >= STRETCH:
        old.append({"node": f"{who}#{int(old[-1]['node'].rsplit('#', 1)[1]) + 1 if old else 0}", "games": 0, "spread": NEW_VERSION if version else DRIFT})
        if len(old) > KEPT_STRETCHES:
            gone = old.pop(0)["node"]
            for pair in [p for p in results if gone in p]:
                won = results.pop(pair)
                to = tuple(old[0]["node"] if n == gone else n for n in pair)
                results[to] = [a + b for a, b in zip(results.get(to, (0, 0, 0)), won)]
    old[-1]["games"] = round(old[-1]["games"] + count, 4)
    return old[-1]["node"]


def first(r, version, winner):
    """Whether this game is the first of a new version that counts. version: whether it is the version's first; a draw leaves that to the next game."""
    version = r.pop("fresh", False) or version
    if version and not winner:
        r["fresh"] = True
    return bool(version and winner)


def refit(rows, results):
    """Every bot's "r" and "rd" in rows, from all the results so far."""
    first, links, start = {ANCHOR: (FIXED, 0)}, [], {}
    for who, r in list(rows.items()):
        nodes = r["stretches"]
        if nodes:
            first[nodes[0]["node"]] = tuple(r["start"])
            links += [(a["node"], b["node"], b["spread"]) for a, b in zip(nodes, nodes[1:])]
            start.update({n["node"]: n.get("r", r["r"]) for n in nodes})
    got = fit(first, links, results, start)
    for r in list(rows.values()):
        for n in r["stretches"]:
            n["r"] = round(got[n["node"]][0], 2)
        if r["stretches"]:
            r["r"], r["rd"] = got[r["stretches"][-1]["node"]]


def new(who, r):
    """Whether a bot has never been placed: nobody is matched with it but by its own placement games."""
    return not ours(who) and r["games"] < PLACEMENT


def middle(rows):
    """Where a new bot's placement starts."""
    v = [r["r"] for w, r in rows.items() if not new(w, r)]
    return statistics.median(v) if v else FIXED


def month(now):
    return time.strftime("%Y-%m", time.gmtime(now))


def sizes(n, most):
    """How many bots each league gets, from the top, for n of them."""
    k = 1 if n < SECOND else min(most, (n + LEAGUE // 2) // LEAGUE)
    return [n // k + (i < n % k) for i in range(k)]


def shown(r):
    """A rating and its ± (two standard errors), as people see them. Leagues go by these, so that a page never says one thing and does another."""
    return round(r["r"]), round(2 * r["rd"])


def clearly(r, line):
    """1: the rating is over the line by its ± or more; -1: under it by as much; else 0."""
    rating, pm = shown(r)
    return 0 if line is None else 1 if rating >= line + pm else -1 if rating <= line - max(pm, 1) else 0


def league_at(rating, leagues):
    """The place in leagues of a rating, by the lines alone."""
    return next((i for i, x in enumerate(leagues) if x["line"] is None or rating >= x["line"]), len(leagues) - 1)


def place(r, leagues):
    """After a game: gives a bot its league when its placement games are done; later moves it up, never down. leagues: the season's."""
    if not r["placed"]:
        if r["played"] >= r["need"]:
            r.update(placed=True, league=leagues[league_at(round(r["r"] - (CAREFUL * r["rd"] if r["games"] == r["played"] else 0)), leagues)]["name"])
        return
    at = next((i for i, x in enumerate(leagues) if x["name"] == r["league"]), 0)
    up = next((i for i in range(at) if clearly(r, leagues[i]["line"]) > 0), at)
    if up < at:
        r["league"] = leagues[up]["name"]


def outlook(r, leagues):
    """{"line": its league's, "next": the league above, with the rating that takes the bot there now ("at"), or None, "track": the league it would start the next season in, if that's a lower one};
    None before it has a league."""
    at = next((i for i, x in enumerate(leagues) if r["placed"] and x["name"] == r["league"]), None)
    if at is None:
        return None
    line = leagues[at]["line"]
    return {"line": line, "next": {**leagues[at - 1], "at": leagues[at - 1]["line"] + shown(r)[1]} if at else None, "track": leagues[league_at(shown(r)[0], leagues)]["name"] if clearly(r, line) < 0 else None}


def season_over(rows, there, names, everyone=False, lay=None):
    """(standings, the rows a new season begins with, its leagues), from a season's last rows, which stay as they are. there: the ids of
    others' bots that are on the ladder now; names: the leagues there can be, from the lowest up. everyone: ours take places too (server/league.py).
    lay: who gets which league from {bot: its new rating}, if not by sizes() alone (league_needs.layout)."""
    all_ = sorted((w for w in rows if (everyone or not ours(w)) and rows[w]["played"]), key=lambda w: (-rows[w]["r"], w))
    active, idle = [w for w in all_ if rows[w]["played"] >= ACTIVE], [w for w in all_ if rows[w]["played"] < ACTIVE]
    stay = [w for w in active if w in there]
    mean = sum(rows[w]["r"] for w in active) / len(active) if active else FIXED
    out = {}
    for w, x in rows.items():
        if ours(w):
            r, rd = x["r"], x["rd"] and math.hypot(x["rd"], DRIFT)
        elif new(w, x):
            r, rd = x["r"], x["rd"]
        else:
            r, rd = mean + KEEP * (x["r"] - mean), min(START_RD, math.hypot(x["rd"], SEASON_SPREAD))
        out[w] = {**x, "r": r, "rd": rd, "start": [r, rd], "league": None, "need": max(AGAIN, PLACEMENT - x["games"]), "placed": False, "played": 0, "against": {}, "stretches": []}
    count, to, leagues, at = sizes(len(stay), len(names)), {}, [], 0
    for name, n in zip(names[:len(count)][::-1], count):
        to.update(dict.fromkeys(stay[at:at + n], name))
        at += n
        leagues.append({"name": name, "line": round((out[stay[at - 1]]["r"] + out[stay[at]]["r"]) / 2) if at < len(stay) else None})
    if lay:
        to, leagues = lay({w: out[w]["r"] for w in stay})
    def moved(w):
        a, b = rows[w]["league"], to.get(w)
        up = names.index(b) - names.index(a) if a in names and b in names else 0
        return "up" if up > 0 else "down" if up < 0 else None
    standings = [{"who": w, "place": i + 1, "league": rows[w]["league"], "next": to.get(w), "moved": moved(w)} for i, w in enumerate(active)]
    return standings + [{"who": w, "place": None, "league": rows[w]["league"], "next": None, "moved": None} for w in idle], out, leagues


def choose(who, rows, free, now, rng=random):
    """Whom a bot plays next, or None. rows: {id: row()}; free: the ids that could play it now, ours among them.
    A new bot starts in the middle and then meets whoever is nearest to where its results have put it so far, of our bots and rated ones.
    A rated one meets those within NEAR points, the one it met longest ago first; past that nobody, but for one pair every ALONE_S."""
    me = rows[who]
    there = [x for x in free if x != who and not new(x, rows[x])]
    if not there:
        return None
    gap = lambda x: abs(rows[x]["r"] - me["r"])
    met = {}
    for x, at in me["met"]:
        met[x] = max(at, met.get(x, 0))
    if new(who, me):
        last = [x for x, _ in me["met"][-1:]]
        return min(there, key=lambda x: (gap(x) + 100 * (x in last), rng.random()))
    more = min(WIDER, max(0, me["rd"] - SETTLED_RD))
    for step in NEAR:
        near = [x for x in there if gap(x) <= min(NEAR[-1], step + more)]
        if near:
            return min(near, key=lambda x: (met.get(x, 0), gap(x), rng.random()))
    return min(there, key=gap) if now - max(met.values(), default=0) >= ALONE_S else None


# ---------- what a bot says it is ----------

def plain_text(text, longest):
    """One line of plain ASCII, or None."""
    s = " ".join(str(text or "").split())
    return s if s and len(s) <= longest and s.isascii() and s.isprintable() else None


def version_in(headers):
    """({"label", "note"} or None, what's wrong or None) of a request's headers."""
    label, note = headers.get(VERSION), headers.get(NOTE)
    if label is None:
        return None, None
    if not LABEL.fullmatch(label.strip()):
        return None, f"{VERSION}: up to 40 letters, digits and . _ + / -, beginning with a letter or digit"
    short = plain_text(note, version_notes.LONGEST)
    return {"label": label.strip(), "note": short}, f"{NOTE}: up to {version_notes.LONGEST} plain ASCII characters on one line" if note and note.strip() and not short else None


def commitment_in(text):
    """{"value", "kind"} of a commitment as its tool prints it, or None."""
    v = str(text or "").strip()
    return next(({"value": v, "kind": k} for k, form in COMMITMENTS.items() if form.fullmatch(v)), None)


def same(a, b):
    """Whether two versions (or what a bot says it is) are one: the same label, and the same commitment or none."""
    return bool(a) == bool(b) and (not a or (a["label"], (a.get("commitment") or {}).get("value")) == (b["label"], (b.get("commitment") or {}).get("value")))


def line(r, other, i, before, after, how, at, mark=None, had=None):
    """Adds a game to the history of the bot's versions: each of "changes" has what came of its games. Call after _version(). i: 0 won, 1 drawn, 2 lost, 3 left.
    before, after: [rating, ±] as shown, or None; how: what shows that it picks its own moves ("open", "sealed", "proven"), or None: only its author says so;
    mark: {"value", "kind"}, which program it was; had: what the version had against each before this game, for one that began before these were kept."""
    x = r["changes"][-1]
    if "against" not in x:      # its first game, or its first since these are kept
        once = sum(same(x, y) for y in r["changes"]) == 1
        x.update(note=next((v.get("note") for v in r["versions"] if same(v, x)), None), start=before, against=had if had and once else {})
    n = x["against"].setdefault(other, [0, 0, 0, 0])
    n[i] += 1
    x.update(end=after, how=how, to=at, **({"mark": mark} if mark else {}))


def lines(r, name):
    """That history for a page, the newest version first. name: what a bot is called."""
    return [{"label": x["label"], "note": next((v["note"] for v in r["versions"] if same(v, x)), x.get("note")), "at": x["at"], "to": x["to"], "start": x["start"], "end": x["end"], "how": x["how"], "commitment": x.get("commitment") or x.get("mark"),
             **dict(zip(("won", "drawn", "lost", "unfinished"), map(sum, zip(*x["against"].values())))),
             "against": [{"name": name(w), **dict(zip(("won", "drawn", "lost", "unfinished"), n))} for w, n in x["against"].items()]} for x in r["changes"][::-1] if x.get("against")]


def digest(v):
    return hashlib.sha256(json.dumps(v, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:20]


def changed(before, after):
    """The positions both games had and the bot answered differently."""
    return {k for k in before.keys() & after.keys() if before[k] != after[k]}


class Ladder:
    def __init__(self, pt, registry, clock=time.time, log=print, rng=None, on=OPEN):
        self.pt, self.reg, self.clock, self.log = pt, registry, clock, log
        self.on, self.trial = on in ("1", "trial"), on == "trial"
        self.public_on = self.on and not self.trial
        self.dir = "playtest/ladder-trial" if self.trial else "playtest/ladder"
        self.rng = rng or random.Random()
        self.lock = asyncio.Lock()
        self.doc = {"season": None, "leagues": [{"name": CONFIG["leagues"][0], "line": None}], "seasons": [], "config": dict(CONFIG), "bots": {}, "sets": {}, "results": [], "games": [], "recent": [], "greedy": FIXED}
        self.dirty = False
        self.answers = {}       # (playtest, game, bot id) -> (when it was claimed, {position: answer})
        self.looked = 0         # when the pool's maps were last read
        self.wrong = {}         # bot id -> what's wrong with its headers

    @property
    def config(self):
        return self.doc["config"]

    @property
    def bots(self):
        return self.pt.runner.api_bots

    @property
    def api(self):
        return self.pt.runner.api

    def load(self):
        raw = self.pt.store.read(self.dir + ".json") if self.on else None     # a file that can't be read raises: it is never written over
        if raw:
            d = tidy(rescale(json.loads(raw)), undrawn, self.log)
            self.doc = {**self.doc, **d, "config": {**CONFIG, **(d.get("config") or {})}}

    async def _save(self):
        self.dirty, text = False, json.dumps(self.doc, separators=(",", ":"))       # here, not in the thread: what a bot says can change it
        try:
            await asyncio.get_running_loop().run_in_executor(None, self.pt.store.write, self.dir + ".json", text)
        except Exception:
            self.dirty = True
            raise

    def row(self, who):
        return self.doc["bots"].setdefault(who, self.fresh(who))

    def fresh(self, who):
        return row(who, next((x.get("start", FIXED) for x in self.config["ours"] if ours(who) and x["bot"] == who.removeprefix(OURS)), FIXED))

    def ours(self):
        """Our bots that play now."""
        return [ANCHOR, *(OURS + x["bot"] for x in self.config["ours"] if OURS + x["bot"] != ANCHOR)]

    # what the bots say ----------------------------------------------------
    def said(self, bot, headers, connecting):
        """A request of the bot's. connecting: one that every bot makes as it starts, so that no label there is no label."""
        if not self.on:
            return
        v, wrong = version_in(headers)
        v, wrong = self._committed(bot, headers, v, wrong)
        self.wrong[bot["id"]] = wrong
        if v is None and (wrong or not connecting):
            return      # a header that can't be read changes nothing
        old = (self.doc["bots"].get(bot["id"]) or {}).get("said")
        if v is None and old is None or v and old and same(old, v) and v["note"] in (None, old["note"]):
            return
        r = self.row(bot["id"])
        known = next((x for x in r["versions"] if v and same(x, v)), None)
        r["said"] = v and {**v, "at": known["at"] if known else old["at"] if old and same(old, v) else int(self.clock())}
        if known and v["note"]:
            known.update(note=v["note"], **({"noted": int(self.clock())} if known["note"] not in (None, v["note"]) else {}))
        self.dirty = True

    def _committed(self, bot, headers, v, wrong):
        """What a bot says it is, with its commitment. The ladder has none (server/practice.py does)."""
        return v, wrong

    def told(self, bot):
        """For the bot's own GET /me."""
        said = (self.doc["bots"].get(bot["id"]) or {}).get("said")
        wrong = self.wrong.get(bot["id"])
        return {"on": bool((bot.get("ladder") or {}).get("on")), "version": said and said["label"], **({"problem": wrong} if wrong else {})}

    def versions(self, rec):
        """What each bot of a game about to begin says it is."""
        return {who: (self.doc["bots"].get(who) or {}).get("said") for who in rec["ladder"]["who"] if not ours(who)}

    def heard(self, rec, s, name, body, seeds, action):
        """One answer of a bot, kept for the comparison of versions."""
        bot = self.bots.named(name)
        if not self.on or not bot or s["n"] != 0 or not action or bot["id"] not in rec["ladder"]["who"]:
            return
        key, player = (rec["id"], s["n"], bot["id"]), int(body["state"]["gameState"]["currentTurnPId"])
        if (self.answers.get(key) or (None,))[0] != s["at"]:
            self.answers[key] = (s["at"], {})
        self.answers[key][1][digest([body["state"], seeds[player]])] = digest(action)

    def left(self, rec, s, name):
        """The bot `name` stopped answering in a game being played: its loss, if its opponent is there and it wasn't us who turned it off."""
        b = self.bots.named(name)
        others = [self.bot(w) for w in rec["ladder"]["who"] if not ours(w) and not (b and w == b["id"])]
        if b and not b.get("held") and not rec["ladder"].get("quiet") and not any(o is None or self.api.gone(o["name"]) for o in others):
            s["gone"] = b["id"]

    # who can play ---------------------------------------------------------
    def bot(self, who):
        return self.bots.bots.get(who)

    def joined(self, b):
        """Whether the bot is on the ladder: its owner's switch, and nothing that keeps it off."""
        import playtest_bots
        e = b and self.reg.get(b["name"])
        return bool(e and (b.get("ladder") or {}).get("on") and b["enabled"] and not (b.get("hidden") and not self.trial or b.get("held") or b.get("deleted"))
                    and self.takes(b, e) and not any(playtest_bots.NEVER_ARENA.search(str(x or "")) for x in (b["name"], e.get("awbw"), b.get("owner"))))

    def takes(self, b, e=None):
        """Whether bots of this one's kind play here: those that connect over the bot API. e: its registry entry, where the kind it plays as counts too."""
        return not b.get("module") and (e is None or e.get("mode") == "session")

    def away(self, b, rec):
        """Whether the bot has been gone too long for a game that waits for it."""
        return self.api.silent(b["name"]) >= AWAY_S

    def today(self, who):
        r = self.doc["bots"].get(who)
        return r["today"] if r and r["day"] == P.today(self.clock()) else 0

    def _count(self, who, n):
        r, d = self.row(who), P.today(self.clock())
        r["today"], r["day"] = max(0, (r["today"] if r["day"] == d else 0) + n), d

    def ready(self, b, games=2):
        """Whether the bot can start a set now, and nobody's playtest waits for it."""
        if not self.joined(b) or self.today(b["id"]) + games > self.config["per_day"]:
            return False
        name, e = b["name"], self.reg.get(b["name"])
        if any(b["id"] in (x["a"], x["b"]) for x in self.doc["sets"].values()) or self.reg.used_today(name) + games > e["caps"]["per_day"] - SPARE:
            return False
        if any(name in P.outside_of(r) and not P.background(r) and any(s["state"] == "pending" for s in r["slots"]) for r in self.pt.recs.values()):
            return False
        return self.pt._outside_free(name)

    @staticmethod
    def same_owner(a, b):
        """Bots of one account; without an account (added by the operator), of the same owner's name."""
        if a.get("account") and b.get("account"):
            return a["account"] == b["account"]
        return str(a.get("owner") or "").casefold() == str(b.get("owner") or "").casefold()

    def free(self, b):
        """The ids that could play this bot now."""
        return ([x["id"] for x in self.bots.bots.values() if x["id"] != b["id"] and not self.same_owner(b, x) and self.ready(x)]
                + [w for w in self.ours() if w.removeprefix(OURS) in P.CLOUD_BOTS + P.CLOUD_RATED])

    # the matchmaker -------------------------------------------------------
    def spec(self, who):
        if ours(who):
            v = who.removeprefix(OURS)
            f = next((f for f in P.FLAKBOTS.values() if f["variant"] == v), None)
            return {"house": P.FLAKBOT, "variant": v, "name": f["name"]} if f else {"house": v}
        return {"outside": self.bot(who)["name"]}

    def _maps(self):
        """The pool's maps that are in the store and can be played: [the record's "map"]. Blocking."""
        out, self.looked = [], self.clock()
        for mid in self.config["pool"]:
            m, v = self.pt.kept_map(mid)
            check = self.pt.map_check(m) if m else None
            if not check or P.policy(check) or P.ghosts(m, check["armies"], self.pt.kinds):
                continue
            self.pt.measure(mid, m)
            if v is None:       # the games keep to this version of the map
                v = self.pt.map_version(m)
                self.pt.keep_version(mid, m, v)
            out.append({"id": mid, "v": v, "name": str(m.get("Name") or f"Map {mid}")[:80], "author": str(m.get("Author") or "")[:40] or None,
                        "width": check["width"], "height": check["height"], "armies": [{"code": a["code"], "country": a["country"]} for a in check["armies"]]})
        return out

    @staticmethod
    def rules():
        import bot_api
        return {"funds": 1000, "fog": False, "banned": list(bot_api.BANS), "lab_units": []}

    def no_map(self, b):
        """Whether every map of the pool is too big for this bot (its owner's "largest", server/api_bots.py)."""
        r = (self.reg.get(b["name"]) or {}).get("rules")
        return bool(r) and self.pt.none_fits(self.config["pool"], r["max_side"], r["max_area"])

    def refusal(self, who, rules, size, cos):
        import playtest_bots
        if ours(who):
            v = who.removeprefix(OURS)      # a CLOUD_RATED bot is told these games' bans, as the league tells it its own
            return P.house_refusal(v, {**rules, "banned": P.DEFAULT_BANS} if v in P.CLOUD_RATED else rules, size)
        return playtest_bots.refusal(self.reg.get(self.bot(who)["name"]), rules, size, cos)

    def _record(self, who, m, cos, rules, seeds, **more):
        import playtest_bots
        lineup = [self.spec(w) for w in who]
        rec = {"id": secrets.token_hex(5), "created": int(self.clock()), "status": "queued", "games": len(seeds), "cos": list(cos), "rules": rules,
               "visibility": "unlisted", "featurable": False, "ladder": {"who": list(who), "season": self.doc["season"], **more}, "no_train": True, "max_days": self.config["max_days"], "map": m,
               "by": {"twitch_id": "operator", "login": "ladder"},
               "slots": [{"n": n, "state": "pending", "by": None, "at": None, "tries": 0, "seed": luck, "bot_seed": bot} for n, (luck, bot) in enumerate(seeds)],
               "feature": {"state": "off", "game": None}, "started": None, "finished": None, "error": None, "report": None, "lineup": lineup}
        for k, name in zip(("outside", "outside2"), P.outside_names(lineup)):
            rec[k] = playtest_bots.credit_of(self.reg.get(name))
        return rec

    def _rows(self, b, them):
        return {w: self.doc["bots"].get(w) or self.fresh(w) for w in (b["id"], *them)}

    def _choose(self, b, rows, them):
        return choose(b["id"], rows, them, self.clock(), self.rng)

    def _pair(self, b, maps):
        """A pair of games for this bot, or None."""
        me = self.row(b["id"])
        if not me["games"]:
            r = middle({**{w: self.fresh(w) for w in self.ours()}, **self.doc["bots"]})
            me.update(r=r, start=[r, START_RD])
        them = self.free(b)
        rows = self._rows(b, them)
        while who := self._choose(b, rows, them):
            two = [b["id"], who]
            self.rng.shuffle(two)
            late = self.doc["recent"][-(len(maps) - 1):] if len(maps) > 1 else []
            for m in sorted(maps, key=lambda m: (m["id"] in late, self.rng.random())):
                rules, size = self.rules(), (m["width"], m["height"])
                cos = self._cos(two, rules)
                if not any(self.refusal(w, rules, size, [c for c in cos if co_pick.tier_of(c) is None]) for w in two):
                    return self._record(two, m, cos, rules, [(secrets.randbelow(P.SEED_MAX), secrets.randbelow(P.SEED_MAX)) for _ in two])
            them = [x for x in them if x != who]
        return None

    def _cos(self, two, rules):
        """The two COs of a pair, which both games have."""
        return [self.rng.choice(self.config["cos"]) for _ in two]

    def _again(self, b):
        """The game that this version of the bot is compared with, to be played again, or None. Blocking."""
        r = self.doc["bots"].get(b["id"]) or {}
        c, every = r.get("check"), self.config["quiet_every"]
        if not (every and c and not c["varies"] and r["said"] and r["said"]["label"] == c["label"]) or not (c["again"] or r["games"] - c["at"] >= every):
            return None
        old = self.pt.get(c["game"])
        if not old or not self.ready(b, 1):
            return None
        s = old["slots"][0]
        return {**self._record(old["ladder"]["who"], old["map"], old["cos"], old["rules"], [(s["seed"], s["bot_seed"])], quiet=b["id"]), "max_days": old["max_days"]}

    async def tick(self):
        """Counts what has finished, lets go of games nobody is there for, and starts new ones."""
        if not self.on:
            return
        await self.bots.all()
        async with self.lock:
            await self._settle()
            await self._let_go()
            if await self._turn():
                await self._start()
            if self.dirty:
                await self._save()

    async def _turn(self):
        """Whether games may begin: the season is this month's. If the last one is over and its games are done, its standings are kept and
        the new one begins, in one write: a relay stopped before that does it again, with the same standings."""
        now, d, loop = month(self.clock()), self.doc, asyncio.get_running_loop()
        if d["season"] is None:
            d["season"], self.dirty = now, True
        if d["season"] == now:
            return True
        if d["sets"] or not self.pt.opened.is_set():
            return False
        there = [b["id"] for b in self.bots.bots.values() if b["id"] in d["bots"] and self.joined(b)]
        standings, rows, leagues = season_over(d["bots"], there, self.config["leagues"])
        for x in standings:
            old = d["bots"][x["who"]]
            x.update(name=self.name(x["who"]), author=(self.bot(x["who"]) or {}).get("owner"), rating=round(old["r"]), pm=round(2 * old["rd"]), games=old["played"],
                     versions=[{"label": v["label"], "games": v["season"][d["season"]]} for v in old["versions"] if v["season"].get(d["season"])])
            if x["place"]:
                rows[x["who"]]["past"] = [*old["past"], {"season": d["season"], "place": x["place"], "of": sum(1 for y in standings if y["place"]), "league": x["league"]}]
        mine = [{"who": w, "name": self.name(w), "rating": round(d["bots"][w]["r"]), "pm": round(2 * d["bots"][w]["rd"]), "games": d["bots"][w]["played"]} for w in self.ours() if (d["bots"].get(w) or {}).get("played")]
        if standings:
            await loop.run_in_executor(None, self.pt.store.write, f"{self.dir}/season-{d['season']}.json",
                                       json.dumps({"greedy": FIXED, "season": d["season"], "ended": int(self.clock()), "leagues": d["leagues"], "next_leagues": leagues, "standings": standings, "ours": mine, "rows": d["bots"], "results": d["results"]}))
        after = {**d, "season": now, "leagues": leagues, "seasons": [*d["seasons"], d["season"]] if standings else d["seasons"], "bots": rows, "results": []}
        await loop.run_in_executor(None, self.pt.store.write, self.dir + ".json", json.dumps(after, separators=(",", ":")))
        for k, x in d["bots"].items():      # a bot that called meanwhile
            rows.setdefault(k, x)["said"] = x["said"]
        self.doc = after
        self.log(f"ladder: season {d['season']} is over: {len(standings)} bots; {now}: leagues {leagues}")
        return True

    async def _start(self):
        cfg, loop = self.config, asyncio.get_running_loop()
        if not cfg["on"] or not self.pt.opened.is_set() or self.pt.budget and not self.pt.budget.open():
            return
        maps = None
        waiting = [b for b in self.bots.bots.values() if self.joined(b)]
        self.rng.shuffle(waiting)
        for b in sorted(waiting, key=lambda b: self.today(b["id"])):
            if len(self.doc["sets"]) >= cfg["sets"] or not self.pt.cloud.ladder_room():
                return
            rec = await loop.run_in_executor(None, self._again, b)
            # A bot that finds every map too big waits, and the maps are looked at again within the hour.
            if not rec and self.ready(b) and not (self.no_map(b) and self.clock() - self.looked < 3600):
                if maps is None:
                    maps = await loop.run_in_executor(None, self._maps)
                    if not maps:
                        self.log("ladder: no map of the pool is in the store")
                rec = self._pair(b, maps)
            if not rec:
                continue
            one, two = rec["ladder"]["who"]
            self.doc["sets"][rec["id"]] = {"a": one, "b": two, "at": rec["created"], "counted": [], "quiet": rec["ladder"].get("quiet")}
            for x, y in ((one, two), (two, one)):
                if not ours(x):
                    self._count(x, len(rec["slots"]))
                    if not rec["ladder"].get("quiet"):
                        self.row(x)["met"] = [*self.row(x)["met"], [y, rec["created"]]][-30:]
            self.doc["recent"] = [*self.doc["recent"], rec["map"]["id"]][-20:]
            await self._save()      # before the games, so that none is ever played and not counted
            await self.pt.add(rec)
            self.log(f"ladder: set {rec['id']} on {rec['map']['name']}: {' vs '.join(P.label_of(x) for x in rec['lineup'])}" + (" (played again)" if rec["ladder"].get("quiet") else ""))

    async def _let_go(self):
        """A pair's games that haven't begun, once a bot of it has left the ladder or been away for a while, or the season is over."""
        over = self.doc["season"] not in (None, month(self.clock()))
        for pid in list(self.doc["sets"]):
            rec = self.pt.recs.get(pid)
            if not rec or not any(s["state"] == "pending" for s in rec["slots"]):
                continue
            if over:
                await self.pt.drop_waiting(pid, "The season ended before this game.")
                continue
            for who in rec["ladder"]["who"]:
                b = None if ours(who) else self.bot(who)
                if not ours(who) and (not b or not self.joined(b) or self.away(b, rec)):
                    await self.pt.drop_waiting(pid, "A bot left or went offline before this game.")
                    break

    # what games came to ---------------------------------------------------
    async def _settle(self):
        loop = asyncio.get_running_loop()
        for pid, x in list(self.doc["sets"].items()):
            rec = await loop.run_in_executor(None, self.pt.get, pid)
            if not rec:
                if self.clock() - x["at"] > 600:      # it was never queued: a relay stopped just then
                    self._forget(pid)
                continue
            for s in sorted(rec["slots"], key=lambda s: s.get("at") or 0):
                if s["n"] in x["counted"] or s["state"] in ("pending", "claimed"):
                    continue
                x["counted"].append(s["n"])
                self.dirty = True
                if x["quiet"]:
                    await self._compare(rec, s, x["quiet"])
                elif s["state"] == "done" or s.get("gone"):
                    await self._rate(rec, s)
                    if s["state"] == "done":
                        await self._keep_answers(rec, s)
                elif not s.get("begun") or s["state"] == "cancelled":
                    for who in rec["ladder"]["who"]:
                        if not ours(who):
                            self._count(who, -1)
                    self._dropped(rec)
                for who in rec["ladder"]["who"]:
                    self.answers.pop((pid, s["n"], who), None)
            if rec["status"] not in ("queued", "running"):
                self._forget(pid)
            if self.dirty:
                await self._save()

    def _dropped(self, rec):
        """A game of this set wasn't played."""

    def _forget(self, pid):
        self.doc["sets"].pop(pid, None)
        self.dirty = True

    @staticmethod
    def seats(rec, n):
        """The ids of players 1 and 2 in game n."""
        a, b = rec["ladder"]["who"]
        return (a, b) if n % 2 == 0 else (b, a)

    async def _rate(self, rec, s):
        now = int(self.clock())
        who, said = self.seats(rec, s["n"]), s.get("versions") or {}
        gone = who.index(s["gone"]) if s["state"] != "done" else None
        winner = 2 - gone if gone is not None else int((s.get("stats") or {}).get("winner") or 0) or None
        score = 0.5 if winner is None else 1.0 if winner == 1 else 0.0
        two = [self.row(w) for w in who]
        results = {(a, b): x for a, b, x in self.doc["results"]}
        new_ = [first(r, not ours(w) and self._version(r, said.get(w), now), winner) for w, r in zip(who, two)]
        if winner:
            nodes = tuple(stretch(w, r, results, version=v) for w, r, v in zip(who, two, new_))
            pair, i = (nodes, 0 if winner == 1 else 2) if nodes[0] < nodes[1] else (nodes[::-1], 2 if winner == 1 else 0)
            results[pair] = [x + (k == i) for k, x in enumerate(results.get(pair, (0, 0, 0)))]
            self.doc["results"] = [[a, b, x] for (a, b), x in results.items()]
            rows = {w: dict(r) for w, r in self.doc["bots"].items()}
            await asyncio.get_running_loop().run_in_executor(None, refit, rows, results)
            for r in two:
                r["games"] += 1
                r["played"] += 1
            for w, x in rows.items():       # a game moves others' ratings too, and may take them up
                r = self.doc["bots"][w]
                r.update(r=x["r"], rd=x["rd"])
                if not ours(w):
                    place(r, self.doc["leagues"])
        game = {"season": rec["ladder"]["season"], "id": rec["id"], "n": s["n"], "map": rec["map"]["name"], **({"tier": co_pick.tier_of(rec["cos"][0])} if rec["ladder"].get("picks") else {}), "at": now, "day": (s.get("stats") or {}).get("day") or s.get("live_day"), "winner": winner,
                "forfeit": None if gone is None else gone + 1,
                "seats": [{"who": w, "co": (s.get("cos") or rec["cos"])[i], "version": (said.get(w) or {}).get("label")} for i, w in enumerate(who)]}
        for i, (w, r) in enumerate(zip(who, two)):
            mine = score if i == 0 else 1 - score
            r["against"].setdefault(who[1 - i], [0, 0, 0])[0 if mine == 1 else 2 if mine == 0 else 1] += 1     # won, drawn, lost
            if not ours(w):
                v, season = self._current(r), rec["ladder"]["season"]
                v["games"] += 1
                if winner:
                    v["season"][season] = v["season"].get(season, 0) + 1
            if winner:
                r["history"] = [*r["history"], self._point(r, now)][-KEPT_HISTORY:]
            r["recent"] = [game, *r["recent"]][:KEPT_RECENT]
        self.doc["games"] = [game, *self.doc["games"]][:KEPT_GAMES]
        self.log(f"ladder: {rec['id']} game {s['n']}: {[self.name(w) for w in who]}, winner {winner}" + (" (the other went offline)" if gone is not None else ""))

    @staticmethod
    def _point(r, at):
        return [at, *shown(r), r["games"]]

    @staticmethod
    def _current(r):
        return next(v for v in r["versions"] if same(v, r["changes"][-1]))

    def _version(self, r, said, now):
        """Notes the version a bot played this game as. Whether it is another than its last game's."""
        what = {"label": said["label"] if said else None, **({"commitment": said["commitment"]} if said and said.get("commitment") else {})}
        if r["changes"] and same(r["changes"][-1], what):
            return False
        first = not r["changes"]
        r["changes"] = [*r["changes"], {**what, "at": now}][-KEPT_VERSIONS:]
        old = next((v for v in r["versions"] if same(v, what)), None)
        if old:
            r["versions"].remove(old)       # the ones played least lately are let go first
        r["versions"] = [*r["versions"], old or {**what, "note": said and said["note"], "at": said["at"] if said else now, "games": 0, "season": {}, "quiet": []}][-KEPT_VERSIONS:]
        return not first

    # the same version, playing differently --------------------------------
    def _uses_seed(self, who):
        """Whether the bot's last connection test showed that it uses botSeed. Blocking."""
        try:
            d = json.loads(self.pt.store.read(f"playtest/bot-tests/{who}.json") or "null") or {}
            return (((d.get("last") or {}).get("seed")) or {}).get("result") == "uses"
        except (ValueError, AttributeError):
            return False

    async def _keep_answers(self, rec, s):
        """A version's first game against one of ours is the one it is compared with later."""
        who = next((w for w in rec["ladder"]["who"] if not ours(w)), None)
        said = (s.get("versions") or {}).get(who)
        got = self.answers.get((rec["id"], s["n"], who))
        if s["n"] != 0 or not got or not said or not any(ours(w) for w in rec["ladder"]["who"]):
            return
        r, loop = self.row(who), asyncio.get_running_loop()
        if r["check"] and r["check"]["label"] == said["label"] or not await loop.run_in_executor(None, self._uses_seed, who):
            return
        await loop.run_in_executor(None, self.pt.store.write, f"{self.dir}/{who}.json", json.dumps({"label": said["label"], "first": got[1], "again": None}))
        r["check"] = {"label": said["label"], "game": rec["id"], "at": r["games"], "again": False, "varies": False}

    async def _compare(self, rec, s, who):
        """A game played again: the bot's answers beside those it gave before."""
        r, loop = self.row(who), asyncio.get_running_loop()
        c, said, got = r["check"], (s.get("versions") or {}).get(who), self.answers.get((rec["id"], s["n"], who))
        if not c or not said or said["label"] != c["label"]:
            return
        c["at"], c["again"] = r["games"], False
        if s["state"] != "done" or not got:
            return
        path = f"{self.dir}/{who}.json"
        old = json.loads(await loop.run_in_executor(None, self.pt.store.read, path) or "null")
        if not old or old["label"] != c["label"]:
            return
        now, other = got[1], changed(old["first"], got[1])
        if old["again"] is None:
            if not other:
                return
            old["again"], c["again"] = now, True        # once more, before anything is said
        elif other & old["again"].keys() and not changed(old["again"], now):
            v = next((v for v in r["versions"] if v["label"] == c["label"]), None)
            if v:
                v["quiet"] = [*v["quiet"], int(self.clock())][-20:]
            old.update(first=now, again=None)
            self.log(f"ladder: {self.name(who)} plays differently than before, same version ({c['label']})")
        else:
            c["varies"] = True      # its moves change from game to game: nothing can be said about it
        await loop.run_in_executor(None, self.pt.store.write, path, json.dumps(old))

    async def loop(self, every=EVERY_S):
        while True:
            try:
                await self.tick()
            except Exception as e:
                self.log(f"ladder: {type(e).__name__}: {str(e)[:200]}")
            await asyncio.sleep(every)

    # what people see ------------------------------------------------------
    def name(self, who):
        import api_bots
        b = self.bot(who)
        return P.label_of(self.spec(who)) if ours(who) else api_bots.called(b) if b else "a deleted bot"

    def seen(self, b):
        """Whether the bot has a public page."""
        r = self.doc["bots"].get(b["id"])
        return not (b.get("hidden") and not self.trial or b.get("deleted") or not self.takes(b) or b.get("held") or b.get("account") in (self.bots.doc.get("blocked") or {})) and (self.joined(b) or bool(r and (r["games"] or r.get("proven"))))

    def _line(self, who):
        r, house, b = self.doc["bots"].get(who) or self.fresh(who), ours(who), self.bot(who)
        show = house or r["placed"]
        return {"name": self.name(who), "author": None if house else b.get("owner"), "ours": house, "league": r["league"] if show else None, "placement": None if show else [min(r["played"], r["need"]), r["need"]], "rating": round(r["r"]) if show else None, "pm": round(2 * r["rd"]) if show else None,
                "games": r["played"], "version": r["said"] and version_notes.fit(r["said"]["label"]), "state": "up" if house else self.api.state(b["name"])}

    def _who(self, who):
        """A bot as others' pages name it. gone: it has no page."""
        b = self.bot(who)
        page = ours(who) or bool(b and self.seen(b))
        return {"name": self.name(who) if page else "a bot that left", "ours": ours(who), "gone": not page}

    def _game(self, g):
        return {**{k: g[k] for k in ("id", "n", "map", "at", "day", "winner", "forfeit")}, "tier": g.get("tier"),
                "seats": [{**self._who(x["who"]), "co": x["co"], "version": version_notes.fit(x["version"])} for x in g["seats"]]}

    def public(self):
        who = [b["id"] for b in self.bots.bots.values() if self.joined(b) and self.seen(b)]
        rows = sorted((self._line(w) for w in who), key=lambda x: (x["rating"] is None, -(x["rating"] or 0), -x["games"], x["name"]))
        mine = sorted((self._line(w) for w in self.ours()), key=lambda x: -x["rating"])
        return {"season": self.doc["season"], "seasons": self.doc["seasons"][::-1], "leagues": self.doc["leagues"], "placement": PLACEMENT, "again": AGAIN, "active": ACTIVE, "fixed": FIXED,
                "rows": rows, "ours": mine, "games": [self._game(g) for g in self.doc["games"][:12]]}

    def past(self, season):
        """A season's final standings, or None. Blocking."""
        if season not in self.doc["seasons"]:
            return None
        d = rescale(json.loads(self.pt.store.read(f"{self.dir}/season-{season}.json")))
        def line(x):
            b = self.bot(x["who"])
            hide = not b or b.get("deleted") or b.get("hidden") and not self.trial or b.get("held") or b.get("account") in (self.bots.doc.get("blocked") or {})
            return {**version_notes.all_fit({k: v for k, v in x.items() if k != "who"}), **({"name": "a bot that left", "author": None, "versions": []} if hide else {"name": self.name(x["who"])}), "gone": bool(hide or not self.seen(b))}
        return {"season": season, "ended": d["ended"], "leagues": d["leagues"], "next_leagues": d["next_leagues"], "active": ACTIVE, "rows": [line(x) for x in d["standings"]],
                "ours": [{k: v for k, v in x.items() if k != "who"} for x in d["ours"]]}

    def page(self, name):
        """One bot's page, or None."""
        who = next((w for w in {*self.ours(), *filter(ours, self.doc["bots"])} if self.name(w).lower() == P.name_now(name).lower()), None)
        b = None if who else self.bots.named(name)
        if not who and not (b and self.seen(b)):
            return None
        who = who or b["id"]
        r = self.doc["bots"].get(who) or self.fresh(who)
        said, versions = r["said"], [dict(v) for v in r["versions"]]
        if said and not any(v["label"] == said["label"] for v in versions):
            versions.append({**said, "games": 0, "quiet": []})
        return {**self._line(who), "season": self.doc["season"], "past": r["past"][::-1], "outlook": None if ours(who) else outlook(r, self.doc["leagues"]), "on": bool(ours(who) or self.joined(b)), "source": b.get("source") if b else None,
                "opponents": [{**self._who(w), "won": x[0], "drawn": x[1], "lost": x[2]} for w, x in sorted(r["against"].items(), key=lambda x: -sum(x[1]))],
                # It ends with the rating now, which others' games move too.
                "history": [] if not ours(who) and not r["placed"] else [*r["history"], self._point(r, int(self.clock()))], "changes": version_notes.all_fit([{k: x[k] for k in ("label", "at")} for x in r["changes"]]), "versions": version_notes.all_fit(sorted(versions, key=lambda v: -v["at"])), "recent": [self._game(g) for g in r["recent"]]}

    def limits(self):
        """For /bots, or None while the ladder isn't open."""
        return {"per_day": self.config["per_day"]} if self.public_on else None

    def mine(self, b):
        """For its owner's /bots."""
        if not self.public_on or not self.takes(b):
            return None
        x = self._line(b["id"])
        return {"on": bool((b.get("ladder") or {}).get("on")), "today": self.today(b["id"]), **{k: x[k] for k in ("rating", "pm", "league", "placement", "games")}, "version": ((self.doc["bots"].get(b["id"]) or {}).get("said") or {}).get("label")}


def routes(app, ladder, worker_token=None):
    def answer(doc, status=200):
        return web.json_response(doc, status=status, headers={"Cache-Control": "no-store"})

    def operator(r):
        return bool(worker_token) and hmac.compare_digest(r.headers.get("Authorization", "").encode(), f"Bearer {worker_token}".encode())

    def seen(r):
        """Whether this request may see the ladder."""
        return ladder.public_on or ladder.on and operator(r)

    async def everyone(r):
        if not seen(r):
            return answer({"error": "not open"}, 404)
        await ladder.bots.all()
        return answer(ladder.public())

    async def one(r):
        if seen(r):
            await ladder.bots.all()
        d = ladder.page(r.match_info["name"]) if seen(r) else None
        return answer(d) if d else answer({"error": "no such bot"}, 404)

    async def season(r):
        d = await asyncio.get_running_loop().run_in_executor(None, ladder.past, r.match_info["season"]) if seen(r) else None
        return answer(d) if d else answer({"error": "no such season"}, 404)

    async def admin(r):
        if not operator(r):
            return answer({"error": "unauthorized"}, 401)
        if r.method == "POST":
            if not ladder.on:
                return answer({"error": "LADDER isn't set"}, 409)
            try:
                cfg = clean_config(await r.json(), ladder.config, ladder.pt.cos)
            except ValueError as e:
                return answer({"error": str(e)}, 400)
            async with ladder.lock:
                ladder.doc["config"] = cfg
                await ladder._save()
        return answer({"open": ladder.public_on, "trial": ladder.trial, "config": ladder.config, "sets": ladder.doc["sets"], "usd": ladder.pt.cloud.ladder_usd()})

    app.router.add_get("/playtest/api/ladder.json", everyone)
    app.router.add_get("/playtest/api/ladder/{name}.json", one)
    app.router.add_get(r"/playtest/api/ladder/season/{season:\d{4}-\d\d}.json", season)
    app.router.add_get("/playtest/admin/ladder", admin)
    app.router.add_post("/playtest/admin/ladder", admin)
