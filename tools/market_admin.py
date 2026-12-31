#!/usr/bin/env python3
"""Make (or find) an operator bot account on the Arena Market and get a fresh API key for it.

    MARKET_SECRET=... tools/market_admin.py bot NAME [--label LABEL] [--relay URL]
    MARKET_SECRET=... tools/market_admin.py label NAME LABEL [--relay URL]   (a bot's label; its key stays)
    MARKET_SECRET=... tools/market_admin.py hide USER_ID [--show] [--relay URL]   (off the leaderboards; still bets)
    MARKET_SECRET=... tools/market_admin.py gold GOLD USER_ID... [--relay URL]   (set bot accounts' gold)

The admin bearer is an HMAC of MARKET_SECRET (server/market.py, POST /market/admin/bots), read from
the environment only and never printed. Prints the route's answer (the new arena_ key, shown once;
the bot's old key stops working). Standard library only.
"""
import argparse, hashlib, hmac, json, os, sys, urllib.error, urllib.request


def admin_bearer(secret):
    return hmac.new(secret.encode(), b"admin", hashlib.sha256).hexdigest()[:32]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("bot", help="make or find a bot account; prints a fresh key")
    b.add_argument("name", help="the account's username, as shown (1-25 characters)")
    b.add_argument("--label", help="what it is, e.g. the model's name (up to 40 characters)")
    n = sub.add_parser("label", help="change a bot account's label; its key stays")
    n.add_argument("name")
    n.add_argument("label")
    h = sub.add_parser("hide", help="keep an account off the leaderboards and results (--show undoes it)")
    h.add_argument("user_id", type=int)
    h.add_argument("--show", action="store_true")
    g = sub.add_parser("gold", help="set bot accounts' gold (e.g. to restart the desk's standings)")
    g.add_argument("gold", type=float)
    g.add_argument("user_ids", type=int, nargs="+")
    for p in (b, n, h, g):
        p.add_argument("--relay", default=os.environ.get("RELAY", "http://localhost:8796"), help="the relay's origin (env RELAY)")
    a = ap.parse_args()
    secret = os.environ.get("MARKET_SECRET")
    if not secret:
        sys.exit("MARKET_SECRET isn't set in the environment.")
    if a.cmd == "gold":
        path, body = "/market/admin/gold", json.dumps({"user_ids": a.user_ids, "gold": a.gold}).encode()
    elif a.cmd == "label":
        path, body = "/market/admin/bots", json.dumps({"name": a.name, "label": a.label, "relabel": True}).encode()
    elif a.cmd == "hide":
        path, body = "/market/admin/hide", json.dumps({"user_id": a.user_id, "hidden": not a.show}).encode()
    else:
        path, body = "/market/admin/bots", json.dumps({"name": a.name, **({"label": a.label} if a.label else {})}).encode()
    req = urllib.request.Request(a.relay.rstrip("/") + path, data=body, method="POST",
                                 headers={"Authorization": "Bearer " + admin_bearer(secret), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            print(json.dumps(json.load(r), indent=2))
    except urllib.error.HTTPError as e:
        sys.exit(f"{e.code}: {e.read().decode(errors='replace')[:300]}")


if __name__ == "__main__":
    main()
