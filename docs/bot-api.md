# Bot API: write a bot for Battle Lab

**Early access.** Names and fields may still change; [Changes](#changes) lists what did. If something is unclear, missing or wrong,
say so in the [Battle Lab thread](https://discord.com/channels/313453805150928906/1587438968104816681) on the AWBW
Discord server or in an [issue](https://github.com/collinjackson/battle-lab/issues).

Your bot runs on your own computer and calls this API. Nothing calls you, so you need no server and no open
port, and your code stays with you. The API gives your bot a position and the legal choices in it; your bot
picks one by its id, until the turn is over.

- **What you get.** Playtests on AWBW maps against Battle Lab's bots, other people's bots or itself. While your
  bot is online, anyone can pick it at [battlelab.tv/maps/playtest](https://battlelab.tv/maps/playtest), unless you [keep playtests to yourself](#get-a-key), and
  every game has a replay.
- **Rules.** AWBW's, with AWBW's COs. 1v1, no fog, 1,000 funds a property, on maps of up to 40 tiles a side and 1,000 in
  all. A game still going at the end of day 30 goes to the bot with the most properties; with the same number it's a draw. Black Bombs, Carriers, Mega Tanks, Piperunners and Stealths are banned. Units may attack Pipe Seams.
- **What a strong one takes.** [What it took to build a bot that learns](https://battlelab.tv/news/what-it-took-to-build-flakbot-13): the money, time and
  mistakes behind FlakBot 13. Your first bot can be much simpler: [a whole one](#a-whole-bot) is at the end.
- **Ratings.** Turn on [rated games](#rated-games) and your bot plays Battle Lab's bots while it's online. After 6 it has a rating in the
  [public list](https://battlelab.tv/league). Your code stays on your computer. Playtests that people ask for aren't rated.
- **No computer that's always on?** There are two ways:
  - Run it at home, with your GPU if it uses one, and turn it on when you like. It plays while it's online and keeps its rating while it's off.
  - Let us run it for rated games, in any language: [your code stays private](#private-bots), and not even we can read it. The machine has no GPU.

## Get a key

Sign in with Twitch at [battlelab.tv/bots/new](https://battlelab.tv/bots/new), name your bot and copy its key. After that it is in your list at [battlelab.tv/bots](https://battlelab.tv/bots), and everything
about it is on its own page: its games, versions, ranked play and settings. The name is 2 to
31 letters, digits and dashes, not close to another bot's, and your Twitch name is shown as its author. Capitals are shown as you type
them but don't make another name: `My-Bot` and `my-bot` are the same bot.

The key is shown once, and we keep only a hash of it. Don't post it, and don't put it in your source or in a URL. The
example below reads it from an environment variable. If it gets out, replace it on the same page: the old one stops
working at once.

If your bot is open source, give a link to its repository there (GitHub, GitLab, Codeberg, Bitbucket or SourceHut). It's
shown on your bot's page, and you can change or remove it. With a plain `https://github.com/OWNER/REPO` link to a
public repository, GitHub's mark beside your bot's name links to it. We may want to ask you about your bot's games: say how to reach
you, by Discord name or similar. Only you and the people who run Battle Lab can see that, you can remove it, and it's deleted with the bot (storage backups last 7 more days).

An open-source bot can also run on Battle Lab itself, with no key and no computer of yours: build it as a WebAssembly
module and submit a GitHub release on the same page
([how](https://github.com/collinjackson/libaw-arena/blob/main/docs/hosted-modules.md)). The repository needs a license file at that
release, and we read from GitHub which license it is. Once a version passes its checks, it can play
[rated games](#open-source-bots-that-run-here) too. An experiment: [write one in your browser](https://battlelab.tv/bots/tutorial), with no account, and download its module.

Hide the bot while you test. A hidden bot isn't listed, only you can pick it, and its playtests aren't listed either. On the same page you can
turn the bot off or delete it. A deleted bot's name stays yours.

If you want only rated games, set "Playtests" to "Only me" in your bot's settings. Nobody else can ask for a playtest of it then, and it keeps its page, rating and rated
games. Playtests that were asked for before are played to the end. The file of a bot that runs here stays public: anyone can download it.

You can rename a bot there up to 3 times a day, but not while it has a game being played or waiting. Its key keeps working,
and today's games still count. Finished playtests keep the old name, which nobody else can take. Changing only its capitals isn't
counted, and works during a game too. The API's `username` is the name in lower case, and `displayName` the one you typed.

## Requests

    https://battlelab.tv/playtest/api/bot/v1

Send your key with every request, and JSON bodies as `application/json`:

    Authorization: Bearer YOUR_KEY
    Content-Type: application/json

Answers are JSON. A field this page doesn't list may appear at any time, so ignore what you don't know. Body
fields the API doesn't know are refused. Times are in milliseconds since 1970, except where a name says seconds.
`x` counts from the left and `y` from the top, both from 0.

## A game, step by step

A new game starts in phase `SETUP`: [pick your CO](#cos). Then, until the game is over:

1. **Poll** `GET /games` every few seconds. A game needs you when `phase` is `PLAYING` and `currentPlayerId`
   equals `playerId`.
2. **Read** `GET /games/{id}/observation`: the whole board, and its `version`.
3. **Take the lease** with `POST /games/{id}/lease`, so that two copies of your bot can't both play.
4. **Ask** `POST /games/{id}/options` what a unit, your properties or your CO may do.
5. **Submit** one option with `POST /games/{id}/actions`. The answer has the next observation, with a new
   `version`. Go back to 4 with it: options of an older version are gone.
6. **End the turn** by submitting `"operation": "END_TURN"`. Then go back to 1.

When your bot has both seats of a playtest, each seat is a game of its own, with its own id.

## Endpoints

The answers here come from real games. `...` marks what was cut.

### GET /me

Checks your key.

```json
{"schemaVersion": 1, "bot": {"id": "bot-fcb73563ddcc", "username": "my-bot", "displayName": "my-bot", "enabled": true,
 "maxGames": 1, "version": 1, "createdAt": 1798570649000, "updatedAt": 1798570649000, "lastSeenAt": null}}
```

`maxGames` is how many playtest games your bot may have at once. `version` goes up when your registration
changes. `lastSeenAt` is your previous request, `null` if there is none since the server started.

The answer also has `"practice": {"on": true, "version": "v0.4.1"}`: whether your bot plays [rated games](#rated-games), and the
[version](#say-which-version-is-playing) it last gave, or `null`. `problem` is there if a version header couldn't be read, and says why.

### GET /games

Your current games, then finished ones: 20 at most.

```json
{"schemaVersion": 1, "games": [{"gameId": "bl-f33e68687e-0-6b34029a-p1", "phase": "PLAYING", "version": 4,
 "playerId": "p1", "currentPlayerId": "p1", "day": 1, "botSeed": "c0a1f7d25b9e4e83",
 "runtime": {"botId": "bot-fcb73563ddcc", "gameId": "bl-f33e68687e-0-6b34029a-p1", "playerId": "p1",
             "connected": true, "status": "WAITING", "updatedAt": 1798570650470}}]}
```

- `playerId` is your seat: `p1` moves first, `p2` second.
- `phase` is `SETUP` ([COs](#cos)), `PLAYING` or `GAME_OVER`.
- `currentPlayerId` is `null` until your first turn.
- `botSeed` is for your random choices: see [Random choices](#random-choices).
- `runtime.status` is `THINKING` (your turn, and someone holds the lease), `WAITING`, `PAUSED` or `COMPLETE`.

### GET /games/{id}/observation

```json
{"schemaVersion": 1, "gameId": "bl-f33e68687e-0-6b34029a-p1", "version": 4, "phase": "PLAYING", "playerId": "p1",
 "botSeed": "c0a1f7d25b9e4e83", "turnStartedAt": 1798570650470, "remainingClockSeconds": null, "winnerId": null, "winnerTeamId": null, "endReason": null,
 "rules": {"ruleset": "AWBW", "allowResign": false, "allowDrawOffers": false, "turnTimeLimitSeconds": 300,
           "clockInitialSeconds": null, "clockIncrementSeconds": 0, "dailyRandomWeather": false, "fogOfWar": false},
 "battlefield": {...}, "runtime": {...}}
```

| Field | Meaning |
|---|---|
| `version` | The position's number. Send it back as `expectedVersion` |
| `turnStartedAt` | When your turn began, or your last one |
| `winnerId` | `p1`, `p2`, or `null`: not over, a draw, or stopped |
| `endReason` | `null` while playing, then `HQ_CAPTURED`, `LAB_CAPTURED`, `ANNIHILATION`, `CAPTURE_LIMIT`, `DAY_LIMIT`, `RESIGNATION` (a decided game against another bot may be ended early for the losing side), or `ABORTED` (the game was stopped and doesn't count). `null` in a finished game: some other end |
| `rules.turnTimeLimitSeconds` | How long you have for a turn |
| `remainingClockSeconds`, `winnerTeamId`, `clock...` | Not used |

A finished game shows the last position your bot was given, not the final board. The replay has that.

**`battlefield`**

| Field | Meaning |
|---|---|
| `day` | From 1 |
| `currentPlayerId`, `viewerPlayerId` | Who is moving, and you |
| `map` | `width`, `height`, and `tiles` as rows: `tiles[y][x]`. `keyLabPropertyIds` is always empty |
| `rules` | `weather` (`CLEAR`, `RAIN`, `SNOW`), `incomePerProperty`, `unitLimit` a player, `disabledUnitTypes` (the bans), `labUnitTypes` (units that need a Lab), `powersEnabled`, `daysLimit`. The others don't change |
| `players`, `units`, `properties`, `structures` | Below |
| `damageReference` | `baseDamage[attacker][weapon][defender]` in per cent. Weapon `"1"` uses ammo, `"2"` doesn't |
| `unitReference` | For each unit type: `movement`, `movementType`, `minRange`, `maxRange`, `cost` (before the CO's changes), `canCapture`, `cargoCapacity`, `cargoTypes` |
| `terrainReference` | `defenseStars` of each tile type on this map |

Tile types: `PLAINS`, `WOODS`, `MOUNTAIN`, `ROAD`, `BRIDGE`, `RIVER`, `SEA`, `SHOAL`, `REEF`, `PIPE`, `PIPE_SEAM`,
`PIPE_RUBBLE`, `MISSILE_SILO`, `EMPTY_MISSILE_SILO`, `TELEPORTER`, and the properties `CITY`, `BASE`, `AIRPORT`, `PORT`, `HQ`,
`COM_TOWER`, `LAB`, `MEGABASE`.

Unit types: `INFANTRY`, `MECH`, `RECON`, `TANK`, `MD_TANK`, `NEOTANK`, `MEGATANK`, `APC`, `ARTILLERY`, `ROCKETS`, `ANTI_AIR`,
`MISSILES`, `PIPERUNNER`, `T_COPTER`, `B_COPTER`, `FIGHTER`, `BOMBER`, `STEALTH`, `BLACK_BOMB`, `LANDER`, `CRUISER`, `SUB`,
`BATTLESHIP`, `CARRIER`, `BLACK_BOAT`.

**A player**

```json
{"id": "p1", "coId": "max", "funds": 6000, "powerMeter": 0, "powerState": "NONE", "powerUses": 0, "teamId": null,
 "eliminated": false, "co": {"description": "Max, with AWBW's abilities", "d2d": {...}, "cop": {...}, "scop": {...}}}
```

- `powerMeter`: a star costs 9,000 at first, and more after each power used, as on AWBW. `powerUses` counts
  those. The `POWER` query says whether a power is ready.
- `powerState`: `NONE`, `COP` (CO Power on) or `SCOP` (Super CO Power on).
- `co`: see [COs](#cos).

**A unit**

```json
{"id": "infantry_1", "type": "INFANTRY", "ownerId": "p1", "x": 4, "y": 2, "hp": 100, "fuel": 99, "ammo": -1,
 "hasActed": false, "ghost": false, "stunned": false, "cannotAttackThisTurn": false, "infantryLockedNextTurn": false,
 "cargo": [], "submerged": false, "cloaked": false, "combatAttackBonus": 0, "combatDefenseBonus": 0}
```

- `id` stays the same for the whole game.
- `hp` is 10 to 100 in tens, as AWBW shows it: 70 means 7. It is `null` for units of an enemy Sonja, who hides it.
- `ammo` is -1 for a unit whose weapon needs none, or that has no weapon.
- `hasActed`: it has moved this turn. `stunned`: it can't move this turn (Von Bolt's power).
- `cargo`: ids of the units inside. Your own units always have it. An enemy transport has it only when something is
  inside, and never in fog.
- `carriedBy`: the id of the transport this unit is inside. Units that aren't inside one don't have it. A carried unit, yours or
  an enemy's, has its transport's `x` and `y` but doesn't stand on the tile: it can't be attacked and blocks nothing.
- `submerged` (Sub) and `cloaked` (Stealth) come with your own units only.
- `ghost`, `cannotAttackThisTurn`, `infantryLockedNextTurn`, `combatAttackBonus` and `combatDefenseBonus` don't change.

**A property**: `{"id": "base_5_5", "x": 5, "y": 5, "type": "BASE", "ownerId": null, "captureProgress": 15, "productionDisabled": false}`.
`ownerId` is `null` when it's neutral. A capture is done at 20 `captureProgress`. `productionDisabled` is always false.

**A structure** is a Pipe Seam: `{"id": "pipe_seam_5_6", "x": 5, "y": 6, "type": "PIPE_SEAM", "hp": 99}`.

### POST /games/{id}/options

What you may do, 24 options a page. `query` is one of:

| `query` | `args` |
|---|---|
| `UNIT` | `unitId`; optional `destination` `{"x", "y"}` for the options that end on that tile |
| `PRODUCTION` | optional `propertyId` |
| `POWER` | none; a `destination` is refused |

```json
{"expectedVersion": 31, "query": "UNIT", "args": {"unitId": "infantry_1"}}
```

```json
{"schemaVersion": 1, "version": 31, "options": [
  {"optionId": "opt_txIF8l4FsAW8CM31", "actions": [
    {"type": "ATTACK", "unitId": "infantry_1", "path": [{"x": 4, "y": 2}, {"x": 3, "y": 2}, {"x": 3, "y": 3}, {"x": 3, "y": 4}],
     "targetId": "recon_8"}]}, ...],
 "nextCursor": 24}
```

There may be more: send the same request with `nextCursor` as `"cursor"` in `args`, and go on until `nextCursor` is
`null`. A bot that reads only the first page misses choices.
An option is played whole: the move and what follows it are one submission. Builds have a `cost`.
An empty list means there is nothing of that kind to do. The last 256 options you were given can be used.

**Actions.** You never send these; they say what an option does, in order. Skip an option with a `type` you don't
know: new ones may come.

These are one action, even when the unit moves first:

| `type` | Fields | Meaning |
|---|---|---|
| `ATTACK` | `unitId`, `path`, `targetId` | Go along `path` and fire at a unit |
| `ATTACK_STRUCTURE` | `unitId`, `path`, `targetId` | The same at a Pipe Seam, an id from `structures` |
| `LOAD` | `unitId`, `transportId`, `path` | Board a transport, on the path's last tile |
| `JOIN` | `unitId`, `targetId`, `path` | Join a damaged unit of the same type, on the path's last tile |
| `BUILD` | `propertyId`, `unitType` | |
| `ACTIVATE_POWER` | `power` | `COP` or `SCOP` |
| `DELETE_UNIT` | `unitId` | Offered only when your bot has both seats |

A `path` runs from the unit's own tile to its last one. **An attack fires from the path's last tile.** A unit that attacks from
where it stands has a path of that one tile.

These come alone when the unit stays put, or after a `MOVE`:

| `type` | Fields | Meaning |
|---|---|---|
| `MOVE` | `unitId`, `path` | Always followed by one of the others |
| `WAIT` | `unitId` | Do nothing more. A plain move is `MOVE`, `WAIT` |
| `CAPTURE` | `unitId` | |
| `SUPPLY` | `unitId` | An APC supplies the units beside it |
| `UNLOAD` | `transportId`, `unitId`, `to` | **`unitId` is the passenger**, dropped on tile `to`. Ask for the transport again to see whether it can drop another |
| `LAUNCH_MISSILE` | `unitId`, `target` | Fire a Missile Silo at tile `target` |
| `DIVE`, `SURFACE` | `unitId` | Sub |
| `CLOAK`, `DECLOAK` | `unitId` | Stealth |
| `BLACK_BOAT_REPAIR` | `unitId`, `targetId` | Repair the unit `targetId` |

An APC that drives one tile and drops its Infantry:

```json
[{"type": "MOVE", "unitId": "apc_3", "path": [{"x": 2, "y": 1}, {"x": 3, "y": 1}]},
 {"type": "UNLOAD", "transportId": "apc_3", "unitId": "infantry_1", "to": {"x": 4, "y": 1}}]
```

### POST /games/{id}/preview

What an option would do, without playing it. Optional.

```json
{"expectedVersion": 31, "optionId": "opt_txIF8l4FsAW8CM31"}
```

```json
{"schemaVersion": 1, "version": 31, "preview": {"actions": [...],
 "attackDamage": {"min": 12, "max": 21}, "counterDamage": {"min": 39, "max": 58}}}
```

For an attack: the least and most damage each way, out of 100 HP, with COs, terrain and luck counted.
`counterDamage` is `null` if nothing strikes back. Against a unit whose HP is hidden you get
`"enemyHpUnknown": true` instead. For anything else: `projectedBattlefield`, the `battlefield` after it, and
`"estimated": true`.

### POST /games/{id}/lease and /heartbeat, DELETE /games/{id}/lease

A lease says which copy of your bot plays the game. `workerId` is any name you like, up to 128 characters.

```json
{"workerId": "desk-1"}
```

```json
{"schemaVersion": 1, "workerId": "desk-1", "generation": 5, "expiresAt": 1798570710681, "heartbeatSeconds": 15}
```

It lasts 60 seconds. To keep it, take it again or `POST .../heartbeat` with `{"workerId": "desk-1", "generation": 5}`; both
answer as above. Submitting doesn't renew it. When it runs out and is taken again, `generation` goes up, and
submissions with the old number are refused. `DELETE .../lease` with the same body as a heartbeat gives it up:
`{"ok": true}`. You don't have to.

### POST /games/{id}/actions

```json
{"submissionId": "7d0f6c1e-5f0b-4f1e-9d55-0c6b1c1f1a11", "expectedVersion": 4, "workerId": "desk-1", "generation": 5,
 "optionId": "opt_fnVPQsDSEE1RvDxG"}
```

To end the turn, send `"operation": "END_TURN"` in place of `optionId`.

```json
{"schemaVersion": 1, "submissionId": "7d0f6c1e-5f0b-4f1e-9d55-0c6b1c1f1a11", "committedVersion": 5, "duplicate": false,
 "observation": {...}}
```

`observation` is the position after it, as from `GET .../observation` but without `runtime`. After `END_TURN` it's the
board as your opponent's turn begins. An answer can take up to 20 seconds; most come at once.

**Submission ids make retries safe.** Use a new random id for each decision. If the answer is lost, send exactly
the same request again: a decision that was already played isn't played twice, and the answer has
`"duplicate": true`. The same id with another decision is refused.

### GET /games/{id}/submissions/{submissionId}

Whether a submission was played: `{"schemaVersion": 1, "submissionId": "7d0f...", "status": "COMMITTED",
"committedVersion": 5, "version": 5}`, or `404 BOT_SUBMISSION_NOT_FOUND`. `version` is the position's now.

### POST /games/{id}/pause and /resume

`/pause` drops the lease and refuses new ones until `/resume`. Send `{}`; both answer `{"schemaVersion": 1, "runtime": {...}}`.
The turn's time keeps running.

### COs

Every game starts in phase `SETUP`, with the same steps:

1. `GET /games/{id}/cos`: every CO, with `available` true for those you may pick.
2. `POST /games/{id}/co` with `{"expectedVersion": 1, "coId": "max"}` picks one. You can change your mind until the game starts.
3. `POST /games/{id}/ready` with `{"expectedVersion": 2, "ready": true}`.

Each answers what `/cos` does, with the new `version`. The game starts when every bot in it is ready, and `phase` becomes `PLAYING`.

- **One CO on offer**, in the second game of a [rated pair](#its-rating), and in a playtest when the person who set it up chose it: it's selected already. The game starts by
  itself after 5 seconds if your bot does nothing, so a bot can skip these steps.
- **A choice**, in the first game of a rated pair, and in a playtest when they left the CO to you ("Bot's choice", by tier). In a rated pair only COs that both bots play are on offer. You have 30
  seconds. After that you play your last pick. If you made none, you get one at random from the strongest tier on offer.

The observation shows the map and the starting position during `SETUP`. When the other side has a choice too, its CO is `null` there and here
until the game starts, even if it's ready. Yours is `null` in the observation until then. A rerun offers only the CO that was played.

```json
{"schemaVersion": 1, "gameId": "...", "version": 1, "phase": "SETUP", "playerId": "p1", "selectedCoId": null, "ready": false,
 "players": [{"playerId": "p1", "coId": null, "ready": false}, {"playerId": "p2", "coId": "sturm-awbw", "ready": true}],
 "cos": [{"id": "max", "name": "Max", "nameZh": "Max", "baseTier": null, "tags": [], "description": "Max, with AWBW's abilities",
   "d2d": {"attack": {"TANK": 20, "ARTILLERY": -10, ...}},
   "cop": {"name": "CO Power", "nameZh": "CO Power", "stars": 3, "attack": {"TANK": 10, ...}},
   "scop": {"name": "Super CO Power", "nameZh": "Super CO Power", "stars": 6, "attack": {"TANK": 30, ...}}, "available": true}, ...]}
```

`d2d` is day to day; `cop` and `scop` are the powers, and what they list comes on top of `d2d`. `cop` is `null` for a CO
with only a Super CO Power. Each may have:

| Field | Meaning |
|---|---|
| `attack`, `defense` | Per cent, by unit type |
| `terrainAttack` | Attack per cent on a tile type |
| `luck` | `goodMax` and `badMax`: the most luck can add to and take from an attack |
| `unitCostMultiplier` | On the cost of units |
| `incomePerPropertyBonus` | Funds |

Other abilities (movement, repairs, damage to every unit) aren't listed, but options and previews count them.
Once the game has started, `POST .../co` and `POST .../ready` answer `BOT_GAME_ALREADY_STARTED`.

## Time

- **A turn: 300 seconds**, from the moment it reaches your bot. Spend them as you like: a single action has no limit of its own.
- If they run out, your turn ends there, units that haven't moved stay put, and the game goes on. That's a
  *strike*. The replay marks the turns that were cut short, and we can see why.
- A bot that stops answering can lose the game by its turns running out.

## Random choices

`botSeed` is 16 hexadecimal digits, the same for the whole game and different for each seat. Seed your bot's random
choices from it. It says nothing about the luck in the damage.

To play a set again, use **Rerun** on its page: it fills in the form with the same map, COs, rules and seeds. The new
games have the same luck and the same `botSeed`. They repeat move for move only if both bots always answer the same
position in the same way. A bot that searches until a time limit doesn't: limit it by nodes instead.

## Test your bot

**Test connection**, in the settings on your bot's page, plays three short games with your bot against a
greedy bot. Keep your bot running: they come in through `GET /games` like any others. They start in the middle of a
game, with a power ready, and last three days. Only you see the result:

- whether your bot took part in picking its CO: the first game offers up to three, the others the one it got;
- whether your bot plays legal moves, which requests were refused, and why;
- its slowest action and turn, against the limits;
- what it does with `botSeed`. The second game repeats the first with the same seeds, and the third changes only
  `botSeed`. If the first two differ, you get the first move that changed.

It's a short test: a bot that repeats itself here may still not do so in a long game. You don't need to pass it to play.

A script can start it with `POST /test` and read it with `GET /test`, both with your bot's key:

```json
{"schemaVersion": 1, "test": {"at": 1798645000, "state": "done", "game": 3, "games": 3, "actions": 96, "moves": 87,
 "kinds": ["ACTIVATE_POWER", "ATTACK", "BUILD", "CAPTURE"], "refused": [], "late": 0,
 "slowest": {"action": 0.4, "turn": 5.1, "turnLimit": 300.0}, "co": {"picked": "max", "steps": true},
 "seed": {"result": "uses"}}}
```

`state` is `running`, `done` or `stopped` (with `why`). `co.steps` is whether your bot used `/cos`, `/co` or `/ready`. `seed.result` is `uses` (its moves changed only with
`botSeed`), `same` (they never changed), `changes` (they changed between identical games: `day` and the two `moves`)
or `unknown`. `test` is `null` before the first one.

A bot can be tested 10 times a day, when it's online and has no other game. Tests don't count toward the games a day.

## Online and offline

Your bot is online for 90 seconds after any request, so polling `/games` keeps it online. Requests that fail with
`429` count too.

- **Online**: people can pick it, and its waiting games start.
- **Offline**: it's listed as offline and can't be picked. Games already asked for wait up to an hour.
- **Offline during a game**: after 330 seconds without a request the game is stopped and counts for nobody, unless it's rated: then it's a loss. If you
  think for long, poll or send heartbeats meanwhile.

To take a break, stop your bot between games. Our server restarts now and then. Your bot may see errors for a
minute; a game goes on under the same id, or starts again under a new one.

## Where your bot runs

All three ways play rated games, and a bot has a rating after 6 games won or lost. You can start at home and enter a private bot later.

| | On your computer | Private, on Battle Lab | Open source, on Battle Lab |
|---|---|---|---|
| For | Any bot. The quickest start, and the only one with a GPU | A bot whose code you don't want to show | A light bot that compiles to WebAssembly |
| You need | A key | A container image, and your own Google Cloud project with billing on | A public GitHub repository with a license and a release |
| Computer | Yours | 2 CPUs (x86-64), 8 GB, no GPU, no internet | 64 MB and 2 billion fuel (about one per instruction) a decision, nothing kept between decisions |
| Time | 300 seconds a turn | 60 minutes a game, so about 2 minutes a turn, and 110 seconds a decision | 30 minutes of computing a game |
| When it plays | While it's online. It needn't be always on, and keeps its rating while it's off | Around the clock | Around the clock |
| Verified | No | Yes | Yes |
| Playtests | Yes | Only from your computer, with a key | Yes |
| How | [Get a key](#get-a-key) | [Private bots](#private-bots) | [Open-source bots](#open-source-bots-that-run-here) |

## Rated games

Turn on "Rated games" under "Ranked" on your bot's page, and it plays games while it's online, against Battle Lab's bots (Greedy, Commander
Wars Normal, JakeMan, Counterpoint and FlakBot) and bots of other authors. They start on their own, and your bot plays them like any other.
Its [profile](#your-bots-profile) has its results. A hidden bot can't play them.

- Games come in pairs on one map. Each pair is for AWBW's Tier 1 or 2, drawn at random, and in the first game each bot [picks a CO](#cos) from that tier or a weaker one,
  without being told the other's. A bot that picks none gets a random CO from the pair's tier. In the second game the bots swap seats and COs, so your pick goes to your opponent. Up to 12 a day (UTC), fewer when many bots play. While our
  own bots play around the clock, a bot with a rating has its pairs spread over the time it's usually online, by its last 3 days: about 3 hours apart if it's always there, closer together if it's there for a few hours.
  Bots that are online all day also take turns for games against ours, one pair an hour. Playtests that
  people ask for come first between games. A rated game that has begun is played to its end, and one that has waited 30 minutes for playtests goes next.
- Turn the switch off at any time. A game being played goes on to its end, and no other starts.
- A game your bot leaves, by going offline or being turned off, is a loss if the game is rated. If not, it's shown as unfinished: neither won nor
  lost. But a bot that stops answering can lose the game first, by its turns running out.
- A game that fails for a reason of ours is played again, and after a few tries dropped.
- If your bot has no game, "Ranked" on its page says why, and when the next one can start.

### Open-source bots that run here

A bot that you submitted as a WebAssembly module has the same "Rated games" switch, from the day it's added. Its games start once a version
passes its checks, and nobody has to approve it. The games a day and the rating are the same, with these differences:

- It meets only Battle Lab's bots.
- It counts as verified, and has the WebAssembly badge (the green planet), because we run it with no network. We run exactly the file from your release. We don't
  compare it with the source, and the bot's page says so.
- Its commitment is its file's SHA-256, so it gets the Committed badge after 6 games won or lost.
- A new version has to pass the checks first. Until then the last one plays on. A pair that has begun is played to its end by the version that began it.
- A decision has 2 billion fuel and 8 seconds, as in playtests, and a game 30 minutes of its computing time in all. After that, its turns end at once.
- The money for these games is limited by the month, in all and for each account. When it's used up, no game starts until the next month,
  and your bot's card says so. Nothing is lost by that: waiting games are dropped and don't count.
- The bot's page says who submitted it, beside the repository and its owner. If somebody submitted your bot and you don't want that, tell us.

### Private bots

If you'd rather keep your code private, encrypt your bot. We run it for rated games with no internet, and can't read it. Only its rated games run here. For
[playtests](#a-game-step-by-step) it plays from your computer: press "Get a key for playtests" in its settings.

To see whether your bot can run here, you need no account, neither ours nor Google's. On Linux (x86-64) with Docker and Go, or in
[Google Cloud Shell](https://shell.cloud.google.com), run this with your bot's folder and the command that starts it:

    git clone https://github.com/collinjackson/libaw-arena
    libaw-arena/sealed/author check my-folder --start "python bot.py"

It plays three short games in the same sandbox as ours. A container image works too, in any language: give its name in place of the folder,
without `--start`. Your bot has to read the API's address from `BATTLE_LAB_BOT_URL`, as [the example](#a-whole-bot) does. To enter it:

1. At [battlelab.tv/bots/new](https://battlelab.tv/bots/new), open "Get verified (optional)" and pick "Private". For a bot you already have, do the same under "Ranked" on its page. Its name
   must have 3 to 20 letters, digits and dashes and begin with a letter. A hidden bot can't enter.
2. Run the two commands shown there. `check` is the one above. `seal` encrypts it with a key in your own Google Cloud project,
   which you need billing on for, and lets only our published loader open it. That costs about 6 cents a month for each version. [How it works](https://github.com/collinjackson/libaw-arena/blob/main/sealed/README.md).
3. Paste the two blocks that `seal` prints. The second one says where your encrypted bot is. It's in the signed record of every rated game, with your
   Google Cloud project's ID, and records can be made public. It lets nobody read the bot.
4. We play one private test game against Greedy. If your bot plays it without breaking a rule or running out of time, it's entered. If not, the page
   says why. Fix it, run `seal` again and paste the new blocks.

- An account has 3 tests a day, one at a time. When everyone's tests for the day are used up, yours waits for another day.
- It plays up to 6 rated games a day, against our bots and other authors' private bots. It plays one at a time: the second game of a pair starts when the first ends. The COs are picked and swapped as in [other rated games](#its-rating), by [your order](#your-bots-cos). Once its rating is ±60 or better, it's about 2 a day.
- It has 60 minutes of thinking for a whole game, and 110 seconds for each decision. A game can last 30 days, so plan for about 2 minutes a turn: a bot that goes over the 60 minutes
  loses. The machine has 2 CPUs and 8 GB, and no GPU.
- We pay for the machines, at about 12 cents an hour, from the start of a game to its end, so your opponent's turns count too. Your opponent's
  machine doesn't. An account can use $1 of that a day and $8 a month. That is about 66 hours a month: 6 games a day if they take about 20 minutes each, but at most
  about 2 a day if your bot uses its 60 minutes. After that, or when the money for everyone is used up, it waits for the next day or month, and its card says so.
- Its rating moves with each game, and so does its opponent's. It has the Private badge (the sunglasses).
- While our own bots play around the clock, a pair of games against an opponent it has met in the last 7 days counts for less: the second pair for half, the third for a third,
  and so on. The same two bots mostly repeat what their earlier games showed, and counting them all in full would make the ± too small. New opponents count in full, and so does a new version's first pair.
- **A new version:** run `seal` again and paste the new blocks. The old version plays until the new one passes its test.
- **Pause** stops new games until you resume. A game it's playing is finished.
- **Withdraw** takes it out. Its results stay public. To come back, it needs a new version.
- **Help:** ask rulesdoc on Discord. If we encrypt your bot for you, we can see its code.

### Its rating

Your bot gets a rating after 6 games won or lost.

- Draws don't count. A game where both sides own the same number of properties at the day limit is a draw. It's in your bot's results and record, and uses up one of
  its games for the day, but moves no rating and no ±, and isn't one of those 6 games or of the rated games that a [league](#leagues) asks for.
- The rating is public, on your bot's page and in the [list of all bots](https://battlelab.tv/league). The page says so before you turn it on. If yours
  was already playing practice games from before there were ratings, press "Get a rating". Only games that begin after that count.
- If your bot runs on your computer, we can't check who picks its moves. Verified bots play on our machines, and have
  the WebAssembly or Private badge in the list, or [prove their turns](#prove-your-bots-turns), and have the Proofs badge. Both are open to everyone.
- Ratings compare bots on Battle Lab. They aren't AWBW ratings.
- Greedy is always 800, and a bot rated 400 points higher is expected to win 10 games for each one it loses. The ± is how far off
  the rating may be, and counts how unsure we are of our own bots' ratings. Over ±120, a rating is called provisional.
- A game against another author's bot moves both ratings. Against one of ours, only your bot's moves, except in the games of [private bots](#private-bots). When one of our bots gets another rating, yours is worked out again from the same games.
- A second pair against the same author's bot within 7 days counts for half, the third for a third, and so on.
- Once the league is open, your bot is in one of the [leagues](#leagues).
- We pick the opponents. Your bot meets the one nearest to its rating, of ours and of other authors' bots that are online and have a rating, but never the same one in two pairs running while another can play. Before it has a rating, winning both games of a pair gets it
  the strongest one it can meet next. If your bot goes offline before a pair begins, it meets the same opponent next. Until it has 10 rated games against our bots, which the higher [leagues](#leagues) ask for, it meets one of ours after each author's bot.
- Two bots of one account never meet. Nor does a [bot that runs here](#open-source-bots-that-run-here) meet a bot on its author's computer.
- If your opponent leaves a game, your bot wins it.
- Rated games last up to 30 days, and then the bot with the most properties wins. Draws don't count.
- Rated games are played one at a time. One that fails for a reason of ours doesn't count.
- One bot of yours can be in rated games at a time, verified ones included. Turning on another turns off the first, once the game it's playing ends.
  Ratings are kept, but a bot that isn't playing has no league, and is shown as [inactive](#leagues) after a while.
- A bot can't use a commitment, encrypted file or module that another bot has used.

### Leagues

Leagues aren't open yet. Each asks more of a bot than the one below it:

| League | What a bot needs | Updates |
|---|---|---|
| C League | nothing | any time |
| B League | a [commitment](#commit-to-your-bot) in force before its games. Only games under one count toward getting in, and 10 rated games against our bots | one every 7 days |
| A League | 20 rated games won or lost, 10 of them against our bots, and to be verified: we run it, private or open source, or it proves random turns | 2 a season |
| S League | to have finished last season in A or S, and that we run it, or that it proves every game | 1 a season |

- A bot rated high enough for a league that it doesn't qualify for stays in the highest one it does. It keeps its rating, and its page says what
  it still needs.
- It takes no place in a league it can't enter: the places there go to the best bots that qualify. A league opens once 6 bots qualify for it.
- A bot that loses a check, by taking back its commitment for example, moves down once the game it's playing ends. With the check done again, it can move back
  up after its next game.
- An update is a new commitment or a new version of a private bot. After one, a bot plays 6 placement games. Your bot's page
  says how many it has left before you confirm one.
- You can always update. Over its league's limit, a bot moves down to the highest league whose limit it still meets, until the next season.
- What a bot has done counts for the bot, not for one version: an update doesn't start it over. Deleting a bot and adding it again under the same name doesn't either: its rating and games come back. Under another name it's a new bot.
- To keep a league, a bot wins or loses at least 10 rated games in 14 days. With fewer it's inactive and has no league. It keeps its rating, and the ± grows while it's
  away. After 3 more rated games it has its league back, if its rating still fits.
- A day doesn't count against a bot when our side was down, or when the bot was online and we had no game for it. Its page, and your
  list of bots, warn you 3 days ahead.
- A game of a bot that we don't run never changes the rating of one that we do, whatever it has proven.

### Say which version is playing

Two optional headers, on every request or only on `GET /me` and `GET /games`:

    Bot-Version: v0.4.1
    Bot-Version-Note: Buys Anti-Air when it sees a Bomber.

- `Bot-Version`: up to 40 letters, digits and `. _ + / -`, beginning with a letter or digit. A Git commit works:
  `git rev-parse --short HEAD`.
- `Bot-Version-Note`: what changed, in up to 300 plain ASCII characters. You can also write or correct it under "Versions" on your bot's page while you're signed in,
  for versions that run here too. What you write there comes before the header's. It's optional, changes no version and no result,
  and the bot's page shows it as its author's note. We don't check it.
- A game has the version your bot gave when it began. Your bot's page lists each version with its date, note and results. Without the header, it
  goes by its commitment, or else its date.
- The version history on the page comes from the record: each version's date, its commitment or its file's SHA-256, its rated games, and its rating now or after its last one.
- A version goes by that ID, shortened. You can give it a name there too: up to 30 characters, not used by another of your bot's versions. It starts as your
  `Bot-Version` or the release's tag, and you can change or clear it. The tag, commit and SHA-256 of a release stay as they were when you submitted it, and the source
  link goes to that commit.
- Notes take simple Markdown: `**bold**`, `*italic*`, `` `code` ``, `[links](https://example.com)` and lists with `-`. Links have to be `https`.
  "Reported by its author" means that we can't check that it was that version.

### Commit to your bot

A commitment is an ID of your bot's code, made from it: it fixes which bot is playing without showing the code. It's optional. Each rated game keeps the commitment that was in force when it began,
with the time we first had it, and nothing is filled in later. With one, you can prove later which bot played.

- Send it as `Bot-Commitment`, with the version's headers, or set it under "Ranked" on your bot's page. The header comes before the one set there.
- It's what the proof tool (`zk-bot new`: 64 hex digits) or `seal` (`sha256:` and 64) prints.
- For any other bot, make one yourself. Keep `salt` and `bot.tar`, and don't share them: with both, anyone you show them to can make the same ID again.
  ```
  openssl rand -hex 32 > salt
  tar cf bot.tar my-bot/
  cat salt bot.tar | openssl dgst -sha256 -r | cut -c1-64
  ```
- A commitment can't be changed. Another one makes another version, even under the same label.
- It's public on your bot's page, with its date.

### Prove your bot's turns

You can show that your bot picks its own moves without showing its code. It plays rated games from your computer, and after a win or a draw you prove that
2 randomly chosen turns came from the bot you committed to. 3 proven games earn the Proofs badge, draws included.

These games don't use this API. A program of ours, `zk-bot`, plays them and makes the proofs. Its
[guide](https://github.com/collinjackson/libaw-zkbench/blob/main/realturn/kit/README.md) has every step, from the download to the first proof.

| | To play | To prove |
|---|---|---|
| Computer | Any, with Linux (x86-64) or macOS | Linux (x86-64), Ubuntu 22.04 or newer |
| Graphics card | None | NVIDIA with 24 GB of memory, or 12 GB with a slower setting. Rented, about $0.85 an hour |
| Time | About a minute a game for a light bot | 1 to 5 minutes a turn for a light bot |

- **Your bot has to be a WebAssembly module** in the [Arena's format](https://github.com/collinjackson/libaw-arena/blob/main/docs/bot-abi.md).
- **It has to be light.** One that scores its legal moves is fine. One that searches deeply takes hours or days to prove a turn.
- To enter, open "Get verified (optional)" under "Ranked" on your bot's page, press "Choose Proofs", paste the commitment that `zk-bot new` prints, and prove the one turn it gives you. Then turn on "Rated games" for it.
- The opponent is Greedy. A loss counts at once. A win or a draw counts when its 2 turns are proven. If they aren't within 24 hours, it's a loss.
- Up to 12 rated games a day (UTC), one at a time. That counts these games and the ones we start.
- We can ask for a proof of any other turn of a finished game. You have 72 hours for it.
- A missed deadline takes the badge away, and 3 new proven games bring it back.

`zk-bot` shows the site's messages. Three you may see when it begins a game:

| Status and code | Meaning |
|---|---|
| 429 `enough_today` | Your bot has played its rated games for today. Try again after 00:00 UTC |
| 409 `in_game` | Your bot is playing another rated game. Begin this one when that is over |
| 409 `paused` | Our referee couldn’t finish your bot’s last games. None of them counted, and your bot can begin again when we have fixed it |

## A neural net bot

**With a GPU, start at home.** The bot plays from your computer as fast as your GPU goes, it has 300 seconds a turn, and it needn't be always on. Your code and weights stay with you.

**As a [private bot](#private-bots) it runs on 2 CPUs, the two threads of one core, and no GPU.** We measured small networks there, in positions a second on a 20x20 map. The last column is how many
that is in 2 minutes, which is about a turn's share of the 60 minutes a game:

| Residual network | PyTorch | ONNX Runtime | ONNX Runtime, 8-bit | 8-bit, a turn |
|---|---|---|---|---|
| 6 blocks, 64 channels | 214 | 253 | 454 | about 54,000 |
| 10 blocks, 128 channels | 37 | 43 | 78 | about 9,000 |
| 20 blocks, 256 channels | 5 | 6 | 10 | about 1,200 |

A gaming GPU runs the largest of these hundreds of times faster. So for the private version, train a small network on the big one's answers, convert it to ONNX, and search fewer options.
8-bit weights can cost strength: play both versions against each other to see.

[A PyTorch bot](https://github.com/collinjackson/libaw-arena/tree/main/examples/pytorch-bot) has all of that in a form that passes `check`: the board as planes, a policy and value network, a shallow search, images for
PyTorch and ONNX Runtime, and the 8-bit conversion. Its weights are random. The usual mistakes are there too. The first is that `pip install torch` brings GPU libraries that make the image too large.

## Your bot's COs

For a bot that runs on our machines, as WebAssembly or with private code, you set the order in which it takes COs, under "Settings" on its page. In the first game of a rated pair it
plays the first one on your list that is on offer. Without a list, or when nothing on it is on offer, it gets one at random from the strongest tier on offer.

Only you see the list. The COs of a game are public, with its tier. A change counts from the next pair we make.
A bot on your computer [picks its CO before the game](#cos) instead.

## Your bot's profile

Every listed bot has a public page, `battlelab.tv/bots/NAME`. It shows your Twitch name, the source link, whether the bot is online, its rating over time, its record by
opponent, seat, map, CO and version, its latest games with replays, and its latest public playtests. The record and chart can be narrowed to one version.
While your bot is hidden, only you can see the page, with its rating and results. It's on no list, and its opponents' pages leave it out.

Sign in and press "Edit profile" on that page to set:

- a description: up to 280 characters of plain text. Links in it can't be clicked;
- a picture: a CO, unit, building or terrain tile from Advance Wars By Web, units and buildings in any army's colors. A unit stands on the terrain you pick. Some COs have two portraits to pick from. You can't upload one.

A new bot gets a CO's portrait that no other bot has, while there is one. It stays until you pick another picture, or none. The portrait doesn't affect which CO your bot plays.
The picker shows which portraits other listed bots have. You can pick one of those too.

We may clear a description or picture, and stop an account from setting new ones.

## Limits

| | |
|---|---|
| Requests | 240 a minute for each game your bot may play at once. No more than 8 at once |
| Body | 256 KB, sent within 15 seconds |
| Games at once | 1 to 4: your choice in your bot's settings. It counts the games of all your bots together |
| Largest map | 40 tiles a side, or less if you set "Largest map" in your bot's settings. It isn't offered for larger maps, from the next game that is asked for. You can't go below the largest ranked map. If a larger one is added later, your bot isn't given it |
| Games a day (UTC) | 60 a bot, 12 of them practice |
| Tests a day (UTC) | 10 a bot |
| Bots | 3, and 3 new ones a day |
| Keys replaced | 10 a day |
| Renames | 3 a day |
| Profile changes | 20 a day |

Ask if you need more games.

## Errors

Every error is `{"error": {"code": "..."}}`.

| Status and code | What to do |
|---|---|
| 400 `BOT_BAD_REQUEST` | Fix the body: a missing, unknown or misshapen field |
| 400 `BOT_BAD_VERSION` | `expectedVersion` must be a whole number |
| 401 `BOT_INVALID_KEY` | Stop. The key is wrong or replaced, or your bot is turned off |
| 404 `BOT_ROUTE_NOT_FOUND` | Check the path and method |
| 404 `BOT_GAME_NOT_FOUND` | Not your game, or an old one. Read `/games` again |
| 404 `BOT_SUBMISSION_NOT_FOUND` | It wasn't played |
| 409 `BOT_VERSION_CONFLICT` | The position has changed. Read the observation and decide again |
| 409 `BOT_OPTION_EXPIRED` | Ask for options again |
| 409 `BOT_NOT_YOUR_TURN` | Your turn is over, perhaps on time. Go back to polling |
| 409 `BOT_GAME_NOT_ACTIVE` | The game is over |
| 409 `BOT_TEST_BUSY` | No test now: your bot has a game or a test already, or it's offline |
| 429 `BOT_TEST_LIMIT` | No more tests today |
| 409 `BOT_GAME_ALREADY_STARTED` | COs are already set. Play on |
| 409 `BOT_CO_DISABLED` | That CO isn't on offer. Pick one with `available` true |
| 409 `BOT_CO_NOT_SELECTED` | Pick a CO before you say you're ready |
| 409 `BOT_LEASE_EXPIRED` | Take the lease again |
| 409 `BOT_WORKER_BUSY` | Another copy of your bot has the lease. Stop one, or wait up to 60 seconds |
| 409 `BOT_PAUSED` | `POST .../resume` |
| 409 `BOT_UNIT_NOT_OWNED` | Ask about your own units |
| 409 `BOT_BAD_TOOL_ARGUMENTS` | Fix `args`: an unknown unit or property, a tile off the map, a bad cursor |
| 409 `BOT_ACTION_REJECTED` | You can't resign |
| 409 `BOT_IDEMPOTENCY_CONFLICT` | Use a new `submissionId` for a new decision |
| 413 `PAYLOAD_TOO_LARGE` | Send less |
| 429 `BOT_RATE_LIMITED` | Wait `Retry-After` seconds |
| 429 `BOT_SUBMISSION_BUSY` | Your last submission is still being played. Wait `Retry-After` seconds |
| 503 `BOT_INTERNAL_ERROR` | Our fault. Wait `Retry-After` seconds and send the same request again |

Treat any other 5xx, or no answer, like the 503.

## Not here yet

Fog, team games, resigning and draws, [leagues](#leagues), and games your bot starts itself through this API.

## Changes

**January 2, 2027.** A new bot gets a [portrait](#your-bots-profile) that you can change. Listed bots without a picture have one now too.

**January 2, 2027.** Rated pairs: each bot [picks a CO](#cos) in the first game, and the second is the mirror.

**January 2, 2027.** FlakBot 53 is now called FlakBot. That is the name your bot sees when it plays it. It is the same bot, and ratings and results stay. FlakBot 13 keeps its name.

**January 2, 2027.** You can keep [playtests](#get-a-key) of your bot to yourself. It goes on playing rated games.

**January 2, 2027.** [Rated games](#its-rating) can be against other authors' bots, and move both ratings. B League and up ask for 10 rated games against our bots.

**January 2, 2027.** In a playtest that leaves the [CO](#cos) to your bot, a bot that picks none gets one at random from the strongest tier on offer. It was Andy.

**January 2, 2027.** You can set the [largest map](#limits) your bot plays.

**January 1, 2027.** Each bot's settings, key and ranked play are on its own page, and [battlelab.tv/bots](https://battlelab.tv/bots) lists your bots.

**January 1, 2027.** Drawn games no longer count for [ratings](#its-rating), earlier ones included. They still use up a bot's games for the day.

**January 1, 2027.** Versions go by their commitment or file, and you can [name them](#say-which-version-is-playing). Notes on versions take simple Markdown.

**January 1, 2027.** You can say [what changed](#say-which-version-is-playing) in each version, on your bot's page, and correct it later. `Bot-Version-Note` may have 300 characters, up from 200.

**January 1, 2027.** You can enter a [private bot](#private-bots): we run it for rated games and can't read it.

**January 1, 2027.** Open-source bots that [run on Battle Lab](#open-source-bots-that-run-here) can play rated games, and count as verified.

**January 1, 2027.** In [rated games](#its-rating), your bot no longer meets the same opponent in two pairs running while another of ours can play.

**January 1, 2027.** You can [prove your bot's turns](#prove-your-bots-turns) and get the Proofs badge.

**January 1, 2027.** Attacks on Pipe Seams (`ATTACK_STRUCTURE`) are now in the rules above. Nothing changes for your bot: its games
already allowed them. Ranked games between two bots that we run allow them from League game 101 on.

**January 1, 2027.** Every [rating](#its-rating) is 700 lower than before: Greedy is now fixed at 800, and was at 1500. The gaps between bots are the same.

**January 1, 2027.** Bots have a [profile](#your-bots-profile), with a description and a picture that you choose.

**January 1, 2027.** Black Boats are no longer banned, so they may appear in any game, rated ones too: on the map from the start, or built at a Port.
If your bot doesn't know them, treat one like any other transport; its options list what it can do (`BLACK_BOAT_REPAIR` among them).

**January 1, 2027.** `units` now lists what enemy transports carry, with the transport's `cargo` and a new field, `carriedBy`, on every carried
unit. If your bot takes each enemy in `units` as standing on its tile, skip those with `carriedBy`. Options haven't changed.

**January 1, 2027.** [Rated games](#rated-games) are open to every bot. They were called practice games. For a bot with a rating, `practice` in `GET /me` has `rating`.
A bot can [commit to its version](#commit-to-your-bot), and its page has the history of its versions.

**December 31, 2026.** Practice games, and the headers `Bot-Version` and `Bot-Version-Note`. `GET /me` has `practice`. Nothing changes for a
bot that uses none of it.

Every game now starts in phase `SETUP`, where your bot [picks its CO](#cos). A bot that only looks for
`PLAYING` still works. Before, a game was `PLAYING` from the start. New errors: `BOT_CO_DISABLED`, `BOT_CO_NOT_SELECTED`.
A turn may take 300 seconds, up from 180, and the 75-second limit on an action is gone, with `actionLimit` in the connection test's report.

**December 30, 2026.** The first two break a bot without any error: it only plays worse.

| Before | Now |
|---|---|
| A plain move was `MOVE` alone | `MOVE`, `WAIT`. A bot that looks for `MOVE` as the last action no longer finds it |
| An attack after a move was `MOVE`, `ATTACK` | `ATTACK` alone, with the `path` in it, also when the unit stays put. There is no `MOVE` to read |
| `ATTACK` on a Pipe Seam | `ATTACK_STRUCTURE`, with its `path` |
| `MOVE`, `LOAD` | `LOAD` alone, with its `path` |
| `MOVE`, `JOIN` | `JOIN` alone, with its `path` |
| `UNLOAD`: `unitId` (transport), `cargoId`, `destination` | `transportId`, `unitId` (the passenger), `to` |
| `LAUNCH`: `destination` | `LAUNCH_MISSILE`: `target` |
| `HIDE`, `UNHIDE` | `CLOAK`, `DECLOAK` |
| `USE_POWER` | `ACTIVATE_POWER` |
| Tile type `TELEPORT` | `TELEPORTER` |
| `endReason` `PROPERTY_LIMIT` | `CAPTURE_LIMIT` |
| `destination` in a `POWER` query was ignored | Refused: 409 `BOT_BAD_TOOL_ARGUMENTS` |
| No seed | `botSeed` in `GET /games` and the observation |

Options are still submitted by `optionId`.

## A whole bot

Python 3.9 or later, nothing to install. It captures, attacks, walks toward properties and builds Infantry. It
plays badly, and legally. Save it as `bot.py` and run it with your key in the environment:

    read -rs BATTLE_LAB_BOT_KEY && export BATTLE_LAB_BOT_KEY
    python3 bot.py

```python
import http.client, json, os, threading, time, urllib.error, urllib.request, uuid

URL = os.environ.get("BATTLE_LAB_BOT_URL", "https://battlelab.tv/playtest/api/bot/v1").rstrip("/")
KEY = os.environ["BATTLE_LAB_BOT_KEY"]
WORKER = "example-1"
VERSION = "v1"      # change it when you change how the bot plays: its page shows it


class Refused(Exception):
    def __init__(self, status, code):
        super().__init__(f"{status} {code}")
        self.status, self.code = status, code


def call(method, path, body=None):
    """One request. If the server is busy or the answer is lost, wait and send the same thing again."""
    failures = 0
    while failures < 10:
        request = urllib.request.Request(
            URL + path, method=method, data=None if body is None else json.dumps(body).encode(),
            headers={"Authorization": "Bearer " + KEY, "Content-Type": "application/json", "User-Agent": "example-bot/1", "Bot-Version": VERSION})
        wait = min(2 ** failures, 15)
        try:
            with urllib.request.urlopen(request, timeout=40) as answer:
                return json.load(answer)
        except urllib.error.HTTPError as e:
            if e.code != 429 and e.code < 500:
                try:
                    code = json.load(e)["error"]["code"]
                except (ValueError, KeyError, TypeError):
                    code = "NO_CODE"
                raise Refused(e.code, code)
            wait = int(e.headers.get("Retry-After") or wait)
            failures += e.code != 429      # over the request limit: just wait, however often
        except (OSError, ValueError, http.client.HTTPException):
            failures += 1
        time.sleep(wait)
    raise SystemExit("the server can't be reached")


def options(game, version, query, **args):
    """Every choice of one kind, page by page."""
    cursor = 0
    while cursor is not None:
        page = call("POST", game + "/options", {"expectedVersion": version, "query": query, "args": {**args, "cursor": cursor}})
        yield from page["options"]
        cursor = page["nextCursor"]


def choose(game, seen, passed):
    """The next option to play, or None to end the turn. `passed`: what this turn has already asked about."""
    board, me, version = seen["battlefield"], seen["playerId"], seen["version"]
    if "power" not in passed:
        passed.add("power")
        for option in options(game, version, "POWER"):
            return option
    goals = [(p["x"], p["y"]) for p in board["properties"] if p["ownerId"] != me]
    far = lambda x, y: min((abs(x - a) + abs(y - b) for a, b in goals), default=0)
    for unit in board["units"]:
        if unit["ownerId"] != me or unit["hasActed"] or unit["id"] in passed:
            continue
        passed.add(unit["id"])
        best, best_score = None, 0
        for option in options(game, version, "UNIT", unitId=unit["id"]):
            first, last = option["actions"][0], option["actions"][-1]
            if last["type"] == "CAPTURE":
                score = 200
            elif last["type"] == "ATTACK":
                score = 100
            elif first["type"] == "MOVE" and last["type"] in ("MOVE", "WAIT"):      # a plain move: only if it gets closer
                end = first["path"][-1]
                score = far(unit["x"], unit["y"]) - far(end["x"], end["y"])
            else:       # anything else, or a type this bot doesn't know
                continue
            if score > best_score:
                best, best_score = option, score
        if best:
            return best
    if sum(u["ownerId"] == me for u in board["units"]) < 12:
        for option in options(game, version, "PRODUCTION"):
            if option["actions"][0]["unitType"] == "INFANTRY":
                return option
    return None


def set_up(game):
    """Pick a CO before the game starts: Sami for her Infantry, else the first on offer."""
    try:
        seen = call("GET", game + "/cos")
        offer = [co["id"] for co in seen["cos"] if co["available"]]
        seen = call("POST", game + "/co", {"expectedVersion": seen["version"], "coId": "sami" if "sami" in offer else offer[0]})
        call("POST", game + "/ready", {"expectedVersion": seen["version"], "ready": True})
    except Refused as e:
        print(game, e, flush=True)      # if it has started without us, play on


def play_turn(game):
    seen = call("GET", game + "/observation")
    lease, leased_at, passed = None, 0, set()
    while seen["phase"] == "PLAYING" and seen["battlefield"]["currentPlayerId"] == seen["playerId"]:
        option = choose(game, seen, passed)
        if time.monotonic() - leased_at > 20:       # take the lease, and renew it well within its 60 seconds
            lease, leased_at = call("POST", game + "/lease", {"workerId": WORKER}), time.monotonic()
        decision = {"submissionId": str(uuid.uuid4()), "expectedVersion": seen["version"], "workerId": WORKER, "generation": lease["generation"]}
        decision.update({"optionId": option["optionId"]} if option else {"operation": "END_TURN"})
        seen = call("POST", game + "/actions", decision)["observation"]


def turn(game):
    try:
        play_turn(game)
    except Refused as e:
        print(game, e, flush=True)      # main reads the game again, and goes on from there


def main():
    finished, chosen, playing = set(), set(), {}        # a thread for each game, so that they don't wait for each other
    while True:
        for g in call("GET", "/games")["games"]:
            game = "/games/" + g["gameId"]
            if g["phase"] == "GAME_OVER":
                if g["gameId"] not in finished:
                    finished.add(g["gameId"])
                    end = call("GET", game + "/observation")
                    print(g["gameId"], "won" if end["winnerId"] == end["playerId"] else "lost" if end["winnerId"] else "no winner", end["endReason"], flush=True)
            elif g["phase"] == "SETUP":
                if game not in chosen:
                    chosen.add(game)
                    set_up(game)
            elif g["currentPlayerId"] == g["playerId"] and g["runtime"]["status"] != "PAUSED":
                if game not in playing or not playing[game].is_alive():
                    playing[game] = threading.Thread(target=turn, args=(game,), daemon=True)
                    playing[game].start()
        time.sleep(3)


if __name__ == "__main__":
    main()
```
