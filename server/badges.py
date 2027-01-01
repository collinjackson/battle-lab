"""The badges a bot can have, each from something this server holds. None ranks above another, and a bot can have several. What they look like and say: web/badges.js.

  hosted      its games run on our machines
  proofs      it proves its random turns, and still does (Practice.badge)
  committed   the fingerprint of its code was published before its games
  open        it is played from a public source that we checked: one of the open bots we run. A link from an outside bot's author is only their word, so it gives none."""
ORDER = ("hosted", "proofs", "committed", "open")


def of(**has):
    """of(hosted=True, open=False) -> ["hosted"], in the order that everyone sees."""
    if set(has) - set(ORDER):
        raise ValueError("badges: " + ", ".join(ORDER))
    return [b for b in ORDER if has.get(b)]


def entrant(e):
    """Of a bot in the league (league.clean_entrants): each was entered with a commitment, or the sha256 of a public module."""
    return of(hosted=True, committed=bool(e.get("commitment") or e.get("sha256")), open=e["kind"] == "open" and bool(e.get("source")))
