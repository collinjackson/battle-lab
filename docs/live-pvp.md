# Live human-vs-human play (paused, design only)

Status (2026-12-20): paused before any code was written. Tournament games moved to AWBW.
This note records the plan so it can be resumed for a future tournament.

## What already exists (no new code needed)

- **libaw-server** (`libaw/crates/server`, docs/socket-api.md): a WebSocket referee. It holds
  games in memory, gives seat tokens (128-bit), checks every `act` against the legal actions,
  applies it with seeded ChaCha8 luck, broadcasts `event`/`state`/`turn`/`game_over` to the seats
  and to spectators (who need the creator's `spectator_key`). It also handles `resign` and
  `preview` (damage forecast). Same seed + same actions = same game, so a game can be restored by
  replaying its action log.
- **libaw web client** (`libaw/web/index.html` + `js/app.js` + `js/net.js`): plays against
  libaw-server today (checked 2026-12-20: connect, create, join, board renders, End turn/Resign/
  powers). Its UI is plainer than the campaign's. The campaign's UI (practice.html) is tied to
  `LocalConn` (it uses the requests `reach`, `path_check`, `build_menu`, `matchups`, `undo`
  and `luck`), so the first version would use index.html.

## Plan

1. **libaw** (public, engine tooling):
   - `awbw::start_from_map(map_info, cos, funds_per_property)`: an AWBW map file (`Terrain Map`,
     `Predeployed Units`) to a day-1 state plus a turn-file template. Countries in AWBW order
     (`map_countries`), ghost units dropped plus `haunted`, buildings with capture 20 (seams 99),
     `co::power_base` costs, powers/seams/dives on, and the first player's day-1 income.
     `web/map-core.js` `toTurnFile` is the JS reference.
   - libaw-server `create` with `{map, cos, funds_per_property, names, countries}`; country codes
     in `info.players` so the client can draw AWBW art.
   - libaw-server records a game storyboard (`storyboard::engine_turn` + `steps_of_action`) and
     answers a `storyboard` request. That is the replay for /replay.
   - app.js `?live=1` host mode: no lobby, auto-join, AWBW art, `postMessage` turn/game_over
     to the host page.
2. **battle-lab relay** (`server/live_pvp.py`):
   - Run libaw-server as a subprocess on 127.0.0.1 (built in the Dockerfile next to
     awbw-replay). The relay is one instance with CPU always on, so in-memory state works.
   - The operator (TOURNAMENT_KEY bearer) creates a game from a tournament pairing and gets two
     seat links and one spectator link (`/play/<id>?k=<secret>`). Only sha256(secret) is stored.
   - The relay holds one upstream libaw connection per seat plus one spectator connection. It
     multiplexes browsers onto them over `/live/ws?k=` and rewrites `join`/`spectate` with its
     own token/key. Reconnecting is free (the libaw client re-joins).
   - CO pick before `create`: a simultaneous blind pick from the tier list (`CO_TIERS` in
     server/tournament.py).
   - Clock: 5 min/turn by default, set per tournament. On timeout the relay sends `end_turn`
     through the seat's upstream. The operator can pause/resume. Draw offers are handled by the
     relay.
   - Persistence: store `live/<id>.json` with the start, seed and action log, and replay it into
     libaw-server on restart.
   - End: write the winner via the tournament state (the same path as `POST /tournament/<slug>/game`,
     plus a `bl_game` id), and save the storyboard as a gzipped replay.
3. **Tests**: hub-level unit tests (rules handoff, clock, token hashing), plus a headless
   Playwright run with two browser contexts.

Estimate from the start: about 2 to 3 focused days to be tournament-ready on the plain client,
plus 1 to 2 days to move to the campaign UI.
