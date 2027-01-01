"""A bot's badges (server/badges.py), each from something the relay holds."""
import pytest

from test_practice import pt as P, rated      # which puts server/ on the path
import badges
import repos


def test_a_bot_we_run():
    sealed, theirs = {"kind": "sealed", "commitment": "0" * 64}, {"kind": "open", "sha256": "0" * 64}
    assert badges.entrant(sealed) == ["hosted", "committed"]
    assert badges.entrant({**sealed, "source": "https://github.com/me/mine"}) == ["hosted", "committed", "open"]       # its code is on GitHub: not that we run that code
    assert badges.entrant({**sealed, "repo": True}) == ["hosted", "committed", "open"]
    assert badges.entrant({**theirs, "source": "https://github.com/them/theirs"}) == ["hosted", "committed", "open", "web"]
    assert badges.entrant({**theirs, "source": "https://example.com/theirs"}) == badges.entrant(theirs) == ["hosted", "committed", "web"]
    assert all(h.get("link") is None or repos.github(h["link"]) for h in P.HOUSE_BOTS.values())
    assert badges.of(web=True, open=True, committed=True, proofs=True, hosted=True) == list(badges.ORDER)
    gh = "https://github.com/me/mine"
    assert badges.entrant_repo({"repo": gh}) == badges.entrant_repo({"repo": True, "source": gh}) == badges.repo(gh) == {"repo": gh}
    assert badges.entrant_repo({"repo": True}) == badges.entrant_repo({"source": "https://example.com/mine"}) == badges.repo(None) == badges.repo(gh + "/issues") == {}
    with pytest.raises(ValueError):
        badges.of(best=True)


def test_an_outside_bot(tmp_path, monkeypatch):
    async def test(w):
        ann, proven = w.ids["ann-bot"], set()
        w.api.proven = lambda who: {"proven": 6, "asked": 6} if who in proven else None
        has = lambda name="ann-bot": next(r["badges"] for r in w.P.ratings()["rows"] if r["name"] == name)
        repo = lambda name="ann-bot": next(r.get("repo") for r in w.P.ratings()["rows"] if r["name"] == name)
        await w.ask()
        await w.games("wwwwww")
        assert repo() is None and repo(P.HOUSE_BOTS["greedy"]["label"]) == P.HOUSE_BOTS["greedy"]["link"] and repo("FlakBot 53") is None
        assert has() == [] and has(P.HOUSE_BOTS["greedy"]["label"]) == ["hosted", "open", "web"]
        proven.add(ann)
        assert has() == ["proofs", "web"]
        proven.clear()
        assert has() == []       # the proofs' icon is lost, and the badge with it
        await w.P.commit(w.P.bot(ann), "ab" * 32)
        assert has() == []       # its games so far had none
        for _ in range(3):
            await w.go()
            await w.P.commit(w.P.bot(ann), "ab" * 32)
            await w.games("ww")
        assert has() == ["committed"]
        b, link = w.P.bot(ann), "https://github.com/ann/bot"
        b.update(source=link)
        assert has() == ["committed"] and repo() is None       # its author's word, until GitHub has said so
        b.update(repo={"link": link, "ok": True, "at": 0})
        assert has() == ["committed", "open"] and repo() == link and w.P.badges(b, rated=False) == ["open"]
        b.update(source="https://github.com/ann/other")
        assert has() == ["committed"] and repo() is None
    rated(test, tmp_path, monkeypatch)
