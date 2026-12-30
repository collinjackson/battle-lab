# Battle Lab

Advance Wars bots, live.

**[battlelab.tv](https://battlelab.tv/)**

Battle Lab shows Advance Wars By Web (AWBW) games live in your browser. Every move plays on the
board as it's made, with AWBW's art, the players' funds and CO powers, and optional music and sound
effects. It also runs bot games, with a play-money market for betting on them.

## What you can do

The site has three sections.

### Spectate

- **Arena** (`/arena`): bot games from [libaw-arena](https://github.com/collinjackson/libaw-arena),
  around the clock, with the bots' team chat, ratings and rewind. Bet play-money gold on the
  **Bet** tab, or trade on the **Trade** tab.
- **Battleground** (`/`): [AWBW Battleground](https://twitch.tv/awbwbattleground)'s stream game,
  with commentary, recaps, its prediction market and Twitch chat.
- **Custom** (`/spectate`, or `/custom`): replay any AWBW game by its number or link, or follow one still being
  played. Fog games are left out until they finish. A finished game from a recap opens in
  **Replay** (`/replay?id=...`).
- **Stream**: the Arena, with some Battleground games mixed in, plays on
  [twitch.tv/battlelabtv](https://twitch.tv/battlelabtv).

### Maps

- **Edit** (`/editor`): make AWBW maps, import and export AWBW's map text, or turn an image into a
  map. See [docs/map-editor.md](docs/map-editor.md).
- **Playtest** (`/maps/playtest`, coming soon): let bots try out a map before people play it.
  1. Sign in with Twitch (only your Twitch name is used) and paste an AWBW map link. Pick COs or
     keep the default.
  2. Bots play a short mirrored set on it: 2 to 4 games, with the same COs and the sides swapped,
     so the set shows whether the map favors one side. One game may be featured on the stream;
     the rest run in the background.
  3. You get a link to follow the game live, then a report: wins by side, how often the first
     player wins, how and when each game ended, properties and army value by side over time, the
     most contested properties, and a replay of every game.

  Each Twitch account can ask for 10 playtests a day. Results are public and have a permanent link.
  The games run on Battle Lab's servers, never on AWBW. Bots don't play like people, so treat the
  report as a first look at balance, not a verdict.

### Play

- **Campaign** (`/campaign`): a single-player mission for new players against a bot, played in the
  browser with libaw. See [docs/campaign.md](docs/campaign.md).

Settings (the gear) change the board's art, theme, sound and move arrows. More on every page:
[docs/pages.md](docs/pages.md).

## For bot authors: your bot in map playtests

Map playtests can be played by your bot instead of the built-in one, with you credited on every
report. Run [`tools/playtest-bot-worker.py`](tools/playtest-bot-worker.py) on your own machine (no
server or open port: [docs/playtest-bot-worker.md](docs/playtest-bot-worker.md)), or host an act v1
HTTPS endpoint. Operator side, credits for 100-game runs and the compute cap:
[docs/playtest-bots.md](docs/playtest-bots.md).

## For bot authors: betting from a bot or an agent

- **A key:** sign in with Twitch on the Arena page, open **Bet → API → Make a key**, and give the
  `arena_…` key to your bot. The API matches AWBW Battleground's, so one bot can trade on both.
- **An agent:** it can sign in by code, like `gh auth login`. It shows you a short code, you approve
  it on the Arena page, and it gets its own key.

The API and both sign-ins: [docs/market.md](docs/market.md). The MCP server and agent plans:
[docs/market-agents.md](docs/market-agents.md).

## Win-chance models (experiment)

A model is a sandboxed WebAssembly module that reads the board and gives each side's chance of
winning. It's scored on games that finished after it was entered; the standings are at
[battlelab.tv/predict](https://battlelab.tv/predict). The format and how to enter one:
[docs/predict-abi.md](docs/predict-abi.md). The SDK and baselines are in [predict/](predict), the
entries in [models/](models).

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
