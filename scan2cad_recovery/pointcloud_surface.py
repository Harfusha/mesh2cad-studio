"""Conservative surface proposals for imported point-only scans."""
from __future__ import annotations

import numpy as np
from scipy.spatial import cKDTree


class PointCloudSurfaceError(ValueError):
    """A point cloud cannot support a reviewable surface proposal."""


def reconstruct_point_cloud_surface(
    points: np.ndarray,
    *,
    max_points: int = 500_000,
) -> tuple[np.ndarray, np.ndarray, dict]:
    """Build a local, open-preserving draft with ball pivoting.

    The ball radius is derived from observed nearest-neighbour spacing. No
    convex hull, volumetric fill, or extrapolation is used. Features narrower
    than the pivot radius remain uncertain and every result needs review.
    """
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

    tree = cKDTree(cloud)
    sample_count = min(len(cloud), 20_000)
    if sample_count == len(cloud):
        sample = cloud
    else:
        indices = np.linspace(0, len(cloud) - 1, sample_count, dtype=np.int64)
        sample = cloud[indices]
    neighbor_distances = np.asarray(tree.query(sample, k=2, workers=1)[0][:, 1], dtype=np.float64)
    neighbor_distances = neighbor_distances[np.isfinite(neighbor_distances) & (neighbor_distances > 0)]
    if len(neighbor_distances) < max(20, sample_count // 2):
        raise PointCloudSurfaceError("POINT_CLOUD_SPACING_UNRESOLVED")
    spacing = float(np.median(neighbor_distances))
    mad = float(np.median(np.abs(neighbor_distances - spacing)))
    relative_spread = 1.4826 * mad / spacing
    if not np.isfinite(spacing) or spacing <= 0 or relative_spread > 0.35:
        raise PointCloudSurfaceError("POINT_CLOUD_DENSITY_UNCERTAIN")

    pivot_radius = 1.8 * spacing
    if pivot_radius >= diagonal * 0.12:
        raise PointCloudSurfaceError("POINT_CLOUD_TOO_SPARSE_FOR_SURFACE")

    try:
        import pymeshlab

        mesh_set = pymeshlab.MeshSet()
        mesh_set.add_mesh(pymeshlab.Mesh(vertex_matrix=cloud))
        mesh_set.apply_filter(
            "compute_normal_for_point_clouds",
            k=min(30, len(cloud) - 1),
            smoothiter=0,
        )
        mesh_set.apply_filter(
            "generate_surface_reconstruction_ball_pivoting",
            ballradius=pymeshlab.PercentageValue(100.0 * pivot_radius / diagonal),
            clustering=0.0,
            creasethr=90.0,
            deletefaces=True,
        )
        reconstructed = mesh_set.current_mesh()
        vertices = np.asarray(reconstructed.vertex_matrix(), dtype=np.float64)
        faces = np.asarray(reconstructed.face_matrix(), dtype=np.int64)
    except PointCloudSurfaceError:
        raise
    except Exception as exc:
        raise PointCloudSurfaceError("POINT_CLOUD_SURFACE_RECONSTRUCTION_FAILED") from exc

    if faces.ndim != 2 or faces.shape[1] != 3 or not len(faces):
        raise PointCloudSurfaceError("POINT_CLOUD_SURFACE_UNRESOLVED")
    if (not np.isfinite(vertices).all() or np.any(faces < 0)
            or np.any(faces >= len(vertices))):
        raise PointCloudSurfaceError("POINT_CLOUD_SURFACE_INVALID")
    used_vertices = np.unique(faces)
    if len(used_vertices) < len(cloud) * 0.5:
        raise PointCloudSurfaceError("POINT_CLOUD_SUPPORT_TOO_LOW")

    edges = np.sort(
        np.concatenate((faces[:, (0, 1)], faces[:, (1, 2)], faces[:, (2, 0)])),
        axis=1,
    )
    _, edge_counts = np.unique(edges, axis=0, return_counts=True)
    nonmanifold_edge_count = int(np.count_nonzero(edge_counts > 2))
    if nonmanifold_edge_count:
        raise PointCloudSurfaceError("POINT_CLOUD_SURFACE_NONMANIFOLD")

    report = {
        "algorithm": "ball_pivoting",
        "confidence": "medium",
        "confidence_basis": "uniformity_of_observed_neighbour_spacing",
        "requires_review": True,
        "input_point_count": int(len(cloud)),
        "used_point_count": int(len(used_vertices)),
        "face_count": int(len(faces)),
        "boundary_edge_count": int(np.count_nonzero(edge_counts == 1)),
        "nonmanifold_edge_count": nonmanifold_edge_count,
        "estimated_spacing_mm": spacing,
        "pivot_radius_mm": pivot_radius,
        "large_gaps": "left_open",
        "small_features": "uncertain_below_pivot_radius",
        "unknown_regions": "unobserved_surface_is_not_invented",
    }
    return vertices, faces, report
