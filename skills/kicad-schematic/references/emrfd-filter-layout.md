# EMRFD filter and schematic layout examples

## User requirements

- Schematic sheets must be **landscape only**.
- Filters and other signal chains should have components lined up in signal-flow order, typically **input on the left and output on the right**.

## Source inventory

Source: *Experimental Methods in RF Design* (Hayward, Campbell, Larkin), local reference root:
`/opt/data/profiles/eddie-ee/knowledge/rf/experimental-methods-rf-design`

Relevant map entries:

- Chapter 3, *Filters and Impedance Matching Circuits*, begins at PDF page 75.
- §1.13, *An Output Low Pass Filter*, is PDF page 28.
- §1.14, *About the Schematics in this Book*, is PDF page 31.
- §3.2, *The Low Pass Filter, Design and Extension*, is PDF pages 76–81.

Only these relevant pages/figures were inspected; the full book was not loaded into context.

## Inspected layout patterns

### PDF page 28, Fig. 1.37 — output low-pass filter

- The input connector is on the left and the output connector is on the right.
- The series inductors form a horizontal signal path.
- Shunt capacitors branch vertically from successive signal nodes to ground.
- The example uses a sequence of shunt C, series L, shunt C, series L, shunt C, series L, shunt C.
- Use this as a layout pattern, not as a reason to copy its component values or filter design without verification.

### PDF page 77, Fig. 3.3 — third-order low-pass filters

- Both the pi and T forms show the source/input on the left and the load/output on the right.
- Series elements remain on the main horizontal path; shunt elements branch downward to ground.
- Series and shunt element types alternate along the signal path.

### PDF page 78, Fig. 3.7 — fourth-order Butterworth low-pass filter

- Form A proceeds left to right as series L, shunt C, series L, shunt C before the load.
- Form B is the dual/reversed arrangement: shunt C, series L, shunt C, series L.
- Both forms preserve left-to-right signal flow and horizontal series routing with vertical shunt branches.

### PDF page 31, §1.14 — schematic conventions

- The book often places inductance and transformer information directly on the schematic.
- This supports keeping useful component data visible, but does not justify copying its units or part choices without checking the current design.

## Apply to KiCad schematics

1. Use `(paper "USLetter")` in landscape orientation for every root and child sheet. Do not use the portrait form.
2. Put the input/source on the left and output/load on the right.
3. Rotate series symbols so their pins form a horizontal left-to-right path; place shunt symbols below that path with vertical branches to ground.
4. Alternate series and shunt elements as required by the filter topology, using short uncrossed wires and clear node labels.
5. Use hierarchical landscape sheets only when a design will not fit legibly on one sheet. A small circuit of about 30 parts stays on one sheet.
6. Never remove or suppress a title block to resolve a collision; move the component or local group instead.
7. Render the result and inspect it with `vision_analyze`; run ERC and netlist export to verify connectivity.

## Verification and caveats

- Check the exported PDF page orientation and visually confirm left-to-right flow.
- OCR around EMRFD figures can be noisy. Use the rendered page images for layout decisions and verify electrical values independently.
- A visually correct filter layout does not replace finite-Q response analysis, datasheet review, ERC, or netlist validation.
