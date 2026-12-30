#!/bin/zsh
# Build and deploy the win-chance leaderboard's nightly scoring (deploy/predict/run.py) as a Cloud Run
# job, `predict-score`, run by Cloud Scheduler once a day.
#   deploy/predict/job.sh            (RUN=1: also run it now; SCHEDULE=0: leave the schedule alone)
# The private replay bucket's paths aren't committed: REPLAYS and MAPS from the environment, else
# deploy/predict.env (gitignored, KEY=VALUE lines). ARENA_REF: the libaw-arena commit to build.
set -euo pipefail
export CLOUDSDK_ACTIVE_CONFIG_NAME=${GCLOUD_CONFIG:-com-tower}
P=${PROJECT:-comtower} R=${REGION:-us-central1} JOB=predict-score BUCKET=${BUCKET:-comtower-battle-lab}
HERE=${0:A:h:h:h}
[[ -f $HERE/deploy/predict.env ]] && source $HERE/deploy/predict.env
: ${REPLAYS:?REPLAYS=gs://... (deploy/predict.env)} ${MAPS:?MAPS=gs://... (deploy/predict.env)}
ARENA_REF=${ARENA_REF:-$(git ls-remote https://github.com/collinjackson/libaw-arena main | cut -f1)}
$HERE/tools/vendor_libaw.sh >/dev/null
CTX=$(mktemp -d)
mkdir -p $CTX/libaw/tools $CTX/libaw/data
cp $HERE/vendor/libaw/tools/awbw_zip.py $CTX/libaw/tools/
cp $HERE/vendor/libaw/data/*.json $CTX/libaw/data/
cp $HERE/server/house.py $HERE/tools/predict_exhibition.py $HERE/tools/predict_games.py ${0:A:h}/run.py ${0:A:h}/Dockerfile $CTX/
cp -R $HERE/models $CTX/models
IMAGE=$R-docker.pkg.dev/$P/battle-lab/${JOB}:${ARENA_REF:0:12}-$(git -C $HERE rev-parse --short=7 HEAD)
gcloud artifacts repositories describe battle-lab --project $P --location $R >/dev/null 2>&1 ||
  gcloud artifacts repositories create battle-lab --project $P --location $R --repository-format docker >/dev/null
cat > $CTX/cloudbuild.yaml <<YAML
steps:
  - name: gcr.io/cloud-builders/docker
    args: ["build", "--build-arg", "ARENA_REF=$ARENA_REF", "-t", "$IMAGE", "."]
images: ["$IMAGE"]
options: { machineType: E2_HIGHCPU_8 }
timeout: 2400s
YAML
gcloud builds submit $CTX --project $P --config $CTX/cloudbuild.yaml
rm -rf $CTX
# Its own account: reads the replay bucket (granted on that bucket), reads and writes the relay's store.
SA=predict-score@$P.iam.gserviceaccount.com
gcloud iam service-accounts describe $SA --project $P >/dev/null 2>&1 ||
  gcloud iam service-accounts create predict-score --project $P --display-name "predict leaderboard scoring" >/dev/null
gcloud storage buckets add-iam-policy-binding gs://$BUCKET --member serviceAccount:$SA --role roles/storage.objectAdmin --condition=None >/dev/null
gcloud storage buckets add-iam-policy-binding ${REPLAYS%%/replays*}  --member serviceAccount:$SA --role roles/storage.objectViewer >/dev/null
gcloud secrets add-iam-policy-binding battle-lab-exhibition-token --project $P --member serviceAccount:$SA --role roles/secretmanager.secretAccessor >/dev/null
RELAY=$(gcloud run services describe battle-lab --project $P --region $R --format 'value(status.url)')
gcloud run jobs deploy $JOB --project $P --region $R --image $IMAGE --service-account $SA \
  --cpu 4 --memory 8Gi --task-timeout 10800 --max-retries 0 \
  --set-env-vars "REPLAYS=$REPLAYS,MAPS=$MAPS,ARENA_TURNS=gs://$BUCKET/battle-lab/arena-turns,STATE=gs://$BUCKET/battle-lab/predict-state,RELAY=$RELAY" \
  --set-secrets EXHIBITION_TOKEN=battle-lab-exhibition-token:latest
[[ -n ${RUN:-} ]] && gcloud run jobs execute $JOB --project $P --region $R --wait
[[ ${SCHEDULE:-1} == 0 ]] && { echo "deployed $JOB ($IMAGE); its schedule is as it was"; exit }
# Nightly at 09:00 UTC (after US evening games end), by Cloud Scheduler with the job's own account. An
# existing schedule is set to the same address. (${JOB}: zsh reads $JOB:run as a modifier, and gave "predict-scoreun".)
gcloud projects add-iam-policy-binding $P --member serviceAccount:$SA --role roles/run.invoker --condition=None >/dev/null
VERB=create
gcloud scheduler jobs describe $JOB --project $P --location $R >/dev/null 2>&1 && VERB=update
gcloud scheduler jobs $VERB http $JOB --project $P --location $R --schedule "0 9 * * *" --time-zone UTC \
  --uri "https://run.googleapis.com/v2/projects/$P/locations/$R/jobs/${JOB}:run" --http-method POST \
  --oauth-service-account-email $SA >/dev/null
echo "deployed $JOB ($IMAGE)"
