#!/usr/bin/env python3
"""Battle Lab's outage checker: run every few minutes (Cloud Scheduler -> Cloud Run job
battle-lab-monitor, deploy/monitor/deploy.sh). Each check logs one line, "monitor: ok <check>"
or "monitor: FAIL <check>: <why>". A log-based metric counts the FAIL lines by check, and an
alert policy emails when a check fails and again when it recovers (docs/deploy.md "Monitoring").

Checks:
  relay   the market's state answers
  arena   the Arena's board (/exhibition.json) moves: a game being played had a new move in the last
          ARENA_STALE_S, and after a game's end (or a relay restart) a new board came within
          ARENA_GAP_S. It looks at the board, not the market: a game without a market (a free-for-all,
          an operator's spotlight) moves while the market's state stays as the last game left it
  desk    the model desk bet: a game past its prematch window has the desk's picks
  stream  twitch.tv/battlelabtv is live (Twitch's API, with the market's Twitch app)

Env: RELAY (the relay's URL), TWITCH_CLIENT_ID, TWITCH_CLIENT_SECRET, ARENA_STALE_S (360: a
slow bot's turn may take 330), ARENA_GAP_S (600), ARENA_OFF (1 while the Arena is switched off on
purpose), TWITCH_LOGIN (battlelabtv). Stdlib only.
"""
import json, os, sys, time, urllib.parse, urllib.request
from datetime import datetime

RELAY = os.environ.get("RELAY", "https://battle-lab-yhdhzp5hlq-uc.a.run.app").rstrip("/")
STALE_S = float(os.environ.get("ARENA_STALE_S", "360"))
GAP_S = float(os.environ.get("ARENA_GAP_S", "600"))
# A board this close to its limit is looked at again when it gets there, not at the next run 5 minutes later.
WAIT_S = 240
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


def arena_quiet(board):
    """(seconds the Arena has been quiet, how many it may be, what it was doing), or None when the
    board can't say (no feed set up, or a relay from before "moved_s" that has no board yet)."""
    quiet = board.get("moved_s", board.get("age"))
    if quiet is None:
        return None
    if board.get("none"):
        return quiet, GAP_S, "no game"
    game = f"game {board.get('game')}"
    if board.get("over"):
        return quiet, GAP_S, f"no new game after {game}"
    starts = ago((board.get("prematch") or {}).get("starts_at"))
    if starts is not None:   # announced: its first move is due at starts_at
        return min(quiet, starts), STALE_S, f"no first move in {game}"
    return quiet, STALE_S, f"no new move in {game}, turn {board.get('turn')}"


def check_arena(fetch, sleep=time.sleep):
    """fetch() gives the Arena's board."""
    if os.environ.get("ARENA_OFF") == "1":
        return None
    q = arena_quiet(fetch())
    if q and 0 < q[1] - q[0] <= WAIT_S:
        sleep(q[1] - q[0] + 1)
        q = arena_quiet(fetch())
    return f"{q[2]} for {q[0] / 60:.0f} min" if q and q[0] >= q[1] else None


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
        run("desk", check_desk, state)
    run("stream", check_stream)
    # Last, since it may wait. One FAIL of it sends the alert (arena-policy.json), so a relay that
    # doesn't answer, which is the relay check's to report, isn't one.
    if state is not None:
        try:
            problem = check_arena(lambda: get(RELAY + "/exhibition.json"))
        except Exception as e:   # noqa: BLE001
            print(f"monitor: skip arena: {type(e).__name__}: {e}"[:200], flush=True)
        else:
            report("arena", problem)


if __name__ == "__main__":
    sys.exit(main())
