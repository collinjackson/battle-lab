#!/usr/bin/env python3
"""The AI desk on the stream's tournament mode: one pick per tournament game, with a one-sentence reason from
the board, in the stream's Twitch chat and beside the board; one line when the game ends (was the pick right).

Reads only the relay's /tournament-stream.json (server/tournament_stream.py), which is {"on": false} unless
stream-config.json names a tournament. A game gets its pick once the relay has its board (the stream is
watching it). Players are named by their AWBW usernames only. Picks are kept in DESK_TOURNEY_STATE (default
var/tourney-picks.json) so a restart never picks or reports twice. No market, no gold.

Runs beside desk/model_desk.py (it uses its helpers: the OpenRouter key, the seats' Arena keys, the chat):

  python3 desk/tourney_desk.py --chat      watch, post in chat
  python3 desk/tourney_desk.py --once      one look, print what it would do (no chat)

  DESK_TOURNEY_SEAT   the seat that picks (default: the first of model_desk.SEATS with an arena-desk-<seat> key)
"""
import argparse
import datetime as dt
import json
import os
import pathlib
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import model_desk as md  # noqa: E402

STATE = pathlib.Path(os.environ.get("DESK_TOURNEY_STATE", pathlib.Path(__file__).resolve().parent.parent / "var" / "tourney-picks.json"))
POLL = 15

SYSTEM = """You sit on Battle Lab's AI desk. The stream is showing a live game from a private AWBW tournament \
between friends: two real people playing Advance Wars By Web. Pick who you think wins and give one sentence \
of reason that viewers, and the players, will read.

Ground the reason in the board you're given: funds, army value, unit count, properties, CO powers (ready or \
not), the day, and the board model's chance if it helps. Name players only by the usernames given.

Respect comes first: say what you see on the board and why it favours your pick, like a commentator who \
admires both players. No sarcasm, no jabs, nothing about a player's skill. Never call a move bad, wasted, a \
mistake, an error, a blunder or a misplay, and no "should have" or "would have".

One sentence, plain words, under 140 characters, no emoji or hashtags, no invented facts."""


def schema(names):
    return {"name": "tourney_pick", "strict": True, "schema": {
        "type": "object", "additionalProperties": False,
        "properties": {"winner": {"type": "string", "enum": names}, "reason": {"type": "string", "maxLength": 160}},
        "required": ["winner", "reason"]}}


def briefing(name, g):
    """A tournament game as the seat sees it: only the board figures, COs, map and the model's odds."""
    lines = [f"Tournament: {name}", f"Map: {g.get('map') or 'unknown'} (tier {g.get('tier') or '?'})", f"Day {g.get('day') or '?'}", "Players:"]
    board = {k.lower(): v for k, v in (g.get("board") or {}).items()}
    odds = {k.lower(): v for k, v in (g.get("odds") or {}).items()}
    for p in g.get("players") or []:
        b = board.get(p["name"].lower()) or {}
        co = p.get("co") or b.get("co") or "unknown CO"
        line = f"  {p['name']} (CO {co})"
        if b:
            line += (f": funds {b.get('funds')}, army value {b.get('army')}, units {b.get('units')}, properties {b.get('props')}"
                     + (f", {b['power']}" if b.get("power") else "") + (", eliminated" if b.get("eliminated") else ""))
        if p["name"].lower() in odds:
            line += f"; board model's chance {round(100 * odds[p['name'].lower()])}%"
        lines.append(line)
    return "\n".join(lines)


def ask(api_key, model, user, names):
    status, r = md.http("POST", md.OPENROUTER, {
        "model": model,
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
        "response_format": {"type": "json_schema", "json_schema": schema(names)},
        "max_tokens": 3000, "reasoning": {"effort": "low"},
        "provider": {"data_collection": "deny", "require_parameters": True}, "usage": {"include": True},
    }, {"Authorization": "Bearer " + api_key, "X-Title": "Battle Lab desk"}, timeout=90)
    if status != 200 or not r or not r.get("choices"):
        raise RuntimeError(f"{model}: HTTP {status}: {json.dumps(r)[:300]}")
    return json.loads(r["choices"][0]["message"].get("content") or "{}")


def seat_and_key():
    want = os.environ.get("DESK_TOURNEY_SEAT", "").strip()
    for seat, model, _ in md.SEATS:
        if want and seat != want:
            continue
        key = md.keychain(f"arena-desk-{seat}")
        if key or want:
            return seat, model, key
    seat, model, _ = md.SEATS[0]
    return seat, model, ""


def load():
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {}


def save(st):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(st, indent=1))


def tick(doc, st, pick_fn, say, post_pick):
    """One look at the tournament doc: picks for new games with a board, results for games that ended. Returns
    what it said. pick_fn(game) -> (winner, reason) or None; say(line); post_pick(game, winner, reason)."""
    said = []
    if not (doc or {}).get("on") or doc.get("fog"):
        return said
    name = doc.get("name") or "the tournament"
    for g in doc.get("games") or []:
        gid = str(g["awbw"])
        names = [p["name"] for p in g.get("players") or []]
        rec = st.get(gid)
        if rec is None and not g.get("over") and g.get("board"):
            got = pick_fn(g)
            if not got:
                continue
            winner, reason = got
            st[gid] = rec = {"winner": winner, "reason": reason, "at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
            post_pick(g, winner, reason)
            vs = " vs ".join(f"{p['name']} ({p['co']})" if p.get("co") else p["name"] for p in g["players"])
            line = f"{name}: {vs}, day {g.get('day') or '?'}. Pick: {winner}. {reason}"
            say(line); said.append(line)
        elif rec and not rec.get("ended") and g.get("over") and g.get("winner"):
            rec["ended"] = True
            right = g["winner"].lower() == rec["winner"].lower()
            line = (f"{g['winner']} wins {' vs '.join(names)}" + (f" on day {g['day']}" if g.get("day") else "") +
                    f". The desk picked {rec['winner']}: {'right' if right else 'wrong'}.")
            say(line); said.append(line)
    return said


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chat", action="store_true", help="post in the stream's Twitch chat")
    ap.add_argument("--once", action="store_true", help="one look, then exit")
    a = ap.parse_args()
    api_key = os.environ.get("OPENROUTER_API_KEY") or md.keychain("openrouter-api-key")
    if not api_key:
        sys.exit("tourney desk: no OpenRouter key")
    seat, model, key = seat_and_key()
    label = md.NAMES.get(seat, seat)
    budget = md.Budget()
    print(f"tourney desk: seat {seat} ({model}){'' if key else ', no Arena key: picks not shown beside the board'}")

    tries = {}

    def pick_fn(g):
        names = [p["name"] for p in g.get("players") or []]
        tries[g["awbw"]] = tries.get(g["awbw"], 0) + 1
        if len(names) != 2 or tries[g["awbw"]] > 3 or not budget.take():   # at most 3 model calls a game
            return None
        try:
            p = ask(api_key, model, briefing(DOC.get("name"), g) + "\n\nYour pick: the winner and one sentence why.", names)
        except (RuntimeError, ValueError, OSError) as e:
            print(f"tourney desk: {e}", file=sys.stderr)
            return None
        reason = md.respectful(" ".join(str(p.get("reason") or "").split()))[:160]
        if p.get("winner") not in names or not reason:
            return None
        return p["winner"], reason

    def post_pick(g, winner, reason):
        odds = {k.lower(): v for k, v in (g.get("odds") or {}).items()}
        if key and not a.once:
            md.http("POST", md.RELAY + "/stream-picks", {"game": str(g["awbw"]), "side": winner,
                                                         "price": float(odds.get(winner.lower(), 0.5)), "reason": reason},
                    {"Authorization": "Bearer " + key}, 20)

    def say(line):
        line = f"[{label}] {line}"
        print(line)
        if a.chat:
            md.chat_say(line)

    st = load()
    while True:
        global DOC
        status, DOC = md.http("GET", md.RELAY + "/tournament-stream.json", timeout=20)
        if status == 200 and isinstance(DOC, dict):
            if tick(DOC, st, pick_fn, say, post_pick) and not a.once:
                save(st)
        if a.once:
            return
        time.sleep(POLL)


DOC = {}

if __name__ == "__main__":
    main()
