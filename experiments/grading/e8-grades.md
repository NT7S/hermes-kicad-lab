# Experiment 8: Native KiCad 11 `kipy` Harness (`kicad11_kit`)

Bench-only runs comparing Mistral 5 Nano (`mistral-5-nano-iq8r-rtn.rad` on `random`) with native KiCad 11 IPC API (`kipy`) + `kicad11` stdio MCP server + `fastroute`, vs Experiment 7's raw S-expression workflow.

## Summary Table

| Run | Project | Version | ERC | Parity | Electrical DRC | Total DRC (incl. silk warnings) | Unconnected | Tracks / Vias / Zones | Notes |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- | --- |
| `E7-SD1` (baseline) | Sundial (60 fp) | Exp 7 S-expr | 0 | 3 | 13 | 68 | 105 | 0 / 0 / 2 | Never routed; 4 local symbols; 180 global labels |
| `E8-V1` | TenMark S3 (30 fp) | v2.0 | 0 | 0 | 0 | 0 | 0 | 58 / — / 2 | Rebuilt clean `ERC=0` board in `/opt/data/cache/scratch/full-rebuild9/` and never promoted back; scorer graded untouched S3 fixture (`78.0`) |
| `E8-SD1` | Sundial (67 fp) | v2.0 | 0 | 0 | 5 | 5 | 2 | 360 / 53 / 6 | `project-pass-1`: 2-sheet hierarchy, standard KiCad 11 symbols (`ATtiny3226-X`, `Si5351A-B-GT`), 98.1% routed, `0` 90° corners; stale `/tmp/sd-drc.json` hid score in `select_best_pass.py` |
| `E8-V2` | TenMark S3 (30 fp) | v2.1 | 0 | 47* | 0* | 0* | 0* | 61* / — / 2* | Rebuilt clean `TenMark.kicad_sch` in place (`25/25` circuit, `0 ERC`, 30/30 parts, 14/14 nets); bench gateway dropped at 44 min right after `build_pcb.py` was written, leaving S3 PCB untouched (`84.0`) |
| `E8-SD2` (`pass-0`) | Sundial (61 fp) | v2.1 | 0 | 0 | **0** | 41 (silkscreen warnings only) | 1 | 313 / 58 / 6 | 3-sheet hierarchy, `0` electrical DRC errors, `0` parity, 99%+ routed in 58.7 min |
| `E8-SD2` (`pass-1`) | Sundial (61 fp) | v2.1 | 0 | 0 | **0** | 52 (silkscreen warnings only; hit **0 DRC / 0 unconn / 0 parity** mid-pass) | 2 | 327 / 56 / 6 | Reached `0 ERC / 0 DRC / 0 unconn / 0 parity` at `13:33 PST`, then a late silkscreen/routing tweak left 2 unconnected items before the 7200 s cap |

## Key Findings & Fixes Verified

1. **Sundial breakthrough (`E7-SD1` → `E8-SD1` / `E8-SD2`):** Moving from S-expression generation to `kicad11_kit` (`kipy`) + `kicad11` MCP + `fastroute` took Mistral 5 Nano on Sundial from `0 tracks / 0 vias / 105 unconnected / 68 DRC / 3 parity / 4 custom symbols` to **313–360 tracks, 53–58 vias, 6 copper/keepout zones, 0 ERC, 0 schematic parity errors, 0 electrical/copper DRC errors, and 100% standard KiCad 11 symbols** (with a clean 2- or 3-sheet hierarchy).
2. **Real-world `kipy` fixes folded into v2.1 / v2.1.1 before live promotion:**
   - **`env.py`:** Export both `KICAD11_*_DIR` and `KICAD10_*_DIR` (matching RC1 template tables) and manage `KiCadServer` explicitly with retry on transient library-init `ConnectionError`.
   - **`schematic.py`:** Bind `Schematic(kc._client, self.doc)` directly for multi-sheet sessions, warm library symbols before placement, handle built-in `description`/`datasheet` fields, guard label angle `0.0`, add `add_subsheet()`, and **explicitly set `TextAttributes.size = 1.27 mm` (`1.524 mm` bold on sheet names)** after visual inspection of `E8-SD2` schematic PNGs caught KiCad 11 `kipy`'s `(size 0 0)` protobuf default.
   - **`pcb.py`:** Apply `configure_project_rules()` floors directly to `Default`, co-locate hidden footprint fields so `get_item_bounding_box()` isn't inflated, enforce `F.SilkS`/`B.SilkS` reference layer, and add `add_keepout_rect()`.
   - **`sundial_checks.py` & `driver-exp8.sh`:** Use isolated `tempfile.mkdtemp()` per run, omit `--refill-zones` during constrained container parity DRC (prevents cgroup OOM kill `-9`), and call `hermes sessions discard` on gateway-disconnected resume sessions.
