#!/bin/bash
# Battle Lab's outage alerts (docs/deploy.md "Monitoring"): the checker as a Cloud Run job run
# every 5 minutes by Cloud Scheduler, log-based metrics, and alert policies that email ALERT_EMAIL
# when something breaks and again when it recovers. Rerunnable: each step skips what exists.
#   ALERT_EMAIL=you@example.com deploy/monitor/deploy.sh
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
P=${PROJECT:-comtower}; R=${REGION:-us-central1}; SA=battle-lab@$P.iam.gserviceaccount.com
G() { gcloud "$@" --project="$P" ${GCLOUD_CONFIG:+--configuration=$GCLOUD_CONFIG}; }
gcloud_quiet() { G "$@" >/dev/null 2>&1; }

G services enable cloudscheduler.googleapis.com
G run jobs deploy battle-lab-monitor --source "$HERE" --region "$R" --service-account "$SA" \
  --set-secrets TWITCH_CLIENT_ID=market-twitch-client-id:latest,TWITCH_CLIENT_SECRET=market-twitch-client-secret:latest \
  --max-retries 0 --task-timeout 360s --quiet
G run jobs add-iam-policy-binding battle-lab-monitor --region "$R" --member "serviceAccount:$SA" --role roles/run.invoker --quiet >/dev/null
URI="https://run.googleapis.com/v2/projects/$P/locations/$R/jobs/battle-lab-monitor:run"
gcloud_quiet scheduler jobs describe battle-lab-monitor --location "$R" ||
  G scheduler jobs create http battle-lab-monitor --location "$R" --schedule "*/5 * * * *" \
    --uri "$URI" --http-method POST --oauth-service-account-email "$SA" --quiet

JOB='resource.type="cloud_run_job" AND resource.labels.job_name="battle-lab-monitor"'
# The failing checks, by check: a label extractor, so the metric is made from a config file.
FAILCFG=$(mktemp); trap 'rm -f "$FAILCFG"' EXIT
python3 - "$JOB" > "$FAILCFG" <<'PY'
import json, sys
print(json.dumps({"name": "battle_lab_monitor_fail", "description": "Battle Lab monitor: failing checks, by check",
                  "filter": sys.argv[1] + ' AND textPayload:"monitor: FAIL"',
                  "labelExtractors": {"check": 'REGEXP_EXTRACT(textPayload, "monitor: FAIL ([a-z]+):")'},
                  "metricDescriptor": {"metricKind": "DELTA", "valueType": "INT64",
                                       "labels": [{"key": "check", "valueType": "STRING"}]}}))
PY
gcloud_quiet logging metrics describe battle_lab_monitor_fail ||
  G logging metrics create battle_lab_monitor_fail --config-from-file "$FAILCFG"
gcloud_quiet logging metrics describe battle_lab_monitor_runs ||
  G logging metrics create battle_lab_monitor_runs --description "Battle Lab monitor: runs" \
    --log-filter "$JOB AND textPayload:\"monitor: \" AND textPayload:\" relay\""
gcloud_quiet logging metrics describe reel_narration_fail ||
  G logging metrics create reel_narration_fail --description "Recap reel: narration or caption failures" \
    --log-filter 'resource.type="cloud_run_revision" AND resource.labels.service_name="flakintelligence-reel" AND (textPayload:"narration script failed" OR textPayload:"not spoken" OR textPayload:"captions failed")'

: "${ALERT_EMAIL:?set ALERT_EMAIL to the address alerts go to}"
CH=$(G beta monitoring channels list --filter "type=\"email\" AND labels.email_address=\"$ALERT_EMAIL\"" --format 'value(name)' | head -1)
[[ -n $CH ]] || CH=$(G beta monitoring channels create --type email --display-name "Battle Lab alerts" \
  --channel-labels "email_address=$ALERT_EMAIL" --format 'value(name)')
for f in fail arena absent reel; do
  name=$(python3 -c 'import json,sys;print(json.load(open(sys.argv[1]))["displayName"])' "$HERE/$f-policy.json")
  G alpha monitoring policies list --filter "displayName=\"$name\"" --format 'value(name)' | grep -q . && continue
  G alpha monitoring policies create --policy-from-file "$HERE/$f-policy.json" --notification-channels "$CH" >/dev/null
  echo "policy: $name"
done
echo "monitoring set up; alerts go to the channel $CH"
