"""The connection test (server/bot_tests.py): four small bots, each with its own result, through libaw's real referee."""
import asyncio, random

import pytest

from test_bot_api import pytestmark, world  # noqa: F401  (sets the paths)
import bot_tests


class Small:
    """Plays every unit, builds and uses its power; `pick(options, observation)` chooses. `odd`: a bad submission on its first turn."""

    def __init__(self, bot, pick, odd=False):
        self.bot, self.pick, self.odd = bot, pick, odd

    async def play(self):
        while True:
            try:
                await self.turn()
            except AssertionError as e:
                if "BOT_GAME_NOT_ACTIVE" not in str(e):      # the game ended between two requests: on to the next
                    raise

    async def turn(self):
        games = (await self.bot.ok("GET", "/games"))["games"]
        g = next((g for g in games if g["phase"] == "PLAYING" and g["currentPlayerId"] == g["playerId"]), None)
        if not g:
            return await asyncio.sleep(0.02)
        p = f"/games/{g['gameId']}"
        o, lease = await self.bot.ok("GET", p + "/observation"), await self.bot.lease(p)
        if self.odd:
            self.odd = False
            assert await self.bot.code("POST", p + "/actions", self.bot.decision(o["version"], lease, optionId="opt_made_up")) == (409, "BOT_OPTION_EXPIRED")
        for unit in [None, *(u["id"] for u in o["battlefield"]["units"] if u["ownerId"] == o["playerId"])]:
            if unit and unit not in {u["id"] for u in o["battlefield"]["units"]}:
                continue
            opts = await self.bot.options(p, o["version"], "UNIT", unitId=unit) if unit else await self.bot.options(p, o["version"], "POWER")
            if opts and o["phase"] == "PLAYING":
                o = (await self.bot.ok("POST", p + "/actions", self.bot.decision(o["version"], lease, optionId=self.pick(opts, o)["optionId"])))["observation"]
        await self.bot.end(p, o, lease)


FIXED = lambda opts, o: opts[len(opts) // 2]    # noqa: E731
SEEDED = lambda opts, o: random.Random(f"{o['botSeed']} {o['version']} {len(opts)}").choice(opts)    # noqa: E731


def seeded():
    """Draws from one generator a game, as an author would."""
    made = {}
    return lambda opts, o: made.setdefault(o["gameId"], random.Random(o["botSeed"])).choice(opts)


async def one_test(w, small):
    """The report of a test of the bot "caller", played by `small`."""
    if w.pid in w.p.recs:
        await w.p.cancel(w.pid)
    await w.bot.ok("GET", "/games")
    got = await w.bot.ok("POST", "/test")
    assert got["test"]["state"] == "running" and got["test"]["games"] == 3
    task = asyncio.ensure_future(small.play())
    try:
        while (t := (await w.bot.ok("GET", "/test"))["test"])["state"] == "running":
            assert not task.done(), task.exception()
            await asyncio.sleep(0.25)
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
    return t


@pytest.mark.parametrize("make, odd, result", [(seeded, False, "uses"), (lambda: FIXED, False, "same"), (lambda: lambda opts, o: random.choice(opts), False, "changes"), (lambda: FIXED, True, "same")])
def test_the_four_results(tmp_path, monkeypatch, make, odd, result):
    async def test(w):
        t = await one_test(w, Small(w.bot, make(), odd))
        assert t["state"] == "done" and t["seed"]["result"] == result and t["late"] == 0, t
        assert t["co"] == {"picked": "Andy", "steps": False, "chose": False}        # it knows nothing of the CO step, and passes
        assert t["actions"] > 30 and {"ACTIVATE_POWER", "ATTACK"} <= set(t["kinds"]), t
        assert 0 <= t["slowest"]["action"] <= t["slowest"]["turn"] < 60
        assert [(r["code"], r["times"], r["day"]) for r in t["refused"]] == ([("BOT_OPTION_EXPIRED", 1, 10)] if odd else [])
        if result == "changes":
            a, b = t["seed"]["moves"]
            assert a != b and t["seed"]["day"] in (10, 11, 12)
        # Nothing of it is a playtest, and the three games are over for the bot.
        assert w.p.recs == {} and w.reg.used_today("caller") == 0 and not w.p.unfinished("caller")
        assert {(g["phase"], g["runtime"]["status"]) for g in (await w.bot.ok("GET", "/games"))["games"]} == {("GAME_OVER", "COMPLETE")}
        seeds = {}
        for g in (await w.bot.ok("GET", "/games"))["games"]:
            seeds[int(g["gameId"].split("-")[2])] = g["botSeed"]
        assert seeds[0] == seeds[1] != seeds[2]
    world(test, tmp_path, monkeypatch, per_minute=10 ** 6)     # faster than any real bot asks


def test_when_it_may_run(tmp_path, monkeypatch):
    async def test(w):
        await w.bot.ok("GET", "/games")
        assert await w.bot.code("POST", "/test") == (409, "BOT_TEST_BUSY")      # its playtest waits for it
        assert (await w.bot.ok("GET", "/test"))["test"] is None
        await w.p.cancel(w.pid)
        await w.bot.ok("POST", "/test")
        assert await w.bot.code("POST", "/test") == (409, "BOT_TEST_BUSY")
        # Meanwhile its place is taken: a playtest asked for now waits.
        rec, err = await w.p.create({"id": "operator", "login": "t"}, "127.0.0.1", {"map": "7", "bot": "caller", "games": 2, "cos": ["Andy", "Sami"]})
        assert err is None and w.p.unfinished("caller") and await w.runner.tick() == []
        # Turned off: the test ends, and says so.
        await w.runner.api_bots.change("off", "caller", "test")
        await asyncio.wait_for(asyncio.gather(*w.runner.tests.tasks), 20)
        bot = w.runner.api_bots.named("caller")
        last = await w.runner.tests.shown(bot)
        assert last["state"] == "stopped" and "offline" in last["why"] and not w.runner.tests.running and not w.runner.tests.keys
        await w.runner.api_bots.change("on", "caller", "test")
        await w.p.cancel(rec["id"])
        # Ten a day.
        w.runner.tests.kept[bot["id"]]["n"] = bot_tests.A_DAY
        await w.bot.ok("GET", "/games")
        assert await w.bot.code("POST", "/test") == (429, "BOT_TEST_LIMIT")
        # A relay that is replaced says so, and the report outlives it.
        w.runner.tests.kept[bot["id"]]["n"] = 1
        await w.bot.ok("POST", "/test")
        w.runner.stop()
        await asyncio.wait_for(asyncio.gather(*w.runner.tests.tasks), 20)
        fresh = bot_tests.BotTests(w.runner, w.p.store)
        assert "restarted" in (await fresh.shown(bot))["why"]
    world(test, tmp_path, monkeypatch)


def test_a_bot_that_never_answers(tmp_path, monkeypatch):
    async def test(w):
        t = await one_test(w, type("Idle", (), {"play": lambda self: asyncio.sleep(60)})())
        assert t["state"] == "stopped" and t["actions"] == 0 and t["late"] == bot_tests.LATE and "seed" not in t
    world(test, tmp_path, monkeypatch, turn_s=0.5)


def test_comparing():
    m = lambda pos, did: {"position": pos, "choice": did, "did": did, "day": 10}    # noqa: E731
    def play(*moves):
        p = bot_tests.Play("s")
        p.moves = [m(*x) for x in moves]
        return p
    a, b, late, lost = play((1, "a"), (2, "b")), play((1, "a"), (2, "c")), play((1, "a"), (2, None)), play((1, "a"), (3, "b"))
    said = lambda *ps: bot_tests.seed_report(ps)["result"]    # noqa: E731
    assert said(a, a, a) == "same" and said(a, a, b) == "uses" and said(a, b, a) == "changes"
    assert said(a, late, b) == said(a, a, late) == said(a, lost, a) == said(a, a) == "unknown"
    assert bot_tests.seed_report((a, b, a)) == {"result": "changes", "day": 10, "moves": ["b", "c"]}


def test_the_guides_bot_passes(tmp_path, monkeypatch):
    """The guide's own bot makes no random choices, and gets no refusal it should worry about."""
    import os, sys
    from test_bot_api import GUIDE
    async def test(w):
        script = tmp_path / "bot.py"
        script.write_text(GUIDE.split("## A whole bot")[1].split("```python\n")[1].split("```")[0])
        env = {**os.environ, "BATTLE_LAB_BOT_URL": w.bot.base, "BATTLE_LAB_BOT_KEY": w.bot.key}
        async def play(self):
            proc = await asyncio.create_subprocess_exec(sys.executable, str(script), env=env, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
            try:
                await asyncio.sleep(100)
            finally:
                proc.kill()
                await proc.wait()
        t = await one_test(w, type("Guide", (), {"play": play})())
        assert t["state"] == "done" and t["seed"]["result"] == "same" and t["refused"] == [] and t["late"] == 0, t
        assert t["moves"] > 10 and "ATTACK" in t["kinds"], t
    world(test, tmp_path, monkeypatch, per_minute=10 ** 6)     # its waits for the budget would take the test past a minute
