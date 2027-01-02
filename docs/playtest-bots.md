# Outside bots and credits in map playtests

The proposal is [battle-lab#4](https://github.com/collinjackson/battle-lab/issues/4). The code is
`server/playtest_bots.py`; the queue and the report are in `server/playtest.py`.

A registered bot is called at its endpoint, polls through a worker, or plays over the bot API (`"mode": "session"`,
for authors [bot-api.md](bot-api.md), for operators [bot-api-operator.md](bot-api-operator.md)).

## Bots per seat (the lineup)

A playtest names two bots, **A** and **B**. Bot A plays player 1 (the first mover) in even-numbered
slots (`n` = 0, 2, ...) and player 2 in odd ones (the job's `"swap": true`), so each bot plays both
sides. The default is the search AI on both seats, so a request that names no bot is mirrored as
before.

**In-house and open bots.** The page offers **FlakBot** (`"flakbot"`, the default) and, while the VM's worker
plays it, **FlakBot 13** (`"flakbot-13"`). `FLAKBOTS` maps each to the variant that plays it now
(`PLAYTEST_FLAKBOT`, default `search`, for the first); the names stay as the bots improve. Records keep the
name and the variant (`{"house": "flakbot", "variant": "search", "name": "FlakBot"}`); one from before the
names says "FlakBot". A worker sends which build of each played a game (`builds` on the result: an id and a
date). The id stays in the record's slot; the report shows the date (`report.built`) and counts only the newest
build's games (`one_build`, `report.other_build`: how many it left out).
The variants (`HOUSE_BOTS` in `server/playtest.py`) can be named directly only by the operator (the
worker token), to compare our own bots. Anyone may also pick the **open bots** (`OPEN_BOTS`), the WASM
modules of [libaw-arena's bots.json](https://github.com/collinjackson/libaw-arena/blob/main/bots.json);
the worker checks each module's pinned sha256 before it plays it. `GET /playtest/api/me` lists the FlakBots
and the open bots the VM's worker plays now (`"bots"`, each with its rules, author, link and license).
The relay learns that from the worker's claims (`Playtests.plays`, kept in `playtest/worker.json`): a
worker quiet for 15 minutes, or an older one, takes them off the form, and a request for one gets a 503.

| variant | label (operator runs) | options it plays | where it runs |
|---|---|---|---|
| `search` | Search AI | funds, fog, units, teams, ffa | Cloud Run (`PLAYTEST_CLOUD_BOTS`, default `search`) or the bot VM's worker |
| `learned` | Learned AI | funds, teams, ffa | the bot VM's worker; Cloud Run in rated games with bots from home (`PLAYTEST_CLOUD_RATED`) |
| `greedy` | Greedy (by hevol-awbw, MIT) | funds, fog, units, teams, ffa | the bot VM's worker |
| `jakeman` | JakeMan (DefendPeace, MIT) | funds, fog, units, teams, ffa | the bot VM's worker |
| `commanderwars-normal` | Commander Wars Normal (LGPL-3.0) | funds, fog, units, teams, ffa | the bot VM's worker |
| `commanderwars-counterpoint` | Counterpoint (Commander Wars, LGPL-3.0) | funds, fog, units, teams, ffa | the bot VM's worker |

The open bots' options and sizes come from test games (2026-12-24, libaw's referee) in fog, High Funds,
changed bans and Lab units on maps up to the tool's 40 a side and 1,000 tiles. With the Arena's compute for a
decision, Counterpoint and Commander Wars Normal ran out on maps of 950 tiles and up, so the playtest worker
gives them ten times that (a playtest has no clock). None scouts in fog. JakeMan, Counterpoint and Commander
Wars Normal are refused on maps with ghost units on a Base, Airport or Port (a predeployed unit of a country
nobody plays): they bring libaw's engine from before it knew those tiles build nothing, and pick wrong actions.

The open bots also play in the visitor's browser ([local-playtest.md](local-playtest.md)). `GET /playtest/api/me` lists all
of them for that as `"local_bots"`, whether or not the VM's worker plays them now.

"Options" are the playtest rules a bot may be asked to play (`needs()`: `funds` = High Funds,
`fog`, `units` = changed bans or Lab units, `teams` = more than two armies, `ffa` = more than two sides); a lineup must fit both bots' options and, for an outside
bot, its registry rules (`refusal`). Each entry also has `team_minutes`, `vm_minutes`, `game_minutes`
and `lanes` for the form's estimate.

**Request** (`POST /playtest/api/new`): `"bots": [A, B]`, each `"flakbot"`, a registered bot's name,
an open bot's id, or (operator only) another variant. `"bot": X` still means `[X, X]`. Two different
outside bots can meet while the VM's worker plays two outside seats (`"outside2"` in its claim). Only
search vs search is featured on the stream.

**Record** (`playtest/p/ID.json`): `"lineup": [A, B]`, each `{"house": "flakbot", "variant": ID}`,
`{"house": ID}` (an operator's variant) or `{"outside": NAME}`.
An outside bot's credit is kept in `"bot"` when it plays both seats (the relay's `HostedRunner`) and in
`"outside"` when it plays one. Records from before have no lineup: `lineup_of()` reads them as their
outside bot, else `"brain"`, else the search AI on both seats.

**Who claims what** (`POST /playtest/work/claim`, body `"bots"`: the variants the worker plays,
plus `"outside"` when it can play an outside seat and `"outside2"` when it can play two; no `"bots"` = `["search"]`):

- an outside bot on both seats: the relay's `HostedRunner` (worker `"hosted"`);
- the stream (the Arena runner): search vs search only;
- Cloud Run (`CloudRunner`), at most `PLAYTEST_CLOUD_MAX` games at once: lineups made only of `PLAYTEST_CLOUD_BOTS` (`+` between them),
  and with `PLAYTEST_CLOUD_OUTSIDE=1` those with an outside bot too. Games with an outside or an open bot have their own limit a month,
  `PLAYTEST_CLOUD_EXTRA_USD` (10), counted by the time each took (store `playtest/compute/cloud-YYYY-MM.json`; `playtest.CloudExtra`). One
  starts only if it and all those being played would fit with 90 minutes each. Past the limit, for 10 minutes after Cloud Run fails to start one,
  and for the rest of a set in which one failed, the VM worker plays them. To go back: `PLAYTEST_CLOUD_OUTSIDE=0`, `PLAYTEST_CLOUD_BOTS=search`;
- the VM worker (`"offline"`): any lineup of its bots. With the Cloud Run backend, only lineups Cloud
  Run can't play (a VM-only bot, or an outside seat).

**Games at once.** `caps.at_once` is the most games of an outside bot being played at any moment, in all playtests and
by every worker together. It should be no more than its server plays at once: a game too many waits for its moves and
loses its turns. The rest wait in the queue, and the playtest's page says so. The count is the claimed games in the
records, so a game that ends, fails or is cancelled frees its place, and so does one whose worker has been silent for 20
minutes (60 on the stream and on more than two armies). A bot whose server grows and shrinks has `caps.at_once_unsaid` too: its
worker says how many games there is room for (`--places-file`), and it may play that many, never more than `at_once`; when it
hasn't said for 60 s, `at_once_unsaid`. A server that can't take a game after all answers `{"error": "no place"}` as the action:
the game is played again from the start later, without a strike. Change it any time (it counts from the next game on):

```sh
curl -sS "$RELAY/playtest/admin/bots" -H "$OP" | jq '.bots.NAME | .caps.at_once = 4' |
  curl -sS -X POST "$RELAY/playtest/admin/bots" -H "$OP" -H 'Content-Type: application/json' -d @-
```

**Cancelling.** The person who asked for a playtest can cancel it from its page while it is queued or running
(`POST /playtest/api/p/ID/cancel`); the operator can too, there or with `POST /playtest/work/cancel?id=ID`. Finished games
keep their results and replays. Games not started are never played. A game being played counts for nobody, and its bots'
places are free at once: the relay's own games stop, and a bot API bot sees `ABORTED`. A game that a worker (the VM's, a
Cloud Run task, the stream) is playing runs on there, and its result is refused. The playtest then counts toward the
person's day as a set of the games that were started, or not at all if none was; the bots' daily counts have only started
games anyway.

**Whose turn.** A bot's free place goes to the set that has waited longest, whichever player takes it (the relay's own
runner or the VM worker): the others pass until it has its game. It is not kept for a set that couldn't start now (its
player is gone, or its other bot is full or down), and at most 15 minutes at a time, after which one game of another set
passes. Users' sets come before the Arena's and idle ones, and sets of up to 8 games before big runs.

**When the relay is replaced** (a deploy), the new one changes nothing until the old one has stopped. Then it reads the
records again and takes in the results that landed in between, kept in the store under `playtest/inbox/`, before any game
starts. Requests wait up to 45 s for that. Games the relay itself was playing start again from day 1, so `deploy/relay.sh`
refuses while a playtest somebody asked for isn't finished (`INTERRUPT_PLAYTESTS=1` for an urgent fix or rollback).

An outside seat in a worker's game is still the bot's own caps (`at_once`, `per_day`) and health. The
worker sends each of that seat's decisions to `POST /playtest/work/act?id=ID&n=N&seat=K` (worker token; K is the player, needed when both are outside bots; the
body as an HTTP seat's request: `state`, `powers`, `dives`, `banned`), and the relay asks the bot
through the same hosted or connect path as its own games (`HostedRunner.ask`, act v1, the bot's
token). It answers with the action, or 502 `{"error"}`, which the worker's referee counts as a
strike. The relay logs each such failure (Strikes, below). With `&ask=` (the decision's own id, 16 to 40
hex digits) a request sent again after a 5xx or a lost connection gets the same answer, and the bot isn't asked twice. A
relay that is replaced while the bot thinks answers 503 `{"handed": true|false}`, whether the bot has the question. The
worker sends that on as `&handed=1` or `0` (`?` when it doesn't know), and the next relay waits for the bot's answer. An illegal action is judged by the worker's
own referee, so the worker reports those to `POST /playtest/admin/strikes?id=ID&n=N`.

**A bot that fails.** An open bot that makes an illegal move, runs out of its compute allowance or crashes
stops its game. The worker uploads the storyboard so far with `meta.bot_fault` = `{"seat", "kind":
"illegal" | "timeout" | "crash", "day"}`; the slot ends in state `"fault"` with the reason ("JakeMan made
an illegal move on day 12") and keeps its replay. It is not replayed (the same seeds fail the same way), is
refunded like a game that couldn't be played, and counts in no report: not a win for the other bot, nothing
on the map's sides. An outside bot's failures are strikes, as before.

**Two bots' reports.** With two different bots, `report.bots` has each bot's wins in all and `"as"`: its wins
and games as player 1 and as player 2. A stronger bot shows in a bot's total, a map that favors a side in
the seats' totals. The page shows that table instead of the seats' balance verdict.

**Job** (claim's answer): as before (`id`, `n`, `map`, `cos`, `seed`, `swap`, rules), plus
`"lineup": [A, B]`, each `{"kind": "house", "id": VARIANT, "label", "note"}` (a FlakBot's label is
its name, its id the variant to play) or `{"kind": "outside", "name",
"label"}`, and `"bot"` (the variant) when one variant plays both seats. In a game, player 1's
bot is `lineup[1 if swap else 0]`.

**Report** (`GET /playtest/api/p/ID.json`): `"lineup"` as in the job, except FlakBot's id is
`"flakbot"` (the variant stays private), and outside entries carry `author`, `link`, `version`;
an entry with an AWBW account carries `awbw`, its username (FlakBot: `"FlakBot"`; an outside bot:
the registry's optional `awbw`), and the page links `https://awbw.amarriner.com/profile.php?username=NAME`
(never fetched), else the bot's `link`. The page's header shows each player's CO portrait, CO and
bot. COs stay with the seat (`cos[0]` is player 1 in every game); with two different bots, A plays
player 1 in odd-numbered games and B in even ones, and the header says so per player; `report.seats` stays per player (1 and 2). With two different bots,
`report.bots` = `{"A": {"label", "wins", "rate", "lo", "hi"}, "B": {...}, "draws", "decided",
"a_share": [lo, hi], "separates"}`: each bot's wins over both seats with a 95% Wilson interval, and
whether A's share of the decided games leaves out 50%. Lists (`/recent`, `/mine`) carry `"lineup"`
as two labels.

## Maps of more than two armies

A map of 3 to `PLAYTEST_MAX_ARMIES` (12) armies is played by two teams or as a free-for-all, on up to
`PLAYTEST_TEAM_MAX_SIDE` (50) tiles a side and `PLAYTEST_TEAM_MAX_AREA` (2,500) in all.

- **Sides.** `"teams"` in the request, the record, the job and the public record: each player's side in
  turn order, `"1"`, `"2"`, ... (side 1 has the first player). None in the request: `suggest_teams`, two
  equal halves of the map for an even number of armies, a free-for-all for an odd one (AWBW's map data says
  nothing about teams). `GET /playtest/api/map` gives the same suggestion. `"cos"` has one CO a player.
- **Bots.** With two sides, bot A plays every seat of side 1 in even slots and of side 2 in odd ones. With
  more, one bot plays every seat. Registered bots play 1v1 only.
- **Who plays them.** The VM's worker only, never the stream or Cloud Run. It plays one long game at a time
  (`LONG_LANES`: a FlakBot against another bot, or `LONG_MINUTES` or more on a team map), so quick sets keep a
  lane; long sets take turns, a game each. A game may take hours: its claim lasts while its progress keeps coming, and
  the worker keeps each game's actions (`PLAYTEST_STATE_DIR`), so a restarted worker goes on with it, and a
  finished game waits for a relay that is restarting.
- **Report.** `wins`, `seats` and `series` are by side; `bots` as in 1v1, `"as"` by side. `players`: each
  player's average income and properties on days 5, 10, 15 and 20, the games it was knocked out in (`out`,
  `out_day`) and first of all (`first_out`), and in a free-for-all its average place (`place`: the winner,
  those left by properties, then the others, the last one gone first).

## How a playtest uses an outside bot

- The operator registers a bot (below). `GET /playtest/api/bots` lists the enabled ones with their
  rules, caps, total playtest games and whether they're up. The form offers a bot only when the
  map size, fog, funds and both COs are inside its rules, and the relay checks the same on
  `POST /playtest/api/new` (`"bot": NAME`).
- An outside bot plays both seats (mirrored, seats swapped every other game), or one seat against an
  in-house bot (above). Playtests with an outside bot are never featured on the stream.
- With the bot on both seats, the relay plays these games itself (`HostedRunner`, worker `"hosted"`, on the lease holder), so a
  game costs no new machine. libaw's referee (`awbw-replay --match`, with `MATCH_STORYBOARD` for
  the replay) runs one process per game. Both seats are HTTP agents on the relay's loopback
  (`/playtest/hosted/KEY/act`, KEY random per game). Each request is turned into act v1 and sent to
  the bot. While it waits, the referee blocks on a socket and the relay awaits, so waiting uses no
  CPU. `PLAYTEST_HOSTED_MAX` (default 4) caps games at once across all bots.
- The legality check, strikes and time limit follow
  [act v1](https://github.com/collinjackson/libaw-arena/blob/main/docs/act-v1.md):
  - The referee checks each answer against the legal actions of the seat's view. An error, a reply
    that isn't an action, or no reply within `think_ms` + 5 s ends the turn as a strike.
  - An illegal action is a strike but doesn't end the turn (libaw's `MATCH_ILLEGAL_WAITS=1`; rated
    games don't set it, so there it does). An illegal move makes its unit wait: at the end of the
    path it asked for if that path is legal and the unit may stop there, else where it stands. An
    illegal build or power, or a move of a unit that can't act, changes nothing and the bot is asked
    again. That is for the first 5 illegal answers in a turn; the 6th ends the turn.
  - After 300 actions in a turn, the turn ends.
  - 10 failed calls in a row stop the game, and it goes back in the queue (3 tries).
- Reports name the bot, its author, link and version (`rec["bot"]`). The bot's total playtest games
  are in the registry (`played`). What the public sees of strikes is below.

## Strikes

**Public: which turns ended early, and why in plain words** (`server/turn_notes.py`). Anyone who may see the
playtest sees:

- on the replay's turn, `"cut": {"kind": "illegal" | "late" | "error", "why": "tried to unload a unit at sea, which
  isn't allowed", "step": 8}` (`step`: the action's number in the turn, null when unknown). The words are always
  turn_notes.py's own: never the referee's message, the bot's reply, an address or a turn file.
- when the turn went on, `"swaps": [{"kind", "why", "step", "did", "at", "unit"}]` instead: `did` is `"waited"` (the unit
  waited) or `"ignored"` (skipped: a build or a power, say), `at` how many steps the turn had by then (null when unknown),
  `unit` the unit that waited.
- on the record's slot, `"cuts": [{"turn", "day", "seat"}]` (`turn`: the storyboard's index); the playtest's page
  links to each.

In a fog game still being played, a refused action is only "sent an action that isn't allowed", and the replay
page says nothing about units that didn't act. The finished game has the whole note.

Notes are added as a game is stored, live ones too. A game from before notes gets them as it is served, from the
log below; if a worker played it more than once, it gets none (the log doesn't say which try a strike was in).
The replay page itself counts the units that didn't act (`web/turn-notes.js`).

**Operator only: the log.** No strike count is in a report or a stored game (the relay drops `meta.strikes`
before storing and when serving older games). Each strike is a line of the store's `playtest/strikes/ID.jsonl`, for debugging rules differences
between engines:

```json
{"at": 1766246400, "playtest": "d4f3405673", "game": 1, "day": 6, "seat": "2", "bot": "ExampleBot (B)",
 "kind": "illegal", "message": "unit 12 can't reach (4, 7)", "action": {"type": "move", ...}, "legal": 38,
 "did": "waited", "story_step": 4,
 "ref": {"game": "playtest/g/d4f3405673-1.json.gz", "turn": 11, "step": 3}, "state": {"gameState": {...}}}
```

- `kind`: `illegal` (the referee refused the action; `message` is the engine's reason), `late` (no
  answer within `think_ms` + 5 s) or `error` (an error status, a reply that isn't an action, the bot
  unreachable; `message` says which). `action` is what the bot sent (null when it sent none).
- `seat`: the player (1 moves first); `bot`: the bot on that seat in that game (hosted games name
  the side, `(A)` or `(B)`).
- `legal`: how many legal actions the seat had (null when the referee doesn't say: worker-played games).
- `ref`: the stored game (`GET /playtest/api/p/ID/game/N.json`), `turn` its storyboard line and
  `step` the action within that turn (null when unknown).
- `did`: what the referee did: `waited` (the unit waited instead), `ignored` (nothing changed, the bot
  was asked again) or `ended` (the turn ended). `story_step`: how many storyboard steps the turn had
  by then, a `waited` unit's own move included (a wait in place adds none). Both are left out when the
  referee doesn't say, as in rows from before they existed: then the turn ended.
- `state`: the turn file the bot was sent (its view; fog applied), kept for the first 10 strikes of a
  game (`playtest.STRIKE_STATES`); later ones have only `ref`.

Sources: hosted games, libaw's referee writes each strike (`MATCH_STRIKES=FILE`) and the relay adds
its reason for the failed calls; worker-played games (an outside bot against FlakBot, and Arena sets),
the relay logs the outside seat's failed calls in `outside_act`, and the worker posts the illegal ones
its referee refused (exhibit's strike lines on stderr, with the action the bot sent and its turn file)
when the game ends, before its result. So a worker-played game being played shows late answers and errors at
once, and refused actions only when it's over; hosted games show both at once.

Routes (bearer `EXHIBITION_TOKEN`, as the other `/playtest/admin/*` routes):

- `GET /playtest/admin/house-bots` -> every bot that Battle Lab runs itself, with all its fields, and the changes, the newest first.
  `POST {ID: {FIELD: value}}` changes them at once, without a restart; `null` goes back to what the code says. Fields: `name`,
  `author`, `picture`, `note`, `version`, `link`, `license`, `on`, `rules`, `minutes`, `lanes`, `max_games`, `month_usd`
  (`flakbot` and `flakbot-13`: the name, author, note, version and `on`). An ID never changes. A new name also becomes the bot's
  title in the League, and its old page address leads to the new one. A new ID with a `kind` (`cloud`, `vm` or `browser`) adds a
  bot, if whoever plays it has its module. `{"undo": true}` says which change would be undone, `{"undo": N}` undoes change N
  (409 if that bot has changed since). What a record can't do is in `server/house_bots.py`.
- `GET /playtest/admin/home-bots` -> `{"bots": {NAME: on}, "month_usd", "limit_usd"}`; `POST` with `{NAME: true or false}` turns home bots
  on and off at once. They are `HOME_BOTS`: our own bots that only the Cloud Run job's image has, off until turned on. They have their own
  part of the month's limit (`PLAYTEST_HOME_USD`), and their games never go to the VM;
- `GET /playtest/admin/strikes?id=ID[&states=0]` -> `{"id", "strikes": [..]}` (`states=0` leaves out the turn files);
- `POST /playtest/admin/strikes?id=ID&n=N` with `{"strikes": [{"bot", "kind", "message", "seat", "day",
  "turn", "step", "action", "legal", "state", "did", "story_step"}]}` (at most 400 a call): a worker's own referee's strikes.

### Two ways for an author to connect

| mode | the author runs | the relay |
|---|---|---|
| `hosted` | an HTTPS server: `GET ENDPOINT/health`, `POST ENDPOINT/act` with the bearer token (act v1, as in the Arena) | calls the endpoint |
| `connect` | [`tools/playtest-bot-worker.py`](../tools/playtest-bot-worker.py) on their own machine, no inbound port ([author spec](playtest-bot-worker.md)) | queues requests; the worker long-polls `POST /playtest/api/bot/poll?bot=NAME&slot=S` and answers `POST /playtest/api/bot/reply?bot=NAME&id=ID`, both with the bot's token. `slot`: the polling thread's own name; a request handed to a slot that polls again before answering is handed to it again (its poll's answer was lost on the way) |

A connect-mode bot is "up" while its worker polled within the last minute.

### Reply formats

Replies are parsed by `parse_reply` through `REPLY_FORMATS`. Only `"act"` (act v1 actions) exists.
An AWBW-shaped reply (AWBW's own action records) is the extension point. It waits for the first
author who wants it: add `REPLY_FORMATS["awbw"]`, which turns that author's records into act v1
actions, and allow `"reply": "awbw"` in `clean_entry`.

## Operator: register a bot

Both routes take the worker token (`EXHIBITION_TOKEN`, the `battle-lab-exhibition-token` secret),
as the other playtest operator routes do.

```sh
RELAY=$(gcloud run services describe battle-lab --project comtower --region us-central1 --format 'value(status.url)')
OP="Authorization: Bearer $(gcloud secrets versions access latest --secret battle-lab-exhibition-token --project comtower)"

# 1. The token, from the author (sent privately), into Secret Manager, readable by the relay only.
printf %s "$TOKEN_FROM_AUTHOR" | gcloud secrets create playtest-bot-NAME --project comtower --data-file=-
gcloud secrets add-iam-policy-binding playtest-bot-NAME --project comtower \
  --member serviceAccount:battle-lab@comtower.iam.gserviceaccount.com --role roles/secretmanager.secretAccessor
# (a new token later: gcloud secrets versions add playtest-bot-NAME --data-file=-; the relay rereads within 10 min)

# 2. The entry. mode "hosted" needs "endpoint" (https); mode "connect" has none.
curl -sS -X POST "$RELAY/playtest/admin/bots" -H "$OP" -H 'Content-Type: application/json' -d '{
  "name": "NAME", "author": "Their Name", "link": "https://github.com/them/bot", "version": "1.0",
  "mode": "connect",
  "rules": {"max_side": 30, "max_area": 600, "fog": false, "funds": [1000], "cos": null},
  "caps": {"at_once": 1, "per_day": 40}, "think_ms": 10000}'

curl -sS "$RELAY/playtest/admin/bots" -H "$OP"                          # the registry
curl -sS -X DELETE "$RELAY/playtest/admin/bots?name=NAME" -H "$OP"     # remove (reports keep the credit)
```

**Never trained on.** `NO_TRAIN` in `server/playtest_bots.py` names the bots shared on the promise that
no bot is trained or tuned on their playtest games (JuggerMaster). Every set with one, whoever it plays,
carries `"no_train": true`: the record, the job, the stream's tag, and each stored game's meta.

`"arena": true` lets the bot play in Arena games (below). It is false unless set: only set it when
the author has said yes to the Arena, not just to playtests. A bot whose author agreed to playtests
only can never get it (`NEVER_ARENA`).

`"awbw": "USERNAME"` (optional): the bot's AWBW account; reports link its profile (e.g.
`"JuggerMaster_BOT"`). Without it they link `link`.

`"label"` (optional, 40 characters): the bot's public name when it has no AWBW account (form,
reports, game seats), e.g. `"Commander Wars AI"`; else its registry name. `"note"` (160): what the
form shows under the bots when it is picked (how it plays, how strong, how fast). `"license"` (40):
shown with the author and a Source link on the form and the report, e.g. `"LGPL-3.0"`.

`"free_games"` and `"credit_per_game"` (optional): a set with this bot in its lineup is free up to
`free_games` (8 by default; 8 or an even number from 10 to 100) and costs `credit_per_game` (1 by
default; 0.5 to 5 in halves) a game above that, rounded up. The form's Games list and the 402 message
follow them. `commanderwars`: 16 free, half a credit a game.

`"operated": true` (connect mode only): Battle Lab runs the bot itself, on its own jailed machine
(awbw-bot's outside-bot host). Its games' seeds show from the start, its job entries say
`"operated": true`, and the Arena runner rates its Arena games under its label as the brain (other
outside bots' Arena games stay unranked).

`"enabled": false` keeps an entry but stops offering it. `"hidden": true` keeps an enabled entry off
`GET /playtest/api/bots` (so the page doesn't offer it) and refuses it in anyone's playtest but the
operator's: a bot being set up, tested through operator playtests. `token_secret` defaults to
`playtest-bot-NAME` (in `PLAYTEST_BOT_SECRET_PROJECT`, default the relay's project). Locally,
`PLAYTEST_BOT_TOKEN_NAME` (upper case, `-` as `_`) stands in for the secret.

## Credits and the monthly cap

- Playtests of up to 8 games are free, as before. 10 to 100 games (even) cost 1 credit per game
  above 8. A bot in the lineup may set its own (`free_games`, `credit_per_game`, above): the
  Commander Wars AI is free up to 16 games and half a credit a game above. The credits are taken when the playtest is asked for, and given back for games that
  weren't played (failed or cancelled). When its requester cancels a set, a game being played then isn't given back.
- Credits are per Twitch login and granted only by the operator. There is no way to buy them.
- A login can also get a monthly allowance (`"monthly": n` on the same route): on its first use each
  month (UTC) the balance is filled back up to n, never lowered. `"monthly": 0` stops it.

```sh
curl -sS -X POST "$RELAY/playtest/admin/credits" -H "$OP" -H 'Content-Type: application/json' \
  -d '{"login": "their_twitch_login", "add": 92, "note": "league map pool"}'      # negative "add" takes back
curl -sS "$RELAY/playtest/admin/credits?login=their_twitch_login" -H "$OP"     # balance, granted, spent, log
```

- Every claimed game adds its backend's estimated cost to `playtest/compute/YYYY-MM.json`:
  - Cloud Run task: `PLAYTEST_GAME_USD_CLOUDRUN`, default $0.05 (2 vCPU and 1 GiB for about 20
    minutes);
  - the relay's own hosted-bot games: `PLAYTEST_GAME_USD_HOSTED`, default $0.002;
  - the bot VM and the stream: $0.

  Past `PLAYTEST_MONTHLY_USD` (default $30), big runs start no new games until the month (UTC)
  rolls over, and the page says when they resume. Smaller playtests go on. Big runs also wait
  behind every smaller playtest in the queue.
- Big-run reports have a **Seats** card: each seat's win rate with a 95% Wilson interval. A verdict
  line says whether the sample separates the seats, which it does when the interval for the first
  seat's share of decided games leaves out 50%.

## Arena games from playtests

The code is `server/arena_schedule.py`. The Arena (the `/arena` page, the stream, its market and
leaderboard) gets its games from the playtest queue: a scheduler queues small bot vs bot sets
("arena" sets, `rec["arena"]`), the Arena runner claims them as the stream, and each game is shown as
an Arena game. A market opens on it as on every Arena game: the market follows whatever game the
feed shows, so there is no second market system.

- **Maps:** a map whose playtest its requester made public (the form's "may be featured on the
  stream"; `rec["featurable"]`), or a map in the Arena's pool (`"pool"`: AWBW map ids). The newest
  public playtest of a map gives the set its COs and rules, when the lineup plays them. Pool maps get
  random COs from `"cos"` and standard rules. A map is used only if its map_info is already in the
  store; the scheduler never fetches from AWBW.
- **Bots:** `"lineups"`, `[A, B]` pairs taken in turn, of in-house variants (`search`, `greedy`,
  `learned`) and registered bots whose entry has `"arena": true`. The relay checks the flag when a
  lineup is set, when a set is queued, when the stream claims a game, and on each of the outside
  seat's moves.
- **The queue:** Arena sets wait behind every user's playtest. Only the stream claims them, with
  `"arena": true`, after any user's featured game. The VM worker, Cloud Run and the hosted runner
  never take them. They don't count toward the queue cap (`QUEUE_CAP`). Each Arena game claimed adds
  `PLAYTEST_GAME_USD_ARENA` (default $0.002) to the month's compute estimate. Once the month's cap is
  reached, no Arena set is queued or claimed.
- **Switches:** the scheduler is off until the operator turns it on. The Arena runner asks for these
  games only when its own switch says so, and plays its own rotation otherwise.

```sh
curl -sS "$RELAY/playtest/admin/arena" -H "$OP"     # config, queued sets, candidate maps
curl -sS -X POST "$RELAY/playtest/admin/arena" -H "$OP" -H 'Content-Type: application/json' -d '{
  "on": true, "pool": [36927, 77060], "lineups": [["search", "greedy"], ["search", "search"]],
  "ahead": 2, "games": 2, "max_days": 20}'
# "maps": {"ID": map_info} stores a pool map's map_info from a copy you keep (never replaces one);
# "tick": true queues a set now, even with the switch off.
```

A set's record (`/playtest/api/p/ID.json`, unlisted) lists each game's Arena game id
(`slots[].arena_game`).

## Idle playtests on the stream

The code is `server/idle_playtests.py`. When the stream has no user's featured game and no Arena set
to play, it may show an idle playtest: a short playtest of an outside bot that agreed to map
playtests (JuggerMaster_BOT) against an in-house bot. These are playtests, never Arena games: the
records have no `"arena"`, the bot's entry keeps `"arena": false`, and the runner records nothing of
them (no result, leaderboard or rating). Every board on the stream is labeled "Map playtest", with the
map and both bots credited.

- **Maps:** any map of a finished public playtest a user asked for, then generated maps
  (`tools/idle_maps.py` sends `tools/mapgen_nightly.py`'s batches, credited "Generated with
  awbw-map-generator by Eurgg"). A map shown in the last `window_sets` idle sets or `window_hours`
  hours isn't picked again.
- **Bots:** `"lineups"`, `[A, B]` pairs of one outside bot and one in-house bot (`flakbot`, `search`,
  `learned`, `greedy`). `"later"` keeps pairs of two outside bots, which nothing schedules yet.
- **The queue:** the stream claims these with `"idle": true`, and gets one only while no user's
  playtest has a game waiting. Each outside bot keeps `reserve_at_once` games at once and
  `reserve_per_day` games a day free for users. Each game adds `PLAYTEST_GAME_USD_IDLE` (default the
  Arena's) to the month's compute estimate; none is claimed once the cap is reached.
- **Markets:** the stream's market may open on these games, and the in-house model desks may bet. API
  bets from anyone else are refused (403) on every map playtest's game, featured user games included.
- **No training:** records, jobs, kept games (`meta.no_train`) and stream boards
  (`exhibition.playtest.no_train`) say `no_train`. Their boards are kept under `playtest-turns/`, not
  `arena-turns/`, and `tools/fit_house.py` skips any `no_train` board.
- **Switches:** the relay's (below) and the runner's `EXHIBITION_IDLE_PLAYTESTS=1`. Both are off by default.

```sh
RELAY=... EXHIBITION_TOKEN=... python3 -I tools/idle_maps.py          # generated maps to the relay
curl -sS "$RELAY/playtest/admin/idle" -H "$OP"                         # config, queued sets, candidate maps
curl -sS -X POST "$RELAY/playtest/admin/idle" -H "$OP" -H 'Content-Type: application/json' -d '{
  "on": true, "lineups": [["juggermaster", "flakbot"], ["juggermaster", "learned"]],
  "window_sets": 8, "window_hours": 24, "reserve_at_once": 1, "reserve_per_day": 10}'
```
