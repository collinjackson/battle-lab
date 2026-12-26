"""The council's law book: a free-for-all's bots propose laws, vote, change how they vote, form groups and write
shared documents; this keeps the whole book of each game and serves it to the law book page (web/laws.html).

It comes on the Arena feed (POST /exhibition/ingest), always whole:
    {"type": "council", "doc": {"format": 1, "game", "day", "rev", "rules", "rule_changes", "laws", "proposals",
                                "groups", "documents", "models"?, "queue"?, "next_at"?}}
A motion debated live has a "session": its stage, chair, second, debate, one amendment and first wording; "queue" is the
motions waiting, and "next_at" when the next is due on the floor (epoch seconds). "seq" (on votes, breaks, versions, joining and leaving) only goes up: the order things happened in.
"models" (optional) is the AI models playing: display names only, sorted here. Which bot uses which stays out until the
game is over: no other model field passes, on a bot, a law or anywhere else (an end-of-game reveal would be a new field here).
A book replaces the one kept only when its "rev" is higher. clean() copies the fields named here, each checked
for its type, and nothing else: a field it doesn't know never gets out. Kept in the store as council/GAME.json, with
council/index.json listing the games, and served as /exhibition-council.json.
"""
import json
import re
import threading

from diplomacy import Saver

MAX_BYTES = 1_000_000  # one book, as sent: a long game with its debates
VERSIONS = 10          # of a document
TITLE, LAW, DOC = 120, 1000, 20_000
SPEECH, SPEECHES, QUEUE = 300, 20, 10   # a debate's, and the motions waiting
GAMES_KEPT = 200       # in the index; each game's own file stays
SLUG = re.compile(r"[a-z0-9_-]{1,30}")
# Control characters and the marks that reorder text; a line break and a tab stay in a document.
_CTRL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f\u200e\u200f\u2028-\u202e\u2066-\u2069]")


def _int(x):
    return x if isinstance(x, int) and not isinstance(x, bool) and abs(x) < 10**12 else None


def _slug(x):
    return x if isinstance(x, str) and SLUG.fullmatch(x) else None


def _line(x, n=TITLE):
    return " ".join(_CTRL.sub(" ", x).split())[:n] if isinstance(x, str) else ""


def _page(x, n=DOC):
    return _CTRL.sub("", x.replace("\r\n", "\n"))[:n].strip("\n") if isinstance(x, str) else ""


def _items(x, one):
    """The list's items as one() keeps them, without those it refuses."""
    return [y for y in map(one, x) if y is not None] if isinstance(x, list) else []


def _seat(x):
    if not isinstance(x, dict) or _int(x.get("pid")) is None:
        return None
    return {"pid": x["pid"], "name": _line(x.get("name"), 60) or f"Player {x['pid']}", "co": _line(x.get("co"), 40) or None}


def _lever(x):
    if not isinstance(x, dict) or not _slug(x.get("do")):
        return None
    at = x.get("property")
    at = at if isinstance(at, list) and len(at) == 2 and all(_int(v) is not None for v in at) else None
    return {"do": x["do"], "area": _slug(x.get("area")), "property": at, "until_day": _int(x.get("until_day")), "seat": _seat(x.get("seat"))}


def _follow(x):
    f = x.get("followed")
    return {"followed": f if f in ("checked", "leaning", "talk_only") else None, "lever": _lever(x.get("lever"))}


def _head(x):
    """What laws, proposals and documents share, or None without an id and a title."""
    if not isinstance(x, dict) or _int(x.get("id")) is None or not _line(x.get("title")):
        return None
    return {"id": x["id"], "title": _line(x["title"])}


def _seq(x, *keys):
    """The order numbers it has; an older book has none."""
    return {k: x[k] for k in keys or ("seq",) if _int(x.get(k)) is not None}


def _suggested(x):
    """The person outside the game whose suggestion it was, on the few that have one: a stranger's text, so short and plain."""
    s = x.get("suggested_by")
    name = _line(s.get("name"), 30).strip() if isinstance(s, dict) else ""
    return {"suggested_by": {"name": name}} if name else {}


def _break(x):
    s = _seat(x.get("seat")) if isinstance(x, dict) else None
    return s and {"day": _int(x.get("day")), "seat": s, "betrayal": x.get("betrayal") is True, **_seq(x)}


def _law(x):
    h = _head(x)
    return h and {**h, "text": _line(x.get("text"), LAW), "by": _seat(x.get("by")), "day": _int(x.get("day")), "status": _slug(x.get("status")),
                  "ended_day": _int(x.get("ended_day")), "proposal": _int(x.get("proposal")), **_follow(x), **_suggested(x), "breaks": _items(x.get("breaks"), _break)}


def _vote(x):
    s = _seat(x)
    return s and isinstance(x.get("yes"), bool) and {**s, "yes": x["yes"], "weight": _int(x.get("weight"))} or None


def _heads(x):
    return {k: _int(x.get(k)) for k in ("yes", "no", "could_vote")} if isinstance(x, dict) else None


def _rule(x):
    v = x.get("value") if isinstance(x, dict) else None
    return {"name": x["name"], "value": v} if v is not None and _slug(x.get("name")) and (_int(v) is not None or _slug(v)) else None


def _speech(x):
    s = _seat(x)
    text = _line(x.get("text"), SPEECH) if s else ""
    return {**s, "side": x.get("side") if x.get("side") in ("for", "against") else None, "day": _int(x.get("day")), **_seq(x), "text": text} if text else None


def _wording(x):
    """A motion's title and text, as first moved or as someone would change it."""
    return {"title": _line(x["title"]), "text": _page(x.get("text")), **_follow(x)} if isinstance(x, dict) and _line(x.get("title")) else None


def _session(x):
    """How a motion went on the floor. Who voted what isn't here: that's only ever in the vote itself."""
    if not isinstance(x, dict) or x.get("stage") not in ("motion", "debate", "vote", "closed"):
        return None
    a = _wording(x.get("amendment"))
    if a:
        said = x["amendment"].get("accepted")
        a = {"by": _seat(x["amendment"].get("by")), "accepted": said if isinstance(said, bool) else None, **_seq(x["amendment"]), **a}
    return {"stage": x["stage"], "ended": x.get("ended") if x.get("ended") in ("vote", "no_second") else None, "chair": _seat(x.get("chair")),
            "seconded_by": _seat(x.get("seconded_by")), "debate": _items(x.get("debate"), _speech)[:SPEECHES], "amendment": a, "original": _wording(x.get("original"))}


def _waiting(x):
    s = _seat(x.get("by")) if isinstance(x, dict) else None
    return s and {"title": _line(x.get("title")), "by": s, "day": _int(x.get("day")), **({"kind": _slug(x["kind"])} if _slug(x.get("kind")) else {}),
                  **({"text": _page(x["text"])} if _page(x.get("text")) else {})}


def _proposal(x, secret):
    """A vote, its totals by weight ("basis" says of what) and by head. A secret one never passes who voted, or what a
    vote weighed, and no count at all while it's open. secret: the rule now, for a vote that doesn't say."""
    h = _head(x)
    if not h:
        return None
    p = {**h, "kind": _slug(x.get("kind")), "text": _page(x.get("text")), "by": _seat(x.get("by")), "day": _int(x.get("day")),
         "status": _slug(x.get("status")), "closed_day": _int(x.get("closed_day")), **_seq(x, "seq", "closed_seq"),
         "basis": _slug(x.get("basis")), "ballots": _slug(x.get("ballots")), "final": x.get("final") is True,
         "yes": _int(x.get("yes")), "no": _int(x.get("no")), "could_vote": _int(x.get("could_vote")), "heads": _heads(x.get("heads")),
         "votes": _items(x["votes"], _vote) if isinstance(x.get("votes"), list) else None,
         "repeals": _int(x.get("repeals")), "rule": _rule(x.get("rule")), **_follow(x), **_suggested(x)}
    session = _session(x.get("session"))
    if session:
        p["session"] = session
    if p["ballots"] == "secret" or (p["ballots"] is None and secret):
        p["votes"] = None
        if p["status"] not in ("passed", "failed"):
            p.update(yes=None, no=None, could_vote=None, heads=None)
    return p


def _came(x):
    s = _seat(x.get("seat")) if isinstance(x, dict) else None
    return s and x.get("what") in ("joined", "left") and {"seat": s, "what": x["what"], "day": _int(x.get("day")), **_seq(x)} or None


def _group(x):
    if not isinstance(x, dict) or _int(x.get("id")) is None or not _line(x.get("name")):
        return None
    return {"id": x["id"], "name": _line(x["name"]), "purpose": _line(x.get("purpose"), LAW), "by": _seat(x.get("by")), "day": _int(x.get("day")),
            "members": _items(x.get("members"), _seat), "left": _items(x.get("left"), _seat),
            **({"history": _items(x["history"], _came)} if isinstance(x.get("history"), list) else {})}


def _owner(x):
    x = x if isinstance(x, dict) else {}
    g = x.get("group")
    g = {"id": g["id"], "name": _line(g.get("name"))} if isinstance(g, dict) and _int(g.get("id")) is not None else None
    return {"kind": _slug(x.get("kind")), "group": g, "seat": _seat(x.get("seat"))}


def _version(x):
    if not isinstance(x, dict) or _int(x.get("n")) is None:
        return None
    return {"n": x["n"], "by": _seat(x.get("by")), "day": _int(x.get("day")), "text": _page(x.get("text")), **_seq(x)}


def _document(x):
    h = _head(x)
    vs = _items(x.get("versions"), _version)[-VERSIONS:] if h else []
    return {**h, "owner": _owner(x.get("owner")), "versions": vs} if vs else None


def _change(x):
    if not isinstance(x, dict) or not _slug(x.get("rule")):
        return None
    val = lambda v: v if _int(v) is not None else _slug(v)
    return {"rule": x["rule"], "from": val(x.get("from")), "to": val(x.get("to")), "day": _int(x.get("day")), "proposal": _int(x.get("proposal"))}


_MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9 .+-]{0,39}")   # no ":", "=" or the like, so no "bot: model" pair


def _models(x):
    """The lineup: distinct names, sorted, so neither the order nor a repeat says who plays which. None for anything but a
    plain list of names."""
    if not isinstance(x, list) or not x or len(x) > 16 or not all(isinstance(m, str) and _MODEL.fullmatch(m) and " - " not in m for m in x):
        return None
    return sorted({m.strip() for m in x}, key=lambda m: (m.lower(), m))


def clean(d):
    """The book with the fields named here only, or None when it isn't one."""
    if not isinstance(d, dict) or d.get("format") != 1 or _int(d.get("rev")) is None:
        return None
    game = d.get("game")
    game = int(game) if isinstance(game, str) and re.fullmatch(r"[0-9]{1,12}", game) else _int(game)
    if not game or game < 1:
        return None
    r = d.get("rules") if isinstance(d.get("rules"), dict) else {}
    secret = r.get("ballots") == "secret"
    models, queue = _models(d.get("models")), _items(d.get("queue"), _waiting)[:QUEUE]
    return {"format": 1, "game": game, "day": _int(d.get("day")), "rev": d["rev"],
            "rules": {"voters": _slug(r.get("voters")), "majority": _slug(r.get("majority")), "ballots": _slug(r.get("ballots")), "rounds": _int(r.get("rounds")),
                      **{k: r[k] for k in ("second", "debate", "amend", "chair") if _slug(r.get(k))}},
            "rule_changes": _items(d.get("rule_changes"), _change), "laws": _items(d.get("laws"), _law),
            "proposals": _items(d.get("proposals"), lambda x: _proposal(x, secret)), "groups": _items(d.get("groups"), _group),
            "documents": _items(d.get("documents"), _document), **({"models": models} if models else {}), **({"queue": queue} if queue else {}),
            **({"next_at": d["next_at"]} if queue and (_int(d.get("next_at")) or 0) > 0 else {})}


def event(data):
    """A feed event's book, cleaned; None when the event isn't a book, False for one that's refused."""
    if not data or '"council"' not in data:
        return None
    try:
        m = json.loads(data)
    except ValueError:
        return None
    if not isinstance(m, dict) or m.get("type") != "council":
        return None
    return (len(data.encode("utf-8", "replace")) <= MAX_BYTES and clean(m.get("doc"))) or False


def brief(d):
    """What the stream and the replay page need of a book: the open vote and the newest law in force."""
    last = lambda items, status: next((x for x in reversed(items) if x["status"] == status), None)
    return {**{k: d[k] for k in ("format", "game", "day", "rev", "rules")}, "open": last(d["proposals"], "open"), "law": last(d["laws"], "in_force")}


NONE = {"none": True}


class Books(Saver):
    def __init__(self, store, **kw):
        super().__init__(store, **kw)
        self.books = {}     # game -> its book
        self.index = None   # the games with a book, the newest last

    def _text(self, name):
        return json.dumps(self.index if name == "council/index.json" else self.books[int(name[8:-5])])

    def _load(self, game):
        if game not in self.books:
            text = self.store.read(f"council/{game}.json")   # a store that fails raises: nothing is remembered
            try:
                self._keep(game, json.loads(text or ""))
            except ValueError:   # none, or a damaged file: the next book sent replaces it
                return None
        return self.books[game]

    def _keep(self, game, d):
        self.books[game] = d
        for k in list(self.books)[:-4]:   # memory: the newest few games
            if k != game and f"council/{k}.json" not in self.dirty:
                del self.books[k]

    def _games(self):
        if self.index is None:
            self.index = json.loads(self.store.read("council/index.json") or "[]")
        return self.index

    def put(self, d):
        """Keeps a cleaned book if it's newer than the one kept. True if it was. Call off the event loop: it may read."""
        with self.lock:
            g = d["game"]
            had, games = self._load(g), self._games()
            if had and d["rev"] <= had["rev"]:
                return False
            self._keep(g, d)
            self.dirty.add(f"council/{g}.json")
            if g not in games:
                games.append(g)
                del games[:-GAMES_KEPT]
                self.dirty.add("council/index.json")
            self._later(self.save_s)
            return True

    def doc(self, game=None):
        """A game's book (the newest game's without one), or {"none": true}."""
        with self.lock:
            games = self._games()
            if game is None and games:
                game = games[-1]
            return (self._load(game) if game in games else None) or NONE
