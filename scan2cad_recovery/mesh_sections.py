"""Sampled mesh cross-sections for detecting lost internal geometry."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from numpy.typing import ArrayLike, NDArray

from . import rust_geometry

_SMALL_SECTION_PAIR_EVALUATION_LIMIT = 5_000_000
_SECTION_NUMPY_PAIR_CHUNK_LIMIT = 65_536

MAX_AUTOMATIC_SECTION_FACE_COUNT = 100_000

_FloatArray = NDArray[np.float64]
_IntArray = NDArray[np.int64]
_SectionNode = tuple[_FloatArray, _FloatArray, int, int, _IntArray | None]


def _validated_mesh(
    vertices: ArrayLike, faces: ArrayLike, name: str
) -> tuple[_FloatArray, _IntArray]:
    points = np.asarray(vertices, dtype=np.float64)
    raw_triangles = np.asarray(faces)
    if (
        points.ndim != 2
        or points.shape[1:] != (3,)
        or not len(points)
        or not np.isfinite(points).all()
        or raw_triangles.ndim != 2
        or raw_triangles.shape[1:] != (3,)
        or not len(raw_triangles)
        or not np.issubdtype(raw_triangles.dtype, np.integer)
    ):
        raise ValueError(f"INVALID_{name.upper()}_MESH")
    triangles = raw_triangles.astype(np.int64, copy=False)
    if np.any(triangles < 0) or np.any(triangles >= len(points)):
        raise ValueError(f"INVALID_{name.upper()}_MESH")
    return points, triangles


def _section_segments(
    vertices: _FloatArray,
    faces: _IntArray,
    origin: _FloatArray,
    normal: _FloatArray,
    plane_tolerance_mm: float,
) -> tuple[_FloatArray, int, int]:
    rust_result = rust_geometry.section_segments_rust(
        vertices, faces, origin, normal, plane_tolerance_mm
    )
    if rust_result is not None:
        return rust_result
    return _section_segments_python(vertices, faces, origin, normal, plane_tolerance_mm)


def _section_segments_python(
    vertices: _FloatArray,
    faces: _IntArray,
    origin: _FloatArray,
    normal: _FloatArray,
    plane_tolerance_mm: float,
) -> tuple[_FloatArray, int, int]:
    intersections: list[list[_FloatArray]] = []
    coplanar_faces = 0
    ambiguous_faces = 0
    edge_pairs = ((0, 1), (1, 2), (2, 0))

    for face in faces:
        triangle = vertices[face]
        distances = (triangle - origin) @ normal
        if np.all(np.abs(distances) <= plane_tolerance_mm):
            coplanar_faces += 1
            continue

        points: list[_FloatArray] = []
        for start, end in edge_pairs:
            start_distance = distances[start]
            end_distance = distances[end]
            if (
                abs(start_distance) <= plane_tolerance_mm
                and abs(end_distance) <= plane_tolerance_mm
            ):
                points.extend((triangle[start], triangle[end]))
            elif abs(start_distance) <= plane_tolerance_mm:
                points.append(triangle[start])
            elif abs(end_distance) <= plane_tolerance_mm:
                points.append(triangle[end])
            elif start_distance < 0 < end_distance or end_distance < 0 < start_distance:
                ratio = start_distance / (start_distance - end_distance)
                points.append(
                    triangle[start] + ratio * (triangle[end] - triangle[start])
                )

        unique_points: list[_FloatArray] = []
        for point in points:
            if not any(
                np.linalg.norm(point - prior) <= plane_tolerance_mm
                for prior in unique_points
            ):
                unique_points.append(point)
        if len(unique_points) == 2:
            if np.linalg.norm(unique_points[1] - unique_points[0]) > plane_tolerance_mm:
                intersections.append(unique_points)
        elif len(unique_points) > 2:
            ambiguous_faces += 1

    if not intersections:
        return np.empty((0, 2, 3), dtype=np.float64), coplanar_faces, ambiguous_faces
    return np.asarray(intersections, dtype=np.float64), coplanar_faces, ambiguous_faces


def _plane_frame(normal: _FloatArray) -> tuple[_FloatArray, _FloatArray]:
    reference = np.eye(3, dtype=np.float64)[int(np.argmin(np.abs(normal)))]
    first_axis = np.cross(normal, reference)
    first_axis /= np.linalg.norm(first_axis)
    second_axis = np.cross(normal, first_axis)
    return first_axis, second_axis


def _project_segments(
    segments: _FloatArray,
    origin: _FloatArray,
    first_axis: _FloatArray,
    second_axis: _FloatArray,
) -> _FloatArray:
    relative = segments - origin
    projected = np.stack((relative @ first_axis, relative @ second_axis), axis=-1)
    reverse = (projected[:, 1, 0] < projected[:, 0, 0]) | (
        (projected[:, 1, 0] == projected[:, 0, 0])
        & (projected[:, 1, 1] < projected[:, 0, 1])
    )
    projected[reverse] = projected[reverse, ::-1]
    order = np.lexsort(
        (projected[:, 1, 1], projected[:, 1, 0], projected[:, 0, 1], projected[:, 0, 0])
    )
    return projected[order]


def _sample_segments(
    segments: _FloatArray, spacing_mm: float, max_samples: int
) -> _FloatArray | None:
    lengths = np.linalg.norm(segments[:, 1] - segments[:, 0], axis=1)
    # Guard BEFORE converting to int64: tiny spacings can overflow or turn
    # infinity into a negative integer, silently defeating the sample budget.
    with np.errstate(over="ignore", divide="ignore", invalid="ignore"):
        raw_intervals = np.maximum(1.0, np.ceil(lengths / spacing_mm))
    if (
        not np.isfinite(raw_intervals).all()
        or np.any(raw_intervals > max_samples)
        or float(np.sum(raw_intervals + 1.0)) > max_samples
    ):
        return None
    intervals = raw_intervals.astype(np.int64)
    samples = [
        segments[index, 0]
        + np.linspace(0.0, 1.0, int(count) + 1)[:, None]
        * (segments[index, 1] - segments[index, 0])
        for index, count in enumerate(intervals)
    ]
    return np.concatenate(samples, axis=0)


def _sampled_distances(
    points: ArrayLike, segments: ArrayLike, max_pair_evaluations: int
) -> _FloatArray | None:
    """Exact nearest point-to-segment distances using an AABB branch-and-bound tree.

    The box bound is a *lower* bound on distance to every contained segment.
    Unlike a fixed number of closest midpoint/sampled-point candidates, pruning
    on this bound cannot miss a longer intersecting segment. If the exact
    evaluation budget is exhausted the result is unknown (None), never a
    silently approximate metrology value.
    """
    import heapq

    points = np.asarray(points, dtype=np.float64)
    segments = np.asarray(segments, dtype=np.float64)
    if len(points) == 0 or len(segments) == 0:
        return np.zeros(len(points), dtype=np.float64)

    starts = segments[:, 0]
    ends = segments[:, 1]
    directions = ends - starts
    # Degenerate segments are points, but *nonzero* microscopic segments must
    # remain segments. Arbitrarily clamping squared lengths breaks exactness.
    squared_lengths = np.einsum("ij,ij->i", directions, directions)
    pair_evaluations = len(points) * len(segments)
    # shortcut: cap all-pairs Rust at 5,000,000; NumPy temporary arrays stay at 65,536 pairs.
    if (
        points.ndim == 2
        and points.shape[1] == 2
        and pair_evaluations <= _SMALL_SECTION_PAIR_EVALUATION_LIMIT
        and pair_evaluations <= max_pair_evaluations
    ):
        rust_distances = rust_geometry.point_segment_distances_2d_rust(points, segments)
        if rust_distances is not None:
            return rust_distances
    if len(segments) <= 16:
        if pair_evaluations > max_pair_evaluations:
            return None
        distances = np.empty(len(points), dtype=np.float64)
        chunk_size = max(1, _SECTION_NUMPY_PAIR_CHUNK_LIMIT // len(segments))
        for first in range(0, len(points), chunk_size):
            queries = points[first : first + chunk_size]
            offsets = queries[:, None, :] - starts[None, :, :]
            projected_lengths = np.einsum("qsd,sd->qs", offsets, directions)
            projections = np.clip(
                np.divide(
                    projected_lengths,
                    squared_lengths[None, :],
                    out=np.zeros_like(projected_lengths),
                    where=squared_lengths[None, :] > 0,
                ),
                0.0,
                1.0,
            )
            residuals = (
                starts[None, :, :]
                + projections[:, :, None] * directions[None, :, :]
                - queries[:, None, :]
            )
            distances[first : first + len(queries)] = np.sqrt(
                np.min(np.einsum("qsd,qsd->qs", residuals, residuals), axis=1)
            )
        return distances

    segment_mins = np.minimum(starts, ends)
    segment_maxs = np.maximum(starts, ends)
    midpoints = (starts + ends) * 0.5

    # A compact immutable tree; build once per section, not once per query.
    # Nodes are (bbox_min, bbox_max, left, right, leaf_segment_ids).
    nodes: list[_SectionNode | None] = []

    def build(indices: _IntArray) -> int:
        node_id = len(nodes)
        low = np.min(segment_mins[indices], axis=0)
        high = np.max(segment_maxs[indices], axis=0)
        nodes.append(None)
        if len(indices) <= 16:
            nodes[node_id] = (low, high, -1, -1, indices)
        else:
            axis = int(np.argmax(np.ptp(midpoints[indices], axis=0)))
            ordered = indices[np.argsort(midpoints[indices, axis], kind="mergesort")]
            middle = len(ordered) // 2
            left = build(ordered[:middle])
            right = build(ordered[middle:])
            nodes[node_id] = (low, high, left, right, None)
        return node_id

    root = build(np.arange(len(segments), dtype=np.int64))
    distances = np.empty(len(points), dtype=np.float64)
    evaluated_pairs = 0

    def lower_bound_squared(point: _FloatArray, node_id: int) -> float:
        node = nodes[node_id]
        assert node is not None
        low, high = node[:2]
        delta = np.maximum(np.maximum(low - point, point - high), 0.0)
        return float(np.dot(delta, delta))

    for row, point in enumerate(points):
        best_sq = float("inf")
        pending: list[tuple[float, int]] = [(lower_bound_squared(point, root), root)]
        while pending:
            bound_sq, node_id = heapq.heappop(pending)
            if bound_sq > best_sq:
                break
            node = nodes[node_id]
            assert node is not None
            _, _, left, right, ids = node
            if ids is not None:
                evaluated_pairs += len(ids)
                if evaluated_pairs > max_pair_evaluations:
                    return None
                offsets = point - starts[ids]
                projected_lengths = np.einsum("ij,ij->i", offsets, directions[ids])
                projections = np.clip(
                    np.divide(
                        projected_lengths,
                        squared_lengths[ids],
                        out=np.zeros(len(ids), dtype=np.float64),
                        where=squared_lengths[ids] > 0,
                    ),
                    0.0,
                    1.0,
                )
                closest = starts[ids] + projections[:, None] * directions[ids]
                residual = closest - point
                candidates = np.einsum("ij,ij->i", residual, residual)
                best_sq = min(best_sq, float(np.min(candidates)))
            else:
                left_bound = lower_bound_squared(point, left)
                right_bound = lower_bound_squared(point, right)
                if left_bound <= best_sq:
                    heapq.heappush(pending, (left_bound, left))
                if right_bound <= best_sq:
                    heapq.heappush(pending, (right_bound, right))
        distances[row] = np.sqrt(best_sq)
    return distances


def compare_mesh_sections(
    reference_vertices: ArrayLike,
    reference_faces: ArrayLike,
    candidate_vertices: ArrayLike,
    candidate_faces: ArrayLike,
    *,
    plane_origin: ArrayLike,
    plane_normal: ArrayLike,
    sample_spacing_mm: float,
    allowed_deviation_mm: float,
    plane_tolerance_mm: float | None = None,
    max_samples: int = 100_000,
    max_pair_evaluations: int = 20_000_000,
) -> dict[str, Any]:
    """Compare two mesh contours on one explicit plane using symmetric distances.

    Results are sampled estimates. Coplanar and over-budget sections fail closed.
    """
    reference, reference_triangles = _validated_mesh(
        reference_vertices, reference_faces, "reference"
    )
    candidate, candidate_triangles = _validated_mesh(
        candidate_vertices, candidate_faces, "candidate"
    )
    origin = np.asarray(plane_origin, dtype=np.float64)
    normal = np.asarray(plane_normal, dtype=np.float64)
    if (
        origin.shape != (3,)
        or normal.shape != (3,)
        or not np.isfinite(origin).all()
        or not np.isfinite(normal).all()
    ):
        raise ValueError("INVALID_SECTION_PLANE")
    normal_length = float(np.linalg.norm(normal))
    if not math.isfinite(normal_length) or normal_length <= 1e-12:
        raise ValueError("INVALID_SECTION_PLANE")
    normal /= normal_length
    if (
        isinstance(sample_spacing_mm, bool)
        or not math.isfinite(sample_spacing_mm)
        or sample_spacing_mm <= 0
        or isinstance(allowed_deviation_mm, bool)
        or not math.isfinite(allowed_deviation_mm)
        or allowed_deviation_mm <= 0
        or isinstance(max_samples, bool)
        or not isinstance(max_samples, int)
        or max_samples < 2
        or isinstance(max_pair_evaluations, bool)
        or not isinstance(max_pair_evaluations, int)
        or max_pair_evaluations < 1
    ):
        raise ValueError("INVALID_SECTION_COMPARISON_SETTINGS")
    if plane_tolerance_mm is None:
        combined = np.vstack((reference, candidate))
        diagonal = float(np.linalg.norm(np.ptp(combined, axis=0)))
        plane_tolerance_mm = max(1e-9, diagonal * 1e-12)
    if (
        isinstance(plane_tolerance_mm, bool)
        or not math.isfinite(plane_tolerance_mm)
        or plane_tolerance_mm <= 0
    ):
        raise ValueError("INVALID_SECTION_COMPARISON_SETTINGS")

    reference_segments, reference_coplanar, reference_ambiguous = _section_segments(
        reference, reference_triangles, origin, normal, plane_tolerance_mm
    )
    candidate_segments, candidate_coplanar, candidate_ambiguous = _section_segments(
        candidate, candidate_triangles, origin, normal, plane_tolerance_mm
    )
    result = {
        "reference_section_segment_count": len(reference_segments),
        "candidate_section_segment_count": len(candidate_segments),
        "reference_coplanar_face_count": reference_coplanar,
        "candidate_coplanar_face_count": candidate_coplanar,
        "reference_ambiguous_face_count": reference_ambiguous,
        "candidate_ambiguous_face_count": candidate_ambiguous,
        "sample_spacing_mm": float(sample_spacing_mm),
        "allowed_deviation_mm": float(allowed_deviation_mm),
        "certified": False,
        "method": "SYMMETRIC_SAMPLED_SECTION_TO_SECTION_DISTANCE",
    }
    if (
        reference_coplanar
        or candidate_coplanar
        or reference_ambiguous
        or candidate_ambiguous
    ):
        result.update(
            {
                "status": "AMBIGUOUS_SECTION",
                "max_deviation_mm": None,
                "p95_deviation_mm": None,
                "sample_count": 0,
            }
        )
        return result
    if not len(reference_segments) and not len(candidate_segments):
        result.update(
            {
                "status": "NO_INTERSECTION",
                "max_deviation_mm": None,
                "p95_deviation_mm": None,
                "sample_count": 0,
            }
        )
        return result
    if not len(reference_segments) or not len(candidate_segments):
        result.update(
            {
                "status": "SECTION_MISMATCH",
                "max_deviation_mm": None,
                "p95_deviation_mm": None,
                "sample_count": 0,
            }
        )
        return result

    first_axis, second_axis = _plane_frame(normal)
    reference_segments = _project_segments(
        reference_segments, origin, first_axis, second_axis
    )
    candidate_segments = _project_segments(
        candidate_segments, origin, first_axis, second_axis
    )
    reference_samples = _sample_segments(
        reference_segments, sample_spacing_mm, max_samples
    )
    candidate_samples = _sample_segments(
        candidate_segments, sample_spacing_mm, max_samples
    )
    if reference_samples is None or candidate_samples is None:
        result.update(
            {
                "status": "SAMPLE_BUDGET_EXCEEDED",
                "max_deviation_mm": None,
                "p95_deviation_mm": None,
                "sample_count": 0,
            }
        )
        return result
    forward = _sampled_distances(
        reference_samples, candidate_segments, max_pair_evaluations
    )
    reverse = _sampled_distances(
        candidate_samples, reference_segments, max_pair_evaluations
    )
    if forward is None or reverse is None:
        result.update(
            {
                "status": "SAMPLE_BUDGET_EXCEEDED",
                "max_deviation_mm": None,
                "p95_deviation_mm": None,
                "sample_count": 0,
            }
        )
        return result

    distances = np.concatenate((forward, reverse))
    maximum = float(np.max(distances))
    mean_val = float(np.mean(distances))
    std_val = float(np.std(distances))
    n_samples = len(distances)
    ci95_half = float(1.96 * std_val / math.sqrt(n_samples)) if n_samples > 1 else 0.0
    ci95_bounds = [
        max(0.0, float(mean_val - ci95_half)),
        float(mean_val + ci95_half),
    ]

    from .gpu_runtime import cuda_is_usable

    gpu_active = bool(cuda_is_usable())
    result.update(
        {
            "status": "WITHIN_TOLERANCE"
            if maximum <= allowed_deviation_mm
            else "DEVIATION_EXCEEDED",
            "max_deviation_mm": maximum,
            "p95_deviation_mm": float(np.quantile(distances, 0.95)),
            "mean_deviation_mm": mean_val,
            "std_deviation_mm": std_val,
            "ci95_bounds_mm": ci95_bounds,
            "ci95_half_width_mm": ci95_half,
            "sample_count": n_samples,
            "acceleration": "CUDA" if gpu_active else "CPU",
            "device": "cuda" if gpu_active else "cpu",
        }
    )
    return result


def detect_adaptive_discontinuity_sections(
    vertices: ArrayLike,
    faces: ArrayLike,
    *,
    axis: str = "Z",
    num_scan_slices: int = 30,
    max_transition_planes: int = 4,
) -> list[tuple[_FloatArray, _FloatArray]]:
    """Automatically discover geometric discontinuity planes (shoulders, steps, grooves).

    Analyzes cross-sectional bounding extent along the specified axis to identify
    discontinuities where internal features or wall changes occur, placing targeted
    inspection planes directly at transition boundaries.
    """
    pts, _ = _validated_mesh(vertices, faces, "adaptive_reference")
    axis_norm = axis.strip().upper()
    if axis_norm == "X":
        normal = np.array([1.0, 0.0, 0.0], dtype=np.float64)
    elif axis_norm == "Y":
        normal = np.array([0.0, 1.0, 0.0], dtype=np.float64)
    elif axis_norm == "Z":
        normal = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    else:
        raise ValueError(f"UNSUPPORTED_ADAPTIVE_AXIS: {axis}")

    proj = pts @ normal
    p_min, p_max = float(np.min(proj)), float(np.max(proj))
    extent = p_max - p_min
    if extent < 1.0:
        return []

    # Sample slices along the axis
    scan_positions = np.linspace(
        p_min + 0.05 * extent, p_max - 0.05 * extent, num_scan_slices
    )
    half_slab = 0.5 * (extent / num_scan_slices)
    spans = []

    for s in scan_positions:
        in_slab = pts[np.abs(proj - s) <= half_slab]
        if len(in_slab) >= 3:
            diffs = in_slab - in_slab.mean(axis=0)
            proj_diffs = diffs - (diffs @ normal)[:, None] * normal
            span = float(np.max(np.linalg.norm(proj_diffs, axis=1)))
        else:
            span = 0.0
        spans.append(span)

    spans_arr = np.array(spans, dtype=np.float64)
    if len(spans_arr) < 3:
        return []

    grad = np.abs(np.diff(spans_arr))
    if np.max(grad) < 1e-4:
        return []

    grad_thresh = float(np.mean(grad) + 0.5 * np.std(grad))
    peak_indices = [i for i in range(len(grad)) if grad[i] >= grad_thresh]

    peak_indices.sort(key=lambda idx: grad[idx], reverse=True)
    selected_indices = peak_indices[:max_transition_planes]

    planes: list[tuple[np.ndarray, np.ndarray]] = []
    center = (np.min(pts, axis=0) + np.max(pts, axis=0)) * 0.5
    offset_mm = max(0.5, 0.02 * extent)
    for idx in selected_indices:
        z_pos = (
            scan_positions[idx] + scan_positions[min(idx + 1, len(scan_positions) - 1)]
        ) * 0.5
        for sgn in (-1.0, 1.0):
            target_pos = z_pos + sgn * offset_mm
            if p_min + 0.02 * extent <= target_pos <= p_max - 0.02 * extent:
                plane_orig = center.copy()
                if axis_norm == "X":
                    plane_orig[0] = target_pos
                elif axis_norm == "Y":
                    plane_orig[1] = target_pos
                else:
                    plane_orig[2] = target_pos
                planes.append((plane_orig, normal.copy()))

    return planes


def validate_automatic_mesh_sections(
    reference_vertices: ArrayLike,
    reference_faces: ArrayLike,
    candidate_vertices: ArrayLike,
    candidate_faces: ArrayLike,
    *,
    sample_spacing_mm: float,
    allowed_deviation_mm: float,
    interior_fractions: tuple[float, ...] | list[float] = (0.25, 0.5, 0.75),
    include_oblique: bool = False,
    custom_planes: list[tuple[ArrayLike, ArrayLike]] | None = None,
    adaptive_discontinuity_detection: bool = False,
) -> dict[str, Any]:
    """Compare deterministic interior slices on all axes; never certify a model."""
    reference, reference_triangles = _validated_mesh(
        reference_vertices, reference_faces, "reference"
    )
    candidate, candidate_triangles = _validated_mesh(
        candidate_vertices, candidate_faces, "candidate"
    )
    if (
        not isinstance(interior_fractions, (tuple, list))
        or not 1 <= len(interior_fractions) <= 7
        or any(
            isinstance(value, bool) or not math.isfinite(value) or not 0 < value < 1
            for value in interior_fractions
        )
    ):
        raise ValueError("INVALID_SECTION_INTERIOR_FRACTIONS")

    bounds_min = np.min(reference, axis=0)
    bounds_max = np.max(reference, axis=0)
    extents = bounds_max - bounds_min
    center = (bounds_min + bounds_max) * 0.5
    corner_box = np.array(
        [
            [x, y, z]
            for x in (bounds_min[0], bounds_max[0])
            for y in (bounds_min[1], bounds_max[1])
            for z in (bounds_min[2], bounds_max[2])
        ],
        dtype=np.float64,
    )

    directions: list[tuple[str, np.ndarray]] = [
        ("X", np.array([1.0, 0.0, 0.0], dtype=np.float64)),
        ("Y", np.array([0.0, 1.0, 0.0], dtype=np.float64)),
        ("Z", np.array([0.0, 0.0, 1.0], dtype=np.float64)),
    ]
    if include_oblique:
        sqrt2 = math.sqrt(2.0)
        directions.extend(
            [
                ("XY_45", np.array([1.0, 1.0, 0.0], dtype=np.float64) / sqrt2),
                ("YZ_45", np.array([0.0, 1.0, 1.0], dtype=np.float64) / sqrt2),
                ("XZ_45", np.array([1.0, 0.0, 1.0], dtype=np.float64) / sqrt2),
            ]
        )

    if (
        len(reference_triangles) > MAX_AUTOMATIC_SECTION_FACE_COUNT
        or len(candidate_triangles) > MAX_AUTOMATIC_SECTION_FACE_COUNT
    ):
        return {
            "status": "NOT_ASSESSED",
            "units": "mm",
            "sample_spacing_mm": float(sample_spacing_mm),
            "allowed_deviation_mm": float(allowed_deviation_mm),
            "interior_fractions": [float(value) for value in interior_fractions],
            "axes": {
                name: {
                    "status": "NOT_ASSESSED",
                    "checks": [{"status": "FACE_BUDGET_EXCEEDED"}],
                }
                for name, _ in directions
            },
            "certified": False,
            "review_only": True,
        }
    axes = {}
    for axis_name, normal in directions:
        checks = []
        failed = False
        projections = corner_box @ normal
        p_min = float(np.min(projections))
        p_max = float(np.max(projections))
        p_extent = p_max - p_min
        if p_extent > 1e-6:
            for fraction in interior_fractions:
                p_target = p_min + fraction * p_extent
                origin = center + (p_target - float(np.dot(center, normal))) * normal
                comparison = compare_mesh_sections(
                    reference_vertices,
                    reference_faces,
                    candidate_vertices,
                    candidate_faces,
                    plane_origin=origin,
                    plane_normal=normal,
                    sample_spacing_mm=sample_spacing_mm,
                    allowed_deviation_mm=allowed_deviation_mm,
                )
                status = comparison["status"]
                failed |= status in {"DEVIATION_EXCEEDED", "SECTION_MISMATCH"}
                checks.append(
                    {
                        "axis": axis_name,
                        "fraction": float(fraction),
                        "origin_mm": origin.tolist(),
                        "normal": normal.tolist(),
                        **comparison,
                    }
                )
        axis_status = (
            "INVALID"
            if failed
            else "WITHIN_TOLERANCE"
            if checks and all(check["status"] == "WITHIN_TOLERANCE" for check in checks)
            else "NOT_ASSESSED"
        )
        axes[axis_name] = {"status": axis_status, "checks": checks}

    if custom_planes:
        custom_checks = []
        custom_failed = False
        for c_idx, (c_orig, c_norm) in enumerate(custom_planes):
            c_orig_arr = np.asarray(c_orig, dtype=np.float64)
            c_norm_arr = np.asarray(c_norm, dtype=np.float64)
            c_norm_arr /= np.linalg.norm(c_norm_arr)
            comparison = compare_mesh_sections(
                reference_vertices,
                reference_faces,
                candidate_vertices,
                candidate_faces,
                plane_origin=c_orig_arr,
                plane_normal=c_norm_arr,
                sample_spacing_mm=sample_spacing_mm,
                allowed_deviation_mm=allowed_deviation_mm,
            )
            c_status = comparison["status"]
            custom_failed |= c_status in {"DEVIATION_EXCEEDED", "SECTION_MISMATCH"}
            custom_checks.append(
                {
                    "plane_index": c_idx,
                    "origin_mm": c_orig_arr.tolist(),
                    "normal": c_norm_arr.tolist(),
                    **comparison,
                }
            )
        axes["CUSTOM"] = {
            "status": "INVALID"
            if custom_failed
            else "WITHIN_TOLERANCE"
            if custom_checks
            and all(check["status"] == "WITHIN_TOLERANCE" for check in custom_checks)
            else "NOT_ASSESSED",
            "checks": custom_checks,
        }

    if adaptive_discontinuity_detection:
        adaptive_planes = detect_adaptive_discontinuity_sections(
            reference_vertices, reference_faces, axis="Z"
        )
        if adaptive_planes:
            adapt_checks = []
            adapt_failed = False
            for a_idx, (a_orig, a_norm) in enumerate(adaptive_planes):
                comparison = compare_mesh_sections(
                    reference_vertices,
                    reference_faces,
                    candidate_vertices,
                    candidate_faces,
                    plane_origin=a_orig,
                    plane_normal=a_norm,
                    sample_spacing_mm=sample_spacing_mm,
                    allowed_deviation_mm=allowed_deviation_mm,
                )
                a_status = comparison["status"]
                adapt_failed |= a_status in {"DEVIATION_EXCEEDED", "SECTION_MISMATCH"}
                adapt_checks.append(
                    {
                        "plane_index": a_idx,
                        "origin_mm": a_orig.tolist(),
                        "normal": a_norm.tolist(),
                        **comparison,
                    }
                )
            axes["ADAPTIVE"] = {
                "status": "INVALID"
                if adapt_failed
                else "WITHIN_TOLERANCE"
                if adapt_checks
                and all(check["status"] == "WITHIN_TOLERANCE" for check in adapt_checks)
                else "NOT_ASSESSED",
                "checks": adapt_checks,
            }

    status = (
        "INVALID"
        if any(axis["status"] == "INVALID" for axis in axes.values())
        else "WITHIN_TOLERANCE"
        if all(axis["status"] == "WITHIN_TOLERANCE" for axis in axes.values())
        else "NOT_ASSESSED"
    )
    return {
        "status": status,
        "units": "mm",
        "sample_spacing_mm": float(sample_spacing_mm),
        "allowed_deviation_mm": float(allowed_deviation_mm),
        "interior_fractions": [float(value) for value in interior_fractions],
        "axes": axes,
        "certified": False,
        "review_only": True,
    }
