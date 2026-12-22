"""Recap Shorts: when a game ends, the relay asks the recap service for its Short (a vertical video,
under a minute) and keeps a small index the page lists, newest first, with each video's play count.

- Battleground: every stream game Battleground settles (its /v1/results, read once a minute), with
  the relay's own copies of the game's AWBW turns when it followed it (so AWBW is asked only for
  what's missing, once). A game that isn't over on AWBW yet is tried again later.
- Arena: every bot game the exhibition feed ends, with the boards the relay saw (fog games too:
  the game is over).
- Replays: an Arena recap's "replay" is the recap service's game storyboard (a URL); a Battleground
  recap's is the relay's own (server/replays.py, "/replay.json?id=..." on the relay), made with its
  Short, and for listed recaps without one when the relay starts, where it kept the game's turns.

One Short at a time, in order. The index (recaps.json), the plays (recap-plays.json) and the
queue (recaps-queue.json) live in the relay's store, so a restart neither loses nor repeats one.
Plays are counted per video with no cookies and nothing about the viewer kept: a page counts a
play the first time its video starts, and the relay drops repeats from one address within an hour
(held in memory only, never stored or logged).

Env: SHORTS_URL (the recap service's POST /short), REEL_TOKEN (its token, sent as X-Reel-Token;
the call also carries the relay's Google identity token, which the service's Cloud Run IAM wants),
SHORT_NARRATOR (a voice, or "off"), RECAP_BACKFILL_H (how far back a fresh relay picks up settled
games, default 3 hours). Without SHORTS_URL nothing is made, and the index is served as it is."""
import asyncio, gzip, hashlib, json, os, re, time
from datetime import datetime, timezone
from urllib.parse import urlsplit

from aiohttp import ClientTimeout

SHORTS_URL = os.environ.get("SHORTS_URL", "").strip() or None
REEL_TOKEN = os.environ.get("REEL_TOKEN", "").strip() or None
NARRATOR = os.environ.get("SHORT_NARRATOR", "").strip() or None
BACKFILL_H = float(os.environ.get("RECAP_BACKFILL_H", "3"))
KEPT = 300            # entries in the index
WAIT = 90.0           # seconds after a game ends before its Short is asked for (the last turn lands)
TRIES = {"not over": (900, 12), "busy": (300, 12), "daily limit": (6 * 3600, 3)}   # error: (retry after s, tries)
METADATA = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/identity"


def log(*a):
    print("recaps:", *a, flush=True)


def parse_time(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def tidy(r):
    """An index entry as the page shows it: a "co" that is not a CO's name but carries the word
    Battle Lab never shows goes unnamed (the CO of that name, exactly, is shown), and one winner "wins"."""
    barred = lambda c: bool(re.search(r"fl" r"ak", str(c or ""), re.I)) and c != "Fl" "ak"
    r = {**r, "players": [{**p, "co": None if barred(p.get("co")) else p.get("co")}
                          for p in r.get("players") or []]}
    res = str(r.get("result") or "")
    if res.endswith(" win.") and " and " not in res and "," not in res:
        r["result"] = res[:-5] + " wins."
    return r


def brains(boards):
    """{name: brain} from the exhibition boards' seats (exhibition.seats, a map or list keyed by pid:
    username plus the seat's engine, or bot), the last board that names them winning."""
    out = {}
    for b in boards or []:
        seats = ((b or {}).get("exhibition") or {}).get("seats") if isinstance(b, dict) else None
        for s in (seats.values() if isinstance(seats, dict) else seats or []):
            if not isinstance(s, dict):
                continue
            brain = s.get("engine") or s.get("bot")
            name = s.get("username") or s.get("name")
            if brain and name and isinstance(brain, str):
                out[str(name)] = brain
    return out


def map_credit(boards):
    """The map's credit from the exhibition boards (exhibition.map_credit: a generated map's
    {"text", "url", "seed"}), the last board that has one winning; None for an AWBW map."""
    out = None
    for b in boards or []:
        c = ((b or {}).get("exhibition") or {}).get("map_credit") if isinstance(b, dict) else None
        if isinstance(c, dict) and c.get("text"):
            out = {k: c.get(k) for k in ("text", "url", "seed")}
    return out


def playtest_of(boards):
    """{"label", "id"} when the boards are a map playtest's game (exhibition.playtest, stamped by the
    relay: server/playtest.py stream_tag), else None: the recap is labeled a playtest wherever it's listed."""
    for b in reversed(boards or []):
        t = ((b or {}).get("exhibition") or {}).get("playtest") if isinstance(b, dict) else None
        if isinstance(t, dict) and t.get("id"):
            return {"label": str(t.get("label") or "Map playtest"), "id": str(t["id"])}
    return None


def with_brains(players, found):
    """players, each given its "brain" when found has the player's name."""
    return [{**p, "brain": found[p["name"]]} if p.get("name") in found and not p.get("brain") else p
            for p in players or []]


class Recaps:
    def __init__(self, store, clock=time.time, post=None):
        self.store, self.clock = store, clock
        self.http = None
        self.post = post or self._post
        self.index = self._load("recaps.json", [])
        self.plays = self._load("recap-plays.json", {})
        self.queue = self._load("recaps-queue.json", [])
        self.payloads = {}           # job id -> callable giving its turns/boards (memory only)
        self.seen_ip = {}            # (hash of address + video, hour) -> True, memory only
        self.wake = asyncio.Event()
        self.token = (None, 0.0)
        self.dirty_plays = False
        self.started = clock()

    def _load(self, name, empty):
        try:
            v = json.loads(self.store.read(name) or "null")
            return v if isinstance(v, type(empty)) else empty
        except Exception as e:
            log(f"{name} unreadable:", e)
            return empty

    def _save(self, name, value):
        try:
            self.store.write(name, json.dumps(value))
        except Exception as e:
            log(f"{name} not saved:", e)

    def doc(self, kind=None):
        rows = [r for r in self.index if not kind or r.get("kind") == kind]
        return {"recaps": [{**tidy(r), "plays": self.plays.get(r["id"], 0)} for r in rows],
                "pending": [{"id": j["id"], "kind": j["kind"], "game": j["game"]} for j in self.queue]}

    # Games that ended --------------------------------------------------------------------------
    def enqueue(self, kind, game, payload=None, at=None):
        """Asks for game's Short (once: not if it's in the index or the queue already)."""
        jid = f"{kind}-{game}"
        if any(r["id"] == jid for r in self.index) or any(j["id"] == jid for j in self.queue):
            return False
        self.queue.append({"id": jid, "kind": kind, "game": int(game), "tries": 0, "due": (at or self.clock()) + WAIT})
        if payload is not None:
            self.payloads[jid] = payload
        self._save("recaps-queue.json", self.queue)
        log("queued", jid)
        self.wake.set()
        return True

    def battleground_results(self, doc, turns_for=None):
        """Battleground's /v1/results: each game it settled (since BACKFILL_H before this relay started)."""
        games = (doc or {}).get("games") if isinstance(doc, dict) else None
        n = 0
        for g in games or []:
            if not isinstance(g, dict) or g.get("status") != "resolved" or not str(g.get("game_id") or "").isdigit():
                continue
            t = parse_time(g.get("resolved_at"))
            if t is None or t < self.started - BACKFILL_H * 3600:
                continue
            gid = int(g["game_id"])
            n += self.enqueue("battleground", gid, (lambda gid=gid: turns_for(gid)) if turns_for else None)
        return n

    # Plays --------------------------------------------------------------------------------------
    def play(self, vid, addr):
        if not any(r["id"] == vid for r in self.index):
            return None
        hour = int(self.clock() // 3600)
        key = (hashlib.sha256(f"{addr}|{vid}".encode()).hexdigest()[:16], hour)
        self.seen_ip = {k: v for k, v in self.seen_ip.items() if k[1] >= hour - 1}
        if key not in self.seen_ip:
            self.seen_ip[key] = True
            self.plays[vid] = self.plays.get(vid, 0) + 1
            self.dirty_plays = True
        return self.plays[vid]

    # The worker ---------------------------------------------------------------------------------
    make_replay = None   # fn(game) -> replay id or None (blocking): a Battleground game's replay

    async def replay_of(self, entry):
        """Gives a Battleground entry its replay ("replay": the relay's path) when the relay can make one."""
        if entry.get("kind") != "battleground" or entry.get("replay") or not self.make_replay:
            return False
        try:
            rid = await asyncio.get_running_loop().run_in_executor(None, self.make_replay, entry["game"])
        except Exception as e:
            log(entry["id"], "no replay:", type(e).__name__, e)
            return False
        if rid:
            entry["replay"] = f"/replay.json?id={rid}"
        return bool(rid)

    async def backfill_replays(self):
        """Listed Battleground recaps without a replay get one, where the relay kept their turns."""
        n = 0
        for r in list(self.index):
            n += await self.replay_of(r)
        if n:
            log("replays backfilled:", n)
            await asyncio.get_running_loop().run_in_executor(None, self._save, "recaps.json", self.index)

    async def run(self):
        loop = asyncio.get_running_loop()
        last_save = 0.0
        await self.backfill_replays()
        while True:
            if self.dirty_plays and self.clock() - last_save > 30:
                self.dirty_plays, last_save = False, self.clock()
                await loop.run_in_executor(None, self._save, "recap-plays.json", self.plays)
            due = [j for j in self.queue if j["due"] <= self.clock()]
            if not due or not SHORTS_URL:
                self.wake.clear()
                try:
                    await asyncio.wait_for(self.wake.wait(), timeout=15)
                except asyncio.TimeoutError:
                    pass
                continue
            job = min(due, key=lambda j: j["due"])
            await self.one(job)

    async def one(self, job):
        body = {"kind": job["kind"], "gameId": job["game"]}
        if NARRATOR:
            body["narrator"] = NARRATOR
        p = self.payloads.get(job["id"])
        try:
            extra = (await asyncio.get_running_loop().run_in_executor(None, p)) if callable(p) else p
        except Exception:
            extra = None
        if extra:
            body["turns" if job["kind"] == "battleground" else "boards"] = extra
        t0 = self.clock()
        try:
            res = await self.post(body)
        except Exception as e:
            res = {"error": f"{type(e).__name__}"}
            log(job["id"], "failed:", type(e).__name__, e)
        err = (res or {}).get("error")
        if res and res.get("url"):
            entry = {k: res.get(k) for k in ("id", "kind", "game", "players", "map", "days", "result", "reason", "link",
                                               "finished", "url", "poster", "duration", "narrator", "replay")}
            entry["id"] = job["id"]
            if job["kind"] == "arena" and entry.get("players") and isinstance(extra, list):
                entry["players"] = with_brains(entry["players"], brains(extra))
            if job["kind"] == "arena" and isinstance(extra, list) and map_credit(extra):
                entry["map_credit"] = map_credit(extra)
            if job["kind"] == "arena" and isinstance(extra, list) and playtest_of(extra):
                entry["playtest"] = playtest_of(extra)
            if job["kind"] == "battleground":
                entry["replay"] = None
                await self.replay_of(entry)
            self.index = [r for r in self.index if r["id"] != job["id"]] + [entry]
            self.index.sort(key=lambda r: r.get("finished") or "", reverse=True)
            del self.index[KEPT:]
            self._drop(job)
            await asyncio.get_running_loop().run_in_executor(None, self._save, "recaps.json", self.index)
            log(job["id"], f"made in {self.clock() - t0:.0f} s:", res.get("url"), "usd", (res.get("usd") or {}).get("total"))
            if self.on_new:
                await self.on_new(entry)
            return
        after, most = TRIES.get(err, (600, 4))
        job["tries"] += 1
        if job["tries"] >= most:
            log(job["id"], "given up:", err)
            self._drop(job)
        else:
            job["due"] = self.clock() + after
            log(job["id"], f"{err}: again in {after // 60:.0f} min (try {job['tries']} of {most})")
        self._save("recaps-queue.json", self.queue)

    on_new = None   # async fn(entry): tell the pages

    def _drop(self, job):
        self.queue = [j for j in self.queue if j["id"] != job["id"]]
        self.payloads.pop(job["id"], None)
        self._save("recaps-queue.json", self.queue)

    async def _identity(self):
        tok, until = self.token
        if tok and self.clock() < until:
            return tok
        u = urlsplit(SHORTS_URL)
        try:
            async with self.http.get(METADATA, params={"audience": f"{u.scheme}://{u.netloc}"},
                                     headers={"Metadata-Flavor": "Google"}, timeout=ClientTimeout(total=5)) as r:
                tok = (await r.text()).strip() if r.status == 200 else None
        except Exception:
            tok = None   # off Google Cloud (a local run): the service's own token only
        self.token = (tok, self.clock() + 1800)
        return tok

    async def _post(self, body):
        data = await asyncio.get_running_loop().run_in_executor(None, lambda: gzip.compress(json.dumps(body).encode()))
        h = {"Content-Type": "application/json", "Content-Encoding": "gzip", "X-Reel-Token": REEL_TOKEN or ""}
        tok = await self._identity()
        if tok:
            h["Authorization"] = f"Bearer {tok}"
        async with self.http.post(SHORTS_URL, data=data, headers=h, timeout=ClientTimeout(total=1000)) as r:
            if r.status != 200:
                return {"error": f"http {r.status}"}
            return await r.json(content_type=None)
