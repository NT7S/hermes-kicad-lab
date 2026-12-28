# Experiment 8: Native KiCad 11 `kipy` Harness (`kicad11_kit`)

Bench-only experiment replacing raw S-expression generation with native KiCad 11 IPC API (`kipy`) adapters. Live `eddie-ee` is not modified by this bench setup.

## What changed over Exp 7

1. **Fixed headless KiCad 11 library initialization:** `kicad11_kit.env.ensure_kicad11_env()` copies KiCad 11's template `sym-lib-table` and `fp-lib-table` into `$XDG_CONFIG_HOME/kicad/11.0/` and sets `KICAD11_SYMBOL_DIR` / `KICAD11_FOOTPRINT_DIR` so `load_all_libraries()` loads all 378 standard libraries instead of `0/0`.
2. **Native `kipy` Schematic & PCB Builders (`kicad11_kit/`):**
   - `search-symbols` / `inspect-symbol` / `search-footprints` / `inspect-footprint` (CLI + optional MCP server `kicad11_kit.mcp_server`).
   - `SchematicBuilder` places standard KiCad 11 symbols via `place_symbol_from_library` (derived symbols work natively), resolves pins by name or number in exact sheet coordinates, works around KiCad 11.0.0-rc1's `UpdateItems` `definition` lib_id-stripping bug, enforces horizontal text alignment, straight ground drops, vertical ground-down bypass caps, 17.78 mm RF series spacing, and auto-sized blocks.
   - `BoardBuilder` runs native KiCad 11 forward annotation (`update_board_from_schematic`) for guaranteed 0 parity errors, configures `.kicad_pro` design rules & RF/Power netclasses, provides pad-relative decoupling placement (`place_near`), rounded `Edge.Cuts`, circular keepouts, GND pours, locked RF tracks, GCPW via stitching, pre-routing overlap check (`check_placement`), `fastroute` integration, and deterministic 45° corner chamfering via `kipy`.
3. **Prioritized resume findings (`write_resume_message`):** Hard blockers (unrouted board / unconnected nets, parity mismatches, ERC, DRC) are ALWAYS placed first in resume messages so schematic polish nits can never starve PCB routing as happened in `E7-SD1`.
4. **General open-hardware license check:** `consistency_silk_checks.py` now recognizes `CERN-OHL`, `MIT`, `GPL`, `Apache`, `BSD`, and `TAPR` in addition to `CC-BY`.
5. **Streamlined, non-contradictory `kicad-schematic` v2.1 and `kicad-layout` v2.1 skills** (in-place save discipline, 1–2 `vision_analyze` budget per phase, multi-sheet `add_subsheet()`, and `add_keepout_rect()`).

See [../grading/e8-grades.md](../grading/e8-grades.md) for measured `E8-V1`, `E8-SD1`, `E8-V2`, and `E8-SD2` results.
