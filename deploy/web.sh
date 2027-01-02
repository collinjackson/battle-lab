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
for f in libaw_wasm.js libaw_wasm_bg.wasm; do   # /plan and /campaign can't start without the engine
  [[ -s $HERE/vendor/libaw/web/pkg/$f ]] || { echo "web.sh: $f is missing: set LIBAW to a libaw checkout with web/pkg built" >&2; exit 1; }
done
WATER=$HERE/web/awbw-water.json   # AWBW sprite-sheet coordinates: made locally, never committed
grep -q '"version": *3[,}]' $WATER 2>/dev/null || python3 -I $HERE/tools/awbw_water.py   # remade when missing or made by an older awbw_water.py (VERSION)
OUT=$HERE/deploy/out/battle-lab          # kept between runs: it holds the .vercel link
mkdir -p $OUT; find $OUT -mindepth 1 -maxdepth 1 ! -name .vercel -exec rm -rf {} +
cp $HERE/web/index.html $HERE/web/exhibition.html $HERE/web/lab.js $HERE/web/lab.css $HERE/web/theme-classic.css $HERE/web/exhibition.js $HERE/web/arena-market.js $HERE/web/commentary.js $HERE/web/battleground.js $HERE/web/bg-stream.js $HERE/web/stream-rotation.js $HERE/web/stream-layout.js $HERE/web/seat-card.js $HERE/web/recaps.js $HERE/web/map-credit.js $HERE/web/recap-text.js $HERE/web/registry.js $HERE/web/replay.html $HERE/web/replay.js $HERE/web/turn-notes.js $HERE/web/tab-memory.js \
   $HERE/web/awbw-water.json $HERE/web/sound.js $HERE/web/controls.js $HERE/web/boardbar.js $HERE/web/arena-game.js $HERE/web/rated.js $HERE/web/rated-core.js $HERE/web/season.js $HERE/web/favicon.svg \
   $HERE/web/campaign.html $HERE/web/campaign.js $HERE/web/practice-frame.js $HERE/web/board.js \
   $HERE/web/tourney-stream.html $HERE/web/tourney-stream.js $HERE/web/featured-stream.html $HERE/web/featured-stream.js $HERE/web/featured-core.js $HERE/web/featured-council.js $HERE/web/plan.html $HERE/web/plan.js $HERE/web/plan-core.js $HERE/web/plan-button.js $HERE/web/visit.js $HERE/web/nav.js $HERE/web/site-foot.js $HERE/web/page-sound.js $OUT/
mkdir -p $OUT/stats && cp $HERE/web/traffic.html $OUT/stats/traffic.html   # /stats/traffic (unlisted, noindex, keyed): anonymous visit counts
cp -R $HERE/vendor/libaw $OUT/libaw
cp $HERE/web/editor.html $HERE/web/editor.js $HERE/web/map-core.js $HERE/web/map-image.js $HERE/web/map-check.js $HERE/web/map-png.js $OUT/   # the map editor (/editor)
mkdir -p $OUT/sfx $OUT/music && cp -R $HERE/web/sfx/cc0 $OUT/sfx/cc0 && cp -R $HERE/web/music/cc0 $OUT/music/cc0   # the CC0 effects and music (their READMEs)
mkdir -p $OUT/campaign && cp $HERE/web/leaderboard.html $OUT/campaign/leaderboard.html   # /campaign/leaderboard (unlisted, like the campaign)
cp $HERE/web/predict.html $HERE/web/predict.js $OUT/   # /predict (unlisted, noindex): who predicts AWBW games best (server/predict.py)
mkdir -p $OUT/maps && cp $HERE/web/map-playtest.html $OUT/maps/playtest.html && cp $HERE/web/map-playtest.js $HERE/web/playtest-format.js $OUT/   # /maps/playtest (unlisted, noindex): bots playtest an AWBW map
LP=(local-playtest.js local-playtest-worker.js local-playtest-game.js local-playtest-report.js workshop-run.js workshop-bots.js)   # playtests in the browser (docs/local-playtest.md)
cp $HERE/web/${^LP} $OUT/
$HERE/tools/vendor_workshop.sh
mkdir -p $OUT/workshop/bots
cp $HERE/vendor/workshop/referee.wasm $OUT/workshop/
for b in greedy jakeman commanderwars-normal commanderwars-counterpoint; do cp $HERE/vendor/workshop/bots/$b.wasm $HERE/vendor/workshop/bots/$b-LICENSE.txt $OUT/workshop/bots/; done
# /bots/tutorial and /bots/write (noindex): the bot editor, an experiment (docs/workshop.md)
WS=(workshop.js workshop-answer.js workshop-build.js workshop-compare.js workshop-compile.js workshop-editor.js workshop-foes.js workshop-kit.js workshop-lessons.js workshop-maps.js workshop-names.js workshop-play.js workshop-report.js workshop-store.js)
cp $HERE/web/workshop.html $HERE/web/${^WS} $OUT/
cp -R $HERE/vendor/workshop/{asc,editor,kit,lib,maps} $OUT/workshop/
for b in random hinted; do cp $HERE/vendor/workshop/bots/$b.wasm $HERE/vendor/workshop/bots/$b-LICENSE.txt $OUT/workshop/bots/; done
cp $HERE/web/bots.html $HERE/web/bots.js $HERE/web/bots.css $OUT/   # /bots (noindex): your bots and their keys for the bot API (server/my_bots.py)
cp $HERE/web/ladder.html $HERE/web/ladder.js $OUT/   # /ladder[/NAME | /season/MONTH] (noindex): the unverified ladder (server/ladder.py)
cp $HERE/web/league.html $HERE/web/league.js $HERE/web/league-home.js $HERE/web/board-picture.js $HERE/web/match.css $OUT/   # /league[/ID | /season/MONTH] (noindex): the league (server/league.py)
cp $HERE/web/bot.html $HERE/web/bot.js $HERE/web/bot-picture.js $HERE/web/badges.js $HERE/web/versions.js $HERE/web/markdown.js $HERE/web/github-mark-black.svg $HERE/web/github-mark-white.svg $OUT/   # /bots/NAME (noindex): a bot's profile (server/profiles.py)
python3 -I $HERE/tools/bot_guide.py $OUT   # /bots/guide (noindex): the bot authors' guide, made from docs/bot-api.md; the same as /bots/guide.md
cp $HERE/web/llms.txt $OUT/   # /llms.txt: how a coding agent gets somebody's bot playing
cp $HERE/web/playtest.html $OUT/campaign/playtest.html   # /campaign/playtest (unlisted, noindex): every mission, for playtesting
cp $HERE/web/tournament.html $HERE/web/tournament.js $OUT/   # /t/SLUG (unlisted, noindex): a tournament's page (server/tournament.py)
cp $HERE/web/laws.html $HERE/web/laws.js $HERE/web/laws-core.js $OUT/   # /laws[/GAME[/doc/ID]] (noindex): the law book of a free-for-all's bots (server/council.py)
cp $HERE/web/chat-plays.html $HERE/web/chat-plays.css $HERE/web/chat-plays{,-core,-notation,-outside,-pick,-screen,-table,-twitch,-view,-vote,-worker}.js $OUT/   # /chat-plays (noindex): chat plays a bot on the stream (docs/chat-plays.md)
cp $HERE/web/stats.html $HERE/web/stats.js $HERE/web/stats.json $HERE/web/co-portrait.js $HERE/web/co-choice.js $OUT/   # /stats (unlisted, noindex): replay archive statistics, aggregates only
mkdir -p $OUT/stats/data && cp $HERE/web/stats/data/*.csv $HERE/web/stats/data/index.html $OUT/stats/data/   # /stats/data/<chart>.csv: each chart's numbers (stable URLs for spreadsheets)
cp $HERE/web/replay.html $OUT/spectate.html    # /spectate: the replay page with its Load AWBW game box (/custom redirects here)
cp $HERE/web/exhibition.html $OUT/arena.html   # the Arena page's address; /exhibition redirects to it
cp $HERE/web/index.html $OUT/battleground.html   # Battleground moved off the home page
cp $HERE/web/exhibition.html $OUT/index.html   # the home page is the Arena for now (Collin, 2026-12-15)
node $HERE/tools/news.mjs $OUT   # /news, /news/some-title and /news/feed.xml from the posts in the bucket; it stops the deploy if one can't be read (docs/news.md)
print -r -- "window.BATTLE_LAB_RELAY = '$RELAY';" > $OUT/config.js
# Hosted arena bots' public endpoints: /bots/NAME/act and /bots/NAME/health are passed through to
# the bot's own server, so its registry entry names this site, not the server. The origins aren't
# committed: HOSTED_BOTS="NAME=https://ORIGIN ..." from the environment, else deploy/hosted-bots.env
# (gitignored, one NAME=https://ORIGIN a line).
if [[ -z ${HOSTED_BOTS:-} && ! -f $HERE/deploy/hosted-bots.env ]]; then
  echo "web.sh: deploy/hosted-bots.env is missing (gitignored; copy it from the main checkout) or set HOSTED_BOTS" >&2
  exit 1
fi
HB=${HOSTED_BOTS:-$( { grep -v '^#' $HERE/deploy/hosted-bots.env || true; } | tr '\n' ' ' )}
REWRITES=""
for pair in ${=HB}; do
  name=${pair%%=*}; origin=${pair#*=}
  [[ $name =~ '^[a-z0-9_-]+$' && $origin =~ '^https://[A-Za-z0-9.-]+(/[A-Za-z0-9._/-]*)?$' ]] || { echo "bad hosted bot $pair" >&2; exit 1; }
  REWRITES+="${REWRITES:+,}{ \"source\": \"/bots/$name/:path(act|health)\", \"destination\": \"${origin%/}/:path\" }"
done
# Map playtests' API and Twitch sign-in go to the relay on this site's own address, so the session
# cookie is battlelab.tv's (server/twitch_session.py; the Twitch app's callback is https://battlelab.tv/auth/twitch/callback).
CHAT_PLAYS=https://storage.googleapis.com/comtower-shorts/chat-plays   # control.json: what /chat-plays plays. live.json: the position now, for viewers. Anyone can read them, only we can write them
OWN_REWRITES="{ \"source\": \"/chat-plays/control.json\", \"destination\": \"$CHAT_PLAYS/control.json\" }, { \"source\": \"/chat-plays/live.json\", \"destination\": \"$CHAT_PLAYS/live.json\" }, { \"source\": \"/bots/tutorial\", \"destination\": \"/workshop\" }, { \"source\": \"/bots/write\", \"destination\": \"/workshop\" }, { \"source\": \"/analytics/visit\", \"destination\": \"$RELAY/analytics/visit\" }, { \"source\": \"/t/:slug\", \"destination\": \"/tournament\" }, { \"source\": \"/ladder/:path*\", \"destination\": \"/ladder\" }, { \"source\": \"/league/api/:path*\", \"destination\": \"$RELAY/league/api/:path*\" }, { \"source\": \"/league/:path*\", \"destination\": \"/league\" }, { \"source\": \"/bots/new\", \"destination\": \"/bots\" }, { \"source\": \"/bots/:name([^/.]+)\", \"destination\": \"/bot\" }, { \"source\": \"/laws/:path*\", \"destination\": \"/laws\" }, { \"source\": \"/playtest/api/:path*\", \"destination\": \"$RELAY/playtest/api/:path*\" }, { \"source\": \"/predict/api/:path*\", \"destination\": \"$RELAY/predict/api/:path*\" }, { \"source\": \"/auth/twitch/:path*\", \"destination\": \"$RELAY/auth/twitch/:path*\" }, { \"source\": \"/auth/logout\", \"destination\": \"$RELAY/auth/logout\" }"
[[ -n $REWRITES ]] || echo "web.sh: no hosted bots (HOSTED_BOTS or deploy/hosted-bots.env): /bots/* won't be served" >&2
cat > $OUT/vercel.json <<JSON
{ "cleanUrls": true,
  "rewrites": [$OWN_REWRITES${REWRITES:+,}$REWRITES],
  "redirects": [{ "source": "/exhibition", "destination": "/arena", "permanent": true },
    { "source": "/bots/flakbot-53", "destination": "/bots/flakbot", "permanent": true },
    { "source": "/custom", "has": [{ "type": "query", "key": "practice" }], "destination": "/campaign", "permanent": false },
    { "source": "/practice", "destination": "/campaign", "permanent": false },
    { "source": "/custom", "destination": "/spectate", "permanent": true }],
  "headers": [
  { "source": "/(index.html|arena|arena.html|battleground|battleground.html|exhibition|exhibition.html|lab.js|lab.css|theme-classic.css|exhibition.js|arena-market.js|recaps.js|map-credit.js|recap-text.js|registry.js|replay|replay.html|spectate|spectate.html|replay.js|turn-notes.js|campaign|campaign.html|campaign.js|practice-frame.js|board.js|campaign/leaderboard|campaign/leaderboard.html|campaign/playtest|campaign/playtest.html|plan|plan.html|plan.js|plan-core.js|plan-button.js|controls.js|boardbar.js|arena-game.js|rated.js|rated-core.js|season.js|sound.js|tab-memory.js|visit.js|nav.js|site-foot.js|page-sound.js|stats/traffic|stats/traffic.html|commentary.js|battleground.js|bg-stream.js|stream-rotation.js|stream-layout.js|seat-card.js|config.js)?", "headers": [{ "key": "Cache-Control", "value": "public, max-age=0, must-revalidate" }] }
  ,{ "source": "/(bots|bots.html|bots.js|bots.css|bot|bot.html|bot.js|versions.js|markdown.js|league|league.html|league.js|league-home.js|match.css|board-picture.js|bot-picture.js|badges.js|ladder|ladder.html|ladder.js|maps/playtest|maps/playtest.html|map-playtest.js|playtest-format.js|local-playtest.js|local-playtest-worker.js|local-playtest-game.js|local-playtest-report.js|workshop-run.js|workshop-bots.js|workshop|workshop.html|workshop.js|workshop-answer.js|workshop-build.js|workshop-compare.js|workshop-compile.js|workshop-editor.js|workshop-foes.js|workshop-kit.js|workshop-lessons.js|workshop-maps.js|workshop-names.js|workshop-play.js|workshop-report.js|workshop-store.js|workshop/.*|editor|editor.html|editor.js|map-core.js|map-image.js|map-check.js|map-png.js|stats|stats.html|stats.js|stats.json|co-portrait.js|co-choice.js|predict|predict.html|predict.js|tournament|tournament.html|tournament.js|featured-stream|featured-stream.html|featured-stream.js|featured-core.js|featured-council.js|laws|laws.html|laws.js|laws-core.js|chat-plays|chat-plays.html|chat-plays.css|chat-plays.js|chat-plays-[a-z]+.js)", "headers": [{ "key": "Cache-Control", "value": "public, max-age=0, must-revalidate" }] }
 ,{ "source": "/(bots|bots.html|bots/new)", "headers": [{ "key": "Content-Security-Policy", "value": "frame-ancestors 'none'" }, { "key": "X-Frame-Options", "value": "DENY" }, { "key": "Referrer-Policy", "value": "same-origin" }] }
 ,{ "source": "/bots/((?!new$|guide$)[^/]+)", "headers": [{ "key": "Content-Security-Policy", "value": "frame-ancestors 'self'" }, { "key": "X-Frame-Options", "value": "SAMEORIGIN" }, { "key": "Referrer-Policy", "value": "same-origin" }] }
 ,{ "source": "/workshop", "headers": [{ "key": "Content-Security-Policy", "value": "frame-ancestors 'self'" }, { "key": "X-Frame-Options", "value": "SAMEORIGIN" }, { "key": "Referrer-Policy", "value": "same-origin" }, { "key": "X-Robots-Tag", "value": "noindex, nofollow" }] }
 ,{ "source": "/chat-plays", "headers": [{ "key": "X-Frame-Options", "value": "DENY" }, { "key": "Referrer-Policy", "value": "same-origin" }, { "key": "X-Robots-Tag", "value": "noindex, nofollow" }] }
 ,{ "source": "/chat-plays-worker.js", "headers": [{ "key": "Content-Security-Policy", "value": "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'" }] }
 ,{ "source": "/workshop-play.js", "headers": [{ "key": "Content-Security-Policy", "value": "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self'" }] }
 ,{ "source": "/workshop-compile.js", "headers": [{ "key": "Content-Security-Policy", "value": "default-src 'none'; script-src 'self' 'wasm-unsafe-eval'; connect-src 'self' data:" }] }
 ,{ "source": "/(news|news/.*)", "headers": [{ "key": "Cache-Control", "value": "public, max-age=0, must-revalidate" }] }
 ,{ "source": "/laws/:path*", "headers": [{ "key": "Cache-Control", "value": "public, max-age=0, must-revalidate" }, { "key": "X-Robots-Tag", "value": "noindex, nofollow" }] }
 ,{ "source": "/ladder/:path*", "headers": [{ "key": "Cache-Control", "value": "public, max-age=0, must-revalidate" }, { "key": "X-Robots-Tag", "value": "noindex, nofollow" }] }
 ,{ "source": "/league/((?!api/).*)", "headers": [{ "key": "Cache-Control", "value": "public, max-age=0, must-revalidate" }, { "key": "X-Robots-Tag", "value": "noindex, nofollow" }] }
 ,{ "source": "/bots/:name", "headers": [{ "key": "Cache-Control", "value": "public, max-age=0, must-revalidate" }, { "key": "X-Robots-Tag", "value": "noindex, nofollow" }] }
 ,{ "source": "/t/:slug", "headers": [{ "key": "Cache-Control", "value": "public, max-age=0, must-revalidate" }, { "key": "X-Robots-Tag", "value": "noindex, nofollow" }] }
] }
JSON
# A page that links, or a page's script that imports, a file not copied above would be broken: no deploy.
python3 -I - $OUT <<'PY' || exit 1
import pathlib, re, sys
out = pathlib.Path(sys.argv[1])
gone = sorted({f"{f.name} imports {m}" for f in out.glob("*.js") for m in re.findall(r"""^\s*(?:import|export)\b[^;'"]*['"]\./([\w./-]+\.js)['"]""", f.read_text(errors="replace"), re.M) if not (out / m).exists()})
gone += sorted({f"{f.relative_to(out)} links /{m}" for f in out.rglob("*.html") for m in re.findall(r"""<(?:link|script)\b[^>]*?\b(?:href|src)="/([\w./-]+\.(?:css|js))\"""", f.read_text(errors="replace")) if not (out / m).exists()})
if gone: sys.exit("web.sh: not copied: " + "; ".join(gone))
PY
[[ ${BUILD_ONLY:-0} == 1 ]] && { echo "built $OUT (BUILD_ONLY=1: not deployed)"; exit 0; }
cd $OUT
vercel deploy --prod --yes
# The posts' addresses are live now, so no later deploy may drop one. The next deploy does this too, if it fails here.
node $HERE/tools/news.mjs --published $OUT || { echo "web.sh: the site IS deployed, but its news addresses weren't noted: node tools/news.mjs --published $OUT" >&2; exit 1; }
