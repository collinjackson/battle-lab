"""A bot's record, for its profile (server/profiles.py): what its games came to, by version, and in each version by opponent, seat, map and CO. Counted as each game is
(server/practice.py, server/league.py) and kept on the bot's row, so that a page reads no games.

row["tally"]: {"versions": {KEY: one()}, "older": one() of the versions let go, "since": when counting began, if the bot had played before that; else null}"""

from one_bot import bare

KEPT, RESULTS, BY = 60, ("won", "drawn", "lost", "unfinished"), ("opponent", "seat", "map", "co")


def one(label=None, at=None):
    """days: [sum, games] of wins; pace: [seconds, turns]; lost: {"time" | "left" | "failed": games lost so}."""
    return {"label": label, "at": at, "to": at, "n": [0, 0, 0, 0], **{k: {} for k in BY}, "days": [0, 0], "pace": [0, 0], "lost": {}}


def add(row, i, at, label=None, commitment=None, opponent=None, seat=None, map=None, co=None, day=None, lost=None, seconds=None):
    """One game. i: 0 won, 1 drawn, 2 lost, 3 unfinished; what isn't known of it is left out (a game with proofs has no map, say). day: the day it ended;
    lost: how, if not on the board; seconds: what the bot's turns took in all."""
    t = row.setdefault("tally", {"versions": {}, "older": one(), "since": at if row["games"] else None})
    v = t["versions"].setdefault(f"{label or ''}|{commitment or ''}", one(label, at))
    v["at"], v["to"] = min(v["at"], at), max(v["to"], at)
    v["n"][i] += 1
    for k, x in zip(BY, (opponent, seat, map, co)):
        if x is not None:
            v[k].setdefault(str(x), [0, 0, 0, 0])[i] += 1
    if i == 0 and day:
        v["days"] = [v["days"][0] + day, v["days"][1] + 1]
    if seconds is not None and day:
        v["pace"] = [round(v["pace"][0] + seconds, 3), v["pace"][1] + day]
    if i == 2 and lost:
        v["lost"][lost] = v["lost"].get(lost, 0) + 1
    if len(t["versions"]) > KEPT:
        gone = t["versions"].pop(min(t["versions"], key=lambda k: t["versions"][k]["to"]))
        t["older"] = merged([t["older"], gone])


def merged(many):
    out = one()
    for v in many:
        out["n"] = [a + b for a, b in zip(out["n"], v["n"])]
        for k in BY:
            for x, n in v[k].items():
                out[k][x] = [a + b for a, b in zip(out[k].get(x, (0, 0, 0, 0)), n)]
        for k in ("days", "pace"):
            out[k] = [a + b for a, b in zip(out[k], v[k])]
        for k, n in v["lost"].items():
            out["lost"][k] = out["lost"].get(k, 0) + n
    return out


def shown(v, who):
    """One count as a page has it. who(opponent) -> {"name"[, "page"]}."""
    def lines(k):
        rows = {}
        for x, n in v[k].items():
            d = who(x) if k == "opponent" else {"name": x}
            had = rows.setdefault(d["name"], {**d, "n": [0, 0, 0, 0]})      # opponents that share a name (unlisted ones) share a line
            had["n"] = [a + b for a, b in zip(had["n"], n)]
        return [{**{a: b for a, b in d.items() if a != "n"}, **dict(zip(RESULTS, d["n"]))} for d in sorted(rows.values(), key=lambda d: (k == "seat" and d["name"], -sum(d["n"]), d["name"]))]
    return {**dict(zip(RESULTS, v["n"])), "by": {k: lines(k) for k in BY}, "win_day": round(v["days"][0] / v["days"][1], 1) if v["days"][1] else None,
            "turn_s": round(v["pace"][0] / v["pace"][1], 1) if v["pace"][1] else None, "lost_by": v["lost"]}


def record(row, who):
    """The record for a page, or None: {"all", "versions": [the newest first; "key" is version_notes.key()'s], "since"}."""
    t = row.get("tally")
    if not t or not t["versions"]:
        return None
    vs = sorted(t["versions"].items(), key=lambda x: (-x[1]["to"], -x[1]["at"]))
    return {"all": shown(merged([*t["versions"].values(), t["older"]]), who), "versions": [{"key": "|".join((v["label"] or "", bare(k.partition("|")[2]))), "label": v["label"], "at": v["at"], "to": v["to"], **shown(v, who)} for k, v in vs], "since": t["since"]}
