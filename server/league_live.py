"""The League page's feed: everyone with a rating, who is playing now, the latest results with what they did to the ratings, and the games waiting, in one answer.

  GET /league/api/live.json   {"at", "season", "seasons", "leagues", "closed", "rows", "playing", "arena", "games", "next", "mine"}
  GET /league/api/final/ID.json   {"board", "scene"}: a result's last position. Its address is "final" of a game in the feed, and it is there only for who has the game in theirs
  GET /league/api/open.json   {"open": true} for who may see the League page (web/nav.js puts it in the menu then)
All are 404 for everyone else: may().

While our bots play around the clock ("always" in the league's settings), the Arena still shows one of its own team games about every two hours, from near its beginning to its end
(team()): "featured" is null for that long, and no game of ours begins. What is on the board is never cut off: the rated game before it ends first.

With ARENA_RATED=1 the feed also has "featured": the key of the one game in "playing" that the Arena shows (web/rated.js), or null. It's chosen only from what
everyone may see, and stays until that game ends. Without it each page picks for itself, by the same rule (web/rated-core.js).

It shows what the league's list (server/league.py, public()) and the ratings' (server/practice.py, ratings()) show this viewer, and a game only if both of its bots are in
that list. So a hidden or held bot, a rehearsal, a league on trial or a playtest that somebody asked for is never in it: playtests aren't even looked at, only practice
sets that count for a rating.

One answer for everyone who may see the same, made at most every FRESH_S. In a ratings trial that is each tester, who sees their own bots.

The Arena's own game, while it plays one, is a card among them: two bots, each of a kind that ARENA names, and never a playtest on its stream. It counts for no rating here.

Boards are in the feed twice: as PNGs of a pixel a tile (server/previews.py), and as a scene that web/board-picture.js draws in AWBW's art. A league game's comes from its runner (League.progress()), a practice game's from its worker
(Playtests.on_turn). Until the first one it is the map as the game starts on it."""
import asyncio, base64, copy, gzip, hmac, json, os, time
from pathlib import Path
from urllib.parse import quote

from aiohttp import web

import co_pick
import ladder as L
import league_needs as N
import playtest as P
import practice as PR
import previews
from league import HOLD_S, who_of
from playtest_bots import NEVER_ARENA

FRESH_S, GAMES, NEXT = 5, 12, 8
FINALS, AGAIN_S = 60, 60        # how many last positions are kept in memory, and how long a missing one isn't looked for again
ARENA_RATED = os.environ.get("ARENA_RATED", "0") == "1"
# A team game's turn comes this long after the last one's came, and the wait for the next to begin makes that about two hours; how far into it the Arena may still go over to
# it; and how long it may take at most
TEAM_S, TEAM_JOIN_S, TEAM_MAX_S = 6300, 900, 3 * 3600
TEAM_SEATS = range(3, 9)        # more bots than this take too long
ARENA_OLD_S = 600       # the Arena's board is no game being played once it is this old
ARENA = {("house", None), ("open", None), ("hosted", "search-ai")}      # (bot, registry) of a seat on the Arena's boards: who may be named here. Anyone else, and there is no card

# What the Arena calls the bots that the League has too ("engine" of a seat on its boards), and their names here
KINDS = {"search AI": P.FLAKBOTS[P.FLAKBOT]["name"], "learned AI": P.FLAKBOTS[P.FLAKBOT13]["name"],
         **{k: P.HOUSE_BOTS[v]["label"] for k, v in (("greedy AI", "greedy"), ("JakeMan \u00b7 DefendPeace port", "jakeman"), ("Commander Wars AI \u00b7 port", "commanderwars-normal"), ("Counterpoint \u00b7 CW port", "commanderwars-counterpoint"))}}


def kind_of(seat):
    """The bot behind a seat of the Arena's, by its name in the League."""
    return KINDS["search AI"] if (seat.get("bot"), seat.get("registry")) == ("hosted", "search-ai") else KINDS.get(seat.get("engine"), P.name_now(seat.get("engine")))


def scene(turn):
    """A turn's board for web/board-picture.js."""
    s, code = turn["start"], lambda n: (turn.get("countries") or {}).get(str(n))
    w, t = int(s["width"]), list(s["terrain"])
    for x, y, b in s.get("buildings") or []:
        t[y * w + x] = b.get("terrain", t[y * w + x])
    return {"turn": turn.get("turn"), "w": w, "h": int(s["height"]), "t": t, "o": [[y * w + x, code(b["owner"])] for x, y, b in s.get("buildings") or [] if b.get("owner") is not None and code(b["owner"])],
            "u": [[u["y"] * w + u["x"], code(u["owner"]), u["kind"]] for u in (s.get("units") or {}).values() if u.get("carried_by") is None and code(u["owner"])]}


def after(turn):
    """A turn with its steps played: the board as it ends, as applyStep() of libaw's story.js has it. Only what scene() and the previews show: where units are, and who owns what."""
    start = copy.deepcopy(turn["start"])
    units, own = start["units"], {(x, y): b for x, y, b in start.get("buildings") or []}

    def drop(i):
        for c in (units.pop(str(i), None) or {}).get("cargo") or []:
            units.pop(str(c), None)

    def put(i, **to):
        if str(i) in units:
            units[str(i)].update(to)
    for s in turn.get("steps") or []:
        kind = s["type"]
        if kind == "move":
            x, y = s["path"][-1]
            put(s["unit_id"], x=x, y=y)
        elif kind == "fire":
            for side in (s.get("attacker"), s.get("defender")):
                if side and side.get("display_hp") is not None and side["display_hp"] <= 0:
                    drop(side["unit_id"])
        elif kind == "capture" and s.get("done") and s.get("new_owner") is not None and tuple(s["at"]) in own:
            own[tuple(s["at"])]["owner"] = int(s["new_owner"])
        elif kind in ("build", "power"):
            units.update({str(u["id"]): copy.deepcopy(u) for u in ([s["unit"]] if kind == "build" else s.get("spawned") or [])})
        elif kind == "join":
            drop(s["from"])
            units[str(s["into"])] = copy.deepcopy(s["unit"])
        elif kind == "load":
            put(s["unit_id"], carried_by=s["transport_id"])
            if t := units.get(str(s["transport_id"])):
                t["cargo"] = [*(t.get("cargo") or []), s["unit_id"]]
        elif kind == "unload":
            put(s["unit_id"], x=s["to"][0], y=s["to"][1], carried_by=None)
            if t := units.get(str(s["transport_id"])):
                t["cargo"] = [c for c in t.get("cargo") or [] if c != s["unit_id"]]
        elif kind in ("delete", "explode"):
            drop(s["unit_id"])
        elif kind == "launch" and tuple(s["silo"]) in own:
            own[tuple(s["silo"])]["terrain"] = 112      # Missile Silo Empty
    return {**turn, "start": start}


def worth(g, rows):
    """How much a game is worth showing on the Arena, or -1: score() of web/rated-core.js."""
    two, (a, b) = [rows.get(s["key"]) for s in g["seats"]], [s["rating"] for s in g["seats"]]
    if not all(two):
        return -1
    return (200 if any(r["kind"] == "own" for r in two) else 0) + (100 if any(r["rating"] is None for r in two) else 50 if any(r["provisional"] for r in two) else 0) \
        + (max(0, 100 - abs(a - b) / 4) if a is not None and b is not None else 0)


class Live:
    def __init__(self, pt, league, practice, libaw_web, picture=lambda name: None, clock=time.time, arena=lambda: (None, 0), arena_rated=ARENA_RATED):
        self.pt, self.league, self.practice, self.picture, self.clock = pt, league, practice, picture, clock
        self.arena = arena      # () -> (the newest board on the Arena's stream, when it came)
        self.arena_drawn = (None, None)
        self.arena_rated, self.star = arena_rated, None      # the featured game's key
        # The Arena's team games: the newest, and when it was first seen (None: not from its beginning); the one that is shown, and since when; when the last one's turn came
        self.team_seen, self.team_on, self.team_at = (None, None), None, clock()
        self.libaw_web, self.letters = Path(libaw_web), None
        self.turns = {}         # {(playtest, n) or "ID-ATTEMPT": (the PNG, the scene) of its newest turn}
        self.maps = {}          # {(map, version): the same of its start}
        self.made = {}          # {viewer: (when, {mine: bytes})}
        self.lock = asyncio.Lock()
        self.finals = {}        # {a game's file: (its last position as JSON or None, when)}, the newest asked for last
        self.reading = asyncio.Lock()       # one file at a time: half a MB each
        league.listed = self.listed
        league.on_turn, league.hold = lambda key, turn: self.saw(key, turn), self.holds
        pt.on_turn = lambda rec, n, turn: self.saw((rec["id"], n), turn) if (rec.get("ladder") or {}).get("rated") else None

    # who ------------------------------------------------------------------
    def rates(self, uid, operator=False):
        """As /playtest/api/ratings.json."""
        p = self.practice
        return bool(p.rating_on and (p.public_on and not p.rating_trial or operator or p.rates(uid)))

    def may(self, uid, operator=False):
        return self.league.public_on or self.rates(uid, operator)

    def _ours(self):
        """{the id in the league of each of ours in the list of ratings: its id there}"""
        return {PR.LEAGUE_ID.get(v := w.removeprefix(L.OURS), v): w for w in self.practice.ours()}

    def listed(self):
        """Our bots that everyone sees in the list of ratings: whose games with each other may be seen before the league opens (LEAGUE=games). By their ids in the
        operator's config: a name proves nothing. And the bots that their authors entered, and those that the operator held and then let in."""
        p, ours = self.practice, self._ours()
        if not (p.rating_on and p.public_on and not p.rating_trial):
            return frozenset()
        released = self.league.signup.released() | self.league.signup.outside() if self.league.signup else ()
        return frozenset(w for w, e in self.league.entrants().items() if w in released) | frozenset(who_of(e) for e in self.league.config["entrants"] if e.get("house") and e["id"] in ours and not any(NEVER_ARENA.search(str(e.get(k) or "")) for k in ("id", "title", "author")))

    # boards ---------------------------------------------------------------
    def _letters(self):
        if self.letters is None:
            self.names = json.loads((self.libaw_web / "web/assets/terrain-map.json").read_text())
            self.letters = previews.letters(self.names)
        return self.letters

    def _drawn(self, turn):
        return previews.png(previews.preview_of(turn, self._letters())), scene(turn)

    def saw(self, key, turn):
        """A game's newest turn. Blocking, a few ms."""
        try:
            self.turns[key] = self._drawn(turn)
        except Exception as e:      # a game is never lost over its picture
            self.pt.log(f"league: no board of {key}: {type(e).__name__}: {str(e)[:80]}")

    def start(self, m):
        """Draws a map as a game starts on it, once. m: {"id", "v"}. Blocking."""
        key = (m.get("id"), m.get("v"))
        if key not in self.maps:
            doc, _ = self.pt.kept_map(key[0])
            try:
                letters, field = self._letters(), doc["Terrain Map"]
                armies, w, h = {a["country"]: a["code"] for a in self.pt.map_check(doc)["armies"]}, len(field), len(field[0])
                owned = lambda t: next((c for country, c in armies.items() if str((self.names.get(str(t)) or {}).get("name")).startswith(country)), None)
                own = [[y * w + x, c] for x in range(w) for y in range(h) if (c := owned(field[x][y]))]
                self.maps[key] = previews.png({"w": w, "h": h, "t": "".join(letters.get(str(field[x][y]), "x") for y in range(h) for x in range(w)), "b": own, "u": []}), \
                    {"turn": 0, "w": w, "h": h, "t": [field[x][y] for y in range(h) for x in range(w)], "o": own, "u": []}
            except Exception as e:
                self.pt.log(f"league: no picture of map {key[0]}: {type(e).__name__}: {str(e)[:80]}")
                self.maps[key] = None

    # the feed -------------------------------------------------------------
    def rows(self, uid, operator):
        """(the rows, {a bot's id in the league: its row}, {its id in the practice games: its row}) that this viewer may see."""
        lg, pr = self.league, self.practice
        public = {x["id"]: x for x in lg.public()["rows"]} if lg.public_on else {}
        if self.rates(uid, operator):
            rows = pr.ratings(uid, operator)["rows"]
        else:
            rows = [{**{k: x[k] for k in ("kind", "badges", "repo", "name", "league", "version", "off", "inactive") if k in x}, "author": PR.wrote(i) or x["author"], "entry": i, "page": f"/bots/{i}" if x.get("page", True) else None, **pr._shown(x["rating"], x["pm"], x["games"], x["placement"])} for i, x in public.items()]
        out, in_league, at_home, let_in = [], {}, {}, {}
        own = {pr.name(b["id"]): b["id"] for b in pr.bots.bots.values() if not b.get("deleted") and (pr.asked(b) or pr.idle(b))}
        ours = {pr.name(w): w for w in pr.ours()}
        for x in rows:
            i = x.get("entry") if x.get("entry") in public else None
            r = {**{k: x.get(k) for k in ("name", "author", "page", "kind", "badges", "league", "rating", "pm", "games", "placement", "provisional")}, "off": bool(x.get("off")), "inactive": bool(x.get("inactive")),
                 **{k: x[k] for k in ("proven", "repo", "submitted") if x.get(k)}, "key": f"league:{i}" if i else f"{'own' if x['kind'] == 'own' else 'ours'}:{x['name']}",
                 "picture": self.picture(x["page"].rsplit("/", 1)[-1]) if x["page"] else None}
            who = own.get(x["name"]) if x["kind"] == "own" else ours.get(x["name"])
            if i == "greedy" or who == L.ANCHOR:
                r["fixed"] = True       # the scale is measured from it: its rating never moves
            if i:
                in_league[i] = r
                who = next((w for w in ours.values() if PR.LEAGUE_ID.get(v := w.removeprefix(L.OURS), v) == i), None)
            if who:
                at_home[who] = r
            if x.get("entry"):
                let_in[x["entry"]] = r
            out.append(r)
        if lg.games_on and not lg.public_on:
            in_league = {**{i: at_home[w] for i, w in self._ours().items() if w in at_home}, **let_in}
        return out, in_league, at_home

    @staticmethod
    def _seat(r, co, change=None):
        """change: [the rating before, and after] a game, or None."""
        return {**{k: r[k] for k in ("key", "name", "page", "picture", "rating")}, "co": co, **({"before": change[0], "after": change[1]} if change else {})}

    @staticmethod
    def _as_sent(drawn):
        return {"board": drawn and "data:image/png;base64," + base64.b64encode(drawn[0]).decode(), "scene": drawn and drawn[1]}

    def _board(self, key, m):
        return self._as_sent(self.turns.get(key) or self.maps.get((m.get("id"), m.get("v"))))

    def arena_game(self):
        """The Arena's card, or None."""
        b, at = self.arena()
        ex = (b or {}).get("exhibition") or {}
        seats = ex.get("seats") or {}
        if not b or b.get("none") or b.get("over") or self.clock() - at > ARENA_OLD_S or "playtest" in ex or len(seats) != 2 or not all((s.get("bot"), s.get("registry")) in ARENA for s in seats.values()):
            return None
        try:
            key = (b["game"], b["turn"])
            if self.arena_drawn[0] != key:
                self.arena_drawn = key, self._drawn(b)
            cos = {str(p["id"]): p.get("co") for p in b["start"]["players"]}
            return {"key": f"arena:{b['game']}", "map": ex.get("map"), "day": b["day"], "href": "/arena", "seats": [{"name": s["name"], "engine": kind_of(s), "co": cos.get(k)} for k, s in sorted(seats.items())], **self._as_sent(self.arena_drawn[1])}
        except Exception as e:      # the League is shown without it
            self.pt.log(f"league: no card of the Arena: {type(e).__name__}: {str(e)[:80]}")
            return None

    def doc(self, uid=None, operator=False, files=None):
        """What this viewer may see. feed() has the maps drawn first. files: gets {"final" of each result: its game's file}."""
        lg, pr = self.league, self.practice
        rows, leagued, home = self.rows(uid, operator)
        playing, games, waiting = [], [], []
        if lg.public_on or lg.games_on and lg.doc.get("codes"):
            bare, at = lambda w: w.removeprefix(L.OURS), lambda g: f"/replay?game={quote(lg.href(g), safe='')}&kind=arena"
            for g in sorted(lg.doc["queue"].values(), key=lambda g: g["id"]):
                two = [leagued.get(bare(w)) for w in g["who"]]
                if not all(two) or not lg.seen(g["who"]):
                    continue
                key = f"{g['id']}-{g['attempt']}"
                x = {"key": "league:" + (key if lg.public_on else lg.code(g["id"])), "map": g["map"]["name"], **lg.sworn(g), "seats": [self._seat(r, s["co"]) for r, s in zip(two, g["seats"])]}
                if g["state"] != "claimed":
                    waiting.append(x)
                    continue
                day = lg.days.get(key)
                playing.append({**x, "day": day, **self._board(key, g["map"]), "href": at(g) if day else None})
            for g in lg.doc["games"][:GAMES]:
                two = [leagued.get(bare(s["who"])) for s in g["seats"]]
                if all(two) and (lg.public_on or lg.seen([s["who"] for s in g["seats"]])):
                    games.append({**{k: v for k, v in lg._game(g).items() if k not in ("id", "attempt", "round")}, "key": f"league:{g['id'] if lg.public_on else lg.code(g['id'])}", "href": at(g), "final": (f"{lg.dir}/g/{g['id']}-{g['attempt']}/replay.json", None),
                                  "seats": [self._seat(r, s["co"], c) for r, s, c in zip(two, g["seats"], g.get("rated") or [None, None])]})
        if self.rates(uid, operator):
            for pid in pr.doc["sets"]:
                rec = self.pt.recs.get(pid)
                if not rec or not rec["ladder"].get("rated"):
                    continue
                for s in rec["slots"]:
                    two = [home.get(w) for w in pr.seats(rec, s["n"])]
                    if s["state"] not in ("pending", "claimed") or not all(two):
                        continue
                    x = {"key": f"home:{pid}-{s['n']}", "map": rec["map"]["name"], "seats": [self._seat(r, co) for r, co in zip(two, [None, None] if s.get("step") or not s.get("cos") and co_pick.choices(rec["cos"]) else s.get("cos") or rec["cos"])]}
                    if s["state"] == "pending":
                        waiting.append(x)
                        continue
                    day = s.get("live_day")
                    playing.append({**x, "day": day, **self._board((pid, s["n"]), rec["map"]), "href": f"/replay?game=%2Fplaytest%2Fapi%2Fp%2F{pid}%2Fgame%2F{s['n']}.json&kind=arena" if day else None})
            listed = set()      # a game of two authors' bots is in both their rows
            for who, r in pr.doc["bots"].items():
                if who not in home:
                    continue
                for g in r["recent"]:
                    two = [home.get(s["who"]) for s in g["seats"]]
                    if g.get("rated") and all(two) and (g["id"], g["n"]) not in listed:
                        listed.add((g["id"], g["n"]))
                        games.append({"key": f"home:{g['id']}-{g['n']}", "map": g["map"], "at": g["at"], "day": g["day"], "winner": g["winner"], "forfeit": 3 - g["winner"] if g["left"] and g["winner"] else None, "failed": "left" if g["left"] else None, "late": {}, "final": (f"playtest/g/{g['id']}-{g['n']}.json.gz", g["id"]),
                                      "href": f"/replay?game=%2Fplaytest%2Fapi%2Fp%2F{g['id']}%2Fgame%2F{g['n']}.json&kind=arena", "seats": [self._seat(x, s["co"], c) for x, s, c in zip(two, g["seats"], g["rated"])]})
        now = {key for key, _ in self.under_way()}
        self.turns = {k: v for k, v in self.turns.items() if k in now}
        games = sorted(games, key=lambda g: -g["at"])[:GAMES]
        for g in games:
            file, g["final"] = g["final"], f"/league/api/final/{g['key'].replace(':', '-')}.json"
            if files is not None:
                files[g["final"]] = file
        names = {x["name"] for x in lg.doc["leagues"]}
        return {"at": int(self.clock()), "season": lg.doc["season"] if lg.public_on else None, "seasons": lg.doc["seasons"][::-1] if lg.public_on else [], "leagues": lg.doc["leagues"] if lg.public_on else [],
                "closed": [{"name": x, "bots": lg.config["opens_with"], "need": (N.TABLE.get(x) or {}).get("check", "every_game")} for x in lg.config["leagues"] if x not in names] if lg.public_on else [],
                "rows": rows, "playing": playing, "arena": self.arena_game(), "games": games, "next": waiting[:NEXT]}

    def team(self):
        """Whether it is a team game's turn on the Arena: "on" while it is shown, "next" while the rated game before it is still on the board, or None."""
        b, at = self.arena()
        b, now = b or {}, self.clock()
        ex = b.get("exhibition") or {}
        there = not (b.get("none") or b.get("over") or "playtest" in ex or now - at > ARENA_OLD_S) and len(ex.get("seats") or {}) in TEAM_SEATS and b.get("game") or None
        if there and there != self.team_seen[0]:
            self.team_seen = there, now if (b.get("day") or 99) <= 1 else None
        if self.team_on and not (there == self.team_on[0] and now - self.team_on[1] < TEAM_MAX_S):
            self.team_on = None
        if not self.arena_rated or not self.league.config["always"]:
            self.team_on = None
            return None
        if self.team_on:
            return "on"
        began = self.team_seen[1] if there else None
        return "next" if began is not None and now - began < TEAM_JOIN_S and now - self.team_at >= TEAM_S else None

    def holds(self):
        """Whether our next game waits: for a team game, or for a rated game of a bot from home that has just begun."""
        recs = (self.pt.recs.get(pid) for pid in self.practice.doc["sets"])
        return bool(self.team()) or self.practice.public_on and not self.practice.rating_trial and any(
            s["state"] == "claimed" and self.clock() - (s.get("at") or 0) < HOLD_S for rec in recs if rec and rec["ladder"].get("rated") for s in rec["slots"])

    def feature(self, d):
        """The featured game's key, or None. d: what everyone may see."""
        rows, open_ = {r["key"]: r for r in d["rows"]}, [g for g in d["playing"] if g["href"]]
        team = self.team()
        if team == "on":
            return None
        if self.star not in {g["key"] for g in open_}:
            if team:        # the rated game is over, or there was none
                self.team_on, self.star, self.team_at = (self.team_seen[0], self.clock()), None, self.clock()
                return None
            self.star = min(((-n, g["key"]) for g in open_ if (n := worth(g, rows)) >= 0), default=(0, None))[1]
        return self.star

    def under_way(self):
        """[(key, map)] of the games being played, whoever may see them: one viewer's feed doesn't drop another's boards."""
        return [*((f"{g['id']}-{g['attempt']}", g["map"]) for g in self.league.doc["queue"].values() if g["state"] == "claimed"),
                *(((pid, s["n"]), rec["map"]) for pid in self.practice.doc["sets"] if (rec := self.pt.recs.get(pid)) for s in rec["slots"] if s["state"] == "claimed")]

    async def feed(self, uid=None, operator=False):
        """The answer for this viewer, as JSON."""
        return (await self._made(uid, operator))[1][bool(uid and self.practice.bots.of(uid))]

    def _last(self, file, pid):
        """A finished game's last position as JSON, or None. Blocking, and slow."""
        try:
            if pid and (not (rec := self.pt.get(pid)) or not P.may_see(rec, None)):       # as its replay
                return None
            raw = self.pt.store.read_bytes(file)
            d = raw and json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)
            if not d or (d.get("meta") or {}).get("live"):       # it has no end
                return None
            return json.dumps(self._as_sent(self._drawn(after(d["turns"][-1]))), separators=(",", ":")).encode()
        except Exception as e:      # a result is shown without it
            self.pt.log(f"league: no last position of {file}: {type(e).__name__}: {str(e)[:80]}")
            return None

    async def final(self, address, uid=None, operator=False):
        """The last position of a game in this viewer's feed, as JSON, or None."""
        file = (await self._made(uid, operator))[2].get(address)
        if not file:
            return None
        async with self.reading:
            had = self.finals.pop(file[0], None)
            if not had or not had[0] and not 0 <= self.clock() - had[1] < AGAIN_S:
                had = (await asyncio.get_running_loop().run_in_executor(None, self._last, *file), self.clock())
            self.finals[file[0]] = had
            while len(self.finals) > FINALS:
                del self.finals[next(iter(self.finals))]
        return had[0]

    async def _made(self, uid, operator):
        """(when, {mine: the feed as JSON}, {"final" of its results: their files}) for this viewer."""
        who = "operator" if operator else f"u{uid}" if uid and self.practice.rating_trial and self.practice.rates(uid) else "all"       # only in a trial does it matter who asks
        async with self.lock:
            had = self.made.get(who)
            if not had or not 0 <= self.clock() - had[0] < FRESH_S:
                await self.practice.bots.all()
                for key, m in self.under_way():
                    if key not in self.turns and (m.get("id"), m.get("v")) not in self.maps:
                        await asyncio.get_running_loop().run_in_executor(None, self.start, m)
                files = {}
                d = self.doc(uid, operator, files)
                if self.arena_rated:
                    d["featured"] = self.feature(d if who == "all" else self.doc()) if self.may(None) else None
                had = (self.clock(), {mine: json.dumps({**d, "mine": mine}, separators=(",", ":")).encode() for mine in (False, True)}, files)
                self.made = {**{k: v for k, v in self.made.items() if 0 <= self.clock() - v[0] < FRESH_S}, who: had}
        return had


def routes(app, live, worker_token=None, session=lambda r: None):
    def viewer(r):
        return (session(r) or {}).get("id"), bool(worker_token) and hmac.compare_digest(r.headers.get("Authorization", "").encode(), f"Bearer {worker_token}".encode())

    def answer(body, status=200, cache="no-store"):
        out = web.Response(body=body, status=status, content_type="application/json", headers={"Cache-Control": cache})       # testers' answers differ: kept nowhere on the way
        out.enable_compression()
        return out

    async def feed(r):
        return answer(await live.feed(*viewer(r))) if live.may(*viewer(r)) else answer(b'{"error":"not open"}', 404)

    async def final(r):
        d = await live.final(r.path, *viewer(r)) if live.may(*viewer(r)) else None
        return answer(d, cache="private, max-age=86400") if d else answer(b'{"error":"no picture"}', 404)

    async def may(r):
        return answer(b'{"open":true}') if live.may(*viewer(r)) else answer(b'{"error":"not open"}', 404)

    app.router.add_get("/league/api/live.json", feed)
    app.router.add_get("/league/api/final/{id}.json", final)
    app.router.add_get("/league/api/open.json", may)
