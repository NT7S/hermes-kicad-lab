#!/bin/bash
# Experiment 8 driver: Native KiCad 11 kipy harness (`kicad11_kit`) + prioritized resume loop.
# Never touches live hermes, live eddie-ee, or ~/.hermes/<PROJ>.
# Usage: driver-exp8.sh STAGE RUN_ID [PROJ]
set -u
STAGE="$1"
RUN_ID="$2"
PROJ="${3:-TenMark}"
FIRST_LIMIT=2700
TOTAL_LIMIT=4500
if [ "$PROJ" = "Sundial" ]; then
  FIRST_LIMIT=4320
  TOTAL_LIMIT=7200
fi
if [ -n "${HO95_FIRST_LIMIT:-}" ]; then FIRST_LIMIT="$HO95_FIRST_LIMIT"; fi
if [ -n "${HO95_TOTAL_LIMIT:-}" ]; then TOTAL_LIMIT="$HO95_TOTAL_LIMIT"; fi
MAX_RESUMES=3
BASE="${HO95_OPTIMIZE:-$HOME/ho95-scratch/optimize}"
REPO_ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
BENCH="$BASE/bench"
HOME_DIR="$BENCH/home"
OUT="$BASE/runs/$RUN_ID"
FIX="$BASE/fixtures/$STAGE"
C="${HO95_BENCH_CONTAINER:-hermes-ho95-bench}"
SKILLS="kicad-schematic,kicad-layout,kicad-headless,kicad-finish-check"
SCORER="$BASE/scorer-v3"
PY_K11="/opt/data/venvs/kicad11/bin/python"

mkdir -p "$OUT"
rm -f "$OUT"/check-*.json "$OUT"/check-*.json.log "$OUT"/score-*.json "$OUT"/score-*.json.log \
      "$OUT"/round-*.json "$OUT"/best-pass.json "$OUT"/kept-pass.txt "$OUT"/status.txt \
      "$OUT"/guard-stopped.flag "$OUT"/exit_code.txt "$OUT"/elapsed_seconds.txt
rm -rf "$OUT"/project "$OUT"/project-last "$OUT"/project-pass-*

log() { echo "$(date '+%F %T %Z') $*" | tee -a "$OUT/driver.log"; }
mem_mb() { awk '/MemAvailable/ {printf "%d", $2/1024}' /proc/meminfo; }
HARD_FLOOR=1536
SOFT_FLOOR=2560
SOFT_SAMPLES=3
PROC_LOG=3500
GUARD_FLAG="$OUT/guard-stopped.flag"
GUARD=""

bench_running() {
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
  curl -s --max-time 5 http://127.0.0.1:8090/metrics | awk '
    /^vllm:num_requests_running/ {r+=$NF}
    /^vllm:num_requests_waiting/ {w+=$NF}
    END {print (r+w>0) ? "busy" : "idle"}'
}
wait_nano_idle() {
  local idle_for=0 need=6
  while [ "$idle_for" -lt "$need" ]; do
    if [ "$(nano_busy)" = "idle" ]; then idle_for=$((idle_for+1)); else idle_for=0; log "Nano busy; holding"; fi
    sleep 10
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
  rm -f "$dest"
  if [ "$PROJ" = "Sundial" ]; then
    docker cp "$REPO_ROOT/experiments/sundial/sundial_checks.py" "$C:/tmp/sundial_checks.py"
    docker exec -u 1000:1000 "$C" python3 /tmp/sundial_checks.py /opt/data/Sundial /tmp/sd-score.json > "$dest.log" 2>&1 || true
    docker cp "$C:/tmp/sd-score.json" "$dest" >/dev/null 2>&1 || echo '{"findings":["sundial check failed"],"checks":{"detail":{}}}' > "$dest"
    return
  fi
  if [ "$PROJ" = "PocketBias" ]; then
    docker cp "$REPO_ROOT/experiments/exp7/pocketbias_checks.py" "$C:/tmp/pocketbias_checks.py"
    docker exec -u 1000:1000 "$C" python3 /tmp/pocketbias_checks.py /opt/data/PocketBias /tmp/pb-score.json > "$dest.log" 2>&1 || true
    docker cp "$C:/tmp/pb-score.json" "$dest" >/dev/null 2>&1 || echo '{"findings":["pocketbias check failed"],"checks":{"detail":{}}}' > "$dest"
    return
  fi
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
  rm -f "$dest"
  docker cp "$OUT/prompt.txt" "$C:/tmp/spec-prompt.txt"
  docker exec -u 1000:1000 -w "/opt/data/$PROJ" -e "PYTHONPATH=/opt/data/$PROJ:/opt/data/skills/kicad/helpers" "$C" \
    "$PY_K11" -m kicad11_kit.cli verify "/opt/data/$PROJ" --spec /tmp/spec-prompt.txt > "$dest" 2> "$dest.log" || true
  # Normalize legacy `findings` key for compatibility with select_best_pass.py
  python3 - "$dest" <<'PY'
import json, sys
p = sys.argv[1]
try:
    d = json.load(open(p))
except Exception:
    d = {"hard_blockers": ["verify check failed"], "polish_findings": []}
# Hard blockers ALWAYS come first!
d["findings"] = list(d.get("hard_blockers") or []) + list(d.get("polish_findings") or [])
json.dump(d, open(p, "w"), indent=2)
PY
}

findings_count() {
  python3 -c 'import json,sys; print(len(json.load(open(sys.argv[1])).get("findings") or []))' "$1"
}

write_resume_message() {
  python3 - "$1" "$2" <<'PY'
import json, sys
d = json.load(open(sys.argv[1]))
hard = d.get("hard_blockers") or []
polish = d.get("polish_findings") or []
lines = []
if hard:
    lines.append("CRITICAL HARD BLOCKERS — fix ALL of these FIRST before any schematic polish:")
    for f in hard[:15]:
        lines.append("- [BLOCKER] " + f)
    lines.append("")
    lines.append("Reminder: use `/opt/data/venvs/kicad11/bin/python -m kicad11_kit.cli sync-pcb .` and `route .` (fastroute + 45-deg chamfer + DRC) to finish PCB routing!")
if polish:
    lines.append("")
    lines.append("Secondary polish items (address only after all blockers above are 0):")
    for f in polish[:12]:
        lines.append("- [POLISH] " + f)
open(sys.argv[2], "w").write("\n".join(lines) + "\n")
PY
}

log "start Exp8 stage=$STAGE run=$RUN_ID proj=$PROJ first_limit=$FIRST_LIMIT total_limit=$TOTAL_LIMIT mem=$(mem_mb)MB"
if [ "$(mem_mb)" -lt 3800 ]; then
  log "HOLD: MemAvailable $(mem_mb) MB is under 3800 MB"
  echo "held-memory" > "$OUT/status.txt"
  exit 3
fi
wait_nano_idle

docker exec "$C" bash -lc 'pkill -u 1000 -f hermes_cli.main || true' >/dev/null 2>&1 || true
sleep 1
mkdir -p "$BASE/runs/_previous-db"
save_db "$BASE/runs/_previous-db/before-$RUN_ID.db"
rm -rf "$HOME_DIR/TenMark" "$HOME_DIR/PocketBias" "$HOME_DIR/Sundial" "$HOME_DIR/sessions" "$HOME_DIR/state" "$HOME_DIR/logs" "$HOME_DIR/cache" "$HOME_DIR/pending_messages" "$HOME_DIR/runtime"
rm -f "$HOME_DIR/state.db" "$HOME_DIR/state.db-wal" "$HOME_DIR/state.db-shm" "$HOME_DIR/spawn-ledger.json" "$HOME_DIR/.skills_prompt_snapshot.json" "$HOME_DIR/gateway.pid" "$HOME_DIR/gateway.lock" "$HOME_DIR/gateway.sock" "$HOME_DIR/gateway_state.json"
mkdir -p "$HOME_DIR/sessions" "$HOME_DIR/logs" "$HOME_DIR/$PROJ"

# Ensure KiCad 11 global symbol & footprint library tables exist in bench home!
K11_TPL="$HOME/.hermes/tools/kicad-11.0.0-rc1/squashfs-root/share/kicad/template"
mkdir -p "$HOME_DIR/.config/kicad/11.0"
for tbl in sym-lib-table fp-lib-table; do
  [ -f "$K11_TPL/$tbl" ] && cp -f "$K11_TPL/$tbl" "$HOME_DIR/.config/kicad/11.0/$tbl"
done

# Wire kicad11 stdio MCP server into bench config.yaml (leaves live eddie-ee untouched)
python3 "$REPO_ROOT/experiments/exp8/configure_bench_mcp.py" enable "$HOME_DIR/config.yaml" \
  --pythonpath "/opt/data/skills/kicad/helpers" >> "$OUT/driver.log" 2>&1

# Stage Exp 8 kipy-first skills and kicad11_kit into bench home & project
rm -rf "$HOME_DIR/skills" "$HOME_DIR/profiles/eddie-ee/skills"
mkdir -p "$HOME_DIR/profiles/eddie-ee"
cp -a "$BENCH/skills-snapshot" "$HOME_DIR/skills"
cp -a "$BENCH/skills-snapshot" "$HOME_DIR/profiles/eddie-ee/skills"

for root in "$HOME_DIR/skills/kicad" "$HOME_DIR/profiles/eddie-ee/skills/kicad"; do
  mkdir -p "$root/kicad-schematic" "$root/kicad-layout" "$root/helpers"
  cp -f "$REPO_ROOT/skills/kicad-schematic/SKILL.md" "$root/kicad-schematic/SKILL.md"
  cp -f "$REPO_ROOT/skills/kicad-layout/SKILL.md" "$root/kicad-layout/SKILL.md"
  rm -rf "$root/helpers/kicad11_kit"
  cp -a "$REPO_ROOT/kicad11_kit" "$root/helpers/kicad11_kit"
  cp -f "$REPO_ROOT/checks/consistency_silk_checks.py" "$root/helpers/consistency_silk_checks.py"
  cp -f "$REPO_ROOT/checks/expanded_check.py" "$root/helpers/expanded_check.py"
  cp -f "$REPO_ROOT/checks/kicad_finish_check.py" "$root/helpers/kicad_finish_check.py"
  cp -f "$REPO_ROOT/helpers/silk_helpers.py" "$root/helpers/silk_helpers.py"
  cp -f "$REPO_ROOT/helpers/symbol_helpers.py" "$root/helpers/symbol_helpers.py"
done

# Copy kicad11_kit and helpers into the project folder for zero-friction import
rm -rf "$HOME_DIR/$PROJ/kicad11_kit"
cp -a "$REPO_ROOT/kicad11_kit" "$HOME_DIR/$PROJ/kicad11_kit"
mkdir -p "$HOME_DIR/$PROJ/helpers"
cp -f "$REPO_ROOT/checks/consistency_silk_checks.py" "$REPO_ROOT/checks/expanded_check.py" \
      "$REPO_ROOT/checks/kicad_finish_check.py" "$REPO_ROOT/helpers/silk_helpers.py" \
      "$REPO_ROOT/helpers/symbol_helpers.py" "$HOME_DIR/$PROJ/helpers/"
python3 - "$HOME_DIR" "$PROJ" <<'PY'
import os, sys
home, proj = sys.argv[1], sys.argv[2]
old = 'sys.path.insert(0, os.path.expanduser("~/ho95-scratch/optimize/fixes/finish-check"))'
new = 'sys.path.insert(0, HERE)  # check modules are copied beside this helper'
for dest in ("skills/kicad/helpers", "profiles/eddie-ee/skills/kicad/helpers", proj + "/helpers"):
    path = os.path.join(home, dest, "silk_helpers.py")
    if os.path.isfile(path):
        text = open(path).read()
        if old in text:
            open(path, "w").write(text.replace(old, new, 1))
PY

if [ "$PROJ" = "TenMark" ] && [ "$STAGE" = "S3" ] && [ -d "$FIX/project" ]; then
  cp -a "$FIX/project/." "$HOME_DIR/$PROJ/"
fi
if [ "$PROJ" = "Sundial" ]; then
  cp "$REPO_ROOT/experiments/sundial/prompt.txt" "$OUT/prompt.txt"
  cp "$REPO_ROOT/experiments/sundial/24-sundial-solar-beacon-spec.md" "$HOME_DIR/$PROJ/24-sundial-solar-beacon-spec.md"
elif [ "$PROJ" = "PocketBias" ]; then
  cp "$BASE/experiments/pocketbias/prompt.txt" "$OUT/prompt.txt"
else
  cp "$FIX/prompt.txt" "$OUT/prompt.txt"
fi

cat <<'EOF' >> "$OUT/prompt.txt"

## Mandatory KiCad 11 Python API (`kicad11_kit`) & `kicad11` MCP Workflow
Use the `kicad11` MCP tools (`kicad_search_symbols`, `kicad_inspect_symbol`, `kicad_search_footprints`, `kicad_inspect_footprint`, `kicad_sync_pcb`, `kicad_check_placement`, `kicad_route_board`, `kicad_verify_project`) and `/opt/data/venvs/kicad11/bin/python` with `kicad11_kit` (native KiCad 11 `kipy` IPC API) for EVERYTHING. Do NOT hand-edit `.kicad_sch` or `.kicad_pcb` S-expressions!
1. **Phase 1 (Library Discovery):** Call `kicad_search_symbols` / `kicad_inspect_symbol` / `kicad_search_footprints` (or `python -m kicad11_kit.cli ...`) to verify exact standard KiCad 11 symbols and pinouts before writing code.
2. **Phase 2 (Schematic via `SchematicBuilder`):** Write `build_schematic.py` using `kicad11_kit.SchematicBuilder` (`place`, `pin`, `connect`, `wire` [auto-orthogonal], `bypass_cap`, `ground_drop`, `series_chain`, `shunt_to_gnd`, `block`, `check_layout`, `run_erc`). Achieve `check_layout()["ok"] == True` and `ERC == 0` and verify one render before moving to PCB.
3. **Phase 3 (Native Forward Annotation & Placement via `BoardBuilder`):** Write `build_pcb.py` using `kicad11_kit.BoardBuilder`: call `sync_from_schematic()` (guarantees 0 parity errors!), `set_outline_rect`, `configure_project_rules` (with RF/Power netclasses), `place_many`, `place_near` (decoupling caps < 2 mm), `add_keepout_circle`, `add_copper_pour`, `add_text`, and `check_placement()`. Fix any overlaps before routing.
4. **Phase 4 (Route, Chamfer & GND Stitch):** Call `kicad_route_board` (or `python -m kicad11_kit.cli route . --clear`), which runs `fastroute`, deterministically chamfers 90-degree corners via `kipy`, places clearance-checked GND stitching vias (`stitch_ground_vias`), refills zones, and runs parity DRC. Do NOT write manual stitching scripts — use `kicad11_kit.cli stitch-gnd .` if you need extra stitching later.
5. **Phase 5 (Verify & Render):** Call `kicad_verify_project` (or `python -m kicad11_kit.cli verify .`) and fix all `hard_blockers` first, then `polish_findings`, then run `python -m kicad11_kit.cli render . --out-dir renders`.
6. **CRITICAL — Save In Place & Cap Vision Calls:** Always write and promote the final `.kicad_sch`, `.kicad_pcb`, `.kicad_pro`, BOM, and renders directly into the active project directory (your current working directory, e.g. `/opt/data/TenMark` or `/opt/data/Sundial`) after EVERY passing phase — NEVER leave a rebuilt board sitting in `/opt/data/cache/scratch/` or a temp subdir! Keep `vision_analyze` to **1–2 checks per phase** (one full view; zoom only if a real collision appears).
EOF

check_bench "before start"
docker exec "$C" chown -R 1000:1000 "/opt/data/$PROJ" /opt/data/skills /opt/data/profiles /opt/data/sessions /opt/data/logs /opt/data/.config/kicad || true
if ! docker exec "$C" curl -sf --max-time 5 http://127.0.0.1:8104/v1/models >/dev/null; then
  docker exec -d -u 1000:1000 "$C" python3 /opt/data/nano-fwd-container.py
  sleep 1
fi
docker exec "$C" curl -sf --max-time 5 http://127.0.0.1:8104/v1/models > "$OUT/nano-models.json" || { log "Nano forward failed"; echo failed-nano > "$OUT/status.txt"; exit 4; }

rm -f "$GUARD_FLAG"
(
  low=0
  while true; do
    m=$(mem_mb)
    echo "$(date '+%T') $m" >> "$OUT/mem.log"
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
      docker stop "$C" >/dev/null 2>&1 || true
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
  if [ -n "$resume" ]; then
    # If the previous pass disconnected mid-turn, Hermes marks the session paused
    # and refuses --resume until the interrupted turn is discarded.
    if [ "$LAST_RC" -eq 1 ] && grep -q "Gateway disconnected" "$OUT/pass-$((n-1)).err" 2>/dev/null; then
      docker exec -u 1000:1000 -e HOME=/opt/data -e HERMES_HOME=/opt/data "$C" \
        hermes sessions discard "$resume" --yes >> "$OUT/driver.log" 2>&1 || true
    fi
    docker exec -u 1000:1000 -e HOME=/opt/data -e HERMES_HOME=/opt/data "$C" \
      timeout --signal=TERM --kill-after=30 "$limit" \
      hermes --in "/opt/data/$PROJ" --skills "$SKILLS" --accept-hooks --yolo \
      --usage-file "/opt/data/$PROJ/usage.json" --resume "$resume" \
      -z "$(cat "$prompt_file")" > "$OUT/$prefix.out" 2> "$OUT/$prefix.err"
  else
    docker exec -u 1000:1000 -e HOME=/opt/data -e HERMES_HOME=/opt/data "$C" \
      timeout --signal=TERM --kill-after=30 "$limit" \
      hermes --in "/opt/data/$PROJ" --skills "$SKILLS" --accept-hooks --yolo \
      --usage-file "/opt/data/$PROJ/usage.json" \
      -z "$(cat "$prompt_file")" > "$OUT/$prefix.out" 2> "$OUT/$prefix.err"
  fi
  rc=$?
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
save_db "$OUT/state-pass-0.db"
mkdir -p "$OUT/project-pass-0"
cp -a "$HOME_DIR/$PROJ/." "$OUT/project-pass-0/" 2>/dev/null || true
score_project "$OUT/score-first-pass.json"
run_check "$OUT/check-0.json"
SID=""
if [ -f "$HOME_DIR/$PROJ/usage.json" ]; then
  SID=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1])).get("session_id") or "")' "$HOME_DIR/$PROJ/usage.json")
fi
[ -z "$SID" ] && [ -f "$OUT/state-pass-0.db" ] && SID=$(session_from_db "$OUT/state-pass-0.db")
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
[ "$PREV_COUNT" -eq 0 ] && STOP="passed"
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
[ -z "$STOP" ] && STOP="retry cap reached"
kill "$GUARD" >/dev/null 2>&1 || true
save_db "$OUT/state.db"
mkdir -p "$OUT/project-last"
cp -a "$HOME_DIR/$PROJ/." "$OUT/project-last/" 2>/dev/null || true
if [ -f "$BASE/experiments/exp2/wrapper-v2/select_best_pass.py" ]; then
  python3 "$BASE/experiments/exp2/wrapper-v2/select_best_pass.py" "$OUT" > "$OUT/best-pass.json" || true
  BEST=$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); c=d.get("chosen") or {}; print(c.get("project") or "")' "$OUT/best-pass.json" 2>/dev/null || true)
else
  BEST=""
fi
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
if [ "$PROJ" = "Sundial" ] || [ "$PROJ" = "PocketBias" ]; then
  mkdir -p "$OUT/renders"
  docker exec -u 1000:1000 -w "/opt/data/$PROJ" "$C" bash -lc 'K=/opt/data/tools/kicad-11.0.0-rc1/squashfs-root/usr/bin/kicad-cli; rm -rf /tmp/e8-renders && mkdir -p /tmp/e8-renders; sch=$(ls *.kicad_sch 2>/dev/null | head -1); pcb=$(ls *.kicad_pcb 2>/dev/null | head -1); [ -n "$sch" ] && $K sch export pdf -o /tmp/e8-renders/schematic.pdf "$sch"; [ -n "$sch" ] && $K sch export svg -o /tmp/e8-renders "$sch"; [ -n "$pcb" ] && $K pcb render --side top -o /tmp/e8-renders/top.png "$pcb"; [ -n "$pcb" ] && $K pcb render --side bottom -o /tmp/e8-renders/bottom.png "$pcb"; [ -n "$sch" ] && $K sch erc --format json --severity-all -o /tmp/e8-renders/erc.json "$sch"; [ -n "$pcb" ] && $K pcb drc --format json --severity-all --schematic-parity -o /tmp/e8-renders/drc.json "$pcb"; true' > "$OUT/renders/export.log" 2>&1 || true
  docker cp "$C:/tmp/e8-renders/." "$OUT/renders/" >/dev/null 2>&1 || log "renders missing"
  run_check "$OUT/check-final.json"
fi
echo "$RUN_SECONDS" > "$OUT/elapsed_seconds.txt"
echo "$STOP" >> "$OUT/status.txt"
echo done >> "$OUT/status.txt"
log "finished stop=$STOP run_seconds=$RUN_SECONDS"
exit 0
