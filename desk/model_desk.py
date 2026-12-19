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

Battleground (AWBW Battleground's own market, real people playing on AWBW; kept apart from the Arena's):
  --bg-bet                 seats with a Keychain item "bg-desk-<seat>" (a Battleground API key) also bet
                           on each new Battleground game, with reasons that respect the players. Seats
                           without a key don't take part (no model calls). Only while the relay's switch
                           is on (/stream-config.json "battleground"), and never on a game it skips.
  --bg-picks               while the stream shows a Battleground segment, each seat picks a side with a
                           reason from the board as the stream shows it; the relay shows them (no market).
                           A fog game: only the relay's spectator board and the COs' meters, and the seats
                           are told it's fog with partial information
  --bg-report NAME         while the stream shows Battleground (the relay's /stream-mode.json), post
                           NAME's real bets on Battleground's market (its public trades) in the stream's
                           chat, at most one line a minute, as far behind as the stream's view; with the
                           bettor's own reason when it posted one to the relay (POST /trade-notes).
"""
import argparse
import collections
import datetime as dt
import json
import os
import pathlib
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

MARKET = os.environ.get("ARENA_MARKET_URL", "https://battle-lab-yhdhzp5hlq-uc.a.run.app/market").rstrip("/")
RELAY = MARKET.rsplit("/market", 1)[0]
BG_API = "https://api.awbwbg.otw.gg"
OPENROUTER = "https://openrouter.ai/api/v1/chat/completions"
MAX_BET = int(os.environ.get("DESK_MAX_BET", "200"))
MAX_CALLS = int(os.environ.get("DESK_MAX_CALLS_PER_DAY", "900"))
LOG = pathlib.Path(os.environ.get("DESK_LOG", pathlib.Path(__file__).resolve().parent.parent / "var" / "desk.jsonl"))

NAMES = {"claude": "Claude", "gpt": "GPT", "gemini": "Gemini"}   # how a seat signs its chat lines
# Every seat gets the same instructions, so the standings compare the models, not styles we wrote.
STYLE = ("Use everything you're given: the board, the map, the COs and the bots' records. Back the side "
         "you think the price undersells, and size the stake to how sure you are and to your gold.")
SEATS = [   # seat name (public label), OpenRouter model, betting style
    ("claude", "anthropic/claude-sonnet-5.5", STYLE),
    ("gpt", "openai/gpt-6.1-terra", STYLE),
    ("gemini", "google/gemini-4-hydrogen", STYLE),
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


# Battleground: real people on AWBW, watched by their community. The same respect rules as the
# Battleground commentary: no mockery, never call a move bad, nothing about what a player should have done.
SYSTEM_BG = """You sit on a betting desk for Battle Lab. This game is a live AWBW Battleground league game between \
two real people on Advance Wars By Web, and AWBW Battleground runs a play-money market on it (no real value). \
You bet play gold on who wins and say why in one line that viewers, and maybe the players, will read.

How the market works: one outcome per player. A share costs its price in cents and pays 100 cents if that \
player wins. Take a side every game: stake 10 to {max_bet} gold, more when you are surer.

Respect comes first: say what you see on the board and why it favours your side, like a commentator who \
admires both players. No sarcasm, no jabs, no mockery, nothing about a player's skill. Never call a move bad, \
wasted, a mistake, an error, a blunder or a misplay, and no "should have" or "would have".

Write the reason in plain words, under 120 characters, with no emoji or hashtags. Base it on what you're \
given (map, COs, the board), not on invented facts."""
SHOW_NOTE = """

On this game you aren't trading: the stream shows your pick and your reason beside the board, and viewers \
bet on AWBW Battleground's own market. Still pick a side and a stake (how sure you are)."""
BG_BANNED = re.compile(r"\b(blunder|mistake|error|misplay|misstep|sloppy|careless|clumsy|foolish|silly|oops|awful|terrible|"
                       r"embarrass\w*|wasted?|throw\w* away|gift(ed|s)?|punish\w*|should have|shouldn't have|would have|could have|"
                       r"noob|bad|worse|worst|weak|dumb|stupid)s?\b", re.I)


def respectful(reason):
    """A Battleground reason, or "" if it uses a word lines about real players never use."""
    return "" if BG_BANNED.search(reason or "") else (reason or "").strip()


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


_COS = {}


def co_name(co_id):
    """A CO's name from its AWBW id (libaw's table, as the relay serves it)."""
    if not _COS:
        _, cos = http("GET", RELAY + "/libaw/data/cos.json", timeout=20)
        _COS.update({v.get("id"): k for k, v in (cos or {}).items() if isinstance(v, dict)})
    return _COS.get(co_id, f"CO {co_id}")


# Battleground's board figures a fog game hides from a spectator (the relay already cuts them from its
# /bg-state.json; cut here too, so a seat never reads them whatever the relay sends).
FOG_HIDDEN = ("funds", "income", "unitCount", "armyValue", "properties", "incomeProperties", "hqCapture")
FOG_NOTE = ("This is a fog-of-war game, so you have partial information: only what an AWBW spectator sees. That is the map, "
            "each HQ and who holds it, the day, the weather, whose turn it is and the COs' power meters, plus any units and "
            "properties listed below as seen. Funds, unit counts and everything out of sight are hidden from you, and you must "
            "not claim to know them. Pick from what you can see and the odds.")


def fog_board_lines(board):
    """A fogged board (the relay's spectator view of a fog game) in words: only what it shows."""
    if not isinstance(board, dict) or not board.get("fogged"):
        return []
    s = board.get("start") or {}
    names = board.get("names") or {}
    who = lambda pid: names.get(str(pid), str(pid))
    sight = {tuple(t) for t in board.get("sight") or [] if isinstance(t, list) and len(t) == 2}
    hqs = [f"{who(b[2].get('owner'))} at ({b[0]}, {b[1]})" for b in s.get("buildings") or []
           if isinstance(b, list) and len(b) == 3 and b[2].get("owner") is not None and (b[0], b[1]) not in sight]
    wx = {"C": "clear", "R": "rain", "S": "snow"}.get(s.get("weather"), s.get("weather"))
    seen = f"{len(sight)} tiles that every player can see" if sight else "no tile (every tile in fog)"
    out = [f"Board as a spectator sees it: day {board.get('day')}, {who(board.get('player'))} to move, "
           f"weather {wx}, a {s.get('width')}x{s.get('height')} map; a spectator sees {seen}."]
    if hqs:
        out.append("  HQs: " + "; ".join(hqs))
    props = [f"({b[0]}, {b[1]}) {who(b[2].get('owner')) if b[2].get('owner') is not None else 'neutral'}"
             + (f", being captured ({b[2].get('capture')} left)" if (b[2].get("capture") or 20) < 20 else "")
             for b in s.get("buildings") or [] if isinstance(b, list) and len(b) == 3 and (b[0], b[1]) in sight]
    if props:
        out.append("  Properties in sight: " + "; ".join(props))
    units = [u for u in (s.get("units") or {}).values() if isinstance(u, dict)]
    def hp(u):
        h = u.get("hp") or {}
        return "?" if h.get("lo") != h.get("hi") and h.get("hi", 0) - h.get("lo", 0) > 10 else str(round((h.get("hi") or 0) / 10))
    if units:
        out.append("  Units in sight: " + "; ".join(f"{who(u.get('owner'))} {u.get('kind')} at ({u.get('x')}, {u.get('y')}) {hp(u)} HP"
                                                       for u in sorted(units, key=lambda u: (str(u.get("owner")), u.get("y", 0), u.get("x", 0)))))
    else:
        out.append("  No units in sight.")
    return out


def bg_briefing(state):
    """What a seat sees of a Battleground game: the map, the players' COs and the board now. Nothing
    from outside the game (ratings, records), which a seat has no business judging people by. A fog
    game: only what a spectator sees (the relay's fogged board, state["board"]), and the seat is told so."""
    m = state["market"]
    meta = m.get("metadata") or {}
    st = state.get("stats") or {}
    fog = bool(meta.get("fog") or st.get("fog") or (state.get("board") or {}).get("fogged"))
    lines = [f"Game: {m['title']}", f"Map: {meta.get('map_name')}", f"Starting funds per property: {meta.get('funds')}",
             f"Fog: {'yes' if fog else 'no'}"] + ([FOG_NOTE] if fog else []) + ["Sides:"]
    for o in m["outcomes"]:
        lines.append(f"  outcome_id {o['id']}: {o['name']}: price {o['price'] * 100:.1f}c")
    if fog:
        lines += fog_board_lines(state.get("board"))
        if st.get("day"):
            lines.append(f"Players (day {st['day']}):")
            for p in sorted(st.get("players", []), key=lambda p: p.get("order") or 0):
                p = {k: v for k, v in p.items() if k not in FOG_HIDDEN}
                meter = f", power meter {p.get('coPower')} of {p.get('coMaxPower')}" if p.get("coPower") is not None else ""
                lines.append(f"  {p.get('username')} (CO {co_name(p.get('coId'))}){meter}" + (", eliminated" if p.get("eliminated") else ""))
    elif st.get("day"):
        lines.append(f"Board: day {st['day']}")
        for p in sorted(st.get("players", []), key=lambda p: p.get("order") or 0):
            lines.append(f"  {p.get('username')} (CO {co_name(p.get('coId'))}): funds {p.get('funds')}, income {p.get('income')}, "
                         f"units {p.get('unitCount')}, army value {p.get('armyValue')}, properties {p.get('properties')}"
                         + (", eliminated" if p.get("eliminated") else ""))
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


def round_(api_key, state, results, budget, live_orders, venue="arena"):
    """One pick per seat on state's market. venue "arena": the Arena Market, every seat (keys
    arena-desk-SEAT); "battleground": AWBW Battleground's market, only seats with a key (bg-desk-SEAT),
    with the respect rules."""
    m = state["market"]
    show = venue == "show"   # a pick shown on the stream's Battleground segment: no market, no gold moves
    bg = venue == "battleground" or show
    api, system = (BG_API, SYSTEM_BG + (SHOW_NOTE if show else "")) if bg else (MARKET, SYSTEM + "\n\nYour style: " + STYLE)
    keys = {seat: keychain(f"bg-desk-{seat}" if venue == "battleground" else f"arena-desk-{seat}") for seat, _, _ in SEATS}
    seats = [x for x in SEATS if keys[x[0]] or not bg]
    if not seats:
        return []
    brief = bg_briefing(state) if bg else briefing(state, results)
    picks = []
    # Each seat's gold, so it bets what it has (an order over its balance is rejected).
    gold_of = {}
    if venue == "battleground":
        for seat, _, _ in seats:
            _, me = http("GET", BG_API + "/v1/me", headers={"Authorization": "Bearer " + keys[seat]}, timeout=20)
            bal = ((me or {}).get("account") or {}).get("balance", (me or {}).get("balance")) if isinstance(me, dict) else None
            if isinstance(bal, (int, float)):   # Battleground's /v1/me nests it under account
                gold_of[NAMES.get(seat, seat)] = bal
    else:
        _, lb = http("GET", MARKET + "/v1/leaderboard", timeout=20)
        gold_of = {e.get("username"): e.get("gold") for e in (lb or {}).get("entries", [])}
    for seat, model, style in seats:
        if not budget.take():
            print("desk: the day's model calls are used up", file=sys.stderr)
            break
        # Blind: no seat sees the others' picks, so they don't simply follow the first one.
        have = gold_of.get(NAMES.get(seat, seat))
        user = brief + (f"\n\nYour gold: {int(have)}." if have is not None else "") + \
            "\n\nYour pick: outcome_id, gold (10 to %d) and a one-line reason." % MAX_BET
        try:
            pick, cost = ask(api_key, model, system.format(max_bet=MAX_BET), user)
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
        if bg:
            pick["reason"] = respectful(pick["reason"])
        rec = {"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "venue": venue, "market_id": m["id"],
               "game": m["title"], "seat": seat, "model": model, "outcome_id": pick["outcome_id"],
               "side": names[pick["outcome_id"]], "gold": gold, "reason": pick["reason"].strip()[:140],
               "price": next(o["price"] for o in m["outcomes"] if o["id"] == pick["outcome_id"]),
               "cost_usd": cost}
        if show:   # shown on the stream with its reason, nothing traded
            status, _ = http("POST", RELAY + "/stream-picks", {"game": str((state.get("game") or {}).get("game_id")), "side": rec["side"],
                                                                "price": rec["price"], "reason": rec["reason"]},
                             {"Authorization": "Bearer " + keys[seat]}, 20)
            rec["shown"] = status
        elif gold > 0:
            key = keys[seat]
            order = {"side": "buy", "outcome_id": pick["outcome_id"], "amount": gold, "market_id": m["id"],
                     "id": f"desk-{'bg-' if bg else ''}{seat}-{m['id']}"}
            if not bg:
                order["note"] = rec["reason"]
            if not (key and live_orders):
                order["dry_run"] = True
            if key:
                status, r = http("POST", api + "/v1/orders", order, {"Authorization": "Bearer " + key}, 20)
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


def chat_say_as(name):
    """A say() for NAME's lines: posted as NAME's own Twitch account when it's signed in
    (twitch_chat.py auth NAME), without the "NAME: " prefix; else as the channel, prefixed."""
    def say(text):
        try:
            import twitch_chat
            if name in twitch_chat.AS_ITEMS and twitch_chat._keychain_get(twitch_chat.AS_ITEMS[name]):
                pre = f"{name}: "
                twitch_chat.say(text[len(pre):] if text.startswith(pre) else text, as_user=name)
                return
        except Exception as e:
            print(f"desk: chat as {name}: {e}", file=sys.stderr)
            return
        chat_say(text)
    return say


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


class BgReporter:
    """A Battleground bettor's real bets on Battleground's own market, posted in the stream's chat while
    the stream shows Battleground: from Battleground's public trades (the relay's copy, /bg-state.json,
    so nothing more is asked of Battleground), at most one line a minute, each once the stream's view
    has caught up to it (the relay's /stream-mode.json "delay"). A short reason the bettor posted to
    the relay (/trade-notes.json) is added when there is one."""

    GAP = 60

    def __init__(self, name, say, clock=time.time, get=None):
        self.name, self.say, self.clock = name, say, clock
        self.get = get or (lambda url: http("GET", url, timeout=20)[1])
        self.seen, self.queue, self.last_line, self.checked, self.mode = None, collections.deque(), 0.0, 0.0, {}
        self.used = set()

    @staticmethod
    def when(tr):
        try:
            return calendar_utc(tr.get("created_at"))
        except ValueError:
            return 0.0

    def line(self, tr, note):
        price = tr.get("price_at_trade") or 0
        if tr.get("shares") and tr.get("cost"):
            price = abs(tr["cost"] / tr["shares"])
        why = f" ({note})" if note else ""
        if (tr.get("shares") or 0) < 0:
            return f"{self.name}: sold {tr['outcome_name']} for {int(round(abs(tr['cost'])))} gold at {round(100 * price)}%{why}"
        return f"{self.name}: {int(round(tr['cost']))} gold on {tr['outcome_name']} at {round(100 * price)}%{why}"

    def tick(self):
        now = self.clock()
        if now - self.checked >= 30:
            self.checked = now
            self.mode = self.get(RELAY + "/stream-mode.json") or {}
            cfg = self.get(RELAY + "/stream-config.json") or {}
            if not cfg.get("battleground") or cfg.get("skip"):   # the relay's switch off (a bgtest=1 page still beacons), or a skipped game
                self.mode = {"mode": "arena"}
            st = self.get(RELAY + "/bg-state.json") if self.mode.get("mode") == "battleground" or self.seen is None else None
            if isinstance(st, dict):
                mine = [t for t in st.get("trades") or [] if str(t.get("username", "")).lower() == self.name.lower()]
                if self.seen is None:   # first look: what's already there is old news
                    self.seen = {t.get("id") for t in mine}
                mid = (st.get("market") or {}).get("id")
                for t in sorted(mine, key=lambda t: t.get("id") or 0):
                    if t.get("id") not in self.seen:
                        self.seen.add(t.get("id"))
                        self.queue.append({**t, "market_id": mid})
        if self.mode.get("mode") != "battleground":
            self.queue.clear()   # only while Battleground is on screen; bets made meanwhile aren't news later
            return None
        delay, since = float(self.mode.get("delay") or 0), float(self.mode.get("since") or 0)
        market = self.mode.get("market")
        while self.queue and ((market is not None and self.queue[0].get("market_id") != market)
                              or self.when(self.queue[0]) < since - delay):
            self.queue.popleft()   # another game's, or made before the segment's view began
        if not self.queue or now - self.last_line < self.GAP:
            return None
        tr = self.queue[0]
        at = self.when(tr)
        if now - at < delay:
            return None   # the stream hasn't reached it yet
        self.queue.popleft()
        if now - at > delay + 600:
            return None   # too stale to be news
        notes = (self.get(RELAY + f"/trade-notes.json?market={tr.get('market_id')}") or {}).get("notes") or []
        n = next((n for n in reversed(notes) if str(n.get("username", "")).lower() == self.name.lower() and n.get("at") not in self.used
                  and n.get("outcome") == tr.get("outcome_name") and abs((n.get("at") or 0) - at) < 180), None)
        note = n and n.get("note")
        if n:
            self.used.add(n.get("at"))   # each reason goes with one bet
        text = self.line(tr, note)
        self.last_line = now
        self.say(text)
        return text


def calendar_utc(s):
    """Seconds since the epoch for Battleground's "YYYY-MM-DD HH:MM:SS" (UTC)."""
    return dt.datetime.strptime(str(s)[:19].replace("T", " "), "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt.timezone.utc).timestamp()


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
    ap.add_argument("--bg-bet", action="store_true", help="seats with a Battleground key bet on Battleground games too")
    ap.add_argument("--bg-report", metavar="NAME", help="post NAME's Battleground bets in chat while the stream shows Battleground")
    ap.add_argument("--bg-picks", action="store_true", help="the seats pick (no market) on the Battleground game the stream shows")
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
    reporter = None
    if a.bg_report and a.chat:
        reporter = BgReporter(a.bg_report, chat_say_as(a.bg_report))
    bg_done, bg_checked = set(), 0
    picked, picks_checked = set(), 0
    while True:
        if reporter:
            said = reporter.tick()
            if said:
                print(f"chat: {said}")
        if a.bg_picks and time.time() - picks_checked > 15:
            # The stream is on a Battleground segment: each seat picks from the board as the stream shows it
            # (the relay's state that far behind), shown beside the board. Once a game.
            picks_checked = time.time()
            _, mode = http("GET", RELAY + "/stream-mode.json", timeout=20)
            _, cfg = http("GET", RELAY + "/stream-config.json", timeout=20) if (mode or {}).get("mode") == "battleground" else (0, None)
            if cfg and cfg.get("battleground") and not cfg.get("skip") and mode.get("game") not in picked:
                _, sst = http("GET", RELAY + f"/bg-state.json?delay={int(mode.get('delay') or 0)}", timeout=20)
                sm = (sst or {}).get("market")
                if sm and sm.get("status") == "open" and not sst.get("skip") and str((sst.get("game") or {}).get("game_id")) == str(mode.get("game")):
                    if (sm.get("metadata") or {}).get("fog") or (sst.get("stats") or {}).get("fog"):
                        # A fog game: the seats read the board the stream shows, as a spectator sees it.
                        _, sst["board"] = http("GET", RELAY + f"/board.json?delay={int(mode.get('delay') or 0)}", timeout=20)
                    picked.add(mode["game"])
                    print(f"\nStream segment: Battleground {sm['title']}")
                    round_(api_key, sst, [], budget, False, venue="show")
        if a.bg_bet and time.time() - bg_checked > 30:
            # Battleground's state as the relay has it (no extra requests to Battleground for reading).
            bg_checked = time.time()
            _, cfg = http("GET", RELAY + "/stream-config.json", timeout=20)
            _, bst = http("GET", RELAY + "/bg-state.json", timeout=20) if (cfg or {}).get("battleground") else (0, None)
            bm = (bst or {}).get("market")
            if bm and bst.get("skip"):   # a player whose games are never featured: no bets either
                bm = None
            if bm and bm.get("status") == "open" and bm["id"] not in bg_done:
                bg_done.add(bm["id"])
                if (bm.get("metadata") or {}).get("fog") or (bst.get("stats") or {}).get("fog"):
                    _, bst["board"] = http("GET", RELAY + "/board.json", timeout=20)   # a fog game: the spectator's board
                print(f"\nBattleground {bm['title']}")
                round_(api_key, bst, [], budget, a.live, venue="battleground")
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
