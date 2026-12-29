#!/usr/bin/env bash
# Nightly ledger proof: after every tick recorded so far, did the books equal the broker?
#
# NOT installed by install_timers.sh. See docs/operations/runbooks/ledger-replay.md for the
# timer unit and for when to turn it on. Runs on the Box A host after the end-of-day chain
# (which finishes by ~18:30 ET) and before the 23:30 backup. It makes one kind of broker
# call (GET account activities, read-only), reads the platform database read-only, and
# writes only files under ./data/ledger_replay.
#
#   LEDGER_REPLAY_FROM            required: first session to replay (YYYY-MM-DD); use the
#                                 session after the last full ledger resync you trust
#   LEDGER_REPLAY_OPERATOR_ORDERS optional: file under ./data listing broker order ids placed
#                                 by hand at the broker, one per line
#   REPO_DIR                      repository checkout  (default: two levels above this file)
#   APP_SERVICE                   compose service name (default: app)
#
# Exit code: 0 no unexplained difference, 2 unexplained differences, 3 inputs unusable
# (broker call failed, no ticks). A non-zero exit marks the systemd unit failed.
set -uo pipefail

REPO_DIR="${REPO_DIR:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)}"
APP_SERVICE="${APP_SERVICE:-app}"
log() { echo "[ledger-replay] $(date -u +%Y-%m-%dT%H:%M:%SZ) $*"; }

if [[ -z "${LEDGER_REPLAY_FROM:-}" ]]; then
  log "LEDGER_REPLAY_FROM is not set" >&2
  exit 3
fi

cd "$REPO_DIR" || exit 3
today="$(TZ=America/New_York date +%F)"
# The broker's book is fixed on the last broker balance recorded before the first replayed
# session; the activity must reach back past it (a weekend, a holiday).
activity_from="$(date -d "$LEDGER_REPLAY_FROM - 7 days" +%F)"
out_dir="data/ledger_replay"            # ./data is mounted at /app/data in the app container
mkdir -p "$out_dir"
activity="$out_dir/activity_${today}.jsonl"

log "exporting broker activity $activity_from .. $today"
if ! docker compose exec -T "$APP_SERVICE" atp ledger export-activity \
  --out "/app/$activity" --after "$activity_from" --until "$today"; then
  log "activity export failed; no replay run" >&2
  exit 3
fi

args=(
  --activity-file "/app/$activity"
  --from "$LEDGER_REPLAY_FROM"
  --cutoff "$today"
  --table-out "/app/$out_dir/table_${today}.csv"
  --json-out "/app/$out_dir/report_${today}.json"
)
if [[ -n "${LEDGER_REPLAY_OPERATOR_ORDERS:-}" ]]; then
  args+=(--operator-orders "@/app/${LEDGER_REPLAY_OPERATOR_ORDERS#/app/}")
fi

log "replaying $LEDGER_REPLAY_FROM .. $today"
docker compose exec -T "$APP_SERVICE" atp ledger replay "${args[@]}" | tee "$out_dir/replay_${today}.txt"
code="${PIPESTATUS[0]}"
cp "$out_dir/replay_${today}.txt" "$out_dir/latest.txt"

case "$code" in
  0) log "PASS: no unexplained difference through $today" ;;
  2) log "FAIL: unexplained differences; see $out_dir/replay_${today}.txt" >&2 ;;
  *) log "could not run (exit $code); see $out_dir/replay_${today}.txt" >&2 ;;
esac
exit "$code"
