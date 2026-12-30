#!/bin/bash
# Experiment 8 series: TenMark validation (default E8-V1), then Sundial (default E8-SD1),
# using native KiCad 11 kipy (`kicad11_kit`), `kicad11` MCP server, and prioritized resume checks.
# Stops hermes-ho95-bench when the series exits. Never touches live eddie-ee.
# Usage: exp8-series.sh [TENMARK_RUN_ID] [SUNDIAL_RUN_ID]
set -u
RUN_V="${1:-E8-V1}"
RUN_SD="${2:-E8-SD1}"
REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
BASE="${HO95_OPTIMIZE:-$HOME/ho95-scratch/optimize}"
DRIVER="$REPO_ROOT/experiments/exp8/driver-exp8.sh"
LOG="$BASE/runs/exp8-series.log"
C="${HO95_BENCH_CONTAINER:-hermes-ho95-bench}"

if pgrep -f 'baseline-series\.sh' >/dev/null || pgrep -f 'exp[24567]-series\.sh' >/dev/null \
   || pgrep -f 'driver-exp[245678]\.sh' >/dev/null; then
  echo "refusing: another bench series or driver is still running" >&2
  exit 2
fi

stop_bench() {
  docker stop "$C" >/dev/null 2>&1 || true
  echo "$(date '+%F %T %Z') bench $C stopped" >> "$LOG"
}
trap stop_bench EXIT

mkdir -p "$(dirname "$LOG")"
echo "$(date '+%F %T %Z') exp8 series start" >> "$LOG"
# Ensure host-side Nano unix socket forwarder is running (lost across host reboots)
if ! pgrep -f 'socat.*nano\.sock' >/dev/null; then
  if [ -x "$BASE/bench/nano-fwd-host.sh" ]; then
    setsid "$BASE/bench/nano-fwd-host.sh" >> "$BASE/bench/logs/nano-fwd-host.log" 2>&1 < /dev/null &
    sleep 1
    echo "$(date '+%F %T %Z') started nano-fwd-host.sh" >> "$LOG"
  fi
fi
docker start "$C" >> "$LOG" 2>&1 || { echo "$(date '+%F %T %Z') failed to start $C" >> "$LOG"; exit 5; }
sleep 2
echo "$(date '+%F %T %Z') bench $C $(docker inspect -f '{{.State.Status}}' "$C")" >> "$LOG"

echo "$(date '+%F %T %Z') begin $RUN_V (TenMark S3)" >> "$LOG"
"$DRIVER" S3 "$RUN_V" TenMark >> "$LOG" 2>&1
rc1=$?
echo "$(date '+%F %T %Z') end $RUN_V rc=$rc1" >> "$LOG"

if [ "$(docker inspect -f '{{.State.Running}}' "$C" 2>/dev/null)" != "true" ]; then
  docker start "$C" >> "$LOG" 2>&1 || true
  sleep 2
fi

echo "$(date '+%F %T %Z') begin $RUN_SD (Sundial)" >> "$LOG"
"$DRIVER" S3 "$RUN_SD" Sundial >> "$LOG" 2>&1
rc2=$?
echo "$(date '+%F %T %Z') end $RUN_SD rc=$rc2" >> "$LOG"
echo "$(date '+%F %T %Z') exp8 series done ($RUN_V=$rc1, $RUN_SD=$rc2)" >> "$LOG"
exit "$rc2"
