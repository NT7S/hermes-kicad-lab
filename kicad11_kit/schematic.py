"""High-level native KiCad 11 schematic builder over kipy.

Eliminates manual S-expression editing and manual pin-coordinate math:
- Places standard KiCad 11 library symbols directly via `place_symbol_from_library`
- Resolves pins by pin number OR pin name in exact sheet coordinates
- Enforces Jason's US Letter landscape, horizontal text, straight ground drops,
  vertical ground-down bypass caps, compact 17.78 mm series RF spacing, and
  tight auto-sized sub-circuit blocks
- Validates live netlist connectivity directly inside KiCad 11 before saving
"""

from __future__ import annotations

import json
import math
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Sequence

from kicad11_kit.env import KiCad11Paths

GRID = 1.27
SERIES_PITCH = 17.78


def snap(val_mm: float) -> float:
    return round(round(val_mm / GRID) * GRID, 4)


def _v(x_mm: float, y_mm: float):
    from kipy.geometry import Vector2
    from kipy.util.units import from_mm

    return Vector2.from_xy(from_mm(x_mm), from_mm(y_mm))


@dataclass(frozen=True)
class PinRef:
    ref: str
    number: str
    name: str
    x: float
    y: float
    side: str

    @property
    def xy(self) -> tuple[float, float]:
        return (self.x, self.y)


def _rot_to_sso(rot_deg: int):
    from kipy.proto.schematic.schematic_types_pb2 import SchematicSymbolOrientation

    r = int(rot_deg) % 360
    return {
        0: SchematicSymbolOrientation.SSO_0,
        90: SchematicSymbolOrientation.SSO_90,
        180: SchematicSymbolOrientation.SSO_180,
        270: SchematicSymbolOrientation.SSO_270,
    }[r]


def _transform_pin_xy(
    sx: float,
    sy: float,
    px: float,
    py: float,
    rot_deg: int,
    mirror_x: bool = False,
    mirror_y: bool = False,
) -> tuple[float, float]:
    """Project KiCad 11 definition-space pin (already Y-down) into sheet coordinates."""
    if mirror_x:
        py = -py
    if mirror_y:
        px = -px
    r = int(rot_deg) % 360
    if r == 90:
        rx, ry = py, -px
    elif r == 180:
        rx, ry = -px, -py
    elif r == 270:
        rx, ry = -py, px
    else:
        rx, ry = px, py
    return round(sx + rx, 4), round(sy + ry, 4)


def _pin_side_after_rot(base_orient: int, rot_deg: int, mirror_x: bool, mirror_y: bool) -> str:
    # base_orient: 1=left(ext right), 2=right(ext left), 3=bottom(ext up), 4=top(ext down)
    vec_map = {1: (-1, 0), 2: (1, 0), 3: (0, 1), 4: (0, -1)}
    vx, vy = vec_map.get(int(base_orient), (0, 0))
    if mirror_x:
        vy = -vy
    if mirror_y:
        vx = -vx
    r = int(rot_deg) % 360
    if r == 90:
        vx, vy = vy, -vx
    elif r == 180:
        vx, vy = -vx, -vy
    elif r == 270:
        vx, vy = -vy, vx
    return {(-1, 0): "left", (1, 0): "right", (0, 1): "bottom", (0, -1): "top"}.get(
        (vx, vy), "unknown"
    )


def _as_xy(pt: PinRef | tuple[float, float]) -> tuple[float, float]:
    return pt.xy if isinstance(pt, PinRef) else (float(pt[0]), float(pt[1]))


class SchematicBuilder:
    """High-level builder driving a KiCad 11 Schematic document through kipy."""

    def __init__(
        self,
        kc: Any,
        paths: KiCad11Paths,
        sch_path: str | Path,
        *,
        title: str = "",
        rev: str = "A",
        company: str = "",
        create: bool = True,
        paper: str = "USLetter",
    ) -> None:
        from kipy.common_types import TitleBlockInfo
        from kipy.proto.common.types import DocumentType, base_types_pb2

        self.kc = kc
        self.paths = paths
        self.sch_path = Path(sch_path).resolve()
        self.sch_path.parent.mkdir(parents=True, exist_ok=True)

        if create:
            if self.sch_path.exists():
                self.sch_path.unlink()
            self.doc = kc.create_document(str(self.sch_path), DocumentType.DOCTYPE_SCHEMATIC)
        else:
            self.doc = kc.open_document(str(self.sch_path), DocumentType.DOCTYPE_SCHEMATIC)

        from kipy.schematic import Schematic

        # Bind directly to `self.doc` so multiple open sheets (root + child
        # subsheets) can be built in the same KiCad session without colliding.
        self.sch = Schematic(kc._client, self.doc)

        # Configure US Letter landscape (Jason's mandatory schematic paper preference)
        ps = self.sch.get_page_settings()
        paper_map = {
            "USLetter": base_types_pb2.PageSize.PS_US_LETTER,
            "USLedger": base_types_pb2.PageSize.PS_US_LEDGER,
            "A4": base_types_pb2.PageSize.PS_A4,
            "A3": base_types_pb2.PageSize.PS_A3,
        }
        ps.page_size = paper_map.get(paper, base_types_pb2.PageSize.PS_US_LETTER)
        ps.portrait = False
        self.sch.set_page_settings(ps)

        if title or rev or company:
            tb = TitleBlockInfo()
            tb.title = title
            tb.revision = rev
            tb.company = company
            self.sch.set_title_block(tb)

        self.symbols: dict[str, Any] = {}
        self.symbol_meta: dict[str, dict[str, Any]] = {}
        self.pins_by_ref: dict[str, list[PinRef]] = {}
        self._body_boxes: dict[str, tuple[float, float, float, float]] = {}
        self._blocks: list[tuple[str, tuple[float, float, float, float]]] = []
        self._labels: list[tuple[str, float, float]] = []
        self._pwr_idx = 0
        self._flg_idx = 0
        self._pending_items: list[Any] = []
        self._available_power_syms = self._discover_power_symbols()

    def _discover_power_symbols(self) -> set[str]:
        pdir = self.paths.symbols_dir / "power.kicad_symdir"
        if not pdir.is_dir():
            return set()
        return {p.stem for p in pdir.glob("*.kicad_sym")}

    def flush(self) -> None:
        """Send any queued graphical/wire/label items to KiCad in a single batch."""
        if self._pending_items:
            self.sch.create_items(self._pending_items)
            self._pending_items.clear()

    def _compute_body_box(self, ref: str, x: float, y: float, pins: list[PinRef]) -> tuple[float, float, float, float]:
        if not pins:
            return (x - 2.54, y - 2.54, x + 2.54, y + 2.54)
        xs = [p.x for p in pins] + [x]
        ys = [p.y for p in pins] + [y]
        return (min(xs), min(ys), max(xs), max(ys))

    def _default_field_offsets(
        self,
        lib_id: str,
        x: float,
        y: float,
        rot: int,
        pins: list[PinRef],
    ) -> tuple[tuple[float, float], tuple[float, float]]:
        bb = self._compute_body_box("", x, y, pins)
        r = int(rot) % 360
        lib = lib_id.split(":", 1)[0]
        if lib == "power":
            name = lib_id.split(":", 1)[1]
            if name == "GND":
                return (x + 5.08, y + 1.27), (x, y + 5.08)
            if name == "PWR_FLAG":
                return (x + 3.81, y), (x + 3.81, y + 2.54)
            return (x + 5.08, y - 1.27), (x, y - 3.81)
        if lib == "Device" and len(pins) <= 2:
            if r in (90, 270):
                # Horizontal series passive: ref above, value below (clear of L_Small arcs too)
                return (x, snap(y - 3.81)), (x, snap(y + 5.08))
            # Vertical passive: ref & value to the right (HA_LEFT)
            return (snap(x + 2.54), snap(y - 1.27)), (snap(x + 2.54), snap(y + 1.27))
        # Multi-pin IC / connector / switch: place ref above top edge, value below bottom edge
        return (x, snap(bb[1] - 2.54)), (x, snap(bb[3] + 2.54))

    def _update_symbol_instance(self, sym: Any) -> None:
        """Update symbol instance fields/transform without re-sending `definition`.

        Workaround for a KiCad 11.0.0-rc1 UpdateItems quirk: sending `definition` back
        on repeated symbol instances causes KiCad to clone the lib_symbol without its
        library prefix (e.g. `C_Small_1`), triggering `lib_symbol_issues` ERC errors.
        """
        from kipy.proto.common.commands import editor_commands_pb2
        from kipy.proto.common.types import base_types_pb2
        from kipy.util import pack_any

        cmd = editor_commands_pb2.UpdateItems()
        cmd.header.document.CopyFrom(self.sch.document)
        raw = type(sym._proto)()
        raw.CopyFrom(sym._proto)
        raw.ClearField("definition")
        cmd.items.append(pack_any(raw))
        resp = self.kc._client.send(cmd, editor_commands_pb2.UpdateItemsResponse)
        if resp.status != base_types_pb2.ItemRequestStatus.IRS_OK:
            raise RuntimeError(f"Failed to update symbol instance {sym.reference}: status={resp.status}")

    def place(
        self,
        ref: str,
        lib_id: str,
        x: float,
        y: float,
        *,
        rot: int = 0,
        value: str | None = None,
        footprint: str | None = None,
        datasheet: str | None = None,
        description: str | None = None,
        fields: dict[str, str] | None = None,
        unit: int | None = None,
        show_pins: bool | None = None,
        ref_pos: tuple[float, float] | None = None,
        val_pos: tuple[float, float] | None = None,
        hide_ref: bool = False,
        hide_value: bool = False,
        mirror_x: bool = False,
        mirror_y: bool = False,
        dnp: bool = False,
    ) -> list[PinRef]:
        """Place a standard KiCad 11 symbol and return its resolved sheet-space PinRefs."""
        from kipy.schematic_types import SchematicField
        from kipy.util.units import to_mm

        x, y = snap(x), snap(y)
        rot = int(rot) % 360
        # Warm the document-specific library symbol before placement; KiCad 11 RC1
        # can otherwise report a spurious "symbol not found" on first use.
        try:
            self.kc.get_library_symbol(lib_id, document=self.doc)
        except Exception:
            pass
        sym = self.sch.place_symbol_from_library(
            lib_id,
            _v(x, y),
            orientation=_rot_to_sso(rot),
            unit=unit,
            reference=ref,
        )

        if mirror_x:
            sym.transform.mirror_x = True
        if mirror_y:
            sym.transform.mirror_y = True

        # Resolve pins in exact sheet coordinates
        resolved_pins: list[PinRef] = []
        for p in sym.definition.pins:
            px_mm = to_mm(p.position.x)
            py_mm = to_mm(p.position.y)
            sx, sy = _transform_pin_xy(x, y, px_mm, py_mm, rot, mirror_x, mirror_y)
            side = _pin_side_after_rot(p.orientation, rot, mirror_x, mirror_y)
            resolved_pins.append(
                PinRef(
                    ref=ref,
                    number=str(p.number),
                    name=str(p.name),
                    x=sx,
                    y=sy,
                    side=side,
                )
            )

        if value is not None:
            sym.value_field.text.value = str(value)
        if footprint is not None:
            sym.footprint_field.text.value = str(footprint)
        if datasheet is not None:
            sym.datasheet_field.text.value = str(datasheet)
        if description is not None:
            sym.description_field.text.value = str(description)
        if dnp:
            sym.attributes.do_not_populate = True

        # Show pin numbers & names on multi-pin ICs/connectors/switches unless explicitly disabled
        is_multi = len(resolved_pins) >= 3 and not lib_id.startswith("power:")
        if show_pins is True or (show_pins is None and is_multi):
            sym.show_pin_numbers = True
            sym.show_pin_names = True

        # Enforce horizontal, clean non-overlapping Reference & Value placement
        from kipy.proto.common.types import HorizontalAlignment, VerticalAlignment

        d_ref, d_val = self._default_field_offsets(lib_id, x, y, rot, resolved_pins)
        rp = ref_pos if ref_pos is not None else d_ref
        vp = val_pos if val_pos is not None else d_val

        def _halign(tx: float) -> int:
            if tx > x + 0.5:
                return HorizontalAlignment.HA_LEFT
            if tx < x - 0.5:
                return HorizontalAlignment.HA_RIGHT
            return HorizontalAlignment.HA_CENTER

        # KiCad 11 schematic field angles are relative to the parent symbol's
        # orientation (while rot=180 auto-flips text upright at angle=0.0).
        field_angle = 270.0 if rot == 90 else (90.0 if rot == 270 else 0.0)
        sym.fields_autoplaced = False
        sym.reference_field.text.position = _v(rp[0], rp[1])
        sym.reference_field.text.attributes.angle = field_angle
        sym.reference_field.text.attributes.horizontal_alignment = _halign(rp[0])
        sym.reference_field.text.attributes.vertical_alignment = VerticalAlignment.VA_CENTER
        sym.reference_field.visible = not hide_ref

        sym.value_field.text.position = _v(vp[0], vp[1])
        sym.value_field.text.attributes.angle = field_angle
        sym.value_field.text.attributes.horizontal_alignment = _halign(vp[0])
        sym.value_field.text.attributes.vertical_alignment = VerticalAlignment.VA_CENTER
        sym.value_field.visible = not hide_value

        # Keep footprint/datasheet/description hidden on sheet for clean readability
        sym.footprint_field.visible = False
        sym.datasheet_field.visible = False
        sym.description_field.visible = False

        if fields:
            existing = {f.name: f for f in sym.user_fields}
            for fname, fval in fields.items():
                low = str(fname).strip().lower()
                if low == "description":
                    sym.description_field.text.value = str(fval)
                    sym.description_field.visible = False
                    continue
                if low == "datasheet":
                    sym.datasheet_field.text.value = str(fval)
                    sym.datasheet_field.visible = False
                    continue
                if fname in existing:
                    existing[fname].text.value = str(fval)
                    existing[fname].visible = False
                else:
                    nf = SchematicField()
                    nf.name = str(fname)
                    nf.text.value = str(fval)
                    nf.visible = False
                    sym.user_fields.append(nf)

        self._update_symbol_instance(sym)

        key = f"{ref}#u{unit}" if unit and unit > 1 else ref
        self.symbols[key] = sym
        self.pins_by_ref[key] = resolved_pins
        # Also keep bare ref pointing to unit 1 (or latest if single-unit)
        if key != ref:
            self.pins_by_ref.setdefault(ref, []).extend(resolved_pins)
        self._body_boxes[key] = self._compute_body_box(key, x, y, resolved_pins)
        self.symbol_meta[key] = {
            "ref": ref,
            "lib_id": lib_id,
            "x": x,
            "y": y,
            "rot": rot,
            "value": value or sym.value_field.text.value,
            "footprint": footprint or sym.footprint_field.text.value,
            "fields": dict(fields or {}),
            "dnp": dnp,
            "is_power": lib_id.startswith("power:"),
        }
        return resolved_pins

    def pin(self, ref: str, selector: str | int) -> PinRef:
        """Look up a placed symbol's pin by pin number OR pin name (case-insensitive)."""
        pins = self.pins_by_ref.get(ref)
        if not pins:
            raise KeyError(f"Symbol {ref!r} not placed (available: {sorted(self.pins_by_ref)})")
        sel = str(selector).strip()
        # Exact pin number match first
        for p in pins:
            if p.number == sel:
                return p
        # Exact pin name match next
        sel_u = sel.upper()
        for p in pins:
            if p.name.upper() == sel_u:
                return p
        # Substring/alternate name match (e.g. "PA0" matches "~{RESET}/PA0")
        matches = [p for p in pins if sel_u in p.name.upper().split("/") or sel_u in p.name.upper()]
        if len(matches) == 1:
            return matches[0]
        avail = [(p.number, p.name) for p in pins]
        raise KeyError(f"Pin {selector!r} not found on {ref}; available pins: {avail}")

    def wire(
        self,
        a: PinRef | tuple[float, float],
        b: PinRef | tuple[float, float],
        *,
        allow_diagonal: bool = False,
        mode: str = "auto",
    ) -> None:
        """Add an electrical wire between two points.

        Non-collinear endpoints automatically route as a 2-segment orthogonal
        Manhattan L-elbow (avoiding symbol bodies in `auto` mode) unless
        `allow_diagonal=True` is passed explicitly.
        """
        from kipy.proto.schematic.schematic_types_pb2 import SchematicLineType
        from kipy.schematic_types import SchematicLine

        ax, ay = _as_xy(a)
        bx, by = _as_xy(b)
        if math.hypot(bx - ax, by - ay) < 1e-4:
            return
        if not allow_diagonal and abs(bx - ax) > 1e-3 and abs(by - ay) > 1e-3:
            self.route(a, b, mode=mode)
            return
        line = SchematicLine()
        line.type = SchematicLineType.SLT_WIRE
        line.start = _v(ax, ay)
        line.end = _v(bx, by)
        self._pending_items.append(line)

    def _seg_hits_any_body(
        self,
        a: tuple[float, float],
        b: tuple[float, float],
        ignore_refs: set[str],
    ) -> bool:
        for ref, (x0, y0, x1, y1) in self._body_boxes.items():
            if ref in ignore_refs or ref.startswith("#"):
                continue
            # Shrink slightly so landing on a pin at the perimeter is allowed
            ix0, iy0, ix1, iy1 = x0 + 0.5, y0 + 0.5, x1 - 0.5, y1 - 0.5
            if ix1 <= ix0 or iy1 <= iy0:
                continue
            if abs(a[0] - b[0]) < 1e-3:
                lo, hi = min(a[1], b[1]), max(a[1], b[1])
                if ix0 <= a[0] <= ix1 and hi > iy0 and lo < iy1:
                    return True
            elif abs(a[1] - b[1]) < 1e-3:
                lo, hi = min(a[0], b[0]), max(a[0], b[0])
                if iy0 <= a[1] <= iy1 and hi > ix0 and lo < ix1:
                    return True
        return False

    def route(
        self,
        a: PinRef | tuple[float, float],
        b: PinRef | tuple[float, float],
        mode: str = "auto",
    ) -> tuple[float, float]:
        """Draw an orthogonal wire path from a to b, avoiding symbol bodies in `auto` mode."""
        pa, pb = _as_xy(a), _as_xy(b)
        if abs(pa[0] - pb[0]) < 1e-3 or abs(pa[1] - pb[1]) < 1e-3:
            self.wire(pa, pb)
            return pb
        ignore = set()
        if isinstance(a, PinRef):
            ignore.add(a.ref)
        if isinstance(b, PinRef):
            ignore.add(b.ref)
        mid_hv = (pb[0], pa[1])
        mid_vh = (pa[0], pb[1])
        if mode == "hv":
            mid = mid_hv
        elif mode == "vh":
            mid = mid_vh
        else:
            hv_hits = self._seg_hits_any_body(pa, mid_hv, ignore) or self._seg_hits_any_body(mid_hv, pb, ignore)
            vh_hits = self._seg_hits_any_body(pa, mid_vh, ignore) or self._seg_hits_any_body(mid_vh, pb, ignore)
            mid = mid_vh if (hv_hits and not vh_hits) else mid_hv
        self.wire(pa, mid)
        self.wire(mid, pb)
        return mid

    def connect(
        self,
        a: PinRef | tuple[float, float],
        b: PinRef | tuple[float, float],
        mode: str = "auto",
    ) -> None:
        """Connect two pins or points orthogonally."""
        self.route(a, b, mode=mode)

    def junction(self, pt: PinRef | tuple[float, float]) -> None:
        from kipy.schematic_types import Junction

        x, y = _as_xy(pt)
        j = Junction()
        j.position = _v(x, y)
        self._pending_items.append(j)

    def no_connect(self, pt: PinRef | tuple[float, float]) -> None:
        from kipy.schematic_types import NoConnectMarker

        x, y = _as_xy(pt)
        nc = NoConnectMarker()
        nc.position = _v(x, y)
        self._pending_items.append(nc)

    def label(
        self,
        text: str,
        pt: PinRef | tuple[float, float],
        *,
        kind: str = "local",
        angle: float = 0.0,
        stub: tuple[float, float] | None = None,
    ) -> tuple[float, float]:
        """Place a LocalLabel, GlobalLabel, or HierarchicalLabel (optionally on a wire stub)."""
        from kipy.schematic_types import GlobalLabel, HierarchicalLabel, LocalLabel

        x, y = _as_xy(pt)
        if stub is not None:
            tx, ty = snap(x + stub[0]), snap(y + stub[1])
            self.wire((x, y), (tx, ty))
            x, y = tx, ty
        cls = {"local": LocalLabel, "global": GlobalLabel, "hierarchical": HierarchicalLabel}[kind]
        lbl = cls()
        lbl.position = _v(x, y)
        lbl.text.value = text
        # KiCad 11 kipy defaults TextAttributes.size to (0, 0), making labels
        # invisible in schematic exports unless explicitly sized to 1.27 mm.
        lbl.text.attributes.size = _v(1.27, 1.27)
        if float(angle) != 0.0:
            # KiCad 11.0.0-rc1 rejects setting angle even to 0.0 on some label types.
            lbl.text.attributes.angle = float(angle)
        self._pending_items.append(lbl)
        self._labels.append((text, x, y))
        return (x, y)

    def add_subsheet(
        self,
        name: str,
        filename: str,
        x: float,
        y: float,
        w: float,
        h: float,
        *,
        page: int | str = 2,
        left_nets: Sequence[str] = (),
        right_nets: Sequence[str] = (),
        pin_start: float = 5.08,
        pin_spacing: float = 5.08,
        label_stub: float = 10.16,
        label_kind: str = "local",
    ) -> Any:
        """Add a hierarchical SheetSymbol with outward pins, stubs, and labels."""
        from kipy.proto.common.types import HorizontalAlignment, VerticalAlignment
        from kipy.proto.schematic.schematic_types_pb2 import SheetSide
        from kipy.schematic_types import SheetPin, SheetSymbol

        x, y, w, h = snap(x), snap(y), snap(w), snap(h)
        ss = SheetSymbol()
        ss.position = _v(x, y)
        ss.size = _v(w, h)
        ss.name_field.text.value = name
        ss.name_field.text.position = _v(x, snap(y - 1.27))
        ss.name_field.text.attributes.size = _v(1.524, 1.524)
        ss.name_field.text.attributes.bold = True
        ss.name_field.visible = True
        ss.filename_field.text.value = filename
        ss.filename_field.text.position = _v(x, snap(y + h + 1.27))
        ss.filename_field.text.attributes.size = _v(1.27, 1.27)
        ss.filename_field.visible = True
        ss.page_number = str(page)

        for side, nets in ((SheetSide.SHS_LEFT, left_nets), (SheetSide.SHS_RIGHT, right_nets)):
            for i, net in enumerate(nets):
                px = snap(x if side == SheetSide.SHS_LEFT else x + w)
                py = snap(y + pin_start + i * pin_spacing)
                sp = SheetPin()
                sp.text.value = net
                sp.text.attributes.size = _v(1.27, 1.27)
                sp.position = _v(px, py)
                sp.side = side
                ss.pins.append(sp)
                outward = -label_stub if side == SheetSide.SHS_LEFT else label_stub
                outer = (snap(px + outward), py)
                self.wire((px, py), outer)
                self.label(net, outer, kind=label_kind)
                lbl = self._pending_items[-1]
                lbl.text.attributes.horizontal_alignment = (
                    HorizontalAlignment.HA_RIGHT if side == SheetSide.SHS_LEFT else HorizontalAlignment.HA_LEFT
                )
                lbl.text.attributes.vertical_alignment = VerticalAlignment.VA_CENTER

        self._pending_items.append(ss)
        return ss

    def power(
        self,
        rail: str,
        pt: PinRef | tuple[float, float],
        *,
        rot: int = 0,
        wire_stub: tuple[float, float] | None = None,
    ) -> tuple[float, float]:
        """Place a standard KiCad `power:*` symbol (or clean LocalLabel if custom rail name)."""
        x, y = _as_xy(pt)
        if wire_stub is not None:
            tx, ty = snap(x + wire_stub[0]), snap(y + wire_stub[1])
            self.wire((x, y), (tx, ty))
            x, y = tx, ty

        if rail in self._available_power_syms:
            self._pwr_idx += 1
            ref = f"#PWR{self._pwr_idx:03d}"
            self.place(ref, f"power:{rail}", x, y, rot=rot, hide_ref=True, show_pins=False)
            return (x, y)

        # Custom rail name (e.g. 3.3V_MCU, 3.3V_SW, V_CAP): never invent a local symbol!
        return self.label(rail, (x, y), kind="local")

    def pwr_flag(
        self,
        pt: PinRef | tuple[float, float],
        *,
        side: str = "right",
        length: float = 5.08,
    ) -> tuple[float, float]:
        """Place `power:PWR_FLAG` off to the side on its own short wire."""
        x, y = _as_xy(pt)
        deltas = {"right": (length, 0), "left": (-length, 0), "up": (0, -length), "down": (0, length)}
        dx, dy = deltas[side]
        q = (snap(x + dx), snap(y + dy))
        self.wire((x, y), q)
        self._flg_idx += 1
        ref = f"#FLG{self._flg_idx:03d}"
        self.place(ref, "power:PWR_FLAG", q[0], q[1], hide_ref=True, hide_value=True, show_pins=False)
        return q

    # ------------------------------------------------------------------ RF / EE Idioms
    def ground_drop(self, pt: PinRef | tuple[float, float], drop: float = 7.62) -> tuple[float, float]:
        """Straight vertical wire down to a `power:GND` symbol (zero sideways jog)."""
        x, y = _as_xy(pt)
        g = (x, snap(y + drop))
        self.wire((x, y), g)
        self.power("GND", g)
        return g

    def bypass_cap(
        self,
        ref: str,
        supply_pin: PinRef | tuple[float, float],
        *,
        value: str = "100nF",
        footprint: str = "Capacitor_SMD:C_0603_1608Metric",
        side: str = "left",
        dx: float = 7.62,
        rail: str | None = None,
        rail_up: float = 5.08,
        fields: dict[str, str] | None = None,
    ) -> tuple[PinRef, PinRef]:
        """Hang a vertical ground-down decoupling capacitor directly off an IC supply wire."""
        sx, sy = _as_xy(supply_pin)
        cx = snap(sx - dx if side == "left" else sx + dx)
        # C_Small pin 1 is at y - 2.54, pin 2 at y + 2.54
        cy = snap(sy + 2.54)
        text_dx = -2.54 if side == "left" else 2.54
        self.place(
            ref,
            "Device:C_Small",
            cx,
            cy,
            rot=0,
            value=value,
            footprint=footprint,
            fields=fields,
            ref_pos=(snap(cx + text_dx), snap(cy - 1.27)),
            val_pos=(snap(cx + text_dx), snap(cy + 1.27)),
        )
        p1 = self.pin(ref, "1")
        p2 = self.pin(ref, "2")
        self.wire((sx, sy), p1.xy)
        self.junction(p1.xy)
        self.power("GND", p2.xy)
        if rail:
            self.power(rail, (sx, sy), wire_stub=(0.0, -rail_up))
        return p1, p2

    def series_chain(
        self,
        parts: Sequence[dict[str, Any]],
        x0: float,
        y: float,
        *,
        pitch: float = SERIES_PITCH,
    ) -> list[tuple[PinRef, PinRef]]:
        """Place horizontal left-to-right series parts spaced by `pitch` (default 17.78 mm)."""
        x0, y = snap(x0), snap(y)
        endpoints: list[tuple[PinRef, PinRef]] = []
        for idx, spec in enumerate(parts):
            cx = snap(x0 + idx * pitch)
            self.place(
                spec["ref"],
                spec["lib_id"],
                cx,
                y,
                rot=spec.get("rot", 90),
                value=spec.get("value"),
                footprint=spec.get("footprint"),
                fields=spec.get("fields"),
                dnp=spec.get("dnp", False),
            )
            pins = self.pins_by_ref[spec["ref"]]
            pins_sorted = sorted(pins, key=lambda p: p.x)
            left_p, right_p = pins_sorted[0], pins_sorted[-1]
            if endpoints:
                self.wire(endpoints[-1][1], left_p)
            endpoints.append((left_p, right_p))
        return endpoints

    def shunt_to_gnd(
        self,
        ref: str,
        lib_id: str,
        tap_pt: tuple[float, float],
        *,
        value: str,
        footprint: str | None = None,
        drop: float = 7.62,
        fields: dict[str, str] | None = None,
        dnp: bool = False,
    ) -> tuple[PinRef, PinRef]:
        """Drop a vertical shunt passive below a horizontal signal bus to GND."""
        tx, ty = snap(tap_pt[0]), snap(tap_pt[1])
        cy = snap(ty + drop)
        self.place(
            ref,
            lib_id,
            tx,
            cy,
            rot=0,
            value=value,
            footprint=footprint,
            fields=fields,
            dnp=dnp,
        )
        pins_sorted = sorted(self.pins_by_ref[ref], key=lambda p: p.y)
        top_p, bot_p = pins_sorted[0], pins_sorted[-1]
        self.wire((tx, ty), top_p.xy)
        self.junction((tx, ty))
        self.power("GND", bot_p.xy)
        return top_p, bot_p

    def block(
        self,
        title: str,
        *,
        refs: Iterable[str] | None = None,
        bounds: tuple[float, float, float, float] | None = None,
        pad_x: float = 12.7,
        pad_top: float = 12.7,
        pad_bottom: float = 12.7,
    ) -> tuple[float, float, float, float]:
        """Draw a clean functional-block rectangle with an inset bold title."""
        from kipy.common_types import Rectangle
        from kipy.proto.common.types import HorizontalAlignment, VerticalAlignment
        from kipy.schematic_types import SchematicGraphicShape, SchematicText
        from kipy.util.units import from_mm

        if bounds is not None:
            x0, y0, x1, y1 = bounds
        elif refs:
            xs: list[float] = []
            ys: list[float] = []
            for r in refs:
                if r not in self._body_boxes:
                    raise KeyError(f"Unknown ref in block {title!r}: {r}")
                bx0, by0, bx1, by1 = self._body_boxes[r]
                xs.extend([bx0, bx1])
                ys.extend([by0, by1])
            x0 = snap(min(xs) - pad_x)
            x1 = snap(max(xs) + pad_x)
            y0 = snap(min(ys) - pad_top)
            y1 = snap(max(ys) + pad_bottom)
        else:
            raise ValueError("block() requires either refs=... or bounds=(x0,y0,x1,y1)")

        rect = Rectangle()
        rect.top_left = _v(x0, y0)
        rect.bottom_right = _v(x1, y1)
        shape = SchematicGraphicShape()
        shape.shape = rect
        self._pending_items.append(shape)

        txt = SchematicText()
        txt.position = _v(snap(x0 + 2.54), snap(y0 + 3.81))
        txt.value = title
        txt.text.attributes.bold = True
        txt.text.attributes.size = _v(2.0, 2.0)
        txt.text.attributes.stroke_width = from_mm(0.35)
        txt.text.attributes.horizontal_alignment = HorizontalAlignment.HA_LEFT
        txt.text.attributes.vertical_alignment = VerticalAlignment.VA_TOP
        self._pending_items.append(txt)
        self._blocks.append((title, (x0, y0, x1, y1)))
        return (x0, y0, x1, y1)

    def check_layout(self) -> dict[str, Any]:
        """Fast in-script schematic geometry check (< 5 ms) catching crowding before rendering.

        Checks:
          1. Non-power symbol body overlaps (> 0.5 mm intersection)
          2. Non-power symbols colliding with a section `block()` top-left title band
          3. Net labels placed inside another non-power symbol's interior
        """
        findings: list[str] = []
        refs = [r for r in self._body_boxes if not r.startswith("#")]

        def _vis_box(r: str) -> tuple[float, float, float, float]:
            x0, y0, x1, y1 = self._body_boxes[r]
            if x1 - x0 < 3.0:
                cx = 0.5 * (x0 + x1)
                x0, x1 = cx - 1.5, cx + 1.5
            if y1 - y0 < 3.0:
                cy = 0.5 * (y0 + y1)
                y0, y1 = cy - 1.5, cy + 1.5
            return (x0, y0, x1, y1)

        vis_boxes = {r: _vis_box(r) for r in refs}

        for i in range(len(refs)):
            r1 = refs[i]
            a0, a1, a2, a3 = vis_boxes[r1]
            for j in range(i + 1, len(refs)):
                r2 = refs[j]
                b0, b1, b2, b3 = vis_boxes[r2]
                if min(a2, b2) - max(a0, b0) > 0.5 and min(a3, b3) - max(a1, b1) > 0.5:
                    findings.append(f"symbol overlap: {r1} overlaps {r2}")

        for title, (bx0, by0, bx1, _by1) in self._blocks:
            # Title sits at (bx0 + 2.54, by0 + 3.81) with 2.0 mm bold font (~1.9 mm/char)
            tx0 = bx0 + 2.0
            ty0 = by0 + 1.5
            tx1 = min(bx1, tx0 + max(12.0, len(title) * 1.9 + 2.0))
            ty1 = by0 + 8.5
            for r in refs:
                a0, a1, a2, a3 = vis_boxes[r]
                # Include ~2.0 mm headroom above symbol body for Reference text
                if min(a2, tx1) - max(a0, tx0) > 0.5 and min(a3, ty1) - max(a1 - 2.0, ty0) > 0.5:
                    findings.append(
                        f"block header collision: symbol {r} overlaps block title {title!r} "
                        f"(move {r} down by >= {ty1 - (a1 - 2.0) + 2.54:.1f} mm or raise block top)"
                    )

        for ltxt, lx, ly in self._labels:
            for r in refs:
                a0, a1, a2, a3 = vis_boxes[r]
                if (a0 + 0.5) < lx < (a2 - 0.5) and (a1 + 0.5) < ly < (a3 - 0.5):
                    findings.append(f"label overlap: label {ltxt!r} at ({lx:.2f}, {ly:.2f}) sits inside symbol {r}")

        return {"ok": len(findings) == 0, "finding_count": len(findings), "findings": findings}

    # ------------------------------------------------------------------ Verification & Export
    def save(self) -> Path:
        self.flush()
        self.sch.save()
        return self.sch_path

    def get_netlist_summary(self) -> dict[str, int]:
        self.flush()
        return {n.name: sum(len(sh.items) for sh in n.sheets) for n in self.sch.get_netlist()}

    def run_erc(self, out_json: str | Path | None = None) -> dict[str, Any]:
        self.save()
        out = Path(out_json) if out_json else (self.sch_path.parent / "build" / "erc.json")
        out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                str(self.paths.kicad_cli),
                "sch",
                "erc",
                "--format",
                "json",
                "--severity-all",
                "-o",
                str(out),
                str(self.sch_path),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        data = json.loads(out.read_text(encoding="utf-8"))
        violations = [v for sh in data.get("sheets", []) for v in sh.get("violations", [])]
        return {"violation_count": len(violations), "violations": violations, "report_path": str(out)}

    def export_renders(self, out_dir: str | Path) -> dict[str, str]:
        self.save()
        od = Path(out_dir).resolve()
        od.mkdir(parents=True, exist_ok=True)
        pdf = od / f"{self.sch_path.stem}.pdf"
        subprocess.run(
            [str(self.paths.kicad_cli), "sch", "export", "pdf", "-o", str(pdf), str(self.sch_path)],
            capture_output=True,
            text=True,
            check=True,
        )
        subprocess.run(
            [str(self.paths.kicad_cli), "sch", "export", "svg", "-o", str(od), str(self.sch_path)],
            capture_output=True,
            text=True,
            check=True,
        )
        res = {"pdf": str(pdf), "svg_dir": str(od)}
        # Convert PDF to PNG if pdftoppm is installed
        if shutil_which("pdftoppm"):
            png_base = od / f"{self.sch_path.stem}"
            subprocess.run(
                ["pdftoppm", "-png", "-r", "150", str(pdf), str(png_base)],
                capture_output=True,
                text=True,
                check=False,
            )
            pngs = sorted(str(p) for p in od.glob(f"{self.sch_path.stem}-*.png"))
            res["pngs"] = pngs
        return res


def shutil_which(cmd: str) -> str | None:
    import shutil

    return shutil.which(cmd)
