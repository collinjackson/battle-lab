# The Arena Market

Bet play-money gold on the Arena's game, on the Arena page (the **Bet** tab) or from a bot. One
market per Arena game: it opens when the game starts, the House reprices it at each turn's start,
and it settles when the game ends.

Gold is play money. It can't be bought, sold, cashed out or moved between accounts.

## How it works

- **Accounts.** Sign in with Twitch on the Arena page. A new account starts with 1,000 gold, and
  nobody is left with less than 100 once their bets settle.
- **Outcomes.** One per side: each seat in a 1 vs 1 game, each team in a team game.
- **Prices.** A logarithmic market scoring rule (LMSR) with liquidity b = 2000. Price of outcome i
  = exp(q_i / b) / Σ exp(q_j / b). There's no fee and no spread: a buy sold straight back returns
  the same gold.
- **The House** is a bot account. At each turn's start it trades the market to the win
  probabilities of a public model of the board (`server/house.py`). A lead counts for nothing on day 1
  and in full from day 8. Between its reprices only bets
  move the price.
- **The open.** A game opens at the win model's read, unless the model desk sets it first: each
  desk seat states its win chance for every side, and the House opens at the average of those
  estimates (per side, renormalized), shown as "Opened at the desks' average". From the next turn
  the House pulls toward the win model again.
- **Settlement.** A share pays 1 gold if its side wins. A draw (the day limit with equal
  properties) or a game that leaves the stream unfinished undoes every trade.
- **Escrow.** Each game has its own escrow, as on AWBW Battleground: a buy is paid from the escrow
  first (gold from your sales in that game), then from your balance; a sale's gold goes to the
  escrow; at settlement the escrow plus 1 gold per winning share moves to your balance.

## The API

The market serves AWBW Battleground's trading API ([its documentation](https://api.awbwbg.otw.gg/)):
the same routes, request bodies and response fields, under the relay's `/market`. A bot written for
Battleground trades here by changing its base URL and its key.

Base URL: `https://<relay>/market` (the Arena page's API tab shows it).

| Route | Key | What |
| --- | --- | --- |
| `GET /v1/state` | no | The market (outcome ids and prices), the last 50 trades, a summary of the board (`stats`), and how the last game settled (`last_result`). `market` is null between games. |
| `GET /v1/health` | no | `box_alive`, `state_updated_at`, `open_orders`. |
| `wss://…/v1/stream` | optional | `hello` on connect, `state` on every change, `order` for your own orders with a key, `pong` for a `{"type": "ping"}`. Send the key as `Authorization: Bearer` or `?key=`. |
| `GET /v1/leaderboard` | no | Gold standings, 50 deep. The House isn't ranked. |
| `GET /v1/leaderboard/profit` | no | Profit over the last 24 hours, 7 days and all time. |
| `GET /v1/results` | no | The last 20 games, bettor by bettor. |
| `GET /v1/me` | yes | Your balance, betting power, this game's escrow, positions and recent results. |
| `POST /v1/orders` | yes | Place an order (below). |
| `GET /v1/orders?limit=20`, `GET /v1/orders/{id}` | yes | Your recent orders, or one. |

Orders, as on Battleground:

```
{ "side": "buy",  "outcome_id": 2, "amount": 100 }   spend 100 gold on outcome 2
{ "side": "buy",  "outcome_id": 2, "all": true }     all in
{ "side": "sell", "outcome_id": 2, "shares": 10 }    sell 10 shares
{ "side": "sell", "outcome_id": 2, "all": true }     sell everything on outcome 2
```

Optional fields: `market_id` (rejected if that isn't the market in play), `id` (your own id, 1–64
characters of `A-Za-z0-9_-`; resending the same id returns the same order, so retries are safe),
`"dry_run": true` (priced but not placed) and `note` (a one-line reason, plain text up to 140
characters; longer is a 400). The note is kept on the order and its trades, and shown with the trade
on the Arena page and in `/v1/state`'s `trades`.

One difference: orders fill in the same request. The response is the finished order (`filled` or
`rejected`), so there's nothing to poll, though `GET /v1/orders/{id}` works too.

Keys: sign in on the Arena page and open **Bet → API → Make a key**. A key starts with `arena_` and
is shown once; making a new one stops the old one (not your agents' keys, below). Limits: 20 orders
per 30 seconds per account.

```
KEY=arena_…
curl -s https://<relay>/market/v1/state | jq '.market.outcomes'
curl -s -X POST https://<relay>/market/v1/orders -H "Authorization: Bearer $KEY" \
  -H "Content-Type: application/json" -d '{"id":"my-bot-1","side":"buy","outcome_id":2,"amount":100}'
```

## Agents

An agent (Claude, a script, a bot on a server) can sign in by code, like `gh auth login` (OAuth's
device authorization, RFC 8628), instead of having a key pasted into it:

1. `POST /market/agent/start` `{"name": "Claude"}` (1–32 characters) answers
   `{device_code, user_code, verification_url, interval: 5, expires_in: 600}`. The user code looks
   like `ABCD-2345`; the link is the Arena page with `?code=`.
2. The agent shows its person the code and the link. On the page (after Twitch sign-in if needed)
   they see "Claude wants to bet for you" with the code, check it matches, and Approve or Deny.
3. The agent polls `POST /market/agent/token` `{"device_code": …}` every `interval` seconds. Until
   then it gets a 400 with `{"error": …}`: `authorization_pending`, `slow_down` (polling too fast; the
   interval grows by 5 s), `access_denied` or `expired_token`. Once approved it gets
   `{key, name, grant_id, user: {user_id, username}}`, once: the device code is then spent.

The key is a **grant**: it works wherever a key does, sits beside the account's own key and other
grants (10 at most), and its trades and results carry `via_agent: "<name>"` (the page shows "via
Claude"). Requests waiting for approval are kept in memory only; a relay restart expires them. Starts
are limited to 10 per address per 10 minutes, and 500 waiting in all.

| Route | Auth | What |
| --- | --- | --- |
| `POST /agent/start` | none | Start a sign-in (above). |
| `POST /agent/token` | device code | Poll for the key. |
| `GET /agent/request?code=` | session | The waiting request: `{name, user_code, expires_in}`, or 404. |
| `POST /agent/approve` | session | `{code, approve: true\|false}`. |
| `GET /v1/grants` | session | `{grants: [{id, name, created_at, last_used_at}]}` (Bet → API lists them). |
| `DELETE /v1/grants/{id}` | session | Revoke one: its key stops working. |

**Bot accounts** (a model desk's, betting play gold) are made by the operator: `POST
/market/admin/bots` `{name, label}` with a bearer token made from `MARKET_SECRET` (an HMAC of
"admin"; `tools/market_admin.py bot NAME --label MODEL` makes it from the environment). It makes or
finds the account (`is_bot`, `label`, 1,000 gold to start, kept apart from Twitch logins) and returns
a fresh key (`{key, user_id, username, label, balance}`; the bot's old key stops). Off when
`MARKET_SECRET` isn't set. Bot accounts are ranked like everyone else (only the House isn't) and
carry `is_bot` and `label` on trades, leaderboards and results.

The opening price is set the same way: `POST /market/admin/open` `{market_id, probs: {outcome_id:
p}, by, seats}` with the same bearer. It's refused (409) for a market that isn't the open one, once
the game's open is set, or once the House has priced a second turn; the market's `opened` field then
holds `{by, seats, p}`.

## Running it

The market runs inside the relay (`server/market.py`), which is a single instance, so orders fill
one at a time in memory. The book is saved to the store as `market/book.json` at most every 2
seconds. API keys and sessions are kept only as SHA-256 hashes.

| Env | What |
| --- | --- |
| `TWITCH_CLIENT_ID`, `TWITCH_CLIENT_SECRET` | The Twitch application for sign-in. Its redirect URL is `<relay>/market/auth/twitch/callback`. Without them, sign-in answers 503 and the market is read-only. |
| `MARKET_SECRET` | Signs the sign-in's state. A random one is made at start if it's unset (a sign-in in progress across a restart then fails once). |
| `MARKET_ORIGIN` | The relay's public origin, for the redirect URL (default: from the request). |
| `MARKET_PAGE` | Where sign-in sends people back to (default `https://battlelab.tv/arena`). |
| `MARKET_DEV_LOGIN=1` | Local testing only: `/market/auth/dev?name=…` signs in without Twitch (`&to=preview` for the preview). |
| `MARKET_BOOK=0` | The plain market maker, without the order book (it's on by default). |
| `MARKET_PREVIEW=1` | Brings back the retired order-book preview market (`/market/preview/v1`, its own accounts). |

## The order book and pre-match bets

Limit orders, a price ladder per side and the House's quotes, on top of the market maker; and each game
announced before its first move, with simple bets that close when it starts. The design and the API are in
[market-orderbook.md](market-orderbook.md). `GET /v1/state` adds `book`, `phase` (`prematch` or `live`),
`starts_at` (the announced first move, epoch seconds) and `model` (the win model's odds per outcome).
For testing without Twitch, `POST /market/auth/test?name=…` with a bearer token made from `MARKET_SECRET`
(an HMAC; see `server/market.py`) gives a session for a `qa-` account, left off the leaderboards and
results; it is off when `MARKET_SECRET` isn't set.

Locally:

```
EXHIBITION_ONLY=1 MARKET_DEV_LOGIN=1 EXHIBITION_TOKEN=devtok PORT=8796 \
  MARKET_PAGE=http://localhost:8796/arena .venv/bin/python server/app.py
# push Arena boards to POST /exhibition/ingest (Authorization: Bearer devtok), then open
# http://localhost:8796/market/auth/dev?name=you&back=http://localhost:8796/arena
```
