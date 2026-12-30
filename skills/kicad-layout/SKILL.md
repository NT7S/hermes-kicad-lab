---
name: kicad-layout
description: Place, forward-annotate, route, and verify KiCad 11 PCBs using native kipy (kicad11_kit) and fastroute.
version: 2.2.0
author: Hermes
license: MIT
metadata:
  hermes:
    tags: [KiCad, KiCad11, kipy, PCB, Routing, fastroute, Silkscreen]
    related_skills: [kicad-schematic, kicad-headless]
---

# KiCad 11 PCB Placement & Routing (`kipy` + `fastroute`)

**Core Rule:** Never build `.kicad_pcb` files or netlists by hand. Use **`kicad11_kit.BoardBuilder`** (native KiCad 11 `kipy` IPC API) for forward annotation, board outline, design rules/netclasses, footprint placement, keepouts, copper pours, locked RF tracks, and 45° corner chamfering, plus **`fastroute`** for routing.

## Phased PCB Workflow (Follow in Exact Order)

### Phase 3 — Forward Annotate & Place (Get `parity=0` and `overlaps=0` Before Routing)

Write a reproducible script (e.g. `build_pcb.py`) and run it with `/opt/data/venvs/kicad11/bin/python build_pcb.py`:

```python
from kicad11_kit import BoardBuilder, open_kicad
from kipy.proto.common.types import DocumentType

with open_kicad(load_libs=True) as (kc, paths):
    sch_doc = kc.open_document("MyBoard.kicad_sch", DocumentType.DOCTYPE_SCHEMATIC)
    b = BoardBuilder(kc, paths, "MyBoard.kicad_pcb", create=True, sch_doc=sch_doc)

    # 1. Native KiCad 11 forward annotation -> guarantees 0 schematic parity errors!
    b.sync_from_schematic()

    # 2. Board outline, origin, and .kicad_pro rules + RF/Power netclasses
    b.set_origin(0.0, 0.0)
    b.set_outline_rect(64.0, 50.0, corner_radius_mm=2.5, centered=True)
    b.save()
    b.configure_project_rules(
        min_clearance_mm=0.2,
        min_track_width_mm=0.2,
        min_via_diameter_mm=0.6,
        min_via_drill_mm=0.3,
        min_copper_edge_mm=0.5,
        netclasses={
            "RF_50OHM": {"track_width": 0.5, "clearance": 0.25},
            "POWER": {"track_width": 0.4, "clearance": 0.2},
        },
        netclass_assignments={"/RF_OUT": ["RF_50OHM"], "+3V3": ["POWER"]},
    )

    # 3. Place footprints cleanly (horizontal F.SilkS refs enforced automatically)
    b.place_many({
        "H1": {"x": -27.0, "y": -20.0, "lock": True},
        "J1": {"x": 32.0, "y": 0.0, "rot": 0, "lock": True},
        "U1": {"x": -10.0, "y": 0.0, "rot": 0},
    })
    # Place bypass caps directly relative to target IC pads (< 2.0 mm pad-to-pad)
    b.place_near("C1", "U1", target_pad="3", dx=-2.5, dy=0.0, rot=90)

    # 4. Mounting-hole / RF keepouts & GND pour
    b.add_keepout_circle(-27.0, -20.0, 8.0)
    # Use b.add_keepout_rect(x0, y0, x1, y1) for rectangular keepouts (supercaps, antennas)
    # On dense 2-layer boards, prefer solid B.Cu GND pour (avoids F.Cu peninsula islands);
    # add_copper_pour defaults to island_mode="always" so floating dead copper slivers are removed.
    b.add_copper_pour(net="GND", layers=("B.Cu",), clearance_mm=0.25, edge_inset_mm=0.5)

    # 5. Board branding (F.SilkS) + sequential copper revision (F.Cu)
    b.add_text("MyBoard  NT7S 2026", 0.0, -22.0, layer="F.SilkS")
    b.add_text("CERN-OHL-S v2", 0.0, 22.0, layer="F.SilkS")
    b.add_text("Rev A", 18.0, -22.0, layer="F.Cu")

    # 6. Pre-routing placement gate — fix overlaps BEFORE routing!
    pl = b.check_placement()
    print(pl)
    b.save()
```

### Phase 4 — Route with `fastroute` + Deterministic 45° Chamfer + DRC

If the spec requires a straight controlled-impedance RF path (e.g. `1.5 mm` or `0.5 mm` 50 Ω trace), either assign those nets to `RF_50OHM` in `configure_project_rules()` OR pre-route them with `b.add_track(..., locked=True)` + `b.stitch_gnd_along(...)` before running `route` without `--clear`.

Run routing + deterministic 45° corner chamfering + clearance-checked GND island stitching + zone refill + schematic-parity DRC in one call:

```bash
PY=/opt/data/venvs/kicad11/bin/python
$PY -m kicad11_kit.cli route . --clear
```

- For edge-mount SMA connectors whose pad center sits on `Edge.Cuts`, pass `--dsn-move J1,-1.0,0` (temporary routing-only shift; never moves the real footprint).
- For single-layer edge GND pads that report `starved_thermal`, pass `--add-via GND,X,Y`.
- **Keep `fastroute` tracks.** Never discard `fastroute` output to hand-code perimeter loops around the board edge.
- **Never waste turns writing manual 90°-corner or GND-island stitching scripts:** `kicad11_kit.cli route` runs `chamfer_90_corners()` AND `stitch_ground_vias()` deterministically via `kipy` (also callable standalone via `kicad11_kit.cli chamfer .` and `kicad11_kit.cli stitch-gnd .` or `b.stitch_ground_vias()`).

### Phase 5 — Silkscreen Polish, Final Verification & Renders

```bash
PY=/opt/data/venvs/kicad11/bin/python
# Fix any clipped/missing silkscreen or vertical refs deterministically if flagged:
python3 helpers/silk_helpers.py check .
# Full prioritized verification (hard blockers first, polish second):
$PY -m kicad11_kit.cli verify .
# Render top/bottom blue-soldermask PNGs & schematic PDF:
$PY -m kicad11_kit.cli render . --out-dir renders
```

## Jason's PCB Presentation Rules

- **Blue soldermask** in renders and fab notes.
- **Top silkscreen (`F.SilkS`):** horizontal (`0°`) reference designators, board name, `NT7S <year>` (or `Etherkit LLC <year>` + `etherkit.com`), and open-hardware license (`CC-BY-SA 4.0` or `CERN-OHL-S v2`).
- **Copper revision (`F.Cu`):** `Rev A`, `Rev B`, ... (never numeric).
- **Routing:** 0/45/90/135° segments only; **0 ninety-degree corners** on any net.
- **Save in place & vision cap:** Always save/promote final `.kicad_pcb`, `.kicad_pro`, `.kicad_sch`, and renders directly into the active project folder (never leave them in scratch dirs). Keep `vision_analyze` to **1–2 checks** per phase.
- **Done criteria:** `kicad11_kit.cli verify` reports `hard_blockers: []` (`erc_violations: 0`, `drc_violations: 0`, `unconnected: 0`, `parity: 0`) and visually clean renders.
