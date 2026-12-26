# Experiment 6: TenMark validation and PocketBias holdout

Steps 1 and 2 were active: the updated finish check, the schematic consistency checks, the silkscreen helper, and the tightened v5 schematic skill and examples.

The series first started at 6:38 PM PT on Dec 25, 2026, and was paused at 6:57 PM PT. It was restarted at 7:40 PM PT and finished at 10:08:54 PM PT. The bench container was stopped at 10:09:04 PM PT. The RAM guard did not stop either run.

## E6-V1, TenMark validation

- Stop reason: passed. Kept project: project-pass-1.
- Pass 0 scored 93.0 and hit the 2700 s first-pass limit.
- Final automated score: 100.0. Circuit 25, schematic 25, PCB 25, checks 15, finish 10.
- ERC 0, DRC 0, unconnected 0, parity 0.
- The finish check after pass 1 reported no findings.

Eye notes: the schematic is compact, with three titled blocks, bypass capacitors beside the ICs, and a compact left-to-right filter. Minor nits: the +3V3 label by TP1 sits on the oscillator block's right border, the top silkscreen text USB 5V crowds CC-BY-SA 4.0, and the H2 label overlaps its mounting-hole ring. Eye grade about 34/36.

## E6-PB1, PocketBias holdout

- Stop reason: time limit reached, after 4500 s of run time. Both passes exited 124. Kept project: project-pass-1.
- ERC 0, DRC 0, unconnected 0, parity 0.
- The final finish check has one finding: RF trace width 0.4 mm is below the spec 0.5 mm (traced 7 nets).
- Pass 0 also had schematic GND overlaps, board rule floors below spec, and two bypass capacitors farther than 2.0 mm from their pins. Those were gone by pass 1, except the RF width.
- The holdout check file records a total of 0 when ERC, DRC, unconnected and parity are all 0. That value is a clean-check flag from `pocketbias_checks.py`, not a 0-100 TenMark score.

Eye notes: one landscape sheet, with titled blocks for USB-C power, RF input and bias, the switch and 10 dB attenuator, the output DC block, and the mounting holes. The RF path runs left to right. The attenuator series parts are horizontal and the shunt parts are vertical. The bypass capacitors are ground-down beside U1. Nit: the J3 pin notes overlap the connector area. The PCB top has horizontal PocketBias, NT7S, CC-BY-SA 4.0 and Rev A. Eye grade about 33/36.
