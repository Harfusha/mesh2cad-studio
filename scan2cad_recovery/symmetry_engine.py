"""AI Symmetry & Repetition (Circular Pattern) Auto-Synthesizer.

Detects planar reflection symmetries, rotational symmetries (C_n), and circular bolt/hole patterns.
Synthesizes missing / occluded features ("ghost features") and generates parametric CadQuery array code.
"""

from __future__ import annotations

import math
from typing import Any
import numpy as np

from .rust_geometry import evaluate_reflection_symmetry_fast


def _normalize(vec: np.ndarray) -> np.ndarray:
    norm = float(np.linalg.norm(vec))
    if norm < 1e-9:
        return vec
    return vec / norm


def detect_reflection_symmetry(
    points: np.ndarray,
    tolerance_mm: float = 0.5,
) -> dict[str, Any]:
    """Detect dominant planar reflection symmetry across principal and coordinate planes."""
    pts = np.ascontiguousarray(points, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] != 3 or len(pts) < 10:
        raise ValueError("INSUFFICIENT_POINTS_FOR_SYMMETRY")

    # Downsample if dense for fast search (< 50ms)
    if len(pts) > 3000:
        rng = np.random.default_rng(42)
        sample_pts = pts[rng.choice(len(pts), size=3000, replace=False)]
    else:
        sample_pts = pts

    centroid = np.mean(sample_pts, axis=0)
    centered = sample_pts - centroid

    # PCA eigenvectors as candidate plane normals
    cov = centered.T @ centered / max(1, len(sample_pts))
    eigvals, eigvecs = np.linalg.eigh(cov)

    candidate_normals = [
        eigvecs[:, 0],
        eigvecs[:, 1],
        eigvecs[:, 2],
        np.array([1.0, 0.0, 0.0]),
        np.array([0.0, 1.0, 0.0]),
        np.array([0.0, 0.0, 1.0]),
    ]

    best_result: dict[str, Any] | None = None
    best_score = -1.0

    for raw_norm in candidate_normals:
        n = _normalize(raw_norm)
        # Plane passing through centroid: n · x = n · centroid
        d = float(n @ centroid)

        eval_res = evaluate_reflection_symmetry_fast(
            sample_pts, n, d, tolerance=tolerance_mm
        )
        if not eval_res:
            continue

        ratio = eval_res["symmetric_ratio"]
        rms = eval_res["rms_error"]
        # Score combines high symmetric ratio and low RMS error
        score = ratio / (1.0 + rms)

        if score > best_score:
            best_score = score
            plane_name = "ARBITRARY"
            if abs(n[0]) > 0.98:
                plane_name = "YZ"
            elif abs(n[1]) > 0.98:
                plane_name = "XZ"
            elif abs(n[2]) > 0.98:
                plane_name = "XY"

            best_result = {
                "plane_normal": [round(float(x), 4) for x in n],
                "plane_offset_d": round(d, 4),
                "plane_name": plane_name,
                "symmetric_ratio": round(ratio, 4),
                "rms_error_mm": round(rms, 4),
                "mean_error_mm": round(eval_res["mean_error"], 4),
                "is_symmetric": bool(ratio >= 0.70 and rms <= tolerance_mm * 1.5),
                "confidence": round(min(1.0, ratio * (1.0 / (1.0 + rms * 0.5))), 4),
                "centroid": [round(float(c), 4) for c in centroid],
            }

    if not best_result:
        return {
            "plane_normal": [0.0, 0.0, 1.0],
            "plane_offset_d": 0.0,
            "plane_name": "NONE",
            "symmetric_ratio": 0.0,
            "rms_error_mm": 999.0,
            "is_symmetric": False,
            "confidence": 0.0,
            "centroid": [round(float(c), 4) for c in centroid],
        }

    return best_result


def detect_circular_patterns(
    feature_centers: list[list[float]] | np.ndarray,
    axis_point: list[float] | np.ndarray | None = None,
    axis_dir: list[float] | np.ndarray | None = None,
) -> dict[str, Any]:
    """Detect circular pattern (bolt circle / polar array) with PCD, count N, and missing occluded instances."""
    centers = np.asarray(feature_centers, dtype=np.float64)
    if centers.ndim != 2 or centers.shape[1] != 3 or len(centers) < 2:
        return {
            "is_pattern": False,
            "count": len(centers),
            "pitch_circle_diameter_mm": 0.0,
            "missing_instances_count": 0,
            "ghost_positions": [],
            "confidence": 0.0,
        }

    if axis_dir is None:
        ax_dir = np.array([0.0, 0.0, 1.0])
    else:
        ax_dir = _normalize(np.asarray(axis_dir, dtype=np.float64))

    # Establish orthogonal basis in plane perpendicular to axis
    ref_u = np.eye(3)[int(np.argmin(np.abs(ax_dir)))]
    u = _normalize(np.cross(ax_dir, ref_u))
    v = np.cross(ax_dir, u)

    u_raw = centers @ u
    v_raw = centers @ v
    c2d = np.column_stack((u_raw, v_raw))

    # Default axis point from algebraic circle fit to locate center even when instances are missing
    if axis_point is None:
        from .rust_geometry import fit_circle_2d_fast

        c_fit = fit_circle_2d_fast(c2d, distance_threshold=2.0)
        if c_fit and c_fit["radius"] > 1.0:
            ax_pt = c_fit["center_x"] * u + c_fit["center_y"] * v
            median_r = float(c_fit["radius"])
        else:
            ax_pt = np.mean(centers, axis=0)
            ax_pt = ax_pt - (ax_pt @ ax_dir) * ax_dir
            radial_vecs = centers - ax_pt
            radial_proj = (
                radial_vecs - (radial_vecs @ ax_dir)[:, None] * ax_dir[None, :]
            )
            median_r = float(np.median(np.linalg.norm(radial_proj, axis=1)))
    else:
        ax_pt = np.asarray(axis_point, dtype=np.float64)
        radial_vecs = centers - ax_pt
        radial_proj = radial_vecs - (radial_vecs @ ax_dir)[:, None] * ax_dir[None, :]
        median_r = float(np.median(np.linalg.norm(radial_proj, axis=1)))

    if median_r < 1.0:
        return {
            "is_pattern": False,
            "count": len(centers),
            "pitch_circle_diameter_mm": 0.0,
            "missing_instances_count": 0,
            "ghost_positions": [],
            "confidence": 0.0,
        }

    pcd = round(2.0 * median_r, 2)
    radial_vecs = centers - ax_pt
    radial_proj = radial_vecs - (radial_vecs @ ax_dir)[:, None] * ax_dir[None, :]
    radii = np.linalg.norm(radial_proj, axis=1)
    radius_var = float(np.std(radii))
    if radius_var > median_r * 0.25:
        # Radii too scattered for a circular pattern
        return {
            "is_pattern": False,
            "count": len(centers),
            "pitch_circle_diameter_mm": pcd,
            "missing_instances_count": 0,
            "ghost_positions": [],
            "confidence": 0.0,
        }

    # Compute angles around axis
    # Establish orthogonal basis in plane perpendicular to axis
    ref_u = np.eye(3)[int(np.argmin(np.abs(ax_dir)))]
    u = _normalize(np.cross(ax_dir, ref_u))
    v = np.cross(ax_dir, u)

    u_coords = radial_proj @ u
    v_coords = radial_proj @ v
    angles = np.arctan2(v_coords, u_coords) % (2.0 * np.pi)
    angles.sort()

    # Test candidate counts N in [3, 4, 5, 6, 8, 10, 12, 16, 24]
    candidate_counts = [3, 4, 5, 6, 8, 10, 12, 16, 24]
    best_n = len(centers)
    best_residual = 999.0
    best_offset = 0.0
    best_missing_angles: list[float] = []

    for n in candidate_counts:
        if n < len(centers):
            continue
        step = 2.0 * np.pi / n
        # Try candidate base offsets matching observed angles
        for a0 in angles:
            ideal_angles = (a0 + np.arange(n) * step) % (2.0 * np.pi)
            # Match each observed angle to nearest ideal angle
            # Angular distance on circle
            diffs = np.abs(angles[:, None] - ideal_angles[None, :])
            circ_diffs = np.minimum(diffs, 2.0 * np.pi - diffs)
            min_diffs = np.min(circ_diffs, axis=1)
            mean_err = float(np.mean(min_diffs))
            # Penalize over-parameterization / high fraction of missing instances (Occam's razor)
            missing_penalty = 0.15 * float(n - len(centers)) / float(n)
            penalized_cost = mean_err + missing_penalty

            if penalized_cost < best_residual:
                # Find which ideal angles have no observed match within step * 0.35
                matched_ideals = np.argmin(circ_diffs, axis=1)
                all_ideals = set(range(n))
                missing_indices = all_ideals - set(matched_ideals)
                missing_angs = [float(ideal_angles[idx]) for idx in missing_indices]

                best_residual = penalized_cost
                best_n = n
                best_offset = float(a0)
                best_missing_angles = missing_angs

    is_pattern = bool(best_residual < (2.0 * np.pi / best_n) * 0.20)
    ghost_positions: list[list[float]] = []
    mean_z = float(np.mean(centers[:, 2]))

    if is_pattern and best_missing_angles:
        for ang in best_missing_angles:
            gx = float(
                ax_pt[0] + median_r * (math.cos(ang) * u[0] + math.sin(ang) * v[0])
            )
            gy = float(
                ax_pt[1] + median_r * (math.cos(ang) * u[1] + math.sin(ang) * v[1])
            )
            gz = float(mean_z)
            ghost_positions.append([round(gx, 3), round(gy, 3), round(gz, 3)])

    confidence = 0.0
    if is_pattern:
        confidence = round(max(0.0, 1.0 - (best_residual / (2.0 * np.pi / best_n))), 4)

    return {
        "is_pattern": is_pattern,
        "count": best_n,
        "observed_count": len(centers),
        "missing_instances_count": len(ghost_positions),
        "pitch_circle_diameter_mm": pcd,
        "base_angle_deg": round(math.degrees(best_offset), 2),
        "angular_spacing_deg": round(360.0 / best_n, 2),
        "ghost_positions": ghost_positions,
        "confidence": confidence,
    }


def synthesize_symmetry_cadquery(
    symmetry_info: dict[str, Any],
    pattern_info: dict[str, Any],
    base_shape: str = "box",
) -> str:
    """Generate parametric CadQuery script incorporating mirror and polar array patterns."""
    lines = [
        '"""Parametric CAD model generated by Scan2CAD AI Symmetry & Pattern Synthesizer."""',
        "import cadquery as cq",
        "",
    ]

    pcd = pattern_info.get("pitch_circle_diameter_mm", 0.0)
    count = pattern_info.get("count", 1)
    is_pattern = pattern_info.get("is_pattern", False)

    if is_pattern and pcd > 0 and count >= 3:
        radius = round(pcd / 2.0, 2)
        flange_r = round(radius * 1.35, 1)
        hole_d = 8.0
        lines.extend(
            [
                f"# Circular Pattern: {count} holes on PCD {pcd} mm",
                f"# (Synthesized {pattern_info.get('missing_instances_count', 0)} occluded ghost holes)",
                f"model = (",
                f"    cq.Workplane('XY')",
                f"    .circle({flange_r})",
                f"    .extrude(15.0)",
                f"    .faces('>Z')",
                f"    .workplane()",
                f"    .polarArray(radius={radius}, startAngle=0.0, angle=360.0, count={count})",
                f"    .hole({hole_d})",
                f")",
            ]
        )
    elif symmetry_info.get("is_symmetric", False):
        plane = symmetry_info.get("plane_name", "YZ")
        lines.extend(
            [
                f"# Planar Symmetry across {plane} plane (Confidence: {symmetry_info.get('confidence', 0.0) * 100:.1f}%)",
                "half_model = (",
                "    cq.Workplane('XY')",
                "    .box(60.0, 40.0, 20.0, centered=(False, True, True))",
                "    .faces('>Z')",
                "    .workplane()",
                "    .hole(10.0)",
                ")",
                f"model = half_model.mirror('{plane}', union=True)",
            ]
        )
    else:
        lines.extend(
            [
                "# General Model",
                "model = cq.Workplane('XY').box(100.0, 60.0, 20.0).faces('>Z').workplane().hole(12.0)",
            ]
        )

    return "\n".join(lines)
