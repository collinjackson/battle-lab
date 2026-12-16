#!/bin/zsh
# Put the Twitch stream key on the VM and start streaming (or stop: golive.sh stop).
#   STREAM_HOST=root@HOST deploy/stream/golive.sh
# The key comes from the macOS Keychain (KEY_ITEM, default battlelab-twitch-stream-key) and goes to
# /etc/battlelab-stream.env (root, mode 600) over ssh's stdin: never an argument, never printed.
set -euo pipefail
: ${STREAM_HOST:?set STREAM_HOST=root@HOST}
SSH=(ssh -i ${SSH_KEY:-$HOME/.ssh/battlelab_stream} $STREAM_HOST)
if [[ ${1:-} == stop ]]; then $SSH 'systemctl disable --now battlelab-stream@main'; exit; fi
KEY=$(security find-generic-password -s ${KEY_ITEM:-battlelab-twitch-stream-key} -w)
[[ $KEY == live_* ]] || { echo "that doesn't look like a Twitch stream key" >&2; exit 1; }
print -r -- "$KEY" | $SSH 'bash -c '\''set -e; read -r k; umask 077
  printf "%s\n" "# Battle Lab stream settings (root only)." "STREAM_KEY=$k" "INGEST=${INGEST:-live.twitch.tv/app}" > /etc/battlelab-stream.env.new
  chown root:root /etc/battlelab-stream.env.new; chmod 600 /etc/battlelab-stream.env.new; mv /etc/battlelab-stream.env.new /etc/battlelab-stream.env
  systemctl enable battlelab-stream-watchdog@main.timer >/dev/null; systemctl start battlelab-stream-watchdog@main.timer
  systemctl enable battlelab-stream@main >/dev/null; systemctl restart battlelab-stream@main; echo started'\'''
unset KEY
