#!/usr/bin/env python3
"""Extract a standard KiCad 11 symbol into schematic (lib_symbols ...) form.

Usage:
  symbol_helpers.py search TEXT
  symbol_helpers.py extract Lib:Name [--show-pins]

Symbols live in *.kicad_symdir/Name.kicad_sym under the KiCad 11 symbol root.
The root defaults to the container path, then the host path.
If the symbol has (extends "Parent"), the parent drawing is copied and the
child properties replace the parent properties. The emitted symbol is named
Lib:Name. With --show-pins, hidden pin numbers and pin names are made visible.
"""
import argparse, os, re, sys

ROOTS = [
    "/opt/data/tools/kicad-11.0.0-rc1/squashfs-root/share/kicad/symbols",
    os.path.expanduser("~/.hermes/tools/kicad-11.0.0-rc1/squashfs-root/share/kicad/symbols"),
]


def symbol_root():
    for r in ROOTS:
        if os.path.isdir(r):
            return r
    raise SystemExit("KiCad 11 symbol library not found")


def symbol_file(lib, name):
    path = os.path.join(symbol_root(), lib + ".kicad_symdir", name + ".kicad_sym")
    if not os.path.isfile(path):
        raise SystemExit("no symbol %s:%s at %s" % (lib, name, path))
    return path


def top_symbol(text):
    key = "(symbol \""
    i = text.find(key)
    if i < 0:
        raise SystemExit("no symbol in file")
    depth = 0
    for j in range(i, len(text)):
        if text[j] == "(":
            depth += 1
        elif text[j] == ")":
            depth -= 1
            if depth == 0:
                return text[i:j + 1]
    raise SystemExit("unbalanced symbol")


def extends_name(block):
    m = re.search(r'\(extends "([^"]+)"\)', block)
    return m.group(1) if m else None


def properties(block):
    props = {}
    for m in re.finditer(r'\(property "([^"]+)"', block):
        start = m.start()
        depth = 0
        for j in range(start, len(block)):
            if block[j] == "(":
                depth += 1
            elif block[j] == ")":
                depth -= 1
                if depth == 0:
                    props[m.group(1)] = block[start:j + 1]
                    break
    return props


def replace_property(block, name, newprop):
    m = re.search(r'\(property "' + re.escape(name) + r'"', block)
    if not m:
        # insert before first nested symbol or at end
        ins = block.find("(symbol ", 1)
        if ins < 0:
            ins = block.rfind(")")
        return block[:ins] + newprop + "\n\t\t" + block[ins:]
    start = m.start()
    depth = 0
    for j in range(start, len(block)):
        if block[j] == "(":
            depth += 1
        elif block[j] == ")":
            depth -= 1
            if depth == 0:
                return block[:start] + newprop + block[j + 1:]
    return block


def flatten(lib, name):
    block = top_symbol(open(symbol_file(lib, name), encoding="utf-8").read())
    parent = extends_name(block)
    if parent:
        child_props = properties(block)
        base = top_symbol(open(symbol_file(lib, parent), encoding="utf-8").read())
        # parent may itself extend
        guard = 0
        while extends_name(base) and guard < 8:
            grand = extends_name(base)
            gp = properties(base)
            base = top_symbol(open(symbol_file(lib, grand), encoding="utf-8").read())
            for k, v in gp.items():
                base = replace_property(base, k, v)
            parent = grand
            guard += 1
        base = base.replace('(symbol "%s"' % parent, '(symbol "%s:%s"' % (lib, name), 1)
        base = base.replace('(symbol "%s_' % parent, '(symbol "%s_' % name)
        base = re.sub(r'\n\s*\(extends "[^"]+"\)', '', base)
        for k, v in child_props.items():
            base = replace_property(base, k, v)
        block = base
    else:
        block = block.replace('(symbol "%s"' % name, '(symbol "%s:%s"' % (lib, name), 1)
    return block


def show_pins(block):
    block = re.sub(r'\(pin_numbers\s*\(hide yes\)\s*\)', '(pin_numbers)', block)
    block = re.sub(r'(\(pin_names\b(?:[^()]|\([^()]*\))*?)\s*\(hide yes\)', r'\1', block)
    return block


def search(text):
    root = symbol_root()
    hits = []
    needle = text.lower()
    for libdir in sorted(os.listdir(root)):
        if not libdir.endswith(".kicad_symdir"):
            continue
        lib = libdir[:-len(".kicad_symdir")]
        for fn in sorted(os.listdir(os.path.join(root, libdir))):
            if fn.endswith(".kicad_sym") and needle in fn.lower():
                hits.append("%s:%s" % (lib, fn[:-len(".kicad_sym")]))
    return hits


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["search", "extract"])
    ap.add_argument("target")
    ap.add_argument("--show-pins", action="store_true")
    a = ap.parse_args()
    if a.cmd == "search":
        for h in search(a.target):
            print(h)
        return
    if ":" not in a.target:
        raise SystemExit("extract needs Lib:Name")
    lib, name = a.target.split(":", 1)
    block = flatten(lib, name)
    if a.show_pins:
        block = show_pins(block)
    print(block)


if __name__ == "__main__":
    main()
