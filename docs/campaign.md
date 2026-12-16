# Campaign (unlisted)

These pages are reached by address only. They aren't linked from the README or the header.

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
