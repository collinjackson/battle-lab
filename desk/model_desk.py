#!/usr/bin/env python3
"""The model desk: a few language models watch the Arena Market, each bets play gold on the game
about to start and gives a one-line reason.

On a new Arena game each seat first states its win chance for every side (a short call, no bet), and
the House opens the game's price at the average of those estimates (POST /market/admin/open, with the
operator's bearer from MARKET_SECRET). Then each seat bets against that price: it buys the side it
rates above the average, and a seat at the average backs its own favorite (a tiebreak). If a seat's
estimate fails or the open is refused, the round falls back to bets against the win model's price.
After the open the House reprices toward its win model each turn as usual. Arena only: Battleground
venues are unchanged.

Standard library only. Models are called through OpenRouter; bets go through the market's API.

  OPENROUTER_API_KEY       or the Keychain item "openrouter-api-key"
  ARENA_MARKET_URL         default: the live relay's /market
  arena-desk-<seat>        Keychain item holding that seat's arena_ key; a seat without one only
                           prices its bet (dry run)
  DESK_MAX_BET             most gold a seat may stake on one game (default 200)
  DESK_MAX_CALLS_PER_DAY   model calls per UTC day across all seats, estimates included (default 900)
  MARKET_SECRET            the relay's market secret, for the opening price (default: the Keychain
                           item "market-secret", else Secret Manager market-secret); without it, no
                           median open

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

  --rated                  the seats also back a side on the rated League game that the Arena shows: no market,
                           a daily limit of its own (desk/rated_desk.py)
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
    ("gemini", "google/gemini-helium", STYLE),
]
# Which briefing a logged estimate came from (tools/predict_exhibition.py scores each apart).
# 2 (2026-12-31): no win model before the game starts; Gemini's seat is Helium.
BRIEF = 2

INTRO = """You sit on a betting desk for Battle Lab's Arena, where computer bots play Advance Wars-style \
games against each other. """
EDGES = """What is not an edge: early differences that come from turn order. The side that moves first collects \
income first, so on day 1 or 2 one side often shows more funds or a unit more; the maps are built so that \
evens out. A map may also give the side that moves later an extra starting unit, to make up for moving second: \
that is not an edge either. Don't bet on that, and don't cite it as a reason. Likewise equal properties on a symmetric map \
say nothing.

What is an edge: the CO matchup on this map (powers, which units the terrain favours: sea, air, roads, \
cities), each bot's brain and how it plays, its record, and later in the game real board changes \
(properties taken, army value, units lost, a power coming up)."""
REASON = """Write the reason in plain words, under 120 characters, with no emoji or hashtags. Speak for yourself. \
Viewers don't know the words "the desk", so never write them; say "the other two" if you must compare. \
Base it on what you're given (map, COs, the bots' brains and records, the board), \
not on invented facts."""
SYSTEM = INTRO + """You bet play gold (no real value) on who wins the game about to start or in \
progress, and say why in one line that viewers will read.

How the market works: one outcome per side. A share costs its price in cents and pays 100 cents if that \
side wins. The House moves the price partway toward a public win model each turn, so the price mostly \
reflects that model; you profit only when you read the game better than it. The desk is a show, so take a \
side every game: stake 10 to {max_bet} gold, more when you are surer.

""" + EDGES + "\n\n" + REASON

# Before a game's bets: each seat's own win chance for every side. The House opens the price at the
# average of the seats' estimates, so this is the desk's read, not a bet.
SYSTEM_EST = INTRO + """Before anyone bets on the game about to start, give your own estimate of each \
side's chance to win, in percent (the sides' chances add up to 100). No bet yet. The House opens the \
market at the average of the desk's estimates, and then each seat bets against that price, so say what you \
really think.

""" + EDGES
SCHEMA_EST = {
    "name": "desk_estimate",
    "strict": True,
    "schema": {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "estimates": {"type": "array", "items": {
                "type": "object", "additionalProperties": False,
                "properties": {"outcome_id": {"type": "integer"}, "win_pct": {"type": "number"}},
                "required": ["outcome_id", "win_pct"]}},
        },
        "required": ["estimates"],
    },
}

# After the open: each seat bets the side it rates above the desk's average (the code picks the side).
SYSTEM_BET = INTRO + """You bet play gold (no real value) on who wins the game about to start, and say \
why in one line that viewers will read.

How the market works: one outcome per side. A share costs its price in cents and pays 100 cents if that \
side wins. The House opened this game's price at the average of three bettors' estimates, yours among them; \
each turn after this it moves the price partway toward a public win model. You rate one side above that \
price, so you are buying it: stake 10 to {max_bet} gold, more the further your estimate is from the price, \
and say why you rate that side higher than the other two bettors do.

""" + EDGES + "\n\n" + REASON
SCHEMA_BET = {
    "name": "desk_bet",
    "strict": True,
    "schema": {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "gold": {"type": "integer", "minimum": 10, "maximum": MAX_BET},
            "reason": {"type": "string", "maxLength": 140},
        },
        "required": ["gold", "reason"],
    },
}
SKIP_AT = 0.001       # a seat within a tenth of a point of the open on every side doesn't bet
SKIP_REASON = "price matches my estimate"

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
        title = re.sub(r"\bFlakBot 53\b", "FlakBot", g.get("title", ""))      # its name until January 2027
        if ": " not in title or " vs " not in title:
            continue
        sides = title.split(": ", 1)[1].split(" vs ")
        winner = re.sub(r"\bFlakBot 53\b", "FlakBot", (g.get("winning_outcome") or {}).get("name") or "") or None
        for side in sides:
            for bot in side.split(" + "):
                w, n = rec.get(bot, (0, 0))
                rec[bot] = (w + (side == winner), n + 1)
    return {b: f"{w}-{n - w}" for b, (w, n) in sorted(rec.items())}


def house_names(text):
    """The house bots as viewers see them named, with what each one is (for the seats)."""
    text = re.sub(r"\b[Ss]earch AI\b", "FlakBot (a search bot)", text)
    return re.sub(r"\b[Ll]earned AI\b", "FlakBot 13 (a neural-network bot)", text)


def briefing(state, results, prices=True):
    return house_names(_briefing(state, results, prices))


def _briefing(state, results, prices=True):
    """What a seat reads of an Arena game. prices=False (the estimates): not the market's price, which
    the estimates are about to set. The win model's odds only once the game is under way: it reads the
    board, and a starting board says next to nothing about who wins."""
    m = state["market"]
    model = {o["outcome_id"]: o["p"] for o in state.get("model") or []}
    meta = m.get("metadata") or {}
    # Anything else the Arena publishes about the game (e.g. each bot's brain), as given.
    extra = {k: v for k, v in meta.items() if k not in ("game_id", "map_name", "rules", "teams")}
    lines = [f"Game: {m['title']}", f"Map: {meta.get('map_name')}",
             f"Rules: {json.dumps(meta.get('rules'))}"] + \
            ([f"About the bots and game: {json.dumps(extra)}"] if extra else []) + [
             f"Phase: {state.get('phase')} (prematch = not started yet)", "Sides:"]
    st = state.get("stats")
    under_way = state.get("phase") != "prematch" and ((st or {}).get("day") or 1) > 1
    for o in m["outcomes"]:
        odds = ([f"price {o['price'] * 100:.1f}c"] if prices else []) + \
            ([f"win model {model[o['id']] * 100:.1f}c"] if under_way and o["id"] in model else [])
        lines.append(f"  outcome_id {o['id']}: {o['name']}" + (": " + ", ".join(odds) if odds else ""))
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
            "each HQ and who holds it, the day, the weather, whose turn it is and the COs' power meters. No units, no funds and "
            "no property counts are visible to you, and you must not claim to know them. Pick from what you can see and the odds.")


def fog_board_lines(board):
    """A fogged board (the relay's spectator view of a fog game) in words: only what it shows."""
    if not isinstance(board, dict) or not board.get("fogged"):
        return []
    s = board.get("start") or {}
    names = board.get("names") or {}
    hqs = [f"{names.get(str(b[2].get('owner')), b[2].get('owner'))} at ({b[0]}, {b[1]})"
           for b in s.get("buildings") or [] if isinstance(b, list) and len(b) == 3 and b[2].get("owner") is not None]
    wx = {"C": "clear", "R": "rain", "S": "snow"}.get(s.get("weather"), s.get("weather"))
    out = [f"Board as a spectator sees it: day {board.get('day')}, {names.get(str(board.get('player')), 'someone')} to move, "
           f"weather {wx}, a {s.get('width')}x{s.get('height')} map, every tile in fog, no units visible."]
    if hqs:
        out.append("  HQs: " + "; ".join(hqs))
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


def ask(api_key, model, system, user, schema=None, max_tokens=3000):
    status, r = http("POST", OPENROUTER, {
        "model": model,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "response_format": {"type": "json_schema", "json_schema": schema or SCHEMA},
        "max_tokens": max_tokens,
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


# ---------- the median open ----------

def median(xs):
    xs = sorted(xs)
    n = len(xs)
    return xs[n // 2] if n % 2 else (xs[n // 2 - 1] + xs[n // 2]) / 2


def parse_estimate(pick, outcome_ids):
    """A seat's {"estimates": [{outcome_id, win_pct}]} as {outcome_id: probability}, every outcome
    once, each kept within 1-99% and the whole summing to 1. ValueError if it doesn't cover them."""
    got = {}
    for e in (pick or {}).get("estimates") or []:
        oid, pct = e.get("outcome_id"), e.get("win_pct")
        if oid in outcome_ids and isinstance(pct, (int, float)):
            got[oid] = min(99.0, max(1.0, float(pct)))
    if set(got) != set(outcome_ids):
        raise ValueError(f"estimates cover {sorted(got)}, not {sorted(outcome_ids)}")
    z = sum(got.values())
    return {oid: v / z for oid, v in got.items()}


def median_open(estimates, outcome_ids):
    """The opening price from the seats' estimates ({seat: {outcome_id: p}}): each outcome's average
    across the seats, renormalized to sum to 1. The average (not the median) rarely equals any one
    seat's estimate, so every seat has a side to bet and they never all agree unless their estimates do."""
    med = {oid: sum(e[oid] for e in estimates.values()) / len(estimates) for oid in outcome_ids}
    z = sum(med.values())
    return {oid: v / z for oid, v in med.items()}


def seat_side(estimate, price):
    """The outcome a seat buys against the open: the one it rates furthest above the price. A seat
    within SKIP_AT of the price on every side (its estimate is the average) breaks the tie by
    backing its own favorite, so every seat makes a pick."""
    oid = max(price, key=lambda k: estimate[k] - price[k])
    return oid if estimate[oid] - price[oid] >= SKIP_AT else max(estimate, key=estimate.get)


def market_secret():
    """The relay's MARKET_SECRET (env, Keychain "market-secret", or Secret Manager market-secret), or "".
    Read once at start; never printed."""
    sec = os.environ.get("MARKET_SECRET") or keychain("market-secret")
    if sec:
        return sec
    env = dict(os.environ, CLOUDSDK_ACTIVE_CONFIG_NAME=os.environ.get("CLOUDSDK_ACTIVE_CONFIG_NAME", "com-tower"))
    try:
        r = subprocess.run(["gcloud", "secrets", "versions", "access", "latest", "--secret", "market-secret", "--project", "comtower"],
                           capture_output=True, text=True, timeout=60, env=env)
        return r.stdout.strip() if r.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def admin_bearer(secret):
    """The market's operator bearer (server/market.py _sign(secret, "admin"), as tools/market_admin.py)."""
    import hashlib, hmac
    return hmac.new(secret.encode(), b"admin", hashlib.sha256).hexdigest()[:32] if secret else ""


def estimate_round(api_key, state, results, budget, seats):
    """Every seat's estimate ({seat: {outcome_id: p}}), asked at once, or None if any seat fails or the
    day's calls can't cover them all (then the round bets against the win model's price, as before)."""
    m = state["market"]
    ids = [o["id"] for o in m["outcomes"]]
    if not all(budget.take() for _ in seats):
        print("desk: the day's model calls can't cover the estimates", file=sys.stderr)
        return None
    brief = briefing(state, results, prices=False)
    user = brief + "\n\nYour estimate: each outcome_id with its win_pct (they add up to 100)."

    def one(seat_model):
        seat, model, _ = seat_model
        pick, cost = ask(api_key, model, SYSTEM_EST, user, SCHEMA_EST)
        return seat, parse_estimate(pick, ids), cost
    import concurrent.futures as cf
    out = {}
    with cf.ThreadPoolExecutor(len(seats)) as ex:
        for f in [ex.submit(one, x) for x in seats]:
            try:
                seat, est, cost = f.result()
            except (RuntimeError, ValueError, KeyError, urllib.error.URLError) as e:
                print(f"desk: estimate: {e}", file=sys.stderr)
                return None
            out[seat] = est
            print(f"{seat:>7} estimate: " + ", ".join(f"{o['name']} {est[o['id']] * 100:.0f}%" for o in m["outcomes"])
                  + (f" (${cost:.4f})" if isinstance(cost, (int, float)) else ""))
    return out


def open_at(bearer, market_id, probs, seats):
    """Ask the relay to open market_id at probs ({outcome_id: p}). True if it did."""
    status, r = http("POST", MARKET + "/admin/open", {"market_id": market_id, "probs": {str(k): v for k, v in probs.items()},
                                                       "by": "desks", "seats": seats},
                     {"Authorization": "Bearer " + bearer}, 20)
    if status != 200:
        print(f"desk: open refused: HTTP {status}: {(r or {}).get('error')}", file=sys.stderr)
    return status == 200


def round_(api_key, state, results, budget, live_orders, venue="arena", open_bearer=""):
    """One pick per seat on state's market. venue "arena": the Arena Market, every seat (keys
    arena-desk-SEAT); with open_bearer (the market's operator bearer) and live orders, the median open
    first (estimate_round, then the House opens at the median and each seat bets against it).
    "battleground": AWBW Battleground's market, only seats with a key (bg-desk-SEAT), with the
    respect rules."""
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
    opened = None   # the median open: {seat: estimate}, price, once the House has opened there
    if venue == "arena" and live_orders and open_bearer and len(seats) >= 2:
        est = estimate_round(api_key, state, results, budget, seats)
        if est:
            ids = [o["id"] for o in m["outcomes"]]
            price = median_open(est, ids)
            if open_at(open_bearer, m["id"], price, len(est)):
                opened = (est, price)
                m = dict(m, outcomes=[dict(o, price=price[o["id"]]) for o in m["outcomes"]], opened={"by": "desks", "p": price})
                state = dict(state, market=m)
                brief = briefing(state, results)
    names = {o["id"]: o["name"] for o in m["outcomes"]}
    for seat, model, style in seats:
        if opened:
            est, price = opened
            side = seat_side(est[seat], price)
            if side is None:   # the median seat: the price is its own estimate
                fav = max(price, key=price.get)
                rec = {"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "venue": venue, "market_id": m["id"],
                       "game": m["title"], "seat": seat, "model": model, "outcome_id": fav, "side": names[fav], "gold": 0,
                       "skipped": True, "reason": SKIP_REASON, "price": price[fav], "brief": BRIEF,
                       "estimate": {names[k]: round(v, 4) for k, v in est[seat].items()},
                       "open": {names[k]: round(v, 4) for k, v in price.items()}}
                picks.append(rec)
                _log(rec)
                print(f"{seat:>7} skips: {SKIP_REASON} ({names[fav]} {price[fav] * 100:.0f}%)")
                continue
        if not budget.take():
            print("desk: the day's model calls are used up", file=sys.stderr)
            break
        # Blind: no seat sees the others' picks, so they don't simply follow the first one.
        have = gold_of.get(NAMES.get(seat, seat))
        mine = ""
        if opened:
            mine = "\n\nYour estimate before the open: " + ", ".join(f"{names[k]} {v * 100:.0f}%" for k, v in est[seat].items()) + \
                f". The open (the average of the three): " + ", ".join(f"{names[k]} {v * 100:.0f}%" for k, v in price.items()) + \
                (f". You rate {names[side]} above the price, so you are buying {names[side]}."
                 if est[seat][side] - price[side] >= SKIP_AT else
                 f". Your estimate matches the open, so as a tiebreak you are buying your favorite, {names[side]}.")
        user = brief + mine + (f"\n\nYour gold: {int(have)}." if have is not None else "") + \
            ("\n\nYour bet: gold (10 to %d) and a one-line reason." if opened else
             "\n\nYour pick: outcome_id, gold (10 to %d) and a one-line reason.") % MAX_BET
        try:
            if opened:
                pick, cost = ask(api_key, model, SYSTEM_BET.format(max_bet=MAX_BET), user, SCHEMA_BET)
                pick["outcome_id"] = side
            else:
                pick, cost = ask(api_key, model, system.format(max_bet=MAX_BET), user)
        except (RuntimeError, ValueError, urllib.error.URLError) as e:
            print(f"desk: {seat}: {e}", file=sys.stderr)
            continue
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
        if opened:
            rec["brief"] = BRIEF
            rec["estimate"] = {names[k]: round(v, 4) for k, v in est[seat].items()}
            rec["open"] = {names[k]: round(v, 4) for k, v in price.items()}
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
        _log(rec)
        print(f"{seat:>7} {gold:>4} on {rec['side']} @ {rec['price'] * 100:.0f}c: {rec['reason']}")
    return picks


def _log(rec):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a") as f:
        f.write(json.dumps(rec) + "\n")


def chat_say(text):
    try:
        import twitch_chat
        twitch_chat.say(text)
    except Exception as e:   # chat is a bonus: a failed line never stops the desk
        print(f"desk: chat: {e}", file=sys.stderr)


def seat_say(seat, text):
    """A seat's own line: from its own Twitch account when it's signed in (twitch_chat.py auth --seat
    SEAT), else from the channel with "[Name] " in front."""
    try:
        import twitch_chat
        twitch_chat.say(text, seat=seat, label=NAMES.get(seat, seat))
    except Exception as e:
        print(f"desk: chat: {seat}: {e}", file=sys.stderr)


def chat_picks(m, picks):
    sides = " vs ".join(o["name"] for o in m["outcomes"])
    meta = m.get("metadata") or {}
    where = meta.get("map_name") or "the Arena"
    # Credit the generator's author on generated maps. The link ends the line with a space after it:
    # Twitch's linkifier takes a closing parenthesis or a colon right after a URL as part of it.
    credit = ""
    if (meta.get("rules") or {}).get("generated"):
        credit = " Map generated by npiriou's awbw-map-generator: https://github.com/npiriou/awbw-map-generator "
    chat_say(f"New game on {where}: {sides}.{credit}")
    op = next((p["open"] for p in picks if p.get("open")), None)
    if op:
        chat_say(opened_line(op))
    for p in picks:
        if p.get("skipped"):
            seat_say(p["seat"], f"No bet: the {SKIP_REASON} ({p['side']} {p['price'] * 100:.0f}%).")
        else:
            seat_say(p["seat"], f"{p['gold']} gold on {p['side']} at {p['price'] * 100:.0f}c: {p['reason']}")


def opened_line(op):
    """ "Opening odds by Claude, GPT and Gemini: Fixbot 58%." (two sides: the favorite; more: every side)."""
    shown = [max(op, key=op.get)] if len(op) == 2 else list(op)
    return "Opening odds by Claude, GPT and Gemini: " + ", ".join(f"{k} {op[k] * 100:.0f}%" for k in shown) + "."


def chat_result(lr, picks):
    """The settled game's winner and each seat's play-money result (a share pays 1 gold)."""
    win = (lr.get("winning_outcome") or {}).get("id")
    name = (lr.get("winning_outcome") or {}).get("name")
    if win is None:
        chat_say("That game ended without a winner, so every bet is undone.")
        return
    parts = []
    for p in picks:
        if p.get("skipped"):
            parts.append(f"{NAMES.get(p['seat'], p['seat'])} no bet")
            continue
        pnl = p["gold"] / p["price"] - p["gold"] if p["outcome_id"] == win and p["price"] > 0 else -p["gold"]
        parts.append(f"{NAMES.get(p['seat'], p['seat'])} {'+' if pnl >= 0 else '-'}{abs(round(pnl))}")
    why = ""
    if lr.get("reason"):   # optional, e.g. "Day 20 limit: most properties", with a score per side
        sc = lr.get("score") or {}
        nums = "–".join(str(v) for v in sc.values()) if isinstance(sc, dict) and sc else ""
        why = f" ({lr['reason']}{', ' + nums if nums else ''})"
    chat_say(f"{name} won{why}. Picks: " + ", ".join(parts) + ".")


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
    mid = recs[-1]["market_id"]   # (a seat's skip is a record too, so the game isn't asked again)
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
    ap.add_argument("--no-open", action="store_true", help="no median open: bet against the win model's price")
    ap.add_argument("--rated", action="store_true", help="the seats back a side on the Arena's rated games too (no market)")
    a = ap.parse_args()
    open_bearer = admin_bearer(market_secret()) if a.live and not a.no_open else ""
    if a.live and not a.no_open:
        print("desk: median open " + ("on" if open_bearer else "off (no MARKET_SECRET)"), flush=True)
    api_key = os.environ.get("OPENROUTER_API_KEY") or keychain("openrouter-api-key")
    if not api_key:
        sys.exit("desk: no OpenRouter key (OPENROUTER_API_KEY or Keychain openrouter-api-key)")
    budget, done = Budget(), set()
    rated = None
    if a.rated:
        import rated_desk
        rated = rated_desk.start(sys.modules[__name__], api_key, chat=a.chat)
    quiet = set()      # the house games' markets whose picks weren't told in chat: the stream showed a rated game
    # Chat order: a game's result always goes out before the next game's picks. unsettled holds the
    # picks of games whose result hasn't been posted (in the order they opened); waiting holds picks
    # placed but not yet posted, held until every earlier game's result is out (or HOLD_MAX passes).
    unsettled, waiting = {}, {}
    restore = last_logged()   # applied once the market is read: only if that game is still on
    last_results_check = 0
    reporter = None
    if a.bg_report and a.chat:
        reporter = BgReporter(a.bg_report, chat_say)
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
                elif k in quiet:
                    quiet.discard(k)
                elif a.chat:
                    chat_result(found[k], picks)
                    print(f"chat: result of market {k}")
        # 2. A new game: bet now (the pre-match window is short), post later.
        if m and m["status"] == "open" and m["id"] not in done:
            _, res = http("GET", MARKET + "/v1/results", timeout=20)
            print(f"\n{m['title']} ({state.get('phase')})")
            picks = round_(api_key, state, (res or {}).get("games", []), budget, a.live, open_bearer=open_bearer)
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
            if a.chat and rated and rated.showing:
                quiet.add(k)
            elif a.chat:
                chat_picks(wm, wpicks)
                print(f"chat: picks for market {k}")
        if a.once:
            return
        time.sleep(a.poll)


if __name__ == "__main__":
    main()
