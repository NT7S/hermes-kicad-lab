#!/usr/bin/env python3
"""Structured JSON CLI for KiCad 11 kipy harness operations (`kicad11_kit.cli`).

Designed so local agents (Mistral 5 Nano / Hermes) can discover standard KiCad 11
symbols & footprints, run native forward annotation, check placement before routing,
auto-chamfer 90-degree corners, run fastroute, and get prioritized verification reports
in single deterministic calls.
"""

from __future__ import annotations

import argparse
import glob
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any

from kicad11_kit.env import ensure_kicad11_env, open_kicad
from kicad11_kit.library import (
    inspect_footprint,
    inspect_symbol,
    search_footprints,
    search_symbols,
)
from kicad11_kit.pcb import BoardBuilder


def _find_project_files(project_dir: str | Path) -> tuple[Path, Path | None, Path | None]:
    pdir = Path(project_dir).resolve()
    schs = sorted(pdir.glob("*.kicad_sch"))
    pcbs = sorted(pdir.glob("*.kicad_pcb"))
    return pdir, (schs[0] if schs else None), (pcbs[0] if pcbs else None)


def cmd_verify(project_dir: str, spec_path: str | None = None) -> dict[str, Any]:
    """Run ERC + DRC + parity + expanded checks and return a prioritized JSON summary.

    Crucial Sundial fix: separates hard PCB/schematic blockers (unrouted board, parity,
    ERC, DRC) from schematic polish findings so style nits never crowd out an unrouted PCB!
    """
    paths, _ = ensure_kicad11_env(isolated_config=False)
    pdir, sch, pcb = _find_project_files(project_dir)
    build = pdir / "build"
    build.mkdir(exist_ok=True)

    result: dict[str, Any] = {
        "project": str(pdir),
        "schematic": str(sch) if sch else None,
        "pcb": str(pcb) if pcb else None,
        "phase_status": {},
        "hard_blockers": [],
        "polish_findings": [],
    }

    if sch:
        erc_json = build / "erc.json"
        subprocess.run(
            [str(paths.kicad_cli), "sch", "erc", "--format", "json", "--severity-all", "-o", str(erc_json), str(sch)],
            capture_output=True,
            text=True,
            check=False,
        )
        erc_data = json.loads(erc_json.read_text(encoding="utf-8")) if erc_json.is_file() else {}
        erc_viols = [v for s in erc_data.get("sheets", []) for v in s.get("violations", [])]
        result["phase_status"]["erc_violations"] = len(erc_viols)
        if erc_viols:
            result["hard_blockers"].append(
                f"ERC has {len(erc_viols)} violation(s): "
                + "; ".join(v.get("description", v.get("type", "?")) for v in erc_viols[:8])
            )
    else:
        result["hard_blockers"].append("No .kicad_sch file found")

    if pcb:
        drc_json = build / "drc.json"
        subprocess.run(
            [
                str(paths.kicad_cli),
                "pcb",
                "drc",
                "--format",
                "json",
                "--severity-all",
                "--schematic-parity",
                "--refill-zones",
                "-o",
                str(drc_json),
                str(pcb),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        drc_data = json.loads(drc_json.read_text(encoding="utf-8")) if drc_json.is_file() else {}
        n_viol = len(drc_data.get("violations", []))
        n_unconn = len(drc_data.get("unconnected_items", []))
        n_parity = len(drc_data.get("schematic_parity", []))
        result["phase_status"].update(
            {"drc_violations": n_viol, "unconnected": n_unconn, "parity": n_parity}
        )
        if n_parity:
            result["hard_blockers"].append(
                f"PCB schematic parity has {n_parity} mismatch(es) — run `kicad11_kit sync-pcb`."
            )
        if n_unconn:
            result["hard_blockers"].append(
                f"PCB has {n_unconn} unconnected net item(s) — run `kicad11_kit route` (fastroute) before schematic polish!"
            )
        if n_viol:
            sample = "; ".join(v.get("type", "?") for v in drc_data.get("violations", [])[:8])
            result["hard_blockers"].append(f"PCB DRC has {n_viol} violation(s): {sample}")
    else:
        result["hard_blockers"].append("No .kicad_pcb file found — run `kicad11_kit sync-pcb`.")

    # Run expanded_check.py if present beside the repo or in helpers/
    exp_candidates = [
        Path(__file__).resolve().parent.parent / "checks" / "expanded_check.py",
        pdir / "helpers" / "expanded_check.py",
        Path("/opt/data/profiles/eddie-ee/skills/kicad/helpers/expanded_check.py"),
    ]
    exp_script = next((p for p in exp_candidates if p.is_file()), None)
    if exp_script:
        exp_json = build / "expanded_check.json"
        cmd = [sys.executable, str(exp_script), str(pdir), "--kicad-cli", str(paths.kicad_cli), "--json", str(exp_json)]
        if spec_path:
            cmd.extend(["--spec", spec_path])
        subprocess.run(cmd, capture_output=True, text=True, check=False)
        if exp_json.is_file():
            exp_data = json.loads(exp_json.read_text(encoding="utf-8"))
            result["polish_findings"] = exp_data.get("findings") or []

    result["clean"] = (len(result["hard_blockers"]) == 0) and (len(result["polish_findings"]) == 0)
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="kicad11-tool", description="KiCad 11 kipy harness CLI")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_ss = sub.add_parser("search-symbols", help="Search KiCad 11 standard symbol libraries")
    p_ss.add_argument("query")
    p_ss.add_argument("--lib", default=None)
    p_ss.add_argument("--limit", type=int, default=30)

    p_is = sub.add_parser("inspect-symbol", help="Inspect exact pins & metadata of a KiCad 11 symbol")
    p_is.add_argument("lib_id")

    p_sf = sub.add_parser("search-footprints", help="Search KiCad 11 standard footprint libraries")
    p_sf.add_argument("query")
    p_sf.add_argument("--lib", default=None)
    p_sf.add_argument("--limit", type=int, default=30)

    p_if = sub.add_parser("inspect-footprint", help="Inspect exact pads & span of a KiCad 11 footprint")
    p_if.add_argument("lib_id")

    p_sync = sub.add_parser("sync-pcb", help="Forward-annotate schematic to PCB natively via kipy")
    p_sync.add_argument("project_dir")

    p_cp = sub.add_parser("check-placement", help="Check footprint overlaps & bounds before routing")
    p_cp.add_argument("project_dir")

    p_ch = sub.add_parser("chamfer", help="Deterministically chamfer all 90-degree track corners to 45 degrees")
    p_ch.add_argument("project_dir")
    p_ch.add_argument("--chamfer-mm", type=float, default=0.35)

    p_st = sub.add_parser("stitch-gnd", help="Place clearance-checked GND stitching vias across board and refill zones")
    p_st.add_argument("project_dir")
    p_st.add_argument("--pitch-mm", type=float, default=5.0)
    p_st.add_argument("--net", default="GND")

    p_rt = sub.add_parser("route", help="Run fastroute + 45-degree chamfer + GND stitch + zone refill + parity DRC")
    p_rt.add_argument("project_dir")
    p_rt.add_argument("--clear", action="store_true")
    p_rt.add_argument("--dsn-move", action="append", default=[])
    p_rt.add_argument("--add-via", action="append", default=[])
    p_rt.add_argument("--max-time", type=float, default=None)
    p_rt.add_argument("--no-chamfer", action="store_true")
    p_rt.add_argument("--no-stitch", action="store_true")

    p_vf = sub.add_parser("verify", help="Run ERC + DRC + parity + expanded checks (prioritized)")
    p_vf.add_argument("project_dir")
    p_vf.add_argument("--spec", default=None)

    p_rn = sub.add_parser("render", help="Render schematic PDF/PNG and PCB top/bottom PNGs")
    p_rn.add_argument("project_dir")
    p_rn.add_argument("--out-dir", default=None)

    args = ap.parse_args(argv)

    if args.cmd == "search-symbols":
        print(json.dumps(search_symbols(args.query, lib=args.lib, limit=args.limit), indent=2))
        return 0
    if args.cmd == "inspect-symbol":
        print(json.dumps(inspect_symbol(args.lib_id), indent=2))
        return 0
    if args.cmd == "search-footprints":
        print(json.dumps(search_footprints(args.query, lib=args.lib, limit=args.limit), indent=2))
        return 0
    if args.cmd == "inspect-footprint":
        print(json.dumps(inspect_footprint(args.lib_id), indent=2))
        return 0

    pdir, sch, pcb = _find_project_files(args.project_dir)

    if args.cmd == "sync-pcb":
        if not sch:
            raise SystemExit(f"No .kicad_sch in {pdir}")
        target_pcb = pcb or sch.with_suffix(".kicad_pcb")
        with open_kicad(load_libs=True) as (kc, paths):
            from kipy.proto.common.types import DocumentType

            sch_doc = kc.open_document(str(sch), DocumentType.DOCTYPE_SCHEMATIC)
            bb = BoardBuilder(kc, paths, target_pcb, create=not target_pcb.exists(), sch_doc=sch_doc)
            res = bb.sync_from_schematic()
            bb.save()
            print(json.dumps(res, indent=2))
        return 0

    if args.cmd == "check-placement":
        if not pcb:
            raise SystemExit(f"No .kicad_pcb in {pdir}")
        with open_kicad(load_libs=False) as (kc, paths):
            bb = BoardBuilder(kc, paths, pcb, create=False)
            print(json.dumps(bb.check_placement(), indent=2))
        return 0

    if args.cmd == "chamfer":
        if not pcb:
            raise SystemExit(f"No .kicad_pcb in {pdir}")
        with open_kicad(load_libs=False) as (kc, paths):
            bb = BoardBuilder(kc, paths, pcb, create=False)
            res = bb.chamfer_90_corners(chamfer_mm=args.chamfer_mm)
            bb.save()
            print(json.dumps(res, indent=2))
        return 0

    if args.cmd == "stitch-gnd":
        if not pcb:
            raise SystemExit(f"No .kicad_pcb in {pdir}")
        with open_kicad(load_libs=False) as (kc, paths):
            bb = BoardBuilder(kc, paths, pcb, create=False)
            res = bb.stitch_ground_vias(net=args.net, pitch_mm=args.pitch_mm, refill=True)
            bb.save()
            print(json.dumps(res, indent=2))
        return 0

    if args.cmd == "route":
        if not pcb:
            raise SystemExit(f"No .kicad_pcb in {pdir}")
        with open_kicad(load_libs=False) as (kc, paths):
            bb = BoardBuilder(kc, paths, pcb, create=False)
            rt = bb.route_fastroute(
                clear=args.clear,
                dsn_moves=args.dsn_move,
                add_vias=args.add_via,
                max_time_s=args.max_time,
                promote_in_place=True,
            )
            chamfer_res = None
            stitch_res = None
            if rt.get("ok") and not args.no_chamfer:
                chamfer_res = bb.chamfer_90_corners()
            if rt.get("ok") and not args.no_stitch:
                stitch_res = bb.stitch_ground_vias(refill=False)
            if rt.get("ok"):
                bb.board.refill_zones()
                bb.save()
            drc_res = bb.run_drc(refill_zones=True)
            print(json.dumps({"route": rt, "chamfer": chamfer_res, "stitch_gnd": stitch_res, "drc": drc_res}, indent=2))
        return 0

    if args.cmd == "verify":
        print(json.dumps(cmd_verify(args.project_dir, spec_path=args.spec), indent=2))
        return 0

    if args.cmd == "render":
        od = Path(args.out_dir).resolve() if args.out_dir else (pdir / "renders")
        od.mkdir(parents=True, exist_ok=True)
        paths, _ = ensure_kicad11_env(isolated_config=False)
        out: dict[str, Any] = {}
        if sch:
            pdf = od / f"{sch.stem}.pdf"
            subprocess.run([str(paths.kicad_cli), "sch", "export", "pdf", "-o", str(pdf), str(sch)], check=False)
            subprocess.run([str(paths.kicad_cli), "sch", "export", "svg", "-o", str(od), str(sch)], check=False)
            out["schematic_pdf"] = str(pdf)
        if pcb:
            with open_kicad(load_libs=False) as (kc, _):
                bb = BoardBuilder(kc, paths, pcb, create=False)
                out["pcb_renders"] = bb.render(od)
        print(json.dumps(out, indent=2))
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
