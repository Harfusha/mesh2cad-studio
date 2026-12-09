"""Conservative rigid registration for independent, partially overlapping scans.

Registration only proposes transforms. It never changes source scans or fits a
scale factor. Confidence values are screening heuristics, not metrology.
"""

from __future__ import annotations

from itertools import product
import logging
import math
import sys
from collections.abc import Callable, Iterator
from typing import Any

import numpy as np
from scipy.optimize import least_squares  # type: ignore[import-untyped]
from scipy.spatial import cKDTree  # type: ignore[import-untyped]
from scipy.spatial.transform import Rotation  # type: ignore[import-untyped]
from .gpu_runtime import cuda_is_usable
from .rust_geometry import farthest_point_sample_indices_rust


MAX_REGISTRATION_POINTS = 1200
MIN_REGISTRATION_POINTS = 40
# Fresh CUDA initialization costs about 0.6 s here; only million-point cold calls repay it.
MIN_GPU_VOXEL_POINTS = 1_000_000
MIN_WARM_GPU_VOXEL_POINTS = 5_000
INITIAL_SEARCH_GATE_FRACTION = 0.10
MUTUAL_CORRESPONDENCE_TOLERANCE_FRACTION = 0.02
MIN_ACCEPTED_OVERLAP_FRACTION = 0.20
MAX_ACCEPTED_RMS_FRACTION = 0.008
logger = logging.getLogger(__name__)


def _points(value: object) -> np.ndarray:
    points = np.asarray(value, dtype=np.float64)
    if points.ndim != 2 or points.shape[1] != 3 or not np.isfinite(points).all():
        raise ValueError("INVALID_SCAN_POINTS")
    if len(points) <= MAX_REGISTRATION_POINTS * 2:
        points = np.unique(points, axis=0)
    if len(points) < MIN_REGISTRATION_POINTS:
        raise ValueError("INSUFFICIENT_GEOMETRY")
    if len(points) > MAX_REGISTRATION_POINTS:
        if len(points) <= MAX_REGISTRATION_POINTS * 2:
            # The points may already be lexicographically sorted by unique();
            # uniform index steps then follow file ordering rather than shape.
            points = _farthest_point_sample(points, MAX_REGISTRATION_POINTS)
        else:
            minimum = points.min(axis=0)
            diagonal = float(np.linalg.norm(np.ptp(points, axis=0)))
            if not math.isfinite(diagonal) or diagonal <= 1e-9:
                raise ValueError("INSUFFICIENT_GEOMETRY")
            # Scan clouds mostly occupy thin surfaces, not the volume of their
            # bounding box. A 2x cube-root grid under-samples those surfaces.
            cells_per_axis = max(
                2, int(math.ceil(MAX_REGISTRATION_POINTS ** (1.0 / 3.0) * 5))
            )
            cell_size = diagonal / cells_per_axis
            points, _ = _voxel_grid_representatives(
                points, minimum, diagonal, cells_per_axis
            )
            if len(points) > MAX_REGISTRATION_POINTS:
                points = _farthest_point_sample(points, MAX_REGISTRATION_POINTS)
    if len(points) < MIN_REGISTRATION_POINTS:
        raise ValueError("INSUFFICIENT_GEOMETRY")
    return points


def _farthest_point_sample(points: np.ndarray, count: int) -> np.ndarray:
    """Cap voxel representatives while keeping broad spatial coverage."""
    indices = farthest_point_sample_indices_rust(points, count)
    if indices is not None:
        return points[np.asarray(indices, dtype=np.int64)]
    center = np.mean(points, axis=0)
    nearest_sq = np.einsum("ij,ij->i", points - center, points - center)
    selected = np.empty(count, dtype=np.int64)
    current = int(np.argmax(nearest_sq))
    for index in range(count):
        selected[index] = current
        delta = points - points[current]
        nearest_sq = np.minimum(nearest_sq, np.einsum("ij,ij->i", delta, delta))
        current = int(np.argmax(nearest_sq))
    return points[selected]


def _voxel_grid_representatives(
    points: np.ndarray,
    minimum: np.ndarray,
    diagonal: float,
    cells_per_axis: int,
    *,
    prefer_gpu: bool = True,
    min_gpu_points: int = MIN_GPU_VOXEL_POINTS,
) -> tuple[np.ndarray, str]:
    """Pick one original point per voxel; CUDA accelerates only key grouping."""
    if prefer_gpu:
        try:
            torch = sys.modules.get("torch")
            use_gpu = len(points) >= min_gpu_points or (
                len(points) >= MIN_WARM_GPU_VOXEL_POINTS
                and torch is not None
                and torch.cuda.is_initialized()
            )
            if use_gpu and torch is None:
                import torch

            if use_gpu and torch is not None and cuda_is_usable(torch):
                normalized = np.ascontiguousarray(
                    (points - minimum) / diagonal, dtype=np.float32
                )
                cloud = torch.from_numpy(normalized).to("cuda")
                coords = torch.floor(cloud * cells_per_axis).to(torch.int32)
                coords.clamp_(min=0, max=cells_per_axis - 1)
                keys = coords[:, 0].to(torch.int64) * cells_per_axis + coords[:, 1].to(
                    torch.int64
                )
                keys = keys * cells_per_axis + coords[:, 2].to(torch.int64)
                unique_keys, inverse = torch.unique(
                    keys, sorted=True, return_inverse=True
                )
                first = torch.full(
                    (len(unique_keys),),
                    len(points),
                    dtype=torch.int64,
                    device=cloud.device,
                )
                first.scatter_reduce_(
                    0,
                    inverse,
                    torch.arange(len(points), dtype=torch.int64, device=cloud.device),
                    reduce="amin",
                    include_self=True,
                )
                torch.cuda.synchronize()
                indices = first.cpu().numpy()
                return points[np.sort(indices)], "cuda"
        except Exception as exc:
            logger.warning("CUDA voxel sampling failed; using CPU fallback: %s", exc)

    cell_size = diagonal / cells_per_axis
    voxel_keys = np.floor((points - minimum) / cell_size).astype(np.int32)
    _, representatives = np.unique(voxel_keys, axis=0, return_index=True)
    return points[np.sort(representatives)], "cpu"


def _principal_axes(points: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    center = np.mean(points, axis=0)
    covariance = np.cov(points - center, rowvar=False)
    values, vectors = np.linalg.eigh(covariance)
    order = np.argsort(values)[::-1]
    return center, vectors[:, order], values[order]


def _initial_rotations(
    reference_axes: np.ndarray, moving_axes: np.ndarray
) -> Iterator[np.ndarray]:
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


def _refine(
    reference: np.ndarray,
    moving: np.ndarray,
    rotation: np.ndarray,
    translation: np.ndarray,
    gate: float,
) -> tuple[np.ndarray, np.ndarray]:
    tree = cKDTree(reference)
    for iteration in range(24):
        transformed = moving @ rotation.T + translation
        distances, nearest = tree.query(transformed, k=1, workers=1)
        threshold = max(gate * (0.88**iteration), gate * 0.16)
        matched = np.flatnonzero(distances <= threshold)
        if len(matched) < MIN_REGISTRATION_POINTS:
            break
        if len(matched) > MIN_REGISTRATION_POINTS:
            # Keep most gated correspondences: aggressive trimming biases ICP
            # when partial views have uneven point density.
            cutoff = np.quantile(distances[matched], 0.9)
            matched = matched[distances[matched] <= cutoff]
        rotation, translation = _rigid_fit(moving[matched], reference[nearest[matched]])
    return rotation, translation


def _same_pose(left: np.ndarray, right: np.ndarray, scale: float) -> bool:
    relative = left[:3, :3] @ right[:3, :3].T
    angle = math.degrees(
        math.acos(float(np.clip((np.trace(relative) - 1.0) / 2.0, -1.0, 1.0)))
    )
    return bool(
        angle < 3.0
        and np.linalg.norm(left[:3, 3] - right[:3, 3]) < max(scale * 0.03, 1e-4)
    )


def propose_pairwise_alignment(
    reference_points: object,
    moving_points: object,
    min_overlap: float = MIN_ACCEPTED_OVERLAP_FRACTION,
) -> dict[str, Any]:
    """Propose a proper rigid transform from `moving` into `reference` frame.

    Returns `NEEDS_REVIEW` with a reason when overlap is weak, the data is
    ambiguous, or residuals indicate incompatible scale/geometry. A returned
    matrix maps column vectors in the moving scan to the reference scan.
    """
    try:
        reference = _points(reference_points)
        moving = _points(moving_points)
    except ValueError as exc:
        return {
            "status": "NEEDS_REVIEW",
            "reason": str(exc),
            "matrix": None,
            "scale_applied": False,
            "confidence": 0.0,
        }

    # The scans are in independent coordinate frames. A translation between
    # those frames must not inflate geometric acceptance tolerances.
    diagonal = max(
        float(np.linalg.norm(np.ptp(reference, axis=0))),
        float(np.linalg.norm(np.ptp(moving, axis=0))),
    )
    if not math.isfinite(diagonal) or diagonal <= 1e-9:
        return {
            "status": "NEEDS_REVIEW",
            "reason": "INSUFFICIENT_GEOMETRY",
            "matrix": None,
            "scale_applied": False,
            "confidence": 0.0,
        }

    reference_center, reference_axes, reference_values = _principal_axes(reference)
    moving_center, moving_axes, moving_values = _principal_axes(moving)
    for values in (reference_values, moving_values):
        normalized = values / max(float(values[0]), 1e-12)
        if (
            float(normalized[0] - normalized[1]) < 0.06
            and float(normalized[1] - normalized[2]) < 0.06
        ):
            return {
                "status": "NEEDS_REVIEW",
                "reason": "AMBIGUOUS_ALIGNMENT",
                "matrix": None,
                "scale_applied": False,
                "confidence": 0.0,
                "detail": "GEOMETRY_HAS_NO_STABLE_PRINCIPAL_ORIENTATION",
            }
    gate = max(diagonal * INITIAL_SEARCH_GATE_FRACTION, 1e-5)
    hypotheses: list[dict[str, Any]] = []
    for initial_rotation in _initial_rotations(reference_axes, moving_axes):
        initial_translation = reference_center - initial_rotation @ moving_center
        rotation, translation = _refine(
            reference, moving, initial_rotation, initial_translation, gate
        )
        transformed = moving @ rotation.T + translation
        ref_tree = cKDTree(reference)
        moving_tree = cKDTree(transformed)
        to_ref, ref_nearest = ref_tree.query(transformed, k=1, workers=1)
        to_moving, moving_nearest = moving_tree.query(reference, k=1, workers=1)
        tolerance = max(diagonal * MUTUAL_CORRESPONDENCE_TOLERANCE_FRACTION, 1e-5)
        reference_indices = np.arange(len(reference))
        mutual = ref_nearest[moving_nearest] == reference_indices
        mutual &= to_moving <= tolerance
        mutual_moving_indices = moving_nearest[mutual]
        mutual_reference_indices = reference_indices[mutual]
        mutual_moving_distances = to_ref[mutual_moving_indices]
        mutual_reference_distances = to_moving[mutual_reference_indices]
        inlier = (mutual_moving_distances <= tolerance) & (
            mutual_reference_distances <= tolerance
        )
        residual_values = np.concatenate(
            (mutual_moving_distances[inlier], mutual_reference_distances[inlier])
        )
        moving_fraction = float(np.count_nonzero(inlier) / max(len(transformed), 1))
        reference_fraction = float(np.count_nonzero(inlier) / max(len(reference), 1))
        overlap = min(moving_fraction, reference_fraction)
        rms = (
            float(np.sqrt(np.mean(residual_values**2)))
            if len(residual_values)
            else float("inf")
        )
        similarity_scale = None
        similarity_residual_fraction = None
        if np.count_nonzero(inlier) >= MIN_REGISTRATION_POINTS:
            moving_matches = transformed[mutual_moving_indices[inlier]]
            reference_matches = reference[mutual_reference_indices[inlier]]
            moving_centered = moving_matches - moving_matches.mean(axis=0)
            reference_centered = reference_matches - reference_matches.mean(axis=0)
            denominator = float(np.einsum("ij,ij->", moving_centered, moving_centered))
            if math.isfinite(denominator) and denominator > 1e-12:
                similarity_scale = float(
                    np.einsum("ij,ij->", moving_centered, reference_centered)
                    / denominator
                )
                similarity_residual = (
                    reference_centered - similarity_scale * moving_centered
                )
                similarity_residual_fraction = float(
                    np.sqrt(np.mean(np.sum(similarity_residual**2, axis=1))) / diagonal
                )
                if not math.isfinite(similarity_scale) or not math.isfinite(
                    similarity_residual_fraction
                ):
                    similarity_scale = None
                    similarity_residual_fraction = None
        matrix = np.eye(4)
        matrix[:3, :3] = rotation
        matrix[:3, 3] = translation
        score = overlap - (rms / diagonal if math.isfinite(rms) else 1.0)
        if not any(_same_pose(matrix, item["matrix"], diagonal) for item in hypotheses):
            hypotheses.append(
                {
                    "matrix": matrix,
                    "overlap": overlap,
                    "rms": rms,
                    "score": score,
                    "moving_fraction": moving_fraction,
                    "reference_fraction": reference_fraction,
                    "similarity_scale": similarity_scale,
                    "similarity_residual_fraction": similarity_residual_fraction,
                }
            )

    if not hypotheses:
        return {
            "status": "NEEDS_REVIEW",
            "reason": "LOW_OVERLAP",
            "matrix": None,
            "scale_applied": False,
            "confidence": 0.0,
        }
    hypotheses.sort(key=lambda item: item["score"], reverse=True)
    best = hypotheses[0]
    second = hypotheses[1] if len(hypotheses) > 1 else None
    if best["overlap"] < min_overlap:
        return {
            "status": "NEEDS_REVIEW",
            "reason": "LOW_OVERLAP",
            "matrix": None,
            "overlap_fraction": best["overlap"],
            "rms_source_units_estimate": best["rms"] if math.isfinite(best["rms"]) else None,
            "scale_applied": False,
            "confidence": 0.0,
        }
    scale = best["similarity_scale"]
    scale_residual = best["similarity_residual_fraction"]
    if (
        scale is not None
        and scale_residual is not None
        and abs(scale - 1.0) > 0.005
        and scale_residual <= 0.003
    ):
        return {
            "status": "NEEDS_REVIEW",
            "reason": "SCALE_CONFLICT",
            "matrix": None,
            "overlap_fraction": best["overlap"],
            "rms_source_units_estimate": best["rms"],
            "estimated_similarity_scale": scale,
            "similarity_residual_fraction": scale_residual,
            "scale_applied": False,
            "confidence": 0.0,
            "detail": "INDEPENDENT_CANONICAL_MM_GEOMETRY_SUGGESTS_SCALE_MISMATCH",
        }
    if (
        not math.isfinite(best["rms"])
        or best["rms"] > diagonal * MAX_ACCEPTED_RMS_FRACTION
    ):
        return {
            "status": "NEEDS_REVIEW",
            "reason": "ALIGNMENT_RESIDUAL_HIGH",
            "matrix": None,
            "overlap_fraction": best["overlap"],
            "rms_source_units_estimate": best["rms"],
            "scale_applied": False,
            "confidence": 0.0,
            "possible_causes": [
                "SCALE_CONFLICT",
                "WEAK_OVERLAP",
                "INCOMPATIBLE_GEOMETRY",
            ],
        }
    if second and second["score"] >= best["score"] - max(
        0.015, abs(best["score"]) * 0.04
    ):
        return {
            "status": "NEEDS_REVIEW",
            "reason": "AMBIGUOUS_ALIGNMENT",
            "matrix": None,
            "overlap_fraction": best["overlap"],
            "rms_source_units_estimate": best["rms"],
            "scale_applied": False,
            "confidence": 0.0,
            "competing_transforms": 2,
        }

    margin = (
        1.0
        if second is None
        else max(0.0, min(1.0, (best["score"] - second["score"]) / 0.08))
    )
    residual_factor = math.exp(-best["rms"] / max(diagonal * 0.01, 1e-5))
    confidence = float(
        np.clip(best["overlap"] * residual_factor * (0.45 + 0.55 * margin), 0.0, 1.0)
    )
    if confidence < 0.35:
        return {
            "status": "NEEDS_REVIEW",
            "reason": "LOW_CONFIDENCE",
            "matrix": None,
            "overlap_fraction": best["overlap"],
            "rms_source_units_estimate": best["rms"],
            "scale_applied": False,
            "confidence": confidence,
        }
    return {
        "status": "ALIGNED",
        "reason": None,
        "matrix": best["matrix"].tolist(),
        "overlap_fraction": best["overlap"],
        "rms_source_units_estimate": best["rms"],
        "scale_applied": False,
        "confidence": confidence,
        "confidence_kind": "heuristic_not_metrology",
    }


def _grouped_pose_graph_jacobian(
    residual: Callable[[np.ndarray], np.ndarray], n_views: int, edges: np.ndarray
) -> tuple[Callable[[np.ndarray], np.ndarray], int]:
    neighbors: list[set[int]] = [set() for _ in range(n_views)]
    rows: list[list[int]] = [[] for _ in range(n_views)]
    for edge_index, (source, target) in enumerate(edges):
        source, target = int(source), int(target)
        neighbors[source].add(target)
        neighbors[target].add(source)
        for node in (source, target):
            if node:
                rows[node].extend(range(edge_index * 6, edge_index * 6 + 6))
    colors: dict[int, int] = {}
    for node in range(1, n_views):
        if not rows[node]:
            continue
        used = {colors[other] for other in neighbors[node] if other in colors}
        color = 0
        while color in used:
            color += 1
        colors[node] = color
    groups = [
        [node for node, color in colors.items() if color == index]
        for index in range(max(colors.values(), default=-1) + 1)
    ]
    row_indices = [np.asarray(row, dtype=np.intp) for row in rows]

    def jacobian(x: np.ndarray) -> np.ndarray:
        base = residual(x)
        result = np.zeros((len(base), len(x)), dtype=np.float64)
        steps = (
            np.sqrt(np.finfo(float).eps)
            * np.where(x >= 0, 1.0, -1.0)
            * np.maximum(1.0, np.abs(x))
        )
        for group in groups:
            for component in range(6):
                columns = np.asarray([6 * (node - 1) + component for node in group])
                shifted = x.copy()
                shifted[columns] += steps[columns]
                actual_steps = shifted[columns] - x[columns]
                difference = residual(shifted) - base
                for node, column, step in zip(group, columns, actual_steps):
                    result[row_indices[node], column] = (
                        difference[row_indices[node]] / step
                    )
        return result

    return jacobian, len(groups)


def _should_use_grouped_pose_graph_jacobian(n_views: int, color_count: int) -> bool:
    return n_views >= 6 and color_count * 10 <= (n_views - 1) * 9


def optimize_pose_graph(
    initial_poses: list[np.ndarray | list[list[float]]],
    relative_edges: list[dict[str, Any]],
    robust_loss: str = "cauchy",
    max_nfev: int = 100,
) -> dict[str, Any]:
    """Globally optimize multi-scan relative poses using non-linear least squares.

    Minimizes loop closure drift across SE(3) relative pose constraints.
    Anchor view (index 0) remains fixed at its initial coordinate frame.
    """

    def rigid_matrix(value: object) -> np.ndarray:
        try:
            matrix = np.asarray(value, dtype=np.float64)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError("INVALID_POSE_GRAPH_INPUT") from exc
        if (
            matrix.shape != (4, 4)
            or not np.isfinite(matrix).all()
            or not np.allclose(
                matrix[:3, :3].T @ matrix[:3, :3], np.eye(3), atol=1e-5, rtol=0
            )
            or not np.isclose(np.linalg.det(matrix[:3, :3]), 1.0, atol=1e-5, rtol=0)
            or not np.allclose(matrix[3], [0.0, 0.0, 0.0, 1.0], atol=1e-8, rtol=0)
        ):
            raise ValueError("INVALID_POSE_GRAPH_INPUT")
        return matrix

    try:
        poses_np = [rigid_matrix(pose) for pose in initial_poses]
        normalized_edges: list[dict[str, Any]] = []
        for edge in relative_edges:
            source, target = edge["from_idx"], edge["to_idx"]
            weight = float(edge.get("weight", edge.get("confidence", 1.0)))
            if (
                isinstance(source, bool)
                or isinstance(target, bool)
                or not isinstance(source, (int, np.integer))
                or not isinstance(target, (int, np.integer))
                or not 0 <= source < len(poses_np)
                or not 0 <= target < len(poses_np)
                or source == target
                or not math.isfinite(weight)
            ):
                raise ValueError("INVALID_POSE_GRAPH_INPUT")
            normalized_edges.append(
                {
                    "from_idx": int(source),
                    "to_idx": int(target),
                    "relative_matrix": rigid_matrix(edge["relative_matrix"]),
                    "weight": weight,
                }
            )
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        if str(exc) == "INVALID_POSE_GRAPH_INPUT":
            raise
        raise ValueError("INVALID_POSE_GRAPH_INPUT") from exc

    n_views = len(poses_np)
    if not n_views:
        raise ValueError("INVALID_POSE_GRAPH_INPUT")
    relative_edges = normalized_edges

    def pose_error_metrics(
        poses: list[np.ndarray] | np.ndarray,
    ) -> dict[str, float]:
        translation_errors = []
        rotation_errors_degrees = []
        for edge in relative_edges:
            source, target = edge["from_idx"], edge["to_idx"]
            pose_source, pose_target = poses[source], poses[target]
            model_rotation = pose_source[:3, :3].T @ pose_target[:3, :3]
            target_rotation = edge["relative_matrix"][:3, :3]
            rotation_delta = target_rotation.T @ model_rotation
            rotation_errors_degrees.append(
                float(
                    np.linalg.norm(Rotation.from_matrix(rotation_delta).as_rotvec())
                    * 180.0
                    / math.pi
                )
            )
            model_translation = pose_source[:3, :3].T @ (
                pose_target[:3, 3] - pose_source[:3, 3]
            )
            target_translation = edge["relative_matrix"][:3, 3]
            translation_errors.append(
                float(np.linalg.norm(model_translation - target_translation))
            )
        return {
            "translation_rms_coordinate_units": float(
                np.sqrt(np.mean(np.square(translation_errors)))
            )
            if translation_errors
            else 0.0,
            "rotation_rms_degrees": float(
                np.sqrt(np.mean(np.square(rotation_errors_degrees)))
            )
            if rotation_errors_degrees
            else 0.0,
        }

    if n_views == 1 or not relative_edges:
        poses_out = [pose.tolist() for pose in poses_np]
        return {
            "status": "UNCHANGED",
            "optimized_poses": poses_out,
            "iterations": 0,
            "initial_translation_rms_coordinate_units": 0.0,
            "final_translation_rms_coordinate_units": 0.0,
            "initial_rotation_rms_degrees": 0.0,
            "final_rotation_rms_degrees": 0.0,
            "drift_reduction_coordinate_units": 0.0,
        }
    x0 = []
    for k in range(1, n_views):
        r_mat = poses_np[k][:3, :3]
        t_vec = poses_np[k][:3, 3]
        rotvec = Rotation.from_matrix(r_mat).as_rotvec()
        x0.extend(rotvec.tolist())
        x0.extend(t_vec.tolist())
    x0_arr = np.asarray(x0, dtype=np.float64)
    edge_sources = np.array(
        [edge["from_idx"] for edge in relative_edges], dtype=np.intp
    )
    edge_targets = np.array([edge["to_idx"] for edge in relative_edges], dtype=np.intp)
    edge_matrices = np.stack([edge["relative_matrix"] for edge in relative_edges])
    edge_weights = np.sqrt(
        np.clip([edge["weight"] for edge in relative_edges], 0.01, 10.0)
    )

    def _state_to_poses(x: np.ndarray) -> np.ndarray:
        state = x.reshape(-1, 6)
        result = np.broadcast_to(np.eye(4), (n_views, 4, 4)).copy()
        result[0] = poses_np[0]
        result[1:, :3, :3] = Rotation.from_rotvec(state[:, :3]).as_matrix()
        result[1:, :3, 3] = state[:, 3:]
        return result

    def _residuals(x: np.ndarray) -> np.ndarray:
        poses = _state_to_poses(x)
        sources = poses[edge_sources]
        targets = poses[edge_targets]
        source_inverse = sources[:, :3, :3].transpose(0, 2, 1)
        model_rotations = source_inverse @ targets[:, :3, :3]
        model_translations = (
            source_inverse @ (targets[:, :3, 3] - sources[:, :3, 3])[..., None]
        )[..., 0]
        rotation_delta = edge_matrices[:, :3, :3].transpose(0, 2, 1) @ model_rotations
        rotation_errors = Rotation.from_matrix(rotation_delta).as_rotvec() * 50.0
        translation_errors = model_translations - edge_matrices[:, :3, 3]
        return np.asarray(
            np.concatenate((rotation_errors, translation_errors), axis=1)
            * edge_weights[:, None]
        ).ravel()

    initial_metrics = pose_error_metrics(poses_np)

    jac: str | Callable[[np.ndarray], np.ndarray] = "2-point"
    if n_views >= 6:
        jacobian, color_count = _grouped_pose_graph_jacobian(
            _residuals, n_views, np.column_stack((edge_sources, edge_targets))
        )
        # shortcut: on the measured host grouping needs at least 10% fewer colors; remeasure for other hardware.
        if _should_use_grouped_pose_graph_jacobian(n_views, color_count):
            jac = jacobian
    opt = least_squares(
        _residuals,
        x0_arr,
        jac=jac,
        loss=robust_loss,
        f_scale=1.0,
        max_nfev=max_nfev,
    )

    final_poses = _state_to_poses(opt.x)
    final_metrics = pose_error_metrics(final_poses)

    return {
        "status": "OPTIMIZED" if opt.success else "PARTIAL",
        "optimized_poses": [p.tolist() for p in final_poses],
        "iterations": int(opt.nfev),
        "initial_translation_rms_coordinate_units": initial_metrics[
            "translation_rms_coordinate_units"
        ],
        "final_translation_rms_coordinate_units": final_metrics[
            "translation_rms_coordinate_units"
        ],
        "initial_rotation_rms_degrees": initial_metrics["rotation_rms_degrees"],
        "final_rotation_rms_degrees": final_metrics["rotation_rms_degrees"],
        "drift_reduction_coordinate_units": max(
            0.0,
            initial_metrics["translation_rms_coordinate_units"]
            - final_metrics["translation_rms_coordinate_units"],
        ),
        "edge_count": len(relative_edges),
        "acceleration": "CPU",
        "device": "cpu",
    }
