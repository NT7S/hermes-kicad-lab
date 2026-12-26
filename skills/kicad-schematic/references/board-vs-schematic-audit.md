# Board vs schematic audit

Use when an as-built board and a later schematic disagree, when a BOM must be checked against the physical board, or when a review needs to know which file is authoritative.

## Procedure

1. Export the schematic netlist. Use a current `kicad-cli`; it opens older schematics and reports the actual connectivity, not the drawing.

```bash
kicad-cli sch export netlist --format kicadxml -o build/netlist.xml project.kicad_sch
```

2. Dump component values and net memberships from the XML. `<components>/<comp>` carries `ref` and `value`; `<nets>/<net>/<node>` carries `ref` and `pin`.

```python
import xml.etree.ElementTree as ET
root = ET.parse("build/netlist.xml").getroot()
for comp in root.findall(".//components/comp"):
    print(comp.get("ref"), comp.findtext("value"))
for net in root.findall(".//nets/net"):
    nodes = [(n.get("ref"), n.get("pin")) for n in net.findall("node")]
    if any(ref in {"C11", "R6"} for ref, _ in nodes):
        print(net.get("name"), nodes)
```

3. Dump the board values and pad nets with the interpreter that can `import pcbnew` (KiCad's Python or the local `kicad-python` wrapper). The board's `GetValue()` is the as-built value; pad `GetNetname()` is the as-built connectivity.

```python
import pcbnew
b = pcbnew.LoadBoard("project.kicad_pcb")
print("footprints", len(b.GetFootprints()), "zones", b.GetAreaCount(), "tracks", len(b.GetTracks()))
for fp in b.GetFootprints():
    print(fp.GetReference(), repr(fp.GetValue()))
    for pad in fp.Pads():
        print("  ", pad.GetNumber(), pad.GetNetname())
```

4. Compare both dimensions.

- **Values:** board value vs netlist value. A value difference is not automatically a schematic error; decide whether the later schematic is an intended change that never reached the board, or the board is the known-good as-built state.
- **Connectivity:** compare each reference's set of `(ref, pin)` nodes, not net names. Net names can be renamed or auto-generated differently between formats.
- **PCB evidence:** `GetAreaCount() == 0` means no copper zones. Count and width-check tracks from `b.GetTracks()`; do not infer track widths from the schematic.

5. Run the electrical sanity checks that the prose often misses.

- **Coupling capacitors:** `f = 1/(2*pi*R*C)`. Use the actual load, including parallel loads. 1 uF into 32 ohm is ~5 kHz; 100 uF is ~50 Hz. A coupling value that high-passes the intended audio band is usually a build/BOM error, not a tuning choice.
- **Twin-T and notch networks:** the shunt leg sets the notch balance. A 10x-low shunt resistor moves the C-C branch notch upward and generally reduces rejection at the intended frequency; it does not automatically deepen the notch. Check the R/C balance, not just the resistor value.
- **Pull-ups and pull-downs:** read the netlist. A resistor from VCC to a gate is a pull-up even if a note calls it a pull-down; a gate node shared with another drain is still one node.
- **Decoupling:** verify the actual node. A capacitor after a series resistor is a local supply filter (e.g. collector supply), not the main rail or the op-amp mid-rail. Mid-rail bias is a separate divider node.
- **Ground pour:** a bottom pour is usually worth adding on an audio board, but keep it out from under high-impedance twin-T and op-amp feedback nodes and stitch it to top ground. Do not sell it as an etch-cost saving.

6. Report in three buckets: verified facts from the files, electrical inference, and prose/description errors. Correct wrong node descriptions explicitly (for example, a collector-supply filter mislabeled as mid-rail) rather than only flagging the value.
