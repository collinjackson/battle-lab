#!/usr/bin/env python3
"""The model desk: a few language models watch the Arena Market, each bets play gold on the game
about to start and gives a one-line reason. Each model reads the earlier picks before making its own.

Standard library only. Models are called through OpenRouter; bets go through the market's API.

  OPENROUTER_API_KEY       or the Keychain item "openrouter-api-key"
  ARENA_MARKET_URL         default: the live relay's /market
  arena-desk-<seat>        Keychain item holding that seat's arena_ key; a seat without one only
                           prices its bet (dry run)
  DESK_MAX_BET             most gold a seat may stake on one game (default 200)
  DESK_MAX_CALLS_PER_DAY   model calls per UTC day across all seats (default 900)

  python3 desk/model_desk.py --once        one round on the current game, then exit
  python3 desk/model_desk.py               watch: one round per new game
"""
import argparse
import datetime as dt
import json
import os
import pathlib
import subprocess
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

MARKET = os.environ.get("ARENA_MARKET_URL", "https://battle-lab-yhdhzp5hlq-uc.a.run.app/market").rstrip("/")
OPENROUTER = "https://openrouter.ai/api/v1/chat/completions"
MAX_BET = int(os.environ.get("DESK_MAX_BET", "200"))
MAX_CALLS = int(os.environ.get("DESK_MAX_CALLS_PER_DAY", "900"))
LOG = pathlib.Path(os.environ.get("DESK_LOG", pathlib.Path(__file__).resolve().parent.parent / "var" / "desk.jsonl"))

NAMES = {"claude": "Claude", "gpt": "GPT", "gemini": "Gemini"}   # how a seat signs its chat lines
SEATS = [   # seat name (public label), OpenRouter model, betting style
    ("claude", "anthropic/claude-sonnet-5.5",
     "You weigh the board: properties, units, funds and the day count. You bet big only when they agree."),
    ("gpt", "openai/gpt-6.1-terra",
     "You are the desk's contrarian. Prices near 90c or more are usually overconfident, so you back the "
     "underdog unless the board makes it truly hopeless, and you say what could go right for it."),
    ("gemini", "google/gemini-4-hydrogen",
     "You read the bots and COs: their records, their habits and how their CO suits the map."),
]

SYSTEM = """You sit on a betting desk for Battle Lab's Arena, where computer bots play Advance Wars-style \
games against each other. You bet play gold (no real value) on who wins the game about to start or in \
progress, and say why in one line that viewers will read.

How the market works: one outcome per side. A share costs its price in cents and pays 100 cents if that \
side wins. The House moves the price partway toward a public win model each turn, so the price mostly \
reflects that model; you profit only when you read the game better than it. The desk is a show, so take a \
side every game: stake 10 to {max_bet} gold, more when you are surer.

What is not an edge: early differences that come from turn order. The side that moves first collects \
income first, so on day 1 or 2 one side often shows more funds or a unit more; the maps are built so that \
evens out. Don't bet on that, and don't cite it as a reason. Likewise equal properties on a symmetric map \
say nothing.

What is an edge: the CO matchup on this map (powers, which units the terrain favours: sea, air, roads, \
cities), each bot's brain and how it plays, its record, and later in the game real board changes \
(properties taken, army value, units lost, a power coming up).

Write the reason in plain words, under 120 characters, with no emoji or hashtags. Speak for yourself. \
Base it on what you're given (map, COs, the bots' brains and records, the board), \
not on invented facts."""

SCHEMA = {
    "name": "desk_pick",
    "strict": True,
    "schema": {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "outcome_id": {"type": "integer"},
            "gold": {"type": "integer", "minimum": 10, "maximum": MAX_BET},
            "reason": {"type": "string", "maxLength": 140},
        },
        "required": ["outcome_id", "gold", "reason"],
    },
}


def keychain(service):
    if sys.platform != "darwin":
        return ""
    try:
        return subprocess.run(["security", "find-generic-password", "-s", service, "-w"],
                              capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def http(method, url, body=None, headers=None, timeout=60):
    h = {"Accept": "application/json", "User-Agent": "battle-lab-desk/0.1", **(headers or {})}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"null")
        except ValueError:
            return e.code, None
    except (urllib.error.URLError, OSError, ValueError) as e:
        print(f"http {method} {url}: {e}", flush=True)
        return 0, None


# ---------- what the models see ----------

def records(results):
    """Each bot's wins and games over the recent results, from the market titles."""
    rec = {}
    for g in results:
        title = g.get("title", "")
        if ": " not in title or " vs " not in title:
            continue
        sides = title.split(": ", 1)[1].split(" vs ")
        winner = (g.get("winning_outcome") or {}).get("name")
        for side in sides:
            for bot in side.split(" + "):
                w, n = rec.get(bot, (0, 0))
                rec[bot] = (w + (side == winner), n + 1)
    return {b: f"{w}-{n - w}" for b, (w, n) in sorted(rec.items())}


def briefing(state, results):
    m = state["market"]
    model = {o["outcome_id"]: o["p"] for o in state.get("model") or []}
    meta = m.get("metadata") or {}
    # Anything else the Arena publishes about the game (e.g. each bot's brain), as given.
    extra = {k: v for k, v in meta.items() if k not in ("game_id", "map_name", "rules", "teams")}
    lines = [f"Game: {m['title']}", f"Map: {meta.get('map_name')}",
             f"Rules: {json.dumps(meta.get('rules'))}"] + \
            ([f"About the bots and game: {json.dumps(extra)}"] if extra else []) + [
             f"Phase: {state.get('phase')} (prematch = not started yet)", "Sides:"]
    for o in m["outcomes"]:
        lines.append(f"  outcome_id {o['id']}: {o['name']}: price {o['price'] * 100:.1f}c, "
                     f"win model {model.get(o['id'], 0) * 100:.1f}c")
    st = state.get("stats")
    if st:
        lines.append(f"Board: day {st.get('day')} of {st.get('maxDays')}")
        for p in st.get("players", []):
            lines.append(f"  {p.get('username')} (team {p.get('team')}, CO {p.get('co')}): funds {p.get('funds')}, "
                         f"units {p.get('unitCount')}, properties {p.get('properties')}"
                         + (", eliminated" if p.get("eliminated") else ""))
    rec = records(results)
    if rec:
        lines.append("Recent records (wins-losses over the last 20 games): "
                     + ", ".join(f"{b} {r}" for b, r in rec.items()))
    return "\n".join(lines)


def ask(api_key, model, system, user):
    status, r = http("POST", OPENROUTER, {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "response_format": {"type": "json_schema", "json_schema": SCHEMA},
        "max_tokens": 3000,
        "reasoning": {"effort": "low"},
        "provider": {"data_collection": "deny", "require_parameters": True},
        "usage": {"include": True},
    }, {"Authorization": "Bearer " + api_key, "X-Title": "Battle Lab desk"}, timeout=90)
    if status != 200 or not r or not r.get("choices"):
        raise RuntimeError(f"{model}: HTTP {status}: {json.dumps(r)[:300]}")
    content = r["choices"][0]["message"].get("content")
    if not content:
        raise RuntimeError(f"{model}: empty reply ({r['choices'][0].get('finish_reason')})")
    pick = json.loads(content)
    return pick, (r.get("usage") or {}).get("cost")


# ---------- a round ----------

class Budget:
    def __init__(self):
        self.day, self.calls = None, 0

    def take(self):
        today = dt.datetime.now(dt.timezone.utc).date()
        if today != self.day:
            self.day, self.calls = today, 0
        if self.calls >= MAX_CALLS:
            return False
        self.calls += 1
        return True


def round_(api_key, state, results, budget, live_orders):
    m = state["market"]
    brief = briefing(state, results)
    picks = []
    # Each seat's gold, so it bets what it has (an order over its balance is rejected).
    _, lb = http("GET", MARKET + "/v1/leaderboard", timeout=20)
    gold_of = {e.get("username"): e.get("gold") for e in (lb or {}).get("entries", [])}
    for seat, model, style in SEATS:
        if not budget.take():
            print("desk: the day's model calls are used up", file=sys.stderr)
            break
        # Blind: no seat sees the others' picks, so they don't simply follow the first one.
        have = gold_of.get(NAMES.get(seat, seat))
        user = brief + (f"\n\nYour gold: {int(have)}." if have is not None else "") + \
            "\n\nYour pick: outcome_id, gold (10 to %d) and a one-line reason." % MAX_BET
        try:
            pick, cost = ask(api_key, model, SYSTEM.format(max_bet=MAX_BET) + "\n\nYour style: " + style, user)
        except (RuntimeError, ValueError, urllib.error.URLError) as e:
            print(f"desk: {seat}: {e}", file=sys.stderr)
            continue
        names = {o["id"]: o["name"] for o in m["outcomes"]}
        if pick["outcome_id"] not in names:
            print(f"desk: {seat} picked an unknown outcome {pick['outcome_id']}", file=sys.stderr)
            continue
        gold = max(10, min(MAX_BET, int(pick["gold"])))
        if have is not None and gold > have:   # can't stake more than it has
            gold = int(have)
            if gold < 10:
                print(f"desk: {seat} has {have:.0f} gold, too little to bet", file=sys.stderr)
                continue
        rec = {"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "market_id": m["id"],
               "game": m["title"], "seat": seat, "model": model, "outcome_id": pick["outcome_id"],
               "side": names[pick["outcome_id"]], "gold": gold, "reason": pick["reason"].strip()[:140],
               "price": next(o["price"] for o in m["outcomes"] if o["id"] == pick["outcome_id"]),
               "cost_usd": cost}
        if gold > 0:
            key = keychain(f"arena-desk-{seat}")
            order = {"side": "buy", "outcome_id": pick["outcome_id"], "amount": gold, "market_id": m["id"],
                     "id": f"desk-{seat}-{m['id']}", "note": rec["reason"]}
            if not (key and live_orders):
                order["dry_run"] = True
            if key:
                status, r = http("POST", MARKET + "/v1/orders", order, {"Authorization": "Bearer " + key}, 20)
                rec["order"] = {"status": status, "result": (r or {}).get("status"), "dry_run": order.get("dry_run", False)}
            else:
                rec["order"] = {"skipped": "no key for this seat"}
        picks.append(rec)
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a") as f:
            f.write(json.dumps(rec) + "\n")
        print(f"{seat:>7} {gold:>4} on {rec['side']} @ {rec['price'] * 100:.0f}c: {rec['reason']}")
    return picks


def chat_say(text):
    try:
        import twitch_chat
        twitch_chat.say(text)
    except Exception as e:   # chat is a bonus: a failed line never stops the desk
        print(f"desk: chat: {e}", file=sys.stderr)


def chat_picks(m, picks):
    sides = " vs ".join(o["name"] for o in m["outcomes"])
    meta = m.get("metadata") or {}
    where = meta.get("map_name") or "the Arena"
    if (meta.get("rules") or {}).get("generated"):   # credit the generator's author on generated maps
        where += " (a map generated by npiriou's awbw-map-generator: github.com/npiriou/awbw-map-generator)"
    chat_say(f"New game on {where}: {sides}. The desk's picks:")
    for p in picks:
        chat_say(f"[{NAMES.get(p['seat'], p['seat'])}] {p['gold']} gold on {p['side']} at {p['price'] * 100:.0f}c: {p['reason']}")


def chat_result(lr, picks):
    """The settled game's winner and each seat's play-money result (a share pays 1 gold)."""
    win = (lr.get("winning_outcome") or {}).get("id")
    name = (lr.get("winning_outcome") or {}).get("name")
    if win is None:
        chat_say("That game ended without a winner, so every bet is undone.")
        return
    parts = []
    for p in picks:
        pnl = p["gold"] / p["price"] - p["gold"] if p["outcome_id"] == win and p["price"] > 0 else -p["gold"]
        parts.append(f"{NAMES.get(p['seat'], p['seat'])} {'+' if pnl >= 0 else '-'}{abs(round(pnl))}")
    why = ""
    if lr.get("reason"):   # optional, e.g. "Day 20 limit: most properties", with a score per side
        sc = lr.get("score") or {}
        nums = "–".join(str(v) for v in sc.values()) if isinstance(sc, dict) and sc else ""
        why = f" ({lr['reason']}{', ' + nums if nums else ''})"
    chat_say(f"{name} won{why}. Desk: " + ", ".join(parts) + ".")


HOLD_MAX = int(os.environ.get("DESK_HOLD_MAX", "240"))   # seconds new picks wait for the last result


def last_logged():
    """The most recent game's picks from the log, so a restart neither bets nor posts again."""
    try:
        recs = [json.loads(l) for l in LOG.open()]
    except (OSError, ValueError):
        return None, []
    if not recs:
        return None, []
    mid = recs[-1]["market_id"]
    return mid, [r for r in recs if r["market_id"] == mid]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true", help="one round on the current game, then exit")
    ap.add_argument("--live", action="store_true", help="place real orders for seats with keys (default: dry run)")
    ap.add_argument("--chat", action="store_true", help="post picks and results in the channel's Twitch chat")
    ap.add_argument("--poll", type=int, default=8, help="seconds between market checks")
    a = ap.parse_args()
    api_key = os.environ.get("OPENROUTER_API_KEY") or keychain("openrouter-api-key")
    if not api_key:
        sys.exit("desk: no OpenRouter key (OPENROUTER_API_KEY or Keychain openrouter-api-key)")
    budget, done = Budget(), set()
    # Chat order: a game's result always goes out before the next game's picks. unsettled holds the
    # picks of games whose result hasn't been posted (in the order they opened); waiting holds picks
    # placed but not yet posted, held until every earlier game's result is out (or HOLD_MAX passes).
    unsettled, waiting = {}, {}
    restore = last_logged()   # applied once the market is read: only if that game is still on
    last_results_check = 0
    while True:
        status, state = http("GET", MARKET + "/v1/state", timeout=20)
        if status != 200 or not state:
            time.sleep(a.poll)
            continue
        m = state.get("market")
        cur = m["id"] if m and m["status"] == "open" else None
        lr = state.get("last_result") or {}
        if restore:
            rid, recs = restore
            restore = None
            if rid is not None and rid == cur:
                done.add(rid)
                unsettled[rid] = recs
                print(f"desk: resuming market {rid} (already bet)")
        # 1. Results: from last_result, or (for an older game it no longer shows) from /v1/results.
        found = {}
        if lr.get("market_id") in unsettled:
            found[lr["market_id"]] = lr
        stale = [k for k in unsettled if k != cur and k not in found]
        if stale and time.time() - last_results_check > 30:
            last_results_check = time.time()
            _, res = http("GET", MARKET + "/v1/results", timeout=20)
            for g in (res or {}).get("games", []):
                if g.get("market_id") in stale:
                    found[g["market_id"]] = g
        for k in list(unsettled):
            if k in found:
                picks = unsettled.pop(k)
                if k in waiting:   # never posted (the game ended first): skip both lines
                    waiting.pop(k)
                    print(f"desk: game {k} settled before its picks went out; skipping both")
                elif a.chat:
                    chat_result(found[k], picks)
                    print(f"chat: result of market {k}")
        # 2. A new game: bet now (the pre-match window is short), post later.
        if m and m["status"] == "open" and m["id"] not in done:
            _, res = http("GET", MARKET + "/v1/results", timeout=20)
            print(f"\n{m['title']} ({state.get('phase')})")
            picks = round_(api_key, state, (res or {}).get("games", []), budget, a.live)
            done.add(m["id"])
            if picks:
                unsettled[m["id"]] = picks
                waiting[m["id"]] = (m, picks, time.time())
        # 3. Post held picks once every earlier game's result is out.
        for k in sorted(waiting):
            wm, wpicks, since = waiting[k]
            earlier = [e for e in unsettled if e < k and e not in waiting]
            if earlier and time.time() - since < HOLD_MAX:
                break
            for e in earlier:   # its result never came in time: drop it rather than post it late
                unsettled.pop(e, None)
                print(f"desk: no result for market {e} after {HOLD_MAX}s; dropped")
            waiting.pop(k)
            if a.chat:
                chat_picks(wm, wpicks)
                print(f"chat: picks for market {k}")
        if a.once:
            return
        time.sleep(a.poll)


if __name__ == "__main__":
    main()
