"""Conservative scan-cleaning proposals.

These functions only return previews. They never mutate an input scan or create
CAD; callers must show the proposal and obtain explicit confirmation first.
"""

from __future__ import annotations

from collections import defaultdict
import logging
import math
from typing import Any, cast

import numpy as np
from numpy.typing import ArrayLike, NDArray
from scipy.spatial import cKDTree  # type: ignore[import-untyped]
from . import rust_geometry
from .mesh_quality_budget import FaceBudgetExhausted
from .scan_units import normalize_scan_points

logger = logging.getLogger(__name__)


class MeshSectionValidationError(ValueError):
    def __init__(self, checks: list[dict[str, Any]]) -> None:
        self.section_checks = checks
        self.best_effort: dict[str, Any] | None = None
        super().__init__("SIMPLIFICATION_SECTION_VALIDATION_FAILED")


def _points(value: ArrayLike, name: str, minimum: int = 6) -> NDArray[np.float64]:
    result = np.asarray(value, dtype=np.float64)
    if result.ndim != 2 or result.shape[1] != 3 or len(result) < minimum:
        raise ValueError(f"{name.upper()}_POINTS_INVALID")
    if not np.isfinite(result).all():
        raise ValueError(f"{name.upper()}_POINTS_NONFINITE")
    return result


def _unit(value: ArrayLike, name: str) -> NDArray[np.float64]:
    vector = np.asarray(value, dtype=np.float64)
    if vector.shape != (3,) or not np.isfinite(vector).all():
        raise ValueError(f"{name.upper()}_INVALID")
    length = float(np.linalg.norm(vector))
    if length < 1e-10:
        raise ValueError(f"{name.upper()}_INVALID")
    return vector / length


def _deterministic_sample(points: np.ndarray, limit: int = 1200) -> np.ndarray:
    if len(points) <= limit:
        return points
    return points[np.linspace(0, len(points) - 1, limit, dtype=np.int64)]


def _nearest(
    query: NDArray[np.float64], target: NDArray[np.float64], chunk: int = 128
) -> tuple[NDArray[np.float64], NDArray[np.int64]]:
    if len(target) == 0:
        raise ValueError("NEAREST_TARGET_EMPTY")
    distances, indices = cKDTree(target).query(query, k=1, workers=1)
    return np.asarray(distances, dtype=np.float64), np.asarray(indices, dtype=np.int64)


def propose_statistical_outlier_removal(
    points: ArrayLike,
    *,
    nb_neighbors: int = 20,
    std_ratio: float = 2.0,
    protected_mask: ArrayLike | None = None,
    max_removed_fraction: float = 0.2,
) -> dict[str, Any]:
    """Return review-only statistical outliers; never edit the source cloud."""
    source = _points(points, "scan")
    try:
        valid_ratio = (
            not isinstance(std_ratio, bool)
            and math.isfinite(float(std_ratio))
            and float(std_ratio) >= 0
        )
        valid_fraction = (
            not isinstance(max_removed_fraction, bool)
            and math.isfinite(float(max_removed_fraction))
            and 0 < float(max_removed_fraction) <= 0.2
        )
    except (TypeError, ValueError, OverflowError):
        valid_ratio = valid_fraction = False
    if (
        isinstance(nb_neighbors, bool)
        or not isinstance(nb_neighbors, (int, np.integer))
        or not valid_ratio
        or not valid_fraction
        or nb_neighbors < 2
        or nb_neighbors >= len(source)
    ):
        raise ValueError("OUTLIER_FILTER_PARAMETERS_INVALID")
    if protected_mask is None:
        protected = np.zeros(len(source), dtype=bool)
    else:
        try:
            protected = np.asarray(protected_mask)
        except (TypeError, ValueError) as exc:
            raise ValueError("OUTLIER_FILTER_PROTECTED_MASK_INVALID") from exc
        if protected.dtype != np.bool_ or protected.shape != (len(source),):
            raise ValueError("OUTLIER_FILTER_PROTECTED_MASK_INVALID")

    tree = cKDTree(source)
    local_mean = np.empty(len(source), dtype=np.float64)
    nearest_distance = np.empty(len(source), dtype=np.float64)
    linearity = np.full(len(source), np.inf, dtype=np.float64)
    planarity = np.full(len(source), np.inf, dtype=np.float64)
    support_offset = np.full(len(source), np.inf, dtype=np.float64)
    chunk_size = 4096
    for start in range(0, len(source), chunk_size):
        stop = min(len(source), start + chunk_size)
        distances, indices = tree.query(
            source[start:stop], k=nb_neighbors + 1, workers=1
        )
        local_mean[start:stop] = np.asarray(distances[:, 1:], dtype=np.float64).mean(
            axis=1
        )
        nearest_distance[start:stop] = distances[:, 1]
        support_count = min(6, int(nb_neighbors))
        if support_count >= 4:
            support = source[indices[:, 1 : support_count + 1]]
            centered = support - support.mean(axis=1, keepdims=True)
            covariance = np.einsum("nki,nkj->nij", centered, centered) / support_count
            eigenvalues = np.linalg.eigvalsh(covariance)
            linearity[start:stop] = eigenvalues[:, 1] / np.maximum(
                eigenvalues[:, 2], 1e-24
            )
            planarity[start:stop] = eigenvalues[:, 0] / np.maximum(
                eigenvalues[:, 1], 1e-24
            )
            spread = np.sqrt(np.maximum(eigenvalues.sum(axis=1), 1e-24))
            support_offset[start:stop] = (
                np.linalg.norm(source[start:stop] - support.mean(axis=1), axis=1)
                / spread
            )
    # shortcut: local PCA sees line/plane neighborhoods only, upgrade with mesh-aware support for sparse partial scans.
    thin_feature = ((linearity <= 0.05) | (planarity <= 0.05)) & (support_offset <= 2.5)
    thin_feature_count = int(np.count_nonzero(thin_feature & ~protected))
    mean_distance = float(local_mean.mean())
    std_distance = float(local_mean.std())
    threshold = mean_distance + float(std_ratio) * std_distance
    proposed = (local_mean > threshold) & ~protected & ~thin_feature
    removed = np.flatnonzero(proposed)
    removed_fraction = len(removed) / len(source)
    if removed_fraction > float(max_removed_fraction):
        return {
            "status": "NEEDS_REVIEW",
            "reason": "REMOVAL_MASK_TOO_LARGE",
            "candidate_created": False,
            "source_unchanged": True,
            "removed_indices": [],
            "removed_count": len(removed),
            "removed_fraction": removed_fraction,
            "threshold": threshold,
            "thin_feature_protected_count": thin_feature_count,
        }
    if not len(removed):
        return {
            "status": "NEEDS_REVIEW",
            "reason": "NO_OUTLIERS_DETECTED",
            "candidate_created": False,
            "source_unchanged": True,
            "removed_indices": [],
            "removed_count": 0,
            "removed_fraction": 0.0,
            "threshold": threshold,
            "thin_feature_protected_count": thin_feature_count,
        }
    preview_indices = removed
    if len(preview_indices) > 256:
        preview_indices = preview_indices[
            np.linspace(0, len(preview_indices) - 1, 256, dtype=np.int64)
        ]
    retained_preview = source[~proposed]
    if len(retained_preview) > 1200:
        retained_preview = retained_preview[
            np.linspace(0, len(retained_preview) - 1, 1200, dtype=np.int64)
        ]
    return {
        "status": "REVIEW_REQUIRED",
        "reason": "USER_CONFIRMATION_REQUIRED",
        "candidate_created": False,
        "source_unchanged": True,
        "removed_indices": removed.tolist(),
        "removed_count": len(removed),
        "removed_fraction": removed_fraction,
        "removed_preview": source[preview_indices].tolist(),
        "display_points": retained_preview.tolist(),
        "protected_count": int(np.count_nonzero(protected)),
        "threshold": threshold,
        "thin_feature_protected_count": thin_feature_count,
        "mean_neighbor_distance": mean_distance,
        "std_neighbor_distance": std_distance,
        "neighbor_count": int(nb_neighbors),
    }


def _rigid_fit(source: np.ndarray, target: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    a = source.mean(axis=0)
    b = target.mean(axis=0)
    u, _, vt = np.linalg.svd((source - a).T @ (target - b))
    correction = np.eye(3)
    correction[2, 2] = np.linalg.det(u @ vt)
    rotation = u @ correction @ vt
    return rotation, b - a @ rotation


def _icp(
    source: NDArray[np.float64],
    target: NDArray[np.float64],
    initial: tuple[NDArray[np.float64], NDArray[np.float64]] | None = None,
) -> tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.float64]]:
    moving = _deterministic_sample(source)
    fixed = target
    fixed_tree = cKDTree(fixed)
    rotation, translation = (
        initial
        if initial is not None
        else (np.eye(3), target.mean(axis=0) - source.mean(axis=0))
    )
    moving = moving @ rotation + translation
    for _ in range(20):
        _, nearest = fixed_tree.query(moving, k=1, workers=1)
        fitted_rotation, fitted_translation = _rigid_fit(moving, fixed[nearest])
        updated = moving @ fitted_rotation + fitted_translation
        shift = float(np.mean(np.linalg.norm(updated - moving, axis=1)))
        rotation = rotation @ fitted_rotation
        translation = translation @ fitted_rotation + fitted_translation
        moving = updated
        if shift < 1e-6:
            break
    errors, _ = fixed_tree.query(moving, k=1, workers=1)
    return rotation, translation, errors


def _global_fixture_alignment(
    source: NDArray[np.float64], target: NDArray[np.float64], tolerance: float
) -> tuple[tuple[NDArray[np.float64], NDArray[np.float64]] | None, bool]:
    """Find supported rigid matches from local distance signatures, without scaling."""
    k = min(7, len(source), len(target))
    if k < 4:
        return None, False
    source_tree, target_tree = cKDTree(source), cKDTree(target)
    src_desc = source_tree.query(source, k=k, workers=1)[0][:, 1:]
    dst_desc = target_tree.query(target, k=k, workers=1)[0][:, 1:]
    sample_idx = np.linspace(0, len(source) - 1, min(len(source), 1200), dtype=np.int64)
    sample = source[sample_idx]
    matches = cKDTree(dst_desc).query(
        src_desc[sample_idx], k=min(3, len(target)), workers=1
    )[1]
    matches = np.asarray(matches).reshape(len(sample), -1)
    rng = np.random.default_rng(4917)
    source_triplets = np.empty((1024, 3), dtype=np.int32)
    target_triplets = np.empty_like(source_triplets)
    for attempt in range(len(source_triplets)):
        chosen = rng.choice(len(sample), 3, replace=False)
        source_triplets[attempt] = chosen
        target_triplets[attempt] = matches[
            chosen, rng.integers(0, matches.shape[1], size=3)
        ]
    rust_candidates = rust_geometry.fixture_alignment_candidate_indices_rust(
        sample, target, source_triplets, target_triplets, tolerance
    )
    candidate_indices = range(len(source_triplets)) if rust_candidates is None else rust_candidates
    candidates: list[
        tuple[
            float,
            NDArray[np.float64],
            NDArray[np.float64],
            NDArray[np.float64],
        ]
    ] = []
    for attempt in candidate_indices:
        chosen = source_triplets[attempt]
        dest = target_triplets[attempt]
        src3, dst3 = sample[chosen], target[dest]
        if rust_candidates is None:
            if len(set(map(int, dest))) != 3:
                continue
            source_lengths = np.linalg.norm(src3[:, None] - src3[None, :], axis=2)
            target_lengths = np.linalg.norm(dst3[:, None] - dst3[None, :], axis=2)
            if np.max(np.abs(source_lengths - target_lengths)) > tolerance * 3:
                continue
        rotation, translation = _rigid_fit(src3, dst3)
        aligned = sample @ rotation + translation
        distances = target_tree.query(aligned, k=1, workers=1)[0]
        score = float(np.mean(distances <= tolerance * 2))
        if score < 0.8:
            continue
        center = aligned.mean(axis=0)
        if not any(
            np.linalg.norm(center - item[1]) <= tolerance * 5 for item in candidates
        ):
            candidates.append((score, center, rotation, translation))
        else:
            i = min(
                range(len(candidates)),
                key=lambda n: np.linalg.norm(center - candidates[n][1]),
            )
            if score > candidates[i][0]:
                candidates[i] = (score, center, rotation, translation)
    candidates.sort(key=lambda item: item[0], reverse=True)
    if not candidates:
        return None, False
    if len(candidates) > 1 and candidates[1][0] >= candidates[0][0] - 0.02:
        return None, True
    return (candidates[0][2], candidates[0][3]), False


def _region_bounds(points: NDArray[np.float64]) -> dict[str, Any]:
    low = points.min(axis=0)
    high = points.max(axis=0)
    return {
        "min": low.tolist(),
        "max": high.tolist(),
        "meaning": "Odhad zakrytého prostoru; obsah není znám.",
    }


def propose_fixture_removal(
    part_points: ArrayLike,
    fixture_points: ArrayLike,
    *,
    part_scale: float,
    fixture_scale: float,
    excluded_regions: Any = None,
    part_source_unit: str | None = None,
    fixture_source_unit: str | None = None,
    part_uncertainty_mm: float | None = None,
    fixture_uncertainty_mm: float | None = None,
    part_calibration_provenance: dict[str, Any] | None = None,
    fixture_calibration_provenance: dict[str, Any] | None = None,
    part_calibration_uncertainty: dict[str, Any] | None = None,
    fixture_calibration_uncertainty: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Register scans rigidly and propose, but never apply, a point-removal mask."""
    part = _points(part_points, "part")
    fixture = _points(fixture_points, "fixture")
    exclusions = _validated_protected_regions(excluded_regions)
    try:
        normalized_part = normalize_scan_points(
            part,
            scale_mm_per_source_unit=part_scale,
            source_coordinate_unit=part_source_unit,
            calibration_provenance=part_calibration_provenance,
            calibration_uncertainty_mm=part_uncertainty_mm,
            calibration_uncertainty=part_calibration_uncertainty,
        )
        normalized_fixture = normalize_scan_points(
            fixture,
            scale_mm_per_source_unit=fixture_scale,
            source_coordinate_unit=fixture_source_unit,
            calibration_provenance=fixture_calibration_provenance,
            calibration_uncertainty_mm=fixture_uncertainty_mm,
            calibration_uncertainty=fixture_calibration_uncertainty,
        )
    except (TypeError, ValueError, OverflowError):
        return {
            "status": "NEEDS_CLARIFICATION",
            "reason": "INVALID_CALIBRATION",
            "removed_indices": [],
            "uncertainty": ["Měřítko a nejistota kalibrace musí být konečné a kladné."],
        }
    if normalized_part.status != "READY" or normalized_fixture.status != "READY":
        return {
            "status": "NEEDS_CLARIFICATION",
            "reason": "SCALE_UNKNOWN",
            "removed_indices": [],
            "uncertainty": ["Měřítko obou skenů musí být doloženo."],
        }
    # Different mm-per-unit conversions can describe the same physical object
    # (for example millimetres versus centimetres). Compare geometry only
    # after converting both scans; never rescale to force a registration.
    part_mm = normalized_part.canonical_mm_points
    fixture_mm = normalized_fixture.canonical_mm_points
    if part_mm is None or fixture_mm is None:
        return {
            "status": "NEEDS_CLARIFICATION",
            "reason": "SCALE_UNKNOWN",
            "removed_indices": [],
            "uncertainty": ["Měřítko obou skenů musí být doloženo."],
        }
    rotation, translation, registration_errors = _icp(fixture_mm, part_mm)
    aligned = fixture_mm @ rotation + translation
    diagonal = max(float(np.linalg.norm(np.ptp(part_mm, axis=0))), 1e-9)
    tolerance = max(diagonal * 0.003, 1e-5)
    # Independently sampled meshes may already share a frame even when the
    # combined part's centroid is far from the fixture. Compare this start
    # against centroid initialization rather than assuming either is correct.
    identity = _icp(fixture_mm, part_mm, (np.eye(3), np.zeros(3)))

    def fit_quality(errors: NDArray[np.float64]) -> float:
        overlap = float(np.mean(errors <= max(diagonal * 0.02, tolerance)))
        return overlap * math.exp(
            -float(np.median(errors)) / max(diagonal * 0.01, 1e-9)
        )

    if fit_quality(identity[2]) > fit_quality(registration_errors):
        rotation, translation, registration_errors = identity
        aligned = fixture_mm @ rotation + translation
    residual = float(np.median(registration_errors))
    overlap = float(np.mean(registration_errors <= max(diagonal * 0.02, tolerance)))
    registration_score = float(
        np.clip(overlap * math.exp(-residual / max(diagonal * 0.01, 1e-9)), 0, 1)
    )
    if registration_score < 0.55:
        initial, ambiguous = _global_fixture_alignment(fixture_mm, part_mm, tolerance)
        if ambiguous:
            return {
                "status": "NEEDS_CLARIFICATION",
                "reason": "AMBIGUOUS_REGISTRATION",
                "removed_indices": [],
                "uncertainty": [
                    "Stojan odpovídá více místům ve skenu. Můžete dodat podklad, který určí jeho polohu?"
                ],
            }
        if initial is not None:
            rotation, translation, registration_errors = _icp(
                fixture_mm, part_mm, initial
            )
            aligned = fixture_mm @ rotation + translation
            residual = float(np.median(registration_errors))
            overlap = float(
                np.mean(registration_errors <= max(diagonal * 0.02, tolerance))
            )
            registration_score = float(
                np.clip(
                    overlap * math.exp(-residual / max(diagonal * 0.01, 1e-9)), 0, 1
                )
            )
    if registration_score < 0.55:
        return {
            "status": "NEEDS_CLARIFICATION",
            "reason": "WEAK_REGISTRATION",
            "removed_indices": [],
            "confidence": registration_score,
            "registration": {
                "score": registration_score,
                "median_residual": residual,
                "transform": {
                    "rotation": rotation.tolist(),
                    "translation": translation.tolist(),
                },
            },
            "uncertainty": [
                "Skeny se nepodařilo bezpečně zarovnat. Můžete ověřit měřítko obou skenů a polohu stojanu?"
            ],
        }

    # A strong local fit can still have another equally plausible placement.
    # Search the remaining scene before offering any removal mask.
    distance_to_match = cKDTree(aligned).query(part_mm, k=1, workers=1)[0]
    remaining = part_mm[distance_to_match > tolerance * 2]
    if len(remaining) >= 6:
        alternative, ambiguous = _global_fixture_alignment(
            fixture_mm, remaining, tolerance
        )
        if alternative is not None or ambiguous:
            return {
                "status": "NEEDS_CLARIFICATION",
                "reason": "AMBIGUOUS_REGISTRATION",
                "removed_indices": [],
                "uncertainty": [
                    "Stojan odpovídá více místům ve skenu. Můžete dodat podklad, který určí jeho polohu?"
                ],
                "unknown_regions": [_region_bounds(aligned)],
            }

    # A duplicate fixture match is not evidence that the matching points belong
    # to the fixture: it can equally be part geometry. Stop instead of guessing.
    sample = _deterministic_sample(aligned)
    sample_query = _deterministic_sample(part_mm)
    sample_distances, _ = _nearest(sample, sample_query)
    if len(sample_distances) and float(np.mean(sample_distances <= tolerance)) > 0.97:
        matched, _ = _nearest(aligned, part_mm)
        likely = np.flatnonzero(matched <= tolerance)
        # If nearly every fixture point has multiple indistinguishable copies,
        # origin cannot be inferred from XYZ alone.
        if likely.size >= max(6, int(len(aligned) * 0.8)):
            nearest, target_idx = _nearest(aligned, part_mm)
            quantized = np.round(
                part_mm[target_idx[nearest <= tolerance]] / tolerance
            ).astype(np.int64)
            if (
                len(quantized)
                and len({tuple(row) for row in quantized}) < len(quantized) * 0.8
            ):
                return {
                    "status": "NEEDS_REVIEW",
                    "reason": "AMBIGUOUS_OVERLAP",
                    "removed_indices": [],
                    "confidence": registration_score,
                    "uncertainty": [
                        "Stejné body mohou patřit stojanu i dílu. Vyber oblast ručně."
                    ],
                    "unknown_regions": [_region_bounds(aligned)],
                }

    # Reuse the exact KDTree distances computed for ambiguity screening above.
    # The proposal remains review-only; the original point cloud is untouched.
    removed = np.flatnonzero(distance_to_match <= tolerance).tolist()
    matched_count = len(removed)
    if exclusions and removed:
        selected = np.asarray(removed, dtype=np.int64)
        keep = np.ones(len(selected), dtype=bool)
        for center, radius in exclusions:
            keep &= np.linalg.norm(part_mm[selected] - center, axis=1) > radius
        removed = selected[keep].tolist()
    if matched_count and not removed:
        return {
            "status": "NEEDS_CLARIFICATION",
            "reason": "ALL_MATCHES_PROTECTED",
            "removed_indices": [],
            "uncertainty": [
                "Chráněné oblasti pokrývají celý návrh. Kterou oblast chcete upravit?"
            ],
        }
    if len(removed) > len(part) * 0.45:
        return {
            "status": "NEEDS_REVIEW",
            "reason": "REMOVAL_MASK_TOO_LARGE",
            "removed_indices": [],
            "confidence": registration_score,
            "uncertainty": ["Návrh zasahuje příliš velkou část dílu."],
            "unknown_regions": [_region_bounds(aligned)],
        }
    confidence = min(registration_score, float(overlap))
    if confidence < 0.7 or not removed:
        return {
            "status": "NEEDS_CLARIFICATION",
            "reason": "INSUFFICIENT_EVIDENCE",
            "removed_indices": [],
            "confidence": confidence,
            "uncertainty": ["Sken neposkytuje dost podkladů pro bezpečný návrh."],
            "unknown_regions": [_region_bounds(aligned)],
        }
    return {
        "status": "REVIEW_REQUIRED",
        "reason": "USER_CONFIRMATION_REQUIRED",
        "removed_indices": removed,
        "removed_points": part_mm[removed].tolist(),
        "protected_count": matched_count - len(removed),
        "unknown_regions": [_region_bounds(aligned)],
        "confidence": confidence,
        "uncertainty": [
            "Shodné body mohou patřit také dílu; před odebráním zkontrolujte výběr."
        ],
        "registration": {
            "method": "RIGID_ICP_NO_SCALE",
            "score": registration_score,
            "median_residual": residual,
            "scale_applied": False,
            "units": "mm",
            "calibration": {
                "part": {
                    "source_coordinate_unit": normalized_part.source_coordinate_unit,
                    "scale_mm_per_source_unit": normalized_part.calibrated_scale,
                    "uncertainty_mm": normalized_part.calibration_uncertainty_mm,
                    "uncertainty": normalized_part.calibration_uncertainty,
                    "provenance": normalized_part.calibration_provenance,
                },
                "fixture": {
                    "source_coordinate_unit": normalized_fixture.source_coordinate_unit,
                    "scale_mm_per_source_unit": normalized_fixture.calibrated_scale,
                    "uncertainty_mm": normalized_fixture.calibration_uncertainty_mm,
                    "uncertainty": normalized_fixture.calibration_uncertainty,
                    "provenance": normalized_fixture.calibration_provenance,
                },
            },
            "transform": {
                "rotation": rotation.tolist(),
                "translation": translation.tolist(),
            },
        },
        "source_unchanged": True,
        "candidate_created": False,
    }


def propose_manual_region_mask(
    part_triangles: ArrayLike,
    *,
    remove_strokes: Any,
    keep_strokes: Any,
    max_faces: int = 2_000_000,
    max_strokes: int = 128,
    max_faces_per_stroke: int = 250_000,
) -> dict[str, Any]:
    """Create a review-only face mask from user-painted 3D brush strokes.

    Coordinates and radii are millimetres. A face is removable only when its
    full bounding sphere lies inside a removal stroke. Boundary-crossing faces
    remain unknown; keep strokes protect every intersected face. This function
    never infers fixture identity, fills occluded geometry, or mutates a scan.
    """
    triangles = np.asarray(part_triangles, dtype=np.float64)
    if (
        triangles.ndim != 3
        or triangles.shape[1:] != (3, 3)
        or not 0 < len(triangles) <= max_faces
        or not np.isfinite(triangles).all()
    ):
        raise ValueError("INVALID_PART_TRIANGLES")
    if (
        not isinstance(max_strokes, int)
        or not 1 <= max_strokes <= 128
        or not isinstance(max_faces_per_stroke, int)
        or not 1 <= max_faces_per_stroke <= 250_000
    ):
        raise ValueError("INVALID_SELECTION_BUDGET")

    def normalize_strokes(
        value: Any, name: str
    ) -> list[tuple[NDArray[np.float64], float]]:
        if not isinstance(value, (list, tuple)) or len(value) > max_strokes:
            raise ValueError(f"{name.upper()}_STROKES_INVALID")
        result = []
        for stroke in value:
            if not isinstance(stroke, dict):
                raise ValueError(f"{name.upper()}_STROKE_INVALID")
            center = np.asarray(stroke.get("center"), dtype=np.float64)
            radius = stroke.get("radius")
            if (
                center.shape != (3,)
                or not np.isfinite(center).all()
                or not isinstance(radius, (int, float))
                or not math.isfinite(radius)
                or radius <= 0
            ):
                raise ValueError(f"{name.upper()}_STROKE_INVALID")
            result.append((center, float(radius)))
        return result

    remove = normalize_strokes(remove_strokes, "remove")
    keep = normalize_strokes(keep_strokes, "keep")
    if not remove:
        raise ValueError("REMOVE_STROKES_REQUIRED")

    centers = triangles.mean(axis=1)
    radii = np.linalg.norm(triangles - centers[:, None, :], axis=2).max(axis=1)
    tree = cKDTree(centers)
    max_radius = float(radii.max())
    removed: set[int] = set()
    uncertain: set[int] = set()
    protected: set[int] = set()
    conflicts: set[int] = set()
    unsupported: list[dict[str, Any]] = []

    def apply_strokes(
        strokes: list[tuple[NDArray[np.float64], float]], *, removal: bool
    ) -> str | None:
        nonlocal removed, uncertain, protected, conflicts
        for center, radius in strokes:
            candidates = tree.query_ball_point(center, radius + max_radius, workers=1)
            if len(candidates) > max_faces_per_stroke:
                return "BRUSH_TOO_BROAD"
            if not candidates:
                unsupported.append({"center": center.tolist(), "radius": radius})
                continue
            indices = np.asarray(candidates, dtype=np.int64)
            distance = np.linalg.norm(centers[indices] - center, axis=1)
            reach = radii[indices]
            intersects = distance - reach <= radius
            full = distance + reach <= radius
            if removal:
                for index in indices[full]:
                    if int(index) in protected:
                        conflicts.add(int(index))
                    else:
                        removed.add(int(index))
                uncertain.update(int(index) for index in indices[intersects & ~full])
            else:
                for index in indices[intersects]:
                    if int(index) in removed:
                        conflicts.add(int(index))
                    protected.add(int(index))
                    removed.discard(int(index))
                    uncertain.discard(int(index))
        return None

    error = apply_strokes(keep, removal=False)
    if error is None:
        error = apply_strokes(remove, removal=True)
    if error:
        return {
            "status": "NEEDS_CLARIFICATION",
            "reason": error,
            "removed_faces": np.empty(0, dtype=np.int64),
            "protected_faces": np.asarray(sorted(protected), dtype=np.int64),
            "uncertain_faces": np.empty(0, dtype=np.int64),
            "candidate_created": False,
            "source_unchanged": True,
        }
    if unsupported:
        return {
            "status": "NEEDS_CLARIFICATION",
            "reason": "NO_SURFACE_SUPPORT",
            "unsupported_strokes": unsupported,
            "removed_faces": np.empty(0, dtype=np.int64),
            "protected_faces": np.asarray(sorted(protected), dtype=np.int64),
            "uncertain_faces": np.empty(0, dtype=np.int64),
            "candidate_created": False,
            "source_unchanged": True,
        }
    if conflicts:
        return {
            "status": "NEEDS_CLARIFICATION",
            "reason": "CONFLICTING_USER_SELECTION",
            "conflict_faces": np.asarray(sorted(conflicts), dtype=np.int64),
            "removed_faces": np.empty(0, dtype=np.int64),
            "protected_faces": np.asarray(sorted(protected), dtype=np.int64),
            "uncertain_faces": np.asarray(sorted(uncertain), dtype=np.int64),
            "candidate_created": False,
            "source_unchanged": True,
        }
    if not removed:
        return {
            "status": "NEEDS_CLARIFICATION",
            "reason": "NO_FACE_FULLY_SELECTED",
            "removed_faces": np.empty(0, dtype=np.int64),
            "protected_faces": np.asarray(sorted(protected), dtype=np.int64),
            "uncertain_faces": np.asarray(sorted(uncertain), dtype=np.int64),
            "candidate_created": False,
            "source_unchanged": True,
        }

    removed_faces = np.asarray(sorted(removed), dtype=np.int64)
    bounds = []
    for center, radius in remove:
        bounds.append(
            {
                "min": (center - radius).tolist(),
                "max": (center + radius).tolist(),
                "reason": "Možný zakrytý povrch pod ručně označenou oblastí; není doplněn.",
            }
        )
    return {
        "status": "REVIEW_REQUIRED",
        "reason": "USER_SELECTION_REVIEW",
        "removed_faces": removed_faces,
        "protected_faces": np.asarray(sorted(protected), dtype=np.int64),
        "uncertain_faces": np.asarray(sorted(uncertain), dtype=np.int64),
        "unknown_regions": bounds,
        "selection_basis": "USER_MARKED_SURFACE_BRUSHES",
        "fixture_identity_confirmed": False,
        "confidence": None,
        "confidence_basis": "USER_SELECTION_NOT_CLASSIFIER",
        "candidate_created": False,
        "source_unchanged": True,
    }


def review_fixture_mesh_faces(
    part_triangles: ArrayLike,
    fixture_triangles: ArrayLike,
    *,
    tolerance: float,
    min_normal_alignment: float = 0.9,
    chunk_size: int = 2048,
    respect_orientation: bool = False,
) -> dict[str, Any]:
    """Suggest mesh faces for review; inputs must already share a coordinate frame.

    Four points and normals must agree with the fixture before a face is
    proposed. Partial or crossed overlap is uncertain, never silently removed.
    A bounded centroid search can miss matches, so unsupported means only
    that this search found no support, not that the face belongs to the part.
    """
    from scipy.spatial import cKDTree
    from trimesh.triangles import closest_point

    part = np.asarray(part_triangles, dtype=np.float64)
    fixture = np.asarray(fixture_triangles, dtype=np.float64)
    if (
        part.ndim != 3
        or part.shape[1:] != (3, 3)
        or not len(part)
        or fixture.ndim != 3
        or fixture.shape[1:] != (3, 3)
        or not len(fixture)
        or not np.isfinite(part).all()
        or not np.isfinite(fixture).all()
    ):
        raise ValueError("INVALID_MESH_TRIANGLES")
    if (
        not math.isfinite(tolerance)
        or tolerance <= 0
        or not math.isfinite(min_normal_alignment)
        or not 0 <= min_normal_alignment <= 1
        or not isinstance(chunk_size, int)
        or not 1 <= chunk_size <= 4096
        or not isinstance(respect_orientation, bool)
    ):
        raise ValueError("INVALID_MESH_REVIEW_PARAMETERS")
    fn = np.cross(fixture[:, 1] - fixture[:, 0], fixture[:, 2] - fixture[:, 0])
    lengths = np.linalg.norm(fn, axis=1)
    valid = lengths > 1e-12
    if not np.any(valid):
        raise ValueError("DEGENERATE_FIXTURE_MESH")
    fixture = fixture[valid]
    fn = fn[valid] / lengths[valid, None]
    tree = cKDTree(fixture.mean(axis=1))
    k = min(8, len(fixture))
    proposed, uncertain, unsupported = [], [], []
    for start in range(0, len(part), chunk_size):
        faces = part[start : start + chunk_size]
        pn = np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0])
        plen = np.linalg.norm(pn, axis=1)
        normal = pn / np.maximum(plen[:, None], 1e-12)
        points = np.concatenate((faces, faces.mean(axis=1)[:, None, :]), axis=1)
        queries = points.reshape(-1, 3)
        _, neighbors = tree.query(queries, k=k)
        neighbors = np.asarray(neighbors).reshape(len(queries), k)
        candidates = fixture[neighbors].reshape(-1, 3, 3)
        repeated = np.repeat(queries, k, axis=0)
        closest = closest_point(candidates, repeated)  # type: ignore[no-untyped-call]
        distances = np.linalg.norm(closest - repeated, axis=1).reshape(len(queries), k)
        align = np.einsum("ijk,ik->ij", fn[neighbors], np.repeat(normal, 4, axis=0))
        if not respect_orientation:
            align = np.abs(align)
        near = distances <= tolerance
        supported = np.any(near & (align >= min_normal_alignment), axis=1).reshape(
            -1, 4
        )
        any_near = np.any(near, axis=1).reshape(-1, 4).any(axis=1)
        full = supported.all(axis=1) & (plen > 1e-12)
        partial = ~full & (any_near | (plen <= 1e-12))
        proposed.extend((start + np.flatnonzero(full)).tolist())
        uncertain.extend((start + np.flatnonzero(partial)).tolist())
        unsupported.extend((start + np.flatnonzero(~full & ~partial)).tolist())
    return {
        "proposed_faces": np.asarray(proposed, dtype=np.int64),
        "uncertain_faces": np.asarray(uncertain, dtype=np.int64),
        "unsupported_faces": np.asarray(unsupported, dtype=np.int64),
        "search_complete": False,
        "candidate_created": False,
    }


def suggest_manual_fixture_cut(points: ArrayLike) -> dict[str, Any]:
    """Suggest a uniquely supported thickened end; never classify it as fixture."""
    cloud = _points(points, "scan", minimum=200)
    center = cloud.mean(axis=0)
    values, vectors = np.linalg.eigh(np.cov((cloud - center).T))
    vectors = vectors[:, np.argsort(values)[::-1]]
    local = (cloud - center) @ vectors

    def failure(reason: str) -> dict[str, Any]:
        return {
            "status": "NEEDS_CLARIFICATION",
            "reason": reason,
            "question": "Který konec skenu patří stojanu nebo přípravku?",
            "candidate_created": False,
            "source_unchanged": True,
        }

    candidates = []
    bins = 24
    for axis_index in range(3):
        lower, upper = np.quantile(local[:, axis_index], [0.01, 0.99])
        if upper - lower <= 1e-9:
            continue
        edges = np.linspace(lower, upper, bins + 1)
        cross_section_area = []
        for lo, hi in zip(edges[:-1], edges[1:]):
            section = local[(local[:, axis_index] >= lo) & (local[:, axis_index] < hi)]
            if len(section) < 30:
                cross_section_area.append(np.nan)
                continue
            transverse = [j for j in range(3) if j != axis_index]
            spans = [
                float(
                    np.quantile(section[:, j], 0.95) - np.quantile(section[:, j], 0.05)
                )
                for j in transverse
            ]
            cross_section_area.append(spans[0] * spans[1])
        profile = np.asarray(cross_section_area)
        baseline = float(np.nanmedian(profile[6:18]))
        if not np.isfinite(baseline) or baseline <= 1e-9:
            continue
        thick = np.isfinite(profile) & (profile > baseline * 2.5)
        left = next((i for i in range(bins) if not thick[i]), bins)
        right = next((i for i in range(bins) if not thick[bins - 1 - i]), bins)
        for at_low_end, run in ((True, left), (False, right)):
            if not 1 <= run <= 5:
                continue
            boundary = edges[run] if at_low_end else edges[bins - run]
            neighboring_body = (
                profile[run : run + 3]
                if at_low_end
                else profile[bins - run - 3 : bins - run]
            )
            if not len(neighboring_body) or not np.isfinite(neighboring_body).all():
                continue
            contrast = float(
                np.nanmedian(profile[:run] if at_low_end else profile[bins - run :])
                / baseline
            )
            isolation = float(np.nanmedian(neighboring_body) / baseline)
            if contrast < 3.0 or isolation > 1.8:
                continue
            confidence = float(np.clip(0.55 + (contrast - 3.0) / 12.0, 0.55, 0.9))
            candidates.append(
                {
                    "axis_index": axis_index,
                    "boundary": float(boundary),
                    "point": (center + vectors[:, axis_index] * boundary),
                    "normal": vectors[:, axis_index],
                    "removed_side": -1 if at_low_end else 1,
                    "margin": float((upper - lower) * 0.006),
                    "profile_confidence": confidence,
                    "profile_contrast": contrast,
                }
            )

    if not candidates:
        return failure("NO_UNIQUE_TERMINAL_PROFILE_CHANGE")
    candidates.sort(key=lambda item: item["profile_confidence"], reverse=True)
    if (
        len(candidates) > 1
        and candidates[0]["profile_confidence"] - candidates[1]["profile_confidence"]
        < 0.12
    ):
        return failure("FIXTURE_END_AMBIGUOUS")
    best = candidates[0]
    return {
        "status": "REVIEW_REQUIRED",
        "reason": "UNIQUE_TERMINAL_PROFILE_CHANGE",
        "point": best["point"].tolist(),
        "normal": best["normal"].tolist(),
        "removed_side": best["removed_side"],
        "margin": best["margin"],
        "confidence": 0.55,
        "profile_confidence": best["profile_confidence"],
        "confidence_basis": "GEOMETRIC_PROFILE_ONLY_FIXTURE_IDENTITY_UNKNOWN",
        "fixture_identified": False,
        "profile_contrast": best["profile_contrast"],
        "uncertainty": [
            "Jde o geometrický odhad zesíleného konce, nikoli rozpoznání stojanu. Zkontrolujte celý náhled i zakryté oblasti."
        ],
        "candidate_created": False,
        "source_unchanged": True,
    }


def propose_manual_fixture_cut(
    vertices: ArrayLike,
    faces: ArrayLike,
    *,
    point: ArrayLike,
    normal: ArrayLike,
    removed_side: int,
    margin: float = 0.0,
    excluded_regions: Any = None,
) -> dict[str, Any]:
    """Preview a user-defined half-space cut without classifying it as fixture.

    Triangles touching the boundary or a protected region are retained. The
    discarded region can contain part geometry and is always unknown.
    """
    vertices = _points(vertices, "mesh", minimum=3)
    faces = np.asarray(faces)
    if (
        faces.ndim != 2
        or faces.shape[1:] != (3,)
        or not len(faces)
        or len(faces) > 2_000_000
        or faces.dtype.kind not in "iu"
        or np.any(faces < 0)
        or np.any(faces >= len(vertices))
    ):
        raise ValueError("INVALID_MESH_TOPOLOGY")
    point = np.asarray(point, dtype=np.float64)
    normal = _unit(normal, "normal")
    try:
        margin = float(margin)
    except (TypeError, ValueError):
        raise ValueError("CUT_PLANE_INVALID") from None
    if (
        point.shape != (3,)
        or not np.isfinite(point).all()
        or removed_side not in (-1, 1)
        or not np.isfinite(margin)
        or margin < 0
    ):
        raise ValueError("CUT_PLANE_INVALID")
    _validated_protected_regions(excluded_regions)
    triangles = vertices[faces]
    signed = (triangles - point) @ normal * removed_side
    candidates = np.flatnonzero(np.all(signed > margin, axis=1))
    protected_mask = (
        protected_mesh_face_mask(triangles[candidates], excluded_regions)
        if excluded_regions and len(candidates)
        else np.zeros(len(candidates), dtype=bool)
    )
    proposed, protected = candidates[~protected_mask], candidates[protected_mask]
    uncertain = np.flatnonzero(
        (signed.min(axis=1) <= margin) & (signed.max(axis=1) >= -margin)
    )
    affected = np.concatenate((proposed, uncertain))
    unknown = []
    if len(affected):
        bounds = triangles[affected].reshape(-1, 3)
        unknown = [
            {
                "min": bounds.min(axis=0).tolist(),
                "max": bounds.max(axis=0).tolist(),
                "reason": "REMOVED_OR_OCCLUDED_SURFACE_UNKNOWN",
            }
        ]
    reason = (
        "NO_FACES_SELECTED"
        if not len(proposed)
        else "CUT_REMOVES_ALL_FACES"
        if len(proposed) == len(faces)
        else "USER_REVIEW_REQUIRED"
    )
    return {
        "status": "REVIEW_REQUIRED"
        if reason == "USER_REVIEW_REQUIRED"
        else "NEEDS_CLARIFICATION",
        "reason": reason,
        "proposed_faces": proposed,
        "uncertain_faces": uncertain,
        "protected_faces": protected,
        "unknown_regions": unknown,
        "uncertainty": [
            "Vybraná část může obsahovat i díl. Zakrytý povrch zůstává neznámý."
        ],
        "source_unchanged": True,
        "candidate_created": False,
    }


def apply_fixture_mesh_review(
    vertices: ArrayLike,
    faces: ArrayLike,
    proposal: dict[str, Any],
    *,
    selected_faces: ArrayLike,
    excluded_regions: Any = None,
) -> dict[str, Any]:
    """Return a derived open mesh from explicitly selected review faces.

    A face touching a protected sphere is retained as a whole. This operation
    removes triangles only; it never seals boundaries or creates CAD.
    """
    vertices = np.asarray(vertices, dtype=np.float64)
    faces = np.asarray(faces)
    if (
        vertices.ndim != 2
        or vertices.shape[1:] != (3,)
        or not len(vertices)
        or not np.isfinite(vertices).all()
        or faces.ndim != 2
        or faces.shape[1:] != (3,)
        or not len(faces)
        or faces.dtype.kind not in "iu"
        or np.any(faces < 0)
        or np.any(faces >= len(vertices))
    ):
        raise ValueError("INVALID_MESH_TOPOLOGY")
    referenced = np.unique(faces)
    if len(np.unique(vertices[referenced], axis=0)) != len(referenced):
        raise ValueError("UNWELDED_MESH_TOPOLOGY")
    if not isinstance(proposal, dict) or proposal.get("candidate_created") is not False:
        raise ValueError("MESH_PROPOSAL_NOT_REVIEWABLE")
    selected = np.asarray(selected_faces)
    allowed = np.asarray(proposal.get("proposed_faces", []))
    if (
        selected.ndim != 1
        or selected.dtype.kind not in "iu"
        or not len(selected)
        or allowed.ndim != 1
        or allowed.dtype.kind not in "iu"
        or np.any(selected < 0)
        or np.any(selected >= len(faces))
        or np.any(allowed < 0)
        or np.any(allowed >= len(faces))
        or len(np.unique(selected)) != len(selected)
        or not np.isin(selected, allowed).all()
    ):
        raise ValueError("MESH_SELECTION_OUTSIDE_PROPOSAL")
    protected = (
        protected_mesh_face_mask(vertices[faces[selected]], excluded_regions)
        if excluded_regions
        else np.zeros(len(selected), dtype=bool)
    )
    removed = selected[~protected].astype(np.int64, copy=True)
    protected_faces = selected[protected].astype(np.int64, copy=True)
    if not len(removed) or len(removed) == len(faces):
        raise ValueError("EMPTY_MESH_REMOVAL_OR_RESULT")
    keep = np.ones(len(faces), dtype=bool)
    keep[removed] = False
    remaining = faces[keep].astype(np.int64, copy=True)
    edges = np.sort(
        np.concatenate(
            (remaining[:, [0, 1]], remaining[:, [1, 2]], remaining[:, [2, 0]])
        ),
        axis=1,
    )
    unique_edges, counts = np.unique(edges, axis=0, return_counts=True)
    boundary = unique_edges[counts == 1]
    removed_triangles = faces[removed]
    removed_edges = np.sort(
        np.concatenate(
            (
                removed_triangles[:, [0, 1]],
                removed_triangles[:, [1, 2]],
                removed_triangles[:, [2, 0]],
            )
        ),
        axis=1,
    ).astype(np.int64)
    pair = np.dtype([("a", np.int64), ("b", np.int64)])
    boundary_keys = (
        np.ascontiguousarray(boundary, dtype=np.int64).view(pair).reshape(-1)
    )
    removed_keys = np.ascontiguousarray(removed_edges).view(pair).reshape(-1)
    _, boundary_indices, _ = np.intersect1d(
        boundary_keys, removed_keys, return_indices=True
    )
    new_boundary = boundary[boundary_indices]
    new_count = len(new_boundary)
    if new_count > 128:
        new_boundary = new_boundary[np.linspace(0, new_count - 1, 128, dtype=np.int64)]
    return {
        "vertices": vertices.copy(),
        "faces": remaining,
        "removed_face_indices": removed,
        "protected_face_indices": protected_faces,
        "boundary_edge_count": int(np.count_nonzero(counts == 1)),
        "new_boundary_edge_count": int(new_count),
        "new_boundary_preview": vertices[new_boundary].mean(axis=1).tolist(),
        "nonmanifold_edge_count": int(np.count_nonzero(counts > 2)),
        "hidden_surface_filled": False,
    }


def protected_mesh_face_mask(
    triangles: ArrayLike, regions: Any
) -> NDArray[np.bool_]:
    """Conservatively protect whole triangles that touch a protected sphere."""
    from trimesh.triangles import closest_point

    triangles = np.asarray(triangles, dtype=np.float64)
    if (
        triangles.ndim != 3
        or triangles.shape[1:] != (3, 3)
        or not np.isfinite(triangles).all()
    ):
        raise ValueError("INVALID_MESH_TRIANGLES")
    exclusions = _validated_protected_regions(regions)
    protected = np.zeros(len(triangles), dtype=bool)
    for start in range(0, len(triangles), 4096):
        subset = triangles[start : start + 4096]
        for center, radius in exclusions:
            nearest = closest_point(  # type: ignore[no-untyped-call]
                subset, np.broadcast_to(center, (len(subset), 3))
            )
            protected[start : start + len(subset)] |= (
                np.linalg.norm(nearest - center, axis=1) <= radius
            )
    return protected


def _closest_surface_distances(
    points: NDArray[np.float64],
    triangles: NDArray[np.float64],
    *,
    initial_neighbors: int = 8,
    max_neighbors: int = 2048,
    point_batch_size: int | None = None,
) -> tuple[NDArray[np.float64], NDArray[np.bool_]]:
    """Return conservative point-to-triangle distances with a bounded exact search.

    A centroid k-nearest lookup alone can miss a long triangle whose centroid is
    far away even when the triangle itself contains the query point. Expand the
    candidate set until every unvisited triangle is provably farther, using the
    largest centroid-to-vertex radius as a lower-bound correction. The returned
    completeness mask distinguishes exact results from conservative upper bounds
    when the configured work cap is reached.
    """
    from .triangle_distance import point_triangle_distances_safe

    points = np.asarray(points, dtype=np.float64)
    triangles = np.asarray(triangles, dtype=np.float64)
    if (
        points.ndim != 2
        or points.shape[1:] != (3,)
        or not np.isfinite(points).all()
        or triangles.ndim != 3
        or triangles.shape[1:] != (3, 3)
        or not len(triangles)
        or not np.isfinite(triangles).all()
    ):
        raise ValueError("MESH_SAMPLING_GEOMETRY_INVALID")
    if (
        isinstance(initial_neighbors, bool)
        or not isinstance(initial_neighbors, int)
        or isinstance(max_neighbors, bool)
        or not isinstance(max_neighbors, int)
        or initial_neighbors < 1
        or max_neighbors < initial_neighbors
        or (point_batch_size is not None and (isinstance(point_batch_size, bool) or not isinstance(point_batch_size, int) or point_batch_size < 1))
    ):
        raise ValueError("MESH_SAMPLING_BUDGET_INVALID")

    origin = triangles[0, 0].copy()
    with np.errstate(over="ignore", invalid="ignore"):
        points = points - origin
        triangles = triangles - origin
    if not np.isfinite(points).all() or not np.isfinite(triangles).all():
        raise ValueError("MESH_SAMPLING_GEOMETRY_INVALID")

    centers = triangles.mean(axis=1)
    radii = np.linalg.norm(triangles - centers[:, None, :], axis=2).max(axis=1)
    maximum_radius = float(radii.max(initial=0.0))
    triangle_scale = max(float(np.max(np.abs(triangles), initial=0.0)), 1.0)
    tree = cKDTree(centers)
    result = np.full(len(points), np.inf, dtype=np.float64)
    complete = np.zeros(len(points), dtype=bool)
    face_count = len(triangles)
    search_limit = min(face_count, max_neighbors)
    batch_size = point_batch_size or max(len(points), 1)
    for batch_start in range(0, len(points), batch_size):
        active = np.arange(batch_start, min(batch_start + batch_size, len(points)), dtype=np.int64)
        coordinate_scale = max(triangle_scale, float(np.max(np.abs(points[active]), initial=0.0)))
        neighbors = min(face_count, initial_neighbors)
        while len(active):
            center_distances, face_ids = tree.query(points[active], k=neighbors, workers=1)
            center_distances = np.asarray(center_distances, dtype=np.float64).reshape(
                len(active), neighbors
            )
            face_ids = np.asarray(face_ids, dtype=np.int64).reshape(len(active), neighbors)
            candidates = triangles[face_ids].reshape(-1, 3, 3)
            repeated_points = np.repeat(points[active], neighbors, axis=0)
            candidate_distances = point_triangle_distances_safe(repeated_points, candidates)
            candidate_distances = candidate_distances.reshape(len(active), neighbors)
            best = candidate_distances.min(axis=1)
            result[active] = best

            # Any unvisited triangle has centroid distance >= the last returned
            # centroid. Its surface is no closer than centroid distance - radius.
            margin = 32 * np.finfo(np.float64).eps * np.maximum.reduce(
                [center_distances[:, -1], np.full(len(active), maximum_radius), best, np.full(len(active), coordinate_scale)]
            )
            proved = center_distances[:, -1] - maximum_radius > best + margin
            if neighbors == face_count:
                proved[:] = True
            complete[active[proved]] = True
            active = active[~proved]
            if not len(active) or neighbors >= search_limit:
                break
            neighbors = min(search_limit, neighbors * 2)

    return result, complete


def prepare_reviewed_mesh(
    vertices: ArrayLike,
    faces: ArrayLike,
    *,
    max_faces: int = 25_000,
    excluded_regions: Any = None,
    all_vertices_referenced: bool = False,
    section_planes: Any = None,
    prefer_gpu_cluster: bool = True,
) -> dict[str, Any]:
    """Bound CAD complexity without changing protected faces or open boundaries.

    Surface distances are sampled estimates, never calibration or certification.
    Refuse reduction if the protected geometry, topology, or boundary segments
    cannot be shown unchanged, or if the sampled discrepancy is too large.
    """
    import trimesh
    from scan2cad_recovery.reconstruction.mesh_conditioning import (
        reduce_triangle_mesh,
        _count_face_components,
    )

    vertices = np.asarray(vertices, dtype=np.float64)
    faces = np.asarray(faces, dtype=np.int64)
    if (
        vertices.ndim != 2
        or vertices.shape[1:] != (3,)
        or not np.isfinite(vertices).all()
        or faces.ndim != 2
        or faces.shape[1:] != (3,)
        or not len(faces)
        or np.any(faces < 0)
        or np.any(faces >= len(vertices))
    ):
        raise ValueError("INVALID_MESH_TOPOLOGY")
    if not isinstance(max_faces, int) or max_faces < 4:
        raise ValueError("INVALID_MESH_BUDGET")
    _validated_protected_regions(excluded_regions)
    # Removed components can leave orphan vertices far from the part. They must
    # not affect the extent used to bound the simplification error. STL input
    # can skip this scan after the caller deduplicates the actual triangle corners.
    from scan2cad_recovery.mesh_acceleration import (
        GPU_MESH_CLUSTER_MIN_FACES,
        compact_referenced_vertices,
        voxel_cluster_mesh_candidate,
    )

    vertices, faces = compact_referenced_vertices(
        vertices, faces, all_vertices_referenced=all_vertices_referenced
    )
    if len(faces) <= max_faces:
        return {
            "vertices": vertices.copy(),
            "faces": faces.copy(),
            "deviation": None,
            "reduction_backend": "none",
        }
    source = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    protected = (
        protected_mesh_face_mask(vertices[faces], excluded_regions)
        if excluded_regions
        else np.zeros(len(faces), dtype=bool)
    )
    if np.count_nonzero(protected) > max_faces:
        raise ValueError("TOO_MANY_PROTECTED_FACES")
    reduction_backend = "cpu_quadric"
    source_boundary_edges = None
    if prefer_gpu_cluster and len(faces) >= GPU_MESH_CLUSTER_MIN_FACES:
        try:
            candidate = voxel_cluster_mesh_candidate(
                vertices,
                faces,
                max_faces=max_faces,
                prefer_gpu=True,
            )
            reduced_vertices = np.asarray(candidate["vertices"], dtype=np.float64)
            reduced_faces = np.asarray(candidate["faces"], dtype=np.int64)
            source_boundary_edges = candidate["_source_boundary_edges"]
            reduction_backend = f"{candidate['backend']}_voxel_cluster"
        except (ValueError, RuntimeError, MemoryError) as exc:
            logger.warning(
                "Mesh clustering unavailable; using CPU quadric reduction: %s", exc
            )
            reduced_vertices, reduced_faces = reduce_triangle_mesh(
                vertices, faces, max_faces
            )
    else:
        reduced_vertices, reduced_faces = reduce_triangle_mesh(
            vertices, faces, max_faces
        )
    reduced = trimesh.Trimesh(
        vertices=reduced_vertices, faces=reduced_faces, process=False
    )

    def triangle_keys(triangles: NDArray[np.float64]) -> NDArray[np.void]:
        triangles = np.asarray(triangles, dtype=np.float64).copy()
        triangles[triangles == 0] = 0.0
        order = np.lexsort(
            (triangles[:, :, 2], triangles[:, :, 1], triangles[:, :, 0]), axis=1
        )
        canonical = np.take_along_axis(triangles, order[:, :, None], axis=1)
        canonical = np.ascontiguousarray(canonical.reshape(-1, 9))
        return canonical.view(
            np.dtype((np.void, canonical.dtype.itemsize * 9))
        ).reshape(-1)

    if protected.any():
        protected_keys = triangle_keys(vertices[faces[protected]])
        reduced_keys = triangle_keys(reduced_vertices[reduced_faces])
        if not np.isin(protected_keys, reduced_keys).all():
            raise ValueError("PROTECTED_FACES_CHANGED")

    def boundary_keys(
        mesh: trimesh.Trimesh, edges: NDArray[np.int64] | None = None
    ) -> NDArray[np.void]:
        if edges is None:
            counts = np.bincount(mesh.edges_unique_inverse)
            edges = mesh.edges_unique[counts == 1]
        coords = np.asarray(mesh.vertices)[edges].astype(np.float64, copy=True)
        coords[coords == 0] = 0.0
        order = np.lexsort((coords[:, :, 2], coords[:, :, 1], coords[:, :, 0]), axis=1)
        canonical = np.take_along_axis(coords, order[:, :, None], axis=1).reshape(-1, 6)
        canonical = np.ascontiguousarray(canonical)
        return np.sort(
            canonical.view(np.dtype((np.void, canonical.dtype.itemsize * 6))).reshape(
                -1
            )
        )

    if not np.array_equal(boundary_keys(source, source_boundary_edges), boundary_keys(reduced)):
        if reduction_backend.endswith("_voxel_cluster"):
            raise FaceBudgetExhausted(
                max_faces, rejection_reason="BOUNDARY_GEOMETRY_CHANGED"
            )
        raise ValueError("BOUNDARY_GEOMETRY_CHANGED")
    source_component_count = _count_face_components(source)
    reduced_component_count = _count_face_components(reduced)
    if (
        source.euler_number != reduced.euler_number
        or source_component_count != reduced_component_count
        or (source.is_watertight and not reduced.is_watertight)
    ):
        if reduction_backend.endswith("_voxel_cluster"):
            raise FaceBudgetExhausted(
                max_faces, rejection_reason="MESH_TOPOLOGY_CHANGED"
            )
        raise ValueError("MESH_TOPOLOGY_CHANGED")

    def minimum_component_aabb_gap(mesh: trimesh.Trimesh) -> float:
        components = trimesh.graph.connected_components(
            np.asarray(mesh.face_adjacency, dtype=np.int64),
            nodes=np.arange(len(mesh.faces), dtype=np.int64),
            engine="scipy",
        )
        bounds = []
        for component in components:
            points = np.asarray(mesh.vertices)[np.unique(mesh.faces[component])]
            bounds.append((points.min(axis=0), points.max(axis=0)))
        if len(bounds) < 2:
            return math.inf
        gaps = []
        for index, (minimum, maximum) in enumerate(bounds[:-1]):
            for other_minimum, other_maximum in bounds[index + 1 :]:
                axis_gap = np.maximum(
                    np.maximum(minimum - other_maximum, other_minimum - maximum), 0.0
                )
                gaps.append(float(np.linalg.norm(axis_gap)))
        return min(gaps)

    if source_component_count > 1:
        source_gap = minimum_component_aabb_gap(source)
        candidate_gap = minimum_component_aabb_gap(reduced)
        gap_resolution = max(
            1e-9, float(np.linalg.norm(np.ptp(vertices, axis=0))) * 1e-12
        )
        # shortcut: AABB overlap catches fully closed gaps only, upgrade to surface clearance for partial narrowing.
        if source_gap > gap_resolution and candidate_gap <= gap_resolution:
            raise FaceBudgetExhausted(
                max_faces, rejection_reason="COMPONENT_GAP_CLOSED"
            )

    def feature_probe_points(
        mesh: trimesh.Trimesh, maximum_edges: int = 512
    ) -> NDArray[np.float64]:
        """Boundedly probe sharp features that area-weighted samples can miss."""
        angles = np.asarray(mesh.face_adjacency_angles, dtype=np.float64)
        edges = np.asarray(mesh.face_adjacency_edges, dtype=np.int64)
        valid = np.isfinite(angles)
        if not valid.any() or edges.ndim != 2 or edges.shape[1:] != (2,):
            return np.empty((0, 3), dtype=np.float64)
        finite_angles = angles[valid]
        median = float(np.median(finite_angles))
        mad = float(np.median(np.abs(finite_angles - median)))
        threshold = max(median * 1.5, median + 4.0 * mad, math.radians(10.0))
        candidates = np.flatnonzero(valid & (angles >= threshold))
        if not len(candidates):
            return np.empty((0, 3), dtype=np.float64)
        if len(candidates) > maximum_edges:
            local = np.argpartition(angles[candidates], -maximum_edges)[-maximum_edges:]
            candidates = candidates[local]
        # Stable tie-breaking keeps the probe set repeatable for the same mesh.
        order = np.lexsort((candidates, -angles[candidates]))
        edges = edges[candidates[order]]
        vertex_ids = np.unique(edges.reshape(-1))
        if len(vertex_ids) > maximum_edges * 2:
            vertex_ids = vertex_ids[
                np.linspace(0, len(vertex_ids) - 1, maximum_edges * 2, dtype=np.int64)
            ]
        return np.asarray(mesh.vertices[vertex_ids], dtype=np.float64)

    source_feature_points = feature_probe_points(source)
    reduced_feature_points = feature_probe_points(reduced)

    def sampled_error(
        from_mesh: trimesh.Trimesh,
        to_mesh: trimesh.Trimesh,
        seed: int,
        feature_points: NDArray[np.float64],
    ) -> tuple[
        NDArray[np.float64],
        NDArray[np.float64],
        NDArray[np.bool_],
        NDArray[np.float64],
    ]:
        count = min(2048, max(256, len(from_mesh.faces)))
        points, face_indices = trimesh.sample.sample_surface(
            from_mesh, count, seed=seed
        )
        sampled_triangles = np.asarray(from_mesh.vertices)[
            np.asarray(from_mesh.faces)[np.asarray(face_indices, dtype=np.int64)]
        ]
        edge_vectors = np.stack(
            (
                sampled_triangles[:, 1] - sampled_triangles[:, 0],
                sampled_triangles[:, 2] - sampled_triangles[:, 1],
                sampled_triangles[:, 0] - sampled_triangles[:, 2],
            ),
            axis=1,
        )
        sampled_edge_lengths = np.linalg.norm(edge_vectors, axis=2).reshape(-1)
        sampled_edge_lengths = sampled_edge_lengths[
            np.isfinite(sampled_edge_lengths) & (sampled_edge_lengths > 1e-12)
        ]
        if not len(sampled_edge_lengths):
            raise ValueError("MESH_SAMPLING_DENSITY_UNAVAILABLE")
        if len(feature_points):
            points = np.concatenate((points, feature_points), axis=0)
        triangles = np.asarray(to_mesh.triangles)
        distances, search_complete = _closest_surface_distances(points, triangles)
        return distances, sampled_edge_lengths, search_complete, points

    feature_sample_count = len(source_feature_points) + len(reduced_feature_points)
    forward_distances, source_edge_lengths, forward_search_complete, forward_points = (
        sampled_error(source, reduced, 137, source_feature_points)
    )
    reverse_distances, _, reverse_search_complete, reverse_points = sampled_error(
        reduced, source, 271, reduced_feature_points
    )
    distances = np.concatenate((forward_distances, reverse_distances))
    nearest_search_complete = bool(
        forward_search_complete.all() and reverse_search_complete.all()
    )
    nearest_search_incomplete_count = int(
        np.count_nonzero(~forward_search_complete)
        + np.count_nonzero(~reverse_search_complete)
    )
    source_to_candidate_maximum = float(np.max(forward_distances))
    candidate_to_source_maximum = float(np.max(reverse_distances))
    maximum = float(np.max(distances))
    if source_to_candidate_maximum >= candidate_to_source_maximum:
        max_direction = "SOURCE_TO_CANDIDATE"
        max_location = forward_points[int(np.argmax(forward_distances))]
    else:
        max_direction = "CANDIDATE_TO_SOURCE"
        max_location = reverse_points[int(np.argmax(reverse_distances))]
    diagonal = float(np.linalg.norm(np.ptp(vertices, axis=0)))
    sampling_spacing = float(np.quantile(source_edge_lengths, 0.25))
    allowed_deviation = min(diagonal * 0.005, sampling_spacing * 0.5)
    if (
        not math.isfinite(maximum)
        or diagonal <= 0
        or not math.isfinite(sampling_spacing)
        or sampling_spacing <= 0
    ):
        raise ValueError("SIMPLIFICATION_DEVIATION_TOO_HIGH")
    deviation = {
        "kind": "SAMPLED_ESTIMATE",
        "max_mm": maximum,
        "p95_mm": float(np.quantile(distances, 0.95)),
        "p99_mm": float(np.quantile(distances, 0.99)),
        "source_to_candidate_max_mm": source_to_candidate_maximum,
        "source_to_candidate_p95_mm": float(np.quantile(forward_distances, 0.95)),
        "candidate_to_source_max_mm": candidate_to_source_maximum,
        "candidate_to_source_p95_mm": float(np.quantile(reverse_distances, 0.95)),
        "max_direction": max_direction,
        "max_location_mm": np.asarray(max_location, dtype=np.float64).tolist(),
        "max_location_basis": "SAMPLED_POINT",
        "sample_count": len(distances),
        "feature_sample_count": feature_sample_count,
        "nearest_search_complete": nearest_search_complete,
        "nearest_search_incomplete_count": nearest_search_incomplete_count,
        "sampling_spacing_mm": sampling_spacing,
        "allowed_deviation_mm": allowed_deviation,
        "within_limit": maximum <= allowed_deviation,
        "certified": False,
        "note": "Odhad ze vzorku, nikoli kalibrované měření.",
    }
    if maximum > allowed_deviation:
        raise FaceBudgetExhausted(
            max_faces,
            rejection_reason="SIMPLIFICATION_DEVIATION_TOO_HIGH",
            best_effort={
                "vertices": np.asarray(reduced_vertices, dtype=np.float64),
                "faces": np.asarray(reduced_faces, dtype=np.int64),
                "deviation": deviation,
                "reduction_backend": reduction_backend,
            },
        )
    if section_planes is not None:
        try:
            deviation["section_checks"] = validate_mesh_sections(
                vertices,
                faces,
                reduced_vertices,
                reduced_faces,
                section_planes=section_planes,
                sample_spacing_mm=sampling_spacing,
                allowed_deviation_mm=allowed_deviation,
            )
        except MeshSectionValidationError as error:
            if str(error) == "SIMPLIFICATION_SECTION_VALIDATION_FAILED":
                deviation["section_checks"] = error.section_checks
                error.best_effort = {
                    "vertices": np.asarray(reduced_vertices, dtype=np.float64),
                    "faces": np.asarray(reduced_faces, dtype=np.int64),
                    "deviation": deviation,
                    "reduction_backend": reduction_backend,
                }
            raise
    return {
        "vertices": np.asarray(reduced_vertices, dtype=np.float64),
        "faces": np.asarray(reduced_faces, dtype=np.int64),
        "deviation": deviation,
        "reduction_backend": reduction_backend,
    }


def validate_mesh_sections(
    reference_vertices: NDArray[np.float64],
    reference_faces: NDArray[np.int64],
    candidate_vertices: NDArray[np.float64],
    candidate_faces: NDArray[np.int64],
    *,
    section_planes: Any,
    sample_spacing_mm: float,
    allowed_deviation_mm: float,
) -> list[dict[str, Any]]:
    """Require every requested cross-section to match within a sampled bound."""
    if not isinstance(section_planes, (list, tuple)) or len(section_planes) > 64:
        raise ValueError("INVALID_SECTION_PLANES")
    from scan2cad_recovery.mesh_sections import compare_mesh_sections

    results = []
    for plane in section_planes:
        if not isinstance(plane, dict) or set(plane) != {"origin", "normal"}:
            raise ValueError("INVALID_SECTION_PLANES")
        results.append(
            compare_mesh_sections(
                reference_vertices,
                reference_faces,
                candidate_vertices,
                candidate_faces,
                plane_origin=plane["origin"],
                plane_normal=plane["normal"],
                sample_spacing_mm=sample_spacing_mm,
                allowed_deviation_mm=allowed_deviation_mm,
            )
        )
    if any(result["status"] != "WITHIN_TOLERANCE" for result in results):
        raise MeshSectionValidationError(results)
    return results


def _validated_protected_regions(
    regions: Any,
) -> list[tuple[NDArray[np.float64], float]]:
    if regions is None:
        return []
    if not isinstance(regions, list) or len(regions) > 32:
        raise ValueError("INVALID_PROTECTED_REGIONS")
    result = []
    for region in regions:
        if not isinstance(region, dict) or set(region) != {"center", "radius"}:
            raise ValueError("INVALID_PROTECTED_REGION")
        try:
            center = np.asarray(region["center"], dtype=np.float64)
            radius = float(region["radius"])
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("INVALID_PROTECTED_REGION") from exc
        if (
            center.shape != (3,)
            or not np.isfinite(center).all()
            or not math.isfinite(radius)
            or radius <= 0
        ):
            raise ValueError("INVALID_PROTECTED_REGION")
        result.append((center, radius))
    return result


def protected_point_mask(points: ArrayLike, regions: Any) -> NDArray[np.bool_]:
    """Return points inside bounded user-marked protection spheres."""
    exclusions = _validated_protected_regions(regions)
    cloud = _points(points, "scan")
    protected = np.zeros(len(cloud), dtype=bool)
    for center, radius in exclusions:
        protected |= np.linalg.norm(cloud - center, axis=1) <= radius
    return protected


def _excluded(point: NDArray[np.float64], regions: Any) -> bool:
    for region in regions or ():
        center = np.asarray(region.get("center", ()), dtype=np.float64)
        radius = region.get("radius")
        if center.shape == (3,) and isinstance(radius, (float, int)) and radius > 0:
            if np.linalg.norm(point - center) <= radius:
                return True
    return False


def apply_fixture_removal(
    points: ArrayLike,
    proposal: dict[str, Any],
    selected_indices: ArrayLike | None = None,
) -> tuple[NDArray[np.float64], NDArray[np.int64]]:
    """Create a derived point cloud from an explicitly reviewed removal mask."""
    cloud = _points(points, "scan")
    if (
        proposal.get("status") != "REVIEW_REQUIRED"
        or not proposal.get("candidate_created") is False
    ):
        raise ValueError("FIXTURE_PROPOSAL_NOT_REVIEWABLE")
    allowed = np.asarray(proposal.get("removed_indices", ()), dtype=np.int64)
    selected = (
        allowed
        if selected_indices is None
        else np.asarray(selected_indices, dtype=np.int64)
    )
    if (
        selected.ndim != 1
        or len(np.unique(selected)) != len(selected)
        or np.any(selected < 0)
        or np.any(selected >= len(cloud))
        or not set(map(int, selected)).issubset(set(map(int, allowed)))
    ):
        raise ValueError("REMOVAL_SELECTION_OUTSIDE_PROPOSAL")
    keep = np.ones(len(cloud), dtype=bool)
    keep[selected] = False
    return cloud[keep].copy(), selected.copy()


def _mirror_support_ratio(
    cloud: NDArray[np.float64],
    plane_point: NDArray[np.float64],
    plane_normal: NDArray[np.float64],
    reliable_side: int,
    scale: float,
) -> tuple[float, float]:
    signed = (cloud - plane_point) @ plane_normal
    source = cloud[signed * reliable_side > scale * 1e-4]
    if len(source) < 6:
        return 0.0, max(scale * 0.0015, 1e-6)
    sample = _deterministic_sample(source, 1200)
    reflected = (
        sample - 2 * ((sample - plane_point) @ plane_normal)[:, None] * plane_normal
    )
    tree = cKDTree(cloud)
    spacing = tree.query(_deterministic_sample(cloud, min(len(cloud), 1200)), k=2)[0][
        :, 1
    ]
    tolerance = min(max(scale * 0.0015, float(np.median(spacing)) * 1.2), scale * 0.004)
    distances = tree.query(reflected, k=1)[0]
    return float(np.mean(distances <= tolerance)), tolerance


def propose_mirror_completion(
    points: ArrayLike,
    *,
    plane_point: ArrayLike | None = None,
    plane_normal: ArrayLike | None = None,
    excluded_regions: Any = None,
    reliable_side: int = 1,
) -> dict[str, Any]:
    cloud = _points(points, "scan")
    auto_plane = plane_point is None or plane_normal is None
    if auto_plane:
        centered = cloud - cloud.mean(axis=0)
        _, vectors = np.linalg.eigh(np.cov(centered.T))
        inferred_point = cloud.mean(axis=0)
        plane_point = inferred_point
        diagonal = max(float(np.linalg.norm(np.ptp(cloud, axis=0))), 1e-9)
        scored: list[tuple[float, NDArray[np.float64], float]] = []
        for candidate in vectors.T:
            candidate = _unit(candidate, "plane_normal")
            score, tolerance = _mirror_support_ratio(
                cloud, inferred_point, candidate, reliable_side, diagonal
            )
            scored.append((score, candidate, tolerance))
        scored.sort(key=lambda item: item[0], reverse=True)
        support, inferred_normal, tolerance = scored[0]
        plane_normal = inferred_normal
        margin = support - scored[1][0]
        if support < 0.65 or margin < 0.05:
            return {
                "status": "NEEDS_CLARIFICATION",
                "reason": "SYMMETRY_EVIDENCE_WEAK"
                if support < 0.65
                else "MIRROR_PLANE_AMBIGUOUS",
                "question": "Je navržená rovina správná, nebo má díl záměrně nesouměrné prvky?",
                "plane": {
                    "point": inferred_point.tolist(),
                    "normal": inferred_normal.tolist(),
                    "source": "AUTO_SYMMETRY_CHECK",
                },
                "axis_candidates": [
                    {"normal": candidate.tolist(), "support_ratio": score}
                    for score, candidate, _ in scored
                ],
                "symmetry_support_ratio": support,
                "confidence": support,
                "added_points": [],
                "added_count": 0,
                "added_preview": [],
                "unknown_regions": [],
                "source_unchanged": True,
                "candidate_created": False,
            }
    else:
        diagonal = max(float(np.linalg.norm(np.ptp(cloud, axis=0))), 1e-9)
    if plane_point is None or plane_normal is None:
        raise ValueError("MIRROR_PLANE_INVALID")
    point = np.asarray(plane_point, dtype=np.float64)
    normal = _unit(plane_normal, "plane_normal")
    if (
        point.shape != (3,)
        or not np.isfinite(point).all()
        or reliable_side not in (-1, 1)
    ):
        raise ValueError("MIRROR_PLANE_INVALID")
    signed = (cloud - point) @ normal
    scale = max(float(np.linalg.norm(np.ptp(cloud, axis=0))), 1e-9)
    epsilon = scale * 1e-4
    source_indices = np.flatnonzero(signed * reliable_side > epsilon)
    if len(source_indices) < max(6, int(len(cloud) * 0.08)):
        return {
            "status": "NEEDS_CLARIFICATION",
            "reason": "UNRELIABLE_HALF",
            "question": "Kterou stranu skenu mám použít jako spolehlivou předlohu?",
            "added_points": [],
            "confidence": None,
            "candidate_created": False,
        }
    source = cloud[source_indices]
    reflected = source - 2 * ((source - point) @ normal)[:, None] * normal
    keep = [not _excluded(p, excluded_regions) for p in reflected]
    reflected = reflected[np.asarray(keep, dtype=bool)]
    if not len(reflected):
        return {
            "status": "NEEDS_REVIEW",
            "reason": "ALL_COMPLETION_EXCLUDED",
            "added_points": [],
            "confidence": 0.0,
            "candidate_created": False,
        }
    if auto_plane:
        support, tolerance = _mirror_support_ratio(
            cloud, point, normal, reliable_side, scale
        )
        confidence = support
    else:
        support, tolerance = _mirror_support_ratio(
            cloud, point, normal, reliable_side, scale
        )
        confidence = None
    distances = cKDTree(cloud).query(reflected, k=1)[0]
    reflected = reflected[distances > tolerance]
    if not len(reflected):
        return {
            "status": "NEEDS_REVIEW",
            "reason": "NO_MISSING_SURFACE",
            "plane": {
                "point": point.tolist(),
                "normal": normal.tolist(),
                "source": "AUTO_SYMMETRY_CHECK" if auto_plane else "USER_CONFIRMED",
            },
            "added_points": [],
            "added_count": 0,
            "added_preview": [],
            "symmetry_support_ratio": support,
            "confidence": confidence,
            "unknown_regions": [],
            "source_unchanged": True,
            "candidate_created": False,
        }
    inferred_region = _region_bounds(reflected)
    inferred_region.update(
        {
            "kind": "inferred_mirror_region",
            "directly_scanned": False,
            "meaning": "Odhad odrazem; oblast nebyla přímo naskenována.",
        }
    )
    return {
        "status": "REVIEW_REQUIRED",
        "reason": "USER_CONFIRMATION_REQUIRED",
        "plane": {
            "point": point.tolist(),
            "normal": normal.tolist(),
            "source": "AUTO_SYMMETRY_CHECK" if auto_plane else "USER_CONFIRMED",
        },
        "added_points": reflected.tolist(),
        "excluded_regions": list(excluded_regions or ()),
        "added_count": len(reflected),
        "added_preview": reflected[:128].tolist(),
        "unknown_regions": [inferred_region],
        "confidence": confidence,
        "symmetry_support_ratio": support,
        "source_unchanged": True,
        "candidate_created": False,
    }


def apply_mirror_completion(
    points: ArrayLike, proposal: dict[str, Any], *, confirmed: bool
) -> NDArray[np.float64]:
    if not confirmed:
        raise ValueError("SYMMETRY_CONFIRMATION_REQUIRED")
    if proposal.get("status") != "REVIEW_REQUIRED":
        raise ValueError("MIRROR_PROPOSAL_NOT_REVIEWABLE")
    source = _points(points, "scan")
    added = _points(proposal.get("added_points", ()), "proposal", minimum=1)
    return np.vstack((source, added))


def propose_mirror_mesh(
    vertices: ArrayLike,
    faces: ArrayLike,
    *,
    plane_point: ArrayLike,
    plane_normal: ArrayLike,
    excluded_regions: Any = None,
    reliable_side: int = 1,
) -> dict[str, Any]:
    """Propose reflected source triangles, conservatively refusing ambiguous overlap.

    This is geometric evidence for a preview, not proof of design symmetry or
    a CAD candidate. Bounding-box overlap may reject valid additions; it must
    never be interpreted as proof that an empty region was actually missing.
    """
    points = _points(vertices, "mesh", minimum=3)
    indices = np.asarray(faces)
    if (
        indices.ndim != 2
        or indices.shape[1:] != (3,)
        or len(indices) == 0
        or not np.issubdtype(indices.dtype, np.integer)
        or np.any(indices < 0)
        or np.any(indices >= len(points))
    ):
        raise ValueError("INVALID_MESH_FACES")
    if len(indices) > 250_000:
        return {
            "status": "NEEDS_REVIEW",
            "reason": "MESH_REVIEW_TOO_COMPLEX",
            "question": "Síť je pro tuto kontrolu příliš hustá. Můžete dodat jednodušší sken se zachovanými detaily?",
            "source_unchanged": True,
            "candidate_created": False,
        }
    point = np.asarray(plane_point, dtype=np.float64)
    normal = _unit(plane_normal, "plane_normal")
    if (
        point.shape != (3,)
        or not np.isfinite(point).all()
        or reliable_side not in (-1, 1)
    ):
        raise ValueError("MIRROR_PLANE_INVALID")
    exclusions = _validated_protected_regions(excluded_regions)
    triangles = points[indices]
    areas = np.linalg.norm(
        np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]),
        axis=1,
    )
    if np.any(~np.isfinite(areas)) or np.any(areas <= 1e-12):
        raise ValueError("DEGENERATE_MESH_FACES")
    diagonal = max(float(np.linalg.norm(np.ptp(points, axis=0))), 1e-9)
    tolerance = max(diagonal * 1e-8, 1e-10)
    signed = (triangles - point) @ normal * reliable_side
    crossing_count = int(
        np.count_nonzero(
            (signed.min(axis=1) < -tolerance) & (signed.max(axis=1) > tolerance)
        )
    )
    eligible = np.flatnonzero(np.all(signed > tolerance, axis=1))
    reflected = (
        triangles[eligible]
        - 2 * ((triangles[eligible] - point) @ normal)[..., None] * normal
    )
    reflected = reflected[:, [0, 2, 1], :]
    lower, upper = triangles.min(axis=1), triangles.max(axis=1)
    centers = (lower + upper) * 0.5
    radii = np.linalg.norm((upper - lower) * 0.5, axis=1)
    tree = cKDTree(centers)
    max_radius = float(radii.max())
    selected, support_candidates, overlap_count, protected_count = [], [], 0, 0
    for i, tri in enumerate(reflected):
        lo, hi = tri.min(axis=0), tri.max(axis=0)
        source_lo, source_hi = lower[eligible[i]], upper[eligible[i]]
        if any(
            (np.all(lo <= center + radius) and np.all(hi >= center - radius))
            or (
                np.all(source_lo <= center + radius)
                and np.all(source_hi >= center - radius)
            )
            for center, radius in exclusions
        ):
            protected_count += 1
            continue
        support_candidates.append(i)
        center = (lo + hi) * 0.5
        radius = float(np.linalg.norm((hi - lo) * 0.5))
        neighbors = tree.query_ball_point(
            center, radius + max_radius + math.sqrt(3) * tolerance
        )
        if len(neighbors) > 5_000:
            return {
                "status": "NEEDS_REVIEW",
                "reason": "MESH_OVERLAP_AMBIGUOUS",
                "question": "Plochy se překrývají nejednoznačně. Můžete oblast doplnit dalším skenem?",
                "source_unchanged": True,
                "candidate_created": False,
            }
        neighbors = np.asarray(neighbors, dtype=np.int64)
        if len(neighbors) and np.any(
            np.all(lower[neighbors] <= hi + tolerance, axis=1)
            & np.all(upper[neighbors] >= lo - tolerance, axis=1)
        ):
            overlap_count += 1
            continue
        selected.append(i)
    selected_indices = np.asarray(selected, dtype=np.int64)
    support_candidate_indices = np.asarray(support_candidates, dtype=np.int64)
    opposite = np.flatnonzero(np.all(signed < -tolerance, axis=1))
    support_ratio, supported_count = 0.0, 0
    if len(support_candidate_indices) and len(opposite):
        comparison = review_fixture_mesh_faces(
            reflected[support_candidate_indices],
            triangles[opposite],
            tolerance=max(diagonal * 0.0015, 1e-6),
        )
        supported = comparison["proposed_faces"]
        source_areas = areas[eligible[support_candidate_indices]]
        support_ratio = float(source_areas[supported].sum() / source_areas.sum())
        supported_count = len(supported)
    supported = supported_count >= 2 and support_ratio >= 0.7
    status = (
        ("REVIEW_REQUIRED" if supported else "PREVIEW_ONLY")
        if len(selected_indices)
        else "NEEDS_REVIEW"
    )
    return {
        "status": status,
        "reason": (
            "USER_CONFIRMATION_REQUIRED" if supported else "SYMMETRY_EVIDENCE_REQUIRED"
        )
        if len(selected_indices)
        else "NO_UNAMBIGUOUS_MISSING_FACES",
        "source_face_indices": eligible[selected_indices],
        "added_triangles": reflected[selected_indices],
        "overlap_face_count": overlap_count,
        "protected_face_count": protected_count,
        "crossing_face_count": crossing_count,
        "symmetry_evidence": "SAMPLED_MESH_SUPPORT",
        "support_ratio": support_ratio,
        "supported_face_count": supported_count,
        "support_search_complete": False,
        "source_unchanged": True,
        "candidate_created": False,
    }


def validate_mirror_against_original(
    original_vertices: ArrayLike,
    original_faces: ArrayLike,
    reduced_vertices: ArrayLike,
    reduced_faces: ArrayLike,
    added_triangles: ArrayLike,
    *,
    plane_point: ArrayLike,
    plane_normal: ArrayLike,
    excluded_regions: Any = None,
) -> dict[str, Any]:
    """Reject additions overlapping the original and estimate original-surface support.

    The support search samples triangle vertices/centres and is not exhaustive;
    bounding-box collision checks may reject safe faces but never approve a
    face whose bounding box intersects a source face's bounding box.
    """
    original = _points(original_vertices, "original_mesh", minimum=3)
    reduced = _points(reduced_vertices, "reduced_mesh", minimum=3)
    of = np.asarray(original_faces)
    rf = np.asarray(reduced_faces)
    for indices, vertices in ((of, original), (rf, reduced)):
        if (
            indices.ndim != 2
            or indices.shape[1:] != (3,)
            or not len(indices)
            or not np.issubdtype(indices.dtype, np.integer)
            or np.any(indices < 0)
            or np.any(indices >= len(vertices))
        ):
            raise ValueError("INVALID_MESH_FACES")
    additions = np.asarray(added_triangles, dtype=np.float64)
    if (
        additions.ndim != 3
        or additions.shape[1:] != (3, 3)
        or not np.isfinite(additions).all()
    ):
        raise ValueError("INVALID_MESH_TRIANGLES")
    point = np.asarray(plane_point, dtype=np.float64)
    normal = _unit(plane_normal, "plane_normal")
    if point.shape != (3,) or not np.isfinite(point).all():
        raise ValueError("MIRROR_PLANE_INVALID")
    _validated_protected_regions(excluded_regions)
    diagonal = max(float(np.linalg.norm(np.ptp(original, axis=0))), 1e-9)
    tolerance = max(diagonal * 1e-8, 1e-10)
    old = original[of]
    new = reduced[rf]
    source = new[np.all(((new - point) @ normal) > tolerance, axis=1)]
    target = old[np.all(((old - point) @ normal) < -tolerance, axis=1)]
    reflected = source - 2 * ((source - point) @ normal)[..., None] * normal
    reflected = reflected[:, [0, 2, 1], :]
    if excluded_regions and len(source):
        protected = protected_mesh_face_mask(
            source, excluded_regions
        ) | protected_mesh_face_mask(reflected, excluded_regions)
        reflected = reflected[~protected]
    support_ratio, supported_count = 0.0, 0
    if len(reflected) and len(target):
        matches = review_fixture_mesh_faces(
            reflected, target, tolerance=max(diagonal * 0.0015, 1e-6)
        )
        areas = np.linalg.norm(
            np.cross(
                reflected[:, 1] - reflected[:, 0], reflected[:, 2] - reflected[:, 0]
            ),
            axis=1,
        )
        total_area = float(areas.sum())
        if total_area > 0:
            support_ratio = float(areas[matches["proposed_faces"]].sum() / total_area)
            supported_count = len(matches["proposed_faces"])
    lower, upper = old.min(axis=1), old.max(axis=1)
    centers = (lower + upper) * 0.5
    radii = np.linalg.norm((upper - lower) * 0.5, axis=1)
    tree, max_radius = cKDTree(centers), float(radii.max())
    safe = []
    for i, triangle in enumerate(additions):
        lo, hi = triangle.min(axis=0), triangle.max(axis=0)
        center = (lo + hi) * 0.5
        radius = float(np.linalg.norm((hi - lo) * 0.5))
        neighbors = tree.query_ball_point(
            center, radius + max_radius + math.sqrt(3) * tolerance
        )
        if len(neighbors) > 5_000:
            raise ValueError("MESH_OVERLAP_AMBIGUOUS")
        neighbors = np.asarray(neighbors, dtype=np.int64)
        if len(neighbors) and np.any(
            np.all(lower[neighbors] <= hi + tolerance, axis=1)
            & np.all(upper[neighbors] >= lo - tolerance, axis=1)
        ):
            continue
        safe.append(i)
    return {
        "support_ratio": support_ratio,
        "supported_face_count": supported_count,
        "safe_added_indices": np.asarray(safe, dtype=np.int64),
        "overlap_face_count": len(additions) - len(safe),
        "search_complete": False,
    }


def propose_mirror_cross(
    points: ArrayLike,
    *,
    cross_origin: ArrayLike | None = None,
    normal_u: ArrayLike | None = None,
    normal_v: ArrayLike | None = None,
    excluded_regions: Any = None,
) -> dict[str, Any]:
    """Compare four quadrants using two perpendicular reflections, not 90° rotation.

    This is an advisory alignment and sampled comparison only. It does not
    create consensus geometry or a CAD candidate.
    """
    cloud = _points(points, "scan", minimum=24)
    exclusions = _validated_protected_regions(excluded_regions)
    keep = np.ones(len(cloud), dtype=bool)
    for center, radius in exclusions:
        keep &= np.linalg.norm(cloud - center, axis=1) > radius
    filtered = cloud[keep]
    if len(filtered) < 24:
        raise ValueError("INSUFFICIENT_UNPROTECTED_POINTS")
    auto = cross_origin is None and normal_u is None and normal_v is None
    if not auto and (cross_origin is None or normal_u is None or normal_v is None):
        raise ValueError("CROSS_DEFINITION_INCOMPLETE")
    axis_candidates: list[
        tuple[
            NDArray[np.float64],
            NDArray[np.float64],
            NDArray[np.float64],
            tuple[int, int] | None,
        ]
    ] = []
    centered = filtered - filtered.mean(axis=0)
    values, vectors = np.linalg.eigh(np.cov(centered.T))
    order = np.argsort(values)[::-1]
    values, vectors = values[order], vectors[:, order]
    if auto:
        center = filtered.mean(axis=0)
        for first_index, second_index in ((0, 1), (0, 2), (1, 2)):
            first = _unit(vectors[:, first_index], "normal_u")
            second = _unit(vectors[:, second_index], "normal_v")
            projections = centered @ np.column_stack((first, second))
            low, high = np.quantile(projections, [0.01, 0.99], axis=0)
            candidate_origin = center + ((low + high) * 0.5) @ np.stack((first, second))
            axis_candidates.append(
                (candidate_origin, first, second, (first_index, second_index))
            )
    else:
        if cross_origin is None or normal_u is None or normal_v is None:
            raise ValueError("CROSS_DEFINITION_INCOMPLETE")
        origin = np.asarray(cross_origin, dtype=np.float64)
        u, v = _unit(normal_u, "normal_u"), _unit(normal_v, "normal_v")
        if (
            origin.shape != (3,)
            or not np.isfinite(origin).all()
            or abs(float(u @ v)) > 1e-6
        ):
            raise ValueError("CROSS_DEFINITION_INVALID")
        axis_candidates = [(origin, u, v, None)]
    if not np.isfinite(values).all() or values[0] <= 0:
        raise ValueError("CROSS_GEOMETRY_INVALID")
    diagonal = max(float(np.linalg.norm(np.ptp(filtered, axis=0))), 1e-9)
    tolerance = max(diagonal * 0.004, 1e-8)

    def assess(
        center: NDArray[np.float64],
        first: NDArray[np.float64],
        second: NDArray[np.float64],
    ) -> tuple[float, list[int], list[float], float]:
        rel = filtered - center
        x, y = rel @ first, rel @ second
        quadrants = (x >= 0).astype(int) + 2 * (y >= 0).astype(int)
        quadrant_indices = [np.flatnonzero(quadrants == q) for q in range(4)]
        trees: list[cKDTree | None] = [
            cKDTree(filtered[indices]) if len(indices) else None
            for indices in quadrant_indices
        ]
        counts, scores = [], []
        for quadrant in range(4):
            chosen = quadrant_indices[quadrant]
            counts.append(len(chosen))
            if not len(chosen):
                scores.append(0.0)
                continue
            if len(chosen) > 400:
                chosen = chosen[np.linspace(0, len(chosen) - 1, 400, dtype=np.int64)]
            pts, px, py = filtered[chosen], x[chosen], y[chosen]
            transforms = (
                pts - 2 * px[:, None] * first,
                pts - 2 * py[:, None] * second,
                pts - 2 * px[:, None] * first - 2 * py[:, None] * second,
            )
            matched, observed = 0, 0
            for reflection, transformed in enumerate(transforms, start=1):
                valid = np.ones(len(transformed), dtype=bool)
                for protected_center, radius in exclusions:
                    valid &= (
                        np.linalg.norm(transformed - protected_center, axis=1) > radius
                    )
                if valid.any():
                    target_tree = trees[quadrant ^ reflection]
                    if target_tree is not None:
                        distances = target_tree.query(
                            transformed[valid], k=1, workers=1
                        )[0]
                        matched += int(np.count_nonzero(distances <= tolerance))
                    observed += int(np.count_nonzero(valid))
            scores.append(matched / observed if observed else 0.0)
        balance = min(counts) / max(counts) if max(counts) else 0.0
        return float(np.mean(scores)), counts, scores, float(balance)

    alternatives: list[dict[str, Any]] = []
    for base_origin, base_u, base_v, axis_indices in axis_candidates:
        initial = assess(base_origin, base_u, base_v)
        best, best_origin, best_u, best_v, best_angle = (
            initial,
            base_origin,
            base_u,
            base_v,
            0.0,
        )
        if auto and initial[3] >= 0.35:
            projected = centered @ np.column_stack((base_u, base_v))
            extents = np.ptp(projected, axis=0)
            for degrees in (-4.0, -3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0, 4.0):
                angle = math.radians(degrees)
                rotated_u = math.cos(angle) * base_u + math.sin(angle) * base_v
                rotated_v = -math.sin(angle) * base_u + math.cos(angle) * base_v
                for dx in (-0.02, 0.0, 0.02):
                    for dy in (-0.02, 0.0, 0.02):
                        shifted = (
                            base_origin
                            + dx * extents[0] * base_u
                            + dy * extents[1] * base_v
                        )
                        candidate = assess(shifted, rotated_u, rotated_v)
                        if candidate[0] > best[0] + 0.005 and candidate[3] >= 0.35:
                            best = candidate
                            best_origin, best_u, best_v, best_angle = (
                                shifted,
                                rotated_u,
                                rotated_v,
                                degrees,
                            )
        alternatives.append(
            {
                "quality": best[0],
                "assessment": best,
                "origin": best_origin,
                "normal_u": best_u,
                "normal_v": best_v,
                "angle": best_angle,
                "initial_origin": base_origin,
                "initial_u": base_u,
                "initial_v": base_v,
                "axis_indices": axis_indices,
            }
        )
    alternatives.sort(
        key=lambda item: (item["quality"], item["assessment"][3]), reverse=True
    )
    selected = alternatives[0]
    best = selected["assessment"]
    origin, u, v = selected["origin"], selected["normal_u"], selected["normal_v"]
    initial_origin, initial_u, initial_v = (
        selected["initial_origin"],
        selected["initial_u"],
        selected["initial_v"],
    )
    best_angle = selected["angle"]
    initial = assess(initial_origin, initial_u, initial_v)
    axis_alternatives = [
        {
            "origin": item["origin"].tolist(),
            "normals": [item["normal_u"].tolist(), item["normal_v"].tolist()],
            "confidence": float(min(item["assessment"][0], min(item["assessment"][2]))),
        }
        for item in alternatives[:3]
    ]
    avg, counts, similarities, balance = best
    if initial[3] < 0.35 or balance < 0.35:
        status, reason = "NEEDS_CLARIFICATION", "FOUR_QUADRANT_IMBALANCE"
        question = "Jedna část má výrazně méně bodů. Je sken neúplný, nebo jde o záměrnou nesouměrnost?"
    elif avg < 0.68 or min(similarities) < 0.55:
        status, reason = "NEEDS_CLARIFICATION", "CROSS_SYMMETRY_WEAK"
        question = (
            "Jsou navržené dvě osy správně, nebo má díl záměrně nesouměrné části?"
        )
    else:
        status, reason, question = "REVIEW_REQUIRED", "USER_CONFIRMATION_REQUIRED", None
    consensus = propose_cross_consensus(
        cloud,
        cross_origin=origin,
        normal_u=u,
        normal_v=v,
        tolerance=tolerance,
        excluded_regions=excluded_regions,
    )
    consensus_points = consensus.pop("consensus_points")
    partial_points = consensus.pop("partial_inferred_points")
    consensus.pop("supporting_indices")
    consensus.pop("partial_supporting_indices")
    consensus.pop("partial_missing_quadrants")
    sample: NDArray[np.int64] = (
        np.linspace(
            0,
            len(consensus_points) - 1,
            min(len(consensus_points), 128),
            dtype=np.int64,
        )
        if len(consensus_points)
        else np.empty(0, dtype=np.int64)
    )
    consensus["preview_points"] = consensus_points[sample].tolist()
    partial_sample: NDArray[np.int64] = (
        np.linspace(
            0, len(partial_points) - 1, min(len(partial_points), 128), dtype=np.int64
        )
        if len(partial_points)
        else np.empty(0, dtype=np.int64)
    )
    consensus["partial_preview_points"] = partial_points[partial_sample].tolist()
    return {
        "status": status,
        "reason": reason,
        "question": question,
        "kind": "MIRROR_CROSS",
        "cross": {
            "origin": origin.tolist(),
            "normals": [u.tolist(), v.tolist()],
            "axis": _unit(np.cross(u, v), "cross_axis").tolist(),
            "source": "AUTO_SYMMETRY_CHECK" if auto else "USER_DEFINED",
        },
        "initial_cross": {
            "origin": initial_origin.tolist(),
            "normals": [initial_u.tolist(), initial_v.tolist()],
        },
        "suggested_adjustment": {
            "translation": (origin - initial_origin).tolist(),
            "in_plane_rotation_degrees": best_angle,
        },
        "axis_alternatives": axis_alternatives,
        "quadrant_similarity": similarities,
        "quadrant_counts": counts,
        "quadrant_balance": balance,
        "confidence": float(min(avg, min(similarities))),
        "sample_size": sum(min(n, 400) for n in counts),
        "tolerance": tolerance,
        "protected_count": int((~keep).sum()),
        "consensus": consensus,
        "unknown_regions": [
            {"reason": "UNOBSERVED_SOURCE_SURFACE", "status": "UNKNOWN"}
        ],
        "uncertainty": [
            "Porovnání je orientační; společnou geometrii zatím nevytváří."
        ],
        "repair_available": False,
        "source_unchanged": True,
        "candidate_created": False,
    }


def propose_cross_consensus(
    points: ArrayLike,
    *,
    cross_origin: ArrayLike,
    normal_u: ArrayLike,
    normal_v: ArrayLike,
    tolerance: float,
    excluded_regions: Any = None,
) -> dict[str, Any]:
    """Find unambiguous four-way point correspondences for an advisory preview.

    Only mutually nearest samples from all four reflected quadrants contribute.
    This does not construct surfaces, fill occlusions, or approve a CAD model.
    """
    cloud = _points(points, "scan", minimum=4)
    origin = np.asarray(cross_origin, dtype=np.float64)
    u, v = _unit(normal_u, "normal_u"), _unit(normal_v, "normal_v")
    if (
        origin.shape != (3,)
        or not np.isfinite(origin).all()
        or abs(float(u @ v)) > 1e-6
        or not np.isfinite(tolerance)
        or tolerance <= 0
    ):
        raise ValueError("CROSS_DEFINITION_INVALID")
    exclusions = _validated_protected_regions(excluded_regions)
    relative = cloud - origin
    x, y = relative @ u, relative @ v
    quadrants = (x >= 0).astype(int) + 2 * (y >= 0).astype(int)
    # Points on either plane have no unique source quadrant.
    eligible = (np.abs(x) > tolerance * 1e-6) & (np.abs(y) > tolerance * 1e-6)
    folded = (
        cloud - 2 * np.minimum(x, 0)[:, None] * u - 2 * np.minimum(y, 0)[:, None] * v
    )
    indices = [np.flatnonzero(eligible & (quadrants == q)) for q in range(4)]
    trees: list[cKDTree | None] = [
        cKDTree(folded[ids]) if len(ids) else None for ids in indices
    ]
    basis = np.column_stack((u, v, np.cross(u, v)))
    groups: list[list[int]] = []
    centers: list[NDArray[np.float64]] = []
    protected: set[int] = set()
    if all(tree is not None for tree in trees):
        populated_trees = [tree for tree in trees if tree is not None]
        anchors = indices[0]
        strict_candidates = np.full((len(anchors), 3), -1, dtype=np.int64)
        active_positions = np.arange(len(anchors), dtype=np.int64)
        for q in range(1, 4):
            if not len(active_positions):
                break
            distances, nearest = populated_trees[q].query(
                folded[anchors[active_positions]],
                k=2,
                distance_upper_bound=tolerance,
            )
            forward_ok = np.isfinite(distances[:, 0]) & (
                distances[:, 1] > distances[:, 0] + tolerance * 0.1
            )
            forward_rows = np.flatnonzero(forward_ok)
            if not len(forward_rows):
                active_positions = active_positions[:0]
                break

            candidates = indices[q][nearest[forward_rows, 0]]
            back_distances, back = populated_trees[0].query(
                folded[candidates], k=2, distance_upper_bound=tolerance
            )
            back_rows = np.flatnonzero(np.isfinite(back_distances[:, 0]))
            mutual_ok = np.zeros(len(candidates), dtype=bool)
            mutual_ok[back_rows] = (
                anchors[back[back_rows, 0]]
                == anchors[active_positions[forward_rows[back_rows]]]
            ) & (
                back_distances[back_rows, 1]
                > back_distances[back_rows, 0] + tolerance * 0.1
            )
            accepted_rows = forward_rows[mutual_ok]
            active_positions = active_positions[accepted_rows]
            strict_candidates[active_positions, q - 1] = candidates[mutual_ok]

        for anchor_position in active_positions:
            group = [int(anchors[anchor_position]), *strict_candidates[anchor_position]]
            median = (
                origin + np.median((folded[group] - origin) @ basis, axis=0) @ basis.T
            )
            if np.any(np.linalg.norm(folded[group] - median, axis=1) > tolerance):
                continue
            mx, my = (median - origin) @ u, (median - origin) @ v
            reflected = np.array(
                [
                    median - 2 * mx * u - 2 * my * v,
                    median - 2 * my * v,
                    median - 2 * mx * u,
                    median,
                ]
            )
            if any(
                np.any(
                    np.linalg.norm(
                        np.concatenate((cloud[group], reflected)) - center, axis=1
                    )
                    <= radius
                )
                for center, radius in exclusions
            ):
                protected.update(group)
                continue
            groups.append(group)
            centers.extend(reflected)
    # Three independent quadrants can suggest a location in the fourth. This
    # is only an inferred point, never proof that the surface is missing.
    matches = {}
    for src in range(4):
        for dst in range(4):
            target_tree = trees[dst]
            if src == dst or target_tree is None or not len(indices[src]):
                continue
            distances, nearest = target_tree.query(
                folded[indices[src]], k=2, distance_upper_bound=tolerance
            )
            matches[src, dst] = (distances, nearest)
    partial_groups, inferred, missing_quadrants = [], [], []
    for src in range(4):
        for pos, anchor in enumerate(indices[src]):
            partial_group = {src: (pos, int(anchor))}
            ambiguous = False
            for dst in range(4):
                if dst == src or (src, dst) not in matches:
                    continue
                distances, nearest = matches[src, dst]
                first, second = distances[pos]
                if not np.isfinite(first):
                    continue
                if second <= first + tolerance * 0.1:
                    ambiguous = True
                    break
                dst_pos = int(nearest[pos, 0])
                reverse_distances, reverse_nearest = matches[dst, src]
                if (
                    int(reverse_nearest[dst_pos, 0]) != pos
                    or reverse_distances[dst_pos, 1]
                    <= reverse_distances[dst_pos, 0] + tolerance * 0.1
                ):
                    ambiguous = True
                    break
                partial_group[dst] = (dst_pos, int(indices[dst][dst_pos]))
            if ambiguous or len(partial_group) != 3 or src != min(partial_group):
                continue
            # All three observations must be mutually unique, not merely
            # independently close to the chosen anchor.
            for left in partial_group:
                for right in partial_group:
                    if left == right:
                        continue
                    distances, nearest = matches[left, right]
                    lp, rp = partial_group[left][0], partial_group[right][0]
                    if (
                        not np.isfinite(distances[lp, 0])
                        or int(nearest[lp, 0]) != rp
                        or distances[lp, 1] <= distances[lp, 0] + tolerance * 0.1
                    ):
                        ambiguous = True
            if ambiguous:
                continue
            source_indices = [item[1] for item in partial_group.values()]
            median = (
                origin
                + np.median((folded[source_indices] - origin) @ basis, axis=0) @ basis.T
            )
            if np.any(
                np.linalg.norm(folded[source_indices] - median, axis=1) > tolerance
            ):
                continue
            missing = next(q for q in range(4) if q not in partial_group)
            mx, my = (median - origin) @ u, (median - origin) @ v
            target = (
                median
                - (0 if missing & 1 else 2 * mx) * u
                - (0 if missing & 2 else 2 * my) * v
            )
            if any(
                np.any(
                    np.linalg.norm(
                        np.vstack((cloud[source_indices], target)) - center, axis=1
                    )
                    <= radius
                )
                for center, radius in exclusions
            ):
                continue
            partial_groups.append(source_indices)
            inferred.append(target)
            missing_quadrants.append(missing)
    group_array = np.asarray(groups, dtype=np.int64).reshape(-1, 4)
    center_array = np.asarray(centers, dtype=np.float64).reshape(-1, 3)
    return {
        "status": "PREVIEW_ONLY" if len(groups) else "NEEDS_CLARIFICATION",
        "group_count": len(groups),
        "supporting_indices": group_array,
        "consensus_points": center_array,
        "protected_source_count": len(protected),
        "partial_group_count": len(partial_groups),
        "partial_supporting_indices": np.asarray(
            partial_groups, dtype=np.int64
        ).reshape(-1, 3),
        "partial_missing_quadrants": np.asarray(missing_quadrants, dtype=np.int64),
        "partial_inferred_points": np.asarray(inferred, dtype=np.float64).reshape(
            -1, 3
        ),
        "unknown_source_count": len(cloud) - 4 * len(groups) - len(protected),
        "source_unchanged": True,
        "candidate_created": False,
    }


def propose_cross_mesh(
    vertices: ArrayLike,
    faces: ArrayLike,
    *,
    cross_origin: ArrayLike,
    normal_u: ArrayLike,
    normal_v: ArrayLike,
    tolerance: float,
    excluded_regions: Any = None,
) -> dict[str, Any]:
    """Preview missing triangles supported by three mutually matching quadrants.

    This evidence does not establish a missing surface or create a candidate.
    Any ambiguous correspondence or possible overlap is rejected.
    """
    from itertools import permutations

    points = _points(vertices, "mesh", minimum=3)
    indices = np.asarray(faces)
    if (
        indices.ndim != 2
        or indices.shape[1:] != (3,)
        or not len(indices)
        or not np.issubdtype(indices.dtype, np.integer)
        or np.any(indices < 0)
        or np.any(indices >= len(points))
    ):
        raise ValueError("INVALID_MESH_FACES")
    if len(indices) > 20_000:
        raise ValueError("MESH_REVIEW_TOO_COMPLEX")
    origin = np.asarray(cross_origin, dtype=np.float64)
    u, v = _unit(normal_u, "normal_u"), _unit(normal_v, "normal_v")
    if (
        origin.shape != (3,)
        or not np.isfinite(origin).all()
        or abs(float(u @ v)) > 1e-6
        or not np.isfinite(tolerance)
        or tolerance <= 0
    ):
        raise ValueError("CROSS_DEFINITION_INVALID")
    _validated_protected_regions(excluded_regions)
    triangles = points[indices]
    areas = np.linalg.norm(
        np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]),
        axis=1,
    )
    if np.any(~np.isfinite(areas)) or np.any(areas <= 1e-12):
        raise ValueError("DEGENERATE_MESH_FACES")
    rel = triangles - origin
    sx, sy = rel @ u, rel @ v
    epsilon = max(float(np.linalg.norm(np.ptp(points, axis=0))) * 1e-8, 1e-10)
    eligible = (np.all(sx > epsilon, axis=1) | np.all(sx < -epsilon, axis=1)) & (
        np.all(sy > epsilon, axis=1) | np.all(sy < -epsilon, axis=1)
    )
    ids = np.flatnonzero(eligible)
    empty = {
        "status": "PREVIEW_ONLY",
        "reason": "NO_SUPPORTED_MISSING_FACES",
        "added_triangles": np.empty((0, 3, 3)),
        "source_face_indices": np.empty((0, 3), dtype=np.int64),
        "source_unchanged": True,
        "candidate_created": False,
    }
    if len(ids) < 4:
        return empty
    centers = triangles[ids].mean(axis=1)
    groups = propose_cross_consensus(
        centers,
        cross_origin=origin,
        normal_u=u,
        normal_v=v,
        tolerance=tolerance,
        excluded_regions=excluded_regions,
    )
    lower, upper = triangles.min(axis=1), triangles.max(axis=1)
    boxes = (lower + upper) * 0.5
    radii = np.linalg.norm((upper - lower) * 0.5, axis=1)
    tree, max_radius = cKDTree(boxes), float(radii.max())
    additions, sources = [], []
    for group, missing in zip(
        groups["partial_supporting_indices"], groups["partial_missing_quadrants"]
    ):
        face_ids = ids[group]
        folded = []
        for face_id in face_ids:
            tri = triangles[face_id]
            x, y = sx[face_id], sy[face_id]
            q = int(x.mean() > 0) + 2 * int(y.mean() > 0)
            canonical = (
                tri
                - 2 * np.minimum(x, 0)[:, None] * u
                - 2 * np.minimum(y, 0)[:, None] * v
            )
            if bool(q & 1) != bool(q & 2):
                canonical = canonical[[0, 2, 1]]
            folded.append(canonical)
        normals = np.cross(
            np.asarray(folded)[:, 1] - np.asarray(folded)[:, 0],
            np.asarray(folded)[:, 2] - np.asarray(folded)[:, 0],
        )
        normals /= np.linalg.norm(normals, axis=1)[:, None]
        if np.any(normals[1:] @ normals[0] < 0.95):
            continue
        aligned = [folded[0]]
        for tri in folded[1:]:
            options = []
            for order in permutations(range(3)):
                candidate = tri[list(order)]
                error = float(np.max(np.linalg.norm(candidate - folded[0], axis=1)))
                if error <= tolerance:
                    options.append((error, candidate))
            if len(options) != 1:
                break
            aligned.append(options[0][1])
        if len(aligned) != 3:
            continue
        canonical = np.median(np.asarray(aligned), axis=0)
        if np.any(np.linalg.norm(np.asarray(aligned) - canonical, axis=2) > tolerance):
            continue

        def reflect(
            tri: NDArray[np.float64], quadrant: int
        ) -> NDArray[np.float64]:
            x, y = (tri - origin) @ u, (tri - origin) @ v
            return (
                tri
                - (0 if quadrant & 1 else 2) * x[:, None] * u
                - (0 if quadrant & 2 else 2) * y[:, None] * v
            )

        all_quadrants = np.asarray([reflect(canonical, q) for q in range(4)])
        if np.any(
            protected_mesh_face_mask(
                np.concatenate((triangles[face_ids], all_quadrants)), excluded_regions
            )
        ):
            continue
        target = all_quadrants[int(missing)]
        if bool(int(missing) & 1) != bool(int(missing) & 2):
            target = target[[0, 2, 1]]
        lo, hi = target.min(axis=0), target.max(axis=0)
        neighbors = tree.query_ball_point(
            (lo + hi) * 0.5,
            float(np.linalg.norm((hi - lo) * 0.5)) + max_radius + epsilon,
        )
        if len(neighbors) > 5_000:
            continue
        if neighbors and np.any(
            np.all(lower[neighbors] <= hi + epsilon, axis=1)
            & np.all(upper[neighbors] >= lo - epsilon, axis=1)
        ):
            continue
        additions.append(target)
        sources.append(face_ids)
    return {
        **empty,
        "reason": "THREE_QUADRANT_EVIDENCE" if additions else empty["reason"],
        "added_triangles": np.asarray(additions, dtype=np.float64).reshape(-1, 3, 3),
        "source_face_indices": np.asarray(sources, dtype=np.int64).reshape(-1, 3),
    }


def validate_cross_against_original(
    original_vertices: ArrayLike,
    original_faces: ArrayLike,
    reduced_vertices: ArrayLike,
    reduced_faces: ArrayLike,
    added_triangles: ArrayLike,
    source_face_indices: ArrayLike,
    *,
    excluded_regions: Any = None,
) -> dict[str, Any]:
    """Reject unsupported sources and possible overlap with the original mesh.

    The support check uses a bounded nearest-face search. A miss remains
    unverified and is never treated as evidence that geometry is absent.
    """
    original = _points(original_vertices, "original_mesh", minimum=3)
    reduced = _points(reduced_vertices, "reduced_mesh", minimum=3)
    old_faces, new_faces = np.asarray(original_faces), np.asarray(reduced_faces)
    for faces, vertices in ((old_faces, original), (new_faces, reduced)):
        if (
            faces.ndim != 2
            or faces.shape[1:] != (3,)
            or not len(faces)
            or not np.issubdtype(faces.dtype, np.integer)
            or np.any(faces < 0)
            or np.any(faces >= len(vertices))
        ):
            raise ValueError("INVALID_MESH_FACES")
    added = np.asarray(added_triangles, dtype=np.float64)
    groups = np.asarray(source_face_indices)
    if (
        added.ndim != 3
        or added.shape[1:] != (3, 3)
        or not np.isfinite(added).all()
        or groups.shape != (len(added), 3)
        or not np.issubdtype(groups.dtype, np.integer)
        or np.any(groups < 0)
        or np.any(groups >= len(new_faces))
    ):
        raise ValueError("INVALID_CROSS_FACE_EVIDENCE")
    _validated_protected_regions(excluded_regions)
    if not len(added):
        return {
            "safe_added_indices": np.empty(0, dtype=np.int64),
            "unsupported_count": 0,
            "overlap_count": 0,
            "protected_count": 0,
            "search_complete": False,
        }
    source = reduced[new_faces[groups.reshape(-1)]].reshape(-1, 3, 3, 3)
    old = original[old_faces]
    diagonal = max(float(np.linalg.norm(np.ptp(original, axis=0))), 1e-9)
    support = review_fixture_mesh_faces(
        source.reshape(-1, 3, 3),
        old,
        tolerance=max(diagonal * 0.0015, 1e-6),
        respect_orientation=True,
    )
    supported_mask = np.zeros(len(added) * 3, dtype=bool)
    supported_mask[support["proposed_faces"]] = True
    supported = supported_mask.reshape(-1, 3).all(axis=1)
    protected = protected_mesh_face_mask(
        source.reshape(-1, 3, 3), excluded_regions
    ).reshape(-1, 3).any(axis=1) | protected_mesh_face_mask(added, excluded_regions)
    lower, upper = old.min(axis=1), old.max(axis=1)
    centers = (lower + upper) * 0.5
    radii = np.linalg.norm((upper - lower) * 0.5, axis=1)
    tree = cKDTree(centers)
    max_radius = float(radii.max())
    epsilon = max(diagonal * 1e-8, 1e-10)
    safe = []
    overlap_count = 0
    for i in np.flatnonzero(supported & ~protected):
        triangle = added[i]
        lo, hi = triangle.min(axis=0), triangle.max(axis=0)
        neighbors = tree.query_ball_point(
            (lo + hi) * 0.5,
            float(np.linalg.norm((hi - lo) * 0.5))
            + max_radius
            + math.sqrt(3) * epsilon,
        )
        if len(neighbors) > 5000:
            overlap_count += 1
            continue
        if neighbors and np.any(
            np.all(lower[neighbors] <= hi + epsilon, axis=1)
            & np.all(upper[neighbors] >= lo - epsilon, axis=1)
        ):
            overlap_count += 1
            continue
        safe.append(i)
    return {
        "safe_added_indices": np.asarray(safe, dtype=np.int64),
        "unsupported_count": int(np.count_nonzero(~supported)),
        "overlap_count": overlap_count,
        "protected_count": int(np.count_nonzero(protected)),
        "search_complete": False,
    }


def propose_rotational_mesh(
    vertices: ArrayLike,
    faces: ArrayLike,
    *,
    axis_origin: ArrayLike,
    axis_direction: ArrayLike,
    tolerance: float,
    excluded_regions: Any = None,
) -> dict[str, Any]:
    """Find missing faces supported by three rotated, independently matching faces.

    This is a conservative preview only; unsupported or ambiguous faces remain unknown.
    """
    from itertools import permutations

    points = _points(vertices, "mesh", minimum=3)
    indices = np.asarray(faces)
    if (
        indices.ndim != 2
        or indices.shape[1:] != (3,)
        or not len(indices)
        or not np.issubdtype(indices.dtype, np.integer)
        or np.any(indices < 0)
        or np.any(indices >= len(points))
    ):
        raise ValueError("INVALID_MESH_FACES")
    if len(indices) > 20_000:
        raise ValueError("MESH_REVIEW_TOO_COMPLEX")
    origin: NDArray[np.float64] = np.asarray(axis_origin, dtype=np.float64)
    axis = _unit(axis_direction, "axis_direction")
    if (
        origin.shape != (3,)
        or not np.isfinite(origin).all()
        or not np.isfinite(tolerance)
        or tolerance <= 0
    ):
        raise ValueError("AXIS_DEFINITION_INVALID")
    _validated_protected_regions(excluded_regions)
    triangles = points[indices]
    normals = np.cross(
        triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]
    )
    lengths = np.linalg.norm(normals, axis=1)
    if np.any(~np.isfinite(lengths)) or np.any(lengths <= 1e-12):
        raise ValueError("DEGENERATE_MESH_FACES")
    first, second = _basis(axis)
    relative = triangles - origin
    angles = np.mod(np.arctan2(relative @ second, relative @ first), 2 * np.pi)
    sectors = np.floor(angles / (np.pi / 2)).astype(np.int64) % 4
    eligible = np.all(sectors == sectors[:, :1], axis=1)
    sector = sectors[:, 0]

    def rotate(
        tri: NDArray[np.float64], angle: float
    ) -> NDArray[np.float64]:
        rel = tri - origin
        return cast(
            NDArray[np.float64],
            origin
            + rel * np.cos(angle)
            + np.cross(axis, rel) * np.sin(angle)
            + np.outer(rel @ axis, axis) * (1 - np.cos(angle)),
        )

    canonical = np.empty_like(triangles)
    for q in range(4):
        selected = np.flatnonzero(eligible & (sector == q))
        if len(selected):
            canonical[selected] = rotate(
                triangles[selected].reshape(-1, 3), -q * np.pi / 2
            ).reshape(-1, 3, 3)
    ids = [np.flatnonzero(eligible & (sector == q)) for q in range(4)]
    trees: list[cKDTree | None] = [
        cKDTree(canonical[x].mean(axis=1)) if len(x) else None for x in ids
    ]
    original_lower, original_upper = triangles.min(axis=1), triangles.max(axis=1)
    box_centers = (original_lower + original_upper) * 0.5
    box_radii = np.linalg.norm((original_upper - original_lower) * 0.5, axis=1)
    box_tree = cKDTree(box_centers)
    max_radius = float(box_radii.max())
    epsilon = max(float(np.linalg.norm(np.ptp(points, axis=0))) * 1e-8, 1e-10)
    additions = []
    sources = []
    requires_full_resolution = False
    for anchor in np.flatnonzero(eligible):
        center = canonical[anchor].mean(axis=0)
        matches = []
        ambiguous = False
        for q in range(4):
            tree = trees[q]
            local = tree.query_ball_point(center, tolerance) if tree is not None else []
            if len(local) > 1:
                ambiguous = True
                break
            if local:
                matches.append((q, int(ids[q][local[0]])))
        if ambiguous or len(matches) != 3 or int(sector[anchor]) != matches[0][0]:
            continue
        face_ids = [entry[1] for entry in matches]
        duplicate_match = False
        for face_id in face_ids:
            for q in range(4):
                tree = trees[q]
                if tree is not None and len(
                    tree.query_ball_point(canonical[face_id].mean(axis=0), tolerance)
                ) > 1:
                    duplicate_match = True
                    break
            if duplicate_match:
                break
        if duplicate_match:
            continue
        folded = canonical[face_ids]
        folded_normals = np.cross(
            folded[:, 1] - folded[:, 0], folded[:, 2] - folded[:, 0]
        )
        folded_normals /= np.linalg.norm(folded_normals, axis=1)[:, None]
        if np.any(folded_normals[1:] @ folded_normals[0] < 0.95):
            continue
        aligned = [folded[0]]
        for tri in folded[1:]:
            options = [
                tri[list(order)]
                for order in permutations(range(3))
                if np.max(np.linalg.norm(tri[list(order)] - folded[0], axis=1))
                <= tolerance
            ]
            if len(options) != 1:
                break
            aligned.append(options[0])
        if len(aligned) != 3:
            continue
        estimate = np.median(np.asarray(aligned), axis=0)
        if np.any(np.linalg.norm(np.asarray(aligned) - estimate, axis=2) > tolerance):
            continue
        all_sectors = np.asarray([rotate(estimate, q * np.pi / 2) for q in range(4)])
        if np.any(
            protected_mesh_face_mask(
                np.concatenate((triangles[face_ids], all_sectors)), excluded_regions
            )
        ):
            continue
        missing = next(q for q in range(4) if q not in {item[0] for item in matches})
        target = all_sectors[missing]
        lo, hi = target.min(axis=0), target.max(axis=0)
        neighbors = box_tree.query_ball_point(
            (lo + hi) * 0.5,
            float(np.linalg.norm((hi - lo) * 0.5))
            + max_radius
            + math.sqrt(3) * epsilon,
        )
        if len(neighbors) > 5000 or (
            neighbors
            and np.any(
                np.all(original_lower[neighbors] <= hi + epsilon, axis=1)
                & np.all(original_upper[neighbors] >= lo - epsilon, axis=1)
            )
        ):
            continue
        additions.append(target)
        sources.append(face_ids)

    # Recognize exact, complete subdivisions. The identity of
    # every supporting face matters, so this path is not valid after reduction.
    def exact_face(
        expected: NDArray[np.float64], quadrant: int
    ) -> list[int] | None:
        tree = trees[quadrant]
        if tree is None:
            return []
        nearby = tree.query_ball_point(expected.mean(axis=0), tolerance)
        if len(nearby) > 64:
            return None
        if not nearby and normals_safe:
            return []
        normal = np.cross(expected[1] - expected[0], expected[2] - expected[0])
        normal /= np.linalg.norm(normal)
        found = []
        for local in nearby:
            face_id = int(ids[q][local])
            tri = canonical[face_id]
            n = np.cross(tri[1] - tri[0], tri[2] - tri[0])
            n /= np.linalg.norm(n)
            if n @ normal < 0.95:
                continue
            matches = sum(
                np.max(np.linalg.norm(tri[list(order)] - expected, axis=1)) <= tolerance
                for order in permutations(range(3))
            )
            if matches == 1:
                found.append(face_id)
        return found

    for anchor in np.flatnonzero(eligible):
        tri = canonical[anchor]
        a, b, c = tri
        ab = (a + b) * 0.5
        bc = (b + c) * 0.5
        ca = (c + a) * 0.5
        patterns = (
            (np.array([a, ab, c]), np.array([ab, b, c])),
            (np.array([b, bc, a]), np.array([bc, c, a])),
            (np.array([c, ca, b]), np.array([ca, a, b])),
            (
                np.array([a, ab, ca]),
                np.array([ab, b, bc]),
                np.array([ca, bc, c]),
                np.array([ab, bc, ca]),
            ),
        )
        expected_parts = np.asarray([tri, *(part for pattern in patterns for part in pattern)])
        normals_safe = False
        try:
            with np.errstate(all="raise"):
                check_normals = np.cross(expected_parts[:, 1] - expected_parts[:, 0],
                                         expected_parts[:, 2] - expected_parts[:, 0])
                check_normals /= np.linalg.norm(check_normals, axis=1)[:, None]
                normals_safe = bool(np.isfinite(check_normals).all())
        except FloatingPointError:
            pass
        groups = []
        ambiguous = False
        has_split = False
        for q in range(4):
            whole = exact_face(tri, q)
            splits = [[exact_face(part, q) for part in parts] for parts in patterns]
            if whole is None or any(item is None for split in splits for item in split):
                ambiguous = True
                break
            valid_splits = [
                [item for item in split if item is not None] for split in splits
            ]
            if len(whole) > 1 or any(
                len(item) > 1 for split in valid_splits for item in split
            ):
                ambiguous = True
                break
            found = {item[0] for split in valid_splits for item in split if item}
            complete = [
                [item[0] for item in split]
                for split in valid_splits
                if all(split)
            ]
            complete = [item for item in complete if len(set(item)) == len(item)]
            if (whole and found) or len(complete) > 1:
                ambiguous = True
                break
            if whole:
                groups.append((q, whole))
            elif len(complete) == 1 and set(complete[0]) == found:
                groups.append((q, complete[0]))
                has_split = True
            elif found:
                ambiguous = True
                break
        if ambiguous or not has_split or len(groups) != 3:
            continue
        whole_sectors = [q for q, items in groups if len(items) == 1]
        if not whole_sectors or int(sector[anchor]) != min(whole_sectors):
            continue
        support = [face_id for _, items in groups for face_id in items]
        all_sectors = np.asarray([rotate(tri, q * np.pi / 2) for q in range(4)])
        if np.any(
            protected_mesh_face_mask(
                np.concatenate((triangles[support], all_sectors)), excluded_regions
            )
        ):
            continue
        missing = next(q for q in range(4) if q not in {item[0] for item in groups})
        target = all_sectors[missing]
        lo, hi = target.min(axis=0), target.max(axis=0)
        neighbors = box_tree.query_ball_point(
            (lo + hi) * 0.5,
            float(np.linalg.norm((hi - lo) * 0.5))
            + max_radius
            + math.sqrt(3) * epsilon,
        )
        if len(neighbors) > 5000 or (
            neighbors
            and np.any(
                np.all(original_lower[neighbors] <= hi + epsilon, axis=1)
                & np.all(original_upper[neighbors] >= lo - epsilon, axis=1)
            )
        ):
            continue
        additions.append(target)
        sources.append([items[0] for _, items in groups])
        requires_full_resolution = True
    return {
        "status": "PREVIEW_ONLY",
        "reason": "NO_SUPPORTED_MISSING_FACES"
        if not additions
        else "ROTATIONAL_FACE_EVIDENCE",
        "added_triangles": np.asarray(additions, dtype=np.float64).reshape(-1, 3, 3),
        "source_face_indices": np.asarray(sources, dtype=np.int64).reshape(-1, 3),
        "requires_full_resolution": requires_full_resolution,
        "source_unchanged": True,
        "candidate_created": False,
    }


def _rotational_added_points(
    points: ArrayLike,
    *,
    axis_origin: ArrayLike,
    axis_direction: ArrayLike,
    excluded_regions: Any = None,
) -> NDArray[np.float64]:
    cloud = _points(points, "scan", minimum=12)
    protected_regions = _validated_protected_regions(excluded_regions)
    eligible = np.ones(len(cloud), dtype=bool)
    for center, radius in protected_regions:
        eligible &= np.linalg.norm(cloud - center, axis=1) > radius
    origin: NDArray[np.float64] = np.asarray(axis_origin, dtype=np.float64)
    axis = _unit(axis_direction, "axis_direction")
    if origin.shape != (3,) or not np.isfinite(origin).all():
        raise ValueError("AXIS_ORIGIN_INVALID")
    if not eligible.any():
        return np.empty((0, 3), dtype=np.float64)
    first, second = _basis(axis)
    relative = cloud - origin
    heights = relative @ axis
    xs, ys = relative @ first, relative @ second
    radii = np.hypot(xs, ys)
    angles = (np.arctan2(ys, xs) + 2 * np.pi) % (2 * np.pi)
    extent = max(float(np.ptp(heights[eligible])), 1e-8)
    height_origin = float(np.min(heights[eligible]))
    radius_extent = max(float(radii[eligible].max()), 1e-8)
    h_step = extent / 160
    r_step = radius_extent / 120
    source_indices = np.flatnonzero(eligible)
    # Round to the nearest cell. Truncation splits identical surface points
    # across adjacent bins when projection noise is close to a cell edge.
    bin_keys = np.column_stack((
        np.rint((heights[source_indices] - height_origin) / h_step).astype(np.int64),
        np.rint(radii[source_indices] / r_step).astype(np.int64),
    ))
    unique_bins, bin_ids = np.unique(bin_keys, axis=0, return_inverse=True)
    first_indices = np.full(len(unique_bins), len(source_indices), dtype=np.int64)
    np.minimum.at(first_indices, bin_ids, np.arange(len(source_indices)))
    group_order = np.argsort(first_indices, kind="stable")
    ordered_group_ids = np.empty(len(unique_bins), dtype=np.int64)
    ordered_group_ids[group_order] = np.arange(len(unique_bins))
    sector_ids = (angles[source_indices] / (np.pi / 2)).astype(np.int64) % 4
    point_group_sector = ordered_group_ids[bin_ids] * 4 + sector_ids

    def grouped_medians(
        keys: NDArray[np.int64], values: NDArray[np.float64]
    ) -> tuple[NDArray[np.int64], NDArray[np.float64]]:
        if not len(keys):
            return keys, values
        order = np.lexsort((values, keys))
        sorted_keys = keys[order]
        sorted_values = values[order]
        starts = np.r_[0, np.flatnonzero(np.diff(sorted_keys)) + 1]
        lengths = np.diff(np.r_[starts, len(order)])
        medians = (
            sorted_values[starts + (lengths - 1) // 2]
            + sorted_values[starts + lengths // 2]
        ) / 2.0
        return sorted_keys[starts], medians

    sector_keys, sector_heights = grouped_medians(
        point_group_sector, heights[source_indices]
    )
    _, sector_radii = grouped_medians(point_group_sector, radii[source_indices])
    group_ids, sectors = np.divmod(sector_keys, 4)
    sector_counts = np.bincount(group_ids, minlength=len(unique_bins))
    observed = np.zeros((len(unique_bins), 4), dtype=bool)
    observed[group_ids, sectors] = True
    supported = sector_counts[group_ids] >= 3
    supported_groups, group_heights = grouped_medians(
        group_ids[supported], sector_heights[supported]
    )
    _, group_radii = grouped_medians(group_ids[supported], sector_radii[supported])
    group_rows, missing_sectors = np.where(~observed[supported_groups])
    h = group_heights[group_rows]
    r = group_radii[group_rows]
    angles_to_add = missing_sectors * (np.pi / 2) + np.pi / 4
    generated = (
        origin
        + h[:, None] * axis
        + r[:, None]
        * (
            np.cos(angles_to_add)[:, None] * first
            + np.sin(angles_to_add)[:, None] * second
        )
    )
    keep = np.ones(len(generated), dtype=bool)
    for center, protected_radius in protected_regions:
        keep &= np.linalg.norm(generated - center, axis=1) > protected_radius
    return cast(NDArray[np.float64], generated[keep].reshape((-1, 3)))


def apply_rotational_completion(
    points: ArrayLike,
    *,
    axis_origin: ArrayLike,
    axis_direction: ArrayLike,
    excluded_regions: Any = None,
    confirmed: bool,
) -> tuple[NDArray[np.float64], int]:
    """Revolve only source-supported radius/height bins around a confirmed axis."""
    if not confirmed:
        raise ValueError("SYMMETRY_CONFIRMATION_REQUIRED")
    cloud = _points(points, "scan", minimum=12)
    generated = _rotational_added_points(
        cloud,
        axis_origin=axis_origin,
        axis_direction=axis_direction,
        excluded_regions=excluded_regions,
    )
    if not len(generated):
        return cloud.copy(), 0
    return np.vstack((cloud, generated)), len(generated)


def _basis(
    axis: NDArray[np.float64],
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    helper = (
        np.array([1.0, 0.0, 0.0]) if abs(axis[0]) < 0.8 else np.array([0.0, 1.0, 0.0])
    )
    first = _unit(np.cross(axis, helper), "axis_basis")
    second = _unit(np.cross(axis, first), "axis_basis")
    return first, second


def _sector_cost(
    points: np.ndarray, origin: np.ndarray, axis: np.ndarray
) -> tuple[float, int, list[int], list[float]]:
    first, second = _basis(axis)
    relative = points - origin
    height = relative @ axis
    x, y = relative @ first, relative @ second
    radius = np.hypot(x, y)
    angle = (np.arctan2(y, x) + 2 * np.pi) % (2 * np.pi)
    z_bins = np.linspace(height.min() - 1e-9, height.max() + 1e-9, 5)
    radial_bins = np.linspace(0, max(radius.max(), 1e-9) + 1e-9, 7)
    z_index = np.clip(np.searchsorted(z_bins, height, side="right") - 1, 0, 3)
    r_index = np.clip(np.searchsorted(radial_bins, radius, side="right") - 1, 0, 5)
    sector_index = (angle / (np.pi / 2)).astype(np.int64)
    flat_index = z_index * 6 + r_index
    matrix = np.zeros((4, 24), dtype=np.float64)
    sector_counts = []
    occupied = 0
    for sector in range(4):
        mask = sector_index == sector
        sector_counts.append(int(mask.sum()))
        hist = np.bincount(flat_index[mask], minlength=24).astype(np.float64)
        hist = hist / max(float(hist.sum()), 1.0)
        occupied += int(np.count_nonzero(hist))
        matrix[sector] = hist
    similarities = []
    for i in range(4):
        if not sector_counts[i]:
            similarities.append(0.0)
            continue
        peers = np.delete(matrix, i, axis=0).mean(axis=0)
        # Histograms each sum to one. Total variation, unlike a per-bin
        # mean, remains meaningful as the number of histogram bins changes.
        distance = 0.5 * float(np.abs(matrix[i] - peers).sum())
        similarities.append(float(np.clip(1.0 - distance, 0.0, 1.0)))
    # Preserve the existing search objective separately from the reported
    # similarity; it is a ranking heuristic, not a percentage of agreement.
    cost = float(np.mean(np.std(matrix, axis=0)) * 4.0)
    return min(max(cost, 0.0), 1.0), occupied, sector_counts, similarities


def _rotate_axis_euler(
    axis: NDArray[np.float64], angles_degrees: ArrayLike
) -> NDArray[np.float64]:
    rx, ry, rz = np.radians(np.asarray(angles_degrees, dtype=np.float64))
    x_rotation = np.array(
        [[1, 0, 0], [0, np.cos(rx), -np.sin(rx)], [0, np.sin(rx), np.cos(rx)]]
    )
    y_rotation = np.array(
        [[np.cos(ry), 0, np.sin(ry)], [0, 1, 0], [-np.sin(ry), 0, np.cos(ry)]]
    )
    z_rotation = np.array(
        [[np.cos(rz), -np.sin(rz), 0], [np.sin(rz), np.cos(rz), 0], [0, 0, 1]]
    )
    return _unit(z_rotation @ y_rotation @ x_rotation @ axis, "axis_direction")


def propose_rotational_symmetry(
    points: ArrayLike,
    *,
    gizmo: str = "cross",
    axis_origin: ArrayLike | None = None,
    axis_direction: ArrayLike | None = None,
    excluded_regions: Any = None,
    auto_adjust: bool = True,
) -> dict[str, Any]:
    protected_regions = _validated_protected_regions(excluded_regions)
    original_cloud = _points(points, "scan", minimum=6)
    eligible = np.ones(len(original_cloud), dtype=bool)
    for center, radius in protected_regions:
        eligible &= np.linalg.norm(original_cloud - center, axis=1) > radius
    cloud = original_cloud[eligible]
    if protected_regions and len(cloud) < 12:
        return {
            "status": "NEEDS_CLARIFICATION",
            "reason": "INSUFFICIENT_UNPROTECTED_POINTS",
            "question": "Můžete zmenšit chráněnou oblast nebo doplnit sken okolního povrchu?",
            "confidence": None,
            "candidate_created": False,
        }
    if gizmo not in ("line", "cross"):
        raise ValueError("AXIS_GIZMO_INVALID")
    centered = cloud - cloud.mean(axis=0)
    values, vectors = np.linalg.eigh(np.cov(centered.T))
    order = np.argsort(values)[::-1]
    values, vectors = values[order], vectors[:, order]
    if axis_origin is None:
        origin = cloud.mean(axis=0)
    else:
        origin = np.asarray(axis_origin, dtype=np.float64)
    if origin.shape != (3,) or not np.isfinite(origin).all():
        raise ValueError("AXIS_ORIGIN_INVALID")
    sample = _deterministic_sample(cloud, 1600)
    axis_detection_confidence = 1.0
    if axis_direction is None:
        eigengap = float((values[0] - values[1]) / max(values[0], 1e-12))
        if values[0] > 0 and eigengap >= 0.04:
            # Keep the reliable dominant direction for long turned parts.
            direction = _unit(vectors[:, 0], "axis_direction")
            axis_detection_confidence = float(np.clip(eigengap / 0.25, 0.0, 1.0))
        else:
            # The longest PCA direction is not always the rotational axis: a
            # short, wide turned part can have its axis along a minor component.
            # Compare all three directions with the four sector profiles.
            scored_axes = []
            for candidate in vectors.T:
                candidate = _unit(candidate, "axis_direction")
                cost, occupied, counts, _ = _sector_cost(sample, origin, candidate)
                balance = min(counts) / max(counts) if max(counts) else 0.0
                scored_axes.append((cost, -balance, -occupied, candidate))
            scored_axes.sort(key=lambda item: (item[0], item[1], item[2]))
            best_axis_score = scored_axes[0][0]
            runner_up_score = scored_axes[1][0]
            score_margin = runner_up_score - best_axis_score
            # A generic cylinder or sphere can fit several candidate axes.
            # Stop instead of guessing unless one direction has a clear profile
            # advantage over the alternatives.
            if values[0] <= 0 or score_margin < 0.025 or best_axis_score > 0.12:
                return {
                    "status": "NEEDS_CLARIFICATION",
                    "reason": "AXIS_AMBIGUOUS",
                    "question": "Kterou osu mám použít pro rotační opravu?",
                    "confidence": None,
                    "candidate_created": False,
                    "axis_candidates": [
                        {"direction": item[3].tolist(), "four_sector_cost": item[0]}
                        for item in scored_axes
                    ],
                }
            direction = scored_axes[0][3]
            axis_detection_confidence = float(np.clip(score_margin / 0.08, 0.0, 1.0))
    else:
        direction = _unit(axis_direction, "axis_direction")

    initial_cost, occupied, _, _ = _sector_cost(sample, origin, direction)
    first, second = _basis(direction)
    radial_scale = max(
        float(
            np.median(np.hypot((sample - origin) @ first, (sample - origin) @ second))
        ),
        1e-9,
    )
    best = (initial_cost, origin.copy(), direction.copy())
    best_rotation = [0.0, 0.0]
    # Four-sector cross correction searches only a bounded local neighborhood.
    # The suggested motion is advisory and must be previewed/confirmed.
    if gizmo == "cross" and auto_adjust:
        for rx in (-2.0, -1.0, 0.0, 1.0, 2.0):
            for ry in (-2.0, -1.0, 0.0, 1.0, 2.0):
                tilted = _rotate_axis_euler(direction, [rx, ry, 0.0])
                cross_a, cross_b = _basis(tilted)
                for dx in (-0.20, -0.10, 0.0, 0.10, 0.20):
                    for dy in (-0.20, -0.10, 0.0, 0.10, 0.20):
                        # Search relative to the object's radial size, not its axial length.
                        moved = origin + radial_scale * (dx * cross_a + dy * cross_b)
                        cost, _, _, _ = _sector_cost(sample, moved, tilted)
                        if cost < best[0]:
                            best = (cost, moved, tilted)
                            best_rotation = [rx, ry]
    _, _, sector_counts, sector_similarities = _sector_cost(sample, best[1], best[2])
    sector_similarity = float(np.mean(sector_similarities))
    angular_coverage = (
        sum(count >= max(6, int(len(sample) * 0.01)) for count in sector_counts) / 4.0
    )
    sector_balance = (
        min(sector_counts) / max(sector_counts) if max(sector_counts) else 0.0
    )
    confidence = float(
        np.clip(
            0.55 * sector_similarity
            + 0.3 * angular_coverage
            + 0.15 * axis_detection_confidence,
            0,
            0.97,
        )
    )
    confidence = min(confidence, 0.45 + 0.50 * sector_balance)
    delta = best[1] - origin
    suggested_adjustment = {
        "translation": delta.tolist(),
        "rotation_degrees": [best_rotation[0], best_rotation[1], 0.0],
    }
    if sector_balance < 0.35:
        return {
            "status": "NEEDS_CLARIFICATION",
            "reason": "FOUR_SECTOR_IMBALANCE",
            "question": "Jedna ze čtyř částí má výrazně méně bodů. Je sken v této části neúplný, nebo má díl záměrnou nesouměrnost?",
            "axis": {"origin": best[1].tolist(), "direction": best[2].tolist()},
            "initial_axis": {
                "origin": origin.tolist(),
                "direction": direction.tolist(),
            },
            "gizmo_center": {
                "origin": origin.tolist(),
                "direction": direction.tolist(),
            },
            "confidence": confidence,
            "four_sector_similarity": sector_similarity,
            "sector_balance": sector_balance,
            "sector_point_counts": sector_counts,
            "sector_profile_similarity": sector_similarities,
            "suggested_adjustment": suggested_adjustment,
            "candidate_created": False,
        }
    if confidence < 0.62 or angular_coverage < 0.25 or sector_similarity < 0.8:
        return {
            "status": "NEEDS_CLARIFICATION",
            "reason": "ROTATIONAL_INTENT_UNCLEAR",
            "question": "Má být tento díl rotačně souměrný kolem navržené osy?",
            "axis": {"origin": best[1].tolist(), "direction": best[2].tolist()},
            "initial_axis": {
                "origin": origin.tolist(),
                "direction": direction.tolist(),
            },
            "gizmo_center": {
                "origin": origin.tolist(),
                "direction": direction.tolist(),
            },
            "confidence": confidence,
            "four_sector_similarity": sector_similarity,
            "sector_balance": sector_balance,
            "sector_point_counts": sector_counts,
            "sector_profile_similarity": sector_similarities,
            "suggested_adjustment": suggested_adjustment,
            "candidate_created": False,
        }
    initial_generated = _rotational_added_points(
        original_cloud,
        axis_origin=origin,
        axis_direction=direction,
        excluded_regions=excluded_regions,
    )
    generated = _rotational_added_points(
        original_cloud,
        axis_origin=best[1],
        axis_direction=best[2],
        excluded_regions=excluded_regions,
    )
    fitted_supports_center_repair = False
    if len(initial_generated):
        if not len(generated):
            fitted_supports_center_repair = False
        else:
            center_to_fit_distance, _ = _nearest(initial_generated, generated)
            fitted_supports_center_repair = bool(
                np.all(center_to_fit_distance <= max(radial_scale * 0.01, 1e-8))
            )
    if auto_adjust and len(initial_generated) and not fitted_supports_center_repair:
        inferred_region = _region_bounds(initial_generated)
        inferred_region.update(
            {
                "kind": "inferred_rotational_region",
                "directly_scanned": False,
                "meaning": "Odhad z osy ve středu skenu; automatické posunutí by tuto část skrylo.",
            }
        )
        return {
            "status": "NEEDS_CLARIFICATION",
            "reason": "AUTO_FIT_HIDES_MISSING_SECTORS",
            "question": "Odhad posunu osy by skryl část, kterou lze doplnit z původní osy. Jde o nedostatečný sken, nebo o záměrnou nesouměrnost?",
            "axis": {"origin": best[1].tolist(), "direction": best[2].tolist()},
            "initial_axis": {
                "origin": origin.tolist(),
                "direction": direction.tolist(),
            },
            "gizmo_center": {
                "origin": origin.tolist(),
                "direction": direction.tolist(),
            },
            "gizmo": gizmo,
            "suggested_adjustment": suggested_adjustment,
            "four_sector_similarity": sector_similarity,
            "sector_balance": sector_balance,
            "confidence": confidence,
            "sector_point_counts": sector_counts,
            "sector_profile_similarity": sector_similarities,
            "added_count": len(initial_generated),
            "added_preview": initial_generated[:128].tolist(),
            "unknown_regions": [inferred_region],
            "candidate_created": False,
        }
    unknown_regions = []
    if len(generated):
        inferred_region = _region_bounds(generated)
        inferred_region.update(
            {
                "kind": "inferred_rotational_region",
                "directly_scanned": False,
                "meaning": "Odhad rotační souměrností; oblast nebyla přímo naskenována.",
            }
        )
        unknown_regions.append(inferred_region)
    return {
        "status": "REVIEW_REQUIRED",
        "reason": "USER_CONFIRMATION_REQUIRED",
        "axis": {
            "origin": best[1].tolist(),
            "direction": best[2].tolist(),
            "source": "AUTO_PCA_CROSS_FIT" if gizmo == "cross" else "AUTO_PCA_LINE",
        },
        "initial_axis": {"origin": origin.tolist(), "direction": direction.tolist()},
        "gizmo_center": {"origin": origin.tolist(), "direction": direction.tolist()},
        "gizmo": gizmo,
        "suggested_adjustment": suggested_adjustment,
        "four_sector_similarity": sector_similarity,
        "confidence": confidence,
        "sector_balance": sector_balance,
        "sector_point_counts": sector_counts,
        "sector_profile_similarity": sector_similarities,
        "excluded_regions": list(excluded_regions or ()),
        "repair_available": bool(len(generated)),
        "added_count": len(generated),
        "added_preview": generated[:128].tolist(),
        "unknown_regions": unknown_regions,
        "source_unchanged": True,
        "candidate_created": False,
    }


def propose_curvature_adaptive_downsample(
    points: ArrayLike,
    *,
    base_voxel_size: float = 0.5,
    curvature_threshold: float = 0.04,
    coarse_factor: float = 2.5,
    k_neighbors: int = 15,
) -> dict[str, Any]:
    """Conservative review-only proposal for curvature-preserving adaptive point downsampling."""
    pts = _points(points, "scan")
    if base_voxel_size <= 0.0 or not math.isfinite(base_voxel_size):
        raise ValueError("BASE_VOXEL_SIZE_INVALID")

    # Try GPU path if usable
    try:
        import torch
        from .gpu_runtime import cuda_is_usable

        if cuda_is_usable(torch):
            from .gpu_pointcloud import GPUPointCloud

            origin = (pts.min(axis=0) + pts.max(axis=0)) * 0.5
            gpu_pc = GPUPointCloud(
                (pts - origin).astype(np.float32), device=torch.device("cuda")
            )
            downsampled_gpu = gpu_pc.adaptive_curvature_downsample(
                base_voxel_size,
                curvature_threshold=curvature_threshold,
                coarse_factor=coarse_factor,
                k_neighbors=k_neighbors,
            )
            out_pts = downsampled_gpu.cpu_points().astype(np.float64) + origin
            return {
                "status": "REVIEW_REQUIRED",
                "engine": "CUDA_GPU_TENSOR",
                "original_count": len(pts),
                "downsampled_count": len(out_pts),
                "reduction_fraction": round(1.0 - len(out_pts) / len(pts), 4),
                "base_voxel_size_mm": float(base_voxel_size),
                "curvature_threshold": float(curvature_threshold),
                "downsampled_points": out_pts,
                "source_unchanged": True,
                "candidate_created": False,
            }
    except Exception:
        pass

    # CPU fallback path using cKDTree
    k = min(k_neighbors, len(pts) - 1)
    tree = cKDTree(pts)
    _, nn_indices = tree.query(pts, k=k)

    # Local covariance per point
    # nn_pts: (N, k, 3)
    nn_pts = pts[nn_indices]
    centered = nn_pts - np.mean(nn_pts, axis=1, keepdims=True)
    # covs: (N, 3, 3)
    covs = np.einsum("nki,nkj->nij", centered, centered) / float(k)
    evals = np.linalg.eigvalsh(covs)
    evals = np.clip(evals, 0.0, None)
    sum_evals = np.maximum(np.sum(evals, axis=1), 1e-12)
    curvatures = evals[:, 0] / sum_evals

    high_mask = curvatures >= curvature_threshold
    low_mask = ~high_mask

    try:
        from scan2cad_recovery.rust_geometry import voxel_downsample_fast

        fine_pts = voxel_downsample_fast(pts[high_mask], base_voxel_size)
        coarse_pts = voxel_downsample_fast(
            pts[low_mask], base_voxel_size * coarse_factor
        )
    except Exception:

        def _voxel_grid_cpu(points_subset: np.ndarray, v_size: float) -> np.ndarray:
            if len(points_subset) == 0:
                return np.empty((0, 3), dtype=np.float64)
            scaled = np.floor(points_subset / v_size).astype(np.int64)
            # Group by unique grid coords
            _, unique_inv = np.unique(scaled, axis=0, return_inverse=True)
            # Compute centroid per unique cell
            counts = np.bincount(unique_inv)
            sum_x = np.bincount(unique_inv, weights=points_subset[:, 0])
            sum_y = np.bincount(unique_inv, weights=points_subset[:, 1])
            sum_z = np.bincount(unique_inv, weights=points_subset[:, 2])
            return np.column_stack([sum_x / counts, sum_y / counts, sum_z / counts])

        fine_pts = _voxel_grid_cpu(pts[high_mask], base_voxel_size)
        coarse_pts = _voxel_grid_cpu(pts[low_mask], base_voxel_size * coarse_factor)

    if len(fine_pts) and len(coarse_pts):
        combined = np.vstack([fine_pts, coarse_pts])
    elif len(fine_pts):
        combined = fine_pts
    else:
        combined = coarse_pts

    return {
        "status": "REVIEW_REQUIRED",
        "engine": "CPU_DETERMINISTIC",
        "original_count": len(pts),
        "downsampled_count": len(combined),
        "reduction_fraction": round(1.0 - len(combined) / len(pts), 4),
        "base_voxel_size_mm": float(base_voxel_size),
        "curvature_threshold": float(curvature_threshold),
        "downsampled_points": combined,
        "source_unchanged": True,
        "candidate_created": False,
    }


def propose_crop_box(
    points: ArrayLike, *, min_bounds: ArrayLike, max_bounds: ArrayLike
) -> dict[str, Any]:
    """Propose bounding box spatial crop for point clouds and meshes."""
    pts = _points(points, "points", minimum=4)
    min_b = np.asarray(min_bounds, dtype=np.float64)
    max_b = np.asarray(max_bounds, dtype=np.float64)
    if min_b.shape != (3,) or max_b.shape != (3,):
        raise ValueError("min_bounds and max_bounds must be 3D coordinates")

    actual_min = np.minimum(min_b, max_b)
    actual_max = np.maximum(min_b, max_b)

    inside = np.all((pts >= actual_min) & (pts <= actual_max), axis=1)
    removed_indices = np.where(~inside)[0].tolist()
    kept_indices = np.where(inside)[0].tolist()

    status = "REVIEW_REQUIRED" if len(kept_indices) > 0 else "INSUFFICIENT_DATA"
    return {
        "status": status,
        "total_points": len(pts),
        "kept_count": len(kept_indices),
        "removed_count": len(removed_indices),
        "bounds": {
            "min": actual_min.tolist(),
            "max": actual_max.tolist(),
        },
        "removed_indices": removed_indices[:1000],
    }
