"""Isolated [D] DA-001 CAD worker: a non-contact frame with four confirmed holes.

CadQuery B-Rep and independent STEP reimport. No user code evaluation and no
manufacturing or reference-surface completeness claim.
"""

from __future__ import annotations
import argparse, json, math
from pathlib import Path
from typing import Any, cast
import cadquery as cq
from .design_around import validate_mounting_points, DesignError


def build(payload: dict[str, Any], out: Path) -> dict[str, Any]:
    plan = payload["plan"]
    points = validate_mounting_points(plan, payload["mounting_points"])
    if plan["collision_result"] == "POSSIBLE_COLLISION":
        raise DesignError("ASSEMBLY_COLLISION_BLOCKS_BUILD")
    g = plan["geometry"]
    template = plan.get("template", "NON_CONTACT_RECTANGULAR_GUARD_V1")
    out.mkdir(parents=True, exist_ok=False)

    if template == "MOUNTING_ADAPTER_PLATE_V1":
        ox = g["plate_length_mm"]
        oy = g["plate_width_mm"]
        height = g["plate_thickness_mm"]
        cx = g["center_x_mm"]
        cy = g["center_y_mm"]
        base_z = g["base_z_mm"]
        d = g["hole_diameter_mm"]
        body = (
            cq.Workplane("XY")
            .box(ox, oy, height, centered=(True, True, False))
            .translate((cx, cy, base_z))
        )
        cutter = (
            cq.Workplane("XY")
            .pushPoints([(p["x_mm"], p["y_mm"]) for p in points])
            .circle(d / 2)
            .extrude(height + 2)
            .translate((0, 0, base_z - 1))
        )
        body = body.cut(cutter)
        shape = cast(cq.Shape, body.val())
        expected = (ox * oy - 4 * math.pi * (d / 2) ** 2) * height
        if (
            not shape.isValid()
            or len(shape.Solids()) != 1
            or abs(shape.Volume() - expected) > max(1e-5, expected * 1e-7)
        ):
            raise DesignError("INVALID_GUARD_BREP_OR_VOLUME")
        cq.exporters.export(body, str(out / "guard.step"))
        cq.exporters.export(body, str(out / "guard.stl"))
        imported = cast(cq.Shape, cq.importers.importStep(str(out / "guard.step")).val())
        if (
            not imported.isValid()
            or len(imported.Solids()) != 1
            or abs(imported.Volume() - expected) > max(1e-4, expected * 1e-6)
        ):
            raise DesignError("GUARD_STEP_REIMPORT_FAILED")
        features = [
            {
                "id": "plate",
                "operation": "EXTRUDED_RECTANGLE",
                "source": "USER_CONFIRMED",
                "length_mm": ox,
                "width_mm": oy,
                "height_mm": height,
            },
            {
                "id": "mounting_holes",
                "operation": "HOLE_PATTERN",
                "depends_on": ["plate"],
                "diameter_mm": d,
                "positions_xy_mm": points,
                "depth_mode": "THROUGH",
            },
        ]
        ir = {
            "schema_version": 1,
            "units": "mm",
            "frame_id": "PART_LOCAL",
            "template": template,
            "features": features,
            "result_feature_id": "mounting_holes",
            "parameters": {**g, "mounting_points": points},
            "source_scan_coverage": "UNKNOWN",
        }
        (out / "design.cad.json").write_text(
            json.dumps(ir, indent=2, sort_keys=True, allow_nan=False) + "\n"
        )
        source = """import cadquery as cq
plate_length={ox!r}; plate_width={oy!r}; height={height!r}
center_x={cx!r}; center_y={cy!r}; base_z={base_z!r}
hole_diameter={d!r}; points={mount!r}
model=cq.Workplane('XY').box(plate_length,plate_width,height,centered=(True,True,False)).translate((center_x,center_y,base_z))
holes=cq.Workplane('XY').pushPoints(points).circle(hole_diameter/2).extrude(height+2).translate((0,0,base_z-1))
model=model.cut(holes)
""".format(
            ox=ox,
            oy=oy,
            height=height,
            cx=cx,
            cy=cy,
            base_z=base_z,
            d=d,
            mount=[(p["x_mm"], p["y_mm"]) for p in points],
        )
        (out / "guard.py").write_text(source)
    else:
        ox = g["outer_length_mm"]
        oy = g["outer_width_mm"]
        ix = g["inner_length_mm"]
        iy = g["inner_width_mm"]
        height = g["guard_height_mm"]
        cx = g["center_x_mm"]
        cy = g["center_y_mm"]
        base_z = g["base_z_mm"]
        d = g["hole_diameter_mm"]
        body = (
            cq.Workplane("XY")
            .rect(ox, oy)
            .rect(ix, iy)
            .extrude(height)
            .translate((cx, cy, base_z))
        )
        cutter = (
            cq.Workplane("XY")
            .pushPoints([(p["x_mm"], p["y_mm"]) for p in points])
            .circle(d / 2)
            .extrude(height + 2)
            .translate((0, 0, base_z - 1))
        )
        body = body.cut(cutter)
        shape = cast(cq.Shape, body.val())
        expected = ((ox * oy) - (ix * iy) - 4 * math.pi * (d / 2) ** 2) * height
        if (
            not shape.isValid()
            or len(shape.Solids()) != 1
            or abs(shape.Volume() - expected) > max(1e-5, expected * 1e-7)
        ):
            raise DesignError("INVALID_GUARD_BREP_OR_VOLUME")
        cq.exporters.export(body, str(out / "guard.step"))
        cq.exporters.export(body, str(out / "guard.stl"))
        imported = cast(cq.Shape, cq.importers.importStep(str(out / "guard.step")).val())
        if (
            not imported.isValid()
            or len(imported.Solids()) != 1
            or abs(imported.Volume() - expected) > max(1e-4, expected * 1e-6)
        ):
            raise DesignError("GUARD_STEP_REIMPORT_FAILED")
        features = [
            {
                "id": "frame",
                "operation": "EXTRUDED_RECTANGULAR_RING",
                "source": "USER_CONFIRMED",
                "outer_length_mm": ox,
                "outer_width_mm": oy,
                "inner_length_mm": ix,
                "inner_width_mm": iy,
                "height_mm": height,
            },
            {
                "id": "mounting_holes",
                "operation": "HOLE_PATTERN",
                "depends_on": ["frame"],
                "diameter_mm": d,
                "positions_xy_mm": points,
                "depth_mode": "THROUGH",
            },
        ]
        ir = {
            "schema_version": 1,
            "units": "mm",
            "frame_id": "PART_LOCAL",
            "template": plan["template"],
            "features": features,
            "result_feature_id": "mounting_holes",
            "parameters": {**g, "mounting_points": points},
            "source_scan_coverage": "UNKNOWN",
        }
        (out / "design.cad.json").write_text(
            json.dumps(ir, indent=2, sort_keys=True, allow_nan=False) + "\n"
        )
        source = """import cadquery as cq
outer_length={ox!r}; outer_width={oy!r}; inner_length={ix!r}; inner_width={iy!r}
height={height!r}; center_x={cx!r}; center_y={cy!r}; base_z={base_z!r}
hole_diameter={d!r}; points={mount!r}
model=cq.Workplane('XY').rect(outer_length,outer_width).rect(inner_length,inner_width).extrude(height).translate((center_x,center_y,base_z))
holes=cq.Workplane('XY').pushPoints(points).circle(hole_diameter/2).extrude(height+2).translate((0,0,base_z-1))
model=model.cut(holes)
""".format(
            ox=ox,
            oy=oy,
            ix=ix,
            iy=iy,
            height=height,
            cx=cx,
            cy=cy,
            base_z=base_z,
            d=d,
            mount=[(p["x_mm"], p["y_mm"]) for p in points],
        )
        (out / "guard.py").write_text(source)
    result = {
        "status": "UNKNOWN_DUE_TO_INCOMPLETE_SCAN",
        "brep_valid": True,
        "solid_count": 1,
        "step_reimport": True,
        "expected_volume_mm3": expected,
        "step_volume_mm3": float(imported.Volume()),
        "assembly_sweep": plan.get("assembly_sweep", {}),
        "reference_coverage": "UNKNOWN",
        "not_metrological_certification": True,
        "warnings": [
            "NO_INDEPENDENT_VISIBILITY_MAP",
            "MOUNTING_POSITIONS_USER_CONFIRMED_NOT_SCAN_INFERRED",
        ],
    }
    (out / "collision_report.json").write_text(
        json.dumps(result, indent=2, sort_keys=True, allow_nan=False) + "\n"
    )
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        result = build(json.loads(args.input.read_text(encoding="utf8")), args.output)
    except (DesignError, ValueError, KeyError, TypeError, OSError) as exc:
        print(json.dumps({"status": "REFUSED", "reason": str(exc)}))
        return 2
    print(json.dumps({"status": "BUILT", "validation_status": result["status"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
