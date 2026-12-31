"""AWBW games still being played, followed live for the replay page: GET /awbw-live/<games_id> (a
websocket). The page asks here when /awbw-replay/<id>.json says the game isn't finished (or the
mirror doesn't have it yet).

- One AWBW connection per game, shared by everyone watching it. Two replay-API requests show the
  board: the first turn (its record lists every turn so far) and the newest. Then AWBW's live feed
  (the websocket its game page uses, as a spectator), the same way the relay follows Battleground's
  stream game (relay.Walker, relay.live_actions).
- The turns between them fill in while somebody watches (Follow.fill): newest first, one request a turn,
  one game's at a time, at most HISTORY_GAME_HOUR an hour for a game and HISTORY_HOUR for all of them.
  Each is kept in the store as it comes, so no turn is asked for twice, whoever leaves, restarts or
  comes back. The final turn of a game is kept only once no turn is missing: a record that ends the
  game counts as its whole replay (awbw_games.AwbwGames.own).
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
  fog or not (a finished game hides nothing): its last board first, then its turns as above, then
  the relay's copy of its replay. Older games come only from the mirror.
- Polite: replay-API requests one at a time, API_GAP s apart for every followed game together, a
  User-Agent naming Battle Lab, back-off on errors, and a 429 stops every follow for COOL_OFF s.

Messages to the page: {"type": "status", "message"} while loading; {"type": "game", "game": <libaw
game storyboard, "live": true, "meta">} once loaded (and to each viewer who joins later);
{"type": "turns", "from": i, "turns": [...]} the turns from place i of the list on, as they are now (a turn has its "index" in
the game, and "gap": how many are missing before it);
{"type": "fill", "at": i, "turns": [...], "gap": n} earlier turns that go in at place i, and the gap of the turn after them, only to
a page that asked with ?history=1 (for others the places stay as they were);
{"type": "over", "over": {...}, "replay": bool} when the game ends (replay: its whole replay is
ready at /awbw-replay; false first if turns are still filling in); {"type": "finished"} when the game is over and its replay is ready;
{"type": "not_live", "reason", "message"} when the game can't be followed because of what it is
(reason: over, fog, not_found); {"type": "error", "code", "message"} when following stops for
Battle Lab's reasons (busy, slow, failed, lost). A socket never closes without one of these.
"""
import asyncio, datetime, json, os, subprocess, tempfile, time
from collections import deque
from pathlib import Path

import awbw_games
import relay
import replays as replays_mod

MAX_GAMES = 10
LINGER = 45.0          # s a game stays followed after its last viewer leaves
API_GAP = 3.0          # s between replay-API requests, every followed game together
PER_HOUR = 600         # replay-API requests an hour, all of them
HISTORY_GAME_HOUR = 60 # of those, for the past turns of one game
HISTORY_HOUR = 120     # and of every game together
FILL_BATCH = 5         # past turns shown at a time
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
        self.listed = []             # (day, pid) of every turn, as AWBW listed them at the start
        self.skipped = set()         # past turns AWBW didn't give
        self.sending = asyncio.Lock()    # a change to the turns and its message to everyone: one at a time, so places agree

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
        async with self.sending:
            viewer.behind = 0        # past turns filled in that this viewer wasn't told of
            if self.doc:
                await self.send(viewer, json.dumps({"type": "game", "game": self.doc}, separators=(",", ":")))
                if self.walker.over:
                    await self.send(viewer, json.dumps(self.over_doc(False), separators=(",", ":")))
            else:
                await self.send(viewer, json.dumps({"type": "status", "message": self.status}))

    async def set_status(self, text):
        self.status = text
        await self.broadcast({"type": "status", "message": text})

    # AWBW ----------------------------------------------------------------------------------------
    async def fetch(self, payload, history=False):
        """One replay-API turn, through the shared pacer; errors back off, a 429 stops everything.
        history: a past turn, which counts against the hour's (LiveGames.history_wait)."""
        http = await self.hub.session()
        for attempt in range(3):
            async def go():
                if history:
                    self.hub.history_used(self.gid)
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
        tasks = []
        try:
            await self.load()
            tasks = [asyncio.ensure_future(self.fill())] + ([] if self.walker.over else [asyncio.ensure_future(self.follow_live())])
            if self.walker.over and self.missing():
                await self.say_over(False)
            await asyncio.wait(tasks, return_when=asyncio.FIRST_EXCEPTION)
            for x in tasks:
                if x.done():
                    x.result()
            # The game is over and its history is in, or as much of it as AWBW gives.
            whole = not self.missing()
            made = whole and await self.hub.finished(self.gid, dict(self.walker.turns), self.fog_ok)
            self.hub.refuse(self.gid, "finished", MSG["finished"], FINISHED_FOR)
            await self.say_over(made)
            await self.end(None)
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
            for x in tasks:
                x.cancel()
            self.hub.closed(self)

    def over_doc(self, replay):
        return {"type": "over", "over": self.sbs[max(self.sbs)].get("over") if self.sbs else None, "replay": bool(replay)}

    async def say_over(self, replay):
        self.hub._over(self.gid)
        await self.broadcast(self.over_doc(replay))

    async def end(self, last):
        """Tell everyone why following stopped, and close their sockets."""
        self.ended = True
        if last:
            await self.broadcast(last)
        for v in list(self.viewers):
            try:
                await v.close()
            except Exception:
                pass

    async def load(self):
        """The board as it is now, over the turns that are kept: two requests, whatever is missing."""
        loop = asyncio.get_running_loop()
        gid = int(self.gid)
        kept = await loop.run_in_executor(None, self.hub.replays.turns, self.gid)
        await self.set_status("Loading the board from AWBW…")
        first = await self.fetch({"gameId": gid, "turn": 0, "turnDay": 1, "turnPId": None, "initial": True})
        if not isinstance(first, dict) or not isinstance(first.get("gameState"), dict):
            raise Refused("not_found", MSG["not_found"], FAILED_FOR)
        listed = self.listed = turns_listed(first)
        if not listed and not first.get("actions"):
            raise Refused("not_started", MSG["not_started"], NOT_STARTED_FOR)   # no turn played yet
        n, last = max(0, len(listed) - 1), first
        if n:
            last = await self.fetch({"gameId": gid, "turn": n, "turnDay": listed[n][0], "turnPId": listed[n][1], "initial": False})
            if not isinstance(last, dict):
                raise RuntimeError("no record of the newest turn")
        over = relay.game_over(last)
        if over:
            if not ended_recently(over):
                raise Refused("finished", MSG["finished"], FINISHED_FOR)   # older: the mirror's
            self.fog_ok = True       # it's over: nothing is hidden any more
            log(self.gid, f"over on {over.get('gameEndDate')}, not on the mirror yet: loading it once")
        elif is_fog(first) or is_fog(last) or any(is_fog(r) for r in kept.values()):
            raise Refused("fog", MSG["fog"], FOG_FOR)
        w = self.walker = relay.Walker(gid)
        w.last_walk = time.time()
        w.turns = {i: r for i, r in kept.items() if i < n}
        w.cursor = (n, *(listed[n] if listed else (1, None)))
        w.seen = set(listed)
        if n:
            w.turns[0] = first
        if over:
            w.over, w.finished, w.turns[n] = over, (n, last), last
        elif relay.next_turn(last):      # it ended while we asked: on to the next
            nt = relay.next_turn(last)
            w.turns[n], w.finished, w.cursor = last, (n, last), (n + 1, *nt)
            w.seen.add(nt)
            await w.walk(self._live_turn, self._nosleep)
        else:
            w.current = (n, last)
        await self.keep()
        if w.over and not self.missing():
            await self.set_status("Making the replay…")
            raise Done(await self.hub.finished(self.gid, dict(w.turns), fog_ok=True))
        await self.set_status("Making the board…")
        recs = {**w.turns, **({w.current[0]: w.current[1]} if w.current else {})}
        idx = sorted(recs)
        sbs = await loop.run_in_executor(None, self.hub.build_game, self.gid, [recs[i] for i in idx])
        if any((sb.get("start") or {}).get("fog") for sb in sbs) and not self.fog_ok:
            raise Refused("fog", MSG["fog"], FOG_FOR)
        async with self.sending:
            self.sbs = dict(zip(idx, sbs))
            meta = awbw_games.meta_of(self.gid, [recs[i] for i in idx])
            meta.update({"live": True, "result": None, "fog": False})
            if w.current:
                self.sbs[w.current[0]]["live"] = True
            if w.over:
                self.mark_over(self.sbs[max(self.sbs)])
            self.doc = {"format": "libaw-game", "version": sbs[0].get("version", 1) if sbs else 1, "turns": self.turns(),
                        "game": gid, "source": "awbw", "live": True, "meta": meta}
            log(self.gid, f"loaded: {len(sbs)} turns, {len(self.missing())} missing" + ("" if w.over else ", following live"))
            await self.broadcast({"type": "game", "game": self.doc})

    async def _live_turn(self, payload):
        """A turn for the walker, which goes on from where the game is."""
        rec = await self.fetch(payload)
        if is_fog(rec) and not self.fog_ok:
            raise Refused("fog", MSG["fog"], FOG_FOR)
        return rec

    @staticmethod
    async def _nosleep(_):
        return None   # the pacer spaces the requests

    def turns(self):
        idx = sorted(self.sbs)
        return replays_mod.with_gaps([{k: v for k, v in self.sbs[i].items() if k != "gap"} for i in idx], idx)

    def mark_over(self, sb):
        o = self.walker.over
        sb["over"] = {"winners": o.get("winners") or [], "losers": o.get("losers") or [], "message": o.get("message")}

    # The past ------------------------------------------------------------------------------------
    def missing(self):
        """The finished turns that aren't here, oldest first."""
        w = self.walker
        newest = w.current[0] if w.current else max(w.turns, default=0)
        return [i for i in range(newest) if i not in w.turns]

    async def keep(self):
        """The finished turns into the store. The one that ends the game only when none is missing: a record with
        an end is taken for the whole game."""
        w = self.walker
        recs = dict(w.turns)
        if w.over and self.missing():
            recs.pop(max(recs))
        await asyncio.get_running_loop().run_in_executor(None, self.hub.replays.keep, self.gid, recs)

    async def fill(self):
        """The turns that are missing, newest first, while somebody watches."""
        w, loop, batch, failed = self.walker, asyncio.get_running_loop(), {}, 0
        while True:
            todo = [i for i in self.missing() if i not in self.skipped and i < len(self.listed)]
            wait = self.hub.history_wait(self.gid)
            if batch and (not todo or wait > 0 or len(batch) >= FILL_BATCH):
                await self.show_past(batch)
                batch = {}
            if not todo or failed >= 3:
                break
            if wait > 0 or not self.viewers:
                await asyncio.sleep(min(60.0, wait) if wait > 0 else 1.0)
                continue
            i = todo[-1]
            async with self.hub.history:      # one game's at a time, so a turn being played never waits for more than one
                if self.hub.history_wait(self.gid) > 0:
                    continue
                try:
                    rec = await self.fetch({"gameId": int(self.gid), "turn": i, "turnDay": self.listed[i][0], "turnPId": self.listed[i][1], "initial": False}, history=True)
                except RateLimited:
                    raise
                except Exception as e:
                    log(self.gid, f"turn {i}: {type(e).__name__} {str(e)[:200]}")
                    self.skipped.add(i); failed += 1
                    continue
            if not isinstance(rec, dict) or not relay.next_turn(rec):
                self.skipped.add(i)      # not the record of a finished turn
                continue
            if is_fog(rec) and not self.fog_ok:
                raise Refused("fog", MSG["fog"], FOG_FOR)
            failed = 0
            w.turns[i] = rec
            await self.keep()
            try:
                batch[i] = await loop.run_in_executor(None, self.hub.build_turn, rec)
            except Exception as e:
                log(self.gid, f"turn {i}: no storyboard:", str(e)[:200])
        left = len(self.missing())
        log(self.gid, "history: whole" if not left else f"history: {left} turns stay missing")

    async def show_past(self, batch):
        """Past turns {index: storyboard} into their places, a run of neighbors at a time."""
        if any((sb.get("start") or {}).get("fog") for sb in batch.values()) and not self.fog_ok:
            raise Refused("fog", MSG["fog"], FOG_FOR)
        runs = []
        for i in sorted(batch):
            if runs and runs[-1][-1] == i - 1:
                runs[-1].append(i)
            else:
                runs.append([i])
        async with self.sending:
            for run in runs:
                at = sum(i < run[0] for i in self.sbs)
                self.sbs.update({i: batch[i] for i in run})
                turns = self.turns()
                self.doc = {**self.doc, "turns": turns}
                after = turns[at + len(run)] if at + len(run) < len(turns) else {}
                msg = json.dumps({"type": "fill", "at": at, "turns": turns[at:at + len(run)], "gap": after.get("gap", 0)}, separators=(",", ":"))
                for v in list(self.viewers):
                    if getattr(v, "history", False):
                        await self.send(v, msg)
                    else:
                        v.behind = getattr(v, "behind", 0) + len(run)

    async def refresh(self, from_turn):
        """New storyboards for the turns from from_turn on (the walker's), sent to everyone."""
        w = self.walker
        loop = asyncio.get_running_loop()
        recs = {i: d for i, d in w.turns.items() if i >= from_turn}
        if w.current and w.current[0] >= from_turn:
            recs[w.current[0]] = w.current[1]
        made = {}
        for i in sorted(recs):
            try:
                sb = await loop.run_in_executor(None, self.hub.build_turn, recs[i])
            except Exception as e:
                if w.current and i == w.current[0] and i in self.sbs:
                    log(self.gid, "storyboard of the turn in progress failed, keeping the last one:", e)
                    continue
                raise
            if (sb.get("start") or {}).get("fog") and not self.fog_ok:
                raise Refused("fog", MSG["fog"], FOG_FOR)
            sb["live"] = bool(w.current and i == w.current[0])
            if w.over and i == max(recs):
                self.mark_over(sb)
            made[i] = sb
        async with self.sending:
            self.sbs.update(made)
            valid = set(w.turns) | ({w.current[0]} if w.current else set())
            for i in [i for i in self.sbs if i not in valid]:
                self.sbs.pop(i)
            turns = self.turns()
            self.doc = {**self.doc, "turns": turns}
            start = sum(i < from_turn for i in self.sbs)
            for v in list(self.viewers):
                await self.send(v, json.dumps({"type": "turns", "from": start - getattr(v, "behind", 0), "turns": turns[start:]}, separators=(",", ":")))

    async def walk(self):
        w = self.walker
        before = w.current[0] if w.current else (max(w.turns) + 1 if w.turns else 0)
        gap = TURN_GAP - (time.time() - w.last_walk)
        if gap > 0:
            await asyncio.sleep(gap)
        await w.walk(self._live_turn, self._nosleep)
        await self.keep()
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
        if self.missing():
            await self.say_over(False)      # its replay is made once the turns before are in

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
        self.pacer = pacer or awbw_games.Pacer(gap=API_GAP, per_hour=PER_HOUR)
        self.history = asyncio.Lock()    # held for one past turn's request
        self.used = deque()              # (when, game) of the last hour's requests for past turns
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

    def history_used(self, gid):
        self.used.append((self.pacer.clock(), gid))

    def history_wait(self, gid):
        """Seconds until another past turn of this game may be asked for."""
        now = self.pacer.clock()
        while self.used and now - self.used[0][0] >= 3600:
            self.used.popleft()
        own = [at for at, g in self.used if g == gid]
        free = lambda ats, cap: 0.0 if len(ats) < cap else 3600 - (now - ats[len(ats) - cap])
        return max(free(own, HISTORY_GAME_HOUR), free([at for at, _ in self.used], HISTORY_HOUR))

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
