#!/usr/bin/env python3
"""An MCP server for the Arena Market: lets an AI agent (Claude Code, Claude Desktop, any MCP
client) read the Arena's market and bet play gold with your key.

Standard library only; speaks MCP over stdio (newline-delimited JSON-RPC).

  ARENA_MARKET_URL   the market's base URL (default: the live relay's /market)
  ARENA_MARKET_KEY   your key (arena_...); else the macOS Keychain item "arena-market-key"
  ARENA_MAX_BET      the most gold one order may spend (default 200); sells aren't capped

Without a key the read-only tools still work.

  claude mcp add arena -- python3 /path/to/battle-lab/mcp/arena_mcp.py
"""
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
import uuid

BASE = os.environ.get("ARENA_MARKET_URL", "https://battle-lab-yhdhzp5hlq-uc.a.run.app/market").rstrip("/")
MAX_BET = float(os.environ.get("ARENA_MAX_BET", "200"))
PROTOCOL = "2025-06-18"
_key = None


def key():
    global _key
    if _key is None:
        _key = os.environ.get("ARENA_MARKET_KEY", "")
        if not _key and sys.platform == "darwin":
            try:
                _key = subprocess.run(["security", "find-generic-password", "-s", "arena-market-key", "-w"],
                                      capture_output=True, text=True, timeout=10).stdout.strip()
            except (OSError, subprocess.TimeoutExpired):
                _key = ""
    return _key


class ApiError(Exception):
    pass


def call(method, path, body=None, auth=False):
    headers = {"Accept": "application/json", "User-Agent": "arena-mcp/0.1"}
    if auth:
        if not key():
            raise ApiError("No key. Sign in on the Arena page, open Bet → API → Make a key, then set "
                           "ARENA_MARKET_KEY or the Keychain item arena-market-key.")
        headers["Authorization"] = "Bearer " + key()
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        text = e.read().decode(errors="replace")[:500]
        raise ApiError(f"{method} {path}: HTTP {e.code}: {text}")
    except urllib.error.URLError as e:
        raise ApiError(f"{method} {path}: {e.reason}")


def cents(p):
    return None if p is None else round(p * 100, 1)


# ---------- tools ----------

def market_state(_):
    s = call("GET", "/v1/state")
    m = s.get("market")
    out = {"phase": s.get("phase"), "starts_at": s.get("starts_at"), "game": s.get("game")}
    if m:
        model = {o.get("outcome_id"): o.get("p") for o in (s.get("model") or []) if isinstance(o, dict)}
        out["market"] = {
            "market_id": m["id"], "title": m["title"], "status": m["status"],
            "map": (m.get("metadata") or {}).get("map_name"), "rules": (m.get("metadata") or {}).get("rules"),
            "outcomes": [{"outcome_id": o["id"], "name": o["name"], "price_cents": cents(o.get("price")),
                          "win_model_cents": cents(model.get(o["id"]))} for o in m.get("outcomes", [])],
        }
    else:
        out["market"] = None
    st = s.get("stats")
    if st:
        out["board"] = {k: st.get(k) for k in ("day", "maxDays", "fog")}
        out["board"]["players"] = [{k: p.get(k) for k in ("username", "team", "co", "funds", "unitCount",
                                                          "properties", "eliminated")} for p in st.get("players", [])]
    out["recent_trades"] = [{k: t.get(k) for k in ("username", "outcome_name", "shares", "cost", "created_at")}
                            for t in (s.get("trades") or [])[:10]]
    lr = s.get("last_result")
    if lr:
        out["last_result"] = {"title": lr.get("title"), "winner": (lr.get("winning_outcome") or {}).get("name")}
    return out


def market_book(_):
    return call("GET", "/v1/book")


def my_account(_):
    return call("GET", "/v1/me", auth=True)


def my_orders(a):
    return call("GET", f"/v1/orders?limit={int(a.get('limit', 20))}", auth=True)


def leaderboard(a):
    return call("GET", "/v1/leaderboard/profit" if a.get("kind") == "profit" else "/v1/leaderboard")


def recent_results(a):
    games = call("GET", "/v1/results").get("games", [])
    return games[: int(a.get("count", 5))]


def place_order(a):
    side = a.get("side")
    if side not in ("buy", "sell"):
        raise ApiError("side must be buy or sell")
    o = {"side": side, "outcome_id": int(a["outcome_id"]), "id": a.get("client_id") or "mcp-" + uuid.uuid4().hex[:20]}
    if a.get("market_id") is not None:
        o["market_id"] = int(a["market_id"])
    if a.get("dry_run"):
        o["dry_run"] = True
    if a.get("limit_cents") is not None:
        o.update(type="limit", price=int(a["limit_cents"]), shares=float(a["shares"]))
        spend = o["price"] / 100 * o["shares"] if side == "buy" else 0
    elif a.get("all"):
        if side == "buy":
            raise ApiError("All-in buys are off in this server; give an amount (at most %g gold)." % MAX_BET)
        o["all"] = True
        spend = 0
    elif side == "buy":
        o["amount"] = float(a["amount"])
        spend = o["amount"]
    else:
        o["shares"] = float(a["shares"])
        spend = 0
    if spend > MAX_BET:
        raise ApiError(f"That order could spend {spend:g} gold; this server's cap is {MAX_BET:g} (ARENA_MAX_BET).")
    return call("POST", "/v1/orders", o, auth=True)


def cancel_order(a):
    return call("DELETE", f"/v1/orders/{urllib.request.quote(str(a['order_id']))}", auth=True)


S = lambda props, req=(): {"type": "object", "properties": props, "required": list(req), "additionalProperties": False}
TOOLS = {
    "market_state": (market_state, "The Arena game now being played and its market: phase (prematch/live), "
                     "each side's outcome_id, market price and the win model's odds in cents, the board "
                     "(day, players' COs, funds, units, properties), recent trades and the last result.",
                     S({}), True),
    "market_book": (market_book, "The order book per side: the market maker's price, bids and asks in cents.",
                    S({}), True),
    "my_account": (my_account, "Your gold, betting power, this game's escrow, positions, open orders and "
                   "recent results. Needs a key.", S({}), True),
    "my_orders": (my_orders, "Your recent orders. Needs a key.",
                  S({"limit": {"type": "integer", "minimum": 1, "maximum": 100}}), True),
    "leaderboard": (leaderboard, "Gold standings (kind=gold) or profit over 24 h, 7 days and all time (kind=profit).",
                    S({"kind": {"type": "string", "enum": ["gold", "profit"]}}), True),
    "recent_results": (recent_results, "The last few settled games, bettor by bettor.",
                       S({"count": {"type": "integer", "minimum": 1, "maximum": 20}}), True),
    "place_order": (place_order, "Bet play gold. Buy: give amount (gold to spend). Sell: give shares, or all=true. "
                    "Limit order: give limit_cents (1-99) and shares; it rests on the book. A share pays 1 gold "
                    "if its side wins. Pass market_id from market_state so a stale order is rejected, and "
                    "dry_run=true to price an order without placing it. Needs a key.",
                    S({"outcome_id": {"type": "integer"}, "side": {"type": "string", "enum": ["buy", "sell"]},
                       "amount": {"type": "number", "exclusiveMinimum": 0},
                       "shares": {"type": "number", "exclusiveMinimum": 0},
                       "all": {"type": "boolean"}, "limit_cents": {"type": "integer", "minimum": 1, "maximum": 99},
                       "market_id": {"type": "integer"}, "dry_run": {"type": "boolean"},
                       "client_id": {"type": "string", "pattern": "^[A-Za-z0-9_-]{1,64}$"}},
                      ["outcome_id", "side"]), False),
    "cancel_order": (cancel_order, "Cancel what's left of a resting limit order. Needs a key.",
                     S({"order_id": {"type": "string"}}, ["order_id"]), False),
}


# ---------- MCP over stdio ----------

def handle(msg):
    method, mid, params = msg.get("method"), msg.get("id"), msg.get("params") or {}
    if mid is None:
        return None   # a notification
    if method == "initialize":
        return {"protocolVersion": params.get("protocolVersion") or PROTOCOL,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "arena-market", "version": "0.1.0"},
                "instructions": "Play-money betting on Battle Lab's Arena, where bots play Advance Wars-style "
                                "games. Call market_state first; prices and odds are in cents (0-100)."}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": [{"name": n, "description": d, "inputSchema": s,
                           "annotations": {"readOnlyHint": ro, "openWorldHint": True}}
                          for n, (_, d, s, ro) in TOOLS.items()]}
    if method == "tools/call":
        t = TOOLS.get(params.get("name"))
        if not t:
            raise LookupError(f"unknown tool {params.get('name')}")
        try:
            res = t[0](params.get("arguments") or {})
            return {"content": [{"type": "text", "text": json.dumps(res, indent=1)}], "isError": False}
        except (ApiError, KeyError, ValueError, TypeError) as e:
            return {"content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}], "isError": True}
    raise LookupError(f"method not found: {method}")


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            out = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        else:
            try:
                res = handle(msg)
                if res is None:
                    continue
                out = {"jsonrpc": "2.0", "id": msg.get("id"), "result": res}
            except LookupError as e:
                out = {"jsonrpc": "2.0", "id": msg.get("id"), "error": {"code": -32601, "message": str(e)}}
        sys.stdout.write(json.dumps(out) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
