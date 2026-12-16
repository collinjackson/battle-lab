#!/usr/bin/env python3
"""Build web/awbw-water.json: where every AWBW tile sits on its terrain sprite sheet
(terrain/terrain_spritesheet.png), per weather (clear, rain, snow), read from AWBW's
terrain/tilesets.js as text (never run): the joined seas and custom shoals, and every tile's rain
and snow version. Also "mouths": AWBW's animated water from its atlas (terrain/atlas/tilesets_ani.js):
the river mouths (waterfalls, only there), and the animated seas, shoals, reefs and rivers, each
one's first frame and its frames. libaw's viewer draws those as
clipped regions of the sheets, loaded straight from AWBW. Four requests to AWBW; rerun only if
AWBW changes its sheets. The deploy
scripts run it when the file is missing. The file is AWBW's data, so it is never committed.

  python3 -I tools/awbw_water.py
"""
import json, re, struct, urllib.request
from pathlib import Path

UA = {"User-Agent": "battle-lab/0.1 (AWBW Battleground viewer)"}
SITE = "https://awbw.amarriner.com/terrain/"
VERSION = 3   # 3: every animated water tile on AWBW's atlas, with frames


def get(path, rng=None):
    h = dict(UA, **({"Range": rng} if rng else {}))
    with urllib.request.urlopen(urllib.request.Request(SITE + path, headers=h), timeout=30) as r:
        return r.read()


def main():
    js = get("tilesets.js").decode()
    head = get("terrain_spritesheet.png", "bytes=0-23")
    assert head[:8] == b"\x89PNG\r\n\x1a\n"
    width, height = struct.unpack(">II", head[16:24])
    s = js[js.index('"terrain/aw2/":{'):]
    # version: what the deploys check for (web.sh, relay.sh); bump it when the table's contents change.
    out = {"version": VERSION, "sheet": SITE + "terrain_spritesheet.png", "width": width, "height": height, "tiles": {}}
    for weather in ("clear", "rain", "snow"):
        a = s.index(f"{weather}:{{"); b = s.index("}},", a) + 1   # keep the last entry's closing brace
        out["tiles"][weather] = {n: [int(x), int(y), int(w), int(h)] for n, x, y, w, h in
                                 re.findall(r"([a-z0-9]+):\{x:(\d+),y:(\d+),w:(\d+),h:(\d+)\}", s[a:b])}
    out["mouths"] = mouths()
    f = Path(__file__).resolve().parent.parent / "web/awbw-water.json"
    f.write_text(json.dumps(out, separators=(",", ":")))
    print(f, width, height, {w: len(t) for w, t in out["tiles"].items()})


# AWBW's river-mouth tile ids on its animated atlas, by the way the water runs (libaw art.js names them).
MOUTHS = {315: "seariver-n", 316: "seariver-e", 317: "seariver-s", 318: "seariver-w"}
# The other animated water on the atlas, by libaw's names for it (art.js): rivers, classic shoals and
# reefs by their AWBW image names; joined seas "sea<mask>" at 224 + mask, custom shoals "shoal<n>" at 395 + n.
RIVERS = ["hriver", "vriver", "criver", "esriver", "swriver", "wnriver", "neriver", "eswriver", "swnriver", "wneriver", "nesriver"]
NAMED = {**{4 + k: n for k, n in enumerate(RIVERS)}, 29: "hshoal", 30: "hshoaln", 31: "vshoal", 32: "vshoale", 33: "reef"}


def water_name(tid):
    if tid in MOUTHS:
        return MOUTHS[tid]
    if tid in NAMED:
        return NAMED[tid]
    if 224 <= tid < 395:
        return f"sea{tid - 224}"
    if 395 <= tid <= 475:
        return f"shoal{tid - 395}"
    return None


def mouths():
    """The river mouths' first frames on AWBW's animated aw2 atlas, per weather, or None."""
    try:
        js = get("atlas/tilesets_ani.js").decode()
        rects = [(int(x), int(y), int(d)) for x, y, d in re.findall(r"\{x:(\d+),y:(\d+),d:(\d+),a:\d+\}", js[:js.index("];")])]
        atlas = re.search(r'atlasSources=\["(terrain/atlas/atlas_aw2\.png[^"]*)"', js).group(1)
        head = get(atlas.removeprefix("terrain/"), "bytes=0-23")
        assert head[:8] == b"\x89PNG\r\n\x1a\n"
        width, height = struct.unpack(">II", head[16:24])
        t = js[js.index('"aw2":{atlas:0,tileMeta:{'):]
        tiles, frames = {}, {}
        starts = {w: t.index(f"{w}:{{") for w in ("clear", "rain", "snow")}
        ends = {"clear": starts["rain"], "rain": starts["snow"], "snow": t.index("}}", starts["snow"]) + 1}
        for weather in ("clear", "rain", "snow"):
            blk = t[starts[weather]:ends[weather]]   # one weather's entries (the next weather starts after)
            tiles[weather], frames[weather] = {}, {}
            for tid, i, n, size in re.findall(r"\b(\d+):\{i:(\d+),n:(\d+),d:\d+,s:(\d+)\}", blk):
                name = water_name(int(tid))
                if not name:
                    continue
                i, n, size = int(i), int(n), int(size)
                x, y, _ = rects[i]
                tiles[weather][name] = [x, y, size >> 8, size & 255]
                # The animation: each frame's place and the time (ms into the loop) it ends.
                if n > 1:
                    frames[weather][name] = [list(r) for r in rects[i:i + n]]
        return {"sheet": SITE + atlas.removeprefix("terrain/"), "width": width, "height": height,
                "tiles": tiles, "frames": frames}
    except (OSError, ValueError, AttributeError, AssertionError) as e:
        print("no river mouths:", e)
        return None


if __name__ == "__main__":
    main()
