#!/bin/bash
# E7-SD1 Sundial driver. Copy of driver-exp7.sh with the Sundial prompt, Sundial checks, Sundial renders, and a 7200 s cap.
# Never touches live hermes, live eddie-ee, or ~/.hermes/Sundial.
# Experiment 7 driver. Standard symbols, visible pins, real part numbers, keep fastroute, no 90-degree corners, no perimeter loops.
# Experiment 6 driver. Steps 1 and 2 active. Copied from driver-exp5.sh. Revised schematic rules v5 plus best-clean-pass loop.
# Prepared, not launched.
# Experiment 2 driver v2. Saves each pass (already done) and keeps the best clean pass.
# Copy of driver-exp2.sh. Do not use this file to overwrite driver-exp2.sh.
# Usage: driver-exp2.sh STAGE RUN_ID
# First pass capped at 2700 s. Whole loop capped at 4500 s of run time.
# Nano-idle waits are not counted as run time.
# Uses the container name, not an image digest or container id.
set -u
STAGE="$1"
RUN_ID="$2"
PROJ="${3:-TenMark}"
FIRST_LIMIT=4320
TOTAL_LIMIT=7200
if [ -n "${HO95_FIRST_LIMIT:-}" ]; then FIRST_LIMIT="$HO95_FIRST_LIMIT"; fi
if [ -n "${HO95_TOTAL_LIMIT:-}" ]; then TOTAL_LIMIT="$HO95_TOTAL_LIMIT"; fi
MAX_RESUMES=3
BASE="$HOME/ho95-scratch/optimize"
if [ -n "${HO95_OPTIMIZE:-}" ]; then BASE="$HO95_OPTIMIZE"; fi
BENCH="$BASE/bench"
HOME_DIR="$BENCH/home"
OUT="$BASE/runs/$RUN_ID"
if [ "${HO95_STUB:-0}" = "1" ]; then
  # Dry-run roots. Never the live bench home.
  BASE="${HO95_STUB_ROOT:?HO95_STUB_ROOT is required in stub mode}"
  BENCH="$BASE/bench"
  HOME_DIR="$BASE/home"
  OUT="$BASE/runs/$RUN_ID"
  FIX="$BASE/fixtures/$STAGE"
fi
FIX="$BASE/fixtures/$STAGE"
C="hermes-ho95-bench"
if [ -n "${HO95_BENCH_CONTAINER:-}" ]; then C="$HO95_BENCH_CONTAINER"; fi
SKILLS="ki-stack-orient,kicad-schematic,kicad-layout,kicad-finish-check"
CHECK="$BASE/fixes/finish-check/expanded_check.py"
SCORER="$BASE/scorer-v3"
mkdir -p "$OUT"
# Clear results left in this run folder by an earlier attempt, so nothing stale is scored.
rm -f "$OUT"/check-*.json "$OUT"/check-*.json.log "$OUT"/score-*.json "$OUT"/score-*.json.log \
      "$OUT"/round-*.json "$OUT"/best-pass.json "$OUT"/kept-pass.txt "$OUT"/status.txt \
      "$OUT"/guard-stopped.flag "$OUT"/exit_code.txt "$OUT"/elapsed_seconds.txt
rm -rf "$OUT"/project "$OUT"/project-last "$OUT"/project-pass-*
log() { echo "$(date '+%F %T %Z') $*" | tee -a "$OUT/driver.log"; }
mem_mb() {
  if [ "${HO95_STUB:-0}" = "1" ] && [ -n "${HO95_STUB_MEM:-}" ]; then cat "$HO95_STUB_MEM"; return; fi
  awk '/MemAvailable/ {printf "%d", $2/1024}' /proc/meminfo
}
# Guard thresholds (MB of MemAvailable).
# HARD_FLOOR 1536: stop at once. Below this the machine is close to thrashing.
# SOFT_FLOOR 2560: the old single-sample limit, now needs SOFT_SAMPLES in a row
#   (3 samples, 5 s apart, so low for about 10-15 s). This morning one 5 s sample
#   of 2339 MB stopped the bench.
# PROC_LOG 3500: under this, mem.log also records the top 8 processes by RSS.
HARD_FLOOR=1536
SOFT_FLOOR=2560
SOFT_SAMPLES=3
PROC_LOG=3500
GUARD_FLAG="$OUT/guard-stopped.flag"
GUARD=""
top_procs() {
  ps -eo rss=,pid=,comm= --sort=-rss | head -8 | while read -r rss pid comm; do
    cg=$(tr '\n' ' ' < "/proc/$pid/cgroup" 2>/dev/null | sed 's/ *$//')
    cid=$(echo "$cg" | grep -oE '[0-9a-f]{64}' | head -1)
    name=""
    if [ -n "$cid" ]; then name=$(docker inspect -f '{{.Name}}' "$cid" 2>/dev/null | sed 's#^/##'); fi
    printf '    rss=%dMB pid=%s comm=%s container=%s cgroup=%s\n' "$((rss/1024))" "$pid" "$comm" "${name:--}" "$cg"
  done
}
bench_running() {
  if [ "${HO95_STUB:-0}" = "1" ]; then [ ! -f "$BASE/bench-stopped" ]; return; fi
  [ "$(docker inspect -f '{{.State.Running}}' "$C" 2>/dev/null)" = "true" ]
}
abort_run() {
  log "ABORT: $*"
  echo "aborted: $*" >> "$OUT/status.txt"
  kill "$GUARD" >/dev/null 2>&1 || true
  exit 6
}
check_bench() {
  if [ -f "$GUARD_FLAG" ]; then abort_run "RAM guard stopped the bench ($(cat "$GUARD_FLAG")) at $1"; fi
  if ! bench_running; then abort_run "bench container $C is not running at $1"; fi
}
nano_busy() {
  if [ "${HO95_STUB:-0}" = "1" ]; then
    if [ -f "${HO95_STUB_NANO:-/nonexistent}" ]; then cat "$HO95_STUB_NANO"; else echo idle; fi
    return
  fi
  curl -s --max-time 5 http://127.0.0.1:8090/metrics | awk '
    /^vllm:num_requests_running/ {r+=$NF}
    /^vllm:num_requests_waiting/ {w+=$NF}
    END {print (r+w>0) ? "busy" : "idle"}'
}
wait_nano_idle() {
  local idle_for=0
  local need=6  # polls of 10 s, so about 60 s idle
  if [ "${HO95_STUB:-0}" = "1" ]; then need=2; fi
  while [ "$idle_for" -lt "$need" ]; do
    if [ "$(nano_busy)" = "idle" ]; then idle_for=$((idle_for+1)); else idle_for=0; log "Nano busy; holding (wait not counted as run time)"; fi
    if [ "${HO95_STUB:-0}" = "1" ]; then sleep 0.2; else sleep 10; fi
  done
  log "Nano idle; mem=$(mem_mb)MB"
}
save_db() {
  [ -s "$HOME_DIR/state.db" ] || return 0
  python3 - "$HOME_DIR/state.db" "$1" <<'PY' || log "session database copy failed"
import sqlite3, sys
a = sqlite3.connect(sys.argv[1]); b = sqlite3.connect(sys.argv[2])
a.backup(b); b.close(); a.close()
PY
}
session_from_db() {
  python3 - "$1" <<'PY'
import sqlite3, sys
try:
    c = sqlite3.connect("file:" + sys.argv[1] + "?mode=ro", uri=True)
    row = c.execute("select id from sessions order by started_at desc limit 1").fetchone()
    print(row[0] if row else "")
except Exception:
    print("")
PY
}
score_project() {
  local dest="$1"
  if [ "$PROJ" = "Sundial" ] && [ "${HO95_STUB:-0}" != "1" ]; then
    rm -f "$dest"
    docker cp "$BASE/experiments/sundial/sundial_checks.py" "$C:/tmp/sundial_checks.py"
    docker exec -u 1000:1000 "$C" python3 /tmp/sundial_checks.py /opt/data/Sundial /tmp/sd-score.json > "$dest.log" 2>&1 || true
    docker cp "$C:/tmp/sd-score.json" "$dest" >/dev/null 2>&1 || echo '{"findings":["sundial check failed"],"checks":{"detail":{}}}' > "$dest"
    return
  fi
  if [ "$PROJ" = "PocketBias" ] && [ "${HO95_STUB:-0}" != "1" ]; then
    rm -f "$dest"
    docker cp "$BASE/experiments/exp7/pocketbias_checks.py" "$C:/tmp/pocketbias_checks.py"
    docker exec -u 1000:1000 "$C" python3 /tmp/pocketbias_checks.py /opt/data/PocketBias /tmp/pb-score.json > "$dest.log" 2>&1 || true
    docker cp "$C:/tmp/pb-score.json" "$dest" >/dev/null 2>&1 || echo '{"findings":["pocketbias check failed"],"checks":{"detail":{}}}' > "$dest"
    return
  fi
  if [ "${HO95_STUB:-0}" = "1" ]; then
    python3 - "$HOME_DIR/$PROJ" "$dest" <<'PY'
import json, os, sys
p = os.path.join(sys.argv[1], "stub-score.txt")
score = float(open(p).read()) if os.path.exists(p) else 0
json.dump({"total": score, "stub": True}, open(sys.argv[2], "w"))
PY
    return
  fi
  rm -f "$dest"
  docker exec "$C" rm -rf /tmp/score-run /tmp/scorer-v3 /tmp/score-run-score.json
  docker exec "$C" mkdir -p /tmp/scorer-v3 /tmp/score-run
  docker cp "$SCORER/." "$C:/tmp/scorer-v3/"
  docker cp "$HOME_DIR/$PROJ/." "$C:/tmp/score-run/"
  docker exec "$C" chmod -R a+rwX /tmp/scorer-v3 /tmp/score-run
  local stage_arg=full
  [ "$STAGE" = "S1" ] && stage_arg=S1
  docker exec -u 1000:1000 "$C" python3 /tmp/scorer-v3/score_tenmark.py /tmp/score-run --stage "$stage_arg" --out /tmp/score-run-score.json > "$dest.log" 2>&1
  docker cp "$C:/tmp/score-run-score.json" "$dest" >/dev/null 2>&1 || log "score json missing"
}
run_check() {
  local dest="$1"
  if [ "${HO95_STUB:-0}" = "1" ]; then
    cp "$HOME_DIR/$PROJ/findings.json" "$dest" 2>/dev/null || echo '{"findings":["stub missing findings"]}' > "$dest"
    return
  fi
  docker cp "$CHECK" "$C:/tmp/expanded_check_v2.py"
  docker cp "$BASE/fixes/finish-check/kicad_finish_check.py" "$C:/tmp/kicad_finish_check.py"
  docker cp "$BASE/fixes/finish-check/consistency_silk_checks.py" "$C:/tmp/consistency_silk_checks.py"
  docker cp "$OUT/prompt.txt" "$C:/tmp/spec-prompt.txt"
  rm -f "$dest"
  docker exec "$C" rm -f /tmp/exp2-findings.json
  docker exec -u 1000:1000 -w /opt/data/$PROJ "$C" python3 /tmp/expanded_check_v2.py /opt/data/$PROJ --spec /tmp/spec-prompt.txt --json /tmp/exp2-findings.json > "$dest.log" 2>&1 || true
  docker cp "$C:/tmp/exp2-findings.json" "$dest" >/dev/null 2>&1 || echo '{"findings":["finish check failed"]}' > "$dest"
}
findings_count() {
  python3 -c 'import json,sys; print(len(json.load(open(sys.argv[1])).get("findings") or []))' "$1"
}
write_resume_message() {
  python3 - "$1" "$2" <<'PY'
import json, sys
findings = json.load(open(sys.argv[1])).get("findings") or []
lines = ["The finish check still reports these items. Fix them before finishing:"]
for f in findings[:20]:
    lines.append("- " + f)
open(sys.argv[2], "w").write("\n".join(lines) + "\n")
PY
}

log "start stage=$STAGE run=$RUN_ID first_limit=$FIRST_LIMIT total_limit=$TOTAL_LIMIT mem=$(mem_mb)MB"
if [ "$(mem_mb)" -lt 3800 ]; then
  log "HOLD: MemAvailable $(mem_mb) MB is under 3800 MB before start"
  echo "held-memory" > "$OUT/status.txt"
  exit 3
fi
wait_nano_idle

if [ "${HO95_STUB:-0}" != "1" ]; then
  docker exec "$C" bash -lc 'pkill -u 1000 -f hermes_cli.main || true' >/dev/null 2>&1 || true
  sleep 1
fi
mkdir -p "$BASE/runs/_previous-db"
save_db "$BASE/runs/_previous-db/before-$RUN_ID.db"
rm -rf "$HOME_DIR/TenMark" "$HOME_DIR/PocketBias" "$HOME_DIR/Sundial" "$HOME_DIR/sessions" "$HOME_DIR/state" "$HOME_DIR/logs" "$HOME_DIR/cache" "$HOME_DIR/pending_messages" "$HOME_DIR/runtime"
rm -f "$HOME_DIR/state.db" "$HOME_DIR/state.db-wal" "$HOME_DIR/state.db-shm" "$HOME_DIR/spawn-ledger.json" "$HOME_DIR/.skills_prompt_snapshot.json" "$HOME_DIR/gateway.pid" "$HOME_DIR/gateway.lock" "$HOME_DIR/gateway.sock" "$HOME_DIR/gateway_state.json"
mkdir -p "$HOME_DIR/sessions" "$HOME_DIR/logs" "$HOME_DIR/$PROJ"
rm -rf "$HOME_DIR/skills" "$HOME_DIR/profiles/eddie-ee/skills"
mkdir -p "$HOME_DIR/profiles/eddie-ee"
cp -a "$BENCH/skills-snapshot" "$HOME_DIR/skills"
cp -a "$BENCH/skills-snapshot" "$HOME_DIR/profiles/eddie-ee/skills"
# Experiment 5 treatment files: draft schematic skills v5, helper, examples.
V5="$BASE/experiments/exp4-schematic/v5"
EXP4="$BASE/experiments/exp4-schematic"
rm -rf "$HOME_DIR/skills/kicad/kicad-schematic" "$HOME_DIR/skills/kicad/kicad-finish-check" "$HOME_DIR/skills/ki-stack/ki-stack-orient"
cp -a "$V5/draft-skills/kicad-schematic" "$HOME_DIR/skills/kicad/kicad-schematic"
cp -a "$V5/draft-skills/kicad-finish-check" "$HOME_DIR/skills/kicad/kicad-finish-check"
cp -a "$V5/draft-skills/ki-stack-orient" "$HOME_DIR/skills/ki-stack/ki-stack-orient"
mkdir -p "$HOME_DIR/$PROJ"
cp "$V5/schematic_place.py" "$HOME_DIR/$PROJ/schematic_place.py"
cp "$V5/schematic_place.py" "$HOME_DIR/skills/kicad/kicad-schematic/schematic_place.py"
cp "$V5/sch_layout_metrics.py" "$HOME_DIR/$PROJ/sch_layout_metrics.py"
for ex in regulator oscillator attenuator-filter; do
  mkdir -p "$HOME_DIR/skills/kicad/kicad-schematic/examples/$ex" "$HOME_DIR/$PROJ/examples/$ex"
  cp "$EXP4/examples/$ex/$ex.kicad_sch" "$HOME_DIR/skills/kicad/kicad-schematic/examples/$ex/"
  cp "$EXP4/examples/$ex/crop.png" "$HOME_DIR/skills/kicad/kicad-schematic/examples/$ex/"
  [ -f "$EXP4/examples/$ex/NOTES.md" ] && cp "$EXP4/examples/$ex/NOTES.md" "$HOME_DIR/skills/kicad/kicad-schematic/examples/$ex/"
  cp "$EXP4/examples/$ex/$ex.kicad_sch" "$HOME_DIR/$PROJ/examples/$ex/"
  cp "$EXP4/examples/$ex/crop.png" "$HOME_DIR/$PROJ/examples/$ex/"
  [ -f "$EXP4/examples/$ex/NOTES.md" ] && cp "$EXP4/examples/$ex/NOTES.md" "$HOME_DIR/$PROJ/examples/$ex/"
done
rm -rf "$HOME_DIR/profiles/eddie-ee/skills/kicad/kicad-schematic" "$HOME_DIR/profiles/eddie-ee/skills/kicad/kicad-finish-check" "$HOME_DIR/profiles/eddie-ee/skills/ki-stack/ki-stack-orient"
cp -a "$HOME_DIR/skills/kicad/kicad-schematic" "$HOME_DIR/profiles/eddie-ee/skills/kicad/kicad-schematic"
cp -a "$HOME_DIR/skills/kicad/kicad-finish-check" "$HOME_DIR/profiles/eddie-ee/skills/kicad/kicad-finish-check"
cp -a "$HOME_DIR/skills/ki-stack/ki-stack-orient" "$HOME_DIR/profiles/eddie-ee/skills/ki-stack/ki-stack-orient"
# Experiment 7: layout skill that keeps fastroute tracks and forbids perimeter loops.
rm -rf "$HOME_DIR/skills/kicad/kicad-layout" "$HOME_DIR/profiles/eddie-ee/skills/kicad/kicad-layout"
cp -a "$BASE/experiments/exp7/kicad-layout" "$HOME_DIR/skills/kicad/kicad-layout"
cp -a "$BASE/experiments/exp7/kicad-layout" "$HOME_DIR/profiles/eddie-ee/skills/kicad/kicad-layout"
# Steps 1 and 2: silkscreen helper, with the check modules it imports beside it.
for dest in "$HOME_DIR/skills/kicad/helpers" "$HOME_DIR/profiles/eddie-ee/skills/kicad/helpers" "$HOME_DIR/$PROJ/helpers"; do
  mkdir -p "$dest"
  cp "$BASE/experiments/exp3/silk_helpers.py" "$dest/silk_helpers.py"
  cp "$BASE/fixes/finish-check/consistency_silk_checks.py" "$dest/consistency_silk_checks.py"
  cp "$BASE/fixes/finish-check/kicad_finish_check.py" "$dest/kicad_finish_check.py"
  cp "$BASE/fixes/finish-check/expanded_check.py" "$dest/expanded_check.py"
  cp "$BASE/fixes/finish-check/symbol_helpers.py" "$dest/symbol_helpers.py"
done
python3 - "$HOME_DIR" "$PROJ" <<'PY'
import os, sys
home, proj = sys.argv[1], sys.argv[2]
old = 'sys.path.insert(0, os.path.expanduser("~/ho95-scratch/optimize/fixes/finish-check"))'
new = 'sys.path.insert(0, HERE)  # check modules are copied beside this helper'
for dest in ("skills/kicad/helpers", "profiles/eddie-ee/skills/kicad/helpers", proj + "/helpers"):
    path = os.path.join(home, dest, "silk_helpers.py")
    text = open(path).read()
    if old not in text:
        raise SystemExit("silk helper path line missing in " + path)
    open(path, "w").write(text.replace(old, new, 1))
PY
if [ "$STAGE" = "S3" ]; then
  cp -a "$FIX/project/." "$HOME_DIR/$PROJ/"
fi
if [ "$PROJ" = "Sundial" ]; then
  cp "$BASE/experiments/sundial/prompt.txt" "$OUT/prompt.txt"
  cp "$BASE/experiments/sundial/24-sundial-solar-beacon-spec.md" "$HOME_DIR/$PROJ/24-sundial-solar-beacon-spec.md"
elif [ "$PROJ" = "PocketBias" ]; then
  cp "$BASE/experiments/pocketbias/prompt.txt" "$OUT/prompt.txt"
else
  cp "$FIX/prompt.txt" "$OUT/prompt.txt"
fi
cp "$OUT/prompt.txt" "$OUT/prompt-base.txt"
printf '\n\nPlacement helpers are in schematic_place.py in the project folder and in the kicad-schematic skill. Use them for bypass capacitors, straight ground drops, and filter spacing. Worked examples are in examples/ in the project folder and in the kicad-schematic skill under examples/.\n' >> "$OUT/prompt.txt"
printf '\nSilkscreen helper: python3 helpers/silk_helpers.py check . and python3 helpers/silk_helpers.py fix . --out fixed.kicad_pcb. The same helper is in skills/kicad/helpers. If the finish check reports clipped silkscreen, a missing license, missing Rev text on copper, or vertical silkscreen references, run the helper, then run DRC again. The helper writes a new board and does not overwrite the input.\n' >> "$OUT/prompt.txt"
printf '\nStandard symbols: use KiCad 11 library symbols. Search and extract them with python3 helpers/symbol_helpers.py search TEXT and python3 helpers/symbol_helpers.py extract Lib:Name --show-pins. Do not invent TenMark or PocketBias symbols when a standard symbol exists. Keep pin numbers and pin names visible on ICs, connectors, and switches. Put the real part number in Value.\n' >> "$OUT/prompt.txt"
printf '\nRouting: keep the tracks fastroute produced. Do not discard them to hand-code a perimeter loop. Chamfer every 90-degree corner to 45 degrees, including power and CC nets.\n' >> "$OUT/prompt.txt"
check_bench "before start"
if [ "${HO95_STUB:-0}" != "1" ]; then
  docker exec "$C" chown -R 1000:1000 /opt/data/$PROJ /opt/data/skills /opt/data/profiles /opt/data/sessions /opt/data/logs || true
  if ! docker exec "$C" curl -sf --max-time 5 http://127.0.0.1:8104/v1/models >/dev/null; then
    docker exec -d -u 1000:1000 "$C" python3 /opt/data/nano-fwd-container.py
    sleep 1
  fi
  docker exec "$C" curl -sf --max-time 5 http://127.0.0.1:8104/v1/models > "$OUT/nano-models.json" || { log "Nano forward failed"; echo failed-nano > "$OUT/status.txt"; exit 4; }
fi

rm -f "$GUARD_FLAG"
(
  low=0
  while true; do
    m=$(mem_mb)
    echo "$(date '+%T') $m" >> "$OUT/mem.log"
    if [ "$m" -lt "$PROC_LOG" ]; then
      echo "  top processes by RSS at $(date '+%T'), MemAvailable $m MB:" >> "$OUT/mem.log"
      top_procs >> "$OUT/mem.log" 2>&1
    fi
    if [ "$m" -lt "$SOFT_FLOOR" ]; then low=$((low+1)); else low=0; fi
    reason=""
    if [ "$m" -lt "$HARD_FLOOR" ]; then
      reason="$m MB below hard floor $HARD_FLOOR MB"
    elif [ "$low" -ge "$SOFT_SAMPLES" ]; then
      reason="$m MB below $SOFT_FLOOR MB for $low samples in a row"
    fi
    if [ -n "$reason" ]; then
      echo "ram-guard stopped bench at $reason" >> "$OUT/status.txt"
      echo "$reason" > "$GUARD_FLAG"
      if [ "${HO95_STUB:-0}" != "1" ]; then docker stop "$C" >/dev/null 2>&1 || true; else touch "$BASE/bench-stopped"; fi
      exit 0
    fi
    if [ "${HO95_STUB:-0}" = "1" ]; then sleep 0.2; else sleep 5; fi
  done
) &
GUARD=$!

RUN_SECONDS=0
LAST_RC=0
LAST_ELAPSED=0
run_hermes() {
  local limit="$1" prompt_file="$2" resume="$3" prefix="$4"
  local start end rc
  start=$(date +%s)
  if [ "${HO95_STUB:-0}" = "1" ]; then
    if [ -n "$resume" ]; then
      timeout --signal=TERM --kill-after=2 "$limit" "$HO95_HERMES_BIN" --resume "$resume" -z "$(cat "$prompt_file")" > "$OUT/$prefix.out" 2> "$OUT/$prefix.err"
    else
      timeout --signal=TERM --kill-after=2 "$limit" "$HO95_HERMES_BIN" -z "$(cat "$prompt_file")" > "$OUT/$prefix.out" 2> "$OUT/$prefix.err"
    fi
    rc=$?
  else
    if [ -n "$resume" ]; then
      docker exec -u 1000:1000 -e HOME=/opt/data -e HERMES_HOME=/opt/data "$C" \
        timeout --signal=TERM --kill-after=30 "$limit" \
        hermes --in /opt/data/$PROJ --skills "$SKILLS" --accept-hooks --yolo \
        --usage-file /opt/data/$PROJ/usage.json --resume "$resume" \
        -z "$(cat "$prompt_file")" > "$OUT/$prefix.out" 2> "$OUT/$prefix.err"
    else
      docker exec -u 1000:1000 -e HOME=/opt/data -e HERMES_HOME=/opt/data "$C" \
        timeout --signal=TERM --kill-after=30 "$limit" \
        hermes --in /opt/data/$PROJ --skills "$SKILLS" --accept-hooks --yolo \
        --usage-file /opt/data/$PROJ/usage.json \
        -z "$(cat "$prompt_file")" > "$OUT/$prefix.out" 2> "$OUT/$prefix.err"
    fi
    rc=$?
  fi
  end=$(date +%s)
  LAST_RC=$rc
  LAST_ELAPSED=$((end-start))
  RUN_SECONDS=$((RUN_SECONDS+LAST_ELAPSED))
  log "$prefix exit=$rc elapsed=$LAST_ELAPSED s run_seconds=$RUN_SECONDS"
}

check_bench "before first pass"
log "launching first pass"
run_hermes "$FIRST_LIMIT" "$OUT/prompt.txt" "" "pass-0"
echo "$LAST_RC" > "$OUT/exit_code.txt"
check_bench "after first pass"
if [ "$LAST_RC" -eq 124 ] || [ "$LAST_RC" -eq 137 ]; then echo timeout >> "$OUT/status.txt"; fi
save_db "$OUT/state-pass-0.db"
mkdir -p "$OUT/project-pass-0"
cp -a "$HOME_DIR/$PROJ/." "$OUT/project-pass-0/" 2>/dev/null || true
score_project "$OUT/score-first-pass.json"
run_check "$OUT/check-0.json"
SID=""
if [ -f "$HOME_DIR/$PROJ/usage.json" ]; then
  SID=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("session_id") or "")' "$HOME_DIR/$PROJ/usage.json")
fi
if [ -z "$SID" ] && [ -f "$OUT/state-pass-0.db" ]; then
  SID=$(session_from_db "$OUT/state-pass-0.db")
fi
echo "$SID" > "$OUT/session_id.txt"

record_round() {
  python3 - "$OUT" "$1" "$LAST_RC" "$LAST_ELAPSED" "$2" <<'PY'
import json, os, sys
out, n, rc, elapsed, score_name = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4]), sys.argv[5]
def load(p):
    try: return json.load(open(p))
    except Exception: return {}
score = load(os.path.join(out, score_name)).get("total")
findings = load(os.path.join(out, "check-%s.json" % n)).get("findings") or []
json.dump({"pass": int(n), "seconds": elapsed, "exit": rc, "score": score, "findings": findings},
          open(os.path.join(out, "round-%s.json" % n), "w"), indent=2)
PY
}
record_round 0 score-first-pass.json

PREV_COUNT=$(findings_count "$OUT/check-0.json")
STOP=""
if [ "$PREV_COUNT" -eq 0 ]; then STOP="passed"; fi
n=0
while [ -z "$STOP" ] && [ "$n" -lt "$MAX_RESUMES" ]; do
  remaining=$((TOTAL_LIMIT - RUN_SECONDS))
  if [ "$remaining" -le 30 ]; then STOP="time limit reached"; break; fi
  if [ -z "$SID" ]; then STOP="no session id to resume"; break; fi
  wait_nano_idle
  n=$((n+1))
  write_resume_message "$OUT/check-$((n-1)).json" "$OUT/resume-$n.txt"
  check_bench "before resume $n"
  log "resume $n remaining=$remaining s"
  run_hermes "$remaining" "$OUT/resume-$n.txt" "$SID" "pass-$n"
  check_bench "after resume $n"
  save_db "$OUT/state-pass-$n.db"
  mkdir -p "$OUT/project-pass-$n"
  cp -a "$HOME_DIR/$PROJ/." "$OUT/project-pass-$n/" 2>/dev/null || true
  score_project "$OUT/score-pass-$n.json"
  run_check "$OUT/check-$n.json"
  record_round "$n" "score-pass-$n.json"
  COUNT=$(findings_count "$OUT/check-$n.json")
  if [ "$LAST_RC" -eq 124 ] || [ "$LAST_RC" -eq 137 ]; then STOP="time limit reached"; break; fi
  if [ "$COUNT" -eq 0 ]; then STOP="passed"; break; fi
  if [ "$COUNT" -ge "$PREV_COUNT" ]; then STOP="no progress"; break; fi
  PREV_COUNT=$COUNT
done
if [ -z "$STOP" ]; then STOP="retry cap reached"; fi
kill "$GUARD" >/dev/null 2>&1 || true
save_db "$OUT/state.db"
mkdir -p "$OUT/project-last"
cp -a "$HOME_DIR/$PROJ/." "$OUT/project-last/" 2>/dev/null || true
# Keep the best saved pass with no ERC/DRC/unconnected/parity errors.
python3 "$BASE/experiments/exp2/wrapper-v2/select_best_pass.py" "$OUT" > "$OUT/best-pass.json" || true
BEST=$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); c=d.get("chosen") or {}; print(c.get("project") or "")' "$OUT/best-pass.json")
mkdir -p "$OUT/project"
if [ -n "$BEST" ] && [ -d "$OUT/$BEST" ]; then
  rm -rf "$OUT/project"
  mkdir -p "$OUT/project"
  cp -a "$OUT/$BEST/." "$OUT/project/"
  echo "$BEST" > "$OUT/kept-pass.txt"
else
  cp -a "$OUT/project-last/." "$OUT/project/" 2>/dev/null || true
  echo last > "$OUT/kept-pass.txt"
fi
cp -a "$HOME_DIR/logs" "$OUT/hermes-logs" 2>/dev/null || true
score_project "$OUT/score-final.json"
if [ "$PROJ" = "Sundial" ] && [ "${HO95_STUB:-0}" != "1" ]; then
  mkdir -p "$OUT/renders"
  docker exec -u 1000:1000 -w /opt/data/Sundial "$C" bash -lc 'K=/opt/data/tools/kicad-11.0.0-rc1/squashfs-root/usr/bin/kicad-cli; mkdir -p /tmp/sd-renders; sch=$(ls Sundial.kicad_sch 2>/dev/null || ls *.kicad_sch 2>/dev/null | head -1); pcb=$(ls Sundial.kicad_pcb 2>/dev/null || ls *.kicad_pcb 2>/dev/null | head -1); [ -n "$sch" ] && $K sch export pdf -o /tmp/sd-renders/schematic.pdf "$sch"; [ -n "$sch" ] && $K sch export svg -o /tmp/sd-renders "$sch"; [ -n "$pcb" ] && $K pcb render --side top -o /tmp/sd-renders/top.png "$pcb"; [ -n "$pcb" ] && $K pcb render --side bottom -o /tmp/sd-renders/bottom.png "$pcb"; [ -n "$sch" ] && $K sch erc --format json --severity-all -o /tmp/sd-renders/erc.json "$sch"; [ -n "$pcb" ] && $K pcb drc --format json --schematic-parity -o /tmp/sd-renders/drc.json "$pcb"; [ -n "$sch" ] && $K sch export netlist -o /tmp/sd-renders/netlist.net "$sch"; [ -n "$sch" ] && $K sch export bom -o /tmp/sd-renders/bom.csv "$sch"; true' > "$OUT/renders/export.log" 2>&1 || true
  docker cp "$C:/tmp/sd-renders/." "$OUT/renders/" >/dev/null 2>&1 || log "Sundial renders missing"
  if command -v pdftoppm >/dev/null 2>&1 && [ -f "$OUT/renders/schematic.pdf" ]; then
    pdftoppm -png -r 120 "$OUT/renders/schematic.pdf" "$OUT/renders/schematic" || log "schematic PNG conversion failed"
  elif command -v convert >/dev/null 2>&1 && [ -f "$OUT/renders/schematic.pdf" ]; then
    convert -density 120 "$OUT/renders/schematic.pdf" "$OUT/renders/schematic.png" || log "schematic PNG conversion failed"
  else
    log "no pdftoppm or convert on host for schematic PNG"
  fi
  run_check "$OUT/check-final.json"
fi
if [ "$PROJ" = "PocketBias" ] && [ "${HO95_STUB:-0}" != "1" ]; then
  mkdir -p "$OUT/renders"
  docker exec -u 1000:1000 -w /opt/data/PocketBias "$C" bash -lc 'K=/opt/data/tools/kicad-11.0.0-rc1/squashfs-root/usr/bin/kicad-cli; mkdir -p /tmp/pb-renders; sch=$(ls *.kicad_sch 2>/dev/null | head -1); pcb=$(ls *.kicad_pcb 2>/dev/null | head -1); [ -n "$sch" ] && $K sch export pdf -o /tmp/pb-renders/schematic.pdf "$sch"; [ -n "$sch" ] && $K sch export svg -o /tmp/pb-renders "$sch"; [ -n "$pcb" ] && $K pcb render --side top -o /tmp/pb-renders/top.png "$pcb"; [ -n "$pcb" ] && $K pcb render --side bottom -o /tmp/pb-renders/bottom.png "$pcb"; [ -n "$sch" ] && $K sch erc --format json --severity-all -o /tmp/pb-renders/erc.json "$sch"; [ -n "$pcb" ] && $K pcb drc --format json --schematic-parity -o /tmp/pb-renders/drc.json "$pcb"; true' > "$OUT/renders/export.log" 2>&1 || true
  docker cp "$C:/tmp/pb-renders/." "$OUT/renders/" >/dev/null 2>&1 || log "PocketBias renders missing"
  run_check "$OUT/check-final.json"
fi
echo "$RUN_SECONDS" > "$OUT/elapsed_seconds.txt"
check_bench "at end"
echo "$STOP" >> "$OUT/status.txt"
echo done >> "$OUT/status.txt"
log "finished stop=$STOP run_seconds=$RUN_SECONDS"
exit 0
