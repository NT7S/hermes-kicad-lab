---
name: kicad-schematic
description: Use when creating or reviewing KiCad schematics.
version: 1.4.0
author: Hermes
license: MIT
metadata:
  hermes:
    tags: [KiCad, Schematic, Wiring, USLetter, Landscape, Filters, EMRFD]
    related_skills: [kicad-pcb, kicad-layout, rf-reference-emrfd]
---

## KiCad on this machine (read first)

- Use KiCad 11 by its full path: `/opt/data/tools/kicad-11.0.0-rc1/squashfs-root/usr/bin/kicad-cli`. Plain `kicad-cli` in a login shell is `/opt/data/.local/bin/kicad-cli`, which is KiCad 10.0.8, and `/opt/data/.local/bin/kicad-python` is KiCad 10 Python, which cannot load KiCad 11 boards. Set `KICAD_CLI=/opt/data/tools/kicad-11.0.0-rc1/squashfs-root/usr/bin/kicad-cli` and use `$KICAD_CLI`.
- KiCad 11 symbols: `/opt/data/tools/kicad-11.0.0-rc1/squashfs-root/share/kicad/symbols/<Library>.kicad_symdir/<Symbol>.kicad_sym`. KiCad 11 footprints: `/opt/data/tools/kicad-11.0.0-rc1/squashfs-root/share/kicad/footprints/<Library>.pretty/<Footprint>.kicad_mod`.
- For KiCad 11 IPC (kipy), use `/opt/data/venvs/kicad11/bin/python` with a headless `$KICAD_CLI api-server` (see the kicad-headless skill).
- Not installed in this environment: Backplane and its tools (`kicad_edit`, `schematic_lint`, `viewer_show`, `SaveDocument`, `kicad_ipc`), `kicad-skip`, `kiutils`, `kiutils-rs`, `kiutils-inspect` (it needs cargo), cargo/Rust, and the `file` command. There are no skills named `ki-stack-export`, `ki-stack-kicad-schematic`, `ki-stack-kicad-pcb` or `ki-stack-kicad-export`. Where an instruction names one of these, use KiCad 11 CLI, kipy, or careful edits of the S-expression file followed by `$KICAD_CLI sch upgrade`/ERC or DRC to prove the file still loads.
- Finish check, required before reporting the project done: `python3 /opt/data/profiles/eddie-ee/skills/kicad/kicad-finish-check/scripts/kicad_finish_check.py <project_dir>`. Fix every FAIL, rerun until it prints `RESULT: PASS`, review each WARN visually, and quote the full final output in the final report.


# KiCad Schematic Design and Review

Use this skill to create or review KiCad schematics using Jason's US Letter landscape paper, visible in-block wiring, and left-to-right signal-flow preferences. It does not select parts unless asked and does not replace datasheet review or deterministic connectivity checks. It uses the KiCad CLI and Hermes file/terminal tools without additional runtime dependencies.

## When to Use

- Create or review a KiCad schematic.
- Apply US Letter paper sizing and functional-block layouts.
- Wire local components with visible wires instead of labels alone.
- Review schematic connectivity, labels, junctions, and visual layout.

## Prerequisites

- KiCad CLI available through the `terminal` tool.
- Project schematic, symbol libraries, and relevant datasheets.
- No environment variables or credentials are required.

## How to Run

Invoke `kicad-cli` through the `terminal` tool, and use `read_file`, `write_file`, `patch`, and `vision_analyze` for schematic files and renders:

```bash
kicad-cli sch upgrade --force <schematic>.kicad_sch
kicad-cli sch erc --format json --severity-all --exit-code-violations -o build/schematic-erc.json <schematic>.kicad_sch
kicad-cli sch export netlist --format kicadxml -o build/schematic.net.xml <schematic>.kicad_sch
```

## Quick Reference

- `kicad-cli sch upgrade --force <schematic>.kicad_sch`
- `kicad-cli sch erc --format json --severity-all --exit-code-violations -o build/schematic-erc.json <schematic>.kicad_sch`
- `kicad-cli sch export netlist --format kicadxml -o build/schematic.net.xml <schematic>.kicad_sch`
- `kicad-cli sch export pdf -o build/schematic.pdf <schematic>.kicad_sch`

## Procedure

### For Humans

This skill is for fully wiring up a schematic after initial IC selection, or modifying subcircuits after IC selection.

You need to give the agent a good idea of the goal/vision for the schematic. Ideally, you need to provide it with as many relevant datasheets as possible so it doesn't have trouble sourcing them.

### For Agents

These are instructions on how to wire up a schematic after initial IC selection. If you were asked to choose/find parts (besides passives, oscillators, or similar) and create symbols, start with that.

This skill is not for selecting specific parts/part numbers, and you shouldn't do so if you weren't asked to.

### Reviewing a board against its schematic

When an as-built board and a later schematic disagree, do not trust either file's revision label. Export the schematic netlist with `kicad-cli sch export netlist --format kicadxml`, then compare component values and node sets against the board's `pcbnew` footprint values and pad nets. Separate verified file facts from electrical inference and from wrong prose descriptions. Full procedure and checks: `references/board-vs-schematic-audit.md`.

### Save work in place

Keep the project's schematic at its existing path; preserve the root and its referenced sheet paths. Save meaningful milestones, including unfinished work, to the exact edited file. Read back the saved file and verify it still loads (KiCad 11 `sch erc` or `sch export svg`); report any mismatch. Preserve `<native-filename>.backplane.json` companions and existing history. Keep backups/intermediates separate; validate staging outputs and promote them back with a backup before continuing. Never deliver progress only as a final copy or silently rename active sheets. Coordinate one writer per document; label explicitly requested alternate experiments.

### How to draw the schematic

#### Jason's schematic style preferences

- Use **US Letter landscape only** for every schematic sheet: `(paper "USLetter")` in KiCad S-expressions, or **Paper Size = US Letter, Landscape** in the editor. Do not use `(paper "USLetter" portrait)` or any portrait orientation.
- Keep the functional-block rectangles and bold titles. Within each block, connect components with **visible wires** for local point-to-point paths, especially passives, decoupling, and short signal routes. Use labels and power symbols primarily for inter-block rails and long-distance connections, not as a substitute for visible in-block wiring.
- For filters and other signal chains, line up components in signal-flow order: **input/source on the left, output/load on the right**. Rotate series symbols so their pins form a **horizontal left-to-right path**; keep shunt elements branching vertically **below** that path to ground. Use short, uncrossed wires and explicit input/output labels where helpful.
- Never remove or suppress a title block to resolve a component collision. Reposition the component or its local group instead, preserving the title block on every sheet.
- EMRFD layout examples: §1.13 Fig. 1.37 and §3.2 Figs. 3.3 and 3.7 show left-to-right filter flow, horizontal series paths, and vertical shunt branches. See `references/emrfd-filter-layout.md` for the inspected page references and distilled patterns.
- Route local wires cleanly and orthogonally where practical; split wires at junctions/T-connections and add junction dots where required. Avoid crossings, overlapping text, and label spaghetti.
- Preserve deterministic netlist and ERC checks after visual wiring; visible wires are a presentation preference, not a substitute for connectivity validation.
- Style reference: `NT7S/40mEffficientTransmitter` (`docs/pa40-classe_schematic.pdf`, `tools/gen.py`) demonstrates functional blocks with visible wires and `emit_wires()`/`J()` junction handling. Its A4 paper size is not the requested default. See `references/schematic-style-preferences.md`.

#### Per-page layout checklist (check every sheet on its render)

- Reference and value text is horizontal, next to its own part, and does not overlap other text, symbols or wires.
- Every block rectangle, symbol, label and text stays inside the page frame.
- Local connections inside a block use visible wires.
- Keep schematics compact: size each block's rectangle to its contents, keep related parts close together, and avoid large empty areas inside a box, without causing text overlaps or moving parts off the connection grid.
- Still follow Jason's style rules above exactly: US Letter landscape, title block on every sheet, left-to-right signal flow, series parts horizontal, shunt parts vertical below the path, visible in-block wires, and the target page count.

You can move anything around and label things. Use visible wires for the in-block connections described above; use labels for the remaining long-distance/inter-block connections. Ensure all labels have 50mil text size.

You should color related nets so they stand out (e.g., SPI1 is one color, I2C2 is another, power supply lines are divided by purpose, etc.). Critically, don't just lazily color all of the nets in a single block the same color unless this truly makes sense.

Put a small circuit, about the size of TenMark (about 30 parts), on **one** US Letter landscape sheet. Use hierarchical sheets only when the design will not fit legibly on one sheet. Do not split a small design across sheets, and do not make a separate index page. Do not spend a page on a separate index when the root can carry a functional block. Measure actual component, wire, label, and test-point bounds instead of preserving oversized block frames, and compact by moving whole connected groups with grid-aligned translations. Never independently compress coordinates while leaving symbol sizes unchanged: overlapping pins create false shorts and unconnected endpoints. Use local labels within each sheet and hierarchical sheet pins/labels for cross-sheet nets; do not use global labels as a substitute for hierarchy. Upgrade the root and every child, validate ERC, netlist, and PCB schematic parity, and inspect every rendered page.

After understanding what subcircuits need to look like in general, put each subcircuit in a simple KiCad rectangle, colored and labeled with brief, bold text somewhere inside it. Keep each functional group together in one block sized to its contents. Do not use a large frame around a small group, and do not split one function into scattered islands. Mounting holes go in a small corner, not in a large frame of their own. For example, most power supplies can usually be one subcircuit; ICs and their passives/oscillators/etc. can certainly be one subcircuit.

I know for a fact that your skill set is not adequate for wiring cleanly and correctly by just looking/modifying at the schematic file and the netlist that you can export from KiCad.

You need, instead, to iterate based on image input. That means you need to plot high-resolution SVG files of the schematic in KiCad and convert them into images that you can take in as image input and use for what you need. This way you will be able to validate that it is connected correctly and looks right as well.

You still need to look at netlists to deterministically validate connections.

Important things you should be looking for are that all visible properties of components are not overlapping with other things or each other, and that everything is clean and tidy (no overly long wires, etc.).

You need to make it look like it's straight out of a reference schematic for the parts: clean and tidy.

To do that, you will need to modify symbols to make them clean, readable, easy to wire up, and easy to read. But this carries risk: make sure you deterministically check that symbols keep the exact same pins as originally and have the same pin name for each pin number.

You need to use a ton of image input; do not hesitate. Every time it's not clean, you need to make it look good and look at it again. Develop efficient ways to do that at the start of the project so it doesn't cause slowdowns later.

You should also be plotting pictures of subcircuits and more specific things you need to clean up. I know for a fact that you can't take in the whole schematic all at once, so zoom in. Iterate. It has to look clean and functional and be correct.

For passives, use the small KiCad standard symbols. Use the Resistor_Small_US symbol, C_Small, and L_Small.

You will need to modify symbols of ICs to make passives look good. Do not make overly large symbols with too much spacing between pins.

Place all passives per previous instructions, but place them in obvious banks or in proper locations before boxing items in. Place them alone, then put them in the box so we don’t wind up with a nasty pile of labeled unobvious passives.

Wire them up logically next to the component where it makes sense (for example, pull-downs/ups and decoupling). For in-block local connections, use normal visible wires as described above; labels are for inter-block or long-distance nets. Passives and decoupling should be wired directly to the IC pins wherever practical. Use power symbols as well instead of labels for VDD, GND, +3V3, etc. these sort of nets need to be obvious, more than just a label. If a power symbol does not exist with that name, just rename an existing one. Preference is the default GND symbol for ground, VDD for positive power supplies (outline arrow pointing up), and VSS for negative power supplies (filled arrow pointing down). Ground must ALWAYS point down. Positive power supplies must ALWAYS point up. Negative power supplies must ALWAYS point down. Always ensure that these do not overlap with text, including their wires! 

If using PWR_FLAG symbols, put them near the source of the power supply rather than randomly on the sheet.

When adding test points, add them near the actual net in question.

When adding values for symbols for passives, always use the unit. F, H, or R (not omega) for the passives please.

Labels for differential pairs should end in +,- or P,N to get picked up properly.

Again, you need to iterate with pictures to make sure they look clean.

For new passives, mostly as placeholders, add footprints from the standard KiCad library (unless otherwise instructed) of a roughly logical size based on the function.

Do use some discretion about what passives should be directly connected to what for aesthetics.

In general, groups of decoupling capacitors do not need a ground symbol per capacitor, or a VDD symbol per capacitor. Group them with comfortable breathing room between them, and by default physically connect them to the proper pins of the IC they are decoupling. If power supplies are sourced from the same regulator without any components in between, they can be bridged as well.

You can't start looking for parts during the schematic wire-up process. If a part was not already given to you and you were not asked to find it, don't look for it.

ALWAYS use a real symbol from KiCad 11's standard library whenever a matching symbol exists. The standard libraries are in `/opt/data/tools/kicad-11.0.0-rc1/squashfs-root/share/kicad/symbols/*.kicad_symdir/*.kicad_sym`. Examples: `Connector:USB_C_Receptacle_PowerOnly_6P`, `Connector:Conn_Coaxial`, `Regulator_Linear:MCP1700x-330xxTT`, `74xGxx:74LVC1G04`, `Switch:SW_DPDT_x2`, `Device:*`, `power:*`, and `Mechanical:MountingHole`. Do not redraw these under a project library such as `TenMark:*` or `PocketBias:*`.

Only create a custom symbol as a last resort, when no standard symbol exists (for example an oscillator or IC that is not in the library). When you do, match the datasheet pinout, keep BOTH pin numbers and pin names visible (`pin_numbers` and `pin_names` must not be hidden), and put the real manufacturer part number in `Value`. Do not use a generic description such as "3.3V regulator", "SMA RF input", "DPDT slide", "USB-C power-only receptacle", or "test point" as the `Value` of an IC, connector, switch, or test point.

Use `symbol_helpers.py` to find and copy a standard symbol into the schematic `(lib_symbols ...)` block. It is in the project `helpers/` folder and in `skills/kicad/helpers`.

```
python3 helpers/symbol_helpers.py search MCP1700
python3 helpers/symbol_helpers.py extract Regulator_Linear:MCP1700x-330xxTT --show-pins
```

`search TEXT` lists matching `Lib:Name` symbols. `extract Lib:Name` prints that symbol in `(lib_symbols ...)` form, named `Lib:Name`, and resolves `(extends ...)` so a derived symbol includes its parent drawing. `--show-pins` removes `(hide yes)` from pin numbers and pin names. Paste the printed symbol into `(lib_symbols ...)`. Keep the standard library name in `lib_id`.

If a complex part is missing from the standard library and you cannot draw a datasheet-accurate symbol, leave a short note that the part is missing, continue, and mention it at the end.

Lastly the schematic should be somewhat compact, so if there is a lot of white space bring stuff closer together on the sheet so it's easier to read

Again, if you think you are done, check the whole schematic, for falsely rotated, misplaced, ugly text, overlapping stuff, illogical stuff, hard to read schematics, too much white space. and go back into fixing mode to fix them. You might need to loop around after actually finishing the schematic, at least 3-5 times on the whole schematic until you get it right, be sure it is at the end. 

### How to do research

Now that you know how to wire up a schematic in KiCad cleanly, we will go over research. These two parts are not separate; you might need to do them together. You can start wiring up subcircuits after researching how, looking at them and how they fit into the general schematic (with pictures and netlists), and then iterating in your research.

You really need to understand the science behind the board, really understand the goal and how everything ties together. Take time for introspection about what the goal is every step of the way. Every time you complete a part, think about it and how it helps the vision for the schematic.

Also, a very quick second step is looking for important datasheets based on the ICs and general vision. If you are missing some datasheets and realize that you really need them, look for them on the internet and try to download them. You might find it hard to get around bot protection; quickly find ways around that and see if you have any other skills available for that purpose as well.

Do not be hesitant to do internet searches to figure stuff out and understand what you need to do. If you have any uncertainty about how something should work, you can use internet search to clear things up.

But the real sources of truth are datasheets and reference material; you can base decisions on these. You will often need to extract information from PDFs, and very often you will need to take shots of pictures in the PDFs. Don't be hesitant to actually use image input to directly look at reference-design pictures or graphs (or other stuff like that) in PDF material. And contiually compare your schematic to the reference.

For RF interfaces and filters, do not treat a completed netlist as electrical validation. Check the datasheet's required drive amplitude, DC bias, AC coupling, and NC-pin behavior before wiring; for LC filters, run a finite-Q response simulation before selecting values, because ERC/DRC and ideal lossless calculations cannot catch an overdriven input or insufficient harmonic margin.

Once you know enough about how to wire up a subcircuit, you can start bit by bit, always referring to reference material. Be logical and precise, but don't overdo it. That means that you should not overthink decisions. Instead, you should note down all real liberties you took and provide them in a nice, readable, and brief report as part of your answer to the user.

You can take some liberties based on the goal of the project, but they should definitely be mentioned at the end.

For the most part, your job with this skill will be adding adding decoupling, wiring up MCUs to peripherals with legal pin selection for each function, adding oscillators, adding voltage conversion, and filtering if necessary, and other low level work like this. You need to look into reference materials and base your decisions on truths in them. Often you may choose a reference design in them, look at it as a picture, and follow it. But most importantly, you need to be thinking at a high level.

For example, for decoupling, think about derating depending on conditions, DC voltage, etc., and think about upstream circuitry like voltage regulators and switches and how much capacitance they can take.

If you need to do more high-level work than the work described above as "most of your job," you can go ahead, but make sure you understand why it's necessary and do not add a lot of bloat. Always be able to explain your decisions logically without much possibility of dispute, and do explain them in your answer at the end, along with other liberties you took.

## Pitfalls

- Visible wires do not prove connectivity; always export and inspect the netlist and ERC report.
- Never use portrait orientation or shrink text to force a page count. A small circuit stays on one sheet; add a sheet only when it will not fit legibly on one.
- Compact generated layouts by translating whole connected groups on the 1.27 mm grid; independent coordinate compression overlaps pins and creates false shorts.
- After changing label types or sheet hierarchy, run netlist validation and PCB schematic-parity DRC; hierarchical net names can differ from PCB pad names even when ERC passes.
- EMRFD OCR can be noisy around figures and equations. Inspect rendered pages and verify component values and topology before copying an example.
- The example repository uses A4 and circuit-specific parts; use only its layout and wiring patterns.
- Labels are for inter-block or long-distance connections, not a replacement for local in-block wiring.
- Do not select parts unless requested.

## Verification

Run the ERC check through the `terminal` tool:

```bash
kicad-cli sch erc --format json --severity-all --exit-code-violations -o build/schematic-erc.json <schematic>.kicad_sch
```

Expected result: `Found 0 violations` and exit code 0.


## Layout rules added for experiment 4 (draft copy only)

These override any earlier sentence in this copy that asks for 2–3 pages, a compact multi-page layout, or big-ish subcircuits.

1. Inside a titled sub-circuit, join parts with drawn wires. Do not use a local net label for a connection whose parts are in the same block.
2. A power or ground symbol is fine on a rail, a connector shield, or a shunt to ground. It is not a substitute for the wire from a decoupling capacitor to the IC supply pin.
3. Ground points down. A bypass capacitor is vertical, with its supply end on top and its ground end and GND symbol at the bottom. Hang it off the supply wire beside the IC, below that wire. Do not draw the ground end on top, and do not draw the bypass capacitor horizontal.
4. A GND symbol sits directly below its pin on a straight vertical wire. Do not jog the ground wire sideways to reach the symbol.
5. Keep the main signal left to right. In an attenuator or filter, series parts are horizontal and shunt parts are vertical below the path. Put neighbouring series and shunt parts close together, with only enough room for their reference and value text. About 17.78 mm centre to centre between neighbouring series parts is the spacing of the worked attenuator example.
6. Size each block to its contents. Do not leave a large empty area inside the block. Mounting holes take a small corner, not a large frame.
7. A small circuit, about 30 parts, goes on one sheet. Hierarchical sheets are only for designs that will not fit legibly on one sheet.
8. Every reference and value is horizontal and clear of symbols, pins, wires and other text. A power flag sits off to the side on its own short wire.
9. After the render, look at the page. Fix an in-block label, a bypass capacitor that is not wired to its IC, a ground end on top, a sideways ground, a spread-out filter, or an extra sheet before calling the schematic done.

## Consistency rules tightened after experiment 5 (draft copy only)

The finish check now flags these three layout faults. Apply them even when the netlist is already correct.

10. A bypass capacitor stays beside its IC. Hang it off the supply wire next to the IC, not far below on a long drop wire. If the capacitor centre is more than about 12 mm below the lowest pin of that IC, move it up beside the IC. Experiment 5 run 3 put C1 and C2 15.2 mm below U1, and C3 and C4 20.3 mm below U2 and U3.
11. Keep filter and attenuator series parts compact. Neighbouring horizontal series parts should be about 17.78 mm centre to centre, the spacing of the worked attenuator example and of experiment 5 runs 1 and 2. Do not stretch the chain. A median spacing well over about 18 mm is a fault; run 3 spread R4, R6, L1 and L2 to a median of 49.53 mm. A series capacitor sitting between two series parts can make one gap larger, so judge the median, not one gap.
12. Short local power and LED branches inside one block are drawn wires. If a connector such as J1 and the parts it feeds, such as C1 and U1, share a supply net inside the same block, draw the wire between them. Do not join that short local branch only with net labels or power symbols. A power symbol on a rail that leaves the block is still fine.

Look at the worked examples for these three points: `examples/regulator` keeps each bypass capacitor beside its regulator, `examples/attenuator-filter` keeps neighbouring series parts about 17.78 mm apart, and the short local supply branches in those examples are drawn wires.

Placement helpers: `schematic_place.py`. Use `bypass_cap_beside` for a bypass capacitor, `ground_drop` for a ground symbol, and `SERIES_PITCH` (17.78 mm) between neighbouring series parts.

Worked examples are in `examples/` beside this skill: `examples/regulator`, `examples/oscillator`, and `examples/attenuator-filter`. Look at those renders. They are not the design you are drawing.

## Layout faults seen in experiment 4 (draft v5)

- Do not run a wire through a symbol body to reach the far pin. Stop the wire at the near pin. A supply drop to a horizontal resistor must land on the pin that is on that side, not on a point inside the body. Example of the fault: a vertical +3V3 wire that meets a horizontal resistor between its pins and then runs along the body to the left pin. The netlist can still be right, but the drawing looks shorted.
- A bypass capacitor must be joined by a drawn wire to the supply pin of its IC. Matching +3V3 symbols on the capacitor and on the IC do not count as that wire. `bypass_cap_beside` hangs the capacitor from a point on the supply wire; that point must be on a wire that already reaches the IC supply pin.
- Put each block title inside its rectangle, at least 3 mm below the top border and at least 2 mm inside the left border. Do not place the title on the border line.
- Keep reference and value text off power arrows, pin numbers, pin names and the symbol body. "Green LED" and similar values sit beside the symbol with a clear gap, not touching it.
- Before finishing, run `check_text_collisions`, `check_wire_through_body` and `check_block_titles` from `schematic_place.py`, and fix every finding. Look at the render as well.
