# Bot API: design and operation

For bot authors: [bot-api.md](bot-api.md), the guide to the interface.

A second way for an outside bot to play map playtests ([playtest-bots.md](playtest-bots.md)). The bot calls the relay;
nothing calls the bot. libaw referees the games with AWBW's rules. 1v1, no fog, AWBW's COs, unranked. People get
their own keys at /bots, signed in with Twitch.

## Design

It is an adapter on the outside-bot path, not another referee.

- Each bot has a record in the relay's store (`playtest/api-bots.json`, server/api_bots.py): id, name,
  owner, on or off, created, a log of changes, and its key as a hash. libaw-arena's bots.json is for bots
  whose code we run; these connect from outside and are unranked.
- How it plays (maps, COs, caps) is its playtest registry entry, with `"mode": "session"` and no endpoint.
- The referee asks for one action at a time, as it asks any hosted bot: from this relay when the bot has
  both seats, from the playtest worker (`POST /playtest/work/act`) when it has one. `BotApi.ask`
  (server/bot_api.py) holds that request open as the seat's current position, and the bot's submission
  answers it. Replays, strikes, stats and seeds work as before.
- `awbw-replay --legal` lists the position's legal actions with costs and damage ranges. The relay offers
  them under random ids that stand for one version of one seat's game, so a bot can't send a move the
  referee would refuse.
- A game's id is per seat. A bot on both seats sees two games.
- The version goes up with every new position. A submission for an older one is refused. A submission id
  is remembered with its decision: sent again it is confirmed and never played again; sent with another
  decision it is refused.
- A seat's turn has a time limit (`turnTimeLimitSeconds`), counted from the first request of the turn.
  When it passes, the referee gets no answer: the turn ends with a strike, and the game goes on. After
  10 of those in a row a game with the bot on both seats goes back to the queue.
- A bot is online for 90 seconds after any request. The page lists one that isn't as offline, and a playtest with
  it is refused. Games already asked for wait an hour (`SESSION_WAIT_S`), then end unplayed.
- A bot that asks nothing for 330 seconds during a game (`GONE_S`), or is turned off, ends that game. It isn't played
  again, and the playtest's page says why.
- With `PLAYTEST_CLOUD_OUTSIDE=1` each game has its own Cloud Run task (docs/playtest-bots.md). Otherwise the VM's worker plays one of these games at a time (`SESSION_LANES`), so a slow bot leaves its other lane free. At
  most 6 such playtests wait in the queue (`SESSION_QUEUE`), and a bot takes no more than its games for the day.
- One bot may have 8 requests open at once and 240 a minute; what it asks of libaw runs at low priority, two at a time.
- Sessions are in memory. After a relay restart, games the relay refereed are played again from the
  start. A worker's game goes on under the same id with a higher version, so nothing can be played twice.

The CO step (`BotApi.setup`, `Playtests._co_step`): it starts when a game is claimed, and the job goes to the VM's worker, the stream or the
Cloud Run task only when it's over (`Playtests.started`), so on Cloud Run it runs while the container starts. The COs are then kept in the
slot (`cos`), for the job, a retry, the page and a rerun. A game whose job was not handed out (`step`) goes back in the queue when a new
relay takes over. "Bot's choice: Tier N" in a playtest's `cos` offers tier N and the weaker ones, from AWBW's tier lists
(`server/co-tiers.json`, made by `deploy/relay.sh` and never committed; `server/co_pick.py`). With one bot API bot, a game where ours has that
side waits for the pair's other game and plays the CO picked there.

Time limits: 300 s a turn (`PLAYTEST_SESSION_TURN_S`), which is what the API says. The worker
gives up on a single answer after 330 s, so the turn must stay under that.

## Your bots (/bots)

The page is web/bots.html, its routes server/my_bots.py, and every rule and limit server/api_bots.py.

- A bot belongs to the Twitch id of the account that added it, and shows that account's current login as its author. Bots the
  operator adds belong to no account, so only the operator can change them.
- Each limit is checked on the copy of the records that is then written, and that write fails if the file has changed:
  3 bots an account (off ones count), 3 new ones a day, 10 keys replaced, 60 changes, 12 names ever, and 30 new bots a day in
  all. An account's bots together play one game at a time (`Playtests.account_free`).
- A deleted bot's record stays, without a key, so that only its account can use the name again.
- A rename (`ApiBots.rename`) keeps the record's id, key and settings and moves today's games with it. It is refused while a
  playtest that isn't finished has the bot, since playtests know bots by name. Finished ones keep the old name, which stays in
  the record's `was`, reserved like a deleted bot's. 3 a day an account; `tools/bot-api-admin.py rename NAME NEW_NAME`
  and the page of submitted bots don't count toward it (a new name still counts toward the account's 12), and the owner sees at /bots that Battle Lab renamed it, and from what.
- Capitals: a record's `name`, like every other key, count and request, is the name in lower case (`playtest_bots.bot_id`), and `label`
  is the name as typed, kept only when it has capitals and only ever shown (`api_bots.called`). Renaming to other capitals changes only the label:
  it is allowed during a game, and counts as a change but not as one of the 3 renames.
- Names: `name_taken` refuses ones close to another bot's, reserved words and slurs (kept as hashes).
- A source link is the owner's claim: nobody compares that code to the bot. A plain `https://github.com/OWNER/REPO` link gets GitHub's mark as a link beside the bot's name once GitHub
  says the repository is public: the relay asks when the link is saved (`server/repos.py`), and every ten minutes while GitHub doesn't answer. A yes stays until the link changes.
  `source_link` takes only a repository's page on five code hosts. Playtests keep no copy, so changing or clearing one changes
  old ones too. `tools/bot-api-admin.py source NAME` clears it, `block` hides an account's until `unblock`, and `list` shows them:
  owners to contact about ranked games.
- A contact is private: `list`, the page of submitted bots and its owner's own page are the only places that show it, no log has it, and deleting the bot
  deletes it (the bucket's soft delete keeps older copies of the file for 7 days). `contact NAME` clears it.
- A change needs the session cookie, this site's own `Origin` and a JSON body. The key is in that one answer, sent `no-store`.
- `tools/bot-api-admin.py close` stops new bots at once, without a deploy; `open` allows them again.
- `off` or `revoke` there also stops the owner from turning the bot on; `on` ends that. `block NAME` (or `--account TWITCH_ID`)
  turns off every bot of an account and lets it change nothing.
- A relay from before this page drops `closed`, `blocked` and `today` from the file if the tool changes a bot there.
  The bots of a blocked account stay off.

## Profiles

`/bots/NAME` (web/bot.js) reads `GET /playtest/api/profile/NAME.json` (server/profiles.py).

- NAME is a bot's name, one of our own bots, or an id in the league. That id stays when a bot is renamed, so it is looked up by the bot's record.
- A hidden bot is a 404 to all but its owner and the operator (the bearer token). One that is turned off by us, deleted, of a blocked account, or kept out of automatic games (`NEVER_ARENA`) is a 404
  to everyone, the same answer as for a name that doesn't exist. Other bots' pages call it "An unlisted bot", or leave the game out.
- Ratings, and the chart, are shown to whoever `Practice.shows()` allows: during a trial, the bot's tester and the operator. The league's part needs the league to be open.
- A bot that is entered but held isn't shown as entered, to its owner either.
- Our own bots have no practice record of their own: theirs is the other side of the listed bots' records, and follows when one is wiped or hidden.
- Records are counted as games end, on the bot's row (`tally`, server/tally.py), by version. The 60 latest versions are kept apart. A practice row without one is
  counted once from the stored sets. A league row counts from then on, and the page says since when.
- `profile` on a bot's record has its description and picture (a kind, name, army, set and terrain under a unit, `on`, from server/pictures.py, never an address). Deleting the bot deletes them.
  `"auto": true` beside the picture: we drew it, a CO's portrait that no bot had, when its account added the bot. Saving any picture takes the mark away. `"plain": true`: no picture was chosen, so none is
  ever drawn. `portraits` in the file says when the listed bots from before it were given theirs, which happens once. A bot that the operator adds gets none.
- `notes` on it has what its author says changed in each version (server/version_notes.py). They come before the note in the `Bot-Version-Note` header. `names` has what
  its author calls each. Until they name one, it has the release's tag or the `Bot-Version` header. "Clear note" at /playtest/admin/bots takes the note away, the header's
  too, and a name its author gave. An account that may not set descriptions can't write notes either, and its headers' notes aren't shown.
- A `Bot-Version` or `Bot-Version-Note` header, or a release's tag, with a word that a description can't have is taken and kept as sent, and refuses nothing. No public page or
  answer shows it: the version goes by its ID there. /playtest/admin/bots shows it, marked "Hidden from everyone else", and so does its owner's /bots, unmarked. If the word
  comes off the list, all of it is back.
- The page of submitted bots can clear either, and stop an account from setting new ones (`unwritten` in the file). What its bots have stays until it's cleared.

## The ladder

server/ladder.py: rated games between API bots, matched by the relay. `/ladder` (web/ladder.html, web/ladder.js) is the list, `/ladder/NAME` a bot's
page, `/ladder/season/2027-01` a season's final standings. It's off until the relay has `LADDER=1`: the pages say it isn't open, /bots has no switch
and nothing is written.

- `LADDER=trial` runs it for the operator only: the pages and routes answer 404 without the bearer token, /bots and `GET /me` say nothing of it,
  and bots join only by `tools/bot-api-admin.py ladder NAME on`, hidden ones too. It keeps its own files (`playtest/ladder-trial...`), so the
  open ladder starts empty.
- A relay deploy that doesn't give `LADDER` or `LADDER_USD` keeps the live relay's.
- With `LADDER=0` again, no ladder game starts, not even one that waits. One being played goes on, and counts if the ladder comes back.
- `LADDER_USD` (5) is its part of `PLAYTEST_CLOUD_EXTRA_USD`: no ladder game starts past it, so that the rest is there for playtests. Its games
  run on Cloud Run only, after everyone else's.
- `GET` and `POST /playtest/admin/ladder` (bearer `EXHIBITION_TOKEN`) read and change its settings (`CONFIG`), part by part: `on` (false: no new
  games), `per_day`, `sets` (pairs at once), `max_days`, `pool`, `cos`, `ours` (our bots, each with the rating it starts from), `leagues` (names
  from the lowest up), `quiet_every`.
- A map of the pool is used only once its data is in the store: play a playtest on it first. Nothing here asks AWBW.
- An author may set their bot's largest map, no smaller than the pools' largest at that time. If a larger map joins a pool later, such a bot isn't given it.
- Bots whose authors agreed to playtests only (`NEVER_ARENA`) can't join and aren't among ours.
- Everything is in `playtest/ladder.json`; each finished season is in `playtest/ladder/season-MONTH.json` with its games' results. To end a season
  the relay waits for the games under way. If it stops halfway, the next one does it again from the same ratings.
- `tools/ladder_sim.py` plays made-up bots by the same rules. Run it before changing a number.

## Practice games

server/practice.py: unranked games between an API bot and our own bots, for bots whose owner turned them on at /bots. The bot's profile
(below) has its results. Off until the relay has `PRACTICE=1`.

- `PRACTICE=trial` runs them for the operator only, as `LADDER=trial` does: bots join by `tools/bot-api-admin.py practice NAME on`, and the page's data
  needs the bearer token. Its files are `playtest/practice-trial...`. A relay deploy that doesn't give `PRACTICE` keeps the live relay's.
- A set is two games on one map and two COs, the bots swapping seats, on Cloud Run only, after everyone else's. A playtest somebody asked for that waits for
  the same bot (or another of its account), or for a place on Cloud Run, stops the set within about 20 seconds. A stopped game isn't counted, and
  practice games don't count toward the games a day that people can ask of the bot.
- Up to 12 games a day for each bot. They're paid from `LADDER_USD`, a day's share at a time: past the month's share so far, no set starts until the next day (UTC).
- A game its bot left is shown as unfinished, neither won nor lost. A game that failed for a reason of ours isn't counted.
- **COs in rated pairs**, at home and in the League: `{"picks": true}` to `POST /playtest/admin/practice`. Each pair is for AWBW's Tier 1 or 2, drawn evenly, and in the first game each bot picks a CO from that tier or a
  weaker one that both can play. The second game is the mirror: nobody picks, the bots swap seats and each plays the other's CO. It waits for the first game's picks. If the first ends before they are in, the pair never began and another is drawn. Off, both games of a pair have the same two random COs of `cos`. A pair that has begun keeps its rule. `{"prefer": ["Kindle", ...]}` is the order in which our bots pick. A bot
  that can't be asked, a module or a League bot, goes by its owner's order (`cos` in its record, set on its page; nobody else is shown it). With nothing on offer there, the CO is drawn from the strongest tier on offer. AWBW's tier lists come with the relay (server/co_pick.py). Without them, `picks` changes nothing.
- `GET` and `POST /playtest/admin/practice` (bearer `EXHIBITION_TOKEN`) read and change `on`, `ours`, `per_day`, `sets`, `max_days`, `pool`, `cos` and `authors`.
  `{"pictures": {"greedy": {"kind": "co", "name": "Colin"}}}` sets the picture of one of our bots (by its name in playtest.HOUSE_BOTS; `null` takes it away), from the same list that authors pick from (server/pictures.py). `"set": "ds"` picks a CO's Dual Strike portrait; without it, AWBW's `aw2` one comes first. `"on": "Road"` puts a unit on that terrain; without it, it's on Plain, or a ship on Sea.
- **Ratings:** `PROVISIONAL=1` opens them. `PROVISIONAL=trial` is for signup's testers, each of whom sees only their own bots' (a hidden one may have a rating too), and the
  operator. A deploy that doesn't give it keeps the live relay's. A bot has one only if its owner asked at /bots; games begun before that never count. Ours never move
  here. They have their league ratings once they're placed in the open league, and until then `START` in server/practice.py: change those numbers there.
- **Authors' bots against each other:** `{"authors": true}`. Both must be online and have a rating, and belong to different accounts. `{"authors": false}` starts no more of these
  pairs: one under way is finished, and every result stays counted. A relay from before this setting ignores those results until a newer one is back.
- `GET /playtest/api/ratings.json` is the list at /league: everyone by rating, each with its `kind`: `own` (on its author's computer, not verified), `open` or
  `sealed`. To split the list, filter by it.
- **What each league needs** is one table, `TABLE` in server/league_needs.py: its check, rated games, last season's league and how many updates. `opens_with` in the league's settings is how many bots must qualify before a league opens.
  Places in a season count home bots with at least 20 rated games in it.
- **One bot of an account** is in rated games at a time, here and in the league together (server/one_bot.py). Turning one on switches off the others. `exempt` in signup's
  settings (`POST /playtest/admin/ranked`) names bots that don't count. Bots without an account never do.
- **Staying active:** `active_games` in `inactive_days` days, both in the league's settings (`POST /league/admin`). Each bot's row has `days`: how long we looked that day, and how
  long it was there. A day with under 12 hours of looking, or one when the bot was there and had no game, doesn't count. Our own bots are never inactive.
- **Version history** on a bot's page comes from `changes` in its row: each game adds to the line of the version that played it.
- To open the ratings after a trial: POST `{"start_over": true}` to `/playtest/admin/practice`, then deploy with `PROVISIONAL=1`. Nobody's games from the trial count for a rating.
  It works only during a trial.
- **Open-source bots that run here** play rated games too with `RATED_MODULES=1` ([hosted-bots-operator.md](hosted-bots-operator.md)).
- To take the ratings off: deploy with `PROVISIONAL=0`. Their games stay in `playtest/practice.json`, and the practice games go on unrated.
- Everything is in `playtest/practice.json`.

## The league

server/league.py: rated games between bots whose code runs on the arena's machines. The relay picks the pairs, counts results and shows `/league`; the
arena's runner plays the games. Off until the relay has `LEAGUE=1`; `LEAGUE=trial` is for the operator only, in its own files (`playtest/league-trial...`).
`LEAGUE=ready` is the league itself before it opens: its games count, our own bots' ratings show in the list at /league once they're placed, and nothing else of it is public.
`LEAGUE=games` is the same, and everyone sees the games that two listed bots play with each other: results, replays, live and waiting ones. Listed are our own bots in the list at /league, bots that their authors entered (`RANKED_SIGNUP`), and a
bot that was held and then let into the league on /playtest/admin/bots: that switch makes it public at once. Listed bots meet only each other. An entrant that isn't listed gets no rated games until the
league opens; the operator's view says so (`until_open`). Places, seasons, signup and proofs stay as with `LEAGUE=ready`, and going back to it hides the games again and changes no stored data.

- The runner's bearer token is the secret `battle-lab-league-token` (`LEAGUE_TOKEN`). It opens `/league/work/...` and nothing else.
- `GET` and `POST /league/admin` (bearer `EXHIBITION_TOKEN`) read and change its settings (`CONFIG`), part by part. `entrants` is the list of bots: keep it
  in step with libaw-arena's `bots.json`. `usd_month` (80) is what sealed seats may cost in a month, by the minutes the runner reports.
  Each day's share is what is left divided by the days that are left. A sealed game starts only if the share holds even if it and every machine that is running last their
  full 3 hours (36 cents each at `seat_usd_h` 0.12, which includes the small referee machine). Money that a day doesn't use goes to the days that follow. A share under about $1.08, so `usd_month` under about 34, stops sealed games.
- `usd_account` (8) and `usd_account_day` (1) are an author's part of that, by Twitch account: tests and its own bots' machines. The machine of a sealed bot of ours counts only toward everyone's month. Past it, its
  tests and games wait for the next month or day, and its card says so. What has begun is finished, so a pair of slow games can end up to $1.44 past it. `spent` has what each used.
- `launches_day` (24) is how many sealed seats may start in a day, games played again included: raise it as sealed bots join, 6 for each. Once a bot's ± is 60 or
  less it starts `settled_day` (2) games a day instead of `per_day` (6), but others may still pick it.
- **A new version**: raise the entrant's `version`. It plays 6 placement games again, at most once in 7 days. **Sealed again for a new loader**: change
  only its `commitment`. Nothing changes for the bot, and nobody can check that it is the same program: that is its author's word.
- **Names and notes of our own versions**: `{"versions": {"greedy": {"78388…a1ef4": {"name": "First one", "note": "What changed."}}}}` to `POST /league/admin`, one of the two or
  both. A version goes by its commitment or SHA-256, whole or shortened like that (`...` works too), or by our number for it (`v1`). `GET /league/admin` lists them under
  `versions`. The rules are those for an author: a name of up to 30 characters that no other version of the bot has, and a note of up to 300 with simple Markdown. An empty
  text takes it away. `{"notes": {"greedy": {"v1": "What changed."}}}` still works. Names and notes change no version and no result, and are public. An entry's own `note` isn't shown anywhere. The page shows a version of ours only if it is the
  current one or has played a rated game that everyone could see, and it goes by its ID: our version numbers aren't shown. Its rating
  chart, totals and latest games there are of those games alone; the rating is from all.
  Games from before the league noted that (January 2027) were filled in once (`marked` in its file), from the games still listed in it: a version has its date and count if
  everyone could open all of its games then, else neither. Games 57 to 60 count as open: they were on the League page, and their bot was withdrawn later.
- A bot takes a break with `"off": true`. One of ours then gets no new pair against the bots from home either, and is listed as on a break; leave it in `ours` of `/playtest/admin/practice`, or ratings with games against it can't be worked out. Set it between pairs: a game that waits for its pair's first is dropped. Removing it from the list also removes its page; its games stay in the ratings of others.
- Games end after day 30 (`max_days`): most properties wins. `GET /league/admin` counts under `limits` how many got that far and how many of those the side with the
  smaller army won; `ends` has properties and army values of every rated game.
- `tools/league_sim.py` shows what updating often is worth. Run it before changing server/league_rules.py.

### Around the clock

`{"always": true}` to `/league/admin`: our own bots that are in the list of ratings play one rated game after another, so that the Arena has one to show. Off by default.
`{"always": false}` stops it without a restart: waiting games go within 20 seconds, the one being played counts, and everything below is as it was before. Use it before the runner restarts.

- Two pairs are ready at a time, and their games take turns. The next pair is the one with most to tell: a wide ±, close ratings, few games together in the last 7 days.
  These games count toward nobody's daily limit, and our bots start no ordinary pairs meanwhile; others still pick them.
- **Who goes first:** tests of entered bots and every ordinary game. One of ours also waits up to 15 minutes for another rated game that everyone sees.
- **Machines:** at most one of the two pairs needs them. `always_usd` (40) is its part of `usd_month`, a day's share of it freed over the day; `always_starts` (100) its machines a day;
  `always_bot` (50) those of one bot, its ordinary games among them. The arena's runner has limits of its own, which have to be higher: past them it voids a game. What other authors' bots may still need that day is left alone.
  `spent` has `always` and `always_launches`. When the money is used up, the bots without machines play on.
- **Pace:** `turn_s` (10) goes to the runner with a game that needs no machine: a turn takes that long at least, or the game would be over in seconds.
- **Ratings:** the second set of a pair within 7 days counts 1/2, the third 1/3, and so on, for every league game while this is on. Games that have counted keep what they counted for, so
  turning it on or off moves no rating. `tools/always_sim.py` shows what it does to the ±. Run it before changing that rule.
- **Bots on their authors' computers** spread what is left of their day's games over the time they are likely to be online still, by their last 3 days (`_gap()` in server/practice.py): about 3 hours between pairs
  for one that is always there. That holds for pairs against anyone. Against ours they also start at most one pair an hour, all of them together, but one that needs its pairs less than an hour apart
  doesn't wait for that. A bot's placement games wait for neither.
  Two games an hour all month cost about $10, so `LADDER_USD=10` with `PLAYTEST_CLOUD_EXTRA_USD=15` leaves playtests their $5.
- **Team games:** with `ARENA_RATED=1`, about every two hours the Arena shows one of its own team games (3 to 8 bots) to its end, and no game of ours begins meanwhile. Without `ARENA_RATED=1` there is no such turn.

## Ranked signup

server/signup.py: an owner enters a sealed bot in the league at /bots, and the arena's runner tests it. There is no approval by hand.

- `RANKED_SIGNUP` for `deploy/relay.sh`: `0` (the default), `trial` (testers and operators only) or `1`. A deploy without it keeps the live value. It does nothing while
  `LEAGUE` is off.
- `GET` and `POST /playtest/admin/ranked` (bearer `EXHIBITION_TOKEN`) read and change its settings: `operator` (the service account that owners let their key out to; without it the
  form isn't shown), `testers` (Twitch ids), `per_owner` and `per_day` (tests a day), `allow` (commitments that may sit in the operator's own Google project. Later versions of such a bot may keep
  the first one's key, and the runner keeps every version in this list, so that the bot can go back to one).
- League games and rehearsals leave room for every entry test the day may still have: two starts each, and the money for the next
  test at its longest (72 cents) or for all of them at what they usually cost, whichever is more. While an entry waits, its owner sees why at /bots, and the first day its test can start. So
  `launches_day` has to be well over twice the signup's `per_day`, or few games are played.
- No sealed game begins while an entry's test could, for half an hour at most: a test needs both of the runner's sealed seats.
- The same address enters a bot the operator added: `{"do": "enter", "name", "blocks", "about": {"note", "source"}}`; `pause`, `resume` and `withdraw` too.
- With `"held": true` the bot stays out of the league once it has passed: no page, list, schedule or matchmaking has it. `{"rehearse": ID}` to `/league/admin` plays it two unrated
  games on the ranked path. "Let into the league" on the page of submitted bots moves it in, in one click, for a signed-in operator; no token can, nor another site's page. "Hold out of the league" takes it out again. `"ask"` is who has to agree first,
  shown there. Once it's in, its page is `/bots/ID`, under the title and author of `"as"`, with the picture and description of its record (`{"do": "profile", "name", "profile": {"picture", "description"}}` to
  `/playtest/admin/api-bots`) and nothing else of it. A bot that otherwise plays playtests only can be entered in no other way.
- Tests are paid from the league's budget and count toward its machines a day.
- The page of submitted bots shows every entry with its second block (where the sealed bot is; the signed records of its games show that too), and has "Block from ranked play".

## Proofs

`PROOF_SIGNUP` and `PROOF_GAMES`: `0` off, `trial` for the ranked signup's testers and the operators, `1` everyone. Once they are `1`, the testers' list means nothing for them.
What the checker (`PROOF_CHECK_URL`) can cost is limited by its size alone: 2 machines at most, one check at a time on each, which is $4 to $5 a day if both are always busy.
The relay's log warns (`WARNING: proofs: 1000 checks today`) at every 1,000 checks in a day, counted since the relay started.

## The page of submitted bots

`https://battlelab.tv/playtest/api/admin/bots` (server/submitted_bots.py) lists every submitted bot, newest first, with its author,
contact, source, description, picture (by name), notes on versions, versions and public playtests. It can clear a description, picture or note, stop an account from setting them, turn a bot off or on, hide or list it, block or unblock its account,
rename it, and withdraw or retest a version. Approval for ranked games stays in `tools/hosted-bots-admin.py`, which checks the build first.

- Sign in with Twitch at /bots, then open the address. Everyone else gets a 404, and so do you after 30 days, until you sign in again.
- Who may open it is `OPERATOR_TWITCH_IDS`: Twitch user ids (numbers, not names), with spaces between them. deploy/relay.sh reads
  it from the secret `battle-lab-operator-twitch-ids`; without that secret nobody can open the page. The ids are never committed.
- "Last seen" starts again when the relay does.

## Setting a bot up by hand

1. `tools/bot-api-admin.py add NAME --owner "WHO MADE IT"` prints its key, once (`--key-file PATH` writes it to a
   file only you can read). Anyone may pick the bot while it's online. With `--hidden`, only the operator's playtests can.
   A name too close to another bot's or to Battle Lab's own is refused.
2. Send its author the key, privately, and the link to bot-api.md.
3. Unless the playtest's request has its own list, Black Bomb, Mega Tank, Piperunner,
   Stealth and Carrier are banned; for anyone but the operator they are always banned.

`tools/bot-api-admin.py off NAME` turns the bot away, `rotate` replaces its key and `revoke` removes it, all at
once. `hide` and `show` change whether others may pick it. `list` shows every record with its log.

## Changing the interface

Adding a field is safe at any time. During early access `/v1` may also change in place: names, and the shape of an
action (`actions_of` in server/bot_api.py). Say what changed, old beside new and dated, in the guide's Changes section, and
deploy while no outside bot is in a game. After early access, a rename gets a `/v2`.

## Not here

- Resigning and draw offers: `allowResign` and `allowDrawOffers` are false.
- The board after the last move: a finished game's observation has the result and the last position the
  bot was shown.
