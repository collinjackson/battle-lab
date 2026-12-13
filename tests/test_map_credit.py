import asyncio, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import map_credit  # noqa: E402


class Store(dict):
    def read(self, k): return self.get(k)
    def write(self, k, v): self[k] = v


def run(c): return asyncio.run(c)


def test_arena_names_resolve_without_a_request():
    asked = []
    async def fetch(mid): asked.append(mid)
    mc = map_credit.MapCredit(Store(), fetch)
    c = run(mc.credit(name="Chasing Light"))
    assert c == {"id": 152051, "name": "Chasing Light v5.0", "author": "UrBooksROverdue",
                 "url": "https://awbw.amarriner.com/prevmaps.php?maps_id=152051"}
    assert run(mc.credit(name="A Hope Forlorn (verified)"))["id"] == 77060       # the feed's note is dropped
    assert run(mc.credit(name="Divergences by Web: learned 5v7"))["author"] == "FunnyManInAClownWorld"
    assert run(mc.credit(name="What if: AIRPORTS"))["id"] == 191077
    assert asked == []


def test_a_map_libaw_made_has_no_credit():
    async def fetch(mid): raise AssertionError("no request for a name we don't know")
    assert run(map_credit.MapCredit(Store(), fetch).credit(name="Skirmish")) is None


def test_unknown_id_fetched_once_and_kept():
    asked = []
    async def fetch(mid):
        asked.append(mid); return {"Name": "Xeno", "Author": "Someone", "Terrain Map": "..."}
    st = Store()
    mc = map_credit.MapCredit(st, fetch)
    async def both(): return await asyncio.gather(mc.credit(mid=5), mc.credit(mid=5))
    a, b = run(both())
    assert a == b and a["name"] == "Xeno" and a["author"] == "Someone" and asked == [5]
    assert json.loads(st["awbw/map-credit/5.json"]) == {"Name": "Xeno", "Author": "Someone"}
    mc2 = map_credit.MapCredit(st, fetch)                  # a restart: read from the store
    assert run(mc2.credit(mid=5))["name"] == "Xeno" and asked == [5]


def test_a_spectated_games_map_info_is_used_and_a_failure_waits():
    st = Store({"awbw/maps/9.json": json.dumps({"Name": "Nine", "Author": "N", "Terrain Map": "x"})})
    asked, now = [], [1000.0]
    async def fetch(mid): asked.append(mid)
    mc = map_credit.MapCredit(st, fetch, clock=lambda: now[0])
    assert run(mc.credit(mid=9))["author"] == "N" and asked == []
    assert run(mc.credit(mid=77)) is None and asked == [77]
    assert run(mc.credit(mid=77)) is None and asked == [77]    # not retried for an hour
    now[0] += 3601
    assert run(mc.credit(mid=77)) is None and asked == [77, 77]


def test_learned_names():
    mc = map_credit.MapCredit(Store(), None)
    mc.learn("Xeno", 5)
    assert mc.id_of("xeno") == 5
