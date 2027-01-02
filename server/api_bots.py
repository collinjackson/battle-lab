"""The bots that connect over the bot API (docs/bot-api-operator.md), registered in the relay's store: who each one
is, whether it is on, its key and what was changed. They are unranked, and anyone may pick one for a
playtest unless it is hidden. People add their own at /bots (server/my_bots.py); the operator adds and turns off any.

Store playtest/api-bots.json, written only through _write():
  {"bots": {ID: {"id", "name" (in lower case: playtest_bots.bot_id), "label" (as typed, when it has capitals: called()), "owner", "enabled", "created", "updated",
                 "key": {"sha256", "hint" (its last 4 characters), "issued"} | null,
                 "log": [{"at", "by", "what"}],
                 "account" (the Twitch id it belongs to; none: the operator added it), "hidden",
                 "source" (where its owner says its code is: source_link(); their claim, not checked),
                 "repo" ({"link", "ok", "at"}: whether that link was a public repository on GitHub when we asked (repos.py); none: not asked yet, or another host),
                 "module": true (it runs here: server/modules.py; it has no key),
                 "cos": [CO, ...] (its owner's order, for a bot that runs here and can't be asked: co_pick.preferred(). Nobody else is told; none: no list),
                 "profile": {"description", "picture"} (what its owner put on its page, server/profiles.py; "picture" is one of server/pictures.py's; none: neither; "auto": true: we drew that
                 picture, and its owner hasn't saved one; "plain": true: none was chosen, so it's never given one),
                 "contact" (how to reach its owner; private: only its owner and the operator are ever shown it),
                 "held": "bot" | "account" (Battle Lab turned it off, or blocked its account: its owner can't turn it on),
                 "playtests": "owner" (only its owner may ask for playtests of it; none: anyone may),
                 "largest" (the longest side, in tiles, of the maps it plays, its owner's choice; null: the most that playtests take; none: never said, and its registry entry's rules stay),
                 "games" (how many it plays at once, 1 to GAMES: its owner's choice; none: its registry entry's caps),
                 "ladder": {"on"} (its owner's switch for the unverified ladder, server/ladder.py; none: off),
                 "practice": {"on", "rated": when its owner accepted that a provisional rating is public, or none, "idle": when such a bot was turned off} (the same for practice games, server/practice.py),
                 "was" (its names before; like a deleted bot's, only its account can use them again),
                 "deleted" (when; the record stays, so that only its account can use the name again)}},
   "closed": true while nobody may add a bot at /bots,
   "blocked": {TWITCH ID: {"at", "by"}},
   "unwritten": {TWITCH ID: {"at", "by"}} (accounts that may not set a description, picture or note any more),
   "portraits" (when the bots from before a new one got a portrait were given theirs: once),
   "today": {"day", "new" (bots added at /bots), "accounts": {TWITCH ID: {"new", "keys", "changes", "renames", "profiles"}}}}
A key is random, shown once when issued, and kept only as its hash. How a bot plays (maps, caps) is its
entry in playtest_bots.Registry, under the same name; add() makes both.

Every limit is checked on the copy that is then written, and the write fails if the file has changed since, so
requests sent together can't pass one.

Operator route (bearer EXHIBITION_TOKEN; tools/bot-api-admin.py):
  GET  /playtest/admin/api-bots        the records, without key hashes, "closed" and "blocked"
  POST /playtest/admin/api-bots        {"do": "add", "name", "owner"[, "hidden": true, "source", "caps", "rules"]}
                                       {"do": "on" | "off" | "hide" | "show" | "rotate" | "revoke" | "delete", "name"}
                                       {"do": "details", "name"[, "source": a link][, "contact"]}      "" clears one
                                       {"do": "games", "name", "games": 1 to 4}
                                       {"do": "ladder", "name", "on": true | false}      server/ladder.py; "practice" likewise, server/practice.py
                                       {"do": "block" | "unblock", "name" (a bot of the account) or "account" (its Twitch id)}
                                       {"do": "open" | "close"}      adding bots at /bots      ("by": who asked, for the log)
                                       -> {"ok", "bot"[, "key" (add, rotate)]}
A hidden bot is off the public list and plays only its owner's playtests and the operator's.
"""
import asyncio, contextlib, hashlib, hmac, json, re, secrets, time, unicodedata

from aiohttp import web

import co_pick
import pictures
import repos
import version_notes
from playtest_bots import NEVER_ARENA, WHO, bot_id

NAME = "playtest/api-bots.json"
FRESH_S = 60            # another instance's change is seen within this
LOG = 200
GAMES, PER_DAY, PER_DAY_WAS = 4, 60, 20      # games at once a bot's owner may choose; games a day of a bot added at /bots, and before Dec 30, 2026
DO = ("add", "on", "off", "hide", "show", "rotate", "revoke", "delete", "details", "games", "largest", "playtests", "ladder", "practice", "profile", "cos")
# One account, at /bots: bots it has (off ones too), bots it adds in a day, keys it replaces in a day, changes of any
# kind in a day, names it has ever used. ALL_NEW: bots added in a day by everyone together. RENAMES and PROFILES: an account's in a day. Days are UTC.
BOTS, NEW, KEYS, CHANGES, NAMES, ALL_NEW, RENAMES, PROFILES = 3, 3, 10, 60, 12, 30, 3, 20
DESCRIPTION_MAX = 280
SMALLEST = 5        # the least "largest" there can be (playtest_bots.clean_entry)
LOOK_S = 600        # between tries at a source link that GitHub didn't answer for
# Not inside a new bot's name, whatever its case, dashes or look-alike digits (skeleton): our bots, others' bots, staff.
OURS = ("flakbot", "juggermaster", "creedfish", "commanderwars", "jakeman", "battlelab", "official", "admin", "operator", "moderator", "verified")
# Not a word of it (the parts between dashes) either.
WORDS = ("mod", "mods", "staff", "support", "system", "referee")
# Not the whole name: ids and words this site uses.
TAKEN = ("outside", "outside2", "bot", "bots", "guide", "new", "arena", "awbw", "house")
# Slurs, as hashes (_mark) so that this file doesn't list them: anywhere in a name, and as a whole word of it.
SLURS = {"3ebcfa75dd9f", "4b8016e08fe0", "4f2d95f94548", "78abe5c86391", "86e04cc9d808", "876e618065ac", "9e39b011aec7", "a6e4c37c97ef",
         "adfee3ca039d", "c88f0c9032f7", "d59a89288387", "df2b5cb49d85", "e4e74d69bee1", "f8d35cba1f7d"}
SLUR_WORDS = {"0a5c252a4799", "0b64aad2b9ae", "1ba5519e5401", "1ff182f8a10c", "23b67b88ea75", "3be00c6c9381", "3ea2f1a3aab3", "429f28d992df",
              "44ec68945388", "4a6ad6c220fa", "4d8e6afbb76d", "4e6592aaa8d0", "553636464faf", "586bfe55e706", "642aed3ae6fe", "682ab2d90929",
              "6be7d12de82a", "868e35d27fec", "8febc255026f", "9a0421fa62ed", "9bbaca9f3676", "abce0528bc75", "c64e64bd914e", "cf78116183f4",
              "d494b9e9ddb8", "daf4f114b05f", "dc293951f78b", "ed8d5ee46faf", "ef52a4558210", "f481ba5848fd", "f8f39aceaf54"}


# A source link is one repository's own page on a known code host: no file, download, query or fragment, and none of the
# host's own pages (its sign-in among them) that have a repository's shape.
SOURCE = re.compile(r"https://(?:(?:github\.com|codeberg\.org|bitbucket\.org)/([a-z0-9][a-z0-9_.-]*)/[a-z0-9_.-]+"
                    r"|gitlab\.com/([a-z0-9][a-z0-9_.-]*)(?:/[a-z0-9_.][a-z0-9_.-]*){1,4}|(?:(?:git|hg)\.)?sr\.ht/~[a-z0-9_-]+/[a-z0-9_.-]+)", re.I | re.A)
SOURCE_MAX = 200
NOT_OWNERS = {"login", "logout", "join", "signup", "session", "sessions", "settings", "account", "oauth", "users", "user", "orgs", "organizations", "apps", "marketplace",
              "sponsors", "features", "topics", "collections", "explore", "search", "notifications", "stars", "enterprise", "about", "site", "security", "contact", "help",
              "dashboard", "admin", "api", "assets", "uploads", "groups", "projects", "snippets", "repo", "attachments", "avatars", "import", "new", "raw", "blob", "archive"}


def source_link(text):
    """An owner's source link as kept, None for an empty one; ValueError for anything but a repository's page."""
    s = str(text or "").strip().rstrip("/")
    if not s:
        return None
    m = SOURCE.fullmatch(s) if len(s) <= SOURCE_MAX else None
    parts = s.lower().split("/")[3:]
    if not m or (m[1] or m[2] or "").lower() in NOT_OWNERS or any(p.strip(".") == "" for p in parts) or m[2] and set(parts) & {"raw", "blob", "archive", "uploads", "tree"}:
        raise ValueError("The source is a link to a repository on GitHub, GitLab, Codeberg, Bitbucket or SourceHut, like https://github.com/you/your-bot")
    return s


def contact_of(text):
    """A contact as kept, None for an empty one."""
    s = str(text or "").strip()
    if len(s) > 80 or not s.isprintable():
        raise ValueError("How to reach you: up to 80 characters, on one line")
    return s or None


def description(text, longest=DESCRIPTION_MAX, what="description", lines=False):
    """An author's description, or other words, as kept: one paragraph of plain text, None for an empty one; ValueError if it's too long. Control characters, those that turn
    text around or can't be seen, and piles of accents are taken out. lines: line breaks stay, and no more than one empty line in a row."""
    s, out, marks = unicodedata.normalize("NFC", str(text or "")), [], 0
    for c in s.replace("\r\n", "\n") if lines else s:
        kind = unicodedata.category(c)
        if c.isspace() or kind in ("Zl", "Zp"):
            c = "\n" if lines and (c in "\r\n" or kind in ("Zl", "Zp")) else " "
        elif kind[0] == "C":
            continue
        marks = marks + 1 if kind[0] == "M" else 0
        if marks <= 2:
            out.append(c)
    s = "\n".join(" ".join(x.split()) for x in "".join(out).split("\n")).strip()
    s = re.sub(r"\n{3,}", "\n\n", s)
    if len(s) > longest:
        raise ValueError(f"The {what} is {len(s)} characters long. Keep it to {longest}.")
    return s or None


class Refusal(ValueError):
    """What an owner may not do, with its HTTP status."""

    def __init__(self, status, why):
        super().__init__(why)
        self.status = status


def skeleton(name):
    """A name without what makes look-alikes: case, dashes, digits for letters (I and l are one letter, so are O and 0, B and 8)."""
    return re.sub(r"[^a-z0-9]", "", str(name).lower().translate(str.maketrans("0123456789i", "olzeasgtb9l"))).replace("rn", "m").replace("vv", "w")


def words(name):
    """A name's words: the parts between dashes, and those that begin with a capital."""
    return {w for x in str(name).split("-") for w in (x, *re.split(r"(?<=[a-z0-9])(?=[A-Z])", x)) if w}


def _mark(text):
    return hashlib.sha256(("name:" + text).encode()).hexdigest()[:12]


def rude(name):
    s, parted = skeleton(name), [skeleton(w) for w in words(name)]
    parts = {s[i:j] for i in range(len(s)) for j in range(i + 4, min(len(s), i + 12) + 1)}
    return any(_mark(p) in SLURS for p in parts) or any(_mark(w) in SLUR_WORDS for w in (*parted, s))


def name_taken(name, others):
    """Why a new bot can't be called this, or None. others: the names in use, labels and AWBW names too."""
    s = skeleton(name)
    if any(skeleton(x) in s for x in OURS) or {skeleton(w) for w in words(name)} & {skeleton(w) for w in WORDS}:
        return f"{name} has a reserved word in it"
    if rude(name):
        return "Pick another name"
    # Which one isn't said: it may be hidden.
    return f"{name} is too close to another bot's name" if any(o and skeleton(o) == s for o in others) else None


def unfit(text):
    """Whether a word of a text is one that a description can't have. Markdown's marks in a word don't hide it."""
    return any(rude(w) for t in {text or "", re.sub(r"[\\*_`]", "", text or "")} for w in re.findall(r"[^\W_]+", t))


def _polite(text, what):
    """That text, unless a word of it is unfit()."""
    if unfit(text):
        raise Refusal(400, f"Write the {what} in other words.")
    return text


def version_note(text):
    """What an author says changed in a version, as kept, or None."""
    return _polite(description(text, version_notes.LONGEST, "note", lines=True), "note")


def version_name(text, taken, bot):
    """What an author calls a version of a bot, as kept, or None. taken: the names of its others."""
    to = _polite(description(text, version_notes.NAME, "name"), "name")
    if to and any(to.casefold() == x.casefold() for x in taken if x):
        raise Refusal(409, f"Another version of {bot} is called {to}.")
    return to


def called(bot):
    """A bot's name as its owner typed it."""
    return bot.get("label") or bot["name"]


def renamed_by_us(bot):
    """{"from", "at"} when the name a bot has now is one Battle Lab gave it, for its owner; else None."""
    last = next((x for x in reversed(bot["log"]) if x["what"] == "add" or x["what"].startswith("rename from ")), None)
    return {"from": last["what"].removeprefix("rename from "), "at": last["at"]} if last and last["what"] != "add" and last["by"] != "owner" else None


def _call(bot, typed):
    bot.pop("label", None)
    if typed != bot["name"]:
        bot["label"] = typed


def names_of(bot):
    return [bot["name"], *bot.get("was", ())]


def digest(key):
    # Plain SHA-256 is enough: the keys are 32 random bytes, not passwords.
    return hashlib.sha256(key.encode()).hexdigest()


def shown(bot):
    k = bot.get("key")
    return {**bot, "key": {"hint": k["hint"], "issued": k["issued"]} if k else None}


def day_of(now):
    return time.strftime("%Y-%m-%d", time.gmtime(now))


class ApiBots:
    def __init__(self, store, registry, clock=time.time, log=print):
        self.store, self.reg, self.clock, self.log = store, registry, clock, log
        self.doc, self.bots, self.read_at, self.loaded = {"bots": {}}, {}, None, False      # loaded: read at least once, so a bot that isn't in it doesn't exist
        self.lock = asyncio.Lock()
        self.public, self.later = repos.public, {}      # asks GitHub about a link; {a link it didn't answer for: when to ask again}
        self.runner = None      # playtest_bots.HostedRunner: the playtests and connections a rename has to look at

    def _read(self):
        """(the document, generation). A file that can't be read raises, so it is never written over."""
        raw, gen = self.store.read_gen(NAME)
        doc = json.loads(raw) if raw else {}
        return {**doc, "bots": doc["bots"] if raw else {}}, gen

    def _keep(self, doc):
        self.doc, self.bots, self.read_at, self.loaded = doc, doc["bots"], self.clock(), True

    async def _refresh(self):
        if self._fresh():       # nobody waits here for someone else's change
            return
        async with self.lock:
            if not self._fresh():
                self.read_at = self.clock()
                try:
                    self._keep((await asyncio.get_running_loop().run_in_executor(None, self._read))[0])
                except Exception as e:      # the last good copy serves on
                    self.log(f"bot api: records: {type(e).__name__}: {str(e)[:120]}")

    def _fresh(self):
        return self.read_at is not None and self.clock() - self.read_at < FRESH_S

    async def all(self):
        await self._refresh()
        return self.bots

    async def by_key(self, key):
        """The record of the enabled bot this key belongs to, or None."""
        await self._refresh()
        d = digest(key)
        return next((b for b in self.bots.values() if b["enabled"] and b["key"] and hmac.compare_digest(b["key"]["sha256"], d)), None)

    def named(self, name):
        return next((b for b in self.bots.values() if b["name"] == bot_id(name)), None)

    def named_before(self, name):
        return any(bot_id(name) in b.get("was", ()) for b in self.bots.values())

    def of(self, uid):
        """An account's bots, without the deleted ones."""
        return [b for b in self.bots.values() if uid and b.get("account") == str(uid) and not b.get("deleted")]

    def owns(self, uid, name):
        return any(b["name"] == bot_id(name) for b in self.of(uid))

    def housemates(self, name):
        """This bot and its account's others: they share one account's games at once."""
        uid = (self.named(name) or {}).get("account")
        return {bot_id(name), *(b["name"] for b in self.bots.values() if uid and b.get("account") == uid)}

    async def _write(self, work):
        """work(doc, now) changes a fresh copy of the document, or raises, and gives the answer. In self.lock."""
        def attempt():
            for _ in range(5):
                doc, gen = self._read()
                out = work(doc, int(self.clock()))
                if self.store.write_if(NAME, json.dumps(doc), gen):
                    return doc, out
            raise RuntimeError("the records kept changing")
        doc, out = await asyncio.get_running_loop().run_in_executor(None, attempt)
        self._keep(doc)
        return out

    def _others(self):
        """Every name outside these records that a new one could be taken for."""
        import playtest as pt
        mine = {n for b in self.bots.values() for n in names_of(b)}
        return [*TAKEN, *pt.HOUSE_BOTS, *(h["label"] for h in pt.HOUSE_BOTS.values()), *pt.FLAKBOTS, *(f["name"] for f in pt.FLAKBOTS.values()), *pt.FORMER,
                *(e.get(k) for e in self.reg.doc["bots"].values() if e["name"] not in mine for k in ("name", "label", "awbw"))]

    def _portrait(self, bots):
        """A new bot's picture: a CO's portrait that no bot has, as long as there is one (pictures.spare()). Hidden bots' count too, and ours."""
        import playtest as pt
        had = [*((b.get("profile") or {}).get("picture") for b in bots.values() if not b.get("deleted")), *(h.get("picture") for h in pt.HOUSE_BOTS.values())]
        v = pictures.spare(had, self.reg.cos_all, secrets.choice)
        return {"picture": v, "auto": True} if v else {}

    async def portraits(self):
        """Once: a portrait for each listed bot of an account that has no picture and whose owner never saved a profile without one."""
        await self.all()
        if not self.loaded or self.doc.get("portraits"):
            return

        def work(doc, now):
            if doc.get("portraits"):
                return []
            doc["portraits"], out = now, []
            for b in sorted(doc["bots"].values(), key=lambda b: (b["created"], b["id"])):
                p = b.get("profile") or {}
                if (not b.get("account") or b["account"] in (doc.get("blocked") or {}) or b.get("deleted") or b.get("held") or b.get("hidden") or not b["enabled"] or p.get("picture") or p.get("plain")
                        or any(x["what"] == "profile" for x in b["log"])):
                    continue
                b["profile"] = {**p, **self._portrait(doc["bots"])}
                b["log"] = [*b["log"], {"at": now, "by": "operator", "what": "portrait"}][-LOG:]
                out.append(called(b))
            return out
        async with self.lock:
            out = await self._write(work)
        self.log(f"bot api: portraits for {len(out)} bots from before")

    def not_ours(self):
        """Every name that a bot which isn't Battle Lab's own has or had (server/house_bots.py)."""
        import playtest as pt
        ours = {f"house-{b}" for b in pt.HOUSE_BOTS}      # how one of ours is entered as another bot would be
        return [*(n for b in self.bots.values() for n in names_of(b)), *(e.get(k) for e in self.reg.doc["bots"].values() if e["name"] not in ours for k in ("name", "label", "awbw"))]

    @staticmethod
    def _spend(doc, now, uid, do):
        """Counts one change by an account, or refuses it."""
        if uid in (doc.get("blocked") or {}):
            raise Refusal(403, "This account can't change bots here.")
        if (doc.get("today") or {}).get("day") != day_of(now):
            doc["today"] = {"day": day_of(now), "new": 0, "accounts": {}}
        t = doc["today"]
        a = t["accounts"].setdefault(uid, {"new": 0, "keys": 0, "changes": 0})
        if do == "add":
            if doc.get("closed"):
                raise Refusal(403, "New bots are closed for now.")
            if sum(b.get("account") == uid and not b.get("deleted") for b in doc["bots"].values()) >= BOTS:
                raise Refusal(409, f"You have {BOTS} bots, the most an account can have. Delete one to add another.")
            if a["new"] >= NEW:
                raise Refusal(429, f"You can add {NEW} bots a day. Try again after 00:00 UTC.")
            if t["new"] >= ALL_NEW:
                raise Refusal(429, "Too many new bots today. Try again after 00:00 UTC.")
            t["new"] += 1
            a["new"] += 1
        if do == "rotate":
            if a["keys"] >= KEYS:
                raise Refusal(429, f"You can replace {KEYS} keys a day. Try again after 00:00 UTC.")
            a["keys"] += 1
        if do == "rename":
            if a.get("renames", 0) >= RENAMES:
                raise Refusal(429, f"You can rename {RENAMES} times a day. Try again after 00:00 UTC.")
            a["renames"] = a.get("renames", 0) + 1
        if do in ("profile", "note") and uid in (doc.get("unwritten") or {}):
            raise Refusal(403, f"Battle Lab turned off {'notes' if do == 'note' else 'descriptions and pictures'} for this account.")
        if do == "profile":
            if a.get("profiles", 0) >= PROFILES:
                raise Refusal(429, f"You can change profiles {PROFILES} times a day. Try again after 00:00 UTC.")
            a["profiles"] = a.get("profiles", 0) + 1
        if a["changes"] >= CHANGES:
            raise Refusal(429, "Too many changes today. Try again after 00:00 UTC.")
        a["changes"] += 1

    async def change(self, do, name, by, owner=None, caps=None, rules=None, hidden=False, account=None, source=None, contact=None, module=False, games=None, on=None, rated=False, hidden_ok=False, module_ok=False, profile=None, cos=None, private=False, dry=False, largest=None, playtests=None):
        """(record, the new key or None). ValueError with what's wrong. account: {"id", "login"} of the signed-in
        owner asking (server/my_bots.py), who may change only their own; None: the operator, who may change any. module: with
        "add", a bot that runs on Battle Lab (server/modules.py), which has no key. rated: with "practice", on: a provisional rating too;
        only its owner can ask for that (one_bot.only() turns their others off). hidden_ok: even for a hidden bot (server/practice.py's trial). module_ok: and for one that runs here, rated. profile: with "profile", {"description", "picture"}, each of them
        or both; None or "" clears one. cos: with "cos", the order in which it takes COs, [] for none. private: with "add", a bot whose author will seal it (server/signup.py): it has no key until they ask for one ("rotate"). dry: only raises what would stand in the way.
        largest: with "add" and "largest", the longest side of a map it plays, None for any. playtests: with "add" and "playtests", who may ask for playtests of it, "anyone" or "owner"."""
        if do not in DO:
            raise ValueError("do: " + ", ".join(DO))
        if do == "games" and (isinstance(games, bool) or not isinstance(games, int) or not 1 <= games <= GAMES):
            raise ValueError(f"games at once: 1 to {GAMES}")
        if do in ("ladder", "practice") and not isinstance(on, bool):
            raise ValueError("on: true or false")
        if playtests not in (WHO if do == "playtests" else (None, *WHO)):
            raise ValueError("playtests: " + " or ".join(WHO))
        if largest is not None and (isinstance(largest, bool) or not isinstance(largest, int) or not SMALLEST <= largest <= self.reg.max_side):
            raise ValueError(f"The largest map: a whole number up to {self.reg.max_side}")
        uid = str(account["id"]) if account else None
        typed, name = name, bot_id(name)
        given = {**({} if source is None else {"source": source_link(source)}), **({} if contact is None else {"contact": contact_of(contact)})}
        about = {}
        if do == "cos":
            cos = co_pick.order_of(cos, self.reg.cos_all)
        if do == "profile":
            if not isinstance(profile, dict) or not profile or set(profile) - {"description", "picture"}:
                raise ValueError("profile: description, picture")
            about = {k: description(v) if k == "description" else pictures.clean(v, self.reg.cos_all) for k, v in profile.items()}
            if about.get("description") and any(rude(w) for w in re.findall(r"[^\W_]+", about["description"])):
                raise ValueError("Write the description in other words.")
        if account:
            owner, by, caps, rules = str(account["login"]), "owner", None, None
            import playtest as pt
            if do in ("add", "rename") and any(owner.casefold() != a and skeleton(owner) == skeleton(a) for a in pt.OUR_AUTHORS):
                raise Refusal(403, "Your Twitch name is too close to the one that our own bots are listed under. Ask on Discord.")
        async with self.lock:
            entry = None
            if do == "add":
                owner = str(owner or "").strip()
                if len(owner) > 60 or not owner.isprintable():
                    raise ValueError("owner: up to 60 printable characters")
                if not isinstance(hidden, bool):
                    raise ValueError("hidden: true or false")
                entry = {"name": typed, "author": owner, "mode": "module" if module else "session", "hidden": hidden, **({"rules": {"fog": True, "funds": list(self.reg.funds_all)}} if module else {}), **({"caps": caps} if caps else {}), **({"rules": rules} if rules else {})}
                self.reg.check(entry)       # before anything is written
            others = self._others()

            def work(doc, now):
                bots = doc["bots"]
                bot = next((b for b in bots.values() if b["name"] == name), None)
                old = bot if bot and bot.get("deleted") and uid and bot.get("account") == uid else None     # its account's own, deleted: the name can come back
                if do == "add":
                    if bot and not old:
                        raise ValueError(f"{typed} is taken")
                    if old and old.get("held"):
                        raise Refusal(403, f"Battle Lab turned {typed} off.")
                    if old and bool(old.get("module")) != module and self._played(old["id"]):
                        # Its rating would come back with it: of games that nobody could check, for a bot that counts as verified, or the other way around.
                        raise Refusal(409, f"{typed} has played rated games {'on Battle Lab' if old.get('module') else 'from your computer'}. Pick another name for a bot that runs {'on Battle Lab' if module else 'there'}.")
                    self._may_have(bots, typed, uid, others, old)
                elif not bot or uid and bot.get("account") != uid or bot.get("deleted"):
                    raise Refusal(404, f"no bot called {typed}")
                nm = called(bot) if bot and do != "add" else typed
                if do != "add" and bot.get("module") and do in ("rotate", "revoke"):
                    raise Refusal(409, f"{nm} runs on Battle Lab and has no key.")
                if uid:
                    if bot and bot.get("held") and (do in ("on", "rotate", "profile") or do == "details" and given.get("source") not in (None, bot.get("source"))):
                        raise Refusal(403, f"Battle Lab turned {nm} off.")
                    self._spend(doc, now, uid, do)
                if do == "add":
                    bot = old or {"id": "bot-" + secrets.token_hex(6), "name": name, "created": now, "log": [], **({"account": uid} if uid else {})}
                    bot.update(owner=owner, enabled=True, hidden=hidden)
                    if uid:
                        bot["profile"] = self._portrait(bots)
                    _call(bot, typed)
                    bot.pop("deleted", None)
                    bot.pop("module", None)
                    bot.pop("private", None)
                    if private:
                        bot["private"] = True
                    if module:
                        bot["module"] = True
                    self._let_go(bots, name, bot)
                    bots[bot["id"]] = bot
                for b in bots.values() if uid else ():
                    if b.get("account") == uid:
                        b["owner"] = owner      # the name their account has now
                for k in ("source", "contact"):
                    if do in ("add", "delete") or do == "details" and k in given:
                        bot.pop(k, None)
                    if do in ("add", "details") and given.get(k):
                        bot[k] = given[k]
                if (r := bot.get("repo")) and (r["link"] != bot.get("source") or not r["ok"] and "source" in given):
                    del bot["repo"]     # another link, or the same one again after a no
                if do == "profile":
                    bot["profile"] = {k: v for k, v in {**(bot.get("profile") or {}), **about, **({"auto": None, "plain": not about["picture"]} if "picture" in about else {})}.items() if v}
                if do == "cos":
                    bot.pop("cos", None)
                    if cos:
                        bot["cos"] = cos
                key = None
                if do == "rotate":
                    bot.pop("private", None)
                if module or bot.get("module") or do == "add" and private:
                    bot["key"] = None
                elif do in ("add", "rotate"):
                    key = "blab_" + secrets.token_urlsafe(32)
                    bot["key"] = {"sha256": digest(key), "hint": key[-4:], "issued": now}
                elif do in ("revoke", "delete"):
                    bot["key"] = None
                if do == "games":
                    if bot.get("module"):
                        raise Refusal(409, f"{nm} runs on Battle Lab, which sets how many games it plays.")
                    bot["games"] = games
                if do == "largest" or do == "add" and uid:      # a deleted bot's name used again starts from what is said now
                    bot["largest"] = largest
                if do in ("add", "playtests"):
                    bot.pop("playtests", None)
                    if playtests == "owner":
                        bot["playtests"] = "owner"
                if do in ("ladder", "practice"):
                    these, shown = ("The ladder is", "ladder games and ratings") if do == "ladder" else ("Practice games are", "practice games and results")
                    why = None if not on else (f"{nm} runs on Battle Lab. {these} for bots that connect over the bot API." if bot.get("module") and not (module_ok and rated) else
                                               f"{nm} is hidden. List it first: {shown} are public." if bot.get("hidden") and uid and not hidden_ok else
                                               f"{nm} plays playtests only." if NEVER_ARENA.search(name) else None)
                    if why:
                        raise Refusal(409, why)
                    rate = do == "practice" and on and rated
                    if rate and not uid and bot.get("account"):
                        raise Refusal(403, f"Only {nm}'s owner can turn its rating on.")
                    had = (bot.get(do) or {}).get("rated")
                    bot[do] = {"on": on, **({"rated": now} if rate else {"rated": had, "idle": now} if had and not on else {})}
                if do in ("on", "off"):
                    bot["enabled"] = do == "on"
                elif do in ("hide", "show"):
                    bot["hidden"] = do == "hide"
                elif do == "delete":
                    bot.update(enabled=False, deleted=now)
                    for k in ("ladder", "practice", "profile", "cos", "notes", "names"):
                        bot.pop(k, None)
                if not uid and do == "on":
                    bot.pop("held", None)
                elif not uid and do in ("off", "revoke"):
                    bot["held"] = "bot"
                bot["updated"] = now
                bot["log"] = [*bot["log"], {"at": now, "by": by, "what": do}][-LOG:]
                return bot, key
            if dry:
                work(json.loads(json.dumps(self.doc)), int(self.clock()))
                return None, None
            bot, key = await self._write(work)
            self._enter(bot, entry)
            for b in self.of(uid):
                self._enter(b)
        self.log(f"bot api: {name}: {do} by {by}{f' (account {uid})' if uid else ''}")
        return bot, key

    async def rest(self, ids):
        """Takes bots out of rated practice games: their owner turned on another (server/one_bot.py)."""
        def work(doc, now):
            for b in (doc["bots"][i] for i in ids if i in doc["bots"]):
                if (p := b.get("practice") or {}).get("on") and p.get("rated"):
                    b["practice"] = {"on": False, "rated": p["rated"], "idle": now}
                    b["log"] = [*b["log"], {"at": now, "by": "owner", "what": "rated games off: another bot's are on"}][-LOG:]
        async with self.lock:
            await self._write(work)

    def _played(self, id):
        """Whether a bot has played rated games of server/practice.py."""
        practice = getattr(getattr(self.runner, "api", None), "practice", None)
        return bool(practice and (practice.doc["bots"].get(id) or {}).get("rated"))

    @staticmethod
    def _may_have(bots, name, uid, others, *own):
        """Refuses a name for a bot of this account (None: the operator's). own: records that don't stand in its way."""
        used = {n for b in bots.values() if uid and b.get("account") == uid for n in names_of(b)}
        if uid and bot_id(name) not in used and len(used) >= NAMES:
            raise Refusal(409, f"You have used {NAMES} names. Use one of them again.")
        theirs = [n for b in bots.values() if not any(b is o for o in own) for n in names_of(b)
                  if n == b["name"] or not uid or b.get("account") != uid]      # an account's own old names are free to it
        why = name_taken(name, [*others, *theirs])
        if why:
            raise ValueError(why)

    @staticmethod
    def _let_go(bots, name, bot):
        """An old name that one of the account's bots takes again is that bot's now."""
        for b in bots.values():
            if b is not bot and name in b.get("was", ()):
                b["was"].remove(name)

    async def rename(self, name, to, by, account=None):
        """Gives a bot another name; its record, key, settings and today's games stay. Refused while it has a game: a
        playtest knows its bots by name. Finished ones keep the old name. Other capitals in the same name only change what is
        shown, so they can at any time, and don't count as a rename. account: as for change."""
        uid = str(account["id"]) if account else None
        self.reg.check({"name": to, "author": "-", "mode": "session"})
        name, typed, to = bot_id(name), to, bot_id(to)
        run = self.runner
        if run:
            await run.modules.load()
        # The playtests' lock: no game of the bot's is asked for or starts meanwhile.
        async with run.pt.lock if run else contextlib.nullcontext(), self.lock:
            others = self._others()
            busy = run and run.pt.unfinished(name)

            def work(doc, now):
                bots = doc["bots"]
                bot = next((b for b in bots.values() if b["name"] == name), None)
                if not bot or uid and bot.get("account") != uid or bot.get("deleted"):
                    raise Refusal(404, f"no bot called {name}")
                if uid and bot.get("held"):
                    raise Refusal(403, f"Battle Lab turned {called(bot)} off.")
                if typed == called(bot):
                    raise ValueError(f"It's called {typed} already.")
                mine = bot.get("account")
                old = next((b for b in bots.values() if b is not bot and b["name"] == to and b.get("deleted") and mine and b.get("account") == mine), None)      # deleted, and its name used again
                if old and old.get("held"):
                    raise Refusal(403, f"Battle Lab turned {typed} off.")
                self._may_have(bots, typed, mine, others, bot, old)
                why = None if to == name else f"{called(bot)} has a game being played or waiting. Rename it when its playtests are done." if busy else bot.get("module") and run and run.modules.keeps_name(name)
                if why:
                    raise Refusal(409, why)
                if uid:
                    self._spend(doc, now, uid, "rename" if to != name else "label")
                before, was = called(bot), [*bot.get("was", []), name]
                if old:
                    was += old.get("was", [])
                    del bots[old["id"]]
                self._let_go(bots, to, bot)
                bot.update(name=to, was=[n for n in dict.fromkeys(was) if n != to], updated=now)
                _call(bot, typed)
                if uid:
                    bot["owner"] = str(account["login"])
                bot["log"] = [*bot["log"], {"at": now, "by": "owner" if uid else by, "what": f"rename from {before}"}][-LOG:]
                return bot
            bot = await self._write(work)
            if to != name:
                self.reg.rename(name, to)
                if run:
                    run.api.renamed(name, to)
            self._enter(bot)
            if run and to != name and bot.get("module"):
                await run.modules.rename(name, to)
        self.log(f"bot api: {name}: renamed {typed} by {'owner' if uid else by}{f' (account {uid})' if uid else ''}")
        return bot

    def _enter(self, bot, entry=None):
        """The bot's registry entry, brought in line with its record. A deleted bot's stays, turned off, for the
        credit in its old playtests."""
        mode = "module" if bot.get("module") else "session"
        was = self.reg.get(bot["name"])
        if not was or was["mode"] != mode:      # a name used again for the other kind starts afresh
            was = {"name": bot["name"], "mode": mode}
        blocked = bot.get("account") in (self.doc.get("blocked") or {})     # its source link is kept, and not shown
        module = mode == "module"      # a module's link and version are modules.Modules.enter's; it is off when its record is
        new = {**was, **(entry or {}), "name": bot["name"], "label": bot.get("label"), "author": bot["owner"] or was.get("author"), "enabled": not bot.get("deleted") and (bot["enabled"] or not module), "link": was.get("link") if module and not entry else None if blocked else bot.get("source"),
               "hidden": bot.get("hidden", was.get("hidden", False)), "playtests": bot.get("playtests", "anyone")}
        if not module:
            caps = {"at_once": 1, "per_day": PER_DAY_WAS, **(new.get("caps") or {})}
            if bot.get("account") and caps["per_day"] == PER_DAY_WAS:
                caps["per_day"] = PER_DAY
            new["caps"] = {**caps, **({"at_once": bot["games"]} if bot.get("games") else {})}
        if "largest" in bot:
            new["rules"] = {**(new.get("rules") or {}), "max_side": bot["largest"] or self.reg.max_side}
        if self.reg.check(new) != was:
            self.reg.upsert(new)
        for n in bot.get("was", ()):    # under its old names, for its old playtests: off, and with the source link it has now
            e = self.reg.get(n)
            old = e and {**e, "enabled": False, "hidden": new["hidden"], "author": new["author"], **({} if module else {"link": new["link"]})}
            if e and self.reg.check(old) != e:
                self.reg.upsert(old)

    async def line_up(self):
        """Every live bot's registry entry, brought in line with its record and today's limits (as a relay starts)."""
        await self._refresh()
        async with self.lock:
            for b in list(self.bots.values()):
                if not b.get("deleted"):
                    self._enter(b)

    async def block(self, on, by, name=None, uid=None):
        """Blocks an account (its bots go off, their source links aren't shown, and it can change nothing) or lets it back; its Twitch id, or
        by a bot of its. Unblocked, the links are shown again, and its bots stay off until it turns them on."""
        async with self.lock:
            def work(doc, now):
                who = str(uid) if uid else (next((b for b in doc["bots"].values() if b["name"] == bot_id(name)), None) or {}).get("account")
                if not who or not who.isdigit():
                    raise ValueError("no such account: a Twitch id, or the name of a bot added with one")
                blocked = doc.setdefault("blocked", {})
                if on:
                    blocked[who] = {"at": now, "by": by}
                else:
                    blocked.pop(who, None)
                for b in doc["bots"].values():
                    if b.get("account") != who:
                        continue
                    if on:
                        b.update(enabled=False, held=b.get("held") or "account")
                    elif b.get("held") == "account":
                        del b["held"]
                return who
            who = await self._write(work)
            for b in self.of(who):
                self._enter(b)
        self.log(f"bot api: account {who} {'blocked' if on else 'unblocked'} by {by}")
        return who

    def on_github(self, b):
        """Whether the bot has a public repository on GitHub listed."""
        r = b.get("repo")
        return bool(r and r["ok"] and r["link"] == b.get("source"))

    async def look(self, name=None):
        """Asks GitHub about the links it hasn't said anything of yet: one bot's, or a few of all. Without an answer a link waits LOOK_S."""
        now = self.clock()
        todo = [(b["id"], b["source"]) for b in self.bots.values() if name in (None, b["name"]) and not b.get("deleted") and repos.github(b.get("source")) and not b.get("repo") and (name or now >= self.later.get(b["source"], 0))]
        for id, link in todo[:10]:
            ok = await self.public(link)
            if ok is None:
                self.later = {**{k: t for k, t in self.later.items() if t > now}, link: now + LOOK_S}
                continue

            def work(doc, at):
                b = doc["bots"].get(id)
                if b and b.get("source") == link:
                    b["repo"] = {"link": link, "ok": ok, "at": at}
            async with self.lock:
                await self._write(work)

    async def looking(self):
        while True:
            try:
                await self.portraits()
                await self.look()
            except Exception as e:
                self.log(f"bot api: source links: {type(e).__name__}: {str(e)[:120]}")
            await asyncio.sleep(LOOK_S)

    async def note(self, name, version, text, by="owner", account=None, title=None, seen=None):
        """What changed in a version, and what it's called (server/version_notes.py); "" or None takes the note away, and title "" the name. title None: the name stays.
        version: its key(), one of the bot's: the caller checks. account: as change()'s. seen(bot): its versions, as version_notes.versions(), to change only what is new."""
        text, uid = version_note(text), account and account["id"]
        def work(doc, now):
            b = next((b for b in doc["bots"].values() if b["name"] == bot_id(name) and not b.get("deleted")), None)
            if not b or uid and b.get("account") != uid:
                raise Refusal(404, f"no bot called {name}")
            if uid and b.get("held"):
                raise Refusal(403, f"Battle Lab turned {called(b)} off.")
            if uid:
                self._spend(doc, now, uid, "note")
            there = seen(b) if seen else []
            v = next((v for v in there if v["version"] == version), None)
            to = " ".join(str(title or "").split())
            if title is not None and (not seen or to != (v and v["name"] or "")):       # as it was, it may be longer, or another release's tag too
                to = version_name(to, [x["name"] for x in there if x["version"] != version], called(b))
                b["names"] = dict([*((k, x) for k, x in (b.get("names") or {}).items() if k != version), (version, to)][-version_notes.KEPT:])
            b["log"] = [*b["log"], {"at": now, "by": by, "what": "note"}][-LOG:]
            if v and text == v["note"]:
                return
            notes = {k: x for k, x in (b.get("notes") or {}).items() if k != version}
            b["notes"] = dict([*notes.items(), (version, {"text": text, "at": now, "first": ((b.get("notes") or {}).get(version) or {}).get("first") or text and now or None})][-version_notes.KEPT:])
        async with self.lock:
            await self._write(work)
        self.log(f"bot api: {name}: note by {by}{f' (account {uid})' if uid else ''}")

    async def unwrite(self, on, by, uid):
        """Stops an account from setting descriptions and pictures, or lets it again. What its bots have stays until it is cleared."""
        async with self.lock:
            def work(doc, now):
                no = doc.setdefault("unwritten", {})
                if on:
                    no[str(uid)] = {"at": now, "by": by}
                else:
                    no.pop(str(uid), None)
            await self._write(work)
        self.log(f"bot api: account {uid}: descriptions and pictures {'off' if on else 'on'} by {by}")

    async def set_closed(self, closed, by):
        """Whether people may add bots at /bots. Bots there already go on."""
        async with self.lock:
            await self._write(lambda doc, now: doc.update(closed=closed))
        self.log(f"bot api: new bots {'closed' if closed else 'open'} by {by}")


def routes(app, bots, worker_token=None):
    def answer(doc, status=200):
        return web.json_response(doc, status=status, headers={"Cache-Control": "no-store"})

    async def admin(r):
        got = r.headers.get("Authorization", "")
        if not worker_token or not hmac.compare_digest(got.encode(), f"Bearer {worker_token}".encode()):
            return answer({"error": "unauthorized"}, 401)
        if r.method == "GET":
            return answer({"bots": [shown(b) for b in (await bots.all()).values()], "closed": bool(bots.doc.get("closed")), "blocked": bots.doc.get("blocked") or {}})
        try:
            b = await r.json()
        except ValueError:
            b = None
        if not isinstance(b, dict):
            return answer({"error": "a JSON object"}, 400)
        do, name, by = b.get("do"), str(b.get("name") or ""), str(b.get("by") or "operator")[:40]
        try:
            if do in ("block", "unblock"):
                return answer({"ok": True, "account": await bots.block(do == "block", by, name, b.get("account"))})
            if do in ("open", "close"):
                await bots.set_closed(do == "close", by)
                return answer({"ok": True, "closed": do == "close"})
            if do == "rename":
                return answer({"ok": True, "bot": shown(await bots.rename(name, str(b.get("to") or ""), by))})
            if do == "profile" and (bots.named(name) or {}).get("account"):
                return answer({"error": "Its owner writes that."}, 400)
            bot, key = await bots.change(do, name, by, b.get("owner"), b.get("caps"), b.get("rules"), b.get("hidden", False), source=b.get("source"), contact=b.get("contact"), games=b.get("games"), on=b.get("on"), rated=b.get("rated") is True, profile=b.get("profile"))
        except ValueError as e:
            return answer({"error": str(e)}, 400)
        return answer({"ok": True, "bot": shown(bot), **({"key": key} if key else {})})

    app.router.add_get("/playtest/admin/api-bots", admin)
    app.router.add_post("/playtest/admin/api-bots", admin)
