#!/usr/bin/env python3
"""kicad_finish_check.py - general pre-finish check for a KiCad project (KiCad 11 CLI).

Usage:
  python3 kicad_finish_check.py <project_dir | project.kicad_pro | root.kicad_sch | board.kicad_pcb>
         [--kicad-cli PATH] [--json OUT.json] [--decouple-fail-mm 3.0] [--decouple-warn-mm 2.0]

Checks (FAIL makes the exit code 1; WARNING is advisory and never fails the run):
  FAIL  ERC violations (kicad-cli sch erc, all severities)
  FAIL  DRC violations, unconnected items, schematic parity (kicad-cli pcb drc --schematic-parity)
  FAIL  every schematic page is US Letter landscape and has a title block with a title
  FAIL  visible Reference/Value/free text drawn vertically on a schematic page
  FAIL  visible schematic text overlapping other visible text
  WARN  visible Reference/Value text far from its own symbol (heuristic)
  FAIL  schematic graphics or text beyond the drawing-sheet frame (frame read from the SVG plot)
  FAIL  edge/horizontal connector whose opening faces into the board, or that is not at a board edge
  WARN  connector whose opening direction cannot be derived from its footprint (heuristic)
  FAIL  decoupling capacitor (C, one pad on GND, other pad on a power net) farther than
        --decouple-fail-mm from the nearest supply pad of an IC/active part on the same net
  WARN  decoupling capacitor between --decouple-warn-mm and --decouple-fail-mm
  WARN  block rectangle with a low content fill or a large empty interior region (heuristic)
  FAIL  track segment whose angle is not 0, 45, 90 or 135 degrees (tolerance 0.5 degrees), on every net
  FAIL  90-degree corner between two connected track segments on a signal net (tolerance 1 degree);
        power and ground nets, T-junctions and joints inside a pad or via are not flagged for corners
Only the Python standard library plus Pillow (optional, for the empty-space warning) are used.
The project is never modified: checks run on a temporary copy.
"""
import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

DEFAULT_CLI = "/opt/data/tools/kicad-11.0.0-rc1/squashfs-root/usr/bin/kicad-cli"

RESULTS = []  # (level, check, message)


def add(level, check, msg):
    RESULTS.append((level, check, msg))


# ---------------------------------------------------------------- s-expressions
def parse_sexp(text):
    toks = re.findall(r'\s*("(?:[^"\\]|\\.)*"|[()]|[^\s()"]+)', text)
    stack = [[]]
    for t in toks:
        t = t.strip()
        if t == "(":
            stack.append([])
        elif t == ")":
            node = stack.pop()
            stack[-1].append(node)
        else:
            if t.startswith('"'):
                t = t[1:-1].replace('\\"', '"').replace("\\\\", "\\")
            else:
                try:
                    t = float(t) if re.match(r"^[-+]?(\d+\.?\d*|\.\d+)(e[-+]?\d+)?$", t) else t
                except ValueError:
                    pass
            stack[-1].append(t)
    return stack[0][0]


def kids(node, name):
    return [c for c in node[1:] if isinstance(c, list) and c and c[0] == name]


def kid(node, name):
    k = kids(node, name)
    return k[0] if k else None


def val(node, name, default=None):
    k = kid(node, name)
    if k is None or len(k) < 2:
        return default
    return k[1]


def nums(node):
    return [x for x in node[1:] if isinstance(x, float)]


# ---------------------------------------------------------------- project discovery
def find_project(arg):
    arg = os.path.abspath(arg)
    if os.path.isdir(arg):
        pros = sorted(f for f in os.listdir(arg) if f.endswith(".kicad_pro"))
        if not pros:
            sys.exit(f"ERROR: no .kicad_pro in {arg}")
        pro = os.path.join(arg, pros[0])
    else:
        pro = arg
    base = os.path.splitext(pro)[0]
    d = os.path.dirname(pro)
    sch = base + ".kicad_sch"
    pcb = base + ".kicad_pcb"
    if not os.path.exists(sch):
        c = sorted(f for f in os.listdir(d) if f.endswith(".kicad_sch"))
        sch = os.path.join(d, c[0]) if c else None
    if not os.path.exists(pcb):
        c = sorted(f for f in os.listdir(d) if f.endswith(".kicad_pcb"))
        pcb = os.path.join(d, c[0]) if c else None
    return d, sch if sch and os.path.exists(sch) else None, pcb if pcb and os.path.exists(pcb) else None


def run(cmd, cwd=None):
    p = subprocess.run(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    return p.returncode, p.stdout


# ---------------------------------------------------------------- ERC / DRC
def check_erc_drc(cli, sch, pcb, tmp):
    if sch:
        out = os.path.join(tmp, "erc.json")
        rc, log = run([cli, "sch", "erc", "--format", "json", "--severity-all", "-o", out, os.path.basename(sch)], cwd=os.path.dirname(sch))
        if not os.path.exists(out):
            add("FAIL", "ERC", f"kicad-cli sch erc did not produce a report (exit {rc}): {log.strip()[:300]}")
        else:
            d = json.load(open(out))
            viol = []
            for s in d.get("sheets", []):
                for v in s.get("violations", []):
                    if not v.get("excluded"):
                        viol.append(f"{s.get('path', '')}: {v.get('type')}: {v.get('description')}")
            if viol:
                add("FAIL", "ERC", f"{len(viol)} ERC violation(s): " + "; ".join(viol[:8]))
            else:
                add("PASS", "ERC", "0 ERC violations")
    else:
        add("FAIL", "ERC", "no schematic found")
    if pcb:
        out = os.path.join(tmp, "drc.json")
        rc, log = run([cli, "pcb", "drc", "--format", "json", "--severity-all", "--schematic-parity", "-o", out, os.path.basename(pcb)], cwd=os.path.dirname(pcb))
        if not os.path.exists(out):
            add("FAIL", "DRC", f"kicad-cli pcb drc did not produce a report (exit {rc}): {log.strip()[:300]}")
        else:
            d = json.load(open(out))
            v = [x for x in d.get("violations", []) if not x.get("excluded")]
            u = d.get("unconnected_items", [])
            p = d.get("schematic_parity", [])
            add("FAIL" if v else "PASS", "DRC", f"{len(v)} DRC violation(s)" + (": " + "; ".join(x.get("description", "") for x in v[:6]) if v else ""))
            add("FAIL" if u else "PASS", "Unconnected", f"{len(u)} unconnected item(s)" + (": " + "; ".join((x.get("description", "")) for x in u[:6]) if u else ""))
            if "schematic_parity" not in d:
                add("FAIL", "Parity", "DRC report has no schematic_parity section")
            else:
                add("FAIL" if p else "PASS", "Parity", f"{len(p)} schematic parity issue(s)" + (": " + "; ".join(x.get("description", "") for x in p[:6]) if p else ""))
            ign = [x.get("key") for x in d.get("ignored_checks", [])]
            if ign:
                add("INFO", "DRC", "DRC checks ignored by project settings: " + ", ".join(ign))
    else:
        add("FAIL", "DRC", "no PCB found")


# ---------------------------------------------------------------- schematic structure
def sheet_files(root):
    """Return list of (path, page_label) for root and all hierarchical subsheets."""
    out = []
    seen = set()

    def walk(path, label):
        rp = os.path.realpath(path)
        if rp in seen or not os.path.exists(path):
            return
        seen.add(rp)
        tree = parse_sexp(open(path, encoding="utf-8").read())
        out.append((path, label, tree))
        for sh in kids(tree, "sheet"):
            fname = None
            sname = None
            for pr in kids(sh, "property"):
                if len(pr) > 2 and pr[1] == "Sheetfile":
                    fname = pr[2]
                if len(pr) > 2 and pr[1] == "Sheetname":
                    sname = pr[2]
            if fname:
                walk(os.path.join(os.path.dirname(path), fname), sname or fname)
    walk(root, "root")
    return out


def check_paper_title(sheets):
    for path, label, tree in sheets:
        name = os.path.basename(path)
        paper = kid(tree, "paper")
        if paper is None:
            add("FAIL", "Paper", f"{name}: no paper size set")
        else:
            size = paper[1] if len(paper) > 1 else ""
            portrait = any(isinstance(x, str) and x == "portrait" for x in paper[2:])
            if size != "USLetter" or portrait:
                add("FAIL", "Paper", f"{name}: paper is {size}{' portrait' if portrait else ''}, expected US Letter landscape")
            else:
                add("PASS", "Paper", f"{name}: US Letter landscape")
        tb = kid(tree, "title_block")
        title = val(tb, "title", "") if tb is not None else ""
        if tb is None:
            add("FAIL", "TitleBlock", f"{name}: no title block")
        elif not str(title).strip():
            add("FAIL", "TitleBlock", f"{name}: title block has an empty title")
        else:
            add("PASS", "TitleBlock", f"{name}: title block present (title '{title}')")


# ---------------------------------------------------------------- SVG helpers
SVGNS = "{http://www.w3.org/2000/svg}"


def parse_transform(tr):
    """Return affine matrix (a,b,c,d,e,f) for an SVG transform list."""
    m = (1, 0, 0, 1, 0, 0)
    for name, args in re.findall(r"(\w+)\s*\(([^)]*)\)", tr or ""):
        v = [float(x) for x in re.split(r"[\s,]+", args.strip()) if x]
        if name == "rotate":
            ang = math.radians(v[0])
            cx, cy = (v[1], v[2]) if len(v) > 2 else (0, 0)
            r = (math.cos(ang), math.sin(ang), -math.sin(ang), math.cos(ang), 0, 0)
            m = mat_mul(m, mat_mul((1, 0, 0, 1, cx, cy), mat_mul(r, (1, 0, 0, 1, -cx, -cy))))
        elif name == "translate":
            m = mat_mul(m, (1, 0, 0, 1, v[0], v[1] if len(v) > 1 else 0))
        elif name == "scale":
            m = mat_mul(m, (v[0], 0, 0, v[1] if len(v) > 1 else v[0], 0, 0))
        elif name == "matrix":
            m = mat_mul(m, tuple(v))
    return m


def mat_mul(m1, m2):
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (a1 * a2 + c1 * b2, b1 * a2 + d1 * b2, a1 * c2 + c1 * d2, b1 * c2 + d1 * d2,
            a1 * e2 + c1 * f2 + e1, b1 * e2 + d1 * f2 + f1)


def apply(m, x, y):
    a, b, c, d, e, f = m
    return (a * x + c * y + e, b * x + d * y + f)


def _path_points(d):
    pts = []
    toks = re.findall(r"[MLAZmlaz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?", d)
    i = 0
    cmd = None
    cur = (0.0, 0.0)
    while i < len(toks):
        t = toks[i]
        if re.match(r"[A-Za-z]", t):
            cmd = t
            i += 1
            if cmd in "Zz":
                continue
            continue
        if cmd in ("M", "L"):
            x, y = float(toks[i]), float(toks[i + 1])
            i += 2
            cur = (x, y)
            pts.append(cur)
            if cmd == "M":
                cmd = "L"
        elif cmd == "A":
            rx, ry, rot, laf, sf, x, y = [float(v) for v in toks[i:i + 7]]
            i += 7
            r = max(rx, ry)
            # conservative: arc stays within r of its endpoints
            pts.extend([(cur[0] - r, cur[1] - r), (cur[0] + r, cur[1] + r), (x - r, y - r), (x + r, y + r)])
            cur = (x, y)
        else:
            i += 1
    return pts


def svg_texts(svg_path):
    """Visible text items from KiCad's stroked-text groups (glyph outlines, already in page mm)."""
    root = ET.parse(svg_path).getroot()
    out = []
    for g in root.iter(SVGNS + "g"):
        if g.get("class") != "stroked-text":
            continue
        d = g.find(SVGNS + "desc")
        txt = (d.text or "") if d is not None else ""
        pts = []
        for p in g.iter(SVGNS + "path"):
            pts.extend(_path_points(p.get("d", "")))
        if not pts or not txt.strip():
            continue
        b = bbox(pts)
        w, h = b[2] - b[0], b[3] - b[1]
        out.append(dict(text=txt, bb=b, w=w, h=h))
    uniq = {}
    for t in out:
        key = (t["text"], tuple(round(v, 2) for v in t["bb"]))
        uniq[key] = t
    return list(uniq.values())


def svg_frame(svg_path):
    """Inner drawing-sheet frame: the second largest axis-aligned page rectangle in the plot."""
    s = open(svg_path, encoding="utf-8").read()
    vb = re.search(r'viewBox="([\d.\s-]+)"', s)
    pw, ph = [float(x) for x in vb.group(1).split()][2:]
    rects = []
    for m in re.finditer(r'<path d="M([-\d.]+) ([-\d.]+)\s*L([-\d.]+) ([-\d.]+)\s*L([-\d.]+) ([-\d.]+)\s*L([-\d.]+) ([-\d.]+)\s*L([-\d.]+) ([-\d.]+)', s):
        v = [float(x) for x in m.groups()]
        xs = v[0::2]
        ys = v[1::2]
        w = max(xs) - min(xs)
        h = max(ys) - min(ys)
        if w > 0.6 * pw and h > 0.6 * ph:
            rects.append((w * h, min(xs), min(ys), max(xs), max(ys)))
    rects = sorted(set(rects), reverse=True)
    if len(rects) >= 2:
        r = rects[1]
    elif rects:
        r = rects[0]
    else:
        return (10.0, 10.0, pw - 10.0, ph - 10.0), False
    return (r[1], r[2], r[3], r[4]), True


def bbox(pts):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


def bb_overlap(a, b, m=0.05):
    return (min(a[2], b[2]) - max(a[0], b[0]) > m) and (min(a[3], b[3]) - max(a[1], b[1]) > m)


def poly_overlap(p, q):
    """Separating axis test for two convex quads; returns True if interiors overlap."""
    for poly in (p, q):
        for i in range(len(poly)):
            x1, y1 = poly[i]
            x2, y2 = poly[(i + 1) % len(poly)]
            ax, ay = -(y2 - y1), x2 - x1
            pp = [ax * x + ay * y for x, y in p]
            qq = [ax * x + ay * y for x, y in q]
            if max(pp) <= min(qq) + 1e-6 or max(qq) <= min(pp) + 1e-6:
                return False
    return True


def shrink(pts, f=0.15):
    cx = sum(p[0] for p in pts) / len(pts)
    cy = sum(p[1] for p in pts) / len(pts)
    return [(cx + (x - cx) * (1 - f), cy + (y - cy) * (1 - f)) for x, y in pts]


# ---------------------------------------------------------------- symbol geometry
def rot_pt(x, y, deg):
    a = math.radians(deg)
    return (x * math.cos(a) - y * math.sin(a), x * math.sin(a) + y * math.cos(a))


def lib_symbol_points(libsym, unit, body_style):
    pts = []
    pins = []

    def collect(node):
        for c in node[1:]:
            if not isinstance(c, list) or not c:
                continue
            t = c[0]
            if t in ("rectangle",):
                s = nums(kid(c, "start"))
                e = nums(kid(c, "end"))
                pts.extend([(s[0], s[1]), (e[0], s[1]), (e[0], e[1]), (s[0], e[1])])
            elif t == "polyline":
                for xy in kids(kid(c, "pts") or [], "xy"):
                    pts.append(tuple(nums(xy)[:2]))
            elif t == "circle":
                cx, cy = nums(kid(c, "center"))[:2]
                r = float(val(c, "radius", 0))
                pts.extend([(cx - r, cy - r), (cx + r, cy + r)])
            elif t == "arc":
                for k in ("start", "mid", "end"):
                    if kid(c, k):
                        pts.append(tuple(nums(kid(c, k))[:2]))
            elif t == "pin":
                at = nums(kid(c, "at"))
                pins.append((at[0], at[1]))

    for sub in kids(libsym, "symbol"):
        m = re.match(r".*_(\d+)_(\d+)$", str(sub[1]))
        if m:
            u, b = int(m.group(1)), int(m.group(2))
            if u not in (0, unit) or b not in (0, body_style):
                continue
        collect(sub)
    collect(libsym)
    return pts, pins


def placed_symbols(tree):
    libs = {}
    ls = kid(tree, "lib_symbols")
    if ls is not None:
        for s in kids(ls, "symbol"):
            libs[s[1]] = s
    out = []
    for s in kids(tree, "symbol"):
        lib_id = val(s, "lib_id")
        at = nums(kid(s, "at"))
        x, y = at[0], at[1]
        ang = at[2] if len(at) > 2 else 0
        mirror = val(s, "mirror")
        unit = int(val(s, "unit", 1) or 1)
        bs = int(val(s, "body_style", 1) or 1)
        props = {}
        for pr in kids(s, "property"):
            if len(pr) > 2:
                hidden = val(pr, "hide") == "yes" or any(len(e) > 1 and e[1] == "yes" for e in kids(pr, "hide"))
                props[pr[1]] = dict(value=pr[2], hidden=hidden)
        ref = props.get("Reference", {}).get("value", "?")
        pts, pins = ([], [])
        if lib_id in libs:
            pts, pins = lib_symbol_points(libs[lib_id], unit, bs)
        allp = pts + pins
        wp = []
        for px, py in allp:
            if mirror == "x":
                py = -py
            elif mirror == "y":
                px = -px
            rx, ry = rot_pt(px, py, ang)
            # KiCad symbol coordinates: library Y axis points up, sheet Y points down
            wp.append((x + rx, y - ry))
        if wp:
            bb = bbox(wp)
        else:
            bb = (x - 1.27, y - 1.27, x + 1.27, y + 1.27)
        out.append(dict(ref=ref, lib=lib_id, at=(x, y), angle=ang, props=props, bb=bb,
                        power=str(ref).startswith("#")))
    return out


def visible_fields(tree):
    """Map text string -> list of (ref, field) for visible Reference/Value fields."""
    m = {}
    for s in placed_symbols(tree):
        for f in ("Reference", "Value"):
            p = s["props"].get(f)
            if p and not p["hidden"] and str(p["value"]).strip():
                m.setdefault(str(p["value"]), []).append((s["ref"], f, s))
    return m


def free_texts(tree):
    res = []
    for t in kids(tree, "text"):
        res.append(str(t[1]))
    return res


def dist_box_box(a, b):
    dx = max(a[0] - b[2], b[0] - a[2], 0)
    dy = max(a[1] - b[3], b[1] - a[3], 0)
    return math.hypot(dx, dy)


def _norm(s):
    return re.sub(r"[^a-z0-9]", "", str(s).lower())


def match_pages(sheets, svgs):
    """Map sheet index (1-based, root first) to its SVG.
    KiCad names the root page '<root>.svg' and each subsheet '<root>-<Sheetname>.svg'
    (characters like '/' become '_')."""
    res = {}
    root_stem = _norm(os.path.splitext(os.path.basename(sheets[0][0]))[0])
    used = set()
    for i, (path, label, tree) in enumerate(sheets, 1):
        stem = _norm(os.path.splitext(os.path.basename(path))[0])
        for s in svgs:
            if s in used:
                continue
            b = _norm(os.path.splitext(os.path.basename(s))[0])
            if i == 1:
                if b == root_stem:
                    res[i] = s
                    used.add(s)
                    break
            else:
                if b == root_stem + _norm(label) or b.endswith(stem) or (b.startswith(root_stem) and b.endswith(_norm(label))):
                    res[i] = s
                    used.add(s)
                    break
    return res


def check_schematic_pages(cli, sheets, tmp, args):
    # Export the root once (hierarchical subsheets cannot be loaded on their own); one SVG per page, in page order.
    root_path = sheets[0][0]
    outdir = os.path.join(tmp, "svg")
    framedir = os.path.join(tmp, "svgframe")
    os.makedirs(outdir, exist_ok=True)
    os.makedirs(framedir, exist_ok=True)
    rc, log = run([cli, "sch", "export", "svg", "--exclude-drawing-sheet", "-o", outdir, os.path.basename(root_path)], cwd=os.path.dirname(root_path))
    run([cli, "sch", "export", "svg", "-o", framedir, os.path.basename(root_path)], cwd=os.path.dirname(root_path))
    svgs = sorted(os.path.join(outdir, f) for f in os.listdir(outdir) if f.endswith(".svg"))
    fsvgs = sorted(os.path.join(framedir, f) for f in os.listdir(framedir) if f.endswith(".svg"))
    pages = match_pages(sheets, svgs)
    fpages = match_pages(sheets, fsvgs)
    for idx, (path, label, tree) in enumerate(sheets, 1):
        name = os.path.basename(path)
        svg = pages.get(idx)
        if svg is None:
            add("FAIL", "Render", f"{name}: SVG export failed: {log.strip()[:200]}")
            continue
        texts = svg_texts(svg)
        frame, found = svg_frame(fpages.get(idx) or svg)
        if not found:
            add("WARN", "Frame", f"{name}: drawing-sheet frame not found in plot; assuming 10 mm margins")
        fields = visible_fields(tree)
        power_vals = set()
        for s_ in placed_symbols(tree):
            if s_["power"]:
                for f_ in ("Reference", "Value"):
                    if f_ in s_["props"]:
                        power_vals.add(str(s_["props"][f_]["value"]))
        for s_ in list(fields):
            if s_ in power_vals and all(sym_["power"] for _, _, sym_ in fields[s_]):
                del fields[s_]
        freetxt = set(free_texts(tree))
        labels = set()
        for kind in ("label", "global_label", "hierarchical_label"):
            for l in kids(tree, kind):
                labels.add(str(l[1]))

        # vertical text: visible Reference/Value fields and free text
        vert = []
        for t in texts:
            s = t["text"]
            if s in fields or s in freetxt:
                if len(s.strip()) >= 2 and t["h"] > 1.3 * t["w"]:
                    vert.append(s)
        vert = sorted(set(vert))
        if vert:
            add("FAIL", "VerticalText", f"{name}: vertical text: " + ", ".join(f"'{v}'" for v in vert))
        else:
            add("PASS", "VerticalText", f"{name}: no vertical Reference/Value/free text")

        # overlaps between visible texts (fields, free text, labels)
        vis = [t for t in texts if t["text"] in fields or t["text"] in freetxt or t["text"] in labels]
        overlaps = []
        for i in range(len(vis)):
            for j in range(i + 1, len(vis)):
                if bb_overlap(vis[i]["bb"], vis[j]["bb"]):
                    overlaps.append((vis[i]["text"], vis[j]["text"]))
        if overlaps:
            add("FAIL", "TextOverlap", f"{name}: {len(overlaps)} overlapping text pair(s): " + "; ".join(f"'{a}' / '{b}'" for a, b in overlaps[:10]))
        else:
            add("PASS", "TextOverlap", f"{name}: no overlapping visible text")

        # detached fields (heuristic warning)
        detached = []
        for s_txt, lst in fields.items():
            for ref, f, sym in lst:
                if sym["power"]:
                    continue
                cands = [t for t in texts if t["text"] == s_txt]
                if not cands:
                    continue
                # choose the candidate closest to this symbol
                d = min(dist_box_box(t["bb"], sym["bb"]) for t in cands)
                if d > args.detached_mm:
                    detached.append(f"{ref} {f} '{s_txt}' is {d:.1f} mm from its symbol")
        if detached:
            add("WARN", "DetachedText", f"{name} (heuristic): " + "; ".join(sorted(set(detached))))
        else:
            add("PASS", "DetachedText", f"{name}: Reference/Value text close to its symbol")

        # beyond frame: sheet graphics + texts
        beyond = []
        fx0, fy0, fx1, fy1 = frame
        tol = 0.05
        for kind in ("rectangle",):
            for r in kids(tree, kind):
                s = nums(kid(r, "start"))
                e = nums(kid(r, "end"))
                x0, x1 = min(s[0], e[0]), max(s[0], e[0])
                y0, y1 = min(s[1], e[1]), max(s[1], e[1])
                if x0 < fx0 - tol or y0 < fy0 - tol or x1 > fx1 + tol or y1 > fy1 + tol:
                    beyond.append(f"rectangle ({x0:.2f},{y0:.2f})-({x1:.2f},{y1:.2f})")
        for pl in kids(tree, "polyline"):
            for xy in kids(kid(pl, "pts") or [], "xy"):
                x, y = nums(xy)[:2]
                if x < fx0 - tol or y < fy0 - tol or x > fx1 + tol or y > fy1 + tol:
                    beyond.append(f"polyline point ({x:.2f},{y:.2f})")
                    break
        for t in texts:
            b = t["bb"]
            if b[0] < fx0 - tol or b[1] < fy0 - tol or b[2] > fx1 + tol or b[3] > fy1 + tol:
                beyond.append(f"text '{t['text']}'")
        if beyond:
            add("FAIL", "BeyondFrame", f"{name}: outside the frame ({fx0:.1f},{fy0:.1f})-({fx1:.1f},{fy1:.1f}): " + "; ".join(sorted(set(beyond))[:10]))
        else:
            add("PASS", "BeyondFrame", f"{name}: all boxes and text inside the frame")

        check_block_fill(svg, tree, name, args)


def _segments_from_svg(svg):
    """All stroked geometry segments and shape outlines in page mm (including glyph strokes)."""
    root = ET.parse(svg).getroot()
    segs = []
    shapes = []

    def walk(e, m):
        tr = e.get("transform")
        if tr:
            m = mat_mul(m, parse_transform(tr))
        tag = e.tag.split("}")[1]
        if tag == "path":
            pts = [apply(m, x, y) for x, y in _path_points(e.get("d", ""))]
            for i in range(len(pts) - 1):
                segs.append((pts[i], pts[i + 1]))
            if len(pts) == 1:
                segs.append((pts[0], pts[0]))
        elif tag == "rect":
            x, y = float(e.get("x", 0)), float(e.get("y", 0))
            w, h = float(e.get("width", 0)), float(e.get("height", 0))
            cs = [apply(m, x, y), apply(m, x + w, y), apply(m, x + w, y + h), apply(m, x, y + h)]
            shapes.append(cs)
        elif tag == "circle":
            cx, cy, r = float(e.get("cx", 0)), float(e.get("cy", 0)), float(e.get("r", 0))
            pts = [apply(m, cx + r * math.cos(2 * math.pi * i / 24), cy + r * math.sin(2 * math.pi * i / 24)) for i in range(24)]
            shapes.append(pts)
        for ch in e:
            walk(ch, m)

    walk(root, (1, 0, 0, 1, 0, 0))
    for cs in shapes:
        for i in range(len(cs)):
            segs.append((cs[i], cs[(i + 1) % len(cs)]))
    return segs


def check_block_fill(svg, tree, name, args):
    rects = []
    for r in kids(tree, "rectangle"):
        s = nums(kid(r, "start"))
        e = nums(kid(r, "end"))
        rects.append((min(s[0], e[0]), min(s[1], e[1]), max(s[0], e[0]), max(s[1], e[1])))
    if not rects:
        return
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        add("INFO", "BlockFill", "Pillow not available; empty-space warning skipped")
        return
    segs = _segments_from_svg(svg)
    scale = 4  # px per mm
    warns = []
    for (x0, y0, x1, y1) in rects:
        wmm, hmm = x1 - x0, y1 - y0
        if wmm < 5 or hmm < 5:
            continue
        W, H = int(wmm * scale) + 1, int(hmm * scale) + 1
        im = Image.new("1", (W, H), 0)
        dr = ImageDraw.Draw(im)
        for (ax, ay), (bx, by) in segs:
            if max(ax, bx) < x0 or min(ax, bx) > x1 or max(ay, by) < y0 or min(ay, by) > y1:
                continue
            dr.line([((ax - x0) * scale, (ay - y0) * scale), ((bx - x0) * scale, (by - y0) * scale)], fill=1, width=2)
        px = im.load()
        m = int(1.0 * scale)
        step = 1  # px
        cols = list(range(m, W - m, step))
        rows = list(range(m, H - m, step))
        if len(cols) < 4 or len(rows) < 4:
            continue
        mask = [[px[cc, rr] for cc in cols] for rr in rows]
        total = len(cols) * len(rows)
        filled = sum(sum(1 for v in row if v) for row in mask)
        frac = filled / total if total else 1
        hgt = [0] * len(cols)
        best = 0
        for row in mask:
            for i, v in enumerate(row):
                hgt[i] = 0 if v else hgt[i] + 1
            st = []
            for i in range(len(cols) + 1):
                h = hgt[i] if i < len(cols) else 0
                start = i
                while st and st[-1][1] > h:
                    s0, h0 = st.pop()
                    best = max(best, h0 * (i - s0))
                    start = s0
                st.append((start, h))
        best_mm2 = best / (scale * scale)
        area = wmm * hmm
        if frac < args.fill_warn or best_mm2 > args.empty_rect_warn * area:
            warns.append(f"box ({x0:.1f},{y0:.1f})-({x1:.1f},{y1:.1f}) {wmm:.0f}x{hmm:.0f} mm: drawn content covers {frac * 100:.0f}% of the box interior, largest empty rectangle {best_mm2:.0f} mm^2 ({best_mm2 / area * 100:.0f}% of box)")
    if warns:
        add("WARN", "BlockFill", f"{name} (heuristic, review visually): " + "; ".join(warns))
    else:
        add("PASS", "BlockFill", f"{name}: block boxes reasonably filled")


# ---------------------------------------------------------------- PCB
def fp_transform(fp):
    tr = kid(fp, "transform")
    if tr is not None:
        t = nums(kid(tr, "translate"))
        r = kid(tr, "rotate")
        rot = float(r[1]) if r is not None and len(r) > 1 else 0.0
        s = nums(kid(tr, "scale")) if kid(tr, "scale") else [1.0, 1.0]
        return t[0], t[1], rot, s[0], s[1]
    at = kid(fp, "at")
    if at is not None:
        a = nums(at)
        return a[0], a[1], (a[2] if len(a) > 2 else 0.0), 1.0, 1.0
    return 0.0, 0.0, 0.0, 1.0, 1.0


def fp_local_to_world(fp, x, y):
    tx, ty, rot, sx, sy = fp_transform(fp)
    a = -math.radians(rot)  # KiCad board rotation is counter-clockwise on screen; Y axis points down
    x, y = x * sx, y * sy
    return (tx + x * math.cos(a) - y * math.sin(a), ty + x * math.sin(a) + y * math.cos(a))


def fp_ref(fp):
    for pr in kids(fp, "property"):
        if len(pr) > 2 and pr[1] == "Reference":
            return str(pr[2])
    for t in kids(fp, "fp_text"):
        if len(t) > 2 and t[1] == "reference":
            return str(t[2])
    return "?"


def fp_pads(fp):
    out = []
    for p in kids(fp, "pad"):
        at = nums(kid(p, "at"))
        net = kid(p, "net")
        netname = ""
        if net is not None:
            netname = str(net[-1])
        wx, wy = fp_local_to_world(fp, at[0], at[1])
        out.append(dict(num=str(p[1]), type=p[2], x=wx, y=wy, net=netname))
    return out


def edge_segments(tree):
    segs = []
    for kind in ("gr_line", "gr_rect", "gr_arc", "gr_poly", "gr_circle"):
        for g in kids(tree, kind):
            if val(g, "layer") != "Edge.Cuts":
                continue
            if kind == "gr_line":
                s = nums(kid(g, "start"))
                e = nums(kid(g, "end"))
                segs.append(((s[0], s[1]), (e[0], e[1])))
            elif kind == "gr_rect":
                s = nums(kid(g, "start"))
                e = nums(kid(g, "end"))
                c = [(s[0], s[1]), (e[0], s[1]), (e[0], e[1]), (s[0], e[1])]
                for i in range(4):
                    segs.append((c[i], c[(i + 1) % 4]))
            elif kind == "gr_poly":
                pts = [tuple(nums(xy)[:2]) for xy in kids(kid(g, "pts") or [], "xy")]
                for i in range(len(pts)):
                    segs.append((pts[i], pts[(i + 1) % len(pts)]))
            elif kind == "gr_circle":
                c = nums(kid(g, "center"))
                e = nums(kid(g, "end"))
                r = math.hypot(e[0] - c[0], e[1] - c[1])
                n = 64
                pts = [(c[0] + r * math.cos(2 * math.pi * i / n), c[1] + r * math.sin(2 * math.pi * i / n)) for i in range(n)]
                for i in range(n):
                    segs.append((pts[i], pts[(i + 1) % n]))
            elif kind == "gr_arc":
                # approximate by chords through start/mid/end
                s = nums(kid(g, "start"))
                m = nums(kid(g, "mid"))
                e = nums(kid(g, "end"))
                segs.append(((s[0], s[1]), (m[0], m[1])))
                segs.append(((m[0], m[1]), (e[0], e[1])))
    return segs


def point_in_board(pt, segs):
    x, y = pt
    inside = False
    for (x1, y1), (x2, y2) in segs:
        if (y1 > y) != (y2 > y):
            xi = x1 + (y - y1) * (x2 - x1) / (y2 - y1)
            if x < xi:
                inside = not inside
    return inside


def ray_exit_distance(origin, direction, segs, maxd=1000.0):
    """Distance from origin along direction to the first Edge.Cuts crossing; None if none."""
    ox, oy = origin
    dx, dy = direction
    best = None
    for (x1, y1), (x2, y2) in segs:
        sx, sy = x2 - x1, y2 - y1
        den = dx * sy - dy * sx
        if abs(den) < 1e-12:
            continue
        t = ((x1 - ox) * sy - (y1 - oy) * sx) / den
        u = ((x1 - ox) * dy - (y1 - oy) * dx) / den
        if t > 1e-6 and -1e-9 <= u <= 1 + 1e-9:
            if best is None or t < best:
                best = t
    return best


def fp_graphics_points(fp):
    pts = []
    for kind in ("fp_line", "fp_rect", "fp_poly", "fp_circle", "fp_arc"):
        for g in kids(fp, kind):
            lay = val(g, "layer", "")
            if lay not in ("F.Fab", "B.Fab", "F.CrtYd", "B.CrtYd"):
                continue
            for k in ("start", "end", "center"):
                if kid(g, k):
                    pts.append(tuple(nums(kid(g, k))[:2]))
            if kid(g, "pts"):
                for xy in kids(kid(g, "pts"), "xy"):
                    pts.append(tuple(nums(xy)[:2]))
    for p in kids(fp, "pad"):
        at = nums(kid(p, "at"))
        pts.append((at[0], at[1]))
    return pts


def opening_vector_local(fp, name, segs):
    """Return (vector, method) in local footprint coords, or (None, reason)."""
    for t in kids(fp, "fp_text"):
        if len(t) > 2 and str(t[2]).strip().lower() in ("pcb edge", "pcb edges"):
            at = nums(kid(t, "at"))
            if math.hypot(at[0], at[1]) > 0.3:
                return (at[0], at[1]), "footprint 'PCB Edge' marker"
    if "edge" in name.lower():
        # edge-launch part: the mating side is the part of the footprint that lies outside the board outline
        outside = []
        inside = []
        for p in fp_graphics_points(fp):
            w = fp_local_to_world(fp, p[0], p[1])
            (outside if not point_in_board(w, segs) else inside).append(p)
        if outside and inside:
            ox = sum(p[0] for p in outside) / len(outside)
            oy = sum(p[1] for p in outside) / len(outside)
            ix = sum(p[0] for p in inside) / len(inside)
            iy = sum(p[1] for p in inside) / len(inside)
            if math.hypot(ox - ix, oy - iy) > 0.2:
                return (ox - ix, oy - iy), "edge-launch geometry outside the board outline"
        # fall back: pads sit on the board side, the body extends past the edge
        pts = fp_graphics_points(fp)
        pads = [tuple(nums(kid(p, "at"))[:2]) for p in kids(fp, "pad")]
        if pts and pads:
            cx = sum(p[0] for p in pts) / len(pts)
            cy = sum(p[1] for p in pts) / len(pts)
            px = sum(p[0] for p in pads) / len(pads)
            py = sum(p[1] for p in pads) / len(pads)
            if math.hypot(cx - px, cy - py) > 0.5:
                return (cx - px, cy - py), "edge-launch body relative to pads (heuristic)"
    return None, "no 'PCB Edge' marker and opening side not derivable"


def check_connectors(pcb_tree, args):
    segs = edge_segments(pcb_tree)
    if not segs:
        add("WARN", "Connector", "no Edge.Cuts outline found; connector checks skipped")
        return
    checked = 0
    for fp in kids(pcb_tree, "footprint"):
        name = str(fp[1])
        ref = fp_ref(fp)
        lname = name.lower()
        is_conn = lname.startswith("connector") or ref.startswith("J")
        if not is_conn:
            continue
        has_marker = any(len(t) > 2 and str(t[2]).strip().lower().startswith("pcb edge") for t in kids(fp, "fp_text"))
        horizontal = has_marker or "horizontal" in lname or "edge" in lname or "right_angle" in lname or "rightangle" in lname
        if not horizontal:
            add("INFO", "Connector", f"{ref} ({name}): not an edge/horizontal connector; opening check not applicable")
            continue
        vec, method = opening_vector_local(fp, name, segs)
        if vec is None:
            add("WARN", "Connector", f"{ref} ({name}): opening direction unknown ({method}); check visually that the opening faces out over the board edge")
            continue
        checked += 1
        tx, ty, rot, sx, sy = fp_transform(fp)
        w = fp_local_to_world(fp, vec[0], vec[1])
        dx, dy = w[0] - tx, w[1] - ty
        n = math.hypot(dx, dy)
        dx, dy = dx / n, dy / n
        # is the origin inside the board? if outside, start from just inside
        d_fwd = ray_exit_distance((tx, ty), (dx, dy), segs)
        d_back = ray_exit_distance((tx, ty), (-dx, -dy), segs)
        inside = point_in_board((tx, ty), segs)
        ang = math.degrees(math.atan2(dy, dx))
        dirs = {(1, 0): "+X (right)", (-1, 0): "-X (left)", (0, 1): "+Y (down)", (0, -1): "-Y (up)"}
        dname = dirs.get((round(dx), round(dy)), f"{ang:.0f} deg")
        if d_fwd is None or d_back is None:
            add("WARN", "Connector", f"{ref}: could not trace opening direction to the board edge")
            continue
        if not inside:
            # origin outside outline: decide by which side the body is
            pass
        if d_fwd > d_back + 0.5:
            add("FAIL", "Connector", f"{ref} ({name}): opening faces {dname}, into the board (board edge is {d_back:.2f} mm behind, {d_fwd:.2f} mm ahead); turn it so the opening faces out over the nearest board edge [{method}]")
        elif d_fwd > args.edge_dist_mm:
            add("FAIL", "Connector", f"{ref} ({name}): opening faces out ({dname}) but the connector is {d_fwd:.2f} mm from that edge (limit {args.edge_dist_mm:.1f} mm); move it to the board edge [{method}]")
        else:
            add("PASS", "Connector", f"{ref} ({name}): opening faces out ({dname}), {d_fwd:.2f} mm to the board edge [{method}]")
    if checked == 0:
        add("INFO", "Connector", "no edge/horizontal connectors with a derivable opening direction")


GND_RE = re.compile(r"(^|[/_.-])(a|d|p)?gnd", re.I)
PWR_RE = re.compile(r"(^[+-]?\d+v\d*)|(\bv?cc\b)|(\bv?dd)|(\bvbus)|(\bvbat)|(^v[+-]$)|(\bvin\b)|(^solar\+$)|(_sw$)", re.I)


def is_gnd(n):
    return bool(n) and "gnd" in n.lower()


def is_power(n):
    if not n or is_gnd(n):
        return False
    s = n.split("/")[-1]
    return bool(PWR_RE.search(s))


def check_decoupling(pcb_tree, args):
    fps = []
    for fp in kids(pcb_tree, "footprint"):
        fps.append(dict(ref=fp_ref(fp), name=str(fp[1]), pads=fp_pads(fp), layer=val(fp, "layer", "F.Cu")))
    found = 0
    for c in fps:
        if not re.match(r"^C\d", c["ref"]):
            continue
        pads = [p for p in c["pads"] if p["num"]]
        if len(pads) != 2:
            continue
        g = [p for p in pads if is_gnd(p["net"])]
        o = [p for p in pads if not is_gnd(p["net"])]
        if len(g) != 1 or len(o) != 1 or not is_power(o[0]["net"]):
            continue
        found += 1
        best = None
        for f in fps:
            if f is c:
                continue
            if not re.match(r"^(U|IC)\d", f["ref"]):
                continue
            for p in f["pads"]:
                if p["net"] == o[0]["net"]:
                    d = math.hypot(p["x"] - o[0]["x"], p["y"] - o[0]["y"])
                    if best is None or d < best[0]:
                        best = (d, f["ref"], p["num"])
        if best is None:
            add("WARN", "Decoupling", f"{c['ref']} ({o[0]['net']}): no IC supply pad on the same net; distance not checked")
            continue
        msg = f"{c['ref']} is {best[0]:.2f} mm (pad to pad) from {best[1]} pin {best[2]} on {o[0]['net']}"
        if best[0] > args.decouple_fail_mm:
            add("FAIL", "Decoupling", msg + f"; limit {args.decouple_fail_mm:.1f} mm")
        elif best[0] > args.decouple_warn_mm:
            add("WARN", "Decoupling", msg + f"; target under {args.decouple_warn_mm:.1f} mm")
        else:
            add("PASS", "Decoupling", msg)
    if found == 0:
        add("INFO", "Decoupling", "no decoupling capacitors identified (C with one GND pad and one power-net pad)")



# ---------------------------------------------------------------- trace angles and corners
ANGLE_TOL_DEG = 0.5      # a segment within this many degrees of 0/45/90/135 is on the 45-degree grid
CORNER_TOL_DEG = 1.0     # a turn within this many degrees of 90 counts as a 90-degree corner
POINT_TOL_MM = 0.001     # endpoints closer than this are the same point


def _pt_key(p):
    return (round(p[0] / POINT_TOL_MM), round(p[1] / POINT_TOL_MM))


def _seg_angle(a, b):
    return math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])) % 180.0


def _grid_dev(ang):
    return min(abs(ang - q) for q in (0.0, 45.0, 90.0, 135.0, 180.0))


def _on_interior(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    L2 = dx * dx + dy * dy
    if L2 == 0:
        return False
    t = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / L2
    if t <= 0.0 or t >= 1.0:
        return False
    qx, qy = a[0] + t * dx, a[1] + t * dy
    if math.hypot(p[0] - qx, p[1] - qy) > POINT_TOL_MM * 10:
        return False
    # not an interior hit if p is effectively an endpoint
    return math.hypot(p[0] - a[0], p[1] - a[1]) > POINT_TOL_MM * 10 and math.hypot(p[0] - b[0], p[1] - b[1]) > POINT_TOL_MM * 10


def _board_pads(tree):
    pads = []
    for fp in kids(tree, "footprint"):
        _, _, frot, _, _ = fp_transform(fp)
        for p in kids(fp, "pad"):
            at = kid(p, "at")
            if at is None:
                continue
            a = nums(at)
            size = nums(kid(p, "size")) if kid(p, "size") else [0.0, 0.0]
            wx, wy = fp_local_to_world(fp, a[0], a[1])
            prot = a[2] if len(a) > 2 else 0.0
            net = kid(p, "net")
            layers = kid(p, "layers")
            pads.append(dict(x=wx, y=wy, sx=size[0] if size else 0.0, sy=size[1] if len(size) > 1 else (size[0] if size else 0.0),
                             rot=(frot + prot) % 360.0, shape=str(p[3]) if len(p) > 3 else "",
                             net=str(net[-1]) if net is not None else "",
                             layers=[str(x) for x in layers[1:]] if layers is not None else []))
    return pads


def _in_pad(pt, pad, margin=0.0):
    dx, dy = pt[0] - pad["x"], pt[1] - pad["y"]
    a = math.radians(pad["rot"])
    lx = dx * math.cos(a) + dy * math.sin(a)
    ly = -dx * math.sin(a) + dy * math.cos(a)
    hx, hy = pad["sx"] / 2.0 + margin, pad["sy"] / 2.0 + margin
    if pad["shape"] == "circle":
        return math.hypot(lx, ly) <= max(hx, hy)
    if pad["shape"] == "oval":
        # stadium: exact test via clamped circle is overkill; use ellipse-free bounding box shrunk at corners
        if abs(lx) > hx or abs(ly) > hy:
            return False
        r = min(hx, hy)
        cx = max(abs(lx) - (hx - r), 0.0)
        cy = max(abs(ly) - (hy - r), 0.0)
        return math.hypot(cx, cy) <= r
    return abs(lx) <= hx and abs(ly) <= hy


def _layer_match(layers, layer):
    return (not layers) or layer in layers or "*.Cu" in layers


def check_trace_angles(tree):
    segs = []
    seen = set()
    for s in kids(tree, "segment"):
        a = tuple(nums(kid(s, "start"))[:2])
        b = tuple(nums(kid(s, "end"))[:2])
        if len(a) < 2 or len(b) < 2 or math.hypot(b[0] - a[0], b[1] - a[1]) < 1e-6:
            continue
        net = str(val(s, "net", "") or "")
        layer = str(val(s, "layer", "") or "")
        key = (tuple(sorted([_pt_key(a), _pt_key(b)])), net, layer)
        if key in seen:
            continue
        seen.add(key)
        segs.append(dict(a=a, b=b, net=net, layer=layer))
    arcs = len(kids(tree, "arc"))

    # 1. segment angles on every net, power and ground included
    off = []
    for s in segs:
        ang = _seg_angle(s["a"], s["b"])
        dev = _grid_dev(ang)
        if dev > ANGLE_TOL_DEG:
            mx, my = (s["a"][0] + s["b"][0]) / 2.0, (s["a"][1] + s["b"][1]) / 2.0
            off.append((s["net"], mx, my, ang, dev, s["layer"], s["a"], s["b"]))
    if off:
        parts = [f"{o[0]} {o[5]} ({o[6][0]:.3f},{o[6][1]:.3f})-({o[7][0]:.3f},{o[7][1]:.3f}) at {o[3]:.1f} deg"
                 for o in sorted(off, key=lambda o: (o[0], o[1], o[2]))]
        add("FAIL", "TraceAngle", f"{len(off)} of {len(segs)} track segment(s) are off the 45-degree grid "
            f"(tolerance {ANGLE_TOL_DEG} deg; all nets, power and ground included): " + "; ".join(parts))
    else:
        add("PASS", "TraceAngle", f"all {len(segs)} track segment(s) are on the 45-degree grid (tolerance {ANGLE_TOL_DEG} deg)")

    # 2. 90-degree corners between connected segments on signal nets
    pads = _board_pads(tree)
    vias = []
    for v in kids(tree, "via"):
        at = nums(kid(v, "at"))
        size = val(v, "size", 0.6)
        vias.append((at[0], at[1], float(size) if isinstance(size, float) else 0.6, str(val(v, "net", "") or "")))

    groups = {}
    for i, s in enumerate(segs):
        groups.setdefault((s["net"], s["layer"]), []).append(i)

    corners = []
    skipped_power = 0
    for (net, layer), idx in groups.items():
        # candidate points: every endpoint
        pts = {}
        for i in idx:
            for p in (segs[i]["a"], segs[i]["b"]):
                pts.setdefault(_pt_key(p), p)
        for key, p in pts.items():
            rays = []  # direction angles of copper leaving p
            ends = 0
            through = 0
            for i in idx:
                s = segs[i]
                hit_a = _pt_key(s["a"]) == key
                hit_b = _pt_key(s["b"]) == key
                if hit_a or hit_b:
                    other = s["b"] if hit_a else s["a"]
                    rays.append(math.degrees(math.atan2(other[1] - p[1], other[0] - p[0])) % 360.0)
                    ends += 1
                elif _on_interior(p, s["a"], s["b"]):
                    d = math.degrees(math.atan2(s["b"][1] - s["a"][1], s["b"][0] - s["a"][0])) % 360.0
                    rays.append(d)
                    rays.append((d + 180.0) % 360.0)
                    through += 1
            if len(rays) != 2:
                continue  # dead end, or a T/X junction or branch: not a corner between two connected segments
            d = abs(rays[0] - rays[1]) % 360.0
            between = min(d, 360.0 - d)  # angle between the two outgoing directions; 180 = straight
            turn = 180.0 - between       # direction change of the trace
            if abs(turn - 90.0) > CORNER_TOL_DEG:
                continue
            # pad entry or via: the joint lies inside pad or via copper
            in_pad = any(_in_pad(p, pd) and (pd["net"] == net or pd["net"] == "") and _layer_match(pd["layers"], layer) for pd in pads)
            in_via = any(math.hypot(p[0] - v[0], p[1] - v[1]) <= v[2] / 2.0 for v in vias)
            if in_pad or in_via:
                continue
            if is_gnd(net) or is_power(net):
                skipped_power += 1
                continue
            corners.append((net, p, turn, layer))
    if corners:
        parts = [f"{c[0]} {c[3]} at ({c[1][0]:.3f}, {c[1][1]:.3f}), turn {c[2]:.1f} deg"
                 for c in sorted(corners, key=lambda c: (c[0], c[1]))]
        add("FAIL", "TraceCorner", f"{len(corners)} 90-degree corner(s) on signal nets (tolerance {CORNER_TOL_DEG} deg); "
            "chamfer each with 45-degree bends: " + "; ".join(parts))
    else:
        add("PASS", "TraceCorner", f"no 90-degree corners between connected segments on signal nets (tolerance {CORNER_TOL_DEG} deg)")
    add("INFO", "TraceCorner", f"power and ground nets are not checked for 90-degree corners ({skipped_power} such corner(s) found and not flagged); "
        "T-junctions, branches, and joints inside a pad or via are not counted"
        + (f"; {arcs} track arc(s) present, arcs are not measured" if arcs else ""))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("project")
    ap.add_argument("--kicad-cli", default=os.environ.get("KICAD11_CLI", DEFAULT_CLI))
    ap.add_argument("--json", default=None)
    ap.add_argument("--decouple-fail-mm", type=float, default=3.0)
    ap.add_argument("--decouple-warn-mm", type=float, default=2.0)
    ap.add_argument("--detached-mm", type=float, default=10.0)
    ap.add_argument("--edge-dist-mm", type=float, default=8.0)
    ap.add_argument("--fill-warn", type=float, default=0.12)
    ap.add_argument("--empty-rect-warn", type=float, default=0.35)
    ap.add_argument("--dpi", type=int, default=100)
    args = ap.parse_args()

    cli = args.kicad_cli
    if not os.path.exists(cli):
        sys.exit(f"ERROR: KiCad 11 CLI not found at {cli}")
    rc, ver = run([cli, "version"])
    d, sch, pcb = find_project(args.project)

    tmp = tempfile.mkdtemp(prefix="kicad-finish-")
    try:
        # work on a copy so nothing in the project is touched
        work = os.path.join(tmp, "proj")
        shutil.copytree(d, work, ignore=shutil.ignore_patterns("*-backups", ".git"))
        sch_w = os.path.join(work, os.path.relpath(sch, d)) if sch else None
        pcb_w = os.path.join(work, os.path.relpath(pcb, d)) if pcb else None
        print(f"KiCad finish check: {d}")
        print(f"kicad-cli: {cli} ({ver.strip()})")
        check_erc_drc(cli, sch_w, pcb_w, tmp)
        if sch_w:
            sheets = sheet_files(sch_w)
            check_paper_title(sheets)
            check_schematic_pages(cli, sheets, tmp, args)
        if pcb_w:
            tree = parse_sexp(open(pcb_w, encoding="utf-8").read())
            check_connectors(tree, args)
            check_decoupling(tree, args)
            check_trace_angles(tree)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

    order = {"FAIL": 0, "WARN": 1, "PASS": 2, "INFO": 3}
    fails = [r for r in RESULTS if r[0] == "FAIL"]
    warns = [r for r in RESULTS if r[0] == "WARN"]
    for lvl in ("FAIL", "WARN", "PASS", "INFO"):
        for r in RESULTS:
            if r[0] == lvl:
                print(f"{r[0]:4}  [{r[1]}] {r[2]}")
    print(f"RESULT: {'FAIL' if fails else 'PASS'} ({len(fails)} failure(s), {len(warns)} warning(s))")
    if args.json:
        json.dump([dict(level=a, check=b, message=c) for a, b, c in RESULTS], open(args.json, "w"), indent=1)
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
