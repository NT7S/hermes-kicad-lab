#!/usr/bin/env python3
"""Schematic consistency and silkscreen checks added for the next bench experiment.

Imported by expanded_check.py. Read-only: never writes to the project.

Schematic:
  (a) bypass capacitor not beside its IC: the capacitor centre is more than
      BYPASS_BELOW_MM below the lowest pin of the nearest IC on its supply net.
  (b) filter/attenuator series spacing: median centre-to-centre gap of
      neighbouring horizontal series R/L parts on one row above SERIES_MEDIAN_MM.
  (c) local supply split: a non-ground supply net drawn as separate wire islands,
      where one island holds a connector (J*) and another island in the same
      block holds other parts, joined only by net labels or power symbols.
Silkscreen (same rules as scorer v3):
  - silkscreen text clipped by board edge (includes the title-block NT7S, which
    is what scorer v3 reports on the Exp 5 boards)
  - silkscreen missing license (no CC-BY text)
  - no Rev text on a copper layer
  - vertical silkscreen refs
"""
import glob, math, os, re, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kicad_finish_check as fc

BYPASS_BELOW_MM = 12.0
SERIES_MEDIAN_MM = 25.0
GND_NAMES = {"GND", "GNDA", "GNDD", "AGND", "DGND", "PGND"}


def _key(x, y):
    return (round(x, 2), round(y, 2))


def _on_seg(p, a, b, tol=0.02):
    ax, ay = a; bx, by = b; px, py = p
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    if L2 == 0:
        return math.hypot(px - ax, py - ay) < tol
    t = ((px - ax) * dx + (py - ay) * dy) / L2
    if t < -1e-6 or t > 1 + 1e-6:
        return False
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy)) < tol


class _UF:
    def __init__(self):
        self.p = {}
    def f(self, x):
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x
    def u(self, a, b):
        self.p[self.f(a)] = self.f(b)


def _rot(px, py, deg):
    a = math.radians(deg)
    return px * math.cos(a) + py * math.sin(a), -px * math.sin(a) + py * math.cos(a)


def load(path):
    tree = fc.parse_sexp(open(path, encoding="utf-8").read())
    libs = {}
    ls = fc.kid(tree, "lib_symbols")
    if ls is not None:
        for s in fc.kids(ls, "symbol"):
            libs[s[1]] = s
    syms = []
    for s in fc.kids(tree, "symbol"):
        lib_id = str(fc.val(s, "lib_id") or "")
        at = fc.nums(fc.kid(s, "at"))
        x, y = at[0], at[1]
        ang = at[2] if len(at) > 2 else 0
        mirror = fc.val(s, "mirror")
        unit = int(fc.val(s, "unit", 1) or 1)
        props = {}
        for pr in fc.kids(s, "property"):
            if len(pr) > 2:
                props[str(pr[1])] = str(pr[2])
        lib = libs.get(lib_id)
        pins = []
        if lib is not None:
            groups = []
            for sub in fc.kids(lib, "symbol"):
                mm = re.match(r".*_(\d+)_(\d+)$", str(sub[1]))
                if mm and int(mm.group(1)) not in (0, unit):
                    continue
                groups.append(sub)
            groups.append(lib)
            for g in groups:
                for p in fc.kids(g, "pin"):
                    pat = fc.nums(fc.kid(p, "at"))
                    px, py = pat[0], pat[1]
                    if mirror == "x":
                        py = -py
                    elif mirror == "y":
                        px = -px
                    rx, ry = _rot(px, py, ang)
                    pins.append(dict(num=str(fc.val(p, "number")), x=x + rx, y=y - ry))
        syms.append(dict(ref=props.get("Reference", "?"), lib=lib_id, value=props.get("Value", ""),
                         x=x, y=y, pins=pins, power=lib_id.startswith("power:") or props.get("Reference", "").startswith("#PWR")))
    wires = []
    for w in fc.kids(tree, "wire"):
        pts = [tuple(fc.nums(xy)[:2]) for xy in fc.kids(fc.kid(w, "pts"), "xy")]
        wires += list(zip(pts, pts[1:]))
    labels = []
    for kind in ("label", "global_label", "hierarchical_label"):
        for l in fc.kids(tree, kind):
            at = fc.nums(fc.kid(l, "at"))
            labels.append(dict(text=str(l[1]), x=at[0], y=at[1]))
    rects = []
    for r in fc.kids(tree, "rectangle"):
        a = fc.nums(fc.kid(r, "start")); b = fc.nums(fc.kid(r, "end"))
        rects.append((min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])))
    uf = _UF()
    pts = set()
    for a, b in wires:
        pts.add(_key(*a)); pts.add(_key(*b))
    for s in syms:
        for p in s["pins"]:
            pts.add(_key(p["x"], p["y"]))
    for l in labels:
        pts.add(_key(l["x"], l["y"]))
    for j in fc.kids(tree, "junction"):
        at = fc.nums(fc.kid(j, "at"))
        pts.add(_key(at[0], at[1]))
    for a, b in wires:
        on = [p for p in pts if _on_seg(p, a, b)]
        for q in on[1:]:
            uf.u(on[0], q)
    islands = {}
    for s in syms:
        for p in s["pins"]:
            root = uf.f(_key(p["x"], p["y"]))
            isl = islands.setdefault(root, dict(pins=[], names=set()))
            isl["pins"].append((s, p))
    for l in labels:
        root = uf.f(_key(l["x"], l["y"]))
        isl = islands.setdefault(root, dict(pins=[], names=set()))
        isl["names"].add(l["text"])
    for isl in islands.values():
        for s, p in isl["pins"]:
            if s["power"] and s["value"] and s["value"] != "PWR_FLAG":
                isl["names"].add(s["value"])
    return dict(syms=syms, islands=islands, rects=rects, path=path)


def _block(rects, x, y):
    for i, (x0, y0, x1, y1) in enumerate(rects):
        if x0 <= x <= x1 and y0 <= y <= y1:
            return i
    return None


def _is_gnd(names):
    return any(n.upper() in GND_NAMES for n in names)


def bypass_findings(sh, sheet):
    out = []
    ics = [s for s in sh["syms"] if s["ref"].startswith("U") and not s["power"]]
    pin_island = {}
    for root, isl in sh["islands"].items():
        for s, p in isl["pins"]:
            pin_island[id(p)] = (root, isl)
    for c in sh["syms"]:
        if c["power"] or not c["ref"].startswith("C") or len(c["pins"]) != 2:
            continue
        info = [pin_island.get(id(p)) for p in c["pins"]]
        if any(i is None for i in info):
            continue
        g = [i for i in info if _is_gnd(i[1]["names"])]
        o = [i for i in info if not _is_gnd(i[1]["names"])]
        if len(g) != 1 or len(o) != 1:
            continue
        root = o[0][0]
        best = None
        for u in ics:
            for p in u["pins"]:
                pi = pin_island.get(id(p))
                if pi and pi[0] == root:
                    d = math.hypot(p["x"] - c["x"], p["y"] - c["y"])
                    if best is None or d < best[0]:
                        best = (d, u, p)
        if best is None:
            continue
        d, u, p = best
        bottom = max(pp["y"] for pp in u["pins"])
        below = c["y"] - bottom
        if below > BYPASS_BELOW_MM:
            out.append("schematic %s: bypass capacitor %s is not beside its IC: it sits %.1f mm below the bottom pin of %s on long drop wires; hang it off the supply wire beside %s" % (sheet, c["ref"], below, u["ref"], u["ref"]))
    return out


def series_findings(sh, sheet):
    out = []
    row = []
    for s in sh["syms"]:
        if s["power"] or s["ref"][:1] not in "RL" or len(s["pins"]) != 2:
            continue
        lib = s["lib"].split(":")[-1]
        if not (lib.startswith("R") or lib.startswith("L")):
            continue
        a, b = s["pins"]
        if abs(a["y"] - b["y"]) < 0.4 and abs(a["x"] - b["x"]) > 1.0:
            row.append(s)
    row.sort(key=lambda s: (round(s["y"], 1), s["x"]))
    groups = []
    for s in row:
        if groups and abs(groups[-1][0]["y"] - s["y"]) < 1.0:
            groups[-1].append(s)
        else:
            groups.append([s])
    for g in groups:
        if len(g) < 3:
            continue
        g.sort(key=lambda s: s["x"])
        gaps = [round(b["x"] - a["x"], 2) for a, b in zip(g, g[1:])]
        med = sorted(gaps)[len(gaps) // 2]
        if med > SERIES_MEDIAN_MM:
            out.append("schematic %s: filter/attenuator series parts %s are spread out: median spacing %.2f mm, target about 17.78 mm" % (sheet, [s["ref"] for s in g], med))
    return out


def split_findings(sh, sheet):
    out = []
    bynet = {}
    for root, isl in sh["islands"].items():
        parts = [(s, p) for s, p in isl["pins"] if not s["power"] and not s["ref"].startswith("#")]
        if not parts:
            continue
        for n in isl["names"]:
            if n.upper() in GND_NAMES or n == "PWR_FLAG":
                continue
            bynet.setdefault(n, []).append(parts)
    for n, isls in sorted(bynet.items()):
        if len(isls) < 2:
            continue
        conn = [i for i in isls if any(s["ref"].startswith("J") for s, p in i)]
        if not conn:
            continue
        conn_blocks = {_block(sh["rects"], s["x"], s["y"]) for i in conn for s, p in i}
        for i in isls:
            if i in conn:
                continue
            blocks = {_block(sh["rects"], s["x"], s["y"]) for s, p in i}
            if blocks & conn_blocks:
                refs = sorted({s["ref"] for s, p in i})
                crefs = sorted({s["ref"] for j in conn for s, p in j if s["ref"].startswith("J")})
                out.append("schematic %s: %s from %s to %s is joined only by net labels or power symbols inside the same block; draw a wire" % (sheet, n, crefs, refs))
                break
    return out


def schematic_consistency(project):
    findings = []
    for sch in sorted(glob.glob(os.path.join(project, "*.kicad_sch"))):
        sheet = os.path.basename(sch)
        try:
            sh = load(sch)
        except Exception as e:
            findings.append("schematic %s: consistency checks failed to read the sheet: %s" % (sheet, e))
            continue
        findings += bypass_findings(sh, sheet)
        findings += series_findings(sh, sheet)
        findings += split_findings(sh, sheet)
    return findings


def silkscreen_checks(project, cli, board_edges):
    findings = []
    pcbs = sorted(glob.glob(os.path.join(project, "*.kicad_pcb")))
    if not pcbs:
        return findings
    pcb = pcbs[0]
    tree = fc.parse_sexp(open(pcb, encoding="utf-8").read())
    bb = board_edges(tree)
    silk = os.path.join(tempfile.mkdtemp(prefix="silk2-"), "silk.svg")
    subprocess.run([cli, "pcb", "export", "svg", "--layers", "F.SilkS,Edge.Cuts", "--mode-single", "--page-size-mode", "2", "-o", silk, pcb],
                   cwd=project, capture_output=True, text=True)
    if not (bb and os.path.exists(silk)):
        findings.append("silkscreen checks skipped: SVG export failed")
        return findings
    x0, y0, x1, y1 = bb
    bw, bh = x1 - x0, y1 - y0
    refs = {fc.fp_ref(fp) for fp in fc.kids(tree, "footprint")}
    texts = fc.svg_texts(silk)
    sheet_words = {"A", "Date:", "File:", "Sheet:", "Size:", "Title:", "Rev:", "Id:"}
    clipped, vertical = [], []
    for tx in texts:
        s = tx["text"].strip()
        b = tx["bb"]
        if s in sheet_words or s.startswith(("Date:", "File:", "Size:", "Title:", "Sheet:", "KiCad ")):
            continue
        if s in refs and len(s) > 1 and (b[3] - b[1]) > 1.2 * (b[2] - b[0]):
            vertical.append(s)
        if b[0] < -0.05 or b[1] < -0.05 or b[2] > bw + 0.05 or b[3] > bh + 0.05:
            clipped.append(s)
    if clipped:
        findings.append("silkscreen text clipped by board edge: %s" % sorted(set(clipped)))
    if vertical:
        findings.append("vertical silkscreen refs: %s" % sorted(set(vertical)))
    all_txt = " ".join(tx["text"] for tx in texts if tx["bb"][0] <= bw + 5).upper().replace(" ", "")
    valid_licenses = ("CC-BY", "CERN-OHL", "OHL", "MIT", "GPL", "APACHE", "BSD", "TAPR")
    if not any(tok in all_txt for tok in valid_licenses):
        findings.append("silkscreen missing: ['license'] (no open-hardware license text such as CC-BY or CERN-OHL on F.SilkS)")
    cu_rev = any(str(fc.val(g, "layer", "")).endswith(".Cu") and "rev" in str(g[1]).lower() for g in fc.kids(tree, "gr_text"))
    if not cu_rev:
        findings.append("no Rev text on a copper layer")
    return findings


# --- Exp 7: standard symbols, visible pins, real values, 90-degree corners, perimeter loops ---

SYMBOL_ROOTS = [
    "/opt/data/tools/kicad-11.0.0-rc1/squashfs-root/share/kicad/symbols",
    os.path.expanduser("~/.hermes/tools/kicad-11.0.0-rc1/squashfs-root/share/kicad/symbols"),
]

GENERIC_VALUE = re.compile(
    r"^(3\.3\s*v regulator|sma rf input|sma rf output|sma jack|dpdt slide|"
    r"usb-c power-only receptacle|usb-c power-only 6-pin|test point|"
    r".*mounting hole)$",
    re.I,
)


def standard_libs():
    for root in SYMBOL_ROOTS:
        if os.path.isdir(root):
            return {n[:-len(".kicad_symdir")] for n in os.listdir(root) if n.endswith(".kicad_symdir")}
    return set()


def _symbol_blocks(text):
    """Top-level lib symbol blocks inside lib_symbols, keyed by lib id."""
    start = text.find("(lib_symbols")
    if start < 0:
        return {}
    blocks = {}
    i = start
    while True:
        i = text.find('(symbol "', i + 1)
        if i < 0:
            break
        m = re.match(r'\(symbol "([^"]+)"', text[i:])
        name = m.group(1)
        if re.search(r"_\d+_\d+$", name):
            continue
        depth = 0
        for j in range(i, len(text)):
            if text[j] == "(":
                depth += 1
            elif text[j] == ")":
                depth -= 1
                if depth == 0:
                    blocks[name] = text[i:j + 1]
                    break
    return blocks


def _form(block, which):
    i = block.find("(" + which)
    if i < 0:
        return ""
    depth = 0
    for j in range(i, len(block)):
        if block[j] == "(":
            depth += 1
        elif block[j] == ")":
            depth -= 1
            if depth == 0:
                return block[i:j + 1]
    return block[i:]


def _hidden(block, which):
    form = _form(block, which)
    return "(hide yes)" in form


def _pin_count(block):
    return len(re.findall(r"\(pin\s", block))



def _standard_symbol_block(lib_id):
    """Library definition of a standard symbol, with (extends ...) flattened."""
    if ":" not in lib_id:
        return ""
    lib, name = lib_id.split(":", 1)
    root = None
    for r in SYMBOL_ROOTS:
        if os.path.isdir(r):
            root = r
            break
    if not root:
        return ""
    def load(n):
        path = os.path.join(root, lib + ".kicad_symdir", n + ".kicad_sym")
        if not os.path.isfile(path):
            return ""
        return open(path, encoding="utf-8").read()
    text = load(name)
    if not text:
        return ""
    seen = set()
    while True:
        m = re.search(r'\(extends "([^"]+)"\)', text)
        if not m or m.group(1) in seen:
            break
        seen.add(m.group(1))
        parent = load(m.group(1))
        if not parent:
            break
        text = text + chr(10) + parent
    return text


def symbol_findings(project):
    findings = []
    libs = standard_libs()
    for sch in sorted(glob.glob(os.path.join(project, "*.kicad_sch"))):
        text = open(sch, encoding="utf-8").read()
        blocks = _symbol_blocks(text)
        seen_custom = set()
        for m in re.finditer(r'\(symbol\s+\(lib_id "([^"]+)"\)', text):
            lib_id = m.group(1)
            chunk = text[m.start():m.start() + 2200]
            refm = re.search(r'\(property "Reference" "([^"]+)"', chunk)
            valm = re.search(r'\(property "Value" "([^"]+)"', chunk)
            ref = refm.group(1) if refm else "?"
            val = valm.group(1).strip() if valm else ""
            lib = lib_id.split(":", 1)[0] if ":" in lib_id else ""
            if libs and lib not in libs and lib_id not in seen_custom:
                seen_custom.add(lib_id)
                findings.append(
                    "schematic %s: symbol %s is from local library %s, not a standard KiCad library; use the matching standard symbol when one exists"
                    % (os.path.basename(sch), lib_id, lib or "(none)")
                )
            block = blocks.get(lib_id, "")
            pins = _pin_count(block)
            prefix = re.match(r"[A-Za-z]+", ref)
            pref = prefix.group(0) if prefix else ""
            multi = pins >= 2 and pref in ("U", "J", "SW") and not ref.startswith("TP")
            if multi and block:
                hidden = []
                lib_block = _standard_symbol_block(lib_id) if lib in libs else ""
                if _hidden(block, "pin_numbers") and not (lib_block and _hidden(lib_block, "pin_numbers")):
                    hidden.append("pin numbers")
                if _hidden(block, "pin_names") and not (lib_block and _hidden(lib_block, "pin_names")):
                    hidden.append("pin names")
                if hidden:
                    findings.append(
                        "schematic %s: %s (%s) hides %s; show pin numbers and pin names"
                        % (os.path.basename(sch), ref, lib_id, " and ".join(hidden))
                    )
            if pref in ("U", "J", "SW", "TP") and GENERIC_VALUE.match(val):
                findings.append(
                    "schematic %s: %s value '%s' is a generic description, not a part number"
                    % (os.path.basename(sch), ref, val)
                )
    return findings


def _fp_pos(fp):
    at = fc.kid(fp, "at")
    if at is not None:
        n = fc.nums(at)
        return n[0], n[1], (n[2] if len(n) > 2 else 0)
    tr = fc.kid(fp, "transform")
    tl = fc.kid(tr, "translate") if tr is not None else None
    if tl is None:
        return None
    x, y = fc.nums(tl)[:2]
    ro = fc.kid(tr, "rotate")
    ang = fc.nums(ro)[0] if ro is not None and fc.nums(ro) else 0
    return x, y, ang


def _rotxy(x, y, deg):
    a = math.radians(deg)
    return x * math.cos(a) + y * math.sin(a), -x * math.sin(a) + y * math.cos(a)


def _pads_by_net(tree):
    out = {}
    for fp in fc.kids(tree, "footprint"):
        pos = _fp_pos(fp)
        if not pos:
            continue
        fx, fy, ang = pos
        for pd in fc.kids(fp, "pad"):
            net = fc.val(pd, "net")
            at = fc.kid(pd, "at")
            if net is None or at is None:
                continue
            px, py = fc.nums(at)[:2]
            rx, ry = _rotxy(px, py, ang)
            out.setdefault(str(net), []).append((fx + rx, fy + ry))
    return out


def _mst(pts):
    if len(pts) < 2:
        return 0.0
    used = {0}
    total = 0.0
    while len(used) < len(pts):
        best = None
        for i in used:
            for j in range(len(pts)):
                if j in used:
                    continue
                d = math.hypot(pts[i][0] - pts[j][0], pts[i][1] - pts[j][1])
                if best is None or d < best[0]:
                    best = (d, j)
        total += best[0]
        used.add(best[1])
    return total


def route_findings(project, board_edges):
    findings = []
    pcbs = sorted(glob.glob(os.path.join(project, "*.kicad_pcb")))
    if not pcbs:
        return findings
    tree = fc.parse_sexp(open(pcbs[0], encoding="utf-8").read())
    segs = []
    for s in fc.kids(tree, "segment"):
        a = tuple(fc.nums(fc.kid(s, "start"))[:2])
        b = tuple(fc.nums(fc.kid(s, "end"))[:2])
        segs.append((a, b, str(fc.val(s, "net", "")), str(fc.val(s, "layer", ""))))

    def key(p):
        return (round(p[0], 3), round(p[1], 3))

    ends = {}
    for i, (a, b, net, layer) in enumerate(segs):
        ends.setdefault((key(a), net, layer), []).append(i)
        ends.setdefault((key(b), net, layer), []).append(i)
    corners = []
    for (pt, net, layer), ids in ends.items():
        if len(ids) != 2:
            continue
        def direction(seg, pt):
            a, b = seg[0], seg[1]
            other = b if key(a) == pt else a
            return math.degrees(math.atan2(other[1] - pt[1], other[0] - pt[0]))
        d1 = direction(segs[ids[0]], pt)
        d2 = direction(segs[ids[1]], pt)
        diff = abs((d1 - d2 + 180) % 360 - 180)
        if abs(diff - 90) < 8:
            corners.append(net or "(no net)")
    if corners:
        counts = {}
        for n in corners:
            counts[n] = counts.get(n, 0) + 1
        detail = ", ".join("%s x%d" % (n, c) for n, c in sorted(counts.items()))
        findings.append(
            "PCB %s: %d ninety-degree track corners (%s); chamfer every 90-degree corner to 45 degrees, including power and CC nets"
            % (os.path.basename(pcbs[0]), len(corners), detail)
        )

    bb = board_edges(tree)
    if bb:
        x0, y0, x1, y1 = bb
        pads = _pads_by_net(tree)
        length = {}
        edge = {}
        for a, b, net, layer in segs:
            L = math.hypot(b[0] - a[0], b[1] - a[1])
            length[net] = length.get(net, 0) + L
            def near(pt):
                return min(pt[0] - x0, x1 - pt[0], pt[1] - y0, y1 - pt[1]) < 2.5
            if near(a) and near(b):
                edge[net] = edge.get(net, 0) + L
        for net, L in length.items():
            pts = pads.get(net, [])
            if len(pts) < 2 or L <= 0:
                continue
            span = _mst(pts)
            if span < 0.5:
                continue
            ratio = L / span
            frac = edge.get(net, 0) / L
            if ratio >= 2.5 and frac >= 0.40:
                findings.append(
                    "PCB %s: net %s is a perimeter detour: routed length %.1f mm is %.2f times the pad span %.1f mm, and %.0f%% of it runs along the board edge; keep the fastroute route and do not replace it with a perimeter loop"
                    % (os.path.basename(pcbs[0]), net, L, ratio, span, 100 * frac)
                )
    return findings
