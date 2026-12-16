#!/usr/bin/env python3
"""Generate a day's batch of Arena maps with awbw-map-generator (MIT, github.com/npiriou/awbw-map-generator).

Writes raw AWBW map JSON to OUT/YYYY-MM-DD/gen20-seedN.json (team maps: gen24-4p-seedN.json,
gen28-6p-seedN.json) plus manifest.json:
[{file, seed, settings, checks_passed}]. Only maps that pass the generator's own structural checks
are kept; a match certifies structure, not balance, so the Arena runner validates each through
libaw before it plays one.

  MAPGEN_DIR   the generator's clone with its .venv (default ~/repos/awbw-map-generator)
  MAPGEN_OUT   where batches go (default ~/repos/awbw/mapgen-out)

  python3 tools/mapgen_nightly.py [--count 5] [--players 2|4|6] [--date YYYY-MM-DD]
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import pathlib
import subprocess
import sys
import tempfile

GEN = pathlib.Path(os.environ.get("MAPGEN_DIR", pathlib.Path.home() / "repos/awbw-map-generator"))
OUT = pathlib.Path(os.environ.get("MAPGEN_OUT", pathlib.Path.home() / "repos/awbw/mapgen-out"))
UNITS = ["anti_air", "apc", "artillery", "battle_copter", "battleship", "black_boat", "black_bomb", "bomber",
         "carrier", "cruiser", "fighter", "infantry", "lander", "mech", "medium_tank", "mega_tank", "missiles",
         "neotank", "piperunner", "recon", "rockets", "stealth", "sub", "tank", "transport_copter"]
SIZES = {2: 20, 4: 24, 6: 28}   # players: square map side (team games: 2v2 and 3v3)


def settings(players):
    w = SIZES[players]
    return {"width": w, "height": w, "players": players, "tags": {"rotational symmetry": True},
            "predeployed_counts": {u: 0 for u in UNITS}}   # 0, not blank: blank lets it add units


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=5, help="maps to keep")
    ap.add_argument("--date", default=dt.date.today().isoformat())
    ap.add_argument("--max-tries", type=int, default=0, help="seeds to try (default 3x count)")
    ap.add_argument("--players", type=int, default=2, choices=sorted(SIZES), help="2, or 4 / 6 for team maps")
    a = ap.parse_args()
    day = OUT / a.date
    day.mkdir(parents=True, exist_ok=True)
    manifest_path = day / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else []
    SETTINGS = settings(a.players)
    mine = [m for m in manifest if m["settings"]["players"] == a.players]
    have = {m["seed"] for m in manifest}
    base = int(hashlib.sha256(f"{a.date}/{a.players}".encode()).hexdigest()[:6], 16) * 100   # distinct per day and size
    py = GEN / ".venv/bin/python"
    with tempfile.TemporaryDirectory() as tmp:
        sfile = pathlib.Path(tmp) / "settings.json"
        sfile.write_text(json.dumps(SETTINGS))
        tries = 0
        for seed in range(base, base + (a.max_tries or 3 * a.count)):
            if sum(m["checks_passed"] for m in mine) >= a.count:
                break
            if seed in have:
                continue
            tries += 1
            out = pathlib.Path(tmp) / f"{seed}.json"
            r = subprocess.run(["taskpolicy", "-b", str(py), "-I", str(GEN / "tools/map_model/sample.py"),
                                "--checkpoint", str(GEN / "models/ppo-48000.pt"), "--settings", str(sfile),
                                "--output", str(out), "--seed", str(seed)],
                               capture_output=True, text=True, cwd=GEN, timeout=900)
            if r.returncode != 0 or not out.exists():
                print(f"seed {seed}: generator failed: {r.stderr.strip()[-300:]}", file=sys.stderr)
                continue
            d = json.loads(out.read_text())
            ok = bool(d.get("success")) and d.get("report", {}).get("status") == "matched" \
                and not d["map"].get("Predeployed Units")
            if not ok:
                print(f"seed {seed}: {d.get('report', {}).get('status')}; skipped")
                continue
            m = d["map"]
            m["Name"] = f"Generated map (seed {seed})"
            name = f"gen{SIZES[a.players]}-{a.players}p-seed{seed}.json" if a.players > 2 else f"gen20-seed{seed}.json"
            (day / name).write_text(json.dumps(m))
            rec = {"file": name, "seed": seed, "settings": SETTINGS, "checks_passed": True,
                   "generator": "awbw-map-generator ppo-48000 (MIT)"}
            manifest.append(rec)
            mine.append(rec)
            manifest_path.write_text(json.dumps(manifest, indent=1))
            print(f"seed {seed}: kept {name}")
    print(f"{day}: {sum(m['checks_passed'] for m in manifest)} maps")


if __name__ == "__main__":
    main()
