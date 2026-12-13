"""AWBW games still being played, followed live for the replay page: GET /awbw-live/<games_id> (a
websocket). The page asks here when /awbw-replay/<id>.json says the game isn't finished (or the
mirror doesn't have it yet).

- One AWBW connection per game, shared by everyone watching it: the game's history from AWBW's
  replay API (one request a turn, once; finished turns are kept in the store, so following it
  again later fetches only what's new), then AWBW's live feed (the websocket its game page uses,
  as a spectator), the same way the relay follows Battleground's stream game (relay.Walker,
  relay.live_actions).
- Open only while someone watches: the first viewer starts it, and LINGER s after the last one
  leaves it stops and its AWBW socket closes.
- At most MAX_GAMES games at once; one more is "busy" (a game nobody is watching any more makes
  room first).
- Fog games are refused before anything is shown: a spectator can't see their units, and neither
  can Battle Lab's viewers. They replay once finished, from the mirror.
- A game that ends stops being followed, and the turns it was followed through become the relay's
  own copy of its replay (awbw_games.AwbwGames.ended), served by /awbw-replay until the mirror has
  it.
- A game already over when asked for: if it ended within RECENT_DAYS (by its GameOver's
  gameEndDate, AWBW's date) its history is loaded once, the same single load a live game gets,
  fog or not (a finished game hides nothing), and kept as the relay's copy. Older games come only
  from the mirror.
- Polite: replay-API requests one at a time, API_GAP s apart for every followed game together, a
  User-Agent naming Battle Lab, back-off on errors, and a 429 stops every follow for COOL_OFF s.

Messages to the page: {"type": "status", "message"} while loading; {"type": "game", "game": <libaw
game storyboard, "live": true, "meta">} once loaded (and to each viewer who joins later);
{"type": "turns", "from": i, "turns": [...]} the turns from index i on, as they are now;
{"type": "over", "over": {...}, "replay": bool} when the game ends (replay: its whole replay is
ready at /awbw-replay); {"type": "finished"} when the game is over and its replay is ready;
{"type": "not_live", "reason", "message"} when the game can't be followed because of what it is
(reason: over, fog, not_found); {"type": "error", "code", "message"} when following stops for
Battle Lab's reasons (busy, slow, failed, lost). A socket never closes without one of these.
"""
import asyncio, datetime, json, os, subprocess, tempfile, time
from pathlib import Path

import awbw_games
import relay

MAX_GAMES = 10
LINGER = 45.0          # s a game stays followed after its last viewer leaves
API_GAP = 1.0          # s between replay-API requests, every followed game together
TURN_GAP = 3.0         # s between a turn's end on the live feed and fetching the next turn
COOL_OFF = 900.0       # s nothing is followed after AWBW answers 429
FINISHED_FOR = 1800    # s a finished game is refused here (its replay comes from the mirror)
FOG_FOR = 7 * 86400
RECENT_DAYS = 1        # a game over by at most this many days (AWBW's date) is loaded from AWBW once
AWBW_TZ = datetime.timezone(datetime.timedelta(hours=-5))   # AWBW's dates are US Eastern
NOT_STARTED_FOR = 60   # s a game with no turn played yet is refused before AWBW is asked again
FAILED_FOR = 300
LIVE_TRIES = 5         # live-feed connections in a row that fail before following stops
UA = awbw_games.UA
HEADERS = {**relay.AWBW_HEADERS, "User-Agent": UA}


def log(*a):
    print(time.strftime("%H:%M:%S"), "awbw-live:", *a, flush=True)


class Refused(Exception):
    def __init__(self, code, message, ttl=FAILED_FOR):
        super().__init__(message)
        self.code, self.message, self.ttl = code, message, ttl


class RateLimited(Exception):
    pass


class Done(Exception):
    """The game was over: loaded whole, and its replay is ready (or not: made)."""
    def __init__(self, made):
        super().__init__("done")
        self.made = made


def ended_recently(over, today=None):
    """Whether a GameOver's gameEndDate ("YYYY-MM-DD", AWBW's date) is within RECENT_DAYS of today
    (AWBW's). No date, no: such a game comes from the mirror."""
    try:
        end = datetime.date.fromisoformat(str((over or {}).get("gameEndDate") or "")[:10])
    except ValueError:
        return False
    today = today or datetime.datetime.now(AWBW_TZ).date()
    return 0 <= (today - end).days <= RECENT_DAYS


NOT_LIVE = {"finished": "over", "fog": "fog", "not_found": "not_found"}


def refusal(e):
    """The message telling the page why a game isn't (or is no longer) followed."""
    if e.code in NOT_LIVE:
        return {"type": "not_live", "reason": NOT_LIVE[e.code], "message": e.message}
    return {"type": "error", "code": e.code, "message": e.message}


def is_fog(rec):
    """Whether an AWBW turn record is of a fog game (its fog_array grid is anything at all)."""
    gs = (rec or {}).get("gameState")
    if not isinstance(gs, dict):
        return True   # no board to judge by: never show it
    return gs.get("fog_array") not in ("", None, [], {})


def turns_listed(rec):
    """(day, pid) of every turn so far, from the first record's daySelector ("D_PID"), or []."""
    out = []
    for s in (rec or {}).get("daySelector") or []:
        d, _, p = str(s).partition("_")
        if d.isdigit() and p.isdigit():
            out.append((int(d), int(p)))
    return out


MSG = {
    "busy": "Battle Lab is following as many live games as it can right now. Try again later.",
    "fog": "This is a fog-of-war game. A spectator can’t see its units, so Battle Lab doesn’t show it while it’s being "
           "played. Its replay will be here once it’s finished.",
    "finished": "This game is over, and the replay mirror (awbw.mooo.com) doesn’t have it yet. Battle Lab loads "
                "only games that ended in the last day from AWBW; older ones come from the mirror. Its replay will "
                "be here once the mirror has it, so try again soon.",
    "slow": "AWBW asked Battle Lab to slow down, so live games are paused for a while. Try again later.",
    "not_found": "AWBW has no turns for a game with that number. If it’s waiting for players, it hasn’t started yet: it "
                 "will appear here once the first turn is played. Otherwise, check the number.",
    "not_started": "This game hasn’t started yet; it will appear here once the first turn is played.",
    "failed": "Battle Lab couldn’t follow this game live. Try again later.",
    "lost": "Battle Lab lost its connection to AWBW for this game.",
}


class Follow:
    """One game, followed for everyone watching it."""

    def __init__(self, hub, gid):
        self.hub, self.gid = hub, gid
        self.viewers = set()
        self.task = None
        self.closer = None
        self.status = "Connecting to AWBW…"
        self.doc = None              # the game storyboard so far, once loaded
        self.sbs = {}                # turn index -> storyboard
        self.walker = None
        self.ended = False
        self.fog_ok = False          # the game is over: nothing hidden, fog or not

    # Viewers -----------------------------------------------------------------------------------
    async def send(self, viewer, msg):
        try:
            await viewer.send(msg)
            return True
        except Exception:
            self.viewers.discard(viewer)
            return False

    async def broadcast(self, doc):
        msg = json.dumps(doc, separators=(",", ":"))
        for v in list(self.viewers):
            await self.send(v, msg)

    async def welcome(self, viewer):
        if self.doc:
            await self.send(viewer, json.dumps({"type": "game", "game": self.doc}, separators=(",", ":")))
        else:
            await self.send(viewer, json.dumps({"type": "status", "message": self.status}))

    async def set_status(self, text):
        self.status = text
        await self.broadcast({"type": "status", "message": text})

    # AWBW ----------------------------------------------------------------------------------------
    async def fetch(self, payload):
        """One replay-API turn, through the shared pacer; errors back off, a 429 stops everything."""
        http = await self.hub.session()
        for attempt in range(3):
            async def go():
                async with http.post(relay.AWBW_REPLAY, json=payload, headers=HEADERS) as r:
                    if r.status == 429:
                        raise RateLimited()
                    if r.status in (502, 503, 504):
                        raise RuntimeError(f"AWBW {r.status}")
                    r.raise_for_status()
                    return await r.json(content_type=None)
            try:
                return await self.hub.pacer.run("awbw.amarriner.com", go)
            except RateLimited:
                raise
            except Exception as e:
                if attempt == 2:
                    raise
                log(self.gid, f"replay API: {type(e).__name__} {e}; retrying")
                await asyncio.sleep(4 * 2 ** attempt)

    async def run(self):
        try:
            await self.load()
            await self.follow_live()
        except asyncio.CancelledError:
            raise
        except RateLimited:
            log(self.gid, "AWBW answered 429: every live game stops for", int(COOL_OFF), "s")
            await self.hub.cool_off(self)
        except Done as d:
            await self.end({"type": "finished"} if d.made else refusal(Refused("finished", MSG["finished"])))
        except Refused as e:
            log(self.gid, "refused:", e.code)
            self.hub.refuse(self.gid, e.code, e.message, e.ttl)
            await self.end(refusal(e))
        except Exception as e:
            log(self.gid, f"failed: {type(e).__name__} {str(e)[:300]}")
            await self.end({"type": "error", "code": "failed", "message": MSG["failed"]})
        finally:
            self.hub.closed(self)

    async def end(self, last):
        """Tell everyone why following stopped, and close their sockets."""
        self.ended = True
        await self.broadcast(last)
        for v in list(self.viewers):
            try:
                await v.close()
            except Exception:
                pass

    async def load(self):
        """The game's history: the kept turns, then from AWBW what came after them."""
        loop = asyncio.get_running_loop()
        kept = await loop.run_in_executor(None, self.hub.replays.turns, self.gid)
        w = self.walker = relay.Walker(int(self.gid))
        have = w.resume(kept)
        listed = []
        have_already = {}            # turn index -> (day, pid, record) fetched before the walk
        if have == 0:
            first = await self.fetch(w.payload())
            if not isinstance(first, dict) or not isinstance(first.get("gameState"), dict):
                raise Refused("not_found", MSG["not_found"], FAILED_FOR)
            listed = turns_listed(first)
            if not listed and not first.get("actions"):
                raise Refused("not_started", MSG["not_started"], NOT_STARTED_FOR)   # no turn played yet
            if listed:
                have_already[0] = (listed[0][0], listed[0][1], first)
            # Before walking a whole game: is it over? (The last turn listed, one request.)
            over = relay.game_over(first) if len(listed) <= 1 else None
            if len(listed) > 1:
                n = len(listed) - 1
                last = await self.fetch({"gameId": int(self.gid), "turn": n, "turnDay": listed[n][0], "turnPId": listed[n][1], "initial": False})
                if isinstance(last, dict):
                    over = relay.game_over(last)
                    have_already[n] = (listed[n][0], listed[n][1], last)
            if over:
                if not ended_recently(over):
                    raise Refused("finished", MSG["finished"], FINISHED_FOR)   # older: the mirror's
                self.fog_ok = True       # it's over: nothing is hidden any more
                log(self.gid, f"over on {over.get('gameEndDate')}, not on the mirror yet: loading it once")
            elif is_fog(first):
                raise Refused("fog", MSG["fog"], FOG_FOR)
        elif is_fog(kept[0]):
            raise Refused("fog", MSG["fog"], FOG_FOR)
        total = len(listed) or None
        got = {"n": 0}
        async def fetch(payload):
            got["n"] += 1
            t = payload.get("turn", 0)
            pre = have_already.pop(t, None)
            if pre and (t == 0 or (pre[0], pre[1]) == (payload.get("turnDay"), payload.get("turnPId"))):
                return pre[2]        # already fetched
            await self.set_status(f"Loading turn {t + 1}{f' of {total}' if total else ''} from AWBW…")
            rec = await self.fetch(payload)
            if is_fog(rec) and not self.fog_ok:
                raise Refused("fog", MSG["fog"], FOG_FOR)
            return rec
        await self.set_status("This game just ended: loading it from AWBW, once…" if self.fog_ok else "Loading the game from AWBW…")
        await w.walk(fetch, self._nosleep)
        await loop.run_in_executor(None, self.hub.replays.keep, self.gid, dict(w.turns))
        if w.over:
            log(self.gid, f"over: loaded whole ({got['n']} turns), making its replay")
            await self.set_status("Making the replay…")
            raise Done(await self.hub.finished(self.gid, dict(w.turns), fog_ok=True))
        await self.set_status("Making the board…")
        recs = [w.turns[i] for i in sorted(w.turns)] + ([w.current[1]] if w.current else [])
        sbs = await loop.run_in_executor(None, self.hub.build_game, self.gid, recs)
        if any((sb.get("start") or {}).get("fog") for sb in sbs):
            raise Refused("fog", MSG["fog"], FOG_FOR)
        self.sbs = dict(enumerate(sbs))
        meta = awbw_games.meta_of(self.gid, recs)
        meta.update({"live": True, "result": None, "fog": False})
        self.doc = {"format": "libaw-game", "version": sbs[0].get("version", 1) if sbs else 1, "turns": sbs,
                    "game": int(self.gid), "source": "awbw", "live": True, "meta": meta}
        if w.current:
            self.sbs[w.current[0]]["live"] = True
        log(self.gid, f"loaded: {len(sbs)} turns ({got['n']} fetched), following live")
        await self.broadcast({"type": "game", "game": self.doc})

    @staticmethod
    async def _nosleep(_):
        return None   # the pacer spaces the requests

    async def refresh(self, from_turn):
        """New storyboards for the turns from from_turn on (the walker's), sent to everyone."""
        w = self.walker
        loop = asyncio.get_running_loop()
        recs = {i: d for i, d in w.turns.items() if i >= from_turn}
        if w.current and w.current[0] >= from_turn:
            recs[w.current[0]] = w.current[1]
        for i in sorted(recs):
            try:
                sb = await loop.run_in_executor(None, self.hub.build_turn, recs[i])
            except Exception as e:
                if w.current and i == w.current[0] and i in self.sbs:
                    log(self.gid, "storyboard of the turn in progress failed, keeping the last one:", e)
                    continue
                raise
            if (sb.get("start") or {}).get("fog"):
                raise Refused("fog", MSG["fog"], FOG_FOR)
            sb["live"] = bool(w.current and i == w.current[0])
            if w.over and i == max(recs):
                o = w.over
                sb["over"] = {"winners": o.get("winners") or [], "losers": o.get("losers") or [], "message": o.get("message")}
            self.sbs[i] = sb
        valid = set(w.turns) | ({w.current[0]} if w.current else set())
        for i in [i for i in self.sbs if i not in valid]:
            self.sbs.pop(i)
        turns = [self.sbs[i] for i in sorted(self.sbs)]
        self.doc = {**self.doc, "turns": turns}
        start = min(from_turn, len(turns))
        await self.broadcast({"type": "turns", "from": start, "turns": turns[start:]})

    async def walk(self):
        w = self.walker
        before = w.current[0] if w.current else (max(w.turns) + 1 if w.turns else 0)
        gap = TURN_GAP - (time.time() - w.last_walk)
        if gap > 0:
            await asyncio.sleep(gap)
        async def fetch(payload):
            rec = await self.fetch(payload)
            if is_fog(rec):
                raise Refused("fog", MSG["fog"], FOG_FOR)
            return rec
        await w.walk(fetch, self._nosleep)
        await asyncio.get_running_loop().run_in_executor(None, self.hub.replays.keep, self.gid, dict(w.turns))
        await self.refresh(before)

    async def follow_live(self):
        """AWBW's live feed for the game: each action grows the turn in progress; a turn's end
        fetches the next turn's start. Ends when the game does."""
        from aiohttp import WSMsgType
        http = await self.hub.session()
        w = self.walker
        fails, delay, first = 0, 2.0, True
        while not w.over:
            try:
                async with http.ws_connect(relay.AWBW_LIVE.format(gid=self.gid), heartbeat=30,
                                           headers={"User-Agent": UA, "Origin": "https://awbw.amarriner.com"}) as ws:
                    log(self.gid, "AWBW live feed: connected")
                    fails, delay = 0, 2.0
                    if not first:
                        await self.walk()        # what happened while the feed was down
                    first = False
                    pending = None
                    try:
                        while not w.over:
                            try:
                                m = await ws.receive(timeout=30)
                            except asyncio.TimeoutError:
                                continue
                            if m.type != WSMsgType.TEXT:
                                log(self.gid, f"AWBW live feed: ended by AWBW ({m.type.name}{f' {ws.close_code}' if ws.close_code else ''})")
                                break
                            try:
                                acts = relay.live_actions(json.loads(m.data))
                            except ValueError:
                                continue
                            if not acts:
                                continue
                            if w.current:
                                w.current[1].setdefault("actions", []).extend(acts)
                            kinds = {a["action"] for a in acts}
                            if kinds & {"NextTurn", "GameOver", "Resign"} or any(relay.game_over({"actions": [a]}) for a in acts):
                                if pending and not pending.done():
                                    pending.cancel()
                                await self.walk()
                            elif w.current:
                                if pending and not pending.done():
                                    pending.cancel()
                                pending = asyncio.create_task(self._show_soon())
                    finally:
                        if pending and not pending.done():
                            pending.cancel()
                        log(self.gid, "AWBW live feed: closed")
            except (asyncio.CancelledError, Refused, RateLimited):
                raise
            except Exception as e:
                status = getattr(e, "status", None)
                if status == 429:
                    raise RateLimited()
                fails += 1
                log(self.gid, f"AWBW live feed: down ({type(e).__name__}: {e}); try {fails} of {LIVE_TRIES}")
                if fails >= LIVE_TRIES:
                    raise Refused("lost", MSG["lost"], 60)
            if not w.over:
                await asyncio.sleep(delay); delay = min(60.0, delay * 2)
        log(self.gid, "game over: no longer following")
        self.hub.refuse(self.gid, "finished", MSG["finished"], FINISHED_FOR)
        made = await self.hub.finished(self.gid, dict(w.turns))   # the relay's copy of its replay
        await self.end({"type": "over", "over": self.sbs[max(self.sbs)].get("over") if self.sbs else None, "replay": made})

    async def _show_soon(self):
        await asyncio.sleep(0.3)   # a burst of messages (move + fire) makes one board
        w = self.walker
        if w.current:
            try:
                await self.refresh(w.current[0])
            except Exception as e:
                log(self.gid, "board failed:", e)


class LiveGames:
    """The games followed live, at most max_games, each while someone watches (and linger s more)."""

    def __init__(self, store, replays, bin_="awbw-replay", max_games=MAX_GAMES, linger=LINGER, run=None,
                 on_finished=None, pacer=None):
        self.store, self.replays, self.bin = store, replays, bin_
        self.max_games, self.linger = max_games, linger
        self.games = {}          # gid -> Follow
        self.refused = {}        # gid -> (until, code, message)
        self.cool_until = 0.0
        self.http = None
        self.pacer = pacer or awbw_games.Pacer(gap=API_GAP, per_hour=1500)
        self._run = run          # tests: a stand-in for Follow.run
        self.on_finished = on_finished
        self.on_over = None      # gid -> None: a game seen to be over (the live list refreshes; server/lobby.py)

    def _over(self, gid):
        if self.on_over:
            try:
                self.on_over(str(gid))
            except Exception as e:
                log(gid, "on_over:", type(e).__name__, e)

    async def session(self):
        if self.http is None:
            from aiohttp import ClientSession, ClientTimeout
            self.http = ClientSession(timeout=ClientTimeout(total=60), headers={"User-Agent": UA})
        return self.http

    # Viewers come and go -------------------------------------------------------------------------
    def join(self, gid, viewer):
        """The Follow of game gid with viewer watching it, started if it wasn't. Raises Refused."""
        gid = str(int(gid))
        f = self.games.get(gid)
        if f is None:
            if time.time() < self.cool_until:
                raise Refused("slow", MSG["slow"])
            r = self.refused.get(gid)
            if r and r[0] > time.time():
                raise Refused(r[1], r[2])
            if len(self.games) >= self.max_games and not self._evict():
                raise Refused("busy", MSG["busy"])
            f = Follow(self, gid)
            self.games[gid] = f
            f.task = asyncio.ensure_future(self._run(f) if self._run else f.run())
            log(gid, f"following ({len(self.games)} of {self.max_games} games)")
        if f.closer:
            f.closer.cancel(); f.closer = None
        f.viewers.add(viewer)
        return f

    def leave(self, f, viewer):
        f.viewers.discard(viewer)
        if not f.viewers and self.games.get(f.gid) is f and not f.closer:
            log(f.gid, f"last viewer left: stopping in {self.linger:.0f} s unless one comes back")
            f.closer = asyncio.get_running_loop().call_later(self.linger, self.stop, f, "no viewers")

    def _evict(self):
        """Make room by stopping a game nobody watches (the one idle longest). True if it did."""
        idle = [f for f in self.games.values() if not f.viewers]
        if not idle:
            return False
        self.stop(idle[0], "making room")
        return True

    def stop(self, f, why):
        if f.closer:
            f.closer.cancel(); f.closer = None
        if self.games.get(f.gid) is f:
            del self.games[f.gid]
            log(f.gid, f"stopped ({why}); {len(self.games)} game(s) followed")
        if f.task and not f.task.done():
            f.task.cancel()

    def closed(self, f):
        """A follow's task ended on its own (the game ended, or an error)."""
        if self.games.get(f.gid) is f:
            del self.games[f.gid]
            if f.closer:
                f.closer.cancel(); f.closer = None

    def refuse(self, gid, code, message, ttl):
        self.refused[str(gid)] = (time.time() + ttl, code, message)
        if code == "finished":
            self._over(gid)

    async def finished(self, gid, turns=None, fog_ok=False):
        """Game gid is over: on_finished makes its replay from the turns kept. True if it did."""
        self._over(gid)
        if not self.on_finished:
            return False
        try:   # blocking (the store, libaw): off the loop
            return bool(await asyncio.get_running_loop().run_in_executor(None, self.on_finished, str(gid), turns, fog_ok))
        except Exception as e:
            log(gid, "on_finished:", type(e).__name__, e)
            return False

    async def cool_off(self, caller=None):
        """AWBW said 429: every game stops (the caller's own task ends by itself)."""
        self.cool_until = time.time() + COOL_OFF
        last = {"type": "error", "code": "slow", "message": MSG["slow"]}
        for f in [f for f in self.games.values() if f is not caller]:
            self.stop(f, "AWBW 429")
            await f.end(last)
        if caller:
            await caller.end(last)

    async def close(self):
        for f in list(self.games.values()):
            self.stop(f, "shutting down")
        if self.http:
            await self.http.close()

    def doc(self):
        return {"games": {g: len(f.viewers) for g, f in self.games.items()}, "max": self.max_games}

    # Storyboards ---------------------------------------------------------------------------------
    def build_game(self, gid, recs):
        """libaw storyboards of the turn records, in order (one awbw-replay run). Blocking."""
        with tempfile.TemporaryDirectory(prefix=f"live-{gid}-") as d:
            for i, rec in enumerate(recs):
                Path(d, f"turn-{i:03d}.json").write_text(json.dumps(rec))
            r = subprocess.run([self.bin, "--game-storyboard", d], capture_output=True, text=True, timeout=600)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip()[-300:])
        sbs = json.loads(r.stdout).get("turns") or []
        if len(sbs) != len(recs):
            raise RuntimeError(f"{len(sbs)} storyboards of {len(recs)} turns")
        return sbs

    def build_turn(self, rec):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
            json.dump(rec, f); path = f.name
        try:
            r = subprocess.run([self.bin, "--storyboard", path], capture_output=True, text=True, timeout=120)
            if r.returncode != 0:
                raise RuntimeError(r.stderr.strip()[-300:])
            return json.loads(r.stdout)
        finally:
            os.unlink(path)
