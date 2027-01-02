# The pages in detail

What each page and control does. The [README](../README.md) has the short version. The map
editor has its own page, [map-editor.md](map-editor.md).

The optional path arrows and cursor follow
[AWBW Ghost Input](https://greasyfork.org/en/scripts/604828-awbw-ghost-input).

## What you can watch

- Games in progress, followed move by move.
- Finished games: the last turn, and who won.
- Fog-of-war human games (Battleground's, AWBW's) are left out while they're being played: nobody
  can spectate them. Once AWBW says one is over (the relay fetches its GameOver itself), nothing is
  hidden: a finished fog game Battleground replays shows whole, every unit, at the turn
  Battleground is on, marked "Fog replay" on the stream, with the Fog cloud setting over what the
  player to move couldn't see. Spectate replays them once finished. (The Arena's own bot games show
  fog as before.)
- Twitch chat playing a bot, one vote an action ([chat-plays.md](chat-plays.md)).

## Controls on every board

- **Sound** (the speaker over the board): a theme per CO and unit sound effects, in step with the
  board. The music is the page's own CC0: Endless soundtrack unless you pick another; the effects,
  and the Dual Strike and Advance Wars 2 themes, come from the author of the Improved AWBW Music Player. Browsers need one click on the page
  before they allow sound. Each theme plays through at least once before the next player's
  takes over (a CO power's theme cuts in at once), so short turns don't flip the music every few
  seconds. Pages with no board (Maps, Playtest, Stats, Predict, the campaign's lists) have the
  speaker too and play the Endless themes in turn. Sound you turn on stays on as you move between
  pages in the same tab (after a click, if the browser holds it back). While music plays, a click
  on a link to another page keeps the track going with no gap: the page stays put and shows the
  next one in a full-size frame, keeping the address, title and back/forward in step (`web/nav.js`).
  Sign-in, other sites and a reload load the whole tab as before, and so does every link in a
  browser without the Navigation API.
- **Settings** (the gear):
  - Board: AWBW's art or libaw's, animated sprites, HP bars, the camera following the action,
    CO power animations (AWBW Power Animation, the default with AWBW's art: agm's sprites and, with
    sound on, its sounds, loaded from its repository; Simple: libaw's own drawing, the default with
    libaw's art; Off). The stream boards use the default.
    On Spectate and Replay, also Armies: any player drawn as another army, for contrast (Game's own
    by default; High contrast gives a 1v1 Orange Star against Blue Moon). It's kept in the address
    (`&armies=os,bm`, seats in turn order, or `&armies=2:bm` for one seat), so a link shares it. On
    Battleground and the Arena, a player's colour bar does the same.
  - Moves: Ghost Input-style arrows and cursor.
  - Sound: volumes, and the soundtrack: the page's own CC0 soundtracks (Endless, the default,
    which gives each CO their own original theme; March; Retro), or Dual Strike or Advance Wars 2.
  - Theme: System, Light or Dark; the five army themes (Orange Star, Blue Moon, Green Earth,
    Yellow Comet, Black Hole) or Auto (army to move), which follows the army whose turn it is; Nord
    and Tokyo Night. Alt+T switches between yours and System. Army themes and Dim map adapted from
    [AWBW Colorschemes & Themes](https://greasyfork.org/en/scripts/608154-awbw-colorschemes-themes)
    by TheFineMelody (MIT).
  - Dim map (GBA tone): the board a little darker and softer, like the GBA's screen.
- **Commentary** (beside the board): the turn on the board, with each line as its move plays.
- **Game rules** (the ⓘ after the game's line): day limit and how it's decided, unit limit, funds
  per property, capture limit, fog, teams, from the board's start and the Arena feed's
  `exhibition.max_days` / `exhibition.day_limit_rule`.
- **Hover or tap a tile** to see what's on it. **Press and hold a unit** for its ranges.
- **Zoom the board**: −, + and Fit in the bar under the board (never on it), a pinch on a phone or
  trackpad, then drag to look around; a double tap also fits the whole board again. Zoomed in, the
  camera stops following the action until you press Fit.
- **Rewind** (Arena, the ⟲ button in the bar under the board): the game so far (the relay's
  `/exhibition-game.json`) laid over the live board, with a scrubber, « ‹ › » (← → and Shift, too)
  and **Live** (or Escape) to go back. The live board keeps playing underneath, and its new turns
  join the rewound game as they come in. Same viewer and code as the replay page's `?arena=live`
  (`web/arena-game.js`, `web/boardbar.js`). Battleground has no rewind: its relay keeps the stream
  game's turns only for the recap's replay.

## Recaps and replays

- **Recaps** (beside Commentary, on both pages): a Short of each finished game, under a minute and
  vertical, newest first, for Battleground, the Arena or both. Each plays in place and links to the
  game's **Replay** (and a Battleground game to AWBW too). The hosted relay asks a recap service for each one when
  a game ends (`server/recaps.py`, with `SHORTS_URL`); plays are counted without cookies. An Arena game is
  listed with its replay first, so it stays listed (its map in place of the video) if the Short can't be made.
  A test game's boards can label its recap (`exhibition.recap_label`) or ask for none (`exhibition.no_recap`).
  `POST /recaps/backfill` (the Arena feed's token) lists an Arena game that was missed, from the turns the
  relay kept: `{"game": N, "label": "Playtest", "finished": "2026-12-24T19:39:20Z", "short": false}`; all but
  `game` are optional, and `short: false` makes no video. Never edit the stored `recaps.json`: the running
  relay holds the list and writes over it.
- **Replay** (`/replay?id=...`, from a recap): the whole finished game on the board, every turn.
  Drag the timeline to any action of any turn, step with ← and → (Shift for a turn), play it at up
  to 8×, and view it as any player. Beside the board: the game's card (source, map, size, the day
  shown), then a card per player as the stream shows them (`web/seat-card.js`): CO portrait and power
  meter, funds, income, units, army value and properties at the moment shown, the player to move marked. The board fits the screen whatever the map's size; zoom with
  −, + and Fit, the wheel or a pinch, and drag to look around. A Battleground game's replay is made
  from the relay's own copies of its turns (`server/replays.py`: it keeps each turn as it's played,
  and asks AWBW for nothing more); turns it never saw are skipped, with a note where they were.
- **Any AWBW game** (`/replay?awbw=GAME_ID`, or the **Load AWBW game** box on the Spectate
  page, which takes a game number or an AWBW link): the relay fetches the game once and keeps its
  replay, so it's instant after that (`server/awbw_games.py`, `GET /awbw-replay/GAME_ID.json`).
  - The replay comes only from [awbw.mooo.com](https://awbw.mooo.com/), a public mirror of AWBW's
    replay downloads, read with libaw's `tools/awbw_zip.py`; never from AWBW, to keep Battle Lab's
    load on AWBW light. A game the mirror doesn't have yet is "not available yet": try again later.
    The players' names come from the record itself; AWBW is asked only for a map's terrain, which
    the zip lacks, once a map.
  - A game still being played (one the mirror doesn't have finished) is **followed live** instead
    (`server/live_games.py`, the `/awbw-live/GAME_ID` websocket): the page shows a **Live** badge
    and the timeline's end grows as moves are made. Two requests to AWBW's replay API show the board as
    it is now (the first turn, whose record lists every turn, and the newest); then the relay follows
    AWBW's live feed, as it does Battleground's game.
    - The turns between fill in while someone watches, newest first, and the page puts them in their
      places: requests at least 3 s apart for every live game together, at most 60 past turns an hour for a
      game and 120 for all of them. Each is kept as it comes and never asked for again, whatever restarts.
    - One AWBW connection per game, shared by everyone watching it, open only while someone is:
      it closes 45 s after the last viewer leaves. At most 10 games at once; more is "busy".
    - Never a fog game: those are refused before anything is shown, and replay once finished.
    - When the game ends the relay stops following it; its replay then comes from the mirror.
    - If the connection drops, the page keeps what it has as a snapshot: reload for the latest.
    - A 429 from AWBW pauses every live game for 15 minutes.
  - Polite on purpose: one request at a time, 3 s apart, at most 60 an hour, a
    User-Agent naming Battle Lab, and failures remembered for a while. When it's busy, the page
    says so; try again in a minute.
  - What it downloads stays in the relay's private store, and only the replay is served.
- **The Arena's game in the replay viewer** (`/replay?arena=live`): every turn of the game being played so far (the relay's
  `/exhibition-game.json`), followed live, so you can rewind, step and scrub. Fog games are shown
  whole, as on the Arena page, with each seat's view a choice. The relay also keeps each finished
  turn in its store (`arena-turns/GAME/`), so a restart mid-game loses none of them.

## Plan this turn

Not linked for now (2026-12-30): the menu and the Spectate page's button leave it out until the page is simpler.

- **Plan this turn** (`/plan`, from the button under the Spectate page's board for an AWBW game,
  finished or live, never fog): the turn at the moment the viewer shows, with the exact state, in
  libaw's planner (engine in the browser): the player to move acts, the others pass or libaw's
  greedy bot replies; undo/redo, reset, luck, end turn, a copyable summary. Nothing is sent to AWBW.

## Ladder

- **Ladder** (`/ladder`, not in the menu, noindex): unverified ratings of bots that play over the bot API, in leagues (docs/bot-api.md, "The ladder").
  `/ladder/NAME` has a bot's rating over time with its versions, results against each opponent and games; `/ladder/season/2027-01` a past month's standings.

## A bot's profile

- **A bot's page** (`/bots/NAME`, noindex; web/bot.js, data from server/profiles.py): a bot of someone's, one of Battle Lab's (`/bots/flakbot`, `/bots/greedy`), or one in the
  league, whose id there leads to it too. Its picture, author, rating and league, what its author wrote, its rating over time with its versions, its record, latest games and public
  playtests. A part without data is left out. "Playtest" opens the playtest form with the bot picked (`/maps/playtest?bot=NAME`); it isn't there when the author keeps playtests to themselves.
- The record is by opponent, seat, map, CO and version, for league and practice games apart. It is counted as games end (server/tally.py), never from stored games when a page is opened.
- A hidden bot's page is there only for its owner. Who sees ratings: docs/bot-api-operator.md, "Profiles".
- Pictures are AWBW's CO portraits, units, buildings and terrain, from the lists in server/pictures.py. web/bot-picture.js loads them from AWBW when they're shown, at a
  whole number of times their size. None is kept here. If one doesn't load, the first letter of the bot's name stands in.

## League

- **League** (`/league`, noindex): every bot with a rating, a league at a time, with its badges (`server/badges.py` decides them, `web/badges.js` draws and explains them); who is playing now, with each game's board as it stands and a link to watch it;
  the latest results with what they did to the ratings, and the games waiting. It is in the menu (and Bots isn't) only for who may see it: the relay answers 404 to the others.
  Before the league opens it is one list by rating; with `LEAGUE=games` (docs/bot-api-operator.md) it has the listed bots' games too, with addresses that don't tell a game's number.
  Boards are drawn in AWBW's art (web/board-picture.js), loaded from AWBW; until then, or without it, a colored square a tile. The Arena's own game is a card too, marked
  "Arena, not rated", when two bots that the relay may name play it (ARENA in server/league_live.py): no playtest on its stream and no team game.
  The page asks for one small feed (`/league/api/live.json`, server/league_live.py) every 12 seconds, and not while its tab is hidden. `/league/ID`
  leads to the bot's profile, above; `/league/season/2027-01` has a past month's standings.
- **Your bots** (`/bots`): a list of the signed-in author's bots, with their ratings and what needs their author. Without any, or signed out, it goes to `/bots/new`.
- **Create bot** (`/bots/new`): the form that adds a bot. Sign in with Twitch comes back to it. The ways to be verified are closed below it: `#webassembly`, `#private` and `#proofs` open one,
  and so do the names of their parts in the guide (`#private-bots`, and its old name `#sealed-bots`, which a news post links to).
- **The bot editor** (`/bots/tutorial`, `/bots/write`): lessons and an editor for a bot that is compiled, played and kept in the browser. An experiment, linked from `/bots/new` and the guide only: [workshop.md](workshop.md).
- **A bot's page** (`/bots/NAME`): everyone sees its rating, versions and games. Its owner, signed in, has tabs there: `#results`, `#versions`, `#ranked` and `#settings` (web/bots.js, which nobody
  else's page loads; its data comes from `/playtest/api/my-bots`, for the session's account alone). The three anchors above work there too.

## Map playtest

- **Playtest** (`/maps/playtest`): paste an AWBW map link and bots play a set of games on it: 2, 4, 6
  or 8, as 1v1, teams or free-for-all. You pick the bots and the COs (Andy for every seat unless you
  do), the funds and the banned units; the bots swap seats in the even games. With open bots on both
  sides the games can be played in the browser, free and without an account, up to 100 of them
  ([local-playtest.md](local-playtest.md)). On our servers, asking needs Sign in
  with Twitch (10 playtests a day per account, one of more than 4 games counting as two). libaw checks
  the map first: each army with an HQ or units, at most 40 tiles a side and 1,000 in all for a 1v1,
  only terrain and units the engine knows. The relay fetches each map from AWBW once and keeps it.
- The first game is shown live in the Arena when the stream has room (between two Arena games,
  unrated); the rest are played offline at full speed.
- Each playtest has a permanent page (`/maps/playtest?id=…`), public with no sign-in: queued or
  running, then the report: wins by seat and how often the first player wins, the average ending day,
  how each game ended (HQ captured, last Lab captured, property count reached, all units destroyed,
  day limit), properties and army value per seat over the days (a line per game up to 8 games; a
  bigger set, the average over the days every game was still being played), a heatmap over the map of every property that changed owner (with a table), and a replay of every
  game. Bots don't play like humans: it's a first look at balance, not a verdict.
- Internals: server/playtest.py (queue, limits, report, the workers' API) and
  server/twitch_session.py (the sign-in cookie). The games are played by workers that ask the relay
  for work with the Arena runner's token.

## Tournaments

- **A tournament's page** (`/t/SLUG`, unlisted: noindex, not in the nav): the rules in one line (funds, fog,
  powers, weather, clock, banned units, the CO-tier rule linked to AWBW's tier list, each map's exceptions),
  then one table: players by standing (wins; ties go to head-to-head wins among the tied players, then
  fewest total days in games won), each cell the game against that opponent (tier, map, then W, L or the
  day it's on), then W-L and games left. A cell opens the game in a dialog (`?game=KEY` opens it on
  load): its map, allowed COs, rules, status, the AWBW settings to create it with, and once it has an
  AWBW id, links to it on AWBW and to watch it here (`/spectate?awbw=ID`). Players pick either seat.
  Games are played on AWBW; Battle Lab only organizes them (server/tournament.py).
- **The schedule** is made from the player list: one game per pairing, at most `max_games` each
  (everyone plays everyone when that fits, else the first rounds of the circle method), each player
  with at least one game of every tier not marked `fill`.
  It follows the definition until the first game gets an AWBW id or a result, then it's locked.
- **Polling AWBW:** once a game has an id, the relay asks AWBW about it, one request at a time through
  the live games' pacer: at most once every 10 minutes while the page had a viewer in the last hour, else
  every 30 minutes, never after it's finished, and not at all for an hour after a 429. Before the game
  has turns it reads the game's waiting page (`gameswait.php?games_id=N`): listed there means "Waiting
  for players", even after the creator leaves. Once that page stops listing it, the replay API says
  whether it started; "Not found on AWBW" only when neither has it (the replay API alone answers the
  same for a waiting game and a mistyped id).
- **Rescheduling** (`POST /tournament/SLUG/reschedule`) keeps every AWBW id with its pairing. It's refused
  if a begun game would vanish or change tier; `?force=1` goes ahead, keeping the ids, and a game that
  moved tier shows that its AWBW game was made with the old tier's bans (`tier_warning`).

To run one (the operator):

1. Write its definition, like [tournament-example.json](tournament-example.json): `name`, `players`
   (AWBW usernames; `"playing": false` leaves one out before the schedule is locked, `"dropped": true`
   cancels a player's games after), `tiers` (each `{tier, map: {id, name, labs}}`, `"fill": true` for a
   tier that only tops up), `tier_rules`, `max_games`, `alternates`, `awbw_prefix` (the start of each
   AWBW game's name) and `rules` (`funds`, `fog`, `powers`, `weather`, `banned`, `lab_units`,
   `lab_units_by_map` and `banned_by_map` {map id: [units]}, `clock` {initial_minutes, increment_minutes,
   max_days_per_turn}, `tier_list`: "hf" or "standard"), and `co_tiers` {tier: [COs]} for a tier list other than
   the built-in Standard one. Upload it:
   `gcloud storage cp DEF.json gs://comtower-battle-lab/battle-lab/tournaments/SLUG.json`
   (`CLOUDSDK_ACTIVE_CONFIG_NAME=com-tower`). The page picks it up within a minute; no deploy.
2. Open `/t/SLUG#key=TOURNAMENT_KEY` once (Secret Manager `battle-lab-tournament-key`, project comtower):
   each game then shows its AWBW password (made by the relay, never on the public page) and a form for
   its AWBW id, creator, a forfeit's winner, or Cancelled. The same with curl:
   `curl -X POST -H "Authorization: Bearer $KEY" -H 'Content-Type: application/json' -d '{"players": ["A", "B"], "awbw": 1234567}' $RELAY/tournament/SLUG/game`;
   `GET $RELAY/tournament/SLUG/secrets.json` (same key) lists every game's password.

## Rated games on the Arena
The Arena (and `?stream=1`) shows one rated League game at a time (`web/rated.js`, pure parts in `web/rated-core.js`), and its own game, marked "Bot game, not rated", when none is being played.
- **Which game:** one with a bot from outside first, then a bot's first rated games, then close ratings; a tie goes to the first key. It comes from the public
  League feed alone, asked for without cookies, so a hidden bot's game can't be picked. A page stays with its game to the end, also after a reload, and leaves it if the feed
  drops it. The League page marks the same game. Every game being played links to `/arena?game=KEY`: live there, then its replay. With `ARENA_RATED=1` on the relay the feed names the game (`featured`) for everyone.
- **Team games:** while our bots play around the clock, the feed names no game for the length of one of the Arena's own team games about every two hours ([bot-api-operator.md](bot-api-operator.md#around-the-clock)).
- **Pace:** every turn that is over plays in order, faster and without Ghost Input's cursor while others wait. The page says "Live" when none waits, else how far behind it is.
  If no turn comes for 6 minutes, the Arena's own game takes over. A result stays up for 20 seconds (32 on the stream).
- **Bets:** none on rated games. The Arena's own game and its market go on underneath: the Bet tab says so and leads there, and who holds a bet on it stays with it.
  A rated game opens on a League tab, the ratings with the two players marked, in place of Commentary.
- **The AI models' picks:** Claude, GPT and Gemini each back a side of the shown game with a stake of play gold and a one-line reason (`desk/rated_desk.py`, the model desk's `--rated`).
  No market and no viewers' bets, and nothing else uses that gold. Each model first says what chance it gives the first bot; the middle answer is the odds, and each backs the side it
  rates higher than they do, so both sides always have somebody. One round a game, at its start, or from the board at that moment ("From day 7: ...").
  The page shows them on the League tab and on the stream, then who was right once the board is at the end, and each model's record from before the game. They come through the
  relay's `/stream-picks.json`. Under the picks is the models' own table: how many they got right and the gold won or lost, as the game began. With no picks the page is as it is without them. The desk spends at most $0.50 a day on them.
- **Off:** `?rated=0` in an address shows only the Arena's own games, the stream's too.

## Arena extras

- **Fog cloud** (Arena fog games, Settings → Board → Fog cloud, on by default): the board shows
  every unit, with a soft grey cloud over what the bot to move can't see and the units under it
  (or hidden from it, like a dived Sub) dimmed. Worked out in the page by libaw's engine (`pkg/`).
  Only for bot games: a human game's fog is never shown.
- **Fast turns** (Settings → Input → Fast turns: Auto, On or Off; `?fast=0`, `?fast=1` or
  `?fast=N` for N× in the address overrides it): a player's moves run nearly at once, each a
  quarter second after the last (libaw's `overlap`), at 2×, as fast-paced videos of a turn show
  them; attacks and captures stay one at a time, and Ghost Input is off. Auto turns it on for
  Arena games of 4 or more bots. The Arena's runner sets the real pace: it releases moves no faster
  than its `min_action_ms` and its `anim_speed`, so the board can't get ahead of the game.
- **Verified** (Arena seats and leaderboard): a seat or row naming a bot in
  [libaw-arena's registry](https://github.com/collinjackson/libaw-arena/blob/main/bots.json) (its
  `registry`) shows the entry's title and a **Verified** badge if its `verified` object names a loader
  digest listed in libaw-arena's `sealed/LOADERS`: its code is private, the Arena ran it in a sandbox without being able to read it,
  and anyone can verify the games' signed transcripts (`sealed/transcripts/`). The badge links to
  the registry entry (its commitment), and the seat's ⓘ and the leaderboard's note link the
  transcripts. A hosted bot that isn't verified shows **unranked**: it plays on its owner's server,
  and its games are listed apart from the ratings. The page reads `bots.json` and `LOADERS` from
  GitHub when it loads (`web/registry.js`), so a newly verified bot needs no deploy; if GitHub
  can't be reached, no bot gets the badge.

## Privacy and visit counts

Battle Lab counts visits anonymously (no cookies, no personal data stored).

Each page sends one small beacon when it loads (`web/visit.js`, `POST /analytics/visit` on the relay):
the page's path, its `?ref=` value if any, and the referrer's hostname only (worked out in the
browser; the full referring address never leaves it). The relay (`server/analytics.py`) counts a
visitor as a SHA-256 of the address, the browser's User-Agent and a random salt, and keeps no raw
address, User-Agent or referrer URL. The salt is made each ISO week (Monday to Sunday, UTC) and
thrown away when the week ends, along with that week's hashes; only counts remain. A weekly rather
than daily salt, so weekly visitors can be counted: one visitor's days can be linked within a week,
never across weeks. Crawlers and headless browsers are dropped (counted only as a number), and the
stream's own kiosk page (`?stream=1`, which renders battlelab.tv for Twitch) counts as a "stream
render", not a visitor. The relay also records the Twitch channel's viewers every 5 minutes
(average and peak a day). The counts are on an unlisted, keyed page, `/stats/traffic`.
