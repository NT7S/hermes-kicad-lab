#!/bin/bash
# Isolated Exp 8 bench run of Sundial using native KiCad 11 kipy (`kicad11_kit`).
set -euo pipefail
REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
BASE="${HO95_OPTIMIZE:-$HOME/ho95-scratch/optimize}"
C="${HO95_BENCH_CONTAINER:-hermes-ho95-bench}"

unset HO95_STUB HO95_STUB_ROOT HO95_STUB_MEM HO95_STUB_NANO HO95_HERMES_BIN
export HO95_FIRST_LIMIT="${HO95_FIRST_LIMIT:-4320}"
export HO95_TOTAL_LIMIT="${HO95_TOTAL_LIMIT:-7200}"

cleanup() {
  docker stop "$C" >/dev/null 2>&1 || true
}
trap cleanup EXIT

docker start "$C" >/dev/null
"$REPO_ROOT/experiments/exp8/driver-exp8.sh" S3 "${1:-E8-SD1}" Sundial
