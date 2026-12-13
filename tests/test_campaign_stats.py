import asyncio, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import app as appmod  # noqa: E402
import campaign_stats as cs  # noqa: E402

DAY = 1765584000  # 2025-12-13 00:00 UTC


def test_parse_keeps_known_events_and_short_refs():
    assert cs.parse('{"e": "load", "ref": "discord"}') == ("load", "discord")
    assert cs.parse('{"e": "win"}') == ("win", "")
    assert cs.parse('{"e": "load", "ref": "Discord!"}') == ("load", "other")
    assert cs.parse('{"e": "load", "ref": "x' + "y" * 30 + '"}') == ("load", "other")
    assert cs.parse('{"e": "bonus-win"}') == ("bonus-win", "")   # the bonus mission's own counts
    assert cs.parse('{"e": "steal"}') is None
    assert cs.parse("nope") is None
    assert cs.parse('{"e": "load", "pad": "' + "x" * 300 + '"}') is None


def test_counts_merge_into_one_file_a_day(tmp_path):
    store, lines = appmod.LocalStore(tmp_path), []
    t = [DAY + 10]
    s = cs.CampaignStats(store, clock=lambda: t[0], log=lambda *a: lines.append(a))
    for body in ['{"e": "load", "ref": "discord"}', '{"e": "load"}', '{"e": "start", "ref": "discord"}']:
        assert s.count(body)
    s.flush()
    assert s.count('{"e": "load", "ref": "discord"}')
    s.flush()
    doc = json.loads(store.read("campaign-stats/2025-12-13.json"))
    assert doc["total"] == {"load": 3, "start": 1}
    assert doc["by_ref"] == {"discord": {"load": 2, "start": 1}}
    assert lines and lines[-1][0] == "campaign stats"
    # Nothing about a visitor in the file: event names, sources and numbers only.
    assert set(doc) == {"format", "day", "total", "by_ref"}
    # The next UTC day gets its own file.
    t[0] = DAY + 86400 + 5
    s.count('{"e": "win"}'); s.flush()
    assert json.loads(store.read("campaign-stats/2025-12-14.json"))["total"] == {"win": 1}


def test_rate_limited_per_minute(tmp_path):
    t = [DAY]
    s = cs.CampaignStats(appmod.LocalStore(tmp_path), clock=lambda: t[0], log=lambda *a: None)
    taken = sum(s.count('{"e": "load"}') for _ in range(cs.RATE + 50))
    assert taken == cs.RATE
    t[0] += 60
    assert s.count('{"e": "load"}')


def test_endpoint_counts_and_refuses_junk(tmp_path):
    from aiohttp.test_utils import TestClient, TestServer

    async def run():
        store = appmod.LocalStore(tmp_path)
        a = appmod.make_app(store=store, background=False)
        async with TestClient(TestServer(a)) as c:
            r = await c.post("/practice/count", data='{"e": "load", "ref": "discord"}', headers={"Content-Type": "text/plain"})
            assert r.status == 204 and r.headers["Access-Control-Allow-Origin"] == "*"
            assert (await c.post("/practice/count", data='{"e": "nope"}')).status == 400
            assert (await c.post("/practice/count", data="x" * 1000)).status == 413
            a["cstats"].flush()
        files = store.list("campaign-stats/")
        assert len(files) == 1
        assert json.loads(store.read(files[0]))["by_ref"] == {"discord": {"load": 1}}

    asyncio.run(run())
