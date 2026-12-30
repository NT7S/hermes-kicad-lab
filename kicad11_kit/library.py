"""Fast KiCad 11 standard symbol & footprint search and live kipy inspection."""

from __future__ import annotations

import os
from typing import Any

from kicad11_kit.env import find_kicad11_paths, open_kicad


def _rank_match(query_tokens: list[str], lib: str, name: str) -> tuple[int, int, str, str] | None:
    full = f"{lib}:{name}".lower()
    name_l = name.lower()
    if not all(tok in full for tok in query_tokens):
        return None
    joined = "".join(query_tokens)
    if name_l == joined:
        tier = 0
    elif name_l.startswith(query_tokens[0]):
        tier = 1
    elif all(tok in name_l for tok in query_tokens):
        tier = 2
    else:
        tier = 3
    return (tier, len(name), lib, name)


def search_symbols(query: str, lib: str | None = None, limit: int = 30) -> list[str]:
    """Search KiCad 11 standard symbol libraries for matching `Lib:Name` identifiers."""
    paths = find_kicad11_paths()
    tokens = [t.lower() for t in query.replace(":", " ").split() if t]
    if not tokens:
        return []
    hits: list[tuple[int, int, str, str]] = []
    lib_filter = lib.lower() if lib else None
    for entry in os.listdir(paths.symbols_dir):
        if not entry.endswith(".kicad_symdir"):
            continue
        lib_name = entry[: -len(".kicad_symdir")]
        if lib_filter and lib_name.lower() != lib_filter:
            continue
        dir_path = paths.symbols_dir / entry
        if not dir_path.is_dir():
            continue
        for fn in os.listdir(dir_path):
            if not fn.endswith(".kicad_sym"):
                continue
            sym_name = fn[: -len(".kicad_sym")]
            ranked = _rank_match(tokens, lib_name, sym_name)
            if ranked is not None:
                hits.append(ranked)
    hits.sort()
    return [f"{h[2]}:{h[3]}" for h in hits[:limit]]


def search_footprints(query: str, lib: str | None = None, limit: int = 30) -> list[str]:
    """Search KiCad 11 standard footprint libraries for matching `Lib:Footprint` identifiers."""
    paths = find_kicad11_paths()
    tokens = [t.lower() for t in query.replace(":", " ").split() if t]
    if not tokens:
        return []
    hits: list[tuple[int, int, str, str]] = []
    lib_filter = lib.lower() if lib else None
    for entry in os.listdir(paths.footprints_dir):
        if not entry.endswith(".pretty"):
            continue
        lib_name = entry[: -len(".pretty")]
        if lib_filter and lib_name.lower() != lib_filter:
            continue
        dir_path = paths.footprints_dir / entry
        if not dir_path.is_dir():
            continue
        for fn in os.listdir(dir_path):
            if not fn.endswith(".kicad_mod"):
                continue
            fp_name = fn[: -len(".kicad_mod")]
            ranked = _rank_match(tokens, lib_name, fp_name)
            if ranked is not None:
                hits.append(ranked)
    hits.sort()
    return [f"{h[2]}:{h[3]}" for h in hits[:limit]]


def _pin_side_from_orientation(orient_val: int) -> str:
    # KiCad SchematicPinOrientation: SPO_RIGHT=1 (extends right => pin sits on left),
    # SPO_LEFT=2 (sits on right), SPO_UP=3 (sits on bottom), SPO_DOWN=4 (sits on top).
    return {1: "left", 2: "right", 3: "bottom", 4: "top"}.get(int(orient_val), "unknown")


def inspect_symbol(lib_id: str, kc: Any = None) -> dict[str, Any]:
    """Query KiCad 11 via kipy for exact symbol pins, default footprint, and metadata."""
    from kipy.proto.common.types.base_types_pb2 import ElectricalPinType
    from kipy.util.units import to_mm

    def _run(client: Any) -> dict[str, Any]:
        sym = client.get_library_symbol(lib_id)
        pins = []
        for p in sym.pins:
            pins.append(
                {
                    "number": p.number,
                    "name": p.name,
                    "x_mm": round(to_mm(p.position.x), 4),
                    "y_mm": round(to_mm(p.position.y), 4),
                    "length_mm": round(to_mm(p.length), 4),
                    "side": _pin_side_from_orientation(p.orientation),
                    "electrical_type": ElectricalPinType.Name(p.electrical_type),
                    "visible": bool(p.visible),
                }
            )
        pins.sort(key=lambda d: (0, int(d["number"])) if d["number"].isdigit() else (1, d["number"]))
        return {
            "lib_id": lib_id,
            "unit_count": sym.unit_count,
            "default_value": sym.value_field.text.value,
            "default_footprint": sym.footprint_field.text.value,
            "footprint_filters": list(sym.footprint_filters),
            "datasheet": sym.datasheet_field.text.value,
            "description": sym.description_field.text.value,
            "show_pin_names": bool(sym.show_pin_names),
            "show_pin_numbers": bool(sym.show_pin_numbers),
            "pin_count": len(pins),
            "pins": pins,
        }

    if kc is not None:
        return _run(kc)
    with open_kicad(load_libs=True) as (client, _):
        return _run(client)


def inspect_footprint(lib_id: str, kc: Any = None) -> dict[str, Any]:
    """Query KiCad 11 via kipy for exact footprint pads and bounding box."""
    from kipy.util.units import to_mm

    def _run(client: Any) -> dict[str, Any]:
        fp = client.get_library_footprint(lib_id)
        pads = []
        xs: list[float] = []
        ys: list[float] = []
        for pd in fp.pads:
            px, py = round(to_mm(pd.position.x), 4), round(to_mm(pd.position.y), 4)
            xs.append(px)
            ys.append(py)
            pads.append(
                {
                    "number": pd.number,
                    "x_mm": px,
                    "y_mm": py,
                    "pad_type": str(pd.pad_type),
                }
            )
        span_x = round(max(xs) - min(xs), 3) if xs else 0.0
        span_y = round(max(ys) - min(ys), 3) if ys else 0.0
        return {
            "lib_id": lib_id,
            "pad_count": len(pads),
            "pad_span_mm": [span_x, span_y],
            "pads": pads,
        }

    if kc is not None:
        return _run(kc)
    with open_kicad(load_libs=True) as (client, _):
        return _run(client)
