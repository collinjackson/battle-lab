"""The relay's side of "Chat plays" against a bot of the bot API (docs/chat-plays.md): an unlisted playtest of one game, in
which the "Chat" side is Twitch chat. The stream's page holds that game; a program on the stream machine asks for the bot's
actions here and brings the result. It is never rated, and nobody but the operator can ask for one.

Off unless CHAT_PLAYS_TOKEN is set: then none of these routes exist. That token opens the last four, which reach a playtest
with the Chat side and nothing else; no other route takes it.

  POST /playtest/chat/new        the operator (EXHIBITION_TOKEN): {"bot": NAME, "agreed": true (its author said yes), "map": {"key", "name", "map_info"}}
                                 -> {"id", "url", "name"}
  POST /playtest/chat/open?id=   the program takes the game, or says that it is still there (in a pause) -> {"ok", "name"}
  POST /playtest/chat/act?id=&ask=&handed=   one action: the referee's act request. What it answers is what the page takes: {"action": ...},
                                 {"late": true} (the turn's time is up) or {"gone": true} (the bot is offline). Any other status: ask again, with the same `ask`
  POST /playtest/chat/result?id= the game's storyboard, gzipped
  POST /playtest/chat/stop?id=   the game ended without a result
"""
import asyncio, hmac, json, re, secrets

from aiohttp import web

import bot_api, playtest as P, playtest_bots

BOT_SEAT = 2        # Chat plays first
KEY = re.compile(r"^[a-z0-9-]{1,40}$")
ASK = re.compile(r"^[0-9a-f]{16,40}$")


class ChatPlays:
    def __init__(self, pt):
        self.pt = pt

    def rec(self, pid):
        """A playtest with the Chat side that isn't over, or None."""
        r = self.pt.recs.get(pid) if P.ID.match(pid or "") else None
        return r if r and r.get("chat") else None

    async def new(self, body):
        """(record, None) or (None, (status, why))."""
        pt, loop = self.pt, asyncio.get_running_loop()
        m = body.get("map") if isinstance(body, dict) else None
        info = m.get("map_info") if isinstance(m, dict) else None
        if not isinstance(info, dict) or not info.get("Terrain Map") or not KEY.match(str(m.get("key") or "")) or not str(m.get("name") or "").strip():
            return None, (400, "map: key, name and map_info")
        name = playtest_bots.bot_id(str(body.get("bot") or ""))
        entry = pt.bots.get(name)
        if not entry or entry.get("mode") != "session":
            return None, (400, "No such bot on the bot API.")
        if body.get("agreed") is not True:
            return None, (400, "Its author has to agree first.")
        check = await loop.run_in_executor(None, pt.map_check, info)
        why = P.policy(check) or playtest_bots.refusal(entry, {"funds": 1000, "fog": False}, (check["width"], check["height"]), ["Andy"])
        if why:
            return None, (422, why)
        if any(r.get("chat") for r in pt.recs.values()):
            return None, (409, "There is one already. Cancel it first.")
        rec = {"id": secrets.token_hex(5), "created": int(pt.clock()), "status": "queued", "games": 1, "cos": ["Andy", "Andy"], "chat": True,
               "rules": {"funds": 1000, "fog": False, "banned": P.unit_list(list(bot_api.BANS)), "lab_units": []}, "visibility": "unlisted", "featurable": False,
               "map": {"id": None, "gen": f"chat-{m['key']}", "name": str(m["name"]).strip()[:80], "author": "Battle Lab", "width": check["width"], "height": check["height"],
                       "armies": [{"code": a["code"], "country": a["country"]} for a in check["armies"]]},
               "by": {"twitch_id": "operator", "login": "battle-lab"},
               "slots": [{"n": 0, "state": "pending", "by": None, "at": None, "tries": 0, "seed": secrets.randbelow(P.SEED_MAX), "bot_seed": secrets.randbelow(P.SEED_MAX)}],
               "feature": {"state": "off", "game": None}, "started": None, "finished": None, "error": None, "report": None,
               "lineup": [{"house": P.CHAT}, {"outside": name}], "outside": playtest_bots.credit_of(entry)}
        async with pt.lock:
            if pt._shut():
                return None, (503, "Battle Lab is restarting. Try again in a minute.")
            pt.recs[rec["id"]] = rec
            await loop.run_in_executor(None, pt.store.write, f"playtest/gen/{rec['map']['gen']}.json", json.dumps({"key": rec["map"]["gen"], "map_info": info}))
            await loop.run_in_executor(None, pt._save, rec)
        pt.log(f"playtest {rec['id']}: Chat vs {P.label_of(rec['lineup'][1])} on {rec['map']['name']}")
        return rec, None

    async def open(self, pid):
        """The game is played from now on, or still is. None, or why not."""
        pt, loop = self.pt, asyncio.get_running_loop()
        async with pt.lock:
            rec = self.rec(pid)
            s = rec["slots"][0] if rec else None
            if not s or s["state"] not in ("pending", "claimed"):
                return "no such game"
            now = int(pt.clock())
            if s["state"] == "claimed":
                s["heard"] = now
                return None
            name = rec["lineup"][1]["outside"]
            if not pt._outside_free(name):
                return "the bot is offline or playing"
            s.update(state="claimed", by=P.CHAT, at=now, heard=now, begun=True)
            await loop.run_in_executor(None, pt.bots.count_game, name, True)
            rec.update(status="running", started=rec["started"] or now)
            await loop.run_in_executor(None, pt._save, rec)
        pt.log(f"playtest {pid}: Chat's game is on")
        return None

    async def act(self, pid, body, ask, handed=None):
        """(status, answer)."""
        rec, st = self.rec(pid), body.get("state") if isinstance(body, dict) else None
        gs = st.get("gameState") if isinstance(st, dict) else None
        if not rec or rec["slots"][0]["state"] != "claimed":
            return 409, {"error": "no such game"}
        if not isinstance(gs, dict) or str(gs.get("currentTurnPId")) != str(BOT_SEAT):
            return 400, {"error": "it isn't the bot's turn"}
        action, why, had = await self.pt.outside_ask(pid, 0, {**body, "banned": rec["rules"]["banned"]}, None, ask, handed)
        if action:
            return 200, {"action": action}
        if why is P.HANDOVER:
            return 503, {"error": why, "handed": had}
        if why == "no answer in time":
            return 200, {"late": True}
        if why in (bot_api.GONE, "no such bot"):
            return 200, {"gone": True}
        return 503, {"error": why or "no answer"}


def routes(app, pt, token, worker_token):
    """Nothing at all without the token."""
    if not token or token == worker_token:
        return None
    chat = ChatPlays(pt)
    js = lambda d, status=200: web.json_response(d, status=status, headers={"Cache-Control": "no-store"})      # noqa: E731
    says = lambda r, t: bool(t) and hmac.compare_digest(r.headers.get("Authorization", "").encode(), f"Bearer {t}".encode())      # noqa: E731

    def route(key):
        def wrap(f):
            async def handler(r):
                if not says(r, key):
                    return js({"error": "unauthorized"}, 401)
                if not await pt.wait_open():
                    return js({"error": "Battle Lab is restarting. Try again in a minute."}, 503)
                return await f(r)
            return handler
        return wrap

    async def body_of(r):
        try:
            return await r.json()
        except ValueError:
            return None

    @route(worker_token)
    async def new(r):
        rec, err = await chat.new(await body_of(r))
        return js({"error": err[1]}, err[0]) if err else js({"id": rec["id"], "url": f"/maps/playtest?id={rec['id']}", "name": P.label_of(rec["lineup"][1])})

    @route(token)
    async def open_(r):
        pid = r.query.get("id", "")
        why = await chat.open(pid)
        return js({"error": why}, 409) if why else js({"ok": True, "name": P.label_of(chat.rec(pid)["lineup"][1])})

    @route(token)
    async def act(r):
        ask, handed = r.query.get("ask", ""), r.query.get("handed")
        if not ASK.match(ask):
            return js({"error": "ask: 16 to 40 hex digits"}, 400)
        status, out = await chat.act(r.query.get("id", ""), await body_of(r), ask, handed if handed in ("0", "1", "?") else None)
        return js(out, status)

    @route(token)
    async def result(r):
        pid = r.query.get("id", "")
        if not chat.rec(pid):
            old = pt.get(pid) if P.ID.match(pid) else None      # sent again, when the first answer was lost
            done = bool(old and old.get("chat") and old["slots"][0]["state"] == "done")
            return js({"ok": True} if done else {"error": "no such game"}, 200 if done else 409)
        ok, why = await pt.result(pid, 0, await r.read())
        return js({"ok": True} if ok else {"error": why}, 200 if ok else 409)

    @route(token)
    async def stop(r):
        pid = r.query.get("id", "")
        return js({"ok": bool(chat.rec(pid)) and await pt.cancel(pid)})

    for path, f in (("new", new), ("open", open_), ("act", act), ("result", result), ("stop", stop)):
        app.router.add_post(f"/playtest/chat/{path}", f)
    return chat
