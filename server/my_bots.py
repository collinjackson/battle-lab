"""Your bots (web/bots.html, /bots): people signed in with Twitch add bots that connect over the bot API and manage
their keys, without asking anyone. The records and every limit are in server/api_bots.py.

  GET  /playtest/api/my-bots     {"user": {"login"} | null, "open", "max", "bots": [{"name", "hidden", "enabled", "held",
                                 "state" ("up", "down" or "off"), "key": {"hint", "issued"} | null, "source" (a link or null), "contact" (or null), "created", "renamed" ({"from", "at"}: Battle Lab gave it this name; or null)}]}
  POST /playtest/api/my-bots     {"do": "add", "name", "hidden", "source", "contact" (both optional)} | {"do": "details", "name"[, "source"][, "contact"]} ("": none) |
                                 {"do": "rename", "name", "to"} | {"do": "games", "name", "games": 1 to 4} | {"do": "ladder" | "practice", "name", "on"} (server/ladder.py, server/practice.py) | {"do": "test", "name"} (its connection test, server/bot_tests.py; "test" of its "bots" entry follows it) | {"do": "rotate" | "hide" | "show" | "on" | "off" | "delete", "name"}
                                 {"do": "enter", "name", "public", "private"} (ranked play, with the two blocks the seal command prints: server/signup.py) | {"do": "pause" | "resume" | "withdraw", "name"} (from ranked play) |
                                 a bot that runs here (server/modules.py): {"do": "add", ..., "module": {"repo", "tag", "file", "license"}} |
                                 {"do": "version", "name", "module"}; its "bots" entry has "module": {"playing", "last"}
                                 -> the same as GET, with "key" (add, rotate): this answer is the only place it is shown

Who is asking is the session cookie's Twitch id, never something in the body, and a change is taken only from this site's own
pages (twitch_session.from_own_page).
"""
import json, time
from collections import deque

from aiohttp import web

import twitch_session
from api_bots import BOTS, GAMES, Refusal, called, renamed_by_us
from bot_tests import CantTest
from modules import LICENSES, Problem, fields
from playtest_bots import bot_id, read_capped

OWNER = ("add", "rotate", "hide", "show", "on", "off", "delete", "details", "version", "rename", "test", "games", "ladder", "practice", "enter", "pause", "resume", "withdraw")
RANKED = ("enter", "pause", "resume", "withdraw")
BODY = 6144             # two pasted blocks
PER_MINUTE = 30         # changes asked for, by one account; the daily limits count those made


def state_of(b, api, modules):
    """A bot's "up", "down" or "off", wherever it runs."""
    if b.get("module") and modules:
        return "off" if not b["enabled"] else "up" if modules.open() and modules.playing(b["name"], b.get("account")) else "down"
    return api.state(b["name"])


def routes(app, bots, api, session, modules=None, clock=time.monotonic, tests=None):
    asked = {}      # Twitch id -> when it asked

    def answer(doc, status=200):
        return web.json_response(doc, status=status, headers={"Cache-Control": "no-store"})

    async def page(u, **more):
        mine = sorted(bots.of(u["id"]), key=lambda b: b["created"]) if u else []
        return answer({"user": {"login": u["login"]} if u else None, "open": not bots.doc.get("closed"), "max": BOTS, "max_games": GAMES, "modules": bool(modules and modules.on), "licenses": LICENSES if modules and modules.on else [], "ladder": api.ladder.limits() if api.ladder else None, "practice": api.practice.limits() if api.practice else None, "league": bool(api.league and api.league.public_on), "signup": api.signup.limits(u["id"]) if api.signup and u else None,
                       "bots": [{"name": called(b), "hidden": bool(b.get("hidden")), "enabled": b["enabled"], "held": bool(b.get("held")), "state": state_of(b, api, modules), **({"module": modules.shown(b)} if b.get("module") and modules else {}),
                                 "key": {"hint": b["key"]["hint"], "issued": b["key"]["issued"]} if b["key"] else None, "test": await tests.shown(b) if tests and b["key"] else None, "games": ((bots.reg.get(b["name"]) or {}).get("caps") or {}).get("at_once", 1), "source": b.get("source"), "contact": b.get("contact"), "created": b["created"], "renamed": renamed_by_us(b), "ladder": api.ladder.mine(b) if api.ladder else None, "practice": api.practice.mine(b) if api.practice else None, "ranked": api.signup.mine(b) if api.signup else None} for b in mine], **more})

    def too_many(uid):
        now = clock()
        for k in [k for k, q in asked.items() if now - q[-1] >= 60]:
            del asked[k]
        q = asked.setdefault(uid, deque(maxlen=PER_MINUTE))
        full = len(q) == PER_MINUTE and now - q[0] < 60
        if not full:
            q.append(now)
        return full

    async def show(r):
        await bots.all()
        if modules:
            await modules.load()
        return await page(session(r))

    async def change(r):
        if not twitch_session.from_own_page(r):
            return answer({"error": "Use the page at battlelab.tv/bots."}, 403)
        u = session(r)
        if not u:
            return answer({"error": "Sign in with Twitch first."}, 401)
        if too_many(u["id"]):
            return answer({"error": "Too many changes. Wait a minute."}, 429)
        raw = await read_capped(r.content, BODY)
        try:
            b = json.loads(raw) if len(raw) <= BODY else None
        except ValueError:
            b = None
        if not isinstance(b, dict) or b.get("do") not in OWNER or not isinstance(b.get("name"), str) or not isinstance(b.get("hidden", False), bool) or not all(isinstance(b.get(k, ""), str) for k in ("source", "contact", "to", "public", "private")):
            return answer({"error": "Bad request."}, 400)
        m = b.get("module")
        if b["do"] == "ladder" and not (api.ladder and api.ladder.public_on):
            return answer({"error": "The ladder isn't open."}, 409)
        if b["do"] == "practice" and not (api.practice and api.practice.public_on):
            return answer({"error": "Practice games aren't open."}, 409)
        if b["do"] == "enter" and not (api.signup and api.signup.open_to(u["id"])) or b["do"] in RANKED and not api.signup:
            return answer({"error": "Ranked signup isn't open."}, 409)
        if b["do"] == "version" or m is not None:
            return await version(u, b, m)
        try:
            if b["do"] == "test":
                bot = next((x for x in bots.of(u["id"]) if x["name"] == bot_id(b["name"])), None)
                if not bot or not tests:
                    raise Refusal(404, f"no bot called {b['name']}")
                await tests.start(bot)
                return await page(u)
            if b["do"] in RANKED:
                bot = next((x for x in bots.of(u["id"]) if x["name"] == bot_id(b["name"]) and not x.get("module")), None)
                if not bot:
                    raise Refusal(404, f"no bot called {b['name']}")
                await (api.signup.submit(bot, b.get("public"), b.get("private")) if b["do"] == "enter" else api.signup.switch(bot, b["do"]))
                return await page(u)
            if b["do"] == "rename":
                await bots.rename(b["name"], b.get("to", ""), None, account=u)
                return await page(u)
            _, key = await bots.change(b["do"], b["name"], None, hidden=b.get("hidden", False), account=u, source=b.get("source"), contact=b.get("contact"), games=b.get("games"), on=b.get("on"))
        except (Refusal, CantTest) as e:
            return answer({"error": str(e)}, e.status)
        except ValueError as e:
            return answer({"error": str(e)}, 400)
        except Exception as e:
            bots.log(f"bot api: {b['do']} by account {u['id']}: {type(e).__name__}: {str(e)[:120]}")
            return answer({"error": "That didn't work. Reload the page and try again."}, 503)
        if modules and b["do"] in ("add", "delete"):
            await modules.drop(bot_id(b["name"]))
        return await page(u, **({"key": key} if key else {}))

    async def version(u, b, m):
        """A bot that runs here: added, or given another version. Its module is fetched while the owner waits; the checks
        come after. "notice": the bot is there, but this version wasn't taken, and why."""
        if not modules or not modules.on or b["do"] not in ("add", "version"):
            return answer({"error": "Bad request."}, 400)
        try:
            given = fields(m)
            await modules.load()
            if b["do"] == "add":
                await bots.change("add", b["name"], None, hidden=b.get("hidden", False), account=u, contact=b.get("contact"), module=True)
                await modules.drop(bot_id(b["name"]))       # a name used again starts without the old bot's versions
            bot = next((x for x in bots.of(u["id"]) if x["name"] == bot_id(b["name"]) and x.get("module")), None)
            if not bot:
                return answer({"error": f"no bot called {b['name']}"}, 404)
            if bot.get("held") or u["id"] in (bots.doc.get("blocked") or {}):
                return answer({"error": f"Battle Lab turned {b['name']} off."}, 403)
        except Refusal as e:
            return answer({"error": str(e)}, e.status)
        except ValueError as e:
            return answer({"error": str(e)}, 400)
        try:
            await modules.submit(bot, given)
        except Problem as e:
            return await page(u, notice=str(e)) if b["do"] == "add" else answer({"error": str(e)}, 400)
        except Exception as e:
            bots.log(f"modules: {b['name']}: {type(e).__name__}: {str(e)[:120]}")
            return answer({"error": "That didn't work. Reload the page and try again."}, 503)
        return await page(u)

    app.router.add_get("/playtest/api/my-bots", show)
    app.router.add_post("/playtest/api/my-bots", change)
