# Experiment 7: TenMark validation

Bench only. Live eddie-ee was not changed.

The series started at 10:41:47 PM PT on Dec 25, 2026. E7-V1 finished at 11:43:18 PM PT with `stop=passed`.

## E7-V1, TenMark validation

- Stop reason: passed. Kept project: project-pass-1.
- Pass 0 scored 80.0 and hit the 2700 s first-pass limit.
- Final automated score: 99.0.
- ERC 0, DRC 0, unconnected 0, parity 0.
- The expanded check after the kept pass reported no findings.
- The delivered schematic `TenMark.kicad_sch` uses only standard KiCad 11 libraries: `74xGxx:74LVC1G04`, `Connector:Conn_Coaxial_Small`, `Connector:TestPoint_Small`, `Connector:USB_C_Receptacle_PowerOnly_6P`, `Device:C_Small`, `Device:LED_Small`, `Device:L_Small`, `Device:R_Small_US`, `Mechanical:MountingHole`, `Oscillator:ASE-xxxMHz`, `Regulator_Linear:MCP1700x-330xxTT`, `power:+3V3`, `power:GND`, and `power:PWR_FLAG`.
- Pin numbers and pin names are visible on the multi-pin parts, including J1, J2, U1, U2 and U3.
- All 58 track segments are on the 45-degree grid. The Exp 7 corner check found 0 ninety-degree corners, including power and CC nets.
- Remaining scored finding: C1 decoupling is 2.87 mm pad-center to pad-center, against a target under 2.0 mm.

## E7-PB1, PocketBias holdout

- At 11:43:18 PM PT the series held E7-PB1 because MemAvailable was 3798 MB, 2 MB under the 3800 MB start gate. `status.txt` was `held-memory`. The held directory, which only had `driver.log` and `status.txt`, was archived as `runs/_aborted/E7-PB1-held-memory`.
- E7-V1 was not rerun. The PocketBias holdout was started again by itself at 11:54:28 PM PT, with MemAvailable 4584 MB at the driver start. The first pass launched at 11:55:33 PM PT.

- The rerun finished at 1:12:16 AM PT on Dec 26, 2026, with `stop=time limit reached` after 4500 s. Both passes exited 124. Kept project: project-pass-1.
- Holdout score total is 0, which means ERC, DRC, unconnected, and parity are all 0. It is not a 0-100 TenMark score. The expanded check reported no findings.
- Every placed symbol is from a standard KiCad 11 library. There are no local `PocketBias:*` symbols.
- Pin numbers and pin names are visible on J3 and U1. SW1 shows pin numbers; its pin names are hidden, matching the standard `Switch:SW_DPDT_x2` default. The coax connectors hide pin numbers and names, matching the standard library default.
- J3 Value is `GCT USB4125`. J1, J2, U1, and SW1 have blank hidden values. The PocketBias spec says to leave the part number blank when none is given, and it gives a part number only for J3.
- The two poles of SW1 are drawn as separate units, joined by the labels `SW1A` and `SW1B` rather than wires.
- All 66 track segments are 0.5 mm and on the 0/45/90/135-degree grid. The Exp 7 routing check found no 90-degree corners and no perimeter detour.
- Compared with the saved fastroute output, the RF nets match that output. The power nets were largely replaced: +3V3 kept 1 of 20 final segments, and /VBUS_IN kept 1 of 13.
- Live eddie-ee was not changed.
