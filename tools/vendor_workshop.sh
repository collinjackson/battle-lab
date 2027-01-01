#!/usr/bin/env bash
# Makes vendor/workshop, served at /workshop/ for playtests in the browser (docs/local-playtest.md): the referee (Rust, built here)
# and the open bots' published modules, each checked against its hash. Writes over what's there and deletes nothing. Needs cargo and curl.
set -euo pipefail
HERE="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$HERE/vendor/workshop"; CACHE="$HERE/vendor/workshop-cache"
mkdir -p "$OUT/bots" "$CACHE"
export CARGO_BUILD_JOBS="${CARGO_BUILD_JOBS:-2}"

# The League's open-source bots: their published files, unchanged (the same ones as libaw-arena's bots.json), and the licenses at their commits.
published() {   # id url sha256 repository commit license-file...
  local id="$1" url="$2" sha="$3" repo="$4" commit="$5" l f; shift 5
  f="$CACHE/$id-${sha:0:12}.wasm"
  [[ -f "$f" ]] || curl -fsSL "$url" -o "$f"
  [[ "$(openssl dgst -sha256 -r "$f" | cut -c1-64)" == "$sha" ]] || { echo "$f isn't the published $id" >&2; exit 1; }
  cp "$f" "$OUT/bots/$id.wasm"
  : > "$OUT/bots/$id-LICENSE.txt"
  for l in "$@"; do curl -fsSL "https://raw.githubusercontent.com/$repo/$commit/$l" >> "$OUT/bots/$id-LICENSE.txt"; printf '\n' >> "$OUT/bots/$id-LICENSE.txt"; done
}
GH=https://github.com
published greedy $GH/collinjackson/libaw-arena/releases/download/greedy-1d86536/awbw-sim-greedy.wasm 7838801edeb69696ad46856a8aaf91777e85f5a51c4fd2e69259c2b86c2a1ef4 \
  hevol-awbw/awbw-sim-greedy 1d86536a8cf5f796a7f974d3680b1709736d9463 LICENSE
published jakeman $GH/collinjackson/defendpeace-rs/releases/download/v1/jakeman.wasm 93a0236a10e571c7995eb6a3c74a62da6eca5f58878d8add4d9390a795663945 \
  collinjackson/defendpeace-rs 449f60a242c22dd7cdbf74e6bffa97a4dd67b7d0 LICENSE
published commanderwars-normal $GH/collinjackson/commanderwars-rs/releases/download/v1/commanderwars-normal.wasm 6e62746b5a5251a0e558a4c7bba97223f8077245e98dbf89963b6005944b92c0 \
  collinjackson/commanderwars-rs 625f5782f792999d9ab282e1e3187862df1f1618 LICENSE COPYING
published commanderwars-counterpoint $GH/collinjackson/commanderwars-rs/releases/download/v4/commanderwars-normal-counterpoint.wasm 902116ba647b0adefc1bc8827d06d2e048b947316ab4d6096777722829d4caae \
  collinjackson/commanderwars-rs 90db225b8db8326b4125a10bb986a8662d240ad5 LICENSE COPYING
(cd "$HERE/workshop/referee" && cargo build -q --release --locked --target wasm32-unknown-unknown)
cp "$HERE/workshop/referee/target/wasm32-unknown-unknown/release/workshop_referee.wasm" "$OUT/referee.wasm"
echo "made $OUT ($(du -sh "$OUT" | cut -f1))"
