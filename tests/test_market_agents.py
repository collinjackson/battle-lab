"""Agents on the Arena Market: sign-in by code, grants, notes and operator-made bots (docs/market.md)."""
import asyncio, json, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import market as mk  # noqa: E402
from aiohttp import web  # noqa: E402
from aiohttp.test_utils import TestClient, TestServer  # noqa: E402


class MemStore:
    def __init__(self):
        self.d = {}

    def read(self, n):
        return self.d.get(n)

    def write(self, n, t):
        self.d[n] = t


def book_with_market(book_on=False):
    t = [1_000_000.0]
    b = mk.Book(clock=lambda: t[0], book_on=book_on)
    alice = b.account_for_twitch("11", "alice")
    b.open_market(42, "Arena game #42: A vs B", [("A", "Alphabot"), ("B", "Betabot")])
    return b, alice, t


# ---------- the device flow, by itself ----------

def test_device_flow_pending_slow_down_approve_single_use():
    t = [100.0]
    f = mk.DeviceFlow(clock=lambda: t[0])
    q, err = f.start("  Claude  ", "1.2.3.4")
    assert err is None and q["name"] == "Claude" and q["interval"] == 5
    uc = q["user_code"]
    assert len(uc) == 9 and uc[4] == "-" and not set(uc) & set("01OI")
    assert uc[:4].isalpha() and uc[5:].isdigit()
    dc = q["device_code"]
    assert f.poll(dc) == ("authorization_pending", None)
    t[0] += 1
    assert f.poll(dc)[0] == "slow_down"            # polled faster than the interval
    assert f.pending[dc]["interval"] == 10         # RFC 8628: +5 s
    t[0] += 10
    assert f.poll(dc)[0] == "authorization_pending"
    assert f.lookup(uc.lower().replace("-", " "))["name"] == "Claude"   # typed loosely
    assert f.decide(uc, 7, True)["user"] == 7
    assert f.lookup(uc) is None                    # decided: no longer waiting
    st, got = f.poll(dc)
    assert st == "approved" and got["user"] == 7
    assert f.poll(dc) == ("expired_token", None)   # single use
    assert f.poll("nonsense")[0] == "expired_token" and f.poll(None)[0] == "expired_token"


def test_device_flow_deny_and_expiry():
    t = [100.0]
    f = mk.DeviceFlow(clock=lambda: t[0])
    q, _ = f.start("Bot", "ip")
    f.decide(q["user_code"], 7, False)
    assert f.poll(q["device_code"])[0] == "access_denied"
    assert f.poll(q["device_code"])[0] == "expired_token"
    q2, _ = f.start("Bot", "ip")
    t[0] += mk.DEVICE_TTL + 1
    assert f.lookup(q2["user_code"]) is None and f.decide(q2["user_code"], 7, True) is None
    assert f.poll(q2["device_code"])[0] == "expired_token" and not f.pending


def test_device_flow_names_rate_limit_and_cap():
    t = [100.0]
    f = mk.DeviceFlow(clock=lambda: t[0])
    for bad in (None, "", "   ", "x" * 33, 5):
        assert f.start(bad, "ip")[1][0] == 400
    assert f.start("a\nb\x00c", "ip")[0]["name"] == "a b c"
    for _ in range(mk.DEVICE_STARTS - 1):
        assert f.start("Bot", "ip")[1] is None
    assert f.start("Bot", "ip")[1][0] == 429        # per address
    assert f.start("Bot", "other")[1] is None
    t[0] += mk.DEVICE_STARTS_WINDOW + 1
    assert f.start("Bot", "ip")[1] is None
    f.pending.update({f"x{i}": {"user_code": f"X{i}", "expires_at": 1e12, "status": "pending"} for i in range(mk.DEVICE_PENDING_MAX)})
    assert f.start("Bot", "third")[1][0] == 503     # the cap on waiting sign-ins


# ---------- grants ----------

def test_grants_coexist_with_the_key_and_each_other_and_revoke():
    b, alice, _ = book_with_market()
    k1 = b.new_token(alice, "key")
    g1, pg1 = b.new_grant(alice, "Claude")
    g2, pg2 = b.new_grant(alice, "Other agent")
    assert g1.startswith("arena_") and pg1["id"] != pg2["id"]
    assert b.who(g1) == (alice, "grant") and b.who(g2) == (alice, "grant") and b.who(k1) == (alice, "key")
    k2 = b.new_token(alice, "key")                 # a new key stops the old key, not the grants
    assert b.who(k1) is None and b.who(k2) and b.who(g1) and b.who(g2)
    gs = b.grants(alice)
    assert {g["name"] for g in gs} == {"Claude", "Other agent"} and all(set(g) == {"id", "name", "created_at", "last_used_at"} for g in gs)
    assert all(g1 not in json.dumps(v) for v in b.keys.values())
    assert b.key_info(alice) is not None
    bob = b.account_for_twitch("22", "bob")
    assert not b.revoke_grant(bob, pg1["id"])      # not bob's
    assert b.revoke_grant(alice, pg1["id"]) and b.who(g1) is None and b.who(g2)
    for i in range(mk.GRANTS_MAX - 1):
        b.new_grant(alice, f"a{i}")
    try:
        b.new_grant(alice, "one too many"); assert False
    except mk.OrderError as e:
        assert "at most" in str(e)
    b2 = mk.Book(json.loads(json.dumps(b.to_json())))
    assert b2.who(g2) == (alice, "grant")


def test_via_agent_and_notes_on_trades_orders_and_results():
    for book_on in (False, True):
        b, alice, _ = book_with_market(book_on)
        oa = b.market["outcomes"][0]["id"]
        o, st = b.place(alice, {"side": "buy", "outcome_id": oa, "amount": 50, "note": "  A has   the\nbetter CO  "}, "api", via_agent="Claude")
        assert st == 200 and o["status"] == "filled" and o["note"] == "A has the better CO" and o["via_agent"] == "Claude"
        t = b.trades[0]
        assert t["via_agent"] == "Claude" and t["note"] == "A has the better CO" and t["source"] == "api"
        o, _ = b.place(alice, {"side": "buy", "outcome_id": oa, "amount": 5}, "web")
        assert b.trades[0]["via_agent"] is None and b.trades[0]["note"] is None
        o, st = b.place(alice, {"side": "buy", "outcome_id": oa, "amount": 5, "note": "x" * 141}, "api")
        assert st == 400 and "140" in o["error"]
        assert b.place(alice, {"side": "buy", "outcome_id": oa, "amount": 5, "note": 7}, "api")[1] == 400
        o, _ = b.place(alice, {"side": "buy", "outcome_id": oa, "amount": 5, "note": "<b>hi</b>"}, "api")
        assert b.trades[0]["note"] == "<b>hi</b>"   # kept as text: the page escapes it
        if book_on:
            o, _ = b.place(alice, {"type": "limit", "side": "buy", "outcome_id": oa, "price": 99, "shares": 5, "note": "limit"}, "api", via_agent="Claude")
            assert o["note"] == "limit" and o["via_agent"] == "Claude" and b.trades[0]["note"] == "limit"
            o, _ = b.place(alice, {"type": "limit", "side": "buy", "outcome_id": oa, "price": 2, "shares": 5, "note": "rests"}, "api")
            assert o["status"] == "open" and o["note"] == "rests"
        b.resolve("A")
        r = b.results[0]["results"][0]
        assert r["via_agent"] == "Claude" and b.last_result["results"][0]["via_agent"] == "Claude"


# ---------- bots ----------

def test_bot_accounts_are_apart_from_twitch_and_ranked():
    b, alice, _ = book_with_market()
    twin = b.account_for_twitch("33", "claude-desk")
    bot = b.account_for_bot("claude-desk", "Claude Opus")
    assert bot != twin and b.account_for_bot("claude-desk") == bot
    a = b.accounts[bot]
    assert a["is_bot"] and a["label"] == "Claude Opus" and a["balance"] == mk.START_GOLD
    oa = b.market["outcomes"][0]["id"]
    b.trade(bot, "buy", oa, amount=900)
    assert b.trades[0]["label"] == "Claude Opus"
    b.resolve("B")
    assert b.accounts[bot]["balance"] == mk.FLOOR_GOLD                  # the floor holds for bots too
    names = [e["username"] for e in b.gold_board()["entries"]]
    assert "claude-desk" in names and mk.HOUSE_NAME not in names


# ---------- the routes ----------

def make_app(monkeypatch, secret="s3cret"):
    if secret:
        monkeypatch.setenv("MARKET_SECRET", secret)
    else:
        monkeypatch.delenv("MARKET_SECRET", raising=False)
    monkeypatch.delenv("MARKET_PAGE", raising=False)
    m = mk.Market(MemStore(), log=lambda *a: None, page="https://example.test/arena", book_on=True)
    clock = [1000.0]
    m.agents = mk.DeviceFlow(clock=lambda: clock[0])
    app = web.Application()
    mk.routes(app, m, log=lambda *a: None)
    m.book.open_market(42, "Arena game #42: A vs B", [("A", "Alphabot"), ("B", "Betabot")])
    return app, m, clock


def test_device_flow_routes_end_to_end(monkeypatch):
    app, m, clock = make_app(monkeypatch)
    alice = m.book.account_for_twitch("11", "alice")
    sess = m.book.new_token(alice, "session")
    key = m.book.new_token(alice, "key")
    H = {"Authorization": f"Bearer {sess}"}

    async def go():
        async with TestClient(TestServer(app)) as c:
            r = await c.post("/market/agent/start", json={"name": ""})
            assert r.status == 400
            r = await c.post("/market/agent/start", json={"name": "Claude"})
            d = await r.json()
            assert set(d) >= {"device_code", "user_code", "verification_url", "interval", "expires_in"}
            assert d["verification_url"] == "https://example.test/arena?code=" + d["user_code"] and d["expires_in"] == 600
            dc, uc = d["device_code"], d["user_code"]
            r = await c.post("/market/agent/token", json={"device_code": dc})
            assert r.status == 400 and (await r.json())["error"] == "authorization_pending"
            r = await c.post("/market/agent/token", json={"device_code": dc})
            assert (await r.json())["error"] == "slow_down"
            # Session only: a key can't look up or approve.
            assert (await c.get("/market/agent/request", params={"code": uc}, headers={"Authorization": f"Bearer {key}"})).status == 401
            assert (await c.post("/market/agent/approve", json={"code": uc, "approve": True})).status == 401
            r = await c.get("/market/agent/request", params={"code": uc}, headers=H)
            assert (await r.json())["name"] == "Claude"
            assert (await c.get("/market/agent/request", params={"code": "ZZZZ-9999"}, headers=H)).status == 404
            r = await c.post("/market/agent/approve", json={"code": uc, "approve": True}, headers=H)
            assert r.status == 200
            clock[0] += 30
            r = await c.post("/market/agent/token", json={"device_code": dc})
            d = await r.json()
            assert r.status == 200 and d["key"].startswith("arena_") and d["name"] == "Claude" and d["user"]["username"] == "alice"
            grant = d["key"]
            r = await c.post("/market/agent/token", json={"device_code": dc})
            assert (await r.json())["error"] == "expired_token"          # single use
            # The grant trades like a key; the account's key still works.
            oa = m.book.market["outcomes"][0]["id"]
            r = await c.post("/market/v1/orders", json={"side": "buy", "outcome_id": oa, "amount": 25, "note": "testing"},
                             headers={"Authorization": f"Bearer {grant}"})
            o = await r.json()
            assert o["status"] == "filled" and o["via_agent"] == "Claude"
            st = await (await c.get("/market/v1/state")).json()
            assert st["trades"][0]["via_agent"] == "Claude" and st["trades"][0]["note"] == "testing" and st["trades"][0]["source"] == "api"
            assert (await c.get("/market/v1/me", headers={"Authorization": f"Bearer {key}"})).status == 200
            # The page's list and revoke (session only).
            assert (await c.get("/market/v1/grants", headers={"Authorization": f"Bearer {grant}"})).status == 401
            gs = (await (await c.get("/market/v1/grants", headers=H)).json())["grants"]
            assert len(gs) == 1 and gs[0]["name"] == "Claude" and gs[0]["last_used_at"] and "hash" not in json.dumps(gs)
            assert (await c.delete("/market/v1/grants/" + gs[0]["id"], headers={"Authorization": f"Bearer {grant}"})).status == 401
            assert (await c.delete("/market/v1/grants/nope", headers=H)).status == 404
            assert (await c.delete("/market/v1/grants/" + gs[0]["id"], headers=H)).status == 200
            assert (await c.get("/market/v1/me", headers={"Authorization": f"Bearer {grant}"})).status == 401
            # Deny, and expiry.
            d = await (await c.post("/market/agent/start", json={"name": "Nope"})).json()
            await c.post("/market/agent/approve", json={"code": d["user_code"], "approve": False}, headers=H)
            assert (await (await c.post("/market/agent/token", json={"device_code": d["device_code"]})).json())["error"] == "access_denied"
            d = await (await c.post("/market/agent/start", json={"name": "Late"})).json()
            clock[0] += 601
            r = await c.post("/market/agent/approve", json={"code": d["user_code"], "approve": True}, headers=H)
            assert r.status == 404
            assert (await (await c.post("/market/agent/token", json={"device_code": d["device_code"]})).json())["error"] == "expired_token"
    asyncio.run(go())


def test_admin_bots_route(monkeypatch):
    app, m, _ = make_app(monkeypatch)
    good = mk._sign("s3cret", "admin")

    async def go():
        async with TestClient(TestServer(app)) as c:
            body = {"name": "opus-desk", "label": "Claude Opus"}
            assert (await c.post("/market/admin/bots", json=body)).status == 403
            assert (await c.post("/market/admin/bots", json=body, headers={"Authorization": "Bearer " + mk._sign("s3cret", "preview-test-signin")})).status == 403
            r = await c.post("/market/admin/bots", json=body, headers={"Authorization": "Bearer " + good})
            d = await r.json()
            assert r.status == 200 and d["key"].startswith("arena_") and d["username"] == "opus-desk" and d["label"] == "Claude Opus"
            a = m.book.accounts[d["user_id"]]
            assert a["is_bot"] and a["balance"] == mk.START_GOLD
            r2 = await (await c.post("/market/admin/bots", json=body, headers={"Authorization": "Bearer " + good})).json()
            assert r2["user_id"] == d["user_id"] and m.book.who(d["key"]) is None and m.book.who(r2["key"])   # a fresh key
            assert (await c.post("/market/admin/bots", json={"name": ""}, headers={"Authorization": "Bearer " + good})).status == 400
            # A new label alone leaves the key working, and never makes an account.
            r3 = await c.post("/market/admin/bots", json={"name": "opus-desk", "label": "Opus 5.6", "relabel": True}, headers={"Authorization": "Bearer " + good})
            assert r3.status == 200 and "key" not in await r3.json()
            assert m.book.who(r2["key"]) and m.book.accounts[d["user_id"]]["label"] == "Opus 5.6"
            r4 = await c.post("/market/admin/bots", json={"name": "nobody", "label": "x", "relabel": True}, headers={"Authorization": "Bearer " + good})
            assert r4.status == 400 and "bot:nobody" not in m.book.twitch
    asyncio.run(go())

    app2, _, _ = make_app(monkeypatch, secret=None)

    async def off():
        async with TestClient(TestServer(app2)) as c:
            assert (await c.post("/market/admin/bots", json={"name": "x"})).status in (404, 405)
    asyncio.run(off())


def test_admin_hide_route(monkeypatch):
    app, m, _ = make_app(monkeypatch)
    good = {"Authorization": "Bearer " + mk._sign("s3cret", "admin")}
    uid = m.book.account_for_twitch("t1", "someone")

    async def go():
        async with TestClient(TestServer(app)) as c:
            assert (await c.post("/market/admin/hide", json={"user_id": uid})).status == 403
            r = await c.post("/market/admin/hide", json={"user_id": uid}, headers=good)
            assert r.status == 200 and m.book.accounts[uid]["hidden"]
            assert all(e["user_id"] != uid for e in m.book.gold_board()["entries"])
            await c.post("/market/admin/hide", json={"user_id": uid, "hidden": False}, headers=good)
            assert "hidden" not in m.book.accounts[uid]
            assert (await c.post("/market/admin/hide", json={"user_id": mk.HOUSE_ID}, headers=good)).status == 404
            assert (await c.post("/market/admin/hide", json={"user_id": 999}, headers=good)).status == 404
    asyncio.run(go())


def test_end_summary_day_limit():
    board = {"names": {"1": "Fixbot", "2": "Wrenchbot"},
             "start": {"players": [{"id": 1, "order": 1}, {"id": 2, "order": 2}],
                       "buildings": [[0, 0, {"owner": 1}], [1, 0, {"owner": 1}], [2, 0, {"owner": 2}], [3, 0, {}]]},
             "over": {"winners": ["1"], "losers": ["2"], "message": "Day limit (20): most properties"}}
    assert mk.end_summary(board) == {"reason": "Day limit (20): most properties", "score": {"Fixbot": 2, "Wrenchbot": 1}}
    board["over"]["message"] = "HQ captured"
    assert mk.end_summary(board) == {"reason": "HQ captured"}
    assert mk.end_summary({"over": {}}) is None


def test_desk_picks_outlast_the_trades_list():
    b = mk.Book(clock=lambda: 1000.0)
    b.open_market(1, "g", [("A", "Red"), ("B", "Blue")])
    bot = b.account_for_bot("Claude", "Sonnet 5.5")
    b.trade(bot, "buy", b.market["outcomes"][0]["id"], amount=50)
    for i in range(mk.TRADES_KEPT + 5):
        u = b.account_for_twitch(f"t{i}", f"p{i}")
        b.trade(u, "buy", b.market["outcomes"][1]["id"], amount=10)
    assert all(t["user_id"] != bot for t in b.trades)
    desk = b.public_market()["desk"]
    assert [t["user_id"] for t in desk] == [bot] and desk[0]["outcome_id"] == b.market["outcomes"][0]["id"]


def test_house_moves_part_way_after_the_first_turn():
    b = mk.Book(clock=lambda: 1000.0)
    b.open_market(1, "g", [("A", "Red"), ("B", "Blue")])
    b.house_turn({"A": 0.6, "B": 0.4})
    assert abs(b.prices()[0] - 0.6) < 1e-3                  # opens at the House's read
    b.house_turn({"A": 0.9, "B": 0.1})
    p = b.prices()[0]
    assert abs(p - (0.6 + mk.HOUSE_PULL * 0.3)) < 0.02      # then closes only part of the gap
    assert all(e["user_id"] != mk.HOUSE_ID for e in b.profit_board()["day"]["entries"])


def test_bots_info_from_seats():
    board = {"start": {"players": [{"id": 1, "co": "Lash"}, {"id": 2, "co": "Andy"}]},
             "exhibition": {"seats": {"1": {"name": "Gadgetbot", "engine": "greedy AI", "persona": "Grabs value fast."},
                                      "2": {"name": "Tinkerbot", "engine": "search AI"}}}}
    assert mk.bots_info(board) == {"Gadgetbot": {"co": "Lash", "brain": "greedy AI", "about": "Grabs value fast."},
                                   "Tinkerbot": {"co": "Andy", "brain": "search AI", "about": None}}


def test_admin_gold_route(monkeypatch):
    app, m, _ = make_app(monkeypatch)
    good = {"Authorization": "Bearer " + mk._sign("s3cret", "admin")}

    async def go():
        async with TestClient(TestServer(app)) as c:
            d = await (await c.post("/market/admin/bots", json={"name": "desk-a"}, headers=good)).json()
            m.book.accounts[d["user_id"]]["balance"] = 12345.0
            body = {"user_ids": [d["user_id"]], "gold": 1000}
            assert (await c.post("/market/admin/gold", json=body)).status == 403
            assert (await c.post("/market/admin/gold", json=body, headers=good)).status == 200
            assert m.book.accounts[d["user_id"]]["balance"] == 1000.0
            m.book.accounts[d["user_id"]]["is_bot"] = False   # a person's account can't be set
            assert (await c.post("/market/admin/gold", json=body, headers=good)).status == 404
            assert (await c.post("/market/admin/gold", json={"user_ids": [mk.HOUSE_ID], "gold": 5}, headers=good)).status == 404
            assert (await c.post("/market/admin/gold", json={"gold": 5}, headers=good)).status == 400
    asyncio.run(go())


def test_desks_median_opens_the_price_then_the_house_pulls_to_its_model():
    b = mk.Book(clock=lambda: 1000.0, book_on=True)
    b.open_market(1, "g", [("A", "Red"), ("B", "Blue")])
    oa, ob = [o["id"] for o in b.market["outcomes"]]
    b.house_turn({"A": 0.5, "B": 0.5})                      # the market opens at the win model
    op = b.house_open(b.market["id"], {str(oa): 0.58, str(ob): 0.42}, seats=3)
    assert abs(b.prices()[0] - 0.58) < 1e-3 and op["by"] == "desks" and abs(op["p"][str(oa)] - 0.58) < 1e-9
    assert b.public_market()["opened"] == op
    quotes = [o for o in b.market["resting"] if o["user"] == mk.HOUSE_ID and o["status"] == "open"]
    qa = sorted(o["price"] for o in quotes if o["outcome_id"] == oa)
    assert qa[0] in (54, 55) and qa[-1] == 61                # requoted around the open (58 +- 3)
    try:
        b.house_open(b.market["id"], {str(oa): 0.7, str(ob): 0.3})
        assert False, "set twice"
    except mk.OrderError:
        pass
    b.house_turn({"A": 0.5, "B": 0.5})                      # the next turn: part way to the model
    assert abs(b.prices()[0] - (0.58 + mk.HOUSE_PULL * (0.5 - 0.58))) < 0.02


def test_the_open_is_refused_once_the_game_has_moved_or_for_another_market():
    b = mk.Book(clock=lambda: 1000.0)
    b.open_market(1, "g", [("A", "Red"), ("B", "Blue")])
    oa, ob = [o["id"] for o in b.market["outcomes"]]
    for args in [(b.market["id"] + 1, {str(oa): 0.6, str(ob): 0.4}), (b.market["id"], {str(oa): 0.6}),
                 (b.market["id"], {str(oa): 1.0, str(ob): 0.0})]:
        try:
            b.house_open(*args)
            assert False, args
        except mk.OrderError:
            pass
    b.house_turn({"A": 0.5, "B": 0.5}); b.house_turn({"A": 0.5, "B": 0.5})
    try:
        b.house_open(b.market["id"], {str(oa): 0.6, str(ob): 0.4})
        assert False, "after the second turn"
    except mk.OrderError:
        pass
    assert "opened" not in b.market


def test_open_route_needs_the_operator_bearer(monkeypatch):
    app, m, _ = make_app(monkeypatch)
    oa, ob = [o["id"] for o in m.book.market["outcomes"]]
    body = {"market_id": m.book.market["id"], "probs": {str(oa): 0.3, str(ob): 0.7}, "by": "desks", "seats": 3}

    async def go():
        async with TestClient(TestServer(app)) as c:
            assert (await c.post("/market/admin/open", json=body)).status == 403
            key = m.book.new_token(m.book.account_for_twitch("11", "alice"), "key")
            assert (await c.post("/market/admin/open", json=body, headers={"Authorization": f"Bearer {key}"})).status == 403
            H = {"Authorization": "Bearer " + mk._sign("s3cret", "admin")}
            r = await c.post("/market/admin/open", json=body, headers=H)
            assert r.status == 200 and abs((await r.json())["prices"][1]["price"] - 0.7) < 1e-3
            assert (await c.post("/market/admin/open", json=body, headers=H)).status == 409
    asyncio.run(go())
