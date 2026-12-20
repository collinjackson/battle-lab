"""Anonymous visit counts for every page (POST /analytics/visit) and the stream's Twitch viewers.

No cookies, nothing stored in the browser, no raw IP addresses, User-Agents or referrer URLs kept or
logged. Each page sends one beacon on load (web/visit.js): its path, the `ref` query value if any,
the referrer's hostname only (worked out in the browser), and whether it is the stream's kiosk view
(?stream=1, deploy/stream/: counted as a "stream render", never a visitor).

A visitor is SHA-256(week salt | IP | User-Agent), cut to 64 bits. The salt is random, made when the
ISO week (Monday to Sunday, UTC) starts, and kept only in the store (analytics/salt/YYYY-Www.json,
so a relay restart doesn't count everyone twice) until that week ends; then the salt file is
deleted and the hashes are cut from that week's day files, which keep only their counts. A weekly
salt rather than a daily one, so the week's unique visitors (the audience number) can be counted:
the cost is that one visitor's days can be linked within that week, never past it, and never back
to an address once the salt is gone.

One file a UTC day, analytics/YYYY-MM-DD.json in the store:
  views {path: n}, visitors (distinct hashes that day), refs {ref: n}, referrers {host: n},
  stream_renders {path: n}, bots n (dropped beacons from crawlers and headless browsers),
  twitch {polls, live, sum, peak} (GET /helix/streams every TWITCH_POLL_S), and, until the week ends,
  hashes [...].

  gcloud storage cat gs://BUCKET/battle-lab/analytics/2026-12-19.json | jq 'del(.hashes)'

A beacon is at most MAX_BODY bytes; at most PER_IP a minute per visitor and RATE a minute in all are
taken (the rest are dropped); each day's tables keep at most MAX_KEYS keys (more go to "other").
GET /analytics/summary (Authorization: Bearer ANALYTICS_KEY) and the page /stats/traffic read it.
"""
import hashlib, json, re, secrets, threading, time
from datetime import datetime, timedelta, timezone

MAX_BODY = 512
PER_IP = 20
RATE = 1200
MAX_KEYS = 200
MAX_HASHES = 500_000
FLUSH_S = 60
TWITCH_POLL_S = 300
TWITCH_LOGIN = "battlelabtv"
PREFIX = "analytics/"
SALTS = "analytics/salt/"

PATH = re.compile(r"^/[a-z0-9/_-]{0,48}$")
REF = re.compile(r"^[a-z0-9_-]{1,24}$")
HOST = re.compile(r"^[a-z0-9-]{1,63}(\.[a-z0-9-]{1,63}){0,6}$")
OWN_HOSTS = {"battlelab.tv", "battle-lab-pi.vercel.app"}
BOT_UA = re.compile(r"bot|crawl|spider|slurp|headless|phantom|puppeteer|playwright|lighthouse|preview|"
                    r"facebookexternalhit|embedly|curl|wget|python|go-http|java/|okhttp|node-fetch|axios|scrapy", re.I)


def day_of(now):
    return datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%d")


def week_of(day):
    """ISO week of a YYYY-MM-DD day: '2026-W51'."""
    y, w, _ = datetime.strptime(day, "%Y-%m-%d").isocalendar()
    return f"{y}-W{w:02d}"


def week_days(week):
    """The seven YYYY-MM-DD days of an ISO week."""
    monday = datetime.strptime(week + "-1", "%G-W%V-%u")
    return [(monday + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(7)]


def is_bot(ua):
    return not ua or bool(BOT_UA.search(ua))


def norm_path(p):
    if not isinstance(p, str):
        return None
    p = p.lower().split("?")[0].split("#")[0]
    if p.endswith(".html"):
        p = p[:-5]
    if p in ("/index", ""):
        p = "/"
    if len(p) > 1:
        p = p.rstrip("/")
    return p if PATH.match(p) and "//" not in p else None


def norm_host(h):
    if not h:
        return ""
    if not isinstance(h, str):
        return "other"
    h = h.lower().strip(".")
    if h.startswith("www."):
        h = h[4:]
    if h in OWN_HOSTS or h.endswith(".battlelab.tv"):
        return ""     # moving between our own pages isn't a referrer
    return h if HOST.match(h) else "other"


def parse(body):
    """{"path", "ref", "host", "stream"} from a beacon body ({"p": path, "ref", "rh": referrer host,
    "s": 1 on the stream}), or None. `ref` is '' when absent and 'other' when it isn't a short token;
    likewise `host` ('' for none or our own site)."""
    if not body or len(body) > MAX_BODY:
        return None
    try:
        d = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(d, dict):
        return None
    path = norm_path(d.get("p"))
    if path is None:
        return None
    ref = d.get("ref") or ""
    if ref:
        ref = ref.lower() if isinstance(ref, str) and REF.match(ref.lower()) else "other"
    return {"path": path, "ref": ref, "host": norm_host(d.get("rh")), "stream": d.get("s") in (1, True, "1")}


def client_addr(headers, remote):
    """The visitor's address on Cloud Run: the last X-Forwarded-For entry (the one Google's front end
    adds; earlier ones are whatever the client sent)."""
    xff = [x.strip() for x in (headers.get("X-Forwarded-For") or "").split(",") if x.strip()]
    return xff[-1] if xff else (remote or "")


def visitor_hash(salt, addr, ua):
    return hashlib.sha256(f"{salt}|{addr}|{ua}".encode()).hexdigest()[:16]


def _bump(table, key, n=1):
    if key not in table and len(table) >= MAX_KEYS:
        key = "other"
    table[key] = table.get(key, 0) + n


def empty_day(day):
    return {"format": "battle-lab-analytics", "day": day, "views": {}, "visitors": 0, "refs": {}, "referrers": {},
            "stream_renders": {}, "bots": 0, "twitch": {"polls": 0, "live": 0, "sum": 0, "peak": 0}, "hashes": []}


class Analytics:
    def __init__(self, store, clock=time.time, log=print):
        self.store, self.clock, self.log = store, clock, log
        self.day, self.doc, self.seen, self.dirty = None, None, set(), False
        self.salts = {}                 # week -> salt (the current week's only, in practice)
        self.window, self.used, self.per_ip = 0, 0, {}
        self.lock = threading.RLock()   # flush runs in a worker thread

    # ---- the store ----
    def _read(self, name):
        try:
            return json.loads(self.store.read(name) or "null")
        except ValueError:
            return None

    def _salt(self, week):
        if week not in self.salts:
            got = self._read(f"{SALTS}{week}.json")
            if not (got and isinstance(got.get("salt"), str)):
                got = {"week": week, "salt": secrets.token_hex(32)}
                self.store.write(f"{SALTS}{week}.json", json.dumps(got))
            self.salts = {week: got["salt"]}   # an older week's salt is never needed again
        return self.salts[week]

    def _today(self):
        day = day_of(self.clock())
        if day != self.day:
            if self.doc is not None and self.dirty:
                self._write()
            doc = self._read(f"{PREFIX}{day}.json") or empty_day(day)
            base = empty_day(day)
            base.update(doc)
            self.day, self.doc, self.seen, self.dirty = day, base, set(base.get("hashes") or []), False
        return self.doc

    def _write(self):
        self.doc["hashes"] = sorted(self.seen)
        self.doc["visitors"] = len(self.seen)
        self.store.write(f"{PREFIX}{self.doc['day']}.json", json.dumps(self.doc, sort_keys=True))
        self.dirty = False

    # ---- counting ----
    def _rate_ok(self, key):
        minute = int(self.clock() // 60)
        if minute != self.window:
            self.window, self.used, self.per_ip = minute, 0, {}
        if self.used >= RATE or self.per_ip.get(key, 0) >= PER_IP:
            return False
        self.used += 1
        self.per_ip[key] = self.per_ip.get(key, 0) + 1
        return True

    def visit(self, body, addr, ua):
        with self.lock:
            return self._visit(body, addr, ua)

    def _visit(self, body, addr, ua):
        """Counts one beacon; returns what it counted as: 'visit', 'stream', 'bot', or None (refused)."""
        got = parse(body)
        if not got:
            return None
        ua = (ua or "")[:400]
        doc = self._today()
        h = visitor_hash(self._salt(week_of(self.day)), addr, ua)
        if not self._rate_ok(h):
            return None
        self.dirty = True
        if got["stream"]:
            _bump(doc["stream_renders"], got["path"])
            return "stream"
        if is_bot(ua):
            doc["bots"] += 1
            return "bot"
        _bump(doc["views"], got["path"])
        if got["ref"]:
            _bump(doc["refs"], got["ref"])
        if got["host"]:
            _bump(doc["referrers"], got["host"])
        if len(self.seen) < MAX_HASHES:
            self.seen.add(h)
        doc["visitors"] = len(self.seen)
        return "visit"

    def twitch_sample(self, viewers):
        with self.lock:
            return self._twitch_sample(viewers)

    def _twitch_sample(self, viewers):
        """One poll of the channel: viewers now, or None when it is offline."""
        t = self._today()["twitch"]
        t["polls"] += 1
        if viewers is not None:
            t["live"] += 1
            t["sum"] += int(viewers)
            t["peak"] = max(t["peak"], int(viewers))
        self.dirty = True

    def flush(self):
        with self.lock:
            return self._flush()

    def _flush(self):
        """Writes today's file if anything changed, and closes any week that has ended."""
        self._today()
        if self.dirty:
            try:
                self._write()
            except Exception as e:
                self.log("analytics: store failed:", e)
                return
            d = self.doc
            self.log("analytics", d["day"], json.dumps({"visitors": d["visitors"], "views": sum(d["views"].values()),
                                                         "stream": sum(d["stream_renders"].values()), "bots": d["bots"]}))
        self.close_weeks()

    def close_weeks(self):
        """For every week before this one that still has a salt: cut the hashes from its day files
        (after counting the week's unique visitors into each), then delete the salt."""
        now_week = week_of(day_of(self.clock()))
        for name in self.store.list(SALTS):
            week = name[len(SALTS):].removesuffix(".json")
            if week >= now_week:
                continue
            uniq = len(self.week_hashes(week))
            for day in week_days(week):
                doc = self._read(f"{PREFIX}{day}.json")
                if doc and "hashes" in doc:
                    doc["visitors"] = len(set(doc["hashes"])) if doc["hashes"] else doc.get("visitors", 0)
                    doc["week_visitors"] = uniq
                    del doc["hashes"]
                    self.store.write(f"{PREFIX}{day}.json", json.dumps(doc, sort_keys=True))
            self.store.delete(name)
            self.salts.pop(week, None)
            self.log("analytics: closed", week, "unique visitors", uniq)

    # ---- reading ----
    def day_doc(self, day):
        if day == self.day:
            return {**self.doc, "hashes": sorted(self.seen), "visitors": len(self.seen)}
        return self._read(f"{PREFIX}{day}.json")

    def week_hashes(self, week):
        out = set()
        for day in week_days(week):
            doc = self.day_doc(day)
            out.update((doc or {}).get("hashes") or [])
        return out

    def week_visitors(self, week):
        """The week's unique visitors: from its hashes while it is open, else the count kept at closing."""
        hs = self.week_hashes(week)
        if hs:
            return len(hs)
        for day in week_days(week):
            doc = self.day_doc(day)
            if doc and "week_visitors" in doc:
                return doc["week_visitors"]
        return 0

    def summary(self, days=28):
        with self.lock:
            return self._summary(days)

    def _summary(self, days=28):
        """Counts only (never hashes): the last `days` days, each ISO week among them, and totals."""
        self._today()
        end = datetime.strptime(self.day, "%Y-%m-%d")
        out, weeks, tot = [], [], {"views": {}, "refs": {}, "referrers": {}, "stream_renders": {}}
        for i in range(days - 1, -1, -1):
            day = (end - timedelta(days=i)).strftime("%Y-%m-%d")
            doc = self.day_doc(day) or empty_day(day)
            tw = doc.get("twitch") or {}
            out.append({"day": day, "visitors": doc.get("visitors", 0), "views": sum(doc.get("views", {}).values()),
                        "stream_renders": sum(doc.get("stream_renders", {}).values()), "bots": doc.get("bots", 0),
                        "twitch_avg": round(tw["sum"] / tw["live"], 1) if tw.get("live") else None,
                        "twitch_peak": tw.get("peak", 0), "twitch_live_min": tw.get("live", 0) * TWITCH_POLL_S // 60})
            for k in tot:
                for key, n in doc.get(k, {}).items():
                    tot[k][key] = tot[k].get(key, 0) + n
            w = week_of(day)
            if w not in weeks:
                weeks.append(w)
        top = lambda t: sorted(t.items(), key=lambda kv: -kv[1])[:25]
        return {"today": self.day, "week": week_of(self.day), "days": out,
                "weeks": [{"week": w, "visitors": self.week_visitors(w), "partial": w == week_of(self.day)}
                          for w in weeks],
                "top_pages": top(tot["views"]), "refs": top(tot["refs"]), "referrers": top(tot["referrers"]),
                "stream_renders": top(tot["stream_renders"])}


class TwitchViewers:
    """The channel's viewers now (Helix GET /streams), with an app access token (client credentials)."""

    def __init__(self, client_id, client_secret, login=TWITCH_LOGIN):
        self.id, self.secret, self.login = client_id, client_secret, login
        self.token, self.expires = None, 0

    async def _token(self, http):
        if self.token and time.time() < self.expires - 300:
            return self.token
        async with http.post("https://id.twitch.tv/oauth2/token", data={
                "client_id": self.id, "client_secret": self.secret, "grant_type": "client_credentials"}) as r:
            tok = await r.json(content_type=None)
        if r.status != 200 or "access_token" not in tok:
            raise RuntimeError(f"twitch token: HTTP {r.status}")
        self.token, self.expires = tok["access_token"], time.time() + int(tok.get("expires_in", 3600))
        return self.token

    async def viewers(self, http):
        """Viewers now, or None when offline."""
        for attempt in (0, 1):
            tok = await self._token(http)
            async with http.get("https://api.twitch.tv/helix/streams", params={"user_login": self.login},
                                headers={"Authorization": f"Bearer {tok}", "Client-Id": self.id}) as r:
                if r.status == 401 and attempt == 0:
                    self.token = None
                    continue
                if r.status != 200:
                    raise RuntimeError(f"twitch streams: HTTP {r.status}")
                data = (await r.json(content_type=None)).get("data") or []
            return int(data[0].get("viewer_count", 0)) if data else None
