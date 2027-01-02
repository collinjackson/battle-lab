"""Ranked signup (/bots, "Enter ranked play"): the owner of a bot enters it in the league (server/league.py) without asking anyone.
Off unless RANKED_SIGNUP=1; RANKED_SIGNUP=trial: only for the testers and the operators. Off, nothing new is entered; bots that are in stay in.

The owner seals the bot with libaw-arena's sealed/author and pastes the two blocks it prints. The public one (commitment, ciphertext, loader)
goes on the bot's league page once it is in. The second one (where the bundle is, the key's and the pool's names) is shown to the bot's owner
and on the operator's page (server/submitted_bots.py), and given to the arena's runner; it is never logged, and is dropped when it is no
longer needed. (It isn't a secret: a ranked game's signed record shows all of it, and the page says so before anyone enters. It lets nobody read the bot.) Pasted text is taken only if every
field matches its pattern exactly. No approval by hand: the runner plays one private test game, and a bot that passes is in.

What goes on: "received" (waits for the runner) -> "checking" (the runner has it) -> "testing" (its machine starts) -> "entered", or "failed" with
a reason. A test the runner says nothing of for SILENT_S, or that failed for no fault of the bot, is offered once more. The version that plays
goes on until the new one is in. A new version is placed again by server/league_rules.py's rules.

Store playtest/ranked-entries.json, written only through _write():
  {"config": CONFIG's, "serial", "tests": {"day", "all", "owners": {ACCOUNT: n}, "asked": {ACCOUNT: n}},
   "bots": {LEAGUE ID (its name when it was first entered; it stays, whatever the bot is called later):
     {"id", "kind": "sealed", "account" (a Twitch id; none: the operator's), "bot" (its id in api_bots.py), "off" (its owner's pause), "blocked", "held" (ready, but
      not drawn for games; no route with a token lets it into the league, only server/submitted_bots.py's page), "ask" (who has to agree first), "as" ({"title", "author"} it has in the league, when they aren't its record's), "about" ({"note", "source"}, of a bot the operator entered; or null), "top" (the highest version that was in),
      "log": [{"at", "by", "what"}], "in": SUBMISSION | null, "next": SUBMISSION | null}}}
  SUBMISSION {"id", "version", "verified" (the public block's), "launch" (the second block's, or null once dropped), "at", "state", "attempt", "since", "code", "reason"}

The runner (bearer LEAGUE_TOKEN):
  POST /league/work/entry    {} -> {"entry": null | {"id", "attempt": 1 | 2, "owner": "u-...", "bot", "version", "verified", "launch"}, "keep": [the commitments in use]}
  POST /league/work/entered  {"id", "attempt", "status": "testing" | "entered" | "failed" | "retry" (our fault), "code": one of CODES, "reason", "commitment", "launches", "seconds"}
                             200, also when it is said again; 409 if the entry has moved on
Operator (bearer EXHIBITION_TOKEN):
  GET  /playtest/admin/ranked   the entries without the second blocks, and the settings
  POST /playtest/admin/ranked   some of CONFIG, or {"do": "enter" | "pause" | "resume" | "withdraw", "name"[, "blocks", "about", "held", "ask", "as"]} for a bot the operator added.
                             "as": {"id", "title", "author"}: a league entry can have its own name, apart from its record's (api_bots.py)
"""
import asyncio, calendar, datetime, hashlib, hmac, json, os, re, time

from aiohttp import web

import ladder as L
import league
import one_bot
import playtest as P
from api_bots import Refusal, called, names_of
from playtest_bots import NEVER_ARENA

NAME = "playtest/ranked-entries.json"
OPEN = os.environ.get("RANKED_SIGNUP", "0")
SILENT_S = 3 * 3600
UNHEARD_S = 300         # an entry that was offered to the runner and that it has said nothing of is offered again
PASTED, LOG = 8000, 100     # characters
ASKED = 20                  # submissions a day by an account, taken or not
# The loaders a bot may be sealed for (libaw-arena's sealed/LOADERS). Not the first one: it signs no times, and a sealed bot has a time limit.
LOADERS = ("sha256:94e37e9c3e618765af3788af04c234af1bf66306b56bb8ff4e1ca04823f0889b",       # v2
           "sha256:9885e5fa970a68452ba32bdb259a8e6d7c752be4e4369cb59d615ec3f831f185",       # v3
           "sha256:d148a2d150e2a7fca0b1de2ac03afb1776615e71582086103870867224a81601")       # v4
# operator: the account sealing needs. testers: Twitch ids. per_owner, per_day: tests a day. allow: commitments that may sit in the operator's own project. exempt: names of bots
# that may be in rated games beside another of their account (server/one_bot.py).
HOUSE = "Battle Lab"        # the owner of our own bots' records, which only the operator can write. No author that is shown says whose a bot is
CONFIG = {"operator": None, "testers": [], "per_owner": 3, "per_day": 8, "allow": [], "exempt": []}
SEALED_NAME = re.compile(r"(?!gcp-)[a-z][a-z0-9-]{1,18}[a-z0-9]")              # libaw-arena sealed/kit: checkName
HASH, PROJECT = re.compile(r"sha256:[0-9a-f]{64}"), r"[a-z][a-z0-9-]{4,28}[a-z0-9]"
ACCOUNT = re.compile(rf"[a-z0-9-]{{6,30}}@({PROJECT})\.iam\.gserviceaccount\.com")
CODES = {"bundle": "We can’t read your bot’s file. Run `seal` again and paste both new blocks.",
         "ciphertext": "The file in your bucket isn’t the one the public block names. Run `seal` again and paste both new blocks.",
         "key": "Your key wasn’t released to our machine. Run `seal` again with the operator account shown here.",
         "commitment": "What we opened isn’t the bot the public block names. Run `seal` again and paste both new blocks.",
         "loader": "It was made for a loader we don’t use. Update libaw-arena, run `seal` again and paste both new blocks.",
         "start": "Your bot stopped or never started. Run `check`, fix it, and run `seal` again.",
         "no_answer": "Your bot didn’t answer in time. Run `check`, fix it, and run `seal` again.",
         "illegal": "Your bot made a move that isn’t legal. Run `check`, fix it, and run `seal` again.",
         "slow": "Your bot ran out of time in its test game. Make it faster and run `seal` again.",
         "idle": "Your bot only ended its turns. Run `check`, fix it, and run `seal` again.",
         "place": "We can’t use that bucket, key or pool. Run `seal` with a Google Cloud project of your own.",
         "limit": "Too many tests today. Paste both blocks again after 00:00 UTC.",
         "ours": "The test failed twice because of a fault on our side, not in your bot. Paste the same two blocks to try again; this one doesn’t count toward your tests today. If it happens again, ask rulesdoc on Discord."}


def owner_of(line):
    """Whose bot this is, for the runner: always the same for an account, and nothing about the person."""
    return "u-" + hashlib.sha256(f"ranked-owner:{line['account'] or 'operator'}".encode()).hexdigest()[:16]


def _objects(text):
    """The JSON objects in the text, whatever is written around them (the command prints its progress to the same place). None with a key twice."""
    def once(pairs):
        if len({k for k, _ in pairs}) < len(pairs):
            raise ValueError
        return dict(pairs)
    out, at, d = [], 0, json.JSONDecoder(object_pairs_hook=once)
    while (at := text.find("{", at)) >= 0:
        try:
            x, at = d.raw_decode(text, at)
            out.append(x)
        except (ValueError, RecursionError):
            at += 1
    return out


def title_of(line, bot):
    return (line.get("as") or {}).get("title") or called(bot)


def sealed_blocks(text, name, now, loaders=LOADERS, ours=None, allow=()):
    """(version, verified, launch) of the two blocks `sealed/author seal` prints, for the bot `name`. Refusal with what is wrong, in our words only.
    ours: the arena's own Google project, where only the commitments in `allow` may be. A bot there may keep an earlier version's key, bucket and pool: each version is
    encrypted for the same key and replaces the file, and its commitment says which one it is."""
    if not isinstance(text, str) or len(text) > PASTED:
        raise Refusal(400, "That’s too long. Paste only the two blocks.")
    all_ = _objects(text)
    (a, *more), (b, *others) = ([x for x in all_ if k in x] or [None] for k in ("verified", "launch"))
    if a is None or b is None:
        raise Refusal(400, f"The {'first' if a is None else 'second'} block is missing or not whole. Copy both, each from its first {{ to its last }}.")
    if any(x != a for x in more) or any(x != b for x in others):
        raise Refusal(400, "There are blocks from more than one run. Paste only the last two.")
    bad = lambda what: Refusal(400, f"The {what} block isn’t what `seal` prints. Copy it again.")
    v, x = a.get("verified"), b.get("launch")
    if set(a) != {"name", "version", "verified"} or not isinstance(v, dict) or set(v) != {"sealed", "commitment", "ciphertext", "loader", "since"} or v["sealed"] is not True:
        raise bad("first")
    if set(b) != {"name", "version", "launch"} or not isinstance(x, dict) or set(x) != {"bundle", "kms_key", "wip"} or not all(isinstance(s, str) for s in x.values()):
        raise bad("second")
    n = a["version"]
    if type(n) is not int or not 1 <= n <= 999999 or not all(isinstance(v[k], str) and HASH.fullmatch(v[k]) for k in ("commitment", "ciphertext", "loader")):
        raise bad("first")
    try:
        since = datetime.date.fromisoformat(v["since"]) if isinstance(v["since"], str) and re.fullmatch(r"\d{4}-\d\d-\d\d", v["since"], re.A) else None
    except ValueError:
        since = None
    if not since or since > datetime.datetime.fromtimestamp(now, datetime.timezone.utc).date() + datetime.timedelta(days=1):
        raise bad("first")
    if a["name"] != name:
        raise Refusal(400, f"The blocks are for another name. Run `seal` with the name {name}.")
    if type(b["version"]) is not int or (b["name"], b["version"]) != (name, n):
        raise Refusal(400, "The two blocks are from different versions. Paste both from the same run.")
    if v["loader"] not in loaders:
        raise Refusal(400, CODES["loader"])
    m = re.fullmatch(rf"gs://({PROJECT})-({re.escape(name)}-v([1-9][0-9]{{0,5}}))/bundle", x["bundle"], re.A)
    at = m and m[2]
    if not m or int(m[3]) != n and not (ours and m[1] == ours and int(m[3]) < n) or x["kms_key"] != f"projects/{m[1]}/locations/us-central1/keyRings/sealed/cryptoKeys/{at}" \
            or not re.fullmatch(rf"//iam\.googleapis\.com/projects/[0-9]{{1,20}}/locations/global/workloadIdentityPools/{at}/providers/{at}", x["wip"]):
        raise bad("second")
    if ours and m[1] == ours and v["commitment"] not in allow:
        raise Refusal(400, CODES["place"])
    return n, dict(v), dict(x)


class Signup:
    def __init__(self, store, bots, league, clock=time.time, log=print, on=OPEN, operators=()):
        """bots: api_bots.ApiBots; league: server/league.py's, whose budget the tests are paid from."""
        self.store, self.bots, self.league, self.clock, self.log = store, bots, league, clock, log
        self.on, self.trial = on in ("1", "trial") and league.on, on == "trial"
        self.operators = frozenset(operators)
        self.lock = asyncio.Lock()
        self.doc = self._whole({})

    @staticmethod
    def _whole(d):
        return {"serial": 0, "bots": {}, "tests": {"day": None, "all": 0, "owners": {}, "asked": {}}, **d, "config": {**CONFIG, **(d.get("config") or {})}}

    def _read(self):
        raw, gen = self.store.read_gen(NAME)
        return self._whole(json.loads(raw) if raw else {}), gen

    def load(self):
        self.doc = self._read()[0]      # a file that can't be read raises: it is never written over

    async def _write(self, work):
        """work(doc, now) changes a fresh copy, or raises, and gives the answer. In self.lock."""
        def attempt():
            for _ in range(5):
                doc, gen = self._read()
                was, out = json.dumps(doc), work(doc, int(self.clock()))
                new = json.dumps(doc)
                if new == was or self.store.write_if(NAME, new, gen):
                    return doc, out
            raise RuntimeError("the entries kept changing")
        self.doc, out = await asyncio.get_running_loop().run_in_executor(None, attempt)
        return out

    @property
    def config(self):
        return self.doc["config"]

    def open_to(self, uid):
        return self.on and bool(uid) and (not self.trial or str(uid) in self.operators or str(uid) in self.config["testers"])

    # what the league and the runner see --------------------------------------
    def record(self, line):
        """The bot's record in api_bots.py while it may play, or None: deleted, turned off by us, its account blocked, or hidden by its owner. (The operator's own
        may be hidden: that only keeps them out of the playtest form's list.)"""
        b = self.bots.bots.get(line["bot"])
        gone = not b or b.get("deleted") or b.get("hidden") and line["account"] or b.get("held") or b.get("account") != line["account"] or line["account"] in (self.bots.doc.get("blocked") or {})
        # A reserved name, by a rename too: only an entry of the operator's.
        return None if gone or any(NEVER_ARENA.search(n) for n in (b["name"], called(b), line["id"], title_of(line, b))) and (line["account"] or "ask" not in line) else b

    def _in(self, x):
        """The record of a bot that is in and may be seen, or None."""
        return self.record(x) if x and x["in"] and not x["blocked"] and not x["held"] else None

    def largest(self, name):
        """The longest side of a map that a bot's owner lets it play, or None."""
        x = self.doc["bots"].get(name)
        return ((x and self.bots.bots.get(x["bot"])) or {}).get("largest")

    async def ready(self):
        """Whether the bots' records have been read since the start. Before that, every bot that is in looks gone."""
        await self.bots.all()
        return self.bots.loaded

    def entrants(self, held=False):
        """The bots that are in, as the league's config has its own (League.entrants). held: those that are ready but not in the league instead, for its
        rehearsals and nothing else."""
        out = []
        for x in self.doc["bots"].values():
            b = self._in({**x, "held": False}) if held and x["held"] else None if held else self._in(x)
            if b:
                out.append({"id": x["id"], "title": title_of(x, b), "author": (x.get("as") or {}).get("author") or b["owner"] or HOUSE, "kind": x["kind"], "version": x["in"]["version"], "commitment": x["in"]["verified"]["commitment"],
                            **{k: v for k, v in (x["about"] or {}).items() if v}, **({"repo": True if x.get("as") or b.get("hidden") else b["source"]} if self.bots.on_github(b) else {}), **({"off": True} if x["off"] else {}), **({"page": False} if b.get("hidden") and not x.get("released") else {}),
                            **({"house": True} if not x["account"] and b["owner"] == HOUSE else {})})        # it may meet our others, whatever author it is shown with
        return out

    def order_of(self, name):
        """The order in which a bot of the league takes COs, its owner's (api_bots.py, "cos"). Never shown to others."""
        x = self.doc["bots"].get(name)
        return (self.bots.bots.get(x["bot"]) or {}).get("cos") or [] if x else []

    def public(self, name):
        """The public block of a bot that is in, for its league page."""
        x = self.doc["bots"].get(name)
        return {k: x["in"]["verified"][k] for k in ("commitment", "ciphertext", "loader", "since")} if self._in(x) else None

    def released(self):
        """The ids of the bots that were held and let into the league with the operator's switch: the switch is what makes them public."""
        return {x["id"] for x in self.doc["bots"].values() if x.get("released") and self._in(x)}

    def let_in(self, name):
        """{"description", "picture"} for the page of an entry that the operator held and then let in, while it is in; else None. Its page (server/profiles.py) is the
        entry's, under its own name and author: of its record, nothing else is told, the record's name neither."""
        x = self.doc["bots"].get(name)
        b = self._in(x) if x and x.get("released") and not x["account"] else None
        return (b.get("profile") or {}) if b and (x.get("as") or b.get("hidden")) else None

    async def retitle(self, titles):
        """{id: title} of the operator's own entries that have a title apart from their record's. {id: what it was} of those that changed."""
        old = lambda doc: {i: x["as"]["title"] for i, x in doc["bots"].items() if i in titles and not x.get("account") and (x.get("as") or {}).get("title") not in (None, titles[i])}
        if not (was := old(self.doc)):
            return {}

        def work(doc, now):
            for i in old(doc):
                doc["bots"][i]["as"]["title"] = titles[i]
        async with self.lock:
            await self._write(work)
        return was

    def outside(self):
        """The ids of the bots that their authors entered themselves, on the page that says their games and rating are public. Never one of the operator's."""
        return {x["id"] for x in self.doc["bots"].values() if x["account"] and self._in(x)}

    def unlisted(self, name):
        """What other bots' pages call one that was in and may not be shown any more, or None."""
        x = self.doc["bots"].get(name)
        return "An unlisted bot" if x and (x["held"] or not self.record(x)) else None

    def keep(self):
        """The commitments whose sealed bundles are still wanted. Those allowed in the operator's own project stay, so that a bot of ours can go back to a version
        that passed its test."""
        return sorted({*self.config["allow"]} | {s["verified"]["commitment"] for x in self.doc["bots"].values() for s in (x["in"], x["next"]) if s and s["launch"]})

    # tests -------------------------------------------------------------------
    @staticmethod
    def _today(doc, now):
        d = P.today(now)
        if doc["tests"]["day"] != d:
            doc["tests"] = {"day": d, "all": 0, "owners": {}, "asked": {}}
        return doc["tests"]

    @staticmethod
    def _fail(x, code, reason, now):
        x["next"].update(state="failed", code=code, reason=reason or CODES[code], since=now, launch=None)

    def _again(self, doc, x, now):
        """A test that failed for no fault of the bot: once more, or that was it. It doesn't count against its owner."""
        s, t, who = x["next"], self._today(doc, now), x["account"] or ""
        if s["attempt"] == 1:
            s.update(state="received", attempt=2, since=now)
        else:
            self._fail(x, "ours", None, now)
            t["owners"][who] = max(0, t["owners"].get(who, 0) - 1)

    def tests_left(self):
        """How many more tests today may have."""
        t = self.doc["tests"]
        return max(0, self.config["per_day"] - (t["all"] if t["day"] == P.today(int(self.clock())) else 0)) if self.on else 0

    async def entry(self):
        """The next bot to test, for the runner, or None."""
        if not self.on:
            return None
        await self.bots.all()
        lost = []

        def offer(x, s):
            return {"id": s["id"], "attempt": s["attempt"], "owner": owner_of(x), "bot": x["id"], "version": s["version"], "verified": s["verified"], "launch": s["launch"]}

        def work(doc, now):
            lost.clear()
            c, t = doc["config"], self._today(doc, now)
            for x in doc["bots"].values():
                s = x["next"]
                if s and s["state"] in ("checking", "testing") and now - s["since"] > SILENT_S:
                    lost.append(x["id"])
                    self._again(doc, x, now)
            for x in doc["bots"].values():      # the runner says "testing" at once: the answer that offered it was lost
                s = x["next"]
                if s and s["state"] == "checking" and now - s.get("offered", s["since"]) >= UNHEARD_S and not x["blocked"] and self.record(x):
                    s["offered"] = now
                    return offer(x, s)
            busy = [x["account"] for x in doc["bots"].values() if x["next"] and x["next"]["state"] in ("checking", "testing")]
            if t["all"] >= c["per_day"] or not self.league.room(league.TEST_STARTS, True):
                return None
            for x in self._in_line(doc):
                who, s = x["account"] or "", x["next"]
                if x["account"] in busy or self.league.over(x["account"]) or s["attempt"] == 1 and t["owners"].get(who, 0) >= c["per_owner"]:
                    continue
                t["all"] += 1
                if s["attempt"] == 1:
                    t["owners"][who] = t["owners"].get(who, 0) + 1
                s.update(state="checking", since=now, offered=now)
                return offer(x, s)
            return None
        async with self.lock:
            out = await self._write(work)
        for name in lost:       # what its machine cost isn't known: as much as it can
            await self._paid(1, league.SEAT_MAX_S)      # not by its author: nobody knows whose fault it was
            self.log(f"ranked signup: {name}: the runner was never heard of again")
        if out:
            self.log(f"ranked signup: {out['bot']} v{out['version']}: test {out['id']}, attempt {out['attempt']}")
        return out

    async def _paid(self, launches, seconds, account=None):
        async with self.league.lock:
            s = self.league.spent()
            s["usd"] = round(s["usd"] + self.league.usd(seconds), 6)
            s["launches"] += launches
            self.league.bill(account, seconds)
            await self.league._write(self.league.doc)

    async def entered(self, d):
        """What came of a test. (HTTP status, what's wrong or None)"""
        num = lambda v, hi: isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= hi
        status = d.get("status") if isinstance(d, dict) else None
        if status not in ("testing", "entered", "failed", "retry") or not isinstance(d.get("id"), str) or type(d.get("attempt")) is not int \
                or status != "testing" and (not num(d.get("seconds", 0), 6 * 3600) or type(d.get("launches", 0)) is not int or not 0 <= d.get("launches", 0) <= 2) \
                or status == "failed" and d.get("code") not in tuple(CODES) or status == "entered" and not isinstance(d.get("commitment"), str):
            return 400, "an outcome"
        dropped = []        # whose test it was, when its bot was withdrawn meanwhile: paid for all the same
        same = [d["attempt"], "retry" if status == "failed" and d["code"] == "ours" else status]

        def work(doc, now):
            x, s = next(((x, s) for x in doc["bots"].values() for s in (x["next"], x["in"]) if s and s["id"] == d["id"]), (None, None))
            if not x:
                if status != "testing" and (gone := (doc.get("dropped") or {}).pop(d["id"], None)):
                    dropped.append(gone["account"])
                return 409, "no such entry", None
            if s.get("told") == same:
                return 200, None, None
            if s is not x["next"] or s["attempt"] != d["attempt"] or s["state"] not in ("checking", "testing"):
                return 409, "the entry has moved on", None
            if status == "entered" and d["commitment"] != s["verified"]["commitment"]:
                return 400, "another commitment", None
            s["told"] = same
            if status == "testing":
                s.update(state="testing", since=now)
            elif same[1] == "retry":
                self._again(doc, x, now)
            elif status == "failed":
                self._fail(x, d["code"], None, now)
                s["detail"] = str(d.get("reason") or "")[:300]
            else:
                s.update(state="entered", since=now)
                x.update({"in": s, "next": None, "top": max(x["top"], s["version"])})
                x["log"] = [*x["log"], {"at": now, "by": "test", "what": f"in with version {s['version']}"}][-LOG:]
            return 200, None, x["id"]
        async with self.lock:
            code, why, name = await self._write(work)
        if dropped and (d.get("launches") or d.get("seconds")):
            await self._paid(d.get("launches", 0), d.get("seconds", 0), dropped[0])
        if name:
            self.log(f"ranked signup: {name}: {same[1]}{' ' + d['code'] if status == 'failed' else ''}")
            if status == "entered" and not (x := self.doc["bots"][name])["off"] and (b := self._in(x)):
                await one_bot.only(self.bots, b)
            if status != "testing" and (d.get("launches") or d.get("seconds")):
                await self._paid(d.get("launches", 0), d.get("seconds", 0), None if same[1] == "retry" else self.doc["bots"][name]["account"])
        return code, why

    # the owner ---------------------------------------------------------------
    @staticmethod
    def _line(doc, bot):
        return next((x for x in doc["bots"].values() if x["bot"] == bot["id"]), None)

    async def submit(self, bot, text, by="owner", about=None, held=False, ask=None, as_=None):
        """Takes the two blocks for this bot (its record in api_bots.py). Refusal with what is wrong. held: it stays out of the league when it passes, until an operator
        switches it on (hold()). ask: who has to have agreed to that, for the operator's page. as_: _as()'s, for a held bot."""
        uid, nm = bot.get("account"), as_["title"] if as_ else called(bot)
        if as_ and (uid or not held):
            raise Refusal(400, "as: only for a bot of the operator's that is held.")
        ours = ACCOUNT.fullmatch(self.config["operator"] or "")
        if not ours:
            raise Refusal(503, "Ranked signup isn’t ready yet. Try again later.")
        theirs, renewed = {x["id"]: x for x in self.league.config["entrants"]}, []

        def work(doc, now):
            t, who = self._today(doc, now), uid or ""
            if t["asked"].get(who, 0) >= ASKED:
                return Refusal(429, "Too many tries today. Try again after 00:00 UTC.")
            t["asked"][who] = t["asked"].get(who, 0) + 1
            try:
                take(doc, now, t["owners"].get(who, 0) >= doc["config"]["per_owner"])
            except Refusal as e:        # counted all the same
                return e

        def take(doc, now, spent):
            if bot.get("held") or uid in (self.bots.doc.get("blocked") or {}):
                raise Refusal(403, f"Battle Lab turned {nm} off.")
            x = self._line(doc, bot)
            never = any(NEVER_ARENA.search(n) for n in (*names_of(bot), nm, *((as_["id"],) if as_ else ()), *((x["id"], title_of(x, bot)) if x else ())))
            if never and (uid or not held and not (x and x["in"])):       # only the operator's own, and it starts held: nobody but a signed-in operator lets it into the league
                raise Refusal(409, f"{nm} plays playtests only.")
            if bot.get("hidden") and uid:
                raise Refusal(409, f"{nm} is hidden. List it first: ranked games and ratings are public.")
            name = x["id"] if x else as_["id"] if as_ else bot["name"]
            if as_ and (x and as_["id"] != name or (self.bots.named(as_["id"]) or bot)["id"] != bot["id"]):
                raise Refusal(409, f"as: {as_['id']} is another bot, or this one is already in under another name.")
            if not x:
                if not SEALED_NAME.fullmatch(name):
                    raise Refusal(409, "A ranked bot’s name has 3 to 20 small letters, digits and dashes, and begins with a letter. Rename it first.")
                old = doc["bots"].get(name)
                again = old and old["account"] == uid and (self.bots.bots.get(old["bot"]) or {"deleted": 1}).get("deleted")     # its own account's, deleted since and added again
                if name in theirs or old and not again:
                    raise Refusal(409, f"The league has another bot called {name}. Rename yours first.")
                x = old or {"id": name, "kind": "sealed", "account": uid, "off": False, "blocked": False, "held": False, "about": None, "top": 0, "log": [], "in": None, "next": None}
                if again:
                    renewed.append(name)
                x["bot"] = bot["id"]
            if x["blocked"]:
                raise Refusal(403, f"Battle Lab took {nm} out of ranked play. Ask rulesdoc on Discord.")
            if x["next"] and x["next"]["state"] in ("checking", "testing"):
                raise Refusal(409, "Its last version is being tested. Wait for the result.")
            n, verified, launch = sealed_blocks(text, name, now, ours=ours[1], allow=doc["config"]["allow"])
            taken = Refusal(409, "Another bot has used that commitment or file. Run `seal` on your own bot.")
            if one_bot.taken(self.bots, bot, verified["commitment"], verified["ciphertext"]):
                raise taken
            for y in doc["bots"].values():
                for s in (y["in"], y["next"]) if y is not x else ():
                    if s and (s["launch"] and any(s["launch"][k] == launch[k] for k in launch)):
                        raise taken
            now_in = x["in"]
            same = now_in and now_in["version"] == n and now_in["verified"]["commitment"] == verified["commitment"]      # the same bot for another loader
            if same and now_in["verified"] == verified and now_in["launch"] == launch:
                raise Refusal(409, f"Version {n} is already in.")
            if not same and n <= x["top"]:
                raise Refusal(409, f"Version {x['top']} has been in ranked play. Run `seal` again for a new version.")
            if spent:
                raise Refusal(429, f"{doc['config']['per_owner']} tests a day. Paste both blocks again after 00:00 UTC.")
            doc["serial"] += 1
            x["used"] = sorted({*x.get("used", ()), *(s["verified"][k] for s in (x["in"], x["next"]) if s for k in ("commitment", "ciphertext")), verified["commitment"], verified["ciphertext"]})
            x["next"] = {"id": str(doc["serial"]), "version": n, "verified": verified, "launch": launch, "at": now, "state": "received", "attempt": 1, "since": now, "code": None, "reason": None}
            if held:
                x.update(held=True, ask=ask, **({"as": {k: as_[k] for k in ("title", "author")}} if as_ else {}))
            if about is not None:
                x["about"] = about
            x["log"] = [*x["log"], {"at": now, "by": by, "what": f"version {n} submitted"}][-LOG:]
            doc["bots"][name] = x
        async with self.lock:
            renewed.clear()
            no = await self._write(work)
        if renewed and not no:
            await self.league.anew(renewed[0])
        self.log(f"ranked signup: {bot['name']}: {'refused' if no else 'received'}")
        if no:
            raise no

    async def switch(self, bot, do, by="owner"):
        """The owner's: "pause", "resume" or "withdraw". A game under way is finished."""
        if do not in ("pause", "resume", "withdraw"):
            raise Refusal(400, "Bad request.")

        def work(doc, now):
            x = self._line(doc, bot)
            if not x or not (x["in"] or x["next"]):
                raise Refusal(409, f"{called(bot)} isn’t entered.")
            if do == "withdraw":
                if x["next"] and x["next"]["state"] in ("checking", "testing"):
                    doc["dropped"] = dict([*(doc.get("dropped") or {}).items(), (x["next"]["id"], {"account": x["account"], "at": now})][-50:])
                x.update({"in": None, "next": None, "off": False})
            else:
                x["off"] = do == "pause"
            x["log"] = [*x["log"], {"at": now, "by": by, "what": do}][-LOG:]
        async with self.lock:
            await self._write(work)
        self.log(f"ranked signup: {bot['name']}: {do} by {by}")
        if do == "resume":
            await one_bot.only(self.bots, bot, by)

    async def rest(self, ids, by="owner"):
        """Pauses these bots: their owner turned on another (server/one_bot.py). Games under way are finished."""
        there = lambda doc: [x for x in doc["bots"].values() if x["bot"] in ids and x["in"] and not x["off"]]

        def work(doc, now):
            for x in there(doc):
                x["off"] = True
                x["log"] = [*x["log"], {"at": now, "by": by, "what": "paused: another bot of its owner's is on"}][-LOG:]
        if there(self.doc):
            async with self.lock:
                await self._write(work)

    def under_way(self):
        """How many tests have been handed out and aren't over."""
        return sum(bool(x["next"]) and x["next"]["state"] in ("checking", "testing") for x in self.doc["bots"].values())

    def _in_line(self, doc):
        """The entries that wait for a test, the next one first."""
        return sorted((x for x in doc["bots"].values() if x["next"] and x["next"]["state"] == "received" and not x["blocked"] and self.record(x)), key=lambda x: (-x["next"]["attempt"], x["next"]["at"], x["id"]))

    def next_up(self):
        """Whether a test can start as soon as the machines are free: no sealed game begins before it. For half an hour at most, in case the runner won't take it."""
        now = self.clock()
        return self.on and any(now - x["next"]["since"] < 1800 and (self._waits(x) or {"why": "line"})["why"] == "line" for x in self._in_line(self.doc))

    def _waits(self, x):
        """Why this entry's test isn't next: {"why": "tests" (the day's are used up, or will be by those ahead) | "owner" (its owner's are) | "budget" (the day's money or machine
        starts are) | "share" (its author's part of the money is) | "line", "ahead": how many are before it, "from": the first day it can be; None: not known}. None: it is next."""
        line = self._in_line(self.doc)
        if x not in line:
            return None
        now, c, t, ahead = self.clock(), self.config, self.doc["tests"], line.index(x)
        fresh = t["day"] == P.today(now)
        left = max(0, c["per_day"] - (t["all"] if fresh else 0))
        day = lambda n: None if n is None else P.today(now + n * 86400)
        money = self.league.test_from()
        tests = 0 if ahead < left else 1 + (ahead - left) // c["per_day"] if c["per_day"] else None
        if money is None or tests is not None and money > tests:
            return {"why": "budget", "ahead": ahead, "from": day(money)}
        if tests != 0:
            return {"why": "tests", "ahead": ahead, "from": day(tests)}
        if fresh and x["next"]["attempt"] == 1 and t["owners"].get(x["account"] or "", 0) >= c["per_owner"]:
            return {"why": "owner", "ahead": ahead, "from": day(1)}
        if over := self.league.over(x["account"]):
            t = time.gmtime(now)
            return {"why": "share", "ahead": ahead, "from": day(1 if over == "day" else calendar.monthrange(t.tm_year, t.tm_mon)[1] - t.tm_mday + 1)}
        before = ahead + self.under_way()
        return {"why": "line", "ahead": before, "from": day(0)} if before else None

    @staticmethod
    def _shown(s):
        return s and {k: s[k] for k in ("version", "verified", "launch", "at", "since", "state", "reason")}

    def line(self, bot):
        return self._line(self.doc, bot)

    def mine(self, bot):
        """This bot's entry, for its owner."""
        x = self._line(self.doc, bot)
        s = x and x["next"]
        return {**(self.league.told(x["id"]) if x and x["in"] and self.league.public_on else {}), "id": x["id"] if x else bot["name"], "off": bool(x and x["off"]), "blocked": bool(x and x["blocked"]), "in": self._shown(x and x["in"]), "next": self._shown(s),
                "waits": self._waits(x) if s and s["state"] == "received" else None, "idle": self.league.idle(x["id"]) if self._in(x) else None, "held": bool(x and x["held"]), "page": bool(self._in(x) and self.league.public_on), "withdrawn": x["top"] if x and not x["in"] and not s and x["top"] else None}

    def limits(self, uid):
        """What /bots needs to show the form, or None: not open to this account."""
        return {"operator": self.config["operator"], "per_day": self.config["per_owner"]} if self.open_to(uid) and self.config["operator"] else None

    # the operator --------------------------------------------------------------
    def admin(self):
        """Every entry with its second block, for the operator's page, newest first."""
        out = []
        for x in sorted(self.doc["bots"].values(), key=lambda x: -max([s["at"] for s in (x["in"], x["next"]) if s] or [0])):
            b = self.bots.bots.get(x["bot"])
            out.append({"id": x["id"], "bot": x["bot"], "title": title_of(x, b) if b else x["id"], "owner": (x.get("as") or {}).get("author") or b and b.get("owner"), "off": x["off"], "blocked": x["blocked"], "held": x["held"], "until_open": bool(self._in(x)) and x["id"] in self.league.waits(), "ask": x.get("ask"),
                        "plays": bool(self._in(x)) and not x["off"], "in": self._shown(x["in"]), "next": x["next"] and {**self._shown(x["next"]), "code": x["next"]["code"], "detail": x["next"].get("detail")}})
        return out

    async def block(self, name, on, by):
        """An operator takes a bot out of ranked play, or lets it back in."""
        def work(doc, now):
            x = doc["bots"].get(name)
            if not x:
                raise ValueError("It's gone. Reload the page.")
            x["blocked"] = on
            x["log"] = [*x["log"], {"at": now, "by": by, "what": "blocked" if on else "unblocked"}][-LOG:]
        async with self.lock:
            await self._write(work)
        self.log(f"ranked signup: {name}: {'blocked' if on else 'unblocked'} by an operator")

    async def hold(self, name, on, by):
        """Ready, but not in the league: no page, list, schedule or game of it there, only the operator's rehearsals (League.rehearse). Off: it is in,
        and starts with its placement games. A game under way is finished."""
        def work(doc, now):
            x = doc["bots"].get(name)
            if not x:
                raise ValueError("It's gone. Reload the page.")
            if not on and not (x["in"] and x["held"]):
                raise ValueError(f"{name} isn't ready: it has to pass its test first.")
            x["held"], x["released"] = on, not on
            x["log"] = [*x["log"], {"at": now, "by": by, "what": "held" if on else "into the league"}][-LOG:]
        async with self.lock:
            await self._write(work)
        self.log(f"ranked signup: {name}: {'held' if on else 'into the league'} by an operator")

    async def configure(self, c):
        texts = lambda k, pattern, n: isinstance(c[k], list) and len(c[k]) <= n and all(isinstance(x, str) and re.fullmatch(pattern, x) for x in c[k])
        if not c or set(c) - set(CONFIG) or c.get("operator") is not None and not (isinstance(c["operator"], str) and ACCOUNT.fullmatch(c["operator"])) \
                or "testers" in c and not texts("testers", r"[0-9]{1,20}", 50) or "allow" in c and not texts("allow", HASH.pattern, 50) or "exempt" in c and not texts("exempt", r"[a-z0-9][a-z0-9-]{1,30}", 50) \
                or any(k in c and not (type(c[k]) is int and 0 <= c[k] <= 50) for k in ("per_owner", "per_day")):
            raise ValueError("some of: operator (a service account or null), testers (Twitch ids), allow (commitments), exempt (bots' names), per_owner and per_day (0 to 50)")
        async with self.lock:
            await self._write(lambda doc, now: doc["config"].update(c))


def _about(v):
    """{"note", "source"} of a bot the operator enters, checked as the league's own entrants are."""
    if v is None:
        return None
    if not isinstance(v, dict) or set(v) - {"note", "source"}:
        raise ValueError("about: {note, source}")
    league.clean_entrants([{"id": "x", "title": "x", "author": "x", "kind": "sealed", "version": 1, "commitment": "0" * 64, **v}])
    return v


def _as(v):
    """{"id", "title", "author"} of a league entry with its own name, checked as the league's own entrants are."""
    if v is None:
        return None
    if not isinstance(v, dict) or set(v) != {"id", "title", "author"} or not all(isinstance(x, str) for x in v.values()) or not SEALED_NAME.fullmatch(v["id"]) \
            or any(not 1 <= len(v[k]) <= 40 or L.plain_text(v[k], 40) != v[k] for k in ("title", "author")):
        raise ValueError("as: {id, title, author}")
    return v


def routes(app, signup, worker_token=None, token=league.TOKEN):
    def answer(doc, status=200):
        return web.json_response(doc, status=status, headers={"Cache-Control": "no-store"})

    def bearer(r, key):
        return bool(key) and hmac.compare_digest(r.headers.get("Authorization", "").encode(), f"Bearer {key}".encode())

    async def body_of(r):
        try:
            return await r.json()
        except ValueError:
            return None

    def work(do):
        async def go(r):
            if not bearer(r, token):
                return answer({"error": "unauthorized"}, 401)
            if not signup.league.on:
                return answer({"error": "LEAGUE isn't set"}, 409)
            if not signup.league.pt.opened.is_set():
                return answer({"error": "Battle Lab is restarting. Try again in a minute."}, 503)
            return await do(r)
        return go

    async def entry(r):
        e = await signup.entry()
        return answer({"entry": e, "keep": signup.keep()})

    async def entered(r):
        code, why = await signup.entered(await body_of(r))
        return answer({"ok": code == 200, **({"error": why} if why else {})}, code)

    async def admin(r):
        if not bearer(r, worker_token):
            return answer({"error": "unauthorized"}, 401)
        if r.method == "POST":
            b = await body_of(r)
            try:
                if not isinstance(b, dict):
                    raise ValueError("a JSON object")
                if "do" not in b:
                    await signup.configure(b)
                else:
                    await signup.bots.all()
                    bot = signup.bots.named(str(b.get("name") or ""))
                    if not bot or bot.get("account"):       # an author's bot is entered by its author
                        return answer({"error": "no bot of the operator's by that name"}, 404)
                    await (signup.submit(bot, b.get("blocks"), "operator", _about(b.get("about")), held=b.get("held") is True, ask=L.plain_text(b.get("ask"), 60), as_=_as(b.get("as"))) if b["do"] == "enter" else signup.switch(bot, b["do"], "operator"))
            except Refusal as e:
                return answer({"error": str(e)}, e.status)
            except ValueError as e:
                return answer({"error": str(e)}, 400)
        hide = lambda s: s and {k: v for k, v in s.items() if k != "launch"}
        return answer({"on": signup.on, "trial": signup.trial, "config": signup.config, "tests": {"day": signup.doc["tests"]["day"], "all": signup.doc["tests"]["all"]},
                       "bots": [{**x, "in": hide(x["in"]), "next": hide(x["next"])} for x in signup.admin()]})

    app.router.add_post("/league/work/entry", work(entry))
    app.router.add_post("/league/work/entered", work(entered))
    app.router.add_get("/playtest/admin/ranked", admin)
    app.router.add_post("/playtest/admin/ranked", admin)
