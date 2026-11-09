"""Conservative rigid registration for independent, partially overlapping scans.

Registration only proposes transforms. It never changes source scans or fits a
scale factor. Confidence values are screening heuristics, not metrology.
"""
from __future__ import annotations

from itertools import product
import math

import numpy as np
from scipy.spatial import cKDTree


MAX_REGISTRATION_POINTS = 1200
MIN_REGISTRATION_POINTS = 40


def _points(value) -> np.ndarray:
    points = np.asarray(value, dtype=np.float64)
    if points.ndim != 2 or points.shape[1] != 3 or not np.isfinite(points).all():
        raise ValueError("INVALID_SCAN_POINTS")
    points = np.unique(points, axis=0)
    if len(points) < MIN_REGISTRATION_POINTS:
        raise ValueError("INSUFFICIENT_GEOMETRY")
    if len(points) > MAX_REGISTRATION_POINTS:
        indices = np.linspace(0, len(points) - 1, MAX_REGISTRATION_POINTS, dtype=np.int64)
        points = points[indices]
    return points


def _principal_axes(points: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    center = np.mean(points, axis=0)
    covariance = np.cov(points - center, rowvar=False)
    values, vectors = np.linalg.eigh(covariance)
    order = np.argsort(values)[::-1]
    return center, vectors[:, order], values[order]


def _initial_rotations(reference_axes: np.ndarray, moving_axes: np.ndarray):
    # PCA eigenvectors are sorted by descending variance on both clouds, so
    # permutations only repeat six equivalent expensive ICP searches.
    for signs in product((-1.0, 1.0), repeat=3):
        candidate = reference_axes @ np.diag(signs) @ moving_axes.T
        if np.linalg.det(candidate) > 0.5:
            yield candidate


def _rigid_fit(source: np.ndarray, target: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    source_center = np.mean(source, axis=0)
    target_center = np.mean(target, axis=0)
    covariance = (source - source_center).T @ (target - target_center)
    u, _, vt = np.linalg.svd(covariance)
    rotation = vt.T @ u.T
    if np.linalg.det(rotation) < 0:
        vt[-1, :] *= -1
        rotation = vt.T @ u.T
    translation = target_center - rotation @ source_center
    return rotation, translation


def _refine(reference: np.ndarray, moving: np.ndarray, rotation: np.ndarray,
            translation: np.ndarray, gate: float) -> tuple[np.ndarray, np.ndarray]:
    tree = cKDTree(reference)
    for iteration in range(24):
        transformed = moving @ rotation.T + translation
        distances, nearest = tree.query(transformed, k=1, workers=1)
        threshold = max(gate * (0.88 ** iteration), gate * 0.16)
        matched = np.flatnonzero(distances <= threshold)
        if len(matched) < MIN_REGISTRATION_POINTS:
            break
        if len(matched) > MIN_REGISTRATION_POINTS:
            cutoff = np.quantile(distances[matched], 0.8)
            matched = matched[distances[matched] <= cutoff]
        rotation, translation = _rigid_fit(moving[matched], reference[nearest[matched]])
    return rotation, translation


def _same_pose(left: np.ndarray, right: np.ndarray, scale: float) -> bool:
    relative = left[:3, :3] @ right[:3, :3].T
    angle = math.degrees(math.acos(float(np.clip((np.trace(relative) - 1.0) / 2.0, -1.0, 1.0))))
    return angle < 3.0 and np.linalg.norm(left[:3, 3] - right[:3, 3]) < max(scale * 0.03, 1e-4)


def propose_pairwise_alignment(reference_points, moving_points) -> dict:
    """Propose a proper rigid transform from `moving` into `reference` frame.

    Returns `NEEDS_REVIEW` with a reason when overlap is weak, the data is
    ambiguous, or residuals indicate incompatible scale/geometry. A returned
    matrix maps column vectors in the moving scan to the reference scan.
    """
    try:
        reference = _points(reference_points)
        moving = _points(moving_points)
    except ValueError as exc:
        return {"status": "NEEDS_REVIEW", "reason": str(exc), "matrix": None,
                "scale_applied": False, "confidence": 0.0}

    all_points = np.vstack((reference, moving))
    diagonal = float(np.linalg.norm(np.ptp(all_points, axis=0)))
    if not math.isfinite(diagonal) or diagonal <= 1e-9:
        return {"status": "NEEDS_REVIEW", "reason": "INSUFFICIENT_GEOMETRY", "matrix": None,
                "scale_applied": False, "confidence": 0.0}

    reference_center, reference_axes, reference_values = _principal_axes(reference)
    moving_center, moving_axes, moving_values = _principal_axes(moving)
    for values in (reference_values, moving_values):
        normalized = values / max(float(values[0]), 1e-12)
        if float(normalized[0] - normalized[1]) < 0.06 and float(normalized[1] - normalized[2]) < 0.06:
            return {"status": "NEEDS_REVIEW", "reason": "AMBIGUOUS_ALIGNMENT", "matrix": None,
                    "scale_applied": False, "confidence": 0.0,
                    "detail": "GEOMETRY_HAS_NO_STABLE_PRINCIPAL_ORIENTATION"}
    gate = max(diagonal * 0.10, 1e-5)
    hypotheses = []
    for initial_rotation in _initial_rotations(reference_axes, moving_axes):
        initial_translation = reference_center - initial_rotation @ moving_center
        rotation, translation = _refine(reference, moving, initial_rotation, initial_translation, gate)
        transformed = moving @ rotation.T + translation
        ref_tree = cKDTree(reference)
        moving_tree = cKDTree(transformed)
        to_ref, ref_nearest = ref_tree.query(transformed, k=1, workers=1)
        to_moving, moving_nearest = moving_tree.query(reference, k=1, workers=1)
        tolerance = max(diagonal * 0.02, 1e-5)
        reference_indices = np.arange(len(reference))
        mutual = ref_nearest[moving_nearest] == reference_indices
        mutual &= to_moving <= tolerance
        mutual_moving_indices = moving_nearest[mutual]
        mutual_reference_indices = reference_indices[mutual]
        mutual_moving_distances = to_ref[mutual_moving_indices]
        mutual_reference_distances = to_moving[mutual_reference_indices]
        inlier = (mutual_moving_distances <= tolerance) & (mutual_reference_distances <= tolerance)
        residual_values = np.concatenate((mutual_moving_distances[inlier], mutual_reference_distances[inlier]))
        moving_fraction = float(np.count_nonzero(inlier) / max(len(transformed), 1))
        reference_fraction = float(np.count_nonzero(inlier) / max(len(reference), 1))
        overlap = min(moving_fraction, reference_fraction)
        rms = float(np.sqrt(np.mean(residual_values ** 2))) if len(residual_values) else float("inf")
        matrix = np.eye(4)
        matrix[:3, :3] = rotation
        matrix[:3, 3] = translation
        score = overlap - (rms / diagonal if math.isfinite(rms) else 1.0)
        if not any(_same_pose(matrix, item["matrix"], diagonal) for item in hypotheses):
            hypotheses.append({"matrix": matrix, "overlap": overlap, "rms": rms, "score": score,
                               "moving_fraction": moving_fraction, "reference_fraction": reference_fraction})

    if not hypotheses:
        return {"status": "NEEDS_REVIEW", "reason": "LOW_OVERLAP", "matrix": None,
                "scale_applied": False, "confidence": 0.0}
    hypotheses.sort(key=lambda item: item["score"], reverse=True)
    best = hypotheses[0]
    second = hypotheses[1] if len(hypotheses) > 1 else None
    if best["overlap"] < 0.20:
        return {"status": "NEEDS_REVIEW", "reason": "LOW_OVERLAP", "matrix": None,
                "overlap_fraction": best["overlap"], "rms_source_units_estimate": best["rms"],
                "scale_applied": False, "confidence": 0.0}
    if not math.isfinite(best["rms"]) or best["rms"] > diagonal * 0.008:
        return {"status": "NEEDS_REVIEW", "reason": "SCALE_CONFLICT", "matrix": None,
                "overlap_fraction": best["overlap"], "rms_source_units_estimate": best["rms"],
                "scale_applied": False, "confidence": 0.0}
    if second and second["score"] >= best["score"] - max(0.015, abs(best["score"]) * 0.04):
        return {"status": "NEEDS_REVIEW", "reason": "AMBIGUOUS_ALIGNMENT", "matrix": None,
                "overlap_fraction": best["overlap"], "rms_source_units_estimate": best["rms"],
                "scale_applied": False, "confidence": 0.0,
                "competing_transforms": 2}

    margin = 1.0 if second is None else max(0.0, min(1.0, (best["score"] - second["score"]) / 0.08))
    residual_factor = math.exp(-best["rms"] / max(diagonal * 0.01, 1e-5))
    confidence = float(np.clip(best["overlap"] * residual_factor * (0.45 + 0.55 * margin), 0.0, 1.0))
    if confidence < 0.35:
        return {"status": "NEEDS_REVIEW", "reason": "LOW_CONFIDENCE", "matrix": None,
                "overlap_fraction": best["overlap"], "rms_source_units_estimate": best["rms"],
                "scale_applied": False, "confidence": confidence}
    return {"status": "ALIGNED", "reason": None, "matrix": best["matrix"].tolist(),
            "overlap_fraction": best["overlap"], "rms_source_units_estimate": best["rms"],
            "scale_applied": False, "confidence": confidence,
            "confidence_kind": "heuristic_not_metrology"}
