"""Tournaments: an unlisted page per tournament (/t/<slug>), its schedule, standings and games.

A tournament is a JSON definition in the store, tournaments/<slug>.json (docs/tournament-example.json):
name, players (AWBW usernames; "maybe" or "tbd" marks one, "playing": false leaves one out), the tiers
(each with its map; a tier marked "fill" only tops up), tier_rules (a tier's own rule, e.g. a unit ban),
max_games (per player) and rules.
The schedule is made from it (make_schedule): one game per pairing, each player in at most max_games
games (everyone plays everyone when that fits; else the first max_games rounds of the circle method),
every player with at least one game of each non-fill tier, and each player moving first in half their
games. It's regenerated whenever the definition changes, until the first game gets an AWBW id or a
result: then it's locked (kept in the state) so later edits can't move a game that's begun.

The games' state is kept apart, in tournament-state/<slug>.json: each game's AWBW game id (set by
an operator: POST /tournament/<slug>/game with the TOURNAMENT_KEY bearer), keyed by pairing, and what
AWBW last said about it. Every change reads the stored state first and writes only what it changed,
so a second relay instance (a deploy's old revision still running) can't write back a stale copy
that drops ids. The relay asks AWBW about an unfinished game with an id at most once every POLL_VIEWED s
while the page had a viewer within VIEWED_FOR s, else once every POLL_IDLE s, one request a poll,
through the live games' pacer. While the game has no turns: AWBW's waiting-games page for it
(gameswait.php?games_id=N, which lists the game while it waits for players, whoever has left it);
once that page doesn't list it, the replay API (turn 0 for the turns listed and the players; then the
last turn for a GameOver). The replay API answers the same for a game waiting for players as for an
id that doesn't exist, so a game is not_found only when neither lists it. A finished game is never
asked about again. A 429 stops polling for COOL_OFF s.

Games are played on AWBW. Each game has a password for its AWBW game, made by the relay and kept in
tournament-secrets/<slug>.json: only the operator key reads it (the operator's page; Com Tower DMs it
to the two players). The game's creator is the player who moves first unless the operator says otherwise.

  GET  /tournament/<slug>.json        the page's document (definition, games, standings; never passwords)
  POST /tournament/<slug>/game        {"players": [a, b], "awbw"?: id or link or null, "winner"?: name or null,
                                      "creator"?: name or null, "cancelled"?: bool}   (operator key)
A cancelled game (or any game of a player marked "dropped" in the definition) is shown as cancelled
and left out of the standings; it isn't rescheduled.
  GET  /tournament/<slug>/secrets.json  {"passwords": {game key: password}}   (operator key)
  GET  /tournament/<slug>/map/<id>.json  a tournament map's terrain ids (rows), for the dialog's picture
  POST /tournament/<slug>/reschedule  the schedule made again from the definition, even if locked; refused
                                      if a begun game would vanish or change tier, unless ?force=1   (operator key)
A game's AWBW id stays with its pairing through any reschedule. One forced to another tier keeps its id
and gets "tier_warning" {"created_as": tier} on the page: the AWBW game has the old tier's bans.
"""
import asyncio, hmac, json, re, secrets, time

import relay

SLUG = re.compile(r"^[a-z0-9][a-z0-9-]{0,47}$")
POLL_VIEWED = 600       # s between requests about one game while the page has viewers
POLL_IDLE = 1800        # ... and while it hasn't
VIEWED_FOR = 3600       # s a page view counts as "has viewers"
COOL_OFF = 3600         # s no game is polled after AWBW answers 429
WAITING_FOR = 7 * 86400  # s a game AWBW has no turns for counts as waiting, when the waiting page can't be read
STATE_TTL = 60          # s a page view may use a cached state
LOOP_EVERY = 60         # s between looks at what's due
DEF_TTL = 60            # s a definition is cached
TIEBREAK = "Ties: head-to-head wins among the tied players, then fewest total days in games won."

# AWBW's Standard tier list (strongest first). A Tn game allows COs of tier n and weaker; T0 never.
# A definition can give its own (co_tiers: {tier: [COs]}); rules.tier_list names which list it is
# ("hf": AWBW's High Funds tiers, which has no default here: the page says it's to come).
_F = "Fl" "ak"
CO_TIERS = {
    "T0": ["Colin", "Grit", "Hachi", "Kanbei", "Sensei", "Sturm"],
    "T1": ["Hawke", "Javier", "Nell", "Sasha", "Von Bolt"],
    "T2": ["Eagle", "Kindle", "Max", "Olaf", "Sami"],
    "T3": ["Andy", "Drake", "Lash", "Rachel"],
    "T4": ["Adder", _F, "Grimm", "Jake", "Jess", "Jugger", "Koal", "Sonja"],
}
MAP_PAGE = "https://awbw.amarriner.com/prevmaps.php?maps_id={mid}"
INVITE_PAGE = "https://awbw.amarriner.com/gameswait.php?games_id={gid}&password={pw}"
GAME_PAGE = "https://awbw.amarriner.com/game.php?games_id={gid}"
WAIT_PAGE = "https://awbw.amarriner.com/gameswait.php?games_id={gid}"


def log(*a):
    print(time.strftime("%H:%M:%S"), "tournament:", *a, flush=True)


class RateLimited(Exception):
    pass


def norm(name):
    return str(name or "").strip().lower()


def players_of(defn, everyone=False):
    """[{name, maybe, tbd, dropped, label, playing}] from the definition's players (strings or objects). A
    player with "playing": false is left out of the schedule (unless everyone): a regenerate, for before
    the first game. "dropped": true keeps the schedule and cancels that player's games."""
    out = []
    for p in defn.get("players") or []:
        p = {"name": p} if isinstance(p, str) else dict(p)
        if p.get("name"):
            e = {"name": str(p["name"]), "maybe": bool(p.get("maybe")), "tbd": bool(p.get("tbd")), "dropped": bool(p.get("dropped")),
                 "playing": p.get("playing", True) is not False,
                 **({"label": str(p["label"])} if p.get("label") else {})}
            if everyone or e["playing"]:
                out.append(e)
    return out


def tiers_of(defn):
    """[{tier, fill, map}]: each player gets at least one game of every tier without "fill"; fill tiers top up."""
    return [{"tier": str(t["tier"]), "fill": bool(t.get("fill")), "map": t.get("map") or {}}
            for t in defn.get("tiers") or [] if t.get("tier")]


def game_key(a, b):
    """One game per pairing: the key is the pair."""
    x, y = sorted([norm(a), norm(b)])
    return f"{x}:{y}"


def rounds(names):
    """The circle method's rounds (each a list of pairs), every pair once; a bye (None) left out."""
    arr = list(names) + ([None] if len(names) % 2 else [])
    m, out = len(arr), []
    for _ in range(m - 1):
        out.append([(arr[i], arr[m - 1 - i]) for i in range(m // 2) if arr[i] is not None and arr[m - 1 - i] is not None])
        arr = [arr[0], arr[-1]] + arr[1:-1]
    return out


def pairings(names, max_games):
    """(rounds used, pairs): one game per pairing, each player in at most max_games games.
    Fewer players than max_games + 2: everyone plays everyone. Else the first rounds of the circle
    method (an even count: exactly max_games games each, every player skipping the same number of opponents)."""
    rs = rounds(names)
    if len(names) <= max_games + 1:
        return rs, [p for r in rs for p in r]
    rs = rs[:max_games]
    return rs, [p for r in rs for p in r]


def assign_tiers(names, rs, tiers, fixed=None):
    """{pair: tier} so every player has each non-fill tier at least once. Rounds map straight to tiers
    when that works (an even number of players: one game a round, so one of each tier); else a search
    that maximizes distinct tiers per player, then uses fill tiers least. fixed {frozenset(pair): tier}
    pins a pairing's tier (a game that already exists). None if it can't be done."""
    fixed = fixed or {}
    ids = [t["tier"] for t in tiers]
    need = [t["tier"] for t in tiers if not t["fill"]]
    fill = {t["tier"] for t in tiers if t["fill"]}
    pairs = [p for r in rs for p in r]
    def ok(assign):
        have = {n: set() for n in names}
        for (a, b), t in assign.items():
            have[a].add(t); have[b].add(t)
        return all(set(need) <= have[n] for n in names)
    if len(rs) <= len(ids):
        by_round = {p: ids[i] for i, r in enumerate(rs) for p in r}
        counts = {n: sum(n in p for p in pairs) for n in names}
        if ok(by_round) and all(counts[n] == len(rs) for n in names) and all(by_round[p] == fixed.get(frozenset(p), by_round[p]) for p in pairs):
            return by_round
    if not ids:
        return None
    left = {n: sum(n in p for p in pairs) for n in names}
    have = {n: {} for n in names}
    best = [None, None]
    cur = {}
    budget = [200_000]
    def score():
        # most distinct tiers per player, then fewest fill games, then games toward the later tiers
        return (sum(len(h) for h in have.values()), -sum(t in fill for t in cur.values()), sum(ids.index(t) for t in cur.values()))
    def dfs(i):
        budget[0] -= 1
        if budget[0] < 0:
            return
        if i == len(pairs):
            sc = score()
            if best[0] is None or sc > best[0]:
                best[0], best[1] = sc, dict(cur)
            return
        a, b = pairs[i]
        if best[0] is not None:   # bound: every remaining game adds at most 2 distinct
            if sum(len(h) for h in have.values()) + 2 * (len(pairs) - i) < best[0][0]:
                return
        left[a] -= 1; left[b] -= 1
        for t in ([fixed[frozenset((a, b))]] if frozenset((a, b)) in fixed else ids):
            cur[(a, b)] = t
            for n in (a, b):
                have[n][t] = have[n].get(t, 0) + 1
            if all(len([x for x in need if x not in have[n]]) <= left[n] for n in (a, b)):
                dfs(i + 1)
            for n in (a, b):
                have[n][t] -= 1
                if not have[n][t]:
                    del have[n][t]
            del cur[(a, b)]
        left[a] += 1; left[b] += 1
    dfs(0)
    return best[1]


def orient(names, pairs):
    """{pair: first player}: each player first in half their games (one off for an odd count),
    by walking Euler circuits (odd-degree players joined to a dummy first)."""
    adj = {n: [] for n in names + [None]}
    edges = []
    for a, b in pairs:
        edges.append((a, b))
    deg = {n: sum(n in p for p in pairs) for n in names}
    for n in names:
        if deg[n] % 2:
            edges.append((n, None))
    for i, (a, b) in enumerate(edges):
        adj[a].append((b, i)); adj[b].append((a, i))
    used, first = set(), {}
    for start in [None] + names:
        stack, path = [start], []
        while stack:
            v = stack[-1]
            while adj[v] and adj[v][-1][1] in used:
                adj[v].pop()
            if adj[v]:
                w, i = adj[v].pop()
                used.add(i)
                if i < len(pairs):
                    first[pairs[i]] = v   # the walk goes v -> w: v moves first
                stack.append(w)
            else:
                path.append(stack.pop())
    return first


def make_schedule(defn):
    """Every game: [{key, tier, fill, map, players: [a, b], first, round}], or [] if the tiers can't be met."""
    ps, tiers = players_of(defn), tiers_of(defn)
    names = [p["name"] for p in ps]
    max_games = int(defn.get("max_games") or len(tiers) or 4)
    rs, pairs = pairings(names, max_games)
    known = {norm(n): n for n in names}
    fixed = {}
    for f in defn.get("fixed") or []:   # [{"players": [a, b], "tier": "T2"}]: a pairing whose tier can't move
        ps = [known.get(norm(p)) for p in f.get("players") or []]
        if len(ps) == 2 and all(ps) and f.get("tier") in {t["tier"] for t in tiers}:
            fixed[frozenset(ps)] = f["tier"]
    tier_of = assign_tiers(names, rs, tiers, fixed)
    if tier_of is None:
        return []
    first = orient(names, pairs)
    by = {t["tier"]: t for t in tiers}
    games = []
    for ri, r in enumerate(rs):
        for a, b in r:
            t = by[tier_of[(a, b)]]
            games.append({"key": game_key(a, b), "tier": t["tier"], "fill": t["fill"], "map": t["map"],
                          "players": [a, b], "first": first[(a, b)], "round": ri + 1})
    order = {t["tier"]: i for i, t in enumerate(tiers)}
    games.sort(key=lambda g: (order[g["tier"]], g["round"]))
    return games


_memo = {}


def schedule(defn):
    k = json.dumps([[x["name"] for x in players_of(defn)], defn.get("tiers"), defn.get("max_games"), defn.get("fixed")], sort_keys=True)
    if k not in _memo:
        _memo[k] = make_schedule(defn)
    return [dict(g) for g in _memo[k]]


def standings(players, games):
    """Rows sorted by wins, then the tiebreak (TIEBREAK). A game counts once it has a winner."""
    rows = {p["name"]: {"name": p["name"], "wins": 0, "losses": 0, "draws": 0, "left": 0, "win_days": 0}
            for p in players}
    beat = {}   # (winner, loser) -> wins
    for g in games:
        a, b = g["players"]
        w = g.get("winner")
        if w in (a, b):
            l = b if w == a else a
            rows[w]["wins"] += 1
            rows[l]["losses"] += 1
            rows[w]["win_days"] += int(g.get("days") or 0)
            beat[(w, l)] = beat.get((w, l), 0) + 1
        elif g.get("status") == "cancelled":
            continue
        elif g.get("status") == "draw":
            rows[a]["draws"] += 1
            rows[b]["draws"] += 1
        else:
            for p in (a, b):
                rows[p]["left"] += 1
    out = []
    by_wins = {}
    for r in rows.values():
        by_wins.setdefault(r["wins"], []).append(r)
    for w in sorted(by_wins, reverse=True):
        group = by_wins[w]
        names = {r["name"] for r in group}
        for r in group:
            r["h2h"] = sum(n for (x, y), n in beat.items() if x == r["name"] and y in names)
        group.sort(key=lambda r: (-r["h2h"], r["win_days"] if r["wins"] else 0, r["losses"], norm(r["name"])))
        out += group
    for i, r in enumerate(out):
        r["rank"] = i + 1
    return out


def turns_listed(rec):
    out = []
    for s in (rec or {}).get("daySelector") or []:
        d, _, p = str(s).partition("_")
        if d.isdigit() and p.isdigit():
            out.append((int(d), int(p)))
    return out


def awbw_players(rec):
    """players_id -> {name, co, order} from a replay-API record's gameState."""
    gs = (rec or {}).get("gameState") or {}
    ps = gs.get("players") or []
    ps = ps.values() if isinstance(ps, dict) else ps
    out = {}
    for p in ps:
        if isinstance(p, dict) and p.get("players_id") is not None:
            out[str(p["players_id"])] = {"name": p.get("users_username"), "co": p.get("co_name"),
                                         "order": int(p.get("players_order") or 0)}
    return out


def waiting_on_page(html, gid):
    """AWBW's gameswait.php?games_id=N: True if it lists game N as waiting to start (its anchor), False if
    the page has its waiting-games table without it (started, or no such game), None if it can't tell."""
    html = html or ""
    if re.search(rf"""name=["']?game_{int(gid)}["'\s>]""", html):
        return True
    if "Games Waiting to Start" in html:
        return False
    return None


class Tournaments:
    def __init__(self, store, fetch=None, key=None, clock=time.time, fetch_page=None):
        """fetch(payload) -> a replay-API record (awaitable), raising RateLimited on a 429; None: no polling.
        fetch_page(url) -> an AWBW page's text (awaitable), for the waiting-games page; None: replay API only."""
        self.store, self.fetch, self.key, self.clock, self.fetch_page = store, fetch, key, clock, fetch_page
        self.defs = {}        # slug -> (read at, definition or None)
        self.states = {}      # slug -> state
        self.state_at = {}    # slug -> when it was read
        self.viewed = {}      # slug -> last page view
        self.cool_until = 0.0
        self.lock = asyncio.Lock()
        self.get_map = None   # async (map id) -> AWBW's map_info, kept in the store (playtest.Playtests.map_info)

    # Storage ---------------------------------------------------------------------------------
    def _read(self, name):
        try:
            t = self.store.read(name)
            return json.loads(t) if t else None
        except Exception as e:
            log(name, "unreadable:", type(e).__name__, e)
            return None

    def definition(self, slug, fresh=False):
        if not SLUG.match(slug or ""):
            return None
        at, d = self.defs.get(slug, (None, None))
        if fresh or at is None or self.clock() - at > DEF_TTL:
            d = self._read(f"tournaments/{slug}.json")
            self.defs[slug] = (self.clock(), d)
        return d

    def state(self, slug, fresh=False):
        """The games' state, read again after STATE_TTL s, or always when fresh (before any change). A read
        that fails raises when fresh (so nothing is written from a guess) and else keeps the cached copy."""
        if fresh or slug not in self.states or self.clock() - self.state_at.get(slug, 0) > STATE_TTL:
            try:
                t = self.store.read(f"tournament-state/{slug}.json")
                st = json.loads(t) if t else {"games": {}}
                st.setdefault("games", {})
            except Exception as e:
                log(slug, "state unreadable:", type(e).__name__, e)
                if fresh or slug not in self.states:
                    raise
                return self.states[slug]
            self.states[slug], self.state_at[slug] = st, self.clock()
        return self.states[slug]

    def save(self, slug):
        self.store.write(f"tournament-state/{slug}.json", json.dumps(self.states[slug], indent=1, sort_keys=True))

    def slugs(self):
        out = []
        for n in self.store.list("tournaments/"):
            m = re.match(r"^tournaments/([a-z0-9-]+)\.json$", n)
            if m and SLUG.match(m.group(1)):
                out.append(m.group(1))
        return out

    # The page's document ---------------------------------------------------------------------
    def doc(self, slug):
        d = self.definition(slug)
        if not d:
            return None
        self.viewed[slug] = self.clock()
        st = self.state(slug)["games"]
        sched, locked = self.games_of(slug, d)
        in_play = {p for g in sched for p in g["players"]}
        everyone = players_of(d, everyone=True)
        known = {p["name"] for p in everyone}
        dropped = {p["name"] for p in everyone if p["dropped"]}
        players = [p for p in everyone if p["name"] in in_play] + [
            {"name": n, "maybe": False, "tbd": False, "playing": True} for n in sorted(in_play - known)]
        games = []
        # Collin, 2026-12-20: the page's invite link carries the game's password (AWBW's own invite link
        # does), so anyone with the unlisted page can join. Only for games that exist on AWBW.
        pw = (self.passwords(slug) or {}) if any((st.get(g["key"]) or {}).get("awbw") for g in sched) else {}
        for g in sched:
            s = st.get(g["key"]) or {}
            g = {**g, "status": "unset", "creator": s.get("creator") or g["first"]}
            mid = (g["map"] or {}).get("id")
            if mid:
                g["map"] = {**g["map"], "url": MAP_PAGE.format(mid=int(mid))}
            if s.get("awbw"):
                gid = int(s["awbw"])
                g.update({"awbw": gid, "awbw_url": GAME_PAGE.format(gid=gid), "replay_url": f"/spectate?awbw={gid}",
                          "status": s.get("status") or "pending", "day": s.get("day"), "days": s.get("days"),
                          "checked": s.get("checked"), "awbw_players": s.get("awbw_players")})
                if pw.get(g["key"]):
                    g["invite_url"] = INVITE_PAGE.format(gid=gid, pw=pw[g["key"]])
                if s.get("tier") and s["tier"] != g["tier"]:   # made on AWBW with another tier's bans
                    g["tier_warning"] = {"created_as": s["tier"]}
            seated = [p["name"] for p in s.get("awbw_players") or [] if p.get("name")]
            if seated:   # AWBW seats players as they join: the first seat is who really moves first
                hit = [p for p in g["players"] if norm(p) == norm(seated[0])]
                if hit:
                    g["actual_first"] = hit[0]
            if s.get("cancelled") or any(p in dropped for p in g["players"]):
                g["status"] = "cancelled"
                g.pop("winner", None)
            elif s.get("winner"):
                g["winner"] = s["winner"]
                g["status"] = "finished"
            elif s.get("status") == "draw":
                g["status"] = "draw"
            games.append(g)
        return {"slug": slug, "name": d.get("name") or slug, "format": d.get("format") or "round-robin",
                "players": players, "out": [p for p in everyone if p["name"] not in in_play], "locked": locked,
                "max_games": int(d.get("max_games") or len(tiers_of(d)) or 4), "tiers": tiers_of(d), "rules": d.get("rules") or {},
                "alternates": [{**m, "url": MAP_PAGE.format(mid=int(m["id"]))} for m in d.get("alternates") or [] if m.get("id")],
                "notes": d.get("notes"), "tier_rules": d.get("tier_rules") or {}, "awbw_prefix": d.get("awbw_prefix") or d.get("name") or slug, "co_tiers": d.get("co_tiers") or (None if (d.get("rules") or {}).get("tier_list") == "hf" else CO_TIERS),
                "tier_list": (d.get("rules") or {}).get("tier_list") or "standard", "games": games,
                "standings": standings(players, games), "tiebreak": TIEBREAK}

    def games_of(self, slug, d):
        """(schedule, locked): the locked schedule once a game has begun, else made from the definition."""
        st = self.state(slug)
        if st.get("locked"):
            return [dict(g) for g in st["locked"]], True
        return schedule(d), False

    # The operator ----------------------------------------------------------------------------
    def authorized(self, header):
        return bool(self.key) and hmac.compare_digest((header or "").encode(), f"Bearer {self.key}".encode())

    def set_game(self, slug, body):
        """(status, doc): sets or clears one game's AWBW id (and optionally its winner, for a forfeit)."""
        d = self.definition(slug)
        if not d:
            return 404, {"error": "no such tournament"}
        if not isinstance(body, dict):
            return 400, {"error": "body must be a JSON object"}
        ps = body.get("players") or []
        if len(ps) != 2:
            return 400, {"error": "players: two names"}
        key = game_key(ps[0], ps[1])
        st = self.state(slug, fresh=True)
        sched, locked = self.games_of(slug, d)
        game = next((g for g in sched if g["key"] == key), None)
        if not game:
            return 404, {"error": "no such game: those two don't meet"}
        cur = st["games"].get(key) or {}
        if "awbw" in body:
            a = body["awbw"]
            if a in (None, "", 0):
                cur = {}
            else:
                m = re.search(r"(\d{4,9})", str(a))
                if not m:
                    return 400, {"error": "awbw: a game id or link"}
                if int(m.group(1)) != cur.get("awbw"):
                    cur = {"awbw": int(m.group(1)), "status": "pending", "set_at": self.clock(), "tier": game["tier"]}
        if "creator" in body:
            c = body["creator"]
            if c in (None, ""):
                cur.pop("creator", None)
            else:
                match = [p for p in game["players"] if norm(p) == norm(c)]
                if not match:
                    return 400, {"error": "creator: one of the game's players"}
                cur["creator"] = match[0]
        if "cancelled" in body:
            if body["cancelled"]:
                cur["cancelled"] = True
            else:
                cur.pop("cancelled", None)
        if "winner" in body:
            w = body["winner"]
            if w in (None, ""):
                cur.pop("winner", None)
                cur.pop("manual", None)
            else:
                match = [p for p in game["players"] if norm(p) == norm(w)]
                if not match:
                    return 400, {"error": "winner: one of the game's players"}
                cur.update({"winner": match[0], "status": "finished", "manual": True})
        if cur:
            st["games"][key] = cur
        else:
            st["games"].pop(key, None)
        begun = any(e.get("awbw") or e.get("winner") for e in st["games"].values())
        if begun and not locked:
            st["locked"] = sched           # a game has begun: the schedule stays as it is
        elif not begun:
            st.pop("locked", None)         # nothing begun any more: follow the definition again
        self.save(slug)
        return 200, {"key": key, "game": cur}

    def reschedule(self, slug, force=False):
        """(status, doc): the schedule made again from the definition, replacing a locked one. Every game's
        state (its AWBW id, result) stays keyed by its pairing, so it follows the pairing to any tier. A begun
        game (an AWBW id or a result) that would vanish or change tier is refused unless force (pin its tier
        with "fixed" instead); forced, a game that moved keeps its id and the page warns of its old tier."""
        d = self.definition(slug, fresh=True)
        if not d:
            return 404, {"error": "no such tournament"}
        new = schedule(d)
        if not new:
            return 409, {"error": "the definition's tiers can't be met"}
        st = self.state(slug, fresh=True)
        old = {g["key"]: g for g in st.get("locked") or []}
        by = {g["key"]: g for g in new}
        problems, moved = [], []
        for k, e in st["games"].items():
            if e.get("awbw") or e.get("winner"):
                was = e.get("tier") or (old.get(k) or {}).get("tier")
                if k not in by:
                    problems.append(f"begun game {k} isn't in the new schedule")
                elif was and was != by[k]["tier"]:
                    problems.append(f"begun game {k} would move from {was} to {by[k]['tier']}")
                    moved.append((k, was))
        if problems and not force:
            return 409, {"error": "; ".join(problems) + ": pin tiers with fixed, or force=1 to keep the AWBW ids anyway"}
        for k, was in moved:
            st["games"][k].setdefault("tier", was)   # the tier the AWBW game was made with: the page warns
        begun = any(e.get("awbw") or e.get("winner") for e in st["games"].values())
        if begun:
            st["locked"] = new
        else:
            st.pop("locked", None)
        self.save(slug)
        return 200, {"games": [{"tier": g["tier"], "players": g["players"]} for g in new], "locked": begun,
                     **({"warnings": problems} if problems else {})}

    def passwords(self, slug):
        """{game key: password} for every game in the schedule, made once and kept (never in the public doc)."""
        d = self.definition(slug)
        if not d:
            return None
        name = f"tournament-secrets/{slug}.json"
        sec = self._read(name) or {"passwords": {}}
        sched, _ = self.games_of(slug, d)
        made = False
        for g in sched:
            if g["key"] not in sec["passwords"]:
                sec["passwords"][g["key"]] = "".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(8))
                made = True
        if made:
            self.store.write(name, json.dumps(sec, indent=1, sort_keys=True))
        keys = {g["key"] for g in sched}
        return {k: v for k, v in sec["passwords"].items() if k in keys}

    # Polling AWBW ----------------------------------------------------------------------------
    def due(self, slug):
        """[(key, entry)] of the games that may be asked about now."""
        now = self.clock()
        gap = POLL_VIEWED if now - self.viewed.get(slug, -1e18) < VIEWED_FOR else POLL_IDLE
        out = []
        for k, s in self.state(slug)["games"].items():
            if s.get("awbw") and s.get("status") not in ("finished", "draw") and not s.get("winner") and not s.get("cancelled"):
                if now - float(s.get("checked") or 0) >= gap:
                    out.append((k, s))
        return out

    async def poll_once(self):
        """One look at every tournament: each due game gets one request. Returns requests made."""
        if not self.fetch or self.clock() < self.cool_until:
            return 0
        n = 0
        loop = asyncio.get_running_loop()
        for slug in await loop.run_in_executor(None, self.slugs):
            d = self.definition(slug)
            if not d:
                continue
            players = [p["name"] for p in players_of(d, everyone=True)]
            polled, stop = [], False
            for key, s in await loop.run_in_executor(None, self.due, slug):
                was = json.loads(json.dumps(s))
                s = json.loads(json.dumps(s))   # polled on a copy; only what changed is written back
                n += 1
                try:
                    await self.poll_game(s, players)
                except RateLimited:
                    self.cool_until = self.clock() + COOL_OFF
                    log("AWBW answered 429: polling stops for", COOL_OFF, "s")
                    s["checked"] = self.clock()
                    stop = True
                except Exception as e:
                    s["checked"] = self.clock()
                    log(slug, key, f"poll failed: {type(e).__name__} {str(e)[:200]}")
                polled.append((key, was, s))
                if stop:
                    break
            if polled:
                async with self.lock:
                    await loop.run_in_executor(None, self._merge, slug, polled)
            if stop:
                return n
        return n

    def _merge(self, slug, polled):
        """Writes the polls' changes into the stored state as it is now: a game whose id changed meanwhile is left alone."""
        st = self.state(slug, fresh=True)
        for key, was, s in polled:
            cur = st["games"].get(key)
            if cur and cur.get("awbw") == s.get("awbw"):
                cur.update({k: v for k, v in s.items() if was.get(k) != v})
        self.save(slug)

    async def poll_game(self, s, players):
        """One request: while there are no turns, AWBW's waiting page for the game (if fetch_page) until it no
        longer lists the game; then turn 0 (the turns listed, the players) or, once more than one turn is
        listed, the last turn."""
        gid = int(s["awbw"])
        s["checked"] = self.clock()
        listed = [tuple(x) for x in s.get("listed") or []]
        if self.fetch_page and (s.get("next") or ("first" if listed else "wait")) == "wait":
            s["waiting"] = waiting_on_page(await self.fetch_page(WAIT_PAGE.format(gid=gid)), gid)
            if s["waiting"]:
                s["status"], s["next"] = "not_started", "wait"   # listed as waiting, whoever has left it
            else:
                s["next"] = "first"   # started (or no such game): the replay API tells which
            return
        if s.get("next") == "last" and len(listed) > 1:
            n = len(listed) - 1
            rec = await self.fetch({"gameId": gid, "turn": n, "turnDay": listed[n][0], "turnPId": listed[n][1], "initial": False})
            s["next"] = "first"
            self._over(s, relay.game_over(rec) if isinstance(rec, dict) else None, players)
            return
        rec = await self.fetch({"gameId": gid, "turn": 0, "turnDay": 1, "turnPId": None, "initial": True})
        if not isinstance(rec, dict) or not isinstance(rec.get("gameState"), dict):
            # No replay: the same answer for a game waiting for players and for an id that doesn't exist. Not found
            # only if the waiting page didn't list it either; without that page, a week after the id was set.
            if s.get("waiting") is False:
                s["status"] = "not_found"
            elif s.get("waiting") is None and self.clock() - float(s.get("set_at") or self.clock()) >= WAITING_FOR:
                s["status"] = "not_found"
            else:
                s["status"] = "not_started"
            s["next"] = "wait"
            return
        listed = turns_listed(rec)
        ap = awbw_players(rec)
        if ap:
            s["pids"] = {pid: p["name"] for pid, p in ap.items()}
            s["awbw_players"] = [{"name": p["name"], "co": p["co"]} for p in sorted(ap.values(), key=lambda p: p["order"])]
        if not listed and not rec.get("actions"):
            s["status"] = "not_started"
            return
        s["listed"] = listed
        s["day"] = listed[-1][0] if listed else 1
        s["status"] = "in_progress"
        if len(listed) <= 1:
            self._over(s, relay.game_over(rec), players)
        else:
            s["next"] = "last"

    def _over(self, s, over, players):
        if not over:
            return
        names = s.get("pids") or {}
        winners = [names.get(str(w), str(w)) for w in over.get("winners") or []]
        s["days"] = over.get("day") or s.get("day")
        hit = [p for p in players for w in winners if norm(p) == norm(w)]
        if len(winners) == 1 and hit:
            s["winner"], s["status"] = hit[0], "finished"
        elif winners:
            s["status"], s["awbw_winner"] = "finished_unknown", winners   # a winner who isn't in this pairing
        else:
            s["status"] = "draw"

    async def run(self):
        while True:
            try:
                await self.poll_once()
            except Exception as e:
                log("poll:", type(e).__name__, e)
            await asyncio.sleep(LOOP_EVERY)


def routes(app, t):
    from aiohttp import web

    def _json(doc, status=200, cache="no-store"):
        return web.json_response(doc, status=status, headers={"Cache-Control": cache})

    async def get(r):
        slug = r.match_info["slug"]
        d = await asyncio.get_running_loop().run_in_executor(None, t.doc, slug)
        if not d:
            return _json({"error": "no such tournament"}, 404)
        return _json(d, cache="no-cache")

    async def set_game(r):
        if not t.key:
            raise web.HTTPNotFound()
        if not t.authorized(r.headers.get("Authorization")):
            return _json({"error": "key"}, 401)
        try:
            body = await r.json()
        except Exception:
            body = None
        async with t.lock:
            status, doc = await asyncio.get_running_loop().run_in_executor(None, t.set_game, r.match_info["slug"], body)
        return _json(doc, status)

    async def secrets_json(r):
        if not t.key:
            raise web.HTTPNotFound()
        if not t.authorized(r.headers.get("Authorization")):
            return _json({"error": "key"}, 401)
        async with t.lock:
            pw = await asyncio.get_running_loop().run_in_executor(None, t.passwords, r.match_info["slug"])
        if pw is None:
            return _json({"error": "no such tournament"}, 404)
        return _json({"passwords": pw})

    async def reschedule(r):
        if not t.key:
            raise web.HTTPNotFound()
        if not t.authorized(r.headers.get("Authorization")):
            return _json({"error": "key"}, 401)
        async with t.lock:
            status, doc = await asyncio.get_running_loop().run_in_executor(None, t.reschedule, r.match_info["slug"], r.query.get("force") in ("1", "true"))
        return _json(doc, status)

    async def map_json(r):
        """A tournament map's terrain for the game dialog's picture: AWBW's terrain ids as rows (AWBW's map
        text), fetched from AWBW once a map and kept. Only maps the tournament names."""
        slug, mid = r.match_info["slug"], r.match_info["mid"]
        d = await asyncio.get_running_loop().run_in_executor(None, t.definition, slug)
        if not d or not mid.isdigit() or not t.get_map:
            raise web.HTTPNotFound()
        ids = {str((x.get("map") or {}).get("id")) for x in d.get("tiers") or []} | {str(a.get("id")) for a in d.get("alternates") or []}
        if mid not in ids:
            raise web.HTTPNotFound()
        try:
            m = await t.get_map(int(mid))
        except Exception:
            return _json({"error": "map not available"}, 502)
        cols = m.get("Terrain Map") or []   # [x][y]
        rows = [[cols[x][y] for x in range(len(cols))] for y in range(len(cols[0]) if cols else 0)]
        units = [{"kind_id": u.get("Unit ID"), "x": u.get("Unit X"), "y": u.get("Unit Y"), "country": u.get("Country Code")}
                 for u in m.get("Predeployed Units") or [] if isinstance(u, dict)]
        return _json({"id": int(mid), "name": m.get("Name"), "rows": rows, "units": units}, cache="public, max-age=86400")

    async def auth_check(r):
        if not t.key:
            raise web.HTTPNotFound()
        return _json({"ok": t.authorized(r.headers.get("Authorization"))}, 200 if t.authorized(r.headers.get("Authorization")) else 401)

    app.router.add_get("/tournament/{slug}.json", get)
    app.router.add_post("/tournament/{slug}/game", set_game)
    app.router.add_get("/tournament/{slug}/secrets.json", secrets_json)
    app.router.add_post("/tournament/{slug}/reschedule", reschedule)
    app.router.add_get("/tournament/{slug}/map/{mid}.json", map_json)
    app.router.add_get("/tournament/key-check", auth_check)
    async def options(r):
        return web.Response(status=204)

    app.router.add_route("OPTIONS", "/tournament/{slug}/game", options)
    app.router.add_route("OPTIONS", "/tournament/key-check", options)
