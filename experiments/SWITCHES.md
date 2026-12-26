# How to switch experiments on and off in the bench

Do this only after the baseline series ends. Do not edit live Eddie.

Bench home: ~/ho95-scratch/optimize/bench/home (mounted at /opt/data).
Bench config: ~/ho95-scratch/optimize/bench/home/config.yaml
Plugins load only if listed in plugins.enabled.

## Experiment 1
On:
- Set auxiliary.vision.reasoning_effort to low. The prepared fragment is exp1/vision-low.yaml.
- Copy exp1/plugin/ho95-vision-serial to bench home plugins/ho95-vision-serial and add ho95-vision-serial to plugins.enabled.
Off:
- Set auxiliary.vision.reasoning_effort back to none.
- Remove ho95-vision-serial from plugins.enabled.

Probe, not run: exp1/probe.sh. It refuses to start while baseline-series.sh is running.

## Experiment 2
On:
- Copy exp2/expanded_check.py and exp2/kicad_finish_check.py into a bench path that is not the scorer, for example /opt/data/experiments/exp2/.
- Copy exp2/plugin/ho95-pre-verify to bench home plugins/ho95-pre-verify.
- Add ho95-pre-verify to plugins.enabled.
- Keep --accept-hooks on the hermes command.
- Optional: set HO95_SPEC to the stage prompt so spec numbers are read from it.
- Set agent.max_verify_nudges to 3 if it is not already the default.
Off:
- Remove ho95-pre-verify from plugins.enabled.

## Experiment 3
On:
- Copy exp3/kicad_helpers.py to bench home skills/kicad/helpers/kicad_helpers.py.
- Add exp3/STOP-WHEN-STUCK.md to the bench prompt.
Off:
- Remove the helper copy and use the unchanged prompt.

## Fixes prepared Dec 24, about 5:30 PM PT

These are not switched on. The running baseline still uses the original scorer in `~/ho95-scratch/optimize/scorer/`.

### Scorer v2
Folder: `~/ho95-scratch/optimize/scorer-v2/`.
After the series ends, score saved runs with:
`python3 ~/ho95-scratch/optimize/scorer-v2/rescore_saved_runs.py --out-dir OUT RUN_DIR ...`
Do not replace the series scorer while the series is running.

### Finish check v2
Folder: `~/ho95-scratch/optimize/fixes/finish-check/expanded_check.py`.
To use it for experiment 2, copy this file instead of `exp2/expanded_check.py`, together with `kicad_finish_check.py`.

### Horizontal silk helper v2
Folder: `~/ho95-scratch/optimize/fixes/silk/kicad_helpers.py`.
It rotates vertical silkscreen references to 0 and moves a colliding reference to a nearby spot that KiCad DRC accepts for silkscreen against pads, other silkscreen, and the board edge.
For experiment 3, copy this helper instead of `exp3/kicad_helpers.py`.

### Hook limit
`pre_verify` runs at the end of a turn only if that turn recorded a landed `write_file` or `patch`. A turn that edits KiCad files only through terminal scripts does not trigger it. Top-level `-z` uses the gateway conversation loop, which does call the stop gates, so `-z` is not the blocker. The plugin must be listed in `plugins.enabled`.
Smallest alternative for script-only edits: after `hermes -z` exits, run the expanded check on the project. If it reports findings, resume that session with the findings, at most 3 times. This wrapper is proposed, not built.

## Experiment 2 wrapper (bench only, not switched on)

Script: `experiments/exp2/wrapper/finish_wrapper.py`.
After the baseline series ends, run it instead of a bare `hermes -z`.
It calls the agent, runs finish-check v2, and if findings remain, resumes with `hermes --resume SESSION_ID -z "..."`, at most 3 times.
Hermes 1.1.0 top-level `-z` goes through `launch_gateway_chat` to `run_gateway_chat`, which resumes when `--resume` is set, using the oneshot prompt as the next user message. Session id is in the usage file.
Stop early if a round does not reduce the finding count. The whole loop shares the stage time limit.
Stub tests: pass first time; fixed on the first resume; never cleared (stopped after progress then no progress); no progress; time limit.

Live chats: `post_tool_call` sees terminal calls but is an observer and cannot continue the turn. `pre_verify` can continue the turn, but only when `_turn_file_mutation_paths` is non-empty, and only `write_file` and `patch` fill that set. No plugin hook both sees terminal edits and can mark the turn as edited. The smallest live equivalent would be a core change that records terminal or execute_code edits of KiCad files in that set. Not built.


## Experiment 2 run script, Dec 24 about 9:00 PM PT

Not launched. Do not start this until the baseline series has ended and the other helper has rebuilt hermes-ho95-bench on Hermes 1.1.1.

Scripts, separate from driver.sh:

- ~/ho95-scratch/optimize/experiments/exp2/driver-exp2.sh
- ~/ho95-scratch/optimize/experiments/exp2/exp2-series.sh

The series runs S3 three times as E2-S3-1, E2-S3-2 and E2-S3-3. It uses the container name hermes-ho95-bench, or HO95_BENCH_CONTAINER if set. It does not use the 1.1.0 image digest or a container id.

Same S3 fixture, prompt, skills, memory guard, Nano-idle wait, session database copy and scorer v3 as the baseline. The start hold is MemAvailable under 3800 MB.

First pass is capped at 2700 s. The whole loop is capped at 4500 s of run time. Nano-idle waits between passes are not counted as run time. At most 3 resumes. A timed-out first pass is still resumed if time remains and a session id is available. The session id comes from usage.json, or from state.db if the timeout left no usage file.

Each run saves score-first-pass.json before any resume, then score-pass-N.json after each resume, then score-final.json. The series writes runs/exp2-first-pass-summary.json with first_pass_score kept separate from final_score. Those first-pass scores are the 1.1.1 baseline.

Launch, only after the baseline series has ended and the bench has been rebuilt on 1.1.1:

```bash
cd ~/ho95-scratch/optimize
nohup experiments/exp2/exp2-series.sh > runs/exp2-series.nohup 2>&1 &
```

The series refuses to start while baseline-series.sh or optimize/driver.sh is running.

Expected duration, from measured S3 baseline times on 1.1.0: 2394 s, 2700 s and 2283 s, average 2459 s. Three first passes at that average are about 2 hours 3 minutes. The loop cap is 4500 s per run, so three runs are at most 3 hours 45 minutes of run time, plus Nano-idle waits of at least 60 s before each run and before each resume. Resume time on 1.1.1 has not been measured.

Undo:

- Stop the series and its driver: pkill -f exp2-series.sh; pkill -f driver-exp2.sh
- Do not delete the E2 run folders.
- The script does not enable the ho95-pre-verify plugin. If that plugin was enabled separately, remove ho95-pre-verify from plugins.enabled in the bench config.
- Do not remove or rebuild hermes-ho95-bench as part of this undo.

Stub dry-run, outside the bench, is in experiments/exp2/dryrun. It did not write the bench home.
