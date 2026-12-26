---
name: kicad-layout
description: Use when placing or routing KiCad PCB layouts.
version: 1.1.0
author: Hermes
license: MIT
metadata:
  hermes:
    tags: [KiCad, PCB, Routing, Silkscreen]
    related_skills: [kicad-pcb, kicad-export, layout-placement]
---

# KiCad PCB Placement and Routing

## Jason's routing rules (required)

- Try fastroute first for routing, on a staging copy of the board.
- fastroute 0.2.0 works with KiCad 11 through `/opt/data/tools/fastroute-kicad11/fastroute_kicad11.py` (tested 2026-12-24 on stripped copies of the TenMark run 1, run 2 and run 3 boards). Do not use `route_cli.py`: it needs `pcbnew`, which KiCad 11 does not provide here. The tool copies the project to a new `--out-dir`, exports the DSN with KiCad 11 `kicad-cli`, routes with `/opt/data/tools/fastroute-0.2.0/fastroute --router.max_bend_angle=45`, imports the SES tracks and vias by editing the board file, refills zones, and runs KiCad 11 DRC with schematic parity. It never modifies the input board. `--out-dir` must not already exist.
- Normal command:
  `python3 /opt/data/tools/fastroute-kicad11/fastroute_kicad11.py BOARD.kicad_pcb --out-dir OUT_DIR --clear`
  `--clear` removes unlocked tracks, vias and arcs on the copy before routing and keeps locked ones. Omit `--clear` to route only what is still open. The minimum trace width defaults to the project's `min_track_width`.
- Edge-mount SMA whose pad centers sit on the board outline, as on the run 3 board where J2 is at x = 50 on a 50 mm board: fastroute reports the pins on or outside the outline and leaves `/RF_OUT` and the J2 GND pads unrouted. Use a routing-only move in the temporary DSN, and keep the shift smaller than the inward copper of the pad so the imported track still ends inside the real pad. For that J2, `--dsn-move=J2,-1.0,0` worked. Do not move the footprint on the board, and do not loosen edge clearance or other board rules.
- GND with pours: leave GND to the pours. If a GND pad is copper on one layer only and lies on the board edge, the front pour may give it only one thermal spoke, and DRC reports `starved_thermal`. Add a GND stitching via on that pad, inside the board, the way run 3 did: `--add-via=GND,48,10.75 --add-via=GND,48,19.25`. Pads that have copper on both F.Cu and B.Cu, as on runs 1 and 2, connected through the pours without extra vias. The run 3 command that passed DRC under the original rules:
  `python3 /opt/data/tools/fastroute-kicad11/fastroute_kicad11.py BOARD.kicad_pcb --out-dir OUT_DIR --clear --dsn-move=J2,-1.0,0 --add-via=GND,48,10.75 --add-via=GND,48,19.25`
- Limits: the router uses the netclass width it sees, which was 0.2 mm on these boards. Run 2 defines an RF class of 0.5 mm, but no net is assigned to it, so RF traces came out at 0.2 mm. After routing, inspect RF nets. If an RF path is too thin, too long, or badly shaped, reroute that net manually at the intended width. A locked track is kept and exported as fixed wiring, but in one test the router left a locked +3V3 segment dangling, so check DRC after routing a board that has locked tracks. If the tool leaves unconnected items or DRC errors, say what failed and finish that part manually. Do not treat a SES file as a finished board, and do not switch to FreeRouting or another autorouter unless Jason asks.
- Every trace segment must be at 0, 45, 90 or 135 degrees. No arbitrary angles, on any net.
- No 90-degree corners on any net, including power and CC nets. Chamfer every 90-degree corner to 45 degrees.
- Keep the tracks that fastroute produced. Do not discard all fastroute tracks and replace them with hand-coded routes.
- Do not hand-code a perimeter loop around the board edge. Avoid perimeter detours.
- Keep fastroute's non-RF routes. Only manually reroute an RF or high-speed net when fastroute's path is electrically poor, and then reroute only that net.
- Before reporting the board done, run the finish check; it measures segment angles and flags off-grid segments and 90-degree corners on signal nets.


Use this skill to place and route KiCad PCBs with Jason's presentation and routing preferences. It does not replace schematic review, electrical validation, mechanical review, or fabrication approval. It uses the KiCad CLI and `pcbnew`; fastroute is the first choice for routing, through the KiCad 11 tool in Jason's routing rules above.

## When to Use

- Place or route a KiCad PCB.
- Apply blue soldermask, top-silkscreen reference designators, board branding, or copper revision labels.
- Try fastroute first for routing, and keep every trace segment at 0, 45, 90 or 135 degrees with no arbitrary angles.
- No 90-degree corners in signal traces; chamfer them with 45-degree bends.
- Review a PCB before DRC or fabrication export.

## Prerequisites

- KiCad CLI and, for scripting, KiCad Python with `pcbnew`.
- The canonical `.kicad_pcb`; `.kicad_pro` and `.kicad_dru` when present.
- fastroute 0.2.0 is installed at `/opt/data/tools/fastroute-0.2.0/fastroute`. Do not build it with cargo. The KiCad 11 flow is `/opt/data/tools/fastroute-kicad11/fastroute_kicad11.py`.
- The documented fastroute KiCad plugin uses the classic `pcbnew` Python API (KiCad 7–10); verify compatibility with the project's KiCad version before relying on it.
- No credentials are required.

## How to Run

Invoke commands through the `terminal` tool. Use `read_file`, `write_file`, and `patch` for board edits, and `vision_analyze` for rendered inspection.

Run fastroute on a staging copy with the KiCad 11 tool. `--out-dir` must be a new directory:

```bash
python3 /opt/data/tools/fastroute-kicad11/fastroute_kicad11.py board.kicad_pcb --out-dir build/fastroute-routed --clear
```

If preparing DSN manually, use the source-supported `(snap_angle fortyfive_degree)` rule.

## Quick Reference

- Blue soldermask in every render and fabrication/order preview.
- `F.Silkscreen`: reference designators, normally at 0° in the normal top view.
- `F.Silkscreen`: board name, author/year, and license; add `etherkit.com` for Etherkit-org boards.
- `F.Cu`: `Rev A`, `Rev B`, and subsequent sequential letters.
- NT7S org author text: `NT7S <year>`; Etherkit org author text: `Etherkit LLC <year>`.
- `(snap_angle fortyfive_degree)` for Specctra 45-degree routing.
- `--router.max_bend_angle=45` for fastroute corner chamfering.
- Omit `--clear` to route only the open connections and keep the existing tracks.

## Procedure

1. Resolve the canonical board path and make a backup. Keep one writer on the active board; keep staged router output separate until reviewed.
2. Apply the presentation rules:
   - Use blue soldermask for every render and fabrication/order preview.
   - Place reference designators on `F.Silkscreen` whenever practical, facing up (normally 0°) in the normal board orientation. Use another layer only when space or assembly constraints require it.
   - Put the board name and license on `F.Silkscreen`. Use `NT7S <year>` for an NT7S-org board or `Etherkit LLC <year>` for an Etherkit-org board. Add `etherkit.com` to the silkscreen for Etherkit-org boards.
   - Put `Rev A`, `Rev B`, and later sequential letters on `F.Cu`, starting with A. Do not substitute a numeric revision scheme.
3. Route with 45-degree angles:
   - Try fastroute first on a staging copy, with the KiCad 11 tool in Jason's routing rules above. Then inspect the result, and reroute critical RF, high-speed, and impedance-controlled nets manually when the autorouted path is electrically poor.
   - Use `--keep-existing` or lock critical tracks/vias so the router does not move them unexpectedly.
   - Request 45-degree routing with `(snap_angle fortyfive_degree)` in DSN and `--router.max_bend_angle=45` in fastroute. Inspect every resulting track segment and manually correct exceptions.
   - Preserve zone stitching and review copper-text keepouts and zone refills after routing.
4. Render and inspect the board:

```bash
kicad-cli pcb render \
  --output build/top.png \
  --width 1280 --height 720 \
  --background transparent --quality basic \
  --preset follow_pcb_editor \
  --light-top 0 --light-bottom 0 \
  --light-side 0.5 --light-camera 0 \
  --light-side-elevation 60 \
  --side top board.kicad_pcb
```

Set the render/fabrication preview to blue soldermask, then use `vision_analyze` to check the reference designators, branding, revision text, and track angles.
5. Validate before promoting the staged board:

```bash
kicad-cli pcb drc \
  --output build/board-drc.rpt \
  --format report --units mm \
  --severity-warning --severity-error \
  --refill-zones --schematic-parity \
  --exit-code-violations board.kicad_pcb
```

Require DRC success with zero violations and zero unconnected items, then promote the reviewed board to the canonical path.

## Pitfalls

- The documented fastroute plugin supports the classic `pcbnew` Python API (KiCad 7–10), which KiCad 11 does not provide here. Use `/opt/data/tools/fastroute-kicad11/fastroute_kicad11.py` instead of that plugin.
- `--router.max_bend_angle=45` chamfers 90-degree corners after optimization; it does not guarantee that every segment is 45 degrees. Measure the final track angles.
- Autorouting can move unlocked tracks and vias and can change zone behavior. Use a staging board, locking, or `--keep-existing` for critical routing.
- Blue soldermask may be a render or fabrication/order setting rather than a property stored in `.kicad_pcb`; verify the actual preview and order settings.
- The example repository contains numeric `Rev 7` and some non-45-degree tracks. Those are observations, not permission to violate Jason's sequential-letter and 45-degree requirements.
- Bottom-side or upside-down reference text is a fallback, not the preferred presentation.

## Verification

Run the DRC check through the `terminal` tool:

```bash
kicad-cli pcb drc \
  --output build/board-drc.rpt \
  --format report --units mm \
  --severity-warning --severity-error \
  --refill-zones --schematic-parity \
  --exit-code-violations board.kicad_pcb
```

Expected result: exit code 0, zero DRC violations, and zero unconnected items. Also inspect the blue render and the silkscreen/copper labels before fabrication.
