"""A bot's public profile (/bots/NAME, web/bot.js): who it is, its rating over time, its record and its latest games. Its author writes the description and picks the
picture at /bots (server/my_bots.py); everything else is what the league (server/league.py), practice games (server/practice.py) and public playtests already show.

  GET /playtest/api/profile/NAME.json     NAME: a bot's name, one of ours ("flakbot"), or an id in the league -> page(); 404 for anything that isn't there for this viewer
  GET /playtest/api/pictures              what the picker offers (server/pictures.py), and which portraits listed bots have

Who sees what: a bot that is hidden is a 404 to everyone but its owner and the operator; one that is deleted, turned off by Battle Lab, or of a blocked account, and one that
only plays playtests (NEVER_ARENA), to all. Ratings, commitments and what depends on them: Practice.shows() and lists(). The league: once it is open to all.
Unlisted and private playtests are never shown, nor one with a bot that has no public page.

Nothing here reads a game: records are counted as games are (server/tally.py). The one pass over every playtest's summary, and over the practice results for
our own bots' sides of them, is made at most once in FRESH_S."""
import hmac, re

from aiohttp import web

import badges
import ladder as L
import my_bots
import pictures
import playtest as P
import practice as PR
import tally
import version_notes
from api_bots import called, names_of
from playtest_bots import NEVER_ARENA, bot_id, closed

FRESH_S, RECENT, PLAYTESTS = 60, 20, 5


def slug(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def house():
    """Our own bots, and the open ones we run: {their page's name: {"who" (their id in the practice games), "league" (and there), "pick" (on the playtest form), ...}}"""
    out = {}
    for i, f in P.FLAKBOTS.items():
        out[slug(f["name"])] = {"name": f["name"], "author": f.get("author", P.FLAKBOT_AUTHOR), "about": f["note"], "source": None, "version": f.get("version"), "variant": f["variant"], "pick": i}
    for v in P.OPEN_BOTS:
        h = P.HOUSE_BOTS[v]
        out[slug(h["label"])] = {"name": h["label"], "author": h["author"], "about": h["note"], "source": h["link"], "version": h["version"], "variant": v, "pick": v}
    for v in P.HOME_BOTS:
        h = P.HOUSE_BOTS[v]
        out[slug(h["label"])] = {"name": h["label"], "author": PR.wrote(v), "about": h["note"], "source": None, "version": h["version"], "variant": v, "pick": v}
    return {k: {**x, "who": L.OURS + x["variant"], "league": PR.LEAGUE_ID.get(x["variant"], x["variant"])} for k, x in out.items()}


class Profiles:
    def __init__(self, pt, registry, practice, league, signup, clock=None):
        self.pt, self.reg, self.practice, self.league, self.signup = pt, registry, practice, league, signup
        self.bots, self.api, self.clock = pt.runner.api_bots, pt.runner.api, clock or pt.clock
        self._house = (None, {}, ())
        self.passed = (None, {}, {})        # when, {name in lower case: its newest public playtests}, {one of ours: its practice results}

    @property
    def house(self):
        """house() of the bots as they are now."""
        at = (id(P.HOUSE_BOTS), id(P.FLAKBOTS))
        if self._house[0] != at:
            self._house = (at, house(), (P.HOUSE_BOTS, P.FLAKBOTS))       # kept: an id is only another's once its table is gone
            self.passed = (None, {}, {})
        return self._house[1]

    # who ------------------------------------------------------------------
    def listed(self, b):
        """Whether everyone may see this bot's page."""
        return bool(b) and not b.get("hidden") and self.there(b)

    def there(self, b):
        """Whether its owner may."""
        e = self.reg.get(b["name"]) or {}
        return not (b.get("deleted") or b.get("held") or b.get("account") in (self.bots.doc.get("blocked") or {}) or any(NEVER_ARENA.search(str(x or "")) for x in (*names_of(b), called(b), b.get("owner"), e.get("awbw"))))

    def in_league(self, operator):
        return self.league.public_on or self.league.on and operator

    def entered(self, b):
        """The bot's id in the league while it is shown there, or None."""
        x = next((x for x in self.signup.doc["bots"].values() if x["bot"] == b["id"]), None)
        return x["id"] if x and self.signup._in(x) else None

    def home(self, entry_id):
        """The page's name for a bot in the league."""
        ours = next((k for k, h in self.house.items() if h["league"] == entry_id), None)
        if not ours and self.signup.let_in(entry_id) is not None:
            return entry_id
        x = self.signup.doc["bots"].get(entry_id)
        b = x and self.bots.bots.get(x["bot"])
        return ours or (called(b) if b else entry_id)

    # one pass over everything, now and then -------------------------------
    def _pass(self):
        self.house      # anew if one of ours changed
        if self.passed[0] is not None and 0 <= self.clock() - self.passed[0] < FRESH_S:
            return self.passed
        owner = {bot_id(n): b for b in self.bots.bots.values() for n in names_of(b)}
        ours = {h["name"].lower(): k for k, h in self.house.items()}
        entries = {bot_id(n): e for e in self.reg.doc["bots"].values() for n in (e["name"], e.get("label"), e.get("awbw")) if n}

        def public(label):
            """(the key its playtests are under, its name, its page) of a bot in a lineup, or None if it may not be shown."""
            n = bot_id(label)
            if NEVER_ARENA.search(label):
                return None
            if n in ours and self._out(self.house[ours[n]]):
                return n, label, f"/bots/{ours[n]}"
            if b := owner.get(n):
                return (b["id"], called(b), f"/bots/{called(b)}") if self.listed(b) else None
            e = entries.get(n)
            return (n, label, None) if e and e.get("enabled") and not e.get("hidden") or label in (*(f["name"] for f in P.FLAKBOTS.values()), *(h["label"] for h in P.HOUSE_BOTS.values())) else None

        tests, results = {}, {h["who"]: {"opponent": {}, "recent": []} for h in self.house.values()}
        for x in sorted(list(self.pt.index.values()), key=lambda x: -x["created"]):
            if x["visibility"] != "public" or x["twitch_id"] == "operator" or x["status"] != "done":
                continue
            who = [public(n) for n in x["lineup"]]
            if not all(who):
                continue
            for key in {w[0] for w in who}:
                if len(tests.setdefault(key, [])) < PLAYTESTS:
                    tests[key].append({"id": x["id"], "map": x["map"].get("name"), "at": x["created"], "games": x["games"], "bots": [{"name": w[1], "page": w[2]} for w in who]})
        for who, r in self.practice.doc["bots"].items() if self.practice.public_on else ():
            b = self.bots.bots.get(who)
            if not self.listed(b) or not self.practice.seen(b):
                continue
            t = r.get("tally")
            for w, n in tally.merged([*t["versions"].values(), t["older"]])["opponent"].items() if t else ():
                if w in results:
                    results[w]["opponent"][who] = [n[2], n[1], n[0], n[3]]
            for g in r["recent"]:
                for s in g["seats"]:
                    if s["who"] in results:
                        results[s["who"]]["recent"].append(g)
        for x in results.values():
            x["recent"] = sorted(x["recent"], key=lambda g: -g["at"])[:RECENT]
        self.passed = (self.clock(), tests, results)
        return self.passed

    # the parts ------------------------------------------------------------
    def _practice_who(self, w):
        if L.ours(w):
            k = next((k for k, h in self.house.items() if h["who"] == w), None)
            return {"name": self.practice.name(w), **({"page": f"/bots/{k}"} if k else {})}
        b = self.bots.bots.get(w)
        return {"name": called(b), "page": f"/bots/{called(b)}"} if self.listed(b) else {"name": "An unlisted bot"}

    def _practice_games(self, games, me):
        out = []
        for g in games:
            i = next((i for i, s in enumerate(g["seats"]) if s["who"] == me), 0)
            seat = lambda s: {**self._practice_who(s["who"]), "co": s["co"], "version": s["version"]}
            left = g["left"] and {"by": "me" if (g["gone"] == me if g.get("gone") else not L.ours(me)) else "them"}
            out.append({**{k: g.get(k) for k in ("map", "tier", "at", "day", "how")}, "result": "unfinished" if g["left"] and not g["winner"] else "drawn" if not g["winner"] else "won" if g["winner"] == i + 1 else "lost",
                        "left": left or None, "seat": i + 1, "me": seat(g["seats"][i]), "them": seat(g["seats"][1 - i]), "replay": None if g["left"] else f"/playtest/api/p/{g['id']}/game/{g['n']}.json"})
        return out

    def _practice(self, b, uid, operator):
        """(the bot's practice games, practice.page()), or (None, None)."""
        pr = self.practice
        d = pr.page(b["name"], uid, operator) if pr.public_on or pr.on and operator else None
        if not d:
            return None, None
        r, rate = pr.doc["bots"].get(b["id"]) or pr.fresh(b["id"]), d.get("rating")
        shows = bool(rate) and rate["rating"] is not None
        history = [*r["history"], [int(self.clock()), rate["rating"], rate["pm"], rate["games"]]] if shows and r["history"] else []
        return {"kind": "practice", "history": history, "changes": [{"label": x["label"], "at": x["at"], "key": version_notes.key(x)} for x in r["changes"]], "record": tally.record(r, self._practice_who), "log": d["log"],
                "recent": self._practice_games(r["recent"], b["id"])}, d

    def _versions(self, kind, x, lg, practice, d, uid, operator):
        """Its versions (version_notes.history()), and whether the viewer may name them and write notes."""
        pr, g, silent = self.practice, self.league, kind == "bot" and x.get("account") in (self.bots.doc.get("unwritten") or {})
        there = g.entrants()
        if kind == "bot":
            line = self.signup.line(x) if lg else None
            rows = version_notes.history(x, pr if practice else None, self.pt.runner.modules, (g, next(w for w, e in there.items() if e["id"] == line["id"])) if line else None, line and {**there[line["id"]], **({"since": line["in"]["since"]} if line["account"] else {})}, silent=silent,
                                         rates=pr.shows(x, uid, operator) or bool(lg), now=self._today(d))
            return rows, d["mine"] and not silent and not x.get("held")
        i = (self.house.get(x) or {}).get("league", x)
        who = next((w for w, e in there.items() if e["id"] == i), None) if g.counts or lg else None
        if not who or not (lg or self.practice.lists(uid, operator)):
            return [], False
        return version_notes.history(league=(g, who), entry=there[who], words={k: g.doc[k].get(i) or {} for k in ("notes", "names")}, now=self._today(d)), False

    @staticmethod
    def _point(part, rows):
        """Gives every version in a part of the page its place in "versions", as "n", or null: so each has the same name everywhere. The league's numbers are left out."""
        there, league = {v["key"]: i for i, v in enumerate(rows)}, part["kind"] == "league"
        place = lambda x: {**{k: y for k, y in x.items() if k not in ("key", *(("label",) if league else ()))}, "n": there.get(x["key"])}
        out = {**part, "changes": [place(x) for x in part["changes"]], "record": part["record"] and {**part["record"], "versions": [place(x) for x in part["record"]["versions"]]}}
        # A game has the version that played it, or else the one in force when it ended.
        then = lambda g: next((there.get(x["key"]) for x in reversed(part["changes"]) if x["at"] <= g["at"] and x["label"] == g["me"]["version"]), None)
        own = lambda g: {k: y for k, y in g["me"].items() if k != "key" and not (league and k == "version")}
        out["recent"] = [{**g, "me": {**own(g), "n": there.get(g["me"]["key"]) if "key" in g["me"] else then(g)}, "them": {k: y for k, y in g["them"].items() if not (league and k == "version")}} for g in part["recent"]]
        return out

    @staticmethod
    def _today(d):
        r = d["rating"]
        return [r["rating"], r["pm"]] if r and r.get("rating") is not None else None

    def _ours(self, who):
        """One of ours in practice games, from the other side's records."""
        x = self._pass()[2].get(who)
        if not x or not x["opponent"]:
            return None
        v = tally.one()
        v["opponent"] = x["opponent"]
        v["n"] = [sum(n[i] for n in x["opponent"].values()) for i in range(4)]
        return {"kind": "practice", "history": [], "changes": [], "record": {"all": tally.shown(v, self._practice_who), "versions": [], "since": None}, "log": [], "recent": self._practice_games(x["recent"], who)}

    def _league(self, entry_id, operator):
        """(the bot's league games, league.page()), or (None, None)."""
        g = self.league
        there = g.entrants()
        # Before the league opens: a bot whose games everyone sees in the League's feed (league_live.listed()) has its rating and those games here, and no place. The operator sees the whole of one of ours.
        early = g.games_on and (entry_id in self.signup.outside() or self.signup.let_in(entry_id) is not None or not self.in_league(operator) and any(there[w]["id"] == entry_id for w in g.listed() if w in there))
        d = g.page(entry_id) if entry_id and (self.in_league(operator) or early) else None
        if not d:
            return None, None
        if early:
            d = {**d, "league": None, "needs": None, "outlook": None, "past": []}
        who = next(w for w, e in there.items() if e["id"] == entry_id)
        r = g.facing(who, there[who])
        named = lambda w: {"name": g.title(w), **({"page": f"/bots/{self.home(there[w]['id'])}"} if w in there and there[w].get("page", True) else {})}
        recent = []
        for raw, x in zip(r["recent"], d["recent"]):
            if early and not g.seen([y["who"] for y in raw["seats"]]):
                continue        # its opponent has left the list: the feed and the replay don't show the game either
            i = next(i for i, s in enumerate(raw["seats"]) if s["who"] == who)
            seat = lambda n: {**named(raw["seats"][n]["who"]), **{k: x["seats"][n][k] for k in ("co", "version")}}        # "version" is left out below (_point())
            recent.append({**{k: x[k] for k in ("map", "tier", "at", "day", "limit", "fuel", "time", "failed", "unsigned")}, "how": None, "left": None, "forfeit": bool(x["forfeit"]), "late": x["late"].get(str(i + 1)),
                           "result": "drawn" if not x["winner"] else "won" if x["winner"] == i + 1 else "lost", "seat": i + 1, "me": {**seat(i), "key": f"league:{raw['seats'][i]['version']}"}, "them": seat(1 - i), "replay": g.href(raw)})
        rec = tally.record(r, named)
        for v in rec["versions"] if rec else ():
            v["key"] = f"league:{v['label']}"
        return {"kind": "league", "history": d["history"], "changes": [{**x, "key": f"league:{x['label']}"} for x in d["changes"]], "record": rec and {**rec, **({} if d["whole"] else {"versions": []})}, "recent": recent}, d

    # the page ---------------------------------------------------------------
    def find(self, name, uid, operator):
        """("bot", its record) | ("house", its page's name) | ("league", an entrant's id) | None."""
        n = bot_id(name)
        n = self.moved(n) or n        # an old link
        if self.signup.let_in(n) is not None and not any(h["league"] == n for h in self.house.values()):       # the operator's switch let it in, whatever its name
            return ("league", n) if self.in_league(operator) or self.league.games_on else None
        b = self.bots.named(n)
        if b and not b.get("deleted"):
            mine = bool(uid) and str(b.get("account")) == str(uid)
            return ("bot", b) if self.listed(b) or (mine or operator) and self.there(b) else None
        enters = self.in_league(operator) and any(e["id"] == n for e in self.league.config["entrants"])
        k = next((k for k, h in self.house.items() if n == k or n == h["league"] and (enters or h["variant"] in P.OPEN_BOTS)), None)
        if k:
            return ("house", k) if operator or enters or self._out(self.house[k]) else None
        x = self.signup.doc["bots"].get(n)
        if x:       # its id stays when it's renamed
            b = self.bots.bots.get(x["bot"])
            return ("bot", b) if self.signup._in(x) and self.listed(b) else None
        e = next((e for e in self.league.config["entrants"] if e["id"] == n), None) if self.in_league(operator) else None
        return ("league", n) if e and not any(NEVER_ARENA.search(str(e.get(k) or "")) for k in ("id", "title", "author")) else None

    @staticmethod
    def moved(name):
        """The page's name now of one of ours that had this one, else None."""
        i = next((i for w, i in P.FORMER.items() if slug(w) == bot_id(name)), None)
        return slug(P.called(i)) if i else None

    def _out(self, h):
        """Whether one of ours has a page: a home bot only once it is on the playtest form, in practice games or in the league."""
        return h["variant"] not in P.HOME_BOTS or h["variant"] in self.pt.home_on() or h["who"] in self.practice.ours() or self.league.games_on and any(e["id"] == h["league"] for e in self.league.config["entrants"])

    def picture(self, name):
        """The picture of the bot at /bots/NAME, as shown to everyone (pictures.shown()), or None."""
        kind, b = self.find(name, None, False) or (None, None)
        about = (b.get("profile") or {}) if kind == "bot" else self.signup.let_in(b) or {} if kind == "league" else {}
        return self._house_picture(b) if kind == "house" else pictures.shown(about.get("picture"), self.reg.cos_all)

    def portraits(self):
        """{"Sami" or "Sami/ds": [the names of the bots with this portrait]}, for the picker. Only bots that everyone sees under the name of their own record: an entry
        under another name (Signup.let_in()), a hidden bot and one that the operator added aren't in it."""
        under = {x["bot"] for i, x in self.signup.doc["bots"].items() if x.get("as") or self.signup.let_in(i) is not None}
        rows = [(h["name"], self._house_picture(k)) for k, h in self.house.items() if self._out(h)]
        rows += [(called(b), pictures.shown((b.get("profile") or {}).get("picture"), self.reg.cos_all)) for b in self.bots.bots.values() if b.get("account") and b["id"] not in under and self.listed(b)]
        out = {}
        for name, v in rows:
            if v and (w := pictures.which(v)):
                out.setdefault(w[0] if w[1] == pictures.SETS[0] else "/".join(w), []).append(name)
        return {k: sorted(v, key=str.lower) for k, v in sorted(out.items())}

    def _house_picture(self, k):
        """Of one of ours, as the operator chose it (/playtest/admin/practice), else its own."""
        v = self.house[k]["variant"]
        return pictures.shown(P.HOUSE_BOTS[v].get("picture"), self.reg.cos_all)

    def page(self, name, uid=None, operator=False):
        got = self.find(name, uid, operator)
        if not got:
            return None
        kind, x = got
        ranks = self.practice.lists(uid, operator)
        d = {"ours": kind == "house", "hidden": False, "mine": False, "own": False, "submitted": False, "about": None, "picture": None, "source": None, "state": None, "playing": None, "verified": None, "pick": None, "rating": None, "commitment": None, "badges": []}
        practice = None
        if kind == "bot":
            e = self.reg.get(x["name"]) or {}
            about = x.get("profile") or {}
            league, lg = self._league(self.entered(x), operator)
            practice, pr = self._practice(x, uid, operator)
            state = my_bots.state_of(x, self.api, self.pt.runner.modules)
            d.update(name=called(x), author=x.get("owner"), hidden=bool(x.get("hidden")), mine=bool(uid) and str(x.get("account")) == str(uid), own=not x.get("module"), about=about.get("description"), picture=pictures.shown(about.get("picture"), self.reg.cos_all),
                     source=x.get("source") or e.get("link"), state=state, version=(e.get("version") if x.get("module") else None), pick=x["name"] if state == "up" and not closed({**e, "hidden": x.get("hidden")}) else None)
            if pr:
                d.update(rating=pr.get("rating"), playing=pr["on"], version=pr["versions"][0]["label"] if pr["versions"] else None, commitment=pr["versions"][0].get("commitment") if pr["versions"] else None,
                         note=pr["versions"][0]["note"] if pr["versions"] else None, verified={"kind": "own", "proven": pr["proven"]} if pr.get("proven") else None)
            d["badges"] = self.practice.badges(x, rated=bool(pr) and self.practice.shows(x, uid, operator))
            if x.get("module"):
                d.update(submitted=True, verified={"kind": "open"} if "hosted" in d["badges"] else None)
            key = x["id"]
        else:
            h = self.house.get(x) or {}
            league, lg = self._league(h.get("league", x), operator)
            practice = self._ours(h["who"]) if h else None
            if about := self.signup.let_in(x) if kind == "league" else None:
                d.update(about=about.get("description"), picture=pictures.shown(about.get("picture"), self.reg.cos_all))
            if h:
                d.update({k: h[k] for k in ("name", "author", "about", "source", "version")}, badges=self.practice.house_badges(h["variant"]), picture=self._house_picture(x), pick=h["pick"] if h["pick"] == P.FLAKBOT or self.pt.offers(h["variant"]) else None)
            row = next((r for r in self.practice.ratings(uid, operator)["rows"] if r["kind"] != "own" and r["name"] == h["name"]), None) if h and ranks else None
            if row:
                d.update(rating={"games": None, **{k: row.get(k) for k in ("rating", "pm", "placement", "provisional", "league", "inactive")}}, verified={"kind": row["kind"]}, **({"off": True} if row.get("off") else {}))        # its games there may not all be public
            if h and ranks and (e := self.practice.entry(h["variant"])):       # the ID that its Committed badge is about
                d.update(commitment={"value": "sha256:" + (e.get("commitment") or e["sha256"]).removeprefix("sha256:")})
            key = h["name"].lower() if h else x
        if lg:
            ours = kind == "house" and not self.in_league(operator)        # before the league opens, what its entry says of it stays there
            # A rating in the league comes before one from practice games. Until it has one, the other stays.
            if lg["rating"] is not None or not d["rating"]:
                d.update(rating={**self.practice._shown(lg["rating"], lg["pm"], lg["games"], lg["placement"]), "league": lg["league"], **{k: lg[k] for k in ("inactive", "needs", "back") if k in lg}}, version=lg["version"])
            d.update(verified={"kind": lg["kind"]}, badges=d["badges"] if ours else lg["badges"], source=d["source"] or (None if ours else lg["source"]), name=d.get("name") or lg["name"], author=d.get("author") or lg["author"], off=lg["off"],
                     **{k: lg[k] for k in ("past", "sealed", "outlook", "alone")})
        rows, writes = self._versions(kind, x, lg, practice, d, uid, operator)
        d["versions"] = [v if writes else {k: y for k, y in v.items() if k != "key"} for v in rows]
        if any(v["key"].startswith("league:") for v in rows):
            d["version"] = None
        parts = [p for p in (league, practice) if p and (p["record"] or p["recent"] or p["history"])]
        d.update(version=version_notes.fit(d["version"]), versions=version_notes.all_fit(d["versions"], ("label", "name", "note")))
        to = self.moved(name)
        return {**d, **({"moved": to} if to and to != bot_id(name) and kind == "house" else {}), "fixed": bool(d["rating"]) and kind == "house" and h["who"] == L.ANCHOR, "parts": [version_notes.all_fit(self._point(p, rows)) for p in parts], "playtests": self._pass()[1].get(key, []) if not d["hidden"] else []}


def routes(app, profiles, worker_token=None, session=lambda r: None):
    def answer(doc, status=200, cache="no-store"):
        return web.json_response(doc, status=status, headers={"Cache-Control": cache})

    async def one(r):
        operator = bool(worker_token) and hmac.compare_digest(r.headers.get("Authorization", "").encode(), f"Bearer {worker_token}".encode())
        await profiles.bots.all()
        if profiles.pt.runner.modules:
            await profiles.pt.runner.modules.load()
        d = profiles.page(r.match_info["name"], (session(r) or {}).get("id"), operator)
        return answer(d) if d else answer({"error": "no such bot"}, 404)

    async def offered(r):
        await profiles.bots.all()
        return answer({**pictures.choices(profiles.reg.cos_all), "used": profiles.portraits()})

    app.router.add_get("/playtest/api/profile/{name}.json", one)
    app.router.add_get("/playtest/api/pictures", offered)
