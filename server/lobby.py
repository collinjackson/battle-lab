"""AWBW games being played now, for the Spectate page's "Live now" list (GET /live-suggestions.json).

The list comes from AWBW's own current-games pages, standard and high funds, first page only:
  https://awbw.amarriner.com/gamescurrent_all.php?start=1&tag=W&type=std   (and type=hf)
Both are fetched together as one refresh, and only when someone is looking:

- On demand: a request for the list when it's more than REFRESH_AFTER (3 min) old refreshes it,
  at most once per REFRESH_AFTER for everyone (never per viewer). Nobody asking, no fetches. The
  Spectate page asks every 90 s while it's open, so that is the only "background" refresh.
- When a listed game ends: the live follower (server/live_games.py) or the replay lookup sees it
  over and calls ended(gid); the list is refreshed DEBOUNCE s later (two games ending together make
  one refresh), at most once per END_GAP.
- Errors and 429s back off: BACKOFF doubling from 3 min to 30 min, during which nothing is fetched.

Worst case: one refresh per END_GAP (2 min) = 30 refreshes = 60 AWBW requests an hour; usually
one refresh per 3 min while someone has the page open (40 an hour), and none otherwise.

Fog games are never listed (they can't be followed live); no result is ever shown.
"""
import asyncio, html, re, time

URLS = {"std": "https://awbw.amarriner.com/gamescurrent_all.php?start=1&tag=W&type=std",
        "hf": "https://awbw.amarriner.com/gamescurrent_all.php?start=1&tag=W&type=hf"}
LABEL = {"std": "Standard", "hf": "High funds"}
REFRESH_AFTER = 180.0
END_GAP = 120.0
DEBOUNCE = 5.0
BACKOFF = (180.0, 1800.0)
PAUSE = 2.0          # s between the two pages of one refresh
# A word Battle Lab never shows. One CO has it for a name: a "co" field that is exactly that name
# is the CO and is shown; any longer value, and the word in any other field, is not.
BARRED = re.compile(r"\bfl" r"ak", re.I)
CO_OK = "Fl" "ak"
CO_NAMES = {"vonbolt": "Von Bolt"}


def log(*a):
    print(time.strftime("%H:%M:%S"), "lobby:", *a, flush=True)


def _text(s):
    return html.unescape(re.sub(r"<[^>]+>", "", s or "")).strip()


def _co(slug):
    name = CO_NAMES.get(slug) or slug.capitalize()
    return None if BARRED.search(name) and name != CO_OK else name


def parse(page, kind="std"):
    """The games on one current-games page: [{game, kind, title, league, map, map_id, day, fog,
    follows, players: [{name, co, country, team, to_move}]}], in the page's order. A fog game is
    returned with fog True (the caller leaves it out)."""
    out = []
    blocks = re.split(r'<a class="anchor" name="game_(\d+)"></a>', page or "")
    for i in range(1, len(blocks) - 1, 2):
        gid, b = int(blocks[i]), blocks[i + 1]
        title = re.search(r"games_id=\d+>.*?<span><b>(.*?)</b></span>", b, re.S)
        day = re.search(r"<b>Day (\d+)</b>", b)
        league = re.search(r"<span class=small_text_blue>\s*<b>(.*?)</b>", b, re.S)
        fog = re.search(r"<b>Fog</b></td></tr>.*?<span[^>]*>\s*(On|Off)\s*</span>", b, re.S)
        mp = re.search(r"prevmaps\.php\?maps_id=(\d+)>.*?<br>(.*?)</span>", b, re.S)
        follows = re.search(r"class=n_follows[^>]*>(\d+)<", b)
        players = []
        for row in re.split(r'<div id="do-game-player-row"', b)[1:]:
            cos = [c for c in (_co(x) for x in re.findall(r"co-portraits/\w+/([a-z]+)\.png", row)) if c is not None]
            name = re.search(r'class="do-game-username"[^>]*>(.*?)</div>', row, re.S)
            if not name:
                continue
            country = re.search(r"terrain/\w+/([a-z]{2})logo\.gif", row)
            players.append({"name": _text(name.group(1)), "co": " / ".join(cos) or None,
                            "country": country.group(1) if country else None,
                            "to_move": "<b>" in name.group(1)})
        for k, p in enumerate(players):
            p["team"] = str(k)
        out.append({"game": gid, "kind": kind, "title": _text(title.group(1)) if title else None,
                    "league": _text(league.group(1)).title() if league else None,
                    "map": _text(mp.group(2)) if mp else None, "map_id": int(mp.group(1)) if mp else None,
                    "day": int(day.group(1)) if day else None, "fog": bool(fog and fog.group(1) == "On"),
                    "follows": int(follows.group(1)) if follows else 0, "players": players})
    return out


def pick(games, limit=8, skip=()):
    """The ones worth suggesting: no fog, not `skip` (the stream game), most followed first, then
    the furthest along; standard and high funds interleaved so both show."""
    ok = [g for g in games if not g["fog"] and len(g["players"]) >= 2 and str(g["game"]) not in {str(s) for s in skip}]
    ok.sort(key=lambda g: (-g["follows"], -(g["day"] or 0)))
    by = {k: [g for g in ok if g["kind"] == k] for k in LABEL}
    mixed = []
    while any(by.values()) and len(mixed) < limit:
        for k in LABEL:
            if by[k] and len(mixed) < limit:
                mixed.append(by[k].pop(0))
    return mixed


def card(g):
    return {"kind": "awbw", "type": LABEL.get(g["kind"], g["kind"]), "game": g["game"], "href": f"/spectate?awbw={g['game']}",
            "players": [{k: p[k] for k in ("name", "co", "team")} for p in g["players"]],
            "map": g["map"], "day": g["day"], "league": g["league"], "follows": g["follows"]}


class Lobby:
    def __init__(self, fetch=None, clock=time.time):
        self._fetch = fetch          # async (url) -> text; set by the app (its HTTP session)
        self.clock = clock
        self.games = []              # parsed games from the last good refresh
        self.at = 0.0                # when that was
        self.tried = 0.0             # the last refresh attempt
        self.blocked_until = 0.0     # backing off after an error
        self.backoff = BACKOFF[0]
        self.lock = asyncio.Lock()
        self.soon = None             # the debounced refresh after a game ended
        self.requests = 0            # AWBW requests made (for the log and tests)

    def listed(self, gid):
        return any(str(g["game"]) == str(gid) for g in self.games)

    async def refresh(self, why):
        async with self.lock:
            now = self.clock()
            if now < self.blocked_until:
                return
            self.tried = now
            got = []
            try:
                for n, (k, url) in enumerate(URLS.items()):
                    if n:
                        await asyncio.sleep(PAUSE)
                    self.requests += 1
                    got += parse(await self._fetch(url), k)
            except Exception as e:
                self.blocked_until = self.clock() + self.backoff
                log(f"refresh failed ({type(e).__name__}: {str(e)[:120]}); nothing fetched for {self.backoff:.0f} s")
                self.backoff = min(BACKOFF[1], self.backoff * 2)
                return
            self.games, self.at, self.backoff = got, self.clock(), BACKOFF[0]
            log(f"{len(got)} games ({why})")

    async def current(self):
        """The games, refreshed first if they're stale and nobody refreshed in the last REFRESH_AFTER."""
        now = self.clock()
        if self._fetch and now - self.at > REFRESH_AFTER and now - self.tried > REFRESH_AFTER and now >= self.blocked_until:
            await self.refresh("asked")
        return self.games

    def ended(self, gid):
        """A game is over: if it's listed, refresh soon (once for a burst, at most once per END_GAP)."""
        if not self._fetch or not self.listed(gid) or (self.soon and not self.soon.done()):
            return
        wait = max(DEBOUNCE, END_GAP - (self.clock() - self.tried))

        async def later():
            await asyncio.sleep(wait)
            await self.refresh(f"game {gid} ended")
        self.soon = asyncio.ensure_future(later())
