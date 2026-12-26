#!/bin/bash
# Experiment 4 series. Alternating S1 controls and treatments on Hermes 1.1.1.
# Refuses to start while another bench series or driver is running.
# Resumable: driver skips a run whose status already contains done.
set -u
BASE="$HOME/ho95-scratch/optimize"
DRIVER="$BASE/experiments/exp4-schematic/driver-exp4.sh"
LOG="$BASE/runs/exp4-series.log"
if [ "${HO95_STUB:-0}" = "1" ]; then
  BASE="${HO95_STUB_ROOT:?HO95_STUB_ROOT is required in stub mode}"
  LOG="$BASE/exp4-series.log"
fi
if [ "${HO95_STUB:-0}" != "1" ]; then
  if pgrep -f 'baseline-series\.sh' >/dev/null || pgrep -f 'optimize/driver\.sh' >/dev/null \
     || pgrep -f 'exp2-series\.sh' >/dev/null || pgrep -f 'driver-exp2\.sh' >/dev/null; then
    echo "refusing: another bench series or driver is still running" >&2
    exit 2
  fi
fi
mkdir -p "$(dirname "$LOG")"
echo "$(date '+%F %T %Z') exp4 series start" >> "$LOG"
for spec in "control E4-S1-C1" "treatment E4-S1-T1" "control E4-S1-C2" "treatment E4-S1-T2" "control E4-S1-C3" "treatment E4-S1-T3"; do
  set -- $spec
  echo "$(date '+%F %T %Z') begin $2 arm=$1" >> "$LOG"
  "$DRIVER" "$1" "$2" >> "$LOG" 2>&1
  echo "$(date '+%F %T %Z') end $2 rc=$?" >> "$LOG"
done
echo "$(date '+%F %T %Z') exp4 series done" >> "$LOG"
