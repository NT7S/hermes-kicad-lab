# Hermes KiCad lab

Record of the KiCad harness work for Hermes on the TenMark benchmark, kept so the checks, skills, and results can be referenced and recreated.

Steps 1 and 2, and then Exp 7, have been promoted to the live eddie-ee profile. The Hermes core change in experiments/loop/hermes-change.md has not.

## Benchmark and holdout

- **TenMark** is the benchmark board used for the baseline and experiments 2, 4, 5, 6, and 7.
- **PocketBias** is the holdout, run after the TenMark validations as E6-PB1 and E7-PB1.
- **Sundial** is a larger solar beacon board (`experiments/sundial/24-sundial-solar-beacon-spec.md`), tested on the Exp 7 bench as E7-SD1.

Scores below are scorer v3 unless marked as an eye grade. The eye grade uses the 12-item sheet in `experiments/grading/grading-sheet.md`, out of 36.

## Score and eye-grade progression

| Stage | Automated score | Eye grade | Notes |
|---|---|---|---|
| Baseline, S3 | 87.0, 92.0, 86.0 (mean 88.3) | not graded on the later sheet | Hermes 1.1.0 |
| Exp 2, loop only, S3 | final 93.0, 98.0, 95.0 (mean 95.3) | not graded on the later sheet | First pass 70.5, 89.0, 86.0 |
| Exp 4, S1 | treatment 53, 57, 57 out of 60; control 53, 54, 55 | treatment 28, 32, 31 / 36 (mean 30.3); control 21, 24, 20 / 36 (mean 21.7) | Schematic stage only |
| Exp 5, S3 | 97.5, 98.0, 94.0 (mean 96.5) | 32, 32, 24 / 36 (mean 29.3) | E5-S3-3 is pass 1; the rerun was stopped by the RAM guard before a final score was written |
| Steps 1 and 2, silkscreen helper on copies | 100.0, 100.0, 97.0 | not regraded | Copies of E5-S3-1, E5-S3-2, and E5-S3-3. The remaining E5-S3-3 loss is schematic |
| Exp 6, E6-V1 TenMark validation | 100.0 | about 34/36 | Kept project-pass-1. Pass 0 scored 93.0 and hit the first-pass time limit |
| Exp 6, E6-PB1 PocketBias holdout | not a TenMark score | about 33/36 | Time limit reached. ERC, DRC, unconnected and parity all 0. One finish-check finding left: RF trace width 0.4 mm, spec 0.5 mm |
| Exp 7, E7-V1 TenMark validation | 99.0 | not eye-graded | Kept project-pass-1. ERC, DRC, unconnected and parity all 0; expanded check clean. Standard KiCad 11 symbols only, 0 ninety-degree corners. Only deduction: C1 decoupling 2.87 mm vs 2.0 mm target |
| Exp 7, E7-PB1 PocketBias holdout | not a TenMark score | not eye-graded | Time limit reached (4500 s). ERC, DRC, unconnected and parity all 0; expanded check clean. Standard KiCad 11 symbols only, 0 ninety-degree corners, no perimeter detour |
| Exp 7, E7-SD1 Sundial | not a TenMark score | not eye-graded | Time limit reached (7200 s). ERC 0, but board unrouted (60 footprints, 0 tracks, 0 vias); DRC 68, 105 unconnected, 3 parity. Custom ATtiny3226/Si5351A and power symbols used despite KiCad 11 library equivalents |

Exp 5 remaining automated deductions before the helper:

- All three runs: `NT7S` silkscreen reported clipped by the board edge, and license silkscreen missing.
- E5-S3-1: no Rev text on copper.
- E5-S3-3 pass 1: schematic overlaps, and vertical silkscreen refs C3 and C4.

The clipped `NT7S` is the drawing-sheet title-block company text, plotted left of the board. It is not a board silkscreen label. The helper clears that company field and adds `NT7S` on F.SilkS.

## Layout

```
README.md
kicad11_kit/               Native KiCad 11 IPC API (kipy) harness adapter, CLI & stdio MCP server (Exp 8)
skills/kicad-layout/       PCB layout skill (v2.0: native kipy + fastroute)
skills/kicad-schematic/    Schematic skill (v2.0: native kipy + SchematicBuilder)
checks/                    finish check, expanded check, consistency and silkscreen checks, scorer v3
helpers/                   symbol lookup helper, silkscreen helper, and the earlier KiCad helper library
experiments/baseline/      baseline series script and scores
experiments/exp2/          Exp 2 drivers
experiments/exp4/          Exp 4 drivers and layout metrics
experiments/exp5/          Exp 5 drivers
experiments/exp6/          Exp 6 drivers and the PocketBias check helper
experiments/exp7/          Exp 7 README, drivers, and PocketBias check helper
experiments/exp8/          Exp 8 kipy + kicad11 MCP bench drivers, series script, and MCP config helper
experiments/sundial/       Sundial spec, prompt, E7-SD1 driver, and check helper
experiments/loop/          design note for a go-back-and-fix loop
experiments/grading/       grading sheet and Exp 4, Exp 5, Exp 6, and Exp 7 (including Sundial) records
experiments/STEPS12-CHANGES-20261225.md
experiments/SWITCHES.md
```

## Local paths

The experiment drivers were written for the lab scratch tree `~/ho95-scratch/optimize`:

| Repo path | Lab scratch path |
|---|---|
| `experiments/exp5/driver-exp5.sh` | `experiments/exp5/driver-exp5.sh` |
| `checks/expanded_check.py` | `fixes/finish-check/expanded_check.py` |
| `checks/consistency_silk_checks.py` | `fixes/finish-check/consistency_silk_checks.py` |
| `checks/kicad_finish_check.py` | `fixes/finish-check/kicad_finish_check.py` |
| `skills/kicad-schematic/` | `experiments/exp4-schematic/v5/draft-skills/kicad-schematic/` |
| `skills/kicad-schematic/examples/` | `experiments/exp4-schematic/examples/` |
| `helpers/silk_helpers.py` | `experiments/exp3/silk_helpers.py` |

Drivers use `$HOME/ho95-scratch/optimize`, or `HO95_OPTIMIZE` where the script supports it. They are not rewritten to run from this repository layout.

KiCad 11 is required. Set `KICAD_CLI` to the KiCad 11 `kicad-cli`. KiCad 10 cannot load these KiCad 11 schematics. `schematic_place.py` also reads `KICAD11_SYMBOLS`. The example `sym-lib-table` files use `${KICAD11_SYMBOLS}`.

## Run the checks

```bash
python3 checks/expanded_check.py PROJECT --kicad-cli "$KICAD_CLI"
python3 checks/score_tenmark.py PROJECT --stage S3 --kicad-cli "$KICAD_CLI" --out score.json
python3 helpers/silk_helpers.py check PROJECT --kicad-cli "$KICAD_CLI"
python3 helpers/silk_helpers.py fix PROJECT --out NEW.kicad_pcb --kicad-cli "$KICAD_CLI"
```

`silk_helpers.py fix` writes a new board and refuses to overwrite the input. Run DRC afterwards.

## Current status

Exp 6 finished on Dec 25, 2026. The TenMark validation E6-V1 scored 100.0. The PocketBias holdout E6-PB1 reached the time limit with ERC, DRC, unconnected and parity all 0, and one remaining finish-check finding: RF trace width 0.4 mm against the 0.5 mm spec. Steps 1 and 2 were promoted to live eddie-ee on Dec 25, 2026, at about 10:30 PM PT, after a backup and an idle restart of the live Hermes container. The Hermes core change described in experiments/loop/hermes-change.md was not promoted.

Exp 7 ran on Dec 25–26, 2026. E7-V1 scored 99.0 with ERC, DRC, unconnected, parity, and the expanded check all clean, standard KiCad 11 symbols only, and 0 ninety-degree corners (the only deduction was C1 decoupling at 2.87 mm vs 2.0 mm). E7-PB1 reached its 4500 s time limit with ERC, DRC, unconnected, parity, and the expanded check all clean, standard KiCad 11 symbols only, 0 ninety-degree corners, and no perimeter detour. Exp 7 was promoted to live eddie-ee on Dec 26, 2026, at about 6:58 AM PT, after a backup of the live kicad skills to ~/ho95-scratch/optimize/backups/live-eddie-20261226-065836/kicad. The promoted files were kicad-schematic/SKILL.md, kicad-layout/SKILL.md, helpers/consistency_silk_checks.py, helpers/expanded_check.py, and the new helpers/symbol_helpers.py, taken from Exp 7 commit cdf81c0. kicad_finish_check.py and silk_helpers.py did not change in Exp 7 and were left as they were. Inside the live Hermes container all five helper modules imported, and symbol_helpers.py search USB found the KiCad 11 symbol library at /opt/data/tools/kicad-11.0.0-rc1/squashfs-root/share/kicad/symbols, the same path the bench used. The live gateway reported no active work, and the live Hermes container was restarted once at 6:59 AM PT and came back running. The Hermes core change was not promoted.

E7-SD1 (Sundial) ran on the Exp 7 bench on Dec 26, 2026, from 7:21 AM to 9:24 AM PT and stopped at the 7200 s time limit. Pass 0 hit the tool-calling iteration limit after 3054 s with ERC 0 and the PCB placed but unrouted; pass 1 resumed and spent the remaining time on schematic wiring, leaving the board unrouted (60 footprints, 2 zones, 0 tracks, 0 vias; DRC 68, 105 unconnected, 3 parity). Live eddie-ee and ~/.hermes/Sundial were not changed.
