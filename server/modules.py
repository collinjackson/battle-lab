"""Open-source bots that run on Battle Lab (docs/hosted-bots-operator.md): their owners submit a WebAssembly module
from a GitHub release at /bots; it is fetched once, checked in a sandbox, and then plays playtests, unranked, and with
RATED_MODULES=1 rated games (server/practice.py), for as long as its owner's switch is on. Nobody approves it.

The relay only fetches, hashes and stores a module's bytes; it never parses them. The sandbox is another
service (libaw-arena's runner/, BOT_RUNNER_URL; none: all this is off), which has no secrets, no permissions and
no network, and which only this relay's account may call.

Store playtest/modules.json, written only through _write():
  {"subs": {ID: {"id", "bot", "account", "repo", "tag", "file", "license" (detected at that release, licensed(); before 2027
                 its owner's word), "found" (what GitHub makes of it), "commit" (the tag's), "sha256", "size", "at", "status": "queued" | "checking" |
                 "passed" | "failed" | "error" | "dropped" (deleted or replaced before its check) | "withdrawn",
                 "retired": true (its bot was deleted), "tries", "done", "code", "against", "day" (failed), "fuel" (its heaviest turn), "approved": {"at", "by", "how"}}},
   "today": {"day", "all", "accounts": {TWITCH ID: n}}}
playtest/modules/SHA256.wasm is the module itself; playtest/modules-usd.json what the sandbox has cost by month, and
playtest/modules-rated-usd.json what rated games had of that: {MONTH: {"all", "accounts": {TWITCH ID: usd}}}.

  GET  /playtest/api/hosted-bots               the public record: every version that passed, with its repository, commit and hash
  GET  /playtest/api/hosted-bots/SHA256.wasm   that module, so that a game it played can be rerun
  GET  /playtest/admin/modules                 (bearer EXHIBITION_TOKEN; tools/hosted-bots-admin.py) every submission, and the month's cost
  POST /playtest/admin/modules                 {"do": "approve" (for ranked games), "name", "sha256", "how"} -> its bots.json entry |
                                               {"do": "withdraw", "sha256"} | {"do": "retry", "name"} |
                                               {"do": "submit", "name", "owner", "module": {"repo", "tag", "file"}[, "hidden"]} (a bot of ours, or a version of it)
"""
import asyncio, hashlib, hmac, ipaddress, json, math, os, re, secrets, time
from urllib.parse import urlsplit

from aiohttp import ClientSession, ClientTimeout, DummyCookieJar, web

import version_notes

NAME, COST, RATED_COST = "playtest/modules.json", "playtest/modules-usd.json", "playtest/modules-rated-usd.json"
MAX_MODULE = 8 << 20
FETCH_S = 30
FRESH_S = 60                        # another instance's change is seen within this
FETCHES, ALL_FETCHES = 15, 60       # tries at fetching a version in a day, whatever came of them (GitHub answers 60 calls an hour)
HOURLY = 4                          # and one account's in any hour: each takes up to 5 calls, so that it can't use them all up
PER_ACCOUNT, PER_DAY = 3, 20        # versions submitted in a day (UTC): by one account, and by everyone
TRIES = 3                           # checks started for a version when the sandbox itself fails
CHECK_S, ACT_S = 660, 25
RATED_ACT_S = 45                    # over what the sandbox gives a module to start (30 s) and to answer (8 s), so that a slow one is its own fault, not our sandbox's: that game would be played again
USD_MONTH = float(os.environ.get("BOT_RUNNER_MONTHLY_USD", "10"))
USD_S = 0.00003                     # a second of the sandbox (1 vCPU, 1 GiB, us-central1), rounded up
# Rated games: their part of the month's money, and one account's; and the sandbox's time a bot has for one game (after that its turns end at once).
RATED_PART, ACCOUNT_PART, GAME_S = 0.5, 0.1, 1800
RATED_ON = os.environ.get("RATED_MODULES", "0") == "1"      # whether these bots may play rated games
# Downloads of the public modules that reach this relay, in a day (UTC): bytes to one address and to everyone; and how many at once, each this long at most.
CLIENT_BYTES, ALL_BYTES, SENDS, SEND_S = 100 << 20, 1 << 30, 4, 60
GAMES_AT_ONCE = 2                   # hosted-module games this relay referees at once
API, SITE, FILES = "https://api.github.com", "https://github.com", "release-assets.githubusercontent.com"
REPO = re.compile(r"https://github\.com/([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/([A-Za-z0-9_.-]{1,100})", re.A)
TAG = re.compile(r"[A-Za-z0-9][A-Za-z0-9._+-]{0,79}", re.A)
FILE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}\.wasm", re.A)
OPERATOR = "operator"               # who submitted a bot of Battle Lab's own, where others have a Twitch id
SHA = re.compile(r"[0-9a-f]{64}", re.A)
# Licenses that let Battle Lab keep and share the module (the public record).
LICENSES = ("MIT", "Apache-2.0", "MIT OR Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC", "MPL-2.0", "GPL-2.0", "GPL-3.0", "LGPL-3.0", "AGPL-3.0", "Unlicense", "CC0-1.0")
LICENSE_FILE = re.compile(r"(?:licen[sc]e|copying|unlicense)(?:[-._].*)?", re.A | re.I)
DUAL = {"mit": "MIT", "apache": "Apache-2.0", "apache2": "Apache-2.0", "apache-2.0": "Apache-2.0"}       # LICENSE-MIT with LICENSE-APACHE, as Rust projects have them
BUSY = "GitHub isn't answering. Try again in a few minutes."
# The only things said about a failed check. The sandbox answers with one of these codes and numbers; a module's own
# words (its import names, its panic message) are dropped there and again here.
WHY = {"not_wasm": "The file isn't a WebAssembly module the Arena's sandbox can load.",
       "import": "It imports something other than libaw.ask. A module can't use files, a clock, randomness or the network.",
       "exports": "It doesn't export what a bot needs: memory, arena_alloc and arena_pick.",
       "fuel": "It ran out of its budget for one decision (2 billion fuel).",
       "trap": "It crashed while picking a move: a panic, a bad pointer, too much memory or too deep a recursion.",
       "bad_pick": "It picked something that isn't in the list of legal moves.",
       "too_many_actions": "It went over the limit of actions in one turn.",
       "idle": "It only ended its turns and never moved or built.",
       "differs": "It played the same game two different ways.",
       "heavy": "One of its turns used more than 100 billion fuel, which is too slow for playtests.",
       "slow": "The checks took more than 10 minutes.",
       "memory": "Loading it took too much memory.",
       "engine": "The checker had a problem with this one. We'll look into it.",
       "crashed": "The checker had a problem with this one. We'll look into it."}
FAULTS = {"fuel": "out of fuel", "trap": "the module crashed", "bad_pick": "not a legal pick", "slow": "no answer in time", "memory": "too much memory"}
OPPONENTS = {"greedy": "the greedy example bot", "random": "the random example bot, in high funds", "hinted": "the hinted example bot, in fog"}


class Problem(ValueError):
    """Why a submission can't be taken, for its owner."""


class Limited(Problem):
    """GitHub has had its hour's requests from our address, which others may use too."""


def fields(m):
    """A submission's own words, checked: {"repo", "tag", "file"}. An old page's "license" is ignored."""
    m = m if isinstance(m, dict) else {}
    repo, tag, file = (str(m.get(k) or "").strip() for k in ("repo", "tag", "file"))
    repo = repo.rstrip("/").removesuffix(".git")
    r = REPO.fullmatch(repo)
    if not r or r[2].strip(".") == "":
        raise Problem("The repository is a public one on GitHub, like https://github.com/you/your-bot")
    if not TAG.fullmatch(tag) or ".." in tag:
        raise Problem("The release is its tag, like v1")
    if not FILE.fullmatch(file) or ".." in file:
        raise Problem("The file is the name of a .wasm attached to that release, like my-bot.wasm")
    return {"repo": repo, "tag": tag, "file": file}


def split(name):
    """What a license file's name adds: "mit" of LICENSE-MIT.txt, "" of LICENSE.md."""
    return re.sub(r"\.(md|txt|rst)$", "", re.sub(r"^(licen[sc]e|copying)", "", name.lower())).strip("-._")


def licensed(where, found, path, names):
    """A release's license. where: "ann/bot at v2"; found: GitHub's SPDX id of it, or None; path: the file it read, or None; names: of the license files at the root,
    or None if they weren't asked for. Two files are two licenses only as LICENSE-MIT with LICENSE-APACHE. Problem for anything that isn't clear."""
    fix = f"Use one of these, in one LICENSE file, and make a new release: {', '.join(x for x in LICENSES if ' ' not in x)}. LICENSE-MIT with LICENSE-APACHE is fine too."
    if path is None and not names:
        raise Problem(f"No license found in {where}. Add a LICENSE file (GitHub can add one for you) and make a new release.")
    if names and len(names) > 1:
        if sorted(DUAL.get(split(n), "?") for n in names) == ["Apache-2.0", "MIT"] and found in (None, "MIT", "Apache-2.0"):
            return "MIT OR Apache-2.0"
        if found == "LGPL-3.0" and sorted(split(n) for n in names) == ["", "lesser"]:        # the LGPL's own way: COPYING with COPYING.LESSER
            return found
        raise Problem(f"{where} has more than one license file, and we can't tell which one counts. {fix}")
    if not found:
        raise Problem(f"GitHub can't tell which license {where} has. {fix}")
    if found not in LICENSES:
        raise Problem(f"We can't take the license of {where}, {found}. {fix}")
    return found


class GitHub:
    """Reads one release's file. Every address is built here from checked parts; nothing GitHub or an owner says is
    followed but one redirect, to GitHub's own file host. No cookies, no tokens, no proxy settings."""

    def __init__(self, api=API, site=SITE, files=FILES, scheme="https"):
        self.api, self.site, self.files, self.scheme = api, site, files, scheme

    async def _get(self, http, url, cap, accept, ok=(200,)):
        async with http.get(url, allow_redirects=False, headers={"Accept": accept, "User-Agent": "battlelab"}) as r:
            if r.status in (403, 429) and (r.headers.get("X-RateLimit-Remaining") == "0" or "Retry-After" in r.headers):
                at, wait = r.headers.get("X-RateLimit-Reset", ""), r.headers.get("Retry-After", "")
                s = int(wait) if re.fullmatch(r"\d{1,6}", wait) else int(at) - time.time() if re.fullmatch(r"\d{1,12}", at) else 3600
                n = min(60, max(1, math.ceil(s / 60)))
                raise Limited(f"Too many submissions are asking GitHub right now. Try again in {n} minute{'s' if n > 1 else ''}.")
            if r.status not in ok:
                raise Problem({404: "missing", 403: "busy", 429: "busy"}.get(r.status, "moved" if r.status in (301, 302, 307, 308) else "busy"))
            if (r.content_length or 0) > cap:
                raise Problem("big")
            buf = bytearray()
            async for chunk in r.content.iter_chunked(65536):
                buf += chunk
                if len(buf) > cap:
                    raise Problem("big")
            return r, bytes(buf)

    async def fetch(self, f):
        """(the bytes, {"commit", "license", "found"}). Problem with a sentence for the owner."""
        path = f["repo"][len(SITE):]
        try:
            async with ClientSession(timeout=ClientTimeout(total=FETCH_S), cookie_jar=DummyCookieJar(), trust_env=False) as http:
                async def api(what, url, accept="application/vnd.github+json", cap=2 << 20):        # what: said if it isn't there; None: gives None
                    try:
                        raw = (await self._get(http, self.api + "/repos" + path + url, cap, accept))[1]
                        return raw if accept.endswith("sha") else json.loads(raw)
                    except Limited:
                        raise
                    except Problem as e:
                        if what is None and str(e) == "missing":
                            return None
                        raise Problem({"missing": what, "moved": "That repository has moved. Give its address now.", "big": what or BUSY}.get(str(e), BUSY)) from None
                repo = await api("There's no public repository at that address.", "")
                if not isinstance(repo, dict) or repo.get("private") is not False:
                    raise Problem("There's no public repository at that address.")
                rel = await api("There's no release with that tag in the repository.", f"/releases/tags/{f['tag']}")
                asset = next((a for a in rel.get("assets") or [] if isinstance(a, dict) and a.get("name") == f["file"]), None) if isinstance(rel, dict) and not rel.get("draft") else None
                if not asset:
                    raise Problem("That release has no file with that name.")
                commit = (await api("There's no tag with that name in the repository.", f"/commits/refs/tags/{f['tag']}", "application/vnd.github.sha", 200)).decode("ascii", "replace").strip()
                if not re.fullmatch(r"[0-9a-f]{40}", commit):
                    raise Problem(BUSY)
                # At the release's commit, so that no branch named like the tag is read instead.
                lic, found, file, names = await api(None, f"/license?ref={commit}"), None, None, None
                if lic is not None:
                    file, found = lic["path"], (lic["license"] or {}).get("spdx_id")
                    if not isinstance(file, str) or not (found is None or isinstance(found, str)):
                        raise Problem(BUSY)
                    found = found if found and found != "NOASSERTION" and re.fullmatch(r"[A-Za-z0-9.+-]{1,40}", found) else None
                if file is None or split(file.split("/")[-1]):      # none, or one that is named after its license: there may be another
                    root = await api(None, f"/contents/?ref={commit}", cap=4 << 20)
                    if not isinstance(root, list):
                        raise Problem(BUSY)
                    names = [x["name"] for x in root if x["type"] == "file" and LICENSE_FILE.fullmatch(x["name"])]
                license = licensed(f"{path[1:]} at {f['tag']}", found, file, names)
                big = f"The module is over {MAX_MODULE >> 20} MB."
                try:
                    r, _ = await self._get(http, f"{self.site}{path}/releases/download/{f['tag']}/{f['file']}", 1 << 16, "*/*", ok=(302,))
                    to = r.headers.get("Location", "")
                    u = urlsplit(to)
                    if u.scheme != self.scheme or u.netloc != self.files:       # exactly GitHub's file host: no port, no user
                        raise Problem("busy")
                    from yarl import URL
                    raw = (await self._get(http, URL(to, encoded=True), MAX_MODULE, "*/*"))[1]
                except Limited:
                    raise
                except Problem as e:
                    raise Problem({"big": big, "missing": "That release has no file with that name."}.get(str(e), BUSY)) from None
        except Problem:
            raise
        except Exception:       # a timeout, a reset, JSON that isn't
            raise Problem(BUSY) from None
        digest = asset.get("digest")
        if digest and digest != "sha256:" + hashlib.sha256(raw).hexdigest():
            raise Problem("The file changed while it was fetched. Try again.")
        return raw, {"commit": commit, "license": license, "found": found}


class Sandbox:
    """Calls the runner as this relay's own account (Cloud Run's invoker role), giving it a module when it asks."""
    METADATA = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/identity"

    def __init__(self, url, clock=time.time):
        self.url, self.clock, self.token = (url or "").rstrip("/"), clock, (None, 0)

    async def _headers(self, http):
        if self.clock() >= self.token[1]:
            try:
                async with http.get(self.METADATA, params={"audience": self.url, "format": "full"}, headers={"Metadata-Flavor": "Google"}, timeout=ClientTimeout(total=5)) as r:
                    self.token = ((await r.text()).strip() if r.status == 200 else None, self.clock() + 1800)
            except Exception:       # off Google Cloud
                self.token = (None, self.clock() + 60)
        return {"Authorization": f"Bearer {self.token[0]}"} if self.token[0] else {}

    async def call(self, path, sha, module, body, limit):
        """Its answer (an object), or None when it can't be reached. module(): the module's bytes."""
        try:
            async with ClientSession(timeout=ClientTimeout(total=limit), cookie_jar=DummyCookieJar()) as http:
                h = await self._headers(http)
                for _ in range(6):      # another instance may answer the second time, without the module
                    async with http.post(self.url + path, data=json.dumps(body), headers={**h, "X-Module": sha, "Content-Type": "application/json"}, allow_redirects=False) as r:
                        raw = bytearray()
                        async for chunk in r.content.iter_chunked(65536):
                            raw += chunk
                            if len(raw) > 1 << 17:
                                return None
                        if r.status == 200:
                            doc = json.loads(raw)
                            return doc if isinstance(doc, dict) else None
                        if r.status != 409:
                            return None
                    async with http.put(f"{self.url}/module/{sha}", data=await module(), headers=h, allow_redirects=False) as r:
                        if r.status != 200:
                            return None
        except Exception:
            return None
        return None


class Downloads:
    """What the public modules' downloads may cost. An address is the one Google saw: visitors through the site's own
    host share its addresses, so they share a limit too."""

    def __init__(self, clock):
        self.clock, self.day, self.all, self.by, self.sending = clock, None, 0, {}, 0

    def refuse(self, addr, size):
        """None and the bytes counted, or how many seconds to wait."""
        now = self.clock()
        if self.day != day_of(now):
            self.day, self.all, self.by = day_of(now), 0, {}
        try:
            ip = ipaddress.ip_address(addr)
            key = str(ipaddress.ip_network((ip, 64), strict=False)) if ip.version == 6 else str(ip)
        except ValueError:
            key = "other"
        if key not in self.by and len(self.by) >= 5000:
            key = "other"
        if self.all + size > ALL_BYTES or self.by.get(key, 0) + size > CLIENT_BYTES:
            return 86400 - int(now) % 86400
        if self.sending >= SENDS:
            return 5
        self.all += size
        self.by[key] = self.by.get(key, 0) + size
        return None


def day_of(now):
    return time.strftime("%Y-%m-%d", time.gmtime(now))


def number(v, top):
    return v if type(v) is int and 0 <= v <= top else None


class Modules:
    def __init__(self, store, registry, url=None, clock=time.time, log=print, github=None, usd=USD_MONTH):
        self.store, self.reg, self.clock, self.log = store, registry, clock, log
        self.sandbox = Sandbox(os.environ.get("BOT_RUNNER_URL", "") if url is None else url, clock)
        self.on = bool(self.sandbox.url)
        self.github, self.cap = github or GitHub(), usd
        self.doc, self.read_at, self.tried, self.recent = {"subs": {}}, None, {}, []       # recent: [when, account] of the last hour's tries
        self.lock, self.fetching = asyncio.Lock(), asyncio.Lock()
        self.task, self.held = None, {}         # the check under way; sha -> bytes, the last few played
        self.usd, self.saved = None, 0.0
        self.rated_usd, self.rated_saved = {}, None

    # ---------- the store ----------
    def _read(self):
        raw, gen = self.store.read_gen(NAME)
        doc = json.loads(raw) if raw else {}
        return {**doc, "subs": doc["subs"] if raw else {}}, gen

    async def load(self):
        if self.read_at is not None and self.clock() - self.read_at < FRESH_S:
            return
        async with self.lock:
            doc, _ = await asyncio.get_running_loop().run_in_executor(None, self._read)
            await asyncio.get_running_loop().run_in_executor(None, self._month)
            self.doc, self.read_at = doc, self.clock()

    async def _write(self, work):
        """work(doc, now) changes a fresh copy, or raises."""
        def attempt():
            for _ in range(5):
                doc, gen = self._read()
                out = work(doc, int(self.clock()))
                if self.store.write_if(NAME, json.dumps(doc), gen):
                    return doc, out
            raise RuntimeError("the records kept changing")
        async with self.lock:
            self.doc, out = await asyncio.get_running_loop().run_in_executor(None, attempt)
            self.read_at = self.clock()
        return out

    async def bytes_of(self, sha):
        if sha not in self.held:
            raw = await asyncio.get_running_loop().run_in_executor(None, self.store.read_bytes, f"playtest/modules/{sha}.wasm")
            if raw is None or hashlib.sha256(raw).hexdigest() != sha:
                raise ValueError("a stored module is missing or changed")
            while len(self.held) >= 3:
                self.held.pop(next(iter(self.held)))
            self.held[sha] = raw
        return self.held[sha]

    # ---------- the month's cost ----------
    def _month(self):
        m = time.strftime("%Y-%m", time.gmtime(self.clock()))
        if self.usd is None:
            try:
                d = json.loads(self.store.read(COST) or "{}")
            except ValueError:
                d = {}
            self.usd = {k: float(v) for k, v in d.items()} if isinstance(d, dict) else {}
            try:
                self.rated_usd = json.loads(self.store.read(RATED_COST) or "{}")
            except ValueError:
                self.rated_usd = {}
            self.rated_saved = json.dumps(self.rated_usd)
        return m

    def spent(self):
        m = self._month()
        return self.usd.get(m, 0.0)

    def open(self):
        """Whether checks and games may start: the sandbox is there and the month's money isn't used up."""
        return self.on and self.spent() < self.cap

    def charge(self, seconds, rated=None):
        """rated: the account whose bot's rated game it was."""
        m, usd = self._month(), math.ceil(seconds * 10) / 10 * USD_S + 0.000001      # billed by the 0.1 s, and by the request
        self.usd[m] = self.usd.get(m, 0.0) + usd
        if rated:
            x = self.rated_usd.setdefault(m, {"all": 0.0, "accounts": {}})
            x["all"] += usd
            x["accounts"][rated] = x["accounts"].get(rated, 0.0) + usd

    def rated_spent(self, account=None):
        """What rated games have cost this month: an account's, or everyone's."""
        m = self._month()       # first: it reads them
        x = self.rated_usd.get(m) or {"all": 0.0, "accounts": {}}
        return x["accounts"].get(str(account), 0.0) if account else x["all"]

    def rated_room(self, account):
        """Whether a pair of rated games of this account's fits in the month, however long it takes: None, or "month" (nobody's does) or "share" (its own part is used up)."""
        pair = 2 * GAME_S * USD_S
        return "month" if not self.open() or self.rated_spent() + pair > self.cap * RATED_PART else "share" if self.rated_spent(account) + pair > self.cap * ACCOUNT_PART else None

    async def flush(self):
        n = self.spent()
        if n != self.saved:
            self.saved = n
            await asyncio.get_running_loop().run_in_executor(None, self.store.write, COST, json.dumps(self.usd))
        rated = json.dumps(self.rated_usd)
        if rated != self.rated_saved:
            self.rated_saved = rated
            await asyncio.get_running_loop().run_in_executor(None, self.store.write, RATED_COST, rated)

    # ---------- submitting ----------
    def of(self, bot):
        return sorted((s for s in self.doc["subs"].values() if s["bot"] == bot["name"] and s["account"] == (bot.get("account") or OPERATOR) and not s.get("retired")), key=lambda s: s["at"])

    def _room(self, doc, now, uid):
        t = doc.get("today") or {}
        if t.get("day") != day_of(now):
            t = doc["today"] = {"day": day_of(now), "all": 0, "accounts": {}}
        if t["accounts"].get(uid, 0) >= PER_ACCOUNT:
            raise Problem(f"You can submit {PER_ACCOUNT} versions a day. Try again after 00:00 UTC.")
        if t["all"] >= PER_DAY:
            raise Problem("Too many versions were submitted today. Try again after 00:00 UTC.")
        return t

    async def fetch(self, bot, given, taken=lambda sha: False):
        """A version's file, for submit(): (the bytes, what is kept of it). Nothing is saved. Problem with why it can't be taken, for its owner. bot: {"account", "owner"} is enough."""
        f = fields(given)
        if not self.on:
            raise Problem("Battle Lab isn't running bots right now.")
        uid = str(bot.get("account") or OPERATOR)
        await self.load()
        self._room(json.loads(json.dumps(self.doc)), int(self.clock()), uid)
        day = day_of(self.clock())
        if self.tried.get("day") != day:
            self.tried = {"day": day}
        if self.tried.get(uid, 0) >= FETCHES or sum(v for k, v in self.tried.items() if k != "day") >= ALL_FETCHES:
            raise Problem("Too many tries today. Try again after 00:00 UTC.")
        now = self.clock()
        self.recent = [x for x in self.recent if now - x[0] < 3600]
        mine = [t for t, who in self.recent if who == uid]
        if len(mine) >= HOURLY:
            raise Problem(f"You can try {HOURLY} times an hour. Try again in {max(1, math.ceil((mine[0] + 3600 - now) / 60))} minutes.")
        if self.fetching.locked():
            raise Problem("Another submission is being fetched. Try again in a minute.")
        self.tried[uid] = self.tried.get(uid, 0) + 1
        self.recent.append([now, uid])
        import api_bots
        import playtest as pt
        ours, owner = pt.FLAKBOT_AUTHOR, f["repo"].split("/")[3]       # the repository's owner is shown first, as its author
        if bot.get("account") and api_bots.skeleton(owner) == api_bots.skeleton(ours) and str(bot.get("owner") or "").casefold() != ours:
            raise Problem("That repository's owner is named like the author of our own bots. Ask on Discord.")
        async with self.fetching:
            try:
                raw, more = await self.github.fetch(f)
            except Limited as e:
                self.log(f"modules: GITHUB LIMIT reached, {uid} was refused: {e}")
                raise
        sha = hashlib.sha256(raw).hexdigest()
        self._used(self.doc, sha, taken)
        return raw, {**f, **more, "sha256": sha, "size": len(raw)}

    @staticmethod
    def _used(doc, sha, taken):
        if any(s["sha256"] == sha and s["status"] == "withdrawn" for s in doc["subs"].values()):
            raise Problem("Battle Lab withdrew that module.")
        if taken(sha):
            raise Problem("Another bot has used that module.")

    async def submit(self, bot, given, taken=lambda sha: False, got=None):
        """Queues a version of a bot. Problem with why not, for its owner. taken: whether another bot has used this module; got: what fetch() gave, if it was asked before."""
        raw, kept = got or await self.fetch(bot, given, taken)
        uid, sha = str(bot.get("account") or OPERATOR), kept["sha256"]
        await asyncio.get_running_loop().run_in_executor(None, self.store.write_bytes, f"playtest/modules/{sha}.wasm", raw)

        def work(doc, now):
            t = self._room(doc, now, uid)
            self._used(doc, sha, taken)
            mine = [s for s in doc["subs"].values() if s["bot"] == bot["name"] and s["account"] == uid and not s.get("retired")]
            if any(s["sha256"] == sha and s["status"] in ("queued", "checking", "passed") for s in mine):
                raise Problem("That's the same module as a version you already submitted.")
            for s in mine:
                if s["status"] == "queued":
                    s["status"] = "dropped"
            t["all"] += 1
            t["accounts"][uid] = t["accounts"].get(uid, 0) + 1
            sub = {"id": "mod-" + secrets.token_hex(6), "bot": bot["name"], "account": uid, **kept, "at": now, "status": "queued", "tries": 0}
            doc["subs"][sub["id"]] = sub
            return sub
        sub = await self._write(work)
        self.log(f"modules: {bot['name']}: {sub['tag']} {sha[:12]} queued ({len(raw)} bytes)")
        return sub

    async def drop(self, name):
        """A bot was deleted, or its name is used again: its waiting versions aren't checked, and no version plays. Those that
        passed stay in the public record."""
        await self.load()
        if any(s["bot"] == name and not s.get("retired") for s in self.doc["subs"].values()):
            await self._write(lambda doc, now: [s.update(retired=True, **({"status": "dropped"} if s["status"] in ("queued", "checking") else {})) for s in doc["subs"].values() if s["bot"] == name])

    def keeps_name(self, name):
        """Why a bot that runs here can't be renamed now, or None."""
        subs = [s for s in self.doc["subs"].values() if s["bot"] == name and not s.get("retired")]
        if any(s.get("approved") for s in subs):
            return f"{name} is approved for ranked games under this name. Ask us to rename it."
        return f"A version of {name} is being checked. Rename it when that's done." if any(s["status"] in ("queued", "checking") for s in subs) else None

    async def rename(self, name, to):
        """A bot's versions, under its new name."""
        await self._write(lambda doc, now: [s.update(bot=to) for s in doc["subs"].values() if s["bot"] == name and not s.get("retired")])
        self.enter(to)

    # ---------- checking ----------
    async def tick(self):
        """Starts the next check, one at a time, and saves the month's cost."""
        if not self.on:
            return None
        await self.load()
        await self.flush()
        if self.task and not self.task.done():
            return None
        lost = [s["id"] for s in self.doc["subs"].values() if s["status"] == "checking"]    # the relay restarted during its check
        if lost:
            await self._write(lambda doc, now: [doc["subs"][i].update(status="queued" if doc["subs"][i]["tries"] < TRIES else "error") for i in lost])
        q = sorted((s for s in self.doc["subs"].values() if s["status"] == "queued"), key=lambda s: s["at"])
        if not q or not self.open():
            return None
        self.task = asyncio.ensure_future(self._check(q[0]["id"]))
        return self.task

    async def _check(self, sid):
        try:
            def begin(doc, now):
                s = doc["subs"][sid]
                if s["status"] != "queued":
                    return None
                s.update(status="checking", tries=s["tries"] + 1)
                return dict(s)
            s = await self._write(begin)
            if not s:
                return
            t0 = time.monotonic()
            got = await self.sandbox.call("/check", s["sha256"], lambda: self.bytes_of(s["sha256"]), {}, CHECK_S)
            self.charge(time.monotonic() - t0)
            code = got.get("code") if got else None

            def end(doc, now):
                s = doc["subs"][sid]
                if s["status"] != "checking":       # dropped meanwhile
                    return dict(s)
                if got is None:
                    s["status"] = "queued" if s["tries"] < TRIES else "error"
                elif got.get("ok") is True and not code:
                    s.update(status="passed", done=now, fuel=number(got.get("heaviest_turn_fuel"), 10 ** 13))
                else:
                    s.update(status="failed", done=now, code=code if code in WHY else "crashed", against=got["against"] if got.get("against") in OPPONENTS else None, day=number(got.get("day"), 999))
                return dict(s)
            s = await self._write(end)
            self.log(f"modules: {s['bot']}: {s['tag']} {s['sha256'][:12]} {s['status']}{' ' + s['code'] if s.get('code') else ''}")
            if s["status"] == "passed":
                self.enter(s["bot"])
        except Exception as e:
            self.log(f"modules: check {sid}: {type(e).__name__}: {str(e)[:120]}")

    def playing(self, name, account=None):
        """The version a bot plays now: the last that passed."""
        subs = [s for s in self.doc["subs"].values() if s["bot"] == name and s["status"] == "passed" and not s.get("retired") and account in (None, s["account"])]
        return sorted(subs, key=lambda s: s["at"])[-1] if subs else None

    def withdrawn(self, sha):
        return any(s["sha256"] == sha and s["status"] == "withdrawn" for s in self.doc["subs"].values())

    def passed_at(self, sha):
        """When a module first passed its checks, or None."""
        return min((s["done"] for s in self.doc["subs"].values() if s["sha256"] == sha and s.get("done") and s["status"] in ("passed", "withdrawn")), default=None)

    def enter(self, name):
        """Brings the bot's registry entry to the version it plays."""
        e = self.reg.get(name)
        if e and e["mode"] == "module":
            s = self.playing(name)
            new = {**e, "module": s["sha256"] if s else None, "version": s["tag"] if s else None, "license": s["license"] if s else None, "link": s["repo"] if s else None}
            if self.reg.check(new) != e:
                self.reg.upsert(new)

    # ---------- playing ----------
    @staticmethod
    def pinned(entry, rec):
        """A bot's entry as a playtest has it: the version it was asked for with, though a newer one has passed since."""
        c = next((c for c in (rec.get(k) for k in ("bot", "outside", "outside2")) if c and c.get("name") == entry["name"]), None)
        return {**entry, **{k: c.get(k) for k in ("module", "version", "license", "link")}} if entry.get("mode") == "module" and c and c.get("module") else entry

    async def ask(self, entry, body, rated=None, took=lambda seconds: None):
        """One act v1 request: (action, why), as playtest_bots.HostedRunner's other ways to ask. rated: the account that a rated game counts for; took: is told its seconds."""
        import playtest_bots
        if not entry.get("module"):
            return None, "no module"
        await self.load()
        if self.withdrawn(entry["module"]):
            return None, "withdrawn"
        t0 = time.monotonic()
        got = await self.sandbox.call("/act", entry["module"], lambda: self.bytes_of(entry["module"]), body, RATED_ACT_S if rated else ACT_S)
        self.charge(time.monotonic() - t0, rated)
        took(time.monotonic() - t0)
        if got is None:
            return None, "unreachable"
        if got.get("fault") is not None:
            return None, FAULTS.get(got["fault"], "the module failed") if isinstance(got["fault"], str) else "the module failed"
        action = playtest_bots.parse_reply(got.get("action"))
        return action, None if action else "not an action"

    # ---------- what is shown ----------
    @staticmethod
    def why(s):
        """What went wrong with a version's checks, or None."""
        why = WHY.get(s.get("code")) if s["status"] == "failed" else "The checker isn't answering. We'll look into it." if s["status"] == "error" else None
        return why + f" It was playing {OPPONENTS[s['against']]}, day {s.get('day')}." if why and s.get("against") in OPPONENTS else why

    def shown(self, bot):
        """A bot's versions, for its owner: the one it plays and the last one submitted."""
        subs = [s for s in self.of(bot) if s["status"] != "withdrawn"]
        now, last = self.playing(bot["name"], bot.get("account")), subs[-1] if subs else None

        def one(s):
            return {**{k: s[k] for k in ("repo", "tag", "file", "license", "commit", "sha256", "status", "at")}, "why": self.why(s),
                    "ahead": sum(x["status"] in ("queued", "checking") and x["at"] < s["at"] for x in self.doc["subs"].values()) if s["status"] == "queued" else 0}
        return {"playing": one(now) if now else None, "last": one(last) if last else None}

    def public(self):
        """The versions that passed, of the bots that are listed: not of one that is hidden or gone."""
        return [{**{k: s[k] for k in ("bot", "repo", "tag", "file", "commit", "sha256", "size", "license")}, "tag": version_notes.fit(s["tag"]), **({"label": e["label"]} if (e := self.reg.get(s["bot"]) or {}).get("label") else {}), "passed": s["done"], "approved": (s.get("approved") or {}).get("at"),
                 "wasm": f"/playtest/api/hosted-bots/{s['sha256']}.wasm"}
                for s in sorted(self.doc["subs"].values(), key=lambda s: -s["at"])
                if s["status"] == "passed" and (self.reg.get(s["bot"]) or {"hidden": True}).get("hidden") is not True]

    # ---------- the operator ----------
    async def approve(self, name, sha, by, how):
        """Marks the version of a bot that passed as good for ranked games; its bots.json entry, which a person commits."""
        def work(doc, now):
            s = next((s for s in doc["subs"].values() if s["bot"] == name and s["sha256"] == sha and s["status"] == "passed"), None)
            if not s:
                raise ValueError("no such version that passed its checks")
            s["approved"] = {"at": now, "by": by, "how": how}
            return dict(s)
        s = await self._write(work)
        self.log(f"modules: {name}: {sha[:12]} approved by {by}: {how}")
        return {"name": name, "repo": s["repo"], "commit": s["commit"], "wasm": f"{s['repo']}/releases/download/{s['tag']}/{s['file']}", "sha256": sha}

    async def withdraw(self, sha, by):
        """Takes a module off: it isn't played, listed or served any more."""
        names = await self._write(lambda doc, now: [s.update(status="withdrawn", by=by) or s["bot"] for s in doc["subs"].values() if s["sha256"] == sha])
        self.held.pop(sha, None)
        for n in set(names):
            self.enter(n)
        self.log(f"modules: {sha[:12]} withdrawn by {by}")
        return len(names)

    async def retry(self, name):
        return len(await self._write(lambda doc, now: [s.update(status="queued", tries=0) or s for s in doc["subs"].values() if s["bot"] == name and s["status"] == "error"]))


def routes(app, mods, worker_token=None, bots=None):
    from analytics import client_addr
    downloads = Downloads(mods.clock)

    def answer(doc, status=200):
        return web.json_response(doc, status=status, headers={"Cache-Control": "no-store"})

    async def record(r):
        await mods.load()
        return answer({"modules": mods.public()})

    async def module(r):
        await mods.load()
        sha = r.match_info["sha"]
        sub = next((s for s in mods.doc["subs"].values() if s["sha256"] == sha and s["status"] == "passed"), None)
        if not sub:
            return answer({"error": "no such module"}, 404)
        # The address names the bytes, so the site's host keeps a copy (its own header), and those downloads never reach the limits below.
        # Not for good: a module that was withdrawn has to go. The tag takes it off at once (docs/hosted-bots-operator.md).
        headers = {"ETag": f'"{sha}"', "Cache-Control": "public, max-age=86400", "CDN-Cache-Control": "public, max-age=604800", "Vercel-Cache-Tag": f"module-{sha[:12]}"}
        if sha in r.headers.get("If-None-Match", ""):
            return web.Response(status=304, headers=headers)
        wait = downloads.refuse(client_addr(r.headers, r.remote), sub["size"])
        if wait is not None:
            return web.json_response({"error": "Too many downloads. Try again later."}, status=429, headers={"Retry-After": str(wait), "Cache-Control": "no-store"})
        # Somebody else's file: only ever a download.
        out = web.StreamResponse(headers={**headers, "Content-Type": "application/wasm", "Content-Disposition": f'attachment; filename="{sha}.wasm"', "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "default-src 'none'; sandbox"})
        downloads.sending += 1
        try:
            async with asyncio.timeout(SEND_S):     # sent here, so that a slow reader keeps its place among SENDS, and not for long
                raw = await mods.bytes_of(sha)
                out.content_length = len(raw)
                await out.prepare(r)
                if r.method != "HEAD":
                    for i in range(0, len(raw), 1 << 16):
                        await out.write(raw[i:i + (1 << 16)])
                await out.write_eof()
        except TimeoutError:
            if r.transport:
                r.transport.abort()
        finally:
            downloads.sending -= 1
        return out

    def who(s):
        """Who submitted it, for the operator: their Twitch name and how to reach them."""
        b = next((b for b in bots.of(s["account"]) if b["name"] == s["bot"]), {}) if bots else {}
        return {"twitch": b.get("owner"), "contact": b.get("contact")}

    async def admin(r):
        import playtest_bots
        got = r.headers.get("Authorization", "")
        if not worker_token or not hmac.compare_digest(got.encode(), f"Bearer {worker_token}".encode()):
            return answer({"error": "unauthorized"}, 401)
        await mods.load()
        if r.method == "GET":
            return answer({"on": mods.on, "usd": round(mods.spent(), 4), "cap": mods.cap, "rated_usd": round(mods.rated_spent(), 4), "rated_cap": mods.cap * RATED_PART, "subs": [{**s, **who(s)} for s in sorted(mods.doc["subs"].values(), key=lambda s: s["at"])]})
        try:
            b = await r.json()
            typed = str(b.get("name") or "")
            do, name, sha, by = b.get("do"), playtest_bots.bot_id(typed), str(b.get("sha256") or ""), str(b.get("by") or "operator")[:40]
            if do == "approve":
                return answer({"ok": True, "entry": await mods.approve(name, sha, by, str(b.get("how") or "")[:200])})
            if do == "submit" and bots:
                given = fields(b.get("module"))
                await bots.all()
                bot = bots.named(name)
                if bot and not bot.get("deleted") and (bot.get("account") or not bot.get("module")):
                    raise ValueError("that name is somebody's, or a bot with a key")
                got = None
                if not bot or bot.get("deleted"):
                    await bots.change("add", typed, by, b.get("owner"), hidden=b.get("hidden") is True, module=True, dry=True)
                    got = await mods.fetch({"owner": b.get("owner")}, given)       # first, so that a refusal leaves no bot behind
                    await bots.change("add", typed, by, b.get("owner"), hidden=b.get("hidden") is True, module=True)
                    await mods.drop(name)
                    bot = bots.named(name)
                sub = await mods.submit(bot, given, got=got)
                return answer({"ok": True, "id": sub["id"], "sha256": sub["sha256"], "commit": sub["commit"]})
            if do == "withdraw":
                return answer({"ok": True, "versions": await mods.withdraw(sha, by)})
            if do == "retry":
                return answer({"ok": True, "versions": await mods.retry(name)})
        except (ValueError, AttributeError) as e:
            return answer({"error": str(e)[:600]}, 400)
        return answer({"error": "do: approve, submit, withdraw or retry"}, 400)

    app.router.add_get("/playtest/api/hosted-bots", record)
    app.router.add_get("/playtest/api/hosted-bots/{sha}.wasm", module)
    app.router.add_get("/playtest/admin/modules", admin)
    app.router.add_post("/playtest/admin/modules", admin)
