# Steps 1 and 2, 25 Dec 2026

Bench scratch only. Live eddie-ee and live Hermes were not changed. No bench run was launched.
Archived E5-S3-1, E5-S3-2 and E5-S3-3 projects were read only. Helper fixes were applied to copies under steps12-silk-test/.

## Created

- fixes/finish-check/consistency_silk_checks.py
- experiments/exp3/silk_helpers.py
- fixes/finish-check/silk_helpers.py (same file as experiments/exp3/silk_helpers.py)
- experiments/exp4-schematic/examples/regulator/NOTES.md
- experiments/exp4-schematic/examples/oscillator/NOTES.md
- experiments/exp4-schematic/examples/attenuator-filter/NOTES.md
- STEPS12-CHANGES-20261225.md

## Modified

- fixes/finish-check/expanded_check.py
- experiments/exp4-schematic/v5/draft-skills/kicad-schematic/SKILL.md
- experiments/exp5/driver-exp5.sh (copies the new check module and the example notes into the bench container and home)

## Backups

- fixes/finish-check/expanded_check.py.bak-before-consistency-20261225-172919
- experiments/exp4-schematic/v5/draft-skills/kicad-schematic/SKILL.md.bak-before-consistency-20261225-172919
- experiments/exp5/driver-exp5.sh.bak-before-consistency-20261225
- experiments/exp3/silk_helpers.py.bak-before-transform-20261225
- experiments/exp3/silk_helpers.py.bak-before-titleblock-20261225

## Detection on the archived runs

E5-S3-1: silkscreen clipped NT7S, missing license, no Rev on copper. No schematic consistency findings.
E5-S3-2: silkscreen clipped NT7S, missing license. No schematic consistency findings.
E5-S3-3 project-pass-1: vertical silkscreen C3 and C4, clipped NT7S, missing license, bypass C1 and C2 15.2 mm below U1, C3 20.3 mm below U2, C4 20.3 mm below U3, series median 49.53 mm, VBUS J1 to C1/U1 joined only by labels or power symbols.

## Helper on copies

After silk_helpers.py fix, scorer v3 totals: E5-S3-1 97.5 to 100.0, E5-S3-2 98.0 to 100.0, E5-S3-3 94.0 to 97.0. The remaining E5-S3-3 loss is schematic. DRC on each fixed copy: 0 violations, 0 unconnected.

The clipped NT7S is the drawing-sheet title-block company text, plotted left of the board. The helper clears that company field and adds NT7S on F.SilkS.
