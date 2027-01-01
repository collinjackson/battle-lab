"""Games with proven turns (server/proof_games.py): the rules, and the routes with a made-up referee and checker. With PROOF_REFEREE (libaw-zkbench
realturn/referee) and PROOF_BOT (a module) set, whole games against the real referee too."""
import asyncio, base64, hashlib, json, os, stat, sys
from pathlib import Path

import pytest
from aiohttp import ClientSession, web
from aiohttp.test_utils import TestServer

sys.path.insert(0, str(Path(__file__).parent.parent / "server"))
import proof_games as G
import proofs

C, C2 = "a" * 64, "b" * 64
KEYS = {"key-a": {"id": "bot-a", "name": "ann"}, "key-b": {"id": "bot-b", "name": "ben"}}
# Three decisions; the third answer says how it ends. Turns 0, 2 and 4 are the seat's.
REFEREE = '''#!%s
import json, sys
if sys.argv[1] == "turns":
    rec, seat, more = json.load(open(sys.argv[2])), sys.argv[3], sys.argv[4:]
    print(json.dumps([0, 2, 4]) if not more else json.dumps({"format": "libaw-turn-request-v1", "game": rec["game"], "turn": int(more[2]), "commitment": more[0], "program": more[1],
          "position": "cG9z", "dice": "1" * 80, "seat": int(seat), "day": 1, "actions": [], "position_after": "0" * 64}))
    sys.exit()
h = json.loads(input())
me = next(k for k, v in h["seats"].items() if v["kind"] == "proofs")
other = next(k for k in h["seats"] if k != me)
old, lost, a = h["moves"], None, None
for n in range(3):
    if n < len(old):
        a = old[n]
    else:
        print(json.dumps({"n": n, "day": n + 1, "seat": int(me), "view": "dmlldw=="}), flush=True)
        x = json.loads(input())
        lost = x.get("lost")
        if lost:
            break
        a = x["action"]
end = "loss" if lost else (a or {}).get("end", "win")
print(json.dumps({"record": {"game": h["game"], "seed": h["seed"], "draw": h["draw"], "seats": h["seats"], "result": {"winners": {"win": [me], "draw": [], "loss": [other]}[end], "reason": lost or "rout or HQ"}}}), flush=True)
'''


class Store(dict):
    def read(self, k):
        return self.get(k)

    def write(self, k, v):
        self[k] = v


class Bots:
    bots = {b["id"]: b for b in KEYS.values()}

    async def by_key(self, key):
        return KEYS.get(key)


def world(test, tmp_path, store=None, referee=None, **kw):
    async def go():
        fake = tmp_path / "referee"
        if not fake.exists():
            fake.write_text(REFEREE % sys.executable)
            fake.chmod(fake.stat().st_mode | stat.S_IXUSR)

        class W:
            now, code, checked, rated, commitment, rounds, store_ = 1798800000, None, [], [], {"bot-a": C, "bot-b": C2}, True, None
        w = W()
        w.checked, w.rated, w.commitment = [], [], dict(W.commitment)
        w.store = Store() if store is None else store
        p = proofs.Proofs(url="http://checker", clock=lambda: w.now, log=lambda *a: None)

        async def verdict(expect, raw):
            w.checked.append((expect, raw))
            return w.code
        p._verdict = verdict

        async def drand(n):
            return f"{n:064x}" if w.rounds and w.now >= G.GENESIS + (n - 1) * G.PERIOD else None

        async def rated(*a):
            w.rated.append(a)

        def make():
            g = G.ProofGames(w.store, Bots(), p, lambda b: w.commitment.get(b["id"]), clock=lambda: w.now, log=lambda *a: None, rated=rated, drand=drand,
                             **{"on": "1", "referee": str(referee or fake), **kw})
            g.load()
            return g
        w.g = make()
        app = {"proof_games": w.g}      # so that a test can "restart" the relay
        site = web.Application()
        G.routes(type("App", (), {"router": site.router, "__getitem__": lambda _, k: app[k]})())

        def restart():
            for t in list(w.g.tables.values()):
                t.proc.kill()
            w.g = app["proof_games"] = make()
        w.restart = restart
        async with TestServer(site, host="127.0.0.1") as server, ClientSession() as http:
            base = str(server.make_url("")).rstrip("/")

            async def call(method, what, body=None, key="key-a", raw=None, kind=None):
                h = {"Authorization": f"Bearer {key}"} if key else {}
                if body is not None:
                    raw, kind = json.dumps(body).encode(), kind or "application/json"
                if kind:
                    h["Content-Type"] = kind
                path = what if what.startswith("/") else f"{G.PREFIX}/{what}"
                async with http.request(method, base + path, data=raw, headers=h) as r:
                    return r.status, await r.json()
            w.call = call

            async def play(end="win", key="key-a"):
                s, d = await call("POST", "game", key=key)
                assert s == 200 and d["state"] == "waiting", d
                w.now += 10
                s, d = await call("GET", "seat", key=key)
                while d["state"] == "playing":
                    s, d = await call("POST", "seat", {"game": d["game"], "n": d["n"], "action": {"type": "x", "end": end}}, key=key)
                assert s == 200 and d["state"] == "over" and d["result"] == end, d
                return d["game"]
            w.play = play

            async def prove(game, turn, key="key-a", raw=b"\0proof"):
                return await call("POST", f"proof?game={game}&turn={turn}", key=key, raw=raw, kind="application/octet-stream")
            w.prove = prove

            async def drawn(game):
                w.now += 60
                await w.g.tick()
                return w.g.doc["games"][game]["drawn"]
            w.drawn = drawn
            try:
                await test(w)
            finally:
                for t in list(w.g.tables.values()):
                    t.proc.kill()
    asyncio.run(go())


def test_seed_needs_both_halves():
    a, d = G.seed(b"s" * 32, "ab" * 32, 9, "g")
    assert len({a, *(G.seed(s * 32, r * 32, 9, g)[0] for s, r, g in ((b"t", "ab", "g"), (b"s", "ac", "g"), (b"s", "ab", "h")))}) == 4
    assert d == {"secret": "73" * 32, "secret_sha256": G.secret_hash(b"s" * 32), "chain": G.CHAIN, "round": 9, "randomness": "ab" * 32, "name": "proof-game/g"}
    # As libaw-arena's crates/dice makes it, docs/observations.md ("Where the seed comes from").
    assert hashlib.sha256(f"libaw-arena/draw/{'00' * 32}/{'01' * 32}/proof-game/g".encode()).hexdigest() == G.seed(bytes(32), "01" * 32, 1, "g")[0]


def test_rounds_and_draws():
    out = lambda n: G.GENESIS + (n - 1) * G.PERIOD
    for t in range(1798000000, 1798000007):
        assert out(G.draw_round(t)) >= t + 30 > out(G.draw_round(t) - 1) and out(G.draw_round(t, 3)) >= t + 3
    assert G.draw_round(1798000000.4) == G.draw_round(1798000001) and type(G.draw_round(1798000000.4)) is int
    turns = list(range(0, 30, 2))
    got = [tuple(G.draw(f"{i:064x}", 7, "r", 1, turns)) for i in range(3000)]
    count = [sum(t in g for g in got) for t in turns]
    assert all(len(set(g)) == 2 for g in got) and min(count) > 320 and max(count) < 480         # 400 each on average
    assert round(G.caught(15, 1), 2) == 0.13 and round(G.caught(15, 1, games=20), 2) == 0.94 and G.caught(15, 15) == 1


def test_a_won_game_counts_once_its_drawn_turns_are_proven(tmp_path):
    async def test(w):
        s, d = await w.call("POST", "game?commitment=" + "0" * 64)
        assert s == 409 and d["error"]["code"] == "other_file" and not w.g.doc["games"]
        s, d = await w.call("POST", "game")
        assert d["secret_sha256"] and G.GENESIS + (d["round"] - 1) * 3 > w.now        # the dice's round isn't out when the secret is fixed
        assert (await w.call("GET", "seat"))[1]["state"] == "waiting"
        w.now += 10
        s, d = await w.call("GET", "seat")
        assert d["state"] == "playing" and (await w.call("POST", "game"))[1] == d       # asking again doesn't begin another
        assert (await w.call("GET", f"/playtest/api/proof-games/{d['game']}.json"))[0] == 404     # nothing is out during the game
        assert "secret\"" not in json.dumps(d) and w.g.doc["games"][d["game"]].get("secret") is None
        assert (await w.prove(d["game"], 0))[0] == 404
        game = d["game"]
        for _ in range(3):
            s, d = await w.call("POST", "seat", {"game": game, "n": d["n"], "action": None})
        assert d["state"] == "over" and d["result"] == "win" and not w.rated
        pub = (await w.call("GET", f"/playtest/api/proof-games/{game}.json", key=None))[1]
        assert G.secret_hash(bytes.fromhex(pub["secret"])) == pub["secret_sha256"] and (pub["record"]["seed"], pub["record"]["draw"]) == G.seed(bytes.fromhex(pub["secret"]), pub["randomness"], w.g.doc["games"][game]["round"], game)
        assert (await w.call("POST", "game"))[1]["error"]["code"] == "proofs_due"
        drawn = await w.drawn(game)
        assert len(drawn) == 2 and set(drawn) < {0, 2, 4}
        t = (await w.call("GET", f"turn?game={game}&turn={drawn[0]}"))[1]
        assert t["commitment"] == C and t["game"] == game
        w.code = "wrong_actions"
        s, d = await w.prove(game, drawn[0])
        assert s == 400 and d["error"]["code"] == "wrong_actions" and not w.rated
        w.code = None
        assert (await w.prove(game, drawn[0]))[1]["state"] == "due" and not w.rated
        assert w.checked[-1][0]["qualify"] is False and w.checked[-1][0]["position_after"] == "0" * 64 and w.checked[-1][0]["commitment"] == C
        assert (await w.prove(game, drawn[0]))[1]["error"]["code"] == "already_used"
        assert (await w.prove(game, drawn[1]))[1]["state"] == "done"
        assert w.rated == [("bot-a", game, "greedy", "win")]
        await w.g.tick()
        assert len(w.rated) == 1
        # Any other turn, at any time.
        w.now += 40 * 86400
        rest = ({0, 2, 4} - set(drawn)).pop()
        assert (await w.prove(game, rest))[0] == 200 and len(w.rated) == 1
    world(test, tmp_path)


def test_another_bots_game_is_out_of_reach(tmp_path):
    async def test(w):
        await w.call("POST", "game")
        w.now += 10
        d = (await w.call("GET", "seat"))[1]
        game = d["game"]
        none = (404, {"error": {"code": "no_game", "message": "Your bot has no such game."}})
        assert (await w.call("GET", "seat", key="key-b"))[1] == {"state": "none"}       # no view of it
        assert await w.call("POST", "seat", {"game": game, "n": d["n"], "action": None}, key="key-b") == none
        assert w.g.tables[game].moves == []
        # Ben's own game doesn't open Ann's.
        await w.call("POST", "game", key="key-b")
        w.now += 10
        b = (await w.call("GET", "seat", key="key-b"))[1]
        assert b["game"] != game and await w.call("POST", "seat", {"game": game, "n": 0, "action": None}, key="key-b") == none
        for _ in range(3):
            s, d = await w.call("POST", "seat", {"game": game, "n": d["n"], "action": None})
        drawn = await w.drawn(game)
        assert await w.call("GET", f"turn?game={game}&turn={drawn[0]}", key="key-b") == none and await w.prove(game, drawn[0], key="key-b") == none
        assert not w.checked and (await w.call("GET", "games", key="key-b"))[1] == {"games": []}
        for key in (None, "nobody"):
            for m, what in (("POST", "game"), ("GET", "seat"), ("GET", "games"), ("GET", f"turn?game={game}&turn=0"), ("POST", f"proof?game={game}&turn=0")):
                assert (await w.call(m, what, key=key))[0] == 401
    world(test, tmp_path)


def test_sizes_rates_and_bad_requests(tmp_path):
    async def test(w):
        await w.call("POST", "game")
        w.now += 10
        d = (await w.call("GET", "seat"))[1]
        good = {"game": d["game"], "n": d["n"], "action": None}
        for bad in ([], 5, {}, {**good, "n": "0"}, {**good, "n": True}, {**good, "action": "x"}, {**good, "more": 1}, {**good, "game": ["x"]}, {**good, "game": "../x"}):
            assert (await w.call("POST", "seat", bad))[0] in (400, 404), bad
        assert (await w.call("POST", "seat", raw=b"{" * 4000, kind="application/json"))[0] == 400
        assert (await w.call("POST", "seat", {**good, "action": {"x": "y" * G.BODY}}))[0] == 413 and (await w.call("POST", "seat", good, kind="text/plain"))[0] == 415
        assert w.g.tables[d["game"]].moves == []
        # An answer to another question isn't played.
        s, e = await w.call("POST", "seat", {**good, "n": 7})
        assert s == 200 and e["n"] == d["n"] and w.g.tables[d["game"]].moves == []
        for _ in range(3):
            s, d = await w.call("POST", "seat", {"game": good["game"], "n": d["n"], "action": None})
        drawn = await w.drawn(good["game"])
        assert (await w.prove(good["game"], drawn[0], raw=b"x" * (proofs.MAX_BYTES + 1)))[0] == 413 and not w.checked
        for turn in ("1", "99", "-1", "x", "", "0;1"):
            assert (await w.prove(good["game"], turn))[0] == 404
        w.code, got = "not_proven", []
        for _ in range(G.UPLOADS + 1):
            w.now += 1
            got.append((await w.prove(good["game"], drawn[0]))[0])
        assert got == [400] * G.UPLOADS + [429]
        # Too many at once: one bot's budget, not the other's.
        got = [(await w.call("GET", "games"))[0] for _ in range(G.BURST + 5)]
        assert got[0] == 200 and got[-1] == 429 and (await w.call("GET", "games", key="key-b"))[0] == 200
        w.now += 1
        assert (await w.call("GET", "games"))[0] == 200
    world(test, tmp_path)


def test_whether_a_game_counts_is_decided_as_it_begins(tmp_path):
    on = {"rates": True}

    async def test(w):
        w.g.rates = lambda bot: on["rates"]
        for begins, ends in ((True, False), (False, True)):     # its owner turns rated games off, or on, during the game
            w.rated.clear()
            on["rates"] = begins
            d = (await w.call("POST", "game"))[1]
            w.now += 10
            d = (await w.call("GET", "seat"))[1]
            on["rates"] = ends
            w.restart()
            w.g.rates = lambda bot: on["rates"]
            d = (await w.call("GET", "seat"))[1]
            for _ in range(3):
                d = (await w.call("POST", "seat", {"game": d["game"], "n": d["n"], "action": None}))[1]
            assert d["result"] == "win"
            for t in await w.drawn(d["game"]):
                assert (await w.prove(d["game"], t))[0] == 200
            g = w.g.doc["games"][d["game"]]
            assert g["state"] == "done" and g["counted"] and [x[1] for x in w.rated] == ([d["game"]] if begins else [])
    world(test, tmp_path)


def test_losses_draws_and_missed_deadlines(tmp_path):
    async def test(w):
        a = await w.play("loss")
        assert [x[3] for x in w.rated] == ["loss"] and await w.drawn(a) == []
        b = await w.play("draw")
        drawn = await w.drawn(b)
        assert (await w.prove(b, drawn[0]))[0] == 200
        w.now += 24 * 3600 - 60
        w.g.doc["beat"] = w.now
        await w.g.tick()
        assert len(w.rated) == 1
        w.now += 120
        await w.g.tick()
        assert w.rated[-1][1:4] == (b, "greedy", "loss") and w.g.doc["games"][b]["missed"]
        for k in (0, 2, 4):
            await w.prove(b, k)
        assert len(w.rated) == 2 and not w.g.held(w.g.doc["games"][b])      # proving it all later doesn't undo it
    world(test, tmp_path)


def test_no_answer_loses_and_a_restart_goes_on(tmp_path):
    async def test(w):
        await w.call("POST", "game")
        w.now += 10
        d = (await w.call("GET", "seat"))[1]
        d = (await w.call("POST", "seat", {"game": d["game"], "n": 0, "action": {"type": "x"}}))[1]
        assert d["n"] == 1
        w.restart()
        assert (await w.call("POST", "seat", {"game": d["game"], "n": 1, "action": None}))[1]["n"] == 1     # the referee plays the kept moves again, then asks
        w.now += G.TURN_S + 1
        await w.g.tick()
        g = w.g.doc["games"][d["game"]]
        assert (g["result"], g["why"], g["state"]) == ("loss", "no answer", "done") and w.rated[-1][3] == "loss"
        assert (await w.call("POST", "seat", {"game": d["game"], "n": 1, "action": None}))[1]["state"] == "none"
    world(test, tmp_path)


def test_our_outages_dont_count_against_it(tmp_path):
    async def test(w):
        game = await w.play()
        drawn = await w.drawn(game)
        due = w.g.doc["games"][game]["due"]
        w.now = due - 60
        w.g.doc["beat"] = w.now - 5 * 3600       # we were away for 5 hours
        await w.g.tick()
        assert w.g.doc["games"][game]["due"] == due + 5 * 3600
        w.now = due + 5 * 3600 - 10
        w.code = "checker_down"
        assert (await w.prove(game, drawn[0]))[0] == 503 and w.g.doc["games"][game]["due"] == w.now + 3600
        w.rounds = False        # drand is away: nothing is drawn, nothing is lost
        b = (await w.call("POST", "game", key="key-b"))[1]["game"]
        w.now += 4000
        await w.g.tick()
        assert w.g.doc["games"][b]["result"] == "void" and not any(x[0] == "bot-b" for x in w.rated)
    world(test, tmp_path)


def test_icon(tmp_path):
    async def test(w):
        async def won(miss=False):
            game = await w.play()
            for k in await w.drawn(game):
                if not miss:
                    assert (await w.prove(game, k))[0] == 200
            if miss:
                w.now += 86400
                w.g.doc["beat"] = w.now
                await w.g.tick()
        for _ in range(3):
            assert w.g.badge("bot-a") is None
            await won()
        await w.play("loss")
        assert w.g.badge("bot-a") == {"proven": 6, "asked": 6, "missed": 0} and w.g.badge("bot-b") is None
        await won(miss=True)
        for _ in range(3):
            assert w.g.badge("bot-a") is None
            await won()
        assert w.g.badge("bot-a") == {"proven": 6, "asked": 6, "missed": 1}
        w.commitment["bot-a"] = C2      # another module
        assert w.g.badge("bot-a") is None
        w.commitment["bot-a"] = None
        assert w.g.badge("bot-a") is None and (await w.call("POST", "game"))[1]["error"]["code"] == "not_entered"
    world(test, tmp_path)


def test_an_operator_asks_for_a_proof_of_any_turn(tmp_path):
    async def test(w):
        games = []
        for _ in range(3):
            games.append(await w.play())
            with pytest.raises(ValueError):
                await w.g.ask(games[-1], "0", "op")         # not while its drawn turns are due
            for k in await w.drawn(games[-1]):
                await w.prove(games[-1], k)
        rated, g = len(w.rated), w.g.doc["games"][games[0]]
        k, other = [k for k in (0, 2, 4) if k not in g["drawn"]][0], g["drawn"][0]
        for bad in (other, 1, 99, "x", ""):
            with pytest.raises(ValueError):
                await w.g.ask(games[0], str(bad), "op")
        with pytest.raises(ValueError):
            await w.g.ask("proof-0", "0", "op")
        await w.g.ask(games[0], str(k), "op")
        with pytest.raises(ValueError):
            await w.g.ask(games[0], str(k), "op")
        line = [x for x in (await w.call("GET", "games"))[1]["games"] if x["game"] == games[0]][0]
        assert [(t["turn"], t["due"]) for t in line["turns"] if t["due"]] == [(k, (w.now + 72 * 3600) * 1000)]
        assert w.g.owed("bot-a") == [{"game": games[0], "turn": k, "asked": True, "due": w.now + 72 * 3600}] and w.g.owed("bot-b") == w.g.owed("nobody") == []
        public = (await w.call("GET", f"/playtest/api/proof-games/{games[0]}.json", key=None))[1]
        assert public["asked"] == {str(k): {"at": w.now, "due": w.now + 72 * 3600, "state": "due"}}
        assert w.g.badge("bot-a")["proven"] == 6 and (await w.prove(games[0], k))[0] == 200        # in time: nothing else changes
        assert g["asked"][str(k)]["state"] == "proven" and w.g.badge("bot-a") == {"proven": 6, "asked": 6, "missed": 0}

        k = [k for k in (0, 2, 4) if k not in w.g.doc["games"][games[1]]["drawn"]][0]
        await w.g.ask(games[1], str(k), "op")
        w.restart()                                         # kept with the games
        w.now += 72 * 3600
        w.g.doc["beat"] = w.now
        await w.g.tick()
        assert w.g.badge("bot-a") is None and w.g.doc["games"][games[1]]["asked"][str(k)]["state"] == "missed"
        await w.prove(games[1], k)
        assert w.g.badge("bot-a") is None and len(w.rated) == rated      # too late, and its ratings stay
        for _ in range(3):
            assert w.g.badge("bot-a") is None
            game = await w.play()
            for k in await w.drawn(game):
                await w.prove(game, k)
        assert w.g.badge("bot-a") == {"proven": 6, "asked": 6, "missed": 1}
    world(test, tmp_path)


def test_every_turn_proven_counts_without_a_draw(tmp_path):
    async def test(w):
        game = await w.play("loss")
        for k in (0, 2, 4):
            assert (await w.prove(game, k))[0] == 200
        assert w.g.held(w.g.doc["games"][game])
        game = await w.play()       # all of them before the draw: nothing more to do
        for k in (0, 2, 4):
            await w.prove(game, k)
        assert len(w.rated) == 1
        await w.drawn(game)
        assert w.g.doc["games"][game]["state"] == "done" and w.rated[-1][3] == "win"
    world(test, tmp_path)


@pytest.mark.parametrize("off", [{"on": "0"}, {"on": "trial"}, {"on": "trial", "tester": lambda bot: bot["id"] == "bot-b"}])
def test_off(tmp_path, off):
    """Off, and in a trial for everyone but its testers, as if it weren't there."""
    async def test(w):
        assert (await w.call("GET", "games"))[0] == 404 and (await w.call("POST", "game"))[0] == 404 and not w.g.doc["games"]
        assert (await w.call("GET", "games", key="key-b"))[0] == (200 if "tester" in off else 404)
    world(test, tmp_path, **off)


def test_only_a_bot_in_rated_games_begins_one(tmp_path):
    on = {"bot-a": True}

    async def test(w):
        assert (await w.call("POST", "game"))[0] == 200
        on.clear()
        assert (await w.call("POST", "game"))[0] == 200          # the one under way goes on
        s, d = await w.call("POST", "game", key="key-b")
        assert s == 409 and d["error"]["code"] == "not_rated"
    world(test, tmp_path, may=lambda bot: on.get(bot["id"], False))


def test_a_relay_that_doesnt_lead_changes_nothing(tmp_path):
    async def test(w):
        s, d = await w.call("POST", "game")
        assert s == 503 and d["error"]["code"] == "starting" and not w.store
    world(test, tmp_path, ready=lambda: False)


@pytest.mark.parametrize("bad", ['1e999', 'NaN', '"\\ud800"', "[" * 200 + "]" * 200, "1" + "0" * 400, "[[3, 8], [3, 9], [3, 8]]"])
def test_an_answer_the_referee_cant_take_counts_as_no_action(tmp_path, bad):
    """An answer that the referee can't take counts as no action, and the game goes on."""
    fake = tmp_path / "referee"
    fake.write_text((REFEREE % sys.executable).replace("json.loads(input())", "strict(input())").replace("import json, sys\n", """import json, sys
def strict(x):
    if "ud8" in x or "[[[[[[[[[" in x or "0" * 400 in x or "[3, 9]" in x:
        sys.exit(1)
    return json.loads(x, parse_constant=lambda c: sys.exit(1))
""", 1))
    fake.chmod(0o755)

    async def test(w):
        await w.call("POST", "game")
        w.now += 10
        d = (await w.call("GET", "seat"))[1]
        for n in range(3):
            raw = f'{{"game": "{d["game"]}", "n": {n}, "action": {{"type": "x", "end": "loss", "path": {bad if n == 1 else 0}}}}}'
            s, d = await w.call("POST", "seat", raw=raw.encode(), kind="application/json")
            assert s == 200 and d["state"] == ("over" if n == 2 else "playing") and (n == 2 or d["n"] == n + 1), d
            if n == 1:
                assert [m and m["type"] for m in w.g.tables[d["game"]].moves] == ["x", None]
        assert d["result"] == "loss" and [x[-1] for x in w.rated] == ["loss"]
    world(test, tmp_path, referee=fake)


def test_asking_while_a_game_ends_sets_up_no_second_table(tmp_path):
    async def test(w):
        await w.call("POST", "game")
        w.now += 10
        d = (await w.call("GET", "seat"))[1]
        for n in range(2):
            s, d = await w.call("POST", "seat", {"game": d["game"], "n": n, "action": {"type": "x"}})
        made, referee, turns = [], w.g._referee, w.g._turns

        async def one_more():
            made.append(1)
            return await referee()

        async def slow(*a):
            await asyncio.sleep(0.3)
            return await turns(*a)
        w.g._referee, w.g._turns = one_more, slow

        async def ask():
            await asyncio.sleep(0.1)
            return await w.call("GET", "seat")
        (_, a), (s, b) = await asyncio.gather(w.call("POST", "seat", {"game": d["game"], "n": 2, "action": {"type": "x", "end": "loss"}}), ask())
        assert a["result"] == "loss" and (s, b["state"]) in ((200, "over"), (200, "none")) and not made and not w.g.tables, (s, b)
    world(test, tmp_path)


def test_an_answer_is_readable_or_not():
    move = {"type": "move", "unit_id": 7, "path": [[3, 8], [4, 8]], "then": {"type": "attack", "target": [5, 8]}}
    assert G.readable(move) and G.readable({"type": "end_turn"}) and G.readable({"type": "build", "at": [1, 1], "unit": "Infantry"})
    for path in ([[3, 8], [3, 9], [3, 8]], [[15, 0]], [[-1, 0]], [[1]], [[1.0, 1]], [3], [["3", 8]]):
        assert not G.readable({**move, "path": path}), path
    for x in (float("inf"), float("nan"), "\ud800", 10 ** 400, [[[[1]]]]):
        assert not G.readable({**move, "more": x}) and not G.readable({**move, "then": {"type": x}}), x


def test_a_referee_that_stops_at_a_readable_answer_costs_nobody(tmp_path):
    """Our fault: void, with the whole input kept. A bot it happens to twice begins no more games until there is another referee."""
    fake = tmp_path / "referee"
    fake.write_text((REFEREE % sys.executable).replace('        a = x["action"]\n', '        a = x["action"]\n    if n == 1:\n        sys.exit(1)\n'))
    fake.chmod(0o755)

    async def test(w):
        for k in range(G.STOPS):
            s, d = await w.call("POST", "game")
            assert s == 200, d
            w.now += 10
            d = (await w.call("GET", "seat"))[1]
            game = d["game"]
            for n in range(2):
                await w.call("POST", "seat", {"game": game, "n": n, "action": {"type": "x", "end": "loss", "n": n}})
            g = w.g.doc["games"][game]
            assert (g["state"], g["result"]) == ("done", "void") and not w.rated and game not in w.g.tables
            assert [m["n"] for m in (await w.g._file(game))["moves"]] == [0, 1]
        s, d = await w.call("POST", "game")
        assert s == 409 and d["error"]["code"] == "paused", d
        fake.write_text(fake.read_text() + "\n")
        assert (await w.call("POST", "game"))[0] == 200
    world(test, tmp_path, referee=fake)


def test_a_referee_that_stops_once_goes_on_with_the_answer(tmp_path):
    fake = tmp_path / "referee"
    fake.write_text((REFEREE % sys.executable).replace("        lost = x", f"""        if n == 1 and not __import__("os").path.exists({str(tmp_path / "once")!r}):
            open({str(tmp_path / "once")!r}, "w")
            sys.exit(1)
        lost = x"""))
    fake.chmod(0o755)

    async def test(w):
        await w.play()
        assert (tmp_path / "once").exists() and w.g.doc["games"]
    world(test, tmp_path, referee=fake)


@pytest.mark.skipif("PROOF_REFEREE" not in os.environ, reason="needs the built referee and a module")
def test_whole_games_with_the_real_referee(tmp_path):
    """Answers that are legal, illegal and none, against the real referee: whatever a seat sends, each of its turns stays provable."""
    async def test(w):
        for n in range(4):
            d = (await w.call("POST", "game"))[1]
            w.now += 10
            d = (await w.call("GET", "seat"))[1]
            while d["state"] == "playing":
                w.now += 0.2
                a = [{"type": "end_turn"}, None, {"type": "build", "at": [0, 0], "unit": "Tank"}, {"type": "nonsense"}][n]
                s, d = await w.call("POST", "seat", {"game": d["game"], "n": d["n"], "action": a})
            assert d["state"] == "over" and d["result"] == "loss" and d["why"] == "rout or HQ" and len(d["turns"]) > 3
            w.now += 60
            t = (await w.call("GET", f"turn?game={d['game']}&turn={d['turns'][0]['turn']}"))[1]
            assert t["actions"] == [{"type": "end_turn"}] and base64.b64decode(t["position"]) and t["seat"] == int(d["seat"])
    world(test, tmp_path, referee=os.environ["PROOF_REFEREE"])


def test_a_game_is_refused_when_its_bot_may_play_no_rated_one_now(tmp_path):
    async def test(w):
        for why, want in (("day", (429, "enough_today")), ("playing", (409, "in_game"))):
            w.g.refuses = lambda bot, why=why: why
            s, d = await w.call("POST", "game")
            assert (s, d["error"]["code"]) == want and not w.g.doc["games"]
        w.g.refuses = lambda bot: None
        assert w.g.today("bot-a") == 0 and not w.g.playing("bot-a")
        assert (await w.call("POST", "game"))[0] == 200
        assert w.g.today("bot-a") == 1 and w.g.playing("bot-a") and not w.g.playing("bot-b") and w.g.today("bot-b") == 0
        w.g.refuses = lambda bot: "playing"
        assert (await w.call("POST", "game"))[0] == 200 and w.g.today("bot-a") == 1     # the one it is playing goes on
        w.now += 86400
        assert w.g.today("bot-a") == 0
    world(test, tmp_path)
