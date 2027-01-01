"""Bots that prove their turns: an author registers a commitment to a WebAssembly module, and proves one turn with it on
their own machine (libaw-zkbench realturn/kit). The module never reaches us. This is the "proofs" kind's side of
server/signup.py, which has the routes, the storage and the limits. Nothing here is stored or served by itself.

  fields(doc)                  {"commitment"}, checked, or ValueError with a sentence for the author
  Proofs.request(bot, commitment)
                               (what to give the author as a file, what to keep): one qualifying turn. The position is one of
                               proof-turns.json's; the dice are a fresh random seed, which the proof shows, so that
                               no proof made before, or for anyone else, fits it
  await Proofs.check(kept, commitment, raw)
                               None if raw proves it, or one of CODES. The caller marks the turn used on None, and must not
                               run two checks of one turn at once

The receipt is parsed only by the proof-check service (libaw-zkbench realturn/receipt), which has no secrets, no
permissions and no way out to the network. PROOF_CHECK_URL is where it is; none: this kind is off.

What passing shows: whoever sent it had a module with that commitment, and it plays that turn legally. Not who wrote it, not how
strong it is, and nothing about the moves of any game.
"""
import base64, hashlib, json, os, re, secrets, time
from pathlib import Path

from aiohttp import ClientSession, ClientTimeout, DummyCookieJar

from modules import Sandbox

# The proven program (libaw-zkbench realturn/kit/program). proof-turns.json's positions are in its libaw's encoding: the two change together.
PROGRAM = "84528680fdb5bbadc20f138023970264b69c9e895210cbc2865b7b0d0d17606e"
MAX_BYTES = 512 << 10       # a receipt is about 227,000 bytes
DAYS = 1                    # how long an author has to send a turn's proof
LIMIT_S = 20
HEX = re.compile("[0-9a-f]{64}")

# What an author is told: what is wrong and what to do next. The first nine come from proof-check.
CODES = {
    "too_big": "That file is over 512 KB, and a proof is about 227 KB. Upload the file that zk-bot prove wrote.",
    "not_a_receipt": "That file isn’t a proof. Upload the file that zk-bot prove wrote.",
    "wrong_program": "That proof was made with another version of zk-bot. Download the latest zk-bot, get a new turn and prove it.",
    "not_proven": "That proof doesn’t hold. Prove the turn again and upload the new file.",
    "wrong_turn": "That proof is of another turn. Prove the turn you downloaded last.",
    "wrong_commitment": "That proof was made with another module or salt than the ones you registered. Prove the turn with those, or register the new commitment.",
    "strikes": "Your bot made an illegal pick, crashed or ran out of fuel in that turn. Fix it and register the new commitment.",
    "did_nothing": "Your bot only ended its turn. Fix it and register the new commitment.",
    "wrong_actions": "That proof shows other actions than your bot played.",      # not for a qualifying turn
    "expired": "The 24 hours for that turn are over. Get a new turn and prove it.",
    "already_used": "That turn has been proven already. There is nothing more to do.",
    "checker_down": "We couldn’t check the proof just now. Upload the same file again later. This doesn’t count as a try.",
}
FROM_CHECKER = tuple(CODES)[:9]
MANY = 1000                 # checks in a day that the log warns of


def fields(doc):
    c = doc.get("commitment") if isinstance(doc, dict) else None
    if not isinstance(c, str) or not HEX.fullmatch(c):
        raise ValueError("The commitment is the 64 hex digits that zk-bot new prints.")
    return {"commitment": c}


class Proofs:
    def __init__(self, url=None, clock=time.time, log=print, turns=None):
        self.service = Sandbox(os.environ.get("PROOF_CHECK_URL", "") if url is None else url, clock)
        self.clock, self.log = clock, log
        self.day, self.asked = None, 0      # checks today, since this relay started
        self.turns = json.loads((Path(__file__).parent / "proof-turns.json").read_text()) if turns is None else turns

    @property
    def on(self):
        return bool(self.service.url)

    def request(self, bot, commitment):
        t = secrets.choice(self.turns)
        position = bytes.fromhex(t["position"])
        kept = {"id": secrets.token_hex(8), "position": hashlib.sha256(position).hexdigest(), "dice": secrets.token_hex(32) + "0" * 16,
                "seat": t["seat"], "day": t["day"], "program": PROGRAM, "expires": int(self.clock() + DAYS * 86400) * 1000, "used": False}
        return {"format": "libaw-turn-request-v1", "id": kept["id"], "bot": bot, "commitment": commitment, "program": PROGRAM,
                "position": base64.b64encode(position).decode(), "dice": kept["dice"], "seat": t["seat"], "day": t["day"], "expires": kept["expires"]}, kept

    async def check(self, kept, commitment, raw):
        if kept["used"]:
            return "already_used"
        if self.clock() * 1000 >= kept["expires"]:
            return "expired"
        if len(raw) > MAX_BYTES:
            return "too_big"
        if kept["program"] != PROGRAM:      # asked for before the program changed
            return "wrong_program"
        return await self._verdict({"commitment": commitment, "position": kept["position"], "dice": kept["dice"], "seat": kept["seat"], "day": kept["day"], "qualify": True}, raw)

    async def check_turn(self, turn, raw):
        """The same for a turn of a game that was played (server/proof_games.py): turn is its request, with the actions and the position after."""
        if len(raw) > MAX_BYTES:
            return "too_big"
        if turn["program"] != PROGRAM:
            return "wrong_program"
        position = hashlib.sha256(base64.b64decode(turn["position"])).hexdigest()
        return await self._verdict({**{k: turn[k] for k in ("commitment", "dice", "seat", "day", "actions", "position_after")}, "position": position, "qualify": False}, raw)

    def _count(self):
        day = time.strftime("%Y-%m-%d", time.gmtime(self.clock()))
        if day != self.day:
            self.day, self.asked = day, 0
        self.asked += 1
        if self.asked % MANY == 0:
            self.log(f"WARNING: proofs: {self.asked} checks today")

    async def _verdict(self, expect, raw):
        self._count()
        d = await self._ask(expect, raw)
        if d is None or d.get("program") != PROGRAM:
            self.log("proofs: the checker " + ("isn't answering" if d is None else "is for another program"))
            return "checker_down"
        if d.get("ok") is True:
            return None
        return d["code"] if d.get("code") in FROM_CHECKER else "checker_down"

    async def _ask(self, expect, raw):
        """The checker's answer (an object), or None when it gives none."""
        try:
            async with ClientSession(timeout=ClientTimeout(total=LIMIT_S), cookie_jar=DummyCookieJar()) as http:
                first = json.dumps(expect).encode()     # a played turn's actions are too long for a header
                h = {**await self.service._headers(http), "X-Expect-Bytes": str(len(first)), "Content-Type": "application/octet-stream"}
                async with http.post(self.service.url + "/check", data=first + raw, headers=h, allow_redirects=False) as r:
                    if r.status != 200:
                        return None
                    body = await r.content.read((1 << 17) + 1)
                    while len(body) <= 1 << 17 and (more := await r.content.read((1 << 17) + 1 - len(body))):
                        body += more
                    d = json.loads(body) if len(body) <= 1 << 17 else None
                    return d if isinstance(d, dict) else None
        except Exception:
            return None
