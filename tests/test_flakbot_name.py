"""FlakBot, called FlakBot 53 until January 2027 (playtest.FLAKBOT_WAS): what was kept from then is shown with its name now, and FlakBot 13 is another bot wherever a name is looked up."""
import gzip, json, re
from pathlib import Path

import pytest

from test_cancel import ADA, server
from test_my_bots import world
from test_playtest import game, make
from test_profiles import made
from test_playtest_bots import run
import api_bots
import ladder as L
import league_live
import playtest as pt
import practice as PR
import profiles as PF

ROOT = Path(__file__).resolve().parents[1]
WAS = {"house": "flakbot", "variant": "search", "name": "FlakBot 53"}
NOW, OLDEST = {**WAS, "name": "FlakBot"}, {"house": "flakbot", "variant": "search"}
THIRTEEN = {"house": "flakbot", "variant": "learned", "name": "FlakBot 13"}


def test_a_record_from_any_time_is_the_same_bot():
    for spec in (WAS, NOW, OLDEST):
        x = pt.spec_public(spec)
        assert (pt.flakbot_id(spec), pt.label_of(spec), x["id"], x["label"], pt.variant_of(spec)) == ("flakbot", "FlakBot", "flakbot", "FlakBot", "search")
    x = pt.spec_public(THIRTEEN)
    assert (pt.flakbot_id(THIRTEEN), pt.label_of(THIRTEEN), x["id"], x["label"], pt.variant_of(THIRTEEN)) == ("flakbot-13", "FlakBot 13", "flakbot-13", "FlakBot 13", "learned")
    assert pt.FLAKBOTS["flakbot"]["note"] == pt.spec_public(WAS)["note"] != pt.spec_public(THIRTEEN)["note"]
    assert [pt.name_now(n) for n in ("FlakBot 53", "FlakBot", "FlakBot 13", "FlakBot 530", "Greedy", None)] == ["FlakBot", "FlakBot", "FlakBot 13", "FlakBot 530", "Greedy", None]


def test_what_was_kept_is_served_with_its_name_now_and_never_written_again(tmp_path):
    p, _ = make(tmp_path)

    async def test(w):
        rec, err = await p.create(ADA, "ip", {"map": "7", "games": 2})
        assert err is None and rec["lineup"] == [NOW, NOW]
        rec["lineup"] = [WAS, THIRTEEN]
        doc = json.loads(gzip.decompress(game()))
        doc["meta"] = {"players": [{"name": "FlakBot 53 (A)"}, {"name": "FlakBot 13 (B)"}]}
        doc["turns"][-1].update(names={"1": "FlakBot 53 (A)", "2": "FlakBot 13 (B)"}, over={"winners": ["1"], "losers": ["2"], "message": "FlakBot 13 (B) resigns"})
        kept = gzip.compress(json.dumps(doc).encode())
        for s in rec["slots"]:
            s.update(state="claimed", by="offline", at=int(p.clock()))
        assert (await p.result(rec["id"], 0, kept))[0]
        file = f"playtest/g/{rec['id']}-0.json.gz"
        before = p.store.read_bytes(file)
        status, got = await w.call("GET", f"/playtest/api/p/{rec['id']}/game/0.json")
        assert status == 200 and "FlakBot 53" not in json.dumps(got) and "FlakBot 53" in gzip.decompress(before).decode()
        assert got["meta"]["players"] == [{"name": "FlakBot (A)"}, {"name": "FlakBot 13 (B)"}] and got["turns"][-1]["over"]["message"] == "FlakBot 13 (B) resigns"
        assert p.store.read_bytes(file) == before
        status, d = await w.call("GET", f"/playtest/api/p/{rec['id']}.json")
        assert status == 200 and [x["label"] for x in d["lineup"]] == ["FlakBot", "FlakBot 13"] and "FlakBot 53" not in json.dumps(d)
        assert pt.summary_of(rec)["lineup"] == ["FlakBot", "FlakBot 13"]
        # A report kept from then says the old name, and stays as it is in the record.
        assert (await p.result(rec["id"], 1, kept))[0] and rec["status"] == "done"
        rec["report"]["bots"]["A"]["label"] = "FlakBot 53"
        status, d = await w.call("GET", f"/playtest/api/p/{rec['id']}.json")
        assert status == 200 and [d["report"]["bots"][k]["label"] for k in "AB"] == ["FlakBot", "FlakBot 13"] and "FlakBot 53" not in json.dumps(d)
        assert {**d["report"]["bots"]["A"], "label": 0} == {**rec["report"]["bots"]["A"], "label": 0} and rec["report"]["bots"]["A"]["label"] == "FlakBot 53"
        assert pt.names_now({"lineup": [NOW, THIRTEEN]}, kept) is kept        # nothing to look for
    server(test, p)


def test_its_page_and_the_old_links(tmp_path):
    async def go(w):
        p = made(w)
        for name in ("flakbot", "flakbot-53", "FlakBot-53", "FlakBot"):
            assert p.page(name)["name"] == "FlakBot" and p.page(name)["pick"] == "flakbot", name
        assert p.page("flakbot")["version"] == "53.1" and p.page("flakbot-13")["name"] == "FlakBot 13" and p.page("flakbot-13")["version"] is None
        assert p.page("flakbot-5") is p.page("flakbot-1") is p.page("flakbot-530") is None

        def add(i, *lineup):
            w.p.index[f"{i:08x}"] = {"id": f"{i:08x}", "created": i, "visibility": "public", "twitch_id": "9", "status": "done", "bot": None, "games": 2, "map": {"id": 1, "name": f"Map {i}", "author": "x"}, "lineup": [pt.label_of(x) for x in lineup]}
        add(1, WAS, {"house": "greedy"}), add(2, THIRTEEN, {"house": "greedy"}), add(3, OLDEST, {"house": "jakeman"}), add(4, NOW, THIRTEEN)
        ids = lambda n: [int(x["id"], 16) for x in made(w).page(n)["playtests"]]
        assert ids("flakbot") == ids("flakbot-53") == [4, 3, 1] and ids("flakbot-13") == [4, 2]
        assert made(w).page("greedy")["playtests"][1]["bots"][0] == {"name": "FlakBot", "page": "/bots/flakbot"}
    world(go, tmp_path)
    assert {"flakbot", "flakbot-13"} <= set(PF.house()) and "flakbot-53" not in PF.house()


def test_its_ids_are_as_they_were():
    h = PF.house()
    assert [(h[k]["who"], h[k]["league"], h[k]["pick"]) for k in ("flakbot", "flakbot-13")] == [("ours:search", "search-ai", "flakbot"), ("ours:learned", "learned-ai", "flakbot-13")]
    assert PR.LEAGUE_ID == {"search": "search-ai", "learned": "learned-ai"} and (pt.FLAKBOT, pt.FLAKBOT13) == ("flakbot", "flakbot-13")
    spec = L.Ladder.spec
    assert spec(None, "ours:search") == NOW and spec(None, "ours:learned") == THIRTEEN


def test_the_arenas_names():
    kind = lambda engine, bot="house", registry=None: league_live.kind_of({"engine": engine, "bot": bot, "registry": registry})
    assert [kind(e) for e in ("search AI", "FlakBot 53", "FlakBot", "learned AI", "FlakBot 13")] == ["FlakBot"] * 3 + ["FlakBot 13"] * 2 and kind("verified", "hosted", "search-ai") == "FlakBot"


def test_nobody_can_take_the_old_name_or_one_like_it(tmp_path):
    for n in ("FlakBot 53", "FlakBot-53", "flakbot53", "FIakB0t-53", "F1akbot-S3", "my-flakbot-53", "Flak-Bot-53", "FlakBot", "FlakBot-13"):
        assert api_bots.name_taken(n, []), n

    async def go(w):
        for i, n in enumerate(("FlakBot-53", "flakbot53", "F1akB0t-53", "FlakBot")):
            assert (await w.do(str(80 + i), "add", n))[0] != 200, n
        assert (await w.do("90", "add", "bot-fifty-three"))[0] == 200
    world(go, tmp_path)


def test_the_old_name_is_only_where_it_is_read():
    """In what the site says and sends: nowhere but the places that turn it into the name now, the old link and the guide's list of changes."""
    found = {}
    for d in ("server", "web", "desk", "docs", "deploy"):
        for f in (ROOT / d).rglob("*"):
            if f.is_file() and f.suffix in (".py", ".js", ".html", ".md", ".sh", ".txt") and "out" not in f.relative_to(ROOT).parts and (n := len(re.findall(r"flakbot[ -]?53", f.read_text(errors="replace"), re.I))):
                found[str(f.relative_to(ROOT))] = n
    assert found == {"server/playtest.py": 1, "web/recap-text.js": 1, "web/registry.js": 1, "desk/model_desk.py": 2, "deploy/web.sh": 1, "docs/bot-api.md": 1}
    assert '{ "source": "/bots/flakbot-53", "destination": "/bots/flakbot", "permanent": true }' in (ROOT / "deploy/web.sh").read_text()
