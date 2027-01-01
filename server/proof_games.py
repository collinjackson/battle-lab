"""Games that bots play from their author's computer and prove afterwards. Off unless PROOF_GAMES=1 (PROOF_GAMES=trial: only the ranked
signup's testers and the operators), PROOF_CHECK_URL is set and the referee is there (PROOF_REFEREE_BIN).

A bot entered with proofs (proof_signup.py) plays an open WebAssembly bot. Our referee (libaw-zkbench realturn/referee, the libaw that the
proven program is built on) keeps the game; the author's kit gets its seat's view and sends one action at a time. After the game a few of its turns,
drawn by a drand round nobody knew during it, have to be proven to come from the module it was entered with.

The dice. An author who knew them would play a different game, and drand rounds are public. So a game's seed needs a secret of ours too,
whose hash the author gets with the number of a round that isn't out yet: neither side picks the dice. The secret is published when
the game ends, never before. We know it during the game, which is why the opponent is an open bot: its module can be run again, move by move.

What counts. A loss counts at once: losing by cheating gains nothing. A win or draw counts when its drawn turns are proven, and is a loss if they aren't
by the deadline. So keeping a proof back never gains anything.

Any other turn of a finished game can be proven too, at any time: a game keeps the commitment it began with. That earns nothing by itself, since an author who
picks the turns can leave out the bad ones; but a game with every turn proven counts like one whose drawn turns are.

An operator can ask for a proof of any turn of a settled game (ask(), from server/submitted_bots.py's page), since a cheat can get through several games by
luck. Without it by its deadline the game is missed like one whose drawn turns weren't proven, except that a game already in the ratings stays as it was.

The Proofs badge: RULES["icon"] proven games since the bot last missed a deadline, all with the commitment it is entered with now.

Store: playtest/proof-games.json {"beat", "bots": {BOT ID: {"day", "games", "uploads", "list": [GAME, the newest last]}}, "games": {GAME: {"bot", "name", "opponent",
"seat", "commitment", "program", "round", "secret_sha256", "at", "state": "playing" | "drawing" | "due" | "done", "result", "rates": whether it counts for the rating, decided as it begins, "counted", "turns": its turns' numbers,
"proven": [turn], "drawn": [turn], "draw_round", "due", "missed", "missed_at",
"asked": {TURN: {"by", "at", "due", "state": "due" | "proven" | "missed"}}, "why", "ended", "record_sha256"}}}; playtest/proof-games/GAME.json {"secret", "randomness", "record"}, and
while it is played {"secret", "randomness", "moves": our copy of the seat's answers}.

Routes, all with the bot's key:
  POST /playtest/api/bot/v1/proof/game?commitment=     begins a game, or answers the one being played
  GET  /playtest/api/bot/v1/proof/seat                 {"state": "waiting" | "playing" | "none", ...}; playing: {"game", "n", "day", "view", "turn_ends"}
  POST /playtest/api/bot/v1/proof/seat                 {"game", "n", "action"}: the next such answer, or {"state": "over", ...}
  GET  /playtest/api/bot/v1/proof/games                its games, newest first, with the turns to prove
  GET  /playtest/api/bot/v1/proof/turn?game=&turn=     a turn as zk-bot prove takes it
  POST /playtest/api/bot/v1/proof/proof?game=&turn=    a proof, application/octet-stream
Anyone: GET /playtest/api/proof-games/GAME.json, a finished game's record and secret.
"""
import asyncio, hashlib, json, math, os, secrets, tempfile, time
from math import comb
from pathlib import Path

from aiohttp import ClientSession, ClientTimeout, web

import playtest as P
from proofs import CODES, MAX_BYTES, PROGRAM

OPEN = os.environ.get("PROOF_GAMES", "0")
NAME, PREFIX = "playtest/proof-games.json", "/playtest/api/bot/v1/proof"
RULES = {"turns": 2,        # turns drawn after a win or draw
         "hours": 24,       # to send their proofs, from the draw
         "wait_s": 30,      # the drawing round comes out at least this long after the game's record is published
         "icon": 3,         # proven games for the Proofs badge
         "asked_hours": 72} # to prove a turn that an operator asked for
PERIOD, GENESIS = 3, 1692803367     # drand quicknet's
CHAIN = "52db9ba70e0cc0f6eaf7803dd07447a1f5477735fd3f661792ba94600c84e971"
DRAND = ("https://api.drand.sh", "https://drand.cloudflare.com")
TURN_S = 300                # for a whole turn of the bot's
GAMES, UPLOADS = 20, 60     # a day, for one bot. Rated games have a lower limit, with those that we schedule (refuses())
AT_ONCE = 8                 # games being played, of all bots
BODY = 4096                 # an action is under 1 KB, its path included
RATE, BURST = 20, 60        # requests a second for one bot, and how many it may save up
SEATS = ("101", "102")
MAP = (15, 9)               # the map of every proof game: the referee's start.json
STOPS = 2                   # games of one bot that the referee didn't finish before it begins no more with that referee
OPPONENT = ("greedy", "Greedy")    # as the ratings name it, and as the record does


def readable(action):
    """Whether an answer is of a form that the referee can read: plain values, a few levels deep, and every square on the map."""
    def plain(v, deep):
        if isinstance(v, dict):
            return deep > 0 and all(plain(k, 0) and plain(x, deep - 1) for k, x in v.items())
        if isinstance(v, list):
            return deep > 0 and all(plain(x, deep - 1) for x in v)
        if isinstance(v, str):
            return not any("\ud800" <= c <= "\udfff" for c in v)
        return v is None or isinstance(v, bool) or isinstance(v, int) and abs(v) < 2 ** 53 or isinstance(v, float) and math.isfinite(v)

    def square(p):
        return isinstance(p, list) and len(p) == 2 and all(type(n) is int and 0 <= n < size for n, size in zip(p, MAP))
    return plain(action, 4) and (not isinstance(path := action.get("path"), list) or all(map(square, path)))


def secret_hash(secret):
    return hashlib.sha256(secret).hexdigest()


def seed(secret, randomness, rnd, game):
    """The game's dice: (the seed, 64 hex digits; the record's "draw", which says where it comes from), as libaw-arena's crates/dice and docs/observations.md
    have it. secret: 32 bytes, ours, committed to first; randomness: hex, of the round rnd named with it."""
    name = f"proof-game/{game}"
    return hashlib.sha256(f"libaw-arena/draw/{secret.hex()}/{randomness}/{name}".encode()).hexdigest(), {
        "secret": secret.hex(), "secret_sha256": secret_hash(secret), "chain": CHAIN, "round": rnd, "randomness": randomness, "name": name}


def draw_round(published_at, wait_s=None):
    """The drand quicknet round that draws the turns of a game whose record was published then (unix seconds): the first one
    at least that much later. Round n is out at GENESIS + (n - 1) * PERIOD."""
    return -int((GENESIS - published_at - (RULES["wait_s"] if wait_s is None else wait_s)) // PERIOD) + 1


def draw(randomness, game, record_sha256, seat, turns, rules=RULES):
    """Which of a seat's turns (their numbers in the record) must be proven: the lowest hashes. All of them if there are few."""
    def rank(t):
        return hashlib.sha256(f"libaw-arena/proof-turn/{randomness}/{game}/{record_sha256}/{seat}/{t}".encode()).digest()
    return sorted(sorted(turns, key=rank)[:rules["turns"]])


def caught(turns, swapped, rules=RULES, games=1):
    """The chance that at least one swapped turn is drawn, over `games` won games of `turns` turns with `swapped` in each."""
    n = min(rules["turns"], turns)
    return 1 - (comb(turns - swapped, n) / comb(turns, n)) ** games


class No(Exception):
    def __init__(self, status, code, why):
        super().__init__(why)
        self.status, self.code = status, code


class Table:
    """A game being played: the referee's process and the seat's open question."""

    def __init__(self, game, bot, proc):
        self.game, self.bot, self.proc = game, bot, proc
        self.ask, self.turn, self.turn_ends, self.moves, self.saved = None, None, None, [], 0
        self.head = {}      # the referee's first line, but for the moves
        self.lock = asyncio.Lock()


class ProofGames:
    def __init__(self, store, bots, proofs, commitment, tester=lambda bot: False, ready=lambda: True, may=lambda bot: True, rates=lambda bot: True, refuses=lambda bot: None, clock=time.time, log=print, on=OPEN, referee=None, opponent=None, rated=None, drand=None):
        """tester(bot): whether it may play in the trial. ready(): whether this relay may change anything (it leads). may(bot): whether it's its owner's bot in rated games. rates(bot): whether a game that it begins now counts for its rating. commitment(bot): what the bot is entered with now, or None. rated(bot id, game, opponent, "win" | "draw" | "loss"): awaited once such a game is settled.
        drand(round): its randomness (hex), or None while it isn't out."""
        self.bin = referee or os.environ.get("PROOF_REFEREE_BIN", "")
        self.opponent = opponent or str(Path(__file__).parent / "proof-opponent.wasm")
        self.store, self.bots, self.proofs, self.commitment, self.tester, self.ready, self.may, self.rates, self.refuses = store, bots, proofs, commitment, tester, ready, may, rates, refuses
        self.clock, self.log, self.rated, self.drand = clock, log, rated, drand or self._drand
        self.on = on in ("1", "trial") and proofs.on and bool(self.bin)
        self.trial = on == "trial"
        self.doc, self.tables, self.checking, self.budget = {"beat": 0, "bots": {}, "games": {}}, {}, set(), {}
        self.lock = asyncio.Lock()

    # ---------- storage ----------

    def load(self):
        raw = self.store.read(NAME)
        if raw:
            self.doc = json.loads(raw)

    async def _io(self, f, *a):
        return await asyncio.get_running_loop().run_in_executor(None, f, *a)

    async def _save(self):
        async with self.lock:
            await self._io(self.store.write, NAME, json.dumps(self.doc))

    async def _file(self, game, doc=None):
        name = f"playtest/proof-games/{game}.json"
        if doc is not None:
            return await self._io(self.store.write, name, json.dumps(doc))
        return json.loads(await self._io(self.store.read, name) or "{}")

    def _of(self, bot):
        b = self.doc["bots"].setdefault(bot["id"], {"day": None, "games": 0, "uploads": 0, "list": []})
        if b["day"] != (d := P.today(int(self.clock()))):
            b.update(day=d, games=0, uploads=0)
        return b

    def today(self, bot_id):
        """How many games it began today."""
        b = self.doc["bots"].get(bot_id)
        return b["games"] if b and b["day"] == P.today(int(self.clock())) else 0

    def playing(self, bot_id):
        b = self.doc["bots"].get(bot_id)
        return bool(b and b["list"] and self.doc["games"][b["list"][-1]]["state"] == "playing")

    def _game(self, bot, game):
        g = self.doc["games"].get(game) if isinstance(game, str) else None
        if not g or g["bot"] != bot["id"]:      # another bot's game answers as one that doesn't exist
            raise No(404, "no_game", "Your bot has no such game.")
        return g

    # ---------- playing ----------

    async def begin(self, bot, file=None):
        """file: the commitment of the author's file, so that nobody plays a game with one they can't prove it with."""
        b = self._of(bot)
        last = self.doc["games"].get(b["list"][-1]) if b["list"] else None
        if last and last["state"] == "playing":
            return await self.seat(bot)
        if last and last["state"] in ("drawing", "due"):
            raise No(409, "proofs_due", f"Prove the turns of {b['list'][-1]} first: zk-bot prove.")
        c = self.commitment(bot)
        if not c:
            raise No(409, "not_entered", "Enter your bot with proofs at battlelab.tv/bots first.")
        if not self.may(bot):
            raise No(409, "not_rated", "Turn on rated games for this bot at battlelab.tv/bots first.")
        if file not in (None, c):
            raise No(409, "other_file", "This module and salt aren’t the bot you entered. Play with the files you entered, or enter this one at battlelab.tv/bots.")
        if self._stopped(b):
            raise No(409, "paused", "Our referee couldn’t finish your bot’s last games, so its games with proofs are paused until we fix that. None of them counted.")
        why = self.refuses(bot)
        if why == "day":
            raise No(429, "enough_today", "Your bot has played its rated games for today. Try again after 00:00 UTC.")
        if why == "playing":
            raise No(409, "in_game", "Your bot is playing another rated game. Begin this one when that is over.")
        if b["games"] >= GAMES:
            raise No(429, "enough_today", f"{GAMES} games a day. Try again after 00:00 UTC.")
        if sum(g["state"] == "playing" for g in self.doc["games"].values()) >= AT_ONCE:
            raise No(503, "full", "Every table is taken. Try again in a few minutes.")
        b["games"] += 1
        game, secret, now = "proof-" + secrets.token_hex(6), secrets.token_bytes(32), self.clock()
        self.doc["games"][game] = g = {"bot": bot["id"], "name": bot["name"], "opponent": OPPONENT[0], "seat": SEATS[len(b["list"]) % 2], "commitment": c, "program": PROGRAM,
                                       "secret_sha256": secret_hash(secret), "round": draw_round(now, 3), "at": int(now), "state": "playing", "result": None, "rates": bool(self.rates(bot)), "counted": False,
                                       "turns": [], "proven": [], "drawn": [], "draw_round": None, "due": None, "why": None, "ended": None, "missed": False, "missed_at": None, "asked": {}, "record_sha256": None}
        b["list"].append(game)
        await self._file(game, {"secret": secret.hex(), "moves": []})
        await self._save()
        return self._waiting(game, g)

    def _waiting(self, game, g):
        return {"state": "waiting", "game": game, "seat": g["seat"], "opponent": OPPONENT[1], "secret_sha256": g["secret_sha256"], "round": g["round"]}

    async def _table(self, bot, game, g):
        """The game's table, set up (again, after a restart) once its round is out; None before."""
        t = self.tables.get(game)
        if t:
            return t
        f = await self._file(game)
        if "randomness" not in f:
            rnd = await self.drand(g["round"])
            if not rnd:
                return None
            f["randomness"] = rnd
            await self._file(game, f)
        if game in self.tables:     # another request was faster
            return self.tables[game]
        proc = await self._referee()
        if game in self.tables:
            proc.kill()
            return self.tables[game]
        t = self.tables[game] = Table(game, g["bot"], proc)
        other = SEATS[1 - SEATS.index(g["seat"])]
        t.moves = list(f["moves"])
        t.saved = len(t.moves)
        dice, draw_ = seed(bytes.fromhex(f["secret"]), f["randomness"], g["round"], game)
        async with t.lock:
            t.head = {"game": game, "seed": dice, "draw": draw_, "seats": {
                g["seat"]: {"kind": "proofs", "name": g["name"], "commitment": g["commitment"], "program": g["program"]},
                other: {"kind": "open", "name": OPPONENT[1], "sha256": hashlib.sha256(Path(self.opponent).read_bytes()).hexdigest()}}}
            await self._hear(t, g, {**t.head, "moves": t.moves})
        return t

    async def _referee(self):
        return await asyncio.create_subprocess_exec(self.bin, "play", self.opponent, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, limit=32 << 20,
                                                    env={"PATH": "/usr/bin:/bin"})

    async def _say(self, t, line):
        t.proc.stdin.write(json.dumps(line).encode() + b"\n")
        await t.proc.stdin.drain()
        return json.loads(await asyncio.wait_for(t.proc.stdout.readline(), 60))

    async def _again(self, t):
        """The referee stopped after the seat's last answer: a new one plays the game so far. If it stops there too and the answer isn't readable(), that
        answer counts as no action. Any other stop is our fault, and nobody's loss: None."""
        answer = t.moves[-1]
        for action in (answer,) if readable(answer) else (answer, None):
            if t.proc.returncode is None:
                t.proc.kill()
            t.moves[-1], t.proc = action, await self._referee()
            try:
                return await self._say(t, {**t.head, "moves": t.moves})
            except Exception as e:
                self.log(f"proof games: {t.game}: the referee failed again: {type(e).__name__}")
        t.moves[-1] = answer

    async def _hear(self, t, g, line):
        """Sends the referee a line and takes its next: a question for the seat, or the record. In t.lock."""
        try:
            said = await self._say(t, line)
        except Exception as e:
            self.log(f"proof games: {t.game}: the referee failed: {type(e).__name__}")
            said = await self._again(t) if "action" in line else None
        if not said:        # our failure: the game counts for nobody
            return await self._void(t, g, self._build() if "action" in line else None)
        if "record" in said:
            return await self._ended(t, g, said["record"])
        t.ask = said
        if t.turn != said["day"]:
            t.turn, t.turn_ends = said["day"], self.clock() + TURN_S
            if len(t.moves) > t.saved:      # once a turn: after a restart the kit answers the rest again, the same way
                f = await self._file(t.game)
                await self._file(t.game, {**f, "moves": t.moves})
                t.saved = len(t.moves)

    async def _void(self, t, g, referee=None):
        """Our fault. The whole input is kept. referee: the one that stopped after an answer. A bot with STOPS such games begins no more until there is another."""
        self._clear(t)
        g.update(state="done", result="void", why="the referee failed", ended=int(self.clock()), referee=referee)
        self.log(f"proof games: ALERT: {t.game} of {g['bot']} is void: the referee stopped at move {len(t.moves)}; its input is kept")
        try:
            await self._file(t.game, {**await self._file(t.game), "moves": t.moves})
        finally:
            await self._save()

    def _build(self):
        """Which referee this relay has."""
        return hashlib.sha256(Path(self.bin).read_bytes()).hexdigest()

    def _stopped(self, b):
        by = [g["referee"] for x in b["list"] if (g := self.doc["games"].get(x)) and g.get("referee")]
        return len(by) >= STOPS and by.count(self._build()) >= STOPS

    def _clear(self, t):
        self.tables.pop(t.game, None)
        if t.proc.returncode is None:
            t.proc.kill()

    async def _ended(self, t, g, record):
        """The table stays until the game is over in our books: a request meanwhile would set up another, and play on from the moves saved."""
        try:
            await self._settle(t, g, record)
        finally:
            self._clear(t)

    async def _settle(self, t, g, record):
        f = await self._file(t.game)
        doc = {"secret": f["secret"], "round": g["round"], "randomness": f["randomness"], "record": record}
        await self._file(t.game, doc)
        won, now = record["result"]["winners"], self.clock()
        result = "draw" if not won else "win" if won == [g["seat"]] else "loss"
        g.update(result=result, why=record["result"]["reason"], ended=int(now), turns=await self._turns(t.game, g["seat"]),
                 record_sha256=hashlib.sha256(json.dumps(record, sort_keys=True, separators=(",", ":")).encode()).hexdigest())
        if result == "loss":
            g["state"] = "done"
        else:
            g.update(state="drawing", draw_round=draw_round(now))
        await self._save()
        self.log(f"proof games: {t.game}: {g['name']} {result} ({g['why']})")
        if result == "loss":
            await self._count(t.game, g, "loss")

    async def _count(self, game, g, result):
        """A game that is settled goes to the ratings, once."""
        if self.rated and not g["counted"] and g.get("rates", True):
            await self.rated(g["bot"], game, g["opponent"], result)
        g["counted"] = True
        await self._save()

    async def _tool(self, *args):
        p = await asyncio.create_subprocess_exec(self.bin, *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, env={"PATH": "/usr/bin:/bin"})
        try:
            out, err = await asyncio.wait_for(p.communicate(), 60)
        except asyncio.TimeoutError:
            p.kill()
            raise
        if p.returncode:
            raise RuntimeError(err.decode(errors="replace")[-200:])
        return json.loads(out)

    async def _turns(self, game, seat, *more):
        with tempfile.NamedTemporaryFile("w", suffix=".json") as f:
            json.dump((await self._file(game))["record"], f)
            f.flush()
            return await self._tool("turns", f.name, seat, *more)

    def _playing(self, bot):
        b = self._of(bot)
        game = b["list"][-1] if b["list"] else None
        g = self.doc["games"].get(game)
        return (game, g) if g and g["state"] == "playing" else (None, None)

    async def seat(self, bot):
        game, g = self._playing(bot)
        if not g:
            return {"state": "none"}
        t = await self._table(bot, game, g)
        if not t:
            return self._waiting(game, g)
        async with t.lock:
            await self._late(t, g)
            return self._said(t, g)

    def _said(self, t, g):
        if g["state"] != "playing":
            return {**self._line(t.game, g), "state": "over"}
        return {"state": "playing", "game": t.game, "seat": g["seat"], "n": t.ask["n"], "day": t.ask["day"], "view": t.ask["view"], "turn_ends": int(t.turn_ends * 1000)}

    async def _late(self, t, g):
        if g["state"] == "playing" and self.clock() > t.turn_ends:
            await self._hear(t, g, {"lost": "no answer"})

    async def answer(self, bot, body):
        if set(body) != {"game", "n", "action"} or type(body["n"]) is not int or not isinstance(body["action"], (dict, type(None))):
            raise No(400, "bad_request", "Send game, n and action.")
        g = self._game(bot, body["game"])
        t = self.tables.get(body["game"])
        if not t:
            return await self.seat(bot)     # after a restart, or over
        async with t.lock:
            await self._late(t, g)
            # An answer to another question isn't played: the reply says what is asked now.
            if g["state"] == "playing" and body["n"] == t.ask["n"]:
                t.moves.append(body["action"])
                await self._hear(t, g, {"n": body["n"], "action": body["action"]})
            return self._said(t, g)

    # ---------- proving ----------

    def _line(self, game, g):
        def own(k):
            a, proven = g["asked"].get(str(k)) or {}, k in g["proven"]
            due = None if proven else g["due"] if g["state"] == "due" and k in g["drawn"] else a["due"] if a.get("state") == "due" else None
            return {"turn": k, "drawn": k in g["drawn"], "asked": bool(a), "proven": proven, "due": due and due * 1000}
        return {"game": game, "state": g["state"], "seat": g["seat"], "opponent": OPPONENT[1], "result": g["result"], "missed": g["missed"], "why": g["why"], "commitment": g["commitment"], "turns": [own(k) for k in g["turns"]],
                "draw_round": g["draw_round"], "due": g["due"] and g["due"] * 1000, "record": f"/playtest/api/proof-games/{game}.json"}

    def games(self, bot):
        return {"games": [self._line(k, self.doc["games"][k]) for k in self._of(bot)["list"][::-1] if self.doc["games"][k]["state"] != "playing"][:50]}

    def owed(self, bot_id):
        """The turns its author has to prove, for their card on /bots, the most urgent first."""
        x = self.doc["bots"].get(bot_id) or {"list": ()}
        lines = [self._line(k, self.doc["games"][k]) for k in x["list"]]
        return sorted(({"game": l["game"], "turn": t["turn"], "asked": t["asked"], "due": t["due"] // 1000} for l in lines for t in l["turns"] if t["due"]), key=lambda t: t["due"])

    def _turn(self, bot, game, turn):
        g = self._game(bot, game)
        if g["state"] == "playing" or not (turn or "").isdigit() or int(turn) not in g["turns"]:
            raise No(404, "no_turn", "That game has no such turn of your bot’s.")
        return g, int(turn)

    async def turn(self, bot, game, turn):
        g, k = self._turn(bot, game, turn)
        return await self._turns(game, g["seat"], g["commitment"], g["program"], str(k))

    async def proof(self, bot, game, turn, raw):
        g, k = self._turn(bot, game, turn)
        if k in g["proven"]:
            raise No(409, "already_used", CODES["already_used"])
        b = self._of(bot)
        if b["uploads"] >= UPLOADS:
            raise No(429, "enough_today", f"{UPLOADS} uploads a day. Try again after 00:00 UTC.")
        if bot["id"] in self.checking:
            raise No(409, "checking", "A proof is being checked. Wait for the result.")
        self.checking.add(bot["id"])
        b["uploads"] += 1
        try:
            in_time = g["state"] == "due" and self.clock() < g["due"]
            asked = g["asked"].get(str(k))
            asked = asked if asked and asked["state"] == "due" and self.clock() < asked["due"] else None
            code = await self.proofs.check_turn(await self.turn(bot, game, turn), raw)
            if code == "checker_down":
                b["uploads"] -= 1
                hour = int(self.clock()) + 3600     # our doing: at least an hour more
                if in_time:
                    g["due"] = max(g["due"], hour)
                if asked:
                    asked["due"] = max(asked["due"], hour)
            elif code is None:
                g["proven"] = sorted({*g["proven"], k})
                if asked:
                    asked["state"] = "proven"
            self.log(f"proof games: {game} turn {k}: {code or 'proven'}")
            await self._save()
            if code is None and in_time:
                await self._proven(game, g)
        finally:
            self.checking.discard(bot["id"])
        if code:
            raise No(400 if code != "checker_down" else 503, code, CODES[code])
        return {"ok": True, **self._line(game, g)}

    async def ask(self, game, turn, by):
        """An operator wants a proof of this turn. ValueError says why not."""
        g = self.doc["games"].get(game)
        if not g or g["state"] != "done" or g["result"] == "void":
            raise ValueError("Only a finished game's turns can be asked for, once its drawn turns are settled.")
        if not str(turn).isdecimal() or int(turn) not in g["turns"]:
            raise ValueError(f"Its bot's turns are {', '.join(map(str, g['turns']))}.")
        k = str(int(turn))
        if int(k) in g["proven"]:
            raise ValueError(f"Turn {k} is proven already.")
        if k in g["asked"]:
            raise ValueError(f"Turn {k} was asked for already.")
        now = int(self.clock())
        g["asked"][k] = {"by": by, "at": now, "due": now + RULES["asked_hours"] * 3600, "state": "due"}
        await self._save()
        self.log(f"proof games: {game}: {by} asked for turn {k}")

    def admin(self, bot_id):
        """A bot's finished games for the operators' page, newest first."""
        x = self.doc["bots"].get(bot_id) or {"list": ()}
        return [{"game": k, **{f: self.doc["games"][k][f] for f in ("at", "opponent", "result", "turns", "drawn", "proven", "asked", "missed", "state", "commitment")}}
                for k in x["list"][::-1] if self.doc["games"][k]["state"] != "playing"][:20]

    async def _proven(self, game, g):
        if g["state"] == "due" and set(g["drawn"]) <= set(g["proven"]):
            g["state"] = "done"
            await self._count(game, g, g["result"])

    async def tick(self):
        """Draws turns, ends games whose bot is gone and closes those whose time is up."""
        now = self.clock()
        gap = now - self.doc["beat"] if self.doc["beat"] else 0
        open_ = [(k, g) for k, g in self.doc["games"].items() if g["state"] != "done" or not g["counted"] and g["result"] != "void" or self._asked(g)]
        if gap > 600:       # we were away: nobody could upload, so every deadline moves by as long
            for _, g in open_:
                if g["due"]:
                    g["due"] += int(gap)
                for a in self._asked(g):
                    a["due"] += int(gap)
        if open_ and gap > 60 or not self.doc["beat"]:
            self.doc["beat"] = int(now)
            await self._save()
        for game, g in open_:
            if late := [a for a in self._asked(g) if now >= a["due"]] if g["bot"] not in self.checking else None:
                for a in late:
                    a["state"] = "missed"
                g.update(missed=True, missed_at=int(now))
                self.log(f"proof games: {game}: {g['name']} didn't prove a turn that was asked for")
                await self._save()
            if g["state"] == "playing":
                t = self.tables.get(game)
                if t:
                    async with t.lock:
                        await self._late(t, g)
                elif now > g["at"] + 3600:      # never sat down, or not since a restart
                    if await self._table(None, game, g) is None:
                        g.update(state="done", result="void", why="its dice never came", ended=int(now))
                        await self._save()
            elif g["state"] == "drawing":
                rnd = await self.drand(g["draw_round"])
                if rnd:
                    g.update(state="due", drawn=draw(rnd, game, g["record_sha256"], g["seat"], g["turns"]), due=int(max(now, GENESIS + (g["draw_round"] - 1) * PERIOD)) + RULES["hours"] * 3600)
                    await self._save()
                    await self._proven(game, g)     # its author may have proven every turn by now
            elif g["state"] == "due" and now >= g["due"] and g["bot"] not in self.checking:
                g.update(state="done", missed=True, missed_at=int(now))
                self.log(f"proof games: {game}: {g['name']} didn't prove {g['result']}")
                await self._count(game, g, "loss")
            elif g["state"] == "done" and not g["counted"]:      # settled, but the ratings didn't take it
                await self._count(game, g, "loss" if g["missed"] else g["result"])

    @staticmethod
    def _asked(g):
        return [a for a in g["asked"].values() if a["state"] == "due"]

    async def loop(self, every=5):
        while True:
            try:
                await self.tick()
            except Exception as e:
                self.log(f"proof games: {type(e).__name__}: {str(e)[:200]}")
            await asyncio.sleep(every)

    @staticmethod
    def held(g):
        """Whether the game counts for the badge: its drawn turns proven in time, or every turn at any time. A missed deadline isn't undone."""
        every = set(g["turns"]) <= set(g["proven"])
        return bool(g["turns"]) and not g["missed"] and (every or bool(g["drawn"]) and set(g["drawn"]) <= set(g["proven"]))

    def badge(self, bot_id):
        """{"proven", "asked", "missed"} for a bot with the Proofs badge, else None. proven and asked: the random turns since its last missed game."""
        b, x = self.bots.bots.get(bot_id), self.doc["bots"].get(bot_id)
        c = b and self.commitment(b)
        if not c or not x:
            return None
        run, turns = 0, 0
        games = [g for g in (self.doc["games"][k] for k in x["list"]) if g["commitment"] == c]
        missed = sum(g["missed"] for g in games)
        last = max((g["missed_at"] for g in games if g["missed"]), default=0)
        for g in games:
            if g["at"] >= last and g["state"] == "done" and g["result"] != "void" and self.held(g):
                run, turns = run + 1, turns + len(g["drawn"] or g["turns"])
        return {"proven": turns, "asked": turns, "missed": missed} if run >= RULES["icon"] else None

    async def _drand(self, n):
        """A round's randomness, from the first server that has it. The round must be the hash of its signature, and anyone can check
        the signature itself: the record names the round."""
        if self.clock() < GENESIS + (n - 1) * PERIOD:
            return None
        for url in DRAND:
            try:
                async with ClientSession(timeout=ClientTimeout(total=5)) as http, http.get(f"{url}/{CHAIN}/public/{n}") as r:
                    d = json.loads(await r.content.read(4096)) if r.status == 200 else {}
                if d.get("round") == n and hashlib.sha256(bytes.fromhex(d["signature"])).hexdigest() == d["randomness"]:
                    return d["randomness"]
            except Exception:
                continue
        return None

    # ---------- routes ----------

    def _pace(self, bot):
        left, at = self.budget.get(bot["id"], (BURST, 0))
        now = self.clock()
        left = min(BURST, left + max(0, now - at) * RATE) if at else BURST
        if left < 1:
            raise No(429, "slow_down", "Too many requests.")
        self.budget[bot["id"]] = (left - 1, now)

    async def _body(self, r, most, kind):
        if r.content_type != kind:
            raise No(415, "bad_request", f"Send {kind}.")
        if (r.content_length or 0) > most:
            raise No(413, "too_big", "Too big.")
        raw = bytearray()
        async for chunk in r.content.iter_chunked(65536):
            raw += chunk
            if len(raw) > most:
                raise No(413, "too_big", "Too big.")
        return bytes(raw)

    def open_to(self, bot):
        return bool(self.on and (not self.trial or bot and self.tester(bot)))

    async def handle(self, r):
        h = {"Cache-Control": "no-store"}
        try:
            auth = r.headers.get("Authorization", "")
            bot = await self.bots.by_key(auth[7:]) if self.on and auth.startswith("Bearer ") else None
            if not self.open_to(bot):
                raise No(404, "not_open", "Games with proofs aren’t open yet.")
            if not bot:
                raise No(401, "bad_key", "That isn’t a bot’s key.")
            self._pace(bot)
            if not self.ready():
                raise No(503, "starting", "Battle Lab is starting. Try again in a moment.")
            what, q = (r.method, r.path[len(PREFIX):].strip("/")), r.query
            if what == ("POST", "game"):
                out = await self.begin(bot, q.get("commitment"))
            elif what == ("GET", "seat"):
                out = await self.seat(bot)
            elif what == ("POST", "seat"):
                try:
                    body = json.loads(await self._body(r, BODY, "application/json"))
                except (ValueError, RecursionError):
                    body = None
                if not isinstance(body, dict):
                    raise No(400, "bad_request", "Send a JSON object.")
                out = await self.answer(bot, body)
            elif what == ("GET", "games"):
                out = self.games(bot)
            elif what == ("GET", "turn"):
                out = await self.turn(bot, q.get("game"), q.get("turn"))
            elif what == ("POST", "proof"):
                self._turn(bot, q.get("game"), q.get("turn"))       # before reading a file that is for nothing
                out = await self.proof(bot, q.get("game"), q.get("turn"), await self._body(r, MAX_BYTES, "application/octet-stream"))
            else:
                raise No(404, "no_route", "There is nothing here.")
            return web.json_response(out, headers=h)
        except No as e:
            return web.json_response({"error": {"code": e.code, "message": str(e)}}, status=e.status, headers=h)
        except Exception as e:
            self.log(f"proof games: {r.method} {type(e).__name__}: {str(e)[:200]}")
            return web.json_response({"error": {"code": "our_fault", "message": "That didn’t work on our side. Try again."}}, status=503, headers=h)

    async def public(self, r):
        g = self.doc["games"].get(r.match_info["game"])
        if not self.on or not g or g["state"] == "playing" or g["result"] == "void":
            return web.json_response({"error": "no such game"}, status=404)
        keep = ("name", "opponent", "seat", "commitment", "program", "secret_sha256", "round", "result", "why", "turns", "drawn", "proven", "missed", "draw_round", "due", "record_sha256")
        asked = {k: {f: a[f] for f in ("at", "due", "state")} for k, a in g["asked"].items()}      # not who asked
        return web.json_response({"game": r.match_info["game"], **{k: g[k] for k in keep}, "asked": asked, **await self._file(r.match_info["game"])})


def routes(app):
    """app["proof_games"]'s. Before the bot API's own routes, which take everything under /playtest/api/bot/v1."""
    async def seat(r):
        return await app["proof_games"].handle(r)

    async def record(r):
        return await app["proof_games"].public(r)
    app.router.add_route("*", PREFIX + "/{what}", seat)
    app.router.add_get("/playtest/api/proof-games/{game}.json", record)
