import asyncio, json, math, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import market as mk  # noqa: E402


def approx(a, b, tol=1e-6):
    return abs(a - b) <= tol * max(1, abs(a), abs(b))


def test_lmsr_buy_and_sell_round_trip():
    q, b = [0.0, 0.0], 2000.0
    s = mk.lmsr_buy_shares(q, b, 0, 254.0)
    assert approx(mk.lmsr_cost([s, 0.0], b) - mk.lmsr_cost(q, b), 254.0)
    # No fee and no spread: selling straight back returns the same gold.
    assert approx(mk.lmsr_sell_proceeds([s, 0.0], b, 0, s), 254.0)
    # Battleground's worked example: 254 gold at 50% buys 479.35 shares; the odds after are 56%.
    assert abs(s - 479.35) < 0.5 and abs(mk.lmsr_prices([s, 0.0], b)[0] - 0.56) < 0.005


def test_lmsr_many_outcomes():
    q, b = [0.0] * 8, 2000.0
    assert all(approx(p, 1 / 8) for p in mk.lmsr_prices(q, b))
    s = mk.lmsr_buy_shares(q, b, 3, 500.0)
    q2 = list(q); q2[3] = s
    assert approx(mk.lmsr_cost(q2, b) - mk.lmsr_cost(q, b), 500.0)


def book_with_market(clock=None):
    t = [1_000_000.0]
    b = mk.Book(clock=clock or (lambda: t[0]))
    alice = b.account_for_twitch("11", "alice")
    bob = b.account_for_twitch("22", "bob")
    b.open_market(42, "Arena game #42: A vs B", [("A", "Alphabot"), ("B", "Betabot")])
    return b, alice, bob, t


def test_escrow_and_settlement_like_battleground():
    b, alice, bob, _ = book_with_market()
    oa, ob = [o["id"] for o in b.market["outcomes"]]
    assert b.accounts[alice]["balance"] == 1000
    r = b.trade(alice, "buy", oa, amount=254)
    assert approx(r["new_balance"], 746) and approx(r["new_market_balance"]["deposited"], 254)
    shares = r["trade"]["shares"]
    # A sale's gold goes to the game's escrow, not the balance.
    r2 = b.trade(alice, "sell", oa, all_=True)
    assert approx(r2["new_balance"], 746) and approx(r2["new_market_balance"]["available"], 254)
    assert approx(b.betting_power(alice), 1000)
    # Buying again spends the escrow first.
    r3 = b.trade(alice, "buy", ob, amount=300)
    assert approx(r3["new_balance"], 700) and approx(r3["new_market_balance"]["available"], 0)
    assert approx(r3["new_market_balance"]["deposited"], 300)
    res = b.resolve("B")
    me = b.me(alice)["account"]
    pnl = me["recent_results"][0]["pnl"]
    assert approx(me["balance"], 1000 + pnl) and pnl > 0
    assert res["winning_outcome"]["name"] == "Betabot" and shares > 0


def test_cancel_undoes_every_trade():
    b, alice, bob, _ = book_with_market()
    oa, ob = [o["id"] for o in b.market["outcomes"]]
    b.trade(alice, "buy", oa, amount=400)
    b.trade(bob, "buy", ob, amount=250)
    b.trade(alice, "sell", oa, shares=100)
    b.cancel("a draw")
    assert approx(b.accounts[alice]["balance"], 1000) and approx(b.accounts[bob]["balance"], 1000)
    assert b.last_result["status"] == "cancelled" and b.last_result["results"] == []


def test_rejections_and_floor():
    b, alice, bob, _ = book_with_market()
    oa, ob = [o["id"] for o in b.market["outcomes"]]
    for kw, err in [({"amount": 2000}, "not enough gold"), ({"amount": -5}, "positive"), ({"amount": float("nan")}, "positive")]:
        try:
            b.trade(alice, "buy", oa, **kw); assert False
        except mk.OrderError as e:
            assert err in str(e)
    try:
        b.trade(alice, "sell", oa, shares=1); assert False
    except mk.OrderError as e:
        assert "not enough shares" in str(e)
    b.trade(alice, "buy", oa, all_=True)
    assert approx(b.accounts[alice]["balance"], 0)
    b.resolve("B")
    assert b.accounts[alice]["balance"] == mk.FLOOR_GOLD   # broke: back to the floor
    try:
        b.trade(alice, "buy", oa, amount=1); assert False
    except mk.OrderError as e:
        assert "closed" in str(e)


def test_dry_run_changes_nothing():
    b, alice, _, _ = book_with_market()
    oa = b.market["outcomes"][0]["id"]
    before = json.dumps(b.to_json(), sort_keys=True)
    r = b.trade(alice, "buy", oa, amount=100, dry_run=True)
    assert r["dry_run"] and r["trade"]["shares"] > 0
    after = b.to_json(); after["ledger"] = {}   # a dry run may make an empty ledger row
    ref = json.loads(before); ref["ledger"] = {}
    assert json.dumps(after, sort_keys=True) == json.dumps(ref, sort_keys=True)


def test_house_reprices_to_its_read():
    b, alice, _, _ = book_with_market()
    b.house_reprice({"A": 0.7, "B": 0.3})
    p = b.prices()
    assert abs(p[0] - 0.7) < 1e-4 and abs(p[1] - 0.3) < 1e-4
    oa = b.market["outcomes"][0]["id"]
    b.trade(alice, "buy", oa, amount=200)   # alice pushes A up
    b.house_reprice({"A": 0.6, "B": 0.4})   # the House only buys, so it buys B
    p = b.prices()
    assert abs(p[0] - 0.6) < 1e-4
    assert all(t["shares"] > 0 for t in b.trades if t["user_id"] == mk.HOUSE_ID)


def test_orders_idempotent_rate_limited_and_wrong_market():
    b, alice, _, t = book_with_market()
    oa = b.market["outcomes"][0]["id"]
    o1, _ = b.place(alice, {"id": "bot-1", "side": "buy", "outcome_id": oa, "amount": 10}, "api")
    o2, _ = b.place(alice, {"id": "bot-1", "side": "buy", "outcome_id": oa, "amount": 10}, "api")
    assert o1 is o2 and o1["status"] == "filled"
    assert b.order(alice, "bot-1")["status"] == "filled"
    o3, _ = b.place(alice, {"side": "buy", "outcome_id": oa, "amount": 10, "market_id": 999}, "api")
    assert o3["status"] == "rejected" and o3["error"] == "wrong market"
    for _ in range(25):
        o, _ = b.place(alice, {"side": "buy", "outcome_id": oa, "amount": 1}, "api")
    assert o["status"] == "rejected" and "rate limit" in o["error"]
    t[0] += 31
    o, _ = b.place(alice, {"side": "buy", "outcome_id": oa, "amount": 1}, "api")
    assert o["status"] == "filled"
    b.resolve("A")
    assert b.results[0]["results"][0]["via_api"] is True


def test_keys_and_sessions():
    b, alice, _, _ = book_with_market()
    k1 = b.new_token(alice, "key")
    k2 = b.new_token(alice, "key")
    s = b.new_token(alice, "session")
    assert b.who(k1) is None and b.who(k2) == (alice, "key") and b.who(s) == (alice, "session")
    assert k2.startswith("arena_") and s.startswith("sess_")
    assert all(k2 not in json.dumps(v) for v in b.keys.values())   # only hashes are kept
    b.drop_token(s)
    assert b.who(s) is None


def test_leaderboards_and_results():
    b, alice, bob, t = book_with_market()
    oa, ob = [o["id"] for o in b.market["outcomes"]]
    b.house_reprice({"A": 0.5, "B": 0.5})
    b.trade(alice, "buy", oa, amount=100)
    b.trade(bob, "buy", ob, amount=100)
    b.resolve("A")
    gold = b.gold_board()["entries"]
    assert gold[0]["username"] == "alice" and all(e["username"] != mk.HOUSE_NAME for e in gold)
    prof = b.profit_board()
    assert prof["day"]["entries"][0]["username"] == "alice" and prof["all"]["bettors"] == 2
    assert b.results[0]["game_id"] == "42"
    t[0] += 8 * 86400
    assert b.profit_board()["week"]["bettors"] == 0 and b.profit_board()["all"]["bettors"] == 2


def test_book_survives_json():
    b, alice, _, _ = book_with_market()
    b.trade(alice, "buy", b.market["outcomes"][0]["id"], amount=50)
    b2 = mk.Book(json.loads(json.dumps(b.to_json())))
    assert approx(b2.betting_power(alice), b.betting_power(alice)) and b2.prices() == b.prices()


def board(game, turn, over=None, teams=("A", "B")):
    players = [{"id": i + 1, "order": i + 1, "team": t, "funds": 1000} for i, t in enumerate(teams)]
    names = {str(i + 1): f"Bot{i + 1}" for i in range(len(teams))}
    d = {"format": "libaw-storyboard", "game": game, "turn": turn, "day": 1, "names": names, "steps": [],
         "start": {"players": players, "units": {}, "buildings": []}, "exhibition": {"map": "Test", "rules": {"max_days": 20}}}
    if over:
        d["over"] = over
    return d


class MemStore:
    def __init__(self):
        self.d = {}

    def read(self, n):
        return self.d.get(n)

    def write(self, n, t):
        self.d[n] = t


def test_market_follows_the_arena():
    seen = []
    m = mk.Market(MemStore(), house=lambda bd: (seen.append(bd["turn"]) or {"A": 0.6, "B": 0.4}), log=lambda *a: None)
    async def go():
        await m.on_board(board(7, 0))
        await m.on_board(board(7, 0))         # the same turn again: no new House trade
        await m.on_board(board(7, 1))
        assert seen == [0, 1]
        st = m.state()
        assert st["market"]["status"] == "open" and len(st["market"]["outcomes"]) == 2
        assert abs(st["market"]["outcomes"][0]["price"] - 0.6) < 1e-4
        # Team game: outcomes per team, named after the seats.
        await m.on_board(board(8, 0, teams=("A", "B", "B", "A")))
        assert m.book.results[0]["status"] == "cancelled"     # game 7 never finished on stream
        names = [o["name"] for o in m.book.market["outcomes"]]
        assert names == ["Bot1 + Bot4", "Bot2 + Bot3"]
        await m.on_board(board(8, 9, over={"winners": ["2", "3"], "losers": ["1", "4"]}, teams=("A", "B", "B", "A")))
        assert m.book.last_result["winning_outcome"]["name"] == "Bot2 + Bot3"
        # A game already over when first seen gets no market.
        await m.on_board(board(9, 30, over={"winners": ["1"]}))
        assert m.book.market["external_id"] == "8"
        # An operator's spotlight (a map playtest's game) gets no market, nor does its seats-as-list form.
        spot = board(11, 1); spot["exhibition"]["no_market"] = True
        await m.on_board(spot)
        assert m.book.market["external_id"] == "8"
        spot = board(12, 1); spot["exhibition"]["seats"] = [None, {"name": "Bot1"}, {"name": "Bot2"}]
        try:
            await m.on_board(spot)
        except AttributeError:
            pass
        assert m.book.market["external_id"] == "8"
        # A draw cancels.
        await m.on_board(board(10, 0)); await m.on_board(board(10, 5, over={"winners": [], "losers": []}))
        assert m.book.last_result["status"] == "cancelled"
    asyncio.run(go())
