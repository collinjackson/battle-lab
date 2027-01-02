"""Your bots (web/bots.html, /bots): people signed in with Twitch add bots that connect over the bot API and manage
their keys, without asking anyone. The records and every limit are in server/api_bots.py.

  GET  /playtest/api/my-bots     {"user": {"login"} | null, "open", "max", "bots": [{"name", "hidden", "enabled", "held",
                                 "state" ("up", "down" or "off"), "key": {"hint", "issued"} | null, "source" (a link or null), "repo" ("public", "none", "waiting": what GitHub says of it, or null), "contact" (or null), "created", "renamed" ({"from", "at"}: Battle Lab gave it this name; or null)}]}
  POST /playtest/api/my-bots     {"do": "add", "name", "hidden", "source", "contact" (both optional)[, "private": true: to be sealed, and no key until "rotate"]} | {"do": "details", "name"[, "source"][, "contact"]} ("": none) |
                                 {"do": "rename", "name", "to"} | {"do": "games", "name", "games": 1 to 4} | {"do": "playtests", "name", "playtests": "anyone" | "owner": who may ask for playtests of it ("add" takes it too)} | {"do": "largest", "name", "largest": the longest side of a map it plays, or null for any ("add" takes it too; "map_sides": the least and the most)} | {"do": "ladder" | "practice", "name", "on"} (server/ladder.py, server/practice.py; with practice, "rated": true asks for a provisional rating too, and takes the account's other bots out of rated games: server/one_bot.py) | {"do": "profile", "name"[, "description"][, "picture"]} (its page: server/profiles.py; "" or null: none) | {"do": "commit", "name", "commitment": "" for none} | {"do": "note", "name", "version": one of its "notes", "note"[, "title": what it is called]} (what changed in that version: server/version_notes.py; "commit", "add" and "version" with a module, and "enter" take "note" too) | {"do": "test", "name"} (its connection test, server/bot_tests.py; "test" of its "bots" entry follows it) | {"do": "rotate" | "hide" | "show" | "on" | "off" | "delete", "name"}
                                 {"do": "enter", "name", "blocks"} (ranked play, with the two blocks the seal command prints: server/signup.py) | {"do": "pause" | "resume" | "withdraw", "name"} (from ranked play) |
                                 {"do": "prove", "name"[, "commitment"]} (registers it, and makes a turn to prove: server/proof_signup.py) | {"do": "unprove", "name"} |
                                 a bot that runs here (server/modules.py): {"do": "add", ..., "module": {"repo", "tag", "file"}[, "rated": true: rated games once it passes its checks]} |
                                 {"do": "version", "name", "module"}; its "bots" entry has "module": {"playing", "last"}
                                 -> the same as GET, with "key" (add, rotate): this answer is the only place it is shown
  GET  /playtest/api/my-bots/turn?name=   that turn, as a file
  POST /playtest/api/my-bots/proof?name=  its proof, as application/octet-stream -> the same as GET

Who is asking is the session cookie's Twitch id, never something in the body, and a change is taken only from this site's own
pages (twitch_session.from_own_page).
"""
import asyncio, json, time
from collections import deque

from aiohttp import web

import co_pick
import one_bot
import pictures
import proofs
import repos
import twitch_session
import version_notes
from api_bots import BOTS, DESCRIPTION_MAX, GAMES, SMALLEST, Refusal, called, renamed_by_us, version_note
from bot_tests import CantTest
from modules import LICENSES, Problem, fields
from playtest_bots import bot_id, read_capped

OWNER = ("add", "rotate", "hide", "show", "on", "off", "delete", "details", "version", "rename", "test", "games", "largest", "playtests", "ladder", "practice", "profile", "cos", "note", "commit", "enter", "pause", "resume", "withdraw", "prove", "unprove")
RANKED = ("enter", "pause", "resume", "withdraw")
BODY = 20480            # what the seal command prints, pasted
SIDES_S = 600           # how long the pools' largest map is taken to be the same
PER_MINUTE = 30         # changes asked for, by one account; the daily limits count those made


def state_of(b, api, modules):
    """A bot's "up", "down" or "off", wherever it runs."""
    if b.get("module") and modules:
        return "off" if not b["enabled"] else "up" if modules.open() and modules.playing(b["name"], b.get("account")) else "down"
    return api.state(b["name"])


def routes(app, bots, api, session, modules=None, clock=time.monotonic, tests=None):
    asked = {}      # Twitch id -> when it asked
    sides = {"at": None, "least": None}

    async def least():
        """The smallest "largest map" a bot may have: the longest side of the maps that ranked games are played on. Not known: None."""
        if sides["at"] is None or clock() - sides["at"] >= SIDES_S:
            pt = bots.runner.pt
            ids = {m for x in (api.ladder, api.practice, api.league) if x and x.on for m in x.config["pool"]}
            try:
                maps = [(i, m) for i, m in await asyncio.get_running_loop().run_in_executor(None, lambda: [(i, pt.kept_map(i)[0]) for i in sorted(ids)]) if m]
                sides.update(at=clock(), least=min(bots.reg.max_side, max([pt.measure(i, m) for i, m in maps], default=SMALLEST)))
            except Exception as e:      # the last answer serves on
                bots.log(f"bot api: the pools' maps: {type(e).__name__}: {str(e)[:120]}")
        return sides["least"]

    def answer(doc, status=200):
        return web.json_response(doc, status=status, headers={"Cache-Control": "no-store"})

    def tiers():
        """The COs that a bot may pick in a rated pair, a row a tier, for the owner's list; None while nobody picks."""
        pt, p = api.pt, api.practice
        return [{"tier": t, "cos": [c for c in co_pick.offered(pt.tiers, t, co_pick.STANDARD, pt.cos) if c not in co_pick.offered(pt.tiers, t + 1, co_pick.STANDARD, pt.cos)]} for t in range(min(co_pick.RATED), len(co_pick.TIERS))] if pt.tiers and p and p.config["picks"] else None

    async def page(u, **more):
        mine, low = sorted(bots.of(u["id"]), key=lambda b: b["created"]) if u else [], await least() if u else None
        return answer({"user": {"login": u["login"]} if u else None, "open": not bots.doc.get("closed"), "max": BOTS, "max_games": GAMES, "playtest_choice": True, **({"map_sides": [low, bots.reg.max_side]} if low else {}), "max_description": DESCRIPTION_MAX, "max_note": version_notes.LONGEST, "max_title": version_notes.NAME, "unwritten": bool(u and u["id"] in (bots.doc.get("unwritten") or {})), "modules": bool(modules and modules.on), "licenses": LICENSES if modules and modules.on else [], "finds_license": True, "co_tiers": tiers(), "ladder": api.ladder.limits() if api.ladder else None, "practice": api.practice.limits() if api.practice else None, "rated_modules": bool(modules and modules.on and api.practice and api.practice.modules_on and (api.practice.rates(u["id"]) if u else not api.practice.rating_trial)), "league": bool(api.league and api.league.public_on), "signup": api.signup.limits(u["id"]) if api.signup and u else None, "proofs": bool(api.proof_signup and u and api.proof_signup.open_to(u["id"])), "proof_games": bool(u and getattr(api, "proof_games", None) and api.proof_games.open_to({"account": u["id"]})),
                       "bots": [{"name": called(b), **({"exempt": True} if api.signup and b["name"] in api.signup.config["exempt"] else {}), "hidden": bool(b.get("hidden")), "playtests": b.get("playtests", "anyone"), **({"private": True} if b.get("private") else {}), "enabled": b["enabled"], "held": bool(b.get("held")), "state": state_of(b, api, modules), **({"module": modules.shown(b)} if b.get("module") and modules else {}),
                                 "key": {"hint": b["key"]["hint"], "issued": b["key"]["issued"]} if b["key"] else None, "test": await tests.shown(b) if tests and b["key"] else None, "games": ((bots.reg.get(b["name"]) or {}).get("caps") or {}).get("at_once", 1), "largest": ((bots.reg.get(b["name"]) or {}).get("rules") or {}).get("max_side", bots.reg.max_side), "source": b.get("source"), "repo": {None: "waiting", True: "public", False: "none"}[(b.get("repo") or {}).get("ok")] if repos.github(b.get("source")) else None, "contact": b.get("contact"), "description": (b.get("profile") or {}).get("description"), "picture": pictures.shown((b.get("profile") or {}).get("picture"), bots.reg.cos_all), "picture_drawn": bool((b.get("profile") or {}).get("auto")), "cos": b.get("cos") or [], "notes": noted(b), "created": b["created"], "renamed": renamed_by_us(b), "ladder": api.ladder.mine(b) if api.ladder else None, "practice": api.practice.mine(b) if api.practice else None, "ranked": api.signup.mine(b) if api.signup else None, "proof": api.proof_signup.mine(b) if api.proof_signup else None, "owed": api.proof_games.owed(b["id"]) if getattr(api, "proof_games", None) else []} for b in mine], **more})

    def too_many(uid):
        now = clock()
        for k in [k for k, q in asked.items() if now - q[-1] >= 60]:
            del asked[k]
        q = asked.setdefault(uid, deque(maxlen=PER_MINUTE))
        full = len(q) == PER_MINUTE and now - q[0] < 60
        if not full:
            q.append(now)
        return full

    def noted(b):
        return version_notes.versions(b, api.practice, modules, api.signup, b.get("account") in (bots.doc.get("unwritten") or {}), api.league)

    async def tell(u, name, version, text):
        """The note that came with a new version. The version is in by now, so nothing here refuses it."""
        if text and version:
            try:
                await bots.note(name, version, text, account=u)
            except Exception as e:
                bots.log(f"bot api: note by account {u['id']}: {type(e).__name__}: {str(e)[:120]}")

    def own(u, name):
        bot = next((x for x in bots.of(u["id"]) if x["name"] == bot_id(name) and not x.get("module")), None)
        if not bot:
            raise Refusal(404, f"no bot called {name}")
        return bot

    async def turn(r):
        """The turn to prove, as a file (server/proof_signup.py)."""
        u = session(r)
        await bots.all()
        try:
            d = api.proof_signup.turn(own(u, r.query.get("name", ""))) if u and api.proof_signup else None
        except Refusal:
            d = None
        return web.json_response(d, headers={"Cache-Control": "no-store", "Content-Disposition": 'attachment; filename="turn.json"'}) if d else answer({"error": "There is no turn to prove."}, 404)

    async def proof(r):
        """A turn's proof, as raw bytes. Only the checker reads them."""
        if not twitch_session.from_own_page(r, "application/octet-stream"):
            return answer({"error": "Use the page at battlelab.tv/bots."}, 403)
        u = session(r)
        if not u:
            return answer({"error": "Sign in with Twitch first."}, 401)
        if not (api.proof_signup and api.proof_signup.open_to(u["id"])):
            return answer({"error": "Signup with proofs isn't open."}, 409)
        if too_many(u["id"]):
            return answer({"error": "Too many changes. Wait a minute."}, 429)
        await bots.all()
        try:
            bot = own(u, r.query.get("name", ""))
            raw = await read_capped(r.content, proofs.MAX_BYTES) if (r.content_length or 0) <= proofs.MAX_BYTES else None
            if raw is None or len(raw) > proofs.MAX_BYTES:
                return answer({"error": proofs.CODES["too_big"]}, 413)
            await api.proof_signup.upload(bot, raw)
        except Refusal as e:
            return answer({"error": str(e)}, e.status)
        except Exception as e:
            bots.log(f"proof signup: {type(e).__name__}: {str(e)[:120]}")
            return answer({"error": "That didn't work. Reload the page and try again."}, 503)
        return await page(u)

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
        if not isinstance(b, dict) or b.get("do") not in OWNER or not isinstance(b.get("name"), str) or not isinstance(b.get("hidden", False), bool) or not all(isinstance(b.get(k, ""), str) for k in ("source", "contact", "to", "blocks", "commitment", "description", "version", "note", "title")):
            return answer({"error": "Bad request."}, 400)
        try:
            note = version_note(b.get("note"))
        except ValueError as e:
            return answer({"error": str(e)}, 400)
        m, rated, big = b.get("module"), b.get("rated") is True, b.get("largest")
        if big is not None or b["do"] == "largest":
            low, high = await least(), bots.reg.max_side
            if b["do"] not in ("add", "largest") or "largest" not in b:
                return answer({"error": "Bad request."}, 400)
            if big is not None and not low:
                return answer({"error": "That didn't work. Reload the page and try again."}, 503)
            if big is not None and (isinstance(big, bool) or not isinstance(big, int) or not low <= big <= high):
                return answer({"error": f"The largest map is a whole number from {low} to {high}. Ranked maps have up to {low} tiles a side."}, 400)
        if b["do"] == "ladder" and not (api.ladder and api.ladder.public_on):
            return answer({"error": "The ladder isn't open."}, 409)
        if b["do"] == "practice" and not (api.practice and api.practice.public_on):
            return answer({"error": "Practice games aren't open."}, 409)
        if b["do"] == "commit" and not (api.practice and api.practice.rates(u["id"])):
            return answer({"error": "Commitments aren't open."}, 409)
        if (b["do"] == "practice" or m is not None) and rated and not (api.practice and api.practice.rates(u["id"])):
            return answer({"error": "Provisional ratings aren't open."}, 409)
        if m is not None and rated and not api.practice.modules_on:
            return answer({"error": "Rated games for bots that run on Battle Lab aren't open."}, 409)
        if b["do"] == "enter" and not (api.signup and api.signup.open_to(u["id"])) or b["do"] in RANKED and not api.signup:
            return answer({"error": "Ranked signup isn't open."}, 409)
        if b["do"] == "prove" and not (api.proof_signup and api.proof_signup.open_to(u["id"])) or b["do"] == "unprove" and not api.proof_signup:
            return answer({"error": "Signup with proofs isn't open."}, 409)
        if b["do"] == "version" or m is not None:
            return await version(u, b, m)
        try:
            if b["do"] == "test":
                bot = next((x for x in bots.of(u["id"]) if x["name"] == bot_id(b["name"])), None)
                if not bot or not tests:
                    raise Refusal(404, f"no bot called {b['name']}")
                await tests.start(bot)
                return await page(u)
            if b["do"] == "commit":
                bot = own(u, b["name"])
                await api.practice.commit(bot, b.get("commitment"))
                said = api.practice.plays_as(bot)
                await tell(u, b["name"], said and version_notes.key(said), note)
                return await page(u)
            if b["do"] == "note":
                bot = next((x for x in bots.of(u["id"]) if x["name"] == bot_id(b["name"])), None)
                if not bot or not any(v["version"] == b.get("version") for v in noted(bot)):
                    raise Refusal(404, "That version isn't there any more. Reload the page.")
                await bots.note(b["name"], b["version"], note, account=u, title=b.get("title"), seen=noted)
                return await page(u)
            if b["do"] in RANKED:
                bot = own(u, b["name"])
                await (api.signup.submit(bot, b.get("blocks")) if b["do"] == "enter" else api.signup.switch(bot, b["do"]))
                if b["do"] == "enter":
                    await tell(u, b["name"], next((v["version"] for v in noted(bot) if v["version"].startswith("league:")), None), note)
                return await page(u)
            if b["do"] in ("prove", "unprove"):
                bot = own(u, b["name"])
                await (api.proof_signup.register(bot, b.get("commitment")) if b["do"] == "prove" else api.proof_signup.withdraw(bot))
                return await page(u)
            if b["do"] == "rename":
                await bots.rename(b["name"], b.get("to", ""), None, account=u)
                return await page(u)
            private = b["do"] == "add" and b.get("private") is True
            if private and not (api.signup and api.signup.open_to(u["id"])):
                return answer({"error": "Private bots aren't open yet."}, 409)
            _, key = await bots.change(b["do"], b["name"], None, private=private, hidden=b.get("hidden", False), account=u, source=b.get("source"), contact=b.get("contact"), games=b.get("games"), largest=big, playtests=b.get("playtests"), on=b.get("on"), rated=rated, hidden_ok=rated and api.practice.rating_trial, module_ok=rated and api.practice.modules_on, profile={k: b[k] for k in ("description", "picture") if k in b}, cos=b.get("cos"))
            if rated and b["do"] == "practice" and b.get("on") is True:
                await one_bot.only(bots, bots.named(b["name"]))
        except (Refusal, CantTest) as e:
            return answer({"error": str(e)}, e.status)
        except ValueError as e:
            return answer({"error": str(e)}, 400)
        except Exception as e:
            bots.log(f"bot api: {b['do']} by account {u['id']}: {type(e).__name__}: {str(e)[:120]}")
            return answer({"error": "That didn't work. Reload the page and try again."}, 503)
        if b["do"] in ("add", "details") and b.get("source"):
            try:
                await bots.look(bot_id(b["name"]))
            except Exception as e:      # the link is saved, and asked about again later
                bots.log(f"bot api: source link: {type(e).__name__}: {str(e)[:120]}")
        if modules and b["do"] in ("add", "delete"):
            await modules.drop(bot_id(b["name"]))
        return await page(u, **({"key": key} if key else {}))

    async def version(u, b, m):
        """A bot that runs here: added, or given another version. Its module is fetched while the owner waits; the checks
        come after. A new bot is added once its module is there. "notice": the bot is there, but another submission came first, and its version wasn't taken."""
        if not modules or not modules.on or b["do"] not in ("add", "version"):
            return answer({"error": "Bad request."}, 400)
        if b["do"] == "add" and b.get("rated") is True and b.get("hidden") and not api.practice.rating_trial:
            return answer({"error": "Rated games are public, and a hidden bot can't play them. Pick one of the two."}, 400)
        try:
            given = fields(m)
            await modules.load()
            got = None
            if b["do"] == "add":
                await bots.change("add", b["name"], None, hidden=b.get("hidden", False), account=u, contact=b.get("contact"), module=True, playtests=b.get("playtests"), dry=True)
                new = {"id": "", "account": u["id"], "owner": u["login"]}
                got = await modules.fetch(new, given, lambda sha: one_bot.taken(bots, new, sha, claims=False))
                await bots.change("add", b["name"], None, hidden=b.get("hidden", False), account=u, contact=b.get("contact"), module=True, largest=b.get("largest"), playtests=b.get("playtests"))
                await modules.drop(bot_id(b["name"]))       # a name used again starts without the old bot's versions
                if b.get("rated") is True:      # its games begin once a version has passed
                    await bots.change("practice", b["name"], None, account=u, on=True, rated=True, hidden_ok=api.practice.rating_trial, module_ok=True)
                    await one_bot.only(bots, bots.named(b["name"]))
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
            sub = await modules.submit(bot, given, lambda sha: one_bot.taken(bots, bot, sha, claims=False), got)
            await tell(u, b["name"], version_notes.submitted(sub), version_note(b.get("note")))
        except Problem as e:
            return await page(u, notice=str(e)) if b["do"] == "add" else answer({"error": str(e)}, 400)
        except Exception as e:
            bots.log(f"modules: {b['name']}: {type(e).__name__}: {str(e)[:120]}")
            return answer({"error": "That didn't work. Reload the page and try again."}, 503)
        return await page(u)

    app.router.add_get("/playtest/api/my-bots/turn", turn)
    app.router.add_post("/playtest/api/my-bots/proof", proof)
    app.router.add_get("/playtest/api/my-bots", show)
    app.router.add_post("/playtest/api/my-bots", change)
