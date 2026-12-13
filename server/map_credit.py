"""Credit for AWBW maps: a map's name, its author and its AWBW page (GET /map-credit.json?id=N or ?name=X).

Every view of a board made from an AWBW map shows it, so the authors get their due. Where the
facts come from, cheapest first:
  - server/map-ids.json: the maps the Arena plays, id -> {name, author} (public facts on AWBW's
    map page, no map data), and the names the feed uses for them ("Chasing Light", "A Hope
    Forlorn (verified)") -> id;
  - the relay store: the map_info of any map a spectated game used (awbw/maps/ID.json), and the
    credits fetched before (awbw/map-credit/ID.json);
  - the names the current-games list pairs with ids (learn()), for a name the page only knows;
  - AWBW's map_info, fetched ONCE a map, politely (the replay fetcher's pacer), then kept. A
    failed fetch isn't retried for an hour, and at most FETCHES_PER_HOUR new maps are asked for.
Maps libaw made itself (a skirmish) are in none of these, so they get no credit and no link.
"""
import asyncio, json, re, time
from pathlib import Path

PAGE = "https://awbw.amarriner.com/prevmaps.php?maps_id={mid}"
FETCHES_PER_HOUR = 30
RETRY_AFTER = 3600
KNOWN = json.loads((Path(__file__).resolve().parent / "map-ids.json").read_text())


def base_name(name):
    """The map's name without the feed's trailing note: "A Hope Forlorn (verified)" -> "A Hope Forlorn"
    (a ": note" is dropped by id_of when the whole name isn't a known map)."""
    return re.sub(r"\s*\([^)]*\)\s*$", "", name or "").strip()


def credit_of(mid, name, author):
    return {"id": int(mid), "name": name, "author": author or None, "url": PAGE.format(mid=int(mid))}


class MapCredit:
    def __init__(self, store, fetch=None, clock=time.time):
        self.store, self.fetch, self.clock = store, fetch, clock   # fetch(mid) -> map_info dict or None
        self.by_name = {}          # lower-case name -> id, from learn() and the known maps
        for mid, m in KNOWN["maps"].items():
            self.by_name[m["name"].lower()] = int(mid)
        for n, mid in KNOWN["names"].items():
            self.by_name[n.lower()] = int(mid)
        self.memo = {}             # id -> credit
        self.failed = {}           # id -> when it last failed
        self.recent = []           # when each fetch was made, for the hourly cap
        self.busy = {}             # id -> the task fetching it

    def learn(self, name, mid):
        """A name the current-games list pairs with an id."""
        if name and mid:
            self.by_name.setdefault(name.lower(), int(mid))

    def id_of(self, name):
        n = (name or "").strip().lower()
        b = base_name(n)
        return self.by_name.get(n) or self.by_name.get(b) or self.by_name.get(b.split(":")[0].strip())

    def _read(self, path):
        try:
            t = self.store.read(path)
            return json.loads(t) if t else None
        except Exception:
            return None

    def cached(self, mid):
        """The credit for a map we already have (no request), else None."""
        mid = int(mid)
        if mid in self.memo:
            return self.memo[mid]
        k = KNOWN["maps"].get(str(mid))
        c = credit_of(mid, k["name"], k["author"]) if k else None
        for path in (f"awbw/map-credit/{mid}.json", f"awbw/maps/{mid}.json"):
            if c:
                break
            m = self._read(path)
            if m and m.get("Name"):
                c = credit_of(mid, m["Name"], m.get("Author"))
        if c:
            self.memo[mid] = c
        return c

    async def credit(self, mid=None, name=None):
        """{"id", "name", "author", "url"} for a map by id or by the name a game gives it, or None
        for a map that isn't AWBW's (or isn't known yet and couldn't be fetched)."""
        if not mid:
            mid = self.id_of(name)
        if not mid:
            return None
        mid = int(mid)
        c = self.cached(mid)
        if c or not self.fetch:
            return c
        now = self.clock()
        if now - self.failed.get(mid, -1e9) < RETRY_AFTER:
            return None
        self.recent = [t for t in self.recent if now - t < 3600]
        if len(self.recent) >= FETCHES_PER_HOUR and mid not in self.busy:
            return None
        if mid not in self.busy:
            self.recent.append(now)
            self.busy[mid] = asyncio.ensure_future(self._get(mid))
        try:
            return await asyncio.shield(self.busy[mid])
        finally:
            if self.busy.get(mid) and self.busy[mid].done():
                self.busy.pop(mid, None)

    async def _get(self, mid):
        try:
            m = await self.fetch(mid)
        except Exception:
            m = None
        if not m or not m.get("Name"):
            self.failed[mid] = self.clock()
            return None
        c = credit_of(mid, m["Name"], m.get("Author"))
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, self.store.write, f"awbw/map-credit/{mid}.json", json.dumps({"Name": c["name"], "Author": c["author"]}))
        self.memo[mid] = c
        return c
