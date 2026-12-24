"""Whole-game replays of Battleground games, for the Replay link on their recaps: libaw's game
storyboard (`awbw-replay --game-storyboard`, what libaw's replay.html?game= plays), made from the
relay's own copies of the game's AWBW turns. Nothing extra is asked of AWBW.

- As the walker finishes each turn of the stream game, the relay keeps its record in its store
  (turns/GAME/NNN.json), so a restart or the stream moving on doesn't lose the turns seen so far.
- When the game's recap is made, its turns (kept, plus any still in memory) become one game
  storyboard, gzipped, at replays/battleground-GAME.json.gz, served as /replay.json?id=...
- Turns the relay never saw are skipped: the turn after them says how many are missing ("gap"),
  and the viewer notes it there.
- An Arena game's replay (replays/arena-GAME.json.gz) is made when the game ends from the boards the
  relay kept, without what the viewer has no use for (personas, engines, commentary).
- Fog games: the relay never fetches them (spectators can't see their units), so they get no
  replay; a game storyboard of one would say "fog" and the page would offer only the players' views.
"""
import gzip, io, json, re, subprocess, tempfile
from pathlib import Path


def log(*a):
    print("replays:", *a, flush=True)


def turn_index(name):
    m = re.search(r"/(\d+)\.json$", name)
    return int(m.group(1)) if m else None


def with_gaps(sbs, indices):
    """The turn storyboards, each with its record's index ("index") and, after turns the record is
    missing, how many ("gap")."""
    prev = -1
    out = []
    for sb, i in zip(sbs, indices):
        sb = {**sb, "index": i}
        if i - prev > 1:
            sb["gap"] = i - prev - 1
        prev = i
        out.append(sb)
    return out


ARENA_DROP = ("exhibition", "pick", "captions", "speakers", "card", "threat_hq", "live", "prematch")


class Replays:
    def __init__(self, store, bin_="awbw-replay"):
        self.store, self.bin = store, bin_
        self.kept = {}       # game -> indices of its turns in the store
        self.cache = {}      # replay id -> gzipped bytes (a few, newest last)

    # The stream game's turns, kept as the walker finishes them ------------------------------------
    def _kept(self, gid):
        gid = str(gid)
        if gid not in self.kept:
            try:
                self.kept[gid] = {i for i in (turn_index(n) for n in self.store.list(f"turns/{gid}/")) if i is not None}
            except Exception as e:
                log(f"game {gid}: turns unlisted:", e)
                self.kept[gid] = set()
        return self.kept[gid]

    def keep(self, gid, turns):
        """Store the finished turns ({index: AWBW turn record}) of game gid not kept yet. Blocking."""
        have = self._kept(gid)
        n = 0
        for i, rec in sorted((int(k), v) for k, v in (turns or {}).items()):
            if i in have or not isinstance(rec, dict):
                continue
            try:
                self.store.write(f"turns/{gid}/{i:03d}.json", json.dumps(rec))
                have.add(i); n += 1
            except Exception as e:
                log(f"game {gid} turn {i}: not kept:", e)
                break
        return n

    def last_turn(self, gid):
        """(how many turns are kept, the last kept one's record or None) of game gid. Blocking."""
        have = self._kept(gid)
        if not have:
            return 0, None
        try:
            return len(have), json.loads(self.store.read(f"turns/{gid}/{max(have):03d}.json") or "null")
        except Exception as e:
            log(f"game {gid} turn {max(have)}: unreadable:", e)
            return len(have), None

    def turns(self, gid, extra=None):
        """{index: record} of game gid: the kept turns, and extra ({index: record}, in memory) over them."""
        out = {}
        for i in sorted(self._kept(gid)):
            try:
                out[i] = json.loads(self.store.read(f"turns/{gid}/{i:03d}.json") or "null")
            except Exception as e:
                log(f"game {gid} turn {i}: unreadable:", e)
        for k, v in (extra or {}).items():
            if isinstance(v, dict):
                out[int(k)] = v
        return {i: v for i, v in out.items() if isinstance(v, dict)}

    # The replay -------------------------------------------------------------------------------
    def build(self, gid, extra=None, fog_ok=False):
        """Game gid's game storyboard (a dict), or None (fewer than two turns, or a fog game unless
        fog_ok: a finished game hides nothing, so its whole record may be shown)."""
        recs = self.turns(gid, extra)
        if len(recs) < 2:
            return None
        idx = sorted(recs)
        with tempfile.TemporaryDirectory(prefix=f"replay-{gid}-") as d:
            for i in idx:
                Path(d, f"turn-{i:03d}.json").write_text(json.dumps(recs[i]))
            r = subprocess.run([self.bin, "--game-storyboard", d], capture_output=True, text=True, timeout=300)
        if r.returncode != 0:
            raise RuntimeError(r.stderr.strip()[-300:])
        doc = json.loads(r.stdout)
        sbs = doc.get("turns") or []
        if len(sbs) != len(idx):
            raise RuntimeError(f"{len(sbs)} storyboards of {len(idx)} turns")
        if not fog_ok and any((sb.get("start") or {}).get("fog") for sb in sbs):
            return None   # the page never showed it: no replay
        doc["turns"] = with_gaps(sbs, idx)
        doc["game"] = int(gid)
        missing = sum(sb.get("gap", 0) for sb in doc["turns"])
        if missing:
            doc["missing"] = missing
        return doc

    @staticmethod
    def rid(gid):
        return f"battleground-{int(gid)}"

    def make(self, gid, extra=None):
        """Builds and stores game gid's replay; its id, or None. Blocking."""
        doc = self.build(gid, extra)
        if not doc:
            return None
        data = gzip.compress(json.dumps(doc, separators=(",", ":")).encode())
        rid = self.rid(gid)
        self.store.write_bytes(f"replays/{rid}.json.gz", data)
        self._cache(rid, data)
        log(f"{rid}: {len(doc['turns'])} turns, {len(data) // 1024} KB" + (f", {doc['missing']} turns missing" if doc.get("missing") else ""))
        return rid

    def make_arena(self, game, boards):
        """Stores an Arena game's replay from its boards (one a turn, in order); its id, or None. The
        game is over, so a fog game's board is shown whole. Blocking. Written turn by turn: a 16-seat
        game's 400 turns are over 20 MB of JSON."""
        boards = [b for b in boards or [] if isinstance(b, dict) and isinstance(b.get("turn"), int) and b.get("start")]
        if len(boards) < 2:
            return None
        out, prev = io.BytesIO(), None
        with gzip.GzipFile(fileobj=out, mode="wb", mtime=0) as z:
            z.write(b'{"format":"libaw-game","game":%d,"turns":[' % int(game))
            for b in boards:
                sb = {k: v for k, v in b.items() if k not in ARENA_DROP}
                sb["start"] = {**b["start"], "fog": False}
                if prev is not None and b["turn"] - prev > 1:
                    sb["gap"] = b["turn"] - prev - 1
                z.write((b"," if prev is not None else b"") + json.dumps(sb, separators=(",", ":")).encode())
                prev = b["turn"]
            z.write(b"]}")
        rid = f"arena-{int(game)}"
        self.store.write_bytes(f"replays/{rid}.json.gz", out.getvalue())
        log(f"{rid}: {len(boards)} turns, {out.tell() // 1024} KB")
        return rid

    def _cache(self, rid, data):
        self.cache.pop(rid, None)
        self.cache[rid] = data
        while len(self.cache) > 8:
            self.cache.pop(next(iter(self.cache)))

    def read(self, rid):
        """A stored replay's gzipped bytes, or None. Blocking."""
        if not re.fullmatch(r"(battleground|arena)-\d{1,12}", rid or ""):
            return None
        if rid in self.cache:
            return self.cache[rid]
        data = self.store.read_bytes(f"replays/{rid}.json.gz")
        if data:
            self._cache(rid, data)
        return data
