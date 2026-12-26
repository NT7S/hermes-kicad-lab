#!/usr/bin/env python3
"""Automatic layout measurements for Jason's 24 Dec schematic comments.

Reliable where the geometry is unambiguous:
- bypass cap whose ground pin is above its supply pin (sheet y grows down)
- sideways offset between a ground pin of a part and the GND symbol on that pin's net,
  when the symbol is the nearest GND symbol and the connection is on the same sheet
- centre-to-centre spacing of neighbouring horizontal series parts on one signal row
- sheet count
"""
import glob, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sch_layout_metrics as m

def is_cap(s):
    lib = s['lib'].split(':')[-1]
    return s['ref'].startswith('C') and not s['power'] and lib.startswith('C')

def is_series_candidate(s):
    if s['power']:
        return False
    lib = s['lib'].split(':')[-1]
    if not (s['ref'][:1] in 'RL' and len(s['pins']) == 2):
        return False
    if not (lib.startswith('R') or lib.startswith('L')):
        return False
    a, b = s['pins']
    return abs(a['y'] - b['y']) < 0.4 and abs(a['x'] - b['x']) > 1.0

def gnd_symbols(sh):
    out = []
    for s in sh['syms']:
        if s['power'] and s['lib'].split(':')[-1].upper() in ('GND', 'GNDA', 'GNDD', 'AGND', 'DGND'):
            for p in s['pins']:
                out.append(dict(ref=s['ref'], x=p['x'], y=p['y'], ox=s['x'], oy=s['y']))
    return out

def measure(project):
    paths = sorted(glob.glob(os.path.join(project, '*.kicad_sch')))
    sheets = [m.load_sheet(p) for p in paths]
    caps = []
    grounds = []
    series = []
    for sh in sheets:
        uf = m.connectivity(sh)
        names = m.net_names(sh, uf)
        gnds = gnd_symbols(sh)
        for s in sh['syms']:
            if not is_cap(s) or len(s['pins']) != 2:
                continue
            nets = []
            for p in s['pins']:
                root, ns = m.pin_net(sh, uf, names, p)
                nets.append((p, ns))
            gpin = [p for p, ns in nets if any(m.GND.match(n) for n in ns)]
            # A bypass cap is a capacitor with exactly one pin on GND. The other pin is the supply end,
            # even when the only name on that net is PWR_FLAG.
            other = [p for p, ns in nets if not any(m.GND.match(n) for n in ns)]
            ppin = other if len(gpin) == 1 and len(other) == 1 else []
            if len(gpin) == 1 and len(ppin) == 1:
                g, p = gpin[0], ppin[0]
                caps.append(dict(sheet=os.path.basename(sh['path']), cap=s['ref'],
                                 ground_pin_y=round(g['y'], 2), supply_pin_y=round(p['y'], 2),
                                 ground_above_supply=g['y'] < p['y'] - 0.2,
                                 horizontal=abs(g['y'] - p['y']) < 0.4))
        # ground drops: non-power pins on a GND net
        for s in sh['syms']:
            if s['power'] or s['ref'].startswith('#'):
                continue
            for p in s['pins']:
                root, ns = m.pin_net(sh, uf, names, p)
                if not any(m.GND.match(n) for n in ns):
                    continue
                same = []
                for g in gnds:
                    if uf.find(m.key(g['x'], g['y'])) == root:
                        same.append(g)
                if not same:
                    continue
                nearest = min(same, key=lambda g: (g['x'] - p['x']) ** 2 + (g['y'] - p['y']) ** 2)
                dx = abs(nearest['x'] - p['x'])
                grounds.append(dict(sheet=os.path.basename(sh['path']), part=s['ref'], pin=p['num'],
                                    gnd=nearest['ref'], dx=round(dx, 2),
                                    dy=round(nearest['y'] - p['y'], 2),
                                    sideways=dx > 0.6,
                                    gnd_above_pin=nearest['y'] < p['y'] - 0.2))
        row = [s for s in sh['syms'] if is_series_candidate(s)]
        # group by row y
        row.sort(key=lambda s: (round(s['y'], 1), s['x']))
        groups = []
        for s in row:
            if groups and abs(groups[-1][0]['y'] - s['y']) < 1.0:
                groups[-1].append(s)
            else:
                groups.append([s])
        for g in groups:
            g.sort(key=lambda s: s['x'])
            if len(g) < 2:
                continue
            gaps = []
            for a, b in zip(g, g[1:]):
                gaps.append(dict(a=a['ref'], b=b['ref'], dx=round(b['x'] - a['x'], 2)))
            series.append(dict(sheet=os.path.basename(sh['path']), parts=[s['ref'] for s in g],
                               gaps=gaps,
                               median_dx=sorted(x['dx'] for x in gaps)[len(gaps)//2],
                               max_dx=max(x['dx'] for x in gaps)))
    up = [c for c in caps if c['ground_above_supply']]
    side = [g for g in grounds if g['sideways']]
    return dict(
        project=os.path.basename(project.rstrip('/')),
        sheet_count=len(paths),
        sheets=[os.path.basename(p) for p in paths],
        bypass_caps=caps,
        bypass_ground_above_supply=len(up),
        bypass_count=len(caps),
        ground_drops=grounds,
        sideways_ground_drops=len(side),
        ground_drop_count=len(grounds),
        series_rows=series,
    )

if __name__ == '__main__':
    print(json.dumps(measure(sys.argv[1]), indent=2))
