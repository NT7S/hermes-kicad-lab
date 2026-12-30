---
name: kicad-schematic
description: Create or review KiCad 11 schematics using the native KiCad 11 IPC Python API (kipy) via kicad11_kit.
version: 2.2.0
author: Hermes
license: MIT
metadata:
  hermes:
    tags: [KiCad, KiCad11, kipy, Schematic, Wiring, USLetter, RF, EMRFD]
    related_skills: [kicad-layout, kicad-headless, rf-reference-emrfd]
---

# KiCad 11 Schematic Design (`kipy` Native API)

**Core Rule:** Build and edit KiCad 11 schematics through **`kicad11_kit`** (native KiCad 11 IPC API via `kipy`) using `/opt/data/venvs/kicad11/bin/python`. **Never hand-write or regex-edit `.kicad_sch` S-expressions** unless repairing a broken legacy file.

## Environment & Commands

- Python interpreter (has `kipy` + `kicad11_kit`): `/opt/data/venvs/kicad11/bin/python`
- KiCad 11 CLI: `/opt/data/tools/kicad-11.0.0-rc1/squashfs-root/usr/bin/kicad-cli`
- `kicad11_kit` lives in `skills/kicad/helpers/kicad11_kit` (and `./kicad11_kit` in bench projects). Set `PYTHONPATH` to its parent dir if needed.

### Step 1 — Discover Standard Symbols & Footprints (Always First)

Never invent local project symbols (like `Sundial:*` or `TenMark:*`) when a KiCad 11 library symbol exists. Always search and inspect first:

```bash
PY=/opt/data/venvs/kicad11/bin/python
$PY -m kicad11_kit.cli search-symbols ATtiny3226
$PY -m kicad11_kit.cli inspect-symbol MCU_Microchip_ATtiny:ATtiny3226-X
$PY -m kicad11_kit.cli search-footprints MSOP-10
```

`inspect-symbol` queries KiCad 11 directly and returns every pin's exact `number`, `name`, `side`, `electrical_type`, and `default_footprint`. Derived symbols (`(extends ...)`) work natively.

### Step 2 — Write a Clean Python Build Script Using `SchematicBuilder`

Write a single reproducible script (e.g. `build_schematic.py`) and run it with `/opt/data/venvs/kicad11/bin/python build_schematic.py`:

```python
from kicad11_kit import SchematicBuilder, open_kicad

with open_kicad(load_libs=True) as (kc, paths):
    s = SchematicBuilder(kc, paths, "MyBoard.kicad_sch", title="MyBoard", rev="A", create=True)

    # Place standard symbols (pin numbers & names shown automatically on multi-pin parts)
    s.place("U1", "Regulator_Linear:MCP1700x-330xxTT", 76.2, 63.5,
            value="MCP1700-3302E", footprint="Package_TO_SOT_SMD:SOT-23",
            fields={"LCSC": "C5446", "MPN": "XC6206P332MR-G"})

    # Reference pins by number OR name — never calculate pin coordinates by hand
    s.ground_drop(s.pin("U1", "GND"))
    s.bypass_cap("C1", s.pin("U1", "VI"), value="4.7uF", side="left",
                 footprint="Capacitor_SMD:C_0805_2012Metric", fields={"LCSC": "C1779"})
    s.bypass_cap("C2", s.pin("U1", "VO"), value="10uF", side="right", rail="+3V3",
                 footprint="Capacitor_SMD:C_0805_2012Metric", fields={"LCSC": "C15850"})

    # RF filter / attenuator: left-to-right at 17.78 mm pitch, shunts vertical below
    chain = s.series_chain([
        {"ref": "R1", "lib_id": "Device:R_Small_US", "value": "0R", "footprint": "Resistor_SMD:R_0805_2012Metric"},
        {"ref": "L1", "lib_id": "Device:L_Small", "value": "680nH", "footprint": "Inductor_THT:L_Toroid_Vertical_L10.0mm_W5.0mm_P5.08mm"},
    ], x0=152.4, y=63.5, pitch=17.78)
    s.shunt_to_gnd("C3", "Device:C_Small", (chain[0][1].x + 3.81, 63.5), value="220pF",
                   footprint="Capacitor_THT:C_Disc_D5.0mm_W2.5mm_P5.00mm")

    # Auto-sized functional block rectangle + cleanly inset bold title
    s.block("POWER SUPPLY", refs=["U1", "C1", "C2"])

    # Fast 5 ms layout check (catches symbol/header/label overlaps before rendering!)
    lay = s.check_layout()
    assert lay["ok"], lay["findings"]

    erc = s.run_erc()
    assert erc["violation_count"] == 0, erc["violations"]
```

## Jason's Schematic Style Rules (Enforced by `SchematicBuilder`)

1. **Paper:** US Letter landscape (`USLetter`) by default. Keep ≤35-part circuits on **one** sheet. For larger circuits (45–80 parts like Sundial), use a clean multi-sheet hierarchy via `s.add_subsheet(...)` (with separate `SchematicBuilder` instances per child sheet) or `USLedger` landscape—never cram 60 parts into 180 global labels on a tiny sheet.
2. **Standard symbols & real part numbers:** Always use KiCad 11 standard libraries (`Device:R_Small_US`, `Device:C_Small`, `Device:L_Small`, `Device:LED_Small`, `power:GND`, `power:+3V3`, `power:PWR_FLAG`, real IC/connector symbols). Put the real MPN in `Value` when the spec specifies one—never generic descriptions like `"3.3V regulator"`. Pass `description=...` / `datasheet=...` directly to `s.place(...)` (or via `fields={"Description": ...}`) so KiCad updates the built-in fields cleanly.
3. **In-block orthogonal wires, not label spaghetti:** Connect components inside a functional block with drawn wires (`s.connect`, `s.wire`, `s.bypass_cap`, `s.series_chain` — `s.wire()` automatically routes orthogonal L-elbows so diagonal wires never occur). Use `s.label(..., kind="local")` only between blocks.
4. **Power & ground orientation:** Positive supply symbols point UP, `GND` points DOWN on a straight vertical wire (`s.ground_drop`). Bypass caps are vertical, ground-down, hanging off the IC supply wire beside the IC (`s.bypass_cap`). `PWR_FLAG` goes on its own short side wire (`s.pwr_flag`).
5. **Left-to-right RF signal flow:** Input on left, output on right; series parts horizontal at ~17.78 mm spacing (`s.series_chain`), shunt parts vertical below (`s.shunt_to_gnd`).
6. **Horizontal text & clean blocks:** `SchematicBuilder` keeps all Reference/Value text horizontal and aligns block titles inside the top-left border.

## Verification Gate (Phase 2 Exit Criteria)

Before moving to PCB layout:
1. **Save in place:** Write or promote the passing `.kicad_sch` directly into the project directory—never leave a passing rebuild sitting in `/opt/data/cache/scratch/` or a temp subdir!
2. `s.run_erc()` returns **0 violations** (add `s.no_connect(...)` on intentional NC pins and `s.pwr_flag(...)` on passive power inputs).
3. `s.export_renders("renders/")` and inspect **at most 1–2** PNGs with `vision_analyze` (one full-sheet check; only zoom in if a real collision is visible—never burn 10+ turns on vision crops).
4. Move immediately to `kicad-layout` (`sync-pcb` → place → route) once ERC=0 and the render is legible.
