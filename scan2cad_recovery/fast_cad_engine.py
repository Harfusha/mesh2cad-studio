"""CAD B-Rep feature cutting with AABB pruning and explicit operation receipts."""

from __future__ import annotations

from typing import Any

import cadquery as cq


def aabb_intersects(
    box_a: tuple[float, float, float, float, float, float],
    box_b: tuple[float, float, float, float, float, float],
) -> bool:
    """Tests if two axis-aligned bounding boxes intersect: (xmin, ymin, zmin, xmax, ymax, zmax)."""
    return (
        box_a[0] <= box_b[3]
        and box_a[3] >= box_b[0]
        and box_a[1] <= box_b[4]
        and box_a[4] >= box_b[1]
        and box_a[2] <= box_b[5]
        and box_a[5] >= box_b[2]
    )


def extract_shape_aabb(
    shape: cq.Shape,
) -> tuple[float, float, float, float, float, float]:
    """Extracts bounding box coordinates (xmin, ymin, zmin, xmax, ymax, zmax) from CadQuery shape."""
    bb = shape.BoundingBox()
    return (
        float(bb.xmin),
        float(bb.ymin),
        float(bb.zmin),
        float(bb.xmax),
        float(bb.ymax),
        float(bb.zmax),
    )


def make_cylinder_primitive(
    radius: float, height: float, origin: tuple[float, float, float] = (0, 0, 0)
) -> cq.Solid:
    """Creates a cylinder solid directly at specified origin."""
    return cq.Solid.makeCylinder(radius, height, cq.Vector(*origin), cq.Vector(0, 0, 1))


def make_box_primitive(
    length: float,
    width: float,
    thickness: float,
    origin: tuple[float, float, float] = (0, 0, 0),
) -> cq.Solid:
    """Creates a box solid centered on XY at specified origin."""
    return cq.Solid.makeBox(
        length,
        width,
        thickness,
        cq.Vector(origin[0] - length / 2.0, origin[1] - width / 2.0, origin[2]),
    )


def build_compound_features_fast(
    base_solid: cq.Solid,
    cut_tools: list[dict[str, Any]],
    prune_non_intersecting: bool = True,
) -> dict[str, Any]:
    """Applies multiple cut features to base solid with AABB pre-filtering.

    Args:
        base_solid: Initial target CAD solid.
        cut_tools: List of tool specs (e.g. {"id": "hole_1", "type": "CYLINDER", "radius": 4, "height": 20, "origin": [10, 20, -2]}).
        prune_non_intersecting: Whether tools outside base bounding box are skipped.

    Returns:
        Dict with "solid", "applied_count", "pruned_count", "volume", "valid".
    """
    if not base_solid.isValid():
        raise ValueError("INVALID_BASE_SOLID")

    base_bb = extract_shape_aabb(base_solid)
    applied_count = 0
    pruned_count = 0

    current: cq.Shape = base_solid

    feature_results: list[dict[str, Any]] = []
    failed_count = 0
    for index, tool_spec in enumerate(cut_tools):
        feature_id = str(tool_spec.get("id", f"feature-{index}"))
        receipt: dict[str, Any] = {"id": feature_id}
        try:
            tool_type = str(tool_spec.get("type", "")).upper()
            origin = tuple(tool_spec.get("origin", (0.0, 0.0, 0.0)))
            if tool_type == "CYLINDER":
                tool_solid = make_cylinder_primitive(
                    float(tool_spec.get("radius", 5.0)), float(tool_spec.get("height", 30.0)), origin
                )
            elif tool_type == "BOX":
                tool_solid = make_box_primitive(
                    float(tool_spec.get("length", 10.0)), float(tool_spec.get("width", 10.0)),
                    float(tool_spec.get("thickness", 30.0)), origin
                )
            else:
                raise ValueError(f"UNSUPPORTED_CUT_FEATURE: {tool_type}")

            if prune_non_intersecting and not aabb_intersects(base_bb, extract_shape_aabb(tool_solid)):
                pruned_count += 1
                receipt["status"] = "PRUNED"
            else:
                before = float(current.Volume())
                cut_result = current.cut(tool_solid)
                if not cut_result.isValid() or not cut_result.Solids():
                    raise ValueError("INVALID_CUT_RESULT")
                after = float(cut_result.Volume())
                if after >= before:
                    raise ValueError("CUT_REMOVED_NO_VOLUME")
                current = cut_result
                applied_count += 1
                receipt.update(status="APPLIED", removed_volume_mm3=before - after)
        except Exception as exc:
            failed_count += 1
            receipt.update(status="FAILED", reason=str(exc))
        feature_results.append(receipt)

    geometry_valid = bool(current.isValid()) and bool(current.Solids())
    return {
        "solid": current,
        "applied_count": applied_count,
        "pruned_count": pruned_count,
        "failed_count": failed_count,
        "feature_results": feature_results,
        "final_volume_mm3": round(current.Volume(), 4),
        "geometry_valid": geometry_valid,
        "valid": geometry_valid and failed_count == 0,
    }
