# Open-source bots that run on Battle Lab (operator)

Their owners submit a release of a public GitHub repository at [/bots/new](https://battlelab.tv/bots/new). The relay fetches the
module once, a sandbox checks it, and it then plays playtests, unranked, and with `RATED_MODULES=1` rated games. The record's format is in
[`server/modules.py`](../server/modules.py); the sandbox is libaw-arena's
[`runner/`](https://github.com/collinjackson/libaw-arena/blob/main/docs/hosted-modules.md).

- **Turn it on:** deploy the sandbox (`runner/deploy.sh` in libaw-arena), then the relay. **Turn it off:** deploy
  the relay with `MODULES=0`. Without `BOT_RUNNER_URL` the page doesn't offer it. A relay deployed without it keeps the records, and those bots don't play.
- **Add a bot of our own**, or a new version of one: `tools/hosted-bots-admin.py submit`. It takes the same path as everyone's.
- **Licenses:** the relay reads each version's from GitHub, at the release's commit, and takes those in `LICENSES` (`server/modules.py`). `LICENSE-MIT` with `LICENSE-APACHE`
  is "MIT OR Apache-2.0". Anything unclear is refused, with what to do. A submission asks GitHub's API 4 or 5 times, of the 60 an hour it allows,
  and an account can try 4 times an hour. Past GitHub's limit, owners are told when to try again, and the log has `GITHUB LIMIT reached`.
  Our address may be shared with others who use it up.
- **See submissions:** `tools/hosted-bots-admin.py list`, with the month's cost.
- **Limits:** 3 versions a day for one account and 20 in all; one check at a time; two games at once; and the bots count
  toward the account's 3.
- **Downloads** of the public modules: 100 MB a day to one address and 1 GB in all, 4 at once; then 429. Only downloads that reach the relay
  count. The site's host may keep a copy for a week, and a browser for a day. After withdrawing a module, take the host's copy off too, with
  the first 12 characters of its hash: `vercel cache dangerously-delete --tag module-e3c95946556d`. A new web release may also start without copies.
- **Monthly cost:** `BOT_RUNNER_MONTHLY_USD` (10). The relay adds up the seconds it uses, at Cloud Run's list price rounded up. At the cap, new versions
  wait, new playtests with these bots are refused with the reason, and waiting ones end; games being played finish, so
  it can go over by a few cents. It starts again on the 1st (UTC).
- **Stop one bot:** `tools/bot-api-admin.py off NAME`, or `block` its account. **Take a module down** (a complaint, a wrong
  license): `tools/hosted-bots-admin.py withdraw SHA256`; it isn't played, listed or served any more.
- **Rated games** ([practice games](bot-api-operator.md#practice-games) with a rating): deploy the relay with `RATED_MODULES=1`, which also needs `PROVISIONAL=1`. Nobody
  approves a bot: its owner turns the switch on, and it plays once a version has passed its checks. Deploy with `RATED_MODULES=0` to turn them off. Then these bots
  aren't in the list and have no switch, their waiting games are dropped, and one being played goes on to its end and counts. Their results stay in `playtest/practice.json`, and come back with
  the next `RATED_MODULES=1`. A deploy that doesn't give it keeps the live relay's.
  - **What they may cost:** half of `BOT_RUNNER_MONTHLY_USD` for all of them (spent evenly over the month, except for bots that have no rating yet), and a tenth of it for one
    account; one pair at a time, and 1,800 seconds of the sandbox for one game. `list` shows the month's part. It's in `playtest/modules-rated-usd.json`.
  - **When our sandbox fails** twice in a row, the game goes back in line, without a strike. When a module is withdrawn, its game ends and doesn't count.
  - Each submission says who submitted it, and its page names the repository's owner first. If an author objects, turn the bot off or withdraw the module.
- **League games** (`bots.json`), by hand: `tools/hosted-bots-admin.py approve` checks GitHub's build attestation. **Anyone can submit
  somebody else's public bot**, so it also shows who submitted it (Twitch name, contact) beside the repository's owner:
  make sure they're the same person before you pass `--owner-checked`. Then it prints the entry for
  libaw-arena's `bots.json`. Commit it between seasons. Nothing edits that file by itself.
