import asyncio, json, os, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import tournament_feed as tf  # noqa: E402

CO_TIERS = {"T0": ["Z0"], "T1": ["A1"], "T2": ["B2", "C2"], "T3": ["D3"], "T4": ["E4"]}


class Store:
    def __init__(self):
        self.files = {}

    def read(self, name):
        return self.files.get(name)

    def write(self, name, text):
        self.files[name] = text

    def list(self, prefix):
        return [n for n in self.files if n.startswith(prefix)]


class FakeTournaments:
    """The parts of tournament.Tournaments the feed uses, with its document's shape."""
    def __init__(self, announce=True):
        self.defn = {"name": "Winter RR", "announce": announce}
        self.viewed = {}
        self.games = [
            {"key": "ann|bo", "players": ["ann", "bo"], "first": "ann", "tier": "T2",
             "map": {"id": 5, "name": "Some Map", "url": "https://awbw.amarriner.com/prevmaps.php?maps_id=5"}, "status": "unset"},
            {"key": "bo|cy", "players": ["bo", "cy"], "first": "cy", "tier": "T4",
             "map": {"id": 6, "name": "Other Map", "url": "https://awbw.amarriner.com/prevmaps.php?maps_id=6"}, "status": "unset"},
        ]
        self.pw = {"ann|bo": "pw-secret-1", "bo|cy": "pw-secret-2"}
        self.doc_calls = 0

    def slugs(self):
        return ["winter"]

    def definition(self, slug):
        return self.defn if slug == "winter" else None

    def passwords(self, slug):
        return dict(self.pw)

    def doc(self, slug):
        self.doc_calls += 1
        self.viewed[slug] = 12345     # what the real doc() does: counts as a view
        rows = [{"rank": 1, "name": "ann", "wins": sum(g.get("winner") == "ann" for g in self.games), "losses": 0,
                 "draws": 0, "left": 0, "win_days": 0, "h2h": 0}]
        return {"slug": slug, "name": "Winter RR", "games": [dict(g) for g in self.games], "co_tiers": CO_TIERS,
                "rules": {"funds": 2000, "fog": False}, "standings": rows}

    def link(self, key, gid):
        g = next(g for g in self.games if g["key"] == key)
        g.update({"awbw": gid, "awbw_url": f"https://awbw.amarriner.com/game.php?games_id={gid}",
                  "replay_url": f"/spectate?awbw={gid}", "status": "pending"})

    def finish(self, key, winner, days):
        g = next(g for g in self.games if g["key"] == key)
        g.update({"winner": winner, "days": days, "status": "finished"})


def make(announce=True):
    sent = []

    async def post(url, headers, body):
        assert headers["Authorization"] == "Bearer s3cret"
        sent.append(json.loads(body))
        return 200

    t = FakeTournaments(announce)
    f = tf.Feed(Store(), t, url="https://example.test/tournament/event", secret="s3cret", post=post, clock=lambda: 100)
    return f, t, sent


def run(f):
    return asyncio.run(f.once())


def test_allowed_cos():
    assert tf.allowed_cos("T2", CO_TIERS) == {"T2": ["B2", "C2"], "T3": ["D3"], "T4": ["E4"]}
    assert tf.allowed_cos("T4", CO_TIERS) == {"T4": ["E4"]}
    assert tf.allowed_cos("T0", CO_TIERS) == {} and tf.allowed_cos("X", CO_TIERS) == {}


def test_off_until_announce_and_configured():
    f, t, sent = make(announce=False)
    assert run(f) == 0 and sent == [] and f.store.files == {}
    unconfigured = tf.Feed(Store(), FakeTournaments(), url=None, secret=None)
    assert asyncio.run(unconfigured.once()) == 0 and unconfigured.store.files == {}
    plain = tf.Feed(Store(), FakeTournaments(), url="http://example.test/x", secret="s")
    assert not plain.configured          # never over plain HTTP


def test_full_lifecycle():
    f, t, sent = make()
    run(f)
    assert [e["type"] for e in sent] == ["schedule"]
    assert sent[0]["games"][0] == {"key": "ann|bo", "players": ["ann", "bo"], "tier": "T2",
                                   "map": {"name": "Some Map", "url": "https://awbw.amarriner.com/prevmaps.php?maps_id=5", "id": 5}}
    assert t.viewed == {}                 # the feed's look isn't a page view
    run(f)
    assert len(sent) == 1                 # nothing new, nothing sent

    t.link("ann|bo", 1234567)
    run(f)
    e = sent[-1]
    assert e["type"] == "game_ready" and e["awbw_id"] == 1234567 and e["password"] == "pw-secret-1"
    assert e["join_url"].endswith("games_id=1234567") and e["watch_url"] == "https://battlelab.tv/spectate?awbw=1234567"
    assert e["cos"] == {"T2": ["B2", "C2"], "T3": ["D3"], "T4": ["E4"]} and e["first"] is None and e["tier_list"] == "standard" and e["rules"]["funds"] == 2000
    assert e["id"] == "winter:game_ready:ann|bo:1234567"

    t.finish("ann|bo", "ann", 11)
    run(f)
    assert [x["type"] for x in sent[-2:]] == ["game_finished", "standings"]
    fin = sent[-2]
    assert fin["winner"] == "ann" and fin["loser"] == "bo" and fin["days"] == 11 and not fin["draw"]
    assert "password" not in fin

    t.link("bo|cy", 7654321)
    t.games[1].update({"status": "draw", "days": 30})
    run(f)
    types = [x["type"] for x in sent]
    assert types[-3:] == ["game_finished", "standings", "final"]   # drawn before announced ready: no game_ready
    assert sent[-3]["draw"] and sent[-3]["winner"] is None
    n = len(sent)
    run(f)
    assert len(sent) == n


def test_passwords_never_logged(capsys):
    f, t, sent = make()
    run(f)
    t.link("ann|bo", 1234567)
    run(f)
    out = capsys.readouterr().out
    assert "pw-secret" not in out and "s3cret" not in out
    assert "queued game_ready ann|bo" in out


def test_outbox_keeps_order_on_failure():
    status = [500]
    sent = []

    async def post(url, headers, body):
        if status[0] != 200:
            return status[0]
        sent.append(json.loads(body)["type"])
        return 200

    t = FakeTournaments()
    f = tf.Feed(Store(), t, url="https://example.test/e", secret="s", post=post)
    asyncio.run(f.once())
    t.link("ann|bo", 1234567)
    asyncio.run(f.once())
    assert sent == [] and len(f.load("winter")["outbox"]) == 2
    status[0] = 200
    asyncio.run(f.once())
    assert sent == ["schedule", "game_ready"] and f.load("winter")["outbox"] == []


def test_already_under_way_is_not_replayed():
    f, t, sent = make()
    t.link("ann|bo", 1234567)
    t.finish("ann|bo", "ann", 11)
    t.link("bo|cy", 7654321)
    run(f)
    assert [e["type"] for e in sent] == ["schedule", "game_ready"]
    assert sent[1]["key"] == "bo|cy"


def test_schedule_update():
    f, t, sent = make()
    run(f)
    t.games[0]["tier"] = "T3"
    run(f)
    assert sent[-1]["type"] == "schedule" and sent[-1]["updated"] is True


def test_dump_events_for_com_tower():
    """FEED_EVENTS_OUT=path writes one game's events, for Com Tower's dry-run check."""
    path = os.environ.get("FEED_EVENTS_OUT")
    if not path:
        return
    f, t, sent = make()
    run(f)
    t.link("ann|bo", 1234567)
    run(f)
    t.finish("ann|bo", "ann", 11)
    run(f)
    Path(path).write_text(json.dumps(sent, indent=1))


def test_with_the_real_tournaments():
    """The feed against server/tournament.py itself: its document and its passwords."""
    import tournament
    store = Store()
    defn = json.loads((Path(__file__).resolve().parent.parent / "docs" / "tournament-example.json").read_text())
    defn["announce"] = True
    store.write("tournaments/rr.json", json.dumps(defn))
    t = tournament.Tournaments(store, fetch=None, key="k")
    sent = []

    async def post(url, headers, body):
        sent.append(json.loads(body))
        return 200

    f = tf.Feed(store, t, url="https://example.test/e", secret="s", post=post)
    asyncio.run(f.once())
    assert [e["type"] for e in sent] == ["schedule"] and sent[0]["games"]
    assert "rr" not in t.viewed
    g = sent[0]["games"][0]
    status, _ = t.set_game("rr", {"players": g["players"], "awbw": 1234567})
    assert status == 200
    asyncio.run(f.once())
    e = sent[-1]
    assert e["type"] == "game_ready" and e["awbw_id"] == 1234567
    assert e["password"] and e["password"] == t.passwords("rr")[g["key"]]
    assert e["cos"] and "T0" not in e["cos"] and e["join_url"].endswith("1234567")
    status, _ = t.set_game("rr", {"players": g["players"], "winner": g["players"][1]})
    asyncio.run(f.once())
    assert [x["type"] for x in sent[-2:]] == ["game_finished", "standings"] and sent[-2]["winner"] == g["players"][1]
    # The public doc carries the password only inside the game's invite link (Collin, 2026-12-20).
    doc = t.doc("rr")
    assert any(x.get("invite_url", "").endswith("&password=" + e["password"]) for x in doc["games"])
    assert json.dumps(doc).count(e["password"]) == 1


def test_no_ready_while_awbw_has_no_such_game():
    f, t, sent = make()
    run(f)
    t.link("ann|bo", 1234567)
    t.games[0]["status"] = "not_found"
    run(f)
    assert [e["type"] for e in sent] == ["schedule"]
    t.games[0]["status"] = "not_started"
    run(f)
    assert sent[-1]["type"] == "game_ready"
