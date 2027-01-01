"""Whether an author's source link is a public repository on GitHub (server/repos.py), and when it is asked (api_bots.ApiBots.look)."""
import asyncio

from aiohttp import web
from aiohttp.test_utils import TestServer

from test_my_bots import world
from repos import IS, github, public      # the real one: conftest.py's stands in for it only where others look it up

LINK = "https://github.com/ann/my-bot"


def test_only_a_plain_github_link():
    assert github(LINK) == "ann/my-bot" and github("https://github.com/a/b_c.d") == "a/b_c.d"
    for bad in (None, "", "http://github.com/a/b", "https://gitlab.com/a/b", "https://www.github.com/a/b", "https://github.com/a", LINK + "/", LINK + "/tree/main", LINK + "?x", LINK + "#x", LINK + "\n", LINK + ".git",
                "https://github.com/a/..", "https://github.com/../b", "https://github.com@evil.example/a/b", "https://github.com.evil.example/a/b", "https://github.com:444/a/b", "https://github.com/a/b%2fc"):
        assert github(bad) is None, bad


def test_what_github_says():
    async def go():
        asked, real = [], LINK.split("com/")[1]

        async def answer(r):
            at = f"{r.match_info['owner']}/{r.match_info['repo'].removesuffix('.git')}"
            asked.append(at)
            assert r.path_qs == f"/{at}.git/info/refs?service=git-upload-pack" and "Cookie" not in r.headers
            to = {"a/renamed": f"{site}/{real}.git/info/refs?service=git-upload-pack", "a/away": f"{site.replace('127.0.0.1', 'localhost')}/{real}.git/info/refs?service=git-upload-pack", "a/login": f"{site}/login",
                  "a/round": f"{site}/a/round.git/info/refs?service=git-upload-pack"}.get(at)
            if to:
                return web.Response(status=301, headers={"Location": to})
            if at == "a/slow":
                await asyncio.sleep(1)
            return web.Response(status={real: 200, "a/page": 200, "a/gone": 404, "a/broken": 500, "a/busy": 429}.get(at, 401), body=b"x", content_type=IS if at == real else "text/html")
        app = web.Application()
        app.router.add_get("/{owner}/{repo}/info/refs", answer)
        async with TestServer(app, host="127.0.0.1") as server:
            site = str(server.make_url("")).rstrip("/")
            said = {x: await public(f"https://github.com/{x}", site) for x in (real, "a/renamed", "a/private", "a/gone", "a/page", "a/away", "a/login", "a/round", "a/broken", "a/busy")}
            assert said == {real: True, "a/renamed": True, "a/private": False, "a/gone": False, "a/page": False, "a/away": False, "a/login": False, "a/round": False, "a/broken": None, "a/busy": None}
            n = len(asked)
            assert await public("https://gitlab.com/ann/my-bot", site) is False and len(asked) == n
        assert await public(LINK, site) is None      # nobody there
    asyncio.run(go())


def test_asked_once_and_again_when_it_did_not_answer(tmp_path):
    async def test(w):
        api, asked, says = w.runner.api_bots, [], [None]

        async def public(link):
            asked.append(link)
            return says[0]
        api.public = public
        bot = lambda: next(iter(api.bots.values()))
        repo = lambda d: d["bots"][0]["repo"]
        d = (await w.do("71", "add", source=LINK))[1]
        assert repo(d) == "waiting" and d["bots"][0]["source"] == LINK and asked == [LINK] and not api.on_github(bot())
        await api.look()
        assert len(asked) == 1       # not at once
        w.late[0] += 601
        says[0] = True
        await api.look()
        await api.look()
        assert len(asked) == 2 and api.on_github(bot()) and bot()["repo"]["link"] == LINK
        assert repo((await w.do("71", "details", source=LINK, contact="ann#1"))[1]) == "public" and len(asked) == 2      # the same link isn't asked about again
        says[0] = False
        d = (await w.do("71", "details", source="https://github.com/ann/private"))[1]
        assert repo(d) == "none" and not api.on_github(bot()) and len(asked) == 3
        says[0] = True
        assert repo((await w.do("71", "details", source="https://github.com/ann/private"))[1]) == "public"      # opened since, and saved again
        d = (await w.do("71", "details", source="https://codeberg.org/ann/my-bot"))[1]
        assert repo(d) is None and d["bots"][0]["source"] and not api.on_github(bot()) and "repo" not in bot() and len(asked) == 4
        assert (await w.do("71", "details", source=""))[1]["bots"][0]["repo"] is None and len(asked) == 4

        async def broken(link):
            raise OSError("no")
        api.public = broken
        s, d, _ = await w.do("71", "details", source=LINK)
        assert s == 200 and d["bots"][0]["source"] == LINK and repo(d) == "waiting"      # the link is kept whatever happens
    world(test, tmp_path)
