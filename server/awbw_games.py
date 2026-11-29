"""Replays of any finished AWBW game, by id: GET /awbw-replay/<games_id>.json.

The answer is libaw's game storyboard (what the replay page plays), made once and kept:

- From the store if it was made before (replays/awbw-ID.json.gz).
- Else the game's replay zip, fetched once from awbw.mooo.com (a public mirror of AWBW's replay
  downloads), turned into replay-API turn records (vendor/libaw/tools/awbw_zip.py, from libaw's
  tools/) and then the storyboard (`awbw-replay --game-storyboard`). The map's terrain (AWBW's
  map_info, once per map) and the players' names (the replay API's first turn, one request) come
  from AWBW.
- If the mirror doesn't have the game, or its copy stops before the end, the turns come from
  AWBW's replay API instead, turn by turn, as awbw_replay_export.py fetches them.

Only finished games: a record without a GameOver (a game in progress) is refused, so the page
can never show fog or a live game's position. Raw downloads stay in the relay's private store
(awbw/raw/), never served; libaw-data's tools/sync_awbw_raw.sh copies them into the private
corpus. A ledger (awbw/fetched/ID.json) makes each source fetched at most once per game.

Politeness: one outbound request at a time, at least GAP s between requests to the same host,
at most PER_HOUR requests an hour in all, a User-Agent naming Battle Lab, and failures remembered
for a while (a game in progress for NOT_FINISHED_FOR s).
"""
import asyncio, gzip, io, json, os, re, subprocess, sys, tempfile, time, zipfile
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _p in (Path(os.environ.get("LIBAW_WEB", ROOT / "vendor/libaw")) / "tools", ROOT / "vendor/libaw/tools"):
    if (_p / "awbw_zip.py").exists():
        sys.path.insert(0, str(_p))
        break
import awbw_zip   # noqa: E402

UA = "battle-lab/0.1 (Battle Lab replay viewer; https://github.com/collinjackson/battle-lab)"
MIRROR = "https://awbw.mooo.com/replay/{gid}.zip"
AWBW_MAP = "https://awbw.amarriner.com/api/map/map_info.php?maps_id={mid}"
AWBW_REPLAY = "https://awbw.amarriner.com/api/game/load_replay.php"
AWBW_HEADERS = {"Content-Type": "application/json;charset=UTF-8", "User-Agent": UA,
                "Origin": "https://awbw.amarriner.com", "Referer": "https://awbw.amarriner.com"}
GAP = 3.0                  # s between requests to one host
PER_HOUR = 60              # requests an hour, every host together
MAX_QUEUE = 6              # games waiting to be fetched; more and the endpoint says busy
MAX_TURNS = 400            # one game's API walk at most
NOT_FOUND_FOR = 1800       # s an unknown game is refused before it's tried again
NOT_FINISHED_FOR = 6 * 3600
FAILED_FOR = 600
GID = re.compile(r"\d{1,9}")


def log(*a):
    print(time.strftime("%H:%M:%S"), "awbw-games:", *a, flush=True)


class Refused(Exception):
    """The game can't be shown: code is not_found, not_finished or failed."""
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
        async with self.lock:
            while True:
                w = max(self.wait_for_room(), self.gap - (self.clock() - self.last.get(host, -1e9)))
                if w <= 0:
                    break
                if note:
                    note(w)
                await self.sleep(w)
            self.last[host] = self.clock()
            self.recent.append(self.clock())
            try:
                return await fn()
            finally:
                self.last[host] = self.clock()


def _turns_zip(turns):
    """The replay API's turn records as one zip of turn-NNN.json (the raw copy we keep)."""
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        for name, rec in turns:
            z.writestr(name, json.dumps(rec))
    return b.getvalue()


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
    def __init__(self, store, bin_="awbw-replay", pacer=None, http=None):
        self.store, self.bin = store, bin_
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
            return 200, data
        r = self.refused.get(gid)
        if r and r[0] > time.time():
            return self._refusal(r[1], r[2])
        if gid in self.jobs:
            return 202, {"status": self.jobs[gid]["status"], "message": self.jobs[gid]["message"],
                         "position": self._position(gid)}
        led = await loop.run_in_executor(None, self.ledger, gid)
        until = led.get("not_finished_until") or 0
        if until > time.time():
            self.refused[gid] = (until, "not_finished", NOT_FINISHED_MSG)
            return self._refusal("not_finished", NOT_FINISHED_MSG)
        has_raw = led.get("mirror") == "finished" or led.get("api") == "finished"
        if not has_raw and (len(self.queue) >= MAX_QUEUE or self.pacer.room() <= 0):
            wait = max(30, int(self.pacer.wait_for_room()))
            return 503, {"error": "busy", "message": "Battle Lab is fetching other games right now. Try again shortly.",
                         "retry": wait}
        self.jobs[gid] = {"status": "queued", "message": "Waiting its turn to be fetched…"}
        self.queue.append(gid)
        self._start()
        return 202, {"status": "queued", "message": self.jobs[gid]["message"], "position": self._position(gid)}

    def _position(self, gid):
        try:
            return list(self.queue).index(gid) + 1
        except ValueError:
            return 0

    @staticmethod
    def _refusal(code, message):
        status = {"not_found": 404, "not_finished": 409, "bad_id": 400}.get(code, 502)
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
                ttl = {"not_found": NOT_FOUND_FOR, "not_finished": NOT_FINISHED_FOR}.get(e.code, FAILED_FOR)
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

    async def _post_awbw(self, gid, payload, what):
        http = await self._session()
        def note(w):
            self._status(gid, "waiting", f"Waiting {int(w) + 1} s to be polite to AWBW…")
        async def go():
            self._status(gid, "fetching", f"Fetching {what} from AWBW…")
            async with http.post(AWBW_REPLAY, json=payload, headers=AWBW_HEADERS) as r:
                if r.status in (429, 502, 503, 504):
                    raise Refused("failed", "AWBW is busy. Try again later.")
                r.raise_for_status()
                return await r.json(content_type=None)
        return await self.pacer.run("awbw.amarriner.com", go, note)

    async def _make(self, gid):
        loop = asyncio.get_running_loop()
        run = lambda f, *a: loop.run_in_executor(None, f, *a)
        led = await run(self.ledger, gid)
        # 1. The mirror's zip, fetched once ever.
        raw = None
        if led.get("mirror") is None:
            st, body, ctype = await self._get(gid, MIRROR.format(gid=gid), "awbw.mooo.com", "the replay from awbw.mooo.com")
            if st == 200 and body[:2] == b"PK":
                await run(self.store.write_bytes, f"awbw/raw/{gid}.zip", body)
                raw = body
                try:
                    _, _, turns = awbw_zip.read_zip(body)
                    state = "finished" if awbw_zip.finished(turns) else "unfinished"
                except Exception as e:
                    log(gid, "mirror zip unreadable:", e)
                    state = "unreadable"
            else:
                state = "missing" if st in (404, 410) or st == 200 else f"http-{st}"
            led = await run(lambda: self._note(gid, mirror=state, mirror_at=int(time.time())))
            log(gid, "mirror:", state)
        elif led.get("mirror") == "finished":
            raw = await run(self.store.read_bytes, f"awbw/raw/{gid}.zip")
        if led.get("mirror") == "finished" and raw:
            recs, meta = await self._from_zip(gid, raw, led)
        else:
            recs, meta = await self._from_api(gid, led)
        self._status(gid, "building", "Making the replay…")
        data = await run(self._build, gid, recs, meta)
        self._keep(gid, data)

    async def _turn0(self, gid):
        """The replay API's first turn: the players' names. Kept, so it's asked once."""
        loop = asyncio.get_running_loop()
        t = await loop.run_in_executor(None, self._read_json, f"awbw/raw/{gid}-turn0.json")
        if t:
            return t
        t = await self._post_awbw(gid, {"gameId": int(gid), "turn": 0, "turnDay": 1, "turnPId": None, "initial": True}, "the players’ names")
        if isinstance(t, dict) and t.get("gameState"):
            await loop.run_in_executor(None, self.store.write, f"awbw/raw/{gid}-turn0.json", json.dumps(t))
        return t

    async def _map(self, gid, mid):
        loop = asyncio.get_running_loop()
        m = await loop.run_in_executor(None, self._read_json, f"awbw/maps/{mid}.json")
        if m:
            return m
        st, body, _ = await self._get(gid, AWBW_MAP.format(mid=mid), "awbw.amarriner.com", "the map from AWBW")
        if st != 200:
            raise Refused("failed", f"AWBW didn’t send the game’s map ({st}). Try again later.")
        m = json.loads(body)
        if not m.get("Terrain Map"):
            raise Refused("failed", "AWBW didn’t send the game’s map. Try again later.")
        await loop.run_in_executor(None, self.store.write, f"awbw/maps/{mid}.json", json.dumps(m))
        return m

    async def _from_zip(self, gid, raw, led):
        _, states, turns = awbw_zip.read_zip(raw)
        first = states[0]
        mp = await self._map(gid, first.get("maps_id"))
        names = {}
        try:
            t0 = await self._turn0(gid)
            for p in awbw_zip.lst(((t0 or {}).get("gameState") or {}).get("players")):
                names[int(p["players_id"])] = p.get("users_username")
        except Refused:
            raise
        except Exception as e:
            log(gid, "names unavailable:", e)
        grid = awbw_zip.terrain_grid(mp)
        recs = [r for _, r in awbw_zip.records(raw, grid, names)]
        meta = meta_of(gid, recs, mp.get("Name"), first.get("maps_id"), first.get("name"))
        return recs, meta

    async def _from_api(self, gid, led):
        loop = asyncio.get_running_loop()
        if led.get("api") == "finished":
            raw = await loop.run_in_executor(None, self.store.read_bytes, f"awbw/raw/{gid}-api.zip")
            if raw:
                z = zipfile.ZipFile(io.BytesIO(raw))
                recs = [json.loads(z.read(n)) for n in sorted(z.namelist())]
                return recs, meta_of(gid, recs)
        import relay
        w = relay.Walker(int(gid))
        n = [0]
        async def fetch(payload):
            n[0] += 1
            d = await self._post_awbw(gid, payload, f"turn {n[0]}")
            if not isinstance(d, dict) or not d.get("gameState"):
                if n[0] == 1:
                    raise Refused("not_found", "AWBW has no replay of that game. Check the id.")
                raise Refused("failed", "AWBW stopped sending the game’s turns. Try again later.")
            return d
        async def nosleep(_):
            return None
        await w.walk(fetch, nosleep, MAX_TURNS)
        if not w.over:
            until = int(time.time() + NOT_FINISHED_FOR)
            await loop.run_in_executor(None, lambda: self._note(gid, api="unfinished", api_at=int(time.time()), not_finished_until=until))
            raise Refused("not_finished", NOT_FINISHED_MSG)
        recs = [w.turns[i] for i in sorted(w.turns)]
        files = [(f"turn-{i:03d}.json", rec) for i, rec in enumerate(recs)]
        await loop.run_in_executor(None, self.store.write_bytes, f"awbw/raw/{gid}-api.zip", _turns_zip(files))
        await loop.run_in_executor(None, lambda: self._note(gid, api="finished", api_at=int(time.time())))
        return recs, meta_of(gid, recs)

    def _build(self, gid, recs, meta):
        """The game storyboard, gzipped and stored. Blocking."""
        with tempfile.TemporaryDirectory(prefix=f"awbw-{gid}-") as d:
            for i, rec in enumerate(recs):
                Path(d, f"turn-{i:03d}.json").write_text(json.dumps(rec))
            r = subprocess.run([self.bin, "--game-storyboard", d], capture_output=True, text=True, timeout=600)
        if r.returncode != 0:
            raise RuntimeError(f"libaw rejected the game: {r.stderr.strip()[-400:]}")
        doc = json.loads(r.stdout)
        doc["game"] = int(gid)
        doc["source"] = "awbw"
        doc["meta"] = meta
        data = gzip.compress(json.dumps(doc, separators=(",", ":")).encode())
        self.store.write_bytes(f"replays/awbw-{gid}.json.gz", data)
        log(gid, f"replay made: {len(doc.get('turns') or [])} turns, {len(data) // 1024} KB")
        return data


NOT_FINISHED_MSG = ("This game isn’t finished yet. Battle Lab only replays finished games, "
                    "so nothing hidden or live is shown.")
