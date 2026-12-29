"""The bots that connect over the bot API (docs/bot-api-operator.md), registered in the relay's store: who each one
is, whether it is on, its key and what was changed. They are unranked, and anyone may pick one for a
playtest unless it is hidden.

Store playtest/api-bots.json, written only through change():
  {"bots": {ID: {"id", "name", "owner", "enabled", "created", "updated",
                 "key": {"sha256", "hint" (its last 4 characters), "issued"} | null,
                 "log": [{"at", "by", "what"}]}}}
A key is random, shown once when issued, and kept only as its hash. How a bot plays (maps, caps) is its
entry in playtest_bots.Registry, under the same name; add() makes both.

Operator route (bearer EXHIBITION_TOKEN; tools/bot-api-admin.py):
  GET  /playtest/admin/api-bots        the records, without key hashes
  POST /playtest/admin/api-bots        {"do": "add", "name", "owner"[, "hidden": true, "caps", "rules"]}
                                       {"do": "on" | "off" | "hide" | "show" | "rotate" | "revoke", "name"}   ("by": who asked, for the log)
A hidden bot is off the public list and plays only the operator's playtests.
                                       -> {"ok", "bot"[, "key" (add, rotate)]}
"""
import asyncio, hashlib, hmac, json, re, secrets, time

from aiohttp import web

NAME = "playtest/api-bots.json"
FRESH_S = 60            # another instance's change is seen within this
LOG = 200
DO = ("add", "on", "off", "hide", "show", "rotate", "revoke")
OURS = ("flakbot", "juggermaster", "battlelab", "official", "admin", "operator")   # not inside a new bot's name


def skeleton(name):
    """A name without what makes look-alikes: case, dashes, digits for letters."""
    return re.sub(r"[^a-z0-9]", "", str(name).lower().translate(str.maketrans("013457i", "oleastl")))


def name_taken(name, others):
    """Why a new bot can't be called this, or None. others: the names in use, labels and AWBW names too."""
    s = skeleton(name)
    if any(skeleton(x) in s for x in OURS):
        return f"{name} looks like one of Battle Lab's own names"
    like = next((o for o in others if o and skeleton(o) == s), None)
    return f"{name} is too close to {like}" if like else None


def digest(key):
    # Plain SHA-256 is enough: the keys are 32 random bytes, not passwords.
    return hashlib.sha256(key.encode()).hexdigest()


def shown(bot):
    k = bot.get("key")
    return {**bot, "key": {"hint": k["hint"], "issued": k["issued"]} if k else None}


class ApiBots:
    def __init__(self, store, registry, clock=time.time, log=print):
        self.store, self.reg, self.clock, self.log = store, registry, clock, log
        self.bots, self.read_at = {}, None
        self.lock = asyncio.Lock()

    def _read(self):
        """(records, generation). A file that can't be read raises, so it is never written over."""
        raw, gen = self.store.read_gen(NAME)
        return (json.loads(raw)["bots"] if raw else {}), gen

    async def _refresh(self):
        async with self.lock:
            if self.read_at is None or self.clock() - self.read_at >= FRESH_S:
                self.read_at = self.clock()
                try:
                    self.bots, _ = await asyncio.get_running_loop().run_in_executor(None, self._read)
                except Exception as e:      # the last good copy serves on
                    self.log(f"bot api: records: {type(e).__name__}: {str(e)[:120]}")

    async def all(self):
        await self._refresh()
        return self.bots

    async def by_key(self, key):
        """The record of the enabled bot this key belongs to, or None."""
        await self._refresh()
        d = digest(key)
        return next((b for b in self.bots.values() if b["enabled"] and b["key"] and hmac.compare_digest(b["key"]["sha256"], d)), None)

    def _changed(self, do, name, owner, by):
        for _ in range(5):
            bots, gen = self._read()
            now = int(self.clock())
            bot = next((b for b in bots.values() if b["name"] == name), None)
            if do == "add":
                if bot:
                    raise ValueError(f"{name} is registered already")
                bot = {"id": "bot-" + secrets.token_hex(6), "name": name, "owner": owner, "enabled": True, "created": now, "key": None, "log": []}
                bots[bot["id"]] = bot
            elif not bot:
                raise ValueError(f"no bot called {name}")
            key = None
            if do in ("add", "rotate"):
                key = "blab_" + secrets.token_urlsafe(32)
                bot["key"] = {"sha256": digest(key), "hint": key[-4:], "issued": now}
            elif do == "revoke":
                bot["key"] = None
            elif do in ("on", "off"):
                bot["enabled"] = do == "on"
            bot["updated"] = now
            bot["log"] = [*bot["log"], {"at": now, "by": by, "what": do}][-LOG:]
            if self.store.write_if(NAME, json.dumps({"bots": bots}), gen):
                return bots, bot, key
        raise RuntimeError("the records kept changing")

    def _names(self):
        """Every name a new one could be taken for."""
        import playtest as pt
        return [*pt.HOUSE_BOTS, *(h["label"] for h in pt.HOUSE_BOTS.values()), *pt.FLAKBOTS, *(f["name"] for f in pt.FLAKBOTS.values()),
                *(b["name"] for b in self.bots.values()), *(e.get(k) for e in self.reg.doc["bots"].values() for k in ("name", "label", "awbw"))]

    async def change(self, do, name, by, owner=None, caps=None, rules=None, hidden=False):
        """(record, the new key or None). ValueError with what's wrong."""
        if do not in DO:
            raise ValueError("do: " + ", ".join(DO))
        loop = asyncio.get_running_loop()
        async with self.lock:
            if do == "add":
                owner = str(owner or "").strip()
                if len(owner) > 60 or not owner.isprintable():
                    raise ValueError("owner: up to 60 printable characters")
                if not isinstance(hidden, bool):
                    raise ValueError("hidden: true or false")
                entry = {"name": name, "author": owner, "mode": "session", "hidden": hidden, **({"caps": caps} if caps else {}), **({"rules": rules} if rules else {})}
                self.reg.check(entry)       # before anything is written
                self.bots, _ = await loop.run_in_executor(None, self._read)
                why = name_taken(name, self._names())
                if why:
                    raise ValueError(why)
            elif do in ("hide", "show"):
                entry = {**(self.reg.get(name) or {}), "hidden": do == "hide"}
                if entry.get("mode") != "session":
                    raise ValueError(f"no bot called {name}")
            self.bots, bot, key = await loop.run_in_executor(None, self._changed, do, name, owner, by)
            self.read_at = self.clock()
            if do in ("add", "hide", "show"):
                await loop.run_in_executor(None, self.reg.upsert, entry)
        self.log(f"bot api: {name}: {do} by {by}")
        return bot, key


def routes(app, bots, worker_token=None):
    def answer(doc, status=200):
        return web.json_response(doc, status=status, headers={"Cache-Control": "no-store"})

    async def admin(r):
        got = r.headers.get("Authorization", "")
        if not worker_token or not hmac.compare_digest(got.encode(), f"Bearer {worker_token}".encode()):
            return answer({"error": "unauthorized"}, 401)
        if r.method == "GET":
            return answer({"bots": [shown(b) for b in (await bots.all()).values()]})
        try:
            b = await r.json()
        except ValueError:
            b = None
        if not isinstance(b, dict):
            return answer({"error": "a JSON object"}, 400)
        try:
            bot, key = await bots.change(b.get("do"), str(b.get("name") or ""), str(b.get("by") or "operator")[:40], b.get("owner"), b.get("caps"), b.get("rules"), b.get("hidden", False))
        except ValueError as e:
            return answer({"error": str(e)}, 400)
        return answer({"ok": True, "bot": shown(bot), **({"key": key} if key else {})})

    app.router.add_get("/playtest/admin/api-bots", admin)
    app.router.add_post("/playtest/admin/api-bots", admin)
