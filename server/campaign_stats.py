"""Anonymous play counts for the Campaign page (POST /practice/count).

Daily totals only: nothing about a visitor is kept or logged (no cookies, no IP addresses, no ids).
Each count is one event name, plus the page's `ref` source when it matches REF. Counts gather in
memory and go to the store every FLUSH_S seconds as one small JSON per UTC day
(campaign-stats/YYYY-MM-DD.json, merged with what's there, so a restart loses at most a minute),
with a log line of the day's totals:

    gcloud storage cat gs://BUCKET/battle-lab/campaign-stats/2026-12-14.json
    gcloud logging read 'textPayload:"campaign stats"' --limit 5

A body is at most MAX_BODY bytes; at most RATE counts a minute are taken per instance (more are
dropped, not queued), and at most DAY_CAP per counter a day.
"""
import json, re, time
from datetime import datetime, timezone

EVENTS = {"load", "start", "day3", "day6", "day10", "win", "loss", "turn-search-ai", "turn-greedy", "bonus-start", "bonus-win", "bonus-loss"}
REF = re.compile(r"^[a-z0-9-]{1,20}$")
MAX_BODY = 256
RATE = 600
DAY_CAP = 1_000_000
FLUSH_S = 60
PREFIX = "campaign-stats/"


def today(now=None):
    return datetime.fromtimestamp(now if now is not None else time.time(), timezone.utc).strftime("%Y-%m-%d")


def parse(body):
    """(event, ref) from a POST body ({"e": event, "ref": source}), or None. `ref` is '' when
    absent, and 'other' when it isn't a short lowercase token."""
    if not body or len(body) > MAX_BODY:
        return None
    try:
        d = json.loads(body)
    except (ValueError, UnicodeDecodeError):
        return None
    if not isinstance(d, dict) or d.get("e") not in EVENTS:
        return None
    ref = d.get("ref") or ""
    if ref and not (isinstance(ref, str) and REF.match(ref)):
        ref = "other"
    return d["e"], ref


class CampaignStats:
    def __init__(self, store, clock=time.time, log=print):
        self.store, self.clock, self.log = store, clock, log
        self.pending = {}            # day -> {"total": {event: n}, "by_ref": {ref: {event: n}}}
        self.window, self.used = 0, 0

    def count(self, body):
        """Counts one POST body; whether it was taken."""
        got = parse(body)
        if not got:
            return False
        now = self.clock()
        minute = int(now // 60)
        if minute != self.window:
            self.window, self.used = minute, 0
        if self.used >= RATE:
            return False
        self.used += 1
        event, ref = got
        day = self.pending.setdefault(today(now), {"total": {}, "by_ref": {}})
        if day["total"].get(event, 0) >= DAY_CAP:
            return False
        day["total"][event] = day["total"].get(event, 0) + 1
        if ref:
            r = day["by_ref"].setdefault(ref, {})
            r[event] = r.get(event, 0) + 1
        return True

    def flush(self):
        """Adds the pending counts to each day's file in the store; logs the day's totals."""
        pending, self.pending = self.pending, {}
        for day, add in sorted(pending.items()):
            name = f"{PREFIX}{day}.json"
            try:
                cur = json.loads(self.store.read(name) or "{}")
            except ValueError:
                cur = {}
            total, by_ref = cur.get("total", {}), cur.get("by_ref", {})
            for k, n in add["total"].items():
                total[k] = total.get(k, 0) + n
            for ref, evs in add["by_ref"].items():
                r = by_ref.setdefault(ref, {})
                for k, n in evs.items():
                    r[k] = r.get(k, 0) + n
            doc = {"format": "battle-lab-campaign-stats", "day": day, "total": total, "by_ref": by_ref}
            try:
                self.store.write(name, json.dumps(doc, sort_keys=True))
            except Exception as e:  # keep them for the next flush
                self.log("campaign stats: store failed:", e)
                back = self.pending.setdefault(day, {"total": {}, "by_ref": {}})
                for k, n in add["total"].items():
                    back["total"][k] = back["total"].get(k, 0) + n
                for ref, evs in add["by_ref"].items():
                    r = back["by_ref"].setdefault(ref, {})
                    for k, n in evs.items():
                        r[k] = r.get(k, 0) + n
                continue
            self.log("campaign stats", day, json.dumps({"total": total, "by_ref": by_ref}, sort_keys=True))
