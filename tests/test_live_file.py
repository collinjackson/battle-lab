"""deploy/stream/live_file.py: the stream page's game as a public file."""
import gzip, importlib.util, io, json, re, urllib.error
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "deploy/stream"
spec = importlib.util.spec_from_file_location("live_file", SRC / "live_file.py")
lf = importlib.util.module_from_spec(spec); spec.loader.exec_module(lf)


def game(n, **k):
    return json.dumps({"v": 1, "at": 1.8e12, "game": 1, "n": n, **k})


def publisher(write):
    t, said = [0.0], []
    return lf.Publisher(write, log=said.append, clock=lambda: t[0]), t, said


def test_only_a_game_within_the_limit_is_published():
    assert lf.checked(game(1)) == game(1).encode()
    for bad in (None, 5, "", "{", "[]", "{}", '{"v":1,"at":1,"game":1}', game(1, x="a" * lf.MAX), game(1, game="1"), game(1, x="\ud800").replace("\\ud800", "\ud800")):
        assert lf.checked(bad) is None


def test_written_when_new_and_at_most_every_two_seconds():
    got = []
    p, t, _ = publisher(got.append)
    for s in range(10):      # a look a second, and a new text each time
        t[0] = float(s); p.take(game(s))
    assert [json.loads(x)["n"] for x in got] == [0, 2, 4, 6, 8]
    t[0] = 20.0; p.take(game(8)); p.take(None)
    assert len(got) == 5


def test_a_failure_backs_off_recovers_and_never_logs_the_address():
    fail = [True]
    got = []

    def write(raw):
        if fail[0]:
            raise urllib.error.HTTPError("https://storage.example/o?X-Goog-Signature=SECRET", 403, "no", {}, io.BytesIO())
        got.append(raw)
    p, t, said = publisher(write)
    for s in range(300):
        t[0] = float(s); p.take(game(s))
    assert p.wait == 60 and len(said) == 1 and "403" in said[0] and "SECRET" not in said[0]
    fail[0] = False
    t[0] = 400.0; p.take(game(400))
    assert len(got) == 1 and p.wait == lf.EVERY and said[-1] == "publishing"


def test_the_put_is_gzipped_with_the_signed_headers(monkeypatch):
    seen = []

    class R(io.BytesIO):
        pass
    monkeypatch.setattr(lf.urllib.request, "urlopen", lambda req, timeout: seen.append(req) or R(b""))
    lf.put("https://storage.example/o?sig", game(3).encode())
    r = seen[0]
    assert r.get_method() == "PUT" and json.loads(gzip.decompress(r.data))["n"] == 3
    assert {k.lower(): v for k, v in r.header_items()} == {k.lower(): v for k, v in lf.HEADERS.items()}


def test_the_port_is_open_only_for_the_kept_page():
    sh = (SRC / "stream.sh").read_text()
    assert sh.count("--remote-debugging") == 1 and re.search(r"== https://battlelab\.tv/\* \]\]; then .*KEEP=\([^)]*--remote-debugging-port=9333\)", sh) and "remote-debugging-address" not in sh
