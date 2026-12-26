#!/usr/bin/env python3
"""Silkscreen helper for the recurring Exp 5 PCB deductions.

Usage:
  silk_helpers.py check PROJECT [--kicad-cli PATH]
  silk_helpers.py fix PROJECT --out NEW.kicad_pcb [--license "CC-BY-SA 4.0"] [--author NT7S] [--rev "Rev A"] [--kicad-cli PATH]

check prints the scorer v3 silkscreen findings.
fix writes a NEW board file (never overwrites the input) with:
  - vertical footprint reference text turned horizontal (angle 0)
  - author text (NT7S) added on F.SilkS inside the board if the board has none
  - license text added on F.SilkS if missing
  - Rev text added on F.Cu if no copper layer has Rev text
  - title-block company text cleared when it repeats the author, because the
    scorer plots that drawing-sheet text left of the board and calls it clipped
New text goes on a 0.5 mm grid at the first free spot inside the outline, clear of
footprints, pads, existing text and vias. Run DRC afterwards.
"""
import argparse, glob, json, math, os, re, shutil, subprocess, sys, tempfile, uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "checks"))  # repo layout: helpers/ beside checks/
sys.path.insert(0, HERE)
import kicad_finish_check as fc
import consistency_silk_checks as cs

DEFAULT_CLI = "/opt/data/tools/kicad-11.0.0-rc1/squashfs-root/usr/bin/kicad-cli"


def board_path(project):
    if project.endswith(".kicad_pcb"):
        return project
    pcbs = sorted(glob.glob(os.path.join(project, "*.kicad_pcb")))
    if not pcbs:
        raise SystemExit("no .kicad_pcb in %s" % project)
    return pcbs[0]


def top_blocks(text, head):
    """Yield (start, end) of top-level blocks starting with head, e.g. '(footprint '."""
    depth = 0
    i = 0
    n = len(text)
    in_str = False
    starts = []
    while i < n:
        c = text[i]
        if in_str:
            if c == "\\":
                i += 2
                continue
            if c == '"':
                in_str = False
        elif c == '"':
            in_str = True
        elif c == "(":
            if depth == 1 and text.startswith(head, i):
                starts.append(i)
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 1 and starts and not isinstance(starts[-1], tuple):
                starts[-1] = (starts[-1], i + 1)
        i += 1
    return [s for s in starts if isinstance(s, tuple)]


def fix_vertical_refs(text):
    changed = []
    out = text
    for a, b in reversed(top_blocks(text, "(footprint")):
        block = text[a:b]
        m = re.search(r'\(property "Reference" "([^"]+)"', block)
        if not m:
            continue
        ref = m.group(1)
        # property block
        ps = m.start()
        depth = 0
        for j in range(ps, len(block)):
            if block[j] == "(":
                depth += 1
            elif block[j] == ")":
                depth -= 1
                if depth == 0:
                    pe = j + 1
                    break
        prop = block[ps:pe]
        am = re.search(r"\(at\s+([-\d.]+)\s+([-\d.]+)(?:\s+([-\d.]+))?\)", prop)
        if not am:
            continue
        ang = float(am.group(3) or 0) % 180
        if abs(ang - 90) < 1:
            newprop = prop[:am.start()] + "(at %s %s 0)" % (am.group(1), am.group(2)) + prop[am.end():]
            block = block[:ps] + newprop + block[pe:]
            out = out[:a] + block + out[b:]
            changed.append(ref)
    return out, sorted(changed)


ZONE_POLYS = []
COPPER_BOXES = []


def zone_polys(tree):
    out = []
    for z in fc.kids(tree, "zone"):
        for poly in fc.kids(z, "filled_polygon"):
            ptsn = fc.kid(poly, "pts")
            if not ptsn:
                continue
            pts = [tuple(fc.nums(q)[:2]) for q in fc.kids(ptsn, "xy")]
            if len(pts) >= 3:
                out.append((str(fc.val(poly, "layer", "")), pts))
    return out


def inside(pt, poly):
    x, y = pt
    c = False
    j = len(poly) - 1
    for i in range(len(poly)):
        xi, yi = poly[i]; xj, yj = poly[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi:
            c = not c
        j = i
    return c


def near_copper(box, layer, margin=0.5):
    x0, y0, x1, y1 = box
    samples = [(x0 - margin, y0 - margin), (x1 + margin, y0 - margin), (x0 - margin, y1 + margin), (x1 + margin, y1 + margin),
               ((x0 + x1) / 2, (y0 + y1) / 2), ((x0 + x1) / 2, y0 - margin), ((x0 + x1) / 2, y1 + margin),
               (x0 - margin, (y0 + y1) / 2), (x1 + margin, (y0 + y1) / 2)]
    for lay, poly in ZONE_POLYS:
        if lay != layer:
            continue
        if any(inside(p, poly) for p in samples):
            return True
    return False


def obstacles(tree):
    boxes = []
    ZONE_POLYS[:] = zone_polys(tree)
    for fp in fc.kids(tree, "footprint"):
        atn = fc.kid(fp, "at")
        if atn is not None:
            at = fc.nums(atn)
            fx, fy = at[0], at[1]
            ang = at[2] if len(at) > 2 else 0
        else:
            # KiCad 11 boards store the footprint position as (transform (translate x y) (rotate a) ...).
            tr = fc.kid(fp, "transform")
            tl = fc.kid(tr, "translate") if tr is not None else None
            if tl is None:
                continue
            fx, fy = fc.nums(tl)[:2]
            ro = fc.kid(tr, "rotate")
            ang = fc.nums(ro)[0] if ro is not None and fc.nums(ro) else 0
        xs, ys = [], []
        for kind in ("fp_line", "fp_rect", "fp_circle", "fp_arc", "fp_poly"):
            for g in fc.kids(fp, kind):
                for k in ("start", "end", "mid", "center"):
                    if fc.kid(g, k):
                        p = fc.nums(fc.kid(g, k))
                        rx, ry = _rotp(p[0], p[1], ang)
                        xs.append(fx + rx); ys.append(fy + ry)
        for pd in fc.kids(fp, "pad"):
            if fc.kid(pd, "at") is None or fc.kid(pd, "size") is None:
                continue
            p = fc.nums(fc.kid(pd, "at"))
            sz = fc.nums(fc.kid(pd, "size"))
            rx, ry = _rotp(p[0], p[1], ang)
            xs += [fx + rx - sz[0] / 2 - 0.6, fx + rx + sz[0] / 2 + 0.6]
            ys += [fy + ry - sz[1] / 2 - 0.6, fy + ry + sz[1] / 2 + 0.6]
        if xs:
            boxes.append((min(xs) - 0.3, min(ys) - 0.3, max(xs) + 0.3, max(ys) + 0.3))
    COPPER_BOXES.clear()
    for sg in fc.kids(tree, "segment"):
        a = fc.nums(fc.kid(sg, "start")); b = fc.nums(fc.kid(sg, "end"))
        COPPER_BOXES.append((min(a[0], b[0]) - 0.5, min(a[1], b[1]) - 0.5, max(a[0], b[0]) + 0.5, max(a[1], b[1]) + 0.5))
    for z in fc.kids(tree, "zone"):
        for poly in fc.kids(z, "polygon") + fc.kids(z, "filled_polygon"):
            pts = fc.kids(fc.kid(poly, "pts"), "xy") if fc.kid(poly, "pts") else []
            for q in pts:
                v = fc.nums(q)
                COPPER_BOXES.append((v[0] - 0.4, v[1] - 0.4, v[0] + 0.4, v[1] + 0.4))
    for v in fc.kids(tree, "via"):
        at = fc.nums(fc.kid(v, "at"))
        boxes.append((at[0] - 0.6, at[1] - 0.6, at[0] + 0.6, at[1] + 0.6))
    return boxes


def _rotp(x, y, deg):
    a = math.radians(deg)
    return x * math.cos(a) + y * math.sin(a), -x * math.sin(a) + y * math.cos(a)


def text_boxes_svg(pcb, cli):
    silk = os.path.join(tempfile.mkdtemp(prefix="silkfix-"), "silk.svg")
    subprocess.run([cli, "pcb", "export", "svg", "--layers", "F.SilkS,B.SilkS,F.Cu,Edge.Cuts", "--mode-single", "--page-size-mode", "2", "-o", silk, pcb],
                   capture_output=True, text=True)
    if not os.path.exists(silk):
        return []
    return [tuple(t["bb"]) for t in fc.svg_texts(silk)]


def overlaps(a, b, gap=0.2):
    return not (a[2] + gap < b[0] or b[2] + gap < a[0] or a[3] + gap < b[1] or b[3] + gap < a[1])


def find_spot(bb, occupied, w, h, layer="F.SilkS"):
    x0, y0, x1, y1 = bb
    y = y1 - 1.0 - h / 2
    while y - h / 2 > y0 + 0.5:
        x = x0 + 1.0 + w / 2
        while x + w / 2 < x1 - 0.5:
            box = (x - w / 2, y - h / 2, x + w / 2, y + h / 2)
            if not any(overlaps(box, o) for o in occupied) and not (layer.endswith(".Cu") and (any(overlaps(box, o) for o in COPPER_BOXES))):
                return round(x * 2) / 2, round(y * 2) / 2, box
            x += 0.5
        y -= 0.5
    return None


def gr_text(text, x, y, layer):
    return ('\t(gr_text "%s"\n\t\t(at %s %s 0)\n\t\t(layer "%s")\n\t\t(uuid "%s")\n\t\t(effects\n\t\t\t(font\n\t\t\t\t(size 1 1)\n\t\t\t\t(thickness 0.15)\n\t\t\t)\n\t\t)\n\t)\n'
            % (text, x, y, layer, uuid.uuid4()))


def insert_before_end(text, addition):
    i = text.rstrip().rfind(")")
    return text[:i] + addition + text[i:]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["check", "fix"])
    ap.add_argument("project")
    ap.add_argument("--out")
    ap.add_argument("--license", default="CC-BY-SA 4.0")
    ap.add_argument("--author", default="NT7S")
    ap.add_argument("--rev", default="Rev A")
    ap.add_argument("--kicad-cli", default=DEFAULT_CLI)
    a = ap.parse_args()
    pcb = os.path.abspath(board_path(a.project))
    proj = os.path.dirname(pcb)
    edges = __import__("expanded_check").board_edges
    if a.cmd == "check":
        print(json.dumps(cs.silkscreen_checks(proj, a.kicad_cli, edges), indent=1))
        return
    if not a.out:
        raise SystemExit("--out is required for fix")
    out = os.path.abspath(a.out)
    if out == pcb:
        raise SystemExit("--out must be a new file, not the input board")
    text = open(pcb, encoding="utf-8").read()
    text, rotated = fix_vertical_refs(text)
    # The drawing-sheet company string is plotted left of the board and the scorer
    # reports it as silkscreen text clipped by the board edge. Clear it only when the
    # same author string is (or will be) present as board silkscreen text.
    cleared_company = False
    cm = re.search(r'\(company "([^"]*)"\)', text)
    if cm and cm.group(1).strip().upper() == a.author.upper():
        text = text[:cm.start()] + '(company "")' + text[cm.end():]
        cleared_company = True
    open(out, "w", encoding="utf-8").write(text)
    tree = fc.parse_sexp(text)
    bb = edges(tree)
    issues = cs.silkscreen_checks(os.path.dirname(out) if os.path.dirname(out) == proj else proj, a.kicad_cli, edges)
    # Decide what is missing from the board text itself.
    silk_txt = " ".join(str(g[1]) for g in fc.kids(tree, "gr_text") if str(fc.val(g, "layer", "")) in ("F.SilkS", "B.SilkS")).upper().replace(" ", "")
    cu_rev = any(str(fc.val(g, "layer", "")).endswith(".Cu") and "rev" in str(g[1]).lower() for g in fc.kids(tree, "gr_text"))
    todo = []
    if a.author.upper() not in silk_txt:
        todo.append((a.author, "F.SilkS"))
    if "CC-BY" not in silk_txt:
        todo.append((a.license, "F.SilkS"))
    if not cu_rev:
        todo.append((a.rev, "F.Cu"))
    occupied = obstacles(tree) + text_boxes_svg(out, a.kicad_cli)
    added = []
    add = ""
    for t, layer in todo:
        w = 0.9 * len(t) + 0.4
        h = 1.4
        spot = find_spot(bb, occupied, w, h, layer)
        if not spot:
            added.append("no free spot for %s on %s" % (t, layer))
            continue
        x, y, box = spot
        occupied.append(box)
        add += gr_text(t, x, y, layer)
        added.append("%s on %s at (%s, %s)" % (t, layer, x, y))
    if add:
        text = insert_before_end(text, add)
        open(out, "w", encoding="utf-8").write(text)
    print(json.dumps(dict(input=pcb, output=out, rotated_refs=rotated, cleared_title_block_company=cleared_company, added=added), indent=1))


if __name__ == "__main__":
    main()
