import gzip, json, sys, zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import previews  # noqa: E402

TMAP = {"1": {"base": "plain"}, "3": {"base": "wood"}, "28": {"base": "sea"}, "34": {"base": "plain", "building": "city"}}


def doc():
    turn = {"countries": {"7": "os"}, "start": {"width": 3, "height": 2, "terrain": [1, 3, 28, 1, 1, 1],
            "buildings": [[0, 1, {"terrain": 34, "owner": 7}], [2, 1, {"terrain": 34, "owner": None}]],
            "units": {"1": {"x": 1, "y": 1, "owner": 7, "carried_by": None}}}}
    return {"format": "libaw-game", "turns": [turn, {"start": {"broken": True}}], "version": 1}


def test_first_turn_reads_only_the_first():
    raw = gzip.compress(json.dumps(doc()).encode())
    assert previews.first_turn(raw)["start"]["width"] == 3


def test_preview_and_png():
    p = previews.preview_of(doc()["turns"][0], previews.letters(TMAP))
    assert p["t"] == "pfsbpb" and p["b"] == [[3, "os"]] and p["u"] == [[4, "os"]]
    png = previews.png(p)
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    raw = zlib.decompress(png[png.index(b"IDAT") + 4:png.index(b"IEND") - 8])
    assert raw[1:4] == bytes(previews.TERRAIN["p"]) and raw[11:14] == bytes(previews.ARMY["os"])   # row 2 (10 bytes a row), tile 0


def test_store_and_ids(tmp_path):
    class Store:
        def __init__(self): self.d = {"replays/battleground-5.json.gz": gzip.compress(json.dumps(doc()).encode())}
        def read_bytes(self, n): return self.d.get(n)
        def write_bytes(self, n, b): self.d[n] = b
    class Replays: cache = {}
    tm = tmp_path / "web/assets"; tm.mkdir(parents=True); (tm / "terrain-map.json").write_text(json.dumps(TMAP))
    s = Store(); pv = previews.Previews(s, Replays(), tmp_path)
    assert pv.get("battleground-5")[:4] == b"\x89PNG" and "previews/battleground-5.png" in s.d
    assert pv.get("../etc") is None and pv.get("battleground-6") is None


def test_arena_game_file(tmp_path):
    class Store:
        def __init__(self): self.d = {}
        def read_bytes(self, n): return self.d.get(n)
        def write_bytes(self, n, b): self.d[n] = b
    class Replays: cache = {}
    tm = tmp_path / "web/assets"; tm.mkdir(parents=True); (tm / "terrain-map.json").write_text(json.dumps(TMAP))
    asked = []
    def fetch(n):
        asked.append(n)
        return gzip.compress(json.dumps(doc()["turns"]).encode()) if n == "17" else None
    s = Store(); pv = previews.Previews(s, Replays(), tmp_path, fetch=fetch)
    assert previews.first_turn(json.dumps(doc()["turns"]).encode())["start"]["width"] == 3
    assert pv.get("arena-17")[:4] == b"\x89PNG" and "previews/arena-17.png" in s.d
    assert pv.get("arena-18") is None and pv.get("arena-x") is None and asked == ["17", "18"]
