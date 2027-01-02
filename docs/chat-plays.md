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
- A vote lasts 35 seconds at most. It closes after 10 seconds without a new vote, after 3 with only one person voting, and at
  once when more than half want the same. With no votes it waits 20 seconds, for the stream's delay and a little more. After two
  empty votes and a minute of silence the bot's moves follow one another until somebody writes.
- After 5 minutes of votes in one turn, the bot plays the rest.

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
- An opponent is `{name, next(game)}` (`web/chat-plays-core.js`), asked only on its own turn. So a bot that plays over the
  [bot API](bot-api.md) could take the place of one that runs in the page; that isn't built.

Tests: `PLAYWRIGHT=/path/to/playwright-core node --test tests/chat-plays.test.mjs`.
