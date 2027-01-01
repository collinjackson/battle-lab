"""A bot's badges (server/badges.py), each from something the relay holds."""
import pytest

from test_practice import pt as P, rated      # which puts server/ on the path
import badges


def test_a_bot_we_run():
    sha = {"sha256": "0" * 64}
    assert badges.entrant({"kind": "sealed", "commitment": "0" * 64}) == ["hosted", "committed"]
    assert badges.entrant({"kind": "sealed", "commitment": "0" * 64, "source": "https://example.com/mine"}) == ["hosted", "committed"]     # what we run is private: a link says nothing of it
    assert badges.entrant({"kind": "open", "source": "https://example.com/theirs", **sha}) == ["hosted", "committed", "open"]
    assert badges.entrant({"kind": "open", **sha}) == ["hosted", "committed"]       # no source: nobody can check it
    assert badges.of(open=True, committed=True, proofs=True, hosted=True) == list(badges.ORDER)
    with pytest.raises(ValueError):
        badges.of(best=True)


def test_an_outside_bot(tmp_path, monkeypatch):
    async def test(w):
        ann, proven = w.ids["ann-bot"], set()
        w.api.proven = lambda who: {"proven": 6, "asked": 6} if who in proven else None
        w.P.bot(ann)["source"] = "https://example.com/ann"      # its author's word
        has = lambda name="ann-bot": next(r["badges"] for r in w.P.ratings()["rows"] if r["name"] == name)
        await w.ask()
        await w.games("wwwwww")
        assert has() == [] and has(P.HOUSE_BOTS["greedy"]["label"]) == ["hosted", "open"]
        proven.add(ann)
        assert has() == ["proofs"]
        proven.clear()
        assert has() == []       # the proofs' icon is lost, and the badge with it
        await w.P.commit(w.P.bot(ann), "ab" * 32)
        assert has() == []       # its games so far had none
        for _ in range(3):
            await w.go()
            await w.P.commit(w.P.bot(ann), "ab" * 32)
            await w.games("ww")
        assert has() == ["committed"]
    rated(test, tmp_path, monkeypatch)
