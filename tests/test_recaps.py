import asyncio, gzip, json, stat, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import recaps  # noqa: E402
import replays  # noqa: E402


class Mem:
    def __init__(self):
        self.d = {}

    def read(self, name):
        return self.d.get(name)

    def write(self, name, text):
        self.d[name] = text


def test_a_game_is_queued_once_made_and_listed_newest_first():
    async def go():
        sent = []
        async def post(body):
            sent.append(body)
            return {"url": f"https://x/{body['gameId']}.mp4", "kind": body["kind"], "game": body["gameId"],
                    "finished": f"2026-11-29T1{len(sent)}:00:00Z", "players": []}
        now = [1000.0]
        r = recaps.Recaps(Mem(), clock=lambda: now[0], post=post)
        assert r.enqueue("arena", 5, [{"turn": 1}])
        assert not r.enqueue("arena", 5)
        r.enqueue("battleground", 6)
        now[0] += recaps.WAIT + 1
        for j in sorted(r.queue, key=lambda j: j["game"]):
            await r.one(j)
        assert [b["gameId"] for b in sent] == [5, 6] and sent[0]["boards"] == [{"turn": 1}]
        assert [x["id"] for x in r.doc()["recaps"]] == ["battleground-6", "arena-5"]
        assert not r.queue and not r.enqueue("arena", 5)
        assert r.doc("arena")["recaps"][0]["url"] == "https://x/5.mp4"
    asyncio.run(go())


def test_not_over_is_tried_again_later_then_given_up():
    async def go():
        async def post(body):
            return {"error": "not over"}
        now = [0.0]
        r = recaps.Recaps(Mem(), clock=lambda: now[0], post=post)
        r.enqueue("battleground", 7)
        for _ in range(recaps.TRIES["not over"][1]):
            await r.one(r.queue[0])
        assert not r.queue and not r.index
    asyncio.run(go())


def test_plays_count_once_an_hour_per_address_and_only_for_listed_videos():
    r = recaps.Recaps(Mem(), clock=lambda: 7200.0)
    r.index = [{"id": "arena-5"}]
    assert r.play("arena-5", "1.2.3.4") == 1
    assert r.play("arena-5", "1.2.3.4") == 1
    assert r.play("arena-5", "5.6.7.8") == 2
    assert r.play("arena-9", "1.2.3.4") is None
    assert not any("1.2.3.4" in str(k) for k in r.seen_ip)   # only a hash is held


def test_battleground_results_since_the_backfill_window():
    r = recaps.Recaps(Mem(), clock=lambda: recaps.parse_time("2026-11-29T20:00:00Z"))
    doc = {"games": [{"game_id": "1", "status": "resolved", "resolved_at": "2026-11-29T19:30:00Z"},
                     {"game_id": "2", "status": "resolved", "resolved_at": "2026-11-29T10:00:00Z"},
                     {"game_id": "3", "status": "cancelled", "resolved_at": "2026-11-29T19:40:00Z"}]}
    assert r.battleground_results(doc, lambda g: {"0": {}}) == 1
    assert [j["game"] for j in r.queue] == [1] and r.payloads["battleground-1"]() == {"0": {}}


def test_the_co_with_the_barred_name_is_shown_and_longer_values_are_not():
    r = recaps.Recaps(Mem())
    r.index = [{"id": "battleground-1", "result": "Ann win.", "players": [{"name": "Ann", "co": "Jake"}, {"name": "Bo", "co": "Fl" "ak"},
                                                                              {"name": "Cy", "co": "Fl" "akBot"}]}]
    e = r.doc()["recaps"][0]
    assert [p["co"] for p in e["players"]] == ["Jake", "Fl" "ak", None] and e["result"] == "Ann wins."


def test_arena_players_get_their_brain_from_the_boards_seats():
    boards = [{"exhibition": {"seats": {"1": {"username": "Roadbot", "engine": "greedy"}, "2": {"username": "Towerbot", "bot": "search"}}}}]
    found = recaps.brains(boards)
    assert found == {"Roadbot": "greedy", "Towerbot": "search"}
    ps = recaps.with_brains([{"name": "Roadbot", "team": "A"}, {"name": "Other"}], found)
    assert ps == [{"name": "Roadbot", "team": "A", "brain": "greedy"}, {"name": "Other"}]
    assert recaps.brains(None) == {} and recaps.brains([{"exhibition": None}]) == {}




def atoll(over=True):
    """A 3-seat game's boards, one a turn: a team of two and a free-for-all seat."""
    ps = [{"id": 2, "order": 2, "team": "A", "co": "Andy"}, {"id": 1, "order": 1, "team": "A", "co": "Andy"}, {"id": 3, "order": 3, "team": "B", "co": "Max"}]
    b = lambda t, **k: {"format": "libaw-storyboard", "game": 77, "turn": t, "day": t, "names": {"1": "Fixbot", "2": "Wrenchbot", "3": "Luckbot"},
                        "countries": {"1": "os"}, "start": {"players": ps, "fog": True}, "steps": [{"type": "end"}], "captions": {"0": "x"},
                        "exhibition": {"map": "Atoll", "recap_label": "Playtest", "seats": {"1": {"name": "Fixbot", "engine": "search AI", "persona": "p"}}}, **k}
    return [b(1), b(2), b(4, **({"over": {"winners": ["1", "2"], "losers": ["3"], "message": "Day limit (30): most properties"}} if over else {}))]


def test_an_arena_game_is_listed_with_its_replay_though_its_short_fails():
    async def go(store, post, **job):
        r = recaps.Recaps(store, clock=lambda: 1000.0, post=post)
        r.make_arena_replay = replays.Replays(store).make_arena
        r.arena_boards = lambda g: atoll()
        told = []
        async def on_new(e):
            told.append(e.get("url"))
        r.on_new = on_new
        assert r.enqueue("arena", 77, **job)
        while r.queue:
            await r.one(r.queue[0])
        return r, told

    async def bad(body):
        raise TimeoutError()
    store = BytesMem()
    r, told = asyncio.run(go(store, bad))
    e, = r.doc()["recaps"]
    assert e["replay"] == "/replay.json?id=arena-77" and not e.get("url") and told == [None]
    assert e["playtest"] == {"label": "Playtest", "id": None} and e["map"] == "Atoll" and e["days"] == 4
    assert e["result"] == "Fixbot and Wrenchbot win." and e["reason"] == "Day limit (30): most properties"
    assert [(p["name"], p["team"], p.get("brain")) for p in e["players"]] == [("Fixbot", "A", "search AI"), ("Wrenchbot", "A", None), ("Luckbot", "B", None)]
    doc = json.loads(gzip.decompress(replays.Replays(store).read("arena-77")))
    assert [(t["turn"], t.get("gap")) for t in doc["turns"]] == [(1, None), (2, None), (4, 1)]
    assert not doc["turns"][0]["start"]["fog"] and not {"exhibition", "captions"} & set(doc["turns"][0])
    assert not r.enqueue("arena", 77) and r.enqueue("arena", 77, short=True)   # listed: only a backfill asks for its Short again

    async def good(body):
        assert len(body["boards"]) == 3
        return {"url": "https://x/v.mp4", "kind": "arena", "game": 77, "finished": "2026-12-24T20:00:00Z", "players": [], "replay": "https://x/g.json"}
    r, told = asyncio.run(go(BytesMem(), good, label="Playtest", finished="2026-12-24T12:00:00Z"))
    e, = r.doc()["recaps"]
    assert e["url"] == "https://x/v.mp4" and e["replay"] == "https://x/g.json" and e["finished"] == "2026-12-24T12:00:00Z" and told == [None, "https://x/v.mp4"]
    assert e["playtest"]["label"] == "Playtest"

    r, _ = asyncio.run(go(BytesMem(), None, short=False))   # its replay only: the service is never asked
    assert r.doc()["recaps"][0]["replay"] and not r.queue


def test_a_game_with_no_end_is_not_listed():
    assert recaps.arena_entry(77, atoll(over=False)) is None and recaps.arena_entry(77, []) is None


class BytesMem(Mem):
    def read_bytes(self, name):
        return self.d.get(name)

    def write_bytes(self, name, data):
        self.d[name] = data

    def list(self, prefix):
        return sorted(k for k in self.d if k.startswith(prefix))


def fake_bin(tmp_path, fog=False):
    """Stands in for awbw-replay --game-storyboard: one storyboard per turn file, its day from the record."""
    p = tmp_path / "awbw-replay"
    p.write_text(f"""#!{sys.executable}
import json, os, sys
d = sys.argv[2]
turns = [{{"format": "libaw-storyboard", "day": json.load(open(os.path.join(d, f)))["day"], "start": {{"fog": {fog!r}}}, "steps": []}}
         for f in sorted(os.listdir(d)) if f.startswith("turn-")]
print(json.dumps({{"format": "libaw-game", "turns": turns}}))
""")
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    return str(p)


def test_a_replay_is_made_from_kept_and_walker_turns_and_notes_a_gap(tmp_path):
    store = BytesMem()
    rp = replays.Replays(store, fake_bin(tmp_path))
    assert rp.keep(9, {0: {"day": 1}, 1: {"day": 1}}) == 2
    assert rp.keep(9, {"0": {"day": 1}, "1": {"day": 1}}) == 0          # kept once
    rid = rp.make(9, {"4": {"day": 3}})                                   # turns 2 and 3 never seen
    doc = json.loads(gzip.decompress(store.d["replays/battleground-9.json.gz"]))
    assert rid == "battleground-9" and doc["game"] == 9 and doc["missing"] == 2
    assert [(t["index"], t.get("gap")) for t in doc["turns"]] == [(0, None), (1, None), (4, 2)]
    assert replays.Replays(store, "x").read("battleground-9") == store.d["replays/battleground-9.json.gz"]
    assert rp.read("../etc") is None


def test_fog_games_and_single_turns_get_no_replay(tmp_path):
    store = BytesMem()
    assert replays.Replays(store, fake_bin(tmp_path)).make(3, {"0": {"day": 1}}) is None
    assert replays.Replays(store, fake_bin(tmp_path, fog=True)).make(3, {"0": {"day": 1}, "1": {"day": 1}}) is None


def test_battleground_recaps_get_their_replay_and_old_ones_are_backfilled():
    async def go():
        async def post(body):
            return {"url": "https://x/v.mp4", "kind": body["kind"], "game": body["gameId"], "finished": "2026-11-29T10:00:00Z"}
        r = recaps.Recaps(Mem(), clock=lambda: 1e9, post=post)
        r.index = [{"id": "battleground-1", "kind": "battleground", "game": 1}, {"id": "battleground-2", "kind": "battleground", "game": 2}]
        r.make_replay = lambda g: f"battleground-{g}" if g != 2 else None
        await r.backfill_replays()
        assert [x.get("replay") for x in r.index] == ["/replay.json?id=battleground-1", None]
        r.enqueue("battleground", 5, at=0)
        await r.one(r.queue[0])
        assert next(x for x in r.doc()["recaps"] if x["game"] == 5)["replay"] == "/replay.json?id=battleground-5"
    asyncio.run(go())


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f(); print("ok", k)


def test_arena_recaps_keep_a_generated_maps_credit():
    c = {"text": "Generated by npiriou's awbw-map-generator", "url": "https://github.com/npiriou/awbw-map-generator", "seed": 7}
    boards = [{"exhibition": {"map": "Mountain Pass Road"}}, {"exhibition": {"map": "Mountain Pass Road", "map_credit": c}}]
    assert recaps.map_credit(boards) == c
    assert recaps.map_credit([{"exhibition": {"map": "Amber Valley"}}]) is None


def results(*games):
    return {"games": [{"game_id": str(g), "status": "resolved", "resolved_at": "2026-12-25T08:00:00Z"} for g in games]}


def test_a_recap_given_up_is_not_queued_again_from_the_results():
    async def go():
        async def post(body):
            return {"error": "not over"}
        store, now = Mem(), [recaps.parse_time("2026-12-25T08:10:00Z")]
        r = recaps.Recaps(store, clock=lambda: now[0], post=post)
        assert r.battleground_results(results(7)) == 1
        while r.queue:
            await r.one(r.queue[0])
        assert r.battleground_results(results(7)) == 0 and not r.queue
        again = recaps.Recaps(store, clock=lambda: now[0], post=post)   # nor after a restart
        assert again.battleground_results(results(7, 8)) == 1 and again.queue[0]["game"] == 8
        assert r.problem() is None   # a game that never ends is no failure
    asyncio.run(go())


def test_while_awbw_hangs_one_recap_asks_and_health_says_so():
    """2026-12-25: AWBW's replay API hung; every queued recap asked it every 10 minutes, for ever."""
    async def go():
        up, asked = [False], []

        async def post(body):
            nonlocal asked
            asked.append((now[0], body["gameId"]))
            return {"url": "https://x/y.mp4", "game": body["gameId"]} if up[0] or body["kind"] == "arena" else {"error": "TimeoutError"}
        now = [recaps.parse_time("2026-12-25T08:10:00Z")]
        r = recaps.Recaps(Mem(), clock=lambda: now[0], post=post)
        r.battleground_results(results(1, 2, 3, 4))

        async def pass_s(s):
            for _ in range(int(s // 60)):
                now[0] += 60
                while due := [j for j in r.queue if j["due"] <= now[0]]:
                    await r.one(min(due, key=lambda j: j["due"]))
        await pass_s(1800)
        assert len(asked) == 1 and r.problem() is None
        r.enqueue("arena", 50)   # an Arena recap working says nothing about AWBW
        await pass_s(3600)
        asked = [x for x in asked if x[1] != 50]
        assert len(asked) == 3 and "failed 3 times" in r.problem()
        up[0] = True
        await pass_s(1860)
        assert not r.queue and len(r.index) == 5 and r.problem() is None
    asyncio.run(go())
