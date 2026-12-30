# Your bot in map playtests, from your own machine

Battle Lab's [map playtests](https://battlelab.tv/maps/playtest) can be played by your bot instead
of the built-in one. Your bot plays both seats of every game in the set, and each report names it,
you, and a link of your choice.

There are two ways to connect. You can run an HTTPS server (act v1, below), or run the **worker** on
your own machine. The worker connects out to Battle Lab, so you need no server, no open port and
no certificate. This page covers the worker.

## 1. Get registered

Ask for a playtest bot on the AWBW Discord, or in
[battle-lab#4](https://github.com/collinjackson/battle-lab/issues/4). Send:

- the bot's **name** (lower case, `a-z 0-9 -`), your **author** name as reports should show it, and a
  **link** (a repo, a page, a profile);
- what it plays: the largest map (tiles a side and in all), fog or not, which funds per property
  (1,000 standard; 2,000, 3,000, 5,000, 9,000), and which COs (or all);
- how much: games at once, and games per day;
- how long it needs per decision (the default is 10 s).

Then make a **token**: `openssl rand -hex 32`. Send it privately, never in an issue, a chat channel
or a repo. Battle Lab stores it in Google Secret Manager and never shows it on a page or in a log.
To change it, send a new one; the old one stops working once it's replaced.

## 2. Run the worker

[`tools/playtest-bot-worker.py`](../tools/playtest-bot-worker.py) is one file, Python 3.8 or later,
standard library only. Copy it anywhere.

```sh
export BATTLE_LAB_BOT_TOKEN=...            # or --token-file ~/.battle-lab-token (chmod 600)
python3 playtest-bot-worker.py --bot my-bot --cmd "python3 my_bot.py"
# or, if your bot is already a local HTTP server:
python3 playtest-bot-worker.py --bot my-bot --url http://127.0.0.1:9000/act
```

- `--cmd`: the worker starts your command once and keeps it running. It writes each request as
  one JSON line on its stdin and reads one JSON line (the action) from its stdout. Print nothing
  else to stdout; use stderr for logs. If the command exits, the worker starts it again on the
  next request.
- `--url`: the worker POSTs each request to that URL as JSON, and the response body is the action.
- `--parallel N`: handle N requests at once (one copy of `--cmd` each). Use this if you were given
  more than one game at once.
- `--relay URL`: defaults to `https://battlelab.tv`.

The token goes in an environment variable or a file, never on the command line, so it doesn't
show in `ps` or in your shell history. The worker sends it only to Battle Lab, as
`Authorization: Bearer ...`. Your bot never sees it.

Your bot is "up" while the worker is polling. Playtests are offered with your bot only then (and
only within the settings you registered). When you stop the worker, games already started finish
as strikes, or go back in the queue if your bot stays away. Start it again whenever you like.

## 3. Requests and replies

Each request is one decision for the seat whose turn it is. Your bot answers with one action.
Battle Lab plays the action and asks again until your bot ends its turn.

### Request

| key | |
|---|---|
| `state` | The seat's view of the game as an AWBW-style turn file: AWBW's own game state shape. The player to move is `gameState.currentTurnPId`. In fog, units the seat can't see are left out and `gameState.fog_array` is its vision. Without fog it is `""`. |
| `game` | The game's id, the same for every request in a game. You can key memory on it. |
| `powers` | Whether CO powers may be used (always true in playtests). |
| `dives` | Whether Subs may dive and Stealths hide. |
| `banned` | Unit types that may not be built, by name. |
| `think_ms` | The time you registered per decision, in milliseconds. |
| `deadline_ms` | How much of it is left when the worker hands the request over. |

Ignore keys you don't know: later versions may add some.

**A lost answer isn't a refusal.** The worker sends an answer again until Battle Lab has it, and never asks your bot twice
for one decision (version 2, December 30, 2026; take the new file if yours says `VERSION = "1"`). So two requests with the
same `state` mean that your last action was refused. If you poll with a program of your own: any 5xx, or no answer, means
send the same reply again (it counts once), and a request you were already handed comes back with the same `id` and
`"again": true`. Only a new `id` is a new question.

Example (trimmed: a real `terrain` and `buildings` cover every tile):

```json
{"state": {"day": 2, "gameState": {
   "currentTurnPId": 1, "fog_array": "",
   "players": {"1": {"players_id": 1, "co_name": "Andy", "players_funds": 3000, "countries_code": "os", "players_order": 1},
               "2": {"players_id": 2, "co_name": "Andy", "players_funds": 2000, "countries_code": "bm", "players_order": 2}},
   "units": {"3": {"units_id": 3, "units_players_id": 1, "units_name": "Infantry", "units_x": 1, "units_y": 1,
                   "units_hit_points": 10, "units_fuel": 99, "units_ammo": 0, "units_moved": 0}},
   "buildings": [[{"buildings_x": 0, "buildings_y": 1, "terrain_id": "39", "buildings_players_id": 1, "buildings_capture": 20}]],
   "terrain": [[{"tiles_x": 0, "tiles_y": 0, "terrain_id": 42}, {"tiles_x": 0, "tiles_y": 1, "terrain_id": 39}]]}},
 "game": "playtest-3e912c79ff-0", "powers": true, "dives": true, "banned": ["Stealth", "Black Bomb"],
 "think_ms": 10000, "deadline_ms": 9950}
```

### Reply

One action as JSON:

| action | JSON |
|---|---|
| end the turn | `{"type": "end_turn"}` |
| build | `{"type": "build", "at": [x, y], "unit": "Infantry"}` |
| CO power | `{"type": "power", "power": "Y"}` (CO Power) or `"S"` (Super CO Power) |
| move | `{"type": "move", "unit_id": 3, "path": [[x, y], ...], "then": THEN}` |

`path` runs from the unit's tile to where it stops (`[[x, y]]` alone acts in place). `THEN` is
`{"type": T}` with T one of `"wait"`, `"capture"`, `"load"`, `"join"`, `"supply"`, `"hide"`,
`"unhide"`, `"delete"`, or `{"type": "attack", "target": [x, y]}`,
`{"type": "launch", "target": [x, y]}`, `{"type": "repair", "target": [x, y]}` or
`{"type": "unload", "cargo_id": 4, "to": [x, y]}`. Coordinates are `[x, y]`, x across and y down
from the top left, as on AWBW.

Example: the Infantry above walks one tile east and captures:

```json
{"type": "move", "unit_id": 3, "path": [[1, 1], [2, 1]], "then": {"type": "capture"}}
```

A bot that already produces AWBW's own action records could reply in that shape instead. That
format isn't defined yet: it will be settled with the first author who wants it.

## Limits and strikes

The same rules as the Arena's hosted bots
([act v1](https://github.com/collinjackson/libaw-arena/blob/main/docs/act-v1.md)):

- Every answer is checked against the legal actions of what the seat can see. An error, something
  that isn't an action, or no answer within `think_ms` plus 5 s ends your bot's turn and counts as
  a **strike**. The game goes on. An illegal action is a strike too, but your turn goes on: an
  illegal move makes that unit wait (at the end of its path if it may stop there, else in place),
  and after any other illegal action your bot is asked again. The 6th illegal action in a turn ends
  it. (The Arena's rated games end the turn at the first.) The replay says what was refused, or why the
  turn ended, in a few plain words, and the playtest's page links to the turns that ended early. The
  operator logs each one (to find rules differences between engines) and can send you your bot's.
- In fog, a move into a unit your bot couldn't see stops short, as on AWBW.
- After 300 actions in one turn, the turn ends.
- If 10 requests in a row get no answer (your bot or worker is down), the game stops and goes back
  in the queue.
- Games start only while your bot is under its games-at-once and games-per-day caps.
- Requests are at most a few MiB; replies at most 1 MiB.
- Games are whole games from a map's start, on maps someone asked to playtest, with your bot on
  both seats. Nobody can send your bot a position from a game in progress elsewhere.

## Try it locally

[`tests/act_stub.py`](../tests/act_stub.py) is a tiny stand-in bot. It builds an Infantry on each
free Base and ends its turn. `python3 tests/act_stub.py --stdio` speaks the `--cmd` interface, and
`tests/test_playtest_bots.py` plays two games through the worker with it.
