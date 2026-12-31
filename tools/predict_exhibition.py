#!/usr/bin/env python3
"""Exhibition entrants for the win-chance leaderboard (/predict): models that aren't sandboxed, scored
beside the sandboxed ones but never ranked (libaw-arena's `arena predict score --extra`).

  house         The Arena Market's market maker (server/house.py) on every turn. It was fit on Arena
                games up to its fit date, so it counts only for games after that (HOUSE_SUBMITTED).
  house-2       The same from 2026-12-31, when it stopped reading a lead into the first days' boards. The
                rows of `house` stay as they were scored; new games go to house-2 only.
  desk: SEAT    The model desk's own odds (desk/model_desk.py's log): one answer a game, given before
                the seat has seen a price and before the result. A bet without them isn't counted:
                the desk bets on whatever looks underpriced, so its bets don't say who it thinks wins.
  desk-2: SEAT  The same from 2026-12-31 (the log's "brief": 2): the seats no longer read the win model
                before a game, and Gemini's seat is Helium, not Hydrogen.

    python3 tools/predict_exhibition.py --boards BOARDS.jsonl [--desk desk.jsonl] [--prior OLD.json] --out EXHIBITION.json

BOARDS.jsonl is `arena predict dump GAMES --out BOARDS.jsonl` ("-": read it from stdin). --prior keeps the predictions of games
not in this batch (the nightly job adds only new games). Standard library only.
"""
import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "server"))
import house  # noqa: E402

HOUSE_SUBMITTED = "2026-12-14T00:00:00Z"   # COEF_NOTE: fit 2026-12-13 on the Arena's games until then
HOUSE2_SUBMITTED = "2026-12-31T22:00:00Z"  # early() (server/house.py)
DESK_SUBMITTED = "2026-12-23T00:00:00Z"    # the first games the desk gave its own odds on
DESK2_SUBMITTED = "2026-12-31T21:00:00Z"   # the desk's "brief": 2


def tables(libaw_data):
    d = Path(libaw_data)
    return json.loads((d / "units.json").read_text()), json.loads((d / "terrain.json").read_text())


def house_probs(board, units, terrain):
    sb = {"day": board.get("day"), "player": board.get("player"), "start": board.get("state") or {}}
    return house.win_probs(sb, units, terrain)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--boards", required=True)
    ap.add_argument("--desk")
    ap.add_argument("--prior")
    ap.add_argument("--libaw-data", default=str(ROOT / "vendor/libaw/data"))
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    units, terrain = tables(a.libaw_data)

    prior = json.loads(Path(a.prior).read_text()) if a.prior and Path(a.prior).exists() else {"predictions": []}
    preds = {(p["entrant"], str(p["game"]), p["turn"]): p for p in prior.get("predictions", [])
             if p.get("stated") or not p["entrant"].startswith("desk")}   # older desk rows were read from bets

    # Per game: the first board's names and sides (for reading the desk's picks).
    first = {}
    with (sys.stdin if a.boards == "-" else open(a.boards)) as f:
        for line in f:
            r = json.loads(line)
            g, b = str(r["game"]), r["board"]
            first.setdefault(g, b)
            p = house_probs(b, units, terrain)
            if p:
                preds[("house-2", g, r["turn"])] = {"entrant": "house-2", "game": g, "turn": r["turn"], "probs": p}

    seats = set(p["entrant"] for p in preds.values() if p["entrant"].startswith("desk"))
    if a.desk and Path(a.desk).exists():
        for line in open(a.desk):
            try:
                rec = json.loads(line)
            except ValueError:
                continue
            if rec.get("venue", "arena") != "arena":
                continue
            m = re.match(r"Arena game #(\d+):", rec.get("game", ""))
            if not m or m.group(1) not in first:
                continue
            b = first[m.group(1)]
            names = b.get("names") or {}
            picked = {n.strip() for n in rec.get("side", "").split("+")}
            sides = b.get("sides") or []
            hit = [s["key"] for s in sides if {names.get(str(pid)) for pid in s["players"]} == picked]
            if len(hit) != 1:
                continue
            est = rec.get("estimate") if isinstance(rec.get("estimate"), dict) else {}
            if rec.get("side") not in est:
                continue
            q = min(1.0, max(0.0, float(est[rec["side"]])))
            others = [s["key"] for s in sides if s["key"] != hit[0]]
            probs = {hit[0]: q, **{k: (1 - q) / len(others) for k in others}}
            name = f"{'desk-2' if rec.get('brief') == 2 else 'desk'}: {rec.get('seat')}"
            seats.add(name)
            preds[(name, m.group(1), 1)] = {"entrant": name, "game": m.group(1), "turn": 1, "probs": probs, "stated": True}

    entrants = [{"name": n, "author": "Battle Lab", "kind": "exhibition", "submitted": at,
                 "note": "the Arena Market's market maker (server/house.py): assets, properties, units, day" + more,
                 "source": "https://github.com/collinjackson/battle-lab/blob/main/server/house.py"}
                for n, at, more in (("house", HOUSE_SUBMITTED, "; to 2026-12-31"), ("house-2", HOUSE2_SUBMITTED, ""))]
    for s in sorted(seats):
        entrants.append({"name": s, "author": "Battle Lab", "kind": "exhibition", 
                         "submitted": DESK2_SUBMITTED if s.startswith("desk-2") else DESK_SUBMITTED,
                         "note": "a language model's own odds, given once a game before it sees a price" + ("" if s.startswith("desk-2") else "; to 2026-12-31"),
                         "source": "https://github.com/collinjackson/battle-lab/blob/main/desk/model_desk.py"})
    Path(a.out).write_text(json.dumps({"entrants": entrants, "predictions": list(preds.values())}))
    print(f"exhibition: {len(entrants)} entrants, {len(preds)} predictions")


if __name__ == "__main__":
    main()
