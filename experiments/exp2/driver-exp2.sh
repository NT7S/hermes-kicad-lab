#!/bin/bash
# Experiment 2 driver. Separate from driver.sh.
# Usage: driver-exp2.sh STAGE RUN_ID
# First pass capped at 2700 s. Whole loop capped at 4500 s of run time.
# Nano-idle waits are not counted as run time.
# Uses the container name, not an image digest or container id.
set -u
STAGE="$1"
RUN_ID="$2"
FIRST_LIMIT=2700
TOTAL_LIMIT=4500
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
log() { echo "$(date '+%F %T %Z') $*" | tee -a "$OUT/driver.log"; }
mem_mb() { awk '/MemAvailable/ {printf "%d", $2/1024}' /proc/meminfo; }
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
  if [ "${HO95_STUB:-0}" = "1" ]; then
    python3 - "$HOME_DIR/TenMark" "$dest" <<'PY'
import json, os, sys
p = os.path.join(sys.argv[1], "stub-score.txt")
score = float(open(p).read()) if os.path.exists(p) else 0
json.dump({"total": score, "stub": True}, open(sys.argv[2], "w"))
PY
    return
  fi
  docker exec "$C" rm -rf /tmp/score-run /tmp/scorer-v3
  docker exec "$C" mkdir -p /tmp/scorer-v3 /tmp/score-run
  docker cp "$SCORER/." "$C:/tmp/scorer-v3/"
  docker cp "$HOME_DIR/TenMark/." "$C:/tmp/score-run/"
  docker exec "$C" chmod -R a+rwX /tmp/scorer-v3 /tmp/score-run
  local stage_arg=full
  [ "$STAGE" = "S1" ] && stage_arg=S1
  docker exec -u 1000:1000 "$C" python3 /tmp/scorer-v3/score_tenmark.py /tmp/score-run --stage "$stage_arg" --out /tmp/score-run-score.json > "$dest.log" 2>&1
  docker cp "$C:/tmp/score-run-score.json" "$dest" >/dev/null 2>&1 || log "score json missing"
}
run_check() {
  local dest="$1"
  if [ "${HO95_STUB:-0}" = "1" ]; then
    cp "$HOME_DIR/TenMark/findings.json" "$dest" 2>/dev/null || echo '{"findings":["stub missing findings"]}' > "$dest"
    return
  fi
  docker cp "$CHECK" "$C:/tmp/expanded_check_v2.py"
  docker cp "$BASE/fixes/finish-check/kicad_finish_check.py" "$C:/tmp/kicad_finish_check.py"
  docker cp "$OUT/prompt.txt" "$C:/tmp/spec-prompt.txt"
  docker exec -u 1000:1000 -w /opt/data/TenMark "$C" python3 /tmp/expanded_check_v2.py /opt/data/TenMark --spec /tmp/spec-prompt.txt --json /tmp/exp2-findings.json > "$dest.log" 2>&1 || true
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
rm -rf "$HOME_DIR/TenMark" "$HOME_DIR/sessions" "$HOME_DIR/state" "$HOME_DIR/logs" "$HOME_DIR/cache" "$HOME_DIR/pending_messages" "$HOME_DIR/runtime"
rm -f "$HOME_DIR/state.db" "$HOME_DIR/state.db-wal" "$HOME_DIR/state.db-shm" "$HOME_DIR/spawn-ledger.json" "$HOME_DIR/.skills_prompt_snapshot.json" "$HOME_DIR/gateway.pid" "$HOME_DIR/gateway.lock" "$HOME_DIR/gateway.sock" "$HOME_DIR/gateway_state.json"
mkdir -p "$HOME_DIR/sessions" "$HOME_DIR/logs" "$HOME_DIR/TenMark"
rm -rf "$HOME_DIR/skills" "$HOME_DIR/profiles/eddie-ee/skills"
mkdir -p "$HOME_DIR/profiles/eddie-ee"
cp -a "$BENCH/skills-snapshot" "$HOME_DIR/skills"
cp -a "$BENCH/skills-snapshot" "$HOME_DIR/profiles/eddie-ee/skills"
if [ "$STAGE" = "S3" ]; then
  cp -a "$FIX/project/." "$HOME_DIR/TenMark/"
fi
cp "$FIX/prompt.txt" "$OUT/prompt.txt"
if [ "${HO95_STUB:-0}" != "1" ]; then
  docker exec "$C" chown -R 1000:1000 /opt/data/TenMark /opt/data/skills /opt/data/profiles /opt/data/sessions /opt/data/logs || true
  if ! docker exec "$C" curl -sf --max-time 5 http://127.0.0.1:8104/v1/models >/dev/null; then
    docker exec -d -u 1000:1000 "$C" python3 /opt/data/nano-fwd-container.py
    sleep 1
  fi
  docker exec "$C" curl -sf --max-time 5 http://127.0.0.1:8104/v1/models > "$OUT/nano-models.json" || { log "Nano forward failed"; echo failed-nano > "$OUT/status.txt"; exit 4; }
fi

(
  while true; do
    m=$(mem_mb)
    echo "$(date '+%T') $m" >> "$OUT/mem.log"
    if [ "$m" -lt 2560 ]; then
      echo "ram-guard stopped bench at $m MB" >> "$OUT/status.txt"
      if [ "${HO95_STUB:-0}" != "1" ]; then docker stop "$C" >/dev/null 2>&1 || true; fi
      exit 0
    fi
    sleep 5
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
        hermes --in /opt/data/TenMark --skills "$SKILLS" --accept-hooks --yolo \
        --usage-file /opt/data/TenMark/usage.json --resume "$resume" \
        -z "$(cat "$prompt_file")" > "$OUT/$prefix.out" 2> "$OUT/$prefix.err"
    else
      docker exec -u 1000:1000 -e HOME=/opt/data -e HERMES_HOME=/opt/data "$C" \
        timeout --signal=TERM --kill-after=30 "$limit" \
        hermes --in /opt/data/TenMark --skills "$SKILLS" --accept-hooks --yolo \
        --usage-file /opt/data/TenMark/usage.json \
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

log "launching first pass"
run_hermes "$FIRST_LIMIT" "$OUT/prompt.txt" "" "pass-0"
echo "$LAST_RC" > "$OUT/exit_code.txt"
if [ "$LAST_RC" -eq 124 ] || [ "$LAST_RC" -eq 137 ]; then echo timeout >> "$OUT/status.txt"; fi
save_db "$OUT/state-pass-0.db"
mkdir -p "$OUT/project-pass-0"
cp -a "$HOME_DIR/TenMark/." "$OUT/project-pass-0/" 2>/dev/null || true
score_project "$OUT/score-first-pass.json"
run_check "$OUT/check-0.json"
SID=""
if [ -f "$HOME_DIR/TenMark/usage.json" ]; then
  SID=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("session_id") or "")' "$HOME_DIR/TenMark/usage.json")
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
  log "resume $n remaining=$remaining s"
  run_hermes "$remaining" "$OUT/resume-$n.txt" "$SID" "pass-$n"
  save_db "$OUT/state-pass-$n.db"
  mkdir -p "$OUT/project-pass-$n"
  cp -a "$HOME_DIR/TenMark/." "$OUT/project-pass-$n/" 2>/dev/null || true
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
mkdir -p "$OUT/project"
cp -a "$HOME_DIR/TenMark/." "$OUT/project/" 2>/dev/null || true
cp -a "$HOME_DIR/logs" "$OUT/hermes-logs" 2>/dev/null || true
score_project "$OUT/score-final.json"
echo "$RUN_SECONDS" > "$OUT/elapsed_seconds.txt"
echo "$STOP" >> "$OUT/status.txt"
echo done >> "$OUT/status.txt"
log "finished stop=$STOP run_seconds=$RUN_SECONDS"
