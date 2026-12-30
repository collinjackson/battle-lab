#!/usr/bin/env python3
"""The win-chance leaderboard's nightly scoring (a Cloud Run job; deploy/predict/job.sh).

1. Restores its state from STATE (gs://...): every game's meta.json seen so far (metas.jsonl), the
   (module, game) score cache, the games skipped for good, and the exhibition predictions.
2. Lays out new finished games: human AWBW games from REPLAYS (replay zips; maps from MAPS) with ids
   from MIN_ID up, and Arena games from ARENA_TURNS (tools/predict_games.py).
3. Fetches the uploaded models from the relay (bearer EXHIBITION_TOKEN) beside this repo's
   models/models.json, and works out the exhibition entrants (tools/predict_exhibition.py) on new games.
4. Scores (`arena predict score`), fetches the turns of any game a model still needs (a new model's
   older games), scores again, and posts the results to the relay (POST /predict/work/results).
5. Saves its state. Turn files never leave the job; only scores, ids, dates and results are kept.

Environment: REPLAYS, MAPS, ARENA_TURNS, STATE (gs:// prefixes), RELAY, EXHIBITION_TOKEN, MIN_ID
(default 1765000), MAX_HUMAN and MAX_ARENA (the most new games read in a run, 3000 and 400; a backlog
waits for the next nights), ARENA (libaw-arena's `arena`, libaw's tools and data; default /opt/libaw-arena),
DRY_RUN=1 (don't post or save), BACKTEST=1 (also score the registry's models on games now in the
public dataset, once). Standard library plus the gcloud CLI.
"""
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ENV = os.environ
ARENA = Path(ENV.get("ARENA", "/opt/libaw-arena"))
APP = Path(__file__).resolve().parent
WORK = Path(ENV.get("WORK", "/tmp/predict"))
MIN_ID = int(ENV.get("MIN_ID", "1765000"))
DRY = ENV.get("DRY_RUN") == "1"
MAX_HUMAN = int(ENV.get("MAX_HUMAN", "3000"))
MAX_ARENA = int(ENV.get("MAX_ARENA", "400"))


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def sh(*args, check=True, **kw):
    return subprocess.run([str(a) for a in args], check=check, text=True, **kw)


def gls(prefix):
    r = sh("gcloud", "storage", "ls", prefix, capture_output=True, check=False)
    return [l.strip() for l in r.stdout.splitlines() if l.strip()]


def gcp_many(urls, dest):
    if not urls:
        return
    dest.mkdir(parents=True, exist_ok=True)
    sh("gcloud", "storage", "cp", "--read-paths-from-stdin", str(dest) + "/", input="\n".join(urls) + "\n", capture_output=True, check=False)


def relay(path, data=None, ctype="application/json"):
    req = urllib.request.Request(ENV["RELAY"].rstrip("/") + path, data=data,
                                 headers={"Authorization": "Bearer " + ENV["EXHIBITION_TOKEN"], **({"Content-Type": ctype} if data else {})})
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.read()


def main():
    shutil.rmtree(WORK, ignore_errors=True)
    games, st, zips, arena_dir, maps = WORK / "games", WORK / "state", WORK / "zips", WORK / "arena", WORK / "maps"
    for d in (games, st, zips, arena_dir, maps):
        d.mkdir(parents=True)
    state = ENV["STATE"].rstrip("/")
    sh("gcloud", "storage", "cp", f"{state}/*", str(st) + "/", check=False, capture_output=True)
    if not (st / "exhibition.json").exists():
        (st / "exhibition.json").write_text('{"predictions": []}')

    # 1. the games seen so far, as meta.json-only folders
    known = set()
    if (st / "metas.jsonl").exists():
        for line in (st / "metas.jsonl").read_text().splitlines():
            m = json.loads(line)
            key = f"{m['source']}-{m['id']}"
            (games / key).mkdir()
            (games / key / "meta.json").write_text(json.dumps(m))
            known.add(key)
    if (st / "skipped.txt").exists():
        shutil.copy(st / "skipped.txt", games / ".skipped")
    skipped = set((games / ".skipped").read_text().split()) if (games / ".skipped").exists() else set()
    log(f"state: {len(known)} games, {len(skipped)} skipped")

    # The public dataset's snapshot: the later of models/scoring.json's and the newest end date in
    # the dataset's own index (it grows as the dataset is updated). A human game
    # that ended by then can never be scored, so it's skipped for good, not laid out.
    config = json.loads((APP / "models/scoring.json").read_text())
    snap = config.get("public_dataset_snapshot") or ""
    try:
        import csv, gzip, io
        with urllib.request.urlopen(config["public_dataset_index"], timeout=60) as r:
            rows = csv.DictReader(io.TextIOWrapper(gzip.GzipFile(fileobj=io.BytesIO(r.read())), "utf-8"))
            newest = max((x.get("end_date") or "" for x in rows), default="")
        log(f"public dataset: newest game ended {newest}")
        snap = max(snap, newest[:10])
    except Exception as e:
        log("public dataset index unreadable, using models/scoring.json's snapshot:", e)
    config["public_dataset_snapshot"] = snap or None
    (WORK / "scoring.json").write_text(json.dumps(config))

    after = [] if ENV.get("BACKTEST") == "1" or not snap else ["--after", snap]

    # 2a. new human games
    ids = sorted(int(Path(u).stem) for u in gls(ENV["REPLAYS"].rstrip("/") + "/") if u.endswith(".zip") and Path(u).stem.isdigit())
    new = [i for i in ids if i >= MIN_ID and f"awbw-{i}" not in known and f"awbw-{i}" not in skipped]
    log(f"replays: {len(ids)} in the bucket, {len(new)} new from {MIN_ID}, reading {min(len(new), MAX_HUMAN)}")
    new = new[::-1][:MAX_HUMAN]   # the newest first: the likeliest to have ended after the snapshot
    gcp_many([f"{ENV['REPLAYS'].rstrip('/')}/{i}.zip" for i in new], zips)
    sh("gcloud", "storage", "rsync", ENV["MAPS"].rstrip("/") + "/", str(maps) + "/", capture_output=True, check=False)
    tools = ARENA / "libaw-tools"
    sh(sys.executable, "-I", APP / "predict_games.py", "awbw", "--zips", zips, "--maps", maps, "--libaw-tools", tools, "--out", games, *after)

    # 2b. new Arena games (a game still being played has no result yet: it's read again next time)
    arena_ids = [Path(u.rstrip("/")).name for u in gls(ENV["ARENA_TURNS"].rstrip("/") + "/")]
    fresh = [g for g in arena_ids if g.isdigit() and f"arena-{g}" not in known and f"arena-{g}" not in skipped]
    log(f"arena: {len(arena_ids)} games kept, {len(fresh)} new, reading {min(len(fresh), MAX_ARENA)}")
    fresh = sorted(fresh, key=int)[:MAX_ARENA]
    for k in range(0, len(fresh), 40):   # in chunks: the raw turns are big, and /tmp is memory
        sh("gcloud", "storage", "cp", "-r", *[f"{ENV['ARENA_TURNS'].rstrip('/')}/{g}" for g in fresh[k:k + 40]], str(arena_dir) + "/", capture_output=True, check=False)
        sh(sys.executable, "-I", APP / "predict_games.py", "arena", "--turns", arena_dir, "--out", games)
        shutil.rmtree(arena_dir)
        arena_dir.mkdir()

    # 3. the entrants: the registry's, the uploads', and the exhibition's
    uploads = json.loads(relay("/predict/work/uploads.json"))
    (WORK / "uploads").mkdir()
    for e in uploads:
        p = WORK / "uploads" / f"{e['sha256']}.wasm"
        p.write_bytes(relay(f"/predict/work/wasm/{e['sha256']}.wasm"))
        e["wasm"] = str(p)
    (WORK / "uploads.json").write_text(json.dumps(uploads))
    arena_bin = ARENA / "arena"
    with_turns = [d for d in games.iterdir() if d.is_dir() and any(n.name != "meta.json" for n in d.iterdir())]
    batch = WORK / "batch"
    batch.mkdir()
    for d in with_turns:
        (batch / d.name).symlink_to(d)
    ex = [sys.executable, "-I", APP / "predict_exhibition.py", "--boards", "-", "--prior", st / "exhibition.json",
          "--libaw-data", ARENA / "libaw-data", "--out", WORK / "exhibition.json"]
    if (st / "desk.jsonl").exists():
        ex += ["--desk", st / "desk.jsonl"]
    dump = subprocess.Popen([str(arena_bin), "predict", "dump", str(batch), "--out", "/dev/stdout"], stdout=subprocess.PIPE)
    subprocess.run([str(a) for a in ex], stdin=dump.stdout, check=True)
    dump.wait()

    # 4. score; fetch the turns of games a model still needs; score again
    def score():
        sh(arena_bin, "predict", "score", "--registry", APP / "models/models.json", "--registry", WORK / "uploads.json",
           "--config", WORK / "scoring.json", "--games", games, "--extra", WORK / "exhibition.json",
           "--cache", st / "cache.jsonl", "--need", WORK / "need.txt", "--out", WORK / "results.json")
        return (WORK / "need.txt").read_text().split()
    need = score()
    if need:
        log(f"{len(need)} games need their turns again")
        z = WORK / "zips2"
        aw = [g for g in need if (games / f"awbw-{g}").exists()]
        gcp_many([f"{ENV['REPLAYS'].rstrip('/')}/{g}.zip" for g in aw], z)
        for g in aw:
            shutil.rmtree(games / f"awbw-{g}")
        if aw:
            sh(sys.executable, "-I", APP / "predict_games.py", "awbw", "--zips", z, "--maps", maps, "--libaw-tools", tools, "--out", games)
        ar = [g for g in need if (games / f"arena-{g}").exists()]
        a2 = WORK / "arena2"
        a2.mkdir()
        for k in range(0, len(ar), 40):
            sh("gcloud", "storage", "cp", "-r", *[f"{ENV['ARENA_TURNS'].rstrip('/')}/{g}" for g in ar[k:k + 40]], str(a2) + "/", capture_output=True, check=False)
        for g in ar:
            shutil.rmtree(games / f"arena-{g}")
        if ar:
            sh(sys.executable, "-I", APP / "predict_games.py", "arena", "--turns", a2, "--out", games)
        need = score()
        if need:
            log(f"still missing turns for {len(need)} games")

    # The pre-launch backtest (BACKTEST=1, once): the registry's models on human games that are now in
    # the public dataset (so they can't count on the leaderboard) but ended after the models' entry.
    if ENV.get("BACKTEST") == "1":
        bc = dict(config, public_dataset_snapshot=None)
        (WORK / "backtest-scoring.json").write_text(json.dumps(bc))
        sh(arena_bin, "predict", "score", "--registry", APP / "models/models.json", "--config", WORK / "backtest-scoring.json",
           "--games", games, "--extra", WORK / "exhibition.json", "--cache", st / "cache.jsonl", "--out", WORK / "backtest.json")
        bt = json.loads((WORK / "backtest.json").read_text())
        for e in bt["entrants"]:
            e.pop("games_list", None)
        bt["note"] = (f"Pre-launch backtest, run {bt['generated'][:10]}: human AWBW games that ended after the models' entry "
                      f"but on or before the public dataset's snapshot ({snap}), so they don't count on the leaderboard.")
        bt["games"] = [g for g in bt["games"] if g["source"] == "awbw"]
        (st / "backtest.json").write_text(json.dumps(bt))
        log("backtest:", ", ".join(f"{e['name']} {(e.get('by_source') or {}).get('awbw', {}).get('games')} games" for e in bt["entrants"]))

    # 5. post the results and save the state (metas, not turns)
    res = json.loads((WORK / "results.json").read_text())
    for e in res["entrants"]:
        e.pop("games_list", None)
    if (st / "backtest.json").exists():   # the pre-launch backtest, kept as it was run (not a leaderboard)
        res["backtest"] = json.loads((st / "backtest.json").read_text())
    log("results:", ", ".join(f"{e['name']} {e['games']} games {e['log_loss']}" for e in res["entrants"]))
    metas = [json.loads((d / "meta.json").read_text()) for d in sorted(games.iterdir()) if (d / "meta.json").exists()]
    (st / "metas.jsonl").write_text("".join(json.dumps(m) + "\n" for m in metas))
    if (games / ".skipped").exists():
        shutil.copy(games / ".skipped", st / "skipped.txt")
    shutil.copy(WORK / "exhibition.json", st / "exhibition.json")
    if DRY:
        log("dry run: not posted or saved;", WORK / "results.json")
        return
    log(relay("/predict/work/results", json.dumps(res).encode()).decode())
    for f in ("metas.jsonl", "skipped.txt", "exhibition.json", "cache.jsonl", "backtest.json"):
        if (st / f).exists():
            sh("gcloud", "storage", "cp", st / f, f"{state}/{f}", capture_output=True)
    log("saved")


if __name__ == "__main__":
    main()
