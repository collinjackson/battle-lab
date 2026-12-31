#!/usr/bin/env python3
"""Per-player numbers for every turn of many games, for fit.py: what the SDK's `features` counts
(funds, unit value, units, properties, income properties), read straight from replay text, so tens of
thousands of games take minutes. No player names. Standard library, and libaw's tools/awbw_zip.py.

    curl -sL https://huggingface.co/datasets/battlelab/awbw-replays/resolve/main/shards/2026/awbw-replays-2026-11.tar.zst |
        zstd -dc --long=27 | python3 turns.py shard --libaw ../../../libaw --out 2026-11.jsonl.gz
    python3 turns.py arena TURNS_DIR --out arena.jsonl.gz      (TURNS/GAME/NNNN.json, the Arena's kept turns)

Human games: finished, without fog, with a recorded result. One JSON line a game: g (id), end, fpp (funds
per property), pl ([player, side, co] in turn order), win (player ids) and t, its turns: [day, index of
the player to move, a row per player]. A row: funds, unit value, units, properties, income properties,
eliminated, then since the turn before: value its units lost, value they gained, value of new units.
"""

import argparse, datetime, gzip, json, math, re, sys, tarfile
from pathlib import Path

SDK = (Path(__file__).resolve().parent.parent / "sdk/src/lib.rs").read_text()  # its cost and terrain tables
COST = {k.encode(): float(v) for k, v in re.findall(r'"([^"]+)" => (\d+)\.0', SDK)}


def ids(n):
    return [int(x) for x in re.search(r"const %s: \[u16; \d+\] = \[([^\]]*)\]" % n, SDK).group(1).split(",")]


PAY = {t for n in ("CITY", "BASE", "AIRPORT", "PORT", "HQ") for t in ids(n)} | {1200, 1201}
PROP = PAY | set(ids("COM_TOWER")) | set(ids("LAB"))
CTRY = {}  # terrain id -> its owner's country id (countries())

U = re.compile(
    rb'O:8:"awbwUnit":\d+:\{s:2:"id";i:(\d+);.*?s:10:"players_id";i:(\d+);s:4:"name";s:\d+:"([^"]*)";.*?s:10:"hit_points";[di]:([-\d.eE]+);'
)
B = re.compile(rb'O:12:"awbwBuilding":\d+:\{.*?s:10:"terrain_id";i:(\d+);')
P = re.compile(rb'O:10:"awbwPlayer":\d+:\{(.*?)\}')


def f(k):
    return re.compile(rb's:%d:"%s";(?:[id]:([-\d.]+)|s:\d+:"([^"]*)"|N);' % (len(k), k))


F = {k: f(k) for k in (b"id", b"countries_id", b"funds", b"eliminated", b"order", b"team", b"co_id", b"turn", b"day", b"fog")}


def g(k, s):
    m = F[k].search(s)
    return None if not m else (m.group(1) if m.group(1) is not None else m.group(2))


def game(gid, text, acts):
    lines = [l for l in text.split(b"\n") if l.strip()]
    if not lines:
        return None
    h = lines[0][: lines[0].find(b'"players";')]
    if g(b"fog", h) != b"N":
        return None
    fpp = int(g(b"funds", h) or 1000)
    last = acts.rstrip().rsplit(b"\n", 1)[-1]
    i = last.find(b'"GameOver"')
    if i < 0:
        i = last.find(b'"action":"GameOver"')
    if i < 0:
        return None
    m = re.search(rb'"winners":\[([^\]]*)\]', last[max(0, i - 2000) :])
    d = re.search(rb'"gameEndDate":"([\d-]{10})', last[max(0, i - 2000) :])
    if not m:
        return None
    win = [int(x) for x in re.findall(rb"\d+", m.group(1))]
    lo = re.search(rb'"losers":\[([^\]]*)\]', last[max(0, i - 2000) :])
    if not win and not (lo and lo.group(1)):
        return None
    out = []
    prev = None
    meta = None
    for l in lines:
        a = l.find(b's:7:"players";a:')
        b = l.find(b's:9:"buildings";a:')
        head = l[:a]
        ps = []
        for q in P.findall(l[a:b]):
            pid = int(g(b"id", q))
            ps.append(
                (
                    int(g(b"order", q) or 0),
                    pid,
                    int(g(b"countries_id", q)),
                    (g(b"team", q) or b"").decode() or str(pid),
                    float(g(b"funds", q) or 0),
                    g(b"eliminated", q) == b"Y",
                    int(g(b"co_id", q) or 0),
                )
            )
        ps.sort()
        if meta is None:
            meta = [[p[1], p[3], p[6]] for p in ps]
        ix = {p[1]: k for k, p in enumerate(ps)}
        byc = {p[2]: k for k, p in enumerate(ps)}
        R = [[p[4], 0, 0, 0, 0, int(p[5]), 0, 0, 0] for p in ps]  # funds army units props inc elim | dec incr new
        for t in B.findall(l, b):
            t = int(t)
            k = byc.get(CTRY.get(t))
            if k is None:
                continue
            if t in PROP:
                R[k][3] += 1
            if t in PAY:
                R[k][4] += 1
        cur = {}
        for uid, o, n, hp in U.findall(l, b):
            k = ix.get(int(o))
            dh = math.ceil(float(hp))
            v = COST.get(n, 0) * (10 * dh - 4.5) / 100 if dh > 0 else 0
            if k is None:
                continue
            R[k][1] += v
            R[k][2] += 1
            cur[uid] = (k, v)
        if prev is not None:
            for uid, (k, v) in prev.items():
                w = cur.get(uid, (k, 0))[1]
                if w < v:
                    R[k][6] += v - w
                elif w > v:
                    R[k][7] += w - v
            for uid, (k, v) in cur.items():
                if uid not in prev:
                    R[k][8] += v
        prev = cur
        out.append([int(g(b"day", head) or 1), ix.get(int(g(b"turn", head) or 0), -1), [[round(x, 1) for x in r] for r in R]])
    return {"g": gid, "end": d.group(1).decode() if d else None, "fpp": fpp, "pl": meta, "win": win, "t": out}


def arena_game(d):
    fs = sorted(d.glob("[0-9]*.json"))
    if not fs:
        return None
    last = json.loads(fs[-1].read_text())
    over = last.get("over")
    if not isinstance(over, dict):
        return None
    ex = last.get("exhibition") or {}
    nt = bool(ex.get("no_train") or (ex.get("playtest") or {}).get("no_train"))
    out = []
    prev = None
    meta = None
    fpp = 1000
    for f in fs:
        s = json.loads(f.read_text()).get("start")
        if not isinstance(s, dict):
            continue
        fpp = s.get("funds_per_property", 1000)
        ps = sorted(s["players"], key=lambda p: p.get("order") or 0)
        if meta is None:
            meta = [[p["id"], str(p["team"]) if p.get("team") not in (None, "") else str(p["id"]), 0] for p in ps]
        ix = {p["id"]: k for k, p in enumerate(ps)}
        R = [[p["funds"], 0, 0, 0, 0, int(bool(p.get("eliminated"))), 0, 0, 0] for p in ps]
        for _, _, b in s["buildings"]:
            k = ix.get(b.get("owner"))
            if k is None:
                continue
            if b["terrain"] in PROP:
                R[k][3] += 1
            if b["terrain"] in PAY:
                R[k][4] += 1
        cur = {}
        for u in s["units"].values():
            k = ix.get(u["owner"])
            if k is None:
                continue
            v = COST.get(u["kind"].encode(), 0) * (u["hp"]["lo"] + u["hp"]["hi"]) / 200
            R[k][1] += v
            R[k][2] += 1
            cur[u["id"]] = (k, v)
        if prev is not None:
            for uid, (k, v) in prev.items():
                w = cur.get(uid, (k, 0))[1]
                if w < v:
                    R[k][6] += v - w
                elif w > v:
                    R[k][7] += w - v
            for uid, (k, v) in cur.items():
                if uid not in prev:
                    R[k][8] += v
        prev = cur
        out.append([s["day"], ix.get(s["current"], -1), R])
    if not out:
        return None
    return {
        "g": int(d.name),
        "end": datetime.datetime.fromtimestamp(int(d.name), datetime.timezone.utc).date().isoformat(),
        "nt": nt,
        "map": ex.get("map"),
        "fpp": fpp,
        "pl": meta,
        "win": [int(w) for w in over.get("winners") or [] if str(w).isdigit()],
        "t": out,
    }


def countries(libaw):
    sys.path.insert(0, str(Path(libaw).resolve() / "tools"))
    import awbw_zip

    for t, v in awbw_zip._table("terrain").items():
        for cid, (_, name) in awbw_zip.COUNTRIES.items():
            if (v.get("name") or "").startswith(name + " "):
                CTRY[int(t)] = cid


def shard():
    """The games of a dataset shard (a tar, on stdin): GAME/GAME.txt (states) and GAME/aGAME.txt (actions)."""
    texts, tf = {}, tarfile.open(fileobj=sys.stdin.buffer, mode="r|")
    for m in tf:
        q = re.search(r"(a?)(\d+)\.txt$", m.name)
        if not q:
            continue
        texts[q.group(1)] = (int(q.group(2)), tf.extractfile(m).read())
        if len(texts) == 2 and texts["a"][0] == texts[""][0]:
            yield game(texts[""][0], texts[""][1], texts["a"][1])
            texts = {}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("kind", choices=["shard", "arena"])
    ap.add_argument("turns", nargs="?")
    ap.add_argument("--libaw", default="../../../libaw")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    if a.kind == "shard":
        countries(a.libaw)
    n = 0
    with gzip.open(a.out, "wt", compresslevel=3) as o:
        for r in shard() if a.kind == "shard" else map(arena_game, sorted(Path(a.turns).iterdir())):
            if r:
                o.write(json.dumps(r, separators=(",", ":")) + "\n")
                n += 1
    print(f"{a.out}: {n} games")


if __name__ == "__main__":
    main()
