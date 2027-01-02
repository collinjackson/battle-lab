"""battle-lab's web service: the page, the board socket, and the season.

  GET  /              the page (web/index.html)
  GET  /libaw/...     libaw's replay viewer and data tables (vendored at build time)
  GET  /board.json    the stream game's last finished turn as a libaw storyboard (a fog game's as an AWBW
                      spectator sees it, "fogged": true, server/fog_view.py; {"fog": true} if that can't be made;
                      {"none": true} before the first board), plus "age": seconds since it was made
  GET  /season.json   the bots' season leaderboard
  GET  /commentary.json  the stream game's live commentary so far ({"game", "cards": [...]}, newest
                      last; a card: {turn, day, pid, name, co, country, lines: {step: text},
                      speakers: {step: CO}, final, headline once final})
  GET  /exhibition.json  the exhibition game's board ({"none": true} without one): an external
                      game feed (EXHIBITION_FEED), e.g. bot vs bot games played off AWBW
  GET  /exhibition-chat.json  that game's team chat so far ({"game", "lines": [...]})
  GET  /exhibition-council.json  a free-for-all's law book: its bots' laws, votes, groups and documents (server/council.py)
  GET  /exhibition-reels.json  that game's turn reels' cards so far ({"game", "cards": [...]}, newest last)
  GET  /exhibition-reel.json?turn=N  one turn's reel: its storyboard with the picked moments and captions
  GET  /exhibition-leaderboard.json  the exhibition bots' leaderboard
  GET  /arena-season/SEASON/NAME     a rated arena season's public files: results.json, standings.json,
                      games/GID.json (replays), transcripts/GID-SEAT.json and GID.jwks.json,
                      records/GID.json (referee records, for libaw-arena's `arena rerun`)
  GET  /exhibition-game.json  the exhibition game so far as a libaw game storyboard ({"format":
                      "libaw-game", "turns": [each turn's last board], "meta": {game, map, players,
                      day, over}}), gzipped: the replay page's ?arena=live, which then follows /ws
  GET  /predict        win-chance models (web/predict.html; server/predict.py, unlisted): who predicts AWBW games best;
                       /predict/api/... (results, Twitch-signed-in uploads), /predict/work/... (the scoring job)
  GET  /maps/playtest  map playtests (web/map-playtest.html; server/playtest.py): bots play a set on an AWBW
                      map; /playtest/api/... (public results, Twitch-signed-in requests), /playtest/work/... (workers,
                      EXHIBITION_TOKEN), /auth/twitch/... (sign-in, server/twitch_session.py)
  GET  /arena         the Arena page (web/exhibition.html): bot games played off AWBW; /exhibition redirects here
  GET  /plan          Plan this turn (web/plan.html): a turn of an AWBW game from the Spectate page, in libaw's planner
  GET  /campaign      the Campaign page (web/campaign.html): libaw's practice page, the engine in the page
                      (/practice, and /custom?practice=1, redirect here with the query kept)
  POST /recaps/backfill  lists a finished Arena game the recaps missed, from its kept turns (EXHIBITION_TOKEN)
  POST /exhibition/ingest  an external game feed pushed to the relay (EXHIBITION_TOKEN): the same
                      events as EXHIBITION_FEED's, one JSON object per line, with
                      "Authorization: Bearer <EXHIBITION_TOKEN>". For a feed source with no public
                      address (it pushes; the relay never connects to it)
  GET  /ws            websocket: {"type": "board"|"season"|"exhibition", ...} on connect and on every change
  GET  /map-credit.json?id=N | ?name=X  a map's name, author and AWBW page (server/map_credit.py), {} if not AWBW's
  GET  /live-suggestions.json  games being played now for the Spectate page to suggest ({"games": [card]}):
                      the stream game, AWBW's current standard and high-funds games (fetched only on demand,
                      at most every 2-3 min; server/lobby.py), and the Arena game (server/suggest.py)
  GET  /recaps.json   finished games' recap Shorts, newest first ({"recaps": [{id, kind battleground|arena,
                      game, players, map, days, result, link, finished, url, poster, duration, plays}],
                      "pending": [...]}; ?kind= to filter); server/recaps.py
  GET  /replay.json?id=battleground-GAME  a Battleground game's whole-game replay (libaw game
                      storyboard, from the relay's own turns; server/replays.py), for /replay
  GET  /awbw-replay/GAME.json  any finished AWBW game's replay (server/awbw_games.py)
  GET  /awbw-live/GAME  websocket: an AWBW game still being played, followed live while someone
                      watches (server/live_games.py; never a fog game)
  GET  /replay?id=RECAP_ID  the replay page: a recap's game, every turn, scrubbable
  POST /recap-play.json?id=ID  one play of a Short (no cookies; repeats from an address within an hour don't count)
  POST /stream-mode   the stream page says what it shows ({"mode": "battleground", "game", "market", "delay"}), sent
                      every 30 s while it shows Battleground; GET /stream-mode.json reads it back ({"mode":
                      "arena"} once no beacon came for 90 s). The model desk posts Battleground bets in the
                      stream's chat only then. Anyone can send one: it gates a chat line, nothing more. A Battleground
                      fog game is refused (409) and never reads as "battleground"
  GET  /board.json?delay=S, /bg-state.json?delay=S  the board, and Battleground's state, as they were S s
                      ago (up to 600): the stream's Battleground view runs behind, like Battleground's own stream.
                      A fog game's state has its board figures cut to what a spectator sees (fog_view.bg_state)
  GET  /stream-config.json  {"battleground": whether the stream may show Battleground, "game", "skip": whether
                      that game has a player the stream never features}: from stream-config.json in STORE
                      ({"battleground": true, "skip": ["AWBW username", ...]}; off when absent), reread each minute
                      "notable"/"why": a featured player is in the game ("notable" list, default rip_ and
                      JuggerMaster_BOT, or "min_rating": anyone rated that or more), or its betting is busy
                      (8+ bets or 3,000+ gold from people in 10 min, or a 25-point swing);
                      "share"/"room": Battleground's share of the last 24 h, and whether a full segment still fits under 10%
  GET  /tournament-stream.json  the stream's tournament mode (stream-config.json {"tournament": slug}): that
                      tournament's live games, boards and odds, and the one to show (server/tournament_stream.py)
  POST /stream-picks  a desk seat (its Arena key) posts its pick on a Battleground game ({game, side, price, reason}),
                      shown on the stream's segment with no market; GET /stream-picks.json?game=N lists them
  POST /trade-notes   a Battleground bettor's short reason for a bet ({market, outcome, note}, with the Arena key of
                      the account of the same name); GET /trade-notes.json?market=N. The desk adds it to that bet's chat line
  GET  /health

Env: PORT (8080), AWBW_REPLAY_BIN (awbw-replay), SEASON (season-1), SEASON_START (14508),
STORE (a local dir, default ./var; or gs://bucket/prefix), LIBAW_WEB (vendored libaw dir),
EXHIBITION_ONLY=1 (follow that feed only: no Battleground, no AWBW), EXHIBITION_FEED (an external game feed: Server-Sent Events, each event {"type": "board", "board":
<libaw storyboard of the turn so far>}; the relay follows it and rebroadcasts it as "exhibition"),
EXHIBITION_TOKEN (a secret: turns on POST /exhibition/ingest, the push form of the same feed).
SEARCH_AI_URL and SEARCH_AI_TOKEN (a secret): POST /practice/bot/search-ai, the practice page's Black Hole
(server/hosted_bot.py); GET /practice/bot/stats counts its requests and latency. POST /practice/count:
the Campaign page's anonymous daily play counts (server/campaign_stats.py), kept in STORE.
POST /analytics/visit: every page's anonymous visit beacon (web/visit.js, server/analytics.py; no cookies,
no raw addresses kept). GET /analytics/summary (Authorization: Bearer ANALYTICS_KEY, a secret; 404 without
it): weekly and daily visitors, pages, refs, referrers, stream renders and the Twitch channel's viewers
(polled with TWITCH_CLIENT_ID/SECRET); /stats/traffic its unlisted page.
POST /campaign/run and GET /campaign/board.json: the campaign's verified day-count leaderboard
(server/campaign_board.py; a run is replayed by libaw, `awbw-replay --verify-run`); /campaign/leaderboard its page.
TURN_CARDS (the turn-card service's POST URL) and TURN_CARD_TOKEN (its bearer token): live
commentary on the stream game; boards then go out BOARD_DELAY (15) s late, so each line is ready
before the board reaches its move. Never for a fog game.
Run one instance only: it is the one poller AWBW sees.
"""
import asyncio, collections, hmac, json, os, re, signal, subprocess, sys, tempfile, time
from pathlib import Path

from aiohttp import ClientSession, ClientTimeout, WSMsgType, web

sys.path.insert(0, str(Path(__file__).resolve().parent))
import relay  # noqa: E402
import recaps  # noqa: E402
import replays  # noqa: E402
import previews  # noqa: E402
import awbw_games  # noqa: E402
import map_credit  # noqa: E402
import market  # noqa: E402
import live_games  # noqa: E402
import suggest  # noqa: E402
import lobby  # noqa: E402
import hosted_bot  # noqa: E402
import campaign_stats  # noqa: E402
import track_votes  # noqa: E402
import analytics  # noqa: E402
import campaign_board  # noqa: E402
import fog_view  # noqa: E402
import playtest  # noqa: E402
import predict  # noqa: E402
import twitch_session  # noqa: E402
import tournament  # noqa: E402
import tournament_feed  # noqa: E402
import tournament_stream  # noqa: E402
import lease  # noqa: E402
import playtest_bots  # noqa: E402
import arena_schedule  # noqa: E402
import idle_playtests  # noqa: E402
import ladder  # noqa: E402
import league  # noqa: E402
import league_live  # noqa: E402
import practice  # noqa: E402
import profiles  # noqa: E402
import proof_games  # noqa: E402
import proof_signup  # noqa: E402
import proofs  # noqa: E402
import signup  # noqa: E402
import submitted_bots  # noqa: E402
import council  # noqa: E402
import diplomacy  # noqa: E402
import featured  # noqa: E402
import chat_plays  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
LIBAW_WEB = Path(os.environ.get("LIBAW_WEB", ROOT / "vendor/libaw"))
BIN = os.environ.get("AWBW_REPLAY_BIN", "awbw-replay")
# GAME=<AWBW game id>: follow that game instead of Battleground's stream game (running your own
# copy). Battleground's feed, the market and the season are then left out.
OWN_GAME = int(os.environ["GAME"]) if os.environ.get("GAME", "").strip().isdigit() else None
EXHIBITION_FEED = os.environ.get("EXHIBITION_FEED", "").strip() or None
EXHIBITION_TOKEN = os.environ.get("EXHIBITION_TOKEN", "").strip() or None
REELS_KEPT = 30                  # turn reels kept for the exhibition game
TURN_CARDS = os.environ.get("TURN_CARDS", "").strip() or None
TURN_CARD_TOKEN = os.environ.get("TURN_CARD_TOKEN", "").strip() or None
CAST_ON = bool(TURN_CARDS and TURN_CARD_TOKEN)
# Boards go out this late (s) with commentary on: a chunk of a turn is captioned GATHER s after its
# first move arrives, and the call takes a few seconds more.
BOARD_DELAY = float(os.environ.get("BOARD_DELAY", "15")) if CAST_ON else 0.0
GATHER = 4.0
# A word the commentary never shows in a line, a speaker or a headline. One CO has it for a name:
# a card's "co" that is exactly that name is the CO and is kept.
BARRED = r"\bfl" r"ak"
CO_OK = "Fl" "ak"
CAST_KEPT = 30                   # turns of commentary kept for the stream game
INGEST_MAX = 16 * 1024 * 1024   # one push (a batch of boards; a big map's storyboard is a few hundred KB)


def exhibition_mark(doc):
    """What changes when the Arena's board moves."""
    return doc.get("game"), doc.get("turn"), len(doc.get("steps") or []), bool(doc.get("over")), bool(doc.get("prematch"))


def exhibition_on():
    """Whether an external game feed can reach the relay (pulled from EXHIBITION_FEED or pushed)."""
    return bool(EXHIBITION_FEED or EXHIBITION_TOKEN)


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


class LocalStore:
    def __init__(self, d):
        self.d = Path(d); self.d.mkdir(parents=True, exist_ok=True)

    def read(self, name):
        p = self.d / name
        return p.read_text() if p.exists() else None

    def write(self, name, text):
        p = self.d / name; p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp"); tmp.write_text(text); tmp.replace(p)

    def read_bytes(self, name):
        p = self.d / name
        return p.read_bytes() if p.exists() else None

    def write_bytes(self, name, data):
        p = self.d / name; p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp"); tmp.write_bytes(data); tmp.replace(p)

    def delete(self, name):
        (self.d / name).unlink(missing_ok=True)

    # Compare-and-swap for the lease (server/lease.py): the file's mtime stands in for a generation,
    # and a lock file makes the check and the replace one step across processes.
    def read_gen(self, name):
        p = self.d / name
        try:
            st = p.stat()
            return p.read_text(), st.st_mtime_ns
        except FileNotFoundError:
            return None, 0

    def write_if(self, name, text, gen):
        import fcntl
        p = self.d / name; p.parent.mkdir(parents=True, exist_ok=True)
        with open(p.with_name(p.name + ".lock"), "w") as lk:
            fcntl.flock(lk, fcntl.LOCK_EX)
            cur = p.stat().st_mtime_ns if p.exists() else 0
            if cur != gen:
                return False
            tmp = p.with_name(p.name + ".tmp"); tmp.write_text(text)
            os.utime(tmp, ns=(time.time_ns(), max(time.time_ns(), cur + 1)))
            tmp.replace(p)
            return True

    def list(self, prefix):
        base = self.d / prefix
        return sorted(f"{prefix}{f.name}" for f in base.glob("*.json")) if base.is_dir() else []


def in_loop():
    try:
        return bool(asyncio.get_running_loop())
    except RuntimeError:
        return False


class GcsStore:
    def __init__(self, url):
        from google.cloud import storage
        from google.api_core.exceptions import NotFound, PreconditionFailed, TooManyRequests
        self.NotFound, self.PreconditionFailed, self.TooManyRequests = NotFound, PreconditionFailed, TooManyRequests
        bucket, _, prefix = url[5:].partition("/")
        self.b, self.prefix = storage.Client().bucket(bucket), prefix.strip("/")

    def _blob(self, name):
        return self.b.blob(f"{self.prefix}/{name}" if self.prefix else name)

    # One request per read: a missing object answers 404 (NotFound), with no exists() round trip first.
    def read(self, name):
        try:
            return self._blob(name).download_as_text()
        except self.NotFound:
            return None

    def _put(self, name, data, kind):
        """Written whole. One object takes about one write a second: past that Google refuses it, and it is tried again
        after a pause, unless this is the event loop, which nobody may hold up."""
        for pause in (0.5, 1, 2, 4, 0):
            try:
                return self._blob(name).upload_from_string(data, content_type=kind)
            except self.TooManyRequests:
                if not pause or in_loop():
                    raise
                time.sleep(pause)

    def write(self, name, text):
        self._put(name, text, "application/json")

    def read_bytes(self, name):
        try:
            return self._blob(name).download_as_bytes()
        except self.NotFound:
            return None

    def write_bytes(self, name, data):
        # Opaque bytes (no Content-Encoding), so a download gets them as stored.
        self._put(name, data, "application/octet-stream")

    def delete(self, name):
        bl = self._blob(name)
        if bl.exists():
            bl.delete()

    # Compare-and-swap for the lease (server/lease.py), on GCS object generations (0: must not exist).
    def read_gen(self, name):
        bl = self.b.get_blob(self._blob(name).name)
        if bl is None:
            return None, 0
        try:
            return bl.download_as_text(if_generation_match=bl.generation), bl.generation
        except (self.NotFound, self.PreconditionFailed):
            return self.read_gen(name)   # replaced between the two requests: read it again

    def write_if(self, name, text, gen):
        try:
            self._blob(name).upload_from_string(text, content_type="application/json", if_generation_match=gen)
            return True
        except self.PreconditionFailed:
            return False

    def list(self, prefix):
        full = f"{self.prefix}/{prefix}" if self.prefix else prefix
        cut = len(self.prefix) + 1 if self.prefix else 0
        return sorted(b.name[cut:] for b in self.b.list_blobs(prefix=full))


def make_store(url):
    return GcsStore(url) if url.startswith("gs://") else LocalStore(url)


def fogged(sb):
    """A fog game's board as an AWBW spectator sees it (server/fog_view.py), or {"game", "fog": true}
    (no board at all) if it can't be made safely. The only board of a fog game that leaves the relay."""
    try:
        return fog_view.spectator_board(sb, fog_view.terrain_table())
    except Exception as e:
        log("fog: no spectator board, showing none:", type(e).__name__, e)
        return {"game": sb.get("game"), "turn": sb.get("turn"), "fog": True}


def storyboard(turn):
    """libaw's storyboard of one AWBW replay turn (awbw-replay --storyboard)."""
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(turn, f); path = f.name
    try:
        r = subprocess.run([BIN, "--storyboard", path], capture_output=True, text=True, timeout=120)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip()[-300:])
        return json.loads(r.stdout)
    finally:
        os.unlink(path)


class Cast:
    """Live commentary on the stream game: each turn captioned in chunks as it's played, by the
    turn-card service (TURN_CARDS). A chunk goes GATHER s after its first new move, with the turn
    so far, what was already said and the game's last few headlines; its lines (keyed by step) go
    to viewers at once, ahead of the board (BOARD_DELAY), and the page shows each as the board
    reaches it. A turn's end (the next turn's first board, or the game's end) sends a last chunk
    for its headline. Never a fog game (the relay never has its board). Kept in the store
    (commentary.json), so a restart neither loses nor repeats a line."""

    def __init__(self, hub, post=None):
        self.hub, self.http, self.post = hub, None, post or self._post
        self.game, self.cards, self.work = None, {}, {}
        try:
            saved = json.loads(hub.store.read("commentary.json") or "null")
            if saved and saved.get("cards"):
                self.game = saved.get("game")
                self.cards = {int(c["turn"]): c for c in saved["cards"]}
                for t, c in self.cards.items():
                    self.work[t] = {"doc": None, "upto": c.get("upto", 0), "task": None, "end": c.get("final", False)}
        except Exception as e:
            log("commentary: saved one unreadable:", e)

    def doc(self):
        return {"game": self.game, "cards": [self._public(self.cards[t]) for t in sorted(self.cards)]}

    @staticmethod
    def _public(c):
        ok = {k: v for k, v in (c.get("lines") or {}).items()
              if not re.search(BARRED, v, re.I) and not re.search(BARRED, (c.get("speakers") or {}).get(k, ""), re.I)}
        co = None if re.search(BARRED, str(c.get("co") or ""), re.I) and c.get("co") != CO_OK else c.get("co")
        gone = set((c.get("lines") or {}).values()) - set(ok.values())
        head = None if c.get("headline") in gone or re.search(BARRED, str(c.get("headline") or ""), re.I) else c.get("headline")
        return {**{k: v for k, v in c.items() if k != "upto"}, "lines": ok, "co": co, "headline": head,
                "speakers": {k: v for k, v in (c.get("speakers") or {}).items() if k in ok}}

    def feed(self, doc):
        """A new board (real time): caption what's new, end the turns before it."""
        if not CAST_ON or doc.get("none") or doc.get("fog") or (doc.get("start") or {}).get("fog") or not isinstance(doc.get("turn"), int):
            return
        if str(doc.get("game")) != str(self.game):
            self.game, self.cards, self.work = doc.get("game"), {}, {}
        t = doc["turn"]
        for u, w in self.work.items():
            if u < t and not w["end"]:
                w["end"] = True
                self._kick(u, 0)
        w = self.work.setdefault(t, {"doc": None, "upto": 0, "task": None, "end": False})
        w["doc"] = doc
        if doc.get("over") and not doc.get("live"):
            w["end"] = True
        if len(doc.get("steps") or []) > w["upto"] or (w["end"] and not (self.cards.get(t) or {}).get("final")):
            self._kick(t, 0 if w["end"] else GATHER)
        for u in sorted(self.work)[:-CAST_KEPT]:
            self.work.pop(u, None); self.cards.pop(u, None)

    def _kick(self, t, wait):
        w = self.work.get(t)
        if w and w["doc"] is not None and not (w["task"] and not w["task"].done()):
            w["task"] = asyncio.ensure_future(self._run(t, wait))

    def context(self, t):
        return [f"Day {c.get('day')}, {c.get('name')}: {c['headline']}" for u, c in sorted(self.cards.items())
                if u < t and c.get("headline")][-4:]

    async def _run(self, t, wait):
        game = self.game
        await asyncio.sleep(wait)
        while str(game) == str(self.game) and t in self.work:
            w = self.work[t]
            doc, end = w["doc"], w["end"]
            n = len(doc.get("steps") or [])
            card = self.cards.get(t) or {}
            if n <= w["upto"] and (card.get("final") or not end):
                return
            said = dict(card.get("lines") or {})
            body = {"mode": "battleground", "storyboard": doc, "start": w["upto"], "said": said, "final": end,
                    "context": self.context(t)}
            got = await self.post(body)
            if str(game) != str(self.game) or t not in self.work:
                return
            w["upto"] = n
            if got is None and not end:
                continue   # the service failed: those moves go without lines
            got = got or {}
            new = {str(k): str(v)[:200] for k, v in (got.get("lines") or {}).items() if str(k).isdigit()}
            spk = {str(k): str(v)[:40] for k, v in (got.get("speakers") or {}).items() if str(k) in new}
            for k in [k for k, v in new.items() if re.search(BARRED, v, re.I) or re.search(BARRED, spk.get(k, ""), re.I)]:
                new.pop(k); spk.pop(k, None)   # belt and braces: a name this page never shows
            g = got.get("card") or {}
            pid = str(doc.get("player"))
            me = next((p for p in (doc.get("start") or {}).get("players") or [] if str(p.get("id")) == pid), {})
            card = {"game": doc.get("game"), "turn": t, "day": doc.get("day"), "pid": doc.get("player"),
                    "name": (doc.get("names") or {}).get(pid), "co": None if str(me.get("co")).lower() == "fl" "ak" else me.get("co"),
                    "country": (doc.get("countries") or {}).get(pid),
                    "lines": {**said, **new}, "speakers": {**(card.get("speakers") or {}), **spk},
                    "final": end, "steps": n, "upto": n}
            if end:
                h = g.get("headline")
                card["headline"] = str(h)[:200] if isinstance(h, str) and h.strip() else None
            if card != self.cards.get(t):
                self.cards[t] = card
                await self.hub.send(json.dumps({"type": "commentary", "card": self._public(card)}))
                try:
                    await asyncio.get_running_loop().run_in_executor(None, self.hub.store.write, "commentary.json",
                                                                     json.dumps({"game": self.game, "cards": list(self.cards.values())}))
                except Exception as e:
                    log("commentary: save failed:", e)
            if end:
                return

    async def _post(self, body):
        import gzip
        try:
            data = await asyncio.get_running_loop().run_in_executor(None, lambda: gzip.compress(json.dumps(body).encode()))
            async with self.http.post(TURN_CARDS, data=data, timeout=ClientTimeout(total=25),
                                      headers={"Authorization": f"Bearer {TURN_CARD_TOKEN}", "Content-Type": "application/json",
                                               "Content-Encoding": "gzip"}) as r:
                doc = await r.json(content_type=None) if r.status == 200 else None
            if not doc or doc.get("error"):
                log("commentary:", (doc or {}).get("error") or f"HTTP {r.status}")
                return None
            return doc
        except Exception as e:
            log(f"commentary: call failed ({type(e).__name__}: {e})")
            return None


HIST_S = 600   # how far back the stream's delayed view can go (s)


def remember(hist, doc, t, same, every=10):
    """Keep (t, doc) in hist, a deque oldest first, dropping what is older than HIST_S. The newest
    entry is replaced instead when same(it, doc) and it is younger than `every` s."""
    if hist and same(hist[-1][1], doc) and t - hist[-1][0] < every:
        hist[-1] = (hist[-1][0], doc)
    else:
        hist.append((t, doc))
    while hist and t - hist[0][0] > HIST_S:
        hist.popleft()


def delayed(hist, delay, now=None):
    """The newest (t, doc) in hist at least `delay` s old, or None."""
    now = time.time() if now is None else now
    for t, doc in reversed(hist):
        if now - t >= delay:
            return t, doc
    return None


def delay_of(r):
    try:
        return max(0.0, min(float(r.query.get("delay", "0")), HIST_S))
    except ValueError:
        return 0.0


BOARD_ALARM = 900.0      # /health fails when the board is this far behind a game that moved
WALK_RETRY_MAX = 300.0   # the longest wait before a failed walk is tried again


class Hub:
    def __init__(self, store):
        self.season = relay.Season(store, os.environ.get("SEASON", "season-1"), int(os.environ.get("SEASON_START", "14508")))
        self.store = store
        self.board = {"none": True}   # the newest board, as AWBW has it
        self.shown, self.shown_at = {"none": True}, 0.0   # what viewers have: BOARD_DELAY s behind
        self.seq = self.shown_seq = 0
        # The last HIST_S of boards shown and of Battleground's states, for the stream's delayed view
        # (/board.json?delay=S, /bg-state.json?delay=S): Battleground's own Twitch stream runs minutes
        # behind AWBW, and the stream mustn't show moves before it does.
        self.hist_board, self.hist_state = collections.deque(), collections.deque()
        self.cast = Cast(self)
        self.exhibition = {"none": True}   # the external feed's game (bot exhibitions), if any
        self.exhibition_at = 0.0
        self.exhibition_moved = time.time()   # when it last moved: a new game, turn, step or end (a resent board is no move)
        self.exhibition_chat = []          # the exhibition game's team chat so far
        self.diplomacy = diplomacy.Log(store)   # free-for-all bots' messages and pacts (server/diplomacy.py)
        self.council = council.Books(store, log=log)   # their laws, votes, groups and documents (server/council.py)
        self.feature_clients = set()       # the stream page while it shows the featured game (/ws?feature=1)
        self.featured = featured.Featured(storyboard, self.send_feature)   # a live AWBW game for the stream (server/featured.py)
        self.exhibition_reels = {}         # that game's newest turn reels: turn -> (card, reel)
        self.exhibition_lb = None          # the exhibition bots' leaderboard (kept across restarts)
        try:
            self.exhibition_lb = json.loads(store.read("exhibition-leaderboard.json") or "null")
        except Exception as e:
            log("exhibition leaderboard: saved one unreadable:", e)
        self.exhibition_turns = {}         # that game's last board of each turn (its recap Short, at the end)
        self.market = None                 # the Arena Market (server/market.py): follows the exhibition boards
        self.market_preview = None         # its order-book preview (docs/market-orderbook.md), if on
        self.recaps = recaps.Recaps(store)
        self.replays = replays.Replays(store, BIN)
        self.previews = previews.Previews(store, self.replays, LIBAW_WEB)
        self.recaps.make_replay = self.make_replay
        self.recaps.make_arena_replay = self.replays.make_arena
        self.recaps.arena_boards = lambda g: [b for _, b in sorted(self._ex_turns_read(g).items())]
        self.recaps.on_new = lambda e: self.send(json.dumps({"type": "recap", "recap": e}))
        self.clients = set()
        self.walker = None
        self.want = asyncio.Event()
        self.target = None            # (gid, turns, fog) from the latest Battleground state
        self.heard = 0.0              # when Battleground's feed last spoke
        self.bg_meta = {}             # the stream game's market metadata (map name, game type), for /live-suggestions.json
        self.board_at = 0.0
        self.walk_now = False         # the live feed saw a turn end: walk without the usual wait
        self.live_up = False
        self.walk_fails, self.walk_down_at = 0, None   # AWBW's replay API: failed walks in a row, and since when
        self.moved_at = None       # when the stream's game first moved past the board (None: the board has it all)
        self.awbw_down_at = None   # when AWBW's live feed stopped answering (maintenance, outage), or None
        # When the player to move last changed, so viewers can count down their turn clock
        # (Battleground's turnClock is their time left as of their turn's start).
        self.turn_key, self.turn_at, self.turn_left = None, None, None
        try:
            c = json.loads(store.read("clock.json") or "null")
            if c:
                self.turn_key, self.turn_at, self.turn_left = tuple(c["key"]), c["at"], c.get("left")
        except Exception as e:
            log("clock: saved one unreadable:", e)
        # The last board survives a restart (a deploy): viewers keep it while the relay catches up.
        try:
            saved = json.loads(store.read("board.json") or "null")
            if saved and saved.get("board"):
                self.board, self.board_at = saved["board"], float(saved.get("at") or 0)
                self.shown, self.shown_at = self.board, self.board_at
        except Exception as e:
            log("board: saved one unreadable:", e)
        if OWN_GAME:
            if str(self.board.get("game")) != str(OWN_GAME):
                self.board, self.board_at = {"none": True}, 0.0
                self.shown, self.shown_at = self.board, 0.0
            self.target = (OWN_GAME, 0, False)

    async def send(self, msg):
        dead = []
        for ws in list(self.clients):   # a viewer can join or leave while one send awaits
            try:
                await ws.send_str(msg)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)

    async def send_feature(self, msg):
        for ws in list(self.feature_clients):
            try:
                await ws.send_str(msg)
            except Exception:
                self.feature_clients.discard(ws)

    async def on_state(self, state):
        self.heard = time.time()
        remember(self.hist_state, state, self.heard, same=lambda a, b: True, every=4)
        self.bg_meta = ((state.get("market") or {}).get("metadata")) or self.bg_meta
        if self.season.add(state.get("last_result")):
            log("season: recorded market", state["last_result"]["market_id"])
            await self.send(json.dumps({"type": "season", "season": self.season.doc()}))
        st = state.get("stats") or {}
        key = (str((state.get("game") or {}).get("game_id") or st.get("gameId")), str(st.get("currentTurnPid")))
        if st.get("currentTurnPid") and key != self.turn_key:
            # Usually AWBW's own times (set_turn) got here first; this is the fallback.
            fresh = self.turn_key is not None        # just started: we don't know when this turn began
            await self.set_turn(key, time.time() if fresh else None, None)
        g = relay.stream_game(state)
        if g and g != self.target:
            self.target = g
            self.moved()
            self.want.set()

    def moved(self):
        """The stream's game moved: the board is behind until show_walker has shown it."""
        self.moved_at = self.moved_at or time.time()

    def board_problem(self):
        """For /health: the board hasn't followed the stream's game for BOARD_ALARM s, or None. A game
        that isn't moving, or no game at all, is no problem."""
        late = time.time() - self.moved_at if self.moved_at and self.target else 0
        if late <= BOARD_ALARM:
            return None
        why = f"; AWBW's replay API has failed {self.walk_fails} time(s) in a row" if self.walk_fails else ""
        return f"Battleground game {self.target[0]} moved {late / 60:.0f} min ago and the board hasn't followed{why}"

    async def set_board(self, doc):
        self.board = doc; self.board_at = time.time()
        try:
            await asyncio.get_running_loop().run_in_executor(None, self.store.write, "board.json", json.dumps({"board": doc, "at": self.board_at}))
        except Exception as e:
            log("board: save failed:", e)
        self.cast.feed(doc)
        # Viewers get it BOARD_DELAY s later (the commentary's head start), in order; a new game, a
        # fog game or a first board at once.
        self.seq += 1
        seq, s = self.seq, self.shown
        if not BOARD_DELAY or doc.get("fog") or doc.get("none") or s.get("none") or s.get("fog") or s.get("game") != doc.get("game"):
            await self.publish(seq, doc)
        else:
            asyncio.get_running_loop().call_later(BOARD_DELAY, lambda: asyncio.ensure_future(self.publish(seq, doc)))

    async def publish(self, seq, doc):
        if seq <= self.shown_seq:
            return   # overtaken (a new game went out at once)
        self.shown_seq, self.shown, self.shown_at = seq, doc, time.time()
        # A board replaces the last one kept only if it is the same turn further along (a turn's last
        # board is always kept), and at most every 10 s.
        remember(self.hist_board, doc, self.shown_at, same=lambda a, b: (a.get("game"), a.get("turn")) == (b.get("game"), b.get("turn")))
        await self.send(json.dumps({"type": "board", "board": doc, "age": 0}))

    async def set_turn(self, key, at, left):
        """Who is to move (game, pid), since when (epoch), and their clock at that moment (s)."""
        key = (str(key[0]), str(key[1]))
        if (key, at, left) == (self.turn_key, self.turn_at, self.turn_left):
            return
        if key == self.turn_key and at is None:
            return   # nothing new
        self.turn_key, self.turn_at, self.turn_left = key, at, left
        try:
            self.store.write("clock.json", json.dumps({"key": list(key), "at": at, "left": left}))
        except Exception as e:
            log("clock: save failed:", e)
        await self.send(json.dumps({"type": "clock", "clock": self.clock()}))

    async def set_awbw(self, up):
        """AWBW's live feed answering or not; pages say so (its nightly maintenance, an outage)."""
        down = None if up else (self.awbw_down_at or time.time())
        if down == self.awbw_down_at:
            return
        self.awbw_down_at = down
        await self.send(json.dumps({"type": "awbw", "awbw": self.awbw()}))

    def awbw(self):
        """{down: seconds AWBW's live feed has been refusing us or its replay API failing (twice or more), or None}."""
        at = self.awbw_down_at or (self.walk_down_at if self.walk_fails > 1 else None)
        return {"down": None if at is None else round(time.time() - at)}

    def clock(self):
        """{game, pid, elapsed, left}: who is to move, for how many seconds (None if unknown), and
        their turn clock when the turn began (AWBW's, None if unknown)."""
        if not self.turn_key:
            return None
        return {"game": self.turn_key[0], "pid": self.turn_key[1],
                "elapsed": round(time.time() - self.turn_at, 1) if self.turn_at else None, "left": self.turn_left}

    def board_age(self):
        """Seconds since the board was made, so a viewer who just arrived starts the turn where
        everyone else is (or on its end) instead of from the start."""
        return round(time.time() - self.shown_at, 1) if self.shown_at else None

    # The exhibition feed (external games, e.g. bot vs bot off AWBW) ---------------------------
    # Each finished turn's last board is also kept in the store (arena-turns/GAME/NNN.json), so a
    # relay restart mid-game keeps the turns so far for the replay page and the game's recap.
    # A game never to train on (exhibition.playtest.no_train: an idle playtest's, server/idle_playtests.py)
    # is kept under playtest-turns/ instead, out of arena-turns/, which the House model's fit
    # (tools/fit_house.py) and the win-chance scoring job (deploy/predict) read.
    @staticmethod
    def _ex_dir(b):
        ex = (b or {}).get("exhibition") or {}
        return "playtest-turns" if ex.get("no_train") or (ex.get("playtest") or {}).get("no_train") else "arena-turns"

    def _ex_turns_read(self, game):
        out = {}
        try:
            for n in self.store.list(f"arena-turns/{game}/") + self.store.list(f"playtest-turns/{game}/"):
                m = re.search(r"/(\d+)\.json$", n)
                t = json.loads(self.store.read(n) or "null") if m else None
                if isinstance(t, dict) and str(t.get("game")) == str(game):
                    out[int(m.group(1))] = t
        except Exception as e:
            log(f"arena game {game}: kept turns unreadable:", e)
        return out

    def _ex_turn_write(self, b):
        try:
            self.store.write(f"{self._ex_dir(b)}/{b['game']}/{int(b['turn']):04d}.json", json.dumps(b, separators=(",", ":")))
        except Exception as e:
            log(f"arena game {b.get('game')} turn {b.get('turn')}: not kept:", e)

    playtest_of = None   # game id -> its playtest's stream tag (playtest.Playtests.stream_tag), set by make_app

    def stamp_playtest(self, doc):
        """A board of a map playtest's game on the stream (a user's featured game, an idle playtest's):
        exhibition.playtest says so, whatever the runner sent, so the page labels it, the market refuses
        API bets on it and nothing trains on it (no_train). An idle playtest's game gets no recap Short."""
        if not self.playtest_of or not isinstance(doc, dict) or doc.get("none") or doc.get("game") is None:
            return doc
        try:
            tag = self.playtest_of(doc["game"])
        except Exception as e:
            log("playtest tag:", type(e).__name__, e)
            tag = None
        if not tag:
            return doc
        ex = doc.get("exhibition") if isinstance(doc.get("exhibition"), dict) else {}
        ex = {**ex, "playtest": tag}
        if tag.get("map_credit") and not ex.get("map_credit"):
            ex["map_credit"] = tag["map_credit"]
        if tag.get("idle"):
            ex["no_recap"] = True
        return {**doc, "exhibition": ex}

    async def set_exhibition(self, doc):
        loop = asyncio.get_running_loop()
        doc = self.stamp_playtest(doc)
        prev = self.exhibition
        if doc.get("game") != prev.get("game"):
            self.exhibition_chat = []
            self.exhibition_reels = {}
            self.exhibition_turns = {}
            if doc.get("game") is not None and not doc.get("none"):
                kept = await loop.run_in_executor(None, self._ex_turns_read, doc["game"])
                for t, b in kept.items():
                    self.exhibition_turns.setdefault(t, b)
        if exhibition_mark(doc) != exhibition_mark(prev):
            self.exhibition_moved = time.time()
        self.exhibition = doc; self.exhibition_at = time.time()
        if isinstance(doc.get("turn"), int) and doc.get("steps") is not None:
            self.exhibition_turns[doc["turn"]] = doc
            # The turn before this board is over (a new turn, or a new game after it): keep it.
            done = [prev] if prev.get("turn") != doc["turn"] or prev.get("game") != doc.get("game") else []
            for b in done + ([doc] if doc.get("over") else []):
                if b and b.get("game") is not None and isinstance(b.get("turn"), int):
                    loop.run_in_executor(None, self._ex_turn_write, b)
        for mkt in (self.market, self.market_preview):
            if not mkt:
                continue
            try:
                await mkt.on_board(doc)
            except Exception as e:
                log(f"{mkt.name}:", type(e).__name__, e)
        if doc.get("over") and doc.get("game") and not (doc.get("exhibition") or {}).get("no_recap"):   # the game is over: its recap Short
            self.recaps.enqueue("arena", doc["game"], [self.exhibition_turns[t] for t in sorted(self.exhibition_turns)])
        await self.send(json.dumps({"type": "exhibition", "board": doc, "age": 0}))

    async def exhibition_data(self, data):
        """One external feed event (the JSON text of {"type": "board" | "chat" | "leaderboard"}),
        pulled or pushed. Only the fields pages use pass. A chat line already kept (a feed resending
        its game after a reconnect) isn't kept twice. True if it was used."""
        m = relay.exhibition_event(data)
        if m:
            await self.set_exhibition(m)
            return True
        lb = relay.exhibition_leaderboard(data)
        if lb:
            if lb != self.exhibition_lb:
                # The feed sends it only after a game (and on reconnecting), so a restart keeps the last one.
                self.exhibition_lb = lb
                await asyncio.get_running_loop().run_in_executor(None, self.store.write, "exhibition-leaderboard.json", json.dumps(lb))
            return True
        got = relay.exhibition_reel(data)
        if got:
            card, sb = got
            if str(card.get("game")) != str(self.exhibition.get("game")):
                return False
            fresh = self.exhibition_reels.get(card["turn"], (None,))[0] != card
            self.exhibition_reels[card["turn"]] = (card, sb)
            for t in sorted(self.exhibition_reels)[:-REELS_KEPT]:
                del self.exhibition_reels[t]
            if fresh:
                await self.send(json.dumps({"type": "exhibition_reel", "card": card}))
            return True
        book = council.event(data)
        if book is not None:
            if book is False:
                log("council: a book refused: over the size limit, or not a book")
                return False
            await asyncio.get_running_loop().run_in_executor(None, self.council.put, book)
            return True
        dl = exhibition_diplomacy(data)
        if dl:
            e = await asyncio.get_running_loop().run_in_executor(None, self.diplomacy.add, dl)
            if e:
                await self.send(json.dumps({"type": "exhibition_diplomacy", "entry": e}))
            return True
        line = relay.exhibition_chat(data)
        if line and str(line.get("game")) == str(self.exhibition.get("game")):
            if line in self.exhibition_chat:
                return True
            self.exhibition_chat.append(line)
            del self.exhibition_chat[:-500]
            await self.send(json.dumps({"type": "exhibition_chat", "line": line}))
            return True
        return False

    def exhibition_age(self):
        return round(time.time() - self.exhibition_at, 1) if self.exhibition_at else None

    def exhibition_moved_s(self):
        """Seconds since the Arena's board last moved (without one yet: since this relay started), for
        the monitor (deploy/monitor/monitor.py); None when no feed is set up."""
        return round(time.time() - self.exhibition_moved, 1) if exhibition_on() else None

    async def exhibition_loop(self, http):
        """Follow EXHIBITION_FEED (Server-Sent Events) and pass each board on. A game id is a market's
        hook later: a market can attach to the exhibition board's "game"."""
        delay = 2.0
        while True:
            try:
                async with http.get(EXHIBITION_FEED, timeout=ClientTimeout(total=None, sock_read=90)) as r:
                    if r.status != 200:
                        raise RuntimeError(f"HTTP {r.status}")
                    log("exhibition: following", EXHIBITION_FEED); delay = 2.0
                    buf = ""
                    async for chunk in r.content.iter_any():
                        buf += chunk.decode("utf-8", "replace")
                        while "\n\n" in buf:
                            event, buf = buf.split("\n\n", 1)
                            data = "".join(line[5:].strip() for line in event.split("\n") if line.startswith("data:"))
                            await self.exhibition_data(data)
            except asyncio.CancelledError:
                raise
            except Exception as e:
                log(f"exhibition: down ({type(e).__name__}: {e}); retry in {delay:.0f} s")
            await asyncio.sleep(delay); delay = min(60.0, delay * 2)

    # Battleground's feed -------------------------------------------------------------------
    async def bg_loop(self, http):
        delay = 1.0
        while True:
            try:
                async with http.ws_connect(relay.BG_STREAM, headers={"User-Agent": relay.UA}, heartbeat=30,
                                           receive_timeout=90) as ws:
                    log("battleground: connected"); delay = 1.0
                    async for m in ws:
                        if m.type != WSMsgType.TEXT:
                            break
                        d = json.loads(m.data)
                        if d.get("type") in ("hello", "state") and d.get("state"):
                            await self.on_state(d["state"])
            except Exception as e:
                log(f"battleground: down ({type(e).__name__}: {e}); retry in {delay:.0f} s")
            try:   # one GET while the socket is down, so a market can't settle unseen
                async with http.get(relay.BG_STATE, headers={"User-Agent": relay.UA}) as r:
                    await self.on_state(await r.json())
            except Exception as e:
                log("battleground: fallback GET failed:", e)
            await asyncio.sleep(delay); delay = min(60.0, delay * 2)

    # AWBW ----------------------------------------------------------------------------------
    async def awbw_loop(self, http):
        async def fetch(payload):
            for attempt in range(4):
                try:
                    async with http.post(relay.AWBW_REPLAY, json=payload, headers=relay.AWBW_HEADERS) as r:
                        if r.status in (429, 502, 503, 504):
                            raise RuntimeError(f"AWBW {r.status}")
                        r.raise_for_status()
                        return await r.json(content_type=None)
                except Exception as e:
                    if attempt == 3 or isinstance(e, asyncio.TimeoutError):   # hanging: asking again at once only adds to it
                        raise
                    await asyncio.sleep(min(8, 2 ** attempt))
        while True:
            await self.want.wait(); self.want.clear()
            gid, turns, fog = self.target
            # A fog game is walked like any other (one replay-API request a turn), but its board goes out
            # only as a spectator sees it (show_walker, server/fog_view.py), and AWBW's live feed is left alone.
            if not self.walker or self.walker.gid != gid:
                self.walker = relay.Walker(gid)
                log("awbw: following game", gid, "(fog: shown as a spectator sees it)" if fog else "")
            self.walker.fog = bool(fog) or getattr(self.walker, "fog", False)
            # With the live feed up, Battleground's turn count only confirms what the feed said:
            # skip the request when the walker is already on that turn.
            if self.live_up and not self.walk_now and self.walker.current and self.walker.current[0] >= turns - 1:
                if (self.board.get("game"), self.board.get("turn")) == (gid, self.walker.current[0]):
                    self.moved_at = None
                continue
            gap = (3.0 if self.walk_now else relay.MIN_GAP) - (time.time() - self.walker.last_walk)
            self.walk_now = False
            if gap > 0:
                await asyncio.sleep(gap)
            try:
                await self.walker.walk(fetch, asyncio.sleep)
                # Its finished turns, kept for the game's replay (a restart or the stream moving on loses none).
                await asyncio.get_running_loop().run_in_executor(None, self.replays.keep, self.walker.gid, dict(self.walker.turns))
                if self.walker.current:
                    c = relay.turn_clock(self.walker.current[1])
                    if c:
                        await self.set_turn((gid, c[0]), c[1], c[2])
                if self.walk_fails:
                    self.walk_fails, self.walk_down_at = 0, None
                    log("awbw: the replay API answers again")
                    await self.send(json.dumps({"type": "awbw", "awbw": self.awbw()}))
                await self.show_walker()
            except Exception as e:
                # Try again by ourselves (the game may not move again), ever more slowly: AWBW is struggling.
                self.walk_fails += 1
                self.walk_down_at = self.walk_down_at or time.time()
                wait = min(WALK_RETRY_MAX, 30 * 2 ** min(self.walk_fails - 1, 10))
                log(f"awbw: walk failed ({type(e).__name__}: {e}), {self.walk_fails} in a row; again in {wait:.0f} s")
                await self.send(json.dumps({"type": "awbw", "awbw": self.awbw()}))
                await asyncio.sleep(wait)
                self.want.set()

    def walker_turns(self, gid):
        """The AWBW turns the walker fetched of game gid ({index: data}), if it followed that game."""
        w = self.walker
        return {str(k): v for k, v in w.turns.items()} if w and str(w.gid) == str(gid) and w.turns else None

    def game_turns(self, gid):
        """Every turn of game gid the relay has ({index: data}): those it kept, and the walker's. Blocking."""
        got = self.replays.turns(gid, self.walker_turns(gid))
        return {str(k): v for k, v in got.items()} or None

    def make_replay(self, gid):
        """Game gid's whole-game replay from the relay's own turns (server/replays.py): its id or None. Blocking."""
        return self.replays.make(gid, self.walker_turns(gid))

    async def show_walker(self):
        """The board for where the walker is: the turn in progress if there is one (with whatever
        the live feed has added), else the last finished turn. Sent only when it changed."""
        w = self.walker
        pick = w.current or w.finished
        if not pick:
            return
        # A finished game (AWBW's GameOver is in: Battleground replays it): the turn Battleground is on
        # (its turn count), not the last one, so the result isn't shown before Battleground gets there.
        last = w.finished[0] if w.over and w.finished and not w.current else None
        t = self.target
        if last is not None and t and str(t[0]) == str(w.gid):
            k = min(max(int(t[1] or 0), 0), last)
            # Battleground's count goes back to 0 once the game is settled: never back past the board we show.
            if str(self.board.get("game")) == str(w.gid):
                k = min(max(k, int(self.board.get("turn") or 0)), last)
            if k in w.turns:
                pick = (k, w.turns[k])
        n, data = pick
        try:
            sb = await asyncio.get_running_loop().run_in_executor(None, storyboard, data)
        except Exception as e:
            if not w.finished or pick is w.finished:
                raise
            log("awbw: storyboard of the turn in progress failed, showing the last finished one:", e)
            n, data = w.finished
            sb = await asyncio.get_running_loop().run_in_executor(None, storyboard, data)
        sb.update({"game": w.gid, "turn": n})
        if OWN_GAME:
            sb["own"] = True
        if pick is w.current and data is w.current[1]:
            sb["live"] = True
        if w.over and (last is None or n == last):
            o = w.over
            sb["over"] = {"winners": o.get("winners") or [], "losers": o.get("losers") or [], "message": o.get("message")}
        fog = getattr(w, "fog", False) or bool((sb.get("start") or {}).get("fog")) or bool((self.target or (0, 0, False))[2]) \
            or live_games.is_fog(data)
        if fog:
            w.fog = True
            if w.over and w.finished:
                # AWBW says the game is over (its GameOver record, fetched by the relay): nothing is hidden
                # any more, so the whole board, every unit, marked as a fog game's replay.
                sb["fog_replay"] = True
            else:
                sb = fogged(sb)   # a fog game still being played: only what a spectator sees
        b = self.board
        if (b.get("game"), b.get("turn"), len(b.get("steps") or []), bool(b.get("over"))) == (sb["game"], n, len(sb.get("steps") or []), bool(sb.get("over"))):
            self.moved_at = None
            return
        await self.set_board(sb)
        self.moved_at = None
        log("awbw: board for game", w.gid, "turn", n, "day", sb.get("day"), "steps", len(sb.get("steps") or []), "(live)" if sb.get("live") else "")

    # AWBW's live feed --------------------------------------------------------------------------
    async def live_loop(self, http):
        """Follow the stream game on AWBW's own live feed (the socket its game page uses, as a
        spectator): each action is added to the turn in progress and the board grows with it. A
        turn's end makes the walker fetch the next turn's start. Fog games are left alone."""
        delay = 2.0
        while True:
            t = self.target
            w = self.walker
            if not t or t[2] or (w and w.gid == t[0] and getattr(w, "fog", False)):
                await asyncio.sleep(5); continue   # a fog game: its turns come from the replay API only
            gid = t[0]
            if self.walker and self.walker.gid == gid and self.walker.over:
                await asyncio.sleep(30); continue   # the game is over: nothing more will come
            try:
                async with http.ws_connect(relay.AWBW_LIVE.format(gid=gid), heartbeat=30,
                                           headers={"User-Agent": relay.UA, "Origin": "https://awbw.amarriner.com"}) as ws:
                    log("live: following game", gid); delay = 2.0; self.live_up = True
                    await self.set_awbw(True)
                    pending = None
                    while self.target and self.target[0] == gid and not self.target[2] and not getattr(self.walker, "fog", False):
                        try:
                            m = await ws.receive(timeout=30)
                        except asyncio.TimeoutError:
                            continue
                        if m.type != WSMsgType.TEXT:
                            break
                        acts = relay.live_actions(json.loads(m.data))
                        if not acts:
                            continue
                        self.moved()
                        w = self.walker
                        if w and w.gid == gid and w.current:
                            w.current[1].setdefault("actions", []).extend(acts)
                        kinds = {a["action"] for a in acts}
                        for a in acts:
                            if a["action"] == "NextTurn" and a.get("nextPId"):
                                left = a.get("nextTimer")
                                await self.set_turn((gid, a["nextPId"]), relay.awbw_time(a.get("nextTurnStart")) or time.time(),
                                                    int(left) if str(left).lstrip("-").isdigit() else None)
                        if kinds & {"NextTurn", "GameOver", "Resign"} or any(relay.game_over({"actions": [a]}) for a in acts):
                            self.walk_now = True; self.want.set()
                        elif w and w.current:
                            if pending and not pending.done():
                                pending.cancel()
                            pending = asyncio.create_task(self._show_soon())
            except Exception as e:
                log(f"live: down ({type(e).__name__}: {e}); retry in {delay:.0f} s")
                await self.set_awbw(False)
            self.live_up = False
            await asyncio.sleep(delay); delay = min(60.0, delay * 2)

    async def _show_soon(self):
        await asyncio.sleep(0.3)   # a burst of messages (move + fire) makes one board
        try:
            await self.show_walker()
        except Exception as e:
            log("live: board failed:", e)


async def ws_handler(req):
    hub = req.app["hub"]
    ws = web.WebSocketResponse(heartbeat=30)
    await ws.prepare(req)
    if not req.app["leader"].may_write():
        await say_reconnect(ws)
        return ws
    if req.query.get("feature") == "1":   # the stream on the featured game: that game only
        await ws.send_str(json.dumps({"type": "featured", "board": hub.featured.doc()}))
        hub.feature_clients.add(ws)
        try:
            async for _ in ws:
                pass
        finally:
            hub.feature_clients.discard(ws)
        return ws
    await ws.send_str(json.dumps({"type": "board", "board": hub.shown, "age": hub.board_age()}))
    if exhibition_on():
        await ws.send_str(json.dumps({"type": "exhibition", "board": hub.exhibition, "age": hub.exhibition_age()}))
    await ws.send_str(json.dumps({"type": "season", "season": hub.season.doc()}))
    await ws.send_str(json.dumps({"type": "clock", "clock": hub.clock()}))
    await ws.send_str(json.dumps({"type": "awbw", "awbw": hub.awbw()}))
    hub.clients.add(ws)
    try:
        async for _ in ws:
            pass   # viewers have nothing to say
    finally:
        hub.clients.discard(ws)
    return ws


def json_resp(doc, status=200, headers=None):
    return web.json_response(doc, status=status, headers={"Cache-Control": "no-store", **(headers or {})})


async def supervise(name, make):
    """Run a background loop forever: if it ever raises, log it and start it again."""
    while True:
        try:
            await make()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log(f"{name}: crashed ({type(e).__name__}: {e}); restarting in 5 s")
        await asyncio.sleep(5)


async def start_background(app):
    app["http"] = ClientSession(timeout=ClientTimeout(total=30))
    hub, http = app["hub"], app["http"]
    hub.cast.http = http
    hub.recaps.http = http

    async def reload_season():
        while True:
            await asyncio.sleep(600)
            n = len(hub.season.ids)
            await asyncio.get_running_loop().run_in_executor(None, hub.season.reload)
            if len(hub.season.ids) != n:
                await hub.send(json.dumps({"type": "season", "season": hub.season.doc()}))
    async def results_poll():
        # Battleground's last 20 games: catches a settlement the push feed's last_result missed.
        while True:
            try:
                async with http.get(relay.BG_RESULTS, headers={"User-Agent": relay.UA}) as r:
                    doc = await r.json() if r.status == 200 else None
                hub.recaps.battleground_results(doc, hub.game_turns)
                n = hub.season.add_results(doc)
                if n:
                    log("season: backfilled", n, "market(s) from /v1/results")
                    await hub.send(json.dumps({"type": "season", "season": hub.season.doc()}))
            except Exception as e:
                log("results:", type(e).__name__, e)
            await asyncio.sleep(60)
    # Every loop below polls AWBW or Battleground, or writes the store: run only while this
    # instance holds the lease (server/lease.py), never on a lingering old revision.
    job = app["leader"].job
    if EXHIBITION_FEED:
        job("exhibition", lambda: hub.exhibition_loop(http))
    job("recaps", hub.recaps.run)
    job("tournaments", app["tournaments"].run)
    job("market", app["market"].save_loop)
    if hub.market_preview:
        job("market-preview", hub.market_preview.save_loop)
    if os.environ.get("EXHIBITION_ONLY"):
        # Only the exhibition feed: nothing from Battleground or AWBW (a local run, or a relay of its own).
        log("exhibition only: not following Battleground or AWBW")
        return
    if OWN_GAME:
        async def own_poll():
            # The live feed says when a turn ends; without it, look once a minute.
            while True:
                if not hub.live_up:
                    hub.want.set()
                await asyncio.sleep(60)
        log("following AWBW game", OWN_GAME, "(GAME is set: no Battleground)")
        job("awbw", lambda: hub.awbw_loop(http))
        job("live", lambda: hub.live_loop(http))
        job("poll", own_poll)
        return
    job("battleground", lambda: hub.bg_loop(http))
    job("awbw", lambda: hub.awbw_loop(http))
    job("live", lambda: hub.live_loop(http))
    job("season", reload_season)
    job("results", results_poll)


async def stop_background(app):
    await app["http"].close()


async def start_leader(app):
    await app["leader"].start()


async def stop_leader(app):
    await app["leader"].stop()
    for log_ in (app["hub"].diplomacy, app["hub"].council):
        await asyncio.get_running_loop().run_in_executor(None, log_.save)


RECONNECT = json.dumps({"type": "reconnect", "message": "This server is shutting down; reconnect for the current one."})


async def say_reconnect(ws):
    """Tell a viewer to reconnect (to the current revision) and close its socket."""
    try:
        if not ws.closed:
            await ws.send_str(RECONNECT)
            await ws.close(code=1012, message=b"reconnect")   # 1012: service restart
    except Exception:
        pass


async def on_deposed(app):
    """A newer revision holds the lease: stop following AWBW games and send every viewer away, so
    they reconnect to the current revision and this instance, with nothing open, goes away."""
    live = app["live"]
    socks = list(app["hub"].clients)
    for f in list(live.games.values()):
        socks += [v.ws for v in list(f.viewers) if hasattr(v, "ws")]
        live.stop(f, "deposed")
    for m in (app["hub"].market, app["hub"].market_preview):
        if m is not None:
            socks += list(getattr(m, "clients", {}) or {})
    log(f"lease: closing {len(socks)} socket(s) with a reconnect frame")
    await asyncio.gather(*(say_reconnect(ws) for ws in socks))


async def practice_count(r):
    """The Campaign page's anonymous play counts: one event a request (server/campaign_stats.py)."""
    if (r.content_length or 0) > campaign_stats.MAX_BODY:
        return web.Response(status=413)
    body = await r.content.read(campaign_stats.MAX_BODY + 1)
    ok = r.app["cstats"].count(body.decode("utf-8", "replace"))
    return web.Response(status=204 if ok else 400)


async def music_vote(r):
    """A vote on an Endless track (server/track_votes.py): the track's tally and this vote."""
    if (r.content_length or 0) > track_votes.MAX_BODY:
        return web.Response(status=413)
    body = await r.content.read(track_votes.MAX_BODY + 1)
    got = r.app["votes"].vote(body.decode("utf-8", "replace"))
    return json_resp(got) if got else web.Response(status=400)


async def music_votes_json(r):
    """Every Endless track's votes, best first; with ?voter=, that browser's own votes too."""
    v = r.app["votes"]
    rows = v.tally()
    voter = r.query.get("voter")
    if voter:
        for row in rows:
            row["mine"] = v.mine(voter, row["track"])
    return json_resp({"tracks": rows}, headers={"Cache-Control": "no-store" if voter else "public, max-age=10"})


async def analytics_visit(r):
    """One page's anonymous visit beacon (server/analytics.py). Always 204 to the page."""
    if (r.content_length or 0) > analytics.MAX_BODY:
        return web.Response(status=413)
    body = await r.content.read(analytics.MAX_BODY + 1)
    if len(body) > analytics.MAX_BODY:
        return web.Response(status=413)
    got = r.app["analytics"].visit(body.decode("utf-8", "replace"), analytics.client_addr(r.headers, r.remote),
                                   r.headers.get("User-Agent", ""))
    return web.Response(status=204 if got else 400)


ANALYTICS_KEY = os.environ.get("ANALYTICS_KEY", "").strip() or None


async def analytics_summary(r):
    """The traffic counts (never hashes) for /stats/traffic; needs the ANALYTICS_KEY bearer."""
    if not ANALYTICS_KEY:
        raise web.HTTPNotFound()
    got = r.headers.get("Authorization", "")
    if not hmac.compare_digest(got.encode(), f"Bearer {ANALYTICS_KEY}".encode()):
        return json_resp({"error": "key"}, status=401)
    try:
        days = max(7, min(int(r.query.get("days", "28")), 120))
    except ValueError:
        days = 28
    doc = await asyncio.get_running_loop().run_in_executor(None, r.app["analytics"].summary, days)
    return json_resp(doc, headers={"Cache-Control": "no-store"})


# What the stream shows (web/bg-stream.js beacons while it shows Battleground). In memory only: a relay
# restart reads as the Arena until the next beacon, 30 s later.
STREAM_MODE_TTL = 90
STREAM_MODE = {"mode": "arena"}


def fog_finished(hub, game):
    """Whether the relay itself has AWBW's GameOver for game `game` (its walker reached the final turn):
    a finished fog game hides nothing, so it may be shown whole and featured."""
    w = hub.walker if hub else None
    return bool(w and str(w.gid) == str(game) and w.over and w.finished)


def bg_fog(hub, game):
    """Whether Battleground's game `game` is a fog game still being played, by anything the relay has that
    says so (its feed's stats or market, or the relay's board). Those are never on the stream; a finished
    fog game (fog_finished, the relay's own check) is."""
    if fog_finished(hub, game):
        return False
    got = delayed(hub.hist_state, 0) if hub else None
    st = got[1] if got else {}
    if str((st.get("game") or {}).get("game_id")) == str(game) and \
            ((st.get("stats") or {}).get("fog") or ((st.get("market") or {}).get("metadata") or {}).get("fog")):
        return True
    b = hub.board if hub else {}
    return str(b.get("game")) == str(game) and bool(b.get("fog") or b.get("fogged") or (b.get("start") or {}).get("fog"))


def stream_mode_now(now=None, hub=None):
    m = STREAM_MODE
    now = time.time() if now is None else now
    if hub and hub.featured.on():
        return {"mode": "featured", "game": str(hub.featured.on())}
    if m.get("mode") != "battleground" or now - m.get("at", 0) > STREAM_MODE_TTL or bg_fog(hub, m.get("game")):
        return {"mode": "arena"}
    return {k: m[k] for k in ("mode", "game", "market", "delay", "since", "at") if k in m}


async def stream_mode_post(r):
    if (r.content_length or 0) > 1024:
        return web.Response(status=413)
    try:
        d = json.loads((await r.content.read(1025)).decode())
    except ValueError:
        return web.Response(status=400)
    if not isinstance(d, dict) or d.get("mode") not in ("battleground", "arena"):
        return web.Response(status=400)
    now = time.time()
    if d["mode"] == "arena":
        STREAM_MODE.clear(); STREAM_MODE["mode"] = "arena"
        return web.Response(status=204)
    game, market_id, delay = str(d.get("game") or ""), d.get("market"), d.get("delay", 0)
    if not game.isdigit() or not (market_id is None or isinstance(market_id, int)) or not isinstance(delay, (int, float)) or not 0 <= delay <= HIST_S:
        return web.Response(status=400)
    if bg_fog(r.app["hub"], game):   # a Battleground fog game never makes the stream "battleground"
        STREAM_MODE.clear(); STREAM_MODE["mode"] = "arena"
        return web.Response(status=409)
    await bg_time_add(r.app["hub"], game, now)
    since = STREAM_MODE.get("since") if STREAM_MODE.get("game") == game and STREAM_MODE.get("mode") == "battleground" else now
    STREAM_MODE.clear()
    STREAM_MODE.update(mode="battleground", game=game, market=market_id, delay=delay, since=since, at=now)
    return web.Response(status=204)


async def stream_mode_json(r):
    return json_resp(stream_mode_now(hub=r.app["hub"]))


# Battleground's share of the stream: the segments the beacons say ran ([start, end, game]), kept for a
# day in the store (stream-time.json). A new segment starts only if it fits under BG_CAP of the last
# BG_WINDOW s even if it runs its full BG_SEGMENT_S, so the share never passes the cap.
BG_CAP, BG_WINDOW, BG_SEGMENT_S = 0.10, 86400, 30 * 60
BG_TIME = {"segs": None}


def bg_used(segs, now, window=BG_WINDOW):
    return sum(max(0.0, min(e, now) - max(b, now - window)) for b, e, *_ in segs)


async def bg_segs(hub):
    if BG_TIME["segs"] is None:
        try:
            raw = await asyncio.get_running_loop().run_in_executor(None, hub.store.read, "stream-time.json")
            BG_TIME["segs"] = [x for x in json.loads(raw or "[]") if isinstance(x, list) and len(x) >= 2]
        except Exception as e:
            log("stream time: unreadable:", e)
            BG_TIME["segs"] = []
    return BG_TIME["segs"]


async def bg_time_add(hub, game, now):
    """A beacon: extend the running segment (same game, a beacon within 90 s), else start one."""
    segs = await bg_segs(hub)
    if segs and segs[-1][2:3] == [game] and now - segs[-1][1] <= STREAM_MODE_TTL:
        segs[-1][1] = now
    else:
        segs.append([now, now, game])
    segs[:] = [x for x in segs if now - x[1] <= BG_WINDOW]
    try:
        await asyncio.get_running_loop().run_in_executor(None, hub.store.write, "stream-time.json", json.dumps(segs))
    except Exception as e:
        log("stream time: save failed:", e)


NOTABLE = ["rip_", "JuggerMaster_BOT"]   # featured players, unless stream-config.json sets "notable"


def notable(state, names, min_rating=None):
    """Why Battleground's game is worth a segment: a notable player in it (by AWBW username), or one
    rated min_rating or more (Battleground's market metadata). [] if neither."""
    m = (state or {}).get("market") or {}
    if m.get("status") != "open":
        return []
    want = {str(n).strip().lower() for n in names}
    why = sorted(n for n in players_of(state) if n in want)
    named = {n.lower(): n for n in [o.get("name") for o in m.get("outcomes") or []] if n}
    why = [named.get(n, n) for n in why]
    if min_rating:
        for p in (m.get("metadata") or {}).get("players") or []:
            r = p.get("rating")
            if isinstance(r, (int, float)) and r >= min_rating and p.get("username") not in why:
                why.append(f"{p.get('username')} (rated {int(r)})")
    return why


BUSY_TRADES, BUSY_GOLD, SWING = 8, 3000, 0.25   # Battleground betting busy in the last 10 minutes


def _ts(x):
    try:
        return time.mktime(time.strptime(str(x)[:19].replace("T", " "), "%Y-%m-%d %H:%M:%S")) - time.timezone
    except (ValueError, OverflowError):
        return None


def busy(hist, now=None, window=600):
    """Why Battleground's game is worth a segment from its betting (the relay's last `window` s of its
    states, hist: (t, state) oldest first): at least BUSY_TRADES trades or BUSY_GOLD gold from people
    (not bots, not through the API) in the window, or the market's price moving SWING or more. [] if not."""
    now = time.time() if now is None else now
    if not hist:
        return []
    cur = hist[-1][1]
    m = cur.get("market") or {}
    if m.get("status") != "open" or len(m.get("outcomes") or []) < 2:
        return []
    ids, first = {o.get("id") for o in m["outcomes"]}, m["outcomes"][0].get("id")
    trades, series = {}, []
    for t, st in hist:
        if now - t > window:
            continue
        sm = st.get("market") or {}
        if sm.get("id") == m.get("id"):
            p = next((o.get("price") for o in sm.get("outcomes") or [] if o.get("id") == first), None)
            if isinstance(p, (int, float)):
                series.append(p)
        for tr in st.get("trades") or []:
            if tr.get("outcome_id") in ids:
                trades[tr.get("id")] = tr
    people = [tr for tr in trades.values() if not tr.get("is_bot") and tr.get("source") != "api"
              and (lambda c: c is not None and now - c <= window)(_ts(tr.get("created_at")))]
    gold = sum(abs(tr.get("cost") or 0) for tr in people)
    why = []
    if len(people) >= BUSY_TRADES:
        why.append(f"{len(people)} bets in 10 min")
    elif gold >= BUSY_GOLD:
        why.append(f"{int(gold):,} gold bet in 10 min")
    if series and max(series) - min(series) >= SWING:
        why.append(f"odds swung {round(100 * (max(series) - min(series)))} points")
    return why


# Whether the stream may show Battleground at all, whose games it features (only those), and whose it
# never does (live or replay, nor the desk's bets): stream-config.json in the store ({"battleground":
# true, "notable": ["AWBW username", ...], "min_rating": 1500, "skip": [...]}), read at most once a
# minute, so it changes without a deploy. Off when absent.
# The skip list itself is never served: only whether a given game is skipped.
STREAM_CONFIG = {"at": 0.0, "doc": {}}


async def stream_config(hub):
    if time.time() - STREAM_CONFIG["at"] > 60:
        STREAM_CONFIG["at"] = time.time()
        try:
            raw = await asyncio.get_running_loop().run_in_executor(None, hub.store.read, "stream-config.json")
            d = json.loads(raw or "{}")
            STREAM_CONFIG["doc"] = d if isinstance(d, dict) else {}
        except Exception as e:
            log("stream config: unreadable:", e)
    d = STREAM_CONFIG["doc"]
    mr = d.get("min_rating")
    return {"battleground": d.get("battleground") is True,
            "skip": {str(n).strip().lower() for n in d.get("skip") or [] if str(n).strip()},
            "notable": d["notable"] if isinstance(d.get("notable"), list) else NOTABLE,
            "min_rating": mr if isinstance(mr, (int, float)) else None,
            "look": "classic" if d.get("look") == "classic" else None,   # the featured game's page as it was before the council look
            # The stream's tournament mode (server/tournament_stream.py): a tournament's slug, or None.
            "tournament": d["tournament"] if isinstance(d.get("tournament"), str) and tournament.SLUG.match(d["tournament"]) else None}


def players_of(state):
    """The AWBW usernames in a Battleground state's game (its market and its board stats)."""
    m = (state or {}).get("market") or {}
    names = [p.get("username") for p in (m.get("metadata") or {}).get("players") or []]
    names += [o.get("name") for o in m.get("outcomes") or []]
    names += [p.get("username") for p in ((state or {}).get("stats") or {}).get("players") or []]
    return {str(n).strip().lower() for n in names if n}


def skipped(state, skip):
    return bool(players_of(state) & skip)


async def stream_config_json(r):
    """{"battleground": the stream may show it, "game": Battleground's game now, "skip": that game is
    one the stream never features}."""
    hub = r.app["hub"]
    cfg = await stream_config(hub)
    got = delayed(hub.hist_state, 0)
    st = got[1] if got else {}
    now = time.time()
    used = bg_used(await bg_segs(hub), now)
    why = notable(st, cfg["notable"], cfg["min_rating"]) + busy(hub.hist_state, now)
    return json_resp({"battleground": cfg["battleground"], "game": ((st.get("game") or {}).get("game_id")),
                      "skip": skipped(st, cfg["skip"]), "notable": bool(why), "why": why,
                      "share": round(used / BG_WINDOW, 4), "cap": BG_CAP,
                      "room": used + BG_SEGMENT_S <= BG_CAP * BG_WINDOW, "tournament": cfg["tournament"],
                      "feature": hub.featured.on(), "look": cfg["look"]})


async def tournament_stream_json(r):
    """What the stream's tournament mode shows (server/tournament_stream.py): {"on": false} unless
    stream-config.json names a tournament. Never asks AWBW anything itself."""
    cfg = await stream_config(r.app["hub"])
    doc = await asyncio.get_running_loop().run_in_executor(None, r.app["tourney_stream"].doc, cfg["tournament"])
    return json_resp(doc)


# The model desk's picks on a Battleground game, shown on the stream's segment without a market (Battle
# Lab opens none on Battleground games: people bet on Battleground's own). POST /stream-picks with a
# desk seat's Arena key (a bot account); GET /stream-picks.json?game=N.
STREAM_PICKS = collections.OrderedDict()   # game -> {user_id: pick}


async def stream_picks_post(r):
    book = r.app["market"].book
    rec = book.token_record((r.headers.get("Authorization") or "").removeprefix("Bearer ").strip())
    acct = book.accounts.get(rec["user"]) if rec else None
    if not acct or not acct.get("is_bot") or not acct.get("label"):
        return json_resp({"error": "a desk seat's key is needed"}, status=401)
    if (r.content_length or 0) > 2048:
        return web.Response(status=413)
    try:
        d = json.loads((await r.content.read(2049)).decode())
        game, side, price = str(d["game"]), str(d["side"])[:40], float(d["price"])
        reason = str(d.get("reason") or "")[:160]
    except (ValueError, KeyError, TypeError):
        return web.Response(status=400)
    if not game.isdigit() or not 0 <= price <= 1:
        return web.Response(status=400)
    STREAM_PICKS.setdefault(game, {})[acct["user_id"]] = {"label": acct["label"], "username": acct["username"], "side": side,
                                                         "price": price, "reason": reason, "at": time.time()}
    while len(STREAM_PICKS) > 20:
        STREAM_PICKS.popitem(last=False)
    return web.Response(status=204)


# A Battleground bettor's own short reasons for its Battleground bets, for the desk's chat lines (the
# stream reports its bets from Battleground's public trades). POST /trade-notes with the Arena key of
# the account of the same name ({market: Battleground market id, outcome, note}); GET /trade-notes.json?market=N.
TRADE_NOTES = collections.OrderedDict()   # market -> [{username, outcome, note, at}]


async def trade_notes_post(r):
    book = r.app["market"].book
    rec = book.token_record((r.headers.get("Authorization") or "").removeprefix("Bearer ").strip())
    acct = book.accounts.get(rec["user"]) if rec else None
    if not acct:
        return json_resp({"error": "a key is needed"}, status=401)
    if (r.content_length or 0) > 1024:
        return web.Response(status=413)
    try:
        d = json.loads((await r.content.read(1025)).decode())
        mid, outcome, note = int(d["market"]), str(d["outcome"])[:40], " ".join(str(d["note"]).split())[:120]
    except (ValueError, KeyError, TypeError):
        return web.Response(status=400)
    notes = TRADE_NOTES.setdefault(mid, [])
    notes.append({"username": acct["username"], "outcome": outcome, "note": note, "at": time.time()})
    del notes[:-50]
    while len(TRADE_NOTES) > 20:
        TRADE_NOTES.popitem(last=False)
    return web.Response(status=204)


async def trade_notes_json(r):
    try:
        mid = int(r.query.get("market", ""))
    except ValueError:
        return json_resp({"notes": []})
    return json_resp({"notes": TRADE_NOTES.get(mid, [])})


async def stream_picks_json(r):
    return json_resp({"picks": list(STREAM_PICKS.get(str(r.query.get("game", "")), {}).values())})


async def campaign_run(r):
    """A won campaign run to the leaderboard: replayed by libaw, kept only if it is a win on the
    claimed day (server/campaign_board.py)."""
    if (r.content_length or 0) > campaign_board.MAX_BODY:
        return web.Response(status=413)
    body = await r.content.read(campaign_board.MAX_BODY + 1)
    status, reply = await r.app["board"].submit(body)
    return json_resp(reply, status=status)


async def campaign_board_json(r):
    top = await r.app["board"].top(r.query.get("mission", "hard-rain"))
    if top is None:
        raise web.HTTPNotFound()
    return json_resp({"mission": r.query.get("mission", "hard-rain"), "entries": top}, headers={"Cache-Control": "public, max-age=5"})


async def start_stats(app):
    # Visitors' counts, from requests to this instance: flushed on every instance (a deposed one's
    # writes are refused, and it soon has no requests).
    async def loop():
        while True:
            await asyncio.sleep(campaign_stats.FLUSH_S)
            for flush in (app["cstats"].flush, app["analytics"].flush, app["votes"].flush):
                try:
                    await asyncio.get_running_loop().run_in_executor(None, flush)
                except lease.Fenced:
                    pass
                except Exception as e:
                    log("stats: flush failed:", type(e).__name__, e)
    app["stats_task"] = asyncio.create_task(loop())
    tw_id, tw_secret = os.environ.get("TWITCH_CLIENT_ID"), os.environ.get("TWITCH_CLIENT_SECRET")
    app["twitch_task"] = None
    if tw_id and tw_secret and app.get("background_on"):
        tv = analytics.TwitchViewers(tw_id, tw_secret)

        async def twitch_loop():
            async with ClientSession(timeout=ClientTimeout(total=20)) as http:
                while True:
                    try:
                        n = await tv.viewers(http)
                        await asyncio.get_running_loop().run_in_executor(None, app["analytics"].twitch_sample, n)
                    except asyncio.CancelledError:
                        raise
                    except Exception as e:   # never the token or secret: the error names the HTTP status only
                        log("analytics: twitch poll failed:", type(e).__name__, str(e)[:120])
                    await asyncio.sleep(analytics.TWITCH_POLL_S)
        app["leader"].job("twitch", twitch_loop)   # polls Twitch and writes the store: the lease holder only


async def stop_stats(app):
    app["stats_task"].cancel()
    try:
        await asyncio.get_running_loop().run_in_executor(None, app["cstats"].flush)
    except lease.Fenced:
        pass
    await asyncio.get_running_loop().run_in_executor(None, app["analytics"].flush)


async def board_json(r):
    hub = r.app["hub"]
    d = delay_of(r)
    if d:   # the board as viewers had it d s ago (the stream's delayed Battleground view)
        got = delayed(hub.hist_board, d)
        if not got:
            return json_resp({"none": True, "delay": d, "awbw": hub.awbw()})
        t, doc = got
        return json_resp({**doc, "age": round(time.time() - d - t, 1), "delay": d, "awbw": hub.awbw()})
    return json_resp({**hub.shown, "age": hub.board_age(), "clock": hub.clock(), "awbw": hub.awbw()})


async def bg_state_json(r):
    """Battleground's state as the relay heard it ?delay=S s ago (the stream's delayed view); {} if
    it has none that old."""
    got = delayed(r.app["hub"].hist_state, delay_of(r))
    if not got:
        return json_resp({"delay": delay_of(r)})
    cfg = await stream_config(r.app["hub"])
    # A fog game: Battleground's board figures (funds, units, army value, properties) cut to what a spectator
    # sees, unless the relay has AWBW's word that it's over ("fog_replay": nothing hidden any more).
    st, gid = got[1], ((got[1].get("game") or {}).get("game_id"))
    if (st.get("stats") or {}).get("fog") and fog_finished(r.app["hub"], gid):
        return json_resp({**st, "fog_replay": True, "delay": delay_of(r), "skip": skipped(st, cfg["skip"])})
    return json_resp({**fog_view.bg_state(st), "delay": delay_of(r), "skip": skipped(st, cfg["skip"])})


def EXHIBITION_ONLY_ENV():
    return os.environ.get("EXHIBITION_ONLY") == "1"


def lobby_fetch(app):
    """One AWBW current-games page, politely (the relay's User-Agent); a 429 or any error raises."""
    async def fetch(url):
        if not app["leader"].may_write():
            raise RuntimeError("deposed relay: no AWBW requests")
        http = await app["live"].session()
        async with http.get(url, headers={"User-Agent": relay.UA}) as res:
            if res.status != 200:
                raise RuntimeError(f"AWBW {res.status}")
            return await res.text()
    return fetch


async def live_suggestions_json(r):
    """Games being played now that the Spectate page suggests (server/suggest.py, server/lobby.py)."""
    hub, lb = r.app["hub"], r.app["lobby"]
    games = await lb.current()
    for g in games:
        r.app["maps"].learn(g.get("map"), g.get("map_id"))
    skip = [hub.board.get("game")] if hub.board.get("game") else []
    d = suggest.doc(hub.board, hub.bg_meta, hub.exhibition, hub.exhibition_age(), [lobby.card(g) for g in lobby.pick(games, 8, skip)])
    d["listed_at"] = int(lb.at) or None
    return web.json_response(d, headers={"Cache-Control": "public, max-age=30"})


async def map_credit_json(r):
    """A map's credit ({"id", "name", "author", "url"}, or {} for a map that isn't AWBW's): ?id=N or ?name=X."""
    mid = r.query.get("id", "")
    c = await r.app["maps"].credit(int(mid) if mid.isdigit() else None, r.query.get("name"))
    return web.json_response(c or {}, headers={"Cache-Control": f"public, max-age={86400 if c else 300}"})


async def recaps_json(r):
    kind = r.query.get("kind")
    return json_resp(r.app["hub"].recaps.doc(kind if kind in ("battleground", "arena") else None))


async def replay_json(r):
    """A Battleground game's whole-game replay (libaw game storyboard), gzipped as stored."""
    data = await asyncio.get_running_loop().run_in_executor(None, r.app["hub"].replays.read, str(r.query.get("id") or "")[:40])
    if not data:
        raise web.HTTPNotFound()
    return web.Response(body=data, content_type="application/json",
                        headers={"Content-Encoding": "gzip", "Cache-Control": "public, max-age=600"})


async def recap_preview(r):
    """A recap's map preview (server/previews.py): its day-1 board, a PNG one pixel a tile."""
    rid = str(r.match_info.get("rid", ""))[:40]
    data = await asyncio.get_running_loop().run_in_executor(None, r.app["hub"].previews.get, rid)
    if not data:
        raise web.HTTPNotFound()
    return web.Response(body=data, content_type="image/png", headers={"Cache-Control": "public, max-age=604800, immutable"})


async def awbw_replay(r):
    """Any finished AWBW game's replay, by id (server/awbw_games.py): the game storyboard, or
    202 while it's fetched, or why it can't be shown."""
    status, body = await r.app["awbw"].lookup(r.match_info.get("gid", ""))
    if status == 200:
        r.app["lobby"].ended(r.match_info.get("gid", ""))   # a listed game that's over: the list refreshes
        # The mirror's copy never changes; a relay copy with turns missing gives way to it later.
        age = 86400 if getattr(body, "final", True) else 300
        return web.Response(body=bytes(body), content_type="application/json",
                            headers={"Content-Encoding": "gzip", "Cache-Control": f"public, max-age={age}"})
    return web.json_response(body, status=status, headers={"Cache-Control": "no-store"})


class LiveViewer:
    def __init__(self, ws, history=False):
        self.ws = ws
        self.history = history   # its page takes past turns as they fill in ("fill")

    async def send(self, msg):
        await self.ws.send_str(msg)

    async def close(self):
        await self.ws.close()


async def awbw_live(r):
    """An AWBW game in progress, live (server/live_games.py): one AWBW connection per game for
    everyone watching it, open while anyone is."""
    gid = r.match_info.get("gid", "")
    ws = web.WebSocketResponse(heartbeat=30)
    await ws.prepare(r)
    if not r.app["leader"].may_write():   # deposed: AWBW is followed by the current revision only
        await say_reconnect(ws)
        return ws
    if not awbw_games.GID.fullmatch(gid):
        await ws.send_str(json.dumps({"type": "error", "code": "bad_id", "message": "That isn’t an AWBW game id."}))
        await ws.close()
        return ws
    gid = str(int(gid))
    if await asyncio.get_running_loop().run_in_executor(None, r.app["awbw"].available, gid):
        await ws.send_str(json.dumps({"type": "finished"}))   # its replay is ready: /awbw-replay/GAME.json
        await ws.close()
        return ws
    live, viewer = r.app["live"], LiveViewer(ws, r.query.get("history") == "1")
    try:
        f = live.join(gid, viewer)
    except live_games.Refused as e:
        await ws.send_str(json.dumps(live_games.refusal(e)))   # why it isn't followed, never a silent close
        await ws.close()
        return ws
    try:
        await f.welcome(viewer)
        async for _ in ws:
            pass   # viewers have nothing to say
    finally:
        live.leave(f, viewer)
    return ws


async def recap_play(r):
    """One play of a Short: counted once an hour per address (kept in memory only), no cookies."""
    addr = (r.headers.get("X-Forwarded-For") or r.remote or "").split(",")[0].strip()
    n = r.app["hub"].recaps.play(str(r.query.get("id") or "")[:80], addr)
    return json_resp({"plays": n})


async def commentary_json(r):
    return json_resp(r.app["hub"].cast.doc())


async def exhibition_json(r):
    hub = r.app["hub"]
    return json_resp({**hub.exhibition, "age": hub.exhibition_age(), "moved_s": hub.exhibition_moved_s()})


async def recaps_backfill(r):
    """Lists a finished Arena game the recaps missed, from its turns kept in the store (server/recaps.py):
    {"game": N, "label"?: "Playtest", "finished"?: ISO time, "short"?: false for its replay only}.
    The Arena feed's bearer token; 404 without EXHIBITION_TOKEN."""
    if not EXHIBITION_TOKEN:
        raise web.HTTPNotFound()
    if not hmac.compare_digest(r.headers.get("Authorization", "").encode(), f"Bearer {EXHIBITION_TOKEN}".encode()):
        return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
    try:
        d = await r.json()
        game = int(d["game"])
        finished = d.get("finished")
        if finished is not None and recaps.parse_time(finished) is None:
            raise ValueError("finished")
    except Exception:
        return web.json_response({"ok": False, "error": "game (a number) is needed; finished is an ISO time"}, status=400)
    queued = r.app["hub"].recaps.enqueue("arena", game, at=time.time() - recaps.WAIT, label=str(d.get("label") or "")[:40] or None,
                                         finished=finished, short=d.get("short") is not False)
    return json_resp({"ok": True, "queued": queued})


async def exhibition_ingest(r):
    """A pushed external game feed: one event per line, bearer token. 404 without EXHIBITION_TOKEN."""
    if not EXHIBITION_TOKEN:
        raise web.HTTPNotFound()
    got = r.headers.get("Authorization", "")
    if not hmac.compare_digest(got.encode(), f"Bearer {EXHIBITION_TOKEN}".encode()):
        return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
    body = await r.text()
    hub = r.app["hub"]
    used = n = 0
    for line in body.splitlines():
        if line.strip():
            n += 1
            used += await hub.exhibition_data(line)
    return json_resp({"ok": True, "events": n, "used": used})


async def featured_ingest(r):
    """The featured game's feed (server/featured.py), one event a line, with the exhibition feed's token."""
    if not EXHIBITION_TOKEN:
        raise web.HTTPNotFound()
    if not hmac.compare_digest(r.headers.get("Authorization", "").encode(), f"Bearer {EXHIBITION_TOKEN}".encode()):
        return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
    f, loop, used, errors = r.app["hub"].featured, asyncio.get_running_loop(), 0, []
    body = await r.text()
    async with r.app["featured_lock"]:
        for line in body.splitlines():
            if not line.strip():
                continue
            try:
                m = json.loads(line)
                used += bool(isinstance(m, dict) and await f.take(m, lambda fn, *a: loop.run_in_executor(None, fn, *a)))
            except Exception as e:   # a turn libaw can't draw: the last board stands
                log("featured:", type(e).__name__, str(e)[:200])
                errors.append(str(e)[:200])
    return json_resp({"ok": not errors, "used": used, "errors": errors, "on": f.on() is not None, "have": f.have()})


async def featured_json(r):
    return json_resp(r.app["hub"].featured.doc())


async def featured_turns_json(r):
    return json_resp({"turns": r.app["hub"].featured.last_round()})


def exhibition_game(hub):
    """The exhibition game so far: every turn's last board the relay kept, as a libaw game storyboard."""
    ex = hub.exhibition or {}
    turns = [hub.exhibition_turns[t] for t in sorted(hub.exhibition_turns)]
    if ex.get("none") or not turns:
        return {"format": "libaw-game", "turns": [], "meta": {"game": ex.get("game")}}
    last = turns[-1]
    found = recaps.brains(turns)
    players = recaps.with_brains(suggest._players(last), found)
    return {"format": "libaw-game", "turns": turns,
            "meta": {"game": last.get("game"), "map": (last.get("exhibition") or {}).get("map"),
                     "map_credit": recaps.map_credit(turns), "players": players,
                     "day": last.get("day"), "size": suggest._size(last), "over": bool(last.get("over"))}}


async def exhibition_game_json(r):
    """/exhibition-game.json, gzipped (a long game's turns run to megabytes as JSON). The gzip is
    kept until the game moves on (a new turn or step), so many viewers cost one."""
    import gzip
    hub = r.app["hub"]
    ex = hub.exhibition or {}
    key = (ex.get("game"), ex.get("turn"), len(ex.get("steps") or []), bool(ex.get("over")), len(hub.exhibition_turns))
    cached = getattr(hub, "_exgame", None)
    if not cached or cached[0] != key:
        doc = exhibition_game(hub)
        data = await asyncio.get_running_loop().run_in_executor(None, lambda: gzip.compress(json.dumps(doc, separators=(",", ":")).encode(), 6))
        cached = hub._exgame = (key, data)
    return web.Response(body=cached[1], content_type="application/json",
                        headers={"Content-Encoding": "gzip", "Cache-Control": "no-store"})


def exhibition_diplomacy(data):
    """A diplomacy entry in an exhibition feed event (a chat line with "kind": "diplomacy"), or None."""
    if not data or '"diplomacy"' not in data:
        return None
    try:
        m = json.loads(data)
    except ValueError:
        return None
    if not isinstance(m, dict) or m.get("type") != "chat":
        return None
    return diplomacy.entry(m.get("line"))


async def exhibition_diplomacy_json(r):
    """/exhibition-diplomacy.json[?game=G][&after=SEQ]: a game's diplomacy (the newest game without
    one), every message public, private ones with their recipients; ?games=1 lists the games."""
    log_ = r.app["hub"].diplomacy
    if r.query.get("games"):
        return json_resp(log_.games_doc(), headers={"Access-Control-Allow-Origin": "*"})
    try:
        after = int(r.query.get("after", "0"))
    except ValueError:
        after = 0
    game = r.query.get("game") or None
    if game is not None and not re.fullmatch(r"\d{1,20}", game):
        raise web.HTTPBadRequest()
    if game is None:   # the stream's chat follows the game the stream shows
        game = r.app["hub"].featured.on()
    doc = await asyncio.get_running_loop().run_in_executor(None, log_.doc, game, after)
    return json_resp(doc, headers={"Access-Control-Allow-Origin": "*"})


async def exhibition_council_json(r):
    """/exhibition-council.json[?game=G][&brief=1][&have=REV]: a game's law book (server/council.py), {"none": true} without
    one. No game: the featured one's, else the newest. brief: the open vote and the newest law only. have: the rev the page
    already shows; the same one answers {"same": true}."""
    books, game, run = r.app["hub"].council, r.query.get("game") or None, asyncio.get_running_loop().run_in_executor
    if game is not None and not re.fullmatch(r"[0-9]{1,12}", game):
        raise web.HTTPBadRequest()
    game = int(game) if game else r.app["hub"].featured.on()
    d = await run(None, books.doc, game)
    if d.get("none") and "game" not in r.query:
        d = await run(None, books.doc, None)
    if not d.get("none"):
        if r.query.get("have") == str(d["rev"]):
            d = {"game": d["game"], "rev": d["rev"], "same": True}
        elif r.query.get("brief"):
            d = council.brief(d)
    resp = json_resp(d)
    resp.enable_compression()
    return resp


async def exhibition_chat_json(r):
    hub = r.app["hub"]
    return json_resp({"game": hub.exhibition.get("game"), "lines": hub.exhibition_chat})


async def exhibition_reels_json(r):
    hub = r.app["hub"]
    return json_resp({"game": hub.exhibition.get("game"), "cards": [hub.exhibition_reels[t][0] for t in sorted(hub.exhibition_reels)]})


async def exhibition_reel_json(r):
    hub = r.app["hub"]
    try:
        card, sb = hub.exhibition_reels[int(r.query.get("turn", ""))]
    except (ValueError, KeyError):
        raise web.HTTPNotFound()
    return json_resp({**sb, "card": card})


async def exhibition_lb_json(r):
    return json_resp(r.app["hub"].exhibition_lb or relay.EMPTY_LEADERBOARD)


async def season_json(r):
    return json_resp(r.app["hub"].season.doc())


async def healthz(r):
    hub = r.app["hub"]
    ld = r.app["leader"]
    # Whoever answers here is the instance that gets the traffic: it must also be the one doing the background work.
    leads = ld.not_leading_s() <= lease.ALARM
    problems = [] if leads else [f"the instance serving traffic hasn't held the lease for {ld.not_leading_s():.0f} s"]
    if ld.leading():
        problems += [p for p in (hub.board_problem(), hub.recaps.problem()) if p]
    r_ = json_resp({"ok": not problems and all(not t.done() for t in ld.tasks.values()),
                      **({"problem": "; ".join(problems)} if problems else {}), "leader": ld.doc(), "heard_s": round(time.time() - hub.heard) if hub.heard else None,
                      "board_s": round(time.time() - hub.board_at) if hub.board_at else None, "viewers": len(hub.clients),
                      "season_markets": len(hub.season.ids), **({"league": r.app["league"].health()} if r.app["league"].public_on or r.app["league"].games_on else {}), "live": r.app["live"].doc()})
    if problems:
        r_.set_status(503)
    return r_


async def water_json(r):
    return web.FileResponse(WEB / "awbw-water.json", headers={"Cache-Control": "public, max-age=86400"})


async def sound_js(r):
    return web.FileResponse(WEB / "sound.js", headers={"Cache-Control": "no-cache"})


def page_file(name, ctype=None):
    async def h(r):
        return web.FileResponse(WEB / name, headers={"Cache-Control": "no-cache", **({"Content-Type": ctype} if ctype else {})})
    return h


async def arena_redirect(r):
    raise web.HTTPMovedPermanently("/arena" + (f"?{r.query_string}" if r.query_string else ""))


async def favicon(r):
    return web.FileResponse(WEB / "favicon.svg", headers={"Cache-Control": "public, max-age=86400"})


async def config_js(r):
    """Same-origin runs (local): the relay is this server, and which game it follows if not Battleground's."""
    return web.Response(text=f"window.BATTLE_LAB_RELAY = '';\nwindow.BATTLE_LAB_GAME = {json.dumps(OWN_GAME)};\n", content_type="application/javascript",
                        headers={"Cache-Control": "no-cache"})


@web.middleware
async def cors(request, handler):
    """The page is served from elsewhere (Vercel): let it read the board and the season."""
    if request.path != "/health" and not request.path.startswith("/playtest/hosted/"):   # that one is our own referee's, whoever has the traffic
        request.app["leader"].saw_request()   # which instance has the traffic (server/lease.py)
    resp = await handler(request)
    if request.path.endswith(".json") or request.path == "/health" or request.path.startswith(("/practice/bot/", "/practice/count", "/stream-mode", "/stream-picks", "/campaign/run", "/analytics/", "/music/vote", "/market/v1/", "/market/preview/v1/", "/market/agent/", "/tournament/")):
        resp.headers["Access-Control-Allow-Origin"] = "*"
        if request.method == "OPTIONS":
            resp.headers["Access-Control-Allow-Methods"] = "POST, GET, DELETE, OPTIONS"
            resp.headers["Access-Control-Allow-Headers"] = "Content-Type, Authorization"
    return resp


# A rated arena season's public files (libaw-arena docs/seasons.md), kept in the store under
# arena-season/SEASON/ by the season runner: results.json and standings.json, each game's replay
# (games/GID.json: a libaw game storyboard, stored gzipped) and each sealed seat's signed transcript
# with the attestation keys it was checked against (transcripts/GID-SEAT.json, GID.jwks.json), and
# each such game's referee record (records/GID.json), which libaw-arena's `arena rerun` replays.
SEASON_ID = re.compile(r"^[0-9a-z-]{1,16}$")
SEASON_FILE = re.compile(r"^(?:(?:games|records)/[0-9]{1,12}\.json|transcripts/[0-9]{1,12}(?:-[0-9]{1,2}|\.jwks)\.json|(?:results|standings)\.json)$")


async def arena_season(r):
    season, name = r.match_info["season"], r.match_info["name"]
    if not SEASON_ID.match(season) or not SEASON_FILE.match(name):
        raise web.HTTPNotFound()
    store = r.app["hub"].store
    data = await asyncio.get_running_loop().run_in_executor(None, store.read_bytes, f"arena-season/{season}/{name}")
    if data is None:
        raise web.HTTPNotFound()
    headers = {"Cache-Control": "public, max-age=60" if name in ("results.json", "standings.json") else "public, max-age=86400"}
    if data[:2] == b"\x1f\x8b":
        headers["Content-Encoding"] = "gzip"
    return web.Response(body=data, content_type="application/json", headers=headers)


async def to_campaign(r):
    """The old Practice address: the Campaign page, with the query kept (e.g. map=editor)."""
    raise web.HTTPFound("/campaign" + (f"?{r.query_string}" if r.query_string else ""))


async def index(r):
    return web.FileResponse(WEB / "index.html", headers={"Cache-Control": "no-cache"})


def house_model():
    """The House's win probabilities for an Arena board (server/house.py), or None if it isn't there."""
    try:
        import house
        units = json.loads((LIBAW_WEB / "data/units.json").read_text())
        terrain = json.loads((LIBAW_WEB / "data/terrain.json").read_text())
    except Exception as e:
        log("market: no House model:", type(e).__name__, e)
        return None
    return lambda board: house.win_probs(board, units, terrain)


def house_features():
    """house.team_features for a board (each side's army value, funds, properties), or None."""
    try:
        import house
        units = json.loads((LIBAW_WEB / "data/units.json").read_text())
        terrain = json.loads((LIBAW_WEB / "data/terrain.json").read_text())
    except Exception as e:
        log("tournament stream: no board figures:", type(e).__name__, e)
        return None
    return lambda board: house.team_features(board, units, terrain)


def tournament_fetch(app):
    """One replay-API request for a tournament game, through the live games' pacer and session."""
    async def fetch(payload):
        live = app["live"]
        if time.time() < live.cool_until:
            raise tournament.RateLimited()
        http = await live.session()
        async def go():
            async with http.post(relay.AWBW_REPLAY, json=payload, headers=live_games.HEADERS) as r:
                if r.status == 429:
                    raise tournament.RateLimited()
                r.raise_for_status()
                return await r.json(content_type=None)
        return await live.pacer.run("awbw.amarriner.com", go)
    return fetch


def tournament_page(app):
    """One GET of an AWBW page (a tournament game's waiting page), through the live games' pacer and session."""
    async def fetch(url):
        live = app["live"]
        if time.time() < live.cool_until:
            raise tournament.RateLimited()
        http = await live.session()
        async def go():
            async with http.get(url, headers={"User-Agent": live_games.HEADERS["User-Agent"]}) as r:
                if r.status == 429:
                    raise tournament.RateLimited()
                r.raise_for_status()
                return await r.text(errors="replace")
        return await live.pacer.run("awbw.amarriner.com", go)
    return fetch


def make_app(store=None, background=True):
    app = web.Application(middlewares=[cors], client_max_size=INGEST_MAX)
    raw = store or make_store(os.environ.get("STORE", str(ROOT / "var")))
    # The lease (server/lease.py): on Cloud Run (K_REVISION), background jobs run only on its holder, and an
    # instance deposed by a newer revision stops them, refuses store writes and AWBW requests, and sends its
    # viewers away. LEASE=0 turns it off (then this process always leads, as a local run does).
    rev = os.environ.get("K_REVISION") if background and os.environ.get("LEASE", "1") != "0" else None
    app["leader"] = lease.Leader(raw, revision=rev, log=log)
    app["leader"].on_deposed.append(lambda: on_deposed(app))
    app["leader"].on_stranded.append(lambda: os.kill(os.getpid(), signal.SIGTERM))   # aiohttp closes down; Cloud Run starts another
    app["hub"] = Hub(lease.FencedStore(raw, app["leader"].may_write))
    app["awbw"] = awbw_games.AwbwGames(app["hub"].store, BIN, replays=app["hub"].replays)
    app["maps"] = map_credit.MapCredit(app["hub"].store, app["awbw"].fetch_map_info)
    app["live"] = live_games.LiveGames(app["hub"].store, app["hub"].replays, BIN, on_finished=app["awbw"].ended)
    app.on_cleanup.append(lambda a: a["live"].close())
    app["awbw"].pacer.fence = app["live"].pacer.fence = app["leader"].may_write
    app["lobby"] = lobby.Lobby(fetch=None if EXHIBITION_ONLY_ENV() else lobby_fetch(app))
    app["live"].on_over = app["lobby"].ended
    app.router.add_get("/ws", ws_handler)
    app.router.add_get("/board.json", board_json)
    app.router.add_get("/season.json", season_json)
    app.router.add_get("/commentary.json", commentary_json)
    app.router.add_get("/recaps.json", recaps_json)
    app.router.add_get("/map-credit.json", map_credit_json)
    app.router.add_get("/live-suggestions.json", live_suggestions_json)
    app.router.add_post("/recap-play.json", recap_play)
    app.router.add_get("/replay.json", replay_json)
    app.router.add_get("/recap-preview/{rid}.png", recap_preview)
    app.router.add_get("/awbw-replay/{gid}.json", awbw_replay)
    app.router.add_get("/awbw-live/{gid}", awbw_live)
    app.router.add_get("/exhibition.json", exhibition_json)
    app.router.add_get("/exhibition-chat.json", exhibition_chat_json)
    app.router.add_get("/exhibition-diplomacy.json", exhibition_diplomacy_json)
    app.router.add_get("/exhibition-council.json", exhibition_council_json)
    app.router.add_get("/exhibition-game.json", exhibition_game_json)
    app.router.add_get("/exhibition-leaderboard.json", exhibition_lb_json)
    app.router.add_get("/exhibition-reels.json", exhibition_reels_json)
    app.router.add_get("/exhibition-reel.json", exhibition_reel_json)
    app.router.add_post("/exhibition/ingest", exhibition_ingest)
    app["featured_lock"] = asyncio.Lock()
    app.router.add_post("/featured/ingest", featured_ingest)
    app.router.add_get("/featured.json", featured_json)
    app.router.add_get("/featured-turns.json", featured_turns_json)
    app.router.add_post("/recaps/backfill", recaps_backfill)
    app.router.add_get("/arena-season/{season}/{name:.+}", arena_season)
    # The Arena Market (server/market.py): play-money bets on the Arena game, Battleground's API under /market.
    # MARKET_BOOK=0: the plain market maker, no order book (docs/market-orderbook.md); on by default.
    app["hub"].market = market.Market(app["hub"].store, house=house_model(), log=log, book_on=os.environ.get("MARKET_BOOK", "1") != "0")
    market.routes(app, app["hub"].market, log=log)
    # The order book's preview market (its own accounts and gold, /market/preview/v1): retired now that
    # the market above has the book; MARKET_PREVIEW=1 brings it back.
    if os.environ.get("MARKET_PREVIEW", "0") == "1":
        app["hub"].market_preview = market.Market(app["hub"].store, house=house_model(), log=log, name="market-preview", book_on=True)
        market.routes(app, app["hub"].market_preview, log=log, prefix="/market/preview", target="preview")
    hosted_bot.routes(app)
    app["cstats"] = campaign_stats.CampaignStats(app["hub"].store, log=log)
    app.router.add_post("/practice/count", practice_count)
    app.router.add_route("OPTIONS", "/practice/count", lambda r: web.Response(status=204))
    endless = {f.stem for f in (ROOT / "web" / "music" / "cc0").glob("endless-*.mp3")} or None
    app["votes"] = track_votes.TrackVotes(app["hub"].store, tracks=endless, log=log)
    app.router.add_post("/music/vote", music_vote)
    app.router.add_route("OPTIONS", "/music/vote", lambda r: web.Response(status=204))
    app.router.add_get("/music/votes.json", music_votes_json)
    app["analytics"] = analytics.Analytics(app["hub"].store, log=log)
    app["background_on"] = background
    app.router.add_post("/analytics/visit", analytics_visit)
    app.router.add_route("OPTIONS", "/analytics/visit", lambda r: web.Response(status=204))
    app.router.add_get("/analytics/summary", analytics_summary)
    app.router.add_route("OPTIONS", "/analytics/summary", lambda r: web.Response(status=204))
    app.router.add_get("/stats/traffic", page_file("traffic.html"))
    app.router.add_get("/visit.js", page_file("visit.js"))
    app["board"] = campaign_board.Board(app["hub"].store, campaign_board.replay_verifier(BIN), log=log)
    app.router.add_post("/stream-mode", stream_mode_post)
    app.router.add_route("OPTIONS", "/stream-mode", lambda r: web.Response(status=204))
    app.router.add_get("/stream-mode.json", stream_mode_json)
    app.router.add_get("/bg-state.json", bg_state_json)
    app.router.add_get("/stream-config.json", stream_config_json)
    app.router.add_post("/stream-picks", stream_picks_post)
    app.router.add_route("OPTIONS", "/stream-picks", lambda r: web.Response(status=204))
    app.router.add_get("/stream-picks.json", stream_picks_json)
    app.router.add_post("/trade-notes", trade_notes_post)
    app.router.add_get("/trade-notes.json", trade_notes_json)
    app.router.add_post("/campaign/run", campaign_run)
    app.router.add_route("OPTIONS", "/campaign/run", lambda r: web.Response(status=204))
    app.router.add_get("/campaign/board.json", campaign_board_json)
    app.router.add_get("/campaign/leaderboard", page_file("leaderboard.html"))
    app.router.add_get("/board.js", page_file("board.js"))
    # Map playtests (server/playtest.py, /maps/playtest): bots play a set on an AWBW map; requests need
    # Twitch sign-in (server/twitch_session.py), whose form stays off until requests are opened (the
    # callback must be registered in the Twitch app first): requests open when the store's
    # playtest/signin.json is {"open": true}.
    tw_id, tw_secret = os.environ.get("TWITCH_CLIENT_ID"), os.environ.get("TWITCH_CLIENT_SECRET")
    session = twitch_session.setup(app, app["market_secret"], tw_id, tw_secret, log=log)
    try:
        terrain = json.loads((LIBAW_WEB / "data/terrain.json").read_text())
        co_table = json.loads((LIBAW_WEB / "data/cos.json").read_text())
        unit_table = json.loads((LIBAW_WEB / "data/units.json").read_text())
        cos = list(co_table)
    except (OSError, ValueError):
        terrain, cos, co_table, unit_table = {}, ["Andy"], {}, {}
    app["playtest"] = playtest.Playtests(app["hub"].store, BIN, fetch_map=app["awbw"].fetch_map_info, terrain=terrain, cos=cos, log=log, units=unit_table)
    app["playtest"].load()
    # Outside bots, credits and the monthly compute cap (server/playtest_bots.py, docs/playtest-bots.md).
    ptb = playtest_bots.Registry(app["hub"].store, playtest.FUNDS, app["playtest"].cos, playtest.MAX_SIDE, playtest.MAX_AREA, log=log)
    ptb.load()
    app["playtest"].bots = ptb
    app["playtest"].credits = playtest_bots.Credits(app["hub"].store)
    app["playtest"].budget = playtest_bots.Budget(app["hub"].store)
    app["playtest_runner"] = playtest_bots.HostedRunner(app["playtest"], ptb, BIN, int(os.environ.get("PORT", "8080")), None,
                                                        playtest_bots.Tokens(), terrain, unit_table, co_table, log=log)
    app["playtest_runner"].listen_to(app["leader"].heard)
    proof_games.routes(app)     # before the bot API's
    playtest_bots.routes(app, ptb, app["playtest"].credits, worker_token=EXHIBITION_TOKEN, runner=app["playtest_runner"], session=session)
    app["playtest"].runner = app["playtest_runner"]   # outside seats in workers' games (POST /playtest/work/act)
    # The Arena's games from playtests (server/arena_schedule.py): small bot vs bot sets on featurable maps and
    # the Arena's pool, claimed only by the Arena runner; off until the operator turns it on.
    app["arena_schedule"] = arena_schedule.Arena(app["playtest"], ptb, log=log)
    app["arena_schedule"].load()
    arena_schedule.routes(app, app["arena_schedule"], worker_token=EXHIBITION_TOKEN)

    async def start_arena_schedule(app):
        app["leader"].job("arena-schedule", once_open(app["arena_schedule"].loop))
    app.on_startup.append(start_arena_schedule)
    # Idle playtests (server/idle_playtests.py): an outside bot that agreed to map playtests vs an in-house
    # bot, shown by the stream when nothing else waits; never Arena games, never trained on; off until
    # the operator turns it on.
    app["idle_playtests"] = idle_playtests.Idle(app["playtest"], ptb, arena=app["arena_schedule"], log=log)
    app["idle_playtests"].load()
    app["arena_schedule"].idle = app["idle_playtests"]   # the Arena's sets keep off the idle sets' maps
    idle_playtests.routes(app, app["idle_playtests"], worker_token=EXHIBITION_TOKEN)
    # The unverified ladder (server/ladder.py): off without LADDER=1.
    app["ladder"] = ladder.Ladder(app["playtest"], ptb, log=log)
    app["ladder"].load()
    app["playtest"].ladder = app["playtest_runner"].api.ladder = app["ladder"]
    ladder.routes(app, app["ladder"], worker_token=EXHIBITION_TOKEN)

    async def start_ladder(app):
        if app["ladder"].on:
            app["leader"].job("ladder", once_open(app["ladder"].loop))
    app.on_startup.append(start_ladder)
    # Practice games against our bots (server/practice.py): off without PRACTICE=1.
    app["practice"] = practice.Practice(app["playtest"], ptb, log=log)
    app["practice"].load()
    app["playtest"].practice = app["playtest_runner"].api.practice = app["practice"]
    practice.routes(app, app["practice"], worker_token=EXHIBITION_TOKEN, session=session)

    async def start_practice(app):
        if app["practice"].on:
            app["leader"].job("practice", once_open(app["practice"].loop))
    app.on_startup.append(start_practice)
    # The league of open-source and sealed bots (server/league.py): off without LEAGUE=1.
    app["league"] = league.League(app["playtest"], log=log)
    app["league"].load()
    app["playtest_runner"].api.league = app["league"]
    league.routes(app, app["league"], worker_token=EXHIBITION_TOKEN)

    # Bots their owners enter in it themselves (server/signup.py): new ones only with RANKED_SIGNUP=1.
    app["signup"] = signup.Signup(app["playtest"].store, app["playtest_runner"].api_bots, app["league"], log=log, operators=submitted_bots.operators(os.environ.get("OPERATOR_TWITCH_IDS")))
    app["signup"].load()
    app["league"].others = app["practice"].placed
    app["league"].signup = app["playtest_runner"].api.signup = app["signup"]
    signup.routes(app, app["signup"], worker_token=EXHIBITION_TOKEN)
    # The League page's feed (server/league_live.py): who is playing now, results, waiting games. Pictures: bots' profiles, once there are any.
    app["playtest"].retitle = app["league"].retitle      # a new name of one of ours (server/house_bots.py)
    app["playtest"].records.others = app["playtest_runner"].api_bots.not_ours
    app["league_live"] = league_live.Live(app["playtest"], app["league"], app["practice"], LIBAW_WEB, picture=lambda name: app["profiles"].picture(name) if "profiles" in app else None,
                                            arena=lambda: (app["hub"].exhibition, app["hub"].exhibition_at))
    league_live.routes(app, app["league_live"], worker_token=EXHIBITION_TOKEN, session=session)
    # Bots that prove their turns (server/proof_signup.py): off without PROOF_SIGNUP=1.
    app["proof_signup"] = app["playtest_runner"].api.proof_signup = proof_signup.ProofSignup(app["playtest"].store, app["playtest_runner"].api_bots, proofs.Proofs(log=log), app["signup"], log=log)
    app["proof_signup"].load()
    # Their games (server/proof_games.py): off without PROOF_GAMES=1.
    app["proof_games"] = proof_games.ProofGames(app["playtest"].store, app["playtest_runner"].api_bots, app["proof_signup"].proofs, app["proof_signup"].entered, tester=lambda bot: app["proof_signup"].tests(bot.get("account")),
                                                ready=app["playtest"].opened.is_set, may=lambda bot: app["practice"].rated(bot) or app["practice"].verified(bot), rates=app["practice"].rated, refuses=app["practice"].refuses, log=log, rated=app["practice"].add_proven)
    app["proof_games"].load()
    app["playtest_runner"].api.proven, app["playtest_runner"].api.proof_games = app["proof_games"].badge, app["proof_games"]

    async def start_proof_games(app):
        if app["proof_games"].on:
            app["leader"].job("proof-games", once_open(app["proof_games"].loop))
    app.on_startup.append(start_proof_games)

    # Bots' public pages (server/profiles.py): /bots/NAME.
    app["profiles"] = profiles.Profiles(app["playtest"], ptb, app["practice"], app["league"], app["signup"])
    profiles.routes(app, app["profiles"], worker_token=EXHIBITION_TOKEN, session=session)

    async def start_looking(app):
        app["leader"].job("source-links", once_open(app["playtest_runner"].api_bots.looking))
    app.on_startup.append(start_looking)

    async def start_league(app):
        if app["league"].on:
            app["leader"].job("league", once_open(app["league"].loop))
    app.on_startup.append(start_league)
    app["hub"].playtest_of = app["playtest"].stream_tag
    # The records change only while this relay leads, from when it has read them again (Playtests.reopen).
    pt = app["playtest"]
    pt.refresh = [ptb.load, app["arena_schedule"].load, app["idle_playtests"].load, app["ladder"].load, app["practice"].load, app["league"].load, app["signup"].load, app["proof_signup"].load, app["proof_games"].load]
    if app["leader"].enabled:
        pt.hold()

    async def close_playtests():
        app["playtest_runner"].stop()
        await pt.close()
    app["leader"].on_closing.append(close_playtests)

    def once_open(loop):
        async def run():
            await pt.opened.wait()
            await loop()
        return run

    async def start_playtests(app):
        app["leader"].job("playtest-records", pt.run_open)
    app.on_startup.append(start_playtests)

    async def start_idle_playtests(app):
        app["leader"].job("idle-playtests", once_open(app["idle_playtests"].loop))
    app.on_startup.append(start_idle_playtests)

    async def start_hosted(app):
        async def run():
            async with ClientSession(timeout=ClientTimeout(total=120)) as http:
                runner = app["playtest_runner"]
                runner.http = runner.tokens.http = http
                await runner.loop()
        app["leader"].job("playtest-hosted", run)
    app.on_startup.append(start_hosted)
    playtest.routes(app, app["playtest"], session, worker_token=EXHIBITION_TOKEN,
                    signin_ready=lambda: bool(tw_id and tw_secret) and app["playtest"].signin_flag())
    chat_plays.routes(app, app["playtest"], os.environ.get("CHAT_PLAYS_TOKEN", "").strip(), EXHIBITION_TOKEN)      # Twitch chat against a bot of the bot API: off without the token
    app.router.add_get("/maps/playtest", page_file("map-playtest.html"))
    app.router.add_get("/map-playtest.js", page_file("map-playtest.js"))
    app.router.add_get("/bots", page_file("bots.html"))     # Your bots: keys for the bot API (server/my_bots.py)
    app.router.add_get("/bots.js", page_file("bots.js"))
    app.router.add_get("/bots.css", page_file("bots.css"))
    app.router.add_get("/bots/new", page_file("bots.html"))
    app.router.add_get("/bots/{name}", page_file("bot.html"))   # one bot's profile (server/profiles.py)
    app.router.add_get("/bot.js", page_file("bot.js"))
    app.router.add_get("/versions.js", page_file("versions.js"))
    app.router.add_get("/bot-picture.js", page_file("bot-picture.js"))
    for c in ("black", "white"):
        app.router.add_get(f"/github-mark-{c}.svg", page_file(f"github-mark-{c}.svg"))
    for path in ("/ladder", "/ladder/{name}", "/ladder/season/{season}"):
        app.router.add_get(path, page_file("ladder.html"))
    app.router.add_get("/ladder.js", page_file("ladder.js"))
    for path in ("/league", "/league/{id}", "/league/season/{season}"):
        app.router.add_get(path, page_file("league.html"))
    for f in ("league.js", "league-home.js", "board-picture.js", "badges.js"):
        app.router.add_get("/" + f, page_file(f))
    # Win-chance models (server/predict.py, /predict, unlisted): the nightly scoring's results, and uploads
    # by Twitch sign-in, open when playtest requests are (the same sign-in).
    app["predict"] = predict.Predict(app["hub"].store, log=log)
    app["predict"].load()
    predict.routes(app, app["predict"], session, worker_token=EXHIBITION_TOKEN,
                   signin_ready=lambda: bool(tw_id and tw_secret) and app["playtest"].signin_flag())
    app.router.add_get("/predict", page_file("predict.html"))
    app.router.add_get("/predict.js", page_file("predict.js"))
    # Tournaments (server/tournament.py, /t/SLUG, unlisted): a round robin's schedule, standings and AWBW games;
    # TOURNAMENT_KEY (a secret) lets the operator set each game's AWBW id.
    app["tournaments"] = tournament.Tournaments(app["hub"].store, fetch=None if EXHIBITION_ONLY_ENV() else tournament_fetch(app),
                                                fetch_page=None if EXHIBITION_ONLY_ENV() else tournament_page(app),
                                                key=os.environ.get("TOURNAMENT_KEY", "").strip() or None)
    app["tournaments"].get_map = app["playtest"].map_info   # the dialog's map picture: AWBW's map_info, once a map
    tournament.routes(app, app["tournaments"])
    feats = house_features()
    app["tourney_stream"] = tournament_stream.TournamentStream(app["tournaments"], app["live"], features=feats, odds=house_model())
    app.router.add_get("/tournament-stream.json", tournament_stream_json)
    app.router.add_get("/t/{slug}", page_file("tournament.html"))
    app.router.add_get("/tournament.js", page_file("tournament.js"))
    app.router.add_get("/co-portrait.js", page_file("co-portrait.js"))
    app.router.add_get("/map-core.js", page_file("map-core.js"))
    app.on_startup.append(start_stats)
    app.on_cleanup.append(stop_stats)
    if app["playtest"].backend == "cloudrun":   # the offline games as Cloud Run Job tasks (playtest.CloudRunner)
        async def start_cloudrun(app):
            async def run():
                await pt.opened.wait()
                async with ClientSession(timeout=ClientTimeout(total=30)) as http:
                    await playtest.CloudRunner(app["playtest"], playtest.cloud_run_job(http), log=log).loop()
            app["leader"].job("playtest-cloudrun", run)
        app.on_startup.append(start_cloudrun)
    app.router.add_get("/health", healthz)
    app.router.add_get("/", index)
    app.router.add_get("/battleground", index)   # the nav's Battleground link (the web's home page is the Arena)
    app.router.add_get("/config.js", config_js)
    app.router.add_get("/awbw-water.json", water_json)
    app.router.add_get("/sound.js", sound_js)
    app.router.add_get("/favicon.svg", favicon)
    # The pages' shared script and style, and the exhibition page (bot games played off AWBW).
    app.router.add_get("/lab.js", page_file("lab.js"))
    app.router.add_get("/lab.css", page_file("lab.css"))
    app.router.add_get("/exhibition.js", page_file("exhibition.js"))
    app.router.add_get("/arena-market.js", page_file("arena-market.js"))
    app.router.add_get("/registry.js", page_file("registry.js"))
    app.router.add_get("/commentary.js", page_file("commentary.js"))
    app.router.add_get("/battleground.js", page_file("battleground.js"))
    app.router.add_get("/bg-stream.js", page_file("bg-stream.js"))
    app.router.add_get("/stream-rotation.js", page_file("stream-rotation.js"))
    app.router.add_get("/recaps.js", page_file("recaps.js"))
    app.router.add_get("/map-credit.js", page_file("map-credit.js"))
    app.router.add_get("/controls.js", page_file("controls.js"))
    app.router.add_get("/nav.js", page_file("nav.js"))
    app.router.add_get("/site-foot.js", page_file("site-foot.js"))
    app.router.add_get("/page-sound.js", page_file("page-sound.js"))
    app.router.add_get("/boardbar.js", page_file("boardbar.js"))
    for f in ("arena-game.js", "rated.js", "rated-core.js"):
        app.router.add_get("/" + f, page_file(f))
    app.router.add_get("/season.js", page_file("season.js"))
    app.router.add_get("/replay.js", page_file("replay.js"))
    app.router.add_get("/turn-notes.js", page_file("turn-notes.js"))
    app.router.add_get("/recap-text.js", page_file("recap-text.js"))
    app.router.add_get("/tab-memory.js", page_file("tab-memory.js"))
    app.router.add_get("/replay", page_file("replay.html"))
    app.router.add_get("/campaign", page_file("campaign.html"))
    app.router.add_get("/campaign.html", page_file("campaign.html"))
    app.router.add_get("/campaign.js", page_file("campaign.js"))
    app.router.add_get("/practice", to_campaign)
    app.router.add_get("/practice-frame.js", page_file("practice-frame.js"))
    app.router.add_get("/plan", page_file("plan.html"))
    app.router.add_get("/plan.html", page_file("plan.html"))
    app.router.add_get("/plan.js", page_file("plan.js"))
    app.router.add_get("/plan-core.js", page_file("plan-core.js"))
    app.router.add_get("/plan-button.js", page_file("plan-button.js"))
    app.router.add_get("/replay.html", page_file("replay.html"))
    app.router.add_get("/arena", page_file("exhibition.html"))
    for path in ("/laws", r"/laws/{game:\d+}", r"/laws/{game:\d+}/doc/{doc:\d+}"):   # the law book, and each document's own address
        app.router.add_get(path, page_file("laws.html"))
    for name in ("laws.js", "laws-core.js"):
        app.router.add_get(f"/{name}", page_file(name))
    app.router.add_get("/featured-stream", page_file("featured-stream.html"))
    for name in ("featured-stream.js", "featured-core.js", "seat-card.js", "stream-layout.js"):
        app.router.add_get(f"/{name}", page_file(name))
    app.router.add_get("/exhibition", arena_redirect)   # the page's first address, kept for shared links
    app.router.add_get("/exhibition.html", page_file("exhibition.html"))
    if LIBAW_WEB.exists():
        app.router.add_static("/libaw/", LIBAW_WEB)
    app.router.add_static("/static/", WEB)
    if background:
        app.on_startup.append(start_background)
        app.on_cleanup.append(stop_background)
        # Tournament events to Com Tower (server/tournament_feed.py): off without TOURNAMENT_EVENTS_URL/_SECRET.
        tournament_feed.attach(app)
    app.on_startup.append(start_leader)   # last: every job is registered by now
    app.on_cleanup.insert(0, stop_leader)
    return app


if __name__ == "__main__":
    web.run_app(make_app(), port=int(os.environ.get("PORT", "8080")))
