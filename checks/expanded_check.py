#!/usr/bin/env python3
"""Expanded finish checks for the pre_verify hook. Separate from score_tenmark.py.

Spec numbers are read from a prompt/spec text or from the project README.
No board name, reference or net name is hard-coded.
"""
import argparse, glob, json, math, os, re, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import kicad_finish_check as fc

CLI = "/opt/data/tools/kicad-11.0.0-rc1/squashfs-root/usr/bin/kicad-cli"


def run(cmd, cwd=None):
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    return p.returncode, p.stdout + p.stderr


def spec_text(project, spec_path):
    chunks = []
    if spec_path and os.path.exists(spec_path):
        chunks.append(open(spec_path, errors="replace").read())
    for name in os.listdir(project):
        if name.lower().endswith((".md", ".txt")):
            chunks.append(open(os.path.join(project, name), errors="replace").read())
    return "\n".join(chunks)


def spec_numbers(text):
    out = {}
    m = re.search(r"minimum clearance\s+([0-9.]+)\s*mm", text, re.I)
    if m:
        out["min_clearance"] = float(m.group(1))
    m = re.search(r"vias\s+([0-9.]+)\s*mm", text, re.I)
    if m:
        out["min_via_diameter"] = float(m.group(1))
    m = re.search(r"(?:signal path traces|RF)[^\n]{0,80}at least\s+([0-9.]+)\s*mm", text, re.I)
    if not m:
        m = re.search(r"at least\s+([0-9.]+)\s*mm wide", text, re.I)
    if m:
        out["rf_min_width"] = float(m.group(1))
    return out


def key(x, y):
    return (round(x, 2), round(y, 2))


def on_seg(p, a, b, tol=0.01):
    ax, ay = a; bx, by = b; px, py = p
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    if L2 == 0:
        return math.hypot(px - ax, py - ay) < tol
    t = ((px - ax) * dx + (py - ay) * dy) / L2
    if t < -1e-6 or t > 1 + 1e-6:
        return False
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy)) < tol


class UF:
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


def pin_positions(tree):
    libs = {}
    ls = fc.kid(tree, "lib_symbols")
    if ls is not None:
        for s in fc.kids(ls, "symbol"):
            libs[s[1]] = s
    out = []
    for s in fc.kids(tree, "symbol"):
        lib_id = str(fc.val(s, "lib_id") or "")
        at = fc.nums(fc.kid(s, "at"))
        x, y = at[0], at[1]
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
                if mirror == "x":
                    py = -py
                elif mirror == "y":
                    px = -px
                rx, ry = fc.rot_pt(px, py, ang)
                out.append(dict(ref=ref, lib=lib_id, pin=str(fc.val(p, "number")), x=x + rx, y=y - ry))
    return out


def wire_graph(tree):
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
        comp.setdefault(uf.f(key(p["x"], p["y"])), set()).add(p["ref"])
    return pins, uf, comp


def is_power_ref(ref):
    return str(ref).startswith("#")


def kind_of(pin):
    lib = pin["lib"].split(":")[-1].upper()
    ref = pin["ref"]
    if ref.startswith("C") or lib.startswith("C") or "CAP" in lib:
        return "C"
    if ref.startswith("R") or lib.startswith("R_") or lib == "R":
        return "R"
    return ""


def schematic_checks(project, cli, findings):
    sheets = sorted(glob.glob(os.path.join(project, "*.kicad_sch")))
    for sch in sheets:
        tree = fc.parse_sexp(open(sch, encoding="utf-8").read())
        pins, uf, comp = wire_graph(tree)
        by_ref = {}
        for p in pins:
            by_ref.setdefault(p["ref"], []).append(p)
        power_only_caps = []
        label_only_r = []
        for ref, ps in by_ref.items():
            if is_power_ref(ref) or not ps:
                continue
            kind = kind_of(ps[0])
            if kind not in ("C", "R"):
                continue
            partners = set()
            for p in ps:
                partners |= comp.get(uf.f(key(p["x"], p["y"])), set())
            others = {r for r in partners if r != ref and not is_power_ref(r)}
            if kind == "C" and not others:
                # only itself and power symbols on drawn wires
                powerish = any(is_power_ref(r) for r in partners)
                if powerish or True:
                    power_only_caps.append(ref)
            if kind == "R" and not others:
                label_only_r.append(ref)
        if power_only_caps:
            findings.append("schematic %s: capacitors joined only by power symbols or labels, no drawn wire to another part: %s" % (os.path.basename(sch), sorted(set(power_only_caps))))
        if label_only_r:
            findings.append("schematic %s: resistors with no drawn wire to another part: %s" % (os.path.basename(sch), sorted(set(label_only_r))))

        svgdir = tempfile.mkdtemp(prefix="exp2-svg-")
        run([cli, "sch", "export", "svg", "-o", svgdir, sch], cwd=project)
        svgs = glob.glob(os.path.join(svgdir, "*.svg"))
        if not svgs:
            continue
        texts = []
        for svg in svgs:
            texts.extend(fc.svg_texts(svg))
        syms = fc.placed_symbols(tree)
        fields = set()
        for sy in syms:
            for f in ("Reference", "Value"):
                pr = sy["props"].get(f)
                if pr and not pr["hidden"]:
                    fields.add(str(pr["value"]))
        for ft in fc.kids(tree, "text"):
            fields.add(str(ft[1]))
        for kind in ("label", "global_label", "hierarchical_label"):
            for l in fc.kids(tree, kind):
                fields.add(str(l[1]))
        texts = [tx for tx in texts if tx["text"] in fields]
        hits = []
        power_vals = {}
        for sy in syms:
            if not sy["power"]:
                continue
            val = str((sy["props"].get("Value") or {}).get("value") or "")
            if val:
                power_vals.setdefault(val, []).append(sy)
        def owned_by_power(tx):
            for sy in power_vals.get(tx["text"], []):
                if fc.dist_box_box(tx["bb"], sy["bb"]) < 6.5:
                    return True
            return False
        for tx in texts:
            if owned_by_power(tx):
                continue
            for sy in syms:
                if sy["power"]:
                    continue
                if fc.bb_overlap(tx["bb"], sy["bb"], 0.15):
                    hits.append("'%s' on %s" % (tx["text"], sy["ref"]))
        for i in range(len(texts)):
            for j in range(i + 1, len(texts)):
                if fc.bb_overlap(texts[i]["bb"], texts[j]["bb"], -0.2):
                    hits.append("'%s' touches '%s'" % (texts[i]["text"], texts[j]["text"]))
        rects = []
        for rct in fc.kids(tree, "rectangle"):
            a = fc.nums(fc.kid(rct, "start")); b = fc.nums(fc.kid(rct, "end"))
            rects.append((min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])))
        for x0, y0, x1, y1 in rects:
            edges = [(x0 - 0.1, y0, x0 + 0.1, y1), (x1 - 0.1, y0, x1 + 0.1, y1), (x0, y0 - 0.1, x1, y0 + 0.1), (x0, y1 - 0.1, x1, y1 + 0.1)]
            for sy in syms:
                if sy["power"]:
                    continue
                if any(fc.bb_overlap(sy["bb"], e, 0.05) for e in edges):
                    hits.append("%s crosses a block border" % sy["ref"])
            for tx in texts:
                if any(fc.bb_overlap(tx["bb"], e, 0.0) for e in edges):
                    hits.append("'%s' crosses a block border" % tx["text"])
        hits = sorted(set(hits))
        if hits:
            findings.append("schematic %s: overlap/border: %s" % (os.path.basename(sch), "; ".join(hits[:12])))


def board_edges(tree):
    xs, ys = [], []
    for name in ("gr_line", "gr_rect", "gr_arc", "gr_poly"):
        for g in fc.kids(tree, name):
            if fc.val(g, "layer") != "Edge.Cuts":
                continue
            for k in ("start", "end", "mid"):
                if fc.kid(g, k):
                    a = fc.nums(fc.kid(g, k)); xs.append(a[0]); ys.append(a[1])
    if not xs:
        return None
    return min(xs), min(ys), max(xs), max(ys)



def rf_path_widths(tree):
    """Trace the RF path from a coaxial output connector through series parts.

    Does not depend on net names. A series part has two pads on different
    non-ground nets. A shunt has one pad on GND and is not crossed.
    """
    fps = {}
    pads = {}
    for fp in fc.kids(tree, "footprint"):
        ref = fc.fp_ref(fp)
        fps[ref] = fp
        rows = []
        for pd in fc.kids(fp, "pad"):
            net = fc.kid(pd, "net")
            rows.append(str(net[-1]) if net is not None else "")
        pads[ref] = rows
    starts = []
    for ref, fp in fps.items():
        libname = str(fp[1]) if len(fp) > 1 else ""
        if "Coaxial" in libname or "SMA" in libname.upper():
            for net in pads[ref]:
                if net and net != "GND":
                    starts.append(net)
    if not starts:
        return [], "no coaxial output connector found"
    series = []
    for ref, rows in pads.items():
        nets = [n for n in rows if n]
        uniq = set(nets)
        if len(uniq) == 2 and "GND" not in uniq and not ref.startswith(("J", "H", "TP")):
            series.append((ref, tuple(uniq)))
    seen = set(starts)
    frontier = list(starts)
    while frontier:
        net = frontier.pop()
        for ref, pair in series:
            if net not in pair:
                continue
            other = pair[0] if pair[1] == net else pair[1]
            if other not in seen:
                seen.add(other)
                frontier.append(other)
    widths = []
    for seg in fc.kids(tree, "segment"):
        net = str(fc.val(seg, "net", "") or "")
        if net in seen:
            widths.append(float(fc.val(seg, "width", 0) or 0))
    how = "traced %d net(s) from coaxial connector through series parts" % len(seen)
    return widths, how


def pcb_checks(project, cli, spec, findings):
    pcbs = sorted(glob.glob(os.path.join(project, "*.kicad_pcb")))
    if not pcbs:
        return
    pcb = pcbs[0]
    tree = fc.parse_sexp(open(pcb, encoding="utf-8").read())
    pros = sorted(glob.glob(os.path.join(project, "*.kicad_pro")))
    rules = {}
    if pros:
        try:
            rules = json.load(open(pros[0])).get("board", {}).get("design_settings", {}).get("rules", {})
        except Exception:
            rules = {}
    if "min_clearance" in spec and rules.get("min_clearance") is not None and rules["min_clearance"] + 1e-9 < spec["min_clearance"]:
        findings.append("board rule floor min_clearance %s is below spec %s" % (rules.get("min_clearance"), spec["min_clearance"]))
    if "min_via_diameter" in spec and rules.get("min_via_diameter") is not None and rules["min_via_diameter"] + 1e-9 < spec["min_via_diameter"]:
        findings.append("board rule floor min_via_diameter %s is below spec %s" % (rules.get("min_via_diameter"), spec["min_via_diameter"]))

    if "rf_min_width" in spec:
        widths, how = rf_path_widths(tree)
        if widths and min(widths) + 1e-9 < spec["rf_min_width"]:
            findings.append("RF trace width %s mm is below spec %s mm (%s)" % (min(widths), spec["rf_min_width"], how))
        elif not widths:
            findings.append("RF trace width not measured: %s" % how)

    bb = board_edges(tree)
    silk = os.path.join(tempfile.mkdtemp(prefix="exp2-silk-"), "silk.svg")
    run([cli, "pcb", "export", "svg", "--layers", "F.SilkS,Edge.Cuts", "--mode-single", "--page-size-mode", "2", "-o", silk, pcb], cwd=project)
    refs = {}
    hidden = []
    for fp in fc.kids(tree, "footprint"):
        ref = fc.fp_ref(fp)
        refs[ref] = fp
        for pr in fc.kids(fp, "property"):
            if len(pr) > 2 and pr[1] == "Reference":
                hide = fc.val(pr, "hide") == "yes" or any(isinstance(e, list) and e and e[0] == "hide" and len(e) > 1 and e[1] == "yes" for e in pr)
                layer = str(fc.val(pr, "layer", ""))
                if hide or (layer and layer != "F.SilkS" and not ref.startswith("H")):
                    hidden.append(ref)
        board_labels = {str(g[1]).strip() for g in fc.kids(tree, "gr_text") if str(fc.val(g, "layer", "")) == "F.SilkS"}
    hidden_all = list(hidden)
    def labeled_on_board(ref):
        if ref in board_labels:
            return True
        for lab in board_labels:
            if lab == ref or lab.startswith(ref + " ") or lab.startswith(ref + "-") or lab.startswith(ref + ":"):
                return True
        return False
    hidden = [r for r in hidden if not labeled_on_board(r)]
    if hidden:
        findings.append("silkscreen refs hidden or not on F.SilkS: %s" % sorted(set(hidden)))
    if bb and os.path.exists(silk):
        x0, y0, x1, y1 = bb
        bw, bh = x1 - x0, y1 - y0
        seen = {}
        vertical, clipped = [], []
        sheet_words = ("Date:", "File:", "Size:", "Title:", "Sheet:", "KiCad ")
        for tx in fc.svg_texts(silk):
            s = tx["text"].strip()
            b = tx["bb"]
            if s in ("A",) or s.startswith(sheet_words):
                continue
            if s in refs:
                seen.setdefault(s, []).append(b)
                w_, h_ = b[2] - b[0], b[3] - b[1]
                if len(s) > 1 and h_ > 1.2 * w_:
                    vertical.append(s)
            near = b[2] > -8 and b[0] < bw + 8 and b[3] > -8 and b[1] < bh + 8
            if near and (b[0] < -0.05 or b[1] < -0.05 or b[2] > bw + 0.05 or b[3] > bh + 0.05):
                clipped.append(s)
        if vertical:
            findings.append("vertical silkscreen refs: %s" % sorted(set(vertical)))
        if clipped:
            findings.append("silkscreen text outside board outline: %s" % sorted(set(clipped)))
        dups = sorted(s for s, bs in seen.items() if len(bs) > 1)
        # board text repeating a footprint ref
        board_txt = [str(g[1]).strip() for g in fc.kids(tree, "gr_text") if str(fc.val(g, "layer", "")) == "F.SilkS"]
        for s in board_txt:
            if s in seen and s in refs and s not in hidden_all:
                dups.append(s)
        if dups:
            findings.append("duplicate silkscreen refs: %s" % sorted(set(dups)))

    readme = ""
    for name in os.listdir(project):
        if name.lower().startswith("readme"):
            readme = open(os.path.join(project, name), errors="replace").read()
    if readme and rules:
        mc = rules.get("min_clearance")
        mv = rules.get("min_via_diameter")
        claims_ok = re.search(r"(not|no)[^\.\n]{0,60}(relaxed|loosened)", readme, re.I)
        m = re.search(r"clearance[^\n]{0,40}?([0-9]+(?:\.[0-9]+)?)\s*mm", readme, re.I)
        if mc is not None and m and abs(float(m.group(1)) - float(mc)) > 1e-6:
            findings.append("README clearance claim %s mm does not match board min_clearance %s" % (m.group(1), mc))
        elif claims_ok and "min_clearance" in spec and mc is not None and mc + 1e-9 < spec["min_clearance"]:
            findings.append("README says rules were not relaxed, but board min_clearance %s is below spec %s" % (mc, spec["min_clearance"]))
        if claims_ok and "min_via_diameter" in spec and mv is not None and mv + 1e-9 < spec["min_via_diameter"]:
            findings.append("README says rules were not relaxed, but board min_via_diameter %s is below spec %s" % (mv, spec["min_via_diameter"]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("project")
    ap.add_argument("--spec", default=None)
    ap.add_argument("--kicad-cli", default=CLI)
    ap.add_argument("--json", default=None)
    a = ap.parse_args()
    project = os.path.abspath(a.project)
    text = spec_text(project, a.spec)
    spec = spec_numbers(text)
    findings = []
    schematic_checks(project, a.kicad_cli, findings)
    pcb_checks(project, a.kicad_cli, spec, findings)
    # Decoupling distance is a WARN in kicad_finish_check between 2.0 and 3.0 mm.
    # Include those warnings so a resume message can name them.
    fj = os.path.join(tempfile.mkdtemp(prefix="exp2-dec-"), "finish.log")
    rc, flog = run([sys.executable, os.path.join(HERE, "kicad_finish_check.py"), project, "--kicad-cli", a.kicad_cli], cwd=project)
    for line in flog.splitlines():
        if "[Decoupling]" in line and (line.startswith("WARN") or line.startswith("FAIL")):
            findings.append("bypass capacitor distance: " + line.split("]", 1)[-1].strip())
    # Schematic consistency and silkscreen checks (added 25 Dec 2026).
    import consistency_silk_checks as cs
    findings.extend(cs.schematic_consistency(project))
    for f in cs.silkscreen_checks(project, a.kicad_cli, board_edges):
        if f not in findings:
            findings.append(f)
    for f in cs.symbol_findings(project) + cs.route_findings(project, board_edges):
        if f not in findings:
            findings.append(f)
    result = {"spec": spec, "findings": findings}
    out = json.dumps(result, indent=1)
    if a.json:
        open(a.json, "w").write(out)
    print(out)


if __name__ == "__main__":
    main()
