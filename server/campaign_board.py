"""The Campaign's verified day-count leaderboard: POST /campaign/run, GET /campaign/board.json.

On a win the page sends the run it played: the mission, every action of the game (both sides') with
the luck seed of each, a short nickname and the day it claims. The relay replays the record with
libaw (`awbw-replay --verify-run`, libaw::runcheck) and keeps the run ONLY if the replay is a win
for the player on the claimed day. The page's word is never taken. (What a record proves is that
the game was played by the rules; the opponent's moves are checked to be legal, not to be Search
AI's, so the board is a game, not a proof of artifice.)

Ranking: fewest days, then earliest submission. Each mission has its own board, kept as one JSON
in the store (campaign-board/MISSION.json): per entry only a short id (a hash of the run, so the
same run can't be entered twice), the nickname (optional, at most NAME_MAX characters, letters,
digits, spaces, - _ '; default "anonymous"; a name with a slur or a sexual term in it becomes
"anonymous"), the day and the submission time. No accounts, emails, IP addresses or cookies, and
nothing about the visitor is logged.

Operator switch: an entry id listed in campaign-board/hidden.json (a JSON list) is left off the
board (the entry is kept). To hide one:
    gcloud storage cat gs://BUCKET/battle-lab/campaign-board/hard-rain.json      (find its "id")
    echo '["abcd1234ef"]' | gcloud storage cp - gs://BUCKET/battle-lab/campaign-board/hidden.json
The page lists the top TOP of the board; the store is read at most every few seconds.
"""
import asyncio, codecs, hashlib, json, re, time, unicodedata
from datetime import datetime, timezone

MISSIONS = {"hard-rain", "takeover"}
NAME_MAX = 20
TOP = 20
MAX_BODY = 1024 * 1024
# A run played on a page loaded before the mission's rules last changed: it can't be replayed under
# the rules the board now checks with, so it is refused, and the player is told why.
STALE = ("This mission's rules changed while your page was open, so this run can't be checked for the "
         "leaderboard. The win is still yours on this device. Reload the page to play the current version.")
MAX_ENTRIES = 5000          # kept per mission (the fastest)
RATE = 30                   # verifications a minute per instance
VERIFY_S = 20
PREFIX = "campaign-board/"
ANON = "anonymous"
NAME_OK = re.compile(r"[^\w '\-]", re.UNICODE)
LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "8": "b", "@": "a", "$": "s", "!": "i", "|": "i", "+": "t"})
# Slurs and sexual terms, rot13-encoded so the list isn't a wall of them. STEMS match inside the
# letters of a name; WORDS only as whole words (short ones that sit inside ordinary words).
STEMS = codecs.decode("avtt snttbg ergneq xvxr puvax tbbx genaal jrgonpx ornare juber fyhg phag chffl cravf intvan qvyqb oybjwbo unaqwbo phzfubg cbea encvfg wvmm obare shpx fuvg zbgures pbpxfhpx uvgyre trabpvq puvyqzbyrfg evzwbo betnfz rebgvp znfgheo", "rot13").split()
WORDS = set(codecs.decode("frk frkl phz gvg gvgf nff nefr qvpx pbpx nany nahf snt sntf qlxr pbba cnxv anmv encr encrq encrf ubeal ahqr ahqrf anxrq phzzvat fcvp crqb cnrqb", "rot13").split())


def clean_name(raw):
    """The nickname as shown: NFKC, only letters, digits, spaces, - _ ', blanks collapsed, at most
    NAME_MAX characters; ANON when empty, or when it holds a term from the filter."""
    if not isinstance(raw, str):
        return ANON
    s = unicodedata.normalize("NFKC", raw)
    s = NAME_OK.sub("", s)
    s = re.sub(r"\s+", " ", s).strip()[:NAME_MAX].strip()
    if not s or blocked(s):
        return ANON
    return s


def blocked(name):
    plain = "".join(c for c in unicodedata.normalize("NFKD", name.lower()) if not unicodedata.combining(c))
    for form in (plain, plain.translate(LEET)):
        letters = re.sub(r"[^a-z]", "", form)
        squeezed = re.sub(r"(.)\1+", r"\1", letters)   # fuuuck
        if any(t in letters or t in squeezed for t in STEMS):
            return True
        if WORDS & set(re.findall(r"[a-z]+", form)):
            return True
        if letters in WORDS or squeezed in WORDS:   # "s e x"
            return True
    return False


def run_id(run):
    blob = json.dumps(run, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(blob).hexdigest()[:10]


def ranked(entries, hidden=()):
    """The visible entries, best first: fewest days, then earliest submission."""
    vis = [e for e in entries if e["id"] not in hidden]
    return sorted(vis, key=lambda e: (e["day"], e["at"], e["id"]))


class Board:
    def __init__(self, store, verify, clock=time.time, log=print):
        """`verify`: async function(run) -> {"ok", "won", "day"} (or {"ok": False, "error"})."""
        self.store, self.verify, self.clock, self.log = store, verify, clock, log
        self.lock = asyncio.Lock()
        self.window, self.used = 0, 0
        self.cache = {}   # mission -> (time read, ranked entries)

    def _doc(self, mission):
        try:
            d = json.loads(self.store.read(f"{PREFIX}{mission}.json") or "{}")
        except ValueError:
            d = {}
        return {"format": "battle-lab-campaign-board", "mission": mission, "entries": list(d.get("entries", []))}

    def _hidden(self):
        try:
            h = json.loads(self.store.read(f"{PREFIX}hidden.json") or "[]")
        except ValueError:
            return set()
        return {x for x in h if isinstance(x, str)} if isinstance(h, list) else set()

    async def top(self, mission, n=TOP):
        """[{rank, name, day, id}] for the board's best n, or None for an unknown mission."""
        if mission not in MISSIONS:
            return None
        now = self.clock()
        got = self.cache.get(mission)
        if not got or now - got[0] > 5:
            loop = asyncio.get_running_loop()
            doc = await loop.run_in_executor(None, self._doc, mission)
            hidden = await loop.run_in_executor(None, self._hidden)
            got = self.cache[mission] = (now, ranked(doc["entries"], hidden))
        return [{"rank": i + 1, "name": e["name"], "day": e["day"], "id": e["id"]} for i, e in enumerate(got[1][:n])]

    async def submit(self, body):
        """Handles one POST body: (HTTP status, JSON reply)."""
        if len(body) > MAX_BODY:
            return 413, {"ok": False, "error": "too big"}
        try:
            d = json.loads(body)
        except (ValueError, UnicodeDecodeError):
            return 400, {"ok": False, "error": "not JSON"}
        run = d.get("run") if isinstance(d, dict) else None
        if not isinstance(run, dict) or run.get("mission") not in MISSIONS or not isinstance(run.get("log"), list):
            return 400, {"ok": False, "error": "no run"}
        claimed = d.get("day")
        if not isinstance(claimed, int) or isinstance(claimed, bool) or not 1 <= claimed <= 99:
            return 400, {"ok": False, "error": "no day"}
        now = self.clock()
        minute = int(now // 60)
        if minute != self.window:
            self.window, self.used = minute, 0
        if self.used >= RATE:
            return 429, {"ok": False, "error": "busy, try again in a minute"}
        self.used += 1
        mission = run["mission"]
        # The revision of the mission's rules the page played under (libaw's missions carry one; a
        # page from before they did sends none, which the engine reads as 1). The engine decides.
        rev = run.get("revision")
        run = {"mission": mission, "log": run["log"]}
        check = dict(run, revision=rev) if isinstance(rev, int) and not isinstance(rev, bool) else run
        try:
            res = await asyncio.wait_for(self.verify(check), VERIFY_S)
        except Exception as e:  # noqa: BLE001 - a verifier that fails is not a verdict on the run
            self.log("campaign board: verifier failed:", type(e).__name__)
            return 503, {"ok": False, "error": "the verifier is down, try again later"}
        if not res.get("ok"):
            if res.get("stale"):
                return 422, {"ok": False, "stale": True, "error": STALE}
            return 422, {"ok": False, "error": "the run didn't replay"}
        if not res.get("won") or res.get("day") != claimed:
            return 422, {"ok": False, "error": "the replay is not a win on that day"}
        name = clean_name(d.get("name"))
        rid = run_id(run)
        loop = asyncio.get_running_loop()
        async with self.lock:
            doc = await loop.run_in_executor(None, self._doc, mission)
            if any(e["id"] == rid for e in doc["entries"]):
                return 409, {"ok": False, "error": "this run is already on the board", "id": rid}
            at = datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%f")[:-3] + "Z"
            doc["entries"].append({"id": rid, "name": name, "day": claimed, "at": at})
            doc["entries"] = sorted(doc["entries"], key=lambda e: (e["day"], e["at"]))[:MAX_ENTRIES]
            await loop.run_in_executor(None, self.store.write, f"{PREFIX}{mission}.json", json.dumps(doc, sort_keys=True))
            self.cache.pop(mission, None)
        hidden = await loop.run_in_executor(None, self._hidden)
        rank = next((i + 1 for i, e in enumerate(ranked(doc["entries"], hidden)) if e["id"] == rid), None)
        self.log("campaign board", mission, "day", claimed, "rank", rank)
        return 200, {"ok": True, "id": rid, "name": name, "day": claimed, "rank": rank}


def replay_verifier(binary):
    """The verifier the relay uses: libaw's `awbw-replay --verify-run` run on the record."""
    async def verify(run):
        p = await asyncio.create_subprocess_exec(binary, "--verify-run", stdin=asyncio.subprocess.PIPE,
                                                 stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
        out, _ = await p.communicate(json.dumps(run).encode())
        return json.loads(out or b"{}")
    return verify
