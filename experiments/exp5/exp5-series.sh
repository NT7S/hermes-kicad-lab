#!/bin/bash
# Experiment 5 series. Prepared, not launched.
# Three full S3 runs: revised schematic rules v5 plus the best-clean-pass loop.
set -u
BASE="$HOME/ho95-scratch/optimize"
DRIVER="$BASE/experiments/exp5/driver-exp5.sh"
LOG="$BASE/runs/exp5-series.log"
if pgrep -f 'baseline-series\.sh' >/dev/null || pgrep -f 'optimize/driver\.sh' >/dev/null \
   || pgrep -f 'exp2-series\.sh' >/dev/null || pgrep -f 'driver-exp2\.sh' >/dev/null \
   || pgrep -f 'exp4-series\.sh' >/dev/null || pgrep -f 'driver-exp4\.sh' >/dev/null \
  ; then
  echo "refusing: another bench series or driver is still running" >&2
  exit 2
fi
mkdir -p "$(dirname "$LOG")"
echo "$(date '+%F %T %Z') exp5 series start" >> "$LOG"
for n in 1 2 3; do
  echo "$(date '+%F %T %Z') begin E5-S3-$n" >> "$LOG"
  "$DRIVER" S3 "E5-S3-$n" >> "$LOG" 2>&1
  rc=$?
  echo "$(date '+%F %T %Z') end E5-S3-$n rc=$rc" >> "$LOG"
  if [ "$rc" -ne 0 ]; then
    echo "$(date '+%F %T %Z') exp5 series STOPPED after E5-S3-$n rc=$rc" >> "$LOG"
    exit "$rc"
  fi
done
echo "$(date '+%F %T %Z') exp5 series done" >> "$LOG"
exit 0
