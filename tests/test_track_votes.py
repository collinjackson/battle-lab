import json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import track_votes as tv  # noqa: E402


class MemStore:
    def __init__(self):
        self.d = {}

    def read(self, n):
        return self.d.get(n)

    def write(self, n, t):
        self.d[n] = t


A, B = "a" * 20, "b" * 20


def body(track="endless-blitz", voter=A, v=1):
    return json.dumps({"track": track, "voter": voter, "v": v})


def test_one_vote_a_browser_and_it_can_change():
    v = tv.TrackVotes(MemStore())
    assert v.vote(body()) == {"track": "endless-blitz", "up": 1, "down": 0, "mine": 1}
    assert v.vote(body())["up"] == 1                     # the same vote again: still one
    assert v.vote(body(voter=B, v=-1)) == {"track": "endless-blitz", "up": 1, "down": 1, "mine": -1}
    assert v.vote(body(v=-1))["down"] == 2              # A changes their mind
    assert v.vote(body(v=0)) == {"track": "endless-blitz", "up": 0, "down": 1, "mine": 0}   # and takes it back
    assert v.mine(B, "endless-blitz") == -1 and v.mine(A, "endless-blitz") == 0


def test_refuses_bad_bodies_and_unknown_tracks():
    v = tv.TrackVotes(MemStore(), tracks={"endless-blitz"})
    for b in ["", "{", "[]", body(track="endless-nope"), body(track="../x"), body(voter="short"),
              body(v=2), body(v=True), json.dumps({"track": "endless-blitz", "voter": A}), "x" * 300]:
        assert v.vote(b) is None, b
    assert v.vote(body())["up"] == 1


def test_only_a_hash_of_the_voter_is_kept_and_it_survives_a_restart():
    s = MemStore()
    v = tv.TrackVotes(s)
    v.vote(body()); v.vote(body(track="endless-march", voter=B, v=-1))
    assert v.flush() and not v.flush()                  # nothing new: no write
    assert A not in s.d[tv.NAME] and B not in s.d[tv.NAME]
    v2 = tv.TrackVotes(s)
    assert v2.tally() == [{"track": "endless-blitz", "up": 1, "down": 0}, {"track": "endless-march", "up": 0, "down": 1}]


def test_rate_limit():
    t = [0.0]
    v = tv.TrackVotes(MemStore(), clock=lambda: t[0])
    for i in range(tv.RATE):
        assert v.vote(body(voter=f"{i:020d}"))
    assert v.vote(body(voter="z" * 20)) is None
    t[0] += 61
    assert v.vote(body(voter="z" * 20))


def test_routes(tmp_path):
    import asyncio
    from aiohttp.test_utils import TestClient, TestServer
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
    import app as appmod

    async def go():
        a = appmod.make_app(store=appmod.LocalStore(tmp_path), background=False)
        async with TestClient(TestServer(a)) as c:
            r = await c.post("/music/vote", data=body())
            assert r.status == 200 and (await r.json())["up"] == 1
            assert r.headers["Access-Control-Allow-Origin"] == "*"
            r = await c.post("/music/vote", data=body(track="endless-not-a-track"))
            assert r.status == 400
            r = await c.get(f"/music/votes.json?voter={A}")
            assert (await r.json())["tracks"] == [{"track": "endless-blitz", "up": 1, "down": 0, "mine": 1}]
    asyncio.run(go())
