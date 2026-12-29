"""Your bots (web/bots.html, /bots): people signed in with Twitch add bots that connect over the bot API and manage
their keys, without asking anyone. The records and every limit are in server/api_bots.py.

  GET  /playtest/api/my-bots     {"user": {"login"} | null, "open", "max", "bots": [{"name", "hidden", "enabled", "held",
                                 "state" ("up", "down" or "off"), "key": {"hint", "issued"} | null, "source" (a link or null), "contact" (or null), "created"}]}
  POST /playtest/api/my-bots     {"do": "add", "name", "hidden", "source", "contact" (both optional)} | {"do": "details", "name"[, "source"][, "contact"]} ("": none) |
                                 {"do": "rotate" | "hide" | "show" | "on" | "off" | "delete", "name"}
                                 -> the same as GET, with "key" (add, rotate): this answer is the only place it is shown

Who is asking is the session cookie's Twitch id, never something in the body. The cookie is host-only and
SameSite=Lax, which leaves two ways for another page to send it with a change: a page on a subdomain (the same
site), and a future change of the cookie. So a change must also carry this site's own Origin, which no other page can send,
and a JSON body, which no plain form can.
"""
import json, time
from collections import deque

from aiohttp import web

import twitch_session
from api_bots import BOTS, Refusal

OWNER = ("add", "rotate", "hide", "show", "on", "off", "delete", "details")
BODY = 2048
PER_MINUTE = 30         # changes asked for, by one account; the daily limits count those made


def routes(app, bots, api, session, clock=time.monotonic):
    origin = twitch_session.own_origin()
    asked = {}      # Twitch id -> when it asked

    def answer(doc, status=200):
        return web.json_response(doc, status=status, headers={"Cache-Control": "no-store"})

    def page(u, **more):
        mine = sorted(bots.of(u["id"]), key=lambda b: b["created"]) if u else []
        return answer({"user": {"login": u["login"]} if u else None, "open": not bots.doc.get("closed"), "max": BOTS,
                       "bots": [{"name": b["name"], "hidden": bool(b.get("hidden")), "enabled": b["enabled"], "held": bool(b.get("held")), "state": api.state(b["name"]),
                                 "key": {"hint": b["key"]["hint"], "issued": b["key"]["issued"]} if b["key"] else None, "source": b.get("source"), "contact": b.get("contact"), "created": b["created"]} for b in mine], **more})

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
        return page(session(r))

    async def change(r):
        if r.headers.get("Origin") != origin or r.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin" or r.content_type != "application/json":
            return answer({"error": "Use the page at battlelab.tv/bots."}, 403)
        u = session(r)
        if not u:
            return answer({"error": "Sign in with Twitch first."}, 401)
        if too_many(u["id"]):
            return answer({"error": "Too many changes. Wait a minute."}, 429)
        from playtest_bots import read_capped
        raw = await read_capped(r.content, BODY)
        try:
            b = json.loads(raw) if len(raw) <= BODY else None
        except ValueError:
            b = None
        if not isinstance(b, dict) or b.get("do") not in OWNER or not isinstance(b.get("name"), str) or not isinstance(b.get("hidden", False), bool) or not all(isinstance(b.get(k, ""), str) for k in ("source", "contact")):
            return answer({"error": "Bad request."}, 400)
        try:
            _, key = await bots.change(b["do"], b["name"], None, hidden=b.get("hidden", False), account=u, source=b.get("source"), contact=b.get("contact"))
        except Refusal as e:
            return answer({"error": str(e)}, e.status)
        except ValueError as e:
            return answer({"error": str(e)}, 400)
        except Exception as e:
            bots.log(f"bot api: {b['do']} by account {u['id']}: {type(e).__name__}: {str(e)[:120]}")
            return answer({"error": "That didn't work. Reload the page and try again."}, 503)
        return page(u, **({"key": key} if key else {}))

    app.router.add_get("/playtest/api/my-bots", show)
    app.router.add_post("/playtest/api/my-bots", change)
