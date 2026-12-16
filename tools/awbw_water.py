#!/usr/bin/env python3
"""Build web/awbw-water.json: where every AWBW tile sits on its terrain sprite sheet
(terrain/terrain_spritesheet.png), per weather (clear, rain, snow), read from AWBW's
terrain/tilesets.js as text (never run): the joined seas and custom shoals, and every tile's rain
and snow version. Also "mouths": the river mouths (waterfalls), which are only on AWBW's animated
atlas (terrain/atlas/tilesets_ani.js): each one's first frame, and its frames for animating. libaw's viewer draws those as
clipped regions of the sheets, loaded straight from AWBW. Four requests to AWBW; rerun only if
AWBW changes its sheets. The deploy
scripts run it when the file is missing. The file is AWBW's data, so it is never committed.

  python3 -I tools/awbw_water.py
"""
import json, re, struct, urllib.request
from pathlib import Path

UA = {"User-Agent": "battle-lab/0.1 (AWBW Battleground viewer)"}
SITE = "https://awbw.amarriner.com/terrain/"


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
    out = {"sheet": SITE + "terrain_spritesheet.png", "width": width, "height": height, "tiles": {}}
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
        for weather in ("clear", "rain", "snow"):
            a = t.index(f"{weather}:{{"); blk = t[a:t.index("}}", a) + 1]
            tiles[weather], frames[weather] = {}, {}
            for tid, name in MOUTHS.items():
                m = re.search(r"\b%d:\{i:(\d+),n:(\d+),d:\d+,s:(\d+)\}" % tid, blk)
                if m:
                    i, n, size = int(m.group(1)), int(m.group(2)), int(m.group(3))
                    x, y, _ = rects[i]
                    tiles[weather][name] = [x, y, size >> 8, size & 255]
                    # The animation: each frame's place and the time (ms into the loop) it ends.
                    frames[weather][name] = [list(r) for r in rects[i:i + n]]
        return {"sheet": SITE + atlas.removeprefix("terrain/"), "width": width, "height": height,
                "tiles": tiles, "frames": frames}
    except (OSError, ValueError, AttributeError, AssertionError) as e:
        print("no river mouths:", e)
        return None


if __name__ == "__main__":
    main()
