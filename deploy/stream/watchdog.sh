#!/bin/bash
# Run every minute by battlelab-stream-watchdog@INSTANCE.timer: if the screen hasn't changed for
# STALL_MIN minutes (default 10), or the browser has run RELOAD_HOURS (default 4), end the browser;
# stream.sh starts a fresh one on the page.
set -uo pipefail
INST=${1:-main}
W=${WIDTH:-1280} H=${HEIGHT:-720} DISP=${DISPLAY_NUM:-99}
STATE=/var/lib/battlelab-stream/$INST
pid=$(pgrep -o -u "$(id -u)" -f -- "--user-data-dir=$STATE/chrome") || exit 0
hash=$(ffmpeg -nostdin -loglevel error -f x11grab -video_size "${W}x${H}" -i ":$DISP.0+0,0" -frames:v 1 -vf scale=320:-1 -f rawvideo - | md5sum | cut -d' ' -f1)
now=$(date +%s)
read -r last since < "$STATE/watch" 2>/dev/null || { last=; since=$now; }
[[ $hash == "$last" ]] || since=$now
echo "$hash $since" > "$STATE/watch"
age=$(ps -o etimes= -p "$pid" | tr -d ' ')
if (( now - since >= ${STALL_MIN:-10} * 60 )); then
  echo "screen unchanged for $(( (now - since) / 60 )) min: reloading the browser"; kill "$pid"; echo "$hash $now" > "$STATE/watch"
elif (( age >= ${RELOAD_HOURS:-4} * 3600 )); then
  echo "browser up $(( age / 3600 )) h: reloading it"; kill "$pid"
fi
