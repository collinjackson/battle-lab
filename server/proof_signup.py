"""Signup for bots that prove their turns (/bots, "Enter with proofs"; server/proofs.py makes the turns and has the proofs checked). Off unless PROOF_SIGNUP=1
(PROOF_SIGNUP=trial: only the ranked signup's testers and the operators) and PROOF_CHECK_URL is set. There are no rated games for these bots yet: they have a file of their own,
and server/league.py never hears of them.

An author registers a commitment, downloads a turn, proves it on their own computer and uploads the proof. "due" (a turn waits for its proof) -> "entered". A proof that
fails leaves the turn as it was, until it expires. A new commitment replaces the old one, once it is proven.

Store playtest/proof-entries.json: {"bots": {A BOT'S ID in api_bots.py: {"account", "in": {"commitment", "at"} | null, "next": {"commitment", "at", "code", "request",
"kept"} | null, "day", "turns", "uploads"}}}
"""
import asyncio, json, os

import one_bot
import playtest as P
from api_bots import Refusal, called
from proofs import CODES, fields
from playtest_bots import NEVER_ARENA

NAME = "playtest/proof-entries.json"
OPEN = os.environ.get("PROOF_SIGNUP", "0")
TURNS, UPLOADS = 5, 10      # a day, for one bot


class ProofSignup:
    def __init__(self, store, bots, proofs, signup, log=print, on=OPEN):
        """signup: server/signup.py's, for its testers, operators and clock."""
        self.store, self.bots, self.proofs, self.signup, self.log = store, bots, proofs, signup, log
        self.on, self.trial = on in ("1", "trial") and proofs.on, on == "trial"
        self.lock, self.busy = asyncio.Lock(), set()
        self.doc = {"bots": {}}

    def _read(self):
        raw, gen = self.store.read_gen(NAME)
        return json.loads(raw) if raw else {"bots": {}}, gen

    def load(self):
        self.doc = self._read()[0]

    async def _write(self, work):
        """work(doc, now) changes a fresh copy, or raises. In self.lock."""
        def attempt():
            for _ in range(5):
                doc, gen = self._read()
                out = work(doc, int(self.signup.clock()))
                if self.store.write_if(NAME, json.dumps(doc), gen):
                    return doc, out
            raise RuntimeError("the entries kept changing")
        self.doc, out = await asyncio.get_running_loop().run_in_executor(None, attempt)
        return out

    def open_to(self, uid):
        return self.on and bool(uid) and (not self.trial or self.tests(uid))

    def tests(self, uid):
        return str(uid) in self.signup.operators or str(uid) in self.signup.config["testers"]

    def entered(self, bot):
        """The commitment a bot is entered with, or None."""
        return ((self.doc["bots"].get(bot["id"]) or {}).get("in") or {}).get("commitment")

    @staticmethod
    def _count(x, what, most, now):
        d = P.today(now)
        if x["day"] != d:
            x.update(day=d, turns=0, uploads=0)
        if x[what] >= most:
            raise Refusal(429, f"{most} {what} a day. Try again after 00:00 UTC.")
        x[what] += 1

    def _may(self, bot):
        nm = called(bot)
        if bot.get("held") or bot.get("account") in (self.bots.doc.get("blocked") or {}):
            raise Refusal(403, f"Battle Lab turned {nm} off.")
        if NEVER_ARENA.search(bot["name"]) or NEVER_ARENA.search(nm):
            raise Refusal(409, f"{nm} plays playtests only.")
        if bot.get("hidden"):
            raise Refusal(409, f"{nm} is hidden. List it first.")

    async def register(self, bot, commitment=None):
        """Takes a commitment (or none: the one that is registered) and makes a turn to prove."""
        self._may(bot)
        given = fields({"commitment": commitment.strip()})["commitment"] if commitment is not None else None

        def work(doc, now):
            x = doc["bots"].setdefault(bot["id"], {"account": bot["account"], "in": None, "next": None, "day": None, "turns": 0, "uploads": 0})
            c = given or (x["next"] or {}).get("commitment")
            if not c:
                raise Refusal(409, f"{called(bot)} isn’t registered.")
            if x["in"] and x["in"]["commitment"] == c:
                raise Refusal(409, "That commitment is entered already.")
            if one_bot.taken(self.bots, bot, c):
                raise Refusal(409, "Another bot has used that commitment. Make your own.")
            self._count(x, "turns", TURNS, now)
            request, kept = self.proofs.request(bot["name"], c)
            x["used"] = sorted({*x.get("used", ()), *([x["in"]["commitment"]] if x["in"] else []), c})
            x["next"] = {"commitment": c, "at": now, "code": None, "request": request, "kept": kept}
        await self._quiet(bot, work)

    async def withdraw(self, bot):
        def work(doc, now):
            x = doc["bots"].get(bot["id"]) or {}
            if not x.get("in") and not x.get("next"):
                raise Refusal(409, f"{called(bot)} isn’t entered.")
            x.update({"in": None, "next": None})
        await self._quiet(bot, work)

    async def _quiet(self, bot, work):
        if bot["id"] in self.busy:
            raise Refusal(409, "A proof is being checked. Wait for the result.")
        async with self.lock:
            await self._write(work)

    def turn(self, bot):
        """The file to prove, or None."""
        n = (self.doc["bots"].get(bot["id"]) or {}).get("next")
        return n and n["request"]

    async def upload(self, bot, raw):
        """Has a proof checked, and enters the bot if it holds."""
        self._may(bot)
        k, was = bot["id"], {}
        if k in self.busy:
            raise Refusal(409, "A proof is being checked. Wait for the result.")

        def begin(doc, now):
            x = doc["bots"].get(k)
            if not x or not x["next"]:
                raise Refusal(409, CODES["already_used"] if x and x["in"] else "There is no turn to prove. Register your commitment first.")
            self._count(x, "uploads", UPLOADS, now)
            was.update(x["next"])
        self.busy.add(k)
        try:
            async with self.lock:
                await self._write(begin)
            code = await self.proofs.check(was["kept"], was["commitment"], raw)

            def end(doc, now):
                x = doc["bots"][k]
                n = x["next"]
                if code is None:
                    x.update({"in": {"commitment": n["commitment"], "at": now}, "next": None})
                else:
                    n["code"] = code
                    if code == "checker_down":
                        x["uploads"] = max(0, x["uploads"] - 1)
            async with self.lock:
                await self._write(end)
        finally:
            self.busy.discard(k)
        self.log(f"proof signup: {bot['name']}: {code or 'entered'}")

    def mine(self, bot):
        x = self.doc["bots"].get(bot["id"]) or {}
        n = x.get("next")
        return {"in": x.get("in"), "next": n and {"commitment": n["commitment"], "expires": n["kept"]["expires"] // 1000, "over": self.signup.clock() * 1000 >= n["kept"]["expires"], "why": CODES.get(n["code"])}}
