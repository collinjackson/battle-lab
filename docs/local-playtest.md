# Playtests in the browser

On [/maps/playtest](pages.md#map-playtest), a set of games between open bots (Greedy, JakeMan, Commander Wars Normal,
Counterpoint, and every submitted bot that is a public WebAssembly module) can be played by the visitor's own browser. It needs no account, uses none of the daily allowance and doesn't
wait in the queue. The relay only looks up the map: it gets no playtest and no result, so these games count in no statistics or
ratings, and nobody else can open them.

| File | What it does |
|---|---|
| `web/map-playtest.js` | The form's choice of where to play, and the report (the same one for both) |
| `web/local-playtest.js` | The sets kept in the browser (IndexedDB `battle-lab-playtests`, the last 50; each finished game is saved by itself), and the workers |
| `web/local-playtest-worker.js` | Plays games, one at a time, with a new referee every eight |
| `web/local-playtest-game.js` | One game: who plays which player, and the bots' answers |
| `web/local-playtest-report.js` | The report's numbers. The same as `game_stats` and `report` in `server/playtest.py`: change both |
| `web/workshop-run.js`, `workshop/referee/` | Loading a bot's module with a fuel meter, and the referee, as WebAssembly. `tools/vendor_workshop.sh` builds it and fetches the bots into `vendor/workshop` |
| `workshop/referee/src/playtest.rs` | The game's rules, on libaw |

## When it's offered

When both bots are open ones, "In this browser" is picked and "On our servers" is the other choice. With any other bot the choice
is hidden. Signed out, the form starts with Counterpoint, and a bot of ours asks for a sign-in. Everything else on the form
works in both places: 1v1, teams, free-for-all, COs, funds, bans, Lab units and luck seeds, and fog when the form offers it. Differences:

- Up to 1,000 games are free (1,008 in a mix).
- "Mix of open bots" is a choice here, for 1v1.
- A set of more than 8 games has random openings, and its report gives no 95% interval.
- There's no bot seed. The open bots don't use one.
- "Bot's choice" of CO isn't offered, because only bots on the bot API choose.
- The map sizes and the bots that can't play ghost units are as on our servers.

## Big sets

The open bots play a map nearly the same way every time. On Caustic Finale (18×18), Greedy against itself had the second player win 100 of 100,
and JakeMan the first player 91 of 95: that's how each bot plays the map, not how fair the map is. So:

- **Mix of open bots**: each of the four plays every one, itself too, as the first and as the second player. That's 16 pairings, and a set is 1,
  2, 3, 6, 13, 31 or 63 rounds of them. Signed out it's the default above 8 games. The report has the first player's wins for each pairing,
  and above them those of each bot against itself: a strong bot beats a weak one from either side, which says little about the map.
- **Random openings** in every set above 8 games: on days 1 and 2, one action in ten is a random legal one, from the game's luck seed
  (`OPENING` in `web/local-playtest-game.js`). A rerun with the same seeds plays the same games. Ours don't have them.
- **No 95% interval**, in any set played here: it would take each game as a new one, and be far too narrow.

On Caustic Finale, 96 mixed games had 16 different positions by day 5 without random openings (one for each pairing), and 78 with them.

## The same games

In a set of 8 games or fewer, given the same map, COs, rules and luck seed, a game is the same move for move as on our servers:

- luck is the same xorshift64* numbers from the seed
- a decision may use 20 billion units of fuel, as there
- after 30 days the side with the most properties wins
- a side resigns when the win model gives the other at least 97% at the start of two days in a row, from day 6, and the other also
  has more properties
- a bot that fails (an illegal pick, out of fuel, a crash) stops the game, which isn't counted

`tests/local-playtest-parity.test.mjs` compares sets that our servers' runner played: every board, every step, and the report.
The sets use AWBW maps, so they aren't in this repo. On January 1, 2027 all 46 games in 19 sets were the same (34,374 steps),
with every bot, teams, free-for-alls, fog, Lab units, changed bans, High Funds, pipe seams and games stopped by a bot's mistake.
Run it again when the servers' runner, its win model or a bot's module changes.

## Speed

A core is left free, and at most four games are played at once (two with under 4 GB of memory). The page estimates the time from
the map's size and the bots (`HERE_S` in `web/map-playtest.js`). Four games took this long in Chrome on an Apple laptop that was
busy with other work:

| Map | Bots | Four games | The page's memory |
|---|---|---|---|
| 16×8 | Greedy and JakeMan | 1 s | 279 MB |
| 18×18 | Counterpoint | 10 s | 323 MB |
| 23×19 | Counterpoint and JakeMan | 17 s | 345 MB |
| 20×20, 2v2 | Counterpoint and JakeMan | 18 s | 355 MB |
| 26×28 | Counterpoint and JakeMan | 52 s | 373 MB |
| 40×31, 4v4 | Counterpoint and JakeMan | over 10 min | not measured |

A set of 1,008 mixed games on the 18×18 map took 13 minutes in headless Chrome on an Apple M4 Pro, with its tab closed and opened again halfway.
The whole browser's memory rose slowly, from 926 MB after 100 games to 1,064 MB near the end (1,102 MB at most). The 1,008 replays took 19 MB of storage.

When the estimate is over 5 minutes, the page says that our servers play on without it. No phone has been timed.

Each bot keeps one WebAssembly memory, wiped before each decision. With a new one for every decision, Chrome ran out of addresses: in sets of
100, up to 6 games stopped as if the bot had crashed (`workshop/referee/src/meter.rs`).

## Closing the page

A game that's being played when the page closes is lost and starts over. Finished ones are kept, and "Play the rest" goes on. One
tab plays a set (a Web Lock); others show its progress. Phones stop a page that isn't shown, so the page keeps the screen on.

A browser may clear its storage, and Safari does after seven days without a visit. "Download report" saves the numbers as JSON, without
the replays. There's no link to share, because nobody else could check what it says.

## Submitted bots

The page downloads a submitted bot's module once for a set (`/playtest/api/hosted-bots/SHA.wasm`) and hands it to its workers. The site's host and
the browser keep copies, so few downloads count toward the relay's limits ([hosted-bots-operator.md](hosted-bots-operator.md)). Past those, or
when the version was withdrawn, the set stops and says so.

## Maps

`GET /playtest/api/map?m=ID&full=1` answers with the map itself (`"local"`). Signed out, it gives the copy that Battle Lab has, from an
earlier playtest or replay, and never asks AWBW. It doesn't say who loaded it or when. Lookups signed out
are limited (`GuestMaps` in `server/playtest.py`): 30 in 10 minutes for an address, 5 a second for everyone together, 2 at a time. For a map it doesn't have, the page offers a sign-in. That copy can be older than
AWBW's. Signed in, maps load as they do for our servers' playtests.

## Turning it on and off

`PLAYTEST_LOCAL=1` on the relay offers these games, and nothing on the page changes without it.

| # | Do | Check | Undo |
|---|---|---|---|
| 1 | `deploy/web.sh`: the page, the referee and the four bots. It builds the referee, so it needs Rust | `/maps/playtest` looks as before, and `/workshop/referee.wasm` is there | `vercel rollback <the deployment before>`, and `vercel promote` the next good one |
| 2 | Pause the matchmakers and wait until nothing plays, because this is a restart. Then `PLAYTEST_LOCAL=1 deploy/relay.sh` | `/health` is ok, `/playtest/api/me` names four `"local_bots"`, and in a private window four games play to their report and a replay opens | The same with `PLAYTEST_LOCAL=0` and `IMAGE=<the image now>`, or `IMAGE=<the image before> DROP_SETTINGS=1 deploy/relay.sh`. Reports already in people's browsers still open |

## Tests

    PLAYWRIGHT=/path/to/playwright-core node --test tests/local-playtest.test.mjs       # the page, in headless Chrome
    LOCAL_PLAYTEST_CASES=FOLDER node --test tests/local-playtest-parity.test.mjs        # against our servers' runner
