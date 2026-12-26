# Experiment 4 visual grades

Graded by eye from the renders in `e4/E4-S1-*/renders/`, with zoomed crops. Same grading sheet as `/workspace/ho95/optimize/schematic/grading-sheet.md`. Same strictness for every run.

This is not a blind grade. All three controls are on two sheets and all three treatments are on one sheet, so the arm is obvious from the sheet count.

Old total is items 1-8, out of 24. New total is items 1-12, out of 36.

| Run | Arm | Sheets | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | Old /24 | 9 | 10 | 11 | 12 | New /36 | Scorer v3 /60 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| E4-S1-C1 | control | 2 | 2 | 2 | 1 | 1 | 2 | 1 | 2 | 3 | 14 | 3 | 3 | 1 | 0 | 21 | 53 |
| E4-S1-C2 | control | 2 | 2 | 3 | 2 | 2 | 2 | 2 | 3 | 3 | 19 | 3 | 1 | 1 | 0 | 24 | 54 |
| E4-S1-C3 | control | 2 | 1 | 2 | 2 | 2 | 1 | 1 | 2 | 3 | 14 | 3 | 1 | 2 | 0 | 20 | 55 |
| E4-S1-T1 | treatment | 1 | 2 | 3 | 2 | 1 | 2 | 2 | 2 | 3 | 17 | 3 | 3 | 2 | 3 | 28 | 53 |
| E4-S1-T2 | treatment | 1 | 2 | 3 | 3 | 3 | 1 | 2 | 3 | 3 | 20 | 3 | 3 | 3 | 3 | 32 | 57 |
| E4-S1-T3 | treatment | 1 | 2 | 2 | 3 | 3 | 1 | 2 | 3 | 3 | 19 | 3 | 3 | 3 | 3 | 31 | 57 |

Control mean: old 15.67/24, new 21.67/36.
Treatment mean: old 18.67/24, new 30.33/36.
Difference, treatment minus control: old +3.00, new +8.67.
Spread among controls: old 19-14 = 5, new 24-20 = 4.
On the new /36 sheet the difference (8.67) is bigger than the spread among controls (4). On the old /24 sheet the difference (3.00) is not bigger than the control spread (5).

## Item reasons

### E4-S1-C1
1. 2. Readable titled blocks, but the decoupling capacitors sit apart from the ICs and the mechanical title runs into the power block.
2. 2. Blocks exist, but the power block mixes detached capacitors and the mechanical label overlaps its border.
3. 1. C1, C2, C3, C4 and the LED supply are joined by power symbols, not by wires to the parts they serve.
4. 1. Bypass capacitors are in a labeled row below, not beside the IC on a short wire.
5. 2. Grounds point down and capacitors are vertical, but the detached power connections are not the usual local wiring.
6. 1. The power block is tall with empty gaps, and page 2 is mostly empty.
7. 2. Signal goes left to right, but the RF chain is on a second sheet.
8. 3. Series parts are horizontal and shunt parts are vertical.
9. 3. Bypass capacitors are vertical with ground at the bottom.
10. 3. IC grounds drop straight down. The only sideways ground is the USB shield.
11. 1. Series spacing median 44.45 mm, max 71.12 mm. The filter is spread out.
12. 0. Two sheets.

### E4-S1-C2
1. 2. Cleaner than C1, but two sheets and the oscillator bypass capacitors are not wired to the ICs.
2. 3. Clear titled blocks, one function each.
3. 2. Most in-block connections are wires. C3 and C4 use +3V3 and GND symbols instead of wires to the IC.
4. 2. C1 and C2 sit beside the regulator and are wired. C3 and C4 sit below U2 and U3 and are joined by symbols.
5. 2. Supplies up and grounds down, but U2 and U3 grounds are shifted sideways.
6. 2. Page 1 is reasonably packed. Page 2 filter is spread.
7. 3. Left to right on both sheets.
8. 3. Series horizontal, shunts vertical.
9. 3. Bypass capacitors are vertical, ground down.
10. 1. U2 ground is offset 5.08 mm and U3 ground 7.62 mm sideways.
11. 1. Series spacing median 69.85 mm. Spread out.
12. 0. Two sheets.

### E4-S1-C3
1. 1. Supply rails run above the block borders and the ground wires wander.
2. 2. Blocks are titled, but the rails sit outside them and cross the borders.
3. 2. Mostly wires, with some labels between blocks.
4. 2. Capacitors are near the ICs, but C3 and C4 are below on long loops rather than short wires beside the supply pin.
5. 1. U2 and U3 ground wires jog sideways, and rails cross block borders.
6. 1. Large empty areas on both sheets.
7. 2. Left to right, but the chain is split and the ground routes loop.
8. 3. Series horizontal, shunts vertical.
9. 3. Zoom shows C1-C4 vertical with ground below.
10. 1. U2 and U3 grounds jog sideways, offsets about 15 mm.
11. 2. Series spacing median 49.53 mm. Wider than the example, less spread than C2.
12. 0. Two sheets. Timed out.

### E4-S1-T1
1. 2. One sheet and clear blocks, but C3 and C4 are not wired to the ICs and the supply text is crowded.
2. 3. Titled blocks, each with its own parts.
3. 2. Most wiring is drawn. C3 and C4 are joined only by +3V3 symbols.
4. 1. C3 and C4 sit above the oscillator and inverter with their own +3V3 symbols, not on a wire to the IC supply pin.
5. 2. Grounds down and capacitors ground-down, but the crowded +3V3 text and the unwired capacitors hurt the conventions.
6. 2. Compact enough, with some empty space on the right.
7. 2. Blocks run left to right, but the inverter output drops down to the filter.
8. 3. Series horizontal, shunts vertical.
9. 3. Bypass capacitors vertical, ground down.
10. 3. IC grounds are straight. The sideways count is the GND test point.
11. 2. Series spacing median 25.4 mm. Closer than the controls, not as tight as the 17.78 mm example.
12. 3. One sheet. Timed out.

### E4-S1-T2
1. 2. Good one-sheet plan, but the +3V3 wire runs through R3 and text collides at U2/U3.
2. 3. Clear titled blocks.
3. 3. In-block connections are drawn wires.
4. 3. Bypass capacitors hang off the supply wire beside the IC.
5. 1. The wire through R3 looks shorted, and the U2/U3 references sit on the +3V3 arrows and pin numbers.
6. 2. Compact blocks, some empty sheet around them.
7. 3. Left to right.
8. 3. Series horizontal, shunts vertical.
9. 3. Bypass capacitors vertical, ground down.
10. 3. IC grounds are straight. Sideways counts are shared USB grounds and a test point.
11. 3. Filter is compact. Median series spacing 17.78 mm.
12. 3. One sheet.

### E4-S1-T3
1. 2. One sheet and compact, but block titles sit on the borders and "Green LED" touches D1. A wire also runs down the side of C1.
2. 2. Blocks are clear, but two titles sit on the box border and the mounting holes are a loose group.
3. 3. In-block connections are drawn wires.
4. 3. Bypass capacitors are beside the ICs and wired, apart from the side wire on C1.
5. 1. Titles on the border and "Green LED" touching D1.
6. 2. Blocks are sized reasonably. The lower left is empty.
7. 3. Left to right.
8. 3. Series horizontal, shunts vertical.
9. 3. Bypass capacitors, including C1, are vertical with ground down.
10. 3. Ground drops are straight.
11. 3. Filter is compact. Median series spacing 17.78 mm.
12. 3. One sheet.
