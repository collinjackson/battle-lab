# Open-source bots that run on Battle Lab (operator)

Their owners submit a release of a public GitHub repository at [/bots](https://battlelab.tv/bots). The relay fetches the
module once, a sandbox checks it, and it then plays playtests, unranked. The record's format is in
[`server/modules.py`](../server/modules.py); the sandbox is libaw-arena's
[`runner/`](https://github.com/collinjackson/libaw-arena/blob/main/docs/hosted-modules.md).

- **Turn it on:** deploy the sandbox (`runner/deploy.sh` in libaw-arena), then the relay. **Turn it off:** deploy
  the relay with `MODULES=0`. Without `BOT_RUNNER_URL` the page doesn't offer it. A relay deployed without it keeps the records, and those bots don't play.
- **Add a bot of our own**, or a new version of one: `tools/hosted-bots-admin.py submit`. It takes the same path as everyone's.
- **See submissions:** `tools/hosted-bots-admin.py list`, with the month's cost.
- **Limits:** 3 versions a day for one account and 20 in all; one check at a time; two games at once; and the bots count
  toward the account's 3.
- **Downloads** of the public modules: 100 MB a day to one address and 1 GB in all, 4 at once; then 429. They're cached
  for an hour, so a withdrawn one can be served that much longer by a cache.
- **Monthly cost:** `BOT_RUNNER_MONTHLY_USD` (10). The relay adds up the seconds it uses, at Cloud Run's list price rounded up. At the cap, new versions
  wait, new playtests with these bots are refused with the reason, and waiting ones end; games being played finish, so
  it can go over by a few cents. It starts again on the 1st (UTC).
- **Stop one bot:** `tools/bot-api-admin.py off NAME`, or `block` its account. **Take a module down** (a complaint, a wrong
  license): `tools/hosted-bots-admin.py withdraw SHA256`; it isn't played, listed or served any more.
- **Ranked games:** `tools/hosted-bots-admin.py approve` checks GitHub's build attestation. **Anyone can submit
  somebody else's public bot**, so it also shows who submitted it (Twitch name, contact) beside the repository's owner:
  make sure they're the same person before you pass `--owner-checked`. Then it prints the entry for
  libaw-arena's `bots.json`. Commit it between seasons. Nothing edits that file by itself.
