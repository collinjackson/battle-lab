#!/usr/bin/env python3
"""Generate a day's batch of Arena maps with awbw-map-generator (MIT, github.com/npiriou/awbw-map-generator).

Writes raw AWBW map JSON to OUT/YYYY-MM-DD/gen20-seedN.json (team maps: gen24-4p-seedN.json,
gen28-6p-seedN.json) plus manifest.json:
[{file, seed, settings, checks_passed}]. Only maps that pass the generator's own structural checks
are kept; a match certifies structure, not balance, so the Arena runner validates each through
libaw before it plays one.

  MAPGEN_DIR   the generator's clone with its .venv (default ~/repos/awbw-map-generator)
  MAPGEN_OUT   where batches go (default ~/repos/awbw/mapgen-out)
  OPENROUTER_API_KEY   if set, a model (MAPGEN_NAMER, default Claude Haiku 5.5) names each map from
               its terrain; otherwise it's "Generated map (seed N)"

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
import urllib.request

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


# ---------- naming: a model reads the terrain and suggests a short map name ----------

def terrain_class(t):
    if t == 1: return "."          # plain
    if t == 2: return "^"          # mountain
    if t == 3: return "t"          # wood
    if 4 <= t <= 14: return "~"    # river
    if 15 <= t <= 27: return "="   # road, bridge
    if t == 28: return "w"         # sea
    if 29 <= t <= 32: return ","   # shoal
    if t == 33: return "r"         # reef
    if 101 <= t <= 110 or t in (113, 114): return "#"   # pipe, seam
    return "P"                     # a property (city, base, airport, port, HQ, tower, lab...)


def describe(m):
    rows = m["Terrain Map"]
    grid = "\n".join("".join(terrain_class(t) for t in row) for row in rows)
    return (f"{m['Size X']}x{m['Size Y']}, {m['Player Count']} players. Legend: . plain, ^ mountain, t wood, "
            f"~ river, = road or bridge, w sea, , shoal, r reef, # pipe, P property.\n{grid}")


def name_map(m, taken):
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        return None
    body = {"model": os.environ.get("MAPGEN_NAMER", "anthropic/claude-haiku-5.5"), "max_tokens": 600, "reasoning": {"effort": "low"},
            "messages": [{"role": "system", "content":
                          "You name maps for an Advance Wars-style strategy game. Reply with only the name: "
                          "two or three words, title case, evocative of the terrain shown (coasts, ridges, "
                          "rivers, forests, islands, roads). No quotes, no punctuation, no numbers, and not a "
                          "name from Nintendo's Advance Wars games."},
                         {"role": "user", "content": describe(m) + (f"\nAlready used: {', '.join(sorted(taken))}" if taken else "")}]}
    req = urllib.request.Request("https://openrouter.ai/api/v1/chat/completions", data=json.dumps(body).encode(),
                                 headers={"Authorization": "Bearer " + key, "Content-Type": "application/json",
                                          "X-Title": "Battle Lab map names"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            name = json.loads(r.read())["choices"][0]["message"]["content"].strip()
    except Exception as e:
        print(f"naming failed: {e}", file=sys.stderr)
        return None
    name = " ".join(w for w in name.replace('"', "").split() if w.isalpha())[:40]
    return name if 1 <= len(name.split()) <= 4 and name not in taken else None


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
            taken = {x.get("name") for x in manifest if x.get("name")}
            nice = name_map(m, taken)
            m["Name"] = nice or f"Generated map (seed {seed})"
            name = f"gen{SIZES[a.players]}-{a.players}p-seed{seed}.json" if a.players > 2 else f"gen20-seed{seed}.json"
            (day / name).write_text(json.dumps(m))
            rec = {"file": name, "seed": seed, "settings": SETTINGS, "checks_passed": True,
                   "name": m["Name"], "named_by": os.environ.get("MAPGEN_NAMER", "anthropic/claude-haiku-5.5") if nice else None,
                   "generator": "awbw-map-generator ppo-48000 (MIT) by npiriou", "credit": "Generated by npiriou's awbw-map-generator"}
            manifest.append(rec)
            mine.append(rec)
            manifest_path.write_text(json.dumps(manifest, indent=1))
            print(f"seed {seed}: kept {name}")
    print(f"{day}: {sum(m['checks_passed'] for m in manifest)} maps")


def rename(day):
    """Name the maps of an existing batch that still have the seed name."""
    mp = OUT / day / "manifest.json"
    manifest = json.loads(mp.read_text())
    for rec in manifest:
        if rec.get("name") and not rec["name"].startswith("Generated map"):
            continue
        f = OUT / day / rec["file"]
        m = json.loads(f.read_text())
        nice = name_map(m, {x.get("name") for x in manifest if x.get("name")})
        if nice:
            m["Name"] = rec["name"] = nice
            rec["named_by"] = os.environ.get("MAPGEN_NAMER", "anthropic/claude-haiku-5.5")
            rec["generator"] = "awbw-map-generator ppo-48000 (MIT) by npiriou"
            rec["credit"] = "Generated by npiriou's awbw-map-generator"
            f.write_text(json.dumps(m))
            print(f"{rec['file']}: {nice}")
    mp.write_text(json.dumps(manifest, indent=1))


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--rename":
        rename(sys.argv[2])
    else:
        main()
