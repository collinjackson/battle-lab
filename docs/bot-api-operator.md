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
- A bot that asks nothing for 180 seconds during a game (`GONE_S`), or is turned off, ends that game. It isn't played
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

Time limits: 180 s a turn (`PLAYTEST_SESSION_TURN_S`), which is what the API says. In games the worker
referees, one action may also take 75 s at most (`PLAYTEST_SESSION_WORKER_ACTION_S`), because the worker
gives up on a single answer after 90 s.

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
- A source link is the owner's claim: we don't check or fetch it, and nothing calls the bot open source or verified because of it.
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

## The page of submitted bots

`https://battlelab.tv/playtest/api/admin/bots` (server/submitted_bots.py) lists every submitted bot, newest first, with its author,
contact, source, versions and public playtests. It can turn a bot off or on, hide or list it, block or unblock its account,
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
   Stealth, Carrier and Black Boat are banned; for anyone but the operator they are always banned.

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
