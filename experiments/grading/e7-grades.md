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
