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
                    fetch=lambda: docs[-1], log=lambda *a: None)
    f.poll()
    while f.send_one():
        pass
    assert [t for _, t in sent] == ["[Copterbot → all] text 2", "[Copterbot → all] text 3"]   # 1 was stale
    assert sent[1][0] - sent[0][0] >= dc.PACE
    f.poll()
    assert not f.q   # nothing twice
    # A restart resumes where it was.
    g = dc.Follower("http://relay", lambda t: None, tmp_path / "s.json", clock, clock.sleep, fetch=lambda: docs[-1])
    g.poll()
    assert not g.q
    docs.append({"game": 6, "entries": [e(1, at=clock.t)]})
    f.poll()
    assert [t for _, t in f.q] == ["[Copterbot → all] text 1"]


def test_a_burst_drops_pact_lines_first():
    clock = Clock()
    ents = [e(i, "pacts" if i % 2 else "message") for i in range(1, 17)]
    f = dc.Follower("http://relay", lambda t: None, None, clock, clock.sleep, fetch=lambda: {"game": 1, "entries": ents})
    f.poll()
    assert len(f.q) == dc.QUEUE_MAX and sum(1 for ev, _ in f.q if ev == "message") == 8


def test_paced_spaces_every_caller():
    import time
    got = []
    s = dc.paced(lambda t: got.append(time.time()), gap=0.05)
    s("a"); s("b")
    assert got[1] - got[0] >= 0.045
