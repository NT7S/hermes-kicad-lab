#!/usr/bin/env python3
"""Placement helpers for schematic sub-circuits. Draft copy for experiment 4.

Built on experiments/exp3/kicad_helpers.py. Coordinates are millimetres on the
1.27 mm grid. Library y points up; sheet y points down.

Defaults:
- Reference and value text stay horizontal, including on symbols rotated 90 degrees.
- Text sits beside the symbol, not on the body, pins, wires, or other text.
- A power flag goes on its own short side wire, not on a power symbol or in a ground lead.
"""
import os
import sys
import uuid
import subprocess
import tempfile
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "helpers"))  # repo layout
import kicad_helpers as base  # noqa: E402,F401

SYMROOT = os.environ.get("KICAD11_SYMBOLS", os.path.expanduser("~/.hermes/tools/kicad-11.0.0-rc1/squashfs-root/share/kicad/symbols"))
KICAD = os.environ.get("KICAD_CLI", os.path.expanduser("~/.hermes/tools/kicad-11.0.0-rc1/squashfs-root/usr/bin/kicad-cli"))
GRID = 1.27


def uid():
    return str(uuid.uuid4())


def snap(v):
    return round(round(v / GRID) * GRID, 4)


def lib_symbol(lib, name):
    path = os.path.join(SYMROOT, lib + ".kicad_symdir", name + ".kicad_sym")
    text = open(path, encoding="utf-8").read()
    start = text.find('(symbol "%s"' % name)
    if start < 0:
        raise SystemExit("symbol not found: " + name)
    depth = 0
    for i in range(start, len(text)):
        if text[i] == "(":
            depth += 1
        elif text[i] == ")":
            depth -= 1
            if depth == 0:
                body = text[start:i + 1]
                break
    if '(extends "' in body:
        raise SystemExit("derived symbol not supported: " + name)
    body = body.replace('(symbol "%s"' % name, '(symbol "%s:%s"' % (lib, name), 1)
    return body


def pin_sheet(px, py, rot):
    """Library pin -> offset on the sheet, for rotation 0, 90, 180, 270."""
    x, y = px, -py
    r = int(rot) % 360
    if r == 90:
        return y, -x
    if r == 180:
        return -x, -y
    if r == 270:
        return -y, x
    return x, y


def text_angle_for(rot):
    """KiCad adds the symbol rotation to a field angle. Counter-rotate so text stays horizontal."""
    r = int(rot) % 360
    if r in (90, 270):
        return 90
    return 0


class Sheet:
    def __init__(self, title):
        self.title = title
        self.libs = {}
        self.items = []
        self.pins = {}
        self.placed = []
        self.pwr = 0

    def use(self, lib, name):
        key = lib + ":" + name
        if key not in self.libs:
            self.libs[key] = lib_symbol(lib, name)
        return key

    def place(self, ref, lib, name, x, y, rot=0, value="", pins=None, hide_ref=False,
              ref_at=None, value_at=None, hide_value=False):
        key = self.use(lib, name)
        x, y = snap(x), snap(y)
        rot = int(rot) % 360
        ang = text_angle_for(rot)
        if ref_at is None or value_at is None:
            dref, dval = default_text_pos(lib, name, x, y, rot)
            if ref_at is None:
                ref_at = dref
            if value_at is None:
                value_at = dval
        ref_hide = "\n\t\t\t(hide yes)" if hide_ref else ""
        val_hide = "\n\t\t\t(hide yes)" if hide_value or name == "PWR_FLAG" else ""
        self.items.append(
            '\t(symbol\n\t\t(lib_id "%s")\n\t\t(at %s %s %s)\n\t\t(unit 1)\n'
            '\t\t(exclude_from_sim no)\n\t\t(in_bom yes)\n\t\t(on_board yes)\n\t\t(dnp no)\n'
            '\t\t(uuid "%s")\n'
            '\t\t(property "Reference" "%s"\n\t\t\t(at %s %s %s)%s\n\t\t\t(effects (font (size 1.27 1.27)))\n\t\t)\n'
            '\t\t(property "Value" "%s"\n\t\t\t(at %s %s %s)%s\n\t\t\t(effects (font (size 1.27 1.27)))\n\t\t)\n'
            '\t\t(property "Footprint" ""\n\t\t\t(at %s %s 0)\n\t\t\t(hide yes)\n\t\t\t(effects (font (size 1.27 1.27)))\n\t\t)\n'
            '\t\t(instances\n\t\t\t(project ""\n\t\t\t\t(path "/00000000-0000-4000-8000-000000000001"\n\t\t\t\t\t(reference "%s")\n\t\t\t\t\t(unit 1)\n\t\t\t\t)\n\t\t\t)\n\t\t)\n\t)\n'
            % (key, x, y, rot, uid(),
               ref, ref_at[0], ref_at[1], ang, ref_hide,
               value, value_at[0], value_at[1], ang, val_hide,
               x, y, ref)
        )
        for num, (px, py) in (pins or {}).items():
            dx, dy = pin_sheet(px, py, rot)
            self.pins[(ref, str(num))] = (round(x + dx, 4), round(y + dy, 4))
        self.placed.append(dict(ref=ref, lib=lib, name=name, x=x, y=y, rot=rot))
        return ref

    def pin(self, ref, num):
        return self.pins[(ref, str(num))]

    def wire(self, a, b):
        if abs(a[0] - b[0]) < 0.001 and abs(a[1] - b[1]) < 0.001:
            return
        self.items.append(
            "\t(wire\n\t\t(pts\n\t\t\t(xy %s %s) (xy %s %s)\n\t\t)\n\t\t(stroke (width 0) (type default))\n\t\t(uuid \"%s\")\n\t)\n"
            % (a[0], a[1], b[0], b[1], uid())
        )

    def route(self, a, b, bend="hv"):
        if abs(a[0] - b[0]) < 0.001 or abs(a[1] - b[1]) < 0.001:
            self.wire(a, b)
            return
        mid = (b[0], a[1]) if bend == "hv" else (a[0], b[1])
        self.wire(a, mid)
        self.wire(mid, b)

    def junction(self, p):
        self.items.append('\t(junction (at %s %s) (diameter 0) (color 0 0 0 0) (uuid "%s"))\n' % (p[0], p[1], uid()))

    def power(self, name, p, rot=0, value_at=None):
        self.pwr += 1
        ref = "#PWR%02d" % self.pwr
        self.place(ref, "power", name, p[0], p[1], rot, value=name, pins={"1": (0, 0)}, hide_ref=True, value_at=value_at)

    def no_connect(self, p):
        self.items.append('\t(no_connect (at %s %s) (uuid "%s"))\n' % (p[0], p[1], uid()))

    def label(self, text, p, rot=0):
        self.items.append(
            '\t(label "%s"\n\t\t(at %s %s %s)\n\t\t(effects (font (size 1.27 1.27)) (justify left bottom))\n\t\t(uuid "%s")\n\t)\n'
            % (text, p[0], p[1], rot, uid())
        )

    def text(self, text, x, y):
        self.items.append(
            '\t(text "%s"\n\t\t(exclude_from_sim no)\n\t\t(at %s %s 0)\n\t\t(effects (font (size 2 2) (thickness 0.4) (bold yes)) (justify left bottom))\n\t\t(uuid "%s")\n\t)\n'
            % (text, x, y, uid())
        )

    def block(self, x0, y0, x1, y1, title):
        self.items.append(
            "\t(rectangle\n\t\t(start %s %s)\n\t\t(end %s %s)\n\t\t(stroke (width 0.1524) (type default))\n\t\t(fill (type none))\n\t\t(uuid \"%s\")\n\t)\n"
            % (x0, y0, x1, y1, uid())
        )
        self.text(title, x0 + 2.54, y0 + 5.08)

    def write(self, path):
        libs = "\n".join("\t\t" + v.replace("\n", "\n\t\t") for v in self.libs.values())
        body = (
            "(kicad_sch\n\t(version 20261130)\n\t(generator \"eeschema\")\n\t(generator_version \"11.0\")\n"
            "\t(uuid \"00000000-0000-4000-8000-000000000001\")\n\t(paper \"USLetter\")\n"
            "\t(title_block\n\t\t(title \"%s\")\n\t)\n\t(lib_symbols\n%s\n\t)\n%s)\n"
        ) % (self.title, libs, "".join(self.items))
        open(path, "w", encoding="utf-8").write(body)


def default_text_pos(lib, name, x, y, rot):
    """Horizontal reference and value, clear of the body."""
    rot = int(rot) % 360
    if lib == "power":
        if name == "GND":
            return (x + 5.08, y + 1.27), (x, y + 5.08)
        if name == "PWR_FLAG":
            return (x + 3.81, y), (x + 3.81, y + 2.54)
        return (x + 5.08, y - 1.27), (x + 6.35, y - 1.27)
    if rot in (90, 270):
        # series part: reference above the body, value below it, both horizontal
        return (x, y - 3.81), (x, y + 3.81)
    if lib == "Device":
        # vertical passive: both texts to the right of the body
        return (x + 5.08, y - 1.27), (x + 5.08, y + 1.27)
    if lib == "Connector":
        return (x + 2.54, y - 3.81), (x + 2.54, y + 3.81)
    # IC: reference above the body, value below the body
    return (x, y - 10.16), (x, y + 10.16)


C_PINS = {"1": (0, 2.54), "2": (0, -2.54)}
R_PINS = {"1": (0, 2.54), "2": (0, -2.54)}
L_PINS = {"1": (0, 2.54), "2": (0, -2.54)}


def decoupling_cap_below(sheet, ref, ic_supply_pin, drop=10.16, value="100n"):
    x, y = ic_supply_pin
    sheet.place(ref, "Device", "C_Small", x, y + drop, 0, value, C_PINS)
    top = sheet.pin(ref, 1)
    bot = sheet.pin(ref, 2)
    sheet.wire(ic_supply_pin, top)
    sheet.power("GND", bot)
    return top


def rail_cap(sheet, ref, rail_point, value, rail_name):
    x, y = rail_point
    sheet.place(ref, "Device", "C_Small", x, y + 7.62, 0, value, C_PINS)
    sheet.wire(rail_point, sheet.pin(ref, 1))
    sheet.junction(rail_point)
    sheet.power("GND", sheet.pin(ref, 2))


def series_part(sheet, ref, lib, name, x, y, value, pins):
    sheet.place(ref, lib, name, x, y, 90, value, pins)
    return sheet.pin(ref, 1), sheet.pin(ref, 2)


def shunt_part(sheet, ref, name, x, y_path, value, pins):
    sheet.place(ref, "Device", name, x, y_path + 7.62, 0, value, pins)
    top = sheet.pin(ref, 1)
    sheet.wire((x, y_path), top)
    sheet.junction((x, y_path))
    sheet.power("GND", sheet.pin(ref, 2))


def pwr_flag(sheet, p, side="right", length=5.08):
    """Power flag on its own short wire, off to the side of p."""
    sheet.pwr += 1
    ref = "#FLG%02d" % sheet.pwr
    dx = length if side == "right" else -length
    if side in ("up", "down"):
        q = (p[0], p[1] + (-length if side == "up" else length))
    else:
        q = (p[0] + dx, p[1])
    sheet.wire(p, q)
    sheet.place(ref, "power", "PWR_FLAG", q[0], q[1], 0, value="PWR_FLAG", pins={"1": (0, 0)}, hide_ref=True, hide_value=True)
    return q


def output_pin_connector(sheet, ref, wire_end, value):
    """Conn_01x01_Pin with its pin facing the incoming wire from the left.

    At rotation 180 the pin is 5.08 mm left of the origin, so the body sits to the
    right of the pin and the wire does not run through the connector.
    """
    sheet.place(ref, "Connector", "Conn_01x01_Pin", wire_end[0] + 5.08, wire_end[1], 180, value, {"1": (5.08, 0)})
    return sheet.pin(ref, 1)




# Defaults from Jason's 24 Dec review of S1-3.
# A bypass cap hangs below the supply wire: supply pin on top, ground pin and GND below.
# A ground symbol sits directly below its pin on a straight vertical wire.
# Neighbouring series parts in a filter or attenuator are 17.78 mm centre to centre,
# with each shunt at the midpoint. That is the spacing of the tightened attenuator example.
SERIES_PITCH = 17.78


def bypass_cap_beside(sheet, ref, rail_point, value="100n", text_side="right"):
    """Vertical bypass cap hanging off a supply-wire point beside the IC.

    rail_point is on the horizontal supply wire. Pin 1 (supply) is on that wire.
    Pin 2 (ground) is below it, and the GND symbol is placed on pin 2.
    """
    x, y = rail_point
    cy = y + 2.54
    if text_side == "left":
        sheet.place(ref, "Device", "C_Small", x, cy, 0, value, C_PINS,
                    ref_at=(x - 5.08, cy - 1.27), value_at=(x - 5.08, cy + 1.27))
    else:
        sheet.place(ref, "Device", "C_Small", x, cy, 0, value, C_PINS)
    top = sheet.pin(ref, 1)
    bot = sheet.pin(ref, 2)
    if abs(top[1] - y) > 0.01:
        raise RuntimeError("bypass cap supply pin is not on the supply wire")
    if not (bot[1] > top[1]):
        raise RuntimeError("bypass cap ground pin is not below its supply pin")
    sheet.junction(rail_point)
    sheet.power("GND", bot, value_at=(bot[0] + 5.08, bot[1] + 3.81))
    return top, bot


def ground_drop(sheet, pin, drop=5.08):
    """GND directly below pin, on a straight vertical wire. No sideways jog."""
    sym = (pin[0], pin[1] + drop)
    sheet.wire(pin, sym)
    sheet.power("GND", sym, value_at=(sym[0], sym[1] + 3.81))
    return sym


def series_positions(x0, count, pitch=SERIES_PITCH):
    """Centres of neighbouring series parts, pitch apart."""
    return [x0 + i * pitch for i in range(count)]


def _path_points(d):
    """Endpoints of M/L commands only. Arc radii are not coordinates."""
    import re
    pts = []
    for m in re.finditer(r"[ML]\s*([-+]?\d*\.?\d+)[ ,]+([-+]?\d*\.?\d+)", d or ""):
        pts.append((float(m.group(1)), float(m.group(2))))
    # junction circles are arcs; include their center from the move point
    return pts


def _bbox(pts):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def _overlap(a, b, m=0.15):
    return not (a[2] + m < b[0] or b[2] + m < a[0] or a[3] + m < b[1] or b[3] + m < a[1])


def _seg_hits_box(p, q, box, m=0.2):
    x0, y0, x1, y1 = box[0] - m, box[1] - m, box[2] + m, box[3] + m
    # sample the segment
    steps = max(2, int(max(abs(q[0] - p[0]), abs(q[1] - p[1])) / 0.2))
    for i in range(steps + 1):
        t = i / steps
        x = p[0] + (q[0] - p[0]) * t
        y = p[1] + (q[1] - p[1]) * t
        if x0 <= x <= x1 and y0 <= y <= y1:
            return True
    return False


def check_text_collisions(sch_path):
    """Find vertical reference/value text and text that hits other text, wires, or symbols.

    Uses the KiCad SVG plot, so rotated field text is measured as drawn.
    Title-block and sheet-frame text are ignored.
    """
    sch_path = os.path.abspath(sch_path)
    outdir = tempfile.mkdtemp(prefix="schtext-")
    subprocess.run([KICAD, "sch", "export", "svg", "-o", outdir, sch_path],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    svg = next(p for p in os.listdir(outdir) if p.endswith(".svg"))
    root = ET.parse(os.path.join(outdir, svg)).getroot()
    ns = "{http://www.w3.org/2000/svg}"
    texts = []
    seen = set()
    text_nodes = set()
    for g in root.iter(ns + "g"):
        if g.get("class") != "stroked-text":
            continue
        desc = g.find(ns + "desc")
        label = (desc.text or "").strip() if desc is not None else ""
        pts = []
        for path in g.iter(ns + "path"):
            text_nodes.add(id(path))
            pts.extend(_path_points(path.get("d", "")))
        if not pts or not label:
            continue
        bb = _bbox(pts)
        if bb[1] > 168 or bb[0] < 13 or bb[2] > 266 or bb[1] < 13:
            continue
        item = dict(text=label, bb=bb, w=bb[2] - bb[0], h=bb[3] - bb[1])
        key = (label, tuple(round(v, 1) for v in bb))
        if key in seen:
            continue
        seen.add(key)
        texts.append(item)
    segments = []
    for path in root.iter(ns + "path"):
        if id(path) in text_nodes:
            continue
        pts = _path_points(path.get("d", ""))
        for a, b in zip(pts, pts[1:]):
            # ignore the page frame and title block
            if min(a[1], b[1]) > 168:
                continue
            if max(abs(a[0] - b[0]), abs(a[1] - b[1])) > 240:
                continue
            segments.append((a, b))
    import re as _re
    props = set(_re.findall(r'\(property "(?:Reference|Value)" "([^"]+)"', src_text := open(sch_path, encoding="utf-8").read()))
    props.update(_re.findall(r'\(label "([^"]+)"', src_text))
    props.update(_re.findall(r'\(text "([^"]+)"', src_text))
    findings = []
    for t in texts:
        pin_names = {"GND", "VCC", "Vdd", "VDD", "EN", "VIN", "VOUT", "OUT", "IN", "NC"}
        if t["text"] in props and t["text"] not in pin_names and len(t["text"]) > 1 and t["h"] > t["w"] + 0.25:
            findings.append("vertical text: %s" % t["text"])
    for i in range(len(texts)):
        for j in range(i + 1, len(texts)):
            if texts[i]["text"] not in props and texts[j]["text"] not in props:
                continue
            if _overlap(texts[i]["bb"], texts[j]["bb"], m=0.15):
                findings.append("text overlap: %s / %s" % (texts[i]["text"], texts[j]["text"]))
    for i in range(len(texts)):
        for j in range(i + 1, len(texts)):
            a, b = texts[i], texts[j]
            if "GND" not in (a["text"], b["text"]):
                continue
            if a["text"] in {"GND"} and a["h"] > a["w"] + 0.25:
                continue
            if b["text"] in {"GND"} and b["h"] > b["w"] + 0.25:
                continue
            if _overlap(a["bb"], b["bb"], m=1.4) and not _overlap(a["bb"], b["bb"], m=0.15):
                findings.append("text close to ground text: %s / %s" % (a["text"], b["text"]))
    for t in texts:
        if t["text"] not in props:
            continue
        if t["text"] in {"GND", "VCC", "Vdd", "VDD", "EN", "VIN", "VOUT", "OUT", "IN", "NC"} and t["h"] > t["w"] + 0.25:
            continue
        for a, b in segments:
            if _seg_hits_box(a, b, t["bb"], m=0.35):
                findings.append("text hits line or symbol: %s" % t["text"])
                break
    # power flag drawn on top of another symbol: same origin
    src = open(sch_path, encoding="utf-8").read()
    import re
    origins = []
    for m in re.finditer(r'\(lib_id "([^"]+)"\)\s*\(at ([\d.\-]+) ([\d.\-]+)', src):
        origins.append((m.group(1), round(float(m.group(2)), 2), round(float(m.group(3)), 2)))
    flags = [o for o in origins if o[0] == "power:PWR_FLAG"]
    others = [o for o in origins if o[0] != "power:PWR_FLAG"]
    for f in flags:
        for o in others:
            if abs(f[1] - o[1]) < 0.2 and abs(f[2] - o[2]) < 0.2:
                findings.append("power flag on top of %s" % o[0])
    return findings


def _body_box_lib(libsym):
    """Bounding box of drawn body graphics in library coordinates, pins excluded."""
    import sch_layout_metrics as m
    pts = []

    def walk(n):
        for c in n:
            if not isinstance(c, list) or not c:
                continue
            if c[0] == "pin":
                continue
            if c[0] == "rectangle":
                s, e = m.kid(c, "start"), m.kid(c, "end")
                if s and e:
                    pts.append((float(s[1]), float(s[2])))
                    pts.append((float(e[1]), float(e[2])))
            elif c[0] in ("polyline", "bezier"):
                p = m.kid(c, "pts")
                if p:
                    for xy in m.kids(p, "xy"):
                        pts.append((float(xy[1]), float(xy[2])))
            elif c[0] == "circle":
                ctr, rad = m.kid(c, "center"), m.kid(c, "radius")
                if ctr and rad:
                    cx, cy, rr = float(ctr[1]), float(ctr[2]), float(rad[1])
                    pts.extend([(cx - rr, cy - rr), (cx + rr, cy + rr)])
            elif c[0] == "arc":
                for key in ("start", "mid", "end"):
                    q = m.kid(c, key)
                    if q:
                        pts.append((float(q[1]), float(q[2])))
            elif c[0] == "symbol":
                walk(c)
    walk(libsym)
    if len(pts) < 2:
        return None
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def check_wire_through_body(sch_path):
    """Wires that pass through a symbol body to the far pin.

    For a two-pin part, flag a wire that crosses the open segment between the
    pins, or that runs beside that segment, inside the body, and overlaps it.
    A wire that only ends on a pin and leaves the part is not a finding.
    For a part with more pins, flag a wire that enters the drawn body and is
    not just a pin stub.
    """
    import sch_layout_metrics as m
    sch_path = os.path.abspath(sch_path)
    root = m.parse(open(sch_path, encoding="utf-8").read())
    libs = {}
    ls = m.kid(root, "lib_symbols")
    if ls:
        for s in m.kids(ls, "symbol"):
            libs[s[1]] = s
    sh = m.load_sheet(sch_path)
    findings = []

    def orient(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    def crosses_open(a, b, p, q, tol=0.25):
        """True if segment ab crosses the open segment pq, away from p and q."""
        d1 = orient(p, q, a)
        d2 = orient(p, q, b)
        d3 = orient(a, b, p)
        d4 = orient(a, b, q)
        if d1 * d2 >= 0 or d3 * d4 >= 0:
            return False
        # intersection
        den = (a[0] - b[0]) * (p[1] - q[1]) - (a[1] - b[1]) * (p[0] - q[0])
        if abs(den) < 1e-9:
            return False
        t = ((a[0] - p[0]) * (p[1] - q[1]) - (a[1] - p[1]) * (p[0] - q[0])) / den
        ix = a[0] + t * (b[0] - a[0])
        iy = a[1] + t * (b[1] - a[1])
        if (abs(ix - p[0]) <= tol and abs(iy - p[1]) <= tol) or (abs(ix - q[0]) <= tol and abs(iy - q[1]) <= tol):
            return False
        return True

    def overlap_beside(a, b, p, q, half):
        """Wire parallel to pin axis, within half, overlapping the interior."""
        ax, ay = q[0] - p[0], q[1] - p[1]
        length = (ax * ax + ay * ay) ** 0.5
        if length < 0.5:
            return False
        ux, uy = ax / length, ay / length
        # both endpoints near the axis line, and wire direction parallel
        def dist(pt):
            return abs((pt[0] - p[0]) * uy - (pt[1] - p[1]) * ux)
        def proj(pt):
            return (pt[0] - p[0]) * ux + (pt[1] - p[1]) * uy
        wx, wy = b[0] - a[0], b[1] - a[1]
        wl = (wx * wx + wy * wy) ** 0.5
        if wl < 0.2:
            return False
        if abs(wx * uy - wy * ux) / wl > 0.15:
            return False
        if dist(a) > half or dist(b) > half:
            return False
        if dist(a) < 0.2 and dist(b) < 0.2:
            # collinear with the axis: overlap interior
            pass
        lo, hi = sorted([proj(a), proj(b)])
        return hi > 0.4 and lo < length - 0.4 and min(hi, length - 0.4) - max(lo, 0.4) > 0.3

    for sym in sh["syms"]:
        if sym["power"] or len(sym["pins"]) < 2:
            continue
        pins = [(p["x"], p["y"]) for p in sym["pins"]]
        if len(pins) == 2:
            p, q = pins
            lib = libs.get(sym["lib"])
            half = 1.3
            if lib and "LED" in sym["lib"]:
                half = 1.4
            for a, b in sh["wires"]:
                hit = crosses_open(a, b, p, q) or overlap_beside(a, b, p, q, half)
                if hit:
                    findings.append(
                        "wire through body: %s, wire (%.2f,%.2f)-(%.2f,%.2f) passes through the body between its pins"
                        % (sym["ref"], a[0], a[1], b[0], b[1])
                    )
            continue
        lib = libs.get(sym["lib"])
        box = _body_box_lib(lib) if lib else None
        if not box:
            continue
        corners = []
        for lx, ly in ((box[0], box[1]), (box[0], box[3]), (box[2], box[1]), (box[2], box[3])):
            rx, ry = m.rot(lx, -ly, sym["rot"])
            corners.append((sym["x"] + rx, sym["y"] + ry))
        bb = _bbox(corners)
        inner = (bb[0] + 0.2, bb[1] + 0.2, bb[2] - 0.2, bb[3] - 0.2)
        if inner[2] <= inner[0] or inner[3] <= inner[1]:
            continue
        for a, b in sh["wires"]:
            if _seg_hits_box(a, b, inner, m=0.0):
                findings.append(
                    "wire through body: %s, wire (%.2f,%.2f)-(%.2f,%.2f) crosses the symbol body"
                    % (sym["ref"], a[0], a[1], b[0], b[1])
                )
    out = []
    for f in findings:
        if f not in out:
            out.append(f)
    return out


def check_block_titles(sch_path):
    """Block titles that sit on or cross a block rectangle border.

    A title is a free text item. It is a finding when its anchor is within
    2.0 mm of a rectangle edge, or outside the rectangle but within 2 mm of it.
    """
    import sch_layout_metrics as m
    root = m.parse(open(sch_path, encoding="utf-8").read())
    sh = m.load_sheet(sch_path)
    findings = []
    for t in m.kids(root, "text"):
        x, y, _ = m.at_of(t)
        label = t[1]
        for x0, y0, x1, y1 in sh["rects"]:
            if not (x0 - 2 <= x <= x1 + 2 and y0 - 2 <= y <= y1 + 2):
                continue
            near_top = abs(y - y0) < 2.6 and x0 - 1 <= x <= x1 + 1
            near_left = abs(x - x0) < 1.2 and y0 - 1 <= y <= y1 + 1
            near_right = abs(x - x1) < 1.2 and y0 - 1 <= y <= y1 + 1
            near_bottom = abs(y - y1) < 2.0 and x0 - 1 <= x <= x1 + 1
            if near_top or near_left or near_right or near_bottom:
                findings.append("block title on border: %s" % label)
                break
    return findings
