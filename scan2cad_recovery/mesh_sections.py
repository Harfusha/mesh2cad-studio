"""Sampled mesh cross-sections for detecting lost internal geometry."""
from __future__ import annotations

import math

import numpy as np


def _validated_mesh(vertices, faces, name):
    points = np.asarray(vertices, dtype=np.float64)
    raw_triangles = np.asarray(faces)
    if (points.ndim != 2 or points.shape[1:] != (3,) or not len(points)
            or not np.isfinite(points).all() or raw_triangles.ndim != 2
            or raw_triangles.shape[1:] != (3,) or not len(raw_triangles)
            or not np.issubdtype(raw_triangles.dtype, np.integer)):
        raise ValueError(f"INVALID_{name.upper()}_MESH")
    triangles = raw_triangles.astype(np.int64, copy=False)
    if (
        np.any(triangles < 0) or np.any(triangles >= len(points))
    ):
        raise ValueError(f"INVALID_{name.upper()}_MESH")
    return points, triangles


def _section_segments(vertices, faces, origin, normal, plane_tolerance_mm):
    intersections = []
    coplanar_faces = 0
    ambiguous_faces = 0
    edge_pairs = ((0, 1), (1, 2), (2, 0))

    for face in faces:
        triangle = vertices[face]
        distances = (triangle - origin) @ normal
        if np.all(np.abs(distances) <= plane_tolerance_mm):
            coplanar_faces += 1
            continue

        points = []
        for start, end in edge_pairs:
            start_distance = distances[start]
            end_distance = distances[end]
            if (abs(start_distance) <= plane_tolerance_mm
                    and abs(end_distance) <= plane_tolerance_mm):
                points.extend((triangle[start], triangle[end]))
            elif abs(start_distance) <= plane_tolerance_mm:
                points.append(triangle[start])
            elif abs(end_distance) <= plane_tolerance_mm:
                points.append(triangle[end])
            elif (start_distance < 0 < end_distance
                  or end_distance < 0 < start_distance):
                ratio = start_distance / (start_distance - end_distance)
                points.append(triangle[start] + ratio * (triangle[end] - triangle[start]))

        unique_points = []
        for point in points:
            if not any(np.linalg.norm(point - prior) <= plane_tolerance_mm
                       for prior in unique_points):
                unique_points.append(point)
        if len(unique_points) == 2:
            if np.linalg.norm(unique_points[1] - unique_points[0]) > plane_tolerance_mm:
                intersections.append(unique_points)
        elif len(unique_points) > 2:
            ambiguous_faces += 1

    if not intersections:
        return np.empty((0, 2, 3), dtype=np.float64), coplanar_faces, ambiguous_faces
    return np.asarray(intersections, dtype=np.float64), coplanar_faces, ambiguous_faces


def _plane_frame(normal):
    reference = np.eye(3, dtype=np.float64)[int(np.argmin(np.abs(normal)))]
    first_axis = np.cross(normal, reference)
    first_axis /= np.linalg.norm(first_axis)
    second_axis = np.cross(normal, first_axis)
    return first_axis, second_axis


def _project_segments(segments, origin, first_axis, second_axis):
    relative = segments - origin
    projected = np.stack((relative @ first_axis, relative @ second_axis), axis=-1)
    reverse = ((projected[:, 1, 0] < projected[:, 0, 0])
               | ((projected[:, 1, 0] == projected[:, 0, 0])
                  & (projected[:, 1, 1] < projected[:, 0, 1])))
    projected[reverse] = projected[reverse, ::-1]
    order = np.lexsort((projected[:, 1, 1], projected[:, 1, 0],
                        projected[:, 0, 1], projected[:, 0, 0]))
    return projected[order]


def _sample_segments(segments, spacing_mm, max_samples):
    lengths = np.linalg.norm(segments[:, 1] - segments[:, 0], axis=1)
    # Guard BEFORE converting to int64: tiny spacings can overflow or turn
    # infinity into a negative integer, silently defeating the sample budget.
    with np.errstate(over="ignore", divide="ignore", invalid="ignore"):
        raw_intervals = np.maximum(1.0, np.ceil(lengths / spacing_mm))
    if (not np.isfinite(raw_intervals).all()
            or np.any(raw_intervals > max_samples)
            or float(np.sum(raw_intervals + 1.0)) > max_samples):
        return None
    intervals = raw_intervals.astype(np.int64)
    samples = [
        segments[index, 0] + np.linspace(0.0, 1.0, int(count) + 1)[:, None]
        * (segments[index, 1] - segments[index, 0])
        for index, count in enumerate(intervals)
    ]
    return np.concatenate(samples, axis=0)


def _sampled_distances(points, segments, max_pair_evaluations):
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
    segment_mins = np.minimum(starts, ends)
    segment_maxs = np.maximum(starts, ends)
    midpoints = (starts + ends) * 0.5

    # A compact immutable tree; build once per section, not once per query.
    # Nodes are (bbox_min, bbox_max, left, right, leaf_segment_ids).
    nodes = []

    def build(indices):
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

    def lower_bound_squared(point, node_id):
        low, high = nodes[node_id][:2]
        delta = np.maximum(np.maximum(low - point, point - high), 0.0)
        return float(np.dot(delta, delta))

    for row, point in enumerate(points):
        best_sq = float("inf")
        pending = [(lower_bound_squared(point, root), root)]
        while pending:
            bound_sq, node_id = heapq.heappop(pending)
            if bound_sq > best_sq:
                break
            _, _, left, right, ids = nodes[node_id]
            if ids is not None:
                evaluated_pairs += len(ids)
                if evaluated_pairs > max_pair_evaluations:
                    return None
                offsets = point - starts[ids]
                projected_lengths = np.einsum("ij,ij->i", offsets, directions[ids])
                projections = np.clip(
                    np.divide(
                        projected_lengths, squared_lengths[ids],
                        out=np.zeros(len(ids), dtype=np.float64),
                        where=squared_lengths[ids] > 0,
                    ),
                    0.0, 1.0,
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
    reference_vertices,
    reference_faces,
    candidate_vertices,
    candidate_faces,
    *,
    plane_origin,
    plane_normal,
    sample_spacing_mm: float,
    allowed_deviation_mm: float,
    plane_tolerance_mm: float | None = None,
    max_samples: int = 100_000,
    max_pair_evaluations: int = 20_000_000,
) -> dict:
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
    if (origin.shape != (3,) or normal.shape != (3,) or not np.isfinite(origin).all()
            or not np.isfinite(normal).all()):
        raise ValueError("INVALID_SECTION_PLANE")
    normal_length = float(np.linalg.norm(normal))
    if not math.isfinite(normal_length) or normal_length <= 1e-12:
        raise ValueError("INVALID_SECTION_PLANE")
    normal /= normal_length
    if (isinstance(sample_spacing_mm, bool) or not math.isfinite(sample_spacing_mm)
            or sample_spacing_mm <= 0 or isinstance(allowed_deviation_mm, bool)
            or not math.isfinite(allowed_deviation_mm) or allowed_deviation_mm <= 0
            or isinstance(max_samples, bool) or not isinstance(max_samples, int)
            or max_samples < 2
            or isinstance(max_pair_evaluations, bool)
            or not isinstance(max_pair_evaluations, int) or max_pair_evaluations < 1):
        raise ValueError("INVALID_SECTION_COMPARISON_SETTINGS")
    if plane_tolerance_mm is None:
        combined = np.vstack((reference, candidate))
        diagonal = float(np.linalg.norm(np.ptp(combined, axis=0)))
        plane_tolerance_mm = max(1e-9, diagonal * 1e-12)
    if (isinstance(plane_tolerance_mm, bool) or not math.isfinite(plane_tolerance_mm)
            or plane_tolerance_mm <= 0):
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
    if reference_coplanar or candidate_coplanar or reference_ambiguous or candidate_ambiguous:
        result.update({"status": "AMBIGUOUS_SECTION", "max_deviation_mm": None,
                       "p95_deviation_mm": None, "sample_count": 0})
        return result
    if not len(reference_segments) and not len(candidate_segments):
        result.update({"status": "NO_INTERSECTION", "max_deviation_mm": None,
                       "p95_deviation_mm": None, "sample_count": 0})
        return result
    if not len(reference_segments) or not len(candidate_segments):
        result.update({"status": "SECTION_MISMATCH", "max_deviation_mm": None,
                       "p95_deviation_mm": None, "sample_count": 0})
        return result

    first_axis, second_axis = _plane_frame(normal)
    reference_segments = _project_segments(reference_segments, origin, first_axis, second_axis)
    candidate_segments = _project_segments(candidate_segments, origin, first_axis, second_axis)
    reference_samples = _sample_segments(reference_segments, sample_spacing_mm, max_samples)
    candidate_samples = _sample_segments(candidate_segments, sample_spacing_mm, max_samples)
    if reference_samples is None or candidate_samples is None:
        result.update({"status": "SAMPLE_BUDGET_EXCEEDED", "max_deviation_mm": None,
                       "p95_deviation_mm": None, "sample_count": 0})
        return result
    forward = _sampled_distances(reference_samples, candidate_segments, max_pair_evaluations)
    reverse = _sampled_distances(candidate_samples, reference_segments, max_pair_evaluations)
    if forward is None or reverse is None:
        result.update({"status": "SAMPLE_BUDGET_EXCEEDED", "max_deviation_mm": None,
                       "p95_deviation_mm": None, "sample_count": 0})
        return result

    distances = np.concatenate((forward, reverse))
    maximum = float(np.max(distances))
    result.update({
        "status": "WITHIN_TOLERANCE" if maximum <= allowed_deviation_mm else "DEVIATION_EXCEEDED",
        "max_deviation_mm": maximum,
        "p95_deviation_mm": float(np.quantile(distances, 0.95)),
        "sample_count": len(distances),
    })
    return result
