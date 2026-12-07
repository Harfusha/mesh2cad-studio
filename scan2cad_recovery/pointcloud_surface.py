"""Conservative surface proposals for imported point-only scans."""

from __future__ import annotations

import time
from typing import Any, NamedTuple

import numpy as np
from scipy.spatial import Delaunay, QhullError, cKDTree  # type: ignore[import-untyped]


class PointCloudSurfaceError(ValueError):
    """A point cloud cannot support a reviewable surface proposal."""


class _PivotRadiusSweep(NamedTuple):
    radii: tuple[float, ...]
    candidate_count_before_budget: int
    candidate_budget: int

    @property
    def truncated(self) -> bool:
        return len(self.radii) < self.candidate_count_before_budget


_MAX_PIVOT_RADIUS_CANDIDATES = 32


def _candidate_budget_for_density_regions(region_count: int) -> int:
    """Bound ball-pivot attempts while retaining two radius anchors per region."""
    return min(_MAX_PIVOT_RADIUS_CANDIDATES, max(8, 2 * max(0, region_count)))


def _coordinate_hash_sample_indices(cloud: np.ndarray, sample_count: int) -> np.ndarray:
    """Select the same geometric sample after any input permutation."""
    origin = cloud.min(axis=0)
    diagonal = float(np.linalg.norm(np.ptp(cloud, axis=0)))
    coordinate_ulp = float(np.max(np.spacing(np.abs(origin))))
    quantum = max(
        # Keep the quantization grid coarse enough that float64 ULP noise from
        # large world-coordinate translations cannot reshuffle hash priorities.
        # At this scale it remains far below any meaningful surface spacing.
        diagonal * 1e-6,
        coordinate_ulp * 1024.0,
        diagonal * np.finfo(np.float64).eps * 64.0,
        np.finfo(np.float64).tiny,
    )
    with np.errstate(over="ignore"):
        x = (
            np.rint((cloud[:, 0] - origin[0]) / quantum)
            .astype(np.int64)
            .view(np.uint64)
        )
        y = (
            np.rint((cloud[:, 1] - origin[1]) / quantum)
            .astype(np.int64)
            .view(np.uint64)
        )
        z = (
            np.rint((cloud[:, 2] - origin[2]) / quantum)
            .astype(np.int64)
            .view(np.uint64)
        )
        x = x.copy()
        x ^= y * np.uint64(0x9E3779B185EBCA87)
        x ^= z * np.uint64(0xC2B2AE3D27D4EB4F)
        x += np.uint64(0x9E3779B97F4A7C15)
        x = (x ^ (x >> np.uint64(30))) * np.uint64(0xBF58476D1CE4E5B9)
        x = (x ^ (x >> np.uint64(27))) * np.uint64(0x94D049BB133111EB)
        x ^= x >> np.uint64(31)
    return np.argpartition(x, sample_count - 1)[:sample_count]


def _local_spacing_profile(
    cloud: np.ndarray,
    *,
    tree: cKDTree | None = None,
    sample_limit: int = 20_000,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Estimate a bounded, deterministic nearest-neighbour spacing profile."""
    if len(cloud) < 2 or sample_limit < 1:
        raise PointCloudSurfaceError("POINT_CLOUD_SPACING_UNRESOLVED")
    tree = tree or cKDTree(cloud)
    sample_count = min(len(cloud), sample_limit)
    if sample_count == len(cloud):
        sample = cloud
    else:
        sample = cloud[_coordinate_hash_sample_indices(cloud, sample_count)]
    sample_spacing = np.asarray(
        tree.query(sample, k=2, workers=1)[0][:, 1], dtype=np.float64
    )
    valid = np.isfinite(sample_spacing) & (sample_spacing > 0)
    nearest = sample_spacing[valid]
    valid_sample = sample[valid]
    if len(nearest) < max(20, sample_count // 2):
        raise PointCloudSurfaceError("POINT_CLOUD_SPACING_UNRESOLVED")
    q10, q25, q50, q75, q90 = np.quantile(nearest, [0.1, 0.25, 0.5, 0.75, 0.9])
    if not np.isfinite([q10, q25, q50, q75, q90]).all() or q50 <= 0:
        raise PointCloudSurfaceError("POINT_CLOUD_SPACING_UNRESOLVED")
    diagonal = float(np.linalg.norm(np.ptp(cloud, axis=0)))
    cell_width = max(diagonal / 4.0, q10 * 8.0, np.finfo(np.float64).eps)
    cells = np.floor((valid_sample - cloud.min(axis=0)) / cell_width).astype(np.int64)
    cell_ids, inverse = np.unique(cells, axis=0, return_inverse=True)
    density_regions = []
    for region_index, cell_id in enumerate(cell_ids):
        region_spacing = nearest[inverse == region_index]
        if len(region_spacing) < 8:
            continue
        region_p50 = float(np.quantile(region_spacing, 0.5))
        region_p90 = float(np.quantile(region_spacing, 0.9))
        density_regions.append(
            {
                "cell": [int(axis) for axis in cell_id],
                "sample_count": int(len(region_spacing)),
                "p50_mm": region_p50,
                "p90_mm": region_p90,
                "suggested_pivot_radius_mm": float(region_p90 * 1.4),
            }
        )
    profile = {
        "p10_mm": float(q10),
        "p25_mm": float(q25),
        "p50_mm": float(q50),
        "p75_mm": float(q75),
        "p90_mm": float(q90),
        "p90_to_p10_ratio": float(q90 / max(q10, np.finfo(np.float64).tiny)),
        "density_region_method": "SPATIAL_GRID_LOCAL_NEAREST_NEIGHBOR",
        "density_region_cell_width_mm": float(cell_width),
        "density_region_origin_mm": cloud.min(axis=0).tolist(),
        "density_regions_are_sampled": bool(sample_count < len(cloud)),
        "density_regions": density_regions,
    }
    return nearest, profile


def _candidate_pivot_radii(
    neighbor_distances: np.ndarray,
    local_spacing: dict[str, Any],
    diagonal: float,
    *,
    candidate_budget: int = _MAX_PIVOT_RADIUS_CANDIDATES,
) -> _PivotRadiusSweep:
    """Build a bounded radius sweep that includes each observed density region."""
    candidate_budget = min(_MAX_PIVOT_RADIUS_CANDIDATES, max(1, int(candidate_budget)))
    regional_seeds = [
        value
        for region in local_spacing["density_regions"]
        for value in (region["p50_mm"], region["p90_mm"])
    ]
    if not regional_seeds:
        regional_seeds = [
            float(np.quantile(neighbor_distances, percentile))
            for percentile in (0.1, 0.5, 0.9)
        ]
    attempted_candidates = sorted(
        float(seed * multiplier)
        for seed in regional_seeds
        for multiplier in (1.0, 1.4, 1.8)
    )
    attempted_candidates = [
        radius
        for radius in attempted_candidates
        if np.isfinite(radius) and 0 < radius < diagonal * 0.12
    ]
    if not attempted_candidates:
        raise PointCloudSurfaceError("POINT_CLOUD_TOO_SPARSE_FOR_SURFACE")
    origin = np.asarray(
        local_spacing.get("density_region_origin_mm", ()), dtype=np.float64
    )
    coordinate_ulp = float(np.max(np.spacing(np.abs(origin)))) if origin.size else 0.0
    tolerance = max(coordinate_ulp * 4.0, diagonal * np.finfo(np.float64).eps * 64.0)
    unique_radii: list[float] = []
    for radius in attempted_candidates:
        if not unique_radii:
            unique_radii.append(radius)
            continue
        previous = unique_radii[-1]
        if radius - previous > max(tolerance, abs(previous) * 1e-12):
            unique_radii.append(radius)
    candidate_count_before_budget = len(unique_radii)
    if candidate_count_before_budget > candidate_budget:
        log_radii = np.log(np.asarray(unique_radii, dtype=np.float64))
        anchor_indices = set()
        for seed in regional_seeds:
            if not np.isfinite(seed) or seed <= 0 or seed >= diagonal * 0.12:
                continue
            index = int(np.searchsorted(unique_radii, seed, side="left"))
            for candidate_index in (index - 1, index):
                if 0 <= candidate_index < len(unique_radii):
                    if abs(unique_radii[candidate_index] - seed) <= max(
                        tolerance, abs(seed) * 1e-12
                    ):
                        anchor_indices.add(candidate_index)
        anchor_indices.update((0, len(unique_radii) - 1))

        if len(anchor_indices) > candidate_budget:
            anchor_values = np.asarray(
                [unique_radii[index] for index in sorted(anchor_indices)],
                dtype=np.float64,
            )
            anchor_log = np.log(anchor_values)
            targets = np.linspace(anchor_log[0], anchor_log[-1], num=candidate_budget)
            anchor_indices = {
                sorted(anchor_indices)[int(index)]
                for index in np.unique(
                    np.searchsorted(anchor_log, targets, side="left").clip(
                        0, len(anchor_log) - 1
                    )
                )
            }

        selected_indices = set(anchor_indices)
        available_indices = [
            index for index in range(len(unique_radii)) if index not in selected_indices
        ]
        slots = candidate_budget - len(selected_indices)
        if slots > 0 and available_indices:
            available_log = log_radii[available_indices]
            target_count = max(slots * 4, candidate_budget)
            targets = np.linspace(log_radii[0], log_radii[-1], num=target_count)
            for target in targets:
                position = int(np.searchsorted(available_log, target, side="left"))
                options = [
                    option
                    for option in (position - 1, position)
                    if 0 <= option < len(available_indices)
                ]
                if options:
                    nearest = min(
                        options, key=lambda option: abs(available_log[option] - target)
                    )
                    selected_indices.add(available_indices[nearest])
                if len(selected_indices) >= candidate_budget:
                    break
        if len(selected_indices) < candidate_budget:
            remaining = [
                index
                for index in range(len(unique_radii))
                if index not in selected_indices
            ]
            slots = candidate_budget - len(selected_indices)
            fill = np.linspace(0, len(remaining) - 1, num=slots, dtype=np.int64)
            selected_indices.update(remaining[int(index)] for index in fill)
        indices = np.asarray(sorted(selected_indices), dtype=np.int64)
        unique_radii = [unique_radii[int(index)] for index in indices]
    return _PivotRadiusSweep(
        tuple(unique_radii),
        candidate_count_before_budget,
        candidate_budget,
    )


def _surface_incompleteness_map(
    vertices: np.ndarray,
    faces: np.ndarray,
    *,
    input_point_count: int,
    preview_limit: int = 256,
    ) -> dict[str, Any]:
    """Describe observed open boundaries and point coverage without filling them."""
    vertices = np.asarray(vertices, dtype=np.float64)
    faces = np.asarray(faces, dtype=np.int64)
    if (
        vertices.ndim != 2
        or vertices.shape[1] != 3
        or not np.isfinite(vertices).all()
        or faces.ndim != 2
        or faces.shape[1] != 3
        or np.any(faces < 0)
        or np.any(faces >= len(vertices))
        or input_point_count < 1
        or preview_limit < 0
    ):
        raise PointCloudSurfaceError("POINT_CLOUD_INCOMPLETENESS_MAP_INVALID")
    if not len(faces):
        return {
            "status": "PARTIAL_OPEN_SURFACE",
            "geometry_available": False,
            "topology_state": "NO_SAFE_TRIANGLES",
            "input_point_count": int(input_point_count),
            "used_point_count": 0,
            "coverage_ratio": 0.0,
            "boundary_edge_count": None,
            "boundary_preview_mm": [],
            "boundary_preview_truncated": False,
            "unobserved_surface": "UNKNOWN_NOT_FILLED",
        }
    edges = np.sort(
        np.concatenate((faces[:, (0, 1)], faces[:, (1, 2)], faces[:, (2, 0)])), axis=1
    )
    unique_edges, edge_counts = np.unique(edges, axis=0, return_counts=True)
    boundary_edges = unique_edges[edge_counts == 1]
    used_count = len(np.unique(faces))
    coverage = min(1.0, used_count / input_point_count)
    sample = boundary_edges[:preview_limit]
    midpoints = (
        ((vertices[sample[:, 0]] + vertices[sample[:, 1]]) * 0.5).tolist()
        if len(sample)
        else []
    )
    partial = bool(len(boundary_edges) or coverage < 1.0)
    return {
        "status": "PARTIAL_OPEN_SURFACE" if partial else "REVIEW_REQUIRED",
        "geometry_available": True,
        "topology_state": "OPEN_BOUNDARIES"
        if len(boundary_edges)
        else "COVERAGE_INCOMPLETE"
        if partial
        else "COVERAGE_COMPLETE",
        "input_point_count": int(input_point_count),
        "used_point_count": int(used_count),
        "coverage_ratio": float(coverage),
        "boundary_edge_count": int(len(boundary_edges)),
        "boundary_preview_mm": midpoints,
        "boundary_preview_truncated": len(boundary_edges) > len(sample),
        "unobserved_surface": "UNKNOWN_NOT_FILLED",
    }


def _supported_planar_triangles(points: np.ndarray) -> np.ndarray:
    """Triangulate one measured plane while rejecting unsupported chords."""
    empty = np.empty((0, 3), dtype=np.int64)
    if len(points) < 50:
        return empty
    centered = points - points.mean(axis=0)
    _, _, axes = np.linalg.svd(centered, full_matrices=False)
    projected = centered @ axes.T
    if np.max(np.abs(projected[:, 2])) > 0.35:
        return empty
    xy = projected[:, :2]
    try:
        triangles = Delaunay(xy).simplices
    except QhullError:
        return empty
    a, b, c = np.moveaxis(xy[triangles], 1, 0)
    ab, ac, bc = b - a, c - a, c - b
    area2 = ab[:, 0] * ac[:, 1] - ab[:, 1] * ac[:, 0]
    circumference_radius = (
        np.linalg.norm(ab, axis=1) * np.linalg.norm(ac, axis=1)
        * np.linalg.norm(bc, axis=1) / np.maximum(2 * np.abs(area2), 1e-12)
    )
    distances, _ = cKDTree(xy).query(xy, k=4)
    # A large empty region may not borrow a larger radius from distant areas.
    limit = np.minimum(distances[:, -1] * 1.6, np.linalg.norm(np.ptp(xy, axis=0)) * 0.045)
    keep = (np.abs(area2) > 1e-8) & (circumference_radius <= limit[triangles].min(axis=1))
    result = np.asarray(triangles[keep], dtype=np.int64)
    result[area2[keep] < 0] = result[area2[keep] < 0][:, [0, 2, 1]]
    return result


def _supported_planar_patches(points: np.ndarray) -> np.ndarray:
    """Recover separate well-supported planes without joining them into a shell."""
    best = _supported_planar_triangles(points)
    best_support = len(np.unique(best))
    if best_support >= len(points) * 0.9:
        return best
    centered = points - points.mean(axis=0)
    _, directions = np.linalg.eigh(centered.T @ centered)
    minimum_size = max(50, len(points) * 0.14)
    for normal in (*np.eye(3), directions[:, 0]):
        heights = centered @ normal
        indices = np.argsort(heights)
        patches = []
        for _ in range(3):
            sorted_height = heights[indices]
            ends = np.searchsorted(sorted_height, sorted_height + 0.42, side="right")
            counts = ends - np.arange(len(indices))
            if not len(counts):
                break
            start = int(np.argmax(counts))
            end = ends[start]
            if end - start < minimum_size:
                break
            plane = indices[start:end]
            faces = _supported_planar_triangles(points[plane])
            if len(faces):
                patches.append(plane[faces])
            indices = np.concatenate((indices[:start], indices[end:]))
        if patches:
            faces = np.vstack(patches)
            support = len(np.unique(faces))
            if support > best_support:
                best, best_support = faces, support
    return best if best_support >= len(points) * 0.45 else np.empty((0, 3), dtype=np.int64)


def reconstruct_point_cloud_surface(
    points: np.ndarray,
    *,
    max_points: int = 500_000,
) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    """Build a local, open-preserving draft from supported neighborhoods.

    The ball radius is derived from observed nearest-neighbour spacing. No
    convex hull, volumetric fill, or extrapolation is used. Features narrower
    than the pivot radius remain uncertain and every result needs review.
    """
    total_started = time.perf_counter()
    cloud = np.asarray(points, dtype=np.float64)
    if cloud.ndim != 2 or cloud.shape[1] != 3 or not len(cloud):
        raise PointCloudSurfaceError("POINT_CLOUD_INVALID_SHAPE")
    if not np.isfinite(cloud).all():
        raise PointCloudSurfaceError("POINT_CLOUD_NONFINITE")
    cloud = np.unique(cloud, axis=0)
    if len(cloud) < 50:
        raise PointCloudSurfaceError("POINT_CLOUD_TOO_SMALL")
    if len(cloud) > max_points:
        raise PointCloudSurfaceError("POINT_CLOUD_TOO_DENSE")

    diagonal = float(np.linalg.norm(np.ptp(cloud, axis=0)))
    if not np.isfinite(diagonal) or diagonal <= 0:
        raise PointCloudSurfaceError("POINT_CLOUD_DEGENERATE")

    spacing_started = time.perf_counter()
    tree = cKDTree(cloud)
    neighbor_distances, local_spacing = _local_spacing_profile(cloud, tree=tree)
    spacing = local_spacing["p50_mm"]
    spacing_seconds = time.perf_counter() - spacing_started

    # Ball pivoting takes one radius per pass. Probe bounded candidates from
    # every observed density region to preserve support for mixed-density scans.
    candidate_budget = _candidate_budget_for_density_regions(
        len(local_spacing["density_regions"])
    )
    radius_sweep = _candidate_pivot_radii(
        neighbor_distances,
        local_spacing,
        diagonal,
        candidate_budget=candidate_budget,
    )
    attempted_candidates = radius_sweep.radii

    try:
        import pymeshlab  # type: ignore[import-untyped]

        normal_started = time.perf_counter()
        normal_mesh_set = pymeshlab.MeshSet()
        normal_mesh_set.add_mesh(pymeshlab.Mesh(vertex_matrix=cloud))
        normal_mesh_set.apply_filter(
            "compute_normal_for_point_clouds",
            k=min(30, len(cloud) - 1),
            smoothiter=0,
        )
        point_normals = np.asarray(
            normal_mesh_set.current_mesh().vertex_normal_matrix(), dtype=np.float64
        )
        if point_normals.shape != cloud.shape or not np.isfinite(point_normals).all():
            raise PointCloudSurfaceError("POINT_CLOUD_NORMALS_INVALID")
        normal_seconds = time.perf_counter() - normal_started

        surface_started = time.perf_counter()
        attempted_pivot_radii = []
        vertices = np.empty((0, 3), dtype=np.float64)
        faces = np.empty((0, 3), dtype=np.int64)
        used_vertices = np.empty(0, dtype=np.int64)
        edge_counts = np.empty(0, dtype=np.int64)
        pivot_radius = 0.0
        # Keep the first supported manifold pass; boundaries remain open.
        for candidate_radius in attempted_candidates:
            attempted_pivot_radii.append(candidate_radius)

            mesh_set = pymeshlab.MeshSet()
            mesh_set.add_mesh(
                pymeshlab.Mesh(vertex_matrix=cloud, v_normals_matrix=point_normals)
            )
            mesh_set.apply_filter(
                "generate_surface_reconstruction_ball_pivoting",
                ballradius=pymeshlab.PercentageValue(
                    100.0 * candidate_radius / diagonal
                ),
                clustering=0.0,
                creasethr=90.0,
                deletefaces=True,
            )
            reconstructed = mesh_set.current_mesh()
            candidate_vertices = np.asarray(
                reconstructed.vertex_matrix(), dtype=np.float64
            )
            candidate_faces = np.asarray(reconstructed.face_matrix(), dtype=np.int64)
            if (
                candidate_faces.ndim != 2
                or candidate_faces.shape[1] != 3
                or not len(candidate_faces)
            ):
                continue
            if (
                not np.isfinite(candidate_vertices).all()
                or np.any(candidate_faces < 0)
                or np.any(candidate_faces >= len(candidate_vertices))
            ):
                continue

            candidate_used_vertices = np.unique(candidate_faces)
            if len(candidate_used_vertices) < len(cloud) * 0.5:
                continue
            candidate_edges = np.sort(
                np.concatenate(
                    (
                        candidate_faces[:, (0, 1)],
                        candidate_faces[:, (1, 2)],
                        candidate_faces[:, (2, 0)],
                    )
                ),
                axis=1,
            )
            _, candidate_edge_counts = np.unique(
                candidate_edges, axis=0, return_counts=True
            )
            if np.count_nonzero(candidate_edge_counts > 2):
                continue

            vertices = candidate_vertices
            faces = candidate_faces
            used_vertices = candidate_used_vertices
            edge_counts = candidate_edge_counts
            pivot_radius = candidate_radius
            break
        surface_seconds = time.perf_counter() - surface_started
    except PointCloudSurfaceError:
        raise
    except Exception as exc:
        raise PointCloudSurfaceError(
            "POINT_CLOUD_SURFACE_RECONSTRUCTION_FAILED"
        ) from exc

    planar_fallback = False
    if not len(faces) and len(cloud) <= 80_000:
        fallback_started = time.perf_counter()
        faces = _supported_planar_patches(cloud)
        surface_seconds += time.perf_counter() - fallback_started
        if len(faces):
            planar_fallback = True
            vertices, used_vertices = cloud, np.unique(faces)
            edges = np.sort(np.vstack((faces[:, (0, 1)], faces[:, (1, 2)], faces[:, (2, 0)])), axis=1)
            _, edge_counts = np.unique(edges, axis=0, return_counts=True)

    if faces.ndim != 2 or faces.shape[1] != 3:
        raise PointCloudSurfaceError("POINT_CLOUD_SURFACE_UNRESOLVED")
    if not len(faces):
        incompleteness = _surface_incompleteness_map(
            cloud, faces, input_point_count=len(cloud)
        )
        return (
            cloud,
            faces,
            {
                "algorithm": "ball_pivoting",
                "status": "PARTIAL_OPEN_SURFACE",
                "confidence": "none",
                "confidence_basis": "no_safe_triangle_candidate",
                "requires_review": True,
                "input_point_count": int(len(cloud)),
                "used_point_count": 0,
                "face_count": 0,
                "boundary_edge_count": None,
                "estimated_spacing_mm": spacing,
                "local_spacing_profile_mm": local_spacing,
                "incompleteness_map": incompleteness,
                "density_strategy": "bounded_nearest_neighbor_quantile_radius_sweep",
                "candidate_sweep": {
                    "budget": radius_sweep.candidate_budget,
                    "candidate_count_before_budget": radius_sweep.candidate_count_before_budget,
                    "candidate_count_after_budget": len(attempted_candidates),
                    "truncated": radius_sweep.truncated,
                    "selection": "REGION_ANCHORS_THEN_LOG_SPACED",
                },
                "pivot_radius_mm": None,
                "attempted_pivot_radii_mm": attempted_pivot_radii,
                "execution": {
                    "spacing_estimation": "CPU_SCIPY_CKDTREE",
                    "normal_estimation": "CPU_PYMESHLAB",
                    "surface_reconstruction": "CPU_PYMESHLAB_BALL_PIVOTING",
                },
                "stage_timings_seconds": {
                    "spacing_estimation": round(spacing_seconds, 6),
                    "normal_estimation": round(normal_seconds, 6),
                    "surface_reconstruction": round(surface_seconds, 6),
                    "total": round(time.perf_counter() - total_started, 6),
                },
                "large_gaps": "unknown_no_safe_triangles",
                "small_features": "unknown_no_safe_triangles",
                "unknown_regions": "unobserved_surface_is_not_invented",
            },
        )
    nonmanifold_edge_count = int(np.count_nonzero(edge_counts > 2))
    incompleteness = _surface_incompleteness_map(
        vertices, faces, input_point_count=len(cloud)
    )

    report = {
        "algorithm": "supported_planar_patches" if planar_fallback else "ball_pivoting",
        "status": incompleteness["status"],
        "confidence": "low" if planar_fallback else "medium",
        "confidence_basis": "local_support_within_observed_planes" if planar_fallback else "uniformity_of_observed_neighbour_spacing",
        "requires_review": True,
        "input_point_count": int(len(cloud)),
        "used_point_count": int(len(used_vertices)),
        "face_count": int(len(faces)),
        "boundary_edge_count": int(np.count_nonzero(edge_counts == 1)),
        "nonmanifold_edge_count": nonmanifold_edge_count,
        "estimated_spacing_mm": spacing,
        "local_spacing_profile_mm": local_spacing,
        "incompleteness_map": incompleteness,
        "density_strategy": "bounded_nearest_neighbor_quantile_radius_sweep",
        "candidate_sweep": {
            "budget": radius_sweep.candidate_budget,
            "candidate_count_before_budget": radius_sweep.candidate_count_before_budget,
            "candidate_count_after_budget": len(radius_sweep.radii),
            "truncated": radius_sweep.truncated,
            "selection": "REGION_ANCHORS_THEN_LOG_SPACED",
        },
        "pivot_radius_mm": None if planar_fallback else pivot_radius,
        "attempted_pivot_radii_mm": attempted_pivot_radii,
        "execution": {
            "spacing_estimation": "CPU_SCIPY_CKDTREE",
            "normal_estimation": "CPU_PYMESHLAB",
            "surface_reconstruction": "CPU_SCIPY_LOCAL_PLANAR_DELAUNAY" if planar_fallback else "CPU_PYMESHLAB_BALL_PIVOTING",
        },
        "stage_timings_seconds": {
            "spacing_estimation": round(spacing_seconds, 6),
            "normal_estimation": round(normal_seconds, 6),
            "surface_reconstruction": round(surface_seconds, 6),
            "total": round(time.perf_counter() - total_started, 6),
        },
        "large_gaps": "left_open",
        "small_features": "uncertain_below_observed_spacing" if planar_fallback else "uncertain_below_pivot_radius",
        "unknown_regions": "unobserved_surface_is_not_invented",
    }
    return vertices, faces, report
