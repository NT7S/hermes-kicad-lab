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

## E7-SD1, Sundial

- Started 7:21:32 AM PT on Dec 26, 2026, from Jason updated spec `24-sundial-solar-beacon-spec.md`. KiCad 11 schematic and PCB only. First pass limit 4320 s, total limit 7200 s.
- Pass 0 ended at 8:13:31 AM PT after 3054 s with exit 2, because the agent hit the maximum number of tool-calling iterations. At that point the schematic existed and ERC was 0, and the PCB was placed but not routed. Its own summary said fastroute had not been run.
- Pass 1 resumed at 8:14:45 AM PT and was stopped at 9:23:51 AM PT by the 7200 s total limit, exit 124. The run finished at 9:24:26 AM PT with `stop=time limit reached`.
- Kept project: project-pass-1. Score -176. ERC 0, DRC 68, unconnected 105, parity 3. Not clean.
- Pass 0 hard counts were ERC 0, DRC 123, unconnected 105, parity 3, score -231.
- The kept PCB `Sundial.kicad_pcb` has 60 footprints and 2 zones, and 0 track segments and 0 vias. The board was never routed. The PCB file was last written at 8:22 AM PT. The second pass then spent its time on schematic wiring.
- Final DRC (`renders/drc.json`): 30 silk overlap, 24 silk over copper, 8 courtyard overlap, 5 copper edge clearance, 1 silk edge clearance, 105 unconnected, 3 schematic parity. The 3 parity items are pads missing the schematic net on U3 EN, U4 XB, and U4 CLK2.
- The schematic uses standard KiCad 11 libraries for the passives, connectors, regulator, switch, FET, TCXO, and ground. It also uses four local symbols: `Sundial:ATTINY3226-XF`, `Sundial:SI5351A-B-GTR`, `Sundial:3V3_MCU`, and `Sundial:3V3_SW`.
- The KiCad 11 library has `MCU_Microchip_ATtiny:ATtiny3226-X`, which is the SSOP-20 part, and `Oscillator:Si5351A-B-GT`. The custom ATtiny symbol does have all 20 pins, with pin numbers and port names. The custom Si5351 symbol has all 10 pins, with pin numbers and names.
- The schematic has 213 wires and 180 global labels. The expanded check still reports C16 and R3 with no drawn wire to another part, several nets joined only by labels inside a block, bypass capacitors drawn below U1 on long drops, and text overlapping block borders.
- The expanded check also reports silkscreen text outside or clipped by the board outline, bypass capacitors farther than 3 mm from their IC pins, and no CC-BY license text on F.SilkS. The board silkscreen does contain `NT7S 2026  CERN-OHL-S v2`.
- Live eddie-ee and `~/.hermes/Sundial` were not changed by this run.
