#!/bin/bash
# Experiment 4 driver, schematic-only S1. Separate from driver.sh and experiment 2.
# Usage: driver-exp4.sh control|treatment RUN_ID
# One pass, 3000 s. Scores with scorer v3 inside the bench after the run, the same way
# driver-exp2.sh scores. Host scoring reports false ERC counts from the /opt/data library path.
# For S1 that ERC count is recorded but not added to the total.
set -u
ARM="$1"
RUN_ID="$2"
LIMIT=3000
if [ -n "${HO95_LIMIT:-}" ]; then LIMIT="$HO95_LIMIT"; fi
BASE="$HOME/ho95-scratch/optimize"
EXP="$BASE/experiments/exp4-schematic"
BENCH="$BASE/bench"
HOME_DIR="$BENCH/home"
OUT="$BASE/runs/$RUN_ID"
FIX="$BASE/fixtures/S1"
STAGE=S1
if [ "${HO95_STUB:-0}" = "1" ]; then
  BASE="${HO95_STUB_ROOT:?HO95_STUB_ROOT is required in stub mode}"
  BENCH="$BASE/bench"
  HOME_DIR="$BASE/home"
  OUT="$BASE/runs/$RUN_ID"
  FIX="$BASE/fixtures/S1"
fi
C="hermes-ho95-bench"
SKILLS="ki-stack-orient,kicad-schematic,kicad-layout,kicad-finish-check"
SCORER="$HOME/ho95-scratch/optimize/scorer-v3"
KCLI="$HOME/.hermes/tools/kicad-11.0.0-rc1/squashfs-root/usr/bin/kicad-cli"
mkdir -p "$OUT"
log() { echo "$(date '+%F %T %Z') $*" | tee -a "$OUT/driver.log"; }
mem_mb() { awk '/MemAvailable/ {printf "%d", $2/1024}' /proc/meminfo; }
nano_busy() {
  if [ "${HO95_STUB:-0}" = "1" ]; then echo idle; return; fi
  curl -s --max-time 5 http://127.0.0.1:8090/metrics | awk '
    /^vllm:num_requests_running/ {r+=$NF}
    /^vllm:num_requests_waiting/ {w+=$NF}
    END {print (r+w>0) ? "busy" : "idle"}'
}
save_db() {
  [ -s "$HOME_DIR/state.db" ] || return 0
  python3 - "$HOME_DIR/state.db" "$1" <<'PY' || log "session database copy failed"
import sqlite3, sys
a = sqlite3.connect(sys.argv[1]); b = sqlite3.connect(sys.argv[2])
a.backup(b); b.close(); a.close()
PY
}
if [ "$ARM" != control ] && [ "$ARM" != treatment ]; then
  echo "arm must be control or treatment" >&2
  exit 2
fi
if [ -f "$OUT/status.txt" ] && grep -qx done "$OUT/status.txt"; then
  log "skip $RUN_ID; already done"
  exit 0
fi
log "start arm=$ARM run=$RUN_ID limit=$LIMIT s mem=$(mem_mb)MB"
echo "$ARM" > "$OUT/arm.txt"
if [ "$(mem_mb)" -lt 3800 ]; then
  log "HOLD: MemAvailable $(mem_mb) MB is under 3800 MB before start"
  echo held-memory > "$OUT/status.txt"
  exit 3
fi
if [ "${HO95_STUB:-0}" != "1" ]; then
  idle_for=0
  while [ "$idle_for" -lt 60 ]; do
    if [ "$(nano_busy)" = idle ]; then idle_for=$((idle_for+10)); else idle_for=0; log "Nano busy; holding next run"; fi
    sleep 10
  done
  docker exec "$C" bash -lc 'pkill -u 1000 -f hermes_cli.main || true' >/dev/null 2>&1 || true
  sleep 1
fi
mkdir -p "$BASE/runs/_previous-db"
save_db "$BASE/runs/_previous-db/before-$RUN_ID.db"
rm -rf "$HOME_DIR/TenMark" "$HOME_DIR/sessions" "$HOME_DIR/state" "$HOME_DIR/logs" "$HOME_DIR/cache" "$HOME_DIR/pending_messages" "$HOME_DIR/runtime"
rm -f "$HOME_DIR/state.db" "$HOME_DIR/state.db-wal" "$HOME_DIR/state.db-shm" "$HOME_DIR/spawn-ledger.json" "$HOME_DIR/.skills_prompt_snapshot.json"
mkdir -p "$HOME_DIR/sessions" "$HOME_DIR/logs" "$HOME_DIR/TenMark" "$HOME_DIR/profiles/eddie-ee"
rm -rf "$HOME_DIR/skills" "$HOME_DIR/profiles/eddie-ee/skills"
if [ "${HO95_STUB:-0}" = "1" ]; then
  mkdir -p "$BENCH/skills-snapshot/kicad/kicad-schematic" "$BENCH/skills-snapshot/ki-stack/ki-stack-orient" "$BENCH/skills-snapshot/kicad/kicad-finish-check"
  echo snapshot > "$BENCH/skills-snapshot/kicad/kicad-schematic/SKILL.md"
fi
cp -a "$BENCH/skills-snapshot" "$HOME_DIR/skills"
if [ "$ARM" = treatment ]; then
  rm -rf "$HOME_DIR/skills/kicad/kicad-schematic" "$HOME_DIR/skills/kicad/kicad-finish-check" "$HOME_DIR/skills/ki-stack/ki-stack-orient"
  mkdir -p "$HOME_DIR/skills/kicad" "$HOME_DIR/skills/ki-stack"
  cp -a "$EXP/draft-skills/kicad-schematic" "$HOME_DIR/skills/kicad/kicad-schematic"
  cp -a "$EXP/draft-skills/kicad-finish-check" "$HOME_DIR/skills/kicad/kicad-finish-check"
  cp -a "$EXP/draft-skills/ki-stack-orient" "$HOME_DIR/skills/ki-stack/ki-stack-orient"
  cp "$EXP/schematic_place.py" "$HOME_DIR/TenMark/schematic_place.py"
  cp "$EXP/schematic_place.py" "$HOME_DIR/skills/kicad/kicad-schematic/schematic_place.py"
  rm -rf "$HOME_DIR/skills/kicad/kicad-schematic/examples" "$HOME_DIR/TenMark/examples"
  for ex in regulator oscillator attenuator-filter; do
    mkdir -p "$HOME_DIR/skills/kicad/kicad-schematic/examples/$ex" "$HOME_DIR/TenMark/examples/$ex"
    cp "$EXP/examples/$ex/$ex.kicad_sch" "$HOME_DIR/skills/kicad/kicad-schematic/examples/$ex/"
    cp "$EXP/examples/$ex/crop.png" "$HOME_DIR/skills/kicad/kicad-schematic/examples/$ex/"
    cp "$EXP/examples/$ex/$ex.kicad_sch" "$HOME_DIR/TenMark/examples/$ex/"
    cp "$EXP/examples/$ex/crop.png" "$HOME_DIR/TenMark/examples/$ex/"
  done
fi
cp -a "$HOME_DIR/skills" "$HOME_DIR/profiles/eddie-ee/skills"
cp "$FIX/prompt.txt" "$OUT/prompt.txt"
if [ "$ARM" = treatment ]; then
  cp "$OUT/prompt.txt" "$OUT/prompt-base.txt"
  {
    cat "$OUT/prompt-base.txt"
    printf '\n\nPlacement helpers are in schematic_place.py in the project folder and in the kicad-schematic skill. Use them for bypass capacitors, straight ground drops, and filter spacing. Worked examples are in examples/ in the project folder and in the kicad-schematic skill under examples/.\n'
  } > "$OUT/prompt.txt"
fi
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
START=$(date +%s)
log "launching hermes"
if [ "${HO95_STUB:-0}" = "1" ]; then
  HO95_STUB_HOME="$HOME_DIR" timeout --signal=TERM --kill-after=2 "$LIMIT" "$HO95_HERMES_BIN" -z "$(cat "$OUT/prompt.txt")" > "$OUT/hermes.out" 2> "$OUT/hermes.err"
  RC=$?
else
  docker exec -u 1000:1000 -e HOME=/opt/data -e HERMES_HOME=/opt/data "$C" \
    timeout --signal=TERM --kill-after=30 "$LIMIT" \
    hermes --in /opt/data/TenMark --skills "$SKILLS" --accept-hooks --yolo \
    --usage-file /opt/data/TenMark/usage.json \
    -z "$(cat "$OUT/prompt.txt")" > "$OUT/hermes.out" 2> "$OUT/hermes.err"
  RC=$?
fi
END=$(date +%s)
kill "$GUARD" >/dev/null 2>&1 || true
ELAPSED=$((END-START))
log "hermes exit=$RC elapsed=$ELAPSED s"
echo "$RC" > "$OUT/exit_code.txt"
echo "$ELAPSED" > "$OUT/elapsed_seconds.txt"
if [ "$RC" -eq 124 ] || [ "$RC" -eq 137 ]; then echo timeout >> "$OUT/status.txt"; fi
save_db "$OUT/state.db"
mkdir -p "$OUT/project"
cp -a "$HOME_DIR/TenMark/." "$OUT/project/" 2>/dev/null || true
cp -a "$HOME_DIR/logs" "$OUT/hermes-logs" 2>/dev/null || true
# Score inside the bench, same method for control and treatment.
echo bench > "$OUT/score-method.txt"
if [ "${HO95_STUB:-0}" = "1" ]; then
  echo '{"total": 0, "stub": true, "where": "bench"}' > "$OUT/score-final.json"
else
  docker exec "$C" rm -rf /tmp/score-run /tmp/scorer-v3
  docker exec "$C" mkdir -p /tmp/scorer-v3 /tmp/score-run
  docker cp "$SCORER/." "$C:/tmp/scorer-v3/"
  docker cp "$OUT/project/." "$C:/tmp/score-run/"
  docker exec "$C" chmod -R a+rwX /tmp/scorer-v3 /tmp/score-run
  docker exec -u 1000:1000 "$C" python3 /tmp/scorer-v3/score_tenmark.py /tmp/score-run --stage S1 --out /tmp/score-run-score.json > "$OUT/score.log" 2>&1 || log "bench score failed"
  docker cp "$C:/tmp/score-run-score.json" "$OUT/score-final.json" >/dev/null 2>&1 || log "score json missing"
fi
mkdir -p "$OUT/renders"
if [ "${HO95_STUB:-0}" != "1" ] && [ -f "$OUT/project/TenMark.kicad_sch" ]; then
  "$KCLI" sch export pdf -o "$OUT/renders/schematic.pdf" "$OUT/project/TenMark.kicad_sch" > "$OUT/renders/export.log" 2>&1 || log "pdf export failed"
  pdftoppm -png -r 170 "$OUT/renders/schematic.pdf" "$OUT/renders/page" >> "$OUT/renders/export.log" 2>&1 || log "png render failed"
fi
python3 "$EXP/jason_layout_metrics.py" "$OUT/project" > "$OUT/jason-metrics.json" 2>/dev/null || true
echo done >> "$OUT/status.txt"
log "finished arm=$ARM"
