#!/usr/bin/env bash
# "Chat plays" on this machine (docs/chat-plays.md): http://localhost:8861/chat-plays?host=1&test=1, with a box for made-up chat lines.
# Without &test=1 it reads the channel's real chat, read only. The controls are var/chat-plays/control.json.   PORT, LIBAW
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
if [[ -z "${LIBAW:-}" && ! -d "$HERE/../libaw" && -d "$HOME/repos/awbw/libaw" ]]; then export LIBAW="$HOME/repos/awbw/libaw"; fi
[[ -d "$HERE/vendor/libaw/web" ]] || "$HERE/tools/vendor_libaw.sh"
[[ -f "$HERE/vendor/workshop/lib/battlelab.ts" ]] || nice "$HERE/tools/vendor_workshop.sh"
exec python3 -I "$HERE/tools/workshop_serve.py" "${PORT:-8861}" '/chat-plays?host=1&test=1'
