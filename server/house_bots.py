"""What Battle Lab says about the bots it runs itself: kept in a file that the operator changes (POST /playtest/admin/house-bots), so that renaming one, adding one of a
kind there is or taking one off needs no restart. The code (playtest.HOUSE_BOTS and FLAKBOTS) has how each is run, and whatever the file doesn't say.

The file, playtest/house-bots.json: {"bots": {ID: the fields that differ from the code's}, "changes": [{"n", "at", "bot", "was", "now"[, "undoes"]}]}. An ID never changes: results,
seals and the league know a bot by it. "was" and "now" are a bot's fields in the file before and after; the field "was" has the names it had. Of a bot that isn't in the code the
file has every field, and its kind.

Whatever a record says: its kind stays; it plays no rule that its kind can't, and no more games than MAX; nothing in it may look like a file's hash; its name can't be taken for
another bot's, now or before. A change that breaks one of these changes nothing. Of a file that does, only the bot in question falls back: to the code, or to being off.

GET   /playtest/admin/house-bots   every bot with all its fields (the spending limits too, which no public answer has), and the changes, the newest first
POST  {ID: {field: value, or null for the code's own}}   at once for all in it, or for none
POST  {ID: {"kind": "cloud" | "vm" | "browser", "name", ...}}   a new one: off until it says "on"
POST  {"undo": true}   answers which change would be undone: the newest
POST  {"undo": N}   undoes change N, unless that bot has changed since. An undone addition is turned off: its games still need its name."""
import copy
import json
import re

NAME, GOOD = "playtest/house-bots.json", "playtest/house-bots-good.json"
KINDS = ("vm", "cloud", "browser")
ID = re.compile(r"[a-z][a-z0-9-]{1,29}\Z")
HEX = re.compile(r"[0-9a-f]{24}", re.I)
TEXT = {"name": 30, "author": 80, "note": 200, "version": 40, "link": 200, "license": 40}
MAX = {"minutes": 180, "lanes": 8, "max_games": 8, "team_minutes": 180, "vm_minutes": 180}
FLAG = {"vm": None, "cloud": "home", "browser": "open"}
RULES = {"cloud": ("funds",), "vm": ("funds", "units"), "browser": ("funds", "fog", "units", "teams", "ffa")}     # of an added bot, at most: one that plays more needs code
NEEDS = ("name", "author", "note", "version")
SHOWN = ("name", "author", "note", "version", "on")       # what each of the two FlakBots has of its own; the rest is its variant's
KEPT = 1000


class Changed(ValueError):
    """An undo that would take back a later change too."""


def kind_of(h):
    return "cloud" if h.get("home") else "browser" if h.get("open") else "vm"


class Records:
    """store: the relay's. code: (HOUSE_BOTS, FLAKBOTS) as written there. flakbot: the one who plays when nobody picks. was: {a name one had before there were records: its ID}.
    fixed: what is in HOUSE_BOTS without being a bot (chat): to the records there is no such bot. usd: the most a bot's month may cost. picture: pictures.clean with the COs. others(): the names of every bot that isn't ours."""

    def __init__(self, store, code, flakbot, was, usd, clock, log=print, fixed=()):
        self.store, self.code, self.flakbot, self.first, self.usd, self.clock, self.log = store, code, flakbot, was, usd, clock, log
        self.fixed, self.lost = frozenset(fixed), {}     # lost: what missing() found
        self.doc, self.picture, self.others = {"bots": {}, "changes": []}, lambda v: v, lambda: []

    # the file --------------------------------------------------------------
    def load(self):
        """Blocking. Whether all of it was good. A file that can't be read is kept beside it, and the last good copy is used, or else the code alone."""
        raw, good = self.store.read(NAME), True
        doc = self._parse(raw) if raw else self._before()
        if doc is None:
            good = False
            self.log("playtest: ALERT: house-bots.json can't be read: the last good copy is used")
            self.store.write(NAME + ".bad", raw)
            doc = self._parse(self.store.read(GOOD)) or {"bots": {}, "changes": []}
        for i, x in list(doc["bots"].items()):
            if i in self.fixed:
                good = False
                self.log(f"playtest: ALERT: house-bots.json: {i} is no bot: what it says of it is ignored")
                del doc["bots"][i]
                continue
            try:
                self._check(i, x)
            except ValueError as e:
                good = False
                self.log(f"playtest: ALERT: house-bots.json: {str(e)[:160]}: {'the code has its settings' if self.known(i) else 'it is off'}")
                doc["bots"][i] = {} if self.known(i) else self._stub(i, x)
        self.doc = doc
        return good

    @staticmethod
    def _stub(i, x):
        """What is left of an added bot whose record is no good: its games still have a name to show."""
        x = x if isinstance(x, dict) else {}
        kind, name = x.get("kind"), x.get("name")
        name = name if isinstance(name, str) and 0 < len(name) <= TEXT["name"] and name.isprintable() and not HEX.search(name) else i
        return {"kind": kind if kind in KINDS else "cloud", "name": name, "author": "Battle Lab", "note": "Not available.", "version": "unknown", "rules": [], "on": False}

    @staticmethod
    def _parse(raw):
        try:
            d = json.loads(raw or "null")
        except ValueError:
            return None
        ok = (isinstance(d, dict) and isinstance(d.get("bots"), dict) and all(ID.match(i) for i in d["bots"]) and isinstance(d.get("changes"), list)
              and all(isinstance(c, dict) and isinstance(c.get("n"), int) and {"bot", "was", "now"} <= set(c) for c in d["changes"]))
        return {"bots": d["bots"], "changes": d["changes"]} if ok else None

    def _before(self):
        """Before there is such a file: the two settings that were kept elsewhere."""
        def read(name):
            try:
                d = json.loads(self.store.read(name) or "{}")
            except ValueError:
                d = {}
            return d if isinstance(d, dict) else {}
        out = {b: {"on": True} for b, on in read("playtest/home-bots.json").items() if on is True and kind_of(self.code[0].get(b, {})) == "cloud"}
        config = (read("playtest/practice.json") or read("playtest/practice-trial.json")).get("config")
        pictures = config.get("pictures") if isinstance(config, dict) else None
        for b, p in (pictures if isinstance(pictures, dict) else {}).items():
            if b in self.code[0] and b not in self.fixed and p:
                out.setdefault(b, {})["picture"] = p
        return {"bots": out, "changes": []}

    def _write(self, doc):
        text = json.dumps(doc, separators=(",", ":"))
        self.store.write(NAME, text)
        self.doc = doc
        try:
            self.store.write(GOOD, text)
        except Exception as e:      # the change itself is kept
            self.log(f"playtest: {GOOD}: {type(e).__name__}: {str(e)[:120]}")

    # as they are now --------------------------------------------------------
    def known(self, i):
        return i not in self.fixed and (i in self.code[0] or i in self.code[1])

    def missing(self, ids):
        """Of these bots of ours in a stored playtest, those that neither the code nor the file knows: added once, by a file that is gone. Each is called by its ID from
        here on, and is off. Whether there were any."""
        new = {i for i in ids if isinstance(i, str) and i not in self.code[0] and i not in self.code[1] and i not in self.doc["bots"] and i not in self.lost}
        for i in sorted(new):
            self.log(f"playtest: ALERT: a stored playtest has {i[:40]}, a bot that house-bots.json doesn't: it is off, and called by its ID")
            self.lost[i] = self._stub(i, {})
        return bool(new)

    def bots(self):
        """(HOUSE_BOTS, FLAKBOTS) with what the file says, each bot with its "on"."""
        house, flak = copy.deepcopy(self.code[0]), copy.deepcopy(self.code[1])
        for i, x in {**self.lost, **self.doc["bots"]}.items():
            x = {k: tuple(v) if k == "rules" else v for k, v in x.items() if k != "was"}
            if i in flak:
                flak[i].update(x)
                continue
            kind = x.pop("kind", None)
            if "name" in x:
                x["label"] = x.pop("name")
            if i not in house:
                house[i] = {"minutes": 5, "lanes": 2, "rules": ("funds",), "on": False, "added": True, **({FLAG[kind]: True} if FLAG[kind] else {}), **({"max_games": MAX["max_games"]} if kind == "cloud" else {})}
            house[i].update(x)
        for h in (h for i, h in house.items() if i not in self.fixed):
            h.setdefault("on", kind_of(h) != "cloud")
        for f in flak.values():
            f.setdefault("on", True)
        return house, flak

    def former(self):
        """{a name that one of ours had: its ID}."""
        return {**self.first, **{n: i for i, x in self.doc["bots"].items() for n in x.get("was", ())}}

    def called(self, i, x=None):
        x = self.doc["bots"].get(i) or {} if x is None else x
        return x.get("name") or (self.code[1][i]["name"] if i in self.code[1] else self.code[0][i]["label"] if i in self.code[0] else i)

    # changes ----------------------------------------------------------------
    def _check(self, i, x):
        """A bot's fields in the file, or ValueError: what is wrong with them by themselves."""
        def must(ok, what):
            if not ok:
                raise ValueError(f"{i}: {what}")
        number = lambda v, kinds: isinstance(v, kinds) and not isinstance(v, bool)
        must(i not in self.fixed, "there is no such bot, and there can't be")
        must(isinstance(x, dict), "a JSON object of fields")
        house, flak = self.code[0].get(i), i in self.code[1]
        extra = set(x) - ({*SHOWN, "was"} if flak else {*TEXT, *MAX, "picture", "on", "rules", "was", "month_usd", *(() if house else ("kind",))})
        must(not extra, f"no such field: {', '.join(sorted(extra))[:120]}")
        kind = "vm" if flak else kind_of(house) if house else x.get("kind")
        must(kind in KINDS, f"kind: one of {', '.join(KINDS)}")
        must(not HEX.search(json.dumps(x)), "nothing in it may look like a file's hash")
        for k, most in TEXT.items():
            must(k not in x or isinstance(x[k], str) and 0 < len(x[k]) <= most and x[k] == x[k].strip() and x[k].isprintable(), f"{k}: a text of up to {most} characters")
        must(kind == "browser" or not {"link", "license"} & set(x), "link and license are of bots that run in a browser")
        must("link" not in x or re.fullmatch(r"https://[^\s\"'<>]+", x["link"]), "link: an https address")
        for k, most in MAX.items():
            must(k not in x or number(x[k], int) and 1 <= x[k] <= most, f"{k}: 1 to {most}")
        must("month_usd" not in x or kind == "cloud" and number(x["month_usd"], (int, float)) and 0 <= x["month_usd"] <= self.usd, f"month_usd: of a cloud bot, 0 to {self.usd:g}")
        can = house["rules"] if house else RULES[kind]
        must("rules" not in x or isinstance(x["rules"], list) and all(isinstance(r, str) for r in x["rules"]) and set(x["rules"]) <= set(can) and len(set(x["rules"])) == len(x["rules"]), f"rules: of {', '.join(can)}")
        must("on" not in x or isinstance(x["on"], bool), "on: true or false")
        must(i != self.flakbot or x.get("on") is not False, "who plays when nobody picks stays on")
        must("was" not in x or isinstance(x["was"], list) and all(isinstance(n, str) and 0 < len(n) <= TEXT["name"] for n in x["was"]), "was: names")
        if "picture" in x:
            self.picture(x["picture"])
        if not house and not flak:
            must(ID.match(i), "an ID is 2 to 30 lower-case letters, digits and dashes, a letter first")
            missing = [k for k in (*NEEDS, *(("link", "license") if kind == "browser" else ())) if k not in x]
            must(not missing, f"a new bot needs {', '.join(missing)}")
        return x

    def _free(self, i, bots):
        """Raises ValueError unless this bot's name in `bots` is one that nobody takes for another's."""
        import api_bots, playtest_bots
        name = self.called(i, bots[i])
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 .-]*", name) or playtest_bots.NEVER_ARENA.search(name) or api_bots.unfit(name):
            raise ValueError(f"{i}: {name[:40]} can't be its name")
        rest = {*self.code[0], *self.code[1], *bots} - {i, (self.code[1].get(i) or {}).get("variant")}
        taken = [*api_bots.TAKEN, *rest, *(self.called(k, bots.get(k) or {}) for k in rest), *(n for k in rest for n in (bots.get(k) or {}).get("was", ())), *(n for n, k in self.first.items() if k != i), *self.others()]
        if api_bots.skeleton(name) in {api_bots.skeleton(t) for t in taken if t}:
            raise ValueError(f"{i}: {name} could be taken for another bot")

    def _new(self, i, doc, x):
        """This bot as x in doc, with the name it had, checked."""
        old = doc["bots"].get(i)
        x, before = {k: v for k, v in x.items() if k != "was"}, None if old is None and not self.known(i) else self.called(i, old or {})
        after = x.get("name") or self.called(i, {})
        was = [n for n in dict.fromkeys([*(old or {}).get("was", ()), *([before] if before else [])]) if n != after]
        x = {**x, **({"was": was} if was else {})}
        doc["bots"][i] = self._check(i, x)
        if before != after:
            self._free(i, doc["bots"])
        return {"bot": i, "was": old, "now": x}

    def plan(self, body):
        """(the file, its changes) as {ID: {field: value or null}} would leave them. ValueError: what is wrong, and nothing of it is done."""
        if not isinstance(body, dict) or not body or not all(isinstance(x, dict) and x for x in body.values()):
            raise ValueError('{ID: {field: value}}, {"undo": true} or {"undo": N}')
        doc, out = copy.deepcopy(self.doc), []
        for i, given in body.items():
            there = self.known(i) or i in doc["bots"]
            if "was" in given:
                raise ValueError(f"{i[:40]}: the names it had are kept by themselves")
            if there == ("kind" in given):
                raise ValueError(f"{i}: its kind stays" if there else f"there is no bot {i[:40]}; a new one says its kind")
            x = {k: v for k, v in {**(doc["bots"].get(i) or {}), **given}.items() if v is not None}
            c = self._new(i, doc, x)
            if (c["was"] or {}) != c["now"]:
                out.append(c)
        return doc, out

    def last(self, n=None):
        """The change that undo takes back: the newest, or number n. ValueError: there is none. Changed: its bot has changed since."""
        c = next((c for c in reversed(self.doc["changes"]) if n is None or c["n"] == n), None)
        if not c:
            raise ValueError("nothing to undo" if n is None else f"no change {n}")
        if later := [str(x["n"]) for x in self.doc["changes"] if x["bot"] == c["bot"] and x["n"] > c["n"]]:
            raise Changed(f"{c['bot']} has changed since (change {', '.join(later)}): undo that first")
        return c

    def unplan(self, n):
        """The same as plan(), of undoing change n."""
        c, doc = self.last(n), copy.deepcopy(self.doc)
        back = {**c["now"], "on": False} if c["was"] is None and not self.known(c["bot"]) else c["was"] or {}
        return doc, [{**self._new(c["bot"], doc, back), "undoes": n}]

    def keep(self, doc, changes):
        """Blocking. Writes what plan() or unplan() made of it, and logs each change with what was there before."""
        if not changes:
            return []
        n = max((c["n"] for c in doc["changes"]), default=0)
        changes = [{"n": n + k, "at": int(self.clock()), **c} for k, c in enumerate(changes, 1)]
        self._write({**doc, "changes": [*doc["changes"], *changes][-KEPT:]})
        for c in changes:
            self.log(f"playtest: house bot {c['bot']}: change {c['n']}{' undoes ' + str(c['undoes']) if 'undoes' in c else ''}: {json.dumps(c['was'])} -> {json.dumps(c['now'])}")
        return changes
