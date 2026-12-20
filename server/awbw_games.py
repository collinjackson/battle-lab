"""Replays of any finished AWBW game, by id: GET /awbw-replay/<games_id>.json.

The answer is libaw's game storyboard (what the replay page plays), made once and kept:

- From the store if it was made before (replays/awbw-ID.json.gz).
- Else the relay's own copy (replays/awbw-relay-ID.json.gz): made from the AWBW turns the relay
  kept of the game (turns/ID/, server/replays.py) once it's over, whether it was Battleground's
  stream game or followed live for the replay page (server/live_games.py), or loaded from AWBW once
  because it ended within the last day (RECENT_DAYS; the mirror lags). Only a finished record
  (a GameOver on its last turn) makes one. A copy with turns missing (the relay was restarting)
  gives way to the mirror's when the mirror has the game, and is served while it doesn't.
- Else the game's replay zip, fetched from awbw.mooo.com (a public mirror of AWBW's replay
  downloads; Battle Lab gets replays only from there, never from AWBW, to keep its load on AWBW
  light), turned into replay-API turn records (vendor/libaw/tools/awbw_zip.py, from libaw's
  tools/) and then the storyboard (`awbw-replay --game-storyboard`). The players' names come from
  the record's own messages. The map's terrain, which the zip lacks, is AWBW's map_info, fetched
  once a map and kept (the endpoint's only request to AWBW).
- A game the mirror doesn't have yet is refused ("not available yet") for NOT_AVAILABLE_FOR s;
  one whose mirror copy has no end (in progress, or copied before it ended) for NOT_FINISHED_FOR s.

Only finished games: a record without a GameOver (a game in progress) is refused, so the page
can never show fog or a live game's position. Raw downloads stay in the relay's private store
(awbw/raw/), never served; libaw-data's sync_awbw_raw.sh copies them into the private corpus.
A ledger (awbw/fetched/ID.json) records each fetch: a finished game's zip is fetched once, ever.

Politeness: one outbound request at a time, at least GAP s between requests to the same host,
at most PER_HOUR requests an hour in all, a User-Agent naming Battle Lab, and failures remembered
for a while.
"""
import asyncio, gzip, io, json, os, re, subprocess, sys, tempfile, threading, time
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (Path(os.environ.get("LIBAW_WEB", ROOT / "vendor/libaw")) / "tools", ROOT / "vendor/libaw/tools"):
    if (_p / "awbw_zip.py").exists():
        sys.path.insert(0, str(_p))
        break
import awbw_zip   # noqa: E402
import relay      # noqa: E402

UA = "battle-lab/0.1 (Battle Lab replay viewer; https://github.com/collinjackson/battle-lab)"
MIRROR_HOST = "awbw.mooo.com"
MIRROR = "https://awbw.mooo.com/replay/{gid}.zip"
AWBW_MAP = "https://awbw.amarriner.com/api/map/map_info.php?maps_id={mid}"
GAP = 3.0                  # s between requests to one host
PER_HOUR = 60              # requests an hour, every host together
MAX_QUEUE = 6              # games waiting to be fetched; more and the endpoint says busy
NOT_AVAILABLE_FOR = 1800   # s a game the mirror lacks is refused before the mirror is asked again
NOT_FINISHED_FOR = 6 * 3600   # ... and one whose mirror copy has no end yet
NOT_AVAILABLE, NOT_FINISHED = "not_available", "not_finished"
FAILED_FOR = 600
GID = re.compile(r"\d{1,9}")


def log(*a):
    print(time.strftime("%H:%M:%S"), "awbw-games:", *a, flush=True)


OWN = "replays/awbw-relay-{gid}.json.gz"


class Served(bytes):
    """A storyboard's gzipped bytes; final is False for a relay copy the mirror's may replace."""
    final = True


class Refused(Exception):
    """The game can't be shown: code is not_available, not_finished or failed."""
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


class Pacer:
    """One request at a time, GAP s apart per host, PER_HOUR an hour in all."""
    def __init__(self, gap=GAP, per_hour=PER_HOUR, clock=time.monotonic, sleep=asyncio.sleep):
        self.gap, self.per_hour, self.clock, self.sleep = gap, per_hour, clock, sleep
        self.lock = asyncio.Lock()
        self.last = {}
        self.recent = deque()
        self.fence = None   # () -> bool: False once this relay is deposed (server/lease.py): no more AWBW requests

    def _prune(self):
        now = self.clock()
        while self.recent and now - self.recent[0] >= 3600:
            self.recent.popleft()

    def room(self):
        self._prune()
        return self.per_hour - len(self.recent)

    def wait_for_room(self):
        """Seconds until another request fits in the hour."""
        self._prune()
        return 0.0 if len(self.recent) < self.per_hour else 3600 - (self.clock() - self.recent[0])

    async def run(self, host, fn, note=None):
        if self.fence is not None and not self.fence():
            raise RuntimeError("deposed relay: no AWBW requests (server/lease.py)")
        async with self.lock:
            while True:
                w = max(self.wait_for_room(), self.gap - (self.clock() - self.last.get(host, -1e9)))
                if w <= 0:
                    break
                if note:
                    note(w)
                await self.sleep(w)
            if self.fence is not None and not self.fence():
                raise RuntimeError("deposed relay: no AWBW requests (server/lease.py)")
            self.last[host] = self.clock()
            self.recent.append(self.clock())
            try:
                return await fn()
            finally:
                self.last[host] = self.clock()


def _game_over_of(recs):
    """The GameOver of API-shaped records' last turn, and the action that carried it."""
    for a in reversed((recs[-1] if recs else {}).get("actions") or []):
        if not isinstance(a, dict):
            continue
        for holder in (a, a.get("eliminated") if isinstance(a.get("eliminated"), dict) else None):
            if holder and isinstance(holder.get("GameOver"), dict):
                return holder["GameOver"], a
    return None, None


def meta_of(gid, recs, map_name=None, maps_id=None, title=None):
    """What the replay page's card says: players (name, CO, team), the result, map, days."""
    gs = recs[0].get("gameState") or {}
    ps = sorted(awbw_zip.lst(gs.get("players")), key=lambda p: int(p.get("players_order") or 0))
    teams = [str(p.get("players_team") or "") for p in ps]
    team_game = len(ps) > 2 and len(set(teams)) < len(ps)
    name = {int(p["players_id"]): p.get("users_username") or f"Player {i + 1}" for i, p in enumerate(ps)}
    players = []
    for p in ps:
        e = {"name": name[int(p["players_id"])], "co": p.get("co_name"), "pid": int(p["players_id"])}
        if p.get("tags_co_name"):
            e["tag"] = p["tags_co_name"]
        if team_game:
            e["team"] = str(p.get("players_team"))
        elif len(ps) == 2:
            e["team"] = str(p["players_id"])
        players.append(e)
    over, act = _game_over_of(recs)
    winners = [name.get(int(w), str(w)) for w in (over or {}).get("winners") or []]
    reason = None
    if act:
        if act.get("action") == "Resign":
            reason = "resignation"
        elif isinstance(act.get("eliminated"), dict):
            m = re.search(r"was (eliminated[^!]*)", str(act["eliminated"].get("message") or ""))
            reason = m.group(1) if m else "elimination"   # "eliminated by rout", "eliminated by capture"
    result = None
    if winners:
        result = f"{' and '.join(winners)} win{'s' if len(winners) == 1 else ''}."
    elif over:
        result = "Draw."
    return {"kind": "awbw", "game": int(gid), "title": title, "players": players, "result": result, "reason": reason,
            "map": map_name, "maps_id": maps_id, "days": (over or {}).get("day") or recs[-1].get("day"),
            "finished": (over or {}).get("gameEndDate"), "fog": bool(awbw_zip_is_fog(recs[0])),
            "link": f"https://awbw.amarriner.com/game.php?games_id={int(gid)}"}


def awbw_zip_is_fog(rec):
    fa = (rec.get("gameState") or {}).get("fog_array")
    return isinstance(fa, list) or (isinstance(fa, dict) and bool(fa))


class AwbwGames:
    def __init__(self, store, bin_="awbw-replay", pacer=None, http=None, replays=None):
        self.store, self.bin = store, bin_
        self.replays = replays             # the relay's kept AWBW turns (server/replays.py)
        self.own_ready = {}                # gid -> (gzipped relay copy, complete?)
        self.pacer = pacer or Pacer()
        self.http = http                   # an aiohttp ClientSession (made on first use)
        self.queue = deque()               # game ids waiting
        self.jobs = {}                     # gid -> {"status", "message"}
        self.refused = {}                  # gid -> (until, code, message)
        self.ready = {}                    # gid -> gzipped storyboard (a few, newest last)
        self.task = None

    # Storage -----------------------------------------------------------------------------------
    def _read_json(self, name):
        try:
            t = self.store.read(name)
            return json.loads(t) if t else None
        except Exception as e:
            log(name, "unreadable:", e)
            return None

    def ledger(self, gid):
        return self._read_json(f"awbw/fetched/{gid}.json") or {}

    def _note(self, gid, **kv):
        led = {**self.ledger(gid), **kv}
        self.store.write(f"awbw/fetched/{gid}.json", json.dumps(led))
        return led

    def stored(self, gid):
        if gid in self.ready:
            return self.ready[gid]
        data = self.store.read_bytes(f"replays/awbw-{gid}.json.gz")
        if data:
            self._keep(gid, data)
        return data

    # The relay's own copy ----------------------------------------------------------------------
    def own(self, gid):
        """(gzipped storyboard, complete?) of the relay's own copy of finished game gid, or None:
        as stored, else made from its kept turns if they end the game. Blocking."""
        gid = str(int(gid))
        if gid in self.own_ready:
            return self.own_ready[gid]
        data = self.store.read_bytes(OWN.format(gid=gid))
        if data:
            try:
                full = not json.loads(gzip.decompress(data)).get("missing")
            except Exception as e:
                log(gid, "relay copy unreadable:", e)
                data = None
            else:
                return self._keep_own(gid, data, full)
        if self.replays is None:
            return None
        n, last = self.replays.last_turn(gid)
        if n < 2 or not relay.game_over(last):
            return None   # not over (or never kept): /awbw-replay shows only finished games
        try:
            return self.make_own(gid)
        except Exception as e:
            log(gid, "relay copy not made:", type(e).__name__, str(e)[:300])
            return None

    def make_own(self, gid, extra=None, fog_ok=False):
        """The relay's own copy of game gid from its kept turns (and extra, {index: record}), stored;
        (gzipped storyboard, complete?), or None if the record doesn't end the game. Blocking."""
        gid = str(int(gid))
        recs = self.replays.turns(gid, extra)
        if len(recs) < 2 or not relay.game_over(recs[max(recs)]):
            return None
        doc = self.replays.build(gid, recs, fog_ok=fog_ok)
        if not doc:
            return None
        doc["source"] = "awbw"
        doc["relay"] = True
        doc["meta"] = meta_of(gid, [recs[i] for i in sorted(recs)])
        data = gzip.compress(json.dumps(doc, separators=(",", ":")).encode())
        self.store.write_bytes(OWN.format(gid=gid), data)
        full = not doc.get("missing")
        log(gid, f"relay copy made: {len(doc.get('turns') or [])} turns, {len(data) // 1024} KB"
            + ("" if full else f", {doc['missing']} turns missing"))
        return self._keep_own(gid, data, full)

    def _keep_own(self, gid, data, full):
        self.own_ready.pop(gid, None)
        self.own_ready[gid] = (data, full)
        while len(self.own_ready) > 6:
            self.own_ready.pop(next(iter(self.own_ready)))
        return data, full

    def ended(self, gid, turns=None, fog_ok=False):
        """A game followed live (or loaded from AWBW) is over: its relay copy is made from the
        turns kept, and the mirror is asked again next time. True if there's a copy. Blocking."""
        self.recheck(gid)
        try:
            return bool(self.make_own(gid, turns, fog_ok=fog_ok))
        except Exception as e:
            log(gid, "relay copy not made:", type(e).__name__, str(e)[:300])
            return False

    def available(self, gid):
        """Whether /awbw-replay has game gid ready (the mirror's copy or the relay's). Blocking."""
        return bool(self.stored(gid) or self.own(gid))

    def _keep(self, gid, data):
        self.ready.pop(gid, None)
        self.ready[gid] = data
        while len(self.ready) > 6:
            self.ready.pop(next(iter(self.ready)))

    # The endpoint ------------------------------------------------------------------------------
    async def lookup(self, gid):
        """(HTTP status, body bytes or JSON dict) for game gid."""
        if not GID.fullmatch(gid or ""):
            return 400, {"error": "bad_id", "message": "That isn’t an AWBW game id."}
        gid = str(int(gid))
        loop = asyncio.get_running_loop()
        data = await loop.run_in_executor(None, self.stored, gid)
        if data:
            return 200, Served(data)
        own = await loop.run_in_executor(None, self.own, gid)
        if own and own[1]:
            return 200, self._own(own)      # the whole game: as good as the mirror's
        status, body = await self._lookup(gid, loop)
        if own and status in (404, 409, 502, 503):
            return 200, self._own(own)      # turns missing, but better than nothing until the mirror has it
        return status, body

    @staticmethod
    def _own(own):
        s = Served(own[0])
        s.final = own[1]
        return s

    async def _lookup(self, gid, loop):
        r = self.refused.get(gid)
        if r and r[0] > time.time():
            return self._refusal(r[1], r[2])
        if gid in self.jobs:
            return 202, {"status": self.jobs[gid]["status"], "message": self.jobs[gid]["message"],
                         "position": self._position(gid)}
        led = await loop.run_in_executor(None, self.ledger, gid)
        until = led.get("retry_after") or 0
        if until > time.time() and led.get("code") in (NOT_AVAILABLE, NOT_FINISHED):
            msg = NOT_FINISHED_MSG if led["code"] == NOT_FINISHED else NOT_AVAILABLE_MSG
            self.refused[gid] = (until, led["code"], msg)
            return self._refusal(led["code"], msg)
        has_raw = led.get("mirror") == "finished"
        if not has_raw and (len(self.queue) >= MAX_QUEUE or self.pacer.room() <= 0):
            wait = max(30, int(self.pacer.wait_for_room()))
            return 503, {"error": "busy", "message": "Battle Lab is fetching other games right now. Try again shortly.",
                         "retry": wait}
        self.jobs[gid] = {"status": "queued", "message": "Waiting its turn to be fetched…"}
        self.queue.append(gid)
        self._start()
        return 202, {"status": "queued", "message": self.jobs[gid]["message"], "position": self._position(gid)}

    def recheck(self, gid):
        """A game followed live just ended: the next request asks the mirror again, instead of
        waiting out a refusal from while it was being played. Blocking (the ledger)."""
        gid = str(int(gid))
        self.refused.pop(gid, None)
        led = self.ledger(gid)
        if led.get("code") in (NOT_AVAILABLE, NOT_FINISHED):
            self._note(gid, retry_after=None, code=None)

    def _position(self, gid):
        try:
            return list(self.queue).index(gid) + 1
        except ValueError:
            return 0

    @staticmethod
    def _refusal(code, message):
        status = {NOT_AVAILABLE: 404, NOT_FINISHED: 409, "bad_id": 400}.get(code, 502)
        return status, {"error": code, "message": message}

    def _start(self):
        if not self.task or self.task.done():
            self.task = asyncio.create_task(self._worker())

    async def _worker(self):
        while self.queue:
            gid = self.queue[0]
            try:
                await self._make(gid)
            except Refused as e:
                ttl = {NOT_AVAILABLE: NOT_AVAILABLE_FOR, NOT_FINISHED: NOT_FINISHED_FOR}.get(e.code, FAILED_FOR)
                self.refused[gid] = (time.time() + ttl, e.code, e.message)
                log(gid, "refused:", e.code, e.message)
            except Exception as e:
                self.refused[gid] = (time.time() + FAILED_FOR, "failed", "Battle Lab couldn’t make this game’s replay. Try again later.")
                log(gid, "failed:", type(e).__name__, str(e)[:300])
            finally:
                self.queue.popleft()
                self.jobs.pop(gid, None)

    def _status(self, gid, status, message):
        if gid in self.jobs:
            self.jobs[gid] = {"status": status, "message": message}

    # Fetching ----------------------------------------------------------------------------------
    async def _session(self):
        if self.http is None:
            from aiohttp import ClientSession, ClientTimeout
            self.http = ClientSession(timeout=ClientTimeout(total=60), headers={"User-Agent": UA})
        return self.http

    async def _get(self, gid, url, host, what):
        http = await self._session()
        def note(w):
            self._status(gid, "waiting", f"Waiting {int(w) + 1} s to be polite to {host}…")
        async def go():
            self._status(gid, "fetching", f"Fetching {what}…")
            async with http.get(url, headers={"User-Agent": UA}) as r:
                return r.status, await r.read(), r.headers.get("Content-Type", "")
        return await self.pacer.run(host, go, note)

    async def fetch_map_info(self, mid):
        """AWBW's map_info for map mid (the pacer's turn; its caller keeps the answer), or None."""
        http = await self._session()
        async def go():
            async with http.get(AWBW_MAP.format(mid=mid), headers={"User-Agent": UA}) as r:
                return r.status, await r.read()
        st, body = await self.pacer.run("awbw.amarriner.com", go)
        return json.loads(body) if st == 200 else None

    async def _make(self, gid):
        loop = asyncio.get_running_loop()
        run = lambda f, *a: loop.run_in_executor(None, f, *a)
        led = await run(self.ledger, gid)
        raw = await run(self.store.read_bytes, f"awbw/raw/{gid}.zip") if led.get("mirror") == "finished" else None
        if not raw:
            # The mirror's zip. A finished one is the last fetch of this game, ever; a missing or
            # unfinished one is tried again only after a while (lookup reads retry_after).
            st, body, _ = await self._get(gid, MIRROR.format(gid=gid), MIRROR_HOST, "the replay from awbw.mooo.com")
            state = "missing"
            if st == 200 and body[:2] == b"PK":
                try:
                    _, _, turns = awbw_zip.read_zip(body)
                    state = "finished" if awbw_zip.finished(turns) else "unfinished"
                except Exception as e:
                    log(gid, "mirror zip unreadable:", e)
                    state = "unreadable"
                await run(self.store.write_bytes, f"awbw/raw/{gid}.zip", body)
            elif st not in (404, 410, 200):
                state = f"http-{st}"
            log(gid, "mirror:", state)
            if state == "finished":
                await run(lambda: self._note(gid, mirror=state, mirror_at=int(time.time()), retry_after=None, code=None))
                raw = body
            else:
                code, ttl, msg = ((NOT_FINISHED, NOT_FINISHED_FOR, NOT_FINISHED_MSG) if state == "unfinished"
                                  else (NOT_AVAILABLE, NOT_AVAILABLE_FOR, NOT_AVAILABLE_MSG))
                await run(lambda: self._note(gid, mirror=state, mirror_at=int(time.time()),
                                             retry_after=int(time.time() + ttl), code=code))
                raise Refused(code, msg)
        recs, meta = await self._from_zip(gid, raw)
        self._status(gid, "building", "Making the replay…")
        data = await run(self._build, gid, recs, meta)
        self._keep(gid, data)

    async def _map(self, gid, mid):
        """The map's terrain (AWBW's map_info), fetched once a map and kept: the zip has none.
        This is the endpoint's only request to AWBW, and maps are shared by many games."""
        loop = asyncio.get_running_loop()
        m = await loop.run_in_executor(None, self._read_json, f"awbw/maps/{mid}.json")
        if m:
            return m
        st, body, _ = await self._get(gid, AWBW_MAP.format(mid=mid), "awbw.amarriner.com", "the map")
        m = json.loads(body) if st == 200 else {}
        if not m.get("Terrain Map"):
            raise Refused("failed", "Battle Lab couldn’t get this game’s map. Try again later.")
        await loop.run_in_executor(None, self.store.write, f"awbw/maps/{mid}.json", json.dumps(m))
        return m

    async def _from_zip(self, gid, raw):
        _, states, turns = awbw_zip.read_zip(raw)
        first = states[0]
        mp = await self._map(gid, first.get("maps_id"))
        # The players' names, from the record's own messages ("X has resigned!", "X is the
        # winner!"): nothing is asked of AWBW for them.
        # The records are made one at a time as they're read (awbw_zip.Records): a long 50x50 game's
        # are far bigger than Cloud Run's 512 MiB, and its disk is memory too.
        def make():
            names = awbw_zip.names_in(states, turns)
            recs = awbw_zip.Records((None, states, turns), awbw_zip.terrain_grid(mp), names)
            return recs, meta_of(gid, recs, mp.get("Name"), first.get("maps_id"), first.get("name"))
        return await asyncio.get_running_loop().run_in_executor(None, make)

    def _build(self, gid, recs, meta):
        """The game storyboard, gzipped and stored. Blocking."""
        # Streamed: each record goes to libaw on its stdin as it's made (one JSON a line), and libaw's
        # storyboard is gzipped as it comes, this game's fields put in front; neither the records
        # nor the storyboard (tens of MB of JSON for a long 50x50 game) is ever whole in memory.
        p = subprocess.Popen([self.bin, "--game-storyboard", "-"], stdin=subprocess.PIPE,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        err, fed = [], []
        def feed():
            try:
                for rec in recs:
                    p.stdin.write(json.dumps(rec, separators=(",", ":")).encode() + b"\n")
                    fed.append(1)
            except BrokenPipeError:
                pass
            except BaseException as e:      # a record that can't be made: libaw gets no more
                err.append(e)
            finally:
                try:
                    p.stdin.close()
                except BrokenPipeError:
                    pass
        threads = [threading.Thread(target=feed, daemon=True),
                   threading.Thread(target=lambda: err.append(p.stderr.read()), daemon=True)]
        for t in threads:
            t.start()
        head = json.dumps({"game": int(gid), "source": "awbw", "meta": meta}, separators=(",", ":"))
        buf = io.BytesIO()
        with gzip.GzipFile(fileobj=buf, mode="wb") as z:
            first = p.stdout.read(1 << 16).lstrip()
            if first[:1] != b"{":
                first = b""
            else:
                # {"game":..,"source":..,"meta":..,<libaw's keys>} (or just ours if libaw's is {}).
                rest = first[1:].lstrip()
                z.write(head[:-1].encode() + (b"," if rest[:1] != b"}" else b"") + rest)
                while chunk := p.stdout.read(1 << 20):
                    z.write(chunk)
        try:
            code = p.wait(timeout=600)
        except subprocess.TimeoutExpired:
            p.kill()
            raise RuntimeError("libaw took too long to make the replay")
        for t in threads:
            t.join()
        bad = [e for e in err if isinstance(e, BaseException)]
        if bad:
            raise bad[0]
        if code != 0 or not first:
            msg = b"".join(e for e in err if isinstance(e, bytes)).decode(errors="replace").strip()
            raise RuntimeError(f"libaw rejected the game: {msg[-400:]}")
        turns = len(fed)
        data = buf.getvalue()
        self.store.write_bytes(f"replays/awbw-{gid}.json.gz", data)
        log(gid, f"replay made: {turns} turns, {len(data) // 1024} KB")
        return data


NOT_FINISHED_MSG = ("This game isn’t finished yet, or the replay mirror’s copy is from before it ended. Battle "
                    "Lab only replays finished games, so nothing hidden or live is shown. Try again later.")
NOT_AVAILABLE_MSG = ("This game isn’t on the replay mirror (awbw.mooo.com) yet. Battle Lab gets replays only "
                     "from there, to keep its load on AWBW light. Try again later.")
