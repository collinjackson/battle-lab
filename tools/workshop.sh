#!/usr/bin/env bash
# Write a bot in the browser, on this machine: http://localhost:8770/bots/tutorial (docs/workshop.md).
# The first run builds what the page needs (a few minutes).   PORT, LIBAW, LIBAW_ARENA
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
if [[ -z "${LIBAW:-}" && ! -d "$HERE/../libaw" && -d "$HOME/repos/awbw/libaw" ]]; then export LIBAW="$HOME/repos/awbw/libaw"; fi
[[ -d "$HERE/vendor/libaw/web" ]] || "$HERE/tools/vendor_libaw.sh"
[[ -f "$HERE/vendor/workshop/lib/battlelab.ts" ]] || nice "$HERE/tools/vendor_workshop.sh"
exec python3 -I "$HERE/tools/workshop_serve.py" "${PORT:-8770}"
