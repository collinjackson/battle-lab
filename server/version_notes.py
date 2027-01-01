"""The history of a bot's versions, for its page, with what its author calls each and says changed in it: optional, and only their word.

A version is its commitment or its file's SHA-256. Its author can name it: "names" in the bot's record, {key(): text, or null for no name}. Until they do, its name is the
one it came with: the release's tag, as typed when it was submitted, or the Bot-Version header. Changing a name changes neither of those records, and a tag is never looked up again.

A note is kept in the bot's record (server/api_bots.py): "notes": {key(): {"text" or null (taken away), "at", "first": when it was first written}}. So it is never
part of a version: writing or correcting one changes no version and no result. One kept here comes before the one in the Bot-Version-Note header, and hides it when
it was taken away. Its simple markdown is kept as typed, and web/markdown.js shows it. Everything else in the history comes from the record of the games, and a part that the record lacks is left out.

A version in the league is shown only while it is the one that plays, or once it has played a rated game that everyone could see (mark()). What is shown of it then
comes from those games alone. Nothing says that there are others. The notes and names of the operator's own entrants are those in the league's file, "notes" and "names"
(server/league.py); the "note" of an entry is never shown.

What a bot sends in its headers and a release's tag are kept as they came, and refuse nothing. Everywhere that is public shows them through fit().
"""
import functools
import json
import re

import tally
from one_bot import bare

KEPT, LONGEST, NAME, DAY = 200, 300, 30, 86400     # notes of a bot; characters of a note and of a name


@functools.lru_cache(maxsize=4096)
def fit(text):
    """A version's label, name or note as a public page may have it: None if a word of it is one that an author couldn't type here either (api_bots.unfit())."""
    from api_bots import unfit
    return None if text and unfit(text) else text


def all_fit(d, keys=("label", "version", "note")):
    """The same of everything under those names in a page's data."""
    if isinstance(d, dict):
        return {k: fit(v) if k in keys and isinstance(v, str) else all_fit(v, keys) for k, v in d.items()}
    return [all_fit(x, keys) for x in d] if isinstance(d, list) else d


def key(v):
    """A version's name for its notes. v: {"label"[, "commitment": {"value"}]}."""
    return f"{v.get('label') or ''}|{bare((v.get('commitment') or {}).get('value') or '')}"


def fits(which, value):
    """Whether this is that ID: whole, or its first and last 5 digits with dots between them, as pages have it."""
    a, b = bare(which).lower(), bare(value).lower()
    return bool(b) and (a == b or bool(m := re.fullmatch(r"([0-9a-f]{5})(?:…|\.{2,3})([0-9a-f]{5})", a)) and b.startswith(m[1]) and b.endswith(m[2]))


def submitted(s):
    """The same, of a file submitted from a release (server/modules.py). Its label is as long as a Bot-Version may be."""
    return key({"label": s["tag"][:40], "commitment": {"value": s["sha256"]}})


def sealed(n):
    """The same, of a version in the league, which has a number."""
    return f"league:v{n}"


def shown(bot, k, own=None, silent=False):
    """What its page says about that version, or None. own: the note that came with it; silent: its account may not write here."""
    kept = (bot.get("notes") or {}).get(k)
    return kept["text"] if kept else None if silent else own


def called(bot, k, own=None):
    """The version's name, or None. own: the one that it came with."""
    names = bot.get("names") or {}
    return names[k] if k in names else own


def written(text, at, kept=None, own=None, noted=None):
    """{"note"[, "edited" or "written": when]}: a note, and when it was changed or first written, if that was over a day after. at: when its version began;
    kept: how it is kept here, if it is; own: the note that came with the version; noted: when that one changed."""
    if not text:
        return {"note": None}
    first = at if own or not kept else kept.get("first")
    last = kept["at"] if kept else noted
    if first and last and last - first > DAY:
        return {"note": text, "edited": last}
    return {"note": text, **({"written": first} if kept and not own and first and at and first - at > DAY else {})}


def played(r):
    """{key: what a bot's record of practice games (ladder.row()) has of that version: "label", "id", "kind", "at", "from", "own", "noted", "rating" ([rating, ±] after
    its last game), "games" (rated ones), "kept" (whether the record would say if it had none)}. Ratings are on today's scale (ladder.rescale())."""
    import ladder as L
    out, changes = {}, r["changes"]
    count = lambda c: sum(n[0] + n[2] for n in c["against"].values())      # draws don't count
    whole = all("against" in c for c in changes) and sum(map(count, changes)) == (r.get("rated") or {}).get("games", 0)        # every game was rated
    for i, c in enumerate(changes):
        v, until = next((v for v in r["versions"] if L.same(v, c)), {}), changes[i + 1]["at"] if i + 1 < len(changes) else None
        mark = c.get("commitment") or {}
        x = out.setdefault(key(c), {"label": c["label"], "at": v.get("at", c["at"]), "games": 0, "kept": True, "rating": None})
        end = c["end"] if "against" in c else next((h[1:3] for h in r["history"][::-1] if h[3] >= L.PLACEMENT and h[0] >= c["at"] and (until is None or h[0] < until)), None)
        n = count(c) if whole else c.get("rated")
        x.update({"id": mark.get("value"), "kind": mark.get("kind"), "from": c["at"], "own": v.get("note") or c.get("note"), "noted": v.get("noted"),
                  "rating": end or x["rating"], "games": None if n is None or x["games"] is None else x["games"] + n, "kept": x["kept"] and "against" in c})
    return out


def mark(r, at, after, public, counts=True):
    """Notes that a version's game in the league was one that everyone could see. after: the bot's [rating, ±] after it; counts: it wasn't a draw. Call after ladder.line()."""
    c = r["changes"][-1]
    if public:
        p = c.setdefault("public", {"at": at, "games": 0, "all": sum(map(sum, c["against"].values())) == 1})       # all: none before it that not everyone saw
        p.update(games=p["games"] + counts, end=after)


def remembered(doc, seen, were=()):
    """Fills in mark()'s "public", and League._public()'s, for the games from before there were any: as they'd be if each game had been marked when it was played. Only from
    the games still in the file, whose replays are open to all now: seen(who) says so of two bots; were: the ids of games that
    everyone saw and that count too, though a bot of theirs has left since. A version with a game that isn't there, or that not everyone may see,
    stays as it is, and a bot's totals do unless every version's games are open. Returns a new file, with "marked" in it: this is done once."""
    doc, games = json.loads(json.dumps(doc)), {}
    for g in [*doc["games"], *(g for r in doc["bots"].values() for g in r["recent"])]:
        games.setdefault(g["id"], g)
    open_ = [g for g in games.values() if g.get("public", True) and (g["id"] in were or seen([s["who"] for s in g["seats"]]))]
    for who, r in doc["bots"].items():
        whole, marks, all_ = bool(r["changes"]), [], []
        for c in r["changes"]:
            mine = [g for g in open_ if c["at"] <= g["at"] <= c.get("to", 0) and any((s["who"], s["version"]) == (who, c["label"]) for s in g["seats"])]
            if "against" in c and len(mine) == sum(map(sum, c["against"].values())) > 0:
                all_ += mine
                marks.append(sum(g["winner"] is not None for g in mine))
                c["public"] = {"at": c["at"], "games": marks[-1], "all": True, "end": c["end"]}
            else:
                whole = False
        if whole and sum(marks) == r["games"]:
            r["public"] = json.loads(json.dumps({"games": r["games"], "history": r["history"], "season": doc["season"], "seasons": [*dict.fromkeys([*(x["season"] for x in r["past"]), doc["season"]])], "played": r["played"], "against": r["against"]}))
            counted = {"games": 0}      # as League._rate() counts them; the row's own may have begun later
            for g in sorted(all_, key=lambda g: (g["at"], g["id"])):
                i = next(i for i, s in enumerate(g["seats"]) if s["who"] == who)
                me, used, lost = g["seats"][i], ((g.get("time") or {}).get("used_ms") or {}).get(str(i + 1)), any((g.get(k) or {}).get("lost") for k in ("time", "fuel"))
                tally.add(counted, 1 if g["winner"] is None else 0 if g["winner"] == i + 1 else 2, g["at"], me["version"], opponent=g["seats"][1 - i]["who"], seat=i + 1, map=g["map"], co=me["co"], day=g["day"],
                          lost="failed" if g["forfeit"] else "time" if lost else None, seconds=None if used is None else used / 1000)
            r["public"]["tally"] = counted["tally"]
            for g in r["recent"]:
                g["public"] = True
    return {**doc, "marked": True}


def in_league(r, entry, author=True):
    """The same as played(), of a bot in the league: only what everyone may know. entry: as it plays now, with "since" if everyone may know that too; author: it is somebody's
    own, so that a number that is missing is just a version that failed its test."""
    out, now = {}, f"v{entry['version']}"
    for c in r["changes"] if r else ():
        if p := c.get("public"):
            x = out.setdefault(f"league:{c['label']}", {"label": c["label"], "at": p["at"] if p["all"] else None, "games": 0, "kept": True, "rating": None})
            m = c.get("mark") or {}
            x.update({"id": m.get("value"), "kind": m.get("kind"), "from": p["at"], "rating": p["end"] or x["rating"], "games": x["games"] + p["games"] if p["all"] and x["games"] is not None else None, "kept": x["kept"] and p["all"]})
    labels = {c["label"] for c in r["changes"]} if r else set()
    hidden = bool(labels - {x["label"] for x in out.values()} - {now}) or now in labels and f"league:{now}" not in out
    k = f"league:{now}"
    out[k] = {"at": entry.get("since"), "from": entry.get("since"), **({"games": None, "kept": False, "silent": now not in labels} if hidden else {"kept": True}), **out.get(k, {}), "label": now, "id": entry.get("commitment") or entry.get("sha256"), "kind": entry["kind"]}
    if labels - {x["label"] for x in out.values()} or not author and len(out) < entry["version"]:
        for x in out.values():
            x.update(label=None, unnumbered=True)
    return out


def count_rated(r, rated):
    """Counts a game as one of its version's rated ones, if the version's games were counted from its first on. Call after ladder.line()."""
    c = r["changes"][-1]
    if sum(map(sum, c["against"].values())) == 1:
        c["rated"] = 0
    if rated and "rated" in c:
        c["rated"] += 1


def history(bot=None, practice=None, modules=None, league=None, entry=None, words=None, silent=False, rates=True, now=None):
    """[{"key", "name", "label" (the one it came with), "at", "id", "kind", "current", "source", "rating", "games", "note"...}], the newest first. bot: an author's, or None; practice: it has
    practice games that the viewer may see; league: (the league, who) if it is shown there; entry: one of ours as the operator entered it; words: {"notes", "names"} of an entrant
    of the operator's; rates: whether the viewer may see ratings; now: [rating, ±] of the bot today."""
    import ladder as L
    words = words or bot or {}
    out, kept = {}, words.get("notes") or {}

    def add(found, current):
        for k, x in found.items():
            out[k] = {**x, "current": k == current}

    if bot and practice and practice.public_on:
        r = practice.doc["bots"].get(bot["id"]) or practice.fresh(bot["id"])
        found, said = played(r), practice.plays_as(bot) or (r["changes"][-1] if r["changes"] else None)
        if said and key(said) not in found and (said.get("label") or said.get("commitment")):
            found[key(said)] = {"label": said.get("label"), "id": (said.get("commitment") or {}).get("value"), "kind": (said.get("commitment") or {}).get("kind"), "at": said.get("at"), "from": said.get("at"), "own": said.get("note"), "kept": True}
        add(found, said and key(said))
    if bot and modules and bot.get("module"):
        plays = modules.playing(bot["name"], bot.get("account"))
        for s in modules.doc["subs"].values():
            if s["bot"] == bot["name"] and s["account"] == (bot.get("account") or "operator") and s["status"] == "passed" and not s.get("retired"):
                k = submitted(s)
                out[k] = {"from": s["done"], "kept": True, **out.get(k, {}), "label": s["tag"], "id": "sha256:" + s["sha256"], "kind": "open", "at": s["done"], "source": f"{s['repo']}/tree/{s['commit']}", "current": s is plays}
    if league and entry:
        for x in out.values():
            x["current"] = False
        add(in_league(league[0].doc["bots"].get(league[1]), entry, bool(bot and bot.get("account"))), sealed(entry["version"]))
    rows = []
    for k, x in sorted(out.items(), key=lambda i: (i[1]["current"], i[1].get("from") or 0), reverse=True):
        own = None if silent else x.get("own")
        n = x.get("games", 0)
        rating = None if n == 0 or x.get("silent") else now if x["current"] and now else x.get("rating")
        label = None if k.startswith("league:") else x["label"]        # the league's numbers are its own
        rows.append({"key": k, "name": called(words, k, label), "label": label, "at": x["at"], "id": x["id"] and ("sha256:" + bare(x["id"]) if x.get("kind") in ("sealed", "open") else x["id"]), "kind": x.get("kind"), "current": x["current"],
                     **({"source": x["source"]} if x.get("source") else {}),
                     **({"rating": list(rating) if rating else None, "games": n, "kept": x["kept"]} if rates else {}), **written(shown({"notes": kept}, k, own), x["at"], kept.get(k), own, x.get("noted"))})
    return rows


def versions(bot, practice, modules, signup, silent=False, league=None):
    """[{"version": key, "name", "label", "id", "at", "current", "note"}] of what its author can write about: those of its history, and before them one that isn't in force yet. The newest first."""
    out = []
    if modules and bot.get("module"):
        mine = [s for s in modules.doc["subs"].values() if s["bot"] == bot["name"] and s["account"] == bot.get("account") and not s.get("retired") and s["status"] in ("queued", "checking")]
        out += [(submitted(s), s["tag"], "sha256:" + s["sha256"], s["at"]) for s in sorted(mine, key=lambda s: -s["at"])]
    x = signup.line(bot) if signup and not bot.get("module") else None
    if x and x["next"] and x["next"]["state"] != "failed":
        out.append((sealed(x["next"]["version"]), None, (x["next"].get("verified") or {}).get("commitment"), x["next"].get("at")))
    out = [{"version": k, "name": called(bot, k, label), "label": label, "id": i, "at": at, "current": False, "note": shown(bot, k)} for k, label, i, at in out]
    entry = x and x["in"] and {"version": x["in"]["version"], "kind": "sealed", "commitment": x["in"]["verified"]["commitment"]}
    there = [{"version": v["key"], **{k: v[k] for k in ("name", "label", "id", "at", "current", "note")}} for v in history(bot, practice, modules, (league, x["id"]) if entry and league else None, entry, silent=silent, rates=False)]
    return out + [v for v in there if v["version"] not in {y["version"] for y in out}]
