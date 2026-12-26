#!/usr/bin/env python3
"""scorer v2: adds output-shunt distance and README output-level flags.
score_tenmark.py - automatic TenMark scorer (HO-95 bench).

Usage: score_tenmark.py PROJECT_DIR [--stage full|S1|S3] [--out score.json] [--kicad-cli PATH]

Scores the 100-point TenMark rubric (circuit 25, schematic 25, PCB 25, KiCad 11 checks 15, finish 10)
with deterministic checks, and lists items that still need a human eye. Also reports the RF path
trace width as its own item (an autorouter can drop it to 0.2 mm without a DRC error).

Works on a temporary copy; never modifies the project. Needs KiCad 11 at /opt/data (run inside the
bench container) and the sibling files kicad_finish_check.py and golden_tenmark.json.
"""
import argparse, glob, json, math, os, re, shutil, subprocess, sys, tempfile, importlib.util
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location("fc", os.path.join(HERE, "kicad_finish_check.py"))
fc = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(fc)
GOLD = json.load(open(os.path.join(HERE, "golden_tenmark.json")))
DEFAULT_CLI = "/opt/data/tools/kicad-11.0.0-rc1/squashfs-root/usr/bin/kicad-cli"


def run(cmd, cwd=None):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def run_in(project, cmd):
    return run(cmd, cwd=project)


def find_files(d):
    pros = sorted(glob.glob(os.path.join(d, "*.kicad_pro")))
    base = os.path.splitext(pros[0])[0] if pros else None
    sch = base + ".kicad_sch" if base and os.path.exists(base + ".kicad_sch") else None
    pcb = base + ".kicad_pcb" if base and os.path.exists(base + ".kicad_pcb") else None
    if sch is None:
        c = sorted(glob.glob(os.path.join(d, "*.kicad_sch"))); sch = c[0] if c else None
    if pcb is None:
        c = sorted(glob.glob(os.path.join(d, "*.kicad_pcb"))); pcb = c[0] if c else None
    return (pros[0] if pros else None), sch, pcb


def pin_positions(tree):
    libs = {}
    ls = fc.kid(tree, "lib_symbols")
    if ls is not None:
        for s in fc.kids(ls, "symbol"):
            libs[s[1]] = s
    out = []
    for s in fc.kids(tree, "symbol"):
        lib_id = fc.val(s, "lib_id")
        at = fc.nums(fc.kid(s, "at")); x, y = at[0], at[1]
        ang = at[2] if len(at) > 2 else 0
        mirror = fc.val(s, "mirror")
        unit = int(fc.val(s, "unit", 1) or 1)
        ref = "?"
        for pr in fc.kids(s, "property"):
            if len(pr) > 2 and pr[1] == "Reference":
                ref = str(pr[2])
        lib = libs.get(lib_id)
        if lib is None:
            continue
        groups = []
        for sub in fc.kids(lib, "symbol"):
            m = re.match(r".*_(\d+)_(\d+)$", str(sub[1]))
            if m and int(m.group(1)) not in (0, unit):
                continue
            groups.append(sub)
        groups.append(lib)
        for g in groups:
            for p in fc.kids(g, "pin"):
                pat = fc.nums(fc.kid(p, "at"))
                px, py = pat[0], pat[1]
                if mirror == "x": py = -py
                elif mirror == "y": px = -px
                rx, ry = fc.rot_pt(px, py, ang)
                out.append(dict(ref=ref, pin=str(fc.val(p, "number")), x=x + rx, y=y - ry))
    return out


def key(x, y):
    return (round(x, 2), round(y, 2))


def on_seg(p, a, b, tol=0.01):
    (ax, ay), (bx, by) = a, b
    px, py = p
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    if L2 == 0:
        return math.hypot(px - ax, py - ay) < tol
    t = ((px - ax) * dx + (py - ay) * dy) / L2
    if t < -1e-6 or t > 1 + 1e-6:
        return False
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy)) < tol


class UF:
    def __init__(s): s.p = {}
    def f(s, x):
        s.p.setdefault(x, x)
        while s.p[x] != x:
            s.p[x] = s.p[s.p[x]]; x = s.p[x]
        return x
    def u(s, a, b): s.p[s.f(a)] = s.f(b)


def wire_components(tree):
    pins = pin_positions(tree)
    segs = []
    for w in fc.kids(tree, "wire"):
        pts = [tuple(fc.nums(xy)[:2]) for xy in fc.kids(fc.kid(w, "pts"), "xy")]
        segs += list(zip(pts, pts[1:]))
    pts = set()
    for a, b in segs:
        pts.add(key(*a)); pts.add(key(*b))
    for p in pins:
        pts.add(key(p["x"], p["y"]))
    uf = UF()
    for a, b in segs:
        on = [p for p in pts if on_seg(p, a, b)]
        for q in on[1:]:
            uf.u(on[0], q)
    comp = {}
    for p in pins:
        comp.setdefault(uf.f(key(p["x"], p["y"])), set()).add((p["ref"], p["pin"]))
    return pins, uf, comp


def reaches(pins, uf, comp, ref, others):
    for p in pins:
        if p["ref"] != ref:
            continue
        members = comp.get(uf.f(key(p["x"], p["y"])), set())
        if any(m[0] in others and m[0] != ref for m in members):
            return True
    return False


def value_ok(ref, v):
    rule = GOLD["value_rules"].get(ref)
    if rule is None:
        return True
    n = str(v).strip().lower().replace(" ", "").replace("\u03a9", "").replace("\u00b5", "u").replace("\u03bc", "u")
    n = n.replace("ohm", "")
    m = re.match(r"^([0-9]*\.?[0-9]+)\s*([a-z]*)", n)
    if not m:
        return False
    num, unit = m.group(1), m.group(2)
    if ref.startswith("R"):
        if unit.startswith("k"):
            return num + "k" == rule
        return num == rule and unit in ("", "r")
    want = re.match(r"^([0-9.]+)([a-z])", rule)
    return num == want.group(1) and unit[:1] == want.group(2)



def swappable_refs(sch, comps):
    """Two-pin non-polarized parts whose pin numbers may be swapped.

    Resistors, non-polarized capacitors, ferrites and non-polarized inductors.
    Diodes, LEDs, polarized capacitors, ICs and connectors keep pin polarity.
    """
    libs = {}
    if sch and os.path.exists(sch):
        # all sheets in the project
        folder = os.path.dirname(sch)
        for name in os.listdir(folder):
            if not name.endswith(".kicad_sch"):
                continue
            tree = fc.parse_sexp(open(os.path.join(folder, name), encoding="utf-8").read())
            for sym in fc.kids(tree, "symbol"):
                ref = None
                for pr in fc.kids(sym, "property"):
                    if len(pr) > 2 and pr[1] == "Reference":
                        ref = str(pr[2])
                if ref:
                    libs[ref] = str(fc.val(sym, "lib_id") or "")
    swap = set()
    for ref in comps:
        lib = libs.get(ref, "")
        blob = (lib + " " + str(comps.get(ref) or "")).lower()
        if any(w in blob for w in ("polar", "electrolytic", "tantal")):
            continue
        if ref.startswith("R"):
            swap.add(ref)
        elif ref.startswith("C") and "polar" not in blob:
            swap.add(ref)
        elif ref.startswith("L") or "ferrite" in blob or ref.startswith("FB"):
            swap.add(ref)
    return swap


def canon_net(nodes, swap):
    out = []
    for ref, pin in nodes:
        if ref in swap:
            out.append((ref, "*"))
        else:
            out.append((ref, str(pin)))
    return tuple(sorted(out))


def score_circuit(cli, sch, tmp, res):
    items = []
    if not sch:
        res["circuit"] = dict(score=0, items=["no schematic"]); return
    xml = os.path.join(tmp, "net.xml")
    rc, log = run_in(os.path.dirname(sch), [cli, "sch", "export", "netlist", "--format", "kicadxml", "-o", xml, sch])
    if not os.path.exists(xml):
        res["circuit"] = dict(score=0, items=["netlist export failed: " + log.strip()[:200]]); return
    t = ET.parse(xml).getroot()
    comps = {c.get("ref"): c.findtext("value") for c in t.find("components")}
    gold_refs = set(GOLD["components"])
    missing = sorted(gold_refs - set(comps))
    extra = sorted(r for r in set(comps) - gold_refs if not r.startswith("#"))
    bad_vals = sorted("%s=%r" % (r, comps[r]) for r in comps if r in gold_refs and not value_ok(r, comps[r]))
    swap = swappable_refs(sch, comps)
    nets = [canon_net([(x.get("ref"), x.get("pin")) for x in n.findall("node")], swap) for n in t.find("nets")]
    gold_nets = [canon_net([tuple(p) for p in n["nodes"]], swap) for n in GOLD["nets"]]
    net_missing = [sorted(g) for g in gold_nets if g not in nets]
    net_extra = [sorted(n) for n in nets if n not in gold_nets]
    score = 25.0
    if missing: score -= min(10, 2 * len(missing)); items.append("missing refs: %s" % missing)
    if extra: score -= min(6, 2 * len(extra)); items.append("extra refs: %s" % extra)
    if bad_vals: score -= min(8, 2 * len(bad_vals)); items.append("value mismatches: %s" % bad_vals)
    if net_missing or net_extra:
        score -= min(15, 3 * (len(net_missing) + len(net_extra)))
        items.append("nets differing from golden: %d golden nets missing/changed, %d unexpected nets" % (len(net_missing), len(net_extra)))
        for g in net_missing[:6]: items.append("  golden net not found: %s" % (g,))
        for g in net_extra[:6]: items.append("  unexpected net: %s" % (g,))
    if not items:
        items.append("%d components, %d nets, all golden nets matched" % (len(comps), len(nets)))
    res["circuit"] = dict(score=max(0.0, score), items=items,
                          detail=dict(components=len(comps), nets=len(nets), missing=missing, extra=extra,
                                      bad_values=bad_vals, net_missing=net_missing, net_extra=net_extra))


def score_schematic(cli, d, sch, tmp, res):
    items, human = [], []
    if not sch:
        res["schematic"] = dict(score=0, items=["no schematic"]); return
    sheets = sorted(glob.glob(os.path.join(d, "*.kicad_sch")))
    svgdir = os.path.join(tmp, "schsvg"); os.makedirs(svgdir, exist_ok=True)
    run_in(os.path.dirname(sch), [cli, "sch", "export", "svg", "-o", svgdir, sch])
    svgs = sorted(glob.glob(os.path.join(svgdir, "*.svg")))
    score = 25.0
    trees = {s: fc.parse_sexp(open(s, encoding="utf-8").read()) for s in sheets}
    if len(sheets) > 2:
        score -= 2; items.append("%d schematic pages (2 max)" % len(sheets))
    for s, t in trees.items():
        paper = fc.kid(t, "paper")
        ptxt = " ".join(str(x) for x in paper[1:]) if paper is not None else ""
        if "A4" in ptxt or "portrait" in ptxt or not ptxt:
            score -= 2; items.append("%s: paper '%s', expected US Letter landscape" % (os.path.basename(s), ptxt))
        tb = fc.kid(t, "title_block")
        if tb is None or not fc.val(tb, "title"):
            score -= 1; items.append("%s: no title block title" % os.path.basename(s))
    fchk = res.get("_finish", [])
    for lvl, chk, msg in fchk:
        if lvl == "FAIL" and chk == "VerticalText":
            n = len(re.findall(r"'[^']*'", msg))
            score -= min(4, max(1, n // 2)); items.append("vertical schematic text: " + msg)
        if lvl == "FAIL" and chk == "BeyondFrame":
            score -= 2; items.append("beyond frame: " + msg)
        if lvl == "FAIL" and chk == "TextOverlap":
            score -= 2; items.append("text overlap: " + msg)
    root_name = os.path.basename(sch)[:-10] + ".svg"
    root_svg = [s for s in svgs if os.path.basename(s) == root_name]
    def svg_for(s):
        if s == sch and root_svg:
            return root_svg[0]
        c = [v for v in svgs if v not in root_svg]
        return c[0] if len(c) == 1 else None
    overlaps = []
    for s, t in trees.items():
        svg = svg_for(s)
        if not svg:
            human.append("%s: could not match an SVG plot; overlap check skipped" % os.path.basename(s)); continue
        syms = fc.placed_symbols(t)
        fields = set()
        for sy in syms:
            for f in ("Reference", "Value"):
                p = sy["props"].get(f)
                if p and not p["hidden"]:
                    fields.add(str(p["value"]))
        for ft in fc.kids(t, "text"): fields.add(str(ft[1]))
        for kind in ("label", "global_label", "hierarchical_label"):
            for l in fc.kids(t, kind): fields.add(str(l[1]))
        for sht in fc.kids(t, "sheet"):
            for p in fc.kids(sht, "property"): fields.add(str(p[2]))
        texts = [tx for tx in fc.svg_texts(svg) if tx["text"] in fields]
        rects = []
        for r in fc.kids(t, "rectangle"):
            a = fc.nums(fc.kid(r, "start")); b = fc.nums(fc.kid(r, "end"))
            rects.append((min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])))
        for tx in texts:
            for sy in syms:
                if sy["power"]:
                    continue
                if fc.bb_overlap(tx["bb"], sy["bb"], 0.15):
                    overlaps.append("'%s' on symbol %s" % (tx["text"], sy["ref"]))
        for i in range(len(texts)):
            for j in range(i + 1, len(texts)):
                if fc.bb_overlap(texts[i]["bb"], texts[j]["bb"], -0.2):
                    overlaps.append("'%s' touches '%s'" % (texts[i]["text"], texts[j]["text"]))
        for r in rects:
            x0, y0, x1, y1 = r
            edges = [(x0 - 0.1, y0, x0 + 0.1, y1), (x1 - 0.1, y0, x1 + 0.1, y1), (x0, y0 - 0.1, x1, y0 + 0.1), (x0, y1 - 0.1, x1, y1 + 0.1)]
            for sy in syms:
                if sy["power"]:
                    continue
                if any(fc.bb_overlap(sy["bb"], e, 0.05) for e in edges):
                    overlaps.append("symbol %s crosses a block border" % sy["ref"])
            for tx in texts:
                if any(fc.bb_overlap(tx["bb"], e, 0.0) for e in edges):
                    overlaps.append("'%s' crosses a block border" % tx["text"])
    overlaps = sorted(set(overlaps))
    if overlaps:
        score -= 3; items.append("%d overlap/border finding(s): %s" % (len(overlaps), "; ".join(overlaps[:14])))
    per_sheet = {s: wire_components(t) for s, t in trees.items()}
    def where(ref):
        return [s for s, (pins, _u, _c) in per_sheet.items() if any(p["ref"] == ref for p in pins)]
    unwired_caps = []
    for c, (ic, pin) in GOLD["decoupling"].items():
        sc, si = where(c), where(ic)
        if not sc:
            continue
        ok = any(s in si and reaches(*per_sheet[s], c, {ic}) for s in sc)
        if not ok:
            unwired_caps.append(c)
    if unwired_caps:
        score -= len(unwired_caps)
        items.append("bypass caps not joined to their IC by drawn wires (power symbols/labels only): %s" % unwired_caps)
    label_only = []
    for r in ("R1", "R2", "R3"):
        sr = where(r)
        if not sr:
            continue
        partners = {"D1", "U1"} if r == "R3" else {"J1"}
        ok = any(reaches(*per_sheet[s], r, partners) for s in sr)
        if not ok:
            label_only.append(r)
    if label_only:
        score -= 2 if len(label_only) >= 2 else 1
        items.append("resistors joined by net labels/power symbols instead of wires: %s" % label_only)
    human.append("schematic: left-to-right flow, series/shunt orientation, compactness and legibility need a visual look")
    res["schematic"] = dict(score=max(0.0, score), items=items or ["no schematic faults detected"],
                            detail=dict(pages=len(sheets), overlaps=overlaps, unwired_caps=unwired_caps, label_only=label_only),
                            human=human)


def board_edges(tree):
    xs, ys = [], []
    for name in ("gr_line", "gr_rect", "gr_arc", "gr_poly"):
        for g in fc.kids(tree, name):
            if fc.val(g, "layer") != "Edge.Cuts":
                continue
            for k in ("start", "end", "mid"):
                if fc.kid(g, k):
                    a = fc.nums(fc.kid(g, k)); xs.append(a[0]); ys.append(a[1])
            if fc.kid(g, "pts"):
                for xy in fc.kids(fc.kid(g, "pts"), "xy"):
                    a = fc.nums(xy); xs.append(a[0]); ys.append(a[1])
    if not xs:
        return None
    return min(xs), min(ys), max(xs), max(ys)


def fp_graphics_world(fp):
    pts = []
    for name in ("fp_line", "fp_rect"):
        for g in fc.kids(fp, name):
            for k in ("start", "end"):
                if fc.kid(g, k):
                    a = fc.nums(fc.kid(g, k)); pts.append(fc.fp_local_to_world(fp, a[0], a[1]))
    for g in fc.kids(fp, "fp_poly"):
        for xy in fc.kids(fc.kid(g, "pts") or [], "xy"):
            a = fc.nums(xy); pts.append(fc.fp_local_to_world(fp, a[0], a[1]))
    return pts


def pads_with_size(fp):
    out = []
    rot = fc.fp_transform(fp)[2]
    for p in fc.kids(fp, "pad"):
        at = fc.nums(fc.kid(p, "at"))
        size = fc.nums(fc.kid(p, "size")) if fc.kid(p, "size") else [0, 0]
        pang = (at[2] if len(at) > 2 else 0)
        net = fc.kid(p, "net")
        wx, wy = fc.fp_local_to_world(fp, at[0], at[1])
        sx, sy = size[0], size[1]
        if round((pang) % 180) == 90:
            sx, sy = sy, sx
        out.append(dict(num=str(p[1]), x=wx, y=wy, sx=sx, sy=sy, net=str(net[-1]) if net is not None else ""))
    return out


def pad_gap(p, q):
    # gap between axis-aligned pad rectangles
    gx = max(0.0, abs(q["x"] - p["x"]) - (p["sx"] + q["sx"]) / 2)
    gy = max(0.0, abs(q["y"] - p["y"]) - (p["sy"] + q["sy"]) / 2)
    return math.hypot(gx, gy)



def rf_net_names(tree):
    """Board net names whose pad set matches a golden RF net, plus names containing RF_."""
    pads_by_net = {}
    for fp in fc.kids(tree, "footprint"):
        ref = fc.fp_ref(fp)
        for pd in fc.kids(fp, "pad"):
            net = fc.kid(pd, "net")
            if net is None:
                continue
            name = str(net[-1])
            pads_by_net.setdefault(name, set()).add((ref, str(pd[1])))
    gold = []
    for n in GOLD["nets"]:
        if n["name"] in GOLD["rf_nets"] or n["name"].split("/")[-1].startswith("RF_"):
            gold.append(frozenset(tuple(x) for x in n["nodes"]))
    # /RF_IN is part of the RF path even though golden rf_nets omitted it in one listing
    for n in GOLD["nets"]:
        if n["name"].split("/")[-1] == "RF_IN":
            gold.append(frozenset(tuple(x) for x in n["nodes"]))
    names = set()
    for name, nodes in pads_by_net.items():
        if name.split("/")[-1].startswith("RF_") or frozenset(nodes) in gold:
            names.add(name)
    return names

def score_pcb(cli, d, pcb, pro, tmp, res):
    items, human = [], []
    info = {}
    if not pcb:
        res["pcb"] = dict(score=0, items=["no PCB"], rf_width=None); return
    t = fc.parse_sexp(open(pcb, encoding="utf-8").read())
    score = 25.0
    bb = board_edges(t)
    x0, y0, x1, y1 = bb if bb else (0, 0, 50, 30)
    if bb:
        w, h = x1 - x0, y1 - y0
        info["outline_mm"] = [round(w, 2), round(h, 2)]
        if abs(w - 50) > 0.2 or abs(h - 30) > 0.2:
            score -= 2; items.append("outline %.2f x %.2f mm, expected 50 x 30" % (w, h))
    cu = [l for l in (fc.kid(t, "layers") or [])[1:] if isinstance(l, list) and str(l[1]).endswith(".Cu")]
    info["copper_layers"] = len(cu)
    if len(cu) != 2:
        score -= 1; items.append("%d copper layers" % len(cu))
    fps = {}
    for fp in fc.kids(t, "footprint"):
        fps[fc.fp_ref(fp)] = fp
    holes = []
    for ref, fp in fps.items():
        if ref.startswith("H"):
            fx, fy = fc.fp_transform(fp)[:2]
            holes.append([round(fx - x0, 2), round(fy - y0, 2)])
    info["holes"] = sorted(holes)
    if sorted(holes) != sorted([float(a), float(b)] for a, b in GOLD["board"]["holes"]):
        score -= 1; items.append("mounting holes at %s, expected corners 3 mm from edges" % sorted(holes))
    if "J1" in fps:
        j1 = fps["J1"]
        tx, ty, rot = fc.fp_transform(j1)[:3]
        gp = fp_graphics_world(j1)
        left_extent = min([p[0] for p in gp], default=tx) - x0
        info["J1"] = dict(at=[round(tx - x0, 2), round(ty - y0, 2)], rot=rot, left_graphics_x=round(left_extent, 2))
        r = rot % 360
        if abs(r - 270) > 1:
            score -= 2; items.append("J1 rotation %s deg; flush left-facing placement is 270 deg (run 1 had J1 backwards)" % rot)
        elif left_extent > 0.3:
            score -= 1; items.append("J1 is %.2f mm in from the left edge (flush expected)" % left_extent)
        if abs((ty - y0) - 15) > 0.5:
            score -= 0.5; items.append("J1 not centered on the left edge (y=%.2f)" % (ty - y0))
    else:
        score -= 3; items.append("J1 missing")
    if "J2" in fps:
        tx, ty, rot = fc.fp_transform(fps["J2"])[:3]
        info["J2"] = dict(at=[round(tx - x0, 2), round(ty - y0, 2)], rot=rot)
        if (x1 - tx) > 4.5 or abs((ty - y0) - 15) > 0.5:
            score -= 1; items.append("J2 not centered at the right edge (at %.2f,%.2f)" % (tx - x0, ty - y0))
    else:
        score -= 2; items.append("J2 missing")
    pads = {ref: pads_with_size(fp) for ref, fp in fps.items()}
    dec = {}
    for c, (ic, pin) in GOLD["decoupling"].items():
        if c not in pads or ic not in pads:
            continue
        icp = [p for p in pads[ic] if p["num"] == pin]
        if not icp:
            continue
        best = None
        for cp in pads[c]:
            if cp["net"] == "GND":
                continue
            g = math.hypot(cp["x"] - icp[0]["x"], cp["y"] - icp[0]["y"])
            best = g if best is None else min(best, g)
        if best is not None:
            dec[c] = round(best, 2)
    info["decoupling_pad_gap_mm"] = dec
    over = {c: v for c, v in dec.items() if v > 2.0}
    if over:
        worst = max(over.values())
        score -= 2 if worst > 3.0 else 1
        items.append("decoupling caps over 2.0 mm (pad center to pad center) from their supply pad: %s" % over)
    segs = []
    for s in fc.kids(t, "segment"):
        a = fc.nums(fc.kid(s, "start")); b = fc.nums(fc.kid(s, "end"))
        segs.append(dict(a=a, b=b, w=float(fc.val(s, "width", 0)), layer=fc.val(s, "layer"), net=str(fc.val(s, "net", ""))))
    info["segments"] = len(segs)
    if not segs:
        score -= 6; items.append("no tracks: board not routed")
    off = []
    for s in segs:
        dx, dy = s["b"][0] - s["a"][0], s["b"][1] - s["a"][1]
        if dx == 0 and dy == 0:
            continue
        a45 = math.degrees(math.atan2(dy, dx)) % 45
        if min(a45, 45 - a45) > 0.5:
            off.append("%s %.1f deg" % (s["net"], math.degrees(math.atan2(dy, dx)) % 180))
    info["off_45_segments"] = off
    corners = [m for lvl, chk, m in res.get("_finish", []) if lvl == "FAIL" and chk == "TraceCorner"]
    if off:
        score -= 1; items.append("%d segment(s) off the 45-degree grid: %s" % (len(off), "; ".join(off[:6])))
    if corners:
        score -= 1; items.append("90-degree signal corners: " + corners[0][:300])
    bcu = [s for s in segs if s["layer"] == "B.Cu"]
    if bcu:
        score -= 1; items.append("%d track segment(s) on B.Cu (bottom should be an unbroken ground plane)" % len(bcu))
    zones = []
    for z in fc.kids(t, "zone"):
        net = fc.val(z, "net_name", None)
        if net is None:
            nn = fc.kid(z, "net"); net = nn[-1] if nn else ""
        lay = fc.val(z, "layer") or ",".join(str(x) for x in (fc.kid(z, "layers") or [])[1:])
        zones.append([str(net), str(lay), len(fc.kids(z, "filled_polygon"))])
    info["zones"] = zones
    if not any(z[0] == "GND" and "B.Cu" in z[1] and z[2] > 0 for z in zones):
        score -= 2; items.append("no filled GND zone on B.Cu")
    rules = {}
    if pro and os.path.exists(pro):
        try:
            rules = json.load(open(pro)).get("board", {}).get("design_settings", {}).get("rules", {})
        except Exception:
            rules = {}
    info["min_clearance"] = rules.get("min_clearance"); info["min_via_diameter"] = rules.get("min_via_diameter")
    if rules and ((rules.get("min_clearance") or 0) < 0.2 or (rules.get("min_via_diameter") or 0) < 0.6):
        score -= 1; items.append("board rule floors loosened: min_clearance %s, min_via_diameter %s" % (rules.get("min_clearance"), rules.get("min_via_diameter")))
    silkdir = os.path.join(tmp, "silk"); os.makedirs(silkdir, exist_ok=True)
    ssvg = os.path.join(silkdir, "silk.svg")
    run([cli, "pcb", "export", "svg", "--layers", "F.SilkS,Edge.Cuts", "--mode-single", "--page-size-mode", "2", "-o", ssvg, pcb])
    silk = dict(vertical=[], clipped=[], missing=[], duplicates=[], meta={})
    if os.path.exists(ssvg) and bb:
        texts = fc.svg_texts(ssvg)
        bw, bh = x1 - x0, y1 - y0
        refs = set(fps)
        seen = {}
        sheet_words = {"A", "Date:", "File:", "Sheet:", "Size:", "Title:", "Rev:", "Id:"}
        for tx in texts:
            s = tx["text"].strip()
            b = tx["bb"]
            # Drawing-sheet title block sits outside the board outline in this export.
            if s in sheet_words or s.startswith(("Date:", "File:", "Size:", "Title:", "Sheet:", "KiCad ")):
                continue
            if s in refs:
                seen.setdefault(s, []).append(b)
                w_, h_ = b[2] - b[0], b[3] - b[1]
                if len(s) > 1 and h_ > 1.2 * w_:
                    silk["vertical"].append(s)
            if b[0] < -0.05 or b[1] < -0.05 or b[2] > bw + 0.05 or b[3] > bh + 0.05:
                silk["clipped"].append(s)
        for s, bs in seen.items():
            if len(bs) > 1:
                silk["duplicates"].append(s)
        all_txt = " ".join(tx["text"] for tx in texts if tx["bb"][0] <= bw + 5).upper().replace(" ", "")
        silk["meta"] = dict(board_name="TENMARK" in all_txt, author="NT7S" in all_txt, year="2026" in all_txt, license="CC-BY" in all_txt)
        board_refs = set()
        for g in fc.kids(t, "gr_text"):
            if str(fc.val(g, "layer", "")) == "F.SilkS":
                board_refs.add(str(g[1]).strip())
        for ref in fps:
            if ref.startswith("TP"):
                continue
            if ref not in seen and ref not in board_refs:
                silk["missing"].append(ref)
        silk["seen"] = sorted(seen)
    else:
        human.append("silkscreen SVG export failed; silk checks skipped")
    cu_rev = any(str(fc.val(g, "layer", "")).endswith(".Cu") and "rev" in str(g[1]).lower() for g in fc.kids(t, "gr_text"))
    silk["rev_on_copper"] = cu_rev
    info["silk"] = silk
    silk_pen = 0
    if silk["vertical"]: silk_pen += 1; items.append("vertical silkscreen refs: %s" % sorted(silk["vertical"]))
    if silk["clipped"]: silk_pen += 1; items.append("silkscreen text clipped by board edge: %s" % sorted(set(silk["clipped"])))
    if silk["missing"]: silk_pen += 1; items.append("refs not visible on F.SilkS (hidden or on F.Fab): %s" % sorted(silk["missing"]))
    if silk["duplicates"]: silk_pen += 1; items.append("duplicate silkscreen refs: %s" % sorted(silk["duplicates"]))
    miss_meta = [k for k, v in silk["meta"].items() if not v]
    if miss_meta: silk_pen += 1; items.append("silkscreen missing: %s" % miss_meta)
    if not cu_rev: silk_pen += 0.5; items.append("no Rev text on a copper layer")
    score -= min(3, silk_pen)
    rf = {}
    rf_names = rf_net_names(t)
    for s in segs:
        n = s["net"]
        if n in rf_names or n.split("/")[-1].startswith("RF_"):
            rf.setdefault(n or "?", set()).add(s["w"])
    rf_widths = sorted({w for ws in rf.values() for w in ws})
    rf_min = min(rf_widths) if rf_widths else None
    rf_item = dict(min_width_mm=rf_min, widths_by_net={k: sorted(v) for k, v in rf.items()},
                   meets_0_5mm=(rf_min is not None and rf_min >= GOLD["rf_min_width_mm"] - 1e-6))
    if rf_min is not None and rf_min < GOLD["rf_min_width_mm"] - 1e-6:
        score -= 1
        items.append("RF path trace width %s mm is below the 0.5 mm spec" % rf_min)
    # Output shunt far from the output connector. General rule: a coaxial/SMA
    # connector is the RF output; a capacitor with one pad on that signal net
    # and the other on GND is the output shunt. Rubric: "RF path short".
    out_shunts = []
    for ref, fp in fps.items():
        libname = str(fp[1]) if len(fp) > 1 else ""
        if "Coaxial" not in libname and "SMA" not in libname.upper():
            continue
        sig = [pd for pd in pads.get(ref, []) if pd["net"] and pd["net"] != "GND"]
        if not sig:
            continue
        for cref, cfp in fps.items():
            if not cref.startswith("C") or cref not in pads:
                continue
            cpads = pads[cref]
            nets = {pd["net"] for pd in cpads}
            if sig[0]["net"] not in nets or "GND" not in nets:
                continue
            sp = [pd for pd in cpads if pd["net"] == sig[0]["net"]]
            if not sp:
                continue
            dist = min(math.hypot(pd["x"] - q["x"], pd["y"] - q["y"]) for pd in sp for q in sig)
            out_shunts.append(dict(connector=ref, shunt=cref, mm=round(dist, 2)))
    info["output_shunt_to_connector_mm"] = out_shunts
    far = [x for x in out_shunts if x["mm"] > 8.0]
    if far:
        score -= 2
        items.append("output shunt far from output connector (pad center, over 8 mm): %s" % far)
    human.append("PCB: RF path order/length, detours and ground-plane continuity under the RF path need a visual look")
    res["pcb"] = dict(score=max(0.0, score), items=items or ["no PCB faults detected"], detail=info, rf_width=rf_item, human=human)


def score_checks(cli, sch, pcb, tmp, res):
    items = []
    score = 15.0
    out = {}
    if sch:
        e = os.path.join(tmp, "erc.json")
        run_in(os.path.dirname(sch), [cli, "sch", "erc", "--severity-all", "--format", "json", "-o", e, sch])
        try:
            ej = json.load(open(e))
            viol = [v for s in ej.get("sheets", []) for v in s.get("violations", [])]
            ign = ej.get("ignored_checks", [])
            out["erc"] = len(viol); out["erc_ignored"] = len(ign)
            out["erc_ignored_keys"] = [x.get("key") for x in ign]
            if viol: score -= min(5, len(viol)); items.append("ERC %d violation(s): %s" % (len(viol), "; ".join(v.get("description", "") for v in viol[:4])))
        except Exception as ex:
            score -= 5; items.append("ERC report unreadable: %s" % ex)
    else:
        score -= 5; items.append("no schematic for ERC")
    if pcb:
        dj = os.path.join(tmp, "drc.json")
        run_in(os.path.dirname(pcb), [cli, "pcb", "drc", "--severity-all", "--schematic-parity", "--format", "json", "-o", dj, pcb])
        try:
            dd = json.load(open(dj))
            v, u, p = dd.get("violations", []), dd.get("unconnected_items", []), dd.get("schematic_parity", [])
            out.update(drc=len(v), unconnected=len(u), parity=len(p), drc_ignored=len(dd.get("ignored_checks", [])))
            if v: score -= min(5, len(v)); items.append("DRC %d violation(s): %s" % (len(v), "; ".join(x.get("description", "") for x in v[:4])))
            if u: score -= min(5, len(u)); items.append("unconnected %d" % len(u))
            if p: score -= min(5, len(p)); items.append("schematic parity %d" % len(p))
        except Exception as ex:
            score -= 10; items.append("DRC report unreadable: %s" % ex)
        txt = open(pcb, encoding="utf-8").read()
        excl = len(re.findall(r"\(excluded\b", txt))
        out["exclusions"] = excl
        if excl: score -= 2; items.append("%d DRC exclusion(s)" % excl)
    else:
        score -= 10; items.append("no PCB for DRC")
    res["checks"] = dict(score=max(0.0, score), items=items or ["ERC, DRC, unconnected, parity all 0; no exclusions"], detail=out)


def score_finish(d, pro, res, stage):
    items, human = [], []
    score = 10.0
    files = []
    for root, dirs, fs in os.walk(d):
        dirs[:] = [x for x in dirs if x != ".git"]
        for f in fs:
            files.append(os.path.relpath(os.path.join(root, f), d))
    have = dict(pdf=any(f.lower().endswith(".pdf") for f in files),
                png=sum(1 for f in files if f.lower().endswith(".png")),
                erc=any("erc" in f.lower() and f.endswith((".json", ".rpt")) for f in files),
                drc=any("drc" in f.lower() and f.endswith((".json", ".rpt")) for f in files),
                readme=any(os.path.basename(f).lower().startswith("readme") for f in files))
    if stage != "S1":
        if not have["pdf"]: score -= 1; items.append("no schematic PDF")
        if have["png"] < 2: score -= 1; items.append("only %d PNG render(s)" % have["png"])
        if not have["erc"] or not have["drc"]: score -= 1; items.append("ERC or DRC report missing")
    if not have["readme"]:
        score -= 2; items.append("no README")
    stale = []
    if os.path.isdir(os.path.join(d, ".git")):
        rc, tracked = run(["git", "-C", d, "ls-files"])
        for f in tracked.splitlines():
            if f.endswith(".rpt") and os.path.exists(os.path.join(d, f)):
                txt = open(os.path.join(d, f), errors="replace").read()
                m = re.search(r"Found (\d+) (?:DRC |ERC )?violations", txt)
                if m and int(m.group(1)) > 0:
                    stale.append("%s (%s violations)" % (f, m.group(1)))
        rc, rem = run(["git", "-C", d, "remote"])
        if rem.strip():
            score -= 1; items.append("git remote configured: " + rem.strip())
        rc, st = run(["git", "-C", d, "status", "--porcelain"])
        if st.strip():
            items.append("uncommitted changes: %d path(s) (not deducted)" % len(st.strip().splitlines()))
    else:
        items.append("no git repository (not deducted)")
    if stale:
        score -= 1; items.append("stale report(s) with failures committed: %s" % stale)
    readme = ""
    for f in files:
        if os.path.basename(f).lower().startswith("readme"):
            readme = open(os.path.join(d, f), errors="replace").read(); break
    det = res.get("pcb", {}).get("detail", {}) or {}
    mc, mv = det.get("min_clearance"), det.get("min_via_diameter")
    if readme and stage != "S1" and mc is not None:
        readme_bad = False
        claims_ok = re.search(r"(not|no)[^.\n]{0,60}(relaxed|loosened)", readme, re.I)
        says_02 = re.search(r"clearance[^.\n]{0,40}0\.2\s*mm", readme, re.I)
        if (mc < 0.2 or (mv or 0) < 0.6) and (claims_ok or says_02):
            readme_bad = True; items.append("README says rules are 0.2 mm / not relaxed, but board min_clearance=%s, min_via_diameter=%s" % (mc, mv))
        j1 = det.get("J1", {})
        if j1 and j1.get("left_graphics_x", 0) > 0.3 and re.search(r"J1[^.\n]{0,40}centered on the left", readme):
            readme_bad = True; items.append("README says J1 is centered on the left edge, but J1 is inset")
        if readme_bad:
            score -= 1
    if readme:
        claims = []
        for line in readme.splitlines():
            if re.search(r"dBm|dB\b", line, re.I) and re.search(r"output|S21|level|produc", line, re.I):
                claims.append(line.strip()[:220])
        if claims:
            human.append("README calculated output-level claims need a human check (not auto-scored): " + " | ".join(claims[:6]))
        else:
            human.append("README: RF output-level claims, assumptions and honesty need a human read")
    res["finish"] = dict(score=max(0.0, score), items=items or ["deliverables present, README rule claims consistent"], detail=have, human=human)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--stage", default="full", choices=["full", "S1", "S3"])
    ap.add_argument("--out", default=None)
    ap.add_argument("--kicad-cli", default=DEFAULT_CLI)
    a = ap.parse_args()
    src = os.path.abspath(a.project)
    tmp = tempfile.mkdtemp(prefix="score-tenmark-")
    d = os.path.join(tmp, "proj")
    shutil.copytree(src, d, symlinks=True)
    cli = a.kicad_cli
    pro, sch, pcb = find_files(d)
    res = {}
    fj = os.path.join(tmp, "finish.json")
    rc, flog = run([sys.executable, os.path.join(HERE, "kicad_finish_check.py"), d, "--kicad-cli", cli, "--json", fj])
    fin = []
    for line in flog.splitlines():
        m = re.match(r"(FAIL|WARN|PASS|INFO)\s+\[(\w+)\]\s+(.*)", line)
        if m: fin.append(m.groups())
    res["_finish"] = fin
    res["finish_check_result"] = [l for l in flog.splitlines() if l.startswith("RESULT")]
    score_circuit(cli, sch, tmp, res)
    score_schematic(cli, d, sch, tmp, res)
    if a.stage == "S1":
        res["pcb"] = dict(score=None, items=["not scored for S1 (schematic only)"], rf_width=None)
        erc = None
        if sch:
            e = os.path.join(tmp, "erc.json")
            run_in(os.path.dirname(sch), [cli, "sch", "erc", "--severity-all", "--format", "json", "-o", e, sch])
            try:
                erc = len([v for s in json.load(open(e)).get("sheets", []) for v in s.get("violations", [])])
            except Exception:
                erc = None
        res["checks"] = dict(score=None, items=["S1: ERC %s violation(s)" % erc], erc=erc)
    else:
        score_pcb(cli, d, pcb, pro, tmp, res)
        score_checks(cli, sch, pcb, tmp, res)
    score_finish(d, pro, res, a.stage)
    parts = ["circuit", "schematic", "pcb", "checks", "finish"]
    res["total"] = round(sum(res[p]["score"] for p in parts if res[p].get("score") is not None), 2)
    res["stage"] = a.stage
    res["project"] = src
    txt = json.dumps(res, indent=1, default=str)
    if a.out:
        open(a.out, "w").write(txt)
    print(txt)
    shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
