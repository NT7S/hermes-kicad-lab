#!/bin/bash
# Experiment 2 series. Runs S3 three times as E2-S3-1, E2-S3-2, E2-S3-3.
# Refuses to start while the baseline series or the baseline driver is running.
set -u
BASE="$HOME/ho95-scratch/optimize"
if [ -n "${HO95_OPTIMIZE:-}" ]; then BASE="$HO95_OPTIMIZE"; fi
DRIVER="$BASE/experiments/exp2/driver-exp2.sh"
LOG="$BASE/runs/exp2-series.log"
if [ "${HO95_STUB:-0}" = "1" ]; then
  BASE="${HO95_STUB_ROOT:?HO95_STUB_ROOT is required in stub mode}"
  DRIVER="${HO95_EXP2_DRIVER:-$HOME/ho95-scratch/optimize/experiments/exp2/driver-exp2.sh}"
  LOG="$BASE/exp2-series.log"
fi
if pgrep -f 'baseline-series\.sh' >/dev/null || pgrep -f 'optimize/driver\.sh' >/dev/null; then
  echo "refusing: baseline series or baseline driver is still running" >&2
  exit 2
fi
mkdir -p "$(dirname "$LOG")"
echo "$(date '+%F %T %Z') exp2 series start" >> "$LOG"
for n in 1 2 3; do
  echo "$(date '+%F %T %Z') begin E2-S3-$n" >> "$LOG"
  "$DRIVER" S3 "E2-S3-$n" >> "$LOG" 2>&1
  echo "$(date '+%F %T %Z') end E2-S3-$n rc=$?" >> "$LOG"
done
echo "$(date '+%F %T %Z') exp2 series done" >> "$LOG"

python3 - "$BASE" <<'PYSUM'
import json, os, sys
base = sys.argv[1]
rows = []
for n in (1, 2, 3):
    run = os.path.join(base, "runs", "E2-S3-%d" % n)
    def load(name):
        try:
            return json.load(open(os.path.join(run, name)))
        except Exception:
            return {}
    first = load("score-first-pass.json").get("total")
    final = load("score-final.json").get("total")
    status = ""
    try:
        status = open(os.path.join(run, "status.txt")).read().strip().replace("\n", "; ")
    except Exception:
        pass
    rows.append({"run": "E2-S3-%d" % n, "first_pass_score": first, "final_score": final, "status": status})
out = os.path.join(base, "runs", "exp2-first-pass-summary.json")
os.makedirs(os.path.dirname(out), exist_ok=True)
json.dump({"note": "first_pass_score is the 1.1.1 baseline, kept separate from the score after resumes", "runs": rows}, open(out, "w"), indent=2)
PYSUM
