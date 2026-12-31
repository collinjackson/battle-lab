"""Practice games (server/practice.py): only against ours, counted by version and opponent, off by default. The world is test_ladder.py's."""
import json

from test_ladder import ADMIN, JAN, L, pytestmark, world  # noqa: F401
import bot_api
import playtest as pt
import practice as PR

GREEDY = L.ANCHOR
ONE = {"pool": [7], "ours": [{"bot": "greedy"}]}


def practice(test, tmp_path, monkeypatch, bots=("ann-bot",), on="1", config=ONE, join=True, ladder="0"):
    async def go(w):
        w.P.doc["config"].update(sets=10, **config)
        if join:
            for name in bots:
                await w.change("practice", name, "test", on=True)

        async def tick():
            await w.online()
            await w.P.tick()
        w.go = tick
        await test(w)
    world(go, tmp_path, monkeypatch, bots=bots, on=ladder, practice=on, join=False)


def test_a_months_money_is_shared_out_by_the_day():
    day = 86400
    first = JAN - 9 * day       # January 1, noon
    assert PR.paced(0, 5, first) and PR.paced(0.16, 5, first) and not PR.paced(0.17, 5, first)
    assert not PR.paced(2.5, 5, first + 14 * day) and PR.paced(2.5, 5, first + 15 * day) and not PR.paced(5, 5, first + 30 * day)


def test_off_by_default(tmp_path, monkeypatch):
    async def test(w):
        assert PR.OPEN == "0"
        await w.go()
        assert w.p.recs == {} and w.p.store.read("playtest/practice.json") is None and (await w.get("/playtest/api/practice/ann-bot.json"))[0] == 404
        assert "practice" not in await w.bots["ann-bot"].ok("GET", "/me") and w.P.limits() is None and w.P.mine(w.P.bot(w.ids["ann-bot"])) is None
    practice(test, tmp_path, monkeypatch, on="0")


def test_results_by_version_and_opponent(tmp_path, monkeypatch):
    async def test(w):
        ann = w.ids["ann-bot"]
        for n, label in ((1, "v1"), (3, "v2")):
            for _ in range(n):
                await w.go()
                for who in w.ids.values():
                    w.P.said(w.P.bot(who), {L.VERSION: label, L.NOTE: "Buys less."}, True)
                assert all(rec["ladder"]["practice"] and sum(map(L.ours, rec["ladder"]["who"])) == 1 for rec in w.p.recs.values()) and len(w.p.recs) == 2      # never one another
                await w.win(ann)
                await w.P._settle()
        d = (await w.get("/playtest/api/practice/ANN-bot.json"))[1]
        assert [(v["label"], v["games"], v["note"]) for v in d["versions"]] == [("v2", 6, "Buys less."), ("v1", 2, "Buys less.")]
        for v in d["versions"]:
            assert sum(x["won"] for x in v["against"]) == v["games"] and all(x["lost"] == x["drawn"] == x["unfinished"] == 0 for x in v["against"])
        assert {x["name"] for v in d["versions"] for x in v["against"]} == {"Greedy", "FlakBot 53", "Counterpoint"}
        assert d["on"] and d["games"] == 8 and len(d["recent"]) == 8 and not {"rating", "league", "pm"} & set(d) and ann not in json.dumps(d)
        assert w.P.mine(w.P.bot(ann)) == {"on": True, "today": 8, "games": 8, "version": "v2"} and (await w.bots["ann-bot"].ok("GET", "/me"))["practice"]["on"]
        await w.go()
        assert w.p.recs == {}       # its games for the day are played
        assert w.L.doc["bots"] == {} and w.p.store.read("playtest/ladder.json") is None and w.p.store.read("playtest/practice.json")
    practice(test, tmp_path, monkeypatch, bots=("ann-bot", "bob-bot"), config={"pool": [7], "per_day": 8, "ours": [{"bot": b} for b in ("greedy", "commanderwars-counterpoint", "search")]})


def test_a_bot_that_leaves_neither_wins_nor_loses(tmp_path, monkeypatch):
    async def test(w):
        await w.go()
        job = await w.claim()
        w.late[0] += bot_api.GONE_S + 1
        await w.p.give_up(job["id"], job["n"], "ann-bot")
        await w.P.tick()
        await w.P.tick()
        assert w.p.recs == {} and w.P.today(w.ids["ann-bot"]) == 1      # the other game isn't played
        d = (await w.get("/playtest/api/practice/ann-bot.json"))[1]
        assert d["versions"][0]["against"] == [{"name": "Greedy", "won": 0, "drawn": 0, "lost": 0, "unfinished": 1}] and d["recent"][0]["left"] and d["recent"][0]["winner"] is None and d["state"] != "up"
    practice(test, tmp_path, monkeypatch)


def test_the_switch(tmp_path, monkeypatch):
    async def test(w):
        await w.go()
        job = await w.claim()
        await w.change("practice", "ann-bot", "test", on=False)
        await w.go()
        await w.play(job, w.P.seats(w.p.get(job["id"]), job["n"]).index(GREEDY) + 1)
        await w.go()
        d = (await w.get("/playtest/api/practice/ann-bot.json"))[1]
        assert w.p.recs == {} and not d["on"] and d["versions"][0]["against"][0]["lost"] == 1       # its page stays
        await w.change("hide", "ann-bot", "test")
        assert (await w.get("/playtest/api/practice/ann-bot.json"))[0] == 404
    practice(test, tmp_path, monkeypatch)


def test_money(tmp_path, monkeypatch):
    async def test(w):
        monkeypatch.setattr(w.p.cloud, "ladder_usd", lambda: pt.LADDER_USD * 10 / 31)       # January 10: all of its share so far
        await w.go()
        assert w.p.recs == {}
        w.late[0] += 86400
        await w.go()
        assert len(w.p.recs) == 1
        assert await w.claim("offline") is None and await w.claim("stream") is None
        w.P.on = False
        assert await w.claim() is None      # switched off: what waits isn't played
    practice(test, tmp_path, monkeypatch)


def test_beside_a_ladder(tmp_path, monkeypatch):
    async def test(w):
        await w.change("ladder", "ann-bot", "test", on=True)
        w.L.doc["config"].update(pool=[7], ours=[{"bot": "greedy"}])
        for _ in range(2):
            await w.online()
            await w.L.tick()
            await w.P.tick()
            await w.win(w.ids["ann-bot"])
        await w.L._settle()
        await w.P._settle()
        n = [x.doc["bots"][w.ids["ann-bot"]]["games"] for x in (w.L, w.P)]
        assert min(n) >= 2 and n[0] == len(w.L.doc["games"]) and w.L.doc["bots"][w.ids["ann-bot"]]["r"] > 1500
    practice(test, tmp_path, monkeypatch, ladder="1")


def test_the_operators_route_and_a_trial(tmp_path, monkeypatch):
    async def test(w):
        assert (await w.get("/playtest/admin/practice"))[0] == 401 and (await w.get("/playtest/api/practice/ann-bot.json"))[0] == 404 and w.P.limits() is None
        auth = {"Authorization": f"Bearer {ADMIN}"}
        async with w.http.get(w.root + "/playtest/api/practice/ann-bot.json", headers=auth) as r:
            assert r.status == 200
        for body, status in (({"per_day": 4}, 200), ({"leagues": ["C"]}, 400), ({"ours": [{"bot": "nobody"}]}, 400)):
            async with w.http.post(w.root + "/playtest/admin/practice", headers=auth, json=body) as r:
                assert r.status == status, body
        assert w.P.config["per_day"] == 4 and w.p.store.read("playtest/practice.json") is None and w.p.store.read("playtest/practice-trial.json")
        await w.go()
        w.P.load()
        assert len(w.P.doc["sets"]) == 1 and w.P.config["per_day"] == 4      # a restart in the middle of a set
        await w.win(w.ids["ann-bot"])
        await w.P._settle()
        assert w.P.doc["bots"][w.ids["ann-bot"]]["games"] == 2
    practice(test, tmp_path, monkeypatch, on="trial")


def test_a_requested_playtest_never_waits_for_practice(tmp_path, monkeypatch):
    async def test(w):
        ann = w.ids["ann-bot"]
        async def ask():
            rec, err = await w.p.create({"id": "operator", "login": "t"}, "test", {"map": "7", "bots": ["greedy", "ann-bot"], "games": 2, "cos": ["Andy", "Max"]})
            assert err is None, err
            return rec["id"]
        await w.go()
        job = await w.claim()
        held = w.p.playing("ann-bot")
        assert job and held and w.reg.used_today("ann-bot") == 0       # none of the games people can ask for
        pid = await ask()
        if w.p.at_once(w.reg.get("ann-bot")) > held:
            assert (await w.claim())["id"] == pid                      # asked for later, played first
        await w.go()
        assert job["id"] not in w.p.recs and w.p.playing("ann-bot") <= 1
        assert (await w.p.outside_act(job["id"], job["n"], {"state": {}}))[1] == "no such game"        # its worker stops
        await w.claim()
        await w.go()
        assert set(w.p.recs) == {pid} and w.P.today(ann) == 0 and not (w.P.doc["bots"][ann]["games"])   # nothing counted, and none begun beside it
        await w.p.cancel(pid)
        await w.go()
        assert len(w.p.recs) == 1 and next(iter(w.p.recs.values()))["ladder"]["practice"]
        # Cloud Run is full: the same, for a playtest without the bot.
        job = await w.claim()
        monkeypatch.setattr(pt, "CLOUD_MAX", w.p.cloud.in_flight())
        rec, err = await w.p.create({"id": "operator", "login": "t"}, "test", {"map": "7", "bots": ["greedy", "greedy"], "games": 2, "cos": ["Andy", "Max"]})
        assert err is None, err
        await w.go()
        assert job["id"] not in w.p.recs and set(w.p.recs) == {rec["id"]}
    practice(test, tmp_path, monkeypatch)
