"""Map previews for the Spectate page's recaps: each game's day-1 board (the map as it started, so no
spoilers) as a plain colored box per tile, the way AWBW's own game lists preview a map, drawn as a
PNG one pixel a tile (the page scales it up without smoothing). Made from the replay the relay
already keeps (server/replays.py), or for an Arena game from its public game file next to its Short
(ARENA_REPLAY), once, then stored (previews/ID.png); nothing is asked of AWBW.
Colors and tile letters match web/previews.js."""
import gzip, json, os, re, struct, urllib.request, zlib
from pathlib import Path

TERRAIN = {
    "p": (156, 204, 101), "f": (79, 138, 58), "m": (160, 120, 80), "r": (185, 178, 163), "w": (111, 183, 232),
    "s": (60, 120, 200), "h": (230, 211, 138), "e": (47, 95, 154), "i": (107, 111, 120), "x": (140, 132, 120), "b": (216, 216, 216),
}
ARMY = {
    "os": (240, 90, 40), "bm": (58, 111, 224), "ge": (58, 168, 74), "yc": (232, 192, 32), "bh": (106, 90, 138), "rf": (176, 42, 42), "gs": (122, 138, 138),
    "bd": (154, 106, 58), "ab": (240, 144, 64), "js": (160, 192, 64), "ci": (58, 144, 192), "pc": (240, 128, 176), "tg": (64, 192, 176), "pl": (144, 80, 208),
    "ar": (128, 192, 32), "wn": (224, 224, 224), "aa": (64, 144, 240), "ne": (48, 48, 64), "sc": (160, 160, 176), "uw": (128, 96, 64),
}


# An Arena game's file (a list of turn storyboards), by game number: where the recap service puts it.
ARENA_REPLAY = os.environ.get("ARENA_REPLAY", "https://storage.googleapis.com/comtower-shorts/shorts/arena/{n}-game.json")


def fetch_arena(n):
    """An Arena game's file (bytes, maybe gzipped), or None."""
    req = urllib.request.Request(ARENA_REPLAY.format(n=int(n)), headers={"Accept-Encoding": "gzip"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.read(20_000_000)
    except Exception:
        return None


def letters(tmap):
    """Terrain id (str) -> the preview's tile letter, from libaw's terrain map."""
    out = {}
    for tid, d in tmap.items():
        base, kind, name = d.get("base"), d.get("kind"), str(d.get("name", "")).lower()
        if d.get("building"):
            c = "b"
        elif base == "mountain":
            c = "m"
        elif base == "wood":
            c = "f"
        elif kind == "river":
            c = "w"
        elif kind == "road" or str(base).startswith("bridge"):
            c = "r"
        elif base == "sea" or name.startswith("sea"):
            c = "s"
        elif base == "shoal":
            c = "h"
        elif base == "reef":
            c = "e"
        elif kind == "pipe" or base == "seam":
            c = "i"
        elif base == "plain":
            c = "p"
        else:
            c = "x"
        out[str(tid)] = c
    return out


def first_turn(raw):
    """The first turn of a game storyboard (bytes, gzipped or not), parsing only that turn."""
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    text = raw.decode("utf-8")
    if text.lstrip().startswith("["):   # an Arena game file: the turns themselves
        turn, _ = json.JSONDecoder().raw_decode(text, text.index("[") + 1)
        return turn
    at = text.find('"turns":[')
    if at < 0:
        doc = json.loads(text)
        return (doc.get("turns") or [doc])[0]
    turn, _ = json.JSONDecoder().raw_decode(text, at + len('"turns":['))
    return turn


def preview_of(turn, tmap_letters):
    """{w, h, t, b, u} (web/previews.js) from a turn storyboard's start."""
    s, countries = turn["start"], turn.get("countries") or {}
    w, h = int(s["width"]), int(s["height"])
    t = [tmap_letters.get(str(v), "x") for v in s["terrain"]][: w * h]
    b = []
    for x, y, bd in s.get("buildings") or []:
        i = y * w + x
        if 0 <= i < len(t):
            t[i] = "b"
            if bd.get("owner") is not None and countries.get(str(bd["owner"])):
                b.append([i, countries[str(bd["owner"])]])
    u = [[u["y"] * w + u["x"], countries.get(str(u["owner"]))] for u in (s.get("units") or {}).values() if u.get("carried_by") is None]
    return {"w": w, "h": h, "t": "".join(t), "b": b, "u": u}


def png(p):
    """The preview as an RGB PNG, one pixel a tile."""
    w, h = p["w"], p["h"]
    px = [TERRAIN.get(c, TERRAIN["x"]) for c in p["t"]]
    for i, c in p["b"]:
        px[i] = ARMY.get(c, TERRAIN["b"])
    for i, c in p["u"]:
        px[i] = tuple(int(v * 0.55) for v in ARMY.get(c, (40, 40, 40)))
    raw = b"".join(b"\x00" + bytes(v for c in px[y * w:(y + 1) * w] for v in c) for y in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


class Previews:
    """Recap id -> its map preview PNG: from the store, else made from the kept replay and stored."""

    def __init__(self, store, replays, libaw_web, fetch=fetch_arena):
        self.store, self.replays, self.fetch = store, replays, fetch
        self.letters = None
        self.libaw_web = Path(libaw_web)
        self.mem = {}

    def get(self, rid):
        """PNG bytes, or None (no replay). Blocking."""
        m = re.fullmatch(r"(battleground|arena)-(\d{1,12})", rid or "")
        if not m:
            return None
        if rid in self.mem:
            return self.mem[rid]
        name = f"previews/{rid}.png"
        data = None
        try:
            data = self.store.read_bytes(name)
        except Exception:
            data = None
        if not data:
            if m[1] == "arena":
                raw = self.fetch(m[2]) or self.store.read_bytes(f"replays/{rid}.json.gz")   # the relay's own, with no Short
            else:
                raw = self.replays.cache.get(rid) or self.store.read_bytes(f"replays/{rid}.json.gz")   # not cached: replays are big
            if not raw:
                return None
            if self.letters is None:
                self.letters = letters(json.loads((self.libaw_web / "web/assets/terrain-map.json").read_text()))
            try:
                data = png(preview_of(first_turn(raw), self.letters))
            except Exception as e:
                print("previews:", rid, "unreadable:", e, flush=True)
                return None
            try:
                self.store.write_bytes(name, data)
            except Exception as e:
                print("previews:", rid, "not stored:", e, flush=True)
        if len(self.mem) > 400:
            self.mem.pop(next(iter(self.mem)))
        self.mem[rid] = data
        return data
