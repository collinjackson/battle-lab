import asyncio, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import app as appmod  # noqa: E402
import analytics as an  # noqa: E402

MON = 1765756800   # 2025-12-15 00:00 UTC, a Monday
UA = "Mozilla/5.0 (Macintosh) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"


def beacon(p="/arena", **kw):
    return json.dumps({"p": p, **kw})


def test_parse_rejects_garbage_and_oversized():
    assert an.parse(beacon("/arena", ref="Discord", rh="www.Reddit.com")) == {"path": "/arena", "ref": "discord", "host": "reddit.com", "stream": False}
    assert an.parse(beacon("/arena.html"))["path"] == "/arena"
    assert an.parse(beacon("/index.html"))["path"] == "/"
    assert an.parse(beacon("/maps/playtest/"))["path"] == "/maps/playtest"
    assert an.parse(beacon("/arena", s=1))["stream"]
    assert an.parse(beacon("/arena", ref="<script>"))["ref"] == "other"
    assert an.parse(beacon("/arena", rh="battlelab.tv"))["host"] == ""        # our own pages aren't referrers
    assert an.parse(beacon("/arena", rh="bad host!"))["host"] == "other"
    assert an.parse(beacon("/arena", rh=5))["host"] == "other"
    assert an.parse(beacon("/<x>")) is None
    assert an.parse(beacon("/" + "a" * 80)) is None
    assert an.parse(beacon("//evil")) is None
    assert an.parse(json.dumps({"p": 3})) is None
    assert an.parse("[1,2]") is None
    assert an.parse("nope") is None
    assert an.parse("") is None
    assert an.parse(beacon("/arena", pad="x" * 600)) is None


def test_bot_filter():
    for ua in ["", "Googlebot/2.1", "Mozilla/5.0 (compatible; bingbot/2.0)", "Mozilla/5.0 HeadlessChrome/131.0",
               "facebookexternalhit/1.1", "curl/8.4", "python-requests/2.31", "AhrefsSpider", "Slackbot-LinkExpanding"]:
        assert an.is_bot(ua), ua
    assert not an.is_bot(UA)
    assert not an.is_bot("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1")


def test_client_addr_takes_the_front_ends_entry():
    assert an.client_addr({"X-Forwarded-For": "1.2.3.4, 9.9.9.9"}, "10.0.0.1") == "9.9.9.9"
    assert an.client_addr({}, "10.0.0.1") == "10.0.0.1"


def test_counts_visitors_views_refs_stream_and_bots(tmp_path):
    store, t = appmod.LocalStore(tmp_path), [MON + 3600]
    a = an.Analytics(store, clock=lambda: t[0], log=lambda *x: None)
    assert a.visit(beacon("/arena", ref="discord", rh="reddit.com"), "1.1.1.1", UA) == "visit"
    assert a.visit(beacon("/campaign"), "1.1.1.1", UA) == "visit"           # same visitor, another page
    assert a.visit(beacon("/arena"), "2.2.2.2", UA) == "visit"
    assert a.visit(beacon("/arena", s=1), "3.3.3.3", UA) == "stream"
    assert a.visit(beacon("/arena"), "4.4.4.4", "Googlebot/2.1") == "bot"
    assert a.visit("garbage", "5.5.5.5", UA) is None
    a.flush()
    doc = json.loads(store.read("analytics/2025-12-15.json"))
    assert doc["visitors"] == 2 and doc["views"] == {"/arena": 2, "/campaign": 1}
    assert doc["refs"] == {"discord": 1} and doc["referrers"] == {"reddit.com": 1}
    assert doc["stream_renders"] == {"/arena": 1} and doc["bots"] == 1
    # Nothing raw about a visitor: no addresses or browsers anywhere in the store.
    everything = "".join(p.read_text() for p in tmp_path.rglob("*.json"))
    assert "1.1.1.1" not in everything and "Chrome" not in everything
    assert all(len(h) == 16 for h in doc["hashes"])


def test_rate_limit_per_visitor(tmp_path):
    t = [MON + 10]
    a = an.Analytics(appmod.LocalStore(tmp_path), clock=lambda: t[0], log=lambda *x: None)
    got = [a.visit(beacon(), "1.1.1.1", UA) for _ in range(an.PER_IP + 5)]
    assert got.count("visit") == an.PER_IP and got[-1] is None
    assert a.visit(beacon(), "2.2.2.2", UA) == "visit"          # someone else still counts
    t[0] += 60
    assert a.visit(beacon(), "1.1.1.1", UA) == "visit"          # and the next minute does


def test_table_keys_are_capped(tmp_path):
    t = [MON + 10]
    a = an.Analytics(appmod.LocalStore(tmp_path), clock=lambda: t[0], log=lambda *x: None)
    for i in range(an.MAX_KEYS + 50):
        a.visit(beacon(f"/p{i}"), f"10.0.{i // 250}.{i % 250}", UA)
    assert len(a.doc["views"]) == an.MAX_KEYS + 1 and a.doc["views"]["other"] == 50


def test_week_salt_rotation_and_weekly_uniques(tmp_path):
    store, t = appmod.LocalStore(tmp_path), [MON + 3600]
    a = an.Analytics(store, clock=lambda: t[0], log=lambda *x: None)
    a.visit(beacon(), "1.1.1.1", UA); a.visit(beacon(), "2.2.2.2", UA); a.flush()
    salt1 = json.loads(store.read("analytics/salt/2025-W51.json"))["salt"]
    t[0] += 86400                                                # Tuesday: one returning, one new
    a.visit(beacon(), "1.1.1.1", UA); a.visit(beacon(), "3.3.3.3", UA); a.flush()
    assert a.week_visitors("2025-W51") == 3
    assert a.summary()["weeks"][-1] == {"week": "2025-W51", "visitors": 3, "partial": True}
    # A restart keeps the salt (so a returning visitor isn't counted twice) and the day's hashes.
    b = an.Analytics(store, clock=lambda: t[0], log=lambda *x: None)
    b.visit(beacon(), "1.1.1.1", UA); b.flush()
    assert b.week_visitors("2025-W51") == 3
    # The next Monday: a new salt; last week's salt is deleted and its days keep counts only.
    t[0] = MON + 7 * 86400 + 60
    b.visit(beacon(), "1.1.1.1", UA); b.flush()
    assert store.read("analytics/salt/2025-W51.json") is None
    salt2 = json.loads(store.read("analytics/salt/2025-W52.json"))["salt"]
    assert salt2 != salt1
    mon = json.loads(store.read("analytics/2025-12-15.json"))
    assert "hashes" not in mon and mon["visitors"] == 2 and mon["week_visitors"] == 3
    assert b.week_visitors("2025-W51") == 3
    # The same visitor hashes differently under the new week's salt: weeks can't be linked.
    new = json.loads(store.read("analytics/2025-12-22.json"))["hashes"]
    assert not set(new) & set(json.loads(store.read("analytics/2025-12-16.json")).get("hashes", []))
    assert an.visitor_hash(salt1, "1.1.1.1", UA) != an.visitor_hash(salt2, "1.1.1.1", UA)


def test_twitch_samples_average_and_peak(tmp_path):
    t = [MON + 10]
    a = an.Analytics(appmod.LocalStore(tmp_path), clock=lambda: t[0], log=lambda *x: None)
    for n in [None, 4, 10, 7, None]:
        a.twitch_sample(n)
    day = a.summary(days=7)["days"][-1]
    assert day["twitch_avg"] == 7.0 and day["twitch_peak"] == 10 and day["twitch_live_min"] == 15


def test_routes_beacon_and_keyed_summary(tmp_path, monkeypatch):
    from aiohttp.test_utils import TestClient, TestServer
    monkeypatch.setattr(appmod, "ANALYTICS_KEY", "k" * 40)

    async def go():
        app = appmod.make_app(store=appmod.LocalStore(tmp_path), background=False)
        async with TestClient(TestServer(app)) as c:
            r = await c.post("/analytics/visit", data=beacon("/arena"), headers={"User-Agent": UA, "Content-Type": "text/plain"})
            assert r.status == 204 and r.headers["Access-Control-Allow-Origin"] == "*"
            r = await c.post("/analytics/visit", data="x" * 2000, headers={"User-Agent": UA})
            assert r.status == 413
            assert (await c.get("/analytics/summary")).status == 401
            assert (await c.get("/analytics/summary", headers={"Authorization": "Bearer nope"})).status == 401
            r = await c.get("/analytics/summary", headers={"Authorization": "Bearer " + "k" * 40})
            d = await r.json()
            assert r.status == 200 and d["days"][-1]["visitors"] == 1 and "hashes" not in json.dumps(d)
            assert (await c.get("/stats/traffic")).status == 200
            assert (await c.get("/visit.js")).status == 200
    asyncio.run(go())
