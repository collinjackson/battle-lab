#!/bin/zsh
# Deploy Battle Lab's relay to Cloud Run (PROJECT, default comtower; REGION, default us-central1) as `battle-lab`, public.
# The page itself is on Vercel (deploy/web.sh); the relay serves it too, as a backup address.
# Exactly one instance, CPU always on: it is the one poller AWBW sees, and its background tasks
# (Battleground's feed, the AWBW walker) must run between requests. The season log lives in
# gs://$BUCKET/battle-lab/.
#   deploy/relay.sh          (BUILD_ONLY=1: build the image locally and stop)
set -euo pipefail
export CLOUDSDK_ACTIVE_CONFIG_NAME=${GCLOUD_CONFIG:-com-tower}
P=${PROJECT:-comtower} R=${REGION:-us-central1} SVC=battle-lab BUCKET=${BUCKET:-comtower-battle-lab}
HERE=${0:A:h:h} LIBAW=${LIBAW:-$HOME/repos/libaw}
$HERE/tools/vendor_libaw.sh
# The campaign's maps, the only ones Search AI's route accepts (server/campaign-maps.json, from
# libaw's web/pkg; not committed). Without them the route refuses every map.
node $HERE/tools/campaign_maps.mjs $LIBAW $HERE/server/campaign-maps.json || exit 1
WATER=$HERE/web/awbw-water.json   # AWBW sprite-sheet coordinates: made locally, never committed
grep -q '"version": *3[,}]' $WATER 2>/dev/null || python3 -I $HERE/tools/awbw_water.py   # remade when missing or made by an older awbw_water.py (VERSION)
CTX=$(mktemp -d)
mkdir -p $CTX/libaw $CTX/app
cp $LIBAW/Cargo.toml $LIBAW/Cargo.lock $CTX/libaw/
rsync -a --exclude target $LIBAW/crates $LIBAW/data $CTX/libaw/
# libaw compiles some lists in from metrics/ (e.g. map-edited-games.txt): copy it too (empty if absent).
mkdir -p $CTX/libaw/metrics; [[ -d $LIBAW/metrics ]] && rsync -a $LIBAW/metrics/ $CTX/libaw/metrics/
rsync -a --exclude __pycache__ $HERE/server $HERE/web $HERE/vendor $HERE/requirements.txt $CTX/app/
cp ${0:A:h}/Dockerfile $CTX/
if [[ -n ${BUILD_ONLY:-} ]]; then docker build -t $SVC $CTX; rm -rf $CTX; exit; fi
SA=battle-lab@$P.iam.gserviceaccount.com
gcloud iam service-accounts describe $SA --project $P >/dev/null 2>&1 ||
  gcloud iam service-accounts create battle-lab --project $P --display-name "battle-lab relay" >/dev/null
gcloud storage buckets describe gs://$BUCKET --project $P >/dev/null 2>&1 ||
  gcloud storage buckets create gs://$BUCKET --project $P --location $R --uniform-bucket-level-access >/dev/null
gcloud storage buckets add-iam-policy-binding gs://$BUCKET --member serviceAccount:$SA --role roles/storage.objectAdmin >/dev/null
# The exhibition's push token (POST /exhibition/ingest), if its secret exists. The runner's copy
# lives on its own host, root-only; it is never in a repo.
TOKEN_SECRET=battle-lab-exhibition-token SECRETS=()
if gcloud secrets describe $TOKEN_SECRET --project $P >/dev/null 2>&1; then
  gcloud secrets add-iam-policy-binding $TOKEN_SECRET --project $P --member serviceAccount:$SA \
    --role roles/secretmanager.secretAccessor >/dev/null
  SECRETS=("EXHIBITION_TOKEN=${TOKEN_SECRET}:latest")
fi
# Live commentary on the stream game: the turn-card service (its URL, and its bearer token from
# Secret Manager), when both exist. Boards then go out 15 s late, so each line is ready in time.
CARDS_SVC=arena-turn-cards CARD_SECRET=arena-card-token
ENVS=(STORE=gs://$BUCKET/battle-lab SEASON=season-1 SEASON_START=14508)
CARDS_URL=$(gcloud run services describe $CARDS_SVC --project $P --region $R --format 'value(status.url)' 2>/dev/null || true)
if [[ -n $CARDS_URL ]] && gcloud secrets describe $CARD_SECRET --project $P >/dev/null 2>&1; then
  gcloud secrets add-iam-policy-binding $CARD_SECRET --project $P --member serviceAccount:$SA \
    --role roles/secretmanager.secretAccessor >/dev/null
  SECRETS+=("TURN_CARD_TOKEN=${CARD_SECRET}:latest")
  ENVS+=("TURN_CARDS=$CARDS_URL/turn-card")
fi
# Recap Shorts (server/recaps.py): the recap service's POST /short, its token, and Cloud Run's
# invoker role for this relay's account (the call carries the relay's Google identity token).
REEL_SVC=flakintelligence-reel REEL_SECRET=reel-token
REEL_URL=$(gcloud run services describe $REEL_SVC --project $P --region $R --format 'value(status.url)' 2>/dev/null || true)
if [[ -n $REEL_URL ]] && gcloud secrets describe $REEL_SECRET --project $P >/dev/null 2>&1; then
  gcloud secrets add-iam-policy-binding $REEL_SECRET --project $P --member serviceAccount:$SA \
    --role roles/secretmanager.secretAccessor >/dev/null
  gcloud run services add-iam-policy-binding $REEL_SVC --project $P --region $R --member serviceAccount:$SA \
    --role roles/run.invoker >/dev/null
  SECRETS+=("REEL_TOKEN=${REEL_SECRET}:latest")
  ENVS+=("SHORTS_URL=$REEL_URL/short" "SHORT_NARRATOR=${SHORT_NARRATOR:-booth}")
fi
# Search AI for the practice page (server/hosted_bot.py, POST /practice/bot/search-ai): its act-v1
# endpoint from deploy/hosted-bots.env (not committed) or SEARCH_AI_URL, and its bearer token from
# Secret Manager in the bot's project, read by this relay only (never in the page, git or a log).
SAI_P=${SEARCH_AI_PROJECT:-awbw-eval-1162} SAI_SECRET=search-ai-act-token
SAI_URL=${SEARCH_AI_URL:-$( [[ -f $HERE/deploy/hosted-bots.env ]] && sed -n 's/^search-ai=//p' $HERE/deploy/hosted-bots.env || true)}
SAI_REF=$(gcloud secrets describe $SAI_SECRET --project $SAI_P --format 'value(name)' 2>/dev/null || true)
if [[ $SAI_URL == https://* && -n $SAI_REF ]]; then
  gcloud secrets add-iam-policy-binding $SAI_SECRET --project $SAI_P --member serviceAccount:$SA \
    --role roles/secretmanager.secretAccessor >/dev/null
  SECRETS+=("SEARCH_AI_TOKEN=${SAI_REF}:latest")
  ENVS+=("SEARCH_AI_URL=$SAI_URL")
else
  echo "relay.sh: no Search AI (endpoint or secret missing): practice plays the greedy bot" >&2
fi
# The Arena Market (server/market.py, docs/market.md): the Twitch app for sign-in (client id and
# secret) and the key that signs the sign-in's state, each from Secret Manager when it exists.
# Without the Twitch pair, sign-in answers 503 and the market shows odds only. The Twitch pair also polls the
# channel's viewers (server/analytics.py). ANALYTICS_KEY (battle-lab-analytics-key) opens GET /analytics/summary
# for /stats/traffic; without it that answers 404. TOURNAMENT_KEY (battle-lab-tournament-key) lets the operator
# set tournament games and read their passwords (server/tournament.py).
for pair in TWITCH_CLIENT_ID=market-twitch-client-id TWITCH_CLIENT_SECRET=market-twitch-client-secret MARKET_SECRET=market-secret ANALYTICS_KEY=battle-lab-analytics-key TOURNAMENT_KEY=battle-lab-tournament-key; do
  if gcloud secrets describe ${pair#*=} --project $P >/dev/null 2>&1; then
    gcloud secrets add-iam-policy-binding ${pair#*=} --project $P --member serviceAccount:$SA \
      --role roles/secretmanager.secretAccessor >/dev/null
    SECRETS+=("${pair%%=*}=${pair#*=}:latest")
  fi
done
# Tournament events to Com Tower (server/tournament_feed.py): its worker's POST /tournament/event and the shared
# bearer (battle-lab-tournament-events), when both exist. Com Tower holds what it gets until its TOURNAMENT_DRY_RUN=0.
CT_URL=$(gcloud run services describe ${COM_TOWER_SVC:-com-tower-worker} --project $P --region $R --format 'value(status.url)' 2>/dev/null || true)
if [[ -n $CT_URL ]] && gcloud secrets describe battle-lab-tournament-events --project $P >/dev/null 2>&1; then
  gcloud secrets add-iam-policy-binding battle-lab-tournament-events --project $P --member serviceAccount:$SA \
    --role roles/secretmanager.secretAccessor >/dev/null
  SECRETS+=("TOURNAMENT_EVENTS_SECRET=battle-lab-tournament-events:latest")
  ENVS+=("TOURNAMENT_EVENTS_URL=$CT_URL/tournament/event")
fi
[[ -n ${RELAY_ORIGIN:-} ]] && ENVS+=("MARKET_ORIGIN=$RELAY_ORIGIN")
# Map playtests' offline games (server/playtest.py): on Cloud Run Jobs (awbw-bot deploy/playtest-job/,
# every game of a set at once), or PLAYTEST_BACKEND=vm PLAYTEST_LANES=2 for the bot VM's worker (2 at once).
# PLAYTEST_GAME_MINUTES: a game's usual length there, for the form's expected duration.
ENVS+=("PLAYTEST_BACKEND=${PLAYTEST_BACKEND:-cloudrun}" "PLAYTEST_LANES=${PLAYTEST_LANES:-8}" "PLAYTEST_GAME_MINUTES=${PLAYTEST_GAME_MINUTES:-15}")
if (( ${#SECRETS[@]} )); then SECRETS=(--set-secrets "${(j:,:)SECRETS}"); fi
# Build with BuildKit + a registry layer cache (cloudbuild.yaml), then deploy the image.
REPO=$R-docker.pkg.dev/$P/cloud-run-source-deploy
IMAGE=$REPO/$SVC:$(date +%Y%m%d-%H%M%S)
cp ${0:A:h}/cloudbuild.yaml $CTX/
gcloud builds submit $CTX --project $P --region $R --config $CTX/cloudbuild.yaml \
  --substitutions _IMAGE=$IMAGE,_CACHE=$REPO/$SVC-cache --quiet
gcloud run deploy $SVC --project $P --region $R --image $IMAGE --service-account $SA \
  --allow-unauthenticated --min-instances 1 --max-instances 1 --no-cpu-throttling \
  --cpu 1 --memory 512Mi --concurrency 250 --timeout 3600 \
  --set-env-vars "${(j:,:)ENVS}" "${SECRETS[@]}" --quiet
rm -rf $CTX
# Old revisions keep their minimum instance after traffic moves on, and with CPU always on they
# keep following AWBW games: one relay polling AWBW two or three times over. Delete every
# revision but the one serving traffic.
LIVE=$(gcloud run services describe $SVC --project $P --region $R --format 'value(status.traffic[0].revisionName)')
for rev in $(gcloud run revisions list --service $SVC --project $P --region $R --format 'value(metadata.name)'); do
  [[ $rev == $LIVE ]] || gcloud run revisions delete $rev --project $P --region $R --quiet
done
gcloud run services describe $SVC --project $P --region $R --format 'value(status.url)'
