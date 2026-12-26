#!/bin/bash
# E7-SD1: isolated Exp 7 bench run of the updated Sundial spec. KiCad hardware only.
# Does not touch live hermes, live eddie-ee, or ~/.hermes/Sundial.
set -u
# Never run as a stub, even if the caller left stub variables set.
unset HO95_STUB HO95_STUB_ROOT HO95_STUB_MEM HO95_STUB_NANO HO95_HERMES_BIN HO95_OPTIMIZE HO95_BENCH_CONTAINER
# 120-minute cap, split in the same 2700:4500 ratio the Exp 7 driver uses.
export HO95_FIRST_LIMIT=4320
export HO95_TOTAL_LIMIT=7200
BASE="$HOME/ho95-scratch/optimize"
DRIVER="$BASE/experiments/sundial/driver-e7-sundial.sh"
LOG="$BASE/runs/exp7-sundial.log"
C="hermes-ho95-bench"
if pgrep -f 'baseline-series\.sh' >/dev/null || pgrep -f 'exp[0-9]-series\.sh' >/dev/null \
   || pgrep -f 'driver-exp[0-9]\.sh' >/dev/null || pgrep -f 'driver-e7-sundial\.sh' >/dev/null; then
  echo "refusing: another bench series or driver is still running" >&2
  exit 2
fi
stop_bench() {
  docker stop "$C" >/dev/null 2>&1 || true
  echo "$(date '+%F %T %Z') bench $C stopped" >> "$LOG"
}
trap stop_bench EXIT
mkdir -p "$(dirname "$LOG")"
echo "$(date '+%F %T %Z') E7-SD1 start wrapper_pid=$$ first_limit=$HO95_FIRST_LIMIT total_limit=$HO95_TOTAL_LIMIT stub=${HO95_STUB:-unset}" >> "$LOG"
docker start "$C" >> "$LOG" 2>&1 || { echo "$(date '+%F %T %Z') failed to start $C" >> "$LOG"; exit 5; }
sleep 2
echo "$(date '+%F %T %Z') bench $C $(docker inspect -f '{{.State.Status}}' "$C")" >> "$LOG"
echo "$(date '+%F %T %Z') begin E7-SD1" >> "$LOG"
"$DRIVER" SD "E7-SD1" Sundial >> "$LOG" 2>&1
rc=$?
echo "$(date '+%F %T %Z') end E7-SD1 rc=$rc" >> "$LOG"
exit "$rc"
