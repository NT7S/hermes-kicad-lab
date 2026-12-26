#!/usr/bin/env python3
"""Small KiCad 11 file helpers. They edit copies of .kicad_sch / .kicad_pcb / .kicad_pro.

No pcbnew module is required. Coordinates are millimetres.
"""
import json
import math
import re
import uuid


def _uuid():
    return str(uuid.uuid4())


def add_wire(sch_text, x1, y1, x2, y2):
    wire = (
        "\t(wire\n\t\t(pts\n\t\t\t(xy %s %s) (xy %s %s)\n\t\t)\n"
        "\t\t(stroke\n\t\t\t(width 0)\n\t\t\t(type default)\n\t\t)\n"
        "\t\t(uuid \"%s\")\n\t)\n"
    ) % (x1, y1, x2, y2, _uuid())
    idx = sch_text.rfind(")")
    return sch_text[:idx] + wire + sch_text[idx:]


def place_bypass_cap_wired(sch_text, cap_pin, ic_pin):
    """Draw an orthogonal wire from a capacitor pin to its IC supply pin.

    cap_pin and ic_pin are (x, y). The route goes horizontally then vertically
    if the points are not aligned.
    """
    (x1, y1), (x2, y2) = cap_pin, ic_pin
    if abs(x1 - x2) < 0.01 or abs(y1 - y2) < 0.01:
        return add_wire(sch_text, x1, y1, x2, y2)
    sch_text = add_wire(sch_text, x1, y1, x1, y2)
    return add_wire(sch_text, x1, y2, x2, y2)


def wire_cc_resistor(sch_text, resistor_pin, connector_pin):
    """Draw an orthogonal wire from a CC resistor pin to the connector CC pin."""
    return place_bypass_cap_wired(sch_text, resistor_pin, connector_pin)


def draw_padded_block(sch_text, x0, y0, x1, y1, pad=2.54):
    """Add a rectangle padded outward by pad mm around the given box."""
    rect = (
        "\t(rectangle\n\t\t(start %s %s)\n\t\t(end %s %s)\n"
        "\t\t(stroke\n\t\t\t(width 0.1524)\n\t\t\t(type default)\n\t\t)\n"
        "\t\t(fill\n\t\t\t(type none)\n\t\t)\n"
        "\t\t(uuid \"%s\")\n\t)\n"
    ) % (x0 - pad, y0 - pad, x1 + pad, y1 + pad, _uuid())
    idx = sch_text.rfind(")")
    return sch_text[:idx] + rect + sch_text[idx:]


def check_sch_collisions(items):
    """items: list of dicts with name and bb=(x0,y0,x1,y1). Return overlapping pairs."""
    hits = []
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            a, b = items[i]["bb"], items[j]["bb"]
            if a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]:
                hits.append((items[i]["name"], items[j]["name"]))
    return hits


def _footprint_span(pcb_text, ref):
    # Find footprint block containing Reference ref. Return start index and text.
    pos = 0
    while True:
        i = pcb_text.find("(footprint", pos)
        if i < 0:
            return None
        depth = 0
        for j in range(i, len(pcb_text)):
            if pcb_text[j] == "(":
                depth += 1
            elif pcb_text[j] == ")":
                depth -= 1
                if depth == 0:
                    block = pcb_text[i:j + 1]
                    if re.search(r'\(property "Reference" "%s"' % re.escape(ref), block) or re.search(r'\(fp_text reference "%s"' % re.escape(ref), block):
                        return i, j + 1, block
                    pos = j + 1
                    break
        else:
            return None


def place_edge_connector_flush(pcb_text, ref, x, y, rotation):
    """Move a footprint to (x, y) and set its rotation.

    KiCad 11 stores placement as (transform (translate x y) (rotate r)).
    Older files use (at x y r). The caller chooses x so the connector edge is flush.
    """
    found = _footprint_span(pcb_text, ref)
    if not found:
        raise KeyError(ref)
    i, j, block = found
    if "(transform" in block:
        block2 = re.sub(r"\(translate\s+[-0-9.]+\s+[-0-9.]+\)", "(translate %s %s)" % (x, y), block, count=1)
        if re.search(r"\(rotate\s+[-0-9.]+\)", block2):
            block2 = re.sub(r"\(rotate\s+[-0-9.]+\)", "(rotate %s)" % rotation, block2, count=1)
        else:
            block2 = block2.replace("(transform", "(transform (rotate %s)" % rotation, 1)
    else:
        block2 = re.sub(r"\(at\s+[-0-9.]+\s+[-0-9.]+(?:\s+[-0-9.]+)?\)", "(at %s %s %s)" % (x, y, rotation), block, count=1)
    return pcb_text[:i] + block2 + pcb_text[j:]


def set_horizontal_silk_refs(pcb_text):
    """Set footprint reference text angle to 0 on the silkscreen."""
    def repl_prop(m):
        block = m.group(0)
        block = re.sub(r"\(at\s+([-0-9.]+)\s+([-0-9.]+)\s+[-0-9.]+\)", r"(at \1 \2 0)", block)
        return block
    # property Reference blocks
    out = []
    pos = 0
    for m in re.finditer(r'\(property "Reference"', pcb_text):
        start = m.start()
        depth = 0
        for j in range(start, len(pcb_text)):
            if pcb_text[j] == "(":
                depth += 1
            elif pcb_text[j] == ")":
                depth -= 1
                if depth == 0:
                    out.append(pcb_text[pos:start])
                    out.append(repl_prop(type("M", (), {"group": lambda self, n=0, b=pcb_text[start:j+1]: b})()))
                    pos = j + 1
                    break
    out.append(pcb_text[pos:])
    return "".join(out)


def enforce_board_rule_floors(pro_text, min_clearance, min_via_diameter):
    data = json.loads(pro_text)
    rules = data.setdefault("board", {}).setdefault("design_settings", {}).setdefault("rules", {})
    rules["min_clearance"] = min_clearance
    rules["min_via_diameter"] = min_via_diameter
    return json.dumps(data, indent=2) + "\n"
