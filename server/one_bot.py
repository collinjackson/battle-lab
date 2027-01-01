"""One bot of an owner in rated games at a time, unverified (server/practice.py) and verified (server/signup.py) counted together: turning one on
turns the others off. A game being played goes on and counts, and ratings are kept. And a bot is listed once: a commitment, ciphertext or module that
another bot has, or ever had, is refused. That only catches the same files: a commitment has a salt, so one bot can have any number of them.

Bots without an account (the operator's) and those named in signup's "exempt" setting may be in rated games together. bots: api_bots.ApiBots."""


def bare(v):
    return str(v or "").removeprefix("sha256:")


def part(bots, name):
    return getattr(getattr(bots.runner, "api", None), name, None)


async def only(bots, bot, by="owner"):
    """This bot is its owner's one in rated games from now on."""
    uid, signup = bot.get("account"), part(bots, "signup")
    exempt = set(signup.config["exempt"]) if signup else set()
    if not uid or bot["name"] in exempt:
        return
    others = [b for b in bots.of(uid) if b["id"] != bot["id"] and b["name"] not in exempt]
    if on := [b["id"] for b in others if (b.get("practice") or {}).get("on") and b["practice"].get("rated")]:
        await bots.rest(on)
    if signup:
        await signup.rest([b["id"] for b in others], by)


def owners(bots, claims=True):
    """(value, the id of the bot that has or had it; None: one of ours). claims: with the commitments of bots on their authors' computers, which are only their word."""
    league, signup, proofs, practice, mods = *(part(bots, k) for k in ("league", "signup", "proof_signup", "practice")), getattr(bots.runner, "modules", None)
    for e in league.config["entrants"] if league else ():
        yield from ((e[k], None) for k in ("commitment", "sha256") if e.get(k))
    for x in signup.doc["bots"].values() if signup else ():
        yield from ((v, x["bot"]) for v in x.get("used", ()))
        yield from ((s["verified"][k], x["bot"]) for s in (x["in"], x["next"]) if s for k in ("commitment", "ciphertext"))
    for who, x in proofs.doc["bots"].items() if proofs else ():
        yield from ((v, who) for v in x.get("used", ()))
        yield from ((s["commitment"], who) for s in (x["in"], x["next"]) if s)
    for who, r in practice.doc["bots"].items() if practice and claims else ():
        yield from ((v, who) for v in r.get("commitments", ()))
    ids = {b["name"]: b["id"] for b in bots.bots.values()}
    yield from ((s["sha256"], ids.get(s["bot"])) for s in (mods.doc["subs"].values() if mods else ()) if not s.get("retired"))


def taken(bots, bot, *values, claims=True):
    """Whether another bot has, or had, one of these. An account's own deleted bots don't count. claims: owners()."""
    want = {bare(v) for v in values}
    gone = lambda who: bot.get("account") and (b := bots.bots.get(who)) and b.get("deleted") and b.get("account") == bot["account"]
    return any(bare(v) in want and who != bot["id"] and not gone(who) for v, who in owners(bots, claims))
