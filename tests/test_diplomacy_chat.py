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
    assert [t for *_, t in f.q] == ["[Copterbot → all] text 1"]
    docs.append(docs[0])     # and back, as while the relay is replaced: nothing twice
    f.poll()
    assert len(f.q) == 1 and f.seq == 3


def test_a_burst_drops_pact_lines_first():
    clock = Clock()
    ents = [e(i, "pacts" if i % 2 else "message") for i in range(1, 17)]
    f = dc.Follower("http://relay", lambda t: None, None, clock, clock.sleep, fetch=lambda: {"game": 1, "entries": ents})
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
    f = dc.Follower("http://relay", sent.append, None, clock, clock.sleep, fetch=lambda: {"game": 1, "entries": chat + talk}, log=lambda *a: None)
    f.poll()
    while f.send_one():
        pass
    assert sent[:4] == ['[Motion · Copterbot] "Leave the island alone." Nobody lands there until day 9.', "[Second · Roadbot] text 21", "[Against · Honorbot] text 22",
                        '[Council] "Leave the island alone" fails: 22% yes, 78% no, by income.']
    assert len(sent) == dc.QUEUE_MAX


def test_motions_and_results_are_never_dropped_for_room_but_nothing_is_posted_late():
    clock, sent = Clock(), []
    ents = [e(i, tag=("motion", "for", "result")[i % 3]) for i in range(1, 31)]
    f = dc.Follower("http://relay", sent.append, None, clock, clock.sleep, fetch=lambda: {"game": 1, "entries": ents}, log=lambda *a: None)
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
