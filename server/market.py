"""The Arena Market: play-money betting on the Arena's featured game (docs/market.md).

One market per Arena game, opened when the relay first sees the game and settled from the
board's `over` (winners and losers by seat). A logarithmic market scoring rule (LMSR) makes the
price; the House, a bot account, trades it to its model's win probabilities at each turn end.
Viewers trade as accounts made by signing in with Twitch; bots trade with an API key.

The routes, request bodies and response fields follow AWBW Battleground's trading API
(https://api.awbwbg.otw.gg/), under /market, so a bot written for it trades here by changing its
base URL and key. Gold is play money: it is never bought, sold, cashed out or moved between
accounts.

Book holds every number and is plain, synchronous Python (tests drive it directly). Market wraps
it for the relay: it follows the Arena boards, saves the book to the store, and serves the routes.
"""
import asyncio, hashlib, hmac, json, math, os, secrets, time, urllib.parse

from aiohttp import ClientSession, ClientTimeout, WSMsgType, web

START_GOLD = 1000.0
FLOOR_GOLD = 100.0        # nobody is left with less than this once their bets settle
LIQUIDITY_B = 2000.0      # LMSR depth, the same as Battleground's markets
HOUSE_ID = 1
PLAYTEST_API_REFUSED = ("API bets are closed on this game: it is a map playtest, not an Arena game. "
                        "Bet from the Arena page, or wait for the next Arena game.")
HOUSE_NAME = "The House"
HOUSE_BANK = 1e12         # the House never runs dry; its profit is what the leaderboards show
TRADES_KEPT = 50
RESULTS_KEPT = 20
RECENT_KEPT = 20
ORDERS_KEPT = 50          # per account
RATE_ORDERS, RATE_WINDOW = 20, 30.0   # 20 orders per 30 s per account, as Battleground
WEEK = 7 * 86400
# The order book (docs/market-orderbook.md), on a Book made with book_on=True.
MIN_SHARES, MAX_SHARES = 1.0, 10000.0   # per limit order
MAX_OPEN = 20                           # open limit orders per account per game
SWEEP_STEPS = 500                       # the most curve-vs-resting-order fills after one change
HOUSE_QUOTE = 500.0                     # shares in each House quote
HOUSE_CAP = 2000.0                      # per game and side: the most the House buys via bids, and sells via asks
HOUSE_HALF_SPREAD = 3                   # cents either side of the House's win chance
TINY = 1e-9
# Agents (docs/market.md "Agents"): device-code sign-in, grants, notes, operator-made bots.
NOTE_MAX = 140                          # characters in an order's note
GRANTS_MAX = 10                         # agent grants per account
AGENT_NAME_MAX = 32
DEVICE_TTL, DEVICE_INTERVAL = 600, 5    # a device sign-in's life and polling interval, seconds
DEVICE_PENDING_MAX = 500                # pending device sign-ins, all told
DEVICE_STARTS, DEVICE_STARTS_WINDOW = 10, 600   # starts per address per 10 minutes
USER_CODE_LETTERS, USER_CODE_DIGITS = "ABCDEFGHJKLMNPQRSTUVWXYZ", "23456789"   # no 0/O, 1/I


def now_iso(t=None):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() if t is None else t))


def _lse(xs):
    m = max(xs)
    return m + math.log(sum(math.exp(x - m) for x in xs))


def lmsr_cost(q, b):
    return b * _lse([x / b for x in q])


def lmsr_prices(q, b):
    m = max(x / b for x in q)
    e = [math.exp(x / b - m) for x in q]
    s = sum(e)
    return [x / s for x in e]


def lmsr_buy_shares(q, b, k, amount):
    """Shares of outcome k that `amount` gold buys: C(q + s e_k) - C(q) = amount."""
    big = _lse([x / b for x in q]) + amount / b
    others = [x / b for i, x in enumerate(q) if i != k]
    if not others:
        return amount
    return b * (big + math.log1p(-math.exp(_lse(others) - big))) - q[k]


def lmsr_sell_proceeds(q, b, k, shares):
    after = list(q); after[k] -= shares
    return lmsr_cost(q, b) - lmsr_cost(after, b)


def lmsr_q_at_price(q, b, k, p):
    """The q_k at which outcome k's price is p (the others held)."""
    others = [x / b for i, x in enumerate(q) if i != k]
    return b * (math.log(p / (1 - p)) + _lse(others))


class OrderError(Exception):
    pass


def plain_text(x, most):
    """A name or note as plain one-line text: control characters to spaces, runs of space folded,
    trimmed. Returns None for nothing, raises ValueError if it isn't a string or is too long."""
    if x is None:
        return None
    if not isinstance(x, str):
        raise ValueError("not text")
    x = " ".join("".join(" " if (ord(ch) < 32 or 0x7f <= ord(ch) < 0xa0 or ch in "\u2028\u2029") else ch for ch in x).split())
    if len(x) > most:
        raise ValueError(f"at most {most} characters")
    return x or None


HOUSE_PULL = 0.4   # each turn the House closes this share of the gap between the price and its win chances


def hash_token(tok):
    return hashlib.sha256(tok.encode()).hexdigest()


class Book:
    """Accounts, markets, positions, orders and results: everything the market counts."""

    def __init__(self, data=None, clock=time.time, book_on=False):
        self.clock = clock
        self.book_on = book_on                          # limit orders and the House's quotes (docs/market-orderbook.md)
        d = data or {}
        self.next_user = d.get("next_user", 2)
        self.next_market = d.get("next_market", 1)
        self.next_outcome = d.get("next_outcome", 1)
        self.next_trade = d.get("next_trade", 1)
        self.next_order = d.get("next_order", 1)
        self.accounts = {int(k): v for k, v in (d.get("accounts") or {}).items()}
        self.twitch = dict(d.get("twitch") or {})       # twitch user id -> account id
        self.keys = dict(d.get("keys") or {})           # sha256(token) -> {"user", "kind": "key" | "grant" | "session", "created_at", ...}
        self.market = d.get("market")                   # the market in play (open or just settled), or None
        self.ledger = {int(k): v for k, v in (d.get("ledger") or {}).items()}   # account -> this market's escrow, shares, costs
        self.trades = d.get("trades") or []             # the market's last trades, newest first
        self.results = d.get("results") or []           # the last games' results, newest first
        self.pnl_log = d.get("pnl_log") or []           # [resolved_at_epoch, user, pnl, staked, won, via_api] for the last week
        self.all_time = {int(k): v for k, v in (d.get("all_time") or {}).items()}   # account -> {games, won, staked, pnl, via_api}
        self.orders = {int(k): v for k, v in (d.get("orders") or {}).items()}       # account -> [order], newest first
        self.last_result = d.get("last_result")
        self.rate = {}                                  # account -> recent order times (not saved)
        if HOUSE_ID not in self.accounts:
            self.accounts[HOUSE_ID] = {"user_id": HOUSE_ID, "username": HOUSE_NAME, "is_bot": True, "balance": HOUSE_BANK,
                                       "created_at": now_iso(self.clock())}

    def to_json(self):
        return {"next_user": self.next_user, "next_market": self.next_market, "next_outcome": self.next_outcome,
                "next_trade": self.next_trade, "next_order": self.next_order, "accounts": self.accounts,
                "twitch": self.twitch, "keys": self.keys, "market": self.market, "ledger": self.ledger,
                "trades": self.trades, "results": self.results, "pnl_log": self.pnl_log, "all_time": self.all_time,
                "orders": self.orders, "last_result": self.last_result}

    # ---------- accounts and keys ----------

    def account_for_twitch(self, twitch_id, login):
        uid = self.twitch.get(str(twitch_id))
        if uid is None:
            uid = self.next_user; self.next_user += 1
            self.accounts[uid] = {"user_id": uid, "username": login, "is_bot": False, "balance": START_GOLD,
                                  "created_at": now_iso(self.clock()), "twitch_id": str(twitch_id)}
            self.twitch[str(twitch_id)] = uid
        else:
            self.accounts[uid]["username"] = login   # a Twitch rename follows
        return uid

    def new_token(self, uid, kind):
        """A session (sign-in on the page) or an API key. A new key replaces the account's old key
        (not its agent grants); sessions add up (one per browser)."""
        prefix = "arena_" if kind == "key" else "sess_"
        if kind == "key":
            for h in [h for h, v in self.keys.items() if v["user"] == uid and v["kind"] == "key"]:
                del self.keys[h]
        tok = prefix + secrets.token_urlsafe(24)
        self.keys[hash_token(tok)] = {"user": uid, "kind": kind, "created_at": now_iso(self.clock()), "last_used_at": None}
        return tok

    def drop_token(self, tok):
        self.keys.pop(hash_token(tok), None)

    def token_record(self, tok):
        """The stored record for a session, key or grant (and marks it used), or None."""
        if not tok:
            return None
        k = self.keys.get(hash_token(tok))
        if not k or k["user"] not in self.accounts:
            return None
        k["last_used_at"] = now_iso(self.clock())
        return k

    def who(self, tok):
        """(account id, kind) for a session, key or grant, or None. A grant works wherever a key does."""
        k = self.token_record(tok)
        return (k["user"], k["kind"]) if k else None

    # ---------- agent grants: keys an account approved for a named agent ----------

    def new_grant(self, uid, name):
        """An API key for an agent, kept beside the account's key and other grants. Returns
        (token, public grant)."""
        if sum(1 for v in self.keys.values() if v["user"] == uid and v["kind"] == "grant") >= GRANTS_MAX:
            raise OrderError(f"at most {GRANTS_MAX} agents per account: revoke one first")
        gid = "g" + secrets.token_hex(4)
        while any(v.get("gid") == gid for v in self.keys.values()):
            gid = "g" + secrets.token_hex(4)
        tok = "arena_" + secrets.token_urlsafe(24)
        rec = {"user": uid, "kind": "grant", "gid": gid, "name": name, "created_at": now_iso(self.clock()), "last_used_at": None}
        self.keys[hash_token(tok)] = rec
        return tok, self._public_grant(rec)

    @staticmethod
    def _public_grant(v):
        return {"id": v["gid"], "name": v["name"], "created_at": v["created_at"], "last_used_at": v.get("last_used_at")}

    def grants(self, uid):
        rows = [self._public_grant(v) for v in self.keys.values() if v["user"] == uid and v["kind"] == "grant"]
        return sorted(rows, key=lambda g: g["created_at"], reverse=True)

    def revoke_grant(self, uid, gid):
        for h, v in list(self.keys.items()):
            if v["user"] == uid and v["kind"] == "grant" and v.get("gid") == gid:
                del self.keys[h]
                return True
        return False

    # ---------- operator-made bot accounts ----------

    def account_for_bot(self, name, label=None):
        """A bot account made by the operator (a model desk's), kept apart from Twitch's logins."""
        k = "bot:" + name.lower()
        uid = self.twitch.get(k)
        if uid is None:
            uid = self.next_user; self.next_user += 1
            self.accounts[uid] = {"user_id": uid, "username": name, "is_bot": True, "balance": START_GOLD,
                                  "created_at": now_iso(self.clock())}
            self.twitch[k] = uid
        a = self.accounts[uid]
        a["username"], a["is_bot"] = name, True
        if label is not None:
            a["label"] = label
        return uid

    def key_info(self, uid):
        for v in self.keys.values():
            if v["user"] == uid and v["kind"] == "key":
                return {"created_at": v["created_at"], "last_used_at": v.get("last_used_at")}
        return None

    # ---------- markets ----------

    def open_market(self, game, title, outcomes, metadata=None, b=LIQUIDITY_B):
        """outcomes: [(key, name)], key = the team (or seat) it stands for."""
        if self.market and self.market["status"] == "open":
            self.cancel("a new game started")
        mid = self.next_market; self.next_market += 1
        outs = []
        for key, name in outcomes:
            outs.append({"id": self.next_outcome, "market_id": mid, "name": name, "key": str(key), "q": 0.0})
            self.next_outcome += 1
        self.market = {"id": mid, "title": title, "description": f"Who will win {title}?", "category": "arena",
                       "liquidity_b": b, "status": "open", "resolution": None, "created_at": now_iso(self.clock()),
                       "resolved_at": None, "close_at": None, "external_id": str(game), "game": game,
                       "metadata": metadata or {}, "outcomes": outs}
        self.ledger, self.trades = {}, []
        return self.market

    def _out(self, outcome_id):
        m = self.market
        for i, o in enumerate(m["outcomes"]):
            if o["id"] == outcome_id:
                return i, o
        raise OrderError("unknown outcome")

    def prices(self):
        m = self.market
        return lmsr_prices([o["q"] for o in m["outcomes"]], m["liquidity_b"]) if m else []

    def _led(self, uid):
        led = self.ledger.setdefault(uid, {"deposited": 0.0, "available": 0.0, "shares": {}, "cost": {},
                                           "net_cost": 0.0, "staked": 0.0, "via_api": False})
        if self.book_on:
            led.setdefault("locked", 0.0); led.setdefault("reserved", {})   # set aside by open bids and asks
        return led

    def betting_power(self, uid):
        a = self.accounts[uid]
        led = self.ledger.get(uid)
        return a["balance"] + (led["available"] if led and self.market and self.market["status"] == "open" else 0.0)

    def _check_rate(self, uid):
        t = self.clock()
        r = [x for x in self.rate.get(uid, []) if t - x < RATE_WINDOW]
        if len(r) >= RATE_ORDERS:
            raise OrderError("rate limit: 20 orders per 30 s")
        r.append(t); self.rate[uid] = r

    def trade(self, uid, side, outcome_id, amount=None, shares=None, all_=False, source=None, dry_run=False, curve_only=False,
              via_agent=None, note=None):
        """Buy (by amount, or all) or sell (by shares, or all) for an account. Returns the fill as
        Battleground's order result reads it. dry_run prices it and changes nothing. With the book
        on, it walks the book and the curve (_trade_routed) unless curve_only. via_agent: the
        grant's agent name when an agent placed it; note: the bettor's one-line reason."""
        m = self.market
        if not m or m["status"] != "open":
            raise OrderError("market closed")
        if self.book_on and not curve_only:
            return self._trade_routed(uid, side, outcome_id, amount, shares, all_, source, dry_run, via_agent, note)
        i, o = self._out(outcome_id)
        q = [x["q"] for x in m["outcomes"]]
        b = m["liquidity_b"]
        a = self.accounts[uid]
        led = self._led(uid) if not dry_run else json.loads(json.dumps(self._led(uid)))
        key = str(outcome_id)
        before = lmsr_prices(q, b)[i]
        if side == "buy":
            power = a["balance"] + led["available"]
            spend = power if all_ else amount
            if not isinstance(spend, (int, float)) or not math.isfinite(spend) or spend <= 0:
                raise OrderError("amount must be a positive number")
            if spend > power + 1e-9:
                raise OrderError("not enough gold")
            spend = min(spend, power)
            if spend < 0.01:
                raise OrderError("not enough gold")
            got = lmsr_buy_shares(q, b, i, spend)
            from_escrow = min(led["available"], spend)
            new_balance = a["balance"] - (spend - from_escrow)
            led["available"] -= from_escrow
            led["deposited"] += spend - from_escrow
            led["shares"][key] = led["shares"].get(key, 0.0) + got
            led["cost"][key] = led["cost"].get(key, 0.0) + spend
            led["net_cost"] += spend; led["staked"] += spend
            sh, cost = got, spend
        elif side == "sell":
            held = led["shares"].get(key, 0.0)
            n = held if all_ else shares
            if not isinstance(n, (int, float)) or not math.isfinite(n) or n <= 0:
                raise OrderError("shares must be a positive number")
            if n > held + 1e-9 or held <= 0:
                raise OrderError("not enough shares")
            n = min(n, held)
            got = lmsr_sell_proceeds(q, b, i, n)
            frac = n / held
            led["cost"][key] = led["cost"].get(key, 0.0) * (1 - frac)
            led["shares"][key] = held - n
            if led["shares"][key] < 1e-9:
                led["shares"].pop(key, None); led["cost"].pop(key, None)
            led["available"] += got
            led["net_cost"] -= got
            new_balance = a["balance"]
            sh, cost = -n, -got
        else:
            raise OrderError("side must be buy or sell")
        if source == "api":
            led["via_api"] = True
        if via_agent:
            led["via_agent"] = via_agent
        q2 = list(q); q2[i] += sh
        after = lmsr_prices(q2, b)
        result = {"trade": {"shares": sh, "cost": cost, "price_at_trade": before},
                  "new_balance": new_balance,
                  "new_market_balance": {"deposited": led["deposited"], "available": led["available"]},
                  "new_position": {"outcome_id": outcome_id, "shares": led["shares"].get(key, 0.0)},
                  "prices": {str(x["id"]): p for x, p in zip(m["outcomes"], after)}}
        if dry_run:
            result["dry_run"] = True
            return result
        a["balance"] = new_balance
        o["q"] = q2[i]
        t = {"id": self.next_trade, "user_id": uid, "username": a["username"], "is_bot": a.get("is_bot", False),
             "source": source, "outcome_id": outcome_id, "outcome_name": o["name"], "shares": sh, "cost": cost,
             "price_at_trade": before, "via_agent": via_agent, "label": a.get("label"), "note": note,
             "created_at": now_iso(self.clock())}
        self.next_trade += 1
        self.trades.insert(0, t); del self.trades[TRADES_KEPT:]
        self._desk_pick(t)
        return result

    def house_reprice(self, probs):
        """The House trades the market to `probs` (outcome key -> probability). It only buys: each
        outcome's shares rise to b ln p + c, with c the least that leaves none falling."""
        m = self.market
        if not m or m["status"] != "open":
            return []
        b = m["liquidity_b"]
        ps = [max(1e-6, float(probs.get(o["key"], 0.0))) for o in m["outcomes"]]
        s = sum(ps); ps = [p / s for p in ps]
        c = max(o["q"] - b * math.log(p) for o, p in zip(m["outcomes"], ps))
        fills = []
        for o, p in zip(m["outcomes"], ps):
            want = b * math.log(p) + c
            if want - o["q"] > 1e-6:
                i, _ = self._out(o["id"])
                q = [x["q"] for x in m["outcomes"]]
                after = list(q); after[i] = want
                cost = lmsr_cost(after, b) - lmsr_cost(q, b)
                if cost >= 0.01:
                    fills.append(self.trade(HOUSE_ID, "buy", o["id"], amount=cost, curve_only=True))
        if self.book_on:
            self._sweep()
        return fills

    def _settle(self, status, winner_key=None, reason=None, end=None):
        m = self.market
        t = self.clock()
        for o in list(m.get("resting") or []):   # open orders first: their gold and shares come back
            self._cancel_resting(o, "the game ended")
        win = next((o for o in m["outcomes"] if o["key"] == str(winner_key)), None) if status == "resolved" else None
        results = []
        for uid, led in self.ledger.items():
            a = self.accounts[uid]
            if status == "resolved":
                payout = led["shares"].get(str(win["id"]), 0.0) if win else 0.0
                a["balance"] += led["available"] + payout
                pnl = payout - led["net_cost"]
                if led["staked"] > 0 or led["net_cost"] != 0:
                    results.append({"user_id": uid, "username": a["username"], "is_bot": a.get("is_bot", False),
                                    "via_api": led["via_api"], "via_agent": led.get("via_agent"), "label": a.get("label"),
                                    "net_cost": led["net_cost"], "payout": payout, "pnl": pnl})
                    self.pnl_log.append([t, uid, pnl, led["staked"], pnl > 0, led["via_api"]])
                    at = self.all_time.setdefault(uid, {"games": 0, "won": 0, "staked": 0.0, "pnl": 0.0, "via_api": False})
                    at["games"] += 1; at["won"] += pnl > 0; at["staked"] += led["staked"]; at["pnl"] += pnl
                    at["via_api"] = at["via_api"] or led["via_api"]
                    a.setdefault("recent_results", []).insert(0, {
                        "market_id": m["id"], "title": m["title"], "winning_outcome": {"id": win["id"], "name": win["name"]} if win else None,
                        "resolved_at": now_iso(t), "net_cost": led["net_cost"], "payout": payout, "pnl": pnl})
                    del a["recent_results"][RECENT_KEPT:]
            else:   # a draw or a cancelled game: every trade undone
                a["balance"] += led["deposited"]
            if uid != HOUSE_ID and a["balance"] < FLOOR_GOLD:
                a["balance"] = FLOOR_GOLD
        results = [r for r in results if not self.accounts[r["user_id"]].get("hidden")]   # test accounts aren't listed
        results.sort(key=lambda r: -r["pnl"])
        m["status"] = status
        m["resolution"] = win["id"] if win else ("cancelled" if status == "cancelled" else None)
        m["resolved_at"] = now_iso(t)
        if reason:
            m["reason"] = reason
        self.last_result = {"market_id": m["id"], "title": m["title"], "status": status,
                            "winning_outcome": {"id": win["id"], "name": win["name"]} if win else None,
                            "resolved_at": now_iso(t), "results": [{k: r[k] for k in ("user_id", "username", "is_bot", "label", "via_api", "via_agent", "pnl")} for r in results]}
        if status == "cancelled" and reason:   # "a draw", or why the game was cut short
            self.last_result["cancelled"] = reason
        if end:   # why the game ended (end_summary): {"reason", "score"?}
            self.last_result.update(end)
        self.last_result["map_name"] = (m.get("metadata") or {}).get("map_name")
        self.results.insert(0, {**self.last_result, "game_id": str(m["game"]), "results": results if status == "resolved" else []})
        del self.results[RESULTS_KEPT:]
        self.pnl_log = [x for x in self.pnl_log if t - x[0] < WEEK]
        self.ledger = {}
        return self.last_result

    def resolve(self, winner_key, end=None):
        if self.market and self.market["status"] == "open":
            return self._settle("resolved", winner_key, end=end)

    def cancel(self, reason=None, end=None):
        if self.market and self.market["status"] == "open":
            return self._settle("cancelled", reason=reason, end=end)

    # ---------- what the routes show ----------

    def _desk_pick(self, t):
        """Keep each labeled bot's newest trade in this market (the stream's desk cards), since the
        trades list scrolls past them."""
        a = self.accounts.get(t.get("user_id"))
        if self.market and a and a.get("is_bot") and a.get("label") and t.get("user_id") != HOUSE_ID:
            self.market.setdefault("desk", {})[str(t["user_id"])] = t

    def public_market(self):
        m = self.market
        if not m:
            return None
        ps = self.prices()
        return {**{k: v for k, v in m.items() if k not in ("outcomes", "game", "desk")},
                "desk": list((m.get("desk") or {}).values()),
                "outcomes": [{"id": o["id"], "market_id": o["market_id"], "name": o["name"], "outstanding_shares": o["q"],
                              "price": p} for o, p in zip(m["outcomes"], ps)]}

    def me(self, uid):
        a = self.accounts[uid]
        m = self.market
        led = self.ledger.get(uid)
        live = m and m["status"] == "open"
        positions = []
        if live and led:
            q = [o["q"] for o in m["outcomes"]]
            ps = self.prices()
            for i, o in enumerate(m["outcomes"]):
                n = led["shares"].get(str(o["id"]), 0.0)
                if n <= 1e-9:
                    continue
                tc = led["cost"].get(str(o["id"]), 0.0)
                val = lmsr_sell_proceeds(q, m["liquidity_b"], i, n)
                positions.append({"outcome_id": o["id"], "outcome_name": o["name"], "shares": n, "total_cost": tc,
                                  "avg_cost": tc / n, "current_price": ps[i], "current_value": val, "pnl": val - tc})
        acct = {"user_id": uid, "username": a["username"], "is_bot": a.get("is_bot", False), "label": a.get("label"), "balance": a["balance"],
                "betting_power": self.betting_power(uid),
                "market": {"market_id": m["id"], "deposited": led["deposited"], "available": led["available"]} if live and led else None,
                "positions": positions, "recent_results": a.get("recent_results", [])}
        if self.book_on:
            acct["open_orders"] = [self._public_order(o) for o in (m.get("resting") or []) if o["user"] == uid] if live else []
            acct["locked"] = led.get("locked", 0.0) if live and led else 0.0
        return {"account": acct, "key": self.key_info(uid), "account_updated_at": now_iso(self.clock())}

    def gold_board(self):
        rows = []
        for uid, a in self.accounts.items():
            if uid == HOUSE_ID or a.get("hidden"):
                continue
            led = self.ledger.get(uid)
            in_bets = sum(led["cost"].values()) if led else 0.0
            locked = led.get("locked", 0.0) if led and self.market and self.market["status"] == "open" else 0.0
            rows.append({"user_id": uid, "username": a["username"], "gold": self.betting_power(uid) + locked, "in_bets": in_bets,
                         "is_bot": a.get("is_bot", False), "label": a.get("label")})
        rows.sort(key=lambda r: -r["gold"])
        rows = rows[:50]
        for i, r in enumerate(rows):
            r["rank"] = i + 1
        return {"entries": [{"rank": r["rank"], **{k: r[k] for k in ("user_id", "username", "is_bot", "label", "gold", "in_bets")}} for r in rows],
                "updated_at": now_iso(self.clock())}

    def profit_board(self):
        t = self.clock()

        def table(hours):
            agg = {}
            if hours is None:
                for uid, x in self.all_time.items():
                    agg[uid] = dict(x)
            else:
                for at, uid, pnl, staked, won, api in self.pnl_log:
                    if t - at < hours * 3600:
                        x = agg.setdefault(uid, {"games": 0, "won": 0, "staked": 0.0, "pnl": 0.0, "via_api": False})
                        x["games"] += 1; x["won"] += bool(won); x["staked"] += staked; x["pnl"] += pnl
                        x["via_api"] = x["via_api"] or bool(api)
            rows = sorted(((u, x) for u, x in agg.items() if u != HOUSE_ID and not self.accounts.get(u, {}).get("hidden")), key=lambda kv: -kv[1]["pnl"])   # the House is the market maker, not a bettor
            ents = []
            for i, (uid, x) in enumerate(rows[:500]):
                a = self.accounts.get(uid, {})
                ents.append({"rank": i + 1, "user_id": uid, "username": a.get("username"), "is_bot": a.get("is_bot", False), "label": a.get("label"),
                             "via_api": x["via_api"], "games": x["games"], "won": x["won"], "staked": x["staked"], "pnl": x["pnl"]})
            return {"hours": hours, "bettors": len(rows), "entries": ents}

        return {"day": table(24), "week": table(168), "all": table(None), "updated_at": now_iso(t)}

    # ---------- orders (Battleground's order mailbox, filled at once) ----------

    def operator_bot(self, uid):
        """Whether an account is one the operator made (a model desk's, account_for_bot), or the House."""
        return uid == HOUSE_ID or any(k.startswith("bot:") and v == uid for k, v in self.twitch.items())

    def playtest_market(self):
        """The open market's playtest (metadata.playtest: a map playtest's game on the stream), or None."""
        return ((self.market or {}).get("metadata") or {}).get("playtest") if self.market else None

    def place(self, uid, body, source, via_agent=None):
        """An order as Battleground's POST /v1/orders takes it. Returns (order, http status).
        via_agent: the agent's name when it came through a grant.
        A map playtest's game (the market's metadata.playtest: a user's featured game or an idle
        playtest, server/idle_playtests.py) takes no API orders but the operator's own desks' (403)."""
        if source == "api" and self.playtest_market() and not self.operator_bot(uid):
            return {"error": PLAYTEST_API_REFUSED, "status": "rejected"}, 403
        try:
            note = plain_text(body.get("note"), NOTE_MAX)
        except ValueError as e:
            return {"error": f"note: plain text, {e}" if "characters" in str(e) else "note: plain text"}, 400
        own_id = body.get("id")
        if own_id is not None:
            if not isinstance(own_id, str) or not (1 <= len(own_id) <= 64) or not all(ch.isalnum() or ch in "_-" for ch in own_id):
                return {"error": "id: 1-64 characters of A-Za-z0-9_-"}, 400
            for o in self.orders.get(uid, []):
                if o.get("client_id") == own_id:
                    return o, 200
        if body.get("type") == "limit":
            return self._place_limit_order(uid, body, own_id, source, via_agent, note)
        side = body.get("side")
        order = {"id": own_id or f"o{self.next_order}", "client_id": own_id, "side": side,
                 "outcome_id": body.get("outcome_id"), "amount": body.get("amount"), "shares": body.get("shares"),
                 "all": bool(body.get("all")), "market_id": body.get("market_id"), "dry_run": bool(body.get("dry_run")),
                 "note": note, "via_agent": via_agent,
                 "status": "pending", "result": None, "error": None, "created_at": now_iso(self.clock())}
        self.next_order += 1
        try:
            self._check_rate(uid)
            if body.get("market_id") is not None and (not self.market or body["market_id"] != self.market["id"]):
                raise OrderError("wrong market")
            if not isinstance(order["outcome_id"], int):
                raise OrderError("unknown outcome")
            order["result"] = self.trade(uid, side, order["outcome_id"], amount=body.get("amount"), shares=body.get("shares"),
                                         all_=bool(body.get("all")), source=source, dry_run=order["dry_run"],
                                         via_agent=via_agent, note=note)
            order["status"] = "filled"
        except OrderError as e:
            order["status"], order["error"] = "rejected", str(e)
        order["updated_at"] = now_iso(self.clock())
        lst = self.orders.setdefault(uid, [])
        lst.insert(0, order); del lst[ORDERS_KEPT:]
        return order, 200

    def order(self, uid, oid):
        for o in self.orders.get(uid, []):
            if o["id"] == oid:
                return o
        return None

    # ---------- the order book (docs/market-orderbook.md) ----------

    def _place_limit_order(self, uid, body, own_id, source, via_agent=None, note=None):
        """POST /v1/orders with "type": "limit". Returns (order record, http status)."""
        order = {"id": own_id or f"o{self.next_order}", "client_id": own_id, "type": "limit", "side": body.get("side"),
                 "outcome_id": body.get("outcome_id"), "price": body.get("price"), "shares": body.get("shares"),
                 "market_id": body.get("market_id"), "filled": 0.0, "remaining": 0.0, "status": "pending", "error": None,
                 "note": note, "via_agent": via_agent, "created_at": now_iso(self.clock())}
        self.next_order += 1
        try:
            if not self.book_on:
                raise OrderError("limit orders aren't open on this market")
            self._check_rate(uid)
            if body.get("market_id") is not None and (not self.market or body["market_id"] != self.market["id"]):
                raise OrderError("wrong market")
            if not isinstance(order["outcome_id"], int):
                raise OrderError("unknown outcome")
            rest = self.place_limit(uid, order["outcome_id"], order["side"], order["price"], order["shares"], source, oid=order["id"],
                                    via_agent=via_agent, note=note)
            order.update(self._public_order(rest))
        except OrderError as e:
            order["status"], order["error"] = "rejected", str(e)
        order["updated_at"] = now_iso(self.clock())
        lst = self.orders.setdefault(uid, [])
        lst.insert(0, order); del lst[ORDERS_KEPT:]
        return order, 200

    def _public_order(self, o):
        return {"id": o["id"], "type": "limit", "side": o["side"], "outcome_id": o["outcome_id"], "price": o["price"],
                "shares": o["shares"], "filled": o["filled"], "remaining": o["shares"] - o["filled"],
                "avg_price": (100 * o["paid"] / o["filled"]) if o["filled"] > TINY else None,
                "status": o["status"], "house": o["user"] == HOUSE_ID, "note": o.get("note"), "via_agent": o.get("via_agent"),
                "created_at": o["created_at"]}

    def _sync(self, o):
        """Copy a resting order's progress to its owner's order record (GET /v1/orders)."""
        for rec in self.orders.get(o["user"], []):
            if rec["id"] == o["id"]:
                rec.update(self._public_order(o)); rec["updated_at"] = now_iso(self.clock())
                return

    def _pay(self, uid, led, g):
        """Gold out of an account for this game: the escrow first, then the balance (as a bet)."""
        a = self.accounts[uid]
        fe = min(led["available"], g)
        led["available"] -= fe
        a["balance"] -= g - fe
        led["deposited"] += g - fe

    @staticmethod
    def _gain(led, key, n, cost):
        led["shares"][key] = led["shares"].get(key, 0.0) + n
        led["cost"][key] = led["cost"].get(key, 0.0) + cost
        led["net_cost"] += cost; led["staked"] += cost

    @staticmethod
    def _lose(led, key, n, proceeds):
        held = led["shares"].get(key, 0.0)
        frac = min(1.0, n / held) if held > 0 else 1.0
        led["cost"][key] = led["cost"].get(key, 0.0) * (1 - frac)
        led["shares"][key] = held - n
        if led["shares"][key] < TINY:
            led["shares"].pop(key, None); led["cost"].pop(key, None)
        led["available"] += proceeds
        led["net_cost"] -= proceeds

    @staticmethod
    def _tidy(led, key=None):
        """Float dust (1e-14) left after fills and cancels reads as zero."""
        if abs(led.get("locked", 0.0)) < 1e-7:
            led["locked"] = 0.0
        if key is not None and abs(led.get("reserved", {}).get(key, 0.0)) < 1e-7:
            led.get("reserved", {}).pop(key, None)

    def _free_shares(self, led, key):
        return led["shares"].get(key, 0.0) - led.setdefault("reserved", {}).get(key, 0.0)

    def _plan(self, i, side, limit, shares=None, budget=None, skip=None):
        """How a taker on outcome i fills, better price first: [("book", order, n, price) or
        ("curve", n, gold)], and the curve's q after. side "buy": limit is the most it pays (0-1),
        capped by shares or by budget (gold); "sell": the least it takes, capped by shares."""
        m = self.market; b = m["liquidity_b"]
        q = [o["q"] for o in m["outcomes"]]
        oid = m["outcomes"][i]["id"]
        other = "sell" if side == "buy" else "buy"
        book = [o for o in m.get("resting") or [] if o["outcome_id"] == oid and o["side"] == other and o is not skip]
        book.sort(key=(lambda o: (o["price"], o["seq"])) if side == "buy" else (lambda o: (-o["price"], o["seq"])))
        left_sh = math.inf if shares is None else shares
        left_g = math.inf if budget is None else budget
        fills, k, used = [], 0, {}
        for _ in range(10000):
            if left_sh <= TINY or left_g <= 1e-7:
                break
            while k < len(book) and book[k]["shares"] - book[k]["filled"] - used.get(id(book[k]), 0.0) <= TINY:
                k += 1
            top = book[k] if k < len(book) else None
            pc = lmsr_prices(q, b)[i]
            if side == "buy":
                if top and top["price"] / 100 <= pc + 1e-9 and top["price"] / 100 <= limit + 1e-9:
                    px = top["price"] / 100
                    n = min(top["shares"] - top["filled"] - used.get(id(top), 0.0), left_sh, left_g / px)
                    fills.append(("book", top, n, px)); used[id(top)] = used.get(id(top), 0.0) + n
                    left_sh -= n; left_g -= n * px
                    continue
                stop = min(limit, top["price"] / 100 if top else 1.0)
                if pc >= stop - 1e-9:
                    break
                if stop >= 1.0:
                    if budget is not None:
                        n, cost = lmsr_buy_shares(q, b, i, left_g), left_g
                    else:
                        after = list(q); after[i] += left_sh
                        n, cost = left_sh, lmsr_cost(after, b) - lmsr_cost(q, b)
                else:
                    after = list(q); after[i] = lmsr_q_at_price(q, b, i, stop)
                    nmax, cmax = after[i] - q[i], lmsr_cost(after, b) - lmsr_cost(q, b)
                    if budget is not None and cmax >= left_g:
                        n, cost = lmsr_buy_shares(q, b, i, left_g), left_g
                    elif nmax <= left_sh:
                        n, cost = nmax, cmax
                    else:
                        after[i] = q[i] + left_sh
                        n, cost = left_sh, lmsr_cost(after, b) - lmsr_cost(q, b)
                if n <= TINY:
                    break
                fills.append(("curve", n, cost)); q[i] += n; left_sh -= n; left_g -= cost
            else:
                if top and top["price"] / 100 >= pc - 1e-9 and top["price"] / 100 >= limit - 1e-9:
                    px = top["price"] / 100
                    n = min(top["shares"] - top["filled"] - used.get(id(top), 0.0), left_sh)
                    fills.append(("book", top, n, px)); used[id(top)] = used.get(id(top), 0.0) + n
                    left_sh -= n
                    continue
                stop = max(limit, top["price"] / 100 if top else 0.0)
                if pc <= stop + 1e-9:
                    break
                n = left_sh if stop <= 0 else min(left_sh, q[i] - lmsr_q_at_price(q, b, i, stop))
                if n <= TINY:
                    break
                after = list(q); after[i] -= n
                fills.append(("curve", n, lmsr_cost(q, b) - lmsr_cost(after, b))); q[i] -= n; left_sh -= n
        return fills, q

    def _fill_count(self, o, n, gold):
        """A resting order filled by n shares for `gold` (the House's inventory counted too)."""
        o["filled"] += n; o["paid"] += gold
        if o["user"] == HOUSE_ID:
            hq = self.market.setdefault("house_q", {"bought": {}, "sold": {}})
            d = hq["bought" if o["side"] == "buy" else "sold"]
            d[str(o["outcome_id"])] = d.get(str(o["outcome_id"]), 0.0) + n

    def _apply(self, uid, i, side, fills, q_after):
        """Carry out a plan for a taker: makers' sides, the curve's q. Returns (shares, gold) for the
        taker, whose own gold and shares the caller moves."""
        m = self.market
        key = str(m["outcomes"][i]["id"])
        tot_n = tot_g = 0.0
        for f in fills:
            if f[0] == "book":
                _, o, n, px = f
                mled = self._led(o["user"])
                if o["side"] == "sell":      # the maker sells its set-aside shares
                    mled["reserved"][key] = mled["reserved"].get(key, 0.0) - n
                    self._lose(mled, key, n, n * px)
                else:                        # the maker's set-aside gold buys
                    mled["locked"] = mled.get("locked", 0.0) - n * px
                    self._gain(mled, key, n, n * px)
                self._tidy(mled, key)
                self._fill_count(o, n, n * px)
                if o["shares"] - o["filled"] <= TINY:
                    o["status"] = "filled"; m["resting"].remove(o)
                else:
                    o["status"] = "partial"
                self._sync(o)
                tot_n += n; tot_g += n * px
            else:
                tot_n += f[1]; tot_g += f[2]
        m["outcomes"][i]["q"] = q_after[i]
        return tot_n, tot_g

    def _log_trade(self, uid, i, shares, cost, before, source, via, via_agent=None, note=None):
        m = self.market; a = self.accounts[uid]; o = m["outcomes"][i]
        t = {"id": self.next_trade, "user_id": uid, "username": a["username"], "is_bot": a.get("is_bot", False),
             "source": source, "outcome_id": o["id"], "outcome_name": o["name"], "shares": shares, "cost": cost,
             "price_at_trade": before, "via": via, "via_agent": via_agent, "label": a.get("label"), "note": note,
             "created_at": now_iso(self.clock())}
        self.next_trade += 1
        self.trades.insert(0, t); del self.trades[TRADES_KEPT:]
        self._desk_pick(t)

    @staticmethod
    def _via(fills):
        kinds = {f[0] for f in fills}
        return "book+curve" if len(kinds) > 1 else (kinds.pop() if kinds else "curve")

    @staticmethod
    def _fills_out(fills):
        return [{"via": f[0], "shares": f[2] if f[0] == "book" else f[1],
                 "price": f[3] if f[0] == "book" else (f[2] / f[1] if f[1] > TINY else None)} for f in fills]

    def _trade_routed(self, uid, side, outcome_id, amount, shares, all_, source, dry_run, via_agent=None, note=None):
        """A market order with the book on: the same checks and answer as trade(), filled better
        price first from the book and the curve."""
        m = self.market
        i, o = self._out(outcome_id)
        key = str(outcome_id)
        a = self.accounts[uid]
        led = self._led(uid) if not dry_run else json.loads(json.dumps(self._led(uid)))
        led.setdefault("reserved", {}); led.setdefault("locked", 0.0)
        before = self.prices()[i]
        if side == "buy":
            power = a["balance"] + led["available"]
            spend = power if all_ else amount
            if not isinstance(spend, (int, float)) or not math.isfinite(spend) or spend <= 0:
                raise OrderError("amount must be a positive number")
            if spend > power + 1e-9:
                raise OrderError("not enough gold")
            spend = min(spend, power)
            if spend < 0.01:
                raise OrderError("not enough gold")
            fills, q2 = self._plan(i, "buy", 1.0, budget=spend)
        elif side == "sell":
            held = self._free_shares(led, key)
            if all_ and held <= TINY:
                raise OrderError("not enough shares" + (" (they're in your open asks)" if led["reserved"].get(key, 0) > TINY else ""))
            n = held if all_ else shares
            if not isinstance(n, (int, float)) or not math.isfinite(n) or n <= 0:
                raise OrderError("shares must be a positive number")
            if n > held + 1e-9 or held <= 0:
                raise OrderError("not enough shares" + (" (some are in your open asks)" if led["reserved"].get(key, 0) > TINY else ""))
            fills, q2 = self._plan(i, "sell", 0.0, shares=min(n, held))
        else:
            raise OrderError("side must be buy or sell")
        sh = sum(f[2] if f[0] == "book" else f[1] for f in fills)
        g = sum(f[2] * f[3] if f[0] == "book" else f[2] for f in fills)
        if dry_run:
            if side == "buy":
                fe = min(led["available"], g)
                nb, led["available"], led["deposited"] = a["balance"] - (g - fe), led["available"] - fe, led["deposited"] + g - fe
                self._gain(led, key, sh, g)
            else:
                nb = a["balance"]; self._lose(led, key, sh, g)
            after = lmsr_prices(q2, m["liquidity_b"])
        else:
            self._apply(uid, i, side, fills, q2)
            if side == "buy":
                self._pay(uid, led, g); self._gain(led, key, sh, g)
            else:
                self._lose(led, key, sh, g)
            if source == "api":
                led["via_api"] = True
            if via_agent:
                led["via_agent"] = via_agent
            nb = a["balance"]
            self._log_trade(uid, i, sh if side == "buy" else -sh, g if side == "buy" else -g, before, source, self._via(fills),
                            via_agent, note)
            self._sweep()
            after = self.prices()
        result = {"trade": {"shares": sh if side == "buy" else -sh, "cost": g if side == "buy" else -g, "price_at_trade": before},
                  "new_balance": nb, "new_market_balance": {"deposited": led["deposited"], "available": led["available"]},
                  "new_position": {"outcome_id": outcome_id, "shares": led["shares"].get(key, 0.0)},
                  "prices": {str(x["id"]): p for x, p in zip(m["outcomes"], after)}, "fills": self._fills_out(fills)}
        if dry_run:
            result["dry_run"] = True
        return result

    def place_limit(self, uid, outcome_id, side, price, shares, source=None, oid=None, via_agent=None, note=None):
        """A limit order: it fills what it can now (better price first), and the rest rests in the
        book at `price` (whole cents). Returns the resting order's record (filled or not)."""
        m = self.market
        if not self.book_on:
            raise OrderError("limit orders aren't open on this market")
        if not m or m["status"] != "open":
            raise OrderError("market closed")
        i, o = self._out(outcome_id)
        key = str(outcome_id)
        if side not in ("buy", "sell"):
            raise OrderError("side must be buy or sell")
        if isinstance(price, bool) or not isinstance(price, (int, float)) or price != int(price) or not 1 <= price <= 99:
            raise OrderError("price: whole cents from 1 to 99")
        price = int(price)
        if isinstance(shares, bool) or not isinstance(shares, (int, float)) or not math.isfinite(shares) or not MIN_SHARES <= shares <= MAX_SHARES:
            raise OrderError(f"shares: from {MIN_SHARES:g} to {MAX_SHARES:,.0f}")
        rest = m.setdefault("resting", [])
        if uid != HOUSE_ID and sum(1 for x in rest if x["user"] == uid) >= MAX_OPEN:
            raise OrderError(f"at most {MAX_OPEN} open orders per game")
        a = self.accounts[uid]
        led = self._led(uid)
        led.setdefault("reserved", {}); led.setdefault("locked", 0.0)
        px = price / 100
        if side == "buy":
            need = shares * px
            if need > a["balance"] + led["available"] + 1e-9:
                raise OrderError("not enough gold")
            self._pay(uid, led, need); led["locked"] += need
        else:
            if shares > self._free_shares(led, key) + 1e-9:
                raise OrderError("not enough shares")
            led["reserved"][key] = led["reserved"].get(key, 0.0) + shares
        m["seq"] = m.get("seq", 0) + 1
        order = {"id": oid or f"L{m['seq']}", "user": uid, "outcome_id": outcome_id, "side": side, "price": price,
                 "shares": float(shares), "filled": 0.0, "paid": 0.0, "seq": m["seq"], "status": "open",
                 "source": source, "via_agent": via_agent, "note": note, "created_at": now_iso(self.clock())}
        if source == "api":
            led["via_api"] = True
        if via_agent:
            led["via_agent"] = via_agent
        self._take(order, i)
        if order["shares"] - order["filled"] > TINY:
            rest.append(order)
        else:
            order["status"] = "filled"
        self._sweep()
        return order

    def _take(self, order, i):
        """A limit order (new, or resting and crossed by the curve) trades as a taker up to its price."""
        m = self.market
        uid, key, side = order["user"], str(order["outcome_id"]), order["side"]
        left = order["shares"] - order["filled"]
        before = self.prices()[i]
        fills, q2 = self._plan(i, side, order["price"] / 100, shares=left, skip=order)
        if not fills:
            return 0.0
        led = self._led(uid)
        n, g = self._apply(uid, i, side, fills, q2)
        px = order["price"] / 100
        if side == "buy":                 # paid from its set-aside gold; a better price gives the rest back
            led["locked"] -= n * px
            led["available"] += n * px - g
            self._gain(led, key, n, g)
        else:
            led["reserved"][key] = led["reserved"].get(key, 0.0) - n
            self._lose(led, key, n, g)
        self._tidy(led, key)
        self._fill_count(order, n, g)
        order["status"] = "filled" if order["shares"] - order["filled"] <= TINY else "partial"
        self._log_trade(uid, i, n if side == "buy" else -n, g if side == "buy" else -g, before, order.get("source"), self._via(fills),
                        order.get("via_agent"), order.get("note"))
        self._sync(order)
        return n

    def _sweep(self):
        """The curve never passes a resting order: a bid above the curve's price (or an ask below
        it) trades with the curve, best price first, until nothing crosses."""
        m = self.market
        if not m or m["status"] != "open":
            return
        for _ in range(SWEEP_STEPS):
            ps = self.prices()
            idx = {o["id"]: i for i, o in enumerate(m["outcomes"])}
            crossed = [o for o in m.get("resting") or []
                       if (o["side"] == "buy" and o["price"] / 100 > ps[idx[o["outcome_id"]]] + 1e-9)
                       or (o["side"] == "sell" and o["price"] / 100 < ps[idx[o["outcome_id"]]] - 1e-9)]
            if not crossed:
                return
            o = min(crossed, key=lambda o: (-o["price"] if o["side"] == "buy" else o["price"], o["seq"]))
            if self._take(o, idx[o["outcome_id"]]) <= TINY:
                return
            if o["shares"] - o["filled"] <= TINY and o in m["resting"]:
                m["resting"].remove(o)

    def _cancel_resting(self, o, why="cancelled"):
        m = self.market
        led = self._led(o["user"])
        left = o["shares"] - o["filled"]
        key = str(o["outcome_id"])
        if o["side"] == "buy":
            g = left * o["price"] / 100
            led["locked"] = led.get("locked", 0.0) - g
            led["available"] += g
        else:
            led.setdefault("reserved", {})[key] = led["reserved"].get(key, 0.0) - left
        self._tidy(led, key)
        o["status"] = "cancelled"; o["cancel_reason"] = why
        if o in m.get("resting", []):
            m["resting"].remove(o)
        self._sync(o)

    def cancel_order(self, uid, oid):
        """Cancel what's left of an open order. Returns its record, or raises."""
        m = self.market
        self._check_rate(uid)
        for o in (m.get("resting") or []) if m else []:
            if o["id"] == oid and o["user"] == uid:
                self._cancel_resting(o)
                return self._public_order(o)
        raise OrderError("no open order with that id")

    def house_quote(self, probs):
        """The House's quotes: a bid and an ask on every side around its win chances, within its
        inventory limits for this game. Its old quotes are cancelled first."""
        m = self.market
        if not self.book_on or not m or m["status"] != "open":
            return
        for o in [o for o in m.get("resting") or [] if o["user"] == HOUSE_ID]:
            self._cancel_resting(o, "requoted")
        ps = [max(1e-6, float(probs.get(o["key"], 0.0))) for o in m["outcomes"]]
        s = sum(ps); ps = [p / s for p in ps]
        hq = m.setdefault("house_q", {"bought": {}, "sold": {}})
        led = self._led(HOUSE_ID); led.setdefault("reserved", {}); led.setdefault("locked", 0.0)
        for o, p in zip(m["outcomes"], ps):
            if not m["status"] == "open":
                return
            key = str(o["id"])
            bid, ask = math.floor(100 * p) - HOUSE_HALF_SPREAD, math.ceil(100 * p) + HOUSE_HALF_SPREAD
            size = min(HOUSE_QUOTE, HOUSE_CAP - hq["bought"].get(key, 0.0))
            if bid >= 1 and size >= MIN_SHARES:
                self.place_limit(HOUSE_ID, o["id"], "buy", bid, size, "house")
            size = min(HOUSE_QUOTE, HOUSE_CAP - hq["sold"].get(key, 0.0))
            if ask <= 99 and size >= MIN_SHARES:
                short = size - self._free_shares(led, key)
                if short > TINY:
                    self._mint_sets(HOUSE_ID, short)
                self.place_limit(HOUSE_ID, o["id"], "sell", ask, size, "house")

    def house_turn(self, probs):
        """A turn's start: the House pulls its quotes, trades the curve to its read, quotes again."""
        m = self.market
        if self.book_on and m and m["status"] == "open":
            for o in [o for o in m.get("resting") or [] if o["user"] == HOUSE_ID]:
                self._cancel_resting(o, "requoted")
        # Only part of the way to its read: bettors move the price too, so the market and the win model
        # can disagree (Collin: "market and win model keep agreeing").
        # The first turn opens the market at the House's read in full.
        if m and m["status"] == "open" and m.get("house_turns", 0) > 0:
            ps = self.prices()
            part = {o["key"]: p + HOUSE_PULL * (float(probs.get(o["key"], p)) - p) for o, p in zip(m["outcomes"], ps)}
        else:
            part = probs
        if m and m["status"] == "open":
            m["house_turns"] = m.get("house_turns", 0) + 1
        self.house_reprice(part)
        self.house_quote(probs)

    def house_open(self, market_id, probs, by="desks", seats=None):
        """Open a game's price at `probs` (outcome id -> probability) instead of the win model's read,
        e.g. the model desk's median estimate. Only before the House's second turn on this game (the
        board hasn't moved yet) and once a game; later turns pull toward the win model as usual.
        Returns m["opened"]; raises OrderError when it can't."""
        m = self.market
        if not m or m["status"] != "open" or m["id"] != market_id:
            raise OrderError("that market isn't the open one")
        if m.get("opened"):
            raise OrderError("this game's open is already set")
        if m.get("house_turns", 0) > 1:
            raise OrderError("the game has moved on: the open stays at the win model")
        try:
            ps = {o["key"]: float(probs[str(o["id"])]) for o in m["outcomes"]}
        except (KeyError, TypeError, ValueError):
            raise OrderError("probs: a probability for every outcome id")
        if any(not math.isfinite(p) or not (0.0 < p < 1.0) for p in ps.values()):
            raise OrderError("probs: each strictly between 0 and 1")
        s = sum(ps.values()); ps = {k: p / s for k, p in ps.items()}
        if self.book_on:
            for o in [o for o in m.get("resting") or [] if o["user"] == HOUSE_ID]:
                self._cancel_resting(o, "requoted")
        self.house_reprice(ps)
        self.house_quote(ps)
        m["opened"] = {"by": str(by)[:20], "seats": int(seats) if seats else None,
                       "p": {str(o["id"]): ps[o["key"]] for o in m["outcomes"]}}
        return m["opened"]

    def _mint_sets(self, uid, n):
        """n complete sets: a share of every side for 1 gold each set (exactly one side pays)."""
        m = self.market
        led = self._led(uid)
        self._pay(uid, led, n)
        k = len(m["outcomes"])
        for o in m["outcomes"]:
            self._gain(led, str(o["id"]), n, n / k)
        led["staked"] -= n   # a set is no bet

    def public_book(self):
        """Per side: the curve's price and the book's levels, in cents."""
        m = self.market
        if not m or not self.book_on:
            return None
        ps = self.prices()
        out = []
        for o, p in zip(m["outcomes"], ps):
            sides = {}
            for side in ("buy", "sell"):
                lv = {}
                for r in m.get("resting") or []:
                    if r["outcome_id"] == o["id"] and r["side"] == side:
                        x = lv.setdefault(r["price"], {"price": r["price"], "shares": 0.0, "orders": 0, "house": False})
                        x["shares"] += r["shares"] - r["filled"]; x["orders"] += 1; x["house"] = x["house"] or r["user"] == HOUSE_ID
                sides[side] = sorted(lv.values(), key=lambda x: -x["price"] if side == "buy" else x["price"])
            out.append({"id": o["id"], "name": o["name"], "curve": 100 * p, "bids": sides["buy"], "asks": sides["sell"]})
        return {"market_id": m["id"], "status": m["status"], "outcomes": out}

    def open_orders(self):
        m = self.market
        return len(m.get("resting") or []) if m and m["status"] == "open" else 0


# ---------- the Arena board: teams, outcomes and the House's input ----------

def board_teams(board):
    """[(team key, [pids])] in seat order: players' `team` when set, else each seat alone."""
    players = (board.get("start") or {}).get("players") or []
    teams = {}
    for p in sorted(players, key=lambda p: p.get("order", p.get("id", 0))):
        key = str(p.get("team") or p.get("id"))
        teams.setdefault(key, []).append(str(p.get("id")))
    return list(teams.items())


def outcome_names(board):
    names = board.get("names") or {}
    out = []
    for key, pids in board_teams(board):
        out.append((key, " + ".join(names.get(pid, f"Seat {pid}") for pid in pids)))
    return out


def winner_key(board):
    """The winning team's key from a finished board, or None for a draw."""
    over = board.get("over") or {}
    winners = [str(w) for w in (over.get("winners") or [])]
    if not winners:
        return None
    keys = {key for key, pids in board_teams(board) if any(p in winners for p in pids)}
    return keys.pop() if len(keys) == 1 else None


def bots_info(board):
    """{bot name: {"co", "brain", "about"}} from the board's seats: what the Arena page already shows."""
    seats = (board.get("exhibition") or {}).get("seats") or {}
    cos = {str(p.get("id")): p.get("co") for p in (board.get("start") or {}).get("players") or []}
    out = {}
    for pid, s in seats.items():
        if isinstance(s, dict) and s.get("name"):
            out[s["name"]] = {"co": cos.get(str(pid)), "brain": s.get("engine"), "about": (s.get("persona") or "")[:200] or None}
    return out


def end_summary(board):
    """Why a finished game ended, for results: {"reason": the board's message, e.g. "Day limit (20):
    most properties"}, plus for an ending on properties {"score": {outcome name: properties}},
    counted on the last turn's board."""
    over = board.get("over") or {}
    msg = over.get("message")
    if not msg:
        return None
    out = {"reason": str(msg)[:120]}
    if "propert" in msg.lower():
        owners = {}
        for b in (board.get("start") or {}).get("buildings") or []:
            if len(b) >= 3 and isinstance(b[2], dict) and b[2].get("owner"):
                owners[str(b[2]["owner"])] = owners.get(str(b[2]["owner"]), 0) + 1
        names = dict(outcome_names(board))
        out["score"] = {names[key]: sum(owners.get(p, 0) for p in pids) for key, pids in board_teams(board)}
    return out


def stats(board):
    """A short public summary of the board for /v1/state's `stats`, per seat."""
    s = board.get("start") or {}
    names = board.get("names") or {}
    units = s.get("units") or {}
    props = {}
    for b in s.get("buildings") or []:
        if len(b) >= 3 and isinstance(b[2], dict) and b[2].get("owner"):
            props[str(b[2]["owner"])] = props.get(str(b[2]["owner"]), 0) + 1
    counts = {}
    for u in (units.values() if isinstance(units, dict) else units):
        if u.get("carried_by") is None:
            counts[str(u.get("owner"))] = counts.get(str(u.get("owner")), 0) + 1
    players = []
    for p in s.get("players") or []:
        pid = str(p.get("id"))
        players.append({"pid": pid, "username": names.get(pid), "team": p.get("team"), "co": p.get("co"), "funds": p.get("funds"),
                        "eliminated": p.get("eliminated"), "unitCount": counts.get(pid, 0), "properties": props.get(pid, 0)})
    rules = (board.get("exhibition") or {}).get("rules") or {}
    return {"gameId": str(board.get("game")), "day": board.get("day"), "turn": board.get("turn"),
            "maxDays": rules.get("max_days"), "fog": rules.get("fog"), "players": players}


class DeviceFlow:
    """Agents signing in by code (RFC 8628's device authorization, as `gh auth login`): the agent
    starts a request and shows its person a short code; the person, signed in on the Arena page,
    checks the code and approves; the agent polls for its key. Pending requests live in memory
    only (a restart expires them). Plain and synchronous; the routes hold the market's lock."""

    def __init__(self, clock=time.time):
        self.clock = clock
        self.pending = {}        # device code -> request
        self.by_user_code = {}   # user code -> device code
        self.starts = {}         # address -> recent start times

    def _sweep(self):
        t = self.clock()
        for dc, q in list(self.pending.items()):
            if t >= q["expires_at"]:
                self._drop(dc)
        for ip, ts in list(self.starts.items()):
            ts[:] = [x for x in ts if t - x < DEVICE_STARTS_WINDOW]
            if not ts:
                del self.starts[ip]

    def _drop(self, dc):
        q = self.pending.pop(dc, None)
        if q:
            self.by_user_code.pop(q["user_code"], None)

    @staticmethod
    def norm_code(code):
        """A user code as typed: case, spaces and the dash don't matter."""
        c = "".join(ch for ch in str(code or "").upper() if ch.isalnum())
        return f"{c[:4]}-{c[4:]}" if len(c) == 8 else None

    def start(self, name, ip):
        """Returns (request, None) or (None, (http status, error))."""
        self._sweep()
        try:
            name = plain_text(name, AGENT_NAME_MAX)
        except ValueError:
            name = None
        if not name:
            return None, (400, f"name: the agent's name, 1-{AGENT_NAME_MAX} characters")
        ts = self.starts.setdefault(ip or "?", [])
        if len(ts) >= DEVICE_STARTS:
            return None, (429, "too many sign-ins started from here; try again in a few minutes")
        if len(self.pending) >= DEVICE_PENDING_MAX:
            return None, (503, "too many sign-ins waiting; try again in a few minutes")
        ts.append(self.clock())
        while True:
            uc = "".join(secrets.choice(USER_CODE_LETTERS) for _ in range(4)) + "-" + "".join(secrets.choice(USER_CODE_DIGITS) for _ in range(4))
            if uc not in self.by_user_code:
                break
        dc = secrets.token_urlsafe(32)
        t = self.clock()
        q = {"device_code": dc, "user_code": uc, "name": name, "created_at": t, "expires_at": t + DEVICE_TTL,
             "interval": DEVICE_INTERVAL, "last_poll": None, "status": "pending", "user": None}
        self.pending[dc] = q
        self.by_user_code[uc] = dc
        return q, None

    def lookup(self, user_code):
        """The pending request for a user code, or None."""
        self._sweep()
        dc = self.by_user_code.get(self.norm_code(user_code) or "")
        q = self.pending.get(dc) if dc else None
        return q if q and q["status"] == "pending" else None

    def decide(self, user_code, uid, approve):
        q = self.lookup(user_code)
        if not q:
            return None
        q["status"], q["user"] = ("approved" if approve else "denied"), uid
        return q

    def poll(self, device_code):
        """The agent's poll: ("pending" | "slow_down" | "expired_token" | "access_denied", None), or
        ("approved", request) once: the device code is then spent."""
        self._sweep()
        q = self.pending.get(device_code) if isinstance(device_code, str) else None
        if not q:
            return "expired_token", None
        t = self.clock()
        if q["status"] == "denied":
            self._drop(device_code)
            return "access_denied", None
        if q["status"] == "approved":
            self._drop(device_code)
            return "approved", q
        if q["last_poll"] is not None and t - q["last_poll"] < q["interval"] - 0.5:
            q["interval"] += 5            # RFC 8628: each slow_down adds 5 s
            q["last_poll"] = t
            return "slow_down", None
        q["last_poll"] = t
        return "authorization_pending", None


class Market:
    """The book, kept in the store and fed by the relay's Arena boards; serves /market/..."""

    def __init__(self, store, house=None, log=print, page="https://battlelab.tv/arena", name="market", book_on=False):
        """name: where it's saved (NAME/book.json). book_on: limit orders and the House's quotes
        (the preview market, docs/market-orderbook.md)."""
        self.store, self.log, self.page = store, log, os.environ.get("MARKET_PAGE", page)
        self.name, self.file = name, f"{name}/book.json"
        self.house = house               # board -> {team key: probability}, or None (no House)
        try:
            data = json.loads(store.read(self.file) or "null")
        except Exception as e:
            log(f"{name}: saved book unreadable:", e); data = None
        self.book = Book(data, book_on=book_on)
        self.agents = DeviceFlow()       # agents' code sign-ins in progress (in memory only)
        self.board = None                # the newest Arena board
        self.last_phase = None
        self.turn = None                 # (game, turn) the House last priced
        self.dirty = False
        self.clients = {}                # websocket -> account id (or None)
        self.updated_at = now_iso()
        self.lock = asyncio.Lock()

    # ---------- following the Arena ----------

    async def on_board(self, doc):
        if not isinstance(doc, dict) or doc.get("none") or doc.get("game") is None:
            return
        if isinstance(doc.get("exhibition"), dict) and doc["exhibition"].get("no_market"):
            return                               # an operator's spotlight (a map playtest's game): no market
        async with self.lock:
            changed = False
            b = self.book
            m = b.market
            game = doc["game"]
            if not m or str(m["external_id"]) != str(game):
                if doc.get("over"):
                    return                       # a game already over when we first see it: no market
                if m and m["status"] == "open":
                    b.cancel("the game was not finished on stream")
                ex = doc.get("exhibition") or {}
                outs = outcome_names(doc)
                if len(outs) < 2:
                    return
                title = f"Arena game #{game}: {' vs '.join(n for _, n in outs)}"
                pt = ex.get("playtest") if isinstance(ex.get("playtest"), dict) else None
                if pt:
                    title = f"{pt.get('label') or 'Map playtest'}: {' vs '.join(n for _, n in outs)}"   # not an Arena game
                b.open_market(game, title, outs, metadata={"game_id": str(game), "map_name": ex.get("map"),
                                                           "rules": ex.get("rules"), "teams": len(outs),
                                                           "bots": bots_info(doc),
                                                           **({"playtest": {k: pt.get(k) for k in ("label", "id", "credits")}} if pt else {})})
                self.turn = None
                changed = True
                self.log(f"{self.name} {b.market['id']}: opened for Arena game {game} ({len(outs)} outcomes)")
            m = b.market
            self.board = doc
            if m["status"] == "open":
                if doc.get("over"):
                    wk = winner_key(doc)
                    end = end_summary(doc)
                    res = b.resolve(wk, end) if wk is not None else b.cancel("a draw", end)
                    self.log(f"{self.name} {m['id']}: {res['status']}, winner {res['winning_outcome']}")
                    changed = True
                elif self.house and (game, doc.get("turn")) != self.turn:
                    # A new turn (or a new market): the House prices the board as the turn starts.
                    self.turn = (game, doc.get("turn"))
                    try:
                        probs = self.house(doc)
                    except Exception as e:
                        self.log("market: house model failed:", e); probs = None
                    if probs:
                        m["model"] = {str(k): float(v) for k, v in probs.items()}   # the win model's odds, shown all game
                        b.house_turn(probs)
                        changed = True
                if doc.get("prematch") and not m.get("announced"):
                    m["announced"] = True                # the runner announced it: pre-match until its first move
                    m["starts_at"] = doc["prematch"].get("starts_at")
                    changed = True
            ph = self.phase()
            if ph != self.last_phase:
                self.last_phase = ph
                changed = changed or ph == "live"
        if changed:
            await self.changed()

    async def changed(self):
        self.dirty = True
        self.updated_at = now_iso()
        await self.broadcast({"type": "state", "state": self.state()})

    async def save_loop(self):
        """Write the book at most every 2 s (GCS takes about one write a second per object)."""
        loop = asyncio.get_running_loop()
        while True:
            await asyncio.sleep(2)
            if self.dirty:
                self.dirty = False
                text = json.dumps(self.book.to_json(), separators=(",", ":"))
                try:
                    await loop.run_in_executor(None, self.store.write, self.file, text)
                except Exception as e:
                    self.dirty = True; self.log(f"{self.name}: book not saved:", e)

    # ---------- documents ----------

    def phase(self):
        """"prematch" from the game's announcement (the runner's board with "prematch") until its
        first move comes, then "live"; None when no market is open. A game that wasn't announced
        (the runner's window off) is pre-match until day 2. The page's simple bets close after
        pre-match; the API and the order book never do."""
        m = self.book.market
        if not m or m["status"] != "open":
            return None
        bd = self.board or {}
        if str(bd.get("game")) != str(m.get("game")) or bd.get("over"):
            return "live"
        if m.get("announced"):
            return "prematch" if bd.get("prematch") else "live"
        return "prematch" if (bd.get("day") or 1) <= 1 else "live"

    def model_odds(self):
        """The House's win model's odds for each outcome, as it last read the board (or None)."""
        m = self.book.market
        if not m or not m.get("model"):
            return None
        return [{"outcome_id": o["id"], "name": o["name"], "p": m["model"].get(o["key"], 0.0)} for o in m["outcomes"]]

    def state(self):
        b = self.book
        m = b.market
        game = m and m.get("game")
        m_ = b.market
        extra = {"book": b.public_book(), "phase": self.phase(), "model": self.model_odds(),
                 "starts_at": m_.get("starts_at") if m_ and m_.get("announced") else None} if b.book_on else {}
        return {**extra, "spectate_state": "MONITORING_GAME" if m and m["status"] == "open" else "WAITING",
                "game": {"game_id": str(game), "game_url": self.page} if game is not None else None,
                "market": b.public_market() if m and (m["status"] == "open" or m.get("resolved_at")) else None,
                "trades": b.trades, "stats": stats(self.board) if self.board else None,
                "last_result": b.last_result, "updated_at": self.updated_at}

    # ---------- the socket ----------

    async def broadcast(self, msg, only=None):
        text = json.dumps(msg)
        for ws, uid in list(self.clients.items()):
            if only is not None and uid != only:
                continue
            try:
                await ws.send_str(text)
            except Exception:
                self.clients.pop(ws, None)


# ---------- routes ----------

def _token(r):
    h = r.headers.get("Authorization", "")
    if h.startswith("Bearer "):
        return h[7:].strip()
    return r.query.get("key")


def _json(doc, status=200):
    return web.json_response(doc, status=status, headers={"Cache-Control": "no-store"})


def _sign(secret, text):
    return hmac.new(secret.encode(), text.encode(), hashlib.sha256).hexdigest()[:32]


def routes(app, market, log=print, prefix="/market", target=None):
    """PREFIX/v1/... (Battleground's routes). The main market (target None) also serves
    /market/auth/... (Twitch sign-in), which signs in to app["markets"][to] for ?to=NAME; another
    market (target, e.g. "preview") is reached that way, with its own accounts and gold."""
    markets = app.setdefault("markets", {})
    markets[target or "main"] = market
    if target is None:
        app["market"] = market
    P = prefix + "/v1"
    secret_set = bool(os.environ.get("MARKET_SECRET"))
    secret = os.environ.get("MARKET_SECRET") or app.get("market_secret") or secrets.token_hex(16)
    app["market_secret"] = secret   # one signing key for every market's sign-in
    tw_id, tw_secret = os.environ.get("TWITCH_CLIENT_ID"), os.environ.get("TWITCH_CLIENT_SECRET")
    dev_login = os.environ.get("MARKET_DEV_LOGIN") == "1"

    def auth(r):
        return market.book.who(_token(r))

    def session_user(r):
        w = auth(r)
        return w[0] if w and w[1] == "session" else None

    async def state(r):
        return _json(market.state())

    async def health(r):
        return _json({"box_alive": True, "state_updated_at": market.updated_at, "open_orders": market.book.open_orders()})

    async def leaderboard(r):
        return _json(market.book.gold_board())

    async def profit(r):
        return _json(market.book.profit_board())

    async def results(r):
        return _json({"games": market.book.results, "updated_at": market.updated_at})

    async def me(r):
        w = auth(r)
        if not w:
            return _json({"error": "a key or a session is needed"}, 401)
        return _json(market.book.me(w[0]))

    async def post_order(r):
        rec = market.book.token_record(_token(r))
        w = (rec["user"], rec["kind"]) if rec else None
        if not w:
            return _json({"error": "a key or a session is needed"}, 401)
        try:
            body = await r.json()
        except Exception:
            return _json({"error": "a JSON body is needed"}, 400)
        if not isinstance(body, dict):
            return _json({"error": "a JSON object is needed"}, 400)
        async with market.lock:
            order, status = market.book.place(w[0], body, "api" if w[1] in ("key", "grant") else "web",
                                              via_agent=rec.get("name") if w[1] == "grant" else None)
        if status == 200:
            if order.get("status") in ("filled", "open", "partial") and not order.get("dry_run"):
                await market.changed()
            await market.broadcast({"type": "order", "order": order}, only=w[0])
        return _json(order, status)

    async def cancel_order(r):
        w = auth(r)
        if not w:
            return _json({"error": "a key or a session is needed"}, 401)
        async with market.lock:
            try:
                o = market.book.cancel_order(w[0], r.match_info["oid"])
            except OrderError as e:
                return _json({"error": str(e)}, 404 if "no open order" in str(e) else 429)
        await market.changed()
        await market.broadcast({"type": "order", "order": o}, only=w[0])
        return _json(o)

    async def book(r):
        return _json({**(market.book.public_book() or {"market_id": None, "outcomes": []}), "updated_at": market.updated_at})

    async def list_orders(r):
        w = auth(r)
        if not w:
            return _json({"error": "a key or a session is needed"}, 401)
        try:
            n = max(1, min(ORDERS_KEPT, int(r.query.get("limit", 20))))
        except ValueError:
            n = 20
        return _json({"orders": market.book.orders.get(w[0], [])[:n]})

    async def get_order(r):
        w = auth(r)
        if not w:
            return _json({"error": "a key or a session is needed"}, 401)
        o = market.book.order(w[0], r.match_info["oid"])
        return _json(o) if o else _json({"error": "no such order"}, 404)

    async def new_key(r):
        w = auth(r)
        if not w or w[1] != "session":
            return _json({"error": "sign in on the page to make a key"}, 401)
        tok = market.book.new_token(w[0], "key")
        await market.changed()
        return _json({"key": tok, "note": "Shown once. Making a new key replaces this one (not your agents' keys)."})

    async def list_grants(r):
        uid = session_user(r)
        if uid is None:
            return _json({"error": "sign in on the page to see your agents"}, 401)
        return _json({"grants": market.book.grants(uid)})

    async def revoke_grant(r):
        uid = session_user(r)
        if uid is None:
            return _json({"error": "sign in on the page to revoke an agent"}, 401)
        async with market.lock:
            ok = market.book.revoke_grant(uid, r.match_info["gid"])
        if not ok:
            return _json({"error": "no such agent"}, 404)
        market.dirty = True
        return _json({"ok": True})

    async def logout(r):
        tok = _token(r)
        if tok and tok.startswith("sess_"):
            market.book.drop_token(tok); await market.changed()
        return _json({"ok": True})

    async def stream(r):
        ws = web.WebSocketResponse(heartbeat=30)
        await ws.prepare(r)
        ld = r.app.get("leader")
        if ld is not None and not ld.may_write():   # a deposed relay (server/lease.py): reconnect to the current one
            await ws.send_str(json.dumps({"type": "reconnect"}))
            await ws.close(code=1012, message=b"reconnect")
            return ws
        w = auth(r)
        market.clients[ws] = w[0] if w else None
        mine = [market.book._public_order(o) for o in (market.book.market or {}).get("resting") or [] if w and o["user"] == w[0]]
        await ws.send_str(json.dumps({"type": "hello", "state": market.state(), "state_updated_at": market.updated_at,
                                      "box_alive": True, "keyed": bool(w), "open_orders": mine}))
        try:
            async for msg in ws:
                if msg.type == WSMsgType.TEXT:
                    try:
                        if json.loads(msg.data).get("type") == "ping":
                            await ws.send_str(json.dumps({"type": "pong"}))
                    except Exception:
                        pass
        finally:
            market.clients.pop(ws, None)
        return ws

    # ---------- Twitch sign-in ----------

    def origin(r):
        o = os.environ.get("MARKET_ORIGIN")
        if o:
            return o.rstrip("/")
        proto = r.headers.get("X-Forwarded-Proto", r.scheme)
        return f"{proto}://{r.host}"

    async def twitch_start(r):
        if not (tw_id and tw_secret):
            return web.Response(status=503, text="Twitch sign-in isn't set up on this server.")
        to = r.query.get("to") if r.query.get("to") in markets else "main"
        nonce = f"{int(time.time())}.{secrets.token_hex(8)}.{to}"
        state_ = f"{nonce}.{_sign(secret, nonce)}"
        q = urllib.parse.urlencode({"client_id": tw_id, "redirect_uri": origin(r) + "/market/auth/twitch/callback",
                                    "response_type": "code", "scope": "", "state": state_})
        raise web.HTTPFound("https://id.twitch.tv/oauth2/authorize?" + q)

    async def twitch_callback(r):
        st = r.query.get("state", "")
        parts = st.rsplit(".", 1)
        ok = len(parts) == 2 and hmac.compare_digest(_sign(secret, parts[0]), parts[1])
        try:
            ok = ok and time.time() - int(parts[0].split(".")[0]) < 600
        except ValueError:
            ok = False
        to = parts[0].split(".")[-1] if ok and parts[0].count(".") == 2 else "main"
        mk = markets.get(to, market)
        back = market.page + ("" if to == "main" else f"?market={to}")
        if not ok or not r.query.get("code"):
            raise web.HTTPFound(back + "#market_error=signin")
        async with ClientSession(timeout=ClientTimeout(total=15)) as http:
            async with http.post("https://id.twitch.tv/oauth2/token", data={
                    "client_id": tw_id, "client_secret": tw_secret, "code": r.query["code"],
                    "grant_type": "authorization_code", "redirect_uri": origin(r) + "/market/auth/twitch/callback"}) as resp:
                tok = await resp.json() if resp.status == 200 else None
            if not tok or "access_token" not in tok:
                raise web.HTTPFound(back + "#market_error=signin")
            async with http.get("https://api.twitch.tv/helix/users", headers={
                    "Authorization": f"Bearer {tok['access_token']}", "Client-Id": tw_id}) as resp:
                users = (await resp.json()).get("data") if resp.status == 200 else None
        if not users:
            raise web.HTTPFound(back + "#market_error=signin")
        u = users[0]
        async with mk.lock:
            uid = mk.book.account_for_twitch(u["id"], u.get("display_name") or u.get("login"))
            sess = mk.book.new_token(uid, "session")
        await mk.changed()
        log(f"{mk.name}: {u.get('login')} signed in (account {uid})")
        raise web.HTTPFound(back + "#market_session=" + sess)

    async def dev_signin(r):
        """Local testing only (MARKET_DEV_LOGIN=1): sign in as ?name=..."""
        name = (r.query.get("name") or "tester")[:25]
        mk = markets.get(r.query.get("to") or "main", market)
        async with mk.lock:
            uid = mk.book.account_for_twitch("dev:" + name, name)
            sess = mk.book.new_token(uid, "session")
        await mk.changed()
        back = r.query.get("back") or market.page
        raise web.HTTPFound(back + "#market_session=" + sess)

    app.router.add_get(P + "/state", state)
    app.router.add_get(P + "/health", health)
    app.router.add_get(P + "/leaderboard", leaderboard)
    app.router.add_get(P + "/leaderboard/profit", profit)
    app.router.add_get(P + "/results", results)
    app.router.add_get(P + "/me", me)
    app.router.add_post(P + "/orders", post_order)
    app.router.add_get(P + "/orders", list_orders)
    app.router.add_get(P + "/orders/{oid}", get_order)
    app.router.add_post(P + "/key", new_key)
    app.router.add_get(P + "/grants", list_grants)
    app.router.add_delete(P + "/grants/{gid}", revoke_grant)
    app.router.add_route("OPTIONS", P + "/grants", lambda r: web.Response(status=204))
    app.router.add_route("OPTIONS", P + "/grants/{gid}", lambda r: web.Response(status=204))
    app.router.add_post(P + "/logout", logout)
    app.router.add_get(P + "/stream", stream)
    for path in (P + "/orders", P + "/key", P + "/logout", P + "/me"):
        app.router.add_route("OPTIONS", path, lambda r: web.Response(status=204))
    if market.book.book_on:
        app.router.add_get(P + "/book", book)
        app.router.add_delete(P + "/orders/{oid}", cancel_order)
        app.router.add_post(P + "/orders/{oid}/cancel", cancel_order)
        app.router.add_route("OPTIONS", P + "/orders/{oid}", lambda r: web.Response(status=204))
        app.router.add_route("OPTIONS", P + "/orders/{oid}/cancel", lambda r: web.Response(status=204))
    if secret_set:
        # Testing without Twitch: a session for "qa-NAME", for a bearer token derived from
        # MARKET_SECRET (only the deployer can make it). Test accounts are left off the leaderboards
        # and results.
        async def test_signin(r):
            want = _sign(secret, "preview-test-signin")
            if not hmac.compare_digest(_token(r) or "", want):
                return _json({"error": "no"}, 403)
            name = "qa-" + "".join(ch for ch in (r.query.get("name") or "tester") if ch.isalnum())[:20]
            async with market.lock:
                uid = market.book.account_for_twitch("qa:" + name, name)
                market.book.accounts[uid]["hidden"] = True
                sess = market.book.new_token(uid, "session")
            await market.changed()
            return _json({"session": sess, "user_id": uid})
        app.router.add_post(prefix + "/auth/test", test_signin)
    if target is not None:
        return

    # ---------- agents: sign-in by code (docs/market.md "Agents") ----------

    def client_ip(r):
        return (r.headers.get("X-Forwarded-For") or r.remote or "").split(",")[0].strip()

    async def agent_start(r):
        try:
            body = await r.json()
        except Exception:
            body = None
        if not isinstance(body, dict):
            return _json({"error": "a JSON object is needed"}, 400)
        q, err = market.agents.start(body.get("name"), client_ip(r))
        if err:
            return _json({"error": err[1]}, err[0])
        url = market.page + ("&" if "?" in market.page else "?") + "code=" + q["user_code"]
        log(f"market: agent sign-in started for {q['name']!r}")
        return _json({"device_code": q["device_code"], "user_code": q["user_code"], "verification_url": url,
                      "verification_uri": url, "interval": q["interval"], "expires_in": DEVICE_TTL})

    async def agent_token(r):
        try:
            body = await r.json()
        except Exception:
            body = None
        dc = body.get("device_code") if isinstance(body, dict) else None
        status, q = market.agents.poll(dc)
        if status != "approved":
            return _json({"error": status}, 400)
        async with market.lock:
            if q["user"] not in market.book.accounts:
                return _json({"error": "access_denied"}, 400)
            try:
                tok, g = market.book.new_grant(q["user"], q["name"])
            except OrderError as e:
                return _json({"error": "access_denied", "error_description": str(e)}, 400)
        market.dirty = True
        log(f"market: account {q['user']} approved agent {q['name']!r} ({g['id']})")
        return _json({"key": tok, "name": q["name"], "grant_id": g["id"],
                      "user": {"user_id": q["user"], "username": market.book.accounts[q["user"]]["username"]}})

    async def agent_request(r):
        if session_user(r) is None:
            return _json({"error": "sign in on the page first"}, 401)
        q = market.agents.lookup(r.query.get("code"))
        if not q:
            return _json({"error": "no sign-in waiting with that code (it may have expired)"}, 404)
        return _json({"name": q["name"], "user_code": q["user_code"],
                      "expires_in": max(0, int(q["expires_at"] - market.agents.clock()))})

    async def agent_approve(r):
        uid = session_user(r)
        if uid is None:
            return _json({"error": "sign in on the page first"}, 401)
        try:
            body = await r.json()
        except Exception:
            body = None
        if not isinstance(body, dict) or not isinstance(body.get("approve"), bool):
            return _json({"error": "send {code, approve: true or false}"}, 400)
        if body["approve"] and len(market.book.grants(uid)) >= GRANTS_MAX:
            return _json({"error": f"at most {GRANTS_MAX} agents per account: revoke one first"}, 409)
        q = market.agents.decide(body.get("code"), uid, body["approve"])
        if not q:
            return _json({"error": "no sign-in waiting with that code (it may have expired)"}, 404)
        return _json({"ok": True, "name": q["name"], "approved": body["approve"]})

    app.router.add_post("/market/agent/start", agent_start)
    app.router.add_post("/market/agent/token", agent_token)
    app.router.add_get("/market/agent/request", agent_request)
    app.router.add_post("/market/agent/approve", agent_approve)
    for path in ("/market/agent/start", "/market/agent/token", "/market/agent/request", "/market/agent/approve"):
        app.router.add_route("OPTIONS", path, lambda r: web.Response(status=204))

    if secret_set:
        # Operator-made bot accounts (a model desk's): find or make "NAME" (is_bot, labeled) and
        # hand back a fresh key, for a bearer token derived from MARKET_SECRET (tools/market_admin.py).
        async def admin_bots(r):
            if not hmac.compare_digest(_token(r) or "", _sign(secret, "admin")):
                return _json({"error": "no"}, 403)
            try:
                body = await r.json()
            except Exception:
                body = None
            if not isinstance(body, dict):
                return _json({"error": "a JSON object is needed"}, 400)
            try:
                name, label = plain_text(body.get("name"), 25), plain_text(body.get("label"), 40)
            except ValueError:
                name = None
            if not name:
                return _json({"error": "name: 1-25 characters; label: at most 40"}, 400)
            async with market.lock:
                if body.get("relabel"):   # an account that exists: only its label, its key stays
                    uid = market.book.twitch.get("bot:" + name.lower())
                    if uid is None or not label:
                        return _json({"error": "relabel: an existing bot's name and a label"}, 400)
                    market.book.account_for_bot(name, label)
                    tok = None
                else:
                    uid = market.book.account_for_bot(name, label)
                    tok = market.book.new_token(uid, "key")
            await market.changed()
            if tok is None:
                log(f"market: bot account {name!r} (account {uid}) relabeled {label!r}")
                return _json({"user_id": uid, "username": name, "label": label})
            log(f"market: bot account {name!r} (account {uid}) got a new key")
            a = market.book.accounts[uid]
            return _json({"key": tok, "user_id": uid, "username": a["username"], "label": a.get("label"),
                          "balance": a["balance"]})
        app.router.add_post("/market/admin/bots", admin_bots)

        # Keep an account off the leaderboards and results lists (it still bets): {user_id, hidden}.
        async def admin_hide(r):
            if not hmac.compare_digest(_token(r) or "", _sign(secret, "admin")):
                return _json({"error": "no"}, 403)
            try:
                body = await r.json()
                uid, hide = int(body["user_id"]), bool(body.get("hidden", True))
            except Exception:
                return _json({"error": "{user_id, hidden} is needed"}, 400)
            async with market.lock:
                a = market.book.accounts.get(uid)
                if not a or uid == HOUSE_ID:
                    return _json({"error": "no such account"}, 404)
                if hide:
                    a["hidden"] = True
                else:
                    a.pop("hidden", None)
            await market.changed()
            log(f"market: account {uid} hidden={hide}")
            return _json({"user_id": uid, "username": a["username"], "hidden": hide})
        app.router.add_post("/market/admin/hide", admin_hide)

        # Set operator bot accounts' gold, e.g. to restart the model desk's standings: {user_ids, gold}.
        # Bots only; open positions are left alone and pay out as usual.
        async def admin_gold(r):
            if not hmac.compare_digest(_token(r) or "", _sign(secret, "admin")):
                return _json({"error": "no"}, 403)
            try:
                body = await r.json()
                uids, gold = [int(u) for u in body["user_ids"]], float(body["gold"])
                assert uids and 0 <= gold <= 1e6
            except Exception:
                return _json({"error": "{user_ids: [...], gold: 0..1000000} is needed"}, 400)
            async with market.lock:
                accts = [market.book.accounts.get(u) for u in uids]
                if any(not a or not a.get("is_bot") or a["user_id"] == HOUSE_ID for a in accts):
                    return _json({"error": "bot accounts only"}, 404)
                for a in accts:
                    a["balance"] = gold
            await market.changed()
            log(f"market: gold set to {gold:.0f} for accounts {uids}")
            return _json({"user_ids": uids, "gold": gold})
        app.router.add_post("/market/admin/gold", admin_gold)

        # Set the open game's opening price (the model desk's median estimate): {market_id, probs:
        # {outcome_id: p}, by, seats}. Refused once the board has moved; the House then reprices
        # toward its win model each turn as usual.
        async def admin_open(r):
            if not hmac.compare_digest(_token(r) or "", _sign(secret, "admin")):
                return _json({"error": "no"}, 403)
            try:
                body = await r.json()
                mid, probs = int(body["market_id"]), dict(body["probs"])
            except Exception:
                return _json({"error": "{market_id, probs: {outcome_id: p}} is needed"}, 400)
            async with market.lock:
                try:
                    opened = market.book.house_open(mid, {str(k): v for k, v in probs.items()},
                                                    by=body.get("by") or "desks", seats=body.get("seats"))
                except OrderError as e:
                    return _json({"error": str(e)}, 409)
            await market.changed()
            log(f"market {mid}: opened at the {opened['by']}' estimate {opened['p']}")
            return _json({"market_id": mid, "opened": opened, "prices": market.book.public_market()["outcomes"]})
        app.router.add_post("/market/admin/open", admin_open)

    app.router.add_get("/market/auth/twitch", twitch_start)
    app.router.add_get("/market/auth/twitch/callback", twitch_callback)
    if dev_login:
        app.router.add_get("/market/auth/dev", dev_signin)
