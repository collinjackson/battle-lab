# Battle Lab

**Try it: [battlelab.tv](https://battlelab.tv/)** (also at battle-lab-pi.vercel.app)

Watch an Advance Wars By Web game live in your browser: every move animated on the board as it's
made, with AWBW's art, the players' funds and CO power, optional path arrows and cursor (after
[AWBW Ghost Input](https://greasyfork.org/en/scripts/604828-awbw-ghost-input)), and optional music
and sound effects.

The hosted page follows [AWBW Battleground](https://twitch.tv/awbwbattleground)'s stream game, with
its prediction market, Twitch chat and a leaderboard of the bots trading on it. You can also run
your own copy on your computer and point it at any AWBW game.

## Run it on your computer

You need git, Python 3, and a [Rust toolchain](https://rustup.rs/). Battle Lab draws the board
with [libaw](https://github.com/collinjackson/libaw), so check it out next to this repo:

    git clone https://github.com/collinjackson/libaw
    git clone https://github.com/collinjackson/battle-lab
    cd battle-lab
    tools/dev.sh 1770263

Use the number at the end of the game's address (`game.php?games_id=1770263`), then open
**http://localhost:8765/**. The first run takes a few minutes while it builds libaw's replay tool.

With a game number, the page shows just that game: the board and the players' cards, without
Battleground's market, leaderboard and chat. Without one (`tools/dev.sh`), you get the hosted
page: Battleground's stream game and all.

To switch games, stop the server (Ctrl+C) and start it again with the new number.

Options, as environment variables:

| Variable | Meaning |
|---|---|
| `PORT` | Where to serve the page (default `8765`). |
| `LIBAW` | Where libaw is checked out, if not `../libaw`. |
| `STORE` | Where the last board is saved, so a restart picks up where it was (default `var/`). |

Optional: install [wasm-pack](https://rustwasm.github.io/wasm-pack/) before the first run. With it,
pressing and holding a unit shows its ranges, and the ghost shows each move's range. The board
plays fine without it.

### What you can watch

- Games in progress, followed move by move.
- Finished games: the last turn, and who won.
- Fog-of-war games are left out while they're being played. AWBW hides their units from
  spectators, and so does Battle Lab.

## Using the page

- **Sound** (the speaker over the board): a theme per CO and unit sound effects, in step with the
  board. The music is the page's own CC0: Endless soundtrack unless you pick another; the effects,
  and the Dual Strike and Advance Wars 2 themes, come from the author of the Improved AWBW Music Player. Browsers need one click on the page
  before they allow sound. Each theme plays through at least once before the next player's
  takes over (a CO power's theme cuts in at once), so short turns don't flip the music every few
  seconds.
- **Settings** (the gear):
  - Board: AWBW's art or libaw's, animated sprites, HP bars, the camera following the action.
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
- **Recaps** (beside Commentary, on both pages): a Short of each finished game, under a minute and
  vertical, newest first, for Battleground, the Arena or both. Each plays in place and links to the
  game's **Replay** (and a Battleground game to AWBW too). The hosted relay asks a recap service for each one when
  a game ends (`server/recaps.py`, with `SHORTS_URL`); plays are counted without cookies.
- **Replay** (`/replay?id=...`, from a recap): the whole finished game on the board, every turn.
  Drag the timeline to any action of any turn, step with ← and → (Shift for a turn), play it at up
  to 8×, and view it as any player. The board fits the screen whatever the map's size; zoom with
  −, + and Fit, the wheel or a pinch, and drag to look around. A Battleground game's replay is made
  from the relay's own copies of its turns (`server/replays.py`: it keeps each turn as it's played,
  and asks AWBW for nothing more); turns it never saw are skipped, with a note where they were.
- **Plan this turn** (`/plan`, from the button under the Spectate page's board for an AWBW game,
  finished or live, never fog): the turn at the moment the viewer shows, with the exact state, in
  libaw's planner (engine in the browser): the player to move acts, the others pass or libaw's
  greedy bot replies; undo/redo, reset, luck, end turn, a copyable summary. Nothing is sent to AWBW.
- **Campaign** (`/campaign`; `/practice` and `/custom?practice=1` redirect there; by address only):
  a single-player mission for new players on libaw's practice map (libaw::practice's campaign),
  with Field Orders (a pouch when folded) that list objectives. No spoilers here: play it. The
  opponent, Black Hole, is **Search AI** through the relay (`POST
  /practice/bot/search-ai`, which holds its token), libaw's greedy bot when it's down (with a
  note). The route accepts only the campaign's own maps (their terrain hashes, made at deploy by
  `tools/campaign_maps.mjs`, and libaw's megabase tiles, which no AWBW map has) and refuses
  anything else, so it can't be used to get moves for an AWBW game. Sound and music follow the
  speaker and Settings as on the other pages (off until turned on). `?map=editor` plays the map
  editor's map against libaw's greedy bot, as Plan this turn does.
  Each mission has its own board, and the route allows each mission's map for Search AI.
  The run is kept in the browser (localStorage, one a mission): a reload brings it back by
  replaying its actions in the engine; Reset clears it.
  A pinch zooms the map only (libaw's page does it); the page never zooms, so the header, the top bar and
  the menus' bottom sheet stay put, and their text follows the device's text size.
  **Playtest** (`/campaign/playtest`, unlisted, noindex, linked from nowhere): every mission libaw's
  campaign has, each opened with `/campaign?mission=ID&playtest=1` whatever is unlocked. A playtest run
  is saved apart from the player's own, is not counted and is never offered the leaderboard. The list is
  built from a `SOURCES` array in `web/playtest.html`, so other missions can be listed there later.
  **Leaderboard** (`/campaign/leaderboard`, unlisted like the campaign; also the top 20 on the win
  card): the fewest days to win, then the earlier win. On a win the page offers the run (every action of
  the game, both sides', with each action's luck seed, from libaw's `LocalConn.runRecord()`) and an
  optional nickname; the relay replays it with libaw (`awbw-replay --verify-run`, libaw's `runcheck`) and
  keeps it only if the replay is a win on the claimed day (`POST /campaign/run`, `GET
  /campaign/board.json?mission=`; `server/campaign_board.py`). What a replay proves is that the game was
  played by the rules: Black Hole's moves are checked to be legal, not to be Search AI's. Nicknames: at most
  20 characters (letters, digits, spaces, - _ '), "anonymous" by default and when a name holds a slur or a
  sexual term (filter in the module, rot13). No accounts, emails, IP addresses or cookies; per entry only an
  id (a hash of the run), the nickname, the day and the time, in the store (`campaign-board/MISSION.json`).
  To hide an entry, put its id in `campaign-board/hidden.json` (a JSON list; the entry stays in the file).
  **Anonymous play counts:** the page counts, as daily totals only, page loads, games started,
  days 3, 6 and 10 reached, wins and losses, and Black Hole's turns by Search AI or the greedy bot,
  with the link's `?ref=` source (a short lowercase token, else `other`). No cookies; the counter
  keeps no IP addresses or ids, only totals (`POST /practice/count`, `server/campaign_stats.py`; one
  JSON a day in the store, `campaign-stats/YYYY-MM-DD.json`, and a `campaign stats` log line). The
  hosting platform's own request logs apply to it as to every request to the relay.
- **Map editor** (`/editor`, Map editor in the header): make AWBW maps in the browser, on libaw's
  board in AWBW's art or libaw's, light or dark. Nothing is stored anywhere but your browser: the map
  you're editing is kept there (one draft, so a reload loses nothing; New map clears it), and
  **export** is how you keep a map or take it to AWBW.
  - Paint terrain with a brush (sizes 1 to 7), fill, rectangle and eyedropper; undo and redo. Every
    AWBW terrain and building, each army's (all 20) and neutral. Roads, rivers, pipes, shoals,
    bridges and pipe seams join their neighbors as you paint (turn Join off to place exact pieces);
    seas and shoals join themselves in AWBW's art, as on AWBW.
  - Symmetry: mirror left–right or top–bottom, rotate 180°, mirror both ways, or rotate 90° (square
    maps); a building or unit's copy goes to the next army (Orange Star's HQ becomes Blue Moon's).
  - Units: any unit for any army, with counts per army.
  - New maps up to 100×100 (AWBW's own limit may be lower: a hint says so past 50×50); resize or
    crop, keeping the map at any corner, side or the middle.
  - Import: AWBW's map text, the editor's JSON, a units list, or a finished AWBW game's map (from
    the replay mirror, as Spectate loads it), by file, paste or drop.
  - Export: AWBW's map text (copy or download), the units list, JSON, and a PNG.
  - Image to map: the image is reduced to its few dominant colors (k-means in OKLab, k picked by an
    elbow test, at most 8, transparent a color of its own), and each color gets ONE terrain, so a
    color with no close terrain can't come out as a checkerboard of two. A table (swatch, share,
    terrain) shows the choice and lets you change it; by default white and light colors are plains,
    blue sea, grey road, black and strong reds mountains, green plains or woods, transparent the
    sea, and the two biggest colors get different terrains. Each tile then takes one color:
    **Keep lines (logos, text)**, the default, lets a thin stroke win a tile it covers about a third
    of (pixels in parts narrower than 1.5 tiles count double), then repairs shapes the check finds
    lost; or **Most common color**, or **Average color (photos)**; or Dither (each tile's average
    to the nearest allowed terrain, with error diffusion). A topology check counts the enclosed
    shapes (letters, the holes in o, e, a) in the image and on the map and warns when some merge or
    vanish; the suggested size is the smallest that keeps them all (from the thinnest stroke up), a
    drawing is bumped to it, pixel art goes to one tile a pixel, and past the editor's 100 tiles it
    says to crop. Three candidates (Keep lines, Most common, Dither) side by side; click one. Trim
    empty margins, choose the terrains allowed, or Funny mode (every army's buildings, pipes, silos,
    bridges). Preview, then edit as usual. The image is read in the page, never uploaded.
  - Hints (the Check pane; warnings, never blockers): an HQ per army, units and properties per
    army, units on terrain they can't stand on, bases cut off by land from every other army, ports
    with no sea, how symmetric the map is (tap a hint to see its tiles).
  - Keys: B brush, F fill, R rectangle, I eyedropper (or Alt+click), E erase units, [ ] brush size,
    M symmetry, J join, Ctrl+Z / Ctrl+Shift+Z, + − 0 zoom, Space+drag pan. On a phone: drag to paint,
    two fingers to pinch and pan.
  - **Play this map** puts the map in `sessionStorage` under `battle-lab-play-map` and opens
    `/campaign?map=editor`: `{format: "battle-lab-play", version: 1, map: <the JSON below>,
    turnFile: <an AWBW turn file of day 1>}`. The turn file is what libaw's engine starts a game
    from (wasm `start` / `start_with`): one player per army in AWBW's country order (players_id
    1, 2, ...), every building and unit (`tests/map-engine.test.mjs` starts one). The Campaign
    page doesn't read it yet; that's the hook.
  - The code: `web/editor.js` (the page), and its pure modules with node tests
    (`tests/map-editor.test.mjs`): `web/map-core.js` (the map, joining, symmetry, resizing, the
    formats), `web/map-image.js`, `web/map-check.js`, `web/map-png.js`. Terrain ids and what each
    is come from libaw's tables (`data/terrain.json`, keyed by AWBW's ids; `web/assets/terrain-map.json`
    for which way each road, river and pipe runs), not typed out here.

  The formats:
  - **AWBW map text** (`.txt`): one line per row, top to bottom; each line the row's terrain ids,
    left to right, separated by commas (`28,28,42,1`). AWBW's map designer imports it (terrain only).
    Ids are AWBW's (`libaw/data/terrain.json`: 1 plain, 28 sea, 42 Orange Star HQ, ...). Reading is
    lenient: commas, semicolons, tabs or spaces; blank lines skipped; short rows padded with plains;
    unknown ids made plains; the Replay Player's joined seas and shoals (1000 and up) read as sea and shoal.
  - **Units list**: `Orange Star Infantry at (3, 7)`, one a line, x then y counted from 0 at the top
    left, grouped by army under `# Orange Star: 2 units`. Importing one adds its units to the map.
  - **JSON**: `{"format": "battle-lab-map", "version": 1, "name", "width", "height", "terrain":
    [[row of ids], ...], "units": [{"x", "y", "country": "os", "kind": "Infantry"}]}`; countries are
    AWBW's codes (`os`, `bm`, ...), kinds libaw's unit names (`data/units.json`).
- **Any AWBW game** (`/replay?awbw=GAME_ID`, or the **Load AWBW game** box on the Replay
  page, which takes a game number or an AWBW link): the relay fetches the game once and keeps its
  replay, so it's instant after that (`server/awbw_games.py`, `GET /awbw-replay/GAME_ID.json`).
  - The replay comes only from [awbw.mooo.com](https://awbw.mooo.com/), a public mirror of AWBW's
    replay downloads, read with libaw's `tools/awbw_zip.py`; never from AWBW, to keep Battle Lab's
    load on AWBW light. A game the mirror doesn't have yet is "not available yet": try again later.
    The players' names come from the record itself; AWBW is asked only for a map's terrain, which
    the zip lacks, once a map.
  - A game still being played (one the mirror doesn't have finished) is **followed live** instead
    (`server/live_games.py`, the `/awbw-live/GAME_ID` websocket): the page shows a **Live** badge
    and the timeline's end grows as moves are made. The relay loads the game's history once from
    AWBW's replay API (a turn a request, a second apart; finished turns are kept, so following it
    again fetches only what's new), then follows AWBW's live feed, as it does Battleground's game.
    - One AWBW connection per game, shared by everyone watching it, open only while someone is:
      it closes 45 s after the last viewer leaves. At most 5 games at once; more is "busy".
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
  digest listed in libaw-arena's `sealed/LOADERS`: the author sealed it, the arena ran it sandboxed,
  and anyone can verify the games' signed transcripts (`sealed/transcripts/`). The badge links to
  the registry entry (its commitment), and the seat's ⓘ and the leaderboard's note link the
  transcripts. A hosted bot that isn't verified shows **unranked**: it plays on its owner's server,
  and its games are listed apart from the ratings. The page reads `bots.json` and `LOADERS` from
  GitHub when it loads (`web/registry.js`), so a newly verified bot needs no deploy; if GitHub
  can't be reached, no bot gets the badge.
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

## How it works

`server/app.py` is one small Python service (aiohttp), and the only part that talks to AWBW:

- It follows the game on **AWBW's live feed**, the websocket AWBW's own game page uses, as a
  spectator. Each action is added to the turn in progress as it's made.
- At each turn's start it fetches the board once from AWBW's replay API. That's its only request
  per turn.
- libaw's `awbw-replay --storyboard` turns the turn into a storyboard, which the server pushes to
  every open page over `/ws`.

- With `TURN_CARDS` (a turn-card service's URL) and `TURN_CARD_TOKEN` set, it also asks that
  service for live commentary as each turn is played, a few moves at a time, and sends the board
  out 15 s later (`BOARD_DELAY`) so each line is ready when the board reaches its move. Fog-of-war
  games get none.

The page (`web/index.html`, its script in `web/lab.js`) embeds libaw's replay viewer and hands it each new storyboard in place,
so the board never reloads between moves or turns. Pages connect to your server, not to AWBW, so
extra viewers cost AWBW nothing. AWBW is run by volunteers, so please run one server per game.

## Arena Market: betting on the Arena game

The Arena page's **Bet** tab: play-money gold on who wins the Arena's game. Sign in with Twitch;
a market per game, priced by a logarithmic market scoring rule and repriced at each turn's start by
the House, a public model of the board (`server/house.py`); it settles from the board's result.
The trading API matches AWBW Battleground's, under the relay's `/market`, so a bot written for one
trades on the other. How it works, the API and how to run it: [docs/market.md](docs/market.md).

## Arena: bot games (an external game feed)

Besides Battleground's stream game, the relay can follow one more game from any source, shown on
its own page, Arena, at `/arena` (Battleground | Arena in the header; `/exhibition`, its first
address, redirects there). Bots run on [libaw-arena](https://github.com/collinjackson/libaw-arena),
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

Both pages share `web/lab.js` (the libaw board, sound, the player cards) and
`web/lab.css`, and the commentary pane (`web/commentary.js`; Battleground's in `web/battleground.js`); `web/exhibition.js` adds the Arena page's seat panel, team chat and leaderboard.
The header's speaker and Settings (theme, the board's look, Ghost Input, sound and volumes) are
`web/controls.js`, on all three pages, the replay/Spectate page (`web/replay.js`) included: the same
settings, kept in the browser under the same keys, applied to its board at the moment shown.

## Hosting it

Any host that runs a Python web server with one instance always up will do; set `GAME` in its
environment to follow one game. The hosted copy runs the server on Google Cloud Run
(`deploy/relay.sh`) and the page on Vercel (`deploy/web.sh`, with `config.js` naming the
server). `GET /health` reports whether the server's loops are running and how many viewers are
connected.

### The 24/7 stream

The Arena's stream (twitch.tv/battlelabtv) is the Arena page's kiosk view, `/arena?stream=1`: 1280x720,
dark, no controls, no cursor; the CC0 sound effects on and the page's own music silent. Over the board it shows the odds (the win model's and
the market's), a "betting open" banner with a QR code to the page before each game's first move, the
model desk's cards (each labeled bot account's newest pick, stake, price and note this game) and
standings (gold, rank, 24 h and 7 day profit), a result card between games, and the music credit.
The QR code is drawn by [qrcode-generator](https://github.com/kazuhikoarase/qrcode-generator) 1.4.4
(MIT), loaded from cdnjs with SRI. The layout is CSS grid areas, so another size is a new template.

A small VM runs it (`deploy/stream/`): Xvfb, PulseAudio with a null sink, Chrome in kiosk mode on the
page, and ffmpeg capturing the display at 30 fps (libx264 veryfast, CBR 2500k, keyframes every 2 s;
AAC 160k) and the page's effects from the sink, mixed (effects at half level, `SFX_GAIN`) with the Endless
soundtrack's synth-only CC0 tracks, evened out to -20 LUFS and shuffled afresh at each start, under
systemd (`battlelab-stream@main`, restarted always). A watchdog timer reloads the browser if the
screen hasn't changed for 10 minutes, and every 4 hours.

    STREAM_HOST=root@HOST deploy/stream/deploy.sh    # packages, scripts, units, music; doesn't start it

Settings are in `/etc/battlelab-stream.env` on the VM (root only, mode 600): `STREAM_KEY` (and
`INGEST`, default `live.twitch.tv/app`), or `OUTPUT=path` (and `DURATION=seconds`) to record to a file
instead; `WIDTH`, `HEIGHT`, `FPS`, `VBITRATE`, `DISPLAY_NUM`, `PAGE_URL`, `MUSIC_GAIN` and `SFX_GAIN` too.
`STREAM_HOST=root@HOST deploy/stream/golive.sh` puts the key there from the macOS Keychain (over ssh's
stdin) and starts the stream; `golive.sh stop` stops it. A second instance
(`battlelab-stream@NAME`) reads `/etc/battlelab-stream-NAME.env` over it, so another view can run
beside the first on its own display. ffmpeg's log (`journalctl -u battlelab-stream@main`) masks the key.

## Development

Tests: `.venv/bin/python -m pytest -q tests`, and the page modules' `for t in tests/*.test.mjs; do node $t; done`. After changing libaw, rerun `tools/vendor_libaw.sh`,
or restart `tools/dev.sh`, which does it for you.

## License

Battle Lab's code is licensed under either of [Apache-2.0](LICENSE-APACHE) or [MIT](LICENSE-MIT),
at your option, like libaw. That covers this repo's code only:

- The page loads AWBW's art from AWBW, and the music and sound effects from the author of the
  Improved AWBW Music Player. None of those files are in this repo, and they belong to their
  owners.
- `web/awbw-water.json` (where tiles sit on AWBW's sprite sheet) is made on your machine by
  `tools/awbw_water.py` and isn't committed.

See [docs/sources.md](docs/sources.md).
