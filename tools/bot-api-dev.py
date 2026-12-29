#!/usr/bin/env python3
"""The bot API (docs/bot-api.md) on this machine: made-up maps, one bot key, games against libaw's built-in
bot or itself. Nothing outside is contacted and nothing is kept.

  AWBW_REPLAY_BIN=.../awbw-replay LIBAW_DATA=.../libaw/data \\
    python tools/bot-api-dev.py [--opponent greedy|self] [--map field|coast] [--cos Andy,Sami] [--games 2] [--days 30]

Point the bot at the URL and key it prints. It plays the games in turn (an odd one from the other seat), prints each
result with its strikes, and exits.
"""
import argparse, asyncio, gzip, json, logging, os, sys, tempfile, time
from pathlib import Path

from aiohttp import web

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE / "server"))
import playtest as pt  # noqa: E402
import playtest_bots as pb  # noqa: E402

# One letter a tile; the second half is the first turned around, with Blue Moon's buildings for Orange Star's.
LETTERS = {".": 1, "^": 2, "w": 3, "=": 15, "~": 28, "r": 33, "s": 29, "C": 34, "B": 35, "A": 36, "P": 37, "T": 133, "L": 145, "m": 111, "#": 102, "%": 113,
           "h": 42, "b": 39, "c": 38, "a": 40, "p": 41}
TURNED = {42: 47, 39: 44, 38: 43, 40: 45, 41: 46}
MAPS = {"field": ["hc=.C.w..C", "b.=w...^..", ".C=.B..C.w", "w.====.m.."],
        "coast": ["h.bC.w..s~~~~", "bc=.C..^.sP~r", "a.===C...ss~~", ".C.w=B.T..C~~", "p..^====.w..s", "~sC..##%##..A"]}


class Store:
    """The playtest store in memory."""

    def __init__(self):
        self.d = {}

    def read(self, k):
        v = self.d.get(k)
        return v.decode() if isinstance(v, bytes) else v

    def write(self, k, v, *a, **kw):
        self.d[k] = v

    def read_bytes(self, k):
        return self.d.get(k)

    write_bytes = write

    def read_gen(self, k):
        return self.read(k), 0

    def write_if(self, k, v, gen):
        self.write(k, v)
        return True

    def list(self, prefix):
        return [k for k in self.d if k.startswith(prefix)]


def made_up(name):
    top = [[LETTERS[c] for c in row] for row in MAPS[name]]
    rows = top + [[TURNED.get(t, t) for t in reversed(row)] for row in reversed(top)]
    return {"Name": f"Dev {name}", "Author": "Battle Lab", "Terrain Map": [list(c) for c in zip(*rows)], "Predeployed Units": []}


async def worker_game(p, runner, job, bin_path, tables):
    """One game with the built-in bot in one seat, as the playtest worker plays it: libaw's referee, whose
    calls for the outside seat go through Playtests.outside_act."""
    pid, n = job["id"], job["n"]
    rec = p.recs[pid]
    outside = [i for i in (1, 2) if "outside" in pt.seat_spec(rec, n, i)]

    async def act(r):
        action, why = await p.outside_act(pid, n, await r.json(), str(outside[0]) if len(outside) == 1 else r.match_info["seat"])
        return web.json_response(action if action else {"error": why}, status=200 if action else 502)
    app = web.Application(client_max_size=8 << 20)
    app.router.add_post("/{seat}/act", act)
    run = web.AppRunner(app)
    await run.setup()
    site = web.TCPSite(run, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    with tempfile.TemporaryDirectory() as tmp:
        start, sb, strikes = (os.path.join(tmp, f) for f in ("start.json", "game.jsonl", "strikes.jsonl"))
        Path(start).write_text(json.dumps(pb.start_turn(job["map"], rec["map"]["armies"], job["cos"], job["funds"], *tables)))
        seats = [f"http://127.0.0.1:{port}/{i}#bot{i}" if i in outside else "greedy" for i in (1, 2)]
        env = {**os.environ, "MATCH_POWERS": "1", "MATCH_DIVES": "1", "MATCH_SEAMS": "1", "MATCH_BANS": ",".join(job["banned"]), "MATCH_LAB_UNITS": ",".join(job["lab_units"]),
               "MATCH_STORYBOARD": sb, "MATCH_STRIKES": strikes, "MATCH_ILLEGAL_WAITS": "1", "MATCH_HTTP_TIMEOUT": str(int(runner.api.worker_action_s) + 15),
               "MATCH_SECRET": str(p.luck_secret(job["seed"]))}
        proc = await asyncio.create_subprocess_exec(bin_path, "--match", start, *seats, "1", str(job["max_days"]), str(job["seed"]), env=env,
                                                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        _, err = await proc.communicate()
        await run.cleanup()
        if proc.returncode:
            await p.fail(pid, n, err.decode()[-200:])
            return []
        turns = [json.loads(x) for x in Path(sb).read_text().splitlines() if x.strip()]
        if len(turns) > 1 and turns[-1].get("over") and not turns[-1].get("steps"):
            turns[-2]["over"] = turns.pop()["over"]
        await p.result(pid, n, gzip.compress(json.dumps({"format": "libaw-game", "turns": turns, "meta": {}}).encode()))
        return [json.loads(x) for x in Path(strikes).read_text().splitlines()] if os.path.exists(strikes) else []


async def main():
    a = argparse.ArgumentParser()
    a.add_argument("--opponent", choices=("greedy", "self"), default="greedy")
    a.add_argument("--map", choices=sorted(MAPS), default="field")
    a.add_argument("--cos", default="Andy,Andy")
    a.add_argument("--games", type=int, default=2)
    a.add_argument("--days", type=int, default=30)
    a.add_argument("--port", type=int, default=8790)
    o = a.parse_args()
    bin_path = os.environ.get("AWBW_REPLAY_BIN", "awbw-replay")
    data = Path(os.environ.get("LIBAW_DATA") or HERE / "vendor/libaw/data")
    terrain, units, cos = (json.loads((data / f).read_text()) for f in ("terrain.json", "units.json", "cos.json"))
    pt.MAX_DAYS = o.days
    say = lambda *x: print(time.strftime("%H:%M:%S"), *x, flush=True)

    async def fetch(mid):
        return made_up(o.map)
    p = pt.Playtests(Store(), bin_path, fetch_map=fetch, terrain=terrain, cos=list(cos), units=units, log=say)
    reg = pb.Registry(p.store, pt.FUNDS, p.cos, pt.MAX_SIDE, pt.MAX_AREA, log=say)
    p.bots, p.credits, p.budget = reg, pb.Credits(p.store), pb.Budget(p.store)
    runner = p.runner = pb.HostedRunner(p, reg, bin_path, o.port, None, pb.Tokens(), terrain, units, cos, log=say)
    _, key = await runner.api_bots.change("add", "dev", "dev", owner="This machine", caps={"at_once": 1, "per_day": 1000})
    app = web.Application()
    pb.routes(app, reg, p.credits, runner=runner)
    run = web.AppRunner(app, access_log=logging.getLogger("access") if os.environ.get("BOT_API_LOG") else None)
    if os.environ.get("BOT_API_LOG"):
        logging.basicConfig(filename=os.environ["BOT_API_LOG"], level=logging.INFO)
    await run.setup()
    await web.TCPSite(run, "127.0.0.1", o.port).start()
    rec, err = await p.create({"id": "operator", "login": "dev"}, "127.0.0.1",
                              {"map": "1", "bots": ["dev", "greedy" if o.opponent == "greedy" else "dev"], "cos": o.cos.split(","), "games": o.games})
    if err:
        sys.exit(err[1])
    say(f"URL http://127.0.0.1:{o.port}/playtest/api/bot/v1")
    say(f"KEY {key}")
    pid, struck = rec["id"], []
    while pid in p.recs:
        for t in await runner.tick():
            await t
        job = await p.claim("offline", rules=("funds", "fog", "units"), bots=["greedy", pt.OUTSIDE, pt.OUTSIDE2])
        if job:
            struck += await worker_game(p, runner, job, bin_path, (terrain, units, cos))
        await asyncio.sleep(0.5)
    done = p.get(pid)
    for s in done["slots"]:
        st = s.get("stats") or {}
        seat = 1 + (s["n"] % 2)
        say(json.dumps({"game": s["n"], "state": s["state"], "bot_seat": seat if o.opponent == "greedy" else "both", "winner": st.get("winner"), "reason": st.get("reason"), "day": st.get("day"), "error": s.get("last_error")}))
    say("strikes:", json.dumps([{k: x.get(k) for k in ("kind", "bot", "seat", "day", "message", "action")} for x in p.strikes_of(pid)] or [x for x in struck if x.get("seat") is not None]))
    await asyncio.sleep(8)      # the bot sees the last result
    await run.cleanup()


asyncio.run(main())
