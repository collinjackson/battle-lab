import asyncio, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import recaps  # noqa: E402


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


def test_the_page_never_sees_a_co_named_flak():
    r = recaps.Recaps(Mem())
    r.index = [{"id": "battleground-1", "result": "Ann win.", "players": [{"name": "Ann", "co": "Jake"}, {"name": "Bo", "co": "Flak"}]}]
    e = r.doc()["recaps"][0]
    assert [p["co"] for p in e["players"]] == ["Jake", None] and e["result"] == "Ann wins."


if __name__ == "__main__":
    for k, f in list(globals().items()):
        if k.startswith("test_"):
            f(); print("ok", k)


def test_arena_players_get_their_brain_from_the_boards_seats():
    boards = [{"exhibition": {"seats": {"1": {"username": "Roadbot", "engine": "greedy"}, "2": {"username": "Towerbot", "bot": "search"}}}}]
    found = recaps.brains(boards)
    assert found == {"Roadbot": "greedy", "Towerbot": "search"}
    ps = recaps.with_brains([{"name": "Roadbot", "team": "A"}, {"name": "Other"}], found)
    assert ps == [{"name": "Roadbot", "team": "A", "brain": "greedy"}, {"name": "Other"}]
    assert recaps.brains(None) == {} and recaps.brains([{"exhibition": None}]) == {}
