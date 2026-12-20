"""Hot or not for the Endless soundtrack's tracks (POST /music/vote, GET /music/votes.json).

The page shows a thumbs up and down on the Endless track playing. Each browser makes a random id
once (localStorage) and sends it with its vote; the relay keeps only a short SHA-256 of it, per
track, so a browser has one vote a track and can change or take it back. Nothing else about a
voter is kept or logged (no cookies, no IP addresses).

Votes are kept in memory and go to the store (music-votes.json) at most every FLUSH_S seconds when
something changed, so a restart loses at most that much:

    gcloud storage cat gs://BUCKET/battle-lab/music-votes.json
    curl -s https://<relay>/music/votes.json

A body is at most MAX_BODY bytes; at most RATE votes a minute are taken per instance (more are
dropped), and at most MAX_VOTERS voters a track are kept (new voters past that are dropped).
"""
import hashlib, json, re, time

TRACK = re.compile(r"^endless-[a-z0-9-]{1,40}$")
VOTER = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
MAX_BODY = 256
RATE = 600
MAX_VOTERS = 200_000
FLUSH_S = 60   # the relay flushes it with the campaign counts (campaign_stats.FLUSH_S)
NAME = "music-votes.json"


def parse(body, tracks=None):
    """(track, voter, v) from a POST body ({"track", "voter", "v": 1 | -1 | 0}), or None. `tracks`:
    the track names allowed (None: any name of the Endless form)."""
    if not body or len(body) > MAX_BODY:
        return None
    try:
        d = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(d, dict):
        return None
    track, voter, v = d.get("track"), d.get("voter"), d.get("v")
    if not (isinstance(track, str) and TRACK.match(track)) or (tracks is not None and track not in tracks):
        return None
    if not (isinstance(voter, str) and VOTER.match(voter)) or v not in (1, -1, 0) or isinstance(v, bool):
        return None
    return track, voter, v


def voter_key(voter):
    return hashlib.sha256(voter.encode()).hexdigest()[:16]


class TrackVotes:
    def __init__(self, store, tracks=None, clock=time.time, log=print):
        self.store, self.tracks, self.clock, self.log = store, tracks, clock, log
        self.votes = {}              # track -> {voter key: 1 | -1}
        self.dirty = False
        self.window, self.used = 0, 0
        try:
            saved = json.loads(store.read(NAME) or "null") or {}
            for t, vs in (saved.get("votes") or {}).items():
                if TRACK.match(t) and isinstance(vs, dict):
                    self.votes[t] = {k: v for k, v in vs.items() if v in (1, -1)}
        except Exception as e:   # a damaged file starts empty rather than stopping the relay
            log(f"music votes: couldn't read {NAME}: {e}")

    def vote(self, body):
        """Takes one POST body; the track's tally and this voter's vote, or None if refused."""
        got = parse(body, self.tracks)
        if not got:
            return None
        minute = int(self.clock() // 60)
        if minute != self.window:
            self.window, self.used = minute, 0
        if self.used >= RATE:
            return None
        self.used += 1
        track, voter, v = got
        k = voter_key(voter)
        vs = self.votes.setdefault(track, {})
        if v == 0:
            if vs.pop(k, None) is not None:
                self.dirty = True
        elif vs.get(k) != v:
            if k not in vs and len(vs) >= MAX_VOTERS:
                return None
            vs[k] = v
            self.dirty = True
        return {"track": track, **self.count(track), "mine": vs.get(k, 0)}

    def count(self, track):
        vs = self.votes.get(track) or {}
        up = sum(1 for v in vs.values() if v > 0)
        return {"up": up, "down": len(vs) - up}

    def mine(self, voter, track):
        if not (isinstance(voter, str) and VOTER.match(voter)):
            return 0
        return (self.votes.get(track) or {}).get(voter_key(voter), 0)

    def tally(self):
        """Every track with a vote, best first (by up minus down, then by votes)."""
        rows = [{"track": t, **self.count(t)} for t in self.votes if self.votes[t]]
        rows.sort(key=lambda r: (-(r["up"] - r["down"]), -(r["up"] + r["down"]), r["track"]))
        return rows

    def flush(self):
        if not self.dirty:
            return False
        self.dirty = False
        self.store.write(NAME, json.dumps({"votes": self.votes}, separators=(",", ":")))
        return True
