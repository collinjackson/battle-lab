# Outside bots and credits in map playtests

The proposal is [battle-lab#4](https://github.com/collinjackson/battle-lab/issues/4). The code is
`server/playtest_bots.py`; the queue and the report are in `server/playtest.py`.

## How a playtest uses an outside bot

- The operator registers a bot (below). `GET /playtest/api/bots` lists the enabled ones with their
  rules, caps, total playtest games and whether they're up. The form offers a bot only when the
  map size, fog, funds and both COs are inside its rules, and the relay checks the same on
  `POST /playtest/api/new` (`"bot": NAME`).
- The bot plays both seats, mirrored, with seats swapped every other game, as the built-in bot
  does. Bot playtests are never featured on the stream.
- The relay plays these games itself (`HostedRunner`, worker `"hosted"`, on the lease holder), so a
  game costs no new machine. libaw's referee (`awbw-replay --match`, with `MATCH_STORYBOARD` for
  the replay) runs one process per game. Both seats are HTTP agents on the relay's loopback
  (`/playtest/hosted/KEY/act`, KEY random per game). Each request is turned into act v1 and sent to
  the bot. While it waits, the referee blocks on a socket and the relay awaits, so waiting uses no
  CPU. `PLAYTEST_HOSTED_MAX` (default 4) caps games at once across all bots.
- The legality check, strikes and time limit follow
  [act v1](https://github.com/collinjackson/libaw-arena/blob/main/docs/act-v1.md):
  - The referee checks each answer against the legal actions of the seat's view. An illegal
    action, an error, a reply that isn't an action, or no reply within `think_ms` + 5 s ends the
    turn as a strike.
  - After 300 actions in a turn, the turn ends.
  - 10 failed calls in a row stop the game, and it goes back in the queue (3 tries).
- Reports name the bot, its author, link and version (`rec["bot"]`), and count strikes. The bot's
  total playtest games are in the registry (`played`) and on the page.

### Two ways for an author to connect

| mode | the author runs | the relay |
|---|---|---|
| `hosted` | an HTTPS server: `GET ENDPOINT/health`, `POST ENDPOINT/act` with the bearer token (act v1, as in the Arena) | calls the endpoint |
| `connect` | [`tools/playtest-bot-worker.py`](../tools/playtest-bot-worker.py) on their own machine, no inbound port ([author spec](playtest-bot-worker.md)) | queues requests; the worker long-polls `POST /playtest/api/bot/poll?bot=NAME` and answers `POST /playtest/api/bot/reply?bot=NAME&id=ID`, both with the bot's token |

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

`"enabled": false` keeps an entry but stops offering it. `token_secret` defaults to
`playtest-bot-NAME` (in `PLAYTEST_BOT_SECRET_PROJECT`, default the relay's project). Locally,
`PLAYTEST_BOT_TOKEN_NAME` (upper case, `-` as `_`) stands in for the secret.

## Credits and the monthly cap

- Playtests of up to 8 games are free, as before. 10 to 100 games (even) cost 1 credit per game
  above 8. The credits are taken when the playtest is asked for, and given back for games that
  weren't played (failed or cancelled).
- Credits are per Twitch login and granted only by the operator. There is no way to buy them.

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
