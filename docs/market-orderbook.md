# The Arena Market's order book (design)

Status: live on the Arena market (2026-12-15). The Arena page's main view is **Bet**: pre-match bets on the
announced game, closed at its first move, with the win model's odds all game. The order book is the
**Trade** tab. `MARKET_BOOK=0` on the relay turns the book off (the plain market maker, as before).

## Why

The market today is a market maker (an LMSR, `docs/market.md`): you can always buy or sell, but a
big bet moves the price a lot, and "logarithmic market scoring rule" means nothing to most people.
An order book lets people name their price ("I'll buy 500 shares of Red at 40¢") and lets a big
bet fill against other people's orders instead of pushing the price around. The market maker stays
as the backstop, so there is always someone to trade with, and bots keep working as they do now.

## Prices in cents

A share pays 1 gold if its side wins, and nothing if it loses. We show its price in cents of that
gold: **62¢** means a share costs 0.62 gold and pays 100¢ if its side wins, so the market thinks
that side has about a 62% chance. Limit prices are whole cents from 1¢ to 99¢. (The API's existing
fields, such as `price`, stay as fractions from 0 to 1, as on Battleground.)

## One book per side

Each outcome (each seat in a 1 vs 1 game, each team in a team game, 2 to 12 of them) has its own
book of the same shares the market maker sells:

- a **bid** is an offer to buy shares of that side at a price or lower;
- an **ask** is an offer to sell shares of that side, that you already hold, at a price or higher.

There is no short selling: to bet against a side, buy the others (or sell what you hold).

## How an order fills

Whenever someone trades, the order takes the **better price first**, one step at a time:

- **Buying** side X: compare the cheapest ask in X's book with the market maker's current price
  for X. If the ask is cheaper or equal, buy from it at the ask's price. Otherwise buy from the
  market maker, but only until its price climbs to the next ask (then that ask is the better price
  again), or to your limit, or until your gold or shares run out.
- **Selling** side X is the mirror: sell to the highest bid if it pays at least the market maker's
  price; otherwise sell to the market maker until its price falls to the next bid or your limit.
- **Price-time priority**: within the book, the best price fills first, and at the same price the
  order placed first fills first. A resting order always trades at its own price.
- **Partial fills**: an order can fill against several asks and the market maker in one go; a limit
  order's unfilled rest stays in the book until it fills, you cancel it, or the game ends.
- **Market orders** (the existing `amount` / `shares` / `all` orders, and the Bet buttons) are
  orders with no limit: they walk book and curve as above until the gold or shares are used up, so
  they never get a worse price than today, and often a better one.

### When the market maker's price moves through a resting order

The market maker's price moves when someone trades with it and when the House reprices at a turn's
start. Buying one side on it lowers the others, so in a game with many sides one trade can move
every side's price. The rule: **the market maker's price never passes a resting order**. If the
price of X falls below a resting bid on X, that bid buys from the market maker, at its prices (which
are at or below the bid's limit), until the price is back up to the bid's limit or the bid is filled.
Asks work the same way upward. This "sweep" runs after every change, best price first, until nothing
crosses. So a resting order is filled at its price or better, never skipped.

### Staying consistent with sum-to-100

The market maker's prices across all sides always add up to 100¢. Trades in a book move shares and
gold between people and don't touch the market maker, so they can't break that. And because of the
sweep, every side's best bid is at or below the market maker's price and its best ask is at or above
it: the books always bracket a set of prices that add up to 100. The "price" we show for a side is
the market maker's; the book shows how much is waiting around it.

## The House's quotes

The House already trades the market maker to its model's win chances (`server/house.py`) at each
turn's start. With the book on, it also quotes both sides of every book, labeled **House** on the
ladder:

- a bid 3¢ below and an ask 3¢ above its win chance (rounded outward to whole cents);
- 500 shares a quote, refreshed at each turn's start (its old quotes are cancelled first);
- inventory limits per game and side: it buys at most 2,000 shares of a side through its bids and
  sells at most 2,000 through its asks; at either limit that quote is withdrawn for the rest of the
  game. So the most anyone can take from the House's quotes in one game is bounded;
- to have shares to sell it makes complete sets: one share of every side costs exactly 1 gold
  (exactly one of them will pay 1 gold), so a set carries no risk.

Quotes are stale between turns (someone watching the board may pick one off before the House
reprices); the spread and the limits are what bound that.

## Cancelling

You can cancel any open order (or what's left of it) until the game ends. A cancelled bid's gold goes
back to your gold for this game (the game's escrow, like a sale's gold); a cancelled ask's shares are
yours to sell again.

## Gold while an order rests

A bid sets aside its whole cost (shares × price) when you place it, from the game's escrow first,
then your balance, as a bet does today. If it fills for less (a better price from the market maker),
the difference comes back. An ask sets aside the shares it offers. Set-aside gold isn't counted as
gold to bet, but it is on the gold leaderboard.

## Settlement

Unchanged, with one step before it: when the game ends, every open order is cancelled (gold and shares
come back), then the market settles as `market.py` does today: each share of the winner pays 1 gold,
and the escrow returns to the balance. A **draw** or a game that leaves the stream unfinished
undoes every trade, book trades included: everyone gets back exactly the gold they put in. The
floor of 100 gold still applies.

## The API

Everything that works today keeps working, with the same fields. Market orders (`amount`, `shares`,
`all`) walk book and curve; their result gains a `fills` list (`via`: `book` or `curve`, shares,
price). New, on a market with the book on:

```
POST /v1/orders     { "type": "limit", "side": "buy", "outcome_id": 2, "price": 62, "shares": 500 }
                    price in whole cents (1-99); shares at least 1, at most 10,000.
                    Answer: the order, "open", "partial" or "filled", with filled and remaining.
DELETE /v1/orders/{id}   (or POST /v1/orders/{id}/cancel)   cancel what's left
GET /v1/book        per side: the market maker's price, bids and asks by price
                    ({price, shares, orders, house}), in cents
GET /v1/me          gains open_orders
GET /v1/state       gains book and phase (also pushed on the socket)
GET /v1/health      open_orders counts the resting orders
```

On a market without the book, a limit order is rejected ("limit orders aren't open"), so a bot can
tell.

## Limits

- Play money as now: 1,000 gold to start, a floor of 100, no buying or cashing out.
- At most 20 open orders per account per game.
- Shares per order: at least 1, at most 10,000. Prices: whole cents, 1¢ to 99¢.
- Placing and cancelling share the existing limit: 20 per 30 seconds per account.
- The sweep stops after 500 steps (orders on several sides that together bid over 100¢ fill against
  each other through the market maker; the cap keeps that bounded).

## Persistence

Open orders, set-aside gold and shares live in the book the relay already saves to the store
(`market/book.json`, the preview's in `market-preview/book.json`) at most every 2 seconds, so a
restart keeps them, as it keeps balances today.

## The page

On `/arena?market=preview` the Bet pane gets a **Trade** tab:

- pick a side; its **ladder**: asks above, bids below, each price level's shares with a depth bar,
  House levels marked, and the market maker's price between them;
- an order form: Buy or Sell, price in cents (a tap on a ladder row fills it in), shares, and what
  it costs at most;
- your open orders with Cancel, and the last trades (book or market maker);
- prices everywhere in cents; one column, so it fits a phone (360 px).

## Bet before the match (pre-match window)

A suggestion from the same operator: many people like the classic "bet before the match starts,
then it closes" rhythm (as on SaltyBet).

What the relay can see today: the Arena runner doesn't announce the next game. A game's first
board arrives as its first turn starts (the game id is its start time, and the market opens about
3 seconds later), about 45 seconds after the previous game settled. So there is no window before
turn 1 without a change to the runner.

Options:

- (a) **Pre-match for the simple view, the book for in-game trading.** One market per game. The Bet
  tab's simple buttons are open before the match and close when it starts; in-game trading carries
  on in the Trade tab and the API.
- (b) **A mode per market**: some games pre-match only (close at turn 1, settle at the end), others
  traded all game.
- (c) **Pre-match pool odds shown as cents too**: a separate parimutuel pool, its odds in cents.

Chosen: **(a)**, with prices in cents everywhere (2026-12-15). The Arena runner announces each game
(its first board, with `"prematch": {"seconds", "starts_at"}`, no moves) and waits `PREMATCH_SECONDS`
(120) before its first move. The relay opens the game's market on the announcement; `phase` is
`prematch` until the first move's board comes, then `live`. The page's Bet view shows what's up next
with a countdown (also over the board), and its simple bets close at the first move. The Trade tab and
the API stay open all game. A game that wasn't announced (the runner's window off) is pre-match until
day 2, as the preview was.

The win model's odds (the House's public model, `server/house.py`, read at each turn's start) are in
`GET /v1/state` as `model` and on the page under each side, labeled "Win model", all game.
