#!/bin/zsh
# Deploy Battle Lab's pages to Vercel (project battle-lab): web/index.html and exhibition.html with
# their shared lab.js and lab.css, libaw's vendored viewer,
# and config.js naming the relay (Cloud Run). Static only; the dynamic parts are the relay's.
#   deploy/web.sh            (RELAY=https://... to override the Cloud Run URL)
set -euo pipefail
export CLOUDSDK_ACTIVE_CONFIG_NAME=${GCLOUD_CONFIG:-com-tower}
HERE=${0:A:h:h}
RELAY=${RELAY:-$(gcloud run services describe battle-lab --project ${PROJECT:-comtower} --region ${REGION:-us-central1} --format 'value(status.url)')}
[[ $RELAY == https://* ]] || { echo "no relay URL" >&2; exit 1; }
$HERE/tools/vendor_libaw.sh
WATER=$HERE/web/awbw-water.json   # AWBW sprite-sheet coordinates: made locally, never committed
[[ -f $WATER ]] || python3 -I $HERE/tools/awbw_water.py
OUT=$HERE/deploy/out/battle-lab          # kept between runs: it holds the .vercel link
mkdir -p $OUT; find $OUT -mindepth 1 -maxdepth 1 ! -name .vercel -exec rm -rf {} +
cp $HERE/web/index.html $HERE/web/exhibition.html $HERE/web/lab.js $HERE/web/lab.css $HERE/web/exhibition.js $HERE/web/commentary.js $HERE/web/battleground.js $HERE/web/recaps.js $HERE/web/recap-text.js $HERE/web/replay.html $HERE/web/replay.js $HERE/web/tab-memory.js \
   $HERE/web/awbw-water.json $HERE/web/sound.js $HERE/web/controls.js $HERE/web/boardbar.js $HERE/web/arena-game.js $HERE/web/favicon.svg $OUT/
cp -R $HERE/vendor/libaw $OUT/libaw
mkdir -p $OUT/sfx $OUT/music && cp -R $HERE/web/sfx/cc0 $OUT/sfx/cc0 && cp -R $HERE/web/music/cc0 $OUT/music/cc0   # the CC0 effects and music (their READMEs)
cp $HERE/web/replay.html $OUT/custom.html      # /custom: the replay page with its Load AWBW game box
cp $HERE/web/exhibition.html $OUT/arena.html   # the Arena page's address; /exhibition redirects to it
print -r -- "window.BATTLE_LAB_RELAY = '$RELAY';" > $OUT/config.js
cat > $OUT/vercel.json <<'JSON'
{ "cleanUrls": true,
  "redirects": [{ "source": "/exhibition", "destination": "/arena", "permanent": true }],
  "headers": [
  { "source": "/(index.html|arena|arena.html|exhibition|exhibition.html|lab.js|lab.css|exhibition.js|recaps.js|recap-text.js|replay|replay.html|custom|custom.html|replay.js|controls.js|boardbar.js|arena-game.js|sound.js|tab-memory.js|commentary.js|battleground.js|config.js)?", "headers": [{ "key": "Cache-Control", "value": "public, max-age=0, must-revalidate" }] }
] }
JSON
cd $OUT && vercel deploy --prod --yes
