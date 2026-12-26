# E7-SD1 Sundial

Isolated Exp 7 bench run of Jason updated Sundial spec (24-sundial-solar-beacon-spec.md, sent Dec 26, 2026). KiCad 11 hardware only: schematic, PCB, project, BOM/netlist and finish checks, and renders. Firmware and the PETG enclosure are out of scope.

- run-e7-sundial.sh: wrapper. Unsets HO95_STUB and stub variables, sets HO95_FIRST_LIMIT=4320 and HO95_TOTAL_LIMIT=7200, starts hermes-ho95-bench, and stops it on exit.
- driver-e7-sundial.sh: copy of experiments/exp7/driver-exp7.sh. Differences: 4320 s first pass and 7200 s total, clears any bench Sundial folder, copies this prompt and the spec into the bench project, scores with sundial_checks.py, and writes Sundial renders (schematic PDF/SVG/PNG, top and bottom PNG, ERC, DRC, netlist, BOM).
- sundial_checks.py: generic ERC/DRC/unconnected/parity summary, same as pocketbias_checks.py. No golden netlist.
- prompt.txt: sections 1 to 5 of the updated spec, plus the KiCad-only scope and the Exp 7 symbol and routing instructions. The driver appends the same helper, symbol, and routing notes it appends for Exp 7.

Skills and helpers are the promoted Exp 7 files, which match live eddie-ee.

Started 7:21:32 AM PT on Dec 26, 2026. Output: ~/ho95-scratch/optimize/runs/E7-SD1/.
