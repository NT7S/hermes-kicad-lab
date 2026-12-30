#!/usr/bin/env python3
"""Minimal zero-dependency stdio MCP server exposing KiCad 11 kipy tools to Hermes.

Register in Hermes `config.yaml` under `mcp_servers:`:
  kicad11:
    command: /opt/data/venvs/kicad11/bin/python
    args: ["-m", "kicad11_kit.mcp_server"]
    env:
      PYTHONPATH: /opt/data/profiles/eddie-ee/skills/kicad/helpers
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from kicad11_kit.cli import cmd_verify
from kicad11_kit.env import open_kicad
from kicad11_kit.library import (
    inspect_footprint,
    inspect_symbol,
    search_footprints,
    search_symbols,
)
from kicad11_kit.pcb import BoardBuilder

TOOLS: list[dict[str, Any]] = [
    {
        "name": "kicad_search_symbols",
        "description": "Search KiCad 11 standard symbol libraries for matching Lib:Name identifiers.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "lib": {"type": "string"},
                "limit": {"type": "integer", "default": 25},
            },
            "required": ["query"],
        },
    },
    {
        "name": "kicad_inspect_symbol",
        "description": "Query KiCad 11 via kipy for exact pin numbers, names, coordinates, sides, electrical types, and default footprint.",
        "inputSchema": {
            "type": "object",
            "properties": {"lib_id": {"type": "string"}},
            "required": ["lib_id"],
        },
    },
    {
        "name": "kicad_search_footprints",
        "description": "Search KiCad 11 standard footprint libraries for matching Lib:Footprint identifiers.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "lib": {"type": "string"},
                "limit": {"type": "integer", "default": 25},
            },
            "required": ["query"],
        },
    },
    {
        "name": "kicad_inspect_footprint",
        "description": "Query KiCad 11 via kipy for exact pad coordinates and span of a footprint.",
        "inputSchema": {
            "type": "object",
            "properties": {"lib_id": {"type": "string"}},
            "required": ["lib_id"],
        },
    },
    {
        "name": "kicad_sync_pcb",
        "description": "Run native KiCad 11 forward annotation (update_board_from_schematic) so the PCB matches the schematic with 0 parity errors.",
        "inputSchema": {
            "type": "object",
            "properties": {"project_dir": {"type": "string"}},
            "required": ["project_dir"],
        },
    },
    {
        "name": "kicad_check_placement",
        "description": "Pre-routing gate: check PCB footprint overlaps and board bounds via kipy.",
        "inputSchema": {
            "type": "object",
            "properties": {"project_dir": {"type": "string"}},
            "required": ["project_dir"],
        },
    },
    {
        "name": "kicad_route_board",
        "description": "Route PCB with fastroute, deterministically chamfer any 90-degree corners to 45 degrees via kipy, place clearance-checked GND stitching vias, refill zones, and run schematic-parity DRC.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_dir": {"type": "string"},
                "clear": {"type": "boolean", "default": False},
                "dsn_moves": {"type": "array", "items": {"type": "string"}},
                "add_vias": {"type": "array", "items": {"type": "string"}},
                "no_stitch": {"type": "boolean", "default": False},
            },
            "required": ["project_dir"],
        },
    },
    {
        "name": "kicad_verify_project",
        "description": "Run ERC, schematic-parity DRC, and expanded checks, separating hard blockers (unrouted board, parity, ERC/DRC) from polish findings.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "project_dir": {"type": "string"},
                "spec_path": {"type": "string"},
            },
            "required": ["project_dir"],
        },
    },
]


def _call_tool(name: str, args: dict[str, Any]) -> Any:
    if name == "kicad_search_symbols":
        return search_symbols(args["query"], lib=args.get("lib"), limit=int(args.get("limit", 25)))
    if name == "kicad_inspect_symbol":
        return inspect_symbol(args["lib_id"])
    if name == "kicad_search_footprints":
        return search_footprints(args["query"], lib=args.get("lib"), limit=int(args.get("limit", 25)))
    if name == "kicad_inspect_footprint":
        return inspect_footprint(args["lib_id"])
    if name == "kicad_sync_pcb":
        pdir = Path(args["project_dir"]).resolve()
        sch = sorted(pdir.glob("*.kicad_sch"))[0]
        pcb = sorted(pdir.glob("*.kicad_pcb"))[0] if list(pdir.glob("*.kicad_pcb")) else sch.with_suffix(".kicad_pcb")
        with open_kicad(load_libs=True) as (kc, paths):
            from kipy.proto.common.types import DocumentType

            sch_doc = kc.open_document(str(sch), DocumentType.DOCTYPE_SCHEMATIC)
            bb = BoardBuilder(kc, paths, pcb, create=not pcb.exists(), sch_doc=sch_doc)
            res = bb.sync_from_schematic()
            bb.save()
            return res
    if name == "kicad_check_placement":
        pdir = Path(args["project_dir"]).resolve()
        pcb = sorted(pdir.glob("*.kicad_pcb"))[0]
        with open_kicad(load_libs=False) as (kc, paths):
            return BoardBuilder(kc, paths, pcb, create=False).check_placement()
    if name == "kicad_route_board":
        pdir = Path(args["project_dir"]).resolve()
        pcb = sorted(pdir.glob("*.kicad_pcb"))[0]
        with open_kicad(load_libs=False) as (kc, paths):
            bb = BoardBuilder(kc, paths, pcb, create=False)
            rt = bb.route_fastroute(
                clear=bool(args.get("clear", False)),
                dsn_moves=args.get("dsn_moves") or (),
                add_vias=args.get("add_vias") or (),
                promote_in_place=True,
            )
            ch = None
            st = None
            if rt.get("ok"):
                ch = bb.chamfer_90_corners()
                if not bool(args.get("no_stitch", False)):
                    st = bb.stitch_ground_vias(refill=False)
                bb.board.refill_zones()
                bb.save()
            return {"route": rt, "chamfer": ch, "stitch_gnd": st, "drc": bb.run_drc(refill_zones=True)}
    if name == "kicad_verify_project":
        return cmd_verify(args["project_dir"], spec_path=args.get("spec_path"))
    raise ValueError(f"Unknown tool: {name}")


def _send(obj: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        req = json.loads(line)
        req_id = req.get("id")
        method = req.get("method")
        params = req.get("params") or {}
        if method == "initialize":
            _send(
                {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "kicad11-kit", "version": "0.1.0"},
                    },
                }
            )
        elif method == "notifications/initialized":
            continue
        elif method == "tools/list":
            _send({"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}})
        elif method == "tools/call":
            try:
                out = _call_tool(params["name"], params.get("arguments") or {})
                _send(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {"content": [{"type": "text", "text": json.dumps(out, indent=2)}]},
                    }
                )
            except Exception as e:
                _send(
                    {
                        "jsonrpc": "2.0",
                        "id": req_id,
                        "result": {"isError": True, "content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}]},
                    }
                )
        elif req_id is not None:
            _send({"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Unknown method: {method}"}})


if __name__ == "__main__":
    main()
