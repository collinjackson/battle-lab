#!/usr/bin/env python3
"""Send the newest generated maps to the relay for idle playtests (server/idle_playtests.py).

Reads tools/mapgen_nightly.py's batches (MAPGEN_OUT/YYYY-MM-DD/manifest.json and its map files; default
~/repos/awbw/mapgen-out), newest first, takes the 2-player maps whose generator checks passed, and posts
them to POST /playtest/admin/idle/maps as {"key": "DATE-FILE", "name", "map_info", "seed"}. The relay
checks each with libaw (awbw-replay --map-check) and keeps those that pass under playtest/gen/; sending
a map again replaces its copy. The maps are generated (awbw-map-generator, MIT), never AWBW's.

  RELAY=https://... EXHIBITION_TOKEN=... python3 -I tools/idle_maps.py [--days 7] [--cap 30] [--dry-run]
"""
import argparse, json, os, pathlib, sys, urllib.request

OUT = pathlib.Path(os.environ.get("MAPGEN_OUT", pathlib.Path.home() / "repos/awbw/mapgen-out"))
RELAY = os.environ.get("RELAY", "https://battle-lab-yhdhzp5hlq-uc.a.run.app").rstrip("/")


def batches(root, days):
    return sorted((d for d in root.iterdir() if d.is_dir() and len(d.name) == 10 and (d / "manifest.json").exists()), reverse=True)[:days]


def maps(root, days, cap):
    out = []
    for b in batches(root, days):
        for e in json.loads((b / "manifest.json").read_text()):
            if len(out) >= cap:
                return out
            if e.get("checks_passed") is False or int((e.get("settings") or {}).get("players", 2)) != 2:
                continue
            try:
                m = json.loads((b / e["file"]).read_text())
            except (OSError, ValueError, KeyError):
                continue
            key = f"{b.name}-{pathlib.Path(e['file']).stem}"
            out.append({"key": key, "name": str(e.get("name") or m.get("Name") or key)[:80], "map_info": m,
                        **({"seed": e["seed"]} if isinstance(e.get("seed"), int) else {})})
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--cap", type=int, default=30)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    got = maps(OUT, a.days, a.cap)
    print(f"{len(got)} maps:", ", ".join(m["key"] for m in got))
    if a.dry_run or not got:
        return
    tok = os.environ.get("EXHIBITION_TOKEN", "").strip()
    if not tok:
        sys.exit("EXHIBITION_TOKEN is needed")
    req = urllib.request.Request(RELAY + "/playtest/admin/idle/maps", data=json.dumps({"maps": got}).encode(), method="POST",
                                 headers={"Authorization": "Bearer " + tok, "Content-Type": "application/json", "User-Agent": "battle-lab-tools"})
    with urllib.request.urlopen(req, timeout=120) as r:
        d = json.load(r)
    print("kept:", len(d.get("kept") or []), "refused:", d.get("refused"))


if __name__ == "__main__":
    main()
