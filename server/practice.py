"""Practice games: unranked games between a bot that connects over the bot API and Battle Lab's own bots, for as long as its owner's
switch at /bots is on. With RATED_MODULES=1 also rated games of bots that run here, open-source modules that passed their checks (server/modules.py). Each bot's page (/bots/NAME) has its results against each of ours, version by version.

Off unless PRACTICE=1. PRACTICE=trial: only the operator sees it and puts bots on it, hidden ones too, in its own files.

How a set is made, played, counted and let go is the ladder's (server/ladder.py, whose class this extends). What differs:
  - opponents are ours (CONFIG), the one met longest ago first; with the setting "authors", also other accounts' bots for one that plays for a rating (_authors());
  - a game the bot left (offline, or turned off) is "unfinished": neither won nor lost. One that failed for a reason of ours isn't counted;
  - a playtest somebody asked for never waits for an unranked practice game: one in its way stops at once and isn't counted (_make_way). It does wait for a
    rated game that has begun, or asking for one would be a way out of a loss. And once a bot's next rated game has waited TURN_S for playtests, it goes first (first());
  - no ratings, seasons, or replays of old games to compare versions;
  - the ladder's part of Cloud Run's month (LADDER_USD) is shared out by the day, so that a few busy bots don't use it up in the first week. Placement games don't wait for a day's share.
The records are playtests with "ladder": {"practice": true, "who", ...} on them, so everything that sets the ladder's games apart from people's playtests holds.

Ratings (PROVISIONAL=1; trial: only signup's testers and the operator see them, and a tester's hidden bot may have one): a bot whose owner
accepted that its rating is public ("rated" on its record's "practice": when) gets one from the games begun after that, shown after PLACEMENT of them.
  - It is the likeliest rating for the bot's own games against ours, on the league's scale (ladder.fit). Ours have known ratings there (anchors()): the open
    league's once they are placed in it, until then START. How sure those are is part of the ±. Nothing here changes a rating of ours.
    When one of ours has another rating, every rating here is worked out again from its games.
  - opponents are picked by _choose(), and one that the bot wasn't there for is offered again;
  - a game of two authors' bots counts for both, in one fit (_fit()), and for less if they met within the week. It is in the file's "results" once, as
    [[stretch, stretch, [won, 0, lost]]], and not in either bot's own; "pairs": when they met (league_rules.weight). One that leaves it loses, and the other wins;
  - its games are played one at a time, and one that it left is lost;
  - one bot of an owner at a time (server/one_bot.py); one that is turned off keeps its rating, without a league, and is
    "inactive" once it has played too little (league_needs.owed). Once the bot has a rating in the league, it has none here.
Bots that run here (RATED_MODULES=1; else they are as if they weren't there, and their results stay in the store): rated games only, one pair of theirs at a time.
  - A game's version is the module that it was set up with (the set's credit), so one that passes meanwhile doesn't change who is playing. Its sha256 is its commitment,
    from when the module passed its checks; so a new module is an update.
  - When our sandbox doesn't answer, the game is played again (ask_module()). What the sandbox costs: modules.rated_room(), GAME_S.
  - We run them, so they are verified (league_needs.facts(run=True)). Nobody compared a module to its source.
Commitments: a bot may say which bot it is without showing it (ladder.COMMITMENTS), by the Bot-Commitment header or at /bots. A game has the one in force when it
began, with its version ("versions" on the game), and nothing is filled in later. Another commitment makes another version.
Leagues: while the league is open, a bot here is in the highest one that its rating reaches and that it qualifies for (league_needs.py). For a league that
asks for a commitment, only games played under one count. A lost check moves it down once the game it plays is over (_place()).
ratings() is the list of everyone: these bots ("kind": "own", on their authors' computers, or with "submitted" modules that run here) and the league's ("sealed", "open").

Store: playtest/practice.json {"config", "bots": {BOT ID: ladder.row(), its versions with "against": {OURS + variant: [won, drawn, lost, unfinished]}, "rated": {"r", "rd", "games", "stretches", "results", "anchors", "since", "last" (its last game), "times" (its last games), "league", "season", "played", "ended": [season, the league it finished it in], "updates" (this season's),
"again" (its games once an update is placed), "replaced", "away" (games since it was inactive, or null), "was" (its league before), "begin", "days", "looked" (league_needs.seen),
"proven": [the ids of its games with proofs], "committed": {the same rating's fields, from the games under a commitment}}, "commitments": {VALUE: when we first had it}, "committed": the one set at /bots or null, "history": [[at, rating, ±, games], as shown after each rated game], "tally": server/tally.py}, "sets", "recent"}.
Routes: GET /playtest/api/practice/NAME.json, /playtest/api/ratings.json (404 while they're off). Operator (bearer EXHIBITION_TOKEN): GET and POST /playtest/admin/practice, a partial config."""
import asyncio, calendar, hmac, json, math, os, statistics, time

from aiohttp import web

import badges
import co_pick
import ladder as L
import league as LG
import league_needs as N
import league_rules as R
import modules as M
import my_bots
import one_bot
import pictures
import playtest as P
import tally
import version_notes

OPEN = os.environ.get("PRACTICE", "0")      # "1": open; "trial": only the operator sees it; else off
PROVISIONAL = os.environ.get("PROVISIONAL", "0")    # "1": open; "trial": signup's testers and the operator; else off
# Ours before the league has placed them: {variant: (rating, standard error)}, from its trial in December 2026: points over Greedy there.
START = {k: (L.FIXED + over, sd) for k, (over, sd) in {"greedy": (0, 0), "commanderwars-normal": (230, 92), "commanderwars-counterpoint": (346, 108), "jakeman": (437, 107), "search": (505, 137)}.items()}
LEAGUE_ID = {"search": "search-ai", "learned": "learned-ai"}     # the league's ids of ours, where they aren't the variant's
KEYS = ("on", "ours", "per_day", "sets", "max_days", "pool", "cos")     # ladder.CONFIG's that mean something here
AHEAD = 3               # days of the month's money that may be spent before their time (paced())
TURN_S = 1800           # a bot's next rated game waits this long for the playtests people ask for, then goes first
HOME_PAIRS_H = 1        # pairs of games (so twice as many games) that bots on their authors' computers begin in an hour, all of them together
COMMITMENTS = 10        # new ones from a bot in a UTC day: each is kept for good, and no other bot may use it
KEPT_TIMES = 200        # when a bot's last rated games ended
CONFIG = {**{k: L.CONFIG[k] for k in KEYS}, "ours": [{"bot": b} for b in ("greedy", "commanderwars-normal", "jakeman", "commanderwars-counterpoint", "search")],
          "authors": False,     # rated games between two authors' bots too. Off: no new pair of them; their results stay, and count
          "picks": False, "prefer": []}       # whether each bot picks a CO of its own in a rated pair (_cos()); the order in which ours take one. None on offer, or []: as co_pick.drawn()


def wrote(i):
    """Who wrote one of ours, by its id here or in the league: as on its page (server/profiles.py). None: not ours."""
    h = P.HOUSE_BOTS.get(next((v for v, x in LEAGUE_ID.items() if x == i), i))
    return h and h.get("author", next((f["author"] for f in P.FLAKBOTS.values() if "author" in f and P.HOUSE_BOTS[f["variant"]] is h), P.FLAKBOT_AUTHOR))


def paced(spent, month_usd, now):
    """Whether the month's money lasts, spent evenly: each day's share is there from midnight (UTC), and AHEAD days' more, so that a busy day isn't cut short."""
    t = time.gmtime(now)
    days = calendar.monthrange(t.tm_year, t.tm_mon)[1]
    return spent < month_usd * min(days, t.tm_mday + AHEAD) / days


def bot_of(node):
    """The id of the bot that a stretch of games (ladder.stretch) is of."""
    return node.rsplit("#", 1)[0]


class Practice(L.Ladder):
    def __init__(self, pt, registry, clock=time.time, log=print, rng=None, on=OPEN, provisional=PROVISIONAL):
        super().__init__(pt, registry, clock=clock, rng=rng, on=on, log=lambda m: log(m.replace("ladder:", "practice:", 1)))
        self.dir = "playtest/practice-trial" if self.trial else "playtest/practice"
        self.doc["config"] = {**CONFIG, "quiet_every": 0}
        self.since = {}     # _wait(); a restart begins it again
        self.fitted = False     # whether every rating was worked out since the start: an older relay leaves out the games between authors' bots
        self.rating_on, self.rating_trial = self.on and provisional in ("1", "trial"), provisional == "trial"
        self.modules_on = self.rating_on and M.RATED_ON

    def load(self):
        super().load()
        self.doc = L.tidy(self.doc, self._undrawn, self.log)
        self.doc["config"] = {**CONFIG, **{k: v for k, v in self.config.items() if k in (*KEYS, "authors", "picks", "prefer", "pictures")}, "quiet_every": 0}

    def pictures(self):
        """{one of ours: its picture}, of those whose picture the operator chose."""
        return {i: x["picture"] for i, x in self.pt.records.doc["bots"].items() if "picture" in x}

    @staticmethod
    def _undrawn(doc):
        """ladder.undrawn() for the ratings here. They are worked out again at the next look (_moved())."""
        had = lambda r: any(n[1] for x in filter(None, (r.get("rated"), (r.get("rated") or {}).get("committed"))) for _, _, n in x["results"])
        if not any(map(had, doc["bots"].values())):
            return doc
        doc = json.loads(json.dumps(doc))
        for r in filter(had, doc["bots"].values()):
            x, drawn = r["rated"], {g["at"] for g in r["recent"] if g["winner"] is None and g.get("rated")}
            for y in filter(None, (x, x.get("committed"))):
                y["games"] -= sum(n[1] for _, _, n in y["results"])
                y.update(results=L.undraw(y["stretches"], y["results"]), times=[t for t in y.get("times", []) if t not in drawn], anchors=None)
            x["played"] = max(0, x.get("played", 0) - len(drawn))
            L.undraw_history(r)
        return doc

    def heard(self, *a):
        pass        # no version is compared with itself here

    # bots that run here ----------------------------------------------------
    @property
    def mods(self):
        return self.pt.runner.modules

    async def reread(self):
        """Reads the modules' records again when they're old. Without an answer the last copy serves on."""
        if self.modules_on:
            try:
                await self.mods.load()
            except Exception as e:
                self.log(f"practice: modules: {type(e).__name__}: {str(e)[:120]}")

    async def tick(self):
        await self.reread()
        await super().tick()

    def takes(self, b, e=None):
        return super().takes(b, e) or bool(b.get("module") and self.modules_on and (e is None or e.get("mode") == "module" and self.asked(b) and self.mods.playing(b["name"], b.get("account"))))

    def state(self, b):
        """A bot's "up", "down" or "off", wherever it runs."""
        return my_bots.state_of(b, self.api, self.mods)

    def away(self, b, rec):
        """A module doesn't go away, but one may be withdrawn."""
        return self.mods.withdrawn((rec.get("outside") or {}).get("module")) if b.get("module") else super().away(b, rec)

    def _room(self, b):
        """What is used up for a bot that runs here: None, "month" or "share" (modules.rated_room). Always None for one that doesn't."""
        return self.mods.rated_room(b.get("account")) if b.get("module") else None

    def _paced(self, b, at):
        """Whether the month's money for this bot's games, spent evenly, lasts on that day."""
        return paced(self.pt.cloud.ladder_usd(), P.LADDER_USD, at) and (not b.get("module") or paced(self.mods.rated_spent(), self.mods.cap * M.RATED_PART, at))

    def _crowded(self, b):
        """Whether another bot that runs here has its pair now: the sandbox is small, and checks and playtests need it too."""
        return bool(b.get("module")) and any((self.bot(w) or {}).get("module") for x in self.doc["sets"].values() for w in (x["a"], x["b"]) if not L.ours(w))

    def _module_said(self, sha, tag, at):
        return {"label": str(tag or "")[:40] or None, "note": None, "at": at, "commitment": {"value": "sha256:" + sha, "kind": "open", "at": at}}

    def plays_as(self, b):
        """What a bot says it is, or the version of a module that plays now."""
        if not b.get("module"):
            return (self.doc["bots"].get(b["id"]) or {}).get("said")
        s = self.mods.playing(b["name"], b.get("account"))
        return s and self._module_said(s["sha256"], s["tag"], self.mods.passed_at(s["sha256"]))

    def versions(self, rec):
        out, c = super().versions(rec), rec.get("outside") or {}
        return {w: self._module_said(c["module"], c.get("version"), self.mods.passed_at(c["module"])) if c.get("module") else v for w, v in out.items()}

    async def ask_module(self, rec, s, entry, body):
        """A decision of a bot that runs here, in a rated game: (action, why), as modules.ask(). Nothing of ours that fails is a strike: when the sandbox doesn't
        answer twice, the game is played again, and with a withdrawn module it stops and doesn't count."""
        import playtest_bots
        if s.get("sandbox_s", 0) >= M.GAME_S:
            return None, "it used up its time for the game"
        def took(seconds):
            s["sandbox_s"] = round(s.get("sandbox_s", 0) + seconds, 1)
        b = next((b for w in rec["ladder"]["who"] if not L.ours(w) and (b := self.bot(w))), {})
        for _ in range(2):
            action, why = await self.mods.ask(entry, body, rated=b.get("account"), took=took)
            if why != "unreachable":
                break
        if why == "withdrawn":
            await self.pt.cancel(rec["id"])
        return (None, playtest_bots.NO_PLACE) if why == "unreachable" else (action, why)

    def joined(self, b):
        return super().joined(b and {**b, "ladder": b.get("practice"), "hidden": b.get("hidden") and not (self.rating_trial and self.asked(b))})

    def today(self, who):
        """Its games today, those with proofs (server/proof_games.py) included: one limit for both."""
        g = getattr(self.api, "proof_games", None)
        return super().today(who) + (g.today(who) if g else 0)

    def proving(self, who):
        """Whether it is playing a game with proofs now."""
        g = getattr(self.api, "proof_games", None)
        return bool(g and g.playing(who))

    def away_game(self, who):
        """Whether it is playing a game of the league's now."""
        league = getattr(self.api, "league", None)
        return bool(getattr(league, "signup", None)) and any(x["bot"] == who and league.playing(i) for i, x in league.signup.doc["bots"].items())

    def refuses(self, b):
        """Why a bot may not begin a game with proofs now: None, "day" (its rated games today) or "playing" (a rated game that we scheduled)."""
        if not self.rated(b):
            return None
        return "day" if self.today(b["id"]) >= self.config["per_day"] else "playing" if self.finishing(b["name"]) else None

    def told(self, bot):
        x = self.rating(bot) if self.rates(bot.get("account")) else None
        return {**super().told(bot), "on": bool((bot.get("practice") or {}).get("on")), **({"rating": x} if x else {}), **({"commitment": c["value"]} if (c := ((self.doc["bots"].get(bot["id"]) or {}).get("said") or {}).get("commitment")) else {})}

    # commitments -----------------------------------------------------------
    def _committed(self, bot, headers, v, wrong):
        """A bot's version with its commitment: the header's, or else the one set at /bots."""
        text, r = headers.get(L.COMMITMENT), self.doc["bots"].get(bot["id"]) or {}
        if not self.rating_on or text is None and not r.get("committed") and not (r.get("said") or {}).get("commitment"):
            return v, wrong
        if text is None:
            c = r.get("committed")
            old = r.get("said")
            if v and old and old["label"] == v["label"] and old.get("commitment") and not c:
                c = old["commitment"]       # it gives the header only now and then
        else:
            c = L.commitment_in(text)
            if not c:
                return None, f"{L.COMMITMENT}: as `zk-bot new` or `author seal` prints it: 64 hex digits, or sha256: and 64"
            if self._theirs(bot, c):
                return None, f"{L.COMMITMENT}: another bot has used that commitment"
            if self._many(bot, c):
                return None, f"{L.COMMITMENT}: more than {COMMITMENTS} new ones today"
        return {**(v or {"label": None, "note": None}), **({"commitment": self._received(bot["id"], c)} if c else {})}, wrong

    def _theirs(self, bot, c):
        """Whether the commitment is another bot's. One that this bot has given before is its own."""
        return c["value"] not in (self.doc["bots"].get(bot["id"]) or {}).get("commitments", ()) and one_bot.taken(self.bots, bot, c["value"])

    def _many(self, bot, c):
        """Whether the commitment would be one too many today. A bot gives one with each request, so there could be thousands."""
        had = (self.doc["bots"].get(bot["id"]) or {}).get("commitments", {})
        return c["value"] not in had and sum(at // 86400 == self.clock() // 86400 for at in had.values()) >= COMMITMENTS

    def _received(self, who, c):
        """A commitment with the time we first had it from this bot."""
        at = self.row(who).setdefault("commitments", {}).setdefault(c["value"], int(self.clock()))
        return {"value": c["value"], "kind": c["kind"], "at": at}

    async def commit(self, b, text):
        """Its owner sets a commitment at /bots, or takes it back (""). Games from now on have it."""
        c = L.commitment_in(text)
        if str(text or "").strip() and not c:
            raise ValueError("Paste the commitment as the tool prints it: 64 hex digits, or sha256: and 64.")
        if c and self._theirs(b, c):
            raise ValueError("Another bot has used that commitment. Make your own.")
        if c and self._many(b, c):
            raise ValueError(f"{COMMITMENTS} new commitments a day. Try again after 00:00 UTC.")
        async with self.lock:
            r, now = self.row(b["id"]), int(self.clock())
            r["committed"] = c = c and self._received(b["id"], c)
            said = {**(r["said"] or {"label": None, "note": None}), "at": now}
            said.pop("commitment", None)
            new = {**said, "commitment": c} if c else said if said["label"] else None
            if not L.same(new, r["said"]):
                new = new and {**new, "note": None}     # the note was about the last version
                r["said"] = new
            await self._save()

    # ratings ---------------------------------------------------------------
    def rates(self, uid):
        """Whether this account may turn a rating on, and see them during a trial."""
        signup = getattr(self.api, "signup", None)
        return self.rating_on and bool(uid) and (not self.rating_trial or bool(signup) and (str(uid) in signup.operators or str(uid) in signup.config["testers"]))

    def asked(self, b):
        """Whether the bot's owner turned its rating on."""
        p = (b or {}).get("practice") or {}
        return bool(self.rating_on and p.get("on") and p.get("rated"))

    def verified(self, b):
        """The bot's id in the league, once it has a rating there, or None."""
        league, signup = getattr(self.api, "league", None), getattr(self.api, "signup", None)
        if not (league and signup and (league.public_on or league.games_on)):
            return None
        at = signup.mine(b)
        return next((e["id"] for w, e in league.entrants().items() if (league.public_on or w in league.listed()) and at["in"] and e["id"] == at["id"] and league._line(w, e)["rating"] is not None), None)

    def idle(self, b):
        """Whether it has a rating and its owner turned its rated games off, maybe by turning on another bot's."""
        p = (b or {}).get("practice") or {}
        return bool(self.rating_on and not p.get("on") and p.get("idle") and (self.doc["bots"].get(b["id"]) or {}).get("rated")) and self.joined({**b, "practice": {**p, "on": True}})

    def rated(self, b):
        """Whether the bot's next games count for its rating here."""
        return self.asked(b) and not self.verified(b)

    def anchors(self):
        """{one of ours: [rating, standard error]}, as the league has them now. Not one that the league hasn't placed yet, unless bots from home meet it (free())."""
        league, out = getattr(self.api, "league", None), {L.OURS + k: [float(r), float(sd)] for k, (r, sd) in START.items()}
        for w in {*out, *self.ours()} - {L.ANCHOR}:
            v = w.removeprefix(L.OURS)
            r = league.doc["bots"].get(LEAGUE_ID.get(v, v)) if league and league.counts else None
            if r and r["games"] >= L.PLACEMENT:
                out[w] = [round(r["r"], 1), round(r["rd"], 1)]
            elif w not in out and v in P.CLOUD_BOTS + P.CLOUD_RATED:
                out[w] = [self.fresh(w)["r"], L.OURS_RD]
        return out

    @staticmethod
    def _refit(x, anchors, others=None):
        """Works out a rating from its games. Ours are as sure here as their own ratings are, and keep those whatever comes out. others: {an author's bot that it met:
        its rating}, for the rating under a commitment; the main one is worked out with theirs (_fit())."""
        known = {**anchors, **(others or {})}
        nodes, first = x["stretches"], {w: tuple(known[w]) for w in {b for _, b, _ in x["results"]}}
        first[nodes[0]["node"]] = (statistics.median(r for r, _ in anchors.values()), L.START_RD)
        got = L.fit(first, [(a["node"], b["node"], b["spread"]) for a, b in zip(nodes, nodes[1:])], {(a, b): n for a, b, n in x["results"]})
        r, rd = got[nodes[-1]["node"]]
        x.update(r=r, rd=rd, anchors=anchors)

    def _group(self, who):
        """The bots whose ratings are worked out with this one's: those it met, those they met, and so on."""
        met, group, new = {}, {who}, [who]
        for a, b, _ in self.doc["results"]:
            a, b = bot_of(a), bot_of(b)
            met.setdefault(a, set()).add(b)
            met.setdefault(b, set()).add(a)
        while new:
            more = {w for w in met.get(new.pop(), ()) if (self.doc["bots"].get(w) or {}).get("rated")} - group
            group |= more
            new += more
        return group

    def _fit(self, group, anchors):
        """Works out the ratings of a _group() together: each game between two of them moves both. Each has ours to itself, as sure as they are, so a game moves nobody
        who isn't linked to it by such games, and a bot without any is rated as if it were alone. Blocking."""
        bots = {w: self.doc["bots"][w]["rated"] for w in sorted(group)}
        if len(bots) == 1:
            x, = bots.values()
            self._refit(x, anchors)
        else:
            first, links, results, middle = {}, [], {}, statistics.median(r for r, _ in anchors.values())
            for w, x in bots.items():
                nodes = x["stretches"]
                first[nodes[0]["node"]] = (middle, L.START_RD)
                links += [(a["node"], b["node"], b["spread"]) for a, b in zip(nodes, nodes[1:])]
                for a, b, n in x["results"]:
                    first[f"{b}@{w}"], results[a, f"{b}@{w}"] = tuple(anchors[b]), n
            results.update({(a, b): n for a, b, n in self.doc["results"] if bot_of(a) in bots and bot_of(b) in bots})
            last = {w: x["stretches"][-1]["node"] for w, x in bots.items()}
            got = L.fit(first, links, results, sure=set(last.values()))
            for w, x in bots.items():
                x["r"], x["rd"] = got[last[w]]
                x["anchors"] = anchors
        others = {w: (x["r"], x["rd"]) for w, x in bots.items()}
        for x in bots.values():
            if y := x.get("committed"):
                self._refit(y, anchors, others)

    async def _refitted(self, group, anchors):
        await asyncio.get_running_loop().run_in_executor(None, self._fit, group, anchors)
        self.dirty = True

    async def _moved(self):
        """After a rating of ours changed: every rating here again. And leagues, for bots that aren't playing."""
        now, playing = self.anchors(), {w for pid in self.doc["sets"] if (rec := self.pt.recs.get(pid)) and any(s["state"] == "claimed" for s in rec["slots"]) for w in rec["ladder"]["who"]}
        done = set()
        for who, r in list(self.doc["bots"].items()):
            if r.get("rated") and who not in done:
                done |= (group := self._group(who))
                all_ = [y for w in group for z in [self.doc["bots"][w]["rated"]] for y in (z, z.get("committed")) if y]
                if len(group) > 1 and not self.fitted or any(y["anchors"] != now for y in all_):
                    await self._refitted(group, now)
        self.fitted = True
        for who, r in list(self.doc["bots"].items()):
            if x := r.get("rated"):
                if who not in playing and self.bot(who):
                    self._place(self.bot(who), x)

    async def _count_rated(self, me, other, i, version, committed=False, update=False):
        """A rated game against one of ours: _enter()'s arguments."""
        await self._count_game([(me, other, i, version, committed, update)])

    async def _count_game(self, sides, at=None):
        """A rated game. sides: _enter()'s arguments for each author's bot in it; at: when a set of two authors' bots was made. Against the same one within a week,
        their second set counts for half, the third for a third (league_rules.weight)."""
        drawn, two = sides[0][2] == 1, len(sides) > 1
        weight = R.weight(self.doc.setdefault("pairs", {}), [s[0] for s in sides], at, int(self.clock())) if two and not drawn else 1
        nodes = [self._enter(*s, weight=weight) for s in sides]
        if drawn:
            return
        if two:
            (a, b), i = (nodes, sides[0][2]) if nodes[0] < nodes[1] else (nodes[::-1], sides[1][2])
            results = {(a, b): x for a, b, x in self.doc["results"]}
            results[a, b] = [round(x + weight * (k == i), 4) for k, x in enumerate(results.get((a, b), (0, 0, 0)))]
            self.doc["results"] = [[a, b, x] for (a, b), x in results.items()]
        await self._refitted(self._group(sides[0][0]), self.anchors())
        for me, *_ in sides:
            r = self.row(me)
            if point := self._now(r):
                r["history"] = [*r["history"], [int(self.clock()), *point, r["rated"]["games"]]][-L.KEPT_HISTORY:]
            if self.bot(me):
                self._place(self.bot(me), r["rated"], played=True)

    def _enter(self, me, other, i, version, committed=False, update=False, weight=1):
        """Notes a game against `other`, and returns the stretch that it counts for; _fit() works out the ratings. It counts unless it was a draw (ladder.py, Ratings). i: 0 won, 1 drawn, 2 lost; version: whether it's the first of a new one; committed: whether it had a commitment; update: whether the
        version has another commitment than the last, which counts as an update and is placed again (at most once in league_rules.AGAIN_EVERY_S)."""
        if i == 1:
            if x := self.row(me).get("rated"):
                if update:
                    x["updates"] = [*x.get("updates", []), int(self.clock())]
                if update or version and not x.get("fresh"):
                    x["fresh"] = "update" if update else "version"
                if update and self.bot(me):
                    self._place(self.bot(me), x)
            return None
        now = self.anchors()
        fresh = lambda: {"r": 0.0, "rd": L.START_RD, "games": 0, "stretches": [], "results": [], "anchors": now}
        x = self.row(me).setdefault("rated", {**fresh(), "since": int(self.clock())})
        again, at, late = False, int(self.clock()), x.pop("fresh", None)        # late: the version began with draws
        version = version or bool(late)
        if update:
            x["updates"] = [*x.get("updates", []), at]
        if update or late == "update":
            if x["games"] >= L.PLACEMENT and at - x.get("replaced", -R.AGAIN_EVERY_S) >= R.AGAIN_EVERY_S:
                again = True
                x.update(again=x["games"] + L.PLACEMENT, replaced=at)
        if committed:
            self._add(x.setdefault("committed", fresh()), me, other, i, version, again, weight, alone=True)
        return self._add(x, me, other, i, version, again, weight)

    async def add_proven(self, bot_id, game_id, opponent, result):
        """A settled game that the bot played from home with proofs (server/proof_games.py). opponent: ours, by its variant ("greedy"); result: "win", "draw" or
        "loss". Counts for the bot's rating as its practice games do, once for each game_id. Only for games that began while its rated games were on (the caller
        keeps that): turning them off, or off and on, doesn't undo one. Whether it counts, or did already."""
        i, other = {"win": 0, "draw": 1, "loss": 2}[result], L.OURS + opponent
        if other not in self.anchors():
            raise ValueError(f"no bot of ours called {opponent}")
        async with self.lock:
            if not (self.rating_on and self.bot(bot_id)):
                return False
            r = self.row(bot_id)
            if game_id not in r.get("proven", []):
                before = self._now(r)
                await self._count_rated(bot_id, other, i, False, committed=True)
                if not r["changes"]:
                    self._version(r, r["said"], int(self.clock()))
                L.line(r, other, i, before, self._now(r), self._how(bot_id), int(self.clock()))
                version_notes.count_rated(r, i != 1)
                self._tally(r, i, int(self.clock()), r["changes"][-1], opponent=other)
                r["proven"] = [*r.get("proven", []), game_id][-1000:]
                await self._save()
            return True

    @staticmethod
    def _now(r):
        """[rating, ±] as shown, or None."""
        x = r.get("rated")
        return list(L.shown(x)) if x and x["games"] >= L.PLACEMENT else None

    def _how(self, who):
        b = self.bot(who)
        return "open" if b and b.get("module") else "proven" if b and self.badge(b) else None

    def badge(self, b):
        """{"proven", "asked"}: its random turns, once they make it a verified bot; or None."""
        f = getattr(self.api, "proven", None)
        return f(b["id"]) if f else None

    def _add(self, x, me, other, i, version, again, weight, alone=False):
        """A game to a rating's. One against an author's bot is in the file's "results", once for the two (_count_game()); alone: in this rating's own."""
        results = {(a, b): n for a, b, n in [*x["results"], *([] if alone else self.doc["results"])]}
        away = self.clock() - x["last"] if x.get("last") else 0
        node = L.stretch(me, x, results, version=version or away > self._league_config()["inactive_days"] * 86400, count=weight)
        if x["stretches"][-1]["games"] <= 1 and len(x["stretches"]) > 1:
            x["stretches"][-1]["spread"] = max(x["stretches"][-1]["spread"], N.spread(away / 86400), R.AGAIN_SPREAD if again else 0)
        if alone or L.ours(other):
            results[node, other] = [n + weight * (k == i) for k, n in enumerate(results.get((node, other), (0, 0, 0)))]
        x["results"] = [[a, b, n] for (a, b), n in results.items() if alone or L.ours(b)]
        if not alone:
            self.doc["results"] = [[a, b, n] for (a, b), n in results.items() if not L.ours(b)]
        x["games"] += 1
        x["last"] = int(self.clock())
        x["times"] = [*x.get("times", []), x["last"]][-KEPT_TIMES:]
        return node

    # leagues ---------------------------------------------------------------
    def facts(self, b, x):
        """What this bot has done for a league (league_needs.py)."""
        ended = x.get("ended") or [None, None]
        return N.facts(run=bool(b.get("module")), committed=self.committed(b), proven=bool(self.badge(b)), games=x["games"], last=ended[1], updates=x.get("updates", ()), **({} if b.get("module") else {"ours": self._against_ours(x)}))

    @staticmethod
    def _against_ours(x):
        """How many rated games it won or lost against bots we run."""
        return sum(sum(n) for _, _, n in x["results"])

    def committed(self, b):
        """Whether its commitment is in force now, and was for its placement games."""
        r = self.doc["bots"].get(b["id"]) or {}
        return bool((self.plays_as(b) or {}).get("commitment")) and ((r.get("rated") or {}).get("committed") or {}).get("games", 0) >= L.PLACEMENT

    def badges(self, b, rated=True):
        """Of an author's bot (badges.py). rated: whether the viewer may see what is its rated games'."""
        if b.get("module"):     # from a release of a public repository on GitHub
            here = bool(self.mods.playing(b["name"], b.get("account")))
            return badges.of(hosted=here, committed=here and rated and self.modules_on and self.committed(b), open=here, web=here)
        proofs = rated and bool(self.badge(b))
        return badges.of(proofs=proofs, committed=rated and self.committed(b), open=self.bots.on_github(b), web=proofs)

    def owed(self, x, ahead=0):
        """league_needs.owed() of a rating here."""
        cfg = self._league_config()
        return N.owed(x, x.get("times", ()), self.clock(), ahead, cfg["active_games"], cfg["inactive_days"])

    def _league_config(self):
        return getattr(getattr(self.api, "league", None), "config", None) or LG.CONFIG

    @staticmethod
    def _for(x, name, f):
        """The rating that counts for a league."""
        return x["committed"] if (N.TABLE.get(name) or {}).get("check") == "commitment" and "verified" not in f["checks"] else x

    def _place(self, b, x, played=False):
        """Its league. Up as in the league, when its rating is over the line by its ±, after a game; down when it no longer qualifies; anew in a new season, and once the
        placement games of an update are over. None while it's inactive, and until it has played BACK games again."""
        league, keys = getattr(self.api, "league", None), ("league", "season", "played", "away", "was", "ended", "begin")
        before = [x.get(k) for k in keys]
        if not (league and league.public_on and league.doc["season"]) or x["games"] < L.PLACEMENT:
            x["league"] = None
        else:
            season = league.doc["season"]
            if x.get("season") != season:
                x.update(ended=[x.get("season"), x.get("league") if x.get("played", 0) >= L.ACTIVE else None], season=season, played=0, updates=[], league=None)
            x["played"] = x.get("played", 0) + played
            f = self.facts(b, x)
            can = [y for y in league.doc["leagues"] if N.may(y["name"], f)]
            over = lambda y, off=0.0: y["line"] is None or (z := self._for(x, y["name"], f))["r"] - off * z["rd"] >= y["line"]
            if x.get("away") is None and x.get("league") and self.owed(x):
                x.update(away=0, was=x["league"], league=None)
            elif x.get("away") is not None:
                x["away"] += played
                if x["away"] >= N.BACK:       # its old league, if its rating still fits, or the one that it does
                    old = next((y for y in can if y["name"] == x.get("was") and over(y, -L.CAREFUL)), None)
                    x.update(league=(old or next(y for y in can if over(y)))["name"], away=None, was=None, begin=x["times"][-N.BACK])
            else:
                at = next((i for i, y in enumerate(can) if y["name"] == x.get("league")), None)
                if played and x.get("again") and x["games"] >= x["again"]:
                    x["again"], at = None, None
                if at is None:      # new to the season or the leagues, or it no longer qualifies for its own
                    x["league"] = next(y for y in can if over(y, 0 if before[0] or x["ended"][0] else L.CAREFUL))["name"]
                elif played and not x.get("again"):
                    x["league"] = next((y["name"] for y in can[:at] if L.clearly(self._for(x, y["name"], f), y["line"]) > 0), x["league"])
        self.dirty |= before != [x.get(k) for k in keys]

    def _needs(self, b, x):
        """{"league", "steps"}: the next league that the bot's rating reaches, and what it still has to do for it; or None."""
        league = getattr(self.api, "league", None)
        return N.next_step(league.doc["leagues"], x["league"], x["r"], self.facts(b, x)) if x.get("league") and league else None

    def _look(self):
        """Notes which rated bots are there to play (league_needs.seen)."""
        for b in list(self.bots.bots.values()):
            x = (self.doc["bots"].get(b["id"]) or {}).get("rated")
            if x and not b.get("deleted") and N.seen(x, self.asked(b) and self.joined(b) and self.state(b) == "up" and not self._room(b), self.clock()):
                self.dirty = True

    async def start_over(self):
        """Ends the trial of the ratings: no bot has one, and no game so far counts for one. The games themselves stay."""
        async with self.lock:
            self.doc.update(results=[], pairs={})
            for r in self.doc["bots"].values():
                r.pop("rated", None)
                r["history"] = []
                for c in r["changes"]:
                    c.update({k: None for k in ("start", "end") if k in c})
            await self._save()

    def placed(self):
        """For the end of a season (league_rules.season_over): {bot: (rating, its checks)} of those here that take a place."""
        out = {}
        for b in self.bots.bots.values():
            x = (self.doc["bots"].get(b["id"]) or {}).get("rated")
            if x and x.get("league") and x.get("played", 0) >= L.ACTIVE and not self.rating_trial and self.rated(b) and self.joined(b):
                out["own:" + b["id"]] = (x["r"], {**self.facts(b, x), "last": x["league"], "updates": []})       # as the next season begins
        return out

    def _rows(self, b, them):
        if not self.rated(b):
            return super()._rows(b, them)
        r, now = self.row(b["id"]), self.anchors()
        x = r.get("rated") or {"r": statistics.median(v for v, _ in now.values()), "rd": L.START_RD, "games": 0}
        return {b["id"]: {**r, **{k: x[k] for k in ("r", "rd", "games")}}, **{w: {**self.fresh(w), "r": now[w][0], "rd": now[w][1]} if L.ours(w) else {**self.row(w), **{k: self.row(w)["rated"][k] for k in ("r", "rd", "games")}} for w in them}}

    def _choose(self, b, rows, them):
        """A bot that plays for a rating: the nearest of those free() gives, but never the one of its last pair while another can play, however far. Until it has its rating
        it also meets Greedy only once, unless there's nobody else, and after a pair it won whole it meets the strongest. Later, for as long as the leagues ask it for
        games against ours, it has one of ours after each author's bot."""
        if not self.rated(b) or not them:
            return L.choose(b["id"], rows, them, self.clock(), self.rng)
        me = rows[b["id"]]
        last = max(me["met"], key=lambda m: m[1], default=[None])[0]
        there = [w for w in them if w != last] or them
        if self._placing(b):
            if any(w == L.ANCHOR for w, _ in me["met"]):
                there = [w for w in there if w != L.ANCHOR] or there
            if [n for _, w, n in (me.get("rated") or {}).get("results", []) if w == last][-1:] == [[2, 0, 0]] or last and not L.ours(last) and self._swept(b["id"], last):
                return max(there, key=lambda w: rows[w]["r"])
        elif last and not L.ours(last) and self._against_ours(me["rated"]) < N.OURS:
            there = [w for w in there if L.ours(w)] or there
        return min(there, key=lambda w: (abs(rows[w]["r"] - me["r"]), self.rng.random()))

    def _dropped(self, rec):
        if rec["ladder"].get("rated"):      # it meets the same one next
            two = rec["ladder"]["who"]
            if not any(map(L.ours, two)) and any(s["state"] == "done" or s.get("gone") for s in rec["slots"]):
                return      # two authors' bots that have played a game of it have met
            for me, other in (two, two[::-1]):
                if not L.ours(me):
                    self.row(me)["met"] = [m for m in self.row(me)["met"] if list(m) != [other, rec["created"]]]

    def _swept(self, who, last):
        """Whether it won every game against this author's bot, a whole pair at least."""
        won = lost = 0
        for a, b, n in self.doc["results"]:
            if {bot_of(a), bot_of(b)} == {who, last}:
                w, _, l = n if bot_of(a) == who else n[::-1]
                won, lost = won + w, lost + l
        return won > 1 and not lost

    @staticmethod
    def _shown(rating, pm, games, placement=None):
        """provisional: a rating that isn't settled yet, whoever's it is."""
        return {"rating": rating, "pm": pm, "games": games, "placement": placement, "provisional": rating is not None and pm > 2 * L.SETTLED_RD}

    def rating(self, b):
        """What to show of a bot's rating here, or None. placement: [games so far, games until it shows]."""
        x = (self.doc["bots"].get(b["id"]) or {}).get("rated")
        if not self.rating_on or not (x or self.asked(b)) or self.verified(b):
            return None
        games = x["games"] if x else 0
        if games < L.PLACEMENT:
            return self._shown(None, None, games, [games, L.PLACEMENT])
        off = x.get("away") is not None or bool(self.owed(x))
        here = not off and self.asked(b)        # a bot that isn't playing has no league
        return {**self._shown(*L.shown(self._aged(x) if off else x), games), "league": x.get("league") if here else None, "needs": self._needs(b, x) if here else None, "inactive": off,
                **({"back": N.BACK - (x.get("away") or 0)} if off and (x.get("was") or x.get("league")) else {})}

    def _aged(self, x):
        """The rating of a bot that is away: its ± grows."""
        return {**x, "rd": min(L.START_RD, math.hypot(x["rd"], N.spread((self.clock() - (x.get("last") or x["since"])) / 86400)))}

    def shows(self, b, uid=None, operator=False):
        """Whether this viewer may see the bot's rating, and in a trial its page because of it."""
        return self.rating_on and (not self.rating_trial or operator or self.rates(uid) and str(b.get("account")) == str(uid))

    def lists(self, uid=None, operator=False):
        """Whether this viewer may see the list of ratings."""
        return self.rating_on and bool(self.public_on and not self.rating_trial or operator or self.rates(uid))

    def entry(self, variant):
        """One of ours as the operator entered it in the league, while the games it plays there make its rating; or None."""
        league = getattr(self.api, "league", None)
        return next((e for e in league.config["entrants"] if e.get("house") and e["id"] == LEAGUE_ID.get(variant, variant)), None) if league and league.counts else None

    def house_badges(self, variant):
        h, e = P.HOUSE_BOTS.get(variant, {}), self.entry(variant)
        return badges.of(**{b: True for b in {*badges.house(h), *(badges.entrant(e) if e else ())}})

    def repo(self, b):
        """{"repo": a link} to an author's bot's public repository on GitHub, or {}."""
        if b.get("module"):
            return badges.repo((self.mods.playing(b["name"], b.get("account")) or {}).get("repo"))
        return badges.repo(b["source"]) if self.bots.on_github(b) else {}

    def authors(self, league):
        """{the id in the league of a bot that its author entered: its record}"""
        return {i: self.bots.bots[league.signup.doc["bots"][i]["bot"]] for i in league.signup.outside()} if league.signup else {}

    def ratings(self, uid=None, operator=False):
        """Everyone with a rating, or on the way to one, by rating. kind: "own" (not verified), "open" or "sealed"; to split the list, filter by it."""
        league, out = getattr(self.api, "league", None), []
        for b in self.bots.bots.values():
            if (self.joined(b) and self.asked(b) or self.idle(b)) and self.shows(b, uid, operator) and (self.seen(b) or self.rating_trial) and (x := self.rating(b)):
                out.append({"kind": "own", "badges": self.badges(b), **self.repo(b), "name": self.name(b["id"]), "author": b.get("owner"), "page": f"/bots/{self.name(b['id'])}", "league": x.pop("league", None), "version": version_notes.fit((self.plays_as(b) or {}).get("label")), **({"submitted": True} if b.get("module") else {}), **{k: v for k, v in x.items() if k not in ("needs", "back")}, **({"proven": p} if (p := self.badge(b)) else {})})
        if league and league.public_on:
            out += [{**{k: x[k] for k in ("kind", "badges", "repo", "name", "league", "version") if k in x}, "author": wrote(x["id"]) or x["author"], "entry": x["id"], "page": f"/bots/{x['id']}" if x.get("page", True) else None, "off": x["off"], **self._shown(x["rating"], x["pm"], x["games"], x["placement"]), "inactive": x["inactive"]} for x in league.public()["rows"]]
        else:
            now = self.anchors()
            played = lambda w, v: next((r["games"] for k in (w, LEAGUE_ID.get(v, v)) if league and (r := league.doc["bots"].get(k))), None)      # in the league, before it opens
            out += [{"kind": "sealed" if w.removeprefix(L.OURS) in {*LEAGUE_ID, *P.HOME_BOTS} else "open", "badges": self.house_badges(w.removeprefix(L.OURS)), **badges.repo(P.HOUSE_BOTS.get(w.removeprefix(L.OURS), {}).get("link")), "name": self.name(w), "author": wrote(w.removeprefix(L.OURS)), "page": "/bots/" + self.name(w).lower().replace(" ", "-"), "league": None, "version": None, **({"off": True} if self.on_break(w) else {}), **(self._shown(round(now[w][0]), round(2 * now[w][1]), n) if w in now else self._shown(None, None, n or 0, [n or 0, L.PLACEMENT]))}
                    for w in self.ours() for n in (played(w, w.removeprefix(L.OURS)),)]
            if league and league.games_on:      # entered by their authors, or let in by the operator: they are placed in the league, and have no place until it opens
                there, ours = league.entrants(), {LEAGUE_ID.get(v := w.removeprefix(L.OURS), v) for w in self.ours()}
                records = self.authors(league)
                for x in (league._line(w, there[w]) for w in league.listed() if w in there and there[w]["id"] not in ours):
                    b = records.get(x["id"])
                    if row := b and next((r for r in out if r["kind"] == "own" and r["name"] == self.name(b["id"])), None):        # still has its rating from home: one row
                        row["entry"] = x["id"]
                        continue
                    out.append({**{k: x[k] for k in ("kind", "badges", "repo", "name", "author", "version", "off") if k in x}, "entry": x["id"], "page": f"/bots/{self.name(b['id'])}" if b else f"/bots/{x['id']}" if league.signup.let_in(x["id"]) is not None else None, "league": None, **self._shown(x["rating"], x["pm"], x["games"], x["placement"])})
        return {"placement": L.PLACEMENT, "rows": sorted(out, key=lambda x: (x["rating"] is None, -(x["rating"] or 0), x["name"]))}

    def free(self, b):
        ours = [w for w in self.ours() if w.removeprefix(L.OURS) in P.CLOUD_BOTS + P.CLOUD_RATED and not self.on_break(w)]
        return self._authors(b) + ([] if self._spread(b) else ours)

    def on_break(self, who):
        """Whether this one of ours takes a break: its entrant in the league is "off". It is drawn for no new pair, here or there. It stays in "ours", so that
        games against it keep counting in the ratings (anchors())."""
        return bool((self.entry(who.removeprefix(L.OURS)) or {}).get("off"))

    def _last(self, who):
        """Whom it met last, or None."""
        return max((self.doc["bots"].get(who) or {}).get("met", []), key=lambda m: m[1], default=[None])[0]

    def _authors(self, b):
        """The other accounts' bots that could play this one for a rating now: each has one already, and neither meets the same opponent again. Not bots that run
        here: our sandbox plays one bot in a game (ask_module())."""
        if not self.config.get("authors") or b.get("module") or not self.rated(b) or self._rests(b):
            return []
        last, could = self._last(b["id"]), super().ready
        return [x["id"] for x in list(self.bots.bots.values()) if x["id"] not in (b["id"], last) and not x.get("module") and not self.same_owner(b, x) and self.rated(x) and not self._placing(x)
                and self._last(x["id"]) != b["id"] and not self.proving(x["id"]) and not self._rests(x) and self._day_lasts(x) and could(x)]

    def _later(self, b):
        """Whether its next pair is for later: one against ours is (_spread()), and there's no author's bot to meet."""
        return self._spread(b) and not self._authors(b)

    def _record(self, *a, **more):
        picks = bool(co_pick.choices(a[2]))
        rec = super()._record(*a, practice=True, **({"rated": True} if all(self.rated(self.bot(w)) for w in a[0] if not L.ours(w)) else {}), **({"picks": True} if picks else {}), **more)
        rec["by"]["login"] = "practice"
        if picks and not self.pt.session_bots(rec):      # nobody here takes part in the CO step
            first, second = rec["slots"]
            first["cos"] = [self.pt.own_pick(rec, first, i)[0] for i in range(2)]
            second["cos"] = list(first["cos"])
        return rec

    def order_of(self, name):
        """The order in which a bot that can't be asked takes COs: its owner's (api_bots.py, "cos"), or without a name ours ("prefer"). Never shown to others."""
        return next((b.get("cos") or [] for b in self.bots.bots.values() if b["name"] == name and not b.get("deleted")), []) if name else self.config["prefer"]

    def _cos(self, two, rules):
        """With "picks" on, a rated pair is for a tier, drawn here: in the first game each bot picks a CO from that tier or a weaker one (co_pick.py), and the two aren't told of each
        other's before the game. The second is the mirror: the seats keep their COs and the bots swap. So only COs that both play are on offer; with none of those, the COs are fixed, as before."""
        if self.config["picks"] and self.pt.tiers and all(self.rated(self.bot(w)) for w in two if not L.ours(w)):
            names = [self.bot(w)["name"] for w in two if not L.ours(w)]
            if open_ := [t for t in co_pick.RATED if self.pt.offer_of(co_pick.choice(t), rules, names)]:
                return [co_pick.choice(self.rng.choice(open_))] * 2
        return super()._cos(two, rules)

    async def _turn(self):
        if self.pt.opened.is_set():
            self._look()
            await self._moved()
        return self.pt.opened.is_set()      # no seasons

    async def _make_way(self):
        """Stops the unranked sets that keep a playtest somebody asked for waiting: they hold its bot's places, or Cloud Run's. A rated game that has begun is played to its end."""
        pt = self.pt
        asked = [r for r in pt.recs.values() if r["status"] in ("queued", "running") and not P.background(r) and any(s["state"] == "pending" for s in r["slots"])]
        if not asked:
            return False
        short = {b for r in asked for o in P.outside_of(r) if not pt._outside_free(o) for b in self.bots.housemates(o)}
        full = pt.cloud.in_flight() >= P.CLOUD_MAX and any(pt.cloud.plays(r) for r in asked)
        for pid in list(self.doc["sets"]):
            rec = pt.recs.get(pid)
            if rec and not rec["ladder"].get("rated") and any(s["state"] == "claimed" for s in rec["slots"]) and (full or short & set(P.outside_of(rec))):
                await pt.cancel(pid)
                self.log(f"practice: {pid} stopped: a requested playtest needs its place")
        return full

    def _rated_slots(self, b):
        return [s for r in self.pt.recs.values() if (x := r.get("ladder") or {}).get("practice") and x.get("rated") and b["id"] in x["who"] for s in r["slots"]]

    def finishing(self, name):
        """Whether this bot is playing a rated game now."""
        b = self.bots.named(name)
        return bool(b) and any(s["state"] == "claimed" for s in self._rated_slots(b))

    def _could(self, b):
        """Whether a rated game of this bot could be next, but for the playtests people ask of it."""
        slots = self._rated_slots(b)
        if not (self.on and self.rating_on and self.config["on"] and self.joined(b) and self.rated(b) and self.state(b) == "up" and not self._room(b) and self.pt.cloud.ladder_room()) or any(s["state"] == "claimed" for s in slots) or self.proving(b["id"]):
            return False
        return any(s["state"] == "pending" for s in slots) or self.today(b["id"]) + 2 <= self.config["per_day"] and not self._crowded(b) and self._day_lasts(b) and not self._later(b)

    def _wait(self):
        """Since when the next rated game of each bot has been waiting."""
        now = self.clock()
        self.since = {b["id"]: self.since.get(b["id"], now) for b in self.bots.bots.values() if self._could(b)}

    def due(self, b):
        return self.clock() - self.since.get(b["id"], self.clock()) >= TURN_S and self._could(b)

    def first(self, names):
        """Whose rated game goes before a playtest that somebody asked of these bots, or None: one of theirs or of their accounts' that is due and there to be
        played, when its account has one place left at most."""
        for name in names:
            mates = self.bots.housemates(name)
            b = next((b for b in map(self.bots.named, sorted(mates)) if b and self.due(b) and any(s["state"] == "pending" for s in self._rated_slots(b))), None)
            if b and self.reg.get(name)["caps"]["at_once"] - sum(1 for r in self.pt.recs.values() if mates & P.outside_of(r) for s in r["slots"] if s["state"] == "claimed") <= 1:
                return b["name"]
        return None

    async def _start(self):
        self._wait()
        if await self._make_way() or self.pt.cloud.in_flight() + 2 > P.CLOUD_MAX:
            return
        await super()._start()

    def ready(self, b, games=2):
        """As on the ladder, or its turn has come (due()), and the day's money lasts. A bot on its way to a rating doesn't wait for that, only for the month's."""
        there = super().ready(b, games) or self.due(b) and not any(b["id"] in (x["a"], x["b"]) for x in self.doc["sets"].values())
        return there and not self._later(b) and not (self.rated(b) and self.proving(b["id"])) and not self._room(b) and not self._crowded(b) and self._day_lasts(b)

    def _gap(self, b):
        """Seconds between the starts of its pairs: what is left of its games today, over the time it is likely to be there still. That is as long as on its last days (league_needs.seen()),
        or the rest of the day (UTC) for one that we don't know yet or that is always there. A quarter is left over, for the turns it waits."""
        now = self.clock()
        days, left = ((self.doc["bots"].get(b["id"]) or {}).get("rated") or {}).get("days", {}), 86400 - now % 86400
        before = [86400 * d[0] / max(d[1], 43200) for n in range(1, 4) if (d := days.get(N.day_of(now - n * 86400))) and d[0] >= 1800]
        if before:
            left = min(left, max(3600, statistics.mean(before) - days.get(N.day_of(now), [0])[0]))
        return 0.75 * left / max(1, (self.config["per_day"] - self.today(b["id"])) // 2)

    def _met(self, who, ours=False):
        """When its last pair began, or the last against ours."""
        return max((at for o, at in (self.doc["bots"].get(who) or {}).get("met", []) if L.ours(o) or not ours), default=0)

    def _rests(self, b):
        """Whether its next pair, against anyone, is for later (_gap()), while the league's games go around the clock ("always"). A bot on its way to a rating doesn't wait, nor does one that runs here:
        money paces that."""
        league = getattr(self.api, "league", None)
        return bool(not b.get("module") and not self._placing(b) and league and league.config.get("always")) and self.clock() - self._met(b["id"]) < self._gap(b)

    def _spread(self, b):
        """Whether this bot's next pair against ours is for later, while the league's games go around the clock ("always"): bots on their authors' computers begin HOME_PAIRS_H of those
        an hour in all, and each has its own spread over the day (_rests()). Two authors' bots don't wait for the first, nor does one that is there too briefly for it. A bot on its way to
        a rating waits for neither, and nobody waits for its games."""
        league = getattr(self.api, "league", None)
        if b.get("module") or self._placing(b) or not (league and league.config.get("always")):
            return False
        recent = sum(self.clock() - self._met(x["id"], ours=True) < 3600 for x in self.bots.bots.values() if not x.get("module") and not self._placing(x))
        return self._rests(b) or recent >= HOME_PAIRS_H and self._gap(b) >= 3600

    def _day_lasts(self, b):
        """Whether the day's money lasts for this bot. One on its way to a rating doesn't wait for it, only for the month's."""
        return self._placing(b) or self._paced(b, self.clock())

    def _placing(self, b):
        """Whether the bot is to have a rating and doesn't yet."""
        return self.rated(b) and ((self.doc["bots"].get(b["id"]) or {}).get("rated") or {"games": 0})["games"] < L.PLACEMENT

    def waits(self, b):
        """Why this bot has no game now, for its owner: {"why": "offline" | "day" (its own games today) | "budget" | "share" (its account's part of the sandbox's money) | "closed" (the sandbox is turned off) | "maps" (all are too big for it) | "line" (others' games), "from": when the next can start, or null};
        None when it plays, is turned off, or is about to play."""
        now, t = self.clock(), time.gmtime(self.clock())
        if not self.joined(b) or not self.config["on"] or self.rated(b) and self.proving(b["id"]) or any(b["id"] in (x["a"], x["b"]) for x in self.doc["sets"].values()):
            return None
        midnight, days = lambda n: calendar.timegm((t.tm_year, t.tm_mon, t.tm_mday + n, 0, 0, 0)), calendar.monthrange(t.tm_year, t.tm_mon)[1]
        if b.get("module") and not self.mods.on:
            return {"why": "closed", "from": None}
        if full := self._room(b):
            return {"why": "share" if full == "share" else "budget", "from": midnight(days - t.tm_mday + 1)}
        if self.state(b) != "up":
            return {"why": "offline", "from": None}
        if self.no_map(b):
            return {"why": "maps", "from": None}
        if self.today(b["id"]) + 2 > self.config["per_day"]:
            return {"why": "day", "from": midnight(1)}
        cloud = self.pt.cloud
        if not cloud.ladder_room() and not cloud.in_flight():
            return {"why": "budget", "from": midnight(days - t.tm_mday + 1)}
        if not self._day_lasts(b):
            return {"why": "budget", "from": midnight(next((n for n in range(1, days - t.tm_mday + 1) if self._paced(b, now + n * 86400)), days - t.tm_mday + 1))}
        return {"why": "line", "from": None} if not self.ready(b) or len(self.doc["sets"]) >= self.config["sets"] or cloud.in_flight() + 2 > P.CLOUD_MAX else None

    async def _rate(self, rec, s):
        """Counts one game for each author's bot in it, as the version that it played it as. Ours have no record here."""
        now, who, stats = int(self.clock()), self.seats(rec, s["n"]), s.get("stats") or {}
        theirs, said, left = [w for w in who if not L.ours(w)], s.get("versions") or {}, s["state"] != "done"
        rated = self.rating_on and bool(rec["ladder"].get("rated"))
        gone = (s["gone"] if s.get("gone") in theirs else theirs[0]) if left else None
        winner = (2 - who.index(gone) if rated else None) if left else int(stats.get("winner") or 0) or None
        notes, sides = {}, []
        for me in theirs:
            i, r = who.index(me), self.row(me)
            new = self._version(r, said.get(me), now)
            v = self._current(r)
            had = {w: list(n) for w, n in v.get("against", {}).items()}
            end = 1 if winner is None else 0 if winner == i + 1 else 2
            kind = 3 if left and not rated else end
            v.setdefault("against", {}).setdefault(who[1 - i], [0, 0, 0, 0])[kind] += 1
            v["games"] += 1
            others = [c["commitment"]["value"] for c in r["changes"][:-1] if c.get("commitment")]
            c = (r["changes"][-1].get("commitment") or {}).get("value")
            notes[me] = {"before": self._now(r), "kind": kind, "had": had}
            sides.append((me, who[1 - i], end, new, bool(c), bool(new and c and others and others[-1] != c)))
        if rated:
            await self._count_game(sides, rec["created"])
        for me, x in notes.items():
            x["after"] = self._now(self.row(me))
        change, how = lambda x: [x["before"][0], x["after"][0]] if x and x["before"] and x["after"] else None, str(stats.get("reason") or "")
        game = {"id": rec["id"], "n": s["n"], "map": rec["map"]["name"], **({"tier": co_pick.tier_of(rec["cos"][0])} if rec["ladder"].get("picks") else {}), "at": now, "day": stats.get("day") or s.get("live_day"), "winner": winner, "left": left,
                **({"gone": gone} if left else {}), "how": "day limit" if how.lower().startswith("day limit") else how or None, **({"rated": [change(notes.get(w)) for w in who]} if rated else {}),
                "seats": [{"who": w, "co": (s.get("cos") or rec["cos"])[k], "version": (said.get(w) or {}).get("label")} for k, w in enumerate(who)]}
        for me, x in notes.items():
            r = self.row(me)
            self._tally_game(r, rec, s, me, x["kind"], now)
            r["games"] += 1
            L.line(r, who[1 - who.index(me)], x["kind"], x["before"], x["after"], self._how(me), now, had=x["had"])
            version_notes.count_rated(r, rated and winner is not None)
            r["recent"] = [game, *r["recent"]][:L.KEPT_RECENT]
        self.log(f"practice: {rec['id']} game {s['n']}: {[self.name(w) for w in who]}, " + (f"{self.name(gone)} left" if left else f"winner {winner}"))

    # the record (server/tally.py) -------------------------------------------
    @staticmethod
    def _tally(r, i, at, said, **game):
        tally.add(r, i, at, (said or {}).get("label"), ((said or {}).get("commitment") or {}).get("value"), **game)

    def _tally_game(self, r, rec, s, me, i, at):
        """One game of a set. i: as L.line()'s."""
        who = self.seats(rec, s["n"])
        n = who.index(me)
        self._tally(r, i, at, (s.get("versions") or {}).get(me), opponent=who[1 - n], seat=n + 1, map=rec["map"]["name"], co=(s.get("cos") or rec["cos"])[n], day=(s.get("stats") or {}).get("day"), lost="left" if s["state"] != "done" and i != 0 else None)

    async def _settle(self):
        new = {who: r for who, r in self.doc["bots"].items() if r["games"] and "tally" not in r}
        if new:     # they played before records were kept: once, from the stored sets
            await asyncio.get_running_loop().run_in_executor(None, self._recount, new)
            self.dirty = True
        await super()._settle()

    def _recount(self, new):
        """Blocking."""
        for r in new.values():
            r["tally"] = {"versions": {}, "older": tally.one(), "since": None}
        for pid in [k for k, x in list(self.pt.index.items()) if x["by"] == "practice" and x["twitch_id"] == "operator"]:
            try:
                rec = self.pt.recs.get(pid) or json.loads(self.pt.store.read(f"playtest/p/{pid}.json"))
                me = next((w for w in rec["ladder"]["who"] if w in new), None)
                counted = self.doc["sets"].get(pid, {}).get("counted")
                for s in rec["slots"] if me else ():
                    left, rated = s["state"] != "done", rec["ladder"].get("rated")
                    if left and not s.get("gone") or counted is not None and s["n"] not in counted:
                        continue
                    winner = int((s.get("stats") or {}).get("winner") or 0)
                    i = (2 if rated else 3) if left else 1 if not winner else 0 if self.seats(rec, s["n"])[winner - 1] == me else 2
                    self._tally_game(new[me], rec, s, me, i, int(s.get("at") or rec["created"]))
            except Exception as e:      # one that can't be read isn't in the record
                self.log(f"practice: {pid}: {type(e).__name__}: {str(e)[:80]}")

    def page(self, name, uid=None, operator=False):
        """One bot's results (server/profiles.py makes its page), or None. Its versions' labels and notes are what anyone may read (version_notes.fit())."""
        return version_notes.all_fit(self._page(name, uid, operator))

    def _page(self, name, uid, operator):
        b = self.bots.named(name)
        show = bool(b) and self.shows(b, uid, operator)
        # A hidden bot's results are for its owner and the operator, on its own page alone: nothing else asks for them this way.
        own = bool(b) and (operator or bool(uid) and str(b.get("account")) == str(uid))
        if not b or not (self.seen({**b, "hidden": False} if own else b) or show and self.rating_trial and self.asked(b) and self.joined(b)):
            return None
        r = self.doc["bots"].get(b["id"]) or self.fresh(b["id"])
        said, versions = self.plays_as(b), list(r["versions"])
        if said and not any(L.same(v, said) for v in versions):
            versions.append({**said, "games": 0})
        silent = b.get("account") in (self.bots.doc.get("unwritten") or {})
        noted = lambda v: version_notes.shown(b, version_notes.key(v), v.get("note"), silent)
        order = {w: i for i, w in enumerate(self.ours()[::-1])}
        results = lambda v: [{"name": self.name(w), **dict(zip(("won", "drawn", "lost", "unfinished"), x))} for w, x in sorted((v.get("against") or {}).items(), key=lambda x: order.get(x[0], 99))]
        # The one it plays as now, or last played as, comes first.
        now = said or (r["changes"][-1] if r["changes"] else None)
        return {"name": self.name(b["id"]), "author": b.get("owner"), "source": b.get("source"), "on": self.joined(b), "state": self.state(b), "games": r["games"], **({"rating": x, **({"proven": p} if (p := self.badge(b)) else {})} if show and (x := self.rating(b)) else {}),
                "versions": [{**{k: v[k] for k in ("label", "at", "games")}, "note": noted(v), **({"commitment": v["commitment"]} if show and v.get("commitment") else {}), "against": results(v)} for v in sorted(versions, key=lambda v: (not L.same(v, now), -v["at"]))],
                "log": [{**x, "note": noted(x), **({} if show else {"start": None, "end": None, "commitment": None})} for x in L.lines(r, self.name)],
                "recent": [{**{k: g[k] for k in ("id", "n", "map", "at", "day", "winner", "left")}, "seats": [{"name": self.name(x["who"]), "co": x["co"], "version": x["version"], "ours": L.ours(x["who"])} for x in g["seats"]]} for g in r["recent"]]}

    def _author(self, b):
        """What only its author is told: {"updates": what its league's limit leaves, "warn": [games it is short of, days]}."""
        x = (self.doc["bots"].get(b["id"]) or {}).get("rated") or {}
        if not x.get("league"):
            return {}
        n = self.owed(x, N.WARN)
        return {"updates": N.allowance(x["league"], x.get("updates", ()), self.clock()), "warn": [n, N.WARN] if n else None}

    def limits(self):
        d = super().limits()
        return d and {**d, "authors": bool(self.config.get("authors") and self.rating_on)}

    def mine(self, b):
        """For its owner's /bots."""
        if not self.public_on or not self.takes(b):
            return None
        r, said = self.doc["bots"].get(b["id"]) or {}, self.plays_as(b) or {}
        return {**({"rated": self.asked(b), "rating": self.rating(b), **self._author(b), "verified": self.verified(b), "commitment": said.get("commitment"), "hidden_ok": self.rating_trial, "proofs": bool(self.badge(b))} if self.rates(b.get("account")) else {}),
                "on": bool((b.get("practice") or {}).get("on")), "today": self.today(b["id"]), "waits": self.waits(b), "games": r.get("games", 0), "version": said.get("label")}


def routes(app, practice, worker_token=None, session=lambda r: None):
    def answer(doc, status=200):
        return web.json_response(doc, status=status, headers={"Cache-Control": "no-store"})

    def operator(r):
        return bool(worker_token) and hmac.compare_digest(r.headers.get("Authorization", "").encode(), f"Bearer {worker_token}".encode())

    async def one(r):
        d = None
        if practice.public_on or practice.on and operator(r):
            await practice.bots.all()
            await practice.reread()
            d = practice.page(r.match_info["name"], (session(r) or {}).get("id"), operator(r))
        return answer(d) if d else answer({"error": "no such bot"}, 404)

    async def ratings(r):
        uid = (session(r) or {}).get("id")
        if not practice.lists(uid, operator(r)):
            return answer({"error": "not open"}, 404)
        await practice.bots.all()
        await practice.reread()
        return answer(practice.ratings(uid, operator(r)))

    async def admin(r):
        if not operator(r):
            return answer({"error": "unauthorized"}, 401)
        if r.method == "POST":
            if not practice.on:
                return answer({"error": "PRACTICE isn't set"}, 409)
            try:
                body = await r.json()
                if body == {"start_over": True}:
                    if not practice.rating_trial:
                        raise ValueError("ratings are open: nobody's is taken away")
                    await practice.start_over()
                    body = {}
                if not isinstance(body, dict) or set(body) - {*KEYS, "authors", "picks", "prefer", "pictures"}:
                    raise ValueError("a JSON object of: " + ", ".join((*KEYS, "authors", "picks", "prefer", "pictures")))
                new, authors, picks, prefer = body.pop("pictures", {}), body.pop("authors", practice.config["authors"]), body.pop("picks", practice.config["picks"]), body.pop("prefer", practice.config["prefer"])
                if not isinstance(picks, bool):
                    raise ValueError("picks: true or false")
                if not isinstance(authors, bool):
                    raise ValueError("authors: true or false")
                if not isinstance(prefer, list) or not all(c in practice.pt.cos for c in prefer) or len(set(prefer)) != len(prefer):
                    raise ValueError("prefer: different CO names from the playtest list, the one to take first at the top")
                if not isinstance(new, dict) or set(new) - set(P.HOUSE_BOTS):
                    raise ValueError("pictures: {one of " + ", ".join(P.HOUSE_BOTS) + ": a picture, or null for none}")
                new = {k: pictures.clean(v, practice.reg.cos_all) for k, v in new.items()}
                cfg = {**L.clean_config(body, practice.config, practice.pt.cos), "authors": authors, "picks": picks, "prefer": prefer, "pictures": {k: v for k, v in {**practice.pictures(), **new}.items() if v}}
            except ValueError as e:
                return answer({"error": str(e)}, 400)
            if new:     # they are in our bots' records; the copy here is for a relay from before those
                async with practice.pt.records_lock:
                    try:
                        await practice.pt.apply_bots(practice.pt.records.plan({k: {"picture": v} for k, v in new.items()}))
                    except ValueError as e:
                        return answer({"error": str(e)}, 400)
            async with practice.lock:
                practice.doc["config"] = cfg
                await practice._save()
        return answer({"open": practice.public_on, "trial": practice.trial, "config": {**{k: practice.config[k] for k in (*KEYS, "authors", "picks", "prefer")}, "pictures": practice.pictures()}, "sets": practice.doc["sets"], "usd": practice.pt.cloud.ladder_usd(),
                       "ratings": "trial" if practice.rating_on and practice.rating_trial else practice.rating_on, "anchors": practice.anchors()})

    app.router.add_get("/playtest/api/ratings.json", ratings)
    app.router.add_get("/playtest/api/practice/{name}.json", one)
    app.router.add_get("/playtest/admin/practice", admin)
    app.router.add_post("/playtest/admin/practice", admin)
