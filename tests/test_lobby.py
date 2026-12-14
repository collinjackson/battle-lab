import asyncio, os, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import lobby  # noqa: E402

# A saved copy of AWBW's current-games page (not committed: it's AWBW's content). Point
# AWBW_LOBBY_PAGE at one to check the parser against the real markup.
PAGE = os.environ.get("AWBW_LOBBY_PAGE")

ROW = ('<div id="do-game-player-row" style=""><div class="do-game-co-image"><img class=\'co_portrait\' src=terrain/co-portraits/ds/{co}.png?v=1>'
       '</div><div class="small_text do-game-country-logo"><img src=terrain/aw1/{c}logo.gif ></div>'
       '<div class="do-game-username" style=""><a class=norm href="profile.php?username={n}">{n}</a>\n</div></div>')


def game(gid, day, fog="Off", follows=0, players=(("Ann", "max", "os"), ("Bo", "vonbolt", "bm"))):
    return (f'<a class="anchor" name="game_{gid}"></a><a class=norm href=game.php?games_id={gid}><div><span><b>1.</b></span>'
            f'<span><b>Live League - Some Map - (T2, std)</b></span></div></a><b>Day {day}</b>'
            f'<span class=small_text_blue>\n<b>LIVE LEAGUE</b>\n</span>'
            f'<tr><td align=center style=""><b>Fog</b></td></tr>\n<tr>\n<td align=center><span class=small_text style="">{fog}</span>'
            f'<b class=n_follows id={gid} style="">{follows}</b>'
            f'<a style="display: block;" href=prevmaps.php?maps_id=5>\n<span class=small_text>\n<img src=x.png border=1><br>Some Map\n</span></a>'
            + "".join(ROW.format(co=c, c=k, n=n) for n, c, k in players))


def test_parse_synthetic():
    page = "<html>" + game(11, 7, follows=3) + game(12, 2, fog="On") + "<script>end</script>"
    a, b = lobby.parse(page, "hf")
    assert a["game"] == 11 and a["day"] == 7 and a["map"] == "Some Map" and a["league"] == "Live League" and a["follows"] == 3
    assert [(p["name"], p["co"], p["country"]) for p in a["players"]] == [("Ann", "Max", "os"), ("Bo", "Von Bolt", "bm")]
    assert not a["fog"] and b["fog"]


def test_the_co_with_the_barred_name_is_named_and_longer_values_are_not():
    [g] = lobby.parse(game(1, 1, players=(("A", "fl" "ak", "os"), ("B", "max", "bm"))))
    assert g["players"][0]["co"] == "Fl" "ak"
    assert lobby._co("fl" "akbot") is None and lobby._co("fl" "akintelligence") is None


def test_pick_skips_fog_and_stream_and_interleaves():
    gs = lobby.parse(game(1, 9) + game(2, 3, fog="On") + game(3, 5, follows=4) + game(4, 1), "std") + lobby.parse(game(5, 2), "hf")
    got = [g["game"] for g in lobby.pick(gs, skip=[4])]
    assert got == [3, 5, 1]
    c = lobby.card(lobby.pick(gs)[0])
    assert c["href"] == "/spectate?awbw=3" and c["type"] == "Standard" and "result" not in c


def test_real_page():
    if not PAGE:
        return
    import re
    page = Path(PAGE).read_text()
    gs = lobby.parse(page)
    said = re.search(r"\((\d+)&nbsp;Games?\)", page)   # AWBW's own count, over the list
    assert said and len(gs) == int(said.group(1))
    assert all(g["game"] and g["players"] and g["day"] for g in gs)


def test_refresh_policy():
    t = {"now": 1000.0}
    calls = []

    async def fetch(url):
        calls.append(url)
        if t.get("fail"):
            raise RuntimeError("AWBW 429")
        return game(7, 3)

    async def go():
        lobby.PAUSE = 0
        lb = lobby.Lobby(fetch, clock=lambda: t["now"])
        await lb.current(); assert len(calls) == 2            # first ask: both pages
        t["now"] += 60; await lb.current(); assert len(calls) == 2   # fresh: nothing
        t["now"] += 200; t["fail"] = True; await lb.current(); assert len(calls) == 3   # error: backs off
        t["now"] += 100; t.pop("fail"); await lb.current(); assert len(calls) == 3      # still backing off
        t["now"] += 200; await lb.current(); assert len(calls) == 5
        assert lb.listed(7) and not lb.listed(8)
        lobby.DEBOUNCE = 0; lobby.END_GAP = 0
        lb.ended(8); assert lb.soon is None                    # not listed: nothing
        lb.ended(7); lb.ended(7); await lb.soon; assert len(calls) == 7   # two ends, one refresh
    asyncio.run(go())
