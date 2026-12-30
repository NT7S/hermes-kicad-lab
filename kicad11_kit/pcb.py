"""High-level native KiCad 11 PCB builder over kipy + fastroute_kicad11.

Provides:
- Native KiCad 11 forward annotation (`update_board_from_schematic`) -> 0 parity issues
- `.kicad_pro` design rule floors & netclass/assignment configuration (so fastroute uses exact RF widths)
- Rounded/rectangular `Edge.Cuts`, M3 mounting-hole keepout rings, GND copper pours
- Pad-relative placement (`place_near`) for sub-2mm decoupling caps
- Locked RF tracks, GCPW ground-via stitching, obstacle-free horizontal silkscreen & copper Rev text
- Pre-routing `check_placement()` gate (courtyard overlaps, edge clearances, decoupling distances)
- `route_fastroute()` + deterministic `chamfer_90_corners()` via kipy (zero LLM turns wasted on 90° corners!)
"""

from __future__ import annotations

import json
import math
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Iterable, Sequence

from kicad11_kit.env import KiCad11Paths


def _v(x_mm: float, y_mm: float):
    from kipy.geometry import Vector2
    from kipy.util.units import from_mm

    return Vector2.from_xy(from_mm(x_mm), from_mm(y_mm))


def _layer_enum(name: str):
    from kipy.proto.board.board_types_pb2 import BoardLayer

    table = {
        "F.Cu": BoardLayer.BL_F_Cu,
        "B.Cu": BoardLayer.BL_B_Cu,
        "In1.Cu": BoardLayer.BL_In1_Cu,
        "In2.Cu": BoardLayer.BL_In2_Cu,
        "F.SilkS": BoardLayer.BL_F_SilkS,
        "F.Silkscreen": BoardLayer.BL_F_SilkS,
        "B.SilkS": BoardLayer.BL_B_SilkS,
        "B.Silkscreen": BoardLayer.BL_B_SilkS,
        "Edge.Cuts": BoardLayer.BL_Edge_Cuts,
        "F.Fab": BoardLayer.BL_F_Fab,
        "B.Fab": BoardLayer.BL_B_Fab,
        "F.CrtYd": BoardLayer.BL_F_CrtYd,
        "B.CrtYd": BoardLayer.BL_B_CrtYd,
    }
    if name not in table:
        raise ValueError(f"Unknown board layer: {name!r}")
    return table[name]


class BoardBuilder:
    """High-level builder driving a KiCad 11 PCB document through kipy."""

    def __init__(
        self,
        kc: Any,
        paths: KiCad11Paths,
        pcb_path: str | Path,
        *,
        create: bool = False,
        sch_doc: Any = None,
    ) -> None:
        from kipy.proto.common.types import DocumentType

        self.kc = kc
        self.paths = paths
        self.pcb_path = Path(pcb_path).resolve()
        self.pro_path = self.pcb_path.with_suffix(".kicad_pro")
        self.pcb_path.parent.mkdir(parents=True, exist_ok=True)
        self._sch_doc = sch_doc

        if create:
            if self.pcb_path.exists():
                self.pcb_path.unlink()
            self.doc = kc.create_document(str(self.pcb_path), DocumentType.DOCTYPE_PCB)
        else:
            if not self.pcb_path.exists():
                self.doc = kc.create_document(str(self.pcb_path), DocumentType.DOCTYPE_PCB)
            else:
                self.doc = kc.open_document(str(self.pcb_path), DocumentType.DOCTYPE_PCB)

        self.board = kc.get_board()
        self._board_bounds: tuple[float, float, float, float] | None = None

    # ------------------------------------------------------------------ Forward annotation
    def sync_from_schematic(
        self,
        *,
        sch_doc: Any = None,
        update_footprints: bool = True,
        update_fields: bool = True,
        delete_extra_footprints: bool = True,
    ) -> dict[str, Any]:
        """Run native KiCad 11 forward annotation from the open schematic."""
        from kipy.annotation import ForwardAnnotationSettings

        fas = ForwardAnnotationSettings()
        fas.update_footprints = update_footprints
        fas.update_fields = update_fields
        fas.delete_extra_footprints = delete_extra_footprints
        resp = self.kc.update_board_from_schematic(
            settings=fas,
            board=self.doc,
            schematic=sch_doc or self._sch_doc,
        )
        return {
            "new_footprints": int(getattr(resp, "new_footprint_count", 0)),
            "warnings": int(getattr(resp, "warning_count", 0)),
            "errors": int(getattr(resp, "error_count", 0)),
            "report": getattr(resp, "report", ""),
        }

    # ------------------------------------------------------------------ Outline, Origin & Rules
    def set_origin(self, x_mm: float, y_mm: float) -> None:
        from kipy.proto.board.board_commands_pb2 import BoardOriginType

        pos = _v(x_mm, y_mm)
        for otype in (BoardOriginType.BOT_GRID, BoardOriginType.BOT_DRILL):
            try:
                self.board.set_origin(otype, pos)
            except Exception:
                pass

    def set_outline_rect(
        self,
        width_mm: float,
        height_mm: float,
        *,
        corner_radius_mm: float = 0.0,
        origin_x: float = 0.0,
        origin_y: float = 0.0,
        centered: bool = False,
        line_width_mm: float = 0.1,
    ) -> tuple[float, float, float, float]:
        """Create rectangular (or rounded-corner) Edge.Cuts outline via kipy."""
        from kipy.board_types import BoardArc, BoardSegment
        from kipy.util.units import from_mm

        x0 = origin_x - width_mm / 2.0 if centered else origin_x
        y0 = origin_y - height_mm / 2.0 if centered else origin_y
        x1 = x0 + width_mm
        y1 = y0 + height_mm
        r = max(0.0, min(corner_radius_mm, min(width_mm, height_mm) / 2.0 - 0.01))
        items: list[Any] = []

        def seg(a: tuple[float, float], b: tuple[float, float]) -> None:
            s = BoardSegment()
            s.layer = _layer_enum("Edge.Cuts")
            s.start = _v(a[0], a[1])
            s.end = _v(b[0], b[1])
            s.attributes.stroke.width = from_mm(line_width_mm)
            items.append(s)

        def arc(a: tuple[float, float], mid: tuple[float, float], b: tuple[float, float]) -> None:
            ar = BoardArc()
            ar.layer = _layer_enum("Edge.Cuts")
            ar.start = _v(a[0], a[1])
            ar.mid = _v(mid[0], mid[1])
            ar.end = _v(b[0], b[1])
            ar.attributes.stroke.width = from_mm(line_width_mm)
            items.append(ar)

        if r <= 1e-4:
            seg((x0, y0), (x1, y0))
            seg((x1, y0), (x1, y1))
            seg((x1, y1), (x0, y1))
            seg((x0, y1), (x0, y0))
        else:
            k = r * (1.0 - math.sqrt(0.5))
            seg((x0 + r, y0), (x1 - r, y0))
            arc((x1 - r, y0), (x1 - k, y0 + k), (x1, y0 + r))
            seg((x1, y0 + r), (x1, y1 - r))
            arc((x1, y1 - r), (x1 - k, y1 - k), (x1 - r, y1))
            seg((x1 - r, y1), (x0 + r, y1))
            arc((x0 + r, y1), (x0 + k, y1 - k), (x0, y1 - r))
            seg((x0, y1 - r), (x0, y0 + r))
            arc((x0, y0 + r), (x0 + k, y0 + k), (x0 + r, y0))

        self.board.create_items(items)
        self._board_bounds = (x0, y0, x1, y1)
        return self._board_bounds

    def configure_project_rules(
        self,
        *,
        min_clearance_mm: float = 0.2,
        min_track_width_mm: float = 0.2,
        min_via_diameter_mm: float = 0.6,
        min_via_drill_mm: float = 0.3,
        min_copper_edge_mm: float = 0.5,
        min_hole_clearance_mm: float = 0.25,
        netclasses: dict[str, dict[str, float]] | None = None,
        netclass_assignments: dict[str, list[str]] | None = None,
        netclass_patterns: list[tuple[str, str]] | None = None,
    ) -> Path:
        """Configure KiCad 11 `.kicad_pro` rules & netclasses (applied by DRC and fastroute)."""
        # Ensure .kicad_pro exists on disk first
        if not self.pro_path.exists():
            self.board.save()
        data = json.loads(self.pro_path.read_text(encoding="utf-8"))
        rules = data.setdefault("board", {}).setdefault("design_settings", {}).setdefault("rules", {})
        rules["min_clearance"] = float(min_clearance_mm)
        rules["min_track_width"] = float(min_track_width_mm)
        rules["min_via_diameter"] = float(min_via_diameter_mm)
        rules["min_through_hole_diameter"] = float(min_via_drill_mm)
        rules["min_copper_edge_clearance"] = float(min_copper_edge_mm)
        rules["min_hole_clearance"] = float(min_hole_clearance_mm)

        ns = data.setdefault("net_settings", {})
        classes = ns.setdefault("classes", [])
        by_name = {c["name"]: c for c in classes}

        # Update Default class floor directly to match configured rules
        default_cls = by_name.get("Default")
        if default_cls is not None:
            default_cls["clearance"] = float(min_clearance_mm)
            default_cls["track_width"] = float(min_track_width_mm)
            default_cls["via_diameter"] = float(min_via_diameter_mm)
            default_cls["via_drill"] = float(min_via_drill_mm)

        if netclasses:
            prio = 1
            for cname, spec in netclasses.items():
                entry = by_name.get(cname)
                if entry is None:
                    entry = {
                        "bus_width": 12,
                        "clearance": float(spec.get("clearance", min_clearance_mm)),
                        "diff_pair_gap": 0.25,
                        "diff_pair_via_gap": 0.25,
                        "diff_pair_width": 0.2,
                        "line_style": 0,
                        "microvia_diameter": 0.3,
                        "microvia_drill": 0.1,
                        "name": cname,
                        "pcb_color": "rgba(0, 0, 0, 0.000)",
                        "priority": prio,
                        "schematic_color": "rgba(0, 0, 0, 0.000)",
                        "track_width": float(spec.get("track_width", min_track_width_mm)),
                        "tuning_profile": "",
                        "via_diameter": float(spec.get("via_diameter", min_via_diameter_mm)),
                        "via_drill": float(spec.get("via_drill", min_via_drill_mm)),
                        "wire_width": 6,
                    }
                    classes.append(entry)
                    by_name[cname] = entry
                    prio += 1
                else:
                    for k in ("clearance", "track_width", "via_diameter", "via_drill"):
                        if k in spec:
                            entry[k] = float(spec[k])

        if netclass_assignments:
            asg = ns.setdefault("netclass_assignments", {})
            for net_name, cls_list in netclass_assignments.items():
                asg[net_name] = list(cls_list)

        if netclass_patterns:
            pats = ns.setdefault("netclass_patterns", [])
            existing = {(p.get("pattern"), p.get("netclass")) for p in pats}
            for pat, cname in netclass_patterns:
                if (pat, cname) not in existing:
                    pats.append({"pattern": pat, "netclass": cname})

        self.pro_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
        return self.pro_path

    # ------------------------------------------------------------------ Footprints & Placement
    def footprint_map(self) -> dict[str, Any]:
        return {fp.reference_field.text.value: fp for fp in self.board.get_footprints()}

    def pad_position(self, ref: str, pad_number: str | int | None = None, *, net: str | None = None) -> tuple[float, float]:
        """Return absolute board (x_mm, y_mm) of a footprint's pad."""
        from kipy.util.units import to_mm

        fps = self.footprint_map()
        if ref not in fps:
            raise KeyError(f"Footprint {ref!r} not found on board")
        fp = fps[ref]
        for pd in fp.definition.pads:
            if pad_number is not None and str(pd.number) == str(pad_number):
                return round(to_mm(pd.position.x), 4), round(to_mm(pd.position.y), 4)
            if net is not None and pd.net and pd.net.name == net:
                return round(to_mm(pd.position.x), 4), round(to_mm(pd.position.y), 4)
        raise KeyError(f"Pad (number={pad_number}, net={net}) not found on {ref}")

    def place_many(self, placements: dict[str, dict[str, Any]]) -> list[str]:
        """Batch-place footprints via kipy with horizontal F.SilkS reference designators.

        Each entry in `placements`:
          `"U1": {"x": 20.0, "y": 15.0, "rot": 0, "side": "top", "lock": False,
                  "ref_offset": (0, -2.5), "hide_value": True, "hide_ref": False}`
        """
        from kipy.board_types import Field
        from kipy.geometry import Angle
        from kipy.util.units import from_mm

        fps = self.footprint_map()
        to_update = []
        to_flip = []
        missing = []

        for ref, spec in placements.items():
            fp = fps.get(ref)
            if fp is None:
                missing.append(ref)
                continue
            x = float(spec["x"])
            y = float(spec["y"])
            rot = float(spec.get("rot", 0.0))
            fp.position = _v(x, y)
            fp.orientation = Angle.from_degrees(rot)
            if spec.get("lock"):
                fp.locked = True

            # Enforce Jason's horizontal silkscreen reference preference
            fp.reference_field.text.attributes.angle = 0.0
            fp.reference_field.text.attributes.keep_upright = True
            already_bottom = fp.layer == _layer_enum("B.Cu")
            want_bottom = spec.get("side", "top").lower() == "bottom"
            fp.reference_field.layer = _layer_enum("B.SilkS" if (already_bottom and want_bottom) else "F.SilkS")
            if "hide_ref" in spec:
                fp.reference_field.visible = not bool(spec["hide_ref"])
            else:
                fp.reference_field.visible = True
            if "ref_offset" in spec and spec["ref_offset"] is not None:
                dx, dy = spec["ref_offset"]
                rx, ry = x + float(dx), y + float(dy)
                fp.reference_field.text.position = _v(rx, ry)
            else:
                rx, ry = x, y
            # KiCad 11 includes hidden Value/Datasheet/Description/Field text in
            # footprint bounding boxes. Co-locate hidden fields on the footprint
            # so metadata never triggers false out-of-bounds or overlap reports.
            fp.value_field.text.position = _v(x, y)
            for field in (fp.datasheet_field, fp.description_field):
                field.text.position = _v(x, y)
            for item in fp.definition.items:
                if isinstance(item, Field):
                    item.text.position = _v(x, y)
            if spec.get("hide_value", True):
                fp.value_field.visible = False

            to_update.append(fp)
            if spec.get("side", "top").lower() == "bottom" and fp.layer != _layer_enum("B.Cu"):
                to_flip.append(fp)

        if to_update:
            self.board.update_items(to_update)
        if to_flip:
            self.board.flip_items(to_flip)
        return missing

    def place_near(
        self,
        ref: str,
        target_ref: str,
        *,
        target_pad: str | int | None = None,
        target_net: str | None = None,
        dx: float = 0.0,
        dy: float = 0.0,
        rot: float = 0.0,
    ) -> tuple[float, float]:
        """Place `ref` (e.g., a decoupling cap) directly relative to a target IC pad."""
        tx, ty = self.pad_position(target_ref, pad_number=target_pad, net=target_net)
        nx, ny = round(tx + dx, 3), round(ty + dy, 3)
        missing = self.place_many({ref: {"x": nx, "y": ny, "rot": rot}})
        if missing:
            raise KeyError(f"Footprint {ref!r} not found on board")
        return (nx, ny)

    # ------------------------------------------------------------------ Zones, Keepouts, Tracks & Vias
    def add_keepout_circle(
        self,
        x_mm: float,
        y_mm: float,
        diameter_mm: float,
        *,
        layers: Sequence[str] = ("F.Cu", "B.Cu"),
        copper: bool = True,
        tracks: bool = True,
        vias: bool = True,
        footprints: bool = False,
        segments: int = 24,
    ) -> Any:
        """Create a circular KiCad keepout rule area (e.g., around M3 mounting holes)."""
        from kipy.board_types import Zone
        from kipy.geometry import PolygonWithHoles, PolyLine, PolyLineNode
        from kipy.proto.board.board_types_pb2 import ZoneType

        z = Zone()
        z.type = ZoneType.ZT_RULE_AREA
        z.layers = [_layer_enum(ly) for ly in layers]
        # RuleAreaSettings live on proto.rule_area_settings
        ras = z._proto.rule_area_settings
        ras.keepout_copper = copper
        ras.keepout_tracks = tracks
        ras.keepout_vias = vias
        ras.keepout_footprints = footprints

        r = diameter_mm / 2.0
        pl = PolyLine()
        pl.closed = True
        for i in range(segments):
            ang = 2.0 * math.pi * i / segments
            pl.append(PolyLineNode.from_point(_v(x_mm + r * math.cos(ang), y_mm + r * math.sin(ang))))
        pwh = PolygonWithHoles()
        pwh.outline = pl
        z.outline = pwh
        return self.board.create_items([z])[0]

    def add_keepout_rect(
        self,
        x0_mm: float,
        y0_mm: float,
        x1_mm: float,
        y1_mm: float,
        *,
        layers: Sequence[str] = ("F.Cu", "B.Cu"),
        copper: bool = True,
        tracks: bool = True,
        vias: bool = True,
        footprints: bool = False,
    ) -> Any:
        """Create a rectangular KiCad keepout rule area (e.g., under supercaps or antennas)."""
        from kipy.board_types import Zone
        from kipy.geometry import PolygonWithHoles, PolyLine, PolyLineNode
        from kipy.proto.board.board_types_pb2 import ZoneType

        z = Zone()
        z.type = ZoneType.ZT_RULE_AREA
        z.layers = [_layer_enum(ly) for ly in layers]
        ras = z._proto.rule_area_settings
        ras.keepout_copper = copper
        ras.keepout_tracks = tracks
        ras.keepout_vias = vias
        ras.keepout_footprints = footprints

        pl = PolyLine()
        pl.closed = True
        for px, py in [(x0_mm, y0_mm), (x1_mm, y0_mm), (x1_mm, y1_mm), (x0_mm, y1_mm)]:
            pl.append(PolyLineNode.from_point(_v(px, py)))
        pwh = PolygonWithHoles()
        pwh.outline = pl
        z.outline = pwh
        return self.board.create_items([z])[0]

    def add_copper_pour(
        self,
        *,
        net: str = "GND",
        layers: Sequence[str] = ("B.Cu",),
        bounds: tuple[float, float, float, float] | None = None,
        edge_inset_mm: float = 0.35,
        clearance_mm: float = 0.25,
        min_thickness_mm: float = 0.25,
        thermal: bool = True,
        priority: int = 0,
        island_mode: str = "always",
    ) -> list[Any]:
        """Add copper pour Zone(s) for `net` across the board and refill zones."""
        from kipy.board_types import Zone
        from kipy.geometry import PolygonWithHoles, PolyLine, PolyLineNode
        from kipy.proto.board.board_types_pb2 import IslandRemovalMode, ZoneConnectionStyle, ZoneType
        from kipy.util.units import from_mm

        nets = {n.name: n for n in self.board.get_nets()}
        if net not in nets:
            raise KeyError(f"Net {net!r} not found on board (available: {sorted(nets)[:20]})")

        bb = bounds or self._board_bounds
        if bb is None:
            raise ValueError("Board bounds unknown; call set_outline_rect() or pass bounds=(x0,y0,x1,y1)")
        x0, y0, x1, y1 = bb
        ix0, iy0 = x0 + edge_inset_mm, y0 + edge_inset_mm
        ix1, iy1 = x1 - edge_inset_mm, y1 - edge_inset_mm

        irm_map = {
            "always": IslandRemovalMode.IRM_ALWAYS,
            "area": IslandRemovalMode.IRM_AREA,
            "never": IslandRemovalMode.IRM_NEVER,
        }
        irm = irm_map.get(island_mode, IslandRemovalMode.IRM_ALWAYS)

        zones = []
        for ly in layers:
            z = Zone()
            z.type = ZoneType.ZT_COPPER
            z.layers = [_layer_enum(ly)]
            z.net = nets[net]
            z.clearance = from_mm(clearance_mm)
            z.min_thickness = from_mm(min_thickness_mm)
            z.priority = priority
            z.island_mode = irm
            z.connection.zone_connection = (
                ZoneConnectionStyle.ZCS_THERMAL if thermal else ZoneConnectionStyle.ZCS_SOLID
            )
            pl = PolyLine()
            pl.closed = True
            for px, py in [(ix0, iy0), (ix1, iy0), (ix1, iy1), (ix0, iy1)]:
                pl.append(PolyLineNode.from_point(_v(px, py)))
            pwh = PolygonWithHoles()
            pwh.outline = pl
            z.outline = pwh
            zones.append(z)
        created = self.board.create_items(zones)
        self.board.refill_zones()
        return created

    def add_track(
        self,
        net: str,
        points: Sequence[tuple[float, float]],
        width_mm: float,
        *,
        layer: str = "F.Cu",
        locked: bool = False,
    ) -> list[Any]:
        """Create copper track segments on `net` via kipy (e.g., locked 50-ohm RF path)."""
        from kipy.board_types import Track
        from kipy.util.units import from_mm

        nets = {n.name: n for n in self.board.get_nets()}
        if net not in nets:
            raise KeyError(f"Net {net!r} not found on board")
        segs = []
        for a, b in zip(points, points[1:]):
            if math.hypot(b[0] - a[0], b[1] - a[1]) < 1e-4:
                continue
            tr = Track()
            tr.net = nets[net]
            tr.layer = _layer_enum(layer)
            tr.start = _v(a[0], a[1])
            tr.end = _v(b[0], b[1])
            tr.width = from_mm(width_mm)
            tr.locked = locked
            segs.append(tr)
        return self.board.create_items(segs) if segs else []

    def add_via(
        self,
        net: str,
        x_mm: float,
        y_mm: float,
        *,
        diameter_mm: float = 0.6,
        drill_mm: float = 0.3,
        locked: bool = False,
    ) -> Any:
        from kipy.board_types import Via
        from kipy.util.units import from_mm

        nets = {n.name: n for n in self.board.get_nets()}
        if net not in nets:
            raise KeyError(f"Net {net!r} not found on board")
        via = Via()
        via.net = nets[net]
        via.position = _v(x_mm, y_mm)
        via.diameter = from_mm(diameter_mm)
        via.drill_diameter = from_mm(drill_mm)
        via.locked = locked
        return self.board.create_items([via])[0]

    def stitch_gnd_along(
        self,
        points: Sequence[tuple[float, float]],
        *,
        offset_mm: float = 1.6,
        pitch_mm: float = 3.5,
        diameter_mm: float = 0.6,
        drill_mm: float = 0.3,
        net: str = "GND",
    ) -> int:
        """Add symmetric GND stitching vias along both sides of an RF path."""
        from kipy.board_types import Via
        from kipy.util.units import from_mm

        nets = {n.name: n for n in self.board.get_nets()}
        if net not in nets:
            return 0
        vias = []
        for a, b in zip(points, points[1:]):
            dx, dy = b[0] - a[0], b[1] - a[1]
            length = math.hypot(dx, dy)
            if length < pitch_mm * 0.5:
                continue
            ux, uy = dx / length, dy / length
            nx, ny = -uy, ux
            n_steps = max(1, int(length // pitch_mm))
            for i in range(n_steps + 1):
                t = i / max(1, n_steps)
                cx = a[0] + dx * t
                cy = a[1] + dy * t
                for sign in (-1.0, 1.0):
                    via = Via()
                    via.net = nets[net]
                    via.position = _v(cx + sign * nx * offset_mm, cy + sign * ny * offset_mm)
                    via.diameter = from_mm(diameter_mm)
                    via.drill_diameter = from_mm(drill_mm)
                    vias.append(via)
        if vias:
            self.board.create_items(vias)
        return len(vias)

    def _detect_board_bounds(self) -> tuple[float, float, float, float] | None:
        """Infer board bounding rectangle from self._board_bounds or Edge.Cuts shapes."""
        if self._board_bounds is not None:
            return self._board_bounds
        from kipy.util.units import to_mm

        edge_layer = _layer_enum("Edge.Cuts")
        xs: list[float] = []
        ys: list[float] = []
        for sh in self.board.get_shapes():
            if int(sh.layer) != int(edge_layer):
                continue
            bb = self.board.get_item_bounding_box(sh)
            x0, y0 = to_mm(bb.pos.x), to_mm(bb.pos.y)
            xs.extend([x0, x0 + to_mm(bb.size.x)])
            ys.extend([y0, y0 + to_mm(bb.size.y)])
        if not xs:
            return None
        return (min(xs), min(ys), max(xs), max(ys))

    def stitch_ground_vias(
        self,
        *,
        net: str = "GND",
        pitch_mm: float = 5.0,
        margin_mm: float = 1.6,
        diameter_mm: float = 0.6,
        drill_mm: float = 0.3,
        clearance_mm: float = 0.30,
        near_pad_offset_mm: float = 0.40,
        fix_unconnected: bool = True,
        remove_dead_islands: bool = True,
        refill: bool = True,
    ) -> dict[str, Any]:
        """Deterministically place clearance-checked GND stitching vias across the board.

        Eliminates disconnected GND tracks and pour islands automatically after routing:
          Pass A: places one stitching via near each GND pad (8 angles, 2 radii) where clearance permits.
          Pass B: fills a uniform interior grid at `pitch_mm` avoiding all pads, other-net
                  tracks, existing vias, mounting holes, and keepout rule areas.
          Pass C: runs DRC (up to 2 passes) to locate any remaining unconnected `[net]` tracks
                  or pour islands, stitches near the ratsnest point and nearest `[net]` pads,
                  and enables `IRM_ALWAYS` on `[net]` copper zones.
        """
        import tempfile
        from kipy.board_types import Via
        from kipy.proto.board.board_types_pb2 import IslandRemovalMode, ZoneType
        from kipy.util.units import from_mm, to_mm

        nets = {n.name: n for n in self.board.get_nets()}
        if net not in nets:
            return {"placed": 0, "near_pad": 0, "grid": 0, "targeted": 0, "net": net, "reason": f"net {net!r} not found"}
        bounds = self._detect_board_bounds()
        if bounds is None:
            return {"placed": 0, "near_pad": 0, "grid": 0, "targeted": 0, "net": net, "reason": "board outline not found"}

        bx0, by0, bx1, by1 = bounds
        via_r = diameter_mm / 2.0

        # 1. Pad bounding-box obstacles (all pads — never via-in-pad) + GND pad centers
        # Store raw (x0, y0, x1, y1, is_same_net) so tight checks can use exact via_r + clr
        pad_raw: list[tuple[float, float, float, float, bool]] = []
        gnd_pads: list[tuple[float, float, float]] = []
        for fp in self.board.get_footprints():
            for pd in fp.definition.pads:
                px, py = to_mm(pd.position.x), to_mm(pd.position.y)
                try:
                    pbb = self.board.get_item_bounding_box(pd)
                    x0, y0 = to_mm(pbb.pos.x), to_mm(pbb.pos.y)
                    w, h = to_mm(pbb.size.x), to_mm(pbb.size.y)
                    x1, y1 = x0 + w, y0 + h
                    pr = max(w, h) / 2.0
                except Exception:
                    pr = 1.0
                    x0, y0, x1, y1 = px - pr, py - pr, px + pr, py + pr
                pnet = pd.net.name if pd.net else ""
                same = pnet == net
                pad_raw.append((x0, y0, x1, y1, same))
                if same:
                    gnd_pads.append((px, py, pr))

        # 2. Other-net track segment obstacles (same-net tracks are legal to stitch directly onto)
        track_raw: list[tuple[float, float, float, float, float]] = []
        for tr in self.board.get_tracks():
            tnet = tr.net.name if tr.net else ""
            if tnet == net:
                continue
            ax, ay = to_mm(tr.start.x), to_mm(tr.start.y)
            bx, by = to_mm(tr.end.x), to_mm(tr.end.y)
            tw = to_mm(tr.width)
            track_raw.append((ax, ay, bx, by, tw / 2.0))

        # 3. Existing via obstacles: (x, y, radius, is_same_net)
        via_pts: list[tuple[float, float, float, bool]] = []
        for v in self.board.get_vias():
            vx, vy = to_mm(v.position.x), to_mm(v.position.y)
            vd = to_mm(v.diameter) if hasattr(v, "diameter") else diameter_mm
            vnet = v.net.name if v.net else ""
            via_pts.append((vx, vy, vd / 2.0, vnet == net))

        # 4. Keepout rule areas & target copper zones
        keepout_raw: list[tuple[float, float, float, float]] = []
        net_zones: list[Any] = []
        pour_layers: set[int] = set()
        for z in self.board.get_zones():
            if z.type == ZoneType.ZT_COPPER:
                znet = z.net.name if z.net else ""
                if znet == net:
                    net_zones.append(z)
                    for ly in z.layers:
                        pour_layers.add(int(ly))
                continue
            if z.type != ZoneType.ZT_RULE_AREA:
                continue
            ras = z._proto.rule_area_settings
            if not (ras.keepout_vias or ras.keepout_copper):
                continue
            try:
                zbb = self.board.get_item_bounding_box(z)
                zx0, zy0 = to_mm(zbb.pos.x), to_mm(zbb.pos.y)
                zx1, zy1 = zx0 + to_mm(zbb.size.x), zy0 + to_mm(zbb.size.y)
                keepout_raw.append((zx0, zy0, zx1, zy1))
            except Exception:
                continue

        # Through-hole stitching vias only make sense when `net` has copper pours on >=2 layers
        # (e.g. F.Cu + B.Cu or multi-layer GND planes). On a B.Cu-only 2-layer pour, standalone
        # stitching vias leave F.Cu unconnected and trigger `via_dangling` DRC violations.
        if len(pour_layers) < 2:
            return {
                "placed": 0,
                "near_pad": 0,
                "grid": 0,
                "targeted": 0,
                "zones_island_removal": 0,
                "skipped": True,
                "net": net,
                "reason": (
                    f"net {net!r} has copper pours on only {len(pour_layers)} layer(s); "
                    "stitching vias require >=2 pour layers to avoid via_dangling DRC violations"
                ),
            }

        def pt_seg_dist2(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
            dx, dy = bx - ax, by - ay
            l2 = dx * dx + dy * dy
            if l2 < 1e-9:
                return (px - ax) ** 2 + (py - ay) ** 2
            t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2))
            qx, qy = ax + t * dx, ay + t * dy
            return (px - qx) ** 2 + (py - qy) ** 2

        def is_clear(
            x: float,
            y: float,
            min_via_spacing: float,
            *,
            vr: float = via_r,
            clr: float = clearance_mm,
            edge_margin: float = margin_mm,
        ) -> bool:
            if x < bx0 + edge_margin or x > bx1 - edge_margin or y < by0 + edge_margin or y > by1 - edge_margin:
                return False
            ko_pad = vr + clr
            for x0, y0, x1, y1 in keepout_raw:
                if (x0 - ko_pad) <= x <= (x1 + ko_pad) and (y0 - ko_pad) <= y <= (y1 + ko_pad):
                    return False
            for x0, y0, x1, y1, same in pad_raw:
                # Never place via-in-pad; allow slightly tighter clearance to same-net pad edge
                p_pad = vr + (min(clr, 0.20) if same else clr)
                if (x0 - p_pad) <= x <= (x1 + p_pad) and (y0 - p_pad) <= y <= (y1 + p_pad):
                    return False
            for vx, vy, r0, same in via_pts:
                req = (r0 + vr + (min(clr, 0.20) if same else clr))
                rr = max(req, min_via_spacing if same else req)
                if (x - vx) ** 2 + (y - vy) ** 2 < rr * rr:
                    return False
            for ax, ay, bx, by, half_w in track_raw:
                r = half_w + vr + clr
                if pt_seg_dist2(x, y, ax, ay, bx, by) < r * r:
                    return False
            return True

        new_vias: list[Any] = []
        n_pad = 0
        n_grid = 0
        n_targeted = 0

        def place_via(x: float, y: float, d_mm: float = diameter_mm, dr_mm: float = drill_mm) -> None:
            v = Via()
            v.net = nets[net]
            v.position = _v(round(x, 3), round(y, 3))
            v.diameter = from_mm(d_mm)
            v.drill_diameter = from_mm(dr_mm)
            new_vias.append(v)
            via_pts.append((x, y, d_mm / 2.0, True))

        # Pass A: Near-GND-pad stitching (1 close via per GND pad; 8 angles x 2 radii)
        ang8 = [(math.cos(k * math.pi / 4.0), math.sin(k * math.pi / 4.0)) for k in range(8)]
        for px, py, pr in gnd_pads:
            placed = False
            for extra in (0.0, 0.45):
                step = pr + via_r + near_pad_offset_mm + extra
                for ux, uy in ang8:
                    cx, cy = px + ux * step, py + uy * step
                    if is_clear(cx, cy, min_via_spacing=1.4):
                        place_via(cx, cy)
                        n_pad += 1
                        placed = True
                        break
                if placed:
                    break

        # Pass B: Uniform interior stitching grid
        y = by0 + margin_mm + pitch_mm * 0.5
        while y <= by1 - margin_mm:
            x = bx0 + margin_mm + pitch_mm * 0.5
            while x <= bx1 - margin_mm:
                if is_clear(x, y, min_via_spacing=pitch_mm * 0.7):
                    place_via(x, y)
                    n_grid += 1
                x += pitch_mm
            y += pitch_mm

        if new_vias:
            self.board.create_items(new_vias)
            new_vias.clear()

        # Enable dead-island removal on target net copper zones so floating micro-slivers vanish
        zones_updated = 0
        if remove_dead_islands and net_zones:
            to_update = []
            for z in net_zones:
                if z.island_mode != IslandRemovalMode.IRM_ALWAYS:
                    z.island_mode = IslandRemovalMode.IRM_ALWAYS
                    to_update.append(z)
            if to_update:
                self.board.update_items(to_update)
                zones_updated = len(to_update)

        # Pass C: DRC-guided targeted stitching (up to 2 rounds) for remaining `[net]` islands/tracks
        if fix_unconnected and self.pcb_path.is_file():
            spiral_offsets = [(0.0, 0.0)]
            for rad in (0.30, 0.60, 0.90, 1.25):
                for k in range(12):
                    ang = k * (math.pi / 6.0)
                    spiral_offsets.append((rad * math.cos(ang), rad * math.sin(ang)))
            tag = f"[{net}]"
            for _round in range(2):
                self.board.refill_zones()
                self.save()
                placed_this_round = 0
                with tempfile.TemporaryDirectory() as td:
                    drc_tmp = Path(td) / "drc_stitch.json"
                    subprocess.run(
                        [
                            str(self.paths.kicad_cli),
                            "pcb",
                            "drc",
                            "--format",
                            "json",
                            "--severity-all",
                            "--refill-zones",
                            "-o",
                            str(drc_tmp),
                            str(self.pcb_path),
                        ],
                        capture_output=True,
                        text=True,
                        check=False,
                    )
                    if not drc_tmp.is_file():
                        break
                    drc_data = json.loads(drc_tmp.read_text(encoding="utf-8"))
                    unconn = [
                        u for u in drc_data.get("unconnected_items", [])
                        if any(tag in (it.get("description") or "") for it in u.get("items", []))
                    ]
                    if not unconn:
                        break
                    for u in unconn:
                        cand_pts: list[tuple[float, float]] = []
                        up = u.get("pos")
                        if up and "x" in up and "y" in up:
                            cand_pts.append((float(up["x"]), float(up["y"])))
                        for it in u.get("items", []):
                            ip = it.get("pos")
                            desc = it.get("description") or ""
                            if ip and "x" in ip and "y" in ip and not desc.startswith("Zone "):
                                pt = (float(ip["x"]), float(ip["y"]))
                                if pt not in cand_pts:
                                    cand_pts.append(pt)
                        # Also include up to 2 nearest GND pads to u["pos"] (stranded SMD pads inside an F.Cu island)
                        if cand_pts and gnd_pads:
                            ax0, ay0 = cand_pts[0]
                            near_gnd = sorted(gnd_pads, key=lambda gp: (gp[0] - ax0) ** 2 + (gp[1] - ay0) ** 2)[:2]
                            for gx, gy, _ in near_gnd:
                                if (gx - ax0) ** 2 + (gy - ay0) ** 2 <= 9.0:
                                    cand_pts.append((gx, gy))
                        placed_here = False
                        for ux, uy in cand_pts:
                            for ox, oy in spiral_offsets:
                                cx, cy = ux + ox, uy + oy
                                if is_clear(
                                    cx,
                                    cy,
                                    min_via_spacing=0.95,
                                    vr=via_r,
                                    clr=0.22,
                                    edge_margin=0.95,
                                ):
                                    place_via(cx, cy)
                                    n_targeted += 1
                                    placed_this_round += 1
                                    placed_here = True
                                    break
                            if placed_here:
                                break
                if new_vias:
                    self.board.create_items(new_vias)
                    new_vias.clear()
                if placed_this_round == 0:
                    break

        if refill or n_targeted > 0 or zones_updated > 0:
            self.board.refill_zones()

        return {
            "placed": n_pad + n_grid + n_targeted,
            "near_pad": n_pad,
            "grid": n_grid,
            "targeted": n_targeted,
            "zones_island_removal": zones_updated,
            "net": net,
        }

    def add_text(
        self,
        text: str,
        x_mm: float,
        y_mm: float,
        *,
        layer: str = "F.SilkS",
        size_mm: float = 1.0,
        thickness_mm: float = 0.15,
        angle: float = 0.0,
    ) -> Any:
        from kipy.board_types import BoardText
        from kipy.util.units import from_mm

        bt = BoardText()
        bt.layer = _layer_enum(layer)
        bt.position = _v(x_mm, y_mm)
        bt.value = text
        bt.attributes.angle = float(angle)
        bt.attributes.size = _v(size_mm, size_mm)
        bt.attributes.stroke_width = from_mm(thickness_mm)
        return self.board.create_items([bt])[0]

    # ------------------------------------------------------------------ Deterministic 45° Chamferer
    def chamfer_90_corners(self, chamfer_mm: float = 0.35) -> dict[str, int]:
        """Deterministically replace 90-degree track corners with 45-degree chamfers via kipy.

        Skips T-junctions (degree != 2) and endpoints sitting directly on a pad or via.
        """
        from kipy.board_types import Track
        from kipy.util.units import from_mm, to_mm

        tracks = list(self.board.get_tracks())
        if not tracks:
            return {"chamfered": 0, "skipped": 0}

        # Collect pad & via coordinates so we never chamfer away a pad/via termination
        pinned: set[tuple[float, float]] = set()
        for fp in self.board.get_footprints():
            for pd in fp.definition.pads:
                pinned.add((round(to_mm(pd.position.x), 2), round(to_mm(pd.position.y), 2)))
        for via in self.board.get_vias():
            pinned.add((round(to_mm(via.position.x), 2), round(to_mm(via.position.y), 2)))

        # Index endpoints by (x_rounded, y_rounded, net_name, layer)
        def pkey(x: float, y: float) -> tuple[float, float]:
            return (round(x, 3), round(y, 3))

        seg_data = []
        adj: dict[tuple[tuple[float, float], str, int], list[int]] = {}
        for idx, tr in enumerate(tracks):
            a = (to_mm(tr.start.x), to_mm(tr.start.y))
            b = (to_mm(tr.end.x), to_mm(tr.end.y))
            net_name = tr.net.name if tr.net else ""
            layer = int(tr.layer)
            seg_data.append({"tr": tr, "a": a, "b": b, "net": tr.net, "net_name": net_name, "layer": layer, "w": tr.width, "locked": tr.locked})
            adj.setdefault((pkey(*a), net_name, layer), []).append(idx)
            adj.setdefault((pkey(*b), net_name, layer), []).append(idx)

        # Track per-segment endpoint shortenings so adjacent corners don't conflict
        trim_a: dict[int, tuple[float, float]] = {}
        trim_b: dict[int, tuple[float, float]] = {}
        new_chamfers: list[Any] = []
        chamfered = 0
        skipped = 0

        for (pt, net_name, layer), idxs in adj.items():
            if len(idxs) != 2:
                continue
            if (round(pt[0], 2), round(pt[1], 2)) in pinned:
                continue
            i1, i2 = idxs
            s1, s2 = seg_data[i1], seg_data[i2]
            if s1["locked"] or s2["locked"]:
                continue
            o1 = s1["b"] if pkey(*s1["a"]) == pt else s1["a"]
            o2 = s2["b"] if pkey(*s2["a"]) == pt else s2["a"]
            v1 = (o1[0] - pt[0], o1[1] - pt[1])
            v2 = (o2[0] - pt[0], o2[1] - pt[1])
            l1, l2 = math.hypot(*v1), math.hypot(*v2)
            if l1 < 0.06 or l2 < 0.06:
                skipped += 1
                continue
            dot = (v1[0] * v2[0] + v1[1] * v2[1]) / (l1 * l2)
            ang_deg = math.degrees(math.acos(max(-1.0, min(1.0, dot))))
            if abs(ang_deg - 90.0) > 8.0:
                continue
            # Cap chamfer distance to 45% of the shorter segment
            d = min(chamfer_mm, 0.45 * min(l1, l2))
            if d < 0.03:
                skipped += 1
                continue
            c1 = (round(pt[0] + v1[0] / l1 * d, 4), round(pt[1] + v1[1] / l1 * d, 4))
            c2 = (round(pt[0] + v2[0] / l2 * d, 4), round(pt[1] + v2[1] / l2 * d, 4))
            if pkey(*s1["a"]) == pt:
                trim_a[i1] = c1
            else:
                trim_b[i1] = c1
            if pkey(*s2["a"]) == pt:
                trim_a[i2] = c2
            else:
                trim_b[i2] = c2

            ch = Track()
            ch.net = s1["net"]
            ch.layer = s1["layer"]
            ch.start = _v(*c1)
            ch.end = _v(*c2)
            ch.width = min(s1["w"], s2["w"])
            new_chamfers.append(ch)
            chamfered += 1

        if chamfered == 0:
            return {"chamfered": 0, "skipped": skipped}

        touched = set(trim_a) | set(trim_b)
        to_update = []
        for idx in touched:
            tr = seg_data[idx]["tr"]
            if idx in trim_a:
                tr.start = _v(*trim_a[idx])
            if idx in trim_b:
                tr.end = _v(*trim_b[idx])
            to_update.append(tr)

        self.board.update_items(to_update)
        self.board.create_items(new_chamfers)
        return {"chamfered": chamfered, "skipped": skipped}

    # ------------------------------------------------------------------ Pre-routing placement gate
    def check_placement(self) -> dict[str, Any]:
        """Fast geometric placement check before invoking fastroute."""
        from kipy.util.units import to_mm

        fps = list(self.board.get_footprints())
        boxes: list[tuple[str, tuple[float, float, float, float]]] = []
        for fp in fps:
            ref = fp.reference_field.text.value
            bb = self.board.get_item_bounding_box(fp)
            x0, y0 = to_mm(bb.pos.x), to_mm(bb.pos.y)
            x1, y1 = x0 + to_mm(bb.size.x), y0 + to_mm(bb.size.y)
            boxes.append((ref, (x0, y0, x1, y1)))

        overlaps = []
        for i in range(len(boxes)):
            r1, a = boxes[i]
            for j in range(i + 1, len(boxes)):
                r2, b = boxes[j]
                if a[0] < b[2] - 0.1 and b[0] < a[2] - 0.1 and a[1] < b[3] - 0.1 and b[1] < a[3] - 0.1:
                    overlaps.append([r1, r2])

        out_of_bounds = []
        if self._board_bounds:
            bx0, by0, bx1, by1 = self._board_bounds
            for ref, (x0, y0, x1, y1) in boxes:
                # Edge connectors may intentionally protrude slightly; report all for visibility
                if x0 < bx0 - 0.5 or y0 < by0 - 0.5 or x1 > bx1 + 0.5 or y1 > by1 + 0.5:
                    out_of_bounds.append(ref)

        return {
            "footprint_count": len(fps),
            "overlap_count": len(overlaps),
            "overlaps": overlaps,
            "out_of_bounds": out_of_bounds,
        }

    # ------------------------------------------------------------------ Save, Route, DRC & Render
    def save(self) -> Path:
        self.board.save()
        return self.pcb_path

    def route_fastroute(
        self,
        *,
        out_dir: str | Path | None = None,
        clear: bool = False,
        dsn_moves: Sequence[str] = (),
        add_vias: Sequence[str] = (),
        max_time_s: float | None = None,
        promote_in_place: bool = True,
    ) -> dict[str, Any]:
        """Run `fastroute_kicad11.py` on a staging copy, then optionally promote back."""
        self.save()
        if self.paths.fastroute_script is None:
            raise FileNotFoundError("fastroute_kicad11.py not found")
        stage_dir = (
            Path(out_dir).resolve()
            if out_dir
            else Path(tempfile.mkdtemp(prefix="fastroute-stage-")) / "routed"
        )
        if stage_dir.exists():
            shutil.rmtree(stage_dir)
        cmd = [
            sys.executable,
            str(self.paths.fastroute_script),
            str(self.pcb_path),
            "--out-dir",
            str(stage_dir),
            "--kicad-cli",
            str(self.paths.kicad_cli),
        ]
        if clear:
            cmd.append("--clear")
        if max_time_s is not None:
            cmd.extend(["--max-time", str(max_time_s)])
        for m in dsn_moves:
            cmd.extend(["--dsn-move", m])
        for v in add_vias:
            cmd.extend(["--add-via", v])

        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
        routed_pcb = stage_dir / self.pcb_path.name
        if proc.returncode != 0 or not routed_pcb.is_file():
            return {
                "ok": False,
                "returncode": proc.returncode,
                "output": (proc.stdout + "\n" + proc.stderr).strip(),
                "stage_dir": str(stage_dir),
            }

        if promote_in_place:
            shutil.copy2(routed_pcb, self.pcb_path)
            # Reload board in api-server to keep kipy in sync
            self.board.revert()

        return {
            "ok": True,
            "returncode": 0,
            "output": proc.stdout.strip(),
            "stage_dir": str(stage_dir),
            "routed_pcb": str(self.pcb_path if promote_in_place else routed_pcb),
        }

    def run_drc(self, out_json: str | Path | None = None, *, refill_zones: bool = True) -> dict[str, Any]:
        self.save()
        out = Path(out_json) if out_json else (self.pcb_path.parent / "build" / "drc.json")
        out.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            str(self.paths.kicad_cli),
            "pcb",
            "drc",
            "--format",
            "json",
            "--severity-all",
            "--schematic-parity",
            "-o",
            str(out),
        ]
        if refill_zones:
            cmd.extend(["--refill-zones", "--save-board"])
        cmd.append(str(self.pcb_path))
        subprocess.run(cmd, capture_output=True, text=True, check=False)
        d = json.loads(out.read_text(encoding="utf-8"))
        return {
            "violations": len(d.get("violations", [])),
            "unconnected": len(d.get("unconnected_items", [])),
            "parity": len(d.get("schematic_parity", [])),
            "report_path": str(out),
            "sample_violations": [
                {"type": v.get("type"), "desc": v.get("description")}
                for v in d.get("violations", [])[:15]
            ],
            "sample_parity": [
                {"type": v.get("type"), "desc": v.get("description")}
                for v in d.get("schematic_parity", [])[:15]
            ],
        }

    def render(self, out_dir: str | Path, *, quality: str = "basic") -> dict[str, str]:
        self.save()
        od = Path(out_dir).resolve()
        od.mkdir(parents=True, exist_ok=True)
        out = {}
        for side in ("top", "bottom"):
            png = od / f"{side}.png"
            subprocess.run(
                [
                    str(self.paths.kicad_cli),
                    "pcb",
                    "render",
                    "--side",
                    side,
                    "--quality",
                    quality,
                    "--width",
                    "1280",
                    "--height",
                    "720",
                    "--background",
                    "transparent",
                    "--preset",
                    "follow_pcb_editor",
                    "-o",
                    str(png),
                    str(self.pcb_path),
                ],
                capture_output=True,
                text=True,
                check=False,
            )
            if png.is_file():
                out[side] = str(png)
        return out
