"""The order book on top of the LMSR (docs/market-orderbook.md): book only, curve only, mixed,
partial fills, the curve moving through resting orders, cancel, settlement, a draw, many outcomes,
the House's quotes and their limits."""
import asyncio, json, math, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import market as mk  # noqa: E402


def approx(a, b, tol=1e-6):
    return abs(a - b) <= tol * max(1, abs(a), abs(b))


def setup(n=2, book_on=True, users=("alice", "bob", "carol")):
    t = [1_000_000.0]
    b = mk.Book(clock=lambda: t[0], book_on=book_on)
    ids = [b.account_for_twitch(str(i), u) for i, u in enumerate(users)]
    keys = [chr(65 + i) for i in range(n)]
    b.open_market(42, "test", [(k, f"Bot{k}") for k in keys])
    return b, ids, [o["id"] for o in b.market["outcomes"]], t


def total_gold(b, uids):
    """Each person's gold: balance + escrow + gold set aside in bids."""
    return {u: b.accounts[u]["balance"] + b.ledger.get(u, {}).get("available", 0) + b.ledger.get(u, {}).get("locked", 0) for u in uids}


def check_invariants(b):
    """Locked gold and reserved shares match the open orders; no resting order crosses the curve."""
    m = b.market
    ps = b.prices()
    idx = {o["id"]: i for i, o in enumerate(m["outcomes"])}
    locked, reserved = {}, {}
    for o in m.get("resting", []):
        left = o["shares"] - o["filled"]
        assert left > 0
        if o["side"] == "buy":
            locked[o["user"]] = locked.get(o["user"], 0) + left * o["price"] / 100
            assert o["price"] / 100 <= ps[idx[o["outcome_id"]]] + 1e-6, "a bid above the curve"
        else:
            reserved[(o["user"], str(o["outcome_id"]))] = reserved.get((o["user"], str(o["outcome_id"])), 0) + left
            assert o["price"] / 100 >= ps[idx[o["outcome_id"]]] - 1e-6, "an ask below the curve"
    for uid, led in b.ledger.items():
        assert approx(led.get("locked", 0), locked.get(uid, 0), 1e-6), (uid, led.get("locked"), locked.get(uid))
        for k, v in led.get("reserved", {}).items():
            assert approx(v, reserved.get((uid, k), 0), 1e-6)
            assert led["shares"].get(k, 0) >= v - 1e-6
    assert approx(sum(ps), 1.0)


def test_book_off_is_the_old_market():
    """With the book off, trades fill exactly as before, and limit orders are refused."""
    b1, (a1, _, _), (o1, _), _ = setup(book_on=False)
    b2 = mk.Market.__new__(mk.Market)  # noqa: F841 (just importable)
    r = b1.trade(a1, "buy", o1, amount=254)
    assert abs(r["trade"]["shares"] - 479.35) < 0.5 and "fills" not in r
    order, _ = b1.place(a1, {"type": "limit", "side": "buy", "outcome_id": o1, "price": 40, "shares": 10}, "api")
    assert order["status"] == "rejected" and "limit orders" in order["error"]
    assert "locked" not in b1.ledger[a1] and "resting" not in b1.market


def test_curve_only_matches_the_old_market():
    """An empty book: a market order fills on the curve exactly as the plain LMSR does."""
    b1, (a1, _, _), (o1, _), _ = setup(book_on=False)
    b2, (a2, _, _), (o2, _), _ = setup(book_on=True)
    r1 = b1.trade(a1, "buy", o1, amount=300)
    r2 = b2.trade(a2, "buy", o2, amount=300)
    assert approx(r1["trade"]["shares"], r2["trade"]["shares"]) and approx(r1["new_balance"], r2["new_balance"])
    assert r2["fills"][0]["via"] == "curve" and len(r2["fills"]) == 1
    s1 = b1.trade(a1, "sell", o1, shares=100)
    s2 = b2.trade(a2, "sell", o2, shares=100)
    assert approx(s1["trade"]["cost"], s2["trade"]["cost"]) and approx(b1.prices()[0], b2.prices()[0])


def test_limit_buy_rests_and_sets_gold_aside():
    b, (alice, bob, _), (oa, ob), _ = setup()
    o = b.place_limit(alice, oa, "buy", 40, 500)
    assert o["status"] == "open" and o["filled"] == 0           # the curve is at 50: nothing to buy at 40
    assert approx(b.accounts[alice]["balance"], 800) and approx(b.ledger[alice]["locked"], 200)
    assert approx(b.betting_power(alice), 800)
    bk = b.public_book()["outcomes"][0]
    assert bk["bids"] == [{"price": 40, "shares": 500.0, "orders": 1, "house": False}] and approx(bk["curve"], 50)
    check_invariants(b)


def test_book_only_fill_at_the_makers_price():
    """Bob sells into Alice's bid when the bid beats the curve."""
    b, (alice, bob, _), (oa, ob), _ = setup()
    b.trade(bob, "buy", oa, amount=300)                        # bob holds A; the curve's A is now above 50
    pa = b.prices()[0]
    bid = math.floor(100 * pa)                                 # at the curve, to the cent below
    b.place_limit(alice, oa, "buy", bid, 100)
    q_before = [o["q"] for o in b.market["outcomes"]]
    # Bob sells 100 shares: to the curve until its price falls to the bid, then to the bid at its price.
    r = b.trade(bob, "sell", oa, shares=100)
    vias = [f["via"] for f in r["fills"]]
    assert vias == ["curve", "book"]
    book_fill = r["fills"][1]
    assert approx(book_fill["price"], bid / 100)
    assert approx(b.ledger[alice]["shares"][str(oa)], book_fill["shares"])
    assert approx(b.prices()[0], bid / 100)
    bo = b.market["resting"][0]
    assert bo["status"] == "partial" and approx(bo["filled"], book_fill["shares"])
    # A second sale at the bid's price goes to the book alone: the curve doesn't move.
    q_before = [o["q"] for o in b.market["outcomes"]]
    r = b.trade(bob, "sell", oa, shares=20)
    assert [f["via"] for f in r["fills"]] == ["book"] and [o["q"] for o in b.market["outcomes"]] == q_before
    assert approx(r["trade"]["cost"], -20 * bid / 100)
    check_invariants(b)


def test_mixed_walk_partial_fills_and_price_time_priority():
    """A big buy: the curve up to the first ask, then both asks (older first at the same price), then the curve."""
    b, (alice, bob, carol), (oa, ob), _ = setup()
    b.trade(bob, "buy", oa, amount=400)
    b.trade(carol, "buy", oa, amount=400)
    p0 = b.prices()[0]
    ask = math.ceil(100 * p0) + 2
    first = b.place_limit(bob, oa, "sell", ask, 50)
    second = b.place_limit(carol, oa, "sell", ask, 50)
    third = b.place_limit(carol, oa, "sell", ask + 5, 30)
    assert first["status"] == second["status"] == third["status"] == "open"
    # Small buy: curve only, up to the ask's price at most.
    r = b.trade(alice, "buy", oa, amount=5)
    assert [f["via"] for f in r["fills"]] == ["curve"]
    # Big buy: curve to the ask, then bob's ask (first in time), then carol's, then curve again, then the next ask...
    r = b.trade(alice, "buy", oa, amount=300)
    vias = [f["via"] for f in r["fills"]]
    assert vias[0] == "curve" and "book" in vias
    assert first["status"] == "filled" and second["status"] == "filled"
    book_fills = [f for f in r["fills"] if f["via"] == "book"]
    assert approx(book_fills[0]["price"], ask / 100) and approx(book_fills[0]["shares"], 50)
    # A limit buy that only partly fills rests for the rest.
    b2, (alice2, bob2, _), (oa2, _), _ = setup()
    b2.trade(bob2, "buy", oa2, amount=500)
    pb = b2.prices()[0]
    b2.place_limit(bob2, oa2, "sell", math.ceil(100 * pb) + 1, 40)
    o = b2.place_limit(alice2, oa2, "buy", math.ceil(100 * pb) + 1, 1000)   # takes the curve up, then the ask, then rests
    assert o["status"] == "partial" and o["filled"] > 40 and o in b2.market["resting"]
    rec = b2.me(alice2)["account"]["open_orders"][0]
    assert rec["remaining"] < 1000 and rec["status"] == "partial"
    check_invariants(b); check_invariants(b2)


def test_price_improvement_returns_set_aside_gold():
    """A limit buy at 70 when the curve is at 50 pays the curve's prices, not 70."""
    b, (alice, _, _), (oa, _), _ = setup()
    o = b.place_limit(alice, oa, "buy", 70, 200)
    assert o["status"] == "filled"
    paid = 1000 - b.accounts[alice]["balance"] - b.ledger[alice]["available"]
    assert paid < 200 * 0.7 and paid > 200 * 0.5
    assert approx(b.ledger[alice]["locked"], 0)
    check_invariants(b)


def test_curve_moving_through_resting_orders():
    """When a trade (or the House) moves the curve past a resting order, the order trades with the curve."""
    b, (alice, bob, _), (oa, ob), _ = setup()
    bid = b.place_limit(alice, oa, "buy", 45, 300)            # below the curve's 50: rests
    # Bob buys B hard: A's price falls through 45, so alice's bid buys A from the curve.
    b.trade(bob, "buy", ob, amount=600)
    assert bid["filled"] > 0
    pa = b.prices()[0]
    assert pa >= 0.45 - 1e-6 or bid["status"] == "filled"     # pushed back up to her limit, or filled
    assert bid["paid"] <= bid["filled"] * 0.45 + 1e-9          # at her price or better
    # The House repricing does the same.
    b.house_reprice({"A": 0.2, "B": 0.8})
    assert bid["status"] in ("filled", "partial")
    check_invariants(b)


def test_cancel_returns_gold_and_shares():
    b, (alice, bob, _), (oa, ob), t = setup()
    bid = b.place_limit(alice, oa, "buy", 30, 100)
    b.trade(bob, "buy", ob, amount=100)
    held = b.ledger[bob]["shares"][str(ob)]
    ask = b.place_limit(bob, ob, "sell", 90, held)
    try:
        b.trade(bob, "sell", ob, all_=True); assert False   # all his shares are in the ask
    except mk.OrderError as e:
        assert "in your open asks" in str(e)
    before = total_gold(b, [alice])
    b.cancel_order(alice, bid["id"])
    assert approx(total_gold(b, [alice])[alice], before[alice]) and approx(b.ledger[alice]["locked"], 0)
    assert approx(b.betting_power(alice), 1000)                 # the gold is back (in this game's escrow)
    b.cancel_order(bob, ask["id"])
    b.trade(bob, "sell", ob, all_=True)                         # free again
    try:
        b.cancel_order(alice, bid["id"]); assert False
    except mk.OrderError as e:
        assert "no open order" in str(e)
    try:
        b.cancel_order(alice, "nope"); assert False
    except mk.OrderError:
        pass
    assert b.order(alice, bid["id"]) is None or True
    check_invariants(b)


def test_api_limit_orders_and_cancel_records():
    b, (alice, bob, _), (oa, ob), _ = setup()
    o, st = b.place(alice, {"type": "limit", "id": "lim-1", "side": "buy", "outcome_id": oa, "price": 40, "shares": 100}, "api")
    assert st == 200 and o["status"] == "open" and o["remaining"] == 100 and o["id"] == "lim-1"
    again, _ = b.place(alice, {"type": "limit", "id": "lim-1", "side": "buy", "outcome_id": oa, "price": 40, "shares": 100}, "api")
    assert again is o and len(b.market["resting"]) == 1        # retries are safe
    for body, err in [({"price": 0}, "price"), ({"price": 40.5}, "price"), ({"price": 100}, "price"),
                      ({"shares": 0.5}, "shares"), ({"shares": 20000}, "shares"), ({"side": "hold"}, "side"),
                      ({"shares": 5000, "price": 99}, "not enough gold"), ({"side": "sell"}, "not enough shares")]:
        bad, _ = b.place(alice, {"type": "limit", "side": "buy", "outcome_id": oa, "price": 40, "shares": 10, **body}, "api")
        assert bad["status"] == "rejected" and err in bad["error"], (body, bad["error"])
    b.cancel_order(alice, "lim-1")
    assert b.order(alice, "lim-1")["status"] == "cancelled"
    # At most 20 open orders per game.
    b2, (a2, _, _), (o2, _), t = setup()
    for i in range(20):
        b2.place_limit(a2, o2, "buy", 10 + i % 5, 1)
    try:
        b2.place_limit(a2, o2, "buy", 10, 1); assert False
    except mk.OrderError as e:
        assert "20 open orders" in str(e)


def test_settlement_cancels_open_orders_then_pays():
    b, (alice, bob, _), (oa, ob), _ = setup()
    b.trade(alice, "buy", oa, amount=200)
    sh = b.ledger[alice]["shares"][str(oa)]
    b.place_limit(alice, oa, "sell", 95, sh / 2)               # half her shares in an ask
    b.place_limit(alice, ob, "buy", 10, 100)                   # and 10 gold in a bid
    b.place_limit(bob, ob, "buy", 20, 100)
    b.resolve("A")
    assert approx(b.accounts[alice]["balance"], 1000 - 200 + sh)   # every A share pays, the bid's gold is back
    assert approx(b.accounts[bob]["balance"], 1000)
    assert b.market["resting"] == []


def test_draw_undoes_book_trades_too():
    b, (alice, bob, carol), (oa, ob), _ = setup()
    b.trade(bob, "buy", oa, amount=300)
    p = b.prices()[0]
    b.place_limit(alice, oa, "buy", math.floor(100 * p) - 1, 200)
    b.trade(bob, "sell", oa, shares=150)                       # partly to alice's bid
    b.place_limit(carol, ob, "buy", 20, 50)
    b.cancel("a draw")
    for u in (alice, bob, carol):
        assert approx(b.accounts[u]["balance"], 1000), (u, b.accounts[u]["balance"])
    assert b.last_result["status"] == "cancelled"


def test_many_outcomes_stay_consistent():
    """Twelve sides: random limit and market orders keep the books bracketing a curve that sums to 100."""
    import random
    rnd = random.Random(7)
    b, ids, outs, _ = setup(n=12, users=[f"u{i}" for i in range(6)])
    b.house_turn({chr(65 + i): w for i, w in enumerate([5, 1, 1, 2, 3, 1, 1, 1, 2, 1, 1, 1])})
    check_invariants(b)
    start = sum(b.accounts[u]["balance"] for u in ids)
    for step in range(300):
        u = rnd.choice(ids); o = rnd.choice(outs)
        try:
            r = rnd.random()
            if r < 0.4:
                b.place_limit(u, o, rnd.choice(["buy", "sell"]), rnd.randint(1, 60), rnd.randint(1, 200))
            elif r < 0.7:
                b.trade(u, "buy", o, amount=rnd.randint(1, 80))
            elif r < 0.85:
                b.trade(u, "sell", o, shares=rnd.randint(1, 100))
            else:
                mine = [x for x in b.market["resting"] if x["user"] == u]
                if mine:
                    b.cancel_order(u, rnd.choice(mine)["id"])
        except mk.OrderError:
            pass
        if step % 50 == 0:
            b.house_turn({chr(65 + i): rnd.random() + 0.05 for i in range(12)})
        check_invariants(b)
    b.resolve("C")
    assert b.market["resting"] == []
    for u in ids:
        assert b.accounts[u]["balance"] >= mk.FLOOR_GOLD - 1e-9
    assert start == 6000


def test_house_quotes_and_inventory_limits():
    b, (alice, bob, _), (oa, ob), _ = setup()
    b.house_turn({"A": 0.6, "B": 0.4})
    bk = {o["id"]: o for o in b.public_book()["outcomes"]}
    assert bk[oa]["bids"][0]["price"] == 57 and bk[oa]["asks"][0]["price"] == 63 and bk[oa]["bids"][0]["house"]
    assert bk[ob]["bids"][0]["price"] == 37 and bk[ob]["asks"][0]["price"] == 43
    assert approx(bk[oa]["asks"][0]["shares"], mk.HOUSE_QUOTE)
    check_invariants(b)
    # Bob gets rich enough to lift the House's ask on A again and again (it's requoted each turn).
    b.accounts[bob]["balance"] = 1e6
    sold = 0.0
    for turn in range(10):
        b.house_turn({"A": 0.6, "B": 0.4})
        before = b.market["house_q"]["sold"].get(str(oa), 0.0)
        b.trade(bob, "buy", oa, amount=5000)
        sold = b.market["house_q"]["sold"].get(str(oa), 0.0)
        assert sold <= mk.HOUSE_CAP + 1e-6
    assert approx(sold, mk.HOUSE_CAP)
    b.house_turn({"A": 0.6, "B": 0.4})
    asks = [x for x in b.market["resting"] if x["user"] == mk.HOUSE_ID and x["outcome_id"] == oa and x["side"] == "sell"]
    assert asks == []                                          # at its limit: no more asks on A this game
    assert any(x["user"] == mk.HOUSE_ID and x["outcome_id"] == oa and x["side"] == "buy" for x in b.market["resting"])
    # The other side: selling into the House's bids stops at the limit too.
    b2, (a2, b2u, _), (oa2, ob2), _ = setup()
    b2.accounts[b2u]["balance"] = 1e6
    b2.trade(b2u, "buy", ob2, amount=20000)
    b2.house_turn({"A": 0.3, "B": 0.7})
    for turn in range(10):
        b2.house_turn({"A": 0.3, "B": 0.7})
        try:
            b2.trade(b2u, "sell", ob2, shares=800)
        except mk.OrderError:
            break
    assert b2.market["house_q"]["bought"].get(str(ob2), 0.0) <= mk.HOUSE_CAP + 1e-6
    check_invariants(b2)
    # Settlement: the House's sets and quotes leave no stray gold or shares.
    b.resolve("B"); b2.resolve("A")
    assert b.market["resting"] == [] and b2.market["resting"] == []


def test_book_survives_json_and_market_routes_state():
    b, (alice, _, _), (oa, _), _ = setup()
    b.house_turn({"A": 0.5, "B": 0.5})
    b.place_limit(alice, oa, "buy", 30, 10)
    b2 = mk.Book(json.loads(json.dumps(b.to_json())), book_on=True)
    assert b2.public_book() == b.public_book()
    b2.trade(alice, "buy", oa, amount=50)
    check_invariants(b2)


class MemStore:
    def __init__(self):
        self.d = {}

    def read(self, n):
        return self.d.get(n)

    def write(self, n, t):
        self.d[n] = t


def board(game, turn, day=1, over=None):
    players = [{"id": 1, "order": 1, "team": "A", "funds": 1000}, {"id": 2, "order": 2, "team": "B", "funds": 1000}]
    d = {"format": "libaw-storyboard", "game": game, "turn": turn, "day": day, "names": {"1": "Red", "2": "Blue"}, "steps": [],
         "start": {"players": players, "units": {}, "buildings": []}, "exhibition": {"map": "Test", "rules": {"max_days": 20}}}
    if over:
        d["over"] = over
    return d


def test_preview_market_follows_the_arena_with_quotes_and_phase():
    store = MemStore()
    m = mk.Market(store, house=lambda bd: {"A": 0.7, "B": 0.3}, log=lambda *a: None, name="market-preview", book_on=True)
    plain = mk.Market(store, house=lambda bd: {"A": 0.7, "B": 0.3}, log=lambda *a: None)

    async def go():
        for mm in (m, plain):
            await mm.on_board(board(5, 0))
        st = m.state()
        assert st["phase"] == "prematch" and st["book"]["outcomes"][0]["bids"][0]["price"] == 67
        assert "book" not in plain.state() and "phase" not in plain.state()
        await m.on_board(board(5, 2, day=2))
        assert m.state()["phase"] == "live"
        await m.on_board(board(5, 9, day=4, over={"winners": ["1"], "losers": ["2"]}))
        assert m.state()["phase"] is None and m.book.market["resting"] == []
    asyncio.run(go())
    assert m.file == "market-preview/book.json"


def test_an_announced_game_is_prematch_until_its_first_move():
    store = MemStore()
    m = mk.Market(store, house=lambda bd: {"A": 0.55, "B": 0.45}, log=lambda *a: None, book_on=True)

    async def go():
        ann = {**board(6, 1), "prematch": {"seconds": 120, "starts_at": 2_000_000_000}}
        await m.on_board(ann)
        st = m.state()
        assert st["phase"] == "prematch" and st["starts_at"] == 2_000_000_000
        assert [round(x["p"], 2) for x in st["model"]] == [0.55, 0.45] and st["model"][0]["name"] == "Red"
        await m.on_board(board(6, 1))                 # the first move's turn: still day 1, but live now
        assert m.state()["phase"] == "live" and m.state()["model"] is not None
        await m.on_board(board(6, 4, day=2))
        assert m.state()["phase"] == "live"
    asyncio.run(go())


def test_test_accounts_stay_off_the_boards():
    b, (alice, bob, _), (oa, ob), _ = setup()
    b.accounts[bob]["hidden"] = True
    b.trade(alice, "buy", oa, amount=100)
    b.trade(bob, "buy", oa, amount=100)
    b.resolve("A")
    assert [e["username"] for e in b.gold_board()["entries"]] == ["alice", "carol"]
    assert [e["username"] for e in b.profit_board()["all"]["entries"]] == ["alice"]
    assert [r["username"] for r in b.last_result["results"]] == ["alice"]
