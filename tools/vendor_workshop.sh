#!/usr/bin/env bash
# Makes vendor/workshop, served at /workshop/ for playtests in the browser (docs/local-playtest.md): the referee (Rust, built here)
# and the open bots' published modules, each checked against its hash. Then what the bot editor needs (docs/workshop.md): AssemblyScript's compiler and
# CodeMirror from npm, each package checked against its hash, and libaw-arena's example bots and map at the commit below.
# Writes over what's there and deletes nothing. Needs cargo, node, git and curl.   LIBAW, LIBAW_ARENA: checkouts to use.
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

# ---- The bot editor ----
LIBAW="${LIBAW:-$([[ -d "$HERE/../libaw" ]] && echo "$HERE/../libaw" || echo "$HOME/repos/awbw/libaw")}"
ARENA_COMMIT=5be02edfea95a380b0f37c0e997cadc59e5c0fe8   # workshop/referee/Cargo.toml names it too
mkdir -p "$OUT/asc" "$OUT/lib" "$OUT/kit"
npm_package() {   # name version hash (npm's dist.integrity) [folder] -> unpacked in $CACHE/name-version, or in the folder
  local base="${1##*/}" d="${4:-$CACHE/$1-$2}" got f; f="$CACHE/${1//\//-}-$2.tgz"
  [[ -f "$f" ]] || curl -fsSL "https://registry.npmjs.org/$1/-/$base-$2.tgz" -o "$f"
  got="sha512-$(openssl dgst -sha512 -binary "$f" | openssl base64 -A)"
  [[ "$got" == "$3" ]] || { echo "$f isn't the package this page was tested with (its hash is $got)" >&2; exit 1; }
  mkdir -p "$d"; tar -xzf "$f" -C "$d" --strip-components 1
}
AS=0.28.21 BINARYEN=131.0.0-nightly.20260721 LONG=5.3.2
npm_package assemblyscript $AS "sha512-dlMfJ2Z0RQ+/DkQU4tR1uYulkp+sQkJt6IjjSTwdxs+XGkSfU8jmCihEP7z0Ckg3Wad9X9cmP2uSDeB62vnrnw=="
npm_package binaryen $BINARYEN "sha512-AAQIkhfbYXh4FBObwBrlO+5L+6Rp6OOMOjh6AdT0M+GLNLyrwKWgtW+EzmizNgx9CWDfTJPfDtKoZi62QESbtg=="
npm_package long $LONG "sha512-mNAgZ1GmyNhD7AuqnTG3/VQ26o760+ZYBPKjPvugO8+nLbYfX6TVpJPseBvopbdY+qpZ/lKUnmEc1LeZYS3QAA=="
# A worker has no import map, so the files name each other by path.
point() { sed -e 's#from"binaryen"#from"./binaryen.js"#g' -e 's#from"long"#from"./long.js"#g' -e 's#from"assemblyscript"#from"./assemblyscript.js"#g' -e '/^\/\/# sourceMappingURL/d' "$1" > "$2"; }
point "$CACHE/assemblyscript-$AS/dist/asc.js" "$OUT/asc/asc.js"
point "$CACHE/assemblyscript-$AS/dist/assemblyscript.js" "$OUT/asc/assemblyscript.js"
cp "$CACHE/long-$LONG/index.js" "$OUT/asc/long.js"
cp "$CACHE/binaryen-$BINARYEN/index.js" "$OUT/asc/binaryen.js"
cp "$CACHE/assemblyscript-$AS/LICENSE" "$OUT/asc/LICENSE-assemblyscript.txt"
cp "$CACHE/assemblyscript-$AS/NOTICE" "$OUT/asc/NOTICE-assemblyscript.txt"
cp "$CACHE/binaryen-$BINARYEN/LICENSE" "$OUT/asc/LICENSE-binaryen.txt"
cp "$CACHE/long-$LONG/LICENSE" "$OUT/asc/LICENSE-long.txt"

# The page's code editor: CodeMirror (MIT), the parts that workshop/editor/codemirror.js names, in one file.
ED="$CACHE/editor"; mkdir -p "$OUT/editor" "$ED"
while read -r name version hash; do npm_package "$name" "$version" "$hash" "$ED/node_modules/$name"; done <<'PACKAGES'
@codemirror/autocomplete 6.20.4 sha512-yF8RhOf2SXlg00+qtupzLhrglcas61boqaONiNcbPIebHCpJocpqTBA6dyrtUrQO47hqyTdeob/3XnYilT7TaQ==
@codemirror/commands 6.11.2 sha512-NbH6Q9lmcXvf9s5/mMJIwL2Hjl2NEdsN/dDlezGnaFOQgNZ59dT7ndKUf21/PIjJacD/Ti2Ifi4TsBkO6WHvsg==
@codemirror/lang-javascript 6.2.5 sha512-zD4e5mS+50htS7F+TYjBPsiIFGanfVqg4HyUz6WNFikgOPf2BgKlx+TQedI1w6n/IqRBVBbBWmGFdLB/7uxO4A==
@codemirror/language 6.13.1 sha512-zfvU2r3TyylQLMj/te+5CnQ0rSqZi8B1oTCBbQkagcLW4Xc6imab6qN+pEJhsuNOLaJqiRyBXp9UhWA1DhVvDw==
@codemirror/lint 6.9.8 sha512-qNvtcE73xUto/D1RvtgSRI4A1Hg8ekxlvtZpjHpdpisLBnhyu82EUEJMEgaxkjuQCA8vqnrylENWKOsEDCOHcw==
@codemirror/search 6.7.3 sha512-pD3bONMUhzkg4+cTpk3mkh3UAveJbZ5fhqPlRhYsP7mgBPEGhyy+8aUvy7Nggsc8MlZMkS1SKGzC7iFGh4YkUw==
@codemirror/state 6.7.6 sha512-kAz+AncRtKuIknedxT1bq4XwXv4UowhbkHU1myPrtVb/jZtImWuV5BXzv5vK6i3kYACsdiZiQKFQQ5Mq7elW8w==
@codemirror/streamparser 6.0.0 sha512-JTFPF6xrfjt0mnfGPgzcLiMwYmvIyNaoizp8BYzv8FE8KrT6GBGDZ190rtt+O7Wke3gG/MFHyiY9YGNeimof4w==
@codemirror/view 6.44.5 sha512-mFVeR1A4126S6l/N6kaCLENrbXu3JhLRC1ClR62l1vG8YtS8ACL5YM3WGvIM7SBezmFcrNvBVB+rnThHNM5iJQ==
@lezer/common 1.5.7 sha512-3+3PN+M/3xSjrlQz8/wBPOl+JYGJ+G37ZszHfnhphFwj41qPUPxsz4WEic3ZyVpL23rX1qefaGqz0lA7jGUqwg==
@lezer/highlight 1.2.5 sha512-O1GMVKgtf5YspFaRzpmqkVgMtIk2HG9uMAbH6wdAIdNh3TVzCsch/+cRi+6l2//UGDKe6NB9BW3cvuR5ezMQ0w==
@lezer/javascript 1.5.8 sha512-iUlrcmNPQNI4oK+a4dQsuswiLrXcUqXH2lWuVSxaRsLyWkQC/sla2qKwQQeiEL/lMDTwGNinQUQwRCvEjkiO8A==
@lezer/lr 1.4.14 sha512-f1RBJ41YrcpBXZZyQ29T47mF0QiMlkyPzmAfjejqBIl4pbtsF2lXMVcxI6KR4JjDvT4Jn3Jl2KlQECP74L8r3Q==
@marijn/find-cluster-break 1.0.4 sha512-Wy0V7+SGUjnF9/TkiM1hKVDPj7jKXduPNboMVtHTA8dySMURWqfg/JZ9E2Sq8JgSJmkl7k7Qe9FLeMSrSraWmQ==
crelt 1.0.7 sha512-aK6BbWfhf4U/wCcLHKPJl/xa6VkVstRaPywWtMKGwuOLc/wZTyQYuoxgvZnNsBvv7Kg3YTBQYYBCggcviQczuA==
style-mod 4.1.5 sha512-WQ2llCZa9sZSkJA+aOwpg5DkfbAXFKGh//t3MRTBeruFiSBC+GXUmbBzrw3bXyboCWAbtCW9InDfBsXrRD/rAg==
w3c-keyname 2.2.8 sha512-dpojBhNsCNN7T82Tm7k26A6G9ML3NkhDsnw9n/eoxSRlVBB4CEtIQ/KTCLI2Fwf3ataSXRhYFkQi3SlnFwPvPQ==
PACKAGES
ESBUILD=0.28.2   # MIT; used here only, nothing of it is served
npm_package esbuild-wasm $ESBUILD "sha512-GccVwhv3mmOUVQHCQm2Ox/rby8n/EqUwvZxE6Pjfikrq/lWw9g9WX/u9EykWnpot3Ko6j426DgQdea2xWKIAQA=="
cp "$HERE/workshop/editor/codemirror.js" "$ED/codemirror.js"
(cd "$ED" && node "$CACHE/esbuild-wasm-$ESBUILD/bin/esbuild" codemirror.js --bundle --minify --format=esm --target=es2022 --log-level=warning --outfile="$OUT/editor/codemirror.js")
for d in "$ED"/node_modules/* "$ED"/node_modules/@*/*; do [[ ! -f "$d/LICENSE" ]] || { printf '%s\n\n' "${d#"$ED"/node_modules/}"; cat "$d/LICENSE"; printf '\n\n'; }; done > "$OUT/editor/LICENSE-codemirror.txt"

ARENA="${LIBAW_ARENA:-$CACHE/libaw-arena}"
[[ -d "$ARENA/.git" ]] || git clone -q https://github.com/collinjackson/libaw-arena "$ARENA"
[[ "$(git -C "$ARENA" rev-parse HEAD)" == "$ARENA_COMMIT" ]] || git -C "$ARENA" checkout -q "$ARENA_COMMIT"
for b in random hinted; do
  (cd "$ARENA" && cargo build -q --release --locked --target wasm32-unknown-unknown --manifest-path "bots/$b/Cargo.toml" --target-dir "$CACHE/bots")
  cp "$CACHE/bots/wasm32-unknown-unknown/release/bot_$b.wasm" "$OUT/bots/$b.wasm"
done
for b in random hinted; do cat "$ARENA/LICENSE-MIT" "$ARENA/LICENSE-APACHE" > "$OUT/bots/$b-LICENSE.txt"; done
node "$HERE/workshop/maps/make.mjs" "$LIBAW" "$OUT/maps"
{ node "$HERE/workshop/lib/tables.mjs" "$LIBAW"; cat "$HERE/workshop/lib/battlelab.ts"; } > "$OUT/lib/battlelab.ts"
node "$HERE/workshop/lib/names.mjs" "$OUT/lib/battlelab.ts" "$LIBAW" > "$OUT/lib/names.json"
cp "$HERE/workshop/lib/main.ts" "$OUT/lib/"
(cd "$HERE" && node --input-type=module -e "import { LESSONS } from './web/workshop-lessons.js'; process.stdout.write(LESSONS.at(-1).after)") > "$OUT/lib/starter.ts"   # the last lesson's bot, free play's example
node "$HERE/workshop/ai/prompt.mjs" "$OUT/lib" > "$OUT/lib/guide.txt"   # for Copy for AI
cp "$HERE/workshop/kit/lab.mjs" "$OUT/kit/" && node "$HERE/workshop/kit/agents.mjs" "$OUT/lib" > "$OUT/kit/AGENTS.md"   # the folder for a coding agent
echo "made $OUT ($(du -sh "$OUT" | cut -f1))"
