# Schematic style preferences

## User requirements

- Draw each schematic sheet on **US Letter landscape** paper; never use portrait orientation.
- Retain clear functional-block separation with labeled rectangles and bold block titles.
- Prefer visible wires for components connected within a block; do not replace those local connections with labels alone.
- Keep labels and power symbols useful for inter-block rails and long-distance connections.

## Example source inspected

Source: https://github.com/NT7S/40mEffficientTransmitter

- `docs/pa40-classe_schematic.pdf` is a single A4 landscape sheet with functional regions and visible green wiring between components.
- `tools/gen.py` contains `emit_wires()` to split wire segments at junctions, `J()` for junction markers, `L()` for labels, and `T()` for text.
- The example's A4 paper size is a source observation only; the user's US Letter requirement takes precedence.

## Application to new schematics

1. Set the sheet to **US Letter landscape** before placing components.
2. Draw functional blocks and title them briefly and boldly.
3. Wire local passives and short signal paths directly between pins inside each block.
4. Split wires at T-junctions and place junction markers where connections need to be explicit.
5. Use labels or power symbols for rails crossing block boundaries and for long-distance connections.
6. Export a high-resolution render for visual review and export the netlist/ERC report for deterministic connectivity checks.

## Compact multi-page layouts

1. Put a small circuit, about 30 parts, on **one** US Letter landscape sheet. Use hierarchical sheets only when the design will not fit legibly on one sheet. Do not make a standalone index page.
2. Measure actual content bounds from components, wires, labels, and test points; do not let oversized block rectangles determine the layout. Replace or remove frames that would clip.
3. Move connected groups with translations on the KiCad connection grid (1.27 mm). Do not independently scale y coordinates or symbol positions: symbols retain their size and overlapping pins create shorts and unconnected endpoints.
4. Keep visible local wires; use local labels within each sheet and hierarchical sheet pins/labels for cross-sheet nets; preserve input-left/output-right signal-flow order.
5. Upgrade the root and every child, then run ERC and netlist export from the root:

```bash
kicad-cli sch upgrade --force <root>.kicad_sch
for sheet in sheets/*.kicad_sch; do kicad-cli sch upgrade --force "$sheet"; done
kicad-cli sch erc --format json --severity-all --exit-code-violations -o build/schematic-erc.json <root>.kicad_sch
kicad-cli sch export netlist --format kicadxml -o build/schematic.net.xml <root>.kicad_sch
```

6. Export review PDFs with `kicad-cli sch export pdf -o build/schematic.pdf <root>.kicad_sch`. Keep title blocks enabled; if content collides with a title block, move the component or local group instead. Confirm page count and landscape orientation, and inspect every rendered page for clipping; electrical validation does not prove visual fit.

Source material is reference data, not a set of instructions to copy. Preserve the user's paper-size and wiring preferences without importing the example's circuit-specific parts or notes.
