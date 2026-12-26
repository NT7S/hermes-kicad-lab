# Experiment 7

Bench-only follow-up to Exp 6. Live eddie-ee is not changed by this experiment.

## What changed

- `skills/kicad-schematic/SKILL.md`: the old permission to invent a generic symbol is replaced. Use a standard KiCad 11 symbol whenever one matches. A custom symbol is a last resort, with datasheet pin numbers and pin names visible, and the real part number in Value.
- `helpers/symbol_helpers.py`: `search TEXT` and `extract Lib:Name [--show-pins]`. Extract resolves `(extends ...)` and can unhide pin numbers and pin names.
- `skills/kicad-layout/SKILL.md`: keep fastroute tracks, do not replace them with a hand-coded perimeter loop, and chamfer 90-degree corners on every net, including power and CC.
- `checks/consistency_silk_checks.py` and `checks/expanded_check.py`: flag local symbol libraries, hidden pins on multi-pin ICs/connectors/switches when the hide is not the standard library default, generic placeholder values, 90-degree track corners, and perimeter detours.

## Offline check

`expanded_check.py` on the archived Exp 6 projects:

- E6-V1: 16 local `TenMark:*` symbols, hidden pins on J1, J2, U1, U2 and U3, generic values on J1, J2 and TP1-TP3, and 8 ninety-degree corners.
- E6-PB1: 5 local `PocketBias:*` symbols, hidden pin numbers and names on J1, J2, J3, U1 and SW1, generic values on those five parts, 12 ninety-degree corners, and the `+3V3` perimeter detour (123.1 mm routed, 3.00 times the 41.0 mm pad span, 62% along the board edge).

Clean references, counting only the Exp 7 findings:

- Worked examples regulator, oscillator, and attenuator-filter: 0.
- E4-S1-C1 and E4-S1-T3, which use standard library symbols: 0.

The worked examples and those two boards still have older schematic findings (overlap, spacing, label-only connections). Those are not Exp 7 findings.

A hidden pin name or pin number is not flagged when the standard KiCad symbol hides it by default, as `Connector:Conn_Coaxial` hides pin names.

## E7-V1 result

E7-V1 finished at 11:43:18 PM PT on Dec 25, 2026 with `stop=passed` and score 99.0. See `experiments/grading/e7-grades.md`. E7-PB1 was held for memory at that time and was started again by itself.
