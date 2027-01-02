#!/bin/zsh
# Deploy Battle Lab's relay to Cloud Run (PROJECT, default comtower; REGION, default us-central1) as `battle-lab`, public.
# The page itself is on Vercel (deploy/web.sh); the relay serves it too, as a backup address.
# Exactly one instance, CPU always on: it is the one poller AWBW sees, and its background tasks
# (Battleground's feed, the AWBW walker) must run between requests. The season log lives in
# gs://$BUCKET/battle-lab/.
#   deploy/relay.sh          (BUILD_ONLY=1: build the image locally and stop)
# It refuses while a playtest somebody asked for is playing or waiting, or when it can't tell (tools/playtests_running.py):
# the games the relay plays itself would start again from day 1. INTERRUPT_PLAYTESTS=1 deploys all the same, for an urgent
# fix or rollback. It also refuses when a setting would go missing: deploy/hosted-bots.env (not committed: copy it from the
# checkout that deployed last) or anything the live relay has and this deploy wouldn't set. DROP_SETTINGS=1 deploys without.
# (IMAGE=... deploys an image that is already built, e.g. the last good one, and builds nothing.)
# awbw-replay (Rust) is built only when the libaw files it's made from change: its image is tagged
# battle-lab-replay:<hash of them>, and a deploy whose hash is already built only builds the Python
# image, on Cloud Build's default machine (no wait for a bigger one). The gcloud lookups and IAM
# bindings run side by side, the bindings during the build.
set -euo pipefail
export CLOUDSDK_ACTIVE_CONFIG_NAME=${GCLOUD_CONFIG:-com-tower}
P=${PROJECT:-comtower} R=${REGION:-us-central1} SVC=battle-lab BUCKET=${BUCKET:-comtower-battle-lab}
HERE=${0:A:h:h} LIBAW=${LIBAW:-$HOME/repos/libaw}
SA=battle-lab@$P.iam.gserviceaccount.com
REPO=$R-docker.pkg.dev/$P/cloud-run-source-deploy
CTX=$(mktemp -d)
JOBS=()
bg() { "$@" >/dev/null & JOBS+=($!) }                # a gcloud call that must succeed, run alongside
quiet_or_exit() {   # before anything is built, and again just before the new relay starts
  local said; said=$(python3 -I $HERE/tools/playtests_running.py gs://$BUCKET/battle-lab) && { echo "relay.sh: $said" >&2; return }
  if [[ ${INTERRUPT_PLAYTESTS:-} == 1 ]]; then echo "relay.sh: $said. Deploying all the same (INTERRUPT_PLAYTESTS=1)" >&2; return; fi
  echo "relay.sh: not deployed: ${said:-the check for running playtests failed}" >&2; rm -rf $CTX; exit 3
}
settings_or_exit() {   # $@: what is missing, by name only: an address or a token is never printed
  (( $# )) || return 0
  if [[ ${DROP_SETTINGS:-} == 1 ]]; then echo "relay.sh: deploying without: $* (DROP_SETTINGS=1)" >&2; return; fi
  echo "relay.sh: not deployed: missing: $*. DROP_SETTINGS=1 deploys without" >&2; rm -rf $CTX; exit 4
}
waitall() { local p; for p in $JOBS; do wait $p; done; JOBS=() }

# awbw-replay's inputs: the crates it reaches by path dependency, the data and metrics/ lists they
# compile in, the workspace manifest and lockfile, and the Dockerfile that builds it.
CRATES=(replay) i=1
while (( i <= ${#CRATES} )); do
  for d in $(sed -n 's/.*path *= *"\.\.\/\([^"]*\)".*/\1/p' $LIBAW/crates/$CRATES[i]/Cargo.toml); do
    (( ${CRATES[(Ie)$d]} )) || CRATES+=($d)
  done
  (( i++ ))
done
METRICS=($(cd $LIBAW && grep -rhoE 'metrics/[A-Za-z0-9._-]+' ${CRATES/#/crates/} --include '*.rs' | sort -u || true))
REPLAY_HASH=$( { (cd $LIBAW && find Cargo.toml Cargo.lock ${CRATES/#/crates/} data $METRICS -name target -prune -o -type f -print |
  LC_ALL=C sort | xargs shasum -a 256); shasum -a 256 < ${0:A:h}/replay.Dockerfile; } | shasum -a 256 | cut -c1-16)
REPLAY=$REPO/$SVC-replay:$REPLAY_HASH
REFEREE=$REPO/$SVC-proof-referee:$(shasum -a 256 < ${0:A:h}/proof-referee.Dockerfile | cut -c1-16)

if [[ -z ${BUILD_ONLY:-} ]]; then
  quiet_or_exit
  # One-time setup (the account and the bucket) and every lookup, side by side while the context is made.
  { gcloud iam service-accounts describe $SA --project $P >/dev/null 2>&1 ||
      gcloud iam service-accounts create battle-lab --project $P --display-name "battle-lab relay" >/dev/null } &
  JOBS+=($!)
  { gcloud storage buckets describe gs://$BUCKET --project $P >/dev/null 2>&1 ||
      gcloud storage buckets create gs://$BUCKET --project $P --location $R --uniform-bucket-level-access >/dev/null } &
  JOBS+=($!)
  { gcloud secrets list --project $P --format 'value(name.basename())' > $CTX/secrets.txt 2>/dev/null || : } &
  { gcloud run services list --project $P --region $R --format 'value(metadata.name,status.url)' > $CTX/services.txt 2>/dev/null || : } &
  SAI_P=${SEARCH_AI_PROJECT:-awbw-eval-1162} SAI_SECRET=search-ai-act-token
  { gcloud secrets describe $SAI_SECRET --project $SAI_P --format 'value(name)' > $CTX/sai.txt 2>/dev/null || : } &
  { gcloud run services describe $SVC --project $P --region $R --format json > $CTX/live.json 2>/dev/null || : } &
  { gcloud artifacts docker images describe $REPLAY --project $P >/dev/null 2>&1 && touch $CTX/have-replay || : } &
  { gcloud artifacts docker images describe $REFEREE --project $P >/dev/null 2>&1 && touch $CTX/have-referee || : } &
fi

$HERE/tools/vendor_libaw.sh
# The campaign's maps, the only ones Search AI's route accepts (server/campaign-maps.json, from
# libaw's web/pkg; not committed). Without them the route refuses every map.
node $HERE/tools/campaign_maps.mjs $LIBAW $HERE/server/campaign-maps.json || exit 1
# AWBW's CO tier lists, for "Bot's choice" on the playtest page (server/co_pick.py): AWBW's data, copied at deploy from this computer
# (CO_TIERS), never committed. Without them the choice would silently disappear, so there is no deploy.
CO_TIERS=${CO_TIERS:-$HOME/repos/awbw/awbw-bot/kahunatron/co_tiers.json}
python3 -I $HERE/server/co_pick.py $CO_TIERS $HERE/server/co-tiers.json || { echo "relay.sh: no usable CO tier lists at $CO_TIERS (set CO_TIERS)" >&2; exit 1 }
WATER=$HERE/web/awbw-water.json   # AWBW sprite-sheet coordinates: made locally, never committed
grep -q '"version": *3[,}]' $WATER 2>/dev/null || python3 -I $HERE/tools/awbw_water.py   # remade when missing or made by an older awbw_water.py (VERSION)
mkdir -p $CTX/app
rsync -a --exclude __pycache__ $HERE/server $HERE/web $HERE/vendor $HERE/requirements.txt $CTX/app/
cp ${0:A:h}/Dockerfile ${0:A:h}/replay.Dockerfile ${0:A:h}/cloudbuild.yaml $CTX/
libaw_context() {   # the libaw half of the context, for building awbw-replay
  mkdir -p $CTX/libaw
  cp $LIBAW/Cargo.toml $LIBAW/Cargo.lock $CTX/libaw/
  rsync -a --exclude target $LIBAW/crates $LIBAW/data $CTX/libaw/
  # libaw compiles some lists in from metrics/ (e.g. map-edited-games.txt): copy it too (empty if absent).
  mkdir -p $CTX/libaw/metrics; [[ -d $LIBAW/metrics ]] && rsync -a $LIBAW/metrics/ $CTX/libaw/metrics/
}
if [[ -n ${BUILD_ONLY:-} ]]; then
  libaw_context
  docker build -t $SVC-replay -f $CTX/replay.Dockerfile $CTX
  docker build -t $SVC-proof-referee - < ${0:A:h}/proof-referee.Dockerfile
  docker build -t $SVC --build-arg REPLAY=$SVC-replay --build-arg REFEREE=$SVC-proof-referee $CTX; rm -rf $CTX; exit
fi
waitall   # the setup jobs
wait      # and the lookups
has_secret() { grep -qx -- "$1" $CTX/secrets.txt }
service_url() { awk -v s="$1" '$1 == s { print $2 }' $CTX/services.txt }

# --condition=None: the bucket's policy has a conditional binding (another account's), and without it gcloud refuses.
bg gcloud storage buckets add-iam-policy-binding gs://$BUCKET --member serviceAccount:$SA --role roles/storage.objectAdmin --condition=None
# The exhibition's push token (POST /exhibition/ingest), if its secret exists. The runner's copy
# lives on its own host, root-only; it is never in a repo.
TOKEN_SECRET=battle-lab-exhibition-token SECRETS=()
if has_secret $TOKEN_SECRET; then
  bg gcloud secrets add-iam-policy-binding $TOKEN_SECRET --project $P --member serviceAccount:$SA \
    --role roles/secretmanager.secretAccessor
  SECRETS=("EXHIBITION_TOKEN=${TOKEN_SECRET}:latest")
fi
# Chat plays against a bot of the bot API (server/chat_plays.py): off until this secret exists. Its token opens that playtest's routes only.
CHAT_SECRET=battle-lab-chat-plays-token
if has_secret $CHAT_SECRET; then
  bg gcloud secrets add-iam-policy-binding $CHAT_SECRET --project $P --member serviceAccount:$SA \
    --role roles/secretmanager.secretAccessor
  SECRETS+=("CHAT_PLAYS_TOKEN=${CHAT_SECRET}:latest")
fi
# Live commentary on the stream game: the turn-card service (its URL, and its bearer token from
# Secret Manager), when both exist. Boards then go out 15 s late, so each line is ready in time.
CARDS_SVC=arena-turn-cards CARD_SECRET=arena-card-token
ENVS=(STORE=gs://$BUCKET/battle-lab SEASON=season-1 SEASON_START=14508)
CARDS_URL=$(service_url $CARDS_SVC)
if [[ -n $CARDS_URL ]] && has_secret $CARD_SECRET; then
  bg gcloud secrets add-iam-policy-binding $CARD_SECRET --project $P --member serviceAccount:$SA \
    --role roles/secretmanager.secretAccessor
  SECRETS+=("TURN_CARD_TOKEN=${CARD_SECRET}:latest")
  ENVS+=("TURN_CARDS=$CARDS_URL/turn-card")
fi
# Recap Shorts (server/recaps.py): the recap service's POST /short, its token, and Cloud Run's
# invoker role for this relay's account (the call carries the relay's Google identity token).
REEL_SVC=flakintelligence-reel REEL_SECRET=reel-token
REEL_URL=$(service_url $REEL_SVC)
if [[ -n $REEL_URL ]] && has_secret $REEL_SECRET; then
  bg gcloud secrets add-iam-policy-binding $REEL_SECRET --project $P --member serviceAccount:$SA \
    --role roles/secretmanager.secretAccessor
  bg gcloud run services add-iam-policy-binding $REEL_SVC --project $P --region $R --member serviceAccount:$SA \
    --role roles/run.invoker
  SECRETS+=("REEL_TOKEN=${REEL_SECRET}:latest")
  ENVS+=("SHORTS_URL=$REEL_URL/short" "SHORT_NARRATOR=${SHORT_NARRATOR:-booth}")
fi
# Search AI for the practice page (server/hosted_bot.py, POST /practice/bot/search-ai): its act-v1
# endpoint from deploy/hosted-bots.env (not committed) or SEARCH_AI_URL, and its bearer token from
# Secret Manager in the bot's project, read by this relay only (never in the page, git or a log).
SAI_URL=${SEARCH_AI_URL:-$( [[ -f $HERE/deploy/hosted-bots.env ]] && sed -n 's/^search-ai=//p' $HERE/deploy/hosted-bots.env || true)}
SAI_REF=$(cat $CTX/sai.txt)
if [[ $SAI_URL == https://* && -n $SAI_REF ]]; then
  bg gcloud secrets add-iam-policy-binding $SAI_SECRET --project $SAI_P --member serviceAccount:$SA \
    --role roles/secretmanager.secretAccessor
  SECRETS+=("SEARCH_AI_TOKEN=${SAI_REF}:latest")
  ENVS+=("SEARCH_AI_URL=$SAI_URL")
else
  settings_or_exit "Search AI ($([[ -n $SAI_URL ]] && echo its token || echo its address: deploy/hosted-bots.env))"
fi
# The Arena Market (server/market.py, docs/market.md): the Twitch app for sign-in (client id and
# secret) and the key that signs the sign-in's state, each from Secret Manager when it exists.
# Without the Twitch pair, sign-in answers 503 and the market shows odds only. The Twitch pair also polls the
# channel's viewers (server/analytics.py). ANALYTICS_KEY (battle-lab-analytics-key) opens GET /analytics/summary
# for /stats/traffic; without it that answers 404. TOURNAMENT_KEY (battle-lab-tournament-key) lets the operator
# set tournament games and read their passwords (server/tournament.py). OPERATOR_TWITCH_IDS (battle-lab-operator-twitch-ids):
# who may open the page of submitted bots (server/submitted_bots.py), as Twitch user ids; without it nobody can.
for pair in TWITCH_CLIENT_ID=market-twitch-client-id TWITCH_CLIENT_SECRET=market-twitch-client-secret MARKET_SECRET=market-secret ANALYTICS_KEY=battle-lab-analytics-key TOURNAMENT_KEY=battle-lab-tournament-key OPERATOR_TWITCH_IDS=battle-lab-operator-twitch-ids LEAGUE_TOKEN=battle-lab-league-token; do
  if has_secret ${pair#*=}; then
    bg gcloud secrets add-iam-policy-binding ${pair#*=} --project $P --member serviceAccount:$SA \
      --role roles/secretmanager.secretAccessor
    SECRETS+=("${pair%%=*}=${pair#*=}:latest")
  fi
done
[[ -n ${RELAY_ORIGIN:-} ]] && ENVS+=("MARKET_ORIGIN=$RELAY_ORIGIN")
# Open-source bots that run here (server/modules.py): the sandbox service (libaw-arena runner/deploy.sh), which only this
# account may call, and the most it may cost in a month. On when the service exists; MODULES=0 turns it off.
RUNNER_URL=$(service_url bot-runner)
[[ ${MODULES:-1} == 1 && -n $RUNNER_URL ]] && ENVS+=("BOT_RUNNER_URL=$RUNNER_URL" "BOT_RUNNER_MONTHLY_USD=${BOT_RUNNER_MONTHLY_USD:-10}")
# The service that checks proving bots' receipts (libaw-zkbench realturn/receipt/deploy.sh; server/proofs.py). Without it that kind of signup is off.
PROOF_CHECK_URL=$(service_url proof-check); [[ ${PROOFS:-1} == 1 && -n $PROOF_CHECK_URL ]] && ENVS+=("PROOF_CHECK_URL=$PROOF_CHECK_URL")
# Map playtests' offline games (server/playtest.py): on Cloud Run Jobs (awbw-bot deploy/playtest-job/,
# every game of a set at once), or PLAYTEST_BACKEND=vm PLAYTEST_LANES=2 for the bot VM's worker (2 at once).
# PLAYTEST_GAME_MINUTES: how long a set takes there once started, for the form (Cloud Run: the longest game,
# 21 min in the 4-game test 778b73ce88; the VM: 15 a game, two at a time).
# Outside bots in playtests (server/playtest_bots.py): their tokens are read at run time from Secret Manager
# in this project (playtest-bot-NAME, docs/playtest-bots.md); PLAYTEST_MONTHLY_USD caps big runs' compute.
ENVS+=("PLAYTEST_BOT_SECRET_PROJECT=$P" "PLAYTEST_MONTHLY_USD=${PLAYTEST_MONTHLY_USD:-30}")
# Games with outside bots (0 here turns that off) and open bots (PLAYTEST_CLOUD_BOTS=search+greedy+...) go there too, PLAYTEST_CLOUD_MAX in all, within
# PLAYTEST_CLOUD_EXTRA_USD a month; past it, the bot VM's worker plays them.
ENVS+=("PLAYTEST_CLOUD_OUTSIDE=${PLAYTEST_CLOUD_OUTSIDE:-1}" "PLAYTEST_CLOUD_BOTS=${PLAYTEST_CLOUD_BOTS:-search+greedy+jakeman+commanderwars-normal+commanderwars-counterpoint}" "PLAYTEST_CLOUD_MAX=${PLAYTEST_CLOUD_MAX:-24}" "PLAYTEST_CLOUD_EXTRA_USD=${PLAYTEST_CLOUD_EXTRA_USD:-15}")
# The unverified ladder (server/ladder.py): LADDER=1 opens it, LADDER=trial runs it for the operator only; LADDER_USD is its part of PLAYTEST_CLOUD_EXTRA_USD.
# Not given: the live relay's values stay, so that an ordinary deploy never opens or closes the ladder.
live_env() { python3 -I - $CTX/live.json $1 $2 <<'PY'
import json, sys
try:
    env = json.load(open(sys.argv[1]))["spec"]["template"]["spec"]["containers"][0].get("env") or []
except (OSError, ValueError, KeyError, IndexError):
    env = []        # the check below refuses the deploy
print(next((e["value"] for e in env if e["name"] == sys.argv[2] and e.get("value")), sys.argv[3]))
PY
}
# Open bots' games in the visitor's browser (docs/local-playtest.md): PLAYTEST_LOCAL=1 offers them, 0 doesn't. Not given: the live value.
ENVS+=("PLAYTEST_LOCAL=${PLAYTEST_LOCAL:-$(live_env PLAYTEST_LOCAL 0)}")
echo "relay.sh: ${ENVS[-1]}" >&2
# Bots that Cloud Run plays in the matchmaker's games only (PLAYTEST_CLOUD_RATED=learned; none: none). The image has to have them first. Not given: the live value.
ENVS+=("PLAYTEST_CLOUD_RATED=${PLAYTEST_CLOUD_RATED:-$(live_env PLAYTEST_CLOUD_RATED none)}")
echo "relay.sh: ${ENVS[-1]}" >&2
ENVS+=("LADDER=${LADDER:-$(live_env LADDER 0)}" "LADDER_USD=${LADDER_USD:-$(live_env LADDER_USD 5)}")
echo "relay.sh: ${ENVS[-2]}" >&2
# Practice games against our bots (server/practice.py): PRACTICE=1 opens them, PRACTICE=trial is for the operator only; they share LADDER_USD.
ENVS+=("PRACTICE=${PRACTICE:-$(live_env PRACTICE 0)}")
echo "relay.sh: ${ENVS[-1]}" >&2
# Ratings from practice games: PROVISIONAL=1 opens them, PROVISIONAL=trial is for signup's testers and the operator.
ENVS+=("PROVISIONAL=${PROVISIONAL:-$(live_env PROVISIONAL 0)}")
# Rated games for open-source modules that run here (server/modules.py, docs/hosted-bots-operator.md): RATED_MODULES=1 opens them, with PROVISIONAL.
ENVS+=("RATED_MODULES=${RATED_MODULES:-$(live_env RATED_MODULES 0)}")
echo "relay.sh: ${ENVS[-1]}" >&2
# The League's feed names the one rated game that the Arena shows (server/league_live.py): ARENA_RATED=1; 0: each page picks for itself.
ENVS+=("ARENA_RATED=${ARENA_RATED:-$(live_env ARENA_RATED 0)}")
echo "relay.sh: ${ENVS[-1]}" >&2
# The League's scale: Greedy's rating there, or 0 for the usual one. Every rating in the store moves with it when the relay starts (server/ladder.py, rescale()).
ENVS+=("GREEDY_RATING=${GREEDY_RATING:-$(live_env GREEDY_RATING 0)}")
echo "relay.sh: ${ENVS[-1]}" >&2
# The league (server/league.py): LEAGUE=1 opens it, LEAGUE=ready plays its games before that, LEAGUE=games shows those of the listed bots too, LEAGUE=trial is for the operator only. Its runner's token is the secret battle-lab-league-token.
ENVS+=("LEAGUE=${LEAGUE:-$(live_env LEAGUE 0)}")
echo "relay.sh: ${ENVS[-1]}" >&2
# Ranked signup (server/signup.py): RANKED_SIGNUP=1 lets everyone enter a sealed bot, RANKED_SIGNUP=trial its testers and the operators only. It does nothing without LEAGUE.
ENVS+=("RANKED_SIGNUP=${RANKED_SIGNUP:-$(live_env RANKED_SIGNUP 0)}")
echo "relay.sh: ${ENVS[-1]}" >&2
[[ ${ENVS[-2]} == LEAGUE=0 ]] || has_secret battle-lab-league-token || { echo "relay.sh: ${ENVS[-2]} needs the secret battle-lab-league-token (its runner's), which doesn't exist" >&2; exit 1; }
# Signup for bots that prove their turns (server/proof_signup.py): PROOF_SIGNUP=1 or trial. Without PROOF_CHECK_URL (above) it stays off.
ENVS+=("PROOF_SIGNUP=${PROOF_SIGNUP:-$(live_env PROOF_SIGNUP 0)}")
echo "relay.sh: ${ENVS[-1]}" >&2
# Their games (server/proof_games.py): PROOF_GAMES=1 or trial, the same.
ENVS+=("PROOF_GAMES=${PROOF_GAMES:-$(live_env PROOF_GAMES 0)}")
echo "relay.sh: ${ENVS[-1]}" >&2
ENVS+=("PLAYTEST_BACKEND=${PLAYTEST_BACKEND:-cloudrun}" "PLAYTEST_LANES=${PLAYTEST_LANES:-8}" "PLAYTEST_GAME_MINUTES=${PLAYTEST_GAME_MINUTES:-20}")
# Every setting the live relay has must be set again. No answer about the live relay is a refusal too, unless there is none yet.
GONE=($(python3 -I - $CTX/live.json "${(@)ENVS%%=*}" "${(@)SECRETS%%=*}" <<'PY'
import json, sys
try:
    env = json.load(open(sys.argv[1]))["spec"]["template"]["spec"]["containers"][0].get("env") or []
    print(*sorted({e["name"] for e in env} - set(sys.argv[2:])))
except (OSError, ValueError, KeyError, IndexError):
    print("(the live relay's settings couldn't be read)")
PY
))
[[ -s $CTX/services.txt && -z $(service_url $SVC) ]] || settings_or_exit $GONE
if (( ${#SECRETS[@]} )); then SECRETS=(--set-secrets "${(j:,:)SECRETS}"); fi
# Build with BuildKit + registry layer caches (cloudbuild.yaml), then deploy the image. awbw-replay
# only when its image isn't there yet, on an 8-CPU machine (Rust); otherwise the default machine,
# which starts at once (an 8-CPU one takes ~50 s to come up).
BUILT=${IMAGE:-} IMAGE=${IMAGE:-$REPO/$SVC:$(date +%Y%m%d-%H%M%S)}
MACHINE=()
if [[ -z $BUILT ]]; then
if [[ ! -e $CTX/have-replay ]]; then
  echo "relay.sh: building awbw-replay $REPLAY_HASH (libaw changed)" >&2
  libaw_context; MACHINE=(--machine-type e2-highcpu-8)
fi
if [[ ! -e $CTX/have-referee ]]; then
  echo "relay.sh: building the proof games' referee" >&2
  cp ${0:A:h}/proof-referee.Dockerfile $CTX/; MACHINE=(--machine-type e2-highcpu-8)
fi
gcloud builds submit $CTX --project $P --region $R --config $CTX/cloudbuild.yaml "${MACHINE[@]}" \
  --substitutions _IMAGE=$IMAGE,_REPLAY=$REPLAY,_REFEREE=$REFEREE,_CACHE=$REPO/$SVC-cache --quiet
fi
waitall   # the IAM bindings, before the revision needs them
# 1 GiB: a 16-seat game's 400 boards, while its replay is made, took a test relay to 320 MB on their
# own, and the live one already sat at 350 MB (2026-12-24).
quiet_or_exit
gcloud run deploy $SVC --project $P --region $R --image $IMAGE --service-account $SA \
  --allow-unauthenticated --min-instances 1 --max-instances 1 --no-cpu-throttling \
  --cpu 1 --memory 1Gi --concurrency 250 --timeout 3600 \
  --set-env-vars "${(j:,:)ENVS}" "${SECRETS[@]}" --quiet
rm -rf $CTX
# Old revisions keep their minimum instance after traffic moves on, and with CPU always on they
# keep following AWBW games: one relay polling AWBW two or three times over. Delete every
# revision but the one serving traffic.
LIVE=$(gcloud run services describe $SVC --project $P --region $R --format 'value(status.traffic[0].revisionName)')
for rev in $(gcloud run revisions list --service $SVC --project $P --region $R --format 'value(metadata.name)'); do
  [[ $rev == $LIVE ]] || gcloud run revisions delete $rev --project $P --region $R --quiet --async
done
gcloud run services describe $SVC --project $P --region $R --format 'value(status.url)'
echo "relay.sh: deployed in ${SECONDS} s" >&2
