"""Native KiCad 11 IPC API (kipy) harness adapter for Hermes / eddie-ee.

Provides high-level, deterministic Python builders and CLI/MCP tools over KiCad 11's
headless `kicad-cli api-server` and `kipy` bindings—eliminating manual S-expression
editing for schematics, forward annotation, PCB placement, zones, routing, and DRC.
"""

from kicad11_kit.env import (
    KiCad11Paths,
    ensure_kicad11_env,
    find_kicad11_paths,
    open_kicad,
)
from kicad11_kit.library import (
    inspect_footprint,
    inspect_symbol,
    search_footprints,
    search_symbols,
)
from kicad11_kit.pcb import BoardBuilder
from kicad11_kit.schematic import PinRef, SchematicBuilder

__all__ = [
    "BoardBuilder",
    "KiCad11Paths",
    "PinRef",
    "SchematicBuilder",
    "ensure_kicad11_env",
    "find_kicad11_paths",
    "inspect_footprint",
    "inspect_symbol",
    "open_kicad",
    "search_footprints",
    "search_symbols",
]
