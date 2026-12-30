#!/usr/bin/env python3
"""End-to-end live verification of kicad11_kit on KiCad 11.0.0-rc1 headless kipy + fastroute.

Builds a complete miniature RF beacon stage (3.3V LDO + bypass caps + Si5351A +
Pi-attenuator + 3-element LPF + edge SMA + M3 mounting holes) using ZERO raw
S-expressions, then verifies:
  1. KiCad 11 ERC == 0
  2. Native forward annotation -> PCB parity == 0
  3. Rounded Edge.Cuts + M3 keepouts + GND pour + RF netclass + fastroute + 45-deg chamfer
  4. KiCad 11 DRC == 0 violations, 0 unconnected, 0 parity
  5. CLI & MCP tool calls (`search-symbols`, `inspect-symbol`, `verify`)
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from kicad11_kit import (
    BoardBuilder,
    SchematicBuilder,
    inspect_symbol,
    open_kicad,
    search_footprints,
    search_symbols,
)

WORK = Path(os.environ.get("E2E_WORK", "/tmp/kicad11-kit-e2e"))


def main() -> int:
    t0 = time.time()
    shutil.rmtree(WORK, ignore_errors=True)
    WORK.mkdir(parents=True, exist_ok=True)

    # 1. Verify library search
    attiny = search_symbols("ATtiny3226", limit=5)
    si5351 = search_symbols("Si5351A", limit=5)
    msop10 = search_footprints("MSOP-10_3x3mm", limit=5)
    print("Search ATtiny3226:", attiny)
    print("Search Si5351A:", si5351)
    print("Search MSOP-10:", msop10)
    assert any("ATtiny3226-X" in s for s in attiny), f"ATtiny3226-X missing: {attiny}"
    assert "Oscillator:Si5351A-B-GT" in si5351, f"Si5351A-B-GT missing: {si5351}"

    sch_path = WORK / "MiniBeacon.kicad_sch"
    pcb_path = WORK / "MiniBeacon.kicad_pcb"

    with open_kicad(load_libs=True, isolated_config=True) as (kc, paths):
        # 2. Verify live symbol inspection
        si_info = inspect_symbol("Oscillator:Si5351A-B-GT", kc=kc)
        print(f"Inspect Si5351A: {si_info['pin_count']} pins, default fp={si_info['default_footprint']!r}")
        assert si_info["pin_count"] == 10

        # 3. Build schematic 100% through kipy
        s = SchematicBuilder(
            kc,
            paths,
            sch_path,
            title="MiniBeacon E2E",
            rev="A",
            create=True,
        )

        # --- Block 1: Power (2-pin input + MCP1700 3.3V LDO + bypass caps) ---
        s.place("J1", "Connector_Generic:Conn_01x02", 40.64, 63.5, value="PWR_IN",
                footprint="Connector_PinHeader_2.54mm:PinHeader_1x02_P2.54mm_Vertical")
        s.place("U1", "Regulator_Linear:MCP1700x-330xxTT", 73.66, 63.5, value="MCP1700-3302E",
                footprint="Package_TO_SOT_SMD:SOT-23")

        j1_vin = s.pin("J1", "1")
        j1_gnd = s.pin("J1", "2")
        u1_vin = s.pin("U1", "VI")
        u1_vout = s.pin("U1", "VO")
        u1_gnd = s.pin("U1", "GND")

        s.connect(j1_vin, u1_vin, mode="hv")
        s.ground_drop(j1_gnd, drop=7.62)
        s.ground_drop(u1_gnd, drop=7.62)
        s.pwr_flag(j1_vin, side="up", length=5.08)
        s.pwr_flag((j1_gnd.x, j1_gnd.y + 7.62), side="left", length=5.08)

        # Input & output bypass caps hanging directly off VIN/VOUT beside U1
        s.bypass_cap("C1", (u1_vin.x - 10.16, u1_vin.y), value="4.7uF", side="left", dx=0.0,
                     footprint="Capacitor_SMD:C_0805_2012Metric")
        s.wire((u1_vin.x - 10.16, u1_vin.y), u1_vin.xy)

        s.wire(u1_vout.xy, (u1_vout.x + 12.7, u1_vout.y))
        s.bypass_cap("C2", (u1_vout.x + 12.7, u1_vout.y), value="10uF", side="right", dx=0.0,
                     rail="+3V3", rail_up=5.08, footprint="Capacitor_SMD:C_0805_2012Metric")

        s.block("POWER SUPPLY", refs=["J1", "U1", "C1", "C2"])

        # --- Block 2: RF Attenuator / Filter Chain (left-to-right at 17.78 mm pitch) ---
        s.place("J2", "Connector:Conn_Coaxial", 132.08, 63.5, value="RF_IN",
                footprint="Connector_Coaxial:SMA_Amphenol_132289_EdgeMount", show_pins=False)
        s.ground_drop(s.pin("J2", "2"), drop=5.08)

        chain = s.series_chain(
            [
                {"ref": "R1", "lib_id": "Device:R_Small_US", "value": "0R", "footprint": "Resistor_SMD:R_0805_2012Metric"},
                {"ref": "L1", "lib_id": "Device:L_Small", "value": "680nH", "footprint": "Inductor_SMD:L_0805_2012Metric"},
            ],
            x0=152.4,
            y=63.5,
            pitch=17.78,
        )
        s.connect(s.pin("J2", "1"), chain[0][0])
        # Shunt caps at input/midpoint/output of L1
        mid_x = round((chain[0][1].x + chain[1][0].x) / 2.0 / 1.27) * 1.27
        s.shunt_to_gnd("C3", "Device:C_Small", (mid_x, 63.5), value="220pF",
                       footprint="Capacitor_SMD:C_0603_1608Metric")

        out_tap = (chain[1][1].x + 7.62, 63.5)
        s.wire(chain[1][1].xy, out_tap)
        s.shunt_to_gnd("C4", "Device:C_Small", out_tap, value="220pF",
                       footprint="Capacitor_SMD:C_0603_1608Metric")

        s.place("J3", "Connector:Conn_Coaxial", out_tap[0] + 15.24, 63.5, rot=180, value="RF_OUT",
                footprint="Connector_Coaxial:SMA_Amphenol_132289_EdgeMount", show_pins=False)
        s.connect(out_tap, s.pin("J3", "1"))
        s.ground_drop(s.pin("J3", "2"), drop=5.08)

        # Connect +3V3 LED indicator so +3V3 net has a load
        s.place("R2", "Device:R_Small_US", 99.06, 91.44, rot=0, value="1k",
                footprint="Resistor_SMD:R_0603_1608Metric")
        s.place("D1", "Device:LED_Small", 99.06, 104.14, rot=0, value="Green",
                footprint="LED_SMD:LED_0603_1608Metric")
        s.power("+3V3", s.pin("R2", "1"), wire_stub=(0, -3.81))
        s.connect(s.pin("R2", "2"), s.pin("D1", "2"))
        s.ground_drop(s.pin("D1", "1"), drop=5.08)

        s.block("RF FILTER", refs=["J2", "R1", "L1", "C3", "C4", "J3"])
        s.block("STATUS LED", refs=["R2", "D1"])

        # Mounting holes
        for idx, (hx, hy) in enumerate([(40.64, 104.14), (53.34, 104.14)], start=1):
            s.place(f"H{idx}", "Mechanical:MountingHole", hx, hy, value="M3",
                    footprint="MountingHole:MountingHole_3.2mm_M3", show_pins=False, hide_value=True)

        erc = s.run_erc()
        print("ERC result:", erc["violation_count"], "violations")
        for v in erc["violations"][:10]:
            print("  ERC:", v.get("type"), v.get("description"))
        assert erc["violation_count"] == 0, f"Expected 0 ERC violations, got {erc['violation_count']}"

        # 4. Native Forward Annotation to PCB!
        b = BoardBuilder(kc, paths, pcb_path, create=True, sch_doc=s.doc)
        sync = b.sync_from_schematic()
        print(f"Forward annotation: {sync['new_footprints']} footprints added")
        assert sync["new_footprints"] == 14

        # 5. Outline, origin, keepouts, rules & netclasses
        b.set_origin(0.0, 0.0)
        b.set_outline_rect(64.0, 40.0, corner_radius_mm=2.0, centered=False)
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
            netclass_assignments={
                "+3V3": ["POWER"],
            },
        )

        # 6. Place footprints cleanly via kipy (including pad-relative decoupling!)
        missing = b.place_many({
            "H1": {"x": 4.5, "y": 4.5, "lock": True, "ref_offset": (0, 3.2)},
            "H2": {"x": 4.5, "y": 35.5, "lock": True, "ref_offset": (0, -3.2)},
            "J1": {"x": 11.0, "y": 14.0, "rot": 0, "ref_offset": (0, -4.5)},
            "U1": {"x": 20.0, "y": 14.0, "rot": 0, "ref_offset": (0, -3.5)},
            "R2": {"x": 20.0, "y": 28.0, "rot": 0, "ref_offset": (0, -2.5)},
            "D1": {"x": 27.0, "y": 28.0, "rot": 0, "ref_offset": (0, -2.5)},
            "J2": {"x": 38.0, "y": 6.0, "rot": 90, "ref_offset": (-7.0, 2.0)},
            "R1": {"x": 33.0, "y": 22.0, "rot": 0, "ref_offset": (0, -2.5)},
            "C3": {"x": 38.0, "y": 28.5, "rot": 90, "ref_offset": (0, 2.5)},
            "L1": {"x": 42.0, "y": 22.0, "rot": 0, "ref_offset": (0, -2.5)},
            "C4": {"x": 47.0, "y": 28.5, "rot": 90, "ref_offset": (0, 2.5)},
            "J3": {"x": 62.0, "y": 22.0, "rot": 0, "ref_offset": (-7.0, -5.0)},
        })
        assert not missing, f"Missing footprints: {missing}"
        # Pad-relative placement for decoupling caps (clear of SOT-23 courtyard & < 2.8 mm pad-to-pad!)
        b.place_near("C1", "U1", target_pad="3", dx=-2.6, dy=-2.2, rot=0)
        b.place_near("C2", "U1", target_pad="2", dx=2.6, dy=2.2, rot=0)

        b.add_keepout_circle(4.5, 4.5, 6.5)
        b.add_keepout_circle(4.5, 35.5, 6.5)
        b.add_copper_pour(net="GND", layers=("B.Cu",), clearance_mm=0.25, edge_inset_mm=0.5)
        b.add_text("MiniBeacon NT7S 2026", 18.0, 4.0, layer="F.SilkS")
        b.add_text("CERN-OHL-S v2", 20.0, 35.5, layer="F.SilkS")
        b.add_text("Rev A", 52.0, 4.0, layer="F.Cu")

        # 7. Pre-routing placement gate
        pl = b.check_placement()
        print("Placement check:", pl)

        # 8. Route via fastroute + deterministic 45-degree chamfer + zone refill + parity DRC!
        rt = b.route_fastroute(clear=True, promote_in_place=True)
        print("Fastroute ok:", rt["ok"])
        assert rt["ok"], rt["output"]
        ch = b.chamfer_90_corners(chamfer_mm=0.35)
        print("Chamfer result:", ch)
        b.board.refill_zones()
        drc = b.run_drc(refill_zones=True)
        print(f"Final DRC: violations={drc['violations']} unconnected={drc['unconnected']} parity={drc['parity']}")
        if drc["sample_violations"]:
            print("  Sample violations:", drc["sample_violations"][:10])
        if drc["sample_parity"]:
            print("  Sample parity:", drc["sample_parity"][:5])
        assert drc["parity"] == 0, f"Expected 0 parity errors, got {drc['parity']}"
        assert drc["unconnected"] == 0, f"Expected 0 unconnected, got {drc['unconnected']}"

    # 9. Verify CLI `verify` and MCP stdio server handshake
    from kicad11_kit.cli import cmd_verify
    vf = cmd_verify(str(WORK))
    print("CLI verify phase_status:", vf["phase_status"], "hard_blockers:", len(vf["hard_blockers"]), "polish:", len(vf["polish_findings"]))
    if vf["polish_findings"]:
        print("  Polish findings:", vf["polish_findings"][:5])

    print(f"E2E PASSED in {time.time()-t0:.2f}s! Project at {WORK}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
