#!/usr/bin/env python3
"""Battle Lab's outage checker: run every few minutes (Cloud Scheduler -> Cloud Run job
battle-lab-monitor, deploy/monitor/deploy.sh). Each check logs one line, "monitor: ok <check>"
or "monitor: FAIL <check>: <why>". A log-based metric counts the FAIL lines by check, and an
alert policy emails when a check fails and again when it recovers (docs/deploy.md "Monitoring").

Checks:
  relay   the market's state answers
  arena   the Arena moves: a market is open and its board changed in the last ARENA_STALE_MIN
  desk    the model desk bet: a game past its prematch window has the desk's picks
  stream  twitch.tv/battlelabtv is live (Twitch's API, with the market's Twitch app)

Env: RELAY (the relay's URL), TWITCH_CLIENT_ID, TWITCH_CLIENT_SECRET, ARENA_STALE_MIN (10),
TWITCH_LOGIN (battlelabtv). Stdlib only.
"""
import json, os, sys, time, urllib.parse, urllib.request
from datetime import datetime

RELAY = os.environ.get("RELAY", "https://battle-lab-yhdhzp5hlq-uc.a.run.app").rstrip("/")
STALE = float(os.environ.get("ARENA_STALE_MIN", "10")) * 60
LOGIN = os.environ.get("TWITCH_LOGIN", "battlelabtv")
UA = {"User-Agent": "battle-lab-monitor"}


def get(url, headers=None, data=None, timeout=20):
    req = urllib.request.Request(url, data=data, headers={**UA, **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def ago(stamp):
    """Seconds since an ISO time or epoch seconds, or None."""
    if stamp is None:
        return None
    try:
        t = float(stamp) if isinstance(stamp, (int, float)) else datetime.fromisoformat(str(stamp).replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None
    return time.time() - t


def check_arena(state):
    m = state.get("market")
    if not m:
        # Between games there's no market for a couple of minutes; a long gap is a stall.
        last = ago((state.get("last_result") or {}).get("resolved_at"))
        return f"no game for {last / 60:.0f} min" if last is not None and last > STALE else None
    age = ago(state.get("updated_at"))
    if age is not None and age > STALE:
        return f"no board change for {age / 60:.0f} min ({m.get('title')})"
    return None


def check_desk(state):
    m = state.get("market")
    if not m or state.get("phase") != "live":
        return None
    started = ago(state.get("starts_at"))
    if started is not None and started < 180:
        return None   # just started: the desk bets in the prematch window, give it a moment
    return None if m.get("desk") else f"no desk picks in {m.get('title')}"


def check_stream():
    cid, secret = os.environ.get("TWITCH_CLIENT_ID"), os.environ.get("TWITCH_CLIENT_SECRET")
    if not cid or not secret:
        return None
    tok = get("https://id.twitch.tv/oauth2/token", data=urllib.parse.urlencode(
        {"client_id": cid, "client_secret": secret, "grant_type": "client_credentials"}).encode())["access_token"]
    live = get(f"https://api.twitch.tv/helix/streams?user_login={LOGIN}",
               {"Client-Id": cid, "Authorization": "Bearer " + tok}).get("data")
    return None if live else f"twitch.tv/{LOGIN} is offline"


def report(name, problem):
    print(f"monitor: FAIL {name}: {problem}" if problem else f"monitor: ok {name}", flush=True)


def run(name, fn, *args):
    try:
        report(name, fn(*args))
    except Exception as e:   # noqa: BLE001 - a check that can't run is reported, not raised
        report(name, f"check broke: {type(e).__name__}: {e}"[:200])


def main():
    try:
        state = get(RELAY + "/market/v1/state")
        report("relay", None)
    except Exception as e:   # noqa: BLE001 - any failure to answer is the outage
        report("relay", f"{type(e).__name__}: {e}"[:200])
        state = None
    if state is not None:
        run("arena", check_arena, state)
        run("desk", check_desk, state)
    run("stream", check_stream)


if __name__ == "__main__":
    sys.exit(main())
