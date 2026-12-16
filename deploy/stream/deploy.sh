#!/bin/zsh
# Set up (or update) the stream VM: packages, the stream user, the scripts and units, and the music.
#   STREAM_HOST=root@HOST deploy/stream/deploy.sh
# MUSIC: the Endless soundtrack's synth-only tracks (bl-*.mp3, CC0), default ~/repos/endless/tracks/out.
# Leaves /etc/battlelab-stream.env alone if it exists; a new one gets a placeholder key and file output,
# so nothing streams until the key is put in. Doesn't start the stream.
set -euo pipefail
HERE=${0:A:h}
: ${STREAM_HOST:?set STREAM_HOST=root@HOST}
MUSIC=${MUSIC:-$HOME/repos/endless/tracks/out}
SSH=(ssh -i ${SSH_KEY:-$HOME/.ssh/battlelab_stream} -o StrictHostKeyChecking=accept-new $STREAM_HOST)
SCP=(scp -i ${SSH_KEY:-$HOME/.ssh/battlelab_stream} -o StrictHostKeyChecking=accept-new)
$SSH 'bash -s' <<'SH'
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
PKGS="xvfb ffmpeg pulseaudio pulseaudio-utils fonts-noto fonts-noto-color-emoji unattended-upgrades wget"
dpkg -s $PKGS >/dev/null 2>&1 || { apt-get update -q; apt-get install -yq --no-install-recommends $PKGS; }
if ! command -v google-chrome >/dev/null; then
  wget -qO /tmp/chrome.deb https://dl.google.com/linux/direct/google-chrome-stable_current_amd64.deb
  apt-get install -yq /tmp/chrome.deb && rm /tmp/chrome.deb
fi
# Security updates, and Chrome's (from Google's repo, which the deb adds); the watchdog's reloads pick up a new Chrome.
cat > /etc/apt/apt.conf.d/51battlelab-unattended <<'C'
Unattended-Upgrade::Origins-Pattern { "origin=Google LLC,codename=stable"; };
C
systemctl enable --now unattended-upgrades >/dev/null
id stream >/dev/null 2>&1 || useradd --system --home-dir /var/lib/battlelab-stream --create-home --shell /usr/sbin/nologin stream
mkdir -p /opt/battlelab-stream/music
if [ ! -f /etc/battlelab-stream.env ]; then
  install -m 600 -o root -g root /dev/null /etc/battlelab-stream.env
  printf '%s\n' '# Battle Lab stream settings (root only). To go live: put the key in, remove OUTPUT, restart the unit.' \
    'STREAM_KEY=PLACEHOLDER' '# INGEST=live.twitch.tv/app' 'OUTPUT=/var/lib/battlelab-stream/main/test.mkv' 'DURATION=150' > /etc/battlelab-stream.env
fi
SH
$SCP $HERE/stream.sh $HERE/watchdog.sh $STREAM_HOST:/opt/battlelab-stream/
$SCP $HERE/battlelab-stream@.service $HERE/battlelab-stream-watchdog@.service $HERE/battlelab-stream-watchdog@.timer $STREAM_HOST:/etc/systemd/system/
$SCP $MUSIC/bl-*.mp3 $STREAM_HOST:/opt/battlelab-stream/music/
# Each track evened out to -20 LUFS once (two-pass loudnorm), so the stream needs no live filter.
$SSH 'bash -s' <<'SH'
set -euo pipefail
cd /opt/battlelab-stream/music
for f in bl-*.mp3; do
  o=${f%.mp3}.flac; [ -f "$o" ] && [ "$o" -nt "$f" ] && continue
  m=$(ffmpeg -nostdin -hide_banner -i "$f" -af loudnorm=I=-20:TP=-2:LRA=11:print_format=json -f null - 2>&1 | sed -n '/^{/,/^}/p')
  g() { echo "$m" | sed -n "s/.*\"$1\" : \"\(.*\)\".*/\1/p"; }
  ffmpeg -nostdin -loglevel error -y -i "$f" -af "loudnorm=I=-20:TP=-2:LRA=11:measured_I=$(g input_i):measured_TP=$(g input_tp):measured_LRA=$(g input_lra):measured_thresh=$(g input_thresh):offset=$(g target_offset):linear=true" -ar 44100 -ac 2 "$o"
done
chmod +x /opt/battlelab-stream/*.sh
systemctl daemon-reload
systemctl enable battlelab-stream-watchdog@main.timer >/dev/null
echo "ready: $(ls /opt/battlelab-stream/music/*.flac | wc -l) tracks; start with: systemctl enable --now battlelab-stream@main battlelab-stream-watchdog@main.timer"
SH
