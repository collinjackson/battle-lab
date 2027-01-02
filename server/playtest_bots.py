"""Outside bots in map playtests (docs/playtest-bots.md), credits for bigger runs, and the monthly
compute cap. server/playtest.py keeps the queue and the report; this module adds:

Registry (store playtest/bots.json, written only by the operator):
  {"bots": {NAME: {"name", "author", "link", "awbw" (optional: its AWBW username, linked from reports), "endpoint", "version", "enabled", "hidden", "think_ms",
                    "reply": "act", "token_secret", "arena" (false unless the author lets it play
                    Arena games: server/arena_schedule.py),
                    "label", "note", "license" (optional public name, form note, license),
                    "free_games", "credit_per_game" (optional: its runs' own price),
                    "rules": {"max_side", "max_area", "fog", "funds": [..], "cos": [..] | null},
                    "caps": {"at_once", "per_day"}}},
   "usage": {"day": "YYYY-MM-DD", "games": {NAME: n}}, "played": {NAME: games finished}}
  "playtests": "owner": only its owner and the operator may pick it for a playtest (absent: anyone may). Unlike a hidden bot's, its page, rating
  and rated games stay public.
  "hidden": true keeps an enabled bot off the public list and out of everyone's playtests but its owner's and the
  operator's (a bot being set up). A playtest may name a registered bot ("bot": NAME in POST /playtest/api/new); both seats are that
  bot (mirrored, as with the built-in one). Only playtests inside the bot's rules are accepted, and the
  page offers a bot only for those. The bot's bearer token is in Secret Manager (`token_secret`, in
  the relay's project, PLAYTEST_BOT_SECRET_PROJECT) and is read by the relay at run time, never kept in
  the store, the repo, the page or a log. PLAYTEST_BOT_TOKEN_<NAME> (upper case, - as _) overrides it
  (local runs and tests).

HostedRunner (the relay itself, on the lease holder): claims a hosted-bot game when the bot is under
its caps and its GET /health answers, then runs libaw's referee (`awbw-replay --match`) with both
seats as HTTP agents on this relay's own loopback (POST /playtest/hosted/KEY/act, KEY a random secret
per game). Each request is turned into act v1 (libaw-arena docs/act-v1.md) and sent to the bot's
ENDPOINT/act with its token; the reply goes back to the referee, which checks it against the legal
actions of the seat's view. As in act v1: an error status, a reply that isn't an action or no reply
within think_ms + GRACE_S ends the bot's turn and counts as a strike; the game goes on. An illegal
action is a strike too, but the turn goes on (MATCH_ILLEGAL_WAITS): an illegal move's unit waits, any
other illegal action is ignored and the bot is asked again, and the 6th in a turn ends it. MAX_ERRORS failed calls in a row (the bot is down) stop the game, which goes back in the queue
(playtest.TRIES). Waiting on the bot costs no CPU: the referee blocks on a socket and the relay awaits.

"mode" is "hosted" (as above), "connect" (the author's worker polls) or "session" (server/bot_api.py,
docs/bot-api.md: the bot reads its position and picks from the legal actions offered).

Credits (store playtest/credits.json, keyed by Twitch login, lower case): granted by the operator only
(POST /playtest/admin/credits, the worker token), never bought. A playtest of up to FREE_GAMES games
costs nothing; BIG_GAMES (10 to 100) cost 1 credit a game above FREE_GAMES, taken when it's asked for
and given back for games that couldn't be played. An outside bot's entry may set its own
"free_games" and "credit_per_game" (pricing(); the set keeps them in rec["pricing"]).

Compute (store playtest/compute/YYYY-MM.json): every game claimed adds its backend's estimated cost
(GAME_USD). Once the month's estimate reaches PLAYTEST_MONTHLY_USD (default 30), big runs wait in the
queue until the month (UTC) rolls over; runs of FREE_GAMES or fewer go on as before.

Operator routes (bearer EXHIBITION_TOKEN, as playtest.py's worker routes):
  GET    /playtest/admin/bots                 the registry, every field
  POST   /playtest/admin/bots                 an entry (above) to add or replace -> {"ok", "bot"}
  DELETE /playtest/admin/bots?name=NAME        remove it (its finished playtests keep their credit)
  GET    /playtest/admin/credits[?login=L]     balances
  POST   /playtest/admin/credits              {"login", "add": n, "note", "monthly": m} -> {"ok", "login", "balance", "monthly"}
                                               ("monthly": refilled to m on the first use each month, UTC; 0 stops it)
Public:
  GET    /playtest/api/bots                   {"bots": [{name, author, link, version, rules, caps, games, up}]}
"""
import asyncio, gzip, hmac, json, math, os, re, secrets, tempfile, time
from datetime import datetime, timezone
from pathlib import Path

from aiohttp import ClientSession, ClientTimeout, web

import lease
import version_notes
from bot_api import GONE

FREE_GAMES = 8
BIG_GAMES = tuple(range(10, 101, 2))   # mirrored pairs: an even number of games
MONTHLY_USD = float(os.environ.get("PLAYTEST_MONTHLY_USD", "30"))
# A game's estimated compute cost by who plays it: a Cloud Run task (2 vCPU, 1 GiB, ~20 min at
# us-central1's list price), the relay itself (already running: the referee's CPU only), the bot VM
# and the stream (already paid for).
GAME_USD = {"cloudrun": float(os.environ.get("PLAYTEST_GAME_USD_CLOUDRUN", "0.05")),
            "hosted": float(os.environ.get("PLAYTEST_GAME_USD_HOSTED", "0.002")),
            # The Arena's scheduled games (server/arena_schedule.py) run on the bot VM, already paid
            # for, but count against the cap at the VM's share of a game, so they can't run forever.
            "arena": float(os.environ.get("PLAYTEST_GAME_USD_ARENA", "0.002")),
            # Idle playtests (server/idle_playtests.py): played by the stream like the Arena's sets.
            "idle": float(os.environ.get("PLAYTEST_GAME_USD_IDLE", os.environ.get("PLAYTEST_GAME_USD_ARENA", "0.002"))),
            # The ladder's (server/ladder.py), which has its own part of Cloud Run's monthly limit.
            "ladder": float(os.environ.get("PLAYTEST_GAME_USD_LADDER", "0.01")),
            "offline": 0.0, "stream": 0.0}
# Bots whose authors agreed to playtests only: never in an Arena game, whatever their entry says.
NEVER_ARENA = re.compile(r"jugger", re.I)
# Bots shared on the promise that no bot is trained or tuned on their playtest games: every set with one
# is labeled no_train (playtest.no_train_of), whoever it plays.
NO_TRAIN = re.compile(r"jugger", re.I)
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{1,30}\Z")     # of bot_id(name)
LOGIN = re.compile(r"^[a-z0-9_]{1,40}$")
SESSION_NOTE = "Runs on its owner's computer, unranked."
MODULE_NOTE = "Open source, runs on Battle Lab."
GRACE_S = 5             # past think_ms before an answer counts as late
NO_PLACE = "no place"   # a connect-mode bot's answer when its server can't take the game after all: it is played again later
PLACES_S = 60           # how long a worker's own count of its places (places=N on its poll) stands
MAX_ERRORS = 10         # failed calls in a row (not illegal moves) that stop a game: the bot is down
GAME_TIMEOUT_S = 180 * 60
PROGRESS_S = 60
HEALTH_TTL = 60
MAX_BODY = 8 << 20
MAX_REPLY = 1 << 20
CREDIT_LOG = 20
STAR = 90000            # AWBW's power meter per star (data/cos.json PowerStars)
INCOME = {"HQ", "City", "Base", "Airport", "Port"}
FACTORIES = {"Base", "Airport", "Port"}


async def read_capped(stream, cap):
    """A body read to its end, or at most cap + 1 bytes (so a caller can tell it's too big)."""
    buf = bytearray()
    while len(buf) <= cap:
        chunk = await stream.read(65536)
        if not chunk:
            break
        buf += chunk
    return bytes(buf)


def bot_id(name):
    """A bot's name in lower case: what it is stored, looked up, compared and counted by everywhere. The name as its author
    typed it is only shown ("label"). Letters outside ASCII stay as they are, so NAME refuses them."""
    name = str(name or "")
    return name.lower() if name.isascii() else name


def today(now):
    return datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%d")


def month(now):
    return datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m")


def credit_cost(games, free=FREE_GAMES, rate=1):
    """Credits a playtest of `games` games costs: `rate` a game above `free` (a bot's own
    "free_games" and "credit_per_game"; FREE_GAMES and 1 otherwise), rounded up."""
    return max(0, math.ceil((int(games) - free) * rate - 1e-9))


def rate_text(rate):
    """ "1 credit a game", "half a credit a game", "1.5 credits a game"."""
    return "half a credit a game" if rate == 0.5 else f"{rate:g} credit{'' if rate == 1 else 's'} a game"


def pricing(entries):
    """(free games, credits a game above them) of a lineup with these outside bots' registry entries: the
    bot's own, the dearer of two, else FREE_GAMES and 1."""
    es = [e for e in entries if e]
    if not es:
        return FREE_GAMES, 1
    return min(e.get("free_games", FREE_GAMES) for e in es), max(e.get("credit_per_game", 1) for e in es)


# ---------- the registry ----------

def _int(v, lo, hi, default):
    if v is None:
        return default
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise ValueError(f"a whole number from {lo} to {hi}")
    return v


WHO = ("anyone", "owner")        # who may pick a bot for a playtest


def clean_entry(e, funds_all, cos_all, max_side, max_area, allow_http=False):
    """A registry entry, checked and filled in (ValueError with what's wrong)."""
    if not isinstance(e, dict):
        raise ValueError("an entry is a JSON object")
    typed = str(e.get("name") or "")
    name = bot_id(typed)
    if not NAME.match(name):
        raise ValueError("name: 2 to 31 letters (A to Z), digits and dashes, starting with a letter or digit")
    mode = e.get("mode", "hosted")
    if mode not in ("hosted", "connect", "session", "module"):
        raise ValueError('mode: "hosted" (an https endpoint), "connect" (the author runs tools/playtest-bot-worker.py), "session" (docs/bot-api.md) or "module" (server/modules.py)')
    ep = str(e.get("endpoint") or "").rstrip("/")
    if mode in ("connect", "session", "module"):
        ep = None
    elif not (ep.startswith("https://") or (allow_http and ep.startswith("http://"))) or len(ep) > 300:
        raise ValueError("endpoint: an https:// URL (its /act and /health are called)")
    link = str(e.get("link") or "")
    if link and not (link.startswith("https://") and len(link) <= 300):
        raise ValueError("link: an https:// URL")
    if mode in ("session", "module"):
        from api_bots import source_link
        link = source_link(link)
    module = e.get("module") if mode == "module" else None
    if module is not None and not re.fullmatch(r"[0-9a-f]{64}", str(module)):
        raise ValueError("module: its sha256")
    awbw = str(e.get("awbw") or "").strip()
    if awbw and not re.match(r"^[A-Za-z0-9_.-]{1,40}$", awbw):
        raise ValueError("awbw: the bot's AWBW username (its profile is linked from reports)")
    author = str(e.get("author") or "").strip()[:60]
    if not author:
        raise ValueError("author: who made the bot (shown on every report)")
    reply = e.get("reply", "act")
    if reply != "act":
        # The extension point for an AWBW-shaped reply (parse_reply): its format waits for the first
        # bot author who wants it.
        raise ValueError('reply: only "act" (act v1 actions) for now; an AWBW-shaped reply waits for its first author')
    r = e.get("rules") or {}
    if not isinstance(r, dict):
        raise ValueError("rules: an object")
    funds = r.get("funds", [1000])
    if not (isinstance(funds, list) and funds and all(f in funds_all for f in funds)):
        raise ValueError(f"rules.funds: some of {list(funds_all)}")
    cos = r.get("cos")
    if cos is not None and not (isinstance(cos, list) and cos and all(c in cos_all for c in cos)):
        raise ValueError("rules.cos: CO names from the playtest list, or null for every CO")
    if not isinstance(r.get("fog", False), bool):
        raise ValueError("rules.fog: true or false")
    if mode == "session" and (r.get("fog") or e.get("arena")):
        raise ValueError('mode "session": no fog and no Arena games yet')
    c = e.get("caps") or {}
    if not isinstance(c, dict):
        raise ValueError("caps: an object")
    try:
        rules = {"max_side": _int(r.get("max_side"), 5, max_side, max_side), "max_area": _int(r.get("max_area"), 25, max_area, max_area),
                 "fog": r.get("fog", False), "funds": sorted(funds), "cos": cos}
        caps = {"at_once": _int(c.get("at_once"), 1, 8, 1), "per_day": _int(c.get("per_day"), 1, 1000, 20)}
        if c.get("at_once_unsaid") is not None:      # its worker says how many games it has room for; this many while it doesn't
            if mode != "connect":
                raise ValueError('at_once_unsaid: only for mode "connect"')
            caps["at_once_unsaid"] = _int(c["at_once_unsaid"], 1, caps["at_once"], 1)
        think = _int(e.get("think_ms"), 100, 60000, 10000)
    except ValueError as x:
        raise ValueError(f"rules, caps and think_ms: {x}")
    if not isinstance(e.get("arena", False), bool):
        raise ValueError("arena: true or false (whether the author lets the bot play in Arena games)")
    if e.get("arena") is True and NEVER_ARENA.search(name):
        raise ValueError("arena: this bot's author agreed to playtests only")
    if mode == "module" and e.get("arena"):
        raise ValueError('mode "module": no Arena games')
    if e.get("playtests", "anyone") not in WHO:
        raise ValueError("playtests: " + " or ".join(WHO))
    label, note, lic = (str(e.get(k) or "").strip() for k in ("label", "note", "license"))
    label = label or (typed if typed != name else "")
    if len(label) > 40 or len(note) > 160 or len(lic) > 40:
        raise ValueError("label (40 characters), note (160) and license (40): shorter")
    free = e.get("free_games", FREE_GAMES)
    if isinstance(free, bool) or not isinstance(free, int) or free not in (FREE_GAMES, *BIG_GAMES):
        raise ValueError(f"free_games: {FREE_GAMES} or an even number from {BIG_GAMES[0]} to {BIG_GAMES[-1]}")
    rate = e.get("credit_per_game", 1)
    if isinstance(rate, bool) or not isinstance(rate, (int, float)) or not 0.5 <= rate <= 5 or (rate * 2) % 1:
        raise ValueError("credit_per_game: 0.5 to 5, in halves")
    secret = str(e.get("token_secret") or f"playtest-bot-{name}")
    if not re.match(r"^[A-Za-z0-9_-]{1,255}$", secret):
        raise ValueError("token_secret: a Secret Manager secret name")
    return {"name": name, "author": author, "link": link or None, "mode": mode, "endpoint": ep, "version": str(e.get("version") or "")[:40] or None,
            **({"playtests": "owner"} if e.get("playtests") == "owner" else {}), "enabled": e.get("enabled", True) is not False, "hidden": e.get("hidden") is True, "think_ms": think, "reply": "act", "token_secret": secret,
            "arena": e.get("arena") is True, **({"module": module} if mode == "module" else {}), **({"awbw": awbw} if awbw else {}),
            **({"label": label} if label else {}), **({"note": note} if note else {}), **({"license": lic} if lic else {}),
            **({"free_games": free} if free != FREE_GAMES else {}), **({"credit_per_game": rate} if rate != 1 else {}),
            # "operated": a connect-mode bot Battle Lab runs itself (e.g. on its own VM), not its author
            # (playtest.self_run: its games' seeds show from the start).
            **({"operated": True} if e.get("operated") is True and mode == "connect" else {}),
            "rules": rules, "caps": caps}


def closed(entry):
    """Whether only a bot's owner and the operator may pick it for a playtest."""
    return bool(entry.get("hidden")) or entry.get("playtests") == "owner"


def refusal(entry, rules, size, cos):
    """Why this bot can't play this playtest (a sentence), or None. rules: playtest.rules_of's;
    size: (width, height); cos: the two COs."""
    nm = entry.get("awbw") or entry.get("label") or entry["name"]
    if not entry.get("enabled"):
        return f"{nm} isn't taking playtests right now."
    if entry.get("mode") == "module" and not entry.get("module"):
        return f"{nm} hasn't passed its checks yet."
    r = entry["rules"]
    w, h = size
    if max(w, h) > r["max_side"] or w * h > r["max_area"]:
        return f"{nm} plays maps up to {r['max_side']} a side and {r['max_area']:,} tiles; this one is {w}x{h}."
    if rules.get("fog") and not r["fog"]:
        return f"{nm} doesn't play fog."
    if rules.get("funds", 1000) not in r["funds"]:
        return f"{nm} plays with funds of " + ", ".join(f"{f:,}" for f in r["funds"]) + "."
    if r["cos"] is not None and any(c not in r["cos"] for c in cos):
        return f"{nm} plays " + ", ".join(r["cos"]) + "."
    return None


def arena_ok(entry):
    """Whether a registered bot may play Arena games: enabled, not hidden (a bot being set up), and its
    entry says "arena": true (the author's explicit permission; false unless set). Never a bot named in
    NEVER_ARENA."""
    return bool(entry and entry.get("enabled") and not entry.get("hidden") and entry.get("arena") is True
                and not NEVER_ARENA.search(str(entry.get("name") or "")))


def public_credit(entry):
    """credit_of() for everyone to read: without a release's tag that isn't fit to show."""
    return {**(c := credit_of(entry)), "version": version_notes.fit(c["version"])}


def credit_of(entry):
    """What a playtest keeps of the bot that played it (its report's credit). A bot API bot's source link isn't kept: it is
    its owner's to change (playtest.SOURCES)."""
    return {**{k: entry.get(k) for k in ("name", "author", "link", "version")}, **({"link": None} if entry.get("mode") == "session" else {}),
            **{k: entry[k] for k in ("awbw", "label", "license") if entry.get(k)}, **({"session": True} if entry.get("mode") == "session" else {}),
            **({"module": entry["module"]} if entry.get("module") else {})}


class Registry:
    def __init__(self, store, funds_all, cos_all, max_side, max_area, clock=time.time, log=print, allow_http=None):
        self.store, self.clock, self.log = store, clock, log
        self.funds_all, self.cos_all, self.max_side, self.max_area = funds_all, cos_all, max_side, max_area
        self.allow_http = os.environ.get("PLAYTEST_BOTS_ALLOW_HTTP") == "1" if allow_http is None else allow_http
        self.doc = {"bots": {}, "usage": {}, "played": {}}
        self.health = {}   # name -> (checked at, up)
        self.modules_open = lambda: False   # whether bots that run here may play now (modules.Modules.open)
        self.session_state = lambda name: "down"   # a session bot's "up", "down" or "off" (bot_api.BotApi.state)

    def load(self):
        try:
            d = json.loads(self.store.read("playtest/bots.json") or "null")
        except ValueError:
            d = None
        if isinstance(d, dict):
            self.doc = {"bots": d.get("bots") or {}, "usage": d.get("usage") or {}, "played": d.get("played") or {}}
        self._names()

    def save(self):
        self.store.write("playtest/bots.json", json.dumps(self.doc))
        self._names()

    def _names(self):
        """Public names: each bot's AWBW username, else its label, when it has one (playtest.OUTSIDE_NAMES)."""
        import playtest
        playtest.OUTSIDE_NAMES.clear()
        playtest.OUTSIDE_NAMES.update({n: e.get("awbw") or e["label"] for n, e in self.doc["bots"].items()
                                       if isinstance(e, dict) and (e.get("awbw") or e.get("label"))})
        playtest.SOURCES.clear()
        playtest.SOURCES.update({n: e["link"] for n, e in self.doc["bots"].items() if isinstance(e, dict) and e.get("mode") == "session" and e.get("link")})
        playtest.OPERATED.clear()
        playtest.OPERATED.update(n for n, e in self.doc["bots"].items() if isinstance(e, dict) and e.get("operated"))

    def get(self, name):
        return self.doc["bots"].get(bot_id(name))

    def check(self, e):
        return clean_entry(e, self.funds_all, self.cos_all, self.max_side, self.max_area, self.allow_http)

    def upsert(self, e):
        entry = self.check(e)
        self.doc["bots"][entry["name"]] = entry
        self.save()
        self.log(f"playtest bots: {entry['name']} registered ({entry['author']})")
        return entry

    def rename(self, name, to):
        """A bot's entry, today's games and games played under its new name. The old entry stays, turned off, for the
        credit in its old playtests, and so does the old name's count for the day: a bot given that name starts from it."""
        e = self.doc["bots"].get(name)
        if e:
            new = self.check({k: v for k, v in {**e, "name": to}.items() if k != "token_secret"})
            self.doc["bots"].update({to: new, name: {**e, "enabled": False}})
        g = self.doc["usage"].get("games") or {}
        if name in g:
            g[to] = max(g[name], g.get(to, 0))
        self.doc["played"].pop(to, None)
        if name in self.doc["played"]:
            self.doc["played"][to] = self.doc["played"].pop(name)
        self.health.pop(to, None)
        if name in self.health:
            self.health[to] = self.health.pop(name)
        self.save()

    def remove(self, name):
        if self.doc["bots"].pop(bot_id(name), None) is None:
            return False
        self.save()
        return True

    def used_today(self, name):
        u = self.doc["usage"]
        return (u.get("games") or {}).get(name, 0) if u.get("day") == today(self.clock()) else 0

    def count_game(self, name, save=True):
        d = today(self.clock())
        if self.doc["usage"].get("day") != d:
            self.doc["usage"] = {"day": d, "games": {}}
        g = self.doc["usage"]["games"]
        g[name] = g.get(name, 0) + 1
        if save:
            self.save()

    def uncount_game(self, name):
        """A game counted that never started."""
        if self.doc["usage"].get("day") == today(self.clock()) and self.doc["usage"]["games"].get(name):
            self.doc["usage"]["games"][name] -= 1
            self.save()

    def count_played(self, name):
        self.doc["played"][name] = self.doc["played"].get(name, 0) + 1
        self.save()

    def public(self, own=()):
        """The bots anyone may pick, and the closed() ones among `own` (the asking account's)."""
        out = []
        for e in sorted(self.doc["bots"].values(), key=lambda e: e["name"]):
            if not e.get("enabled") or closed(e) and e["name"] not in own:
                continue
            h, note = self.health.get(e["name"]), e.get("note")
            up = h[1] if h else None
            if e.get("mode") == "session":
                state = self.session_state(e["name"])
                if state == "off":
                    continue
                up, note = state == "up", f"By {e['author']}. {SESSION_NOTE}"
            if e.get("mode") == "module":
                if not e.get("module"):
                    continue
                up, note = self.modules_open(), f"Submitted by {e['author']}. {MODULE_NOTE}"
            out.append({**public_credit(e), "link": e.get("link"), "rules": e["rules"], "caps": e["caps"], "games": self.doc["played"].get(e["name"], 0),
                        "up": up, **({"picks_co": True} if e.get("mode") == "session" else {}), **({"note": note} if note else {}), **({"hidden": True} if e.get("hidden") else {}), **({"playtests": "owner"} if e.get("playtests") else {}),
                        "free_games": e.get("free_games", FREE_GAMES), "credit_per_game": e.get("credit_per_game", 1)})
        return out


# ---------- tokens ----------

class Tokens:
    """A bot's bearer token: env PLAYTEST_BOT_TOKEN_<NAME>, else Secret Manager (the relay's own
    service account, from the metadata server), kept in memory for TTL seconds."""
    TTL = 600

    def __init__(self, http=None, project=None, env=None, clock=time.time):
        self.http, self.env, self.clock = http, os.environ if env is None else env, clock
        self.project = project or os.environ.get("PLAYTEST_BOT_SECRET_PROJECT") or os.environ.get("GOOGLE_CLOUD_PROJECT") or "comtower"
        self.cache = {}

    async def get(self, entry):
        v = self.env.get("PLAYTEST_BOT_TOKEN_" + entry["name"].upper().replace("-", "_"), "").strip()
        if v:
            return v
        hit = self.cache.get(entry["token_secret"])
        if hit and self.clock() - hit[0] < self.TTL:
            return hit[1]
        # Only the lease holder's runner loop sets http; any other instance may be asked too (server/lease.py).
        own = None if self.http else ClientSession(timeout=ClientTimeout(total=20))
        http = self.http or own
        old = hit[1] if hit else None   # a failed request (not a refusal) keeps the last good token
        try:
            async with http.get("http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token",
                                     headers={"Metadata-Flavor": "Google"}) as r:
                access = (await r.json())["access_token"]
            url = f"https://secretmanager.googleapis.com/v1/projects/{self.project}/secrets/{entry['token_secret']}/versions/latest:access"
            async with http.get(url, headers={"Authorization": f"Bearer {access}"}) as r:
                if r.status != 200:
                    return old if r.status == 429 or r.status >= 500 else None
                import base64
                tok = base64.b64decode((await r.json())["payload"]["data"]).decode().strip()
        except Exception:
            return old
        finally:
            if own:
                await own.close()
        if len(tok) < 16:
            return None
        self.cache[entry["token_secret"]] = (self.clock(), tok)
        return tok


# ---------- credits and the monthly cap ----------

class Credits:
    def __init__(self, store, clock=time.time):
        self.store, self.clock = store, clock

    def _doc(self):
        try:
            d = json.loads(self.store.read("playtest/credits.json") or "null")
        except ValueError:
            d = None
        return d if isinstance(d, dict) else {}

    def _topup(self, d, login):
        """A monthly allowance ("monthly": n): on the first use in a new month (UTC), the balance is
        filled back up to n (never lowered; manual grants still add on top). True if it changed d."""
        a = d.get(login)
        m = month(self.clock())
        if not a or not a.get("monthly") or a.get("topped") == m:
            return False
        a["topped"] = m
        n = max(0, int(a["monthly"]) - int(a.get("balance", 0)))
        if n:
            a["balance"] += n
            a["granted"] = a.get("granted", 0) + n
            a["log"] = (a.get("log") or [])[-(CREDIT_LOG - 1):] + [{"at": int(self.clock()), "n": n, "kind": "topup", "note": f"monthly {a['monthly']}"}]
        return True

    def balance(self, login):
        login = str(login or "").lower()
        d = self._doc()
        if self._topup(d, login):
            self.store.write("playtest/credits.json", json.dumps(d))
        return int((d.get(login) or {}).get("balance", 0))

    def set_monthly(self, login, n):
        """The monthly allowance (0 stops it); this month's top-up happens now."""
        login = str(login or "").lower()
        d = self._doc()
        a = d.setdefault(login, {"balance": 0, "granted": 0, "spent": 0, "log": []})
        a["monthly"], a["topped"] = int(n), None
        if not n:
            a.pop("monthly"); a.pop("topped")
        self._topup(d, login)
        self.store.write("playtest/credits.json", json.dumps(d))
        return a["balance"]

    def all(self):
        return self._doc()

    def _change(self, login, n, kind, note=""):
        login = str(login or "").lower()
        d = self._doc()
        self._topup(d, login)
        a = d.setdefault(login, {"balance": 0, "granted": 0, "spent": 0, "log": []})
        if n < 0 and a["balance"] + n < 0:
            return None
        a["balance"] += n
        if kind == "grant":
            a["granted"] += n
        elif kind == "spend":
            a["spent"] -= n
        elif kind == "refund":
            a["spent"] -= n
        a["log"] = (a.get("log") or [])[-(CREDIT_LOG - 1):] + [{"at": int(self.clock()), "n": n, "kind": kind, "note": str(note)[:80]}]
        self.store.write("playtest/credits.json", json.dumps(d))
        return a["balance"]

    def grant(self, login, n, note=""):
        return self._change(login, n, "grant", note)

    def spend(self, login, n, note=""):
        """The new balance, or None when there aren't n credits."""
        return self._change(login, -n, "spend", note)

    def refund(self, login, n, note=""):
        return self._change(login, n, "refund", note)


class Budget:
    """The month's estimated playtest compute, against MONTHLY_USD."""

    def __init__(self, store, cap=None, clock=time.time):
        self.store, self.clock = store, clock
        self.cap = MONTHLY_USD if cap is None else cap
        self.cache = None   # (month, doc)

    def _doc(self):
        m = month(self.clock())
        if not self.cache or self.cache[0] != m:
            try:
                d = json.loads(self.store.read(f"playtest/compute/{m}.json") or "null")
            except ValueError:
                d = None
            self.cache = (m, d if isinstance(d, dict) else {"usd": 0.0, "games": {}})
        return self.cache[1]

    def spent(self):
        return round(self._doc()["usd"], 4)

    def open(self):
        """Whether big runs may start games this month."""
        return self._doc()["usd"] < self.cap

    def charge(self, worker, save=True):
        d = self._doc()
        d["usd"] = d["usd"] + GAME_USD.get(worker, 0.0)
        d["games"][worker] = d["games"].get(worker, 0) + 1
        if save:
            self.save()

    def save(self):
        self.store.write(f"playtest/compute/{self.cache[0]}.json", json.dumps(self._doc()))

    def public(self):
        now = datetime.fromtimestamp(self.clock(), timezone.utc)
        nxt = datetime(now.year + (now.month == 12), now.month % 12 + 1, 1, tzinfo=timezone.utc)
        return {"open": self.open(), "resets": int(nxt.timestamp())}


# ---------- the start of a game, from AWBW's map_info ----------

def start_turn(m, armies, cos, funds, terrain, units, co_table):
    """The day-1 AWBW turn file of a map (AWBW's map_info: "Terrain Map"[x][y], "Predeployed
    Units"), the format libaw's referee starts from (awbw::state_from). armies: [{"code", "country"}]
    in turn order (`awbw-replay --map-check`); player ids 1, 2, ... in that order, each with its CO.
    Starting funds 0, but the first player has day 1's income, as on AWBW. Predeployed units of a
    country that isn't playing are left out (AWBW removes them), and a Base, Airport or Port one
    stood on is haunted (libaw State::haunted)."""
    pid = {a["code"]: i + 1 for i, a in enumerate(armies)}
    by_name = sorted(((a["country"], a["code"]) for a in armies), key=lambda x: -len(x[0]))
    unit_by_id = {v["id"]: (k, v) for k, v in units.items()}
    grid = m["Terrain Map"]
    t_cols, b_cols = [], []
    income = {i + 1: 0 for i in range(len(armies))}
    kinds = {}
    for x, col in enumerate(grid):
        tc, bc = [], []
        for y, tid in enumerate(col):
            tid = int(tid)
            tc.append({"tiles_x": x, "tiles_y": y, "terrain_id": tid})
            info = terrain.get(str(tid)) or {}
            b = info.get("building")
            if b:
                kinds[(x, y)] = b
                owner = next((pid[code] for country, code in by_name if str(info.get("name", "")).startswith(country)), None)
                bc.append({"buildings_x": x, "buildings_y": y, "terrain_id": tid, "buildings_players_id": owner,
                           "buildings_capture": 99 if b == "PipeSeam" else 20})   # a Pipe Seam's HP on AWBW
                if owner and b in INCOME:
                    income[owner] += funds
        t_cols.append(tc)
        b_cols.append(bc)
    units_out, haunted = [], []
    for u in m.get("Predeployed Units") or []:
        code, x, y = u.get("Country Code"), int(u.get("Unit X", -1)), int(u.get("Unit Y", -1))
        if code not in pid:
            if kinds.get((x, y)) in FACTORIES:
                haunted.append([x, y])
            continue
        name, info = unit_by_id.get(int(u.get("Unit ID", 0)), (None, None))
        if not name:
            raise ValueError(f"unknown unit id {u.get('Unit ID')}")
        units_out.append({"units_id": len(units_out) + 1, "units_players_id": pid[code], "units_name": name, "units_x": x, "units_y": y,
                          "units_hit_points": int(u.get("Unit HP", 10) or 10), "units_fuel": info.get("fuel", 99), "units_ammo": info.get("ammo", 0),
                          "units_moved": 0, "units_cargo1_units_id": 0, "units_cargo2_units_id": 0, "units_sub_dive": "N", "countries_code": code})
    players = []
    for i, a in enumerate(armies):
        p, co = i + 1, cos[i % len(cos)]
        c = co_table.get(co) or {}
        inc = income[p] + (c.get("d2d") or {}).get("PropertyFundIncrease", 0) * (income[p] // funds if funds else 0)
        players.append({"players_id": p, "players_team": str(p), "co_name": co, "players_order": p,
                        "players_funds": inc if p == 1 else 0, "players_income": inc, "players_eliminated": "N",
                        "players_co_power_on": "N", "players_co_power": 0,
                        # Von Bolt has no normal power: AWBW gives its cost as his Super's, and 0 would make it free.
                        "players_co_max_power": ((c.get("cop") or {}).get("PowerStars") or (c.get("scop") or {}).get("PowerStars", 0)) * STAR,
                        "players_co_max_spower": (c.get("scop") or {}).get("PowerStars", 0) * STAR,
                        "countries_name": a["country"], "countries_code": a["code"], "users_username": f"Player {p}"})
    return {"day": 1, "players": [{"id": p["players_id"], "funds": p["players_funds"], "order": p["players_order"]} for p in players],
            "gameState": {"terrain": t_cols, "buildings": b_cols, "units": units_out, "players": players, "haunted": sorted(haunted),
                          "gameWeather": {"code": "C"}, "currentTurnPId": 1, "fog_array": ""}}


# ---------- act v1 ----------

ACTIONS = ("end_turn", "build", "power", "move")


def act_reply(doc):
    """An act v1 action (libaw's contract action), or None when the reply isn't one. Shape only:
    whether it's legal is the referee's call."""
    if not isinstance(doc, dict) or doc.get("type") not in ACTIONS:
        return None
    t = doc["type"]
    if t == "build" and not (isinstance(doc.get("unit"), str) and isinstance(doc.get("at"), list)):
        return None
    if t == "power" and doc.get("power") not in ("Y", "S"):
        return None
    if t == "move" and not (isinstance(doc.get("unit_id"), int) and isinstance(doc.get("path"), list) and isinstance(doc.get("then"), dict)):
        return None
    keep = {"end_turn": ("type",), "build": ("type", "at", "unit"), "power": ("type", "power"), "move": ("type", "unit_id", "path", "then")}[t]
    return {k: doc[k] for k in keep}


# Reply formats by registry "reply". The extension point for an AWBW-shaped reply (AWBW's own action
# records, for a bot that already produces them): add "awbw": awbw_reply(doc, view) -> act v1 action.
# Its exact shape waits for the first bot author who wants it (docs/playtest-bots.md).
REPLY_FORMATS = {"act": act_reply}


def parse_reply(doc, fmt="act"):
    f = REPLY_FORMATS.get(fmt)
    return f(doc) if f else None


def act_body(referee_body, game, think_ms):
    """libaw's referee request -> act v1's body (only act v1's keys: no seeds, no agent names)."""
    b = referee_body if isinstance(referee_body, dict) else {}
    return {"state": b.get("state"), "game": game, "powers": bool(b.get("powers")), "dives": bool(b.get("dives")),
            "banned": [str(x) for x in b.get("banned") or []], "think_ms": think_ms}


HANDED_S, EARLY_S = 20, 120   # _ask_worker, answer: a decision asked for across two relays
REPLACED = "the relay was replaced"   # Game.abort, from HostedRunner.stop


class Connected:
    """A connect-mode bot's side of the relay: requests wait in `queue` until its worker polls
    (POST /playtest/api/bot/poll) and are answered by POST /playtest/api/bot/reply."""

    def __init__(self):
        self.queue = asyncio.Queue()
        self.waiting = {}      # request id -> future (the act() call waiting on it)
        self.polled = 0.0      # when the worker last asked for work (time.time())
        self.places = None     # the most games its server can play at once, from the newest poll (None: it didn't say)
        self.taken = set()     # request ids a worker was handed
        self.early = {}        # request id -> its answer, for a decision this relay hasn't been asked yet (asked by the one before it)
        self.answered = []     # the last request ids answered: the same answer sent again is no error
        # A worker's poll may name its slot (?slot=: one of its threads, unique to the process). A
        # request handed to a slot stays its own until answered: if that slot polls again first, the
        # hand-over never reached it (a proxy in front of the relay retried the poll, or the answer
        # was lost on the way), so it gets the same request again rather than the bot losing it to
        # the deadline (2026-12-24: JuggerMaster's end of turn lost behind battlelab.tv's proxy).
        self.slots = {}        # slot -> (request id, body, deadline)


class Game:
    """One hosted-bot game being played: what the loopback route needs, and its counts."""

    def __init__(self, entry, token, job):
        self.entry, self.token, self.job = entry, token, job
        import playtest
        self.game = playtest.game_key(job["id"], job["n"], {"seed": job["seed"], "bot_seed": job.get("bot_seed", job["seed"])})
        self.calls = self.failed = self.in_a_row = self.ms = 0
        self.fails = []     # each failed call's reason, in order (the referee's "error" strikes)
        self.abort = None
        self.no_place = False   # its server had no place for the game: played again later
        self.session = None     # session mode: bot_api.BotApi.ask's ctx
        self.proc = None        # the referee


def modules_at_once():
    import modules
    return modules.GAMES_AT_ONCE


class HostedRunner:
    """Plays hosted-bot playtest games on this relay (see the module's docstring)."""

    def __init__(self, pt, registry, bin_path, port, http, tokens, terrain, units, co_table, log=print, max_games=None):
        self.pt, self.reg, self.bin, self.port, self.http, self.tokens = pt, registry, bin_path, port, http, tokens
        self.terrain, self.units, self.co_table, self.log = terrain, units, co_table, log
        self.heard = lease.Heard()      # the leader's (listen_to)
        self.max = int(os.environ.get("PLAYTEST_HOSTED_MAX", "4")) if max_games is None else max_games
        self.games = {}     # key -> Game
        self.tasks = set()
        self.connected = {}  # bot name -> Connected (connect mode)
        import api_bots, bot_api
        self.api_bots = api_bots.ApiBots(registry.store, registry, log=log)
        self.api = bot_api.BotApi(pt, registry, self.api_bots, bin_path, terrain, units, co_table, log=log)   # session mode
        registry.session_state = self.api.state
        self.api_bots.runner = self
        import bot_tests
        self.tests = bot_tests.BotTests(self, registry.store, log=log)      # a session bot's connection test
        import modules
        self.modules = modules.Modules(registry.store, registry, log=log)   # module mode: open-source bots that run here
        registry.modules_open = self.modules.open

    def at_once(self, entry):
        """How many games this bot may play at once now: its cap, and for a bot with "at_once_unsaid" no more than its worker's
        newest poll said it has room for (nothing said, or not for PLACES_S: that many)."""
        caps = entry["caps"]
        if "at_once_unsaid" not in caps:
            return caps["at_once"]
        c = self.conn(entry["name"])
        said = c.places if time.time() - c.polled <= PLACES_S else None
        return min(caps["at_once"], caps["at_once_unsaid"] if said is None else said)

    def conn(self, name):
        return self.connected.setdefault(name, Connected())

    def running(self, name=None):
        return sum(1 for g in self.games.values() if name is None or g.entry["name"] == name)

    async def up(self, entry):
        now = time.time()
        if entry.get("mode") == "connect":   # up while its worker polls
            ok = now - self.conn(entry["name"]).polled < HEALTH_TTL
            self.reg.health[entry["name"]] = (now, ok)
            return ok
        if entry.get("mode") == "session":   # up while it calls the bot API
            ok = self.api.online(entry["name"])
            self.reg.health[entry["name"]] = (now, ok)
            return ok
        if entry.get("mode") == "module":
            return bool(entry.get("module")) and self.modules.open() and sum(g.entry.get("mode") == "module" for g in self.games.values()) < modules_at_once()
        h = self.reg.health.get(entry["name"])
        if h and now - h[0] < HEALTH_TTL:
            return h[1]
        ok = False
        try:
            async with self.http.get(entry["endpoint"] + "/health", timeout=ClientTimeout(total=10)) as r:
                ok = r.status == 200 and (await r.json(content_type=None) or {}).get("ok") is True
        except Exception:
            ok = False
        self.reg.health[entry["name"]] = (now, ok)
        return ok

    async def tick(self):
        """Start what may start; the started games' tasks."""
        started = []
        for entry in list(self.reg.doc["bots"].values()):
            name = entry["name"]
            while (entry.get("enabled") and self.running() < self.max and self.running(name) < self.at_once(entry)
                   and self.reg.used_today(name) < entry["caps"]["per_day"] and self.pt.has_pending(bot=name)):
                if not await self.up(entry):
                    break
                token = await self.tokens.get(entry) if entry.get("mode") not in ("connect", "session", "module") else "-"
                if not token:
                    self.log(f"playtest bots: {name} has no token (secret {entry['token_secret']})")
                    break
                job = await self.pt.claim("hosted", rules=("funds", "fog", "units"), bot=name)
                if not job:
                    break
                self.reg.count_game(name)
                key = secrets.token_urlsafe(18)
                self.games[key] = Game(self.modules.pinned(entry, self.pt.get(job["id"]) or {}), token, job)   # counted at once, for the caps above
                t = asyncio.ensure_future(self.play(key))
                self.tasks.add(t)
                t.add_done_callback(self.tasks.discard)
                started.append(t)
        return started

    def stop(self):
        """This relay is being replaced: the games still being played stop (the next relay starts them again), and one
        that has ended goes on to its result."""
        for g in self.games.values():
            g.abort = g.abort or REPLACED
        self.tests.stop_all()

    def cancelled(self, pid):
        """A playtest was cancelled: its games here stop now, and a bot API bot's seat in any game of it ends (ABORTED)."""
        for g in self.games.values():
            if g.job["id"] == pid:
                g.abort = g.abort or "the playtest was cancelled"
                if g.proc and g.proc.returncode is None:
                    g.proc.kill()       # play() cleans up
        for s in list(self.api.seats.values()):
            if s.ctx["pid"] == pid:
                self.api._check(s)

    async def loop(self, every=15):
        await self.pt.opened.wait()
        try:
            await self.api_bots.line_up()
        except Exception as e:
            self.log(f"bot api: entries: {type(e).__name__}: {str(e)[:120]}")
        await self.pt.release("hosted")   # games this relay was playing before it restarted
        while True:
            try:
                await self.pt.take_inbox()
                await self.tick()
                await self.pt.drop_offline()
                await self.modules.tick()
            except Exception as e:
                self.log(f"playtest bots: tick: {type(e).__name__}: {str(e)[:200]}")
            await asyncio.sleep(every)

    # the loopback route ---------------------------------------------------
    async def act(self, r):
        key = r.match_info["key"]
        g = self.games.get(key)
        if not (g or key in self.tests.keys) or r.remote not in ("127.0.0.1", "::1"):
            raise web.HTTPNotFound()
        try:
            body = json.loads(await read_capped(r.content, MAX_BODY))
        except ValueError:
            return web.json_response({"error": "bad request"}, status=400)
        if not g:
            action, why = await self.tests.act(key, body)
            return web.json_response(action or {"error": why}, status=200 if action else 502)
        e = g.entry
        t0 = time.monotonic()
        try:
            if e.get("mode") == "session":
                action, why = await self.api.ask(e, g.session, body)
            elif e.get("mode") == "module":
                action, why = await self.modules.ask(e, act_body(body, g.game, e["think_ms"]))
            else:
                ask = self._ask_worker if e.get("mode") == "connect" else self._ask_http
                action, why = await ask(e, g, act_body(body, g.game, e["think_ms"]))
        except Exception as x:      # this relay's error, not the bot's: no strike, and the game is played again
            self.log(f"playtest {g.job['id']}: game {g.job['n']}: {type(x).__name__}: {str(x)[:200]}")
            g.abort = g.abort or f"the relay failed ({type(x).__name__})"
            return web.json_response({"error": "the relay failed"}, status=503)
        g.calls += 1
        g.ms += int((time.monotonic() - t0) * 1000)
        if action is None and why == NO_PLACE:
            g.no_place, g.abort = True, g.abort or f"{e['name']} had no place for it"
            return web.json_response({"error": why}, status=503)
        if action is None:
            g.failed += 1
            g.fails.append(why)
            if e.get("mode") == "session" and why == GONE:
                await self.pt.give_up(g.job["id"], g.job["n"], e["name"])
                g.abort = why
            elif why != "not an action":
                g.in_a_row += 1
                if g.in_a_row >= MAX_ERRORS:
                    g.abort = f"{e['name']}: {MAX_ERRORS} calls in a row failed ({why})"
            return web.json_response({"error": why}, status=502)   # the referee ends the turn: a strike
        g.in_a_row = 0
        return web.json_response(action)

    def listen_to(self, heard):
        """An answer isn't late while requests may be going to another instance."""
        self.heard = self.api.heard = heard

    async def ask(self, entry, body, ask=None, handed=None):
        """One act v1 request to an outside bot for a game a worker plays (playtest.Playtests.outside_act:
        an in-house bot against it), by the same hosted/connect path as this runner's own games.
        ask: the decision's own id; handed: _ask_worker."""
        if entry.get("mode") == "connect":
            return await self._ask_worker(entry, None, body, ask, handed)
        if handed is not None:
            body = {**body, "again": True}
        if entry.get("mode") == "module":
            return await self.modules.ask(entry, body)
        if self.http is None:   # not the lease holder's runner loop: a session of its own
            self.http = ClientSession(timeout=ClientTimeout(total=120))
            if getattr(self.tokens, "http", None) is None:
                self.tokens.http = self.http
        token = await self.tokens.get(entry)
        if not token:
            return None, "no token"
        return await self._ask_http(entry, Game(entry, token, {"id": "-", "n": 0}), body)

    async def _ask_http(self, e, g, body):
        """A hosted request: ENDPOINT/act with the bot's token, answered within think_ms + GRACE_S."""
        try:
            async with self.http.post(e["endpoint"] + "/act", data=json.dumps(body),
                                      timeout=ClientTimeout(total=e["think_ms"] / 1000 + GRACE_S),
                                      headers={"Authorization": f"Bearer {g.token}", "Content-Type": "application/json"}) as resp:
                raw = await read_capped(resp.content, MAX_REPLY)
                if resp.status != 200:
                    return None, f"status {resp.status}"
                if len(raw) > MAX_REPLY:
                    return None, "reply too large"
                try:
                    action = parse_reply(json.loads(raw), e.get("reply", "act"))
                except ValueError:
                    action = None
                return action, None if action else "not an action"
        except asyncio.TimeoutError:
            return None, "no answer in time"
        except Exception:   # unreachable: never the exception text (it may hold the URL)
            return None, "unreachable"

    async def _ask_worker(self, e, g, body, ask=None, handed=None):
        """A connect-mode request: queued for the bot's worker, answered within think_ms + GRACE_S.
        ask: the decision's id, the same however often it is asked for. handed: None the first time; on another try, whether
        the bot's worker got it from the relay before this one: "1" (its answer comes here: wait for it), "0" (it didn't),
        "?" (not known: wait HANDED_S for it, then hand it out marked "again")."""
        c = self.conn(e["name"])
        rid = ask or secrets.token_hex(8)
        fut = asyncio.get_running_loop().create_future()
        c.waiting[rid] = fut
        until, late = time.monotonic() + e["think_ms"] / 1000 + GRACE_S, None
        if rid in c.early:
            fut.set_result(c.early.pop(rid)[1])
        elif handed == "?":
            late = asyncio.get_running_loop().call_later(HANDED_S, c.queue.put_nowait, (rid, {**body, "again": True}, until))
        elif handed != "1":
            await c.queue.put((rid, body, until))
        try:
            await asyncio.wait({fut}, timeout=max(0, until - time.monotonic()))
            if await self.heard.late(fut, until):   # late if its worker took the request or was just here (polled is time.time())
                return None, ("no answer in time" if rid in c.taken or time.time() - c.polled < HEALTH_TTL else "unreachable")
            reply = fut.result()
        finally:
            if late:
                late.cancel()
            c.waiting.pop(rid, None)
            c.taken.discard(rid)
        if isinstance(reply, dict) and reply.get("action") == {"error": NO_PLACE}:
            return None, NO_PLACE
        if not isinstance(reply, dict) or "action" not in reply:
            return None, "not an action"   # the worker's bot failed or answered nothing
        action = parse_reply(reply["action"], e.get("reply", "act"))
        return action, None if action else "not an action"

    async def poll(self, entry, wait, slot=None, places=None):
        """The next request for this bot's worker, or None after `wait` seconds. slot: the polling
        thread's own name (Connected.slots): a request it was handed and hasn't answered comes again."""
        c = self.conn(entry["name"])
        c.polled, c.places = time.time(), places
        self.reg.health[entry["name"]] = (c.polled, True)   # the public list's "up"
        if slot is not None:
            held = c.slots.pop(slot, None)
            if held:
                rid, body, deadline = held
                if rid in c.waiting and not c.waiting[rid].done() and deadline > time.monotonic():
                    self.log(f"playtest bots: {entry['name']}: request {rid} handed to slot again (its poll never got it)")
                    c.slots[slot] = held
                    # "again": not a new decision, nor a refusal of its answer, which never got here (a proxy on the way failed).
                    return {"id": rid, **body, "again": True, "deadline_ms": int((deadline - time.monotonic() - GRACE_S) * 1000)}
            if len(c.slots) > 64:   # slots of workers long gone
                for k in [k for k, (r, _, _) in c.slots.items() if r not in c.waiting]:
                    c.slots.pop(k, None)
        end = time.monotonic() + wait
        while True:
            left = end - time.monotonic()
            if left <= 0:
                return None
            try:
                rid, body, deadline = await asyncio.wait_for(c.queue.get(), left)
            except asyncio.TimeoutError:
                c.polled = time.time()
                return None
            if rid in c.waiting and not c.waiting[rid].done() and deadline > time.monotonic():
                c.polled = time.time()
                c.taken.add(rid)
                if slot is not None:
                    c.slots[slot] = (rid, body, deadline)
                return {"id": rid, **body, "deadline_ms": int((deadline - time.monotonic() - GRACE_S) * 1000)}

    def answer(self, entry, rid, doc):
        c = self.conn(entry["name"])
        for k in [k for k, (r, _, _) in c.slots.items() if r == rid]:
            c.slots.pop(k, None)
        fut = c.waiting.get(rid)
        if rid in c.answered and (not fut or fut.done()):
            return True
        if not fut:     # kept a while: the relay before this one may have asked, and the game's worker is about to ask here
            now = time.monotonic()
            c.early = {k: v for k, v in [*c.early.items(), (rid, (now, doc))][-32:] if now - v[0] < EARLY_S}
            return False
        if fut.done():
            return False
        fut.set_result(doc)
        c.answered = [*c.answered[-63:], rid]
        return True

    # one game -------------------------------------------------------------
    def _doc(self, path, g, live, result=None):
        turns = []
        try:
            with open(path) as f:
                for line in f:
                    if line.strip():
                        turns.append(json.loads(line))
        except (OSError, ValueError):
            pass
        if not turns:
            return None
        if not live and len(turns) > 1 and turns[-1].get("over") and not turns[-1].get("steps"):
            over = turns.pop()["over"]   # the day limit: the result goes on the last turn played
            turns[-1]["over"] = over
        last = turns[-1]
        names = last.get("names") or {}
        players = [{"id": p.get("id"), "name": names.get(str(p.get("id"))), "co": p.get("co"), "team": str(p.get("team") or p.get("id"))}
                   for p in (last.get("start") or {}).get("players") or []]
        e = g.entry
        meta = {"game": g.game, "map": g.job.get("name"), "players": players, "day": last.get("day"), "over": bool(last.get("over")),
                "live": live, "playtest": g.job["id"], "playtest_game": g.job["n"], "bot": public_credit(e),
                "calls": g.calls, "strikes": g.failed + sum((result or {}).get("illegal") or [0]),
                "ms_mean": round(g.ms / g.calls) if g.calls else 0}
        return {"format": "libaw-game", "turns": turns, "meta": meta}

    def _strikes(self, path, g, names):
        """The referee's MATCH_STRIKES lines as strike log rows (playtest.strike_row): an "error" strike
        takes this relay's reason for that failed call (late, a status, not an action), in order."""
        import playtest
        pid, n = g.job["id"], g.job["n"]
        rows, fails, kept = [], list(g.fails), 0
        try:
            with open(path) as f:
                lines = [json.loads(x) for x in f if x.strip()]
        except (OSError, ValueError):
            lines = []
        for x in lines:
            if x.get("kind") == "illegal":
                kind, msg = "illegal", x.get("message")
            else:
                why = fails.pop(0) if fails else None
                kind, msg = playtest.strike_kind(why), why or x.get("message")
            seat = x.get("seat")
            kept += 1
            rows.append(playtest.strike_row(pid, n, names[seat] if isinstance(seat, int) and 0 <= seat < len(names) else g.entry["name"],
                                            kind, msg, seat=str(seat + 1) if isinstance(seat, int) else None, day=x.get("day"),
                                            turn=x.get("turn"), step=x.get("step"), action=x.get("action"), legal=x.get("legal"),
                                            state=x.get("state") if kept <= playtest.STRIKE_STATES else None,
                                            did=x.get("did"), story_step=x.get("story_step")))
        return rows

    async def play(self, key):
        g = self.games[key]
        job, entry = g.job, g.entry
        pid, n = job["id"], job["n"]
        if not await self.pt.started(pid, n):
            self.games.pop(key, None)
            return
        job["cos"] = self.pt.recs[pid]["slots"][n].get("cos") or job["cos"]
        tmp = tempfile.mkdtemp(prefix="playtest-hosted-")
        start, sb = os.path.join(tmp, "start.json"), os.path.join(tmp, "game.jsonl")
        strikes = os.path.join(tmp, "strikes.jsonl")
        proc = None
        names = []
        try:
            rec = self.pt.get(pid) or {}
            wait_s = entry["think_ms"] / 1000 + GRACE_S
            if entry.get("mode") == "session":
                g.session = {"pid": pid, "n": n, "at": rec["slots"][n]["at"], "seeds": self.pt.seat_seeds(rec["slots"][n]), "funds": job.get("funds", 1000), "max_days": job.get("max_days", 30),
                             "lab_units": job.get("lab_units") or [], "deletes": True, "turn_s": self.api.turn_s}
                wait_s = self.api.turn_s
            wait_s += lease.Heard.MOST_S
            armies = (rec.get("map") or {}).get("armies") or []
            claimed = (rec["slots"][n].get("at"), rec["slots"][n].get("tries")) if rec.get("slots") else None
            with open(start, "w") as f:
                json.dump(start_turn(job["map"], armies, job["cos"], job.get("funds", 1000), self.terrain, self.units, self.co_table), f)
            url = f"http://127.0.0.1:{self.port}/playtest/hosted/{key}"
            shown = entry.get("awbw") or entry.get("label") or entry["name"]   # the replay's seat names: the bot's AWBW username
            a, b = f"{shown} (A)", f"{shown} (B)"
            seats = [f"{url}#{b}", f"{url}#{a}"] if job.get("swap") else [f"{url}#{a}", f"{url}#{b}"]
            names = [x.rsplit("#", 1)[-1] for x in seats]
            env = {**os.environ, "MATCH_POWERS": "1", "MATCH_DIVES": "1", "MATCH_SEAMS": "1", "MATCH_BANS": ",".join(job.get("banned") or []),
                   "MATCH_LAB_UNITS": ",".join(job.get("lab_units") or []), "MATCH_STORYBOARD": sb, "MATCH_STRIKES": strikes,
                   # An illegal move makes its unit wait and the turn goes on (rated games never set this).
                   "MATCH_ILLEGAL_WAITS": "1",
                   "MATCH_HTTP_TIMEOUT": str(int(wait_s + 10)),
                   # The referee's luck from the luck seed alone (keyed: playtest.luck_secret), so the same
                   # seeds replay; without it awbw-replay mixes in a fresh random secret each run.
                   "MATCH_SECRET": str(self.pt.luck_secret(job["seed"]))}
            env.pop("MATCH_FOG", None)
            if job.get("fog"):
                env["MATCH_FOG"] = "1"
            proc = await asyncio.create_subprocess_exec(self.bin, "--match", start, *seats, "1", str(job.get("max_days", 30)), str(job["seed"]),
                                                        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, env=env)
            g.proc = proc
            out_task = asyncio.ensure_future(proc.communicate())
            t0, last_progress = time.monotonic(), time.monotonic()
            while not out_task.done():
                await asyncio.wait([out_task], timeout=2)
                if not g.abort and pid not in self.pt.recs:
                    g.abort = "the playtest was cancelled"   # no longer active (the operator stopped it): free the bot's slot now
                s = self.pt.recs[pid]["slots"][n] if pid in self.pt.recs else None
                if s and not g.abort and (s["state"] != "claimed" or s.get("by") != "hosted" or (s.get("at"), s.get("tries")) != claimed):
                    g.abort = "it has a result, or was given up"   # its result came over a handover (Playtests.take_inbox)
                if out_task.done() and g.abort in (None, REPLACED):
                    break
                if g.abort or time.monotonic() - t0 > GAME_TIMEOUT_S:
                    proc.kill()
                    await out_task
                    raise RuntimeError(g.abort or "the game took too long")
                if time.monotonic() - last_progress > PROGRESS_S:
                    last_progress = time.monotonic()
                    doc = self._doc(sb, g, live=True)
                    if doc:
                        await self.pt.progress(pid, n, gzip.compress(json.dumps(doc, separators=(",", ":")).encode(), 6), strikes=self._strikes(strikes, g, names))
            stdout, stderr = out_task.result()
            if proc.returncode != 0:
                raise RuntimeError(f"referee exit {proc.returncode}: {stderr.decode(errors='replace')[-200:]}")
            lines = [x for x in stdout.decode().splitlines() if x.strip().startswith("{")]
            result = json.loads(lines[-1]) if lines else {}
            doc = self._doc(sb, g, live=False, result=result)
            if not doc:
                raise RuntimeError("the referee wrote no turns")
            ok, msg = await self.pt.result(pid, n, gzip.compress(json.dumps(doc, separators=(",", ":")).encode(), 6), strikes=self._strikes(strikes, g, names))
            if ok:
                self.reg.count_played(entry["name"])
            self.log(f"playtest {pid}: game {n} by {entry['name']}: {g.calls} calls, {doc['meta']['strikes']} strikes" + ("" if ok else f" ({msg})"))
        except Exception as e:
            self.log(f"playtest {pid}: game {n} by {entry['name']} failed: {type(e).__name__}: {str(e)[:200]}")
            await (self.pt.no_place(pid, n) if g.no_place else self.pt.fail(pid, n, f"{type(e).__name__}: {str(e)[:160]}"))
        finally:
            self.games.pop(key, None)
            if proc and proc.returncode is None:
                proc.kill()
            try:
                if not g.no_place:
                    await self.pt.log_strikes(pid, n, self._strikes(strikes, g, names))
            except Exception as e:
                self.log(f"playtest {pid}: game {n}: strikes: {type(e).__name__}: {str(e)[:120]}")
            for f in (start, sb, strikes):
                try:
                    os.unlink(f)
                except OSError:
                    pass
            try:
                os.rmdir(tmp)
            except OSError:
                pass


# ---------- routes ----------

def _json(doc, status=200):
    return web.json_response(doc, status=status, headers={"Cache-Control": "no-store"})


def routes(app, registry, credits, worker_token=None, runner=None, session=lambda r: None):
    def operator(r):
        got = r.headers.get("Authorization", "")
        return bool(worker_token) and hmac.compare_digest(got.encode(), f"Bearer {worker_token}".encode())

    async def bots_public(r):
        own = ()
        if runner is not None:
            await runner.api_bots.all()     # who is turned off
            own = {b["name"] for b in runner.api_bots.of((session(r) or {}).get("id"))}
        return _json({"bots": registry.public(own)})

    async def bots_admin(r):
        if not operator(r):
            return _json({"error": "unauthorized"}, 401)
        if r.method == "GET":
            return _json(registry.doc)
        if r.method == "DELETE":
            return _json({"ok": registry.remove(r.query.get("name", ""))})
        try:
            body = await r.json()
        except Exception:
            body = None
        try:
            entry = await asyncio.get_running_loop().run_in_executor(None, registry.upsert, body)
        except ValueError as e:
            return _json({"error": str(e)}, 400)
        return _json({"ok": True, "bot": entry})

    async def credits_admin(r):
        if not operator(r):
            return _json({"error": "unauthorized"}, 401)
        if r.method == "GET":
            d = credits.all()
            login = r.query.get("login", "").lower()
            return _json({login: d.get(login)} if login else d)
        try:
            body = await r.json()
        except Exception:
            body = {}
        login = str((body or {}).get("login") or "").lower().lstrip("@")
        n, mo = (body or {}).get("add"), (body or {}).get("monthly")
        ok_n = n is None or (not isinstance(n, bool) and isinstance(n, int) and -10000 <= n <= 10000 and n != 0)
        ok_mo = mo is None or (not isinstance(mo, bool) and isinstance(mo, int) and 0 <= mo <= 1000)
        if not LOGIN.match(login) or not ok_n or not ok_mo or (n is None and mo is None):
            return _json({"error": "login (a Twitch login), and add (a whole number, negative to take back) and/or monthly (0-1000, 0 stops it)"}, 400)
        loop = asyncio.get_running_loop()
        bal = None
        if mo is not None:
            bal = await loop.run_in_executor(None, credits.set_monthly, login, mo)
        if n is not None:
            bal = await loop.run_in_executor(None, credits.grant, login, n, (body or {}).get("note") or "")
        mo_now = (credits.all().get(login) or {}).get("monthly")
        return _json({"ok": True, "login": login, "balance": bal, **({"monthly": mo_now} if mo_now else {})})

    async def worker_auth(r):
        """The connect-mode bot named by ?bot=, if the bearer is its token. 503 when the token can't be read just now: a
        401 stops the bot's worker."""
        entry = registry.get(r.query.get("bot", ""))
        if not entry or entry.get("mode") != "connect" or runner is None:
            return None
        tok = await runner.tokens.get(entry)
        if not tok:
            raise web.HTTPServiceUnavailable(text=json.dumps({"error": "try again"}), content_type="application/json", headers={"Retry-After": "5"})
        got = r.headers.get("Authorization", "")
        return entry if tok and hmac.compare_digest(got.encode(), f"Bearer {tok}".encode()) else None

    async def bot_poll(r):
        entry = await worker_auth(r)
        if not entry:
            return _json({"error": "unauthorized"}, 401)
        try:
            wait = max(0.0, min(float(r.query.get("wait", "20")), 25.0))
        except ValueError:
            wait = 20.0
        slot = (r.query.get("slot") or "")[:64] or None
        places = r.query.get("places", "")
        return _json({"request": await runner.poll(entry, wait, slot, int(places) if re.fullmatch(r"\d{1,3}", places, re.A) else None), "enabled": bool(entry.get("enabled"))})

    async def bot_reply(r):
        entry = await worker_auth(r)
        if not entry:
            return _json({"error": "unauthorized"}, 401)
        try:
            doc = json.loads(await read_capped(r.content, MAX_REPLY))
        except ValueError:
            doc = None
        ok = runner.answer(entry, r.query.get("id", ""), doc)
        return _json({"ok": ok, **({} if ok else {"error": "no such request waiting (too late?)"})}, 200 if ok else 409)

    app.router.add_get("/playtest/api/bots", bots_public)
    app.router.add_post("/playtest/api/bot/poll", bot_poll)
    app.router.add_post("/playtest/api/bot/reply", bot_reply)
    app.router.add_route("*", "/playtest/admin/bots", bots_admin)
    app.router.add_route("*", "/playtest/admin/credits", credits_admin)
    if runner is not None:
        app.router.add_post("/playtest/hosted/{key}/act", runner.act)
        import api_bots, bot_api, modules, my_bots, submitted_bots
        modules.routes(app, runner.modules, worker_token, runner.api_bots)
        bot_api.routes(app, runner.api)
        api_bots.routes(app, runner.api_bots, worker_token)
        my_bots.routes(app, runner.api_bots, runner.api, session, runner.modules, tests=runner.tests)
        submitted_bots.routes(app, runner.pt, registry, runner.api_bots, runner.api, session, runner.modules)
