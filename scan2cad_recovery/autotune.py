"""Candidate-bound dimensional tuning that preserves the plate CAD feature graph."""

from __future__ import annotations

import copy
import hashlib
import json
import math
from typing import Any

import numpy as np
import cadquery as cq
import trimesh

from .contracts import family_parameters_match

_PLATE_FEATURES = [
    {
        "id": "base",
        "operation": "EXTRUDED_RECTANGLE",
        "parameters": {"length": "length", "width": "width", "height": "thickness"},
    },
    {
        "id": "holes",
        "operation": "HOLE_PATTERN",
        "depends_on": ["base"],
        "target": "base",
        "parameters": {
            "diameter": "hole_diameter",
            "pitch_x": "pitch_x",
            "pitch_y": "pitch_y",
        },
        "depth_mode": "THROUGH",
    },
]


def _resolve_parameters(cad_ir: dict[str, Any]) -> dict[str, float]:
    if cad_ir.get("family") != "PLATE_FOUR_HOLES":
        raise ValueError("AUTOTUNE_FAMILY_UNSUPPORTED")
    if (
        cad_ir.get("units") != "mm"
        or cad_ir.get("frame_id") != "PART_LOCAL"
        or cad_ir.get("features") != _PLATE_FEATURES
        or cad_ir.get("result_feature_id") != "holes"
    ):
        raise ValueError("AUTOTUNE_FEATURE_GRAPH_UNSUPPORTED")
    raw = cad_ir.get("parameters")
    if not isinstance(raw, dict) or not family_parameters_match(
        "PLATE_FOUR_HOLES", raw, cad_ir=True
    ):
        raise ValueError("AUTOTUNE_PARAMETERS_INVALID")
    result: dict[str, float] = {}
    for key, value in raw.items():
        value = value.get("value") if isinstance(value, dict) else value
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError("AUTOTUNE_PARAMETERS_INVALID")
        number = float(value)
        if not math.isfinite(number) or not 0 < number <= 5000:
            raise ValueError("AUTOTUNE_PARAMETERS_INVALID")
        result[key] = number
    return result


def _hard_parameter_bounds(
    parameters: dict[str, float], constraints: list[dict[str, Any]]
) -> dict[str, tuple[float | None, float | None]]:
    bounds: dict[str, tuple[float | None, float | None]] = {
        key: (None, None) for key in parameters
    }
    for constraint in constraints:
        if not isinstance(constraint, dict) or constraint.get("type") != "HARD":
            raise ValueError("AUTOTUNE_CONSTRAINT_UNSUPPORTED")
        key = constraint.get("target")
        operator = constraint.get("operator")
        value = constraint.get("value")
        if key not in parameters or isinstance(value, bool) or value is None:
            raise ValueError("AUTOTUNE_CONSTRAINT_UNSUPPORTED")
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("AUTOTUNE_CONSTRAINT_UNSUPPORTED") from exc
        if not math.isfinite(number) or number <= 0:
            raise ValueError("AUTOTUNE_CONSTRAINT_UNSUPPORTED")
        lower, upper = bounds[key]
        if operator in ("=", "=="):
            if (
                lower is not None
                and lower != number
                or upper is not None
                and upper != number
            ):
                raise ValueError("AUTOTUNE_CONSTRAINT_CONFLICT")
            lower = upper = number
        elif operator == ">=":
            lower = number if lower is None else max(lower, number)
        elif operator == "<=":
            upper = number if upper is None else min(upper, number)
        else:
            raise ValueError("AUTOTUNE_CONSTRAINT_UNSUPPORTED")
        if lower is not None and upper is not None and lower > upper:
            raise ValueError("AUTOTUNE_CONSTRAINT_CONFLICT")
        bounds[key] = (lower, upper)
    for key, (lower, upper) in bounds.items():
        if (
            lower is not None
            and parameters[key] < lower
            or upper is not None
            and parameters[key] > upper
        ):
            raise ValueError("AUTOTUNE_PARENT_VIOLATES_CONSTRAINT")
    return bounds


def _candidate_mesh(cad_ir: dict[str, Any]) -> trimesh.Trimesh:
    from .cad_compiler import CadCompiler

    shape = CadCompiler(cad_ir).compile_geometry().val()
    if not isinstance(shape, cq.Shape):
        raise ValueError("AUTOTUNE_FEATURE_GRAPH_INVALID")
    solids = shape.Solids()
    cylinders = sum(face.geomType() == "CYLINDER" for face in shape.Faces())
    if not shape.isValid() or len(solids) != 1 or cylinders < 4:
        raise ValueError("AUTOTUNE_FEATURE_GRAPH_INVALID")
    vertices, faces = shape.tessellate(0.05, 0.1)
    if not vertices or not faces or len(faces) > 250_000:
        raise ValueError("AUTOTUNE_CAD_MESH_LIMIT")
    return trimesh.Trimesh(
        vertices=np.asarray([[point.x, point.y, point.z] for point in vertices]),
        faces=np.asarray(faces, dtype=np.int64),
        process=False,
    )


def _score(scan_points: np.ndarray, cad_ir: dict[str, Any]) -> float:
    from .heatmap_generator import HeatmapGenerator

    metrics = HeatmapGenerator(tolerance_band_mm=0.05).generate_heatmap(
        scan_points, _candidate_mesh(cad_ir)
    )
    score = float(metrics["rms_deviation_mm"])
    if not math.isfinite(score):
        raise ValueError("AUTOTUNE_SCORE_INVALID")
    return score


def autotune_candidate(
    cad_ir: dict[str, Any],
    scan_points: np.ndarray,
    *,
    constraints: list[dict[str, Any]] | None = None,
    grid_step_mm: float = 0.5,
    max_points: int = 4096,
) -> dict[str, Any]:
    """Return a reviewable dimensional proposal scored against the selected scan."""
    if not isinstance(cad_ir, dict) or not isinstance(cad_ir.get("features"), list):
        raise ValueError("AUTOTUNE_CAD_IR_INVALID")
    if (
        isinstance(grid_step_mm, bool)
        or not isinstance(grid_step_mm, (int, float))
        or not math.isfinite(float(grid_step_mm))
        or not 0.1 <= float(grid_step_mm) <= 2.0
        or isinstance(max_points, bool)
        or not isinstance(max_points, int)
        or not 32 <= max_points <= 4096
    ):
        raise ValueError("AUTOTUNE_LIMIT_INVALID")
    points = np.asarray(scan_points, dtype=np.float64)
    if (
        points.ndim != 2
        or points.shape[1] != 3
        or len(points) < 10
        or not np.isfinite(points).all()
    ):
        raise ValueError("INSUFFICIENT_SCAN_POINTS_FOR_AUTOTUNE")
    if len(points) > max_points:
        indices = np.linspace(0, len(points) - 1, max_points, dtype=np.int64)
        points = points[indices]

    parameters = _resolve_parameters(cad_ir)
    bounds = _hard_parameter_bounds(parameters, constraints or [])
    graph_digest = hashlib.sha256(
        json.dumps(
            cad_ir["features"], sort_keys=True, allow_nan=False, separators=(",", ":")
        ).encode()
    ).hexdigest()
    candidate = copy.deepcopy(cad_ir)

    def apply(values: dict[str, float]) -> dict[str, Any]:
        result = copy.deepcopy(candidate)
        for key, value in values.items():
            current = result["parameters"][key]
            if isinstance(current, dict):
                current["value"] = value
            else:
                result["parameters"][key] = value
        return result

    best = dict(parameters)
    initial_score = _score(points, apply(best))
    best_score = initial_score
    step = float(grid_step_mm)
    for key in sorted(parameters):
        original = parameters[key]
        maximum_delta = max(step, min(original * 0.05, 2.0 * step))
        low = max(original - maximum_delta, 0.1)
        high = original + maximum_delta
        lower, upper = bounds[key]
        if lower is not None:
            low = max(low, lower)
        if upper is not None:
            high = min(high, upper)
        for multiplier in (-2, -1, 1, 2):
            value = round(original + multiplier * step, 6)
            if not low <= value <= high:
                continue
            trial = dict(best)
            trial[key] = value
            try:
                score = _score(points, apply(trial))
            except ValueError as exc:
                if str(exc).startswith(
                    ("AUTOTUNE_FEATURE_GRAPH_INVALID", "CAD_", "FEATURE_")
                ):
                    continue
                raise
            if score + 1e-9 < best_score:
                best, best_score = trial, score

    if (
        graph_digest
        != hashlib.sha256(
            json.dumps(
                cad_ir["features"],
                sort_keys=True,
                allow_nan=False,
                separators=(",", ":"),
            ).encode()
        ).hexdigest()
    ):
        raise ValueError("AUTOTUNE_FEATURE_GRAPH_CHANGED")
    changed = {key: value for key, value in best.items() if value != parameters[key]}
    return {
        "status": "PROPOSAL" if changed else "NO_CHANGES",
        "family": "PLATE_FOUR_HOLES",
        "parameters": best,
        "changed_parameters": changed,
        "initial_rms_mm": initial_score,
        "proposed_rms_mm": best_score,
        "improvement_pct": max(
            0.0, 100.0 * (initial_score - best_score) / max(initial_score, 1e-9)
        ),
        "sample_count": len(points),
        "distance_kind": "EXACT_POINT_TO_TRIANGLE_UNSIGNED_ON_TESSELLATED_BREP",
        "cad_linear_deflection_mm": 0.05,
        "result_kind": "GEOMETRIC_DISTANCE_ESTIMATE",
        "calibrated": False,
        "certified": False,
        "feature_graph_sha256": graph_digest,
        "user_confirmation_required": True,
    }
