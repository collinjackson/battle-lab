"""The league (/league): rated games between bots whose code runs on the arena's machines: open-source bots from their public code, and sealed
ones. Off unless LEAGUE=1; LEAGUE=ready: the same league, before it opens: its games count, and only the operator sees it; LEAGUE=games: as ready, but everyone
sees the games that two of our listed bots play (League.seen), and nothing else of it; LEAGUE=trial: only the operator sees
it, in files of its own, and nothing of it counts. It stands apart from the Arena's leaderboard.

This module picks who plays whom, publishes it, counts what the games came to and shows it. It plays nothing: the arena's runner claims each
game over the work routes below, starts a sealed seat's machine, plays, and sends back the result with what the check of each sealed seat's
signed transcript said. A game counts only if every sealed seat of it was verified, as the version the league knows (its commitment).

Who plays: CONFIG's "entrants", which the operator keeps in step with libaw-arena's bots.json. Never NEVER_ARENA's. Bots of one author never
meet, but ours ("house") do. A bot's "version" is the author's; a commitment that changes without it is the same program sealed again
(for a new loader, say) and changes nothing.

Rules: server/ladder.py's (matchmaking, ratings, 6 placement games, monthly seasons, leagues) and server/league_rules.py's (a new version is placed again).

Luck: a pair is published with the number of a drand quicknet round that isn't out yet. A game's seed is the first 8 bytes of
sha256("libaw-arena/RANDOMNESS/league/ID"), as in the arena's rated seasons; a game played again keeps it. From game `dice_from` on it has a secret
of ours in it too, made with the pair (League.drawn): its sha256, "secret_sha256", is published with the pair, and the secret is in the game's record.
The seed is then all of sha256("libaw-arena/draw/SECRET/RANDOMNESS/league/ID"). We could know a game's luck once its round is out; no one else can before it's over.

A game that failed for no fault of a bot (its machine, the referee, a transcript that doesn't check out) is void: played again once, then dropped.

Money: sealed seats are paid by the minute (the runner says for how long). An author's games and tests stop for the day or the month at usd_account_day and usd_account. usd_month is shared out by the day: near it every bot gets fewer
games. None starts that could take the day past its share, were it and all that are running to last as long as they can (SEAT_MAX_S). At most launches_day sealed seats start in a day, games played again
included; the matchmaker leaves TEST_STARTS of them for newly entered bots. Once a bot's ± is SETTLED_PM or less it starts settled_day games a day, but others may still pick it. Open bots cost nothing here, and go on.

Store: playtest/league.json {"season", "leagues", "seasons", "config", "bots": {ID: ladder.row() and league_rules'}, "results", "serial", "queue": {GAME ID: game},
"games": the latest, "recent": map ids, "spent": {"month", "usd", "day", "before" (this month's, before today), "launches" (today's)}, "seat_s": the latest sealed seats' seconds, "ends": how rated games
ended, [id, season, day, at the day limit?, winner, [properties of seat 1, 2], [army values]], the last two null if the runner didn't say};
playtest/league/season-2027-01.json; playtest/league/g/GAME ID-ATTEMPT/NAME: replay, record, transcripts and Google's keys.

Rehearsals: a bot that is ready but held out of the league (server/signup.py) plays pairs that the operator asks for, {"rehearse": ID} to /league/admin, against
an open bot of the league: the league's maps, COs, limits, machines and checks, and no rating. Money is the league's, rehearsal_day starts a day at most. The runner
gets one only when no league game waits. They are in "rehearsals" {"serial", "day", "starts", "queue", "games"} and under playtest/league/rehearsals/, which no public route reads.

Around the clock (config "always"): games of ours one after another, marked "always" in the queue. docs/bot-api-operator.md has the rules; _always() picks the pairs, _next() says when.

Routes, 404 while it's off: GET /league/api/league.json, /league/api/bot/ID.json, /league/api/season/2027-01.json, /league/api/game/ID-ATTEMPT/NAME.
With LEAGUE=games those stay 404, and GET /league/api/watch/CODE/replay.json has a game that everyone may see, while it is played and once it has counted. CODE
(League.code) tells nothing of other games; the replay has the moves and our names for the bots, and nothing else of the record. Any other CODE is the same 404.
Operator (bearer EXHIBITION_TOKEN): GET and POST /league/admin, a partial config. The runner (bearer LEAGUE_TOKEN, good for nothing else):
  POST /league/work/claim   {"sealed": seats it can start now, 0 to 2, "open": whether it has room for a game without any,
                             "have": ["ID-ATTEMPT"] of the games it has claimed: any other is offered again, for its answer was lost} -> {"job": null | {"id", "attempt", "map", "cos", "round", "secret" (from `dice_from` on), "seats", ...}}
  POST /league/work/state   {"problem": why it plays nothing, or null, "notes": what to see to soon}, every few minutes. /health has "league": "ok", "off", "behind", "stopped" or "silent" once the league is open
  POST /league/work/progress?id=&attempt=       a game being played: {"turns": [the storyboard of each turn that is over]}, gzipped, now and then. Only an open league's own games
  POST /league/work/file?id=&attempt=&name=     one of FILES, sent before the result
  POST /league/work/result  {"id", "attempt", "status": "played" | "forfeit" | "void", "winner": 1 | 2 | null, "day", "reason", "randomness",
                             "time": {"limit_ms", "lost": the loser's time ran out, "used_ms": {"1": ..., "2": ...}}, for a game with a time limit,
                             "fuel": {"limit", "lost", "used": {"1": ...}}, the same for open bots, whose limit is fuel,
                             "limit": it ended at the day limit, "standing": {"1": [properties, army value], "2": ...} at its end,
                             "seats": {"1": {"verified", "commitment", "seconds"}}} (the sealed ones)
                             "late": {"1": turns its loader ended because the bot gave no answer}, of a sealed seat that had any,
                             "failed": "no_answer", in a forfeit whose loser stopped answering,
                             "unsigned": true, in a forfeit whose loser signed no transcript that shows it; "lost": 1 | 2, in a void: the seat whose machine was out of reach.
                             "fault": 1 | 2, in a void: our referee stopped on that seat's turn. Never a loss, however often.
                             A game is played again once; if the same seat's machine is lost again, that seat loses.
                             LOST_MAX lost machines in a season pause a sealed bot, and LOST_MAX faults any bot, until the operator sends {"resume": [ID]} to /league/admin. /health says "paused"."""
import asyncio, calendar, gzip, hashlib, hmac, json, math, os, random, re, secrets, statistics, time

from aiohttp import web

import badges
import co_pick
import ladder as L
import league_needs as N
import league_rules as R
import playtest as P
import tally
import version_notes
from api_bots import version_name, version_note

OPEN = os.environ.get("LEAGUE", "0")
TOKEN = os.environ.get("LEAGUE_TOKEN", "")
GREEDY = L.ANCHOR
EVERY_S, CLAIM_S = 20, 6 * 3600         # a claimed game that isn't heard of for this long is void
UNHEARD_S = 180         # a claimed game that the runner says it doesn't have, this long after
SEAT_MAX_S, SEAT_GUESS_S = 3 * 3600, 11 * 60        # the machine's own limit (Google deletes it then); and how long a sealed seat lasts, until some have been played
SETTLED_PM = 60
DRAND_START, DRAND_S, DRAND_WAIT_S = 1692803367, 3, 60
FILES = re.compile(r"(?:replay|record|jwks|transcript-[12])\.json")
FILE_MAX, KEPT_ENDS = 64 << 20, 5000
TURN_KEYS = ("format", "version", "day", "turn", "player", "countries", "start", "steps", "over")       # what everyone may see of a turn
ID = re.compile(r"[a-z0-9][a-z0-9-]{0,39}")
CONFIG = {
    "on": True,
    # {"id" (its name in libaw-arena's bots.json), "title", "author", "kind": "open" | "sealed", "version": 1, "note", "source", "commitment" (sealed), "sha256" (open:
    # its module's), "house": true (ours), "off": true (it takes a break)}. Greedy always plays: it holds the scale.
    "entrants": [],
    "leagues": L.CONFIG["leagues"], "opens_with": N.OPENS_WITH,       # bots that qualify for a league (server/league_needs.py) before it opens
    "inactive_days": N.DAYS, "active_games": N.GAMES,      # a bot keeps its league with this many rated games in so many days (league_needs.owed)
    "per_day": 6, "settled_day": 2, "launches_day": 24, "pairs": 4, "max_days": 30,
    "rehearsal_day": 2,
    # Ours play one rated game after another (docs/bot-api-operator.md, "Around the clock"); what their machines may cost of usd_month and how many may start in a day
    # (always_bot: of one bot, its other games among them); and how long a turn of a game without a machine takes at least, so that it can be watched.
    "always": False, "always_usd": 40.0, "always_starts": 100, "always_bot": 50, "turn_s": 10,
    "usd_month": 80.0, "usd_account": 8.0, "usd_account_day": 1.0, "seat_usd_h": 0.12,      # an on-demand n2d-standard-2 confidential machine and its disk, 0.11, and the small referee machine
    # The first game number (rehearsals' are all past it) in which units may attack Pipe Seams; 0: none yet. `arena rerun` holds games to the
    # rules published for their numbers (libaw-arena's seasons/league.json), so those change first. A map with seams isn't used before then.
    "seams_from": 0,
    # The same for a game's seed being drawn with a secret of ours too (drawn()), and played with the dice that take it.
    "dice_from": 0,
    # AWBW maps without Pipe Seams: Caustic Finale, A Hope Forlorn, Amber Valley, End of Entropy, Celeste.
    "pool": [36927, 77060, 61748, 82950, 80184], "cos": L.CONFIG["cos"],
}
SEAMS = (113, 114)
REHEARSAL = 50_000_000  # rehearsals are numbered from here, far past the league's games
TEST_STARTS = 2         # a test of a bot that is entered (server/signup.py) may take two. Our games leave these, and their money, for every test the day may still have
LOST_MAX = 2            # machines lost under one bot in a season, after which it is paused: a bot could be doing that itself
HOLD_S = 900            # ours wait this long at most for another rated game that everyone sees
ALWAYS_SETS = 2         # pairs of ours that are ready: their games take turns, so that nobody meets the same bot twice running
SILENT_S = 1800         # the runner says every few minutes that it's there


def who_of(e):
    return GREEDY if e["id"] == GREEDY.removeprefix(L.OURS) else e["id"]


def clean_entrants(v):
    import playtest_bots
    if not isinstance(v, list) or len(v) > 200:
        raise ValueError("entrants: a list")
    out = []
    for x in v:
        if not isinstance(x, dict) or set(x) - {"id", "title", "author", "kind", "version", "note", "source", "commitment", "sha256", "house", "off"}:
            raise ValueError("entrants: {id, title, author, kind, version, note, source, commitment, sha256, house, off}")
        name = x.get("id")
        ok = lambda k, n: L.plain_text(x.get(k), n) == x.get(k)
        if not (isinstance(name, str) and ID.fullmatch(name)) or not ok("title", 40) or not ok("author", 60) or x.get("note") is not None and not ok("note", version_notes.LONGEST):
            raise ValueError(f"entrants: {name}: an id in small letters, a title, an author, and plain ASCII")
        if any(playtest_bots.NEVER_ARENA.search(str(x.get(k) or "")) for k in ("id", "title", "author")):
            raise ValueError(f"entrants: {name} plays playtests only")
        need = {"open": "sha256", "sealed": "commitment"}.get(x.get("kind"))
        if not need or not re.fullmatch(r"(?:sha256:)?[0-9a-f]{64}", str(x.get(need) or "")):
            raise ValueError(f"entrants: {name}: open with a sha256, or sealed with a commitment")
        if isinstance(x.get("version"), bool) or not isinstance(x.get("version"), int) or x["version"] < 1 or any(not isinstance(x.get(k, False), bool) for k in ("house", "off")):
            raise ValueError(f"entrants: {name}: version is a whole number from 1; house and off are true or false")
        if x.get("source") is not None and not re.fullmatch(r"https://[\w./-]{1,200}", str(x["source"]), re.A):
            raise ValueError(f"entrants: {name}: source: an https link")
        out.append(dict(x))
    if len({x["id"] for x in out}) < len(out):
        raise ValueError("entrants: each id once")
    return out


def clean_config(body, base, cos_all):
    if not isinstance(body, dict) or set(body) - set(CONFIG):
        raise ValueError("a JSON object of: " + ", ".join(CONFIG))
    if not isinstance(body.get("always", False), bool):
        raise ValueError("always: true or false")
    c = {**base, **({"always": body["always"]} if "always" in body else {}), **{k: v for k, v in L.clean_config({k: body[k] for k in ("on", "leagues", "pool", "cos", "per_day", "max_days") if k in body}, L.CONFIG, cos_all).items() if k in body}}
    if "entrants" in body:
        c["entrants"] = clean_entrants(body["entrants"])
    for k, lo, hi in (("pairs", 0, 20), ("opens_with", 1, 100), ("inactive_days", 1, 365), ("active_games", 0, 100), ("settled_day", 0, 100), ("launches_day", 0, 500), ("always_usd", 0, 1000), ("always_starts", 0, 500), ("always_bot", 0, 200), ("turn_s", 0, 30), ("rehearsal_day", 0, 20), ("seams_from", 0, REHEARSAL), ("dice_from", 0, REHEARSAL), ("usd_month", 0, 1000), ("usd_account", 0, 1000), ("usd_account_day", 0, 1000), ("seat_usd_h", 0.01, 10)):
        if k in body:
            if isinstance(body[k], bool) or not isinstance(body[k], (int, float) if k.startswith(("usd", "seat")) or k == "always_usd" else int) or not lo <= body[k] <= hi:
                raise ValueError(f"{k}: a number from {lo} to {hi}")
            c[k] = body[k]
    return c


def bare_turn(t, names):
    """A turn for everyone, with our names for the bots, and without the seeds, which tell a game's number."""
    return {**{k: t[k] for k in TURN_KEYS if k in t}, "names": names, "start": {k: v for k, v in t["start"].items() if "seed" not in k}}


# Games that were on the League page for everyone before games were marked so, with a bot that its author has withdrawn since (version_notes.remembered())
WERE_PUBLIC = frozenset(range(57, 61))


class League:
    def __init__(self, pt, clock=time.time, log=print, rng=None, on=OPEN):
        self.pt, self.clock, self.log, self.rng = pt, clock, log, rng or random.Random()
        self.on, self.trial = on in ("1", "ready", "games", "trial"), on == "trial"
        self.games_on, self.listed = on == "games", frozenset      # before the league opens, whose games everyone sees: server/league_live.py says
        self.public_on, self.counts = on == "1", self.on and not self.trial
        self.dir = "playtest/league-trial" if self.trial else "playtest/league"
        self.lock = asyncio.Lock()
        self.signup = None      # server/signup.py: the bots their owners entered
        self.others = dict      # {bot: (rating, its facts)} of the bots that play from home and take places (server/practice.py)
        self.remembered = False     # whether version_notes.remembered() was tried
        self.maps = {}          # map id -> its record, once looked at
        self.seamed = set()     # the ids of those with Pipe Seams
        self.days = {}          # {"ID-ATTEMPT": the day a game being played is on}
        self.on_turn = lambda key, turn: None       # server/league_live.py
        self.hold = lambda: False       # whether the Arena shows something that ours wait for, as server/league_live.py knows it
        self.runner = {"at": clock(), "problem": None, "notes": []}     # what it last said
        self.doc = {"season": None, "leagues": [{"name": CONFIG["leagues"][0], "line": None}], "seasons": [], "config": dict(CONFIG), "bots": {}, "results": [], "serial": 0, "queue": {}, "games": [],
                    "greedy": L.FIXED, "recent": [], "spent": None, "seat_s": [], "ends": [], "lost": {}, "paused": {}, "notes": {}, "names": {}, "marked": False,
                    "rehearsals": {"serial": 0, "day": None, "starts": 0, "queue": {}, "games": []}}

    @property
    def config(self):
        return self.doc["config"]

    def load(self):
        raw = self.pt.store.read(self.dir + ".json") if self.on else None      # a file that can't be read raises: it is never written over
        if raw:
            d = L.tidy(L.rescale(json.loads(raw)), L.undrawn, self.log)
            self.doc = {**self.doc, **d, "config": {**CONFIG, **(d.get("config") or {})}}

    def ours(self):
        """{ID: [{"version": "v2", "id": its commitment or SHA-256, "at": its first rated game, "name", "note"}]} of the operator's own entrants, the newest first: for the
        operator alone, so with those that no page lists."""
        out, key = {}, lambda v: version_notes.sealed(v.removeprefix("v"))
        for w, e in self.entrants().items():
            if e.get("house") or any(e is x for x in self.config["entrants"]):
                rows = {c["label"]: {"id": (c.get("mark") or {}).get("value"), "at": c["at"]} for c in (self.doc["bots"].get(w) or {"changes": []})["changes"]}
                now = f"v{e['version']}"
                rows[now] = {"at": None, **rows.get(now, {}), "id": e.get("commitment") or e.get("sha256")}
                notes, names = self.doc["notes"].get(e["id"]) or {}, self.doc["names"].get(e["id"]) or {}
                out[e["id"]] = [{"version": v, **x, "name": names.get(key(v)), "note": (notes.get(key(v)) or {}).get("text")} for v, x in sorted(rows.items(), key=lambda x: -int(x[0].removeprefix("v")))]
        return out

    def noted(self, given):
        """("notes", "names") of the operator's own entrants, with these in them: {ID: {VERSION: {"name", "note"}}}, either or both, "" for none. VERSION: its commitment or SHA-256,
        whole or as a page shortens it, or the league's number ("v2"). The checks are an author's (api_bots.py). They change no version and no result."""
        there, now, notes, names = self.ours(), int(self.clock()), {k: dict(v) for k, v in self.doc["notes"].items()}, {k: dict(v) for k, v in self.doc["names"].items()}
        if not isinstance(given, dict):
            raise ValueError("versions: {ID: {VERSION: {name, note}}}")
        for i, versions in given.items():
            if i not in there or not isinstance(versions, dict):
                raise ValueError(f"versions: {str(i)[:40]}: no entrant of ours")
            for which, x in versions.items():
                if not isinstance(x, dict) or not x or set(x) - {"name", "note"} or not all(isinstance(t, str) for t in x.values()):
                    raise ValueError(f"versions: {i}: {{name, note}}, both texts")
                found = [v["version"] for v in there[i] if which == v["version"] or version_notes.fits(which, v["id"])]
                if len(found) != 1:
                    raise ValueError(f"versions: {i} has {'more than one' if found else 'no'} version {which[:80]}")
                k = version_notes.sealed(found[0].removeprefix("v"))
                if "name" in x:
                    mine = names.setdefault(i, {})
                    mine.pop(k, None)
                    if name := version_name(x["name"], mine.values(), i):
                        mine[k] = name
                if "note" in x:
                    text, was = version_note(x["note"]), notes.setdefault(i, {}).get(k) or {}
                    if text != was.get("text"):
                        notes[i][k] = {"text": text, "at": now, "first": was.get("first") or (now if text else None)}
        return notes, names

    async def _write(self, doc):
        await asyncio.get_running_loop().run_in_executor(None, self.pt.store.write, self.dir + ".json", json.dumps(doc, separators=(",", ":")))

    # who can play ---------------------------------------------------------
    def entrants(self):
        return {who_of(e): e for e in [*(self.signup.entrants() if self.signup else []), *self.config["entrants"]]}

    async def retitle(self, names):
        """Our bots' titles here, and of their entries in server/signup.py, as they are called now: {an id of playtest's: name}. What puts the old ones back (async)."""
        import practice
        ids = {practice.LEAGUE_ID.get(v, v): name for i, name in names.items() if (v := (P.FLAKBOTS.get(i) or {}).get("variant", i)) not in practice.LEAGUE_ID or i in P.FLAKBOTS}
        async with self.lock:
            old = {e["id"]: e["title"] for e in self.config["entrants"] if self.on and e.get("house") and ids.get(e["id"], e["title"]) != e["title"]}
            if old:
                await self._titled({i: ids[i] for i in old})

        async def back():
            async with self.lock:
                if old:
                    await self._titled(old)
        try:
            entered = await self.signup.retitle(ids) if self.signup else {}
        except BaseException:
            await back()
            raise

        async def both():
            await back()
            if entered:
                await self.signup.retitle(entered)
        return both

    async def _titled(self, titles):
        doc = {**self.doc, "config": {**self.config, "entrants": [{**e, **({"title": titles[e["id"]]} if e.get("house") and e["id"] in titles else {})} for e in self.config["entrants"]]}}
        await self._write(doc)
        self.doc["config"] = doc["config"]

    def row(self, who):
        return self.doc["bots"].setdefault(who, L.row(who))

    def today(self, who):
        r = self.doc["bots"].get(who)
        return r["today"] if r and r["day"] == P.today(self.clock()) else 0

    def _count(self, who, n):
        r, d = self.row(who), P.today(self.clock())
        r["today"], r["day"] = max(0, (r["today"] if r["day"] == d else 0) + n), d

    def off(self, who, e):
        return bool(e.get("off")) or who in self.doc["paused"]

    def ready(self, who, e, more=0):
        # Greedy holds everyone's scale, so it isn't held to a number of games: it costs nothing.
        return not self.off(who, e) and not self.over(self.account(who)) and (who == GREEDY or self.today(who) + 2 <= self.config["per_day"] + more and not any(who in g["who"] for g in self.doc["queue"].values() if not g.get("always")))

    def starts(self, who, e):
        """Whether this bot gets a pair of its own now, rather than wait to be picked."""
        r = self.row(who)
        return who != GREEDY and who not in self.regulars() and self.ready(who, e) and (not r["placed"] or L.shown(r)[1] > SETTLED_PM or self.today(who) + 2 <= self.config["settled_day"])

    # money ----------------------------------------------------------------
    def spent(self):
        """This month's spending so far, its books opened anew as a day or a month begins."""
        m, d, s = L.month(self.clock()), P.today(self.clock()), self.doc["spent"]
        if not s or s["month"] != m:
            s = self.doc["spent"] = {"month": m, "usd": 0.0, "day": d, "before": 0.0, "launches": 0}
        elif s["day"] != d:
            s.update(day=d, before=s["usd"], launches=0, always_before=s.get("always", 0.0), always_launches=0, bots={})
            s.pop("today", None)
        return s

    def account(self, who):
        """The account of the author who entered this bot, or None: one of ours."""
        x = self.signup.doc["bots"].get(who) if self.signup else None
        return x["account"] if x else None

    def bill(self, account, seconds):
        """Counts a sealed seat toward its author's part of the month: {"accounts": this month's, "today": today's}, by Twitch id."""
        if account:
            s = self.spent()
            for k in ("accounts", "today"):
                of = s.setdefault(k, {})
                of[account] = round(of.get(account, 0) + self.usd(seconds), 6)

    def charge(self, g, seconds):
        """Counts a sealed seat's time toward the month, and toward the part of it that ours have if it is one of their games around the clock."""
        s = self.spent()
        for k in ("usd", *(["always"] if g.get("always") else [])):
            s[k] = round(s.get(k, 0) + self.usd(seconds), 6)

    def _started(self, g, n):
        """Counts the machines that each bot of a game starts today."""
        bots = self.spent().setdefault("bots", {})
        for w, x in zip(g["who"], g["seats"]):
            if x["kind"] == "sealed":
                bots[w] = max(0, bots.get(w, 0) + n)

    def over(self, account):
        """"month" or "day" once an author's bots and tests have used their part of it, or None. What has begun is finished, so it can end up past it."""
        s, c = self.spent(), self.config
        return None if not account else "month" if s.get("accounts", {}).get(account, 0) >= c["usd_account"] else "day" if s.get("today", {}).get(account, 0) >= c["usd_account_day"] else None

    def idle(self, who):
        """Why a bot that its author entered gets no game now, for that author: {"why", "from"} as practice.waits() has them, or None: it's off, playing, or about to play."""
        e = self.entrants().get(who)
        if not e or self.off(who, e) or any(who in g["who"] and g["state"] == "claimed" for g in self.doc["queue"].values()):
            return None
        t = time.gmtime(self.clock())
        midnight, month = lambda n: calendar.timegm((t.tm_year, t.tm_mon, t.tm_mday + n, 0, 0, 0)), calendar.monthrange(t.tm_year, t.tm_mon)[1] - t.tm_mday + 1
        if not self.config["on"]:
            return {"why": "stopped", "from": None}
        if over := self.over(self.account(who)):
            return {"why": "share", "from": midnight(month if over == "month" else 1)}
        if any(who in g["who"] for g in self.doc["queue"].values()):
            return None if self.room(1) else {"why": "budget", "from": midnight(1)}
        if (most := self.signup.largest(who) if self.signup else None) and self.pt.none_fits(self.config["pool"], most):
            return {"why": "maps", "from": None}
        r = self.row(who)
        if self.today(who) + 2 > self.config["settled_day" if r["placed"] and L.shown(r)[1] <= SETTLED_PM else "per_day"]:
            return {"why": "day", "from": midnight(1)}
        return None if self.affords(1, self.for_tests()) else {"why": "budget", "from": midnight(1)}

    def usd(self, seconds):
        return seconds / 3600 * self.config["seat_usd_h"]

    def affords(self, seats, spare=0):
        """Whether a pair with this many sealed seats fits, and leaves `spare` of the day's starts and what they usually cost: under today's share of what is left of the month by what a seat usually costs, and
        under the whole of it if every seat under way lasted as long as it can."""
        if not seats:
            return True
        s, t = self.spent(), time.gmtime(self.clock())
        left = calendar.monthrange(t.tm_year, t.tm_mon)[1] - t.tm_mday + 1
        open_ = sum(x["kind"] == "sealed" for g in self.doc["queue"].values() for x in g["seats"]) + 2 * seats
        if s["launches"] + sum(x["kind"] == "sealed" for g in self.doc["queue"].values() if g["state"] == "waiting" for x in g["seats"]) + 2 * seats > self.config["launches_day"] - spare:
            return False
        usual = self.usd(statistics.mean(self.doc["seat_s"] or [SEAT_GUESS_S]))
        return s["usd"] + (open_ + spare) * usual <= s["before"] + (self.config["usd_month"] - s["before"]) / left and s["usd"] + (open_ + min(spare, 2 * TEST_STARTS)) * self.usd(SEAT_MAX_S) <= self.config["usd_month"]

    def share(self, days=0):
        """What may be spent today, or in so many days if nothing more is spent until then: what is left of the month, shared by its days. None: that is next month."""
        s, t = self.spent(), time.gmtime(self.clock())
        left = calendar.monthrange(t.tm_year, t.tm_mon)[1] - t.tm_mday + 1 - days
        return None if left < 1 else (self.config["usd_month"] - s["before"]) / left if not days else (self.config["usd_month"] - s["usd"]) / left

    def under_way(self):
        """How many sealed machines may be running now."""
        games = sum(x["kind"] == "sealed" for q in (self.doc["queue"], self.doc["rehearsals"]["queue"]) for g in q.values() if g["state"] == "claimed" for x in g["seats"])
        return games + (TEST_STARTS * self.signup.under_way() if self.signup else 0)

    def room(self, seats, test=False):
        """Whether so many sealed machines can start now and today's share holds even if they and all that are running last as long as they can. Games also leave the next
        test its longest, or what today's tests usually cost if that is more."""
        if not seats:
            return True
        s, spare = self.spent(), 0 if test else self.for_tests()
        usual = self.usd(statistics.mean(self.doc["seat_s"] or [SEAT_GUESS_S]))
        keep = max(spare * usual, min(spare, TEST_STARTS) * self.usd(SEAT_MAX_S))
        starts = s["launches"] + (TEST_STARTS * self.signup.under_way() if self.signup else 0)      # a test's are counted when it ends
        return starts + seats + spare <= self.config["launches_day"] and s["usd"] - s["before"] + (self.under_way() + seats) * self.usd(SEAT_MAX_S) + keep <= self.share() + 1e-9

    def test_from(self):
        """The first day, in days from now, whose limits have room for a test; None: not this month or the next."""
        need, s, n = TEST_STARTS * self.usd(SEAT_MAX_S), self.spent(), 0
        if TEST_STARTS > self.config["launches_day"]:
            return None
        if s["launches"] + TEST_STARTS <= self.config["launches_day"] and s["usd"] - s["before"] + need <= self.share() + 1e-9:
            return 0
        while True:
            n += 1
            share = self.share(n)
            if share is None:
                return n if need <= self.config["usd_month"] / 31 + 1e-9 else None
            if need <= share + 1e-9:
                return n

    def for_tests(self):
        """The starts that games leave for today's tests."""
        return TEST_STARTS * self.signup.tests_left() if self.signup else 0

    def _for_authors(self):
        """The sealed seats that the bots of other authors may still need today, were each to play all its games of the day against a sealed one."""
        return sum(2 * max(0, self.config["per_day"] - self.today(w)) for w, e in self.entrants().items() if e["kind"] == "sealed" and self.account(w) and not self.off(w, e) and not self.over(self.account(w)))

    def always_room(self, sealed):
        """Whether two games of ours with these sealed bots may be made: within their own part of the month, a day's share of which (half as much again as an even one at most) is there bit
        by bit as the day goes on; and with the day's money and starts for tests and for other authors' games left alone."""
        if not sealed:
            return True
        seats = len(sealed)
        c, s, t = self.config, self.spent(), time.gmtime(self.clock())
        days = calendar.monthrange(t.tm_year, t.tm_mon)[1]
        left = days - t.tm_mday + 1
        gone = min(1, (t.tm_hour * 3600 + t.tm_min * 60 + t.tm_sec + 7200) / 86400)
        usual, used, before = self.usd(statistics.mean(self.doc["seat_s"] or [SEAT_GUESS_S])), s.get("always", 0), s.get("always_before", 0)
        queue = [g for g in self.doc["queue"].values() if g.get("always")]
        new = 2 * seats + sum(x["kind"] == "sealed" for g in queue for x in g["seats"])
        start = 2 * seats + sum(x["kind"] == "sealed" for g in queue if g["state"] == "waiting" for x in g["seats"])
        if any(s.get("bots", {}).get(w, 0) + 2 + sum(w in g["who"] for g in self.doc["queue"].values() if g["state"] == "waiting") > c["always_bot"] for w in sealed):
            return False
        keep, spare = self._for_authors(), self.for_tests()
        return used - before + new * usual <= min((c["always_usd"] - before) / left, 1.5 * c["always_usd"] / days) * gone and used + new * self.usd(SEAT_MAX_S) <= c["always_usd"] \
            and s.get("always_launches", 0) + start <= c["always_starts"] and s["launches"] + start + keep + spare <= c["launches_day"] \
            and s["usd"] - s["before"] + (new + keep + spare) * usual + (seats + TEST_STARTS) * self.usd(SEAT_MAX_S) <= self.share() and self.affords(seats, spare)

    def seams(self, n):
        """Whether units may attack Pipe Seams in game number n."""
        return 0 < self.config["seams_from"] <= n

    def drawn(self, n):
        """What is settled of game number n's luck with its pair: a secret of ours, or nothing before `dice_from`. Only its sha256 is shown, from
        now on; the runner gets it with the game, and the game's record has it."""
        return {"secret": secrets.token_hex(32)} if 0 < self.config["dice_from"] <= n else {}

    @staticmethod
    def sworn(g):
        """A game's secret as everyone may see it: the sha256 of its 32 bytes."""
        return {"secret_sha256": hashlib.sha256(bytes.fromhex(g["secret"])).hexdigest()} if g.get("secret") else {k: g[k] for k in ("secret_sha256",) if k in g}

    def shut(self, queue):
        """A queue without its secrets."""
        return {n: {**{k: v for k, v in g.items() if k != "secret"}, **self.sworn(g)} for n, g in queue.items()}

    # the matchmaker -------------------------------------------------------
    def _maps(self):
        """The pool's maps that are in the store and can be played: [{"id", "v", "name"}]. Blocking."""
        out = []
        for mid in self.config["pool"]:
            if mid in self.seamed and not self.seams(self.doc["serial"] + 1):
                continue
            if mid not in self.maps:
                m, v = self.pt.kept_map(mid)
                check = self.pt.map_check(m) if m else None
                if not check or P.policy(check) or P.ghosts(m, check["armies"], self.pt.kinds):
                    continue
                if any(t in SEAMS for col in m["Terrain Map"] for t in col):
                    self.seamed.add(mid)
                    if not self.seams(self.doc["serial"] + 1):
                        continue
                if v is None:
                    v = self.pt.map_version(m)
                    self.pt.keep_version(mid, m, v)
                self.pt.measure(mid, m)
                self.maps[mid] = {"id": mid, "v": v, "name": str(m.get("Name") or f"Map {mid}")[:80]}
            out.append(self.maps[mid])
        return out

    def _fit(self, maps, *who):
        """Those of these maps that none of the bots finds too big (its owner's "largest", server/api_bots.py)."""
        most = min((n for n in map(self.signup.largest, who) if n), default=None) if self.signup else None
        return [m for m in maps if most is None or max(self.pt.sizes.get(m["id"], (0,))) <= most]

    def _pair(self, who, maps, all_):
        """Two games for this bot, or None."""
        e, me = all_[who], self.row(who)
        if not me["games"] and who != GREEDY:
            r = L.middle(self.doc["bots"])
            me.update(r=r, start=[r, L.START_RD])
        sealed, spare = lambda x: all_[x]["kind"] == "sealed", self.for_tests()
        # Whom it may meet at all, and of those the ones that can play now.
        may = {w: x for w, x in all_.items() if w != who and not self.off(w, x) and (x["author"].casefold() != e["author"].casefold() or e.get("house") and x.get("house"))}
        if self.games_on:       # a game of a listed bot with another would move a rating that everyone sees, with nothing to show for it
            listed = self.listed()
            may = {w: x for w, x in may.items() if w in listed and who in listed}
        them = [w for w, x in may.items() if self.ready(w, x, 0 if me["placed"] else R.PLACING_MORE) and self.affords(sealed(who) + sealed(w), spare)]
        rows = {w: self.doc["bots"].get(w) or L.row(w) for w in (who, *may)}
        other = R.choose(who, rows, them, self.clock(), self.rng)
        if not other:
            return None
        return self._two(who, other, maps, all_)

    def _cos(self, two, all_):
        """(tier, the COs of a pair's two games, by seat). As in rated games from home (server/practice.py, "picks"): the pair is for a tier, and in the first game each bot has the first CO on offer
        from its list, or a drawn one of the strongest tier. Without "picks", tier None and two COs. Either way the second game is the mirror: each seat keeps its CO, and the bots swap seats."""
        pt = self.pt
        if not (pt.practice and pt.practice.config["picks"] and pt.tiers):
            return None, [[self.rng.choice(self.config["cos"]) for _ in range(2)]] * 2
        tier = self.rng.choice(co_pick.RATED)
        offer = co_pick.offered(pt.tiers, tier, co_pick.STANDARD, pt.cos)
        ours = self.own()
        order = lambda w: pt.practice.config["prefer"] if w in ours else self.signup.order_of(w) if self.signup else []
        return tier, [[co_pick.preferred(order(w), offer) or co_pick.drawn(pt.tiers, co_pick.STANDARD, offer, self.rng.random()) for w in two]] * 2

    def _two(self, who, other, maps, all_, **more):
        """The games of a pair on one map, the bots swapping seats. None without a map that both play."""
        if not (maps := self._fit(maps, who, other)):
            return None
        late = self.doc["recent"][-(len(maps) - 1):] if len(maps) > 1 else []
        # First a map that this bot had least lately, then one that the league hasn't just had.
        had = [g["map"] for g in self.row(who)["recent"][:2 * len(maps)]]
        m = min(maps, key=lambda m: (had.count(m["name"]), m["id"] in late, self.rng.random()))
        two, now = [who, other], int(self.clock())
        self.rng.shuffle(two)
        tier, games = self._cos(two, all_)
        rnd = (now + DRAND_WAIT_S - DRAND_START) // DRAND_S + 2
        return [{"id": self.doc["serial"] + 1 + n, "who": pair, "seats": [{"kind": all_[w]["kind"], "co": c} for w, c in zip(pair, games[n])], **({} if tier is None else {"tier": tier}), "map": m, "round": rnd, "at": now, "season": self.doc["season"],
                 "max_days": self.config["max_days"], "state": "waiting", "attempt": 1, "since": now, "reason": None, **more, **self.drawn(self.doc["serial"] + 1 + n)} for n, pair in enumerate((two, two[::-1]))]

    def regulars(self):
        """Ours that play around the clock, by their ids: of the operator's own entrants, those that everyone sees in the list of ratings. None while that's off."""
        listed = self.listed() if self.config["always"] else ()
        return {who_of(e) for e in self.config["entrants"] if e.get("house") and who_of(e) in listed and not self.off(who_of(e), e)}

    def _always(self, maps, all_):
        """The next pair of ours, or None: the one with most to tell (league_rules.telling), but not one of the last few while there is another."""
        queue, now = [g for g in self.doc["queue"].values() if g.get("always")], self.clock()
        there, sealed = sorted(w for w in self.regulars() if w in all_), any(x["kind"] == "sealed" for g in queue for x in g["seats"])
        # One at most of the pairs that are ready needs machines: the other's games go on while the machines are somebody else's.
        room = lambda two: not two or not sealed and self.always_room(two)
        pairs = [(a, b) for i, a in enumerate(there) for b in there[i + 1:] if room([w for w in (a, b) if all_[w]["kind"] == "sealed"]) and not any(set(g["who"]) == {a, b} for g in self.doc["queue"].values())]
        late = self.doc.get("always_last", [])
        pairs = [x for x in pairs if list(x) not in late] or [x for x in pairs if list(x) not in late[-1:]]
        if not pairs:
            return None
        rows, sets = {w: self.row(w) for w in there}, self.doc.get("pairs", {})
        a, b = max(pairs, key=lambda x: (R.telling(rows[x[0]], rows[x[1]], sum(now - at < R.WEEK_S for at in sets.get(" ".join(x), []))), self.rng.random()))
        self.doc["always_last"] = [*late, [a, b]][-3:]
        return self._two(a, b, maps, all_, always=True)

    def _next(self):
        """Whether a game of ours may begin now: one at a time, and not beside another rated game that everyone sees until that has gone on for HOLD_S."""
        now = self.clock()
        return not self.hold() and not any(g["state"] == "claimed" and (g.get("always") or now - g["since"] < HOLD_S and self.seen(g["who"])) for g in self.doc["queue"].values())

    async def tick(self):
        if not self.on or not self.pt.opened.is_set() or self.signup and not await self.signup.ready():
            return
        async with self.lock:
            now, before = self.clock(), json.dumps(self.doc)
            if self.games_on:
                self.doc.setdefault("codes", secrets.token_hex(16))
            if not self.doc["marked"] and not self.remembered and (self.entrants() if self.public_on else self.listed() if self.games_on else ()):
                self.remembered = True      # whatever comes of it, not again before the next start
                self.doc = L.tidy(self.doc, lambda d: version_notes.remembered(d, self.seen, WERE_PUBLIC), self.log)
            for g in list(self.doc["queue"].values()):
                if g["state"] == "claimed" and now - g["since"] > CLAIM_S:
                    self.charge(g, SEAT_MAX_S * sum(x["kind"] == "sealed" for x in g["seats"]))      # what its machines cost isn't known: as much as they can
                    self._void(g, "The runner was never heard of again.")
            held, re_ = self.held(), self.doc["rehearsals"]
            for g in list(re_["queue"].values()):
                if g["state"] == "claimed" and now - g["since"] > CLAIM_S:
                    s = self.spent()
                    s["usd"] = round(s["usd"] + self.usd(SEAT_MAX_S) * sum(x["kind"] == "sealed" for x in g["seats"]), 6)
                    self._rehearsed(g, {"status": "void", "reason": "The runner was never heard of again."}, False)
                elif g["state"] == "waiting" and (g["season"] != L.month(now) or not all(w in held or w in self.entrants() for w in g["who"])):
                    del re_["queue"][str(g["id"])]
            all_, ours = self.entrants(), self.regulars()
            for g in list(self.doc["queue"].values()):
                # One paired before `dice_from` was set, or by a relay that didn't know it, has no secret and can't get one: its round may be out.
                if g["state"] == "waiting" and (g["season"] != L.month(now) or g.get("always") and not (ours.issuperset(g["who"]) and self.room(sum(x["kind"] == "sealed" for x in g["seats"]))) or self.drawn(g["id"]) and "secret" not in g or self.games_on and not self.seen(g["who"]) or any(w not in all_ or self.off(w, all_[w]) for w in g["who"])):
                    self._drop(g)
            turned = await self._turn()
            if turned and self.config["on"]:
                await self._start(all_)
            playing, save = {w for g in self.doc["queue"].values() if g["state"] == "claimed" for w in g["who"]}, json.dumps(self.doc) != before
            for w, r in self.doc["bots"].items():
                save |= N.seen(r, not self.config["on"] or w in all_ and not self.off(w, all_[w]), self.clock())       # with no games begun, nobody is late
                if turned and w in all_ and w not in playing:
                    was = (r["league"], r.get("away"))
                    self._settled(w)
                    save |= was != (r["league"], r.get("away"))
            if save:
                await self._write(self.doc)

    async def _start(self, all_):
        maps = None
        if self.regulars():
            maps = await asyncio.get_running_loop().run_in_executor(None, self._maps)
            while maps and len({frozenset(g["who"]) for g in self.doc["queue"].values() if g.get("always")}) < ALWAYS_SETS and (two := self._always(maps, all_)):
                self._queue(two)
        for who in sorted(all_, key=lambda w: (w == GREEDY, self.today(w), self.rng.random())):
            # Games that wait for another day's money or starts don't hold up the open bots' games, which cost nothing.
            if sum(g["state"] == "claimed" or self.room(sum(x["kind"] == "sealed" for x in g["seats"])) for g in self.doc["queue"].values() if not g.get("always")) >= 2 * self.config["pairs"]:
                return
            if not self.starts(who, all_[who]):
                continue
            if maps is None:
                maps = await asyncio.get_running_loop().run_in_executor(None, self._maps)
                if not maps:
                    return self.log("league: no map of the pool is in the store")
            two = self._pair(who, maps, all_)
            if not two:
                continue
            self._queue(two)
            if self.own().issuperset(two[0]["who"]):        # no rematch around the clock right after it
                self.doc["always_last"] = [*self.doc.get("always_last", []), sorted(two[0]["who"])][-3:]
            for x, y in (two[0]["who"], two[1]["who"]):
                self._count(x, 2)
                self.row(x)["met"] = [*self.row(x)["met"], [y, two[0]["at"]]][-30:]

    def _queue(self, two):
        for g in two:
            self.doc["queue"][str(g["id"])] = g
        self.doc["serial"] += 2
        self.doc["recent"] = [*self.doc["recent"], two[0]["map"]["id"]][-20:]
        self.log(f"league: games {two[0]['id']} and {two[1]['id']} on {two[0]['map']['name']}: {' vs '.join(two[0]['who'])}")

    def _drop(self, g):
        del self.doc["queue"][str(g["id"])]
        for w in g["who"] if not g.get("always") else ():       # those aren't counted toward a day
            self._count(w, -1)

    def _count_lost(self, who, g, fault=False):
        """One more machine lost under this bot, or stop of our referee on its turn (fault). At LOST_MAX of either in a season it plays no more games until the operator has looked."""
        n = self.doc["lost"].setdefault(who, [])
        n[:] = [x for x in n if x["season"] == g["season"]] + [{"season": g["season"], "game": g["id"], "attempt": g["attempt"], "at": int(self.clock()), **({"fault": True} if fault else {})}]
        n = [x for x in n if bool(x.get("fault")) == fault]
        if len(n) >= LOST_MAX and who not in self.doc["paused"]:
            self.doc["paused"][who] = {"at": int(self.clock()), "games": [f"{x['game']}-{x['attempt']}" for x in n]}
            self.log(f"league: {who} is paused: {len(n)} {'stops of the referee on its turns' if fault else 'machines lost under it'} this season")

    def _void(self, g, reason):
        self.log(f"league: game {g['id']} is void: {reason}")
        if g["attempt"] == 1:
            g.update(state="waiting", attempt=2, since=int(self.clock()), reason=reason)
        else:
            self._drop(g)

    # rehearsals -----------------------------------------------------------
    def held(self):
        """The bots that are ready but held out of the league. Nothing but a rehearsal may ask for them: no page, list or matchmaking."""
        return {e["id"]: e for e in self.signup.entrants(held=True)} if self.signup else {}

    async def rehearse(self, name):
        """Two games for a held bot, one from each seat, or ValueError."""
        async with self.lock:
            held, d, now = self.held(), self.doc["rehearsals"], int(self.clock())
            if name not in held:
                raise ValueError(f"rehearse: a bot that is ready and held: {sorted(held)}")
            if d["day"] != P.today(now):
                d.update(day=P.today(now), starts=0)
            if d["starts"] + sum(g["state"] == "waiting" for g in d["queue"].values()) + 2 > self.config["rehearsal_day"]:
                raise ValueError(f"rehearse: {self.config['rehearsal_day']} starts a day")
            maps = self._fit(await asyncio.get_running_loop().run_in_executor(None, self._maps), name)
            them = [w for w, e in self.entrants().items() if e["kind"] == "open" and not self.off(w, e)]
            if not maps or not them or not self.affords(1, self.for_tests()):
                raise ValueError("rehearse: no map of the pool is in the store" if not maps else "rehearse: no open bot to meet" if not them else "rehearse: the league's money or starts for today don't allow it")
            m, two = self.rng.choice(maps), [name, self.rng.choice(them)]
            tier, games = self._cos(two, {**self.entrants(), **held})
            for pair, cos in zip((two, two[::-1]), games):
                d["serial"] += 1
                d["queue"][str(REHEARSAL + d["serial"])] = {"id": REHEARSAL + d["serial"], "who": pair, "bot": name, "seats": [{"co": c} for c in cos], **({} if tier is None else {"tier": tier}), "map": m, "round": (now + DRAND_WAIT_S - DRAND_START) // DRAND_S + 2,
                                                            "at": now, "season": L.month(now), "max_days": self.config["max_days"], "state": "waiting", "attempt": 1, "since": now, "reason": None, **self.drawn(REHEARSAL + d["serial"])}
            await self._write(self.doc)

    def _rehearsed(self, g, d, good):
        """A rehearsal is over: kept for the operator, or played again once if it failed."""
        r = self.doc["rehearsals"]
        r["games"] = [{**{k: g[k] for k in ("id", "attempt", "who", "at")}, "map": g["map"]["name"], "cos": [x["co"] for x in g["seats"]], "versions": [x.get("version") for x in g["seats"]], "over": int(self.clock()), "good": good,
                       **{k: d.get(k) for k in ("status", "winner", "day", "time", "fuel", "unsigned", "lost", "late", "failed")}, "reason": L.plain_text(d.get("reason"), 300)}, *r["games"]][:L.KEPT_GAMES]
        if good or g["attempt"] == 2:
            del r["queue"][str(g["id"])]
        else:
            g.update(state="waiting", attempt=2, since=int(self.clock()), reason="void")

    # the runner -----------------------------------------------------------
    async def claim(self, sealed, open_=True, have=None):
        async with self.lock:
            if not self.on or not self.pt.opened.is_set() or self.signup and not await self.signup.ready():
                return None
            if have is not None:
                for g in [*self.doc["queue"].values(), *self.doc["rehearsals"]["queue"].values()]:
                    if g["state"] == "claimed" and f"{g['id']}-{g['attempt']}" not in have and self.clock() - g["since"] >= UNHEARD_S:
                        n = sum(x["kind"] == "sealed" for x in g["seats"])
                        s = self.spent()
                        s["launches"] = max(0, s["launches"] - n)
                        if g.get("always"):
                            s["always_launches"] = max(0, s.get("always_launches", 0) - n)
                        self._started(g, -1)
                        if g["id"] > REHEARSAL:
                            self.doc["rehearsals"]["starts"] = max(0, self.doc["rehearsals"]["starts"] - n)
                        g.update(state="waiting", since=int(self.clock()))
            return self.config["on"] and await self._claim(self.doc["queue"], self.entrants(), sealed, open_) or await self._rehearsal(sealed)

    async def _rehearsal(self, sealed):
        d = self.doc["rehearsals"]
        if any(g["state"] == "waiting" for g in self.doc["queue"].values()) and self.config["on"]:
            return None
        if d["day"] != P.today(self.clock()):
            d.update(day=P.today(self.clock()), starts=0)
        if d["starts"] >= self.config["rehearsal_day"]:
            return None
        job = await self._claim(d["queue"], {**self.entrants(), **self.held()}, sealed, False)
        return job and {**job, "trial": True}       # numbered as a trial's games are: no published rules cover it

    async def _claim(self, queue, all_, sealed, open_):
        s = self.spent()
        if sealed and self.signup and self.signup.next_up():
            sealed = 0      # a newly entered bot's test comes first, and takes both seats
        # Ours around the clock come last, and of them the pair that has just played.
        for g in sorted(queue.values(), key=lambda g: (bool(g.get("always")), bool(g.get("always")) and sorted(g["who"]) == self.doc.get("always_played"), g["id"])):
            n = sum(all_[w]["kind"] == "sealed" for w in g["who"] if w in all_)
            if g["state"] != "waiting" or not n and not open_ or not self.room(n) or any(w not in all_ for w in g["who"]) or g["season"] != L.month(self.clock()):
                continue
            if g.get("always") and (n > sealed or not self._next()) or queue is self.doc["queue"] and self.busy(g):
                continue
            if n > sealed:
                sealed = 0      # it is next: the seats that are free wait for the ones it lacks
                continue
            raw = await asyncio.get_running_loop().run_in_executor(None, self.pt.store.read, f"playtest/maps/{g['map']['id']}/{g['map']['v']}.json")
            if not raw:
                continue
            for w, x in zip(g["who"], g["seats"]):      # who plays it is settled now, and is what a result has to match
                e = all_[w]
                x.update({k: e.get(k) for k in ("kind", "version", "note", "commitment", "sha256")})
            s["launches"] += n
            self._started(g, 1)
            if g.get("always"):
                s["always_launches"] = s.get("always_launches", 0) + n
                self.doc["always_played"] = sorted(g["who"])
            if queue is self.doc["rehearsals"]["queue"]:
                self.doc["rehearsals"]["starts"] += n
            g.update(state="claimed", since=int(self.clock()))
            await self._write(self.doc)
            return {"id": g["id"], "attempt": g["attempt"], "map": json.loads(raw), "maps_id": g["map"]["id"], "name": g["map"]["name"], "round": g["round"], "max_days": g["max_days"], "trial": self.trial, "seams": self.seams(g["id"]),
                    "seed_of": f"league/{g['id']}", **({"turn_s": self.config["turn_s"]} if g.get("always") and not n and self.config["turn_s"] else {}), **{k: g[k] for k in ("secret",) if k in g}, "seats": {str(i + 1): {"bot": all_[w]["id"], "title": all_[w]["title"], **x} for i, (w, x) in enumerate(zip(g["who"], g["seats"]))}}
        return None

    def own(self):
        """The operator's own entrants. Not one of somebody else's that the operator entered (signup.py), though it may meet them."""
        return {who_of(e) for e in self.config["entrants"] if e.get("house")}

    def playing(self, w):
        """Whether this entrant is in a game of the league's now."""
        return any(g["state"] == "claimed" and w in g["who"] for g in self.doc["queue"].values())

    def busy(self, g):
        """Whether a bot of this game has another rated game under way, here or (an author's) at home: a bot plays one at a time, and its pair's second game waits for the first. So do games
        between the operator's own entrants. Only a game of theirs with somebody else's bot doesn't wait for them, or one author would wait for another's game."""
        ours, home = self.own(), self.pt.practice
        guest = any(w not in ours for w in g["who"])
        for w in g["who"]:
            if guest and w in ours:
                continue
            b = self.signup and home and home.bots.bots.get((self.signup.doc["bots"].get(w) or {}).get("bot"))
            if self.playing(w) or b and (home.finishing(b["name"]) or home.proving(b["id"])):
                return True
        return False

    def claimed(self, gid, attempt):
        g = self.doc["queue"].get(str(gid)) or self.doc["rehearsals"]["queue"].get(str(gid))
        return g if g and g["state"] == "claimed" and g["attempt"] == attempt else None

    def watchable(self, gid, attempt):
        """The game, if anybody may watch it while it is played: an open league's, of bots that are all in the league now."""
        g = self.claimed(gid, attempt)
        return g if g and gid < REHEARSAL and self.seen(g["who"]) else None

    def seen(self, who):
        """Whether everyone may see these bots' games with each other."""
        there = self.entrants() if self.public_on else self.listed() if self.games_on else ()
        return bool(who) and all(w in there for w in who)

    def code(self, gid, attempt=0):
        """What a game is called where its number would tell of others. None before the first tick."""
        key = self.doc.get("codes")
        return hmac.new(key.encode(), f"{gid}-{attempt}".encode(), "sha256").hexdigest()[:20] if key else None

    def href(self, g):
        """The address of a game's replay."""
        return f"/league/api/game/{g['id']}-{g['attempt']}/replay.json" if self.public_on else f"/league/api/watch/{self.code(g['id'], g['attempt'])}/replay.json"

    def watch(self, code):
        """A replay that everyone may see, or None: of a game being played, or one that has counted. Blocking."""
        if not self.doc.get("codes") or not (self.public_on or self.games_on):
            return None
        for g in list(self.doc["queue"].values()):
            if code == self.code(g["id"], g["attempt"]):
                return self.pt.store.read_bytes(f"{self.dir}/g/{g['id']}-{g['attempt']}/live.json") if self.watchable(g["id"], g["attempt"]) else None
        for g in [*self.doc["games"], *(g for r in list(self.doc["bots"].values()) for g in r["recent"])]:
            if code == self.code(g["id"], g["attempt"]):
                raw = self.pt.store.read_bytes(f"{self.dir}/g/{g['id']}-{g['attempt']}/replay.json") if self.seen([x["who"] for x in g["seats"]]) else None
                return raw and self.bare(g, raw)
        return None

    def bare(self, g, raw):
        """A finished game's replay for everyone: its turns, and the bots by our names for them."""
        d, names = json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw), {str(i + 1): self.title(x["who"]) for i, x in enumerate(g["seats"])}
        turns = [bare_turn(t, names) for t in d["turns"]]
        meta = {"map": g["map"], "day": g["day"], "over": True, "players": [{"id": str(i + 1), "name": names[str(i + 1)], "co": x["co"]} for i, x in enumerate(g["seats"])]}
        return gzip.compress(json.dumps({"format": "libaw-game", "turns": turns, "meta": meta}, separators=(",", ":")).encode(), 6)

    def waits(self):
        """The ids of entrants that get no rated games until the league opens: in LEAGUE=games, those that everyone doesn't see. For the operator."""
        return sorted(e["id"] for w, e in self.entrants().items() if w not in self.listed()) if self.games_on else []

    async def progress(self, gid, attempt, data):
        """A game being played, for who watches it: (ok, what's wrong). Nothing of a trial's or a rehearsal's is kept. What is served says who plays from our own records."""
        g = self.watchable(gid, attempt)
        if not g:
            return False, "no such public game"
        key, loop = f"{gid}-{attempt}", asyncio.get_running_loop()

        def read():
            turns = json.loads(gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data)["turns"]
            day = turns[-1]["start"]["day"]
            if type(day) is not int:
                raise ValueError
            names = {str(i + 1): self.title(w) for i, w in enumerate(g["who"])}
            turns = [bare_turn(t, names) for t in turns]
            doc = {"format": "libaw-game", "turns": turns, "meta": {"live": True, "map": g["map"]["name"], "day": day, "players": [{"id": str(i + 1), "name": self.title(w), "co": x["co"]} for i, (w, x) in enumerate(zip(g["who"], g["seats"]))]}}
            self.pt.store.write_bytes(f"{self.dir}/g/{key}/live.json", gzip.compress(json.dumps(doc, separators=(",", ":")).encode(), 6))
            self.on_turn(key, turns[-1])
            return day
        try:
            day = await loop.run_in_executor(None, read)
        except (OSError, ValueError, EOFError, KeyError, IndexError, TypeError):
            return False, "a storyboard with turns"
        if self.claimed(gid, attempt):
            self.days = {**{k: v for k, v in self.days.items() if any(k == f"{x['id']}-{x['attempt']}" for x in self.doc["queue"].values())}, key: day}
        return True, None

    async def result(self, d):
        """(ok, what's wrong). A result sent twice is taken once."""
        num = lambda v, hi: isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= hi
        if not isinstance(d, dict) or d.get("status") not in ("played", "forfeit", "void") or d.get("winner") not in (None, 1, 2) or isinstance(d.get("winner"), bool) \
                or not isinstance(d.get("seats"), dict) or not all(isinstance(x, dict) and num(x.get("seconds", 0), SEAT_MAX_S * 2) for x in d["seats"].values()) \
                or d.get("day") is not None and not num(d["day"], 1000) or d["status"] == "forfeit" and not d.get("winner"):
            return False, "a result"
        time_ = d.get("time")
        if time_ is not None and not (isinstance(time_, dict) and num(time_.get("limit_ms"), 864e5) and time_["limit_ms"] > 0 and isinstance(time_.get("lost"), bool)
                                      and isinstance(time_.get("used_ms"), dict) and all(k in ("1", "2") and num(x, 864e5) for k, x in time_["used_ms"].items())
                                      and not (time_["lost"] and (d["status"] != "played" or not d.get("winner")))):
            return False, "a time"
        fuel = d.get("fuel")
        if fuel is not None and not (isinstance(fuel, dict) and num(fuel.get("limit"), 1e15) and isinstance(fuel.get("lost"), bool) and isinstance(fuel.get("used"), dict)
                                     and all(k in ("1", "2") and num(x, 1e15) for k, x in fuel["used"].items()) and not (fuel["lost"] and (d["status"] != "played" or not d.get("winner")))):
            return False, "a fuel"
        late = d.get("late")
        if late is not None and not (isinstance(late, dict) and all(k in ("1", "2") and type(x) is int and 0 < x <= 1000 for k, x in late.items())):
            return False, "a late"
        if d.get("failed") not in (None, "no_answer") or d.get("failed") and d["status"] != "forfeit":
            return False, "a failed"
        async with self.lock:
            if not self.pt.opened.is_set():
                return False, P.SHUT
            g = self.claimed(d.get("id"), d.get("attempt"))
            if not g:
                return False, "no such game waiting"
            for i, x in enumerate(g["seats"]):
                if x["kind"] == "sealed":
                    took = (d["seats"].get(str(i + 1)) or {}).get("seconds", SEAT_GUESS_S)
                    self.charge(g, took)
                    self.doc["seat_s"] = [*self.doc["seat_s"], took][-40:]
                    self.bill(self.account(g["who"][i]), took)       # one of ours counts only toward everyone's month
            if g["id"] > REHEARSAL:
                self._rehearsed(g, d, d["status"] != "void" and all((y := d["seats"].get(str(i + 1)) or {}).get("verified") is True and y.get("commitment") == x["commitment"] for i, x in enumerate(g["seats"]) if x["kind"] == "sealed"))
                await self._write(self.doc)
                return True, None
            seat = lambda k: d.get(k) if d["status"] == "void" and d.get(k) in (1, 2) and type(d[k]) is int else None
            fault = seat("fault")
            lost = seat("lost") if fault is None else None
            if fault is not None:
                self._count_lost(g["who"][fault - 1], g, True)
            if lost is not None and g["seats"][lost - 1]["kind"] == "sealed":
                self._count_lost(g["who"][lost - 1], g)
            again = lost is not None and g["attempt"] == 2 and g.get("lost") == lost
            if again:
                d = {**d, "status": "forfeit", "winner": 3 - lost, "unsigned": True}
            # What only we can say: a forfeit whose loser left no signed proof of it. The winner still needs its transcript, unless the game never got to its end.
            excused = {3 - d["winner"], *([d["winner"]] if again else [])} if d["status"] == "forfeit" and d.get("unsigned") is True else set()
            bad = [i + 1 for i, x in enumerate(g["seats"]) if x["kind"] == "sealed" and i + 1 not in excused and not ((y := d["seats"].get(str(i + 1)) or {}).get("verified") is True and y.get("commitment") == x["commitment"])]
            if d["status"] == "void" or bad:
                g["lost"] = lost
                self._void(g, L.plain_text(d.get("reason"), 300) or "It failed." if d["status"] == "void" else f"The signed transcript of seat {bad[0]} doesn't check out.")
                if self.seen(g["who"]):       # its part of a replay isn't a game's: who followed it is told that it's over
                    await asyncio.get_running_loop().run_in_executor(None, self.pt.store.write_bytes, f"{self.dir}/g/{g['id']}-{d['attempt']}/void", b"1")
            else:
                await self._rate(g, d)
            await self._write(self.doc)
        return True, None

    def owed(self, w, r, ahead=0):
        """How many rated games the bot is short of keeping its league (league_needs.owed). Ours are always there."""
        e = self.entrants().get(w) or {}
        return 0 if w == GREEDY or e.get("house") else N.owed(r, [h[0] for h in r["history"][-200:]], self.clock(), ahead, self.config["active_games"], self.config["inactive_days"])

    def _settled(self, w, played=False, moved=False):
        r = self.doc["bots"][w]
        R.settle(r, self.doc["leagues"], bool(self.owed(w, r)), played, moved)

    @staticmethod
    def _now(r):
        """[rating, ±] as shown, or None."""
        return list(L.shown(r)) if r["games"] >= L.PLACEMENT else None

    @staticmethod
    def _public(r, season):
        """What a row has of the games that everyone could see, as they were played: for the pages of our own bots, which show no others. "played" and "against" are
        the season's, as in the row."""
        p = r.setdefault("public", {"games": 0, "history": [], "season": None, "seasons": []})
        if p["season"] != season:
            p.update(season=season, seasons=[*p["seasons"], season], played=0, against={})
        return p

    def facing(self, who, e):
        """A bot's row as its page may show it. One of ours has only the games that everyone could see, and nothing that tells of others."""
        r = self.doc["bots"].get(who) or L.row(who)
        if not (e.get("house") or any(e is x for x in self.config["entrants"])):
            return r
        p = r.get("public") or {"games": 0, "history": [], "season": None, "seasons": []}
        now = p["season"] is not None and p["season"] == self.doc["season"]
        return {**{k: v for k, v in r.items() if k != "tally"}, **({"tally": p["tally"]} if "tally" in p else {}), "history": p["history"], "against": p["against"] if now else {}, "played": p["played"] if now else 0, "count": p["games"],
                "recent": [g for g in r["recent"] if g.get("public")], "past": [x for x in r["past"] if x["season"] in p["seasons"]], "changes": [{**c, "at": c["public"]["at"]} for c in r["changes"] if c.get("public")]}

    async def _rate(self, g, d):
        """Counts a game. A draw is in the results, records and limits like any other, but moves no rating and counts toward nothing (ladder.py, Ratings)."""
        now, who, winner = int(self.clock()), g["who"], d["winner"]
        two, results = [self.row(w) for w in who], {(a, b): x for a, b, x in self.doc["results"]}
        nodes, before, versions = [], [self._now(r) for r in two], [{"label": f"v{x['version']}", "note": x["note"], "at": now} for x in g["seats"]]
        count = 1
        if self.config["always"]:
            pairs = self.doc.setdefault("pairs", {})
            for w, r, v in zip(who, two, versions):     # what the version before played says nothing of this one's games
                if not r["changes"] or not L.same(r["changes"][-1], v):
                    for k in [k for k in pairs if w in k.split(" ")]:
                        del pairs[k]
            count = R.weight(pairs, who, g["at"], now) if winner else 0
        for w, r, v in zip(who, two, versions):
            fresh, away = L.Ladder._version(None, r, v, now), now - r["history"][-1][0] if r["history"] else 0
            if fresh:
                r["updates"] = [*r.get("updates", []), now]
            fresh = L.first(r, fresh, winner)
            if not winner:
                continue
            nodes.append(R.stretch(w, r, results, fresh, now, count))
            if away > self.config["inactive_days"] * 86400 and len(r["stretches"]) > 1:
                r["stretches"][-1]["spread"] = max(r["stretches"][-1]["spread"], N.spread(away / 86400))
        rows = {}
        if winner:
            i = 0 if winner == 1 else 2
            pair, i = (tuple(nodes), i) if nodes[0] < nodes[1] else (tuple(nodes[::-1]), 2 - i)
            results[pair] = [round(x + count * (k == i), 4) for k, x in enumerate(results.get(pair, (0, 0, 0)))]
            rows = {w: dict(r) for w, r in self.doc["bots"].items()}
            await asyncio.get_running_loop().run_in_executor(None, L.refit, rows, results)
            self.doc["results"] = [[a, b, x] for (a, b), x in results.items()]
        public = self.seen(who)
        for i, r in enumerate(two):
            x, used, lost = g["seats"][i], ((d.get("time") or {}).get("used_ms") or {}).get(str(i + 1)), any((d.get(k) or {}).get("lost") for k in ("time", "fuel"))
            for to in (r, self._public(r, g["season"])) if public else (r,):
                tally.add(to, 1 if winner is None else 0 if winner == i + 1 else 2, now, f"v{x['version']}", opponent=who[1 - i], seat=i + 1, map=g["map"]["name"], co=x["co"], day=d.get("day"),
                          lost="failed" if d["status"] == "forfeit" else "time" if lost else None, seconds=None if used is None else used / 1000)
            r["games"] += bool(winner)
            r["played"] += bool(winner)
        for w, x in rows.items():
            self.doc["bots"][w].update(r=x["r"], rd=x["rd"])
            if w not in who:        # its own games move a bot once they're on its record, below
                self._settled(w, moved=True)
        after = [self._now(self.doc["bots"][w]) for w in who]
        game = {"id": g["id"], "attempt": g["attempt"], "season": g["season"], "map": g["map"]["name"], **({"tier": g["tier"]} if "tier" in g else {}), "at": now, "public": public, "day": d.get("day"), "winner": winner, "forfeit": 3 - winner if d["status"] == "forfeit" else None,
                "round": g["round"], **self.sworn(g), "time": d.get("time"), "fuel": d.get("fuel"), "unsigned": d.get("unsigned") is True, "late": d.get("late") or {}, "failed": d.get("failed"), "rated": [a and b and [a[0], b[0]] for a, b in zip(before, after)], "seats": [{"who": w, "co": x["co"], "version": f"v{x['version']}", "kind": x["kind"]} for w, x in zip(who, g["seats"])]}
        for i, (w, r) in enumerate(zip(who, two)):
            x = g["seats"][i]
            L.line(r, who[1 - i], 1 if winner is None else 0 if winner == i + 1 else 2, before[i], self._now(r), x["kind"], now, {"value": x.get("commitment") or x.get("sha256"), "kind": x["kind"]})
            version_notes.mark(r, now, self._now(r), public, bool(winner))
            for to in (r, self._public(r, g["season"])) if public else (r,):
                to["against"].setdefault(who[1 - i], [0, 0, 0])[1 if winner is None else 0 if winner == i + 1 else 2] += 1
            v = L.Ladder._current(r)
            v["games"] += 1
            if winner:
                v["season"][g["season"]] = v["season"].get(g["season"], 0) + 1
                r["history"] = [*r["history"], L.Ladder._point(r, now)][-L.KEPT_HISTORY:]
            r["recent"] = [game, *r["recent"]][:L.KEPT_RECENT]
            if public and winner:
                p = self._public(r, g["season"])
                p.update(games=p["games"] + 1, played=p["played"] + 1)
                p["history"] = [*p["history"], [*L.Ladder._point(r, now)[:3], p["games"]]][-L.KEPT_HISTORY:]
            self._settled(w, played=bool(winner))
        at = [d["standing"].get(k) for k in "12"] if isinstance(d.get("standing"), dict) else [None]
        at = at if all(isinstance(x, list) and len(x) == 2 and all(type(n) is int for n in x) for x in at) else None
        self.doc["ends"] = [*self.doc["ends"], [g["id"], g["season"], d.get("day"), d.get("limit") is True, winner, *([[x[i] for x in at] for i in (0, 1)] if at else [None, None])]][-KEPT_ENDS:]
        self.doc["games"] = [game, *self.doc["games"]][:L.KEPT_GAMES]
        del self.doc["queue"][str(g["id"])]
        self.log(f"league: game {g['id']}: {who}, winner {winner}, {d['status']}")

    # seasons --------------------------------------------------------------
    async def _turn(self):
        """Whether games may begin: the season is this month's. The last one's games are waited for; then its standings are kept and the new one begins."""
        now, d = L.month(self.clock()), self.doc
        d["season"] = d["season"] or now
        if d["season"] == now:
            return True
        if d["queue"]:
            return False
        all_ = self.entrants()
        standings, rows, leagues = R.season_over(d["bots"], [w for w, e in all_.items() if not e.get("off") and (d["bots"].get(w) or {}).get("away") is None], self.config["leagues"], self.others(), self.config["opens_with"])
        of = sum(1 for x in standings if x["place"])
        for x in standings:
            old = d["bots"][x["who"]]
            rating, pm = L.shown(old)
            x.update(name=self.title(x["who"]), author=(all_.get(x["who"]) or {}).get("author"), rating=rating, pm=pm, games=old["played"],
                     versions=[{"label": v["label"], "games": v["season"][d["season"]]} for v in old["versions"] if v["season"].get(d["season"])])
            if x["place"]:
                rows[x["who"]]["past"] = [*old["past"], {"season": d["season"], "place": x["place"], "of": of, "league": x["league"]}]
        if standings:
            await asyncio.get_running_loop().run_in_executor(None, self.pt.store.write, f"{self.dir}/season-{d['season']}.json",
                                                             json.dumps({"greedy": L.FIXED, "season": d["season"], "ended": int(self.clock()), "leagues": d["leagues"], "next_leagues": leagues, "standings": standings, "rows": d["bots"], "results": d["results"]}))
        after = {**d, "season": now, "leagues": leagues, "seasons": [*d["seasons"], d["season"]] if standings else d["seasons"], "bots": rows, "results": []}
        await self._write(after)
        self.doc = after
        self.log(f"league: season {d['season']} is over: {len(standings)} bots; {now}: leagues {leagues}")
        return True

    async def loop(self, every=EVERY_S):
        while True:
            try:
                await self.tick()
            except Exception as e:
                self.log(f"league: {type(e).__name__}: {str(e)[:200]}")
            await asyncio.sleep(every)

    def limits(self):
        """How many rated games ended at the day limit, and how many of those the side with the smaller army won. For the operator."""
        at = [e for e in self.doc["ends"] if e[3]]
        won = [e for e in at if e[4] and e[6]]
        return {"games": len(self.doc["ends"]), "limit": len(at), "draws": sum(not e[4] for e in at), "smaller_army_won": sum(e[6][e[4] - 1] < e[6][2 - e[4]] for e in won), "army_known": len(won)}

    def health(self):
        """"ok", "off" (no new games), "stopped" or "silent"; "paused": a bot lost too many machines, or our referee stopped on its turns, and it waits for the operator; "behind": games go on, but the runner's tools need an update soon. Why: /league/admin. For whoever watches."""
        if not self.config["on"]:
            return "off"
        return "stopped" if self.runner["problem"] else "silent" if self.clock() - self.runner["at"] > SILENT_S else "paused" if self.doc["paused"] else "behind" if self.runner["notes"] else "ok"

    # what people see ------------------------------------------------------
    def _id(self, who):
        """Its id, or None for a bot that may not be shown any more."""
        return None if self.signup and who not in self.entrants() and self.signup.unlisted(who) else who.removeprefix(L.OURS)

    def title(self, who):
        return (self.entrants().get(who) or {}).get("title") or (self.signup and self.signup.unlisted(who)) or who.removeprefix(L.OURS)

    def _line(self, who, e):
        r = self.doc["bots"].get(who) or L.row(who)
        left, rated = max(0, r["need"] - r["played"]), who == GREEDY or r["games"] >= L.PLACEMENT
        of = L.PLACEMENT if r["need"] - r["played"] > L.AGAIN or r.get("was") or r["games"] < L.PLACEMENT else L.AGAIN
        away = r.get("away") is not None
        rating, pm = L.shown({**r, "rd": min(L.START_RD, math.hypot(r["rd"], N.spread((self.clock() - r["history"][-1][0]) / 86400)))} if away else r)
        # A bot that is placed again stays in its old league until that's done.
        league = None if away else r["league"] or r.get("was") or (self.doc["leagues"][L.league_at(rating, self.doc["leagues"])]["name"] if rated else None)
        return {"id": e["id"], "name": e["title"], "author": e["author"], "kind": e["kind"], "badges": badges.entrant(e), **badges.entrant_repo(e), "version": f"v{e['version']}", "league": league, "rating": rating if rated else None, "pm": pm if rated else None,
                "games": r["played"], "placement": [of - min(left, of), of] if not r["placed"] and who != GREEDY else None, "off": self.off(who, e), "inactive": away, "page": e.get("page", True)}

    @staticmethod
    def _paged(who, there):
        """Whether it is in the league and has a page to link to."""
        return who in there and there[who].get("page", True)

    def _seen(self, who, e):
        """Its versions that everyone may know of (version_notes.in_league())."""
        return version_notes.in_league(self.doc["bots"].get(who), e, bool(self.signup and (self.signup.doc["bots"].get(e["id"]) or {}).get("account")))

    def _numbered(self, who, e, label):
        """A version's label, if everyone may know it; else None."""
        return label if e and any(v["label"] == label for v in self._seen(who, e).values()) else None

    def _game(self, g):
        there, end = self.entrants(), next((e for e in reversed(self.doc["ends"]) if e[0] == g["id"]), None)
        return {**{k: g[k] for k in ("id", "attempt", "map", "at", "day", "winner", "forfeit", "round")}, "tier": g.get("tier"), **self.sworn(g), "limit": {"props": end[5]} if end and end[3] else None,
                "fuel": bool((g.get("fuel") or {}).get("lost")), "unsigned": g.get("unsigned", False), "late": g.get("late") or {}, "failed": g.get("failed"), "time": round(t["limit_ms"] / 60_000, 1) if (t := g.get("time")) and t["lost"] else None,
                "seats": [{"id": self._id(x["who"]), "name": self.title(x["who"]), "gone": not self._paged(x["who"], there), **{k: x[k] for k in ("co", "version", "kind")}, "version": self._numbered(x["who"], there.get(x["who"]), x["version"])} for x in g["seats"]]}

    def public(self):
        rows = sorted((self._line(w, e) for w, e in self.entrants().items() if not e.get("off") or (self.doc["bots"].get(w) or {}).get("played")), key=lambda x: (x["rating"] is None, -(x["rating"] or 0), x["name"]))
        return {"season": self.doc["season"], "seasons": self.doc["seasons"][::-1], "leagues": self.doc["leagues"], "placement": L.PLACEMENT, "active": L.ACTIVE, "per_day": self.config["per_day"], "rows": rows,
                "next": [{"id": g["id"], "map": g["map"]["name"], "round": g["round"], **self.sworn(g), "seats": [{"name": self.title(w), "co": x["co"]} for w, x in zip(g["who"], g["seats"])]} for g in sorted(self.doc["queue"].values(), key=lambda g: g["id"])],
                "games": [self._game(g) for g in self.doc["games"][:12]]}

    def alone(self, who, r):
        """How far the nearest rating is from a rated bot that has nobody within the usual limit, or None. It then plays about 2 games a day (league_rules.choose)."""
        if who == GREEDY or L.new(who, r):
            return None
        gaps = [abs(L.shown(x)[0] - L.shown(r)[0]) for w, e in self.entrants().items() if w != who and not self.off(w, e) and not L.new(w, x := self.doc["bots"].get(w) or L.row(w))]
        return min(gaps) if gaps and min(gaps) > L.NEAR[-1] else None

    def told(self, name):
        """What only its author is told of a bot in the league, as practice._author()."""
        r = self.doc["bots"].get(name) or {}
        if not r.get("league"):
            return {}
        n = self.owed(name, r, N.WARN)
        return {"updates": N.allowance(r["league"], r.get("updates", ()), self.clock()), "warn": [n, N.WARN] if n else None}

    async def anew(self, who):
        """A bot that was deleted and made again: a new bot, though its old games stay in the others' ratings."""
        async with self.lock:
            r = self.doc["bots"].get(who)
            if r and (r["games"] or r["recent"]):
                new = {**L.row(who), "past": r["past"], "stretches": [*r["stretches"], {"node": f"{who}#{int(r['stretches'][-1]['node'].rsplit('#', 1)[1]) + 1}", "games": 0, "spread": L.START_RD}] if r["stretches"] else []}
                self.doc["bots"][who] = {**new, "start": r["start"]}
                await self._write(self.doc)

    def page(self, name):
        who, e = next(((w, e) for w, e in self.entrants().items() if e["id"] == name), (None, None))
        if not e:
            return None
        r, line = self.facing(who, e), self._line(who, e)
        if r["played"] != line["games"]:
            line.update(games=r["played"], placement=None)
        there, shown = self.entrants(), self._seen(who, e)
        whole = not any(v.get("unnumbered") for v in shown.values())       # else nothing tells that there are others
        return {**line, **({} if whole else {"version": None}), "season": self.doc["season"], "needs": N.next_step(self.doc["leagues"], r["league"], L.shown(r)[0], R.facts(r)) if r["placed"] and r["league"] else None, **({"back": N.BACK - r["away"]} if r.get("away") is not None else {}), "source": e.get("source"), "commitment": e.get("commitment"), "sealed": self.signup.public(e["id"]) if self.signup else None, "past": r["past"][::-1],
                "outlook": L.outlook(r, [x for x in self.doc["leagues"] if N.may(x["name"], R.facts(r))]) if r["placed"] and r["league"] else None, "alone": self.alone(who, r),
                "opponents": [{"id": self._id(w), "name": self.title(w), "gone": not self._paged(w, there), "won": x[0], "drawn": x[1], "lost": x[2]} for w, x in sorted(r["against"].items(), key=lambda x: -sum(x[1]))],
                "history": [*r["history"], [*L.Ladder._point(r, int(self.clock()))[:3], r.get("count", r["games"])]] if r["history"] and r["games"] >= L.PLACEMENT and who != GREEDY else [], "changes": [{k: x[k] for k in ("label", "at")} for x in r["changes"]] if whole else [], "whole": whole,
                "versions": [{k: v.get(k) for k in ("label", "at", "games")} for v in sorted(shown.values(), key=lambda v: -(v["from"] or self.clock()))], "recent": [self._game(g) for g in r["recent"]]}

    def past(self, season):
        """A season's final standings, or None. Blocking."""
        if season not in self.doc["seasons"]:
            return None
        d, there = L.rescale(json.loads(self.pt.store.read(f"{self.dir}/season-{season}.json"))), self.entrants()
        return {"season": season, "ended": d["ended"], "leagues": d["leagues"], "active": L.ACTIVE, "rows": [{**{k: v for k, v in x.items() if k != "who"}, "id": self._id(x["who"]), **({} if self._id(x["who"]) else {"name": self.title(x["who"]), "author": None}), "gone": not self._paged(x["who"], there)} for x in d["standings"]]}


def routes(app, league, worker_token=None, token=TOKEN):
    def answer(doc, status=200):
        return web.json_response(doc, status=status, headers={"Cache-Control": "no-store"})

    def bearer(r, key):
        return bool(key) and hmac.compare_digest(r.headers.get("Authorization", "").encode(), f"Bearer {key}".encode())

    def public(get, reads=False):
        async def go(r):
            seen = league.public_on or league.on and bearer(r, worker_token)
            d = None if not seen else await asyncio.get_running_loop().run_in_executor(None, get, r) if reads else get(r)
            return d if isinstance(d, web.Response) else answer(d) if d else answer({"error": "not found"}, 404)
        return go

    def file(r):
        gid, attempt = int(r.match_info["id"]), int(r.match_info["attempt"])
        if r.match_info["name"] == "replay.json" and gid < REHEARSAL:       # the same address while the game is played and after
            data = league.pt.store.read_bytes(f"{league.dir}/g/{gid}-{attempt}/live.json") if league.watchable(gid, attempt) else None
            if data:
                return web.Response(body=data, content_type="application/json", headers={"Cache-Control": "no-store", "Content-Encoding": "gzip"})
            if league.pt.store.read_bytes(f"{league.dir}/g/{gid}-{attempt}/void"):
                return answer({"error": "This game can't be watched any more."}, 410)
        if r.match_info["name"] != "replay.json" and str(gid) in league.doc["queue"]:
            return None     # the record of a void attempt has the secret that the next one is played with
        data = league.pt.store.read_bytes(f"{league.dir}/g/{r.match_info['id']}-{r.match_info['attempt']}/{r.match_info['name']}") if FILES.fullmatch(r.match_info["name"]) else None
        if data is None and league.pt.store.read_bytes(f"{league.dir}/g/{gid}-{attempt}/live.json"):
            return answer({"error": "This game can't be watched any more."}, 410)      # who was watching it is told so
        return None if data is None else web.Response(body=data, content_type="application/json", headers={"Cache-Control": "public, max-age=86400" if league.public_on else "no-store", **({"Content-Encoding": "gzip"} if data[:2] == b"\x1f\x8b" else {})})

    async def watch(r):
        data = await asyncio.get_running_loop().run_in_executor(None, league.watch, r.match_info["code"])
        return web.Response(body=data, content_type="application/json", headers={"Cache-Control": "no-store", "Content-Encoding": "gzip"}) if data else answer({"error": "not found"}, 404)

    def work(do):
        async def go(r):
            if not bearer(r, token):
                return answer({"error": "unauthorized"}, 401)
            if not league.on:
                return answer({"error": "LEAGUE isn't set"}, 409)
            if not league.pt.opened.is_set():
                return answer({"error": "Battle Lab is restarting. Try again in a minute."}, 503)
            return await do(r)
        return go

    async def claim(r):
        try:
            d = await r.json()
            n, open_, have = d["sealed"], d.get("open", True), d.get("have")
        except (ValueError, KeyError, TypeError, AttributeError):
            n = open_ = have = None
        if isinstance(n, bool) or n not in (0, 1, 2) or not isinstance(open_, bool) or have is not None and not (isinstance(have, list) and all(isinstance(x, str) for x in have)):
            return answer({"error": "sealed: 0, 1 or 2; open: true or false; have: a list of ID-ATTEMPT"}, 400)
        return answer({"job": await league.claim(n, open_, have)})

    async def result(r):
        try:
            ok, why = await league.result(await r.json())
        except ValueError:
            ok, why = False, "JSON"
        return answer({"ok": ok, **({"error": why} if why else {})}, 200 if ok else 503 if why is P.SHUT else 409)

    async def state(r):
        try:
            d = await r.json()
            problem, notes = d.get("problem"), d.get("notes", [])
            if not (problem is None or isinstance(problem, str)) or not isinstance(notes, list) or not all(isinstance(x, str) for x in notes):
                raise ValueError
        except (ValueError, AttributeError):
            return answer({"error": "problem: text or null; notes: a list of texts"}, 400)
        if problem and problem[:300] != league.runner["problem"]:
            league.log(f"league: the runner stopped: {problem[:300]}")
        league.runner = {"at": league.clock(), "problem": problem[:300] if problem else None, "notes": [x[:300] for x in notes[:10]]}
        return answer({"ok": True})

    async def put(r):
        q = r.query
        if not all(q.get(k, "").isdecimal() for k in ("id", "attempt")) or not FILES.fullmatch(q.get("name", "")):
            return answer({"error": "id, attempt and name"}, 400)
        g = league.claimed(int(q["id"]), int(q["attempt"]))
        if not g:
            return answer({"error": "no such game waiting"}, 409)
        data = await r.read()
        if len(data) > FILE_MAX:
            return answer({"error": "too big"}, 413)
        await asyncio.get_running_loop().run_in_executor(None, league.pt.store.write_bytes, f"{league.dir}/{'rehearsals' if g['id'] > REHEARSAL else 'g'}/{g['id']}-{g['attempt']}/{q['name']}", data)
        return answer({"ok": True})

    async def progress(r):
        q = r.query
        if not all(q.get(k, "").isdecimal() for k in ("id", "attempt")):
            return answer({"error": "id and attempt"}, 400)
        data = await r.read()
        if len(data) > FILE_MAX:
            return answer({"error": "too big"}, 413)
        ok, why = await league.progress(int(q["id"]), int(q["attempt"]), data)
        return answer({"ok": ok, **({"error": why} if why else {})}, 200 if ok else 409)

    async def admin(r):
        if not bearer(r, worker_token):
            return answer({"error": "unauthorized"}, 401)
        if r.method == "POST":
            if not league.on:
                return answer({"error": "LEAGUE isn't set"}, 409)
            try:
                body = await r.json()
                if isinstance(body, dict) and "rehearse" in body:
                    if len(body) > 1 or not isinstance(body["rehearse"], str):
                        raise ValueError("rehearse: a bot's id, and nothing else")
                    await league.rehearse(body["rehearse"])
                    body = {}
                back = body.pop("resume", []) if isinstance(body, dict) else []
                ids = {w.removeprefix(L.OURS): w for w in league.doc["paused"]}
                if not isinstance(back, list) or any(not isinstance(x, str) or x not in ids for x in back):
                    raise ValueError(f"resume: ids of paused bots: {sorted(ids)}")
                given = body.pop("versions", {}) if isinstance(body, dict) else {}
                if isinstance(body, dict) and "notes" in body:       # as it was before versions had names: {ID: {VERSION: text}}
                    old = body.pop("notes")
                    if given or not isinstance(old, dict) or not all(isinstance(v, dict) for v in old.values()):
                        raise ValueError("notes: {ID: {VERSION: text}}, and no versions beside it")
                    given = {i: {v: {"note": t} for v, t in x.items()} for i, x in old.items()}
                notes, names = league.noted(given)
                cfg = clean_config(body, league.config, league.pt.cos)
            except ValueError as e:
                return answer({"error": str(e)}, 400)
            async with league.lock:
                league.doc["config"], league.doc["notes"], league.doc["names"] = cfg, notes, names
                for x in back:      # it plays again, and its count begins anew
                    league.doc["paused"].pop(ids[x], None)
                    league.doc["lost"].pop(ids[x], None)
                await league._write(league.doc)
        return answer({"open": league.public_on, "trial": league.trial, "config": league.config, "versions": league.ours(), "queue": league.shut(league.doc["queue"]), "spent": league.doc["spent"], "health": league.health(), "runner": league.runner, "paused": league.doc["paused"], "lost": league.doc["lost"],
                       "rehearsals": {**league.doc["rehearsals"], "queue": league.shut(league.doc["rehearsals"]["queue"])}, "held": sorted(league.held()), "until_open": league.waits(), "limits": league.limits(), "ends": league.doc["ends"]})

    add = app.router.add_get
    add("/league/api/league.json", public(lambda r: league.public()))
    add("/league/api/bot/{id}.json", public(lambda r: league.page(r.match_info["id"])))
    add(r"/league/api/season/{season:\d{4}-\d\d}.json", public(lambda r: league.past(r.match_info["season"]), reads=True))
    add(r"/league/api/game/{id:\d+}-{attempt:[12]}/{name}", public(file, reads=True))
    add("/league/api/watch/{code}/replay.json", watch)
    add("/league/admin", admin)
    app.router.add_post("/league/admin", admin)
    for name, do in (("claim", claim), ("result", result), ("file", put), ("progress", progress), ("state", state)):
        app.router.add_post("/league/work/" + name, work(do))
