"""What an author says changed in a version (server/version_notes.py): the box at /bots, the header, the bot's page and the operator's."""
import json

from test_ladder import pytestmark  # noqa: F401
from test_modules import MOD, SHA, lab
from test_my_bots import ADMIN
from test_practice import ACCOUNT, L, rated
from test_rated_modules import NAME, here
import version_notes as V
from api_bots import description


def brief(rows):
    """Of version_notes.versions(), what the notes are about."""
    return [{k: v[k] for k in ("version", "name", "note")} for v in rows]


def test_words():
    b = {"notes": {"v1|": {"text": "Mine.", "at": 1}, "v2|": {"text": None, "at": 1}}}
    assert [V.called({"names": {"v1|": "First", "v2|": None}}, k, "v0") for k in ("v1|", "v2|", "v3|")] == ["First", None, "v0"]
    assert description(" a\r\n\n\n\n- b \u202e  c\u2028d ", 300, lines=True) == "a\n\n- b c\nd" and description("a\nb") == "a b"
    assert V.key({"label": "v1"}) == "v1|" and V.key({"label": None, "commitment": {"value": "sha256:ab"}}) == "|ab" and V.sealed(3) == "league:v3"
    assert [V.shown(b, k, "Header.") for k in ("v1|", "v2|", "v3|")] == ["Mine.", None, "Header."] and V.shown(b, "v3|", "Header.", silent=True) is None
    assert L.version_in({"Bot-Version": "1", "Bot-Version-Note": "x" * 300})[0]["note"] == "x" * 300 and L.version_in({"Bot-Version": "1", "Bot-Version-Note": "x" * 301})[1]


def test_a_note_changes_no_version_and_no_result(tmp_path, monkeypatch):
    async def test(w):
        ann, bots = w.ids["ann-bot"], w.api.practice.bots
        await w.ask()
        def says(label, note=None):
            w.P.said(w.P.bot(ann), {L.VERSION: label, **({L.NOTE: note} if note else {})}, True)
        for label, note in (("v1", "From the header."), ("v1", None), ("v2", None)):
            await w.go()        # its requests say nothing of a version
            says(label, note)
            await w.games("ww")
        before = json.dumps(w.P.doc["bots"][ann], sort_keys=True)
        log = lambda: {x["label"]: x["note"] for x in w.P.page("ann-bot")["log"]}
        mine = lambda: V.versions(w.P.bot(ann), w.P, None, None)
        assert log() == {"v1": "From the header.", "v2": None} and brief(mine()) == [{"version": "v2|", "name": "v2", "note": None}, {"version": "v1|", "name": "v1", "note": "From the header."}]
        await bots.note("ann-bot", "v2|", " Builds\nless \u202e infantry. ", account=ACCOUNT)
        await bots.note("ann-bot", "v1|", "Corrected.", account=ACCOUNT)
        assert log() == {"v1": "Corrected.", "v2": "Builds\nless infantry."} and {v["label"]: v["note"] for v in w.P.page("ann-bot")["versions"]} == log()
        assert json.dumps(w.P.doc["bots"][ann], sort_keys=True) == before
        # Taken away, it stays away, whatever the header says; and an account that may not write shows nothing of it.
        await bots.note("ann-bot", "v1|", None, by="operator")
        says("v1", "From the header again.")
        assert log()["v1"] is None
        await bots.unwrite(True, "operator", "77")
        says("v3", "Hello.")
        assert brief(V.versions(w.P.bot(ann), w.P, None, None, True))[0] == {"version": "v3|", "name": "v3", "note": None}
        try:
            await bots.note("ann-bot", "v2|", "No.", account=ACCOUNT)
            assert False
        except ValueError as e:
            assert "turned off" in str(e)
    rated(test, tmp_path, monkeypatch)


def test_with_a_module_and_on_the_form(tmp_path):
    async def test(w):
        s, d, _ = await w.do("71", "add", module=MOD, note="x" * 301)
        assert s == 400 and "301 characters" in d["error"] and (await w.mine("71"))["bots"] == []
        s, d, _ = await w.do("71", "add", module=MOD, note="Its first one.")
        k = f"v1|{SHA}"
        assert s == 200 and d["max_note"] == 300 and d["max_title"] == 30 and brief(d["bots"][0]["notes"]) == [{"version": k, "name": "v1", "note": "Its first one."}] and d["bots"][0]["notes"][0]["id"] == "sha256:" + SHA
        s, d, _ = await w.do("71", "note", version=k, note="<b>Its</b> first.")
        assert d["bots"][0]["notes"][0]["note"] == "<b>Its</b> first."
        assert (await w.do("71", "note", version="v9|", note="x"))[0] == 404 and (await w.do("72", "note", version=k, note="x"))[0] == 404 and (await w.do("71", "note", version=k, note=["x"]))[0] == 400
        # Without one, and when it can't be kept, the version is in all the same.
        w.host.wasm += b"2"
        async def no(*a, **kw):
            raise RuntimeError("the store")
        real, w.bots.note = w.bots.note, no
        s, d, _ = await w.do("71", "version", module={**MOD, "tag": "v2"}, note="Two.")
        w.bots.note = real
        assert s == 200 and [(v["label"], v["note"]) for v in d["bots"][0]["notes"]] == [("v2", None)]       # v1 had not been checked yet
        await w.do("71", "delete")
        assert "notes" not in next(iter(w.bots.bots.values()))
    lab(test, tmp_path)


def test_on_the_page_of_one_that_runs_here(tmp_path, monkeypatch):
    async def test(w):
        await w.games("ww")
        await w.runner.api_bots.note(NAME, f"v1|{SHA}", "Buys more Tanks.", account=ACCOUNT)
        d = w.P.page(NAME)
        assert d["versions"][0]["note"] == d["log"][0]["note"] == "Buys more Tanks."
    here(test, tmp_path, monkeypatch)


def test_the_operator_takes_one_away(tmp_path, monkeypatch):
    import test_submitted_bots as sb
    monkeypatch.setenv("OPERATOR_TWITCH_IDS", sb.ME)

    async def test(w):
        await w.do("71", "add", module=MOD, note="Rude.")
        k, bot = f"v1|{SHA}", w.bots.named("my-bot")["id"]
        assert brief((await sb.seen(w))["my-bot"]["notes"]) == [{"version": k, "name": "v1", "note": "Rude."}]
        assert (await sb.act(w, "71", "clear-note", bot, k))[0] == 404 and (await w.mine("71"))["bots"][0]["notes"][0]["note"] == "Rude."
        assert (await sb.act(w, sb.ME, "clear-note", bot, k))[0] == 200
        assert (await sb.seen(w))["my-bot"]["notes"] == [] and (await w.mine("71"))["bots"][0]["notes"][0]["note"] is None
        # A name that its author gave goes with the note; the release's tag is back in neither.
        assert (await w.do("71", "note", version=k, note="", title="Rude"))[0] == 200 and brief((await sb.seen(w))["my-bot"]["notes"]) == [{"version": k, "name": "Rude", "note": None}]
        assert (await sb.act(w, sb.ME, "clear-note", bot, k))[0] == 200 and (await sb.seen(w))["my-bot"]["notes"] == [] and (await w.mine("71"))["bots"][0]["notes"][0]["name"] is None
        # Its author can write another, until that is turned off for the account.
        assert (await w.do("71", "note", version=k, note="Kind."))[0] == 200
        await sb.act(w, sb.ME, "profile-off", bot)
        s, d, _ = await w.do("71", "note", version=k, note="Rude.")
        assert s == 403 and "notes" in d["error"]
    lab(test, tmp_path)


def test_the_history(tmp_path, monkeypatch):
    async def test(w):
        import test_profiles
        ann, bots, D = w.ids["ann-bot"], w.api.practice.bots, 86400
        p = test_profiles.made(w, w.P)
        page = lambda uid=None: p.page("ann-bot", uid)["versions"]
        row = lambda: w.P.doc["bots"][ann]
        async def play(results, label):
            for c in results:
                await w.go()
                w.P.said(w.P.bot(ann), {L.VERSION: label}, True)
                await w.games(c)
        assert page() == []
        await w.ask()
        await play("wl", "v1")
        assert [(v["label"], v["current"], v["rating"], v["games"], v["kept"]) for v in page()] == [("v1", True, None, 2, True)]        # no rating yet
        w.late[0] += D
        await play("wwwlw", "v2")
        w.late[0] += D
        last = p.page("ann-bot")["rating"]
        w.P.said(w.P.bot(ann), {L.VERSION: "v3"}, True)
        v3, v2, v1 = page()
        assert v3["current"] and (v3["rating"], v3["games"]) == (None, 0) and not v2["current"] and (v2["rating"], v2["games"]) == ([last["rating"], last["pm"]], 5) and (v1["rating"], v1["games"], v1["kept"]) == (None, 2, True)
        assert v1["at"] < v2["at"] < v3["at"] and all("key" not in v for v in page()) and all("key" not in v for v in page("88")) and [v["key"] for v in page("77")] == ["v3|", "v2|", "v1|"]
        # What an older record lacks comes from its rating history, or isn't there.
        had = {k: row()["changes"][1].pop(k) for k in ("against", "end", "start", "rated")}
        assert page()[1]["rating"] == v2["rating"] and page()[1]["games"] is None and page()[1]["kept"] is False
        hist, row()["history"] = row()["history"], []
        assert page()[1]["rating"] is None and page()[1]["kept"] is False
        row()["changes"][1].update(had)
        row()["history"] = hist
        # With unrated games among them, a version has the number that was counted from its first game on.
        row()["rated"]["games"] -= 1
        assert page()[1]["games"] == 5
        del row()["changes"][1]["rated"]
        assert page()[1]["games"] is None and page()[1]["rating"] == v2["rating"]
        row()["rated"]["games"] += 1
        # A rating from when Greedy had another is on today's scale.
        doc = json.loads(json.dumps({**w.P.doc, "greedy": L.FIXED + 700}))
        assert V.played(L.rescale(doc)["bots"][ann])["v2|"]["rating"][0] == v2["rating"][0] - 700
        # Notes: when one was written or changed, if not at the start.
        await bots.note("ann-bot", "v3|", "New.", account=ACCOUNT)
        assert page()[0]["note"] == "New." and "edited" not in page()[0] and "written" not in page()[0]
        await bots.note("ann-bot", "v1|", "Old.", account=ACCOUNT)
        assert page()[2]["note"] == "Old." and page()[2]["written"] == int(w.P.clock()) and "edited" not in page()[2]
        w.late[0] += 2 * D
        await bots.note("ann-bot", "v3|", "Newer.", account=ACCOUNT)
        assert page()[0]["edited"] == int(w.P.clock()) and "written" not in page()[0]
        await bots.note("ann-bot", "v3|", "", account=ACCOUNT)
        assert page()[0]["note"] is None and "edited" not in page()[0]
    rated(test, tmp_path, monkeypatch)


def test_the_history_of_one_that_runs_here(tmp_path, monkeypatch):
    async def test(w):
        import test_profiles
        p = test_profiles.made(w, w.P)
        (v,) = p.page(NAME)["versions"]
        assert (v["label"], v["id"], v["current"], v["source"], v["games"]) == ("v1", f"sha256:{SHA}", True, f"{MOD['repo']}/tree/{'a' * 40}", 0)
        await w.games("ww")
        (v,) = p.page(NAME)["versions"]
        assert v["games"] == 2 and v["source"] and v["name"] == "v1"
    here(test, tmp_path, monkeypatch)


def test_ours_show_only_what_everyone_could_see(tmp_path):
    import pytest
    from test_signup import ranked
    import test_profiles

    async def test(w):
        g, kept = w.g, {}
        g.doc["season"] = L.month(g.clock())
        e = {"id": "greedy", "title": "Greedy", "author": "Battle Lab", "kind": "open", "version": 1, "sha256": "a" * 64, "house": True, "note": "Private."}
        g.doc["config"]["entrants"] = [e, {**e, "id": "jakeman", "title": "JakeMan", "sha256": "c" * 64}]
        p = test_profiles.made(w, league=g, signup=w.s)
        page = lambda: p.page("greedy")["versions"]

        async def game(public):
            g.doc["serial"] = n = g.doc.get("serial", 0) + 1
            g.seen = lambda who: public
            seats = [{"kind": "open", "co": "Max", "version": e["version"], "note": "Private.", "sha256": e["sha256"]}, {"kind": "open", "co": "Andy", "version": 1, "note": "Private.", "sha256": "c" * 64}]
            q = {"id": n, "attempt": 1, "who": [L.ANCHOR, "jakeman"], "seats": seats, "map": {"name": "Field"}, "season": g.doc["season"], "round": 1}
            g.doc["queue"][str(n)] = q
            await g._rate(q, {"status": "played", "winner": 1, "day": 10})
        # v1 and v2 played before anybody could see it, v3 is new.
        for v in (1, 2):
            e.update(version=v, sha256=str(v) * 64)
            await game(False)
        e.update(version=3, sha256="3" * 64)
        d = p.page("greedy")
        (v,) = d["versions"]
        assert v["name"] is None and v["label"] is None and v["id"][-3:] == "333" and v["current"] and v["at"] is None and v["rating"] is None and v["games"] is None and not v["kept"] and v["note"] is None and d["version"] is None
        for text in (json.dumps(d), json.dumps(g.page("greedy"))):
            assert "Private" not in text and "1" * 64 not in text and "2" * 64 not in text and "v2" not in text
        # Its first game is public: that is when it began, and its games are counted. The others stay unsaid.
        await game(True)
        (v,) = page()
        assert v["at"] == g.doc["bots"][L.ANCHOR]["changes"][-1]["at"] and v["games"] == 1 and v["label"] is None
        e.update(version=4, sha256="4" * 64)
        four, three = page()
        assert (four["id"][-3:], three["id"][-3:], four["games"], three["games"], three["current"]) == ("444", "333", None, 1, False)
        # One that began out of sight, and then plays in sight: no date and no count.
        await game(False)
        await game(True)
        four = page()[0]
        assert four["at"] is None and four["games"] is None and not four["kept"]
        assert not any(k in json.dumps(p.page("greedy")["versions"]) for k in ("key", "v3", "v4", "league:"))
        # A note is one that was written for the page.
        def say(versions):
            g.doc["notes"], g.doc["names"] = g.noted({"greedy": versions})
        say({"v3": {"note": "Third."}, "4" * 64: {"note": "**Fourth.**\n- a list"}})
        assert [v["note"] for v in page()] == ["**Fourth.**\n- a list", "Third."]
        say({"v4": {"note": ""}})
        assert [v["note"] for v in page()] == [None, "Third."]
        for bad in ([], {"nobody": {"v1": "x"}}, {"greedy": {"v9": {"note": "x"}}}, {"greedy": {"v1": {"note": "x" * 301}}}, {"greedy": {"v1": {"note": 5}}}, {"greedy": {"v1": "x"}}, {"greedy": "x"},
                    {"greedy": {"v1": {}}}, {"greedy": {"v1": {"title": "x"}}}, {"greedy": {"v1": {"name": "x" * 31}}}, {"greedy": {"v3": {"name": "Same"}, "v4": {"name": "same"}}}, {"greedy": {"44444": {"name": "x"}}}):
            with pytest.raises(ValueError):
                g.noted(bad)
        # So is a name, by its ID, short or whole. One that no page lists can have both, and no page tells.
        say({"33333…33333": {"name": "Third one"}, "sha256:" + "4" * 64: {"name": "Fast start"}, "11111...11111": {"name": "Hidden one", "note": "Hidden."}})
        assert [(v["name"], v["note"]) for v in page()] == [("Fast start", None), ("Third one", "Third.")] and "Hidden" not in json.dumps([p.page("greedy"), g.page("greedy")])
        assert [(v["version"], v["id"][0], v["name"]) for v in g.ours()["greedy"]] == [("v4", "4", "Fast start"), ("v3", "3", "Third one"), ("v2", "2", None), ("v1", "1", "Hidden one")]
        say({"v4": {"name": ""}, "v3": {"name": "Fast start"}})
        assert [v["name"] for v in page()] == [None, "Fast start"]
        (v,) = p.page("jakeman")["versions"]
        assert v["current"]
        row = g.doc["bots"]["jakeman"]
        row["changes"][0].pop("public")
        assert p.page("jakeman")["versions"][0]["games"] is None
        row["changes"] = []
        (v,) = p.page("jakeman")["versions"]
        assert v["label"] is None and v["id"] == "sha256:" + "c" * 64 and v["games"] == 0
    ranked(test, tmp_path, league="1")


def test_the_chart_and_the_totals_of_ours_are_of_public_games(tmp_path):
    from test_signup import ranked
    import test_profiles

    async def test(w):
        g = w.g
        g.doc["season"] = L.month(g.clock())
        e = {"id": "jakeman", "title": "JakeMan", "author": "Somebody", "kind": "open", "version": 1, "sha256": "c" * 64, "house": True}
        g.doc["config"]["entrants"] = [e, {**e, "id": "greedy", "title": "Greedy", "sha256": "a" * 64}]
        p = test_profiles.made(w, league=g, signup=w.s)

        async def game(public, winner=1, on="Field"):
            g.doc["serial"] = n = g.doc.get("serial", 0) + 1
            g.seen = lambda who: public
            seats = [{"kind": "open", "co": "Max", "version": 1, "note": None, "sha256": "c" * 64}, {"kind": "open", "co": "Andy", "version": 1, "note": None, "sha256": "a" * 64}]
            q = {"id": n, "attempt": 1, "who": ["jakeman", L.ANCHOR], "seats": seats, "map": {"name": on}, "season": g.doc["season"], "round": 1}
            g.doc["queue"][str(n)] = q
            await g._rate(q, {"status": "played", "winner": winner, "day": 10})
        for _ in range(7):
            await game(False, on="Secret")
        row = g.doc["bots"]["jakeman"]
        row["past"] = [{"season": "2026-11", "place": 1, "of": 2, "league": "A League"}]
        # Nothing was public: no chart, no totals, no games, no season, and nothing that says so.
        d, l = p.page("jakeman"), g.page("jakeman")
        assert d["parts"] == [] and d["rating"]["games"] == 0 and d["rating"]["rating"] is not None and d["past"] == [] and "Secret" not in json.dumps([d, l])
        assert (l["history"], l["changes"], l["opponents"], l["recent"], l["games"], l["placement"], l["past"]) == ([], [], [], [], 0, None, [])
        for winner in (1, 1, 2):
            await game(True, winner)
        d, l = p.page("jakeman"), g.page("jakeman")
        assert "v1" not in json.dumps(d) and [x["me"]["n"] for x in d["parts"][0]["recent"]] == [0, 0, 0]
        (part,), a = d["parts"], d["parts"][0]["record"]["all"]
        assert (a["won"], a["lost"]) == (2, 1) and [m["name"] for m in a["by"]["map"]] == ["Field"] and a["by"]["opponent"][0]["won"] == 2 and part["record"]["since"] is None
        assert [h[3] for h in part["history"]] == [1, 2, 3, 3] and len(part["recent"]) == 3 and d["rating"]["games"] == 3 and l["opponents"][0]["won"] == 2
        assert part["history"][-1][1] == d["rating"]["rating"] and row["games"] == 10       # the rating itself is from all of them
        assert "Secret" not in json.dumps([d, l]) and not any(x in json.dumps([d, l]) for x in ('"public"', '"count"'))
        await game(False, on="Secret")
        assert p.page("jakeman")["parts"][0]["record"]["all"]["won"] == 2
        # A new season: the totals stay, the season's count starts again.
        g.doc["season"] = "2099-01"
        assert g.page("jakeman")["opponents"] == [] and p.page("jakeman")["parts"][0]["record"]["all"]["won"] == 2
        await game(True)
        assert g.page("jakeman")["opponents"][0]["won"] == 1 and p.page("jakeman")["parts"][0]["record"]["all"]["won"] == 3
        # Somebody's own bot has its whole record.
        g.doc["config"]["entrants"] = [x for x in g.doc["config"]["entrants"] if x["id"] != "jakeman"]
        assert g.facing("jakeman", {**e, "house": False})["games"] == 12
    ranked(test, tmp_path, league="1")


def test_a_version_has_the_name_its_author_gives_it(tmp_path, monkeypatch):
    async def test(w):
        import test_profiles
        ann, bots, p = w.ids["ann-bot"], w.api.practice.bots, test_profiles.made(w, w.P)
        seen = lambda b: V.versions(b, w.P, None, None)
        call = lambda k, title, note="": bots.note("ann-bot", k, note, account=ACCOUNT, title=title, seen=seen)
        names = lambda: [v["name"] for v in p.page("ann-bot")["versions"]]
        async def no(k, title, why):
            try:
                await call(k, title)
            except ValueError as e:
                assert why in str(e), e
            else:
                assert False, title
        await w.ask()
        for label in ("v1", "v2"):
            await w.go()
            w.P.said(w.P.bot(ann), {L.VERSION: label}, True)
            await w.games("ww")
            w.late[0] += 86400
        before = json.dumps(w.P.doc["bots"][ann], sort_keys=True)
        assert names() == ["v2", "v1"]
        await call("v1|", "  Fast \u202e start ", "**Quick.**")
        assert names() == ["v2", "Fast start"] and w.P.bot(ann)["names"] == {"v1|": "Fast start"} and [v["label"] for v in p.page("ann-bot")["versions"]] == ["v2", "v1"]
        await no("v2|", "FAST START", "Another version of ann-bot is called FAST START.")
        await no("v2|", "x" * 31, "31 characters")
        # A new name leaves the note as it was, with its date; without one (an older page), the name stays.
        at = w.P.bot(ann)["notes"]["v1|"]
        await call("v1|", "Opening", "**Quick.**")
        assert names() == ["v2", "Opening"] and w.P.bot(ann)["notes"]["v1|"] == at and "v2|" not in w.P.bot(ann)["notes"]
        await call("v1|", None, "Quick.")
        assert names() == ["v2", "Opening"]
        # Without a name, it's what it was: here the version its bot reported.
        await call("v1|", "")
        assert names() == ["v2", None] and p.page("ann-bot")["versions"][1]["label"] == "v1" and json.dumps(w.P.doc["bots"][ann], sort_keys=True) == before
        # Every part of the page points at the same list.
        (part,) = p.page("ann-bot")["parts"]
        assert [x["n"] for x in part["changes"]] == [1, 0] and [x["n"] for x in part["record"]["versions"]] == [0, 1] and [g["me"]["n"] for g in part["recent"]] == [0, 0, 1, 1] and '"key"' not in json.dumps(part)
    rated(test, tmp_path, monkeypatch)


def test_the_same_tag_with_another_file_is_another_version(tmp_path, monkeypatch):
    async def test(w):
        import test_profiles
        p, mods = test_profiles.made(w, w.P), w.m
        await w.games("ww")
        (one,) = p.page(NAME)["versions"]
        first = json.dumps(next(iter(mods.doc["subs"].values())), sort_keys=True)
        await w.version("v1", w.host.wasm + b"2")
        two = p.page(NAME)["versions"]
        assert [(v["name"], v["current"]) for v in two] == [("v1", True), ("v1", False)] and two[0]["id"] != two[1]["id"] == one["id"] and two[1]["games"] == 2 and two[0]["games"] == 0
        assert {k: v for k, v in two[1].items() if k != "current"} == {k: v for k, v in one.items() if k != "current"} and json.dumps(next(iter(mods.doc["subs"].values())), sort_keys=True) == first
        # Each can be changed though the other has that name too; only another name has to be new.
        bots, seen = w.runner.api_bots, lambda b: V.versions(b, w.P, mods, None)
        k = V.key({"label": "v1", "commitment": {"value": two[1]["id"]}})
        await bots.note(NAME, k, "The first v1.", account=ACCOUNT, title="v1", seen=seen)
        assert [(v["name"], v["note"]) for v in p.page(NAME)["versions"]] == [("v1", None), ("v1", "The first v1.")]
        # A new name, or none, changes nothing of what was submitted.
        await bots.note(NAME, k, "", account=ACCOUNT, title="", seen=seen)
        v = p.page(NAME)["versions"][1]
        assert (v["name"], v["label"]) == (None, "v1") and json.dumps(next(iter(mods.doc["subs"].values())), sort_keys=True) == first
    here(test, tmp_path, monkeypatch)


def test_slurs_are_refused_as_in_a_description(tmp_path, monkeypatch):
    import api_bots
    monkeypatch.setattr(api_bots, "SLURS", {api_bots._mark(api_bots.skeleton("badword"))})

    async def test(w):
        for note in ("It's a badword.", "- **bad**word", "B4dWord"):
            s, d, _ = await w.do("71", "add", module=MOD, note=note)
            assert (s, d["error"]) == (400, "Write the note in other words."), note
        assert (await w.mine("71"))["bots"] == []
        await w.do("71", "add", module=MOD)
        k = f"v1|{SHA}"
        s, d, _ = await w.do("71", "note", version=k, note="Fine.", title="Badword 2")
        assert (s, d["error"]) == (400, "Write the name in other words.")
        v = (await w.mine("71"))["bots"][0]["notes"][0]
        assert (v["name"], v["note"]) == ("v1", None)
    lab(test, tmp_path)


def test_a_version_from_before_licenses_were_read_still_shows(tmp_path, monkeypatch):
    import test_submitted_bots as sb
    monkeypatch.setenv("OPERATOR_TWITCH_IDS", sb.ME)

    def old(mods):
        for s in mods.doc["subs"].values():
            assert s.pop("found", None) and s["commit"] and s["license"]

    async def page(w):
        import test_profiles
        old(w.m)
        (v,) = test_profiles.made(w, w.P).page(NAME)["versions"]
        assert (v["name"], v["id"], v["source"]) == ("v1", f"sha256:{SHA}", f"{MOD['repo']}/tree/{'a' * 40}")
    here(page, tmp_path / "page", monkeypatch)

    async def lists(w):
        await w.do("71", "add", module=MOD)
        old(w.m if hasattr(w, "m") else w.runner.modules)
        b = (await w.mine("71"))["bots"][0]
        assert b["notes"][0]["name"] == "v1" and b["module"]["last"]["license"] == "MIT"
        v = (await sb.seen(w))["my-bot"]["versions"][0]
        assert (v["tag"], v["license"], v["found"]) == ("v1", "MIT", None)
    lab(lists, tmp_path / "lists")


def test_the_operator_names_our_versions(tmp_path):
    from aiohttp import web
    from aiohttp.test_utils import TestClient, TestServer
    from test_signup import G, ranked

    async def test(w):
        e = {"id": "greedy", "title": "Greedy", "author": "Battle Lab", "kind": "open", "version": 1, "sha256": "7" * 59 + "a1ef4", "house": True}
        w.g.doc["config"]["entrants"] = [e]
        app = web.Application()
        G.routes(app, w.g, worker_token=ADMIN)
        async with TestClient(TestServer(app), headers={"Authorization": f"Bearer {ADMIN}"}) as c:
            async def post(body):
                async with c.post("/league/admin", json=body) as r:
                    return r.status, await r.json()
            s, d = await post({"versions": {"greedy": {"77777…a1ef4": {"name": "First one", "note": "Buys **Infantry**."}}}})
            assert s == 200 and d["versions"] == {"greedy": [{"version": "v1", "id": e["sha256"], "at": None, "name": "First one", "note": "Buys **Infantry**."}]} and d["config"]["entrants"] == [e]
            s, d = await post({"notes": {"greedy": {"v1": "As before."}}})
            assert s == 200 and [(v["name"], v["note"]) for v in d["versions"]["greedy"]] == [("First one", "As before.")]
            for bad in ({"notes": {"greedy": "x"}}, {"notes": []}, {"notes": {"greedy": {"v1": "x"}}, "versions": {"greedy": {"v1": {"name": "x"}}}}, {"versions": {"greedy": {"v2": {"name": "x"}}}}):
                s, d = await post(bad)
                assert s == 400 and d["error"], bad
            async with c.get("/league/admin") as r:
                assert (await r.json())["versions"]["greedy"][0]["name"] == "First one"
        kept = json.loads(w.p.store.read(w.g.dir + ".json"))
        assert kept["names"] == {"greedy": {"league:v1": "First one"}} and kept["notes"]["greedy"]["league:v1"]["text"] == "As before."
    ranked(test, tmp_path, league="1")
