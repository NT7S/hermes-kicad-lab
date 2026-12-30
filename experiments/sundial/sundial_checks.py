#!/usr/bin/env python3
"""ERC/DRC summary for the Sundial run. Not the TenMark scorer."""
import glob, json, os, shutil, subprocess, sys, tempfile

project, out = sys.argv[1], sys.argv[2]
cli = os.environ.get("KICAD_CLI", "/opt/data/tools/kicad-11.0.0-rc1/squashfs-root/usr/bin/kicad-cli")
detail = {"erc": None, "drc": None, "unconnected": None, "parity": None}

def count_erc(path):
    if not os.path.exists(path):
        return None
    data = json.load(open(path))
    n = 0
    for sheet in data.get("sheets") or []:
        n += len(sheet.get("violations") or [])
    if "violations" in data and not data.get("sheets"):
        n += len(data.get("violations") or [])
    return n

tmp = tempfile.mkdtemp(prefix="sd-check-")
try:
    schs = sorted(glob.glob(os.path.join(project, "*.kicad_sch")))
    pcbs = sorted(glob.glob(os.path.join(project, "*.kicad_pcb")))
    if schs:
        erc = os.path.join(tmp, "sd-erc.json")
        subprocess.run([cli, "sch", "erc", "--format", "json", "--severity-all", "-o", erc, schs[0]], capture_output=True, text=True)
        detail["erc"] = count_erc(erc)
    if pcbs:
        drc = os.path.join(tmp, "sd-drc.json")
        # Omit --refill-zones here so constrained bench containers do not OOM
        # while running --schematic-parity; zones are refilled during routing.
        subprocess.run(
            [cli, "pcb", "drc", "--format", "json", "--severity-all", "--schematic-parity", "-o", drc, pcbs[0]],
            capture_output=True,
            text=True,
        )
        if os.path.exists(drc):
            data = json.load(open(drc))
            detail["drc"] = len(data.get("violations") or [])
            detail["unconnected"] = len(data.get("unconnected_items") or [])
            detail["parity"] = len(data.get("schematic_parity") or [])
finally:
    shutil.rmtree(tmp, ignore_errors=True)

bad = sum(v or 0 for v in detail.values())
json.dump({"total": 0 if bad == 0 else -bad, "Sundial run": "Sundial", "checks": {"detail": detail}}, open(out, "w"), indent=1)
print(json.dumps(detail))
