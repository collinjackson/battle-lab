"""Arena diplomacy in Twitch chat (desk/diplomacy_chat.py): the line format, pacing, skipping a backlog,
following a new game, and dropping pact lines first in a burst."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "desk"))
import diplomacy_chat as dc  # noqa: E402


def e(seq, event="message", at=1000.0, **kw):
    return {"seq": seq, "at": at, "event": event, "name": "Copterbot", "pid": 1, "text": f"text {seq}", "to": "all", **kw}


def test_lines():
    assert dc.line(e(1)) == "[Copterbot → all] text 1"
    assert dc.line(e(1, to=["Honorbot", "Roadbot"])) == "[Copterbot → Honorbot, Roadbot] text 1"
    assert dc.line(e(1, "pacts", text="Copterbot pledges Honorbot (no attacks)")) == "[Pact] Copterbot pledges Honorbot (no attacks)"
    assert dc.line(e(1, "betrayal", text="Copterbot broke its pact with Honorbot")) == "[Betrayal] Copterbot broke its pact with Honorbot"
    assert len(dc.line(e(1, text="x" * 900))) == 400


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


def test_follow_pace_and_new_game(tmp_path):
    clock, sent = Clock(), []
    docs = [{"game": 5, "entries": [e(1, at=500.0), e(2), e(3)]}]
    f = dc.Follower("http://relay", lambda t: sent.append((clock.t, t)), tmp_path / "s.json", clock, clock.sleep,
                    fetch=lambda g, n: docs[-1], log=lambda *a: None, shown=lambda: docs[-1]["game"])
    f.poll()
    while f.send_one():
        pass
    assert [t for _, t in sent] == ["[Copterbot → all] text 2", "[Copterbot → all] text 3"]   # 1 was stale
    assert sent[1][0] - sent[0][0] >= dc.PACE
    f.poll()
    assert not f.q   # nothing twice
    # A restart resumes where it was.
    g = dc.Follower("http://relay", lambda t: None, tmp_path / "s.json", clock, clock.sleep, fetch=lambda g, n: docs[-1], shown=lambda: docs[-1]["game"])
    g.poll()
    assert not g.q
    clock.t += dc.LOOK
    docs.append({"game": 6, "entries": [e(1, at=clock.t)]})
    f.poll()
    assert [t for *_, t in f.q] == ["[Copterbot → all] text 1"]
    clock.t += dc.LOOK
    docs.append(docs[0])     # and back: nothing twice, and what waited from the other game is gone
    f.poll()
    assert not f.q and f.seq == 3


class Relay:
    """The relay's pages: a house game 5 with its talk, and the League feed."""

    def __init__(self, clock):
        self.clock, self.mode, self.playing, self.featured, self.talk, self.down, self.age = clock, {"mode": "arena"}, [], None, {"5": [], "1784322": []}, set(), 0
        self.own = {"game": 5, "live": True}

    def __call__(self, path):
        path, _, q = path.partition("?")
        if path in self.down:
            raise OSError("502")
        if path == "/stream-mode.json":
            return self.mode
        if path == "/exhibition.json":
            return self.own
        if path == "/league/api/live.json":
            return {"at": int(self.clock() - self.age), "rows": [], "playing": [{"key": k, "href": "/replay?game=x"} for k in self.playing], "featured": self.featured}
        g, after = (x.split("=")[1] for x in q.split("&"))
        lst = [x for x in self.talk[g] if x["seq"] > int(after)]
        return {"game": int(g), "entries": lst, "seq": len(self.talk[g])}

    def say(self, game, text):
        lst = self.talk[str(game)]
        lst.append(e(len(lst) + 1, at=self.clock(), game=game, text=text))


def follower(tmp_path=None):
    clock, sent = Clock(), []
    clock.t = 1.8e9
    relay = Relay(clock)
    f = dc.Follower("http://relay", lambda t: sent.append(t.split("] ")[1]), tmp_path and tmp_path / "s.json", clock, clock.sleep, log=lambda *a: None)
    f._get = relay
    f.shown = dc.Stream(relay, clock).game

    def run(s):
        end = clock.t + s
        while clock.t < end:
            f.poll()
            while f.send_one():
                pass
            clock.t += dc.POLL
    return clock, relay, sent, run


def test_the_house_game_is_silent_while_a_rated_game_is_on(tmp_path):
    clock, relay, sent, run = follower(tmp_path)
    relay.playing, relay.featured = ["league:a"], "league:a"
    for i in range(20):
        relay.say(5, f"during {i}")
        run(60)
    assert not sent
    relay.playing, relay.featured = [], None       # over: the page may still be replaying it
    relay.say(5, "just after")
    run(dc.LINGER - 60)
    relay.say(5, "a minute early")
    run(120)
    assert not sent                                 # nothing was saved up
    relay.say(5, "now")
    run(10)
    assert sent == ["now"]
    relay.playing, relay.featured = ["league:b"], "league:b"
    run(dc.LOOK)
    relay.say(5, "too late")
    run(300)
    assert sent == ["now"]


def test_a_rated_game_stays_up_until_it_ends_though_the_feed_features_none():
    clock, relay, sent, run = follower()
    relay.playing, relay.featured = ["league:a"], "league:a"
    run(30)
    relay.featured = None
    for _ in range(30):
        relay.say(5, "no")
        run(60)
    assert not sent


def test_after_a_start_nothing_until_it_is_sure():
    clock, relay, sent, run = follower()
    relay.say(5, "no")
    run(dc.LINGER - 30)
    assert not sent
    run(60)
    relay.say(5, "yes")
    run(10)
    assert sent == ["yes"]


def test_not_knowing_posts_nothing():
    for breaks in ("/stream-mode.json", "/league/api/live.json", "/exhibition.json", "old feed", "battleground", "not live", "another game"):
        clock, relay, sent, run = follower()
        run(dc.LINGER + 30)
        relay.say(5, "fine")
        run(10)
        assert sent == ["fine"], breaks
        if breaks.startswith("/"):
            relay.down.add(breaks)
        elif breaks == "old feed":
            relay.age = 600
        elif breaks == "battleground":
            relay.mode = {"mode": "battleground", "game": "1789393"}
        elif breaks == "not live":
            relay.own = {"game": 5, "live": False}
        else:
            relay.own, relay.talk["6"] = {"game": 6, "live": True}, []
        run(dc.LOOK)
        relay.say(5, "no")
        run(60)
        assert sent == ["fine"], breaks


def test_a_featured_game_has_its_own_talk_and_not_the_house_games():
    clock, relay, sent, run = follower()
    relay.mode = {"mode": "featured", "game": "1784322"}
    run(30)
    relay.say(5, "house")
    relay.say(1784322, "theirs")
    run(30)
    assert sent == ["theirs"]


def test_a_burst_drops_pact_lines_first():
    clock = Clock()
    ents = [e(i, "pacts" if i % 2 else "message") for i in range(1, 17)]
    f = dc.Follower("http://relay", lambda t: None, None, clock, clock.sleep, fetch=lambda g, n: {"game": 1, "entries": ents}, shown=lambda: 1)
    f.poll()
    assert len(f.q) == dc.QUEUE_MAX and sum(1 for r, *_ in f.q if r == 1) == 8


def test_paced_spaces_every_caller():
    import time
    got = []
    s = dc.paced(lambda t: got.append(time.time()), gap=0.05)
    s("a"); s("b")
    assert got[1] - got[0] >= 0.045


def test_a_burst_is_saved_in_few_writes_and_a_failed_save_is_retried():
    import diplomacy, json, time

    class Store:
        d, n, fail = {}, 0, 1

        def read(self, name):
            return self.d.get(name)

        def write(self, name, text):
            self.n += 1
            if self.fail:
                self.fail -= 1
                raise OSError("429")
            self.d[name] = text
    st = Store()
    log = diplomacy.Log(st, save_s=0.02, log=lambda *a: None)
    lines = [{"kind": "diplomacy", "event": "message", "game": 5, "turn": i, "text": "hi"} for i in range(400)]
    assert all(log.add(e) for e in lines)          # the store failing doesn't fail the feed
    assert not any(log.add(e) for e in lines)      # resent from the start: none kept twice
    end = time.time() + 5
    while time.time() < end and len(st.d) < 2:
        time.sleep(0.02)
    log.save()
    assert len(json.loads(st.d["diplomacy/5.json"])) == 400 and json.loads(st.d["diplomacy/index.json"])[0]["entries"] == 400
    assert st.n < 20


def test_a_debate_reads_by_itself_and_outlives_the_chatter():
    clock, sent = Clock(), []
    chat = [e(i, at=1000.0) for i in range(1, 12)]
    talk = [e(20, tag="motion", name="Copterbot", text='"Leave the island alone." Nobody lands there until day 9.'), e(21, tag="second", name="Roadbot"),
            e(22, tag="against", name="Honorbot"), e(23, tag="result", name="The council", text='"Leave the island alone" fails: 22% yes, 78% no, by income.')]
    f = dc.Follower("http://relay", sent.append, None, clock, clock.sleep, fetch=lambda g, n: {"game": 1, "entries": chat + talk}, log=lambda *a: None, shown=lambda: 1)
    f.poll()
    while f.send_one():
        pass
    assert sent[:4] == ['[Motion · Copterbot] "Leave the island alone." Nobody lands there until day 9.', "[Second · Roadbot] text 21", "[Against · Honorbot] text 22",
                        '[Council] "Leave the island alone" fails: 22% yes, 78% no, by income.']
    assert len(sent) == dc.QUEUE_MAX


def test_motions_and_results_are_never_dropped_for_room_but_nothing_is_posted_late():
    clock, sent = Clock(), []
    ents = [e(i, tag=("motion", "for", "result")[i % 3]) for i in range(1, 31)]
    f = dc.Follower("http://relay", sent.append, None, clock, clock.sleep, fetch=lambda g, n: {"game": 1, "entries": ents}, log=lambda *a: None, shown=lambda: 1)
    f.poll()
    assert len(f.q) == 20
    clock.t += dc.STALE + 1
    while f.send_one():
        pass
    assert not sent


def test_the_relay_keeps_only_known_tags():
    import diplomacy
    m = {"kind": "diplomacy", "event": "message", "game": 1, "text": "x"}
    assert diplomacy.entry({**m, "tag": "motion"})["tag"] == "motion"
    assert "tag" not in diplomacy.entry({**m, "tag": "secret plan"}) and "tag" not in diplomacy.entry({**m, "event": "vote", "tag": "for"})


def test_a_debate_names_its_motion_by_number():
    import diplomacy
    m = {"kind": "diplomacy", "event": "message", "game": 7, "pid": 3, "name": "Andy", "co": "Andy", "text": "No.", "to": "all"}
    keep = lambda **k: diplomacy.entry({**m, **k})
    assert dc.line(keep(tag="motion", motion=3)) == "[Motion 3 · Andy] No." and dc.line(keep(tag="against", motion=3)) == "[Against motion 3 · Andy] No."
    assert dc.line(keep(tag="taken", motion=3)) == "[Change to motion 3 accepted · Andy] No." and dc.line(keep(tag="for")) == "[For · Andy] No."
    assert "motion" not in keep(motion=3) and all("motion" not in keep(tag="for", motion=x) for x in ("3", True, 0, -1, None))
