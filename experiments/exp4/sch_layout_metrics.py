#!/usr/bin/env python3
"""Schematic layout measurements for experiment 4. Read-only.

Usage: sch_layout_metrics.py PROJECT_DIR [--json OUT]
Reads every .kicad_sch in the project (root and child sheets).
"""
import json, math, os, re, sys, glob

def parse(text):
    tok = re.findall(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()]+', text)
    stack = [[]]
    for t in tok:
        if t == '(':
            stack.append([])
        elif t == ')':
            node = stack.pop()
            stack[-1].append(node)
        else:
            if t.startswith('"'):
                t = t[1:-1]
            stack[-1].append(t)
    return stack[0][0]

def kids(node, name):
    return [c for c in node if isinstance(c, list) and c and c[0] == name]

def kid(node, name):
    k = kids(node, name)
    return k[0] if k else None

def at_of(node):
    a = kid(node, 'at')
    if not a:
        return 0.0, 0.0, 0.0
    x, y = float(a[1]), float(a[2])
    r = float(a[3]) if len(a) > 3 else 0.0
    return x, y, r

def rot(px, py, deg):
    # KiCad symbol rotation is counter-clockwise, sheet y grows downward.
    a = math.radians(deg)
    c, s = round(math.cos(a)), round(math.sin(a))
    return px * c + py * s, -px * s + py * c

class UF:
    def __init__(self):
        self.p = {}
    def find(self, a):
        self.p.setdefault(a, a)
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a
    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[ra] = rb

def key(x, y):
    return (round(x, 2), round(y, 2))

def on_segment(p, a, b, tol=0.02):
    (px, py), (ax, ay), (bx, by) = p, a, b
    if abs(ax - bx) < tol:  # vertical
        return abs(px - ax) < tol and min(ay, by) - tol <= py <= max(ay, by) + tol
    if abs(ay - by) < tol:
        return abs(py - ay) < tol and min(ax, bx) - tol <= px <= max(ax, bx) + tol
    # diagonal
    L = math.hypot(bx - ax, by - ay)
    if L == 0:
        return math.hypot(px - ax, py - ay) < tol
    t = ((px - ax) * (bx - ax) + (py - ay) * (by - ay)) / (L * L)
    if t < 0 or t > 1:
        return False
    return math.hypot(px - (ax + t * (bx - ax)), py - (ay + t * (by - ay))) < tol

def lib_pins(libsym):
    pins = []
    def walk(n):
        for c in n:
            if isinstance(c, list) and c:
                if c[0] == 'pin':
                    x, y, r = at_of(c)
                    num = kid(c, 'number')
                    name = kid(c, 'name')
                    pins.append(dict(x=x, y=y, angle=r, num=num[1] if num else '', name=name[1] if name else ''))
                elif c[0] == 'symbol':
                    walk(c)
    walk(libsym)
    return pins

def load_sheet(path):
    root = parse(open(path, encoding='utf-8').read())
    libs = {}
    ls = kid(root, 'lib_symbols')
    if ls:
        for s in kids(ls, 'symbol'):
            libs[s[1]] = s
    syms = []
    for s in kids(root, 'symbol'):
        lid = kid(s, 'lib_id')
        if not lid:
            continue
        x, y, r = at_of(s)
        mirror = kid(s, 'mirror')
        props = {}
        for p in kids(s, 'property'):
            props[p[1]] = p[2]
        ref = props.get('Reference', '')
        lib = libs.get(lid[1])
        power = bool(lib and kid(lib, 'power')) or ref.startswith('#')
        pins = []
        if lib:
            for p in lib_pins(lib):
                px, py = p['x'], p['y']
                if mirror:
                    if mirror[1] == 'x':
                        py = -py
                    elif mirror[1] == 'y':
                        px = -px
                py = -py  # library y points up; sheet y points down
                rx, ry = rot(px, py, r)
                pins.append(dict(num=p['num'], name=p['name'], x=x + rx, y=y + ry))
        syms.append(dict(ref=ref, lib=lid[1], value=props.get('Value', ''), x=x, y=y, rot=r % 360,
                         power=power, pins=pins, sheet=os.path.basename(path)))
    wires = []
    for w in kids(root, 'wire'):
        pts = kid(w, 'pts')
        xy = [(float(p[1]), float(p[2])) for p in kids(pts, 'xy')]
        if len(xy) >= 2:
            wires.append((xy[0], xy[-1]))
    labels = []
    for kind in ('label', 'global_label', 'hierarchical_label'):
        for l in kids(root, kind):
            x, y, r = at_of(l)
            labels.append(dict(kind=kind, text=l[1], x=x, y=y))
    rects = []
    for rc in kids(root, 'rectangle'):
        s, e = kid(rc, 'start'), kid(rc, 'end')
        if s and e:
            x0, x1 = sorted([float(s[1]), float(e[1])])
            y0, y1 = sorted([float(s[2]), float(e[2])])
            rects.append((x0, y0, x1, y1))
    junctions = []
    for j in kids(root, 'junction'):
        x, y, _ = at_of(j)
        junctions.append((x, y))
    return dict(path=path, syms=syms, wires=wires, labels=labels, rects=rects, junctions=junctions)

def connectivity(sh):
    """Union pins, wire endpoints, labels that touch the same wire component."""
    uf = UF()
    segs = sh['wires']
    pts = set()
    for a, b in segs:
        pts.add(key(*a)); pts.add(key(*b))
    for s in sh['syms']:
        for p in s['pins']:
            pts.add(key(p['x'], p['y']))
    for l in sh['labels']:
        pts.add(key(l['x'], l['y']))
    for a, b in segs:
        uf.union(key(*a), key(*b))
        for p in pts:
            if on_segment(p, a, b):
                uf.union(p, key(*a))
    return uf

def net_names(sh, uf):
    """Map wire-component root -> set of names from labels and power symbols."""
    names = {}
    for l in sh['labels']:
        names.setdefault(uf.find(key(l['x'], l['y'])), set()).add(l['text'])
    for s in sh['syms']:
        if s['power']:
            for p in s['pins']:
                nm = s['value'] if s['value'] else s['ref']
                names.setdefault(uf.find(key(p['x'], p['y'])), set()).add(nm)
    return names

GND = re.compile(r'^(GND|AGND|DGND|GNDA|GNDD|VSS|EARTH)$', re.I)
PWR = re.compile(r'^(\+|VCC|VDD|VBUS|VBAT|VIN|[0-9.]+V)', re.I)

def pin_net(sh, uf, names, p):
    root = uf.find(key(p['x'], p['y']))
    return root, names.get(root, set())

def analyze(project):
    sheets = [load_sheet(p) for p in sorted(glob.glob(os.path.join(project, '*.kicad_sch')))]
    out = dict(project=project, sheets=[])
    all_dec = []
    label_total = 0
    wired_pairs = 0
    label_pairs = 0
    orient_series_ok = orient_series_n = orient_shunt_ok = orient_shunt_n = 0
    crossings = 0
    detours = []
    spread = []
    ltr = []
    for sh in sheets:
        uf = connectivity(sh)
        names = net_names(sh, uf)
        comps = [s for s in sh['syms'] if not s['power']]
        # pin -> net root, with label names merged across components by name
        name_groups = {}
        for root, ns in names.items():
            for n in ns:
                name_groups.setdefault(n, set()).add(root)
        def net_id(p):
            root = uf.find(key(p['x'], p['y']))
            ns = names.get(root, set())
            return ('name', sorted(ns)[0]) if ns else ('wire', root)
        pin_nets = {}
        for s in sh['syms']:
            for p in s['pins']:
                pin_nets[(s['ref'], p['num'])] = net_id(p)
        # blocks
        blocks = []
        for rc in sh['rects']:
            inside = [s for s in comps if rc[0] <= s['x'] <= rc[2] and rc[1] <= s['y'] <= rc[3]]
            if len(inside) >= 2:
                blocks.append((rc, inside))
        # keep smallest block per symbol
        owner = {}
        for rc, inside in sorted(blocks, key=lambda b: (b[0][2]-b[0][0])*(b[0][3]-b[0][1])):
            for s in inside:
                owner.setdefault(id(s), rc)
        groups = {}
        for s in comps:
            rc = owner.get(id(s))
            groups.setdefault(rc, []).append(s)
        for rc, members in groups.items():
            if len(members) < 2:
                continue
            xs = [s['x'] for s in members]; ys = [s['y'] for s in members]
            w = max(xs) - min(xs); h = max(ys) - min(ys)
            # mean nearest-neighbour distance between symbol origins
            nn = []
            for s in members:
                d = min(math.hypot(s['x'] - t['x'], s['y'] - t['y']) for t in members if t is not s)
                nn.append(d)
            spread.append(dict(sheet=os.path.basename(sh['path']), block=[round(v, 1) for v in rc] if rc else None,
                               parts=len(members), bbox_w=round(w, 1), bbox_h=round(h, 1),
                               area_per_part=round((w * h) / len(members), 1),
                               mean_nn=round(sum(nn) / len(nn), 1)))
        # labels: local net labels (not power symbols)
        local_labels = [l for l in sh['labels'] if l['kind'] == 'label']
        label_total += len(local_labels)
        # wire vs label share: for each net, pins of non-power parts.
        nets = {}
        for s in comps:
            for p in s['pins']:
                nets.setdefault(net_id(p), []).append((s, p))
        sheet_wired = sheet_label = 0
        for nid, pins in nets.items():
            refs = set(s['ref'] for s, p in pins)
            if len(refs) < 2:
                continue
            # group pins by wire component
            bywire = {}
            for s, p in pins:
                bywire.setdefault(uf.find(key(p['x'], p['y'])), []).append(s['ref'])
            groups_refs = [set(v) for v in bywire.values()]
            # pairs of distinct refs
            for i in range(len(pins)):
                for j in range(i + 1, len(pins)):
                    if pins[i][0]['ref'] == pins[j][0]['ref']:
                        continue
                    same_wire = uf.find(key(pins[i][1]['x'], pins[i][1]['y'])) == uf.find(key(pins[j][1]['x'], pins[j][1]['y']))
                    if same_wire:
                        sheet_wired += 1
                    else:
                        sheet_label += 1
        wired_pairs += sheet_wired
        label_pairs += sheet_label
        # decoupling caps
        for s in comps:
            if not s['ref'].startswith('C') or len(s['pins']) != 2:
                continue
            n0 = pin_nets.get((s['ref'], s['pins'][0]['num']))
            n1 = pin_nets.get((s['ref'], s['pins'][1]['num']))
            def is_gnd(n):
                return n and n[0] == 'name' and GND.match(n[1])
            def is_pwr(n):
                return n and n[0] == 'name' and PWR.match(n[1]) and not GND.match(n[1])
            if is_gnd(n0) and is_pwr(n1):
                gp, pp, pnet = s['pins'][0], s['pins'][1], n1
            elif is_gnd(n1) and is_pwr(n0):
                gp, pp, pnet = s['pins'][1], s['pins'][0], n0
            else:
                continue
            best = None
            for t in comps:
                if not re.match(r'^(U|Q)', t['ref']):
                    continue
                for p in t['pins']:
                    if pin_nets.get((t['ref'], p['num'])) == pnet:
                        d = math.hypot(pp['x'] - p['x'], pp['y'] - p['y'])
                        if best is None or d < best[0]:
                            best = (d, t['ref'], p['num'], p)
            if best is None:
                continue
            # wired to that IC pin?
            wired = uf.find(key(pp['x'], pp['y'])) == uf.find(key(best[3]['x'], best[3]['y']))
            vertical = abs(s['pins'][0]['x'] - s['pins'][1]['x']) < 0.1
            all_dec.append(dict(sheet=os.path.basename(sh['path']), cap=s['ref'], ic=best[1], ic_pin=best[2],
                                dist_mm=round(best[0], 1), wired_to_ic=wired, vertical=vertical, net=pnet[1]))
        # orientation of two-pin passives R L C on signal nets
        for s in comps:
            if not re.match(r'^[RLC]', s['ref']) or len(s['pins']) != 2:
                continue
            a, b = s['pins']
            na, nb = pin_nets.get((s['ref'], a['num'])), pin_nets.get((s['ref'], b['num']))
            horiz = abs(a['y'] - b['y']) < 0.1
            vert = abs(a['x'] - b['x']) < 0.1
            if is_gnd_net(na) or is_gnd_net(nb):
                orient_shunt_n += 1
                orient_shunt_ok += 1 if vert else 0
            elif not (is_pwr_net(na) or is_pwr_net(nb)):
                orient_series_n += 1
                orient_series_ok += 1 if horiz else 0
        # crossings: wire segments crossing
        segs = sh['wires']
        for i in range(len(segs)):
            for j in range(i + 1, len(segs)):
                if crosses(segs[i], segs[j]):
                    crossings += 1
        # detours: for wired pin pairs on same wire component, wire path length vs manhattan
        detours += sheet_detours(sh, uf, comps)
        # left to right: connectors
        ltr.append(flow(sh, comps))
        out['sheets'].append(dict(sheet=os.path.basename(sh['path']), parts=len(comps), local_labels=len(local_labels),
                                  wired_pin_pairs=sheet_wired, label_pin_pairs=sheet_label, blocks=len(blocks)))
    dec_d = [d['dist_mm'] for d in all_dec]
    nn = [s['mean_nn'] for s in spread]
    app = [s['area_per_part'] for s in spread]
    summary = dict(
        wire_share=round(wired_pairs / (wired_pairs + label_pairs), 3) if (wired_pairs + label_pairs) else None,
        wired_pin_pairs=wired_pairs, label_pin_pairs=label_pairs,
        local_labels=label_total,
        decoupling=all_dec,
        decoupling_mean_mm=round(sum(dec_d) / len(dec_d), 1) if dec_d else None,
        decoupling_max_mm=max(dec_d) if dec_d else None,
        decoupling_wired_share=round(sum(1 for d in all_dec if d['wired_to_ic']) / len(all_dec), 2) if all_dec else None,
        decoupling_vertical_share=round(sum(1 for d in all_dec if d['vertical']) / len(all_dec), 2) if all_dec else None,
        spread_blocks=spread,
        spread_mean_nn=round(sum(nn) / len(nn), 1) if nn else None,
        spread_area_per_part=round(sum(app) / len(app), 1) if app else None,
        series_horizontal=f"{orient_series_ok}/{orient_series_n}",
        shunt_vertical=f"{orient_shunt_ok}/{orient_shunt_n}",
        series_horizontal_share=round(orient_series_ok / orient_series_n, 2) if orient_series_n else None,
        shunt_vertical_share=round(orient_shunt_ok / orient_shunt_n, 2) if orient_shunt_n else None,
        wire_crossings=crossings,
        detours=detours,
        detour_count=sum(1 for d in detours if d['ratio'] > 1.5),
        flow=ltr,
    )
    out['summary'] = summary
    return out

def is_gnd_net(n):
    return bool(n) and n[0] == 'name' and bool(GND.match(n[1]))

def is_pwr_net(n):
    return bool(n) and n[0] == 'name' and bool(PWR.match(n[1]))

def crosses(s1, s2):
    (a, b), (c, d) = s1, s2
    def hv(p, q):
        if abs(p[1] - q[1]) < 0.02:
            return 'h'
        if abs(p[0] - q[0]) < 0.02:
            return 'v'
        return 'd'
    o1, o2 = hv(a, b), hv(c, d)
    if {o1, o2} != {'h', 'v'}:
        return False
    h, v = (s1, s2) if o1 == 'h' else (s2, s1)
    y = h[0][1]
    x = v[0][0]
    hx0, hx1 = sorted([h[0][0], h[1][0]])
    vy0, vy1 = sorted([v[0][1], v[1][1]])
    eps = 0.02
    return hx0 + eps < x < hx1 - eps and vy0 + eps < y < vy1 - eps

def sheet_detours(sh, uf, comps):
    # Build wire graph with endpoints and points lying on segments.
    segs = sh['wires']
    pts = set()
    for a, b in segs:
        pts.add(key(*a)); pts.add(key(*b))
    pins = []
    for s in comps:
        for p in s['pins']:
            pins.append((s['ref'], key(p['x'], p['y'])))
            pts.add(key(p['x'], p['y']))
    adj = {}
    def add(a, b):
        L = math.hypot(a[0] - b[0], a[1] - b[1])
        adj.setdefault(a, []).append((b, L))
        adj.setdefault(b, []).append((a, L))
    for a, b in segs:
        ka, kb = key(*a), key(*b)
        on = [p for p in pts if on_segment(p, a, b)]
        on.sort(key=lambda p: math.hypot(p[0] - ka[0], p[1] - ka[1]))
        for i in range(len(on) - 1):
            if on[i] != on[i + 1]:
                add(on[i], on[i + 1])
    import heapq
    res = []
    by_comp = {}
    for ref, p in pins:
        by_comp.setdefault(uf.find(p), []).append((ref, p))
    for root, members in by_comp.items():
        refs = set(r for r, p in members)
        if len(refs) < 2 or len(members) > 12:
            continue
        for i in range(len(members)):
            for j in range(i + 1, len(members)):
                if members[i][0] == members[j][0]:
                    continue
                a, b = members[i][1], members[j][1]
                man = abs(a[0] - b[0]) + abs(a[1] - b[1])
                if man < 1:
                    continue
                # dijkstra
                dist = {a: 0}
                pq = [(0, a)]
                while pq:
                    d, u = heapq.heappop(pq)
                    if u == b:
                        break
                    if d > dist.get(u, 1e18):
                        continue
                    for v, L in adj.get(u, []):
                        nd = d + L
                        if nd < dist.get(v, 1e18):
                            dist[v] = nd
                            heapq.heappush(pq, (nd, v))
                if b in dist:
                    ratio = dist[b] / man
                    if ratio > 1.2:
                        res.append(dict(a=members[i][0], b=members[j][0], path=round(dist[b], 1), manhattan=round(man, 1), ratio=round(ratio, 2)))
    return res

def flow(sh, comps):
    js = [s for s in comps if s['ref'].startswith('J')]
    if len(js) < 2:
        return dict(sheet=os.path.basename(sh['path']), connectors=len(js), left_to_right=None)
    js.sort(key=lambda s: s['x'])
    return dict(sheet=os.path.basename(sh['path']), left=js[0]['ref'], right=js[-1]['ref'],
                left_x=round(js[0]['x'], 1), right_x=round(js[-1]['x'], 1), left_to_right=js[0]['x'] < js[-1]['x'])

if __name__ == '__main__':
    proj = sys.argv[1]
    res = analyze(proj)
    txt = json.dumps(res, indent=1)
    if '--json' in sys.argv:
        open(sys.argv[sys.argv.index('--json') + 1], 'w').write(txt)
    s = res['summary']
    print(json.dumps({k: s[k] for k in s if k not in ('spread_blocks', 'detours', 'decoupling')}, indent=1))
    for d in s['decoupling']:
        print('  dec', d)
    for f in s['flow']:
        print('  flow', f)
    print('  detours', len(s['detours']), s['detours'][:6])
