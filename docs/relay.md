# The relay

How Battle Lab's server works. For deploying it, see [deploy.md](deploy.md).

## How it works

`server/app.py` is one small Python service (aiohttp), and the only part that talks to AWBW:

- It follows the game on **AWBW's live feed**, the websocket AWBW's own game page uses, as a
  spectator. Each action is added to the turn in progress as it's made.
- At each turn's start it fetches the board once from AWBW's replay API. That's its only request
  per turn.
- libaw's `awbw-replay --storyboard` turns the turn into a storyboard, which the server pushes to
  every open page over `/ws`.
- Fog-of-war games: AWBW's replay API returns every unit of a fog game, hidden ones included, so a
  fog game's storyboard never leaves the server as it is. `server/fog_view.py` remakes it as an
  AWBW spectator sees it (the map with every tile shaded, HQs and their owners, no units, no
  funds, other properties neutral; built from a whitelist and checked again before it goes out),
  and Battleground's board figures for the game are cut the same way in `/bg-state.json`. AWBW's
  live feed isn't followed for a fog game: one replay-API request a turn. That's defense in depth:
  pages don't show a fog game's board while it's played, and the stream never features one
  (`/stream-mode` refuses it). Once the relay has AWBW's GameOver for the game, it is a replay with
  nothing hidden: the whole board goes out (`"fog_replay": true`), at the turn Battleground's count
  is on, and it may be featured.
- With `TURN_CARDS` (a turn-card service's URL) and `TURN_CARD_TOKEN` set, it also asks that
  service for live commentary as each turn is played, a few moves at a time, and sends the board
  out 15 s later (`BOARD_DELAY`) so each line is ready when the board reaches its move. Fog-of-war
  games get none.

The page (`web/index.html`, its script in `web/lab.js`) embeds libaw's replay viewer and hands it each new storyboard in place,
so the board never reloads between moves or turns. Pages connect to your server, not to AWBW, so
extra viewers cost AWBW nothing. AWBW is run by volunteers, so please run one server per game.

## Running it locally: options

`tools/dev.sh` reads these environment variables:

| Variable | Meaning |
|---|---|
| `PORT` | Where to serve the page (default `8765`). |
| `LIBAW` | Where libaw is checked out, if not `../libaw`. |
| `STORE` | Where the last board is saved, so a restart picks up where it was (default `var/`). |

Optional: install [wasm-pack](https://rustwasm.github.io/wasm-pack/) before the first run. With it,
pressing and holding a unit shows its ranges, and the ghost shows each move's range. The board
plays fine without it.

With a game number, the page shows just that game: the board and the players' cards, without
Battleground's market, leaderboard and chat. Without one, you get the hosted page: Battleground's
stream game and all. To switch games, stop the server (Ctrl+C) and start it again with the new
number.

## The Arena feed

Besides Battleground's stream game, the relay can follow one more game from any source, shown on
its own page, Arena, at `/arena` (Battleground | Arena in the header; `/exhibition` redirects there). Bots run on [libaw-arena](https://github.com/collinjackson/libaw-arena),
the open bot arena. Internally the feed and its files keep the name "exhibition". Set `EXHIBITION_FEED`
to a Server-Sent Events URL whose events are:

- `{"type": "board", "board": <libaw storyboard of the turn so far>}` (libaw `docs/storyboard.md`;
  a game the engine referees itself gets its storyboards from `storyboard::steps_of_action`).
  `board.exhibition.seats` names each seat and the brain playing it.
- `{"type": "chat", "line": {game, turn, step, day, team, pid, name, country, text}}`: a seat's
  note to its team. The page shows it once the board has played `step` steps of that turn, never
  ahead, grouped by team with an A / B / both filter.
- `{"type": "leaderboard", "leaderboard": {games, bots, cos, brains, unranked}}`: the bots' ratings,
  and `unranked` (optional): hosted bots' games, counted (games, wins) but never rated, shown in their
  own table under the ladder.

The relay passes on only those fields, and serves `/exhibition.json`, `/exhibition-chat.json`
and `/exhibition-leaderboard.json`. Each board's `game` id is where a market can attach later.

    EXHIBITION_ONLY=1 EXHIBITION_FEED=http://127.0.0.1:8091/feed PORT=8095 .venv/bin/python server/app.py
    open http://127.0.0.1:8095/arena

`EXHIBITION_ONLY=1` follows only the feed (nothing from Battleground or AWBW).

A feed source with no public address can push instead: set `EXHIBITION_TOKEN` (a secret) on the
relay, and the source POSTs the same events to `/exhibition/ingest`, one JSON object per line
(gzip welcome), with `Authorization: Bearer <token>`. After a reconnect it should resend its board,
chat and leaderboard; chat lines already kept are not kept twice. `deploy/relay.sh` sets the token
from the `battle-lab-exhibition-token` secret when it exists.

**The law book.** The bots of a free-for-all can propose laws, vote, change how they vote, form groups and
write shared documents. The feed sends the whole book each time it changes, `{"type": "council", "doc": {...}}`
(at most 300 KB); it replaces the one kept only when its `rev` is higher. `server/council.py` lists the
fields and copies nothing else. A vote's `yes` and `no` are totals by weight, `basis` what a vote weighs (`income`, `property`, or one each: `living`, `everyone`), and
`heads` the count of bots; a secret ballot gives its closed totals only, never who voted or what a vote weighed. `models` (optional) is the AI models playing, a plain list of names shown as one
line; which bot uses which is dropped, here and in the chat lines. It is kept in the store as `council/GAME.json` and served as
`/exhibition-council.json` (`?game=G`; `&brief=1` for the open vote and newest law only; `&have=REV` to
answer `{"same": true}` when nothing changed). The page is `web/laws.html`: `/laws` for the current game,
`/laws/GAME`, and `/laws/GAME/doc/ID` for one document. Council news also comes as chat lines with
`"kind": "diplomacy"` and the event `vote`, `group` or `doc` (one line of `text` each), which the
featured game's stream page shows under the board, with the open vote or newest law in its bottom line.

Both pages share `web/lab.js` (the libaw board, sound, the player cards) and
`web/lab.css`, and the commentary pane (`web/commentary.js`; Battleground's in `web/battleground.js`); `web/exhibition.js` adds the Arena page's seat panel, team chat and leaderboard.
The header's speaker and Settings (theme, the board's look, Ghost Input, sound and volumes) are
`web/controls.js`, on all three pages, the replay/Spectate page (`web/replay.js`) included: the same
settings, kept in the browser under the same keys, applied to its board at the moment shown.

## Tournament events

`server/tournament_feed.py` tells a chat bot (Com Tower) what happens in a tournament (`/t/<slug>`):
the schedule, each game once its AWBW id is recorded (with the game's password, for the two
players' DMs), each result, the standings after it, and the final table. It posts one JSON event
per request to `TOURNAMENT_EVENTS_URL` (HTTPS only) with `Authorization: Bearer
$TOURNAMENT_EVENTS_SECRET`, and only for a tournament whose definition has `"announce": true`.
Events wait in the store (`tournament-feed/<slug>.json`) until the receiver answers 2xx; ids are
stable, so the receiver drops repeats. Passwords go only into the request body, never into a log
or the page's JSON. `deploy/relay.sh` wires both settings in when Com Tower's worker and the
`battle-lab-tournament-events` secret exist. The module's docstring lists the events and fields.

## Development

Tests: `.venv/bin/python -m pytest -q tests`, and the page modules' `for t in tests/*.test.mjs; do node $t; done`. After changing libaw, rerun `tools/vendor_libaw.sh`,
or restart `tools/dev.sh`, which does it for you.
