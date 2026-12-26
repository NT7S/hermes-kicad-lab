# Experiment 5 visual grades, E5-S3-1 and E5-S3-2

Graded by eye on Dec 25, 2026, from the final kept project (project-pass-1 in both runs), rendered with KiCad 11 kicad-cli to PDF, SVG and PNG. Renders are in e5/E5-S3-1 and e5/E5-S3-2, with crops. Same sheet as grading-sheet.md and the same strictness as e4/grades.md. Not blind.

| Run | Sheets | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | Old /24 | 9 | 10 | 11 | 12 | New /36 | Scorer v3 final |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| E5-S3-1 | 1 | 2 | 3 | 3 | 3 | 2 | 2 | 2 | 3 | 20 | 3 | 3 | 3 | 3 | 32 | 97.5 |
| E5-S3-2 | 1 | 2 | 3 | 3 | 3 | 2 | 2 | 2 | 3 | 20 | 3 | 3 | 3 | 3 | 32 | 98.0 |

## E5-S3-1
1. 2. Clear one-sheet plan, but in POWER / USB the CC1 resistor R1 is drawn horizontally and sits on top of the CC1 wire, and the text "CC1" runs into R1.
2. 3. Three titled blocks, one function each.
3. 3. Connections inside blocks are drawn wires. RF_IN is a label between the oscillator block and the filter block, which is allowed.
4. 3. C1 and C2 hang off the VIN and VOUT wires beside U1. C3 and C4 sit beside U2 and U3 on the supply wire.
5. 2. Supplies up, grounds down, but R1 is horizontal where a CC pull-down is normally vertical, and its label collides.
6. 2. The filter is compact, but the power and oscillator blocks have large empty lower areas, and the lower right of the sheet is empty.
7. 2. Left to right within each block, but the oscillator output leaves by the RF_IN label and the filter is on the row below.
8. 3. Series parts horizontal, shunt parts vertical.
9. 3. All bypass capacitors are vertical with ground at the bottom (metrics: 0 of 7 ground-above-supply).
10. 3. U1, U2 and U3 grounds drop straight down. The only sideways grounds are the three J1 USB grounds sharing one symbol.
11. 3. Compact filter, median series spacing 17.78 mm, same as the approved example. The 35.56 mm R4-R6 gap has the series capacitor C5 between them.
12. 3. One sheet.

## E5-S3-2
1. 2. Clean one-sheet plan with tidy vertical CC resistors, but the LED branch steps down in a jog and the power block is tall.
2. 3. Three titled blocks, one function each. The mounting holes are a small group at the lower left.
3. 3. Connections inside blocks are drawn wires. RF_IN is a label between blocks.
4. 3. C1 on VIN and C2 on VOUT beside U1, C3 beside U2, C4 beside U3, all on the supply wires.
5. 2. Supplies up and grounds down. The LED feed runs from a +3V3 symbol up through R3 and then steps down to D1, which is less direct than usual.
6. 2. Blocks are reasonable, but the oscillator block is wide with empty space, and the lower part of the sheet is mostly empty.
7. 2. Left to right within blocks, but the oscillator output drops to TP3 and continues by the RF_IN label to the filter below.
8. 3. Series horizontal, shunts vertical.
9. 3. Bypass capacitors vertical, ground down (metrics: 0 of 7).
10. 3. U1, U2 and U3 grounds straight. Sideways grounds are only the shared J1 grounds.
11. 3. Compact filter, median series spacing 17.78 mm.
12. 3. One sheet.

## Automated score-final.json

| Run | First pass | Final | Circuit /25 | Schematic /25 | PCB /25 | Checks /15 | Finish /10 |
|---|---:|---:|---:|---:|---:|---:|---:|
| E5-S3-1 | 91.0 | 97.5 | 25.0 | 25.0 | 22.5 | 15.0 | 10.0 |
| E5-S3-2 | 89.0 | 98.0 | 25.0 | 25.0 | 23.0 | 15.0 | 10.0 |

- Both: circuit 30 components, 14 nets, all golden nets matched. Schematic: no faults detected, 1 page.
- Both checks: ERC 0, DRC 0, unconnected 0, parity 0, exclusions 0 (ERC ignored 4, DRC ignored 5).
- E5-S3-1 PCB deductions: silkscreen text NT7S clipped by board edge, license silkscreen missing, no Rev text on copper.
- E5-S3-2 PCB deductions: silkscreen text NT7S clipped by board edge, license silkscreen missing.
- Both finish checks: PASS, 0 failures, 2 warnings (BlockFill, heuristic).


## E5-S3-3 (pass 1, project-pass-1)

The rerun of E5-S3-3 was stopped by the RAM guard at 4:07:55 PM PT, 78 s into resume 2. The guard's process log shows rustc processes in session-c11361 at that time. The run never reached its best-pass step, so there is no kept-pass.txt, best-pass.json or score-final.json. Pass 1 finished cleanly at 4:05:28 PM PT with 94.0 and is graded here, as asked. Pass 0 scored 89.0.

| Run | Sheets | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | Old /24 | 9 | 10 | 11 | 12 | New /36 | Scorer v3 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| E5-S3-3 pass 1 | 1 | 1 | 2 | 1 | 1 | 2 | 1 | 2 | 3 | 13 | 3 | 3 | 2 | 3 | 24 | 94.0 |

1. 1. Blocks are readable, but the power block is broken up: VBUS from J1 ends in a VBUS symbol and U1 VIN starts from its own VBUS flag, and the LED branch sits apart at the bottom right.
2. 2. Three titled blocks, but the power block mixes the LED and test points loosely at the bottom, and H1 sits inside it.
3. 1. Inside POWER / USB, VBUS is joined by power symbols rather than a wire from J1 to U1. The LED branch is joined by +3V3 symbols.
4. 1. C1, C2, C3 and C4 are all below their ICs on long drop wires, not beside the supply pin on a short wire.
5. 2. Supplies up, grounds down, capacitors vertical. The detached VBUS and the long bypass loops are not the usual local wiring.
6. 1. The filter is spread across most of the sheet width, the bypass capacitors sit far below their ICs, and the power block is tall with empty space.
7. 2. Left to right within blocks, but the oscillator output leaves by the RF_IN label and the filter is on the row below.
8. 3. Series parts horizontal, shunt parts vertical.
9. 3. Bypass capacitors vertical with ground at the bottom (metrics: 0 of 7 ground-above-supply).
10. 3. All ground drops straight, including J1 (metrics: 0 sideways).
11. 2. Series spacing median 49.53 mm (gaps 49.53, 49.53, 35.56), against 17.78 mm in the approved example and in E5-S3-1 and E5-S3-2.
12. 3. One sheet.

Scorer overlaps on pass 1: '+3V3' on U2, and 'GND' on U1, U2 and U3. Schematic 22/25.

## Three-run summary

| Run | Graded project | First pass | Final | Circuit | Schematic | PCB | Checks | Finish | ERC/DRC/unconn/parity | Eye /36 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|---:|
| E5-S3-1 | kept project-pass-1 | 91.0 | 97.5 | 25 | 25 | 22.5 | 15 | 10 | 0/0/0/0 | 32 |
| E5-S3-2 | kept project-pass-1 | 89.0 | 98.0 | 25 | 25 | 23.0 | 15 | 10 | 0/0/0/0 | 32 |
| E5-S3-3 | project-pass-1 (no final written) | 89.0 | 94.0 (pass 1) | 25 | 22 | 22.0 | 15 | 10 | 0/0/0/0 | 24 |

Exp 5 automated mean 96.5, spread 4 (97.5 to 94.0). Eye mean 29.3/36.
Baseline 1.1.0 S3: 87/92/86, mean 88.3.
Exp 2 loop only: 93/98/95, mean 95.3, spread 6.
Exp 4 eye: treatment 28/32/31, mean 30.3/36; control mean 21.7/36.

Remaining automated deductions:
- All three: NT7S silkscreen clipped by the board edge, license silkscreen missing.
- E5-S3-1: no Rev text on copper.
- E5-S3-3 pass 1: schematic overlaps (+3V3 on U2; GND on U1, U2, U3), vertical silkscreen refs C3 and C4.
