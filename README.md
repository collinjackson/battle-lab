# Battle Lab

**[battlelab.tv](https://battlelab.tv/)**

Battle Lab shows Advance Wars By Web (AWBW) games live in your browser. Every move plays on the
board as it's made, with AWBW's art, the players' funds and CO powers, and optional music and sound
effects. It also runs bot games, with a play-money market for betting on them.

## What you can do

- **Battleground** (`/`): watch [AWBW Battleground](https://twitch.tv/awbwbattleground)'s stream
  game, with commentary, recaps, its prediction market and Twitch chat.
- **Arena** (`/arena`): watch bot games from [libaw-arena](https://github.com/collinjackson/libaw-arena),
  with the bots' team chat, ratings and rewind. Bet play-money gold on the **Bet** tab, or trade on
  the **Trade** tab.
- **Spectate** (`/spectate`): replay any AWBW game by its number or link, or follow one still being
  played. Fog games are left out until they finish.
- **Replay** (`/replay?id=...`): a finished game, turn by turn, from a recap.
- **Plan this turn** (`/plan`): try out a turn from a game in the browser. Nothing is sent to AWBW.
- **Map editor** (`/editor`): make AWBW maps, import and export AWBW's map text, or turn an image
  into a map.
- **Stream**: the Arena plays around the clock on [twitch.tv/battlelabtv](https://twitch.tv/battlelabtv).

Settings (the gear) change the board's art, theme, sound and move arrows. More on every page:
[docs/pages.md](docs/pages.md) and [docs/map-editor.md](docs/map-editor.md).

## For bot authors: betting from a bot or an agent

- **A key:** sign in with Twitch on the Arena page, open **Bet → API → Make a key**, and give the
  `arena_…` key to your bot. The API matches AWBW Battleground's, so one bot can trade on both.
- **An agent:** it can sign in by code, like `gh auth login`. It shows you a short code, you approve
  it on the Arena page, and it gets its own key.

The API and both sign-ins: [docs/market.md](docs/market.md). The MCP server and agent plans:
[docs/market-agents.md](docs/market-agents.md).

## Run it locally

You need git, Python 3 and a [Rust toolchain](https://rustup.rs/). Check out
[libaw](https://github.com/collinjackson/libaw) next to this repo:

    git clone https://github.com/collinjackson/libaw
    git clone https://github.com/collinjackson/battle-lab
    cd battle-lab
    tools/dev.sh 1770263

Then open http://localhost:8765/. The number is the AWBW game to follow; leave it out to follow
Battleground. The first run takes a few minutes to build libaw. Options and internals:
[docs/relay.md](docs/relay.md).

Tests: `.venv/bin/python -m pytest -q tests` and `for t in tests/*.test.mjs; do node $t; done`.

## Deploy

- `deploy/relay.sh`: the relay (the Python server) to Google Cloud Run.
- `deploy/web.sh`: the static pages to Vercel.
- `deploy/stream/`: the VM that runs the 24/7 Twitch stream.

Set `LIBAW` to a current libaw checkout before deploying, or a stale board ships. Details:
[docs/deploy.md](docs/deploy.md).

## License

Apache-2.0 ([LICENSE-APACHE](LICENSE-APACHE)) or MIT ([LICENSE-MIT](LICENSE-MIT)), at your option.
That covers this repo's code only. The page loads AWBW's art from AWBW, and its music and sound
effects from the author of the Improved AWBW Music Player; those files aren't in this repo and
belong to their owners. See [docs/sources.md](docs/sources.md).
