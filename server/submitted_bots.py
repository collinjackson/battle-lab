"""The bots people have submitted, for whoever runs Battle Lab (docs/bot-api-operator.md): bots that connect over the bot API
(server/api_bots.py) and ones that run here (server/modules.py).

  GET  /playtest/api/admin/bots         the page (submitted_bots.html), and /playtest/api/admin/bots/page.js its script
  GET  /playtest/api/admin/bots/data    page(), below
  POST /playtest/api/admin/bots/data    {"do": "on" | "off" | "hide" | "show" | "block" | "unblock", "id": a bot's} |
                                        {"do": "rename", "id": a bot's, "to": its new name} |      (ApiBots.rename: the owner's checks, not their 3 a day)
                                        {"do": "rank-block" | "rank-unblock", "id": a bot's} |     (takes it out of ranked play, or lets it back in: server/signup.py)
                                        {"do": "clear-description" | "clear-picture" | "profile-off" | "profile-on", "id": a bot's} |     (profile-off: its account can't set new ones, for any of its bots)
                                        {"do": "clear-note", "id": a bot's, "to": the version of one of its "notes"} |     (server/version_notes.py)
                                        {"do": "league-on" | "league-off", "id": a bot's} |         (lets a held bot into the league, or holds it)
                                        {"do": "withdraw" | "retry", "id": a version's}      -> the same as GET

Only for the Twitch accounts whose ids (numbers, not names: a name can change hands) are in OPERATOR_TWITCH_IDS, signed in at
/bots. For everyone else, and while that is empty, each of these is a 404. The page has owners' contacts, which are private:
nothing here is cached or logged, and no address holds one. The data's address doesn't end in .json, which app.cors opens to
every site. Approval for ranked games isn't here: it takes the checks in tools/hosted-bots-admin.py.
"""
import json, os
from pathlib import Path

from aiohttp import web

import twitch_session
import pictures
import version_notes
from api_bots import called, names_of
from modules import OPERATOR
from my_bots import state_of
from playtest_bots import bot_id, read_capped

HERE, AT = Path(__file__).resolve().parent, "/playtest/api/admin/bots"
BOT_DO, VERSION_DO = ("on", "off", "hide", "show", "block", "unblock", "rename", "rank-block", "rank-unblock", "league-on", "league-off", "clear-description", "clear-picture", "clear-note", "profile-off", "profile-on"), ("withdraw", "retry")
BODY = 1024
PLAYTESTS = 5           # a bot's newest public playtests, linked
HEADERS = {"Cache-Control": "no-store", "X-Robots-Tag": "noindex, nofollow", "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer",
           "Cross-Origin-Resource-Policy": "same-origin",
           "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"}


def operators(text):
    """The Twitch ids in OPERATOR_TWITCH_IDS, spaces between them. Anything that isn't a number is nobody."""
    return frozenset(x for x in (text or "").split() if x.isascii() and x.isdigit())


def nothing():
    return web.HTTPNotFound(headers={"Cache-Control": "no-store"})


def routes(app, pt, reg, bots, api, session, modules, ids=None):
    ids = operators(os.environ.get("OPERATOR_TWITCH_IDS")) if ids is None else ids

    def answer(doc, status=200):
        return web.json_response(doc, status=status, headers=HEADERS)

    def operator(r):
        u = session(r) if session else None
        if not u or str(u["id"]) not in ids:
            raise nothing()
        return u

    def version(s, playing):
        return {**{k: s.get(k) for k in ("id", "repo", "tag", "file", "license", "found", "commit", "sha256", "size", "at", "status")}, "why": modules.why(s),
                "kept_back": version_notes.fit(s["tag"]) is None, "playing": s["id"] == playing, "retired": bool(s.get("retired")), "approved": (s.get("approved") or {}).get("at")}

    def one(b):
        names, who = set(names_of(b)), b.get("account")
        # As the public list has them (Playtests.recent): never an unlisted or private one, nor how many there are.
        public = sorted((x for x in pt.index.values() if x["visibility"] == "public" and x["twitch_id"] != "operator" and names & {bot_id(n) for n in (x["bot"], *x["lineup"])}), key=lambda x: -x["created"])
        subs = sorted((s for s in modules.doc["subs"].values() if s["bot"] in names and s["account"] == (who or OPERATOR)), key=lambda s: -s["at"])
        playing = (modules.playing(b["name"], who or OPERATOR) or {}).get("id")
        return {"id": b["id"], "name": called(b), "was": list(b.get("was", ())), "owner": b.get("owner"), "account": bool(who), "module": bool(b.get("module")),
                "source": b.get("source"), "contact": b.get("contact"), "description": (b.get("profile") or {}).get("description"), "picture": (pictures.shown((b.get("profile") or {}).get("picture"), reg.cos_all) or {}).get("label"),
                "notes": [{**v, "kept_back": [k for k in ("name", "note") if v[k] and version_notes.fit(v[k]) is None]} for v in version_notes.versions(b, api.practice, modules, api.signup, who in (bots.doc.get("unwritten") or {}), api.league) if v["note"] or (b.get("names") or {}).get(v["version"]) or version_notes.fit(v["name"]) != v["name"]],
                "unwritten": who in (bots.doc.get("unwritten") or {}), "created": b["created"], "seen": api.seen.get(b["name"]), "state": state_of(b, api, modules),
                "today": reg.used_today(b["name"]), "played": reg.doc["played"].get(b["name"], 0), "enabled": b["enabled"], "held": bool(b.get("held")),
                "hidden": bool(b.get("hidden")), "blocked": who in (bots.doc.get("blocked") or {}), "deleted": b.get("deleted"), "key": bool(b.get("key")),
                "versions": [version(s, playing) for s in subs],
                "playtests": [{"id": x["id"], "map": x["map"].get("name"), "created": x["created"]} for x in public[:PLAYTESTS]]}

    def proofs():
        return getattr(api, "proof_games", None)

    async def page():
        """{"now", "since" (when this relay started: it has heard of no bot before), "bots": newest first}"""
        await bots.all()
        await modules.load()
        ranked = {x["bot"]: x for x in api.signup.admin()} if api.signup else {}
        return answer({"now": int(bots.clock()), "since": int(api.started), "bots": [{**one(b), "ranked": ranked.get(b["id"]), "proofs": proofs().admin(b["id"]) if proofs() else []} for b in sorted(bots.bots.values(), key=lambda b: -b["created"])]})

    def file(name, kind):
        async def h(r):
            operator(r)
            if r.method not in ("GET", "HEAD"):
                raise nothing()
            return web.Response(body=(HERE / name).read_bytes(), content_type=kind, charset="utf-8", headers=HEADERS)
        return h

    async def data(r):
        u = operator(r)
        if r.method == "GET":
            return await page()
        if r.method != "POST":
            raise nothing()
        if not twitch_session.from_own_page(r):
            return answer({"error": "Use the page at battlelab.tv."}, 403)
        raw = await read_capped(r.content, BODY)
        try:
            b = json.loads(raw) if len(raw) <= BODY else None
        except ValueError:
            b = None
        do, key = (b.get("do"), b.get("id")) if isinstance(b, dict) else (None, None)
        if do not in (*BOT_DO, *VERSION_DO, "ask-proof") or not isinstance(key, str) or do in ("rename", "ask-proof", "clear-note") and not isinstance(b.get("to"), str):
            return answer({"error": "Bad request."}, 400)
        if do == "ask-proof":       # id: a game played with proofs; to: one of its turns
            if not proofs():
                return answer({"error": "It's gone. Reload the page."}, 409)
            try:
                await proofs().ask(key, b["to"].strip(), u["login"])
            except ValueError as e:
                return answer({"error": str(e)}, 400)
            return await page()
        # By id: a name may be another bot's by now.
        await bots.all()
        await modules.load()
        x = (bots.bots if do in BOT_DO else modules.doc["subs"]).get(key)
        if not x:
            return answer({"error": "It's gone. Reload the page."}, 409)
        try:
            if do in ("block", "unblock"):
                if not x.get("account"):
                    return answer({"error": "Battle Lab added this bot: there's no account to block."}, 400)
                await bots.block(do == "block", u["login"], uid=x["account"])
            elif do in ("profile-off", "profile-on"):
                if not x.get("account"):
                    return answer({"error": "Battle Lab added this bot: it has no account."}, 400)
                await bots.unwrite(do == "profile-off", u["login"], x["account"])
            elif do in ("clear-description", "clear-picture"):
                await bots.change("profile", x["name"], u["login"], profile={do.removeprefix("clear-"): None})
            elif do == "clear-note":
                await bots.note(x["name"], b["to"], None, by=u["login"], title="" if (x.get("names") or {}).get(b["to"]) else None)
            elif do in ("league-on", "league-off"):
                line = next((e for e in api.signup.admin() if e["bot"] == key), None) if api.signup else None
                if not line:
                    return answer({"error": "It isn't entered in ranked play."}, 409)
                await api.signup.hold(line["id"], do == "league-off", u["login"])
            elif do in ("rank-block", "rank-unblock"):
                line = next((e for e in api.signup.admin() if e["bot"] == key), None) if api.signup else None
                if not line:
                    return answer({"error": "It isn't entered in ranked play."}, 409)
                await api.signup.block(line["id"], do == "rank-block", u["login"])
            elif do == "rename":
                await bots.rename(x["name"], b["to"].strip(), u["login"])
            elif do in BOT_DO:
                await bots.change(do, x["name"], u["login"])
            elif do == "withdraw":
                await modules.withdraw(x["sha256"], u["login"])
            else:
                await modules.retry(x["bot"])
        except ValueError as e:
            return answer({"error": str(e)}, 400)
        except Exception as e:
            bots.log(f"submitted bots: {do} {key}: {type(e).__name__}")
            return answer({"error": "That didn't work. Reload the page and try again."}, 503)
        return await page()

    # "*": a method that isn't taken is a 404 too, not a 405.
    app.router.add_route("*", AT, file("submitted_bots.html", "text/html"))
    app.router.add_route("*", AT + "/page.js", file("submitted_bots.js", "text/javascript"))
    app.router.add_route("*", AT + "/data", data)
