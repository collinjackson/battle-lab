"""Rated games between two authors' bots (server/practice.py, the setting "authors"). The world is test_practice.py's: ann-bot and ann-two are one account's, bob-bot another's."""
import copy, json
from types import SimpleNamespace

import pytest

from test_ladder import ADMIN, L, pytestmark  # noqa: F401
from test_practice import ALL, rated
import league_needs as N
import practice as PR

BOB, DAY = {"id": "88", "login": "bob"}, 86400
GREEDY, CP, SEARCH = (L.OURS + v for v in ("greedy", "commanderwars-counterpoint", "search"))


def pairs(test, tmp_path, monkeypatch, games=10, on=True, **config):
    """Both bots have a rating, from as many games against ours."""
    async def go(w):
        w.ann, w.bob = w.ids["ann-bot"], w.ids["bob-bot"]
        await w.ask()
        await w.change("practice", "bob-bot", None, on=True, rated=True, account=BOB)
        w.P.doc["config"]["authors"] = on
        w.rated = lambda who: w.P.doc["bots"][who]["rated"]
        w.r = lambda who: round(w.rated(who)["r"], 3)

        async def seed(who, n=games):
            for k in range(n):
                await w.P._count_rated(who, (GREEDY, CP, SEARCH)[k % 3], 2 * (k % 2), False)
            w.P.row(who)["met"] = [[GREEDY, int(w.P.clock()) - 5 * 3600]]
        w.seed = seed

        async def between():
            """The pair of the two that is waiting, or None."""
            return next((r for r in w.p.recs.values() if r["status"] in ("queued", "running") and set(r["ladder"]["who"]) == {w.ann, w.bob}), None)
        w.between = between
        for who in (w.ann, w.bob):
            await seed(who)
        await test(w)
    rated(go, tmp_path, monkeypatch, config={**ALL, "per_day": 12, **config})


def test_off_until_the_operator_says_so(tmp_path, monkeypatch):
    async def test(w):
        assert PR.CONFIG["authors"] is False
        await w.go()
        assert len(w.p.recs) == 2 and all(sum(map(L.ours, r["ladder"]["who"])) == 1 for r in w.p.recs.values())
        auth = {"Authorization": f"Bearer {ADMIN}"}
        for body, status in (({"authors": 1}, 400), ({"authors": True}, 200)):
            async with w.http.post(w.root + "/playtest/admin/practice", headers=auth, json=body) as r:
                assert r.status == status and (status != 200 or (await r.json())["config"]["authors"] is True)
        w.P.load()
        assert w.P.config["authors"] is True
    pairs(test, tmp_path, monkeypatch, on=False)


def test_a_game_moves_both_and_is_shown_once(tmp_path, monkeypatch):
    async def test(w):
        before = {who: (w.r(who), w.rated(who)["rd"]) for who in (w.ann, w.bob)}
        assert before[w.ann] == before[w.bob]
        await w.go()
        assert len(w.p.recs) == 1 and (rec := await w.between()) and rec["ladder"]["rated"] and {rec["outside"]["name"], rec["outside2"]["name"]} == {"ann-bot", "bob-bot"}
        assert w.P.today(w.ann) == w.P.today(w.bob) == 2 and w.P.doc["bots"][w.ann]["met"][-1][0] == w.bob and w.P.doc["bots"][w.bob]["met"][-1][0] == w.ann
        await w.win(w.ann)
        await w.P._settle()
        assert w.r(w.ann) > before[w.ann][0] and w.r(w.bob) < before[w.bob][0] and abs(w.r(w.ann) + w.r(w.bob) - 2 * before[w.ann][0]) < 20
        assert all(w.rated(x)["rd"] < before[x][1] and w.rated(x)["games"] == 12 for x in (w.ann, w.bob))
        (a, b, n), = w.P.doc["results"]
        assert {PR.bot_of(a), PR.bot_of(b)} == {w.ann, w.bob} and sorted(n) == [0, 0, 2] and not any(not L.ours(y) for x in (w.ann, w.bob) for _, y, _ in w.rated(x)["results"])
        one, two = [(await w.get(f"/playtest/api/practice/{name}.json"))[1] for name in ("ann-bot", "bob-bot")]
        assert one["versions"][0]["against"] == [{"name": "bob-bot", "won": 2, "drawn": 0, "lost": 0, "unfinished": 0}] and two["versions"][0]["against"][0]["lost"] == 2 and two["versions"][0]["against"][0]["name"] == "ann-bot"
        assert one["recent"] == two["recent"] and len(one["recent"]) == 2 and w.ann not in json.dumps([one, two]) and w.bob not in json.dumps([one, two])
        g = w.P.doc["bots"][w.ann]["recent"][0]
        i = [x["who"] for x in g["seats"]].index(w.ann)
        assert g["rated"][i][1] > g["rated"][i][0] and g["rated"][1 - i][1] < g["rated"][1 - i][0]
        for who in (w.ann, w.bob):
            assert w.P.doc["bots"][who]["history"][-1][3] == 12 and w.P.doc["bots"][who]["games"] == 2
    pairs(test, tmp_path, monkeypatch)


def test_who_may_meet(tmp_path, monkeypatch):
    async def test(w):
        P, ann, bob = w.P, lambda: w.P.bot(w.ann), lambda: w.P.bot(w.bob)
        await w.online()
        assert P._authors(ann()) == [w.bob] and P._authors(bob()) == [w.ann] and GREEDY in P.free(ann())
        rated_ = w.rated(w.bob)
        rated_["games"] = L.PLACEMENT - 1       # one on its way to a rating is offered to nobody, and may meet one that has it
        assert P._authors(ann()) == [] and P._authors(bob()) == [w.ann]
        rated_["games"] = 10
        assert w.ids["ann-two"] not in P.free(ann())
        P.same_owner = lambda a, b: True
        assert P._authors(ann()) == []
        del P.same_owner
        P.row(w.bob)["met"].append([w.ann, int(P.clock())])      # the other's last was this one
        assert P._authors(ann()) == [] and GREEDY in P.free(ann())
        P.row(w.bob)["met"].append([GREEDY, int(P.clock()) + 1])
        assert P._authors(ann()) == [w.bob]
        P._count(w.bob, 11)
        assert P._authors(ann()) == []      # two more would be past its day
        P._count(w.bob, -11)
        rec, err = await w.p.create({"id": "operator", "login": "t"}, "test", {"map": "7", "bots": ["greedy", "bob-bot"], "games": 2, "cos": ["Andy", "Max"]})
        assert not err and P._authors(ann()) == []       # somebody asked for it
        await w.p.cancel(rec["id"])
        assert P._authors(ann()) == [w.bob] and P._authors({**ann(), "module": {"x": 1}}) == []
        await w.change("practice", "bob-bot", None, on=False, account=BOB)
        assert P._authors(ann()) == []
    pairs(test, tmp_path, monkeypatch)


def test_never_twice_running_and_ours_in_between(tmp_path, monkeypatch):
    async def test(w):
        seen = []
        for _ in range(4):
            await w.go()
            seen.append(bool(await w.between()))
            await w.win(w.ann)
            await w.P._settle()
            w.late[0] += 60
        assert seen == [True, False, True, False]
        # With an opponent of its strength always there, it still gets the games against ours that leagues ask for.
        P, b = w.P, w.P.bot(w.ann)
        rows = lambda them: P._rows(b, them)
        P.row(w.ann)["met"] = [["someone", 1]]
        ours = P._against_ours(w.rated(w.ann))
        assert ours >= N.OURS and P._choose(b, rows([w.bob, GREEDY]), [w.bob, GREEDY]) == min((w.bob, GREEDY), key=lambda x: abs(rows([w.bob, GREEDY])[x]["r"] - w.r(w.ann)))
        w.rated(w.ann)["results"] = w.rated(w.ann)["results"][:1]
        assert P._against_ours(w.rated(w.ann)) < N.OURS and P._choose(b, rows([w.bob, GREEDY]), [w.bob, GREEDY]) == GREEDY
    pairs(test, tmp_path, monkeypatch, per_day=40)


def test_placement_meets_the_strongest_of_everyone(tmp_path, monkeypatch):
    async def test(w):
        P, b = w.P, w.P.bot(w.ann)
        x = w.rated(w.ann)
        x.update(games=2, results=[["a#0", CP, [2, 0, 0]]])
        P.row(w.ann)["met"] = [[CP, 1]]
        w.rated(w.bob)["r"] = 2000.0
        them = [w.bob, *P.ours()]
        assert P._choose(b, P._rows(b, them), them) == w.bob
        P.doc["results"] = [["a#0".replace("a", w.ann), w.bob + "#0", [2, 0, 0]]]      # then it won both against that one
        P.row(w.ann)["met"] = [[w.bob, 2]]
        assert P._swept(w.ann, w.bob) and not P._swept(w.bob, w.ann) and P._choose(b, P._rows(b, them), them) == SEARCH
    pairs(test, tmp_path, monkeypatch)


@pytest.mark.parametrize("both", (False, True))
def test_a_bot_that_leaves_loses_and_the_other_wins(tmp_path, monkeypatch, both):
    async def test(w):
        before = w.r(w.ann), w.r(w.bob)
        await w.go()
        job = await w.claim()
        rec = w.p.get(job["id"])
        s = rec["slots"][job["n"]]
        silent = {"bob-bot", "ann-bot"} if both else {"bob-bot"}
        monkeypatch.setattr(w.api, "gone", lambda name: name in silent)
        monkeypatch.setattr(w.api, "silent", lambda name: 10 ** 6 if name in silent else 0)
        await w.p.give_up(job["id"], job["n"], "bob-bot")
        assert s.get("gone") == (None if both else w.bob)
        await w.P.tick()
        if both:
            assert (w.r(w.ann), w.r(w.bob)) == before and w.P.doc["results"] == []
            return
        assert w.r(w.ann) > before[0] and w.r(w.bob) < before[1]
        a, b = (w.P.doc["bots"][x]["recent"][0] for x in (w.ann, w.bob))
        assert a == b and a["left"] and a["gone"] == w.bob and a["seats"][a["winner"] - 1]["who"] == w.ann
        await w.P.tick()
        assert w.P.today(w.bob) == w.P.today(w.ann) == 3      # the other game wasn't played, and doesn't use up their day; now each has a pair with one of ours
        for who, other in ((w.ann, w.bob), (w.bob, w.ann)):
            assert w.P.doc["bots"][who]["met"][-2][0] == other and L.ours(w.P.doc["bots"][who]["met"][-1][0])
        t = lambda who: next(iter(w.P.doc["bots"][who]["tally"]["versions"].values()))["lost"]
        assert t(w.ann) == {} and t(w.bob) == {"left": 1}
    pairs(test, tmp_path, monkeypatch)


def test_turned_off_in_the_middle_keeps_every_result(tmp_path, monkeypatch):
    async def test(w):
        await w.go()
        await w.play(await w.claim(), 1)
        w.P.config["authors"] = False
        await w.win(w.ann)
        await w.P._settle()
        assert sum(sum(n) for _, _, n in w.P.doc["results"]) == 2 and w.rated(w.ann)["games"] == 12
        had = copy.deepcopy({x: w.rated(x) for x in (w.ann, w.bob)})
        await w.P.tick()
        assert not await w.between()
        await w.P._save()
        for x in (w.ann, w.bob):        # an older relay worked them out without these games
            w.P.doc["bots"][x]["rated"]["r"] = 1.0
        await w.P._save()
        w.P.load()
        w.P.fitted = False
        await w.P._moved()
        for x in (w.ann, w.bob):
            assert w.rated(x)["r"] == pytest.approx(had[x]["r"], abs=0.01) and w.rated(x)["rd"] == pytest.approx(had[x]["rd"], abs=0.01)
    pairs(test, tmp_path, monkeypatch)


def test_nobody_else_moves(tmp_path, monkeypatch):
    """A bot without such games is rated as it was before there were any, and one that nobody linked to it played is no business of its."""
    async def test(w):
        P, old = w.P, {}
        for x in (w.ann, w.bob):
            y = copy.deepcopy(w.rated(x))
            P._refit(y, P.anchors())
            old[x] = y["r"], y["rd"]
        P._fit({w.ann}, P.anchors())
        assert (w.rated(w.ann)["r"], w.rated(w.ann)["rd"]) == old[w.ann] and P._group(w.ann) == {w.ann}
        P._fit({w.ann, w.bob}, P.anchors())       # together, but with no game between them
        for x in (w.ann, w.bob):
            assert (w.rated(x)["r"], w.rated(x)["rd"]) == pytest.approx(old[x], abs=0.01)
        two = w.ids["ann-two"]
        await w.seed(two, 7)
        third = w.r(two)
        await P._count_game([(w.ann, w.bob, 0, False), (w.bob, w.ann, 2, False)], 1)
        assert w.r(two) == third and P._group(two) == {two} and P._group(w.ann) == {w.ann, w.bob}
        await P._count_game([(w.ann, w.bob, 1, False), (w.bob, w.ann, 1, False)], 1)      # a draw says nothing
        assert w.rated(w.ann)["games"] == 11
    pairs(test, tmp_path, monkeypatch)


def test_repeats_count_for_less_and_old_stretches_fold(tmp_path, monkeypatch):
    async def test(w):
        P, now = w.P, int(w.P.clock())
        for at in (now, now + 1, now + 2):
            for _ in range(2):
                await P._count_game([(w.ann, w.bob, 0, False), (w.bob, w.ann, 2, False)], at)
        (_, _, n), = P.doc["results"]
        assert sum(n) == pytest.approx(2 * (1 + 1 / 2 + 1 / 3), abs=0.001) and w.rated(w.ann)["games"] == 16
        for k in range(9):        # versions come and go: the oldest stretches become one, and no game is lost
            w.late[0] += 10 * DAY
            await P._count_game([(w.ann, w.bob, 2 * (k % 2), True), (w.bob, w.ann, 2 - 2 * (k % 2), k % 3 == 0)], int(P.clock()))
        nodes = {s["node"] for x in (w.ann, w.bob) for s in w.rated(x)["stretches"]}
        assert {y for a, b, _ in P.doc["results"] for y in (a, b)} <= nodes and len(w.rated(w.ann)["stretches"]) == L.KEPT_STRETCHES
        assert sum(sum(n) for _, _, n in P.doc["results"]) == pytest.approx(2 * (1 + 1 / 2 + 1 / 3) + 9, abs=0.01)
        assert P._against_ours(w.rated(w.ann)) == 10 and all(a in nodes for a, _, _ in w.rated(w.ann)["results"])
    pairs(test, tmp_path, monkeypatch)


def test_under_a_commitment(tmp_path, monkeypatch):
    async def test(w):
        await w.P._count_game([(w.ann, w.bob, 0, False, True, False), (w.bob, w.ann, 2, False, False, False)], 1)
        y = w.rated(w.ann)["committed"]
        assert y["games"] == 1 and y["results"][0][1] == w.bob and y["r"] > w.r(w.bob) and "committed" not in w.rated(w.bob)
        assert len(w.P.doc["results"]) == 1 and w.P._against_ours(w.rated(w.ann)) == 10
        await w.P._moved()
    pairs(test, tmp_path, monkeypatch)


def test_they_dont_wait_for_the_hourly_pair(tmp_path, monkeypatch):
    async def test(w):
        w.api.league = SimpleNamespace(config={"always": True, "inactive_days": 14, "active_games": 10}, counts=False, public_on=False, games_on=False, doc={"bots": {}}, entrants=lambda: {}, listed=lambda: [], signup=None)
        P, now = w.P, int(w.P.clock())
        await w.online()
        for who in (w.ann, w.bob):
            P.row(who)["met"] = [[GREEDY, now - 60]]
        assert P.free(P.bot(w.ann)) == [] and not P.ready(P.bot(w.ann))     # each has just played: later, against anyone
        with pytest.MonkeyPatch.context() as m:
            m.setattr(P, "_rests", lambda b: b["id"] == w.bob)
            assert P.free(P.bot(w.ann)) == [] and not P.ready(P.bot(w.ann))     # nor is it drawn by another
        P.row(w.ann)["met"], P.row(w.bob)["met"] = [[GREEDY, now - 4 * 3600]], [[GREEDY, now - 4 * 3600]]
        monkeypatch.setattr(P, "_met", lambda who, ours=False, was=P._met: now - 60 if ours else was(who))        # the hour's pair against ours is taken
        assert P._spread(P.bot(w.ann)) and P.free(P.bot(w.ann)) == [w.bob] and P.ready(P.bot(w.ann))
        P.config["authors"] = False
        assert not P.ready(P.bot(w.ann))
        P.config["authors"] = True
        for who, other in ((w.ann, w.bob), (w.bob, w.ann)):       # just met: now it waits for one of ours
            P.row(who)["met"].append([other, now])
        assert P.free(P.bot(w.ann)) == [] and not P.ready(P.bot(w.ann))
        w.late[0] += 3 * 3600 + 1
        await w.online()
        assert GREEDY in P.free(P.bot(w.ann)) and P.ready(P.bot(w.ann))
    pairs(test, tmp_path, monkeypatch)


def test_higher_leagues_ask_for_games_against_ours():
    f = N.facts(committed=True, games=30, ours=7)
    assert N.missing("B League", f) == ["3 more rated games against Battle Lab’s bots"] and N.may("C League", f) and N.may("B League", {**f, "ours": N.OURS})
    assert N.facts(run=True)["ours"] >= N.OURS      # those that we run have all theirs refereed
