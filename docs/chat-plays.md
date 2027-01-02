# Chat plays

Twitch chat plays a bot on [twitch.tv/battlelabtv](https://www.twitch.tv/battlelabtv): each action is a vote, taken
on the real position after the last one's luck. The rules are map playtests' (libaw, standard, no fog, 30 days).

| Address | What it is |
|---|---|
| `/chat-plays` | For viewers: the live game on a board to pick a move on, and the line to paste in chat |
| `/chat-plays?host=1` | The stream's picture, 1280x720. It holds the game, so open it on one machine only |
| `/chat-plays?host=1&test=1` | On localhost: the same with made-up chat, and moves picked on the board |

Try it: `tools/chat_plays.sh`, then http://localhost:8861/chat-plays?host=1&test=1. The viewers' page beside it
follows that game.

## What people type

| Line | Means |
|---|---|
| `c4 e5` | the unit on C4 goes to E5 |
| `c4 x f5`, `c4 e5 x f5` | it attacks F5, from the nearest tile or from E5 |
| `c4 cap`, `c4 e5 cap` | it captures |
| `b2 tank` | build |
| `end`, `power`, `super` | end the turn, use a power |
| `b` | vote for B on the list |
| `finish` | let the bot play the rest of the turn |
| `c4 e5, b2 tank` | one after the other |

Loose spelling is fine ("tank c4 to e5"); `web/chat-plays-notation.js` has all of it. An action that isn't legal
gets its reason on the screen. Other talk does nothing, and no chat line is ever shown. A name is shown as Twitch's login,
or as "a viewer" when it has a slur in it.

## A vote

- One vote an account; the last line counts. A line stands for 8 votes, until it's played or the turn ends.
- The list has four bots' ideas and what people typed. With no votes the first bot (Commander Wars Counterpoint)
  plays its idea. A tie goes to that bot's idea if it's among the tied, else to another bot's, else to the first typed.
- A vote lasts 45 seconds at most, and that long when nobody votes: picking a move on the board takes a while. It closes after 10 seconds
  without a new vote, after 3 with only one person voting, and at once when more than half want the same. With `asleep` set (`CLOCK`), after two
  empty votes and a minute of silence the votes are that short until somebody writes.
- After 10 minutes of votes in one turn, the bot plays the rest.

The numbers are `CLOCK` in `web/chat-plays-table.js`. `tools/chat_plays_sim.mjs` plays whole games with simulated
people to see what they do to a game's length. On Airfield against JakeMan, 10 to 12 games each, with a stream 10 seconds late:

| People | Median | Shortest to longest |
|---|---|---|
| 0 | 12 min | 9 to 22 |
| 1 | 50 min | 20 to 99 |
| 5 | 57 min | 35 to 108 |
| 30 | 73 min | 55 to 88 |

## Controls

The stream's page reads `/chat-plays/control.json` every 5 seconds: a file in our bucket that only we can write, and on a local copy
`var/chat-plays/control.json`.

```json
{"game": 1, "paused": false, "ended": false, "opponent": "jakeman", "map": "airfield"}
```

- `paused`: true stops the clock. A paused game comes back paused after a reload.
- `ended`: true ends the game and shows that.
- `game`: a higher number starts another game, with this `opponent` (an id in `web/workshop-bots.js`) and `map`
  (`skirmish`, `airfield` or `valley`).

A file that is missing or broken changes nothing.

## The live file

`/chat-plays/live.json` is what viewers' pages read, every 2.5 seconds while their tab is showing. The stream's page has it as the string
`window.__chatPlaysLive`; a program on the stream machine copies that to the bucket. The page itself has no key and uploads
nothing. The file is public: it has the position, the legal actions, the list with vote counts, when the vote ends and the last
moves, and neither names nor chat lines. A file older than a minute counts as no live game.

A move picked on the viewers' page goes to the clipboard, and people paste it in Twitch's chat themselves.

## How it holds up

- The game is its list of actions, saved in the browser (IndexedDB) after each one, with the vote. A reload plays it
  again and goes on. The browser's profile has to be kept between starts.
- Chat is read over Twitch's public connection, without an account or a token. It reconnects by itself.
- The rules and all bots run in one worker. A bot that fails or answers with an illegal action ends its turn.

## An opponent over the bot API

With `"opponent": "api"` in the controls, the other side is a bot that plays over the [bot API](bot-api.md):

```json
{"game": 2, "opponent": "api", "name": "Some Bot", "playtest": "0123456789", "map": "airfield"}
```

`name` is what the screen calls it and `playtest` the id of the playtest it plays in. Without both, the controls change nothing.

The page still holds the game, and has no key. On the bot's turn it puts a question in `window.__chatPlaysAsk`, a JSON string:

```json
{"v": 1, "at": 1798761600000, "game": 2, "playtest": "0123456789", "ask": {"id": "32 hex digits", "kind": "act", "n": 41, "body": {}}}
```

`body` is the relay's act request, without the game's seed. A program on the stream machine sends it to the relay and hands the answer over with
`window.__chatPlaysAnswer(id, text)`, which returns whether the page took it. The page takes one answer a question, only with that question's id, and only these:

| Kind | Answer | What happens |
|---|---|---|
| `act` | `{"action": {...}}` | The rules check it again and play it. One that isn't legal ends the bot's turn |
| `act` | `{"late": true}` | The bot's turn ends where it stands: its 300 seconds are up |
| `act` | `{"gone": true}` | The bot is offline. The page asks again after 30 seconds, with a new id |
| `over` | `{"kept": true}` | The result is passed on. `story` is the game's storyboard (gzipped, in base64), or null for a game without a result |

- Nobody can build the units that the bot API doesn't have (`BANS` in `server/bot_api.py`).
- `ask` is null while Chat plays. `at` is never more than 20 seconds old while the page is alive.
- After a reload the page asks the same question with the same id.
- No answer for 330 seconds counts as offline. After 15 minutes offline the game ends without a winner. A pause stops both clocks.

### Starting one

The game is an unlisted playtest of one game ("Chat" against the bot, Andy on both sides) with its own page and, at the end, its replay. It's never
rated. Nobody can pick "Chat" on the form. The bot's author has to agree first.

1. The relay needs `CHAT_PLAYS_TOKEN` (secret `battle-lab-chat-plays-token`). Without it the routes in `server/chat_plays.py` don't exist.
2. `EXHIBITION_TOKEN=... node tools/chat_plays_game.mjs --relay URL --bot NAME --map airfield --agreed` makes the playtest and prints the controls to write, with the next game's number.
3. On the stream machine, `deploy/stream/chat_bot.py --token-file F --relay URL` carries questions and answers. It reads the page through the browser's
   DevTools port on 127.0.0.1 and runs two expressions there: one reads the question, the other answers it. `URL` is the relay's own address.
   `battlelab-stream-bot.service` runs it there, one copy only, with the token in `/etc/battlelab-stream-bot.token` (root only). It needs the `live_file.py` of the same commit.

The token opens that playtest's routes and no others. The bot picks from the relay's legal options, as in any game on the bot API, with 300 seconds a turn.
The program reports in every 2 minutes, in a pause too. After 20 minutes of silence the relay gives the bot its place back, and the
program can take the game again. If the bot is playing another game then, it counts as offline here.

Tests of these two: `tests/test_chat_plays.py`.

Tests: `PLAYWRIGHT=/path/to/playwright-core node --test tests/chat-plays.test.mjs`.
