#!/bin/bash
# One stream: Xvfb, PulseAudio (a null sink for the page's sound effects), Chrome in kiosk mode on the
# Arena's ?stream=1 page, and ffmpeg capturing the display and the sink, with the music mixed in. Run by battlelab-stream@INSTANCE.service as the stream user, with
# /etc/battlelab-stream.env (and /etc/battlelab-stream-INSTANCE.env, if any) in the environment.
# Size, display, page and output are all settings, so a second instance (a portrait view, say) can run
# beside the first with its own env file. The stream key is never printed: ffmpeg's log is masked.
set -euo pipefail
INST=${1:-main}
W=${WIDTH:-1280} H=${HEIGHT:-720} FPS=${FPS:-30}
VB=${VBITRATE:-2500k} AB=${ABITRATE:-160k}
DISP=${DISPLAY_NUM:-99}
PAGE=${PAGE_URL:-https://battlelab.tv/arena?stream=1}
MUSIC=${MUSIC_DIR:-/opt/battlelab-stream/music}
STATE=/var/lib/battlelab-stream/$INST
mkdir -p "$STATE"
# The music is -20 LUFS; the effects run nearly all the time, so at full level (peaks near 0 dBFS, the mix
# at -11 LUFS) they buried it. At 0.5 the effects peak around -6 dBFS and the mix sits near -15 LUFS.
MUSIC_GAIN=${MUSIC_GAIN:-1.0} SFX_GAIN=${SFX_GAIN:-0.5}
export DISPLAY=:$DISP
# This instance's own PulseAudio, its default sink a null sink that ffmpeg records (SINK.monitor).
SINK=bl_$INST
export XDG_RUNTIME_DIR=$STATE/run PULSE_SERVER=unix:$STATE/run/pulse.sock
rm -rf "$XDG_RUNTIME_DIR"; mkdir -m 700 -p "$XDG_RUNTIME_DIR"

if [[ -n ${OUTPUT:-} ]]; then OUT=$OUTPUT; FMT=()
elif [[ -n ${STREAM_KEY:-} && $STREAM_KEY != PLACEHOLDER* ]]; then OUT="rtmp://${INGEST:-live.twitch.tv/app}/$STREAM_KEY"; FMT=(-f flv)
else echo "no OUTPUT and no STREAM_KEY in /etc/battlelab-stream.env" >&2; exit 1; fi

# The playlist: every track, shuffled afresh each round, many rounds (the input loops after that).
LIST=$STATE/playlist.txt
: > "$LIST"
for _ in $(seq 60); do ls "$MUSIC"/*.flac | shuf | sed "s/'/'\\\\''/g; s/.*/file '&'/" >> "$LIST"; done

Xvfb ":$DISP" -screen 0 "${W}x${H}x24" -nocursor -nolisten tcp 2>/dev/null &
for _ in $(seq 50); do [[ -e /tmp/.X11-unix/X$DISP ]] && break; sleep 0.2; done
pulseaudio -n --daemonize=no --exit-idle-time=-1 --disallow-exit --log-target=stderr --log-level=warning \
  -L "module-null-sink sink_name=$SINK rate=44100" -L "module-native-protocol-unix socket=${PULSE_SERVER#unix:}" &
for _ in $(seq 50); do pactl info >/dev/null 2>&1 && break; sleep 0.2; done
pactl set-default-sink "$SINK"

# Chrome in a loop: the watchdog reloads the page by ending the browser, and this starts a fresh one
# (a new profile each time, so there's no restore prompt).
# Another page of ours for a while: its address in page-INSTANCE beside this script, read at each browser start, so a
# switch only ends the browser. Its profile is kept between starts: such a page may hold its state there. Only then the
# browser has a DevTools port, on 127.0.0.1 (live_file.py).
(
  while true; do
    SHOW=$PAGE PROFILE=$STATE/chrome KEEP=()
    OTHER=$(head -n 1 "$(dirname "$0")/page-$INST" 2>/dev/null) || OTHER=
    if [[ $OTHER == https://battlelab.tv/* ]]; then SHOW=$OTHER PROFILE=$STATE/chrome-kept KEEP=(--hide-crash-restore-bubble --remote-debugging-port=9333)
    else rm -rf "$STATE/chrome"; fi
    google-chrome --user-data-dir="$PROFILE" "${KEEP[@]}" --kiosk --app="$SHOW" --window-position=0,0 --window-size="$W,$H" \
      --no-first-run --no-default-browser-check --noerrdialogs --disable-infobars --disable-translate --disable-features=Translate,MediaRouter \
      --disable-session-crashed-bubble --autoplay-policy=no-user-gesture-required --password-store=basic --check-for-update-interval=31536000 \
      --disable-background-timer-throttling --disable-renderer-backgrounding --disable-backgrounding-occluded-windows \
      --force-device-scale-factor=1 >/dev/null 2>&1 || true
    sleep 3
  done
) &

sleep "${WARMUP:-8}"
# The log: ffmpeg's progress lines every 30 s, one a line, with the key masked out.
ffmpeg -hide_banner -nostdin -loglevel info -stats_period 30 \
  -thread_queue_size 1024 -f x11grab -draw_mouse 0 -framerate "$FPS" -video_size "${W}x${H}" -i ":$DISP.0+0,0" \
  -thread_queue_size 1024 -re -stream_loop -1 -f concat -safe 0 -i "$LIST" \
  -thread_queue_size 1024 -f pulse -sample_rate 44100 -channels 2 -i "$SINK.monitor" \
  -filter_complex "[1:a]volume=$MUSIC_GAIN[m];[2:a]aresample=async=1000,volume=$SFX_GAIN[s];[m][s]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95:level=false[a]" \
  -map 0:v -map "[a]" \
  -c:v libx264 -preset veryfast -pix_fmt yuv420p -r "$FPS" -g $((FPS * 2)) -keyint_min $((FPS * 2)) -sc_threshold 0 \
  -b:v "$VB" -minrate "$VB" -maxrate "$VB" -bufsize "$VB" -x264-params nal-hrd=cbr \
  -c:a aac -b:a "$AB" -ar 44100 -ac 2 \
  ${DURATION:+-t "$DURATION"} "${FMT[@]}" -y "$OUT" 2>&1 \
  | perl -pe 'BEGIN { $/ = "\r"; $| = 1 } s/\r/\n/; my $k = $ENV{STREAM_KEY} // ""; s/\Q$k\E/[key]/g if length $k > 4;'
