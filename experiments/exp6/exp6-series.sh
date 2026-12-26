#!/bin/bash
# Experiment 6 series: TenMark validation, then the unseen PocketBias holdout.
# Steps 1 and 2 are active. Stops hermes-ho95-bench when the series exits.
set -u
BASE="$HOME/ho95-scratch/optimize"
DRIVER="$BASE/experiments/exp6/driver-exp6.sh"
LOG="$BASE/runs/exp6-series.log"
C="hermes-ho95-bench"
if pgrep -f 'baseline-series\.sh' >/dev/null || pgrep -f 'exp2-series\.sh' >/dev/null \
   || pgrep -f 'exp4-series\.sh' >/dev/null || pgrep -f 'exp5-series\.sh' >/dev/null \
   || pgrep -f 'driver-exp5\.sh' >/dev/null || pgrep -f 'driver-exp6\.sh' >/dev/null; then
  echo "refusing: another bench series or driver is still running" >&2
  exit 2
fi
stop_bench() {
  docker stop "$C" >/dev/null 2>&1 || true
  echo "$(date '+%F %T %Z') bench $C stopped" >> "$LOG"
}
trap stop_bench EXIT
mkdir -p "$(dirname "$LOG")"
echo "$(date '+%F %T %Z') exp6 series start" >> "$LOG"
docker start "$C" >> "$LOG" 2>&1 || { echo "$(date '+%F %T %Z') failed to start $C" >> "$LOG"; exit 5; }
sleep 2
echo "$(date '+%F %T %Z') bench $C $(docker inspect -f '{{.State.Status}}' "$C")" >> "$LOG"

echo "$(date '+%F %T %Z') begin E6-V1" >> "$LOG"
"$DRIVER" S3 "E6-V1" TenMark >> "$LOG" 2>&1
rc=$?
echo "$(date '+%F %T %Z') end E6-V1 rc=$rc" >> "$LOG"
if [ "$rc" -ne 0 ]; then
  echo "$(date '+%F %T %Z') exp6 series STOPPED after E6-V1 rc=$rc" >> "$LOG"
  exit "$rc"
fi

# The RAM guard stops the bench. Start it again before the holdout if needed.
if [ "$(docker inspect -f '{{.State.Running}}' "$C" 2>/dev/null)" != "true" ]; then
  docker start "$C" >> "$LOG" 2>&1 || true
  sleep 2
fi

echo "$(date '+%F %T %Z') begin E6-PB1" >> "$LOG"
"$DRIVER" PB "E6-PB1" PocketBias >> "$LOG" 2>&1
rc=$?
echo "$(date '+%F %T %Z') end E6-PB1 rc=$rc" >> "$LOG"
echo "$(date '+%F %T %Z') exp6 series done" >> "$LOG"
exit "$rc"
