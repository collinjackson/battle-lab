#!/usr/bin/env python3
"""Whether a playtest somebody asked for is being played or waits to be: a relay deploy starts the games the relay plays
itself again from day 1, so deploy/relay.sh asks this first. The Arena's own sets, idle ones and the ladder's don't count.

    python3 -I tools/playtests_running.py gs://BUCKET/battle-lab      (a local store's folder works too)

Prints counts only, never whose or which. Exit 0: none. 3: some. 4: couldn't read every record, so it can't say none.
"""
import json, subprocess, sys, tempfile, time
from pathlib import Path

TRIES = 4


def gcloud(*a):
    r = subprocess.run(["gcloud", "storage", *a], capture_output=True, text=True)
    return r.returncode == 0, r.stdout


def records(store, run=gcloud):
    """Every playtest record, or None when one couldn't be read. A record replaced while it is being copied fails the
    copy, so every name listed must be there, whole, and the copy must have ended well."""
    if not store.startswith("gs://"):
        try:
            return [json.loads(p.read_text()) for p in sorted((Path(store) / "playtest/p").iterdir()) if p.suffix == ".json"]
        except (OSError, ValueError):
            return None
    where = store.rstrip("/") + "/playtest/p/*.json"
    ok, out = run("ls", where)
    names = {x.rsplit("/", 1)[-1] for x in out.split()}
    if not ok or not names:
        return None     # there are always finished ones: none at all is a failed listing
    with tempfile.TemporaryDirectory() as d:
        if not run("cp", where, d)[0]:
            return None
        try:
            got = {p.name: json.loads(p.read_text()) for p in Path(d).iterdir() if p.suffix == ".json"}
        except (OSError, ValueError):
            return None
    return list(got.values()) if names <= set(got) else None


def count(recs):
    """(requested sets not finished, their games being played, their games waiting), or None for a record that isn't one."""
    sets = playing = waiting = 0
    for r in recs:
        if not isinstance(r, dict) or not isinstance(r.get("slots"), list) or not isinstance(r.get("status"), str):
            return None
        if r["status"] not in ("queued", "running") or r.get("arena") or r.get("idle") or r.get("ladder"):
            continue
        st = [s.get("state") for s in r["slots"]]
        sets, playing, waiting = sets + 1, playing + st.count("claimed"), waiting + st.count("pending")
    return sets, playing, waiting


def main(argv, run=gcloud, sleep=time.sleep):
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 4
    for k in range(TRIES):
        recs = records(argv[0], run)
        n = count(recs) if recs is not None else None
        if n:
            break
        if k < TRIES - 1:
            sleep(3)
    else:
        print("couldn't read every playtest record")
        return 4
    print(f"{n[0]} requested playtest{'' if n[0] == 1 else 's'} not finished: {n[1]} games playing, {n[2]} waiting ({len(recs)} records read)")
    return 3 if n[0] else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
