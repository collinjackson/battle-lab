#!/usr/bin/env python3
"""Fits income-share-turn and income-share-history (predict/baselines) on turns.py's files, as they
were fit on 2026-12-31. Needs numpy, and a few GB of memory for five months.

    python3 fit.py turn    --fit 2026-06.jsonl.gz ... 2026-10.jsonl.gz --report 2026-11.jsonl.gz ...
    python3 fit.py history --fit ... --report ... [--days 0.37] [--rounds 5] [--fade 12 18]

turn: the coefficients for no credit, half a day's income and the best size (golden section).
history: the turns before; --fade A B: they count in full to day A and not at all from day B.
Every game weighs the same. --report prints each file's log loss, and its paired difference from the
model without the credit (turn) or without the turns before (history), with one standard error.
Choose on one month, report on a later one. The Arena's games are for reporting, not for fitting.
"""

import argparse, gzip, json
import numpy as np

CLIP = 1e-4


class D:
    pass


def load(files):
    """Flat side rows, grouped by turn, turns grouped by game."""
    R = []
    lost = []
    pr = []
    turn = []
    tg = []
    tday = []
    gid = []
    gend = []
    gn = []
    T = []
    ti = 0
    gi = 0
    for f in files:
        for l in gzip.open(f, "rt"):
            r = json.loads(l)
            sides = {}
            for i, p in enumerate(r["pl"]):
                sides.setdefault(p[1], []).append(i)
            S = list(sides.values())
            n = len(S)
            if n < 2:
                continue
            seen = {}
            lastcur = None
            so = {i: j for j, ks in enumerate(S) for i in ks}
            won = {so[i] for i, p in enumerate(r["pl"]) if p[0] in r["win"]}
            t = [(1 / len(won) if j in won else 0.0) if won else 1 / n for j in range(n)]
            fpp = r["fpp"]
            hist = []
            for day, cur, P in r["t"]:
                m = len(P)
                # players still to come today, in turn order after the mover: rank 0 = mover
                alive = [i for i in range(m) if not P[i][5]]
                order = [i for i in alive if i >= cur] + [i for i in alive if i < cur]
                na = len(alive)
                rank = {i: k for k, i in enumerate(order)}
                for j, ks in enumerate(S):
                    a = [0.0] * 10
                    out = 1
                    for i in ks:
                        p = P[i]
                        a[7] += p[6]
                        a[8] += p[7]
                        a[9] += p[8]
                        if p[5]:
                            continue
                        out = 0
                        inc = p[4] * fpp
                        a[0] += p[0] + (inc if i > cur else 0) + p[1]
                        a[1] += inc
                        a[2] += p[3]
                        a[3] += inc if i == cur else 0
                        a[4] += inc * (na - 1 - rank[i]) / max(na - 1, 1)
                        a[5] += p[1]
                    a[6] = out
                    R.append(a + [t[j], m > 2 or n > 2])
                    # value destroyed since the last board: a non-mover's drop; the mover's net of joins
                    lost.append(sum((max(0.0, P[i][6] - P[i][7]) if i == lastcur else P[i][6]) for i in ks))
                    turn.append(ti)
                pr.append(seen.get(cur, -1))
                seen[cur] = ti
                lastcur = cur
                tg.append(gi)
                tday.append(day)
                ti += 1
            gid.append(r["g"])
            gend.append(r["end"] or "")
            gn.append((len(r["pl"]), n))
            gi += 1
    d = D()
    d.lost = np.array(lost)
    d.pr = np.array(pr)
    A = np.array(R, dtype=np.float64)
    d.A = A
    d.turn = np.array(turn)
    d.tg = np.array(tg)
    d.day = np.array(tday, float)
    d.gid = np.array(gid)
    d.gend = np.array(gend)
    d.gn = np.array(gn)
    d.t = A[:, 10]
    d.out = A[:, 6] > 0
    d.multi = A[:, 11] > 0
    d.start = np.flatnonzero(np.r_[True, d.turn[1:] != d.turn[:-1]])
    d.nt = len(d.tg)
    d.ng = len(gid)
    d.w = 1 / np.bincount(d.tg)[d.tg]
    d.allout = np.minimum.reduceat(d.out.astype(int), d.start)[d.turn] > 0
    d.n = np.bincount(d.turn)
    return d


def share(d, x):
    s = np.add.reduceat(x, d.start)[d.turn]
    return np.where(s > 0, x / np.where(s > 0, s, 1), 1 / d.n[d.turn])


def X(d, b=0.0, extra=()):
    a = share(d, d.A[:, 0] + b * d.A[:, 3])
    i = share(d, d.A[:, 1])
    p = share(d, d.A[:, 2])
    t = np.clip(d.day, 1, 30)[d.turn] / 30
    return np.column_stack([a, i, p, a * t, i * t, *extra])


def probs(d, x, c):
    s = x @ c
    s = np.where(d.out & ~d.allout, -np.inf, s)
    m = np.maximum.reduceat(s, d.start)[d.turn]
    e = np.exp(s - m)
    return e / np.add.reduceat(e, d.start)[d.turn]


def fit(d, x, it=40, ridge=1e-6, c0=None):
    c = np.zeros(x.shape[1]) if c0 is None else c0.copy()
    w = d.w[d.turn]
    for _ in range(it):
        p = probs(d, x, c)
        g = x.T @ (w * (d.t - p)) - 0
        mean = np.add.reduceat(x * p[:, None], d.start)
        H = (x * (w * p)[:, None]).T @ x - (mean * d.w[:, None]).T @ mean + ridge * np.eye(len(c))
        s = np.linalg.solve(H, g)
        c += s
        if np.sqrt((s**2).sum()) < 1e-8:
            break
    return c


def per_turn(d, p):
    # the referee floors at CLIP and renormalizes
    q = np.maximum(p, CLIP)
    q = q / np.add.reduceat(q, d.start)[d.turn]
    ll = -np.add.reduceat(d.t * np.log(np.maximum(q, CLIP)), d.start)
    br = np.add.reduceat((q - d.t) ** 2, d.start) / 2
    return ll, br


def games(d, v, mask=None):
    m = np.ones(d.nt, bool) if mask is None else mask
    n = np.bincount(d.tg[m], minlength=d.ng)
    s = np.bincount(d.tg[m], v[m], minlength=d.ng)
    return s[n > 0] / n[n > 0]


def ms(x):
    return x.mean(), x.std(ddof=1) / np.sqrt(len(x)), len(x)


def fitb(d, lo=-0.5, hi=2.0):
    """Golden section on b with c refit: minimizes train log loss."""
    memo = {}
    c0 = [None]

    def f(b):
        x = X(d, b)
        c = fit(d, x, c0=c0[0])
        c0[0] = c
        memo[b] = (games(d, per_turn(d, probs(d, x, c))[0]).mean(), c)
        return memo[b][0]

    g = (5**0.5 - 1) / 2
    a, z = lo, hi
    p, q = z - g * (z - a), a + g * (z - a)
    fp, fq = f(p), f(q)
    while z - a > 0.004:
        if fp < fq:
            z, q, fq = q, p, fp
            p = z - g * (z - a)
            fp = f(p)
        else:
            a, p, fp = p, q, fq
            q = a + g * (z - a)
            fq = f(q)
    b = round((a + z) / 2, 2)
    f(b)
    return b, memo[b][1]


OLD = np.array([-0.5364, 0.3727, -0.0361, 23.9355, 10.8522])


def lagrows(d, k):
    """Row index of the same side k rounds back (the mover's kth last turn), -1 if none."""
    t = np.arange(d.nt)
    for _ in range(k):
        t = np.where(t >= 0, d.pr[np.maximum(t, 0)], -1)
    j = np.arange(len(d.turn)) - d.start[d.turn]
    tt = t[d.turn]
    return np.where(tt >= 0, d.start[np.maximum(tt, 0)] + j, -1)


def hist(d, ks, b=0.37):
    a = share(d, d.A[:, 0] + b * d.A[:, 3])
    i = share(d, d.A[:, 1])
    u = share(d, d.A[:, 5])
    out = []
    for k in ks:
        r = lagrows(d, k)
        ok = r >= 0
        q = np.maximum(r, 0)
        for v in (a, i, u):
            out.append(np.where(ok, v - v[q], 0))
    return out


def army(d):
    u = share(d, d.A[:, 5])
    return [u, u * np.clip(d.day, 1, 30)[d.turn] / 30]


def tot(d):
    return np.maximum(np.add.reduceat(d.A[:, 0], d.start)[d.turn], 1)


def rows(d, days, rounds, fade):
    """rows::history in the SDK; rounds 0: the same without the turns before."""
    if not rounds:
        return X(d, days, army(d))
    y = d.day[d.turn]
    f = np.clip((fade[1] - y) / (fade[1] - fade[0]), 0, 1)
    x = hist(d, range(1, rounds + 1), days) + [d.lost / tot(d)]
    return X(d, days, army(d) + [v * g for g in (f, f * np.clip(y, 1, 30) / 30) for v in x])


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("model", choices=["turn", "history"])
    ap.add_argument("--fit", nargs="+", required=True)
    ap.add_argument("--report", nargs="*", default=[])
    ap.add_argument("--days", type=float, default=0.37)
    ap.add_argument("--rounds", type=int, default=5)
    ap.add_argument("--fade", type=float, nargs=2, default=(12, 18))
    a = ap.parse_args()
    d = load(a.fit)
    print(f"fit: {d.ng} games, {d.nt} turns")
    if a.model == "turn":
        b, c = fitb(d)
        M = [
            ("no credit", lambda d: X(d), fit(d, X(d))),
            ("half a day", lambda d: X(d, 0.5), fit(d, X(d, 0.5))),
            (f"{b} of a day", lambda d: X(d, b), c),
        ]
    else:
        fs = [lambda d: rows(d, a.days, 0, a.fade), lambda d: rows(d, a.days, a.rounds, a.fade)]
        M = [(n, f, fit(d, f(d))) for n, f in zip(("without the turns before", f"{a.rounds} rounds, fade {a.fade}"), fs)]
    M = [(n, f, c.round(4)) for n, f, c in M]
    for n, _, c in M:
        print(n, c.tolist())
    for path in a.report:
        d = load([path])
        print(f"{path}: {d.ng} games")
        base = None
        for n, f, c in M:
            l = per_turn(d, probs(d, f(d), c))[0]
            base = l if base is None else base
            print("  %-28s %.4f  %+.4f +- %.4f" % (n, games(d, l).mean(), *ms(games(d, l - base))[:2]))


if __name__ == "__main__":
    main()
