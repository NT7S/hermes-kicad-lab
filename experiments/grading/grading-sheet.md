# Schematic visual grading sheet

Separate from the 100-point score. Each item is 0 to 3.

This is the sheet used for both the controls and the treatment in experiment 4. Scorer v3 is not changed.

Jason's points, 24 Dec 2026: a nicely executed schematic that is laid out nicely, organized into sub-circuits, uses line and not net labels throughout the sub-circuit, keeps things like decoupling caps organized nicely (where they make sense), circuits that follow standard layout conventions, and that are not needlessly spread out or exploded. Earlier the same day: compact, left-to-right signal flow, and attenuators with series parts horizontal and shunt parts vertical.

Later the same evening, looking at S1-3: bypass caps with the ground end on top look weird, the ground connections on the oscillator and buffer chip are shifted sideways, the filter is spread way too far out, and the whole schematic could have fit on one sheet.

Ground and supply symbols are normal practice. They are not faults by themselves. They count against the sheet only where a drawn wire is the convention, such as a decoupling capacitor beside its IC.

| Item | 0 | 3 |
|---|---|---|
| 1. Overall layout | Hard to read. Parts look dropped without a plan. | Clean, readable sheet with a clear plan. |
| 2. Organized into sub-circuits | No functional groups, or groups mixed together. | Clear titled blocks, each holding one function and its own parts. |
| 3. Lines, not net labels, inside a sub-circuit | Most connections inside a block are net labels. | Connections inside a block are drawn wires. Labels only between blocks or across sheets. |
| 4. Decoupling caps organized | Bypass caps sit in a labeled row away from the IC. | Each bypass cap sits beside its IC and is joined to the supply pin by a short wire. |
| 5. Standard layout conventions | Parts ignore usual orientation, power direction, or grouping. | Supplies up, grounds down, related parts grouped, text horizontal and next to its part. |
| 6. Not needlessly spread out or exploded | Parts or blocks are scattered with large empty gaps. | Blocks are sized to their contents and sit close without crowding. |
| 7. Compact left-to-right signal flow | Signal runs backward, vertically, or with long loops. | Main signal enters on the left and leaves on the right, compactly. |
| 8. Attenuator series horizontal, shunt vertical | Series parts vertical or shunt parts horizontal. | Series parts lie on the horizontal path; shunt parts drop vertically below it. |
| 9. Ground-down bypass caps | Bypass caps have the ground end on top, or are drawn horizontal so neither end is down. | Each bypass cap is vertical, supply end on top, ground end and GND symbol at the bottom, hanging off the supply wire beside the IC. |
| 10. Straight ground drops | GND symbols are shifted sideways from the pin, on a jogged wire. | Each GND symbol sits directly below its pin on a straight vertical wire. |
| 11. Filter and attenuator spacing | Series and shunt parts are spread far apart, with long wires between neighbours. | Neighbouring series and shunt parts are close, with only enough room for their text. Reference for 3 (Jason approved it Dec 24, 9:44 PM PT): examples/v3/attenuator-filter.png, series parts in one row 17.78 mm apart, shunts vertical at the midpoints, grounds straight below. |
| 12. One sheet for a small design | A circuit of about 30 parts is split across two or more sheets. | A circuit of about 30 parts is on one sheet. Extra sheets only if it would not fit legibly on one. |

Old total was items 1-8, out of 24. New total is items 1-12, out of 36. Keep both.

## Automatic measurements

`jason_layout_metrics.py`, run on the host.

- Cap ground pin above its supply pin: reliable for a vertical bypass or shunt capacitor with one pin on GND. A horizontal capacitor has both pins at the same height, so this flag stays false; grade a horizontal bypass cap by eye as not ground-down.
- Sideways offset between a ground pin and its GND symbol: reliable when the nearest GND symbol on that net is the one drawn for that pin. It also counts a connector ground that shares a symbol with another pin, so use the IC ground pins (U2, U3) when judging the shifted grounds Jason named.
- Spacing between neighbouring series parts: centre-to-centre distance of horizontal R and L parts on one signal row. Reliable as a spacing measure. The corrected attenuator example is 17.78 mm.
- Sheet count: number of .kicad_sch files in the project. Reliable.
