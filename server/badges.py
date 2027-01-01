"""The badges a bot can have, each from something this server holds. None ranks above another, and a bot can have several. What they look like and say: web/badges.js.

  hosted      its games run on our machines (shown as "WebAssembly" with "web", else as "Private")
  proofs      it proves its random turns, and still does (Practice.badge)
  committed   the ID of its code (a hash) was published before its games
  open        it has a public repository on GitHub listed: an author's link once GitHub said so (repos.py), and ours. Nobody compared that code to the bot.
              Shown as GitHub's mark, a link to the repository ("repo" in a list's rows), and not as a badge
  web         it is a WebAssembly module that imports nothing but libaw.ask, so any browser can run it: one that we run as a module, or that its proofs are of
              (they are of nothing else: proofs.py). Of a sealed bot we don't know"""
import repos

ORDER = ("hosted", "proofs", "committed", "open", "web")


def of(**has):
    """of(hosted=True, open=False) -> ["hosted"], in the order that everyone sees."""
    if set(has) - set(ORDER):
        raise ValueError("badges: " + ", ".join(ORDER))
    return [b for b in ORDER if has.get(b)]


def house(h):
    """Of a bot of playtest.HOUSE_BOTS, all of which we run; the open ones are modules."""
    return of(hosted=True, open=bool(repos.github(h.get("link"))), web=bool(h.get("open")))


def entrant(e):
    """Of a bot in the league (league.clean_entrants): each was entered with a commitment, or the sha256 of a public module. "repo": its author's link, checked, or True if only that it has one may be told."""
    return of(hosted=True, committed=bool(e.get("commitment") or e.get("sha256")), open=bool(e.get("repo") or repos.github(e.get("source"))), web=e["kind"] == "open")


def repo(link):
    """{"repo": link} for a row, of a plain link to a repository on GitHub, else {}."""
    return {"repo": link} if isinstance(link, str) and repos.github(link) else {}


def entrant_repo(e):
    return repo(e.get("repo")) or repo(e.get("source"))
