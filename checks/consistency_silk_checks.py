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
    if "CC-BY" not in all_txt:
        findings.append("silkscreen missing: ['license'] (no CC-BY license text on F.SilkS)")
    cu_rev = any(str(fc.val(g, "layer", "")).endswith(".Cu") and "rev" in str(g[1]).lower() for g in fc.kids(tree, "gr_text"))
    if not cu_rev:
        findings.append("no Rev text on a copper layer")
    return findings
