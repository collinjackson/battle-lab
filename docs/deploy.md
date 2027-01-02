# Deploying Battle Lab

## The relay and the page

The hosted copy is at battlelab.tv (also battle-lab-pi.vercel.app).

Any host that runs a Python web server with one instance always up will do; set `GAME` in its
environment to follow one game. The hosted copy runs the server on Google Cloud Run
(`deploy/relay.sh`) and the page on Vercel (`deploy/web.sh`, with `config.js` naming the
server). `GET /health` reports whether the server's loops are running and how many viewers are
connected.

- `deploy/relay.sh` builds the relay's image (with libaw from `LIBAW`, default `~/repos/libaw`) and
  deploys it to Cloud Run as one instance with CPU always on, since it is the one poller AWBW sees.
  It wires in the optional secrets (the Arena push token, turn cards, recaps, Search AI, the
  market's Twitch app) when they exist, and deletes old revisions so only one relay polls AWBW.
  `BUILD_ONLY=1` builds the image locally and stops.
  It refuses while a playtest somebody asked for is playing or waiting, or when it can't read every record
  (`tools/playtests_running.py`), before the build and again before the new relay starts.
- It also refuses when a setting would go missing: `deploy/hosted-bots.env` (not committed; copy it from the checkout that
  deployed last), a secret, or anything else the live relay has. It names the setting, never its value.
  `DROP_SETTINGS=1` deploys without it.
- To roll back: `IMAGE=<the last good image> deploy/relay.sh` starts that image and builds nothing. It asks the same
  question first; `INTERRUPT_PLAYTESTS=1` goes ahead whatever the answer, for when it can't wait.
- A deleted revision's instance can linger while a WebSocket is open (up to the 3600 s request
  timeout). So the relay holds a lease in the store (`leader.json`, `server/lease.py`): only its
  holder runs the background loops (AWBW, Battleground, tournaments, the market's saves). A newer
  revision takes the lease at once and starts working when the old holder says it has stopped (at
  most 60 s later); an older instance that sees it
  logs `lost lease, stopping background work`, refuses store writes and AWBW requests, and closes
  its sockets with a `reconnect` frame so viewers move to the new revision. Cloud Run can also swap
  instances within a revision; then the one getting the requests takes the lease the same way, once
  the holder has had none for 45 s.
- `GET /health` shows the instance's lease state under `leader`. It answers 503 with `"ok": false`
  and a `problem` when the instance serving traffic hasn't held the lease for over 2 minutes,
  when Battleground's game moved over 15 minutes ago and the board hasn't followed, or when three
  recaps in a row have failed. A game that isn't moving, or no game, is no problem.
- `deploy/web.sh` publishes the static pages to Vercel, with `config.js` naming the relay.
  `RELAY=https://...` overrides the relay's URL.
- `deploy/web.sh` also reads the news page's posts from `gs://$BUCKET/battle-lab/news/`, and stops if it can't read them all ([news.md](news.md)).
- Both scripts vendor libaw's viewer from `LIBAW`. Set it to a current libaw checkout: a stale one
  ships a stale board and engine.
- `web/awbw-water.json` is made at deploy by `tools/awbw_water.py` and is never committed.
- `server/co-tiers.json` (AWBW's CO tier lists, for "Bot's choice" in playtests) is made by `deploy/relay.sh` from `CO_TIERS`, a local file,
  and is never committed. Without it the script stops.

## The 24/7 stream

The Arena's stream (twitch.tv/battlelabtv) is the Arena page's kiosk view, `/arena?stream=1`: 1280x720,
dark, no controls, no cursor; the CC0 sound effects on and the page's own music silent. Over the board it shows the odds (the win model's and
the market's), a "betting open" banner with a QR code to the page before each game's first move, the
model desk's cards (each labeled bot account's newest pick, stake, price and note this game) and
standings (gold, rank, 24 h and 7 day profit), a result card between games, and the music credit.
The QR code is drawn by [qrcode-generator](https://github.com/kazuhikoarase/qrcode-generator) 1.4.4
(MIT), loaded from cdnjs with SRI. The layout is CSS grid areas, so another size is a new template.

The phone view, `/arena?stream=1&layout=vertical` (1080x1920, `web/stream-layout.js`), is the same page in a
9:16 template: the link to watch (battlelab.tv/arena, or twitch.tv/awbwbattleground in a Battleground segment) and
the mode on top, the board full width in its own shape (letterboxed, at most half the height), then the seats with
their odds, the odds bars, the desk's picks and the newest commentary line, in big type, and the same result card.
The rotation carries `layout` between the two pages. A vertical page never posts `/stream-mode`: the 1280x720 page
stays the one that tells the relay what the stream shows. It isn't streamed yet. Twitch shows phone viewers a vertical
feed only through Dual Format, which is Enhanced Broadcasting (one multitrack E-RTMP connection whose tracks
Twitch's GetClientConfiguration picks for the sending app and GPU). It is made for OBS 32+ (with Aitum Vertical),
Streamlabs Desktop or XSplit on a machine with a hardware encoder. It has no second stream key and no plain
ffmpeg recipe, and the VM's ffmpeg 6.1 can't write multitrack FLV.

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
beside the first on its own display. To show another page of ours for a while, put its address in
`/opt/battlelab-stream/page-main` and end the browser (remove the file and end it again to go back): the
stream stays connected, and that page's browser profile is kept between reloads. Only that browser has a DevTools
port, on 127.0.0.1: `live_file.py` (`battlelab-stream-live@main`) reads the page's game through it and keeps one public file up
to date, with a signed link that can write nothing else. ffmpeg's log (`journalctl -u battlelab-stream@main`) masks the key.

Rebuilding the VM: on Hetzner Cloud (project battle-lab), make an Ubuntu 24.04 server labeled
`app=battlelab-stream`. Give it the `battlelab-stream` SSH key (~/.ssh/battlelab_stream) and the
`battlelab-stream-ssh` firewall, which lets in SSH only. Then run `deploy.sh` and `golive.sh` against its IP. The
first one ran on a cx33 (4 vCPU, 8 GB; cpx21 is retired): at 30 fps and 2500k it used 57-61% CPU, with
Chrome's software rendering taking about a core and ffmpeg another. If a smaller machine runs short, set `FPS=24` or
`VBITRATE=2000k`. To check a change before going live, record to a file: set `OUTPUT` and `DURATION` in the env
file, start the unit, copy the file back, and look at its frames and loudness (`ffmpeg -af ebur128`).

## Monitoring

Outage alerts email the owner when something breaks and again when it recovers
(`deploy/monitor/`, set up by `ALERT_EMAIL=… deploy/monitor/deploy.sh`, rerunnable):

- **battle-lab-monitor**, a Cloud Run job that Cloud Scheduler runs every 5 minutes
  (`deploy/monitor/monitor.py`). It logs `monitor: ok <check>` or `monitor: FAIL <check>: <why>` for
  `relay` (the market answers), `arena` (the Arena's board, `/exhibition.json`, had a new move in the last
  6 minutes, or a new game within 10 minutes of the last one's end), `desk` (the model desk bet on a game past its prematch window: catches the desk stopping
  or OpenRouter running out) and `stream` (twitch.tv/battlelabtv is live).
- Log-based metrics `battle_lab_monitor_fail` (by check), `battle_lab_monitor_runs` and
  `reel_narration_fail` (the recap reel's narration or captions failing, e.g. OpenAI out of credit).
- While the Arena is switched off on purpose, tell the monitor: `gcloud run jobs update
  battle-lab-monitor --region us-central1 --project comtower --update-env-vars ARENA_OFF=1`
  (`--remove-env-vars ARENA_OFF` when it is back).
- Alert policies: `arena` failing once (6 to 8 minutes after the last move); any check failing twice in 20 minutes; the monitor not running for 20 minutes;
  recap narration failing. They email the "Battle Lab alerts" channel.

Not covered yet: a frozen stream picture while Twitch still shows it live (the stream VM's own
watchdog reloads Chrome).
