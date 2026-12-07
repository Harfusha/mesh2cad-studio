"""Automated Hobby Scan Preprocessing, Denoising, and Hole Filling Engine.

Cleans noisy real-world 3D scans (e.g. Creality Ferret, Revopoint, Einstar, iPhone LiDAR):
- Statistical Outlier Removal (SOR) to eliminate floating sensor noise and dust.
- Boundary loop detection and automated topological hole closure.
- Soft diagnostic healing replacing aggressive fail-closed exceptions for hobbyist scans.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import scipy.sparse as sp
from scipy.spatial import cKDTree

from .rust_geometry import mesh_boundary_successors_fast


class AutoCleaningError(ValueError):
    """Raised when cleaning input data is completely corrupt or non-finite."""

    pass


def statistical_outlier_removal(
    points: np.ndarray,
    k_neighbors: int = 16,
    std_ratio: float = 2.0,
) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    """Removes isolated floating noise and outlier clusters using k-NN statistical filtering.

    Args:
        points: (N, 3) array of point coordinates.
        k_neighbors: Number of nearest neighbors to evaluate per point.
        std_ratio: Multiplier for standard deviation distance cutoff (e.g. 1.5 to 2.5).

    Returns:
        (inlier_points, outlier_points, diagnostic_metrics)
    """
    pts = np.asarray(points, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] != 3:
        raise AutoCleaningError("Points must be (N, 3) array")
    if not np.isfinite(pts).all():
        raise AutoCleaningError("NONFINITE_COORDINATES_IN_POINT_CLOUD")

    n_pts = len(pts)
    if n_pts <= k_neighbors:
        # Too few points to compute meaningful statistics; retain all
        return (
            pts,
            np.empty((0, 3), dtype=np.float64),
            {
                "initial_points": n_pts,
                "retained_points": n_pts,
                "removed_outliers": 0,
                "mean_neighbor_dist_mm": 0.0,
                "std_neighbor_dist_mm": 0.0,
                "cutoff_distance_mm": 0.0,
            },
        )

    tree = cKDTree(pts)
    # k_neighbors + 1 because point 0 is the query point itself
    dists, _ = tree.query(
        pts, k=min(k_neighbors + 1, n_pts), workers=-1 if n_pts >= 2_500 else 1
    )
    # Exclude distance to self (column 0)
    mean_dists = np.mean(dists[:, 1:], axis=1)

    mean_d = float(np.mean(mean_dists))
    std_d = float(np.std(mean_dists))
    cutoff = mean_d + std_ratio * std_d

    inlier_mask = mean_dists <= cutoff
    inliers = pts[inlier_mask]
    outliers = pts[~inlier_mask]

    return (
        inliers,
        outliers,
        {
            "initial_points": n_pts,
            "retained_points": len(inliers),
            "removed_outliers": len(outliers),
            "inlier_mask": inlier_mask,
            "outlier_ratio": float(len(outliers) / n_pts) if n_pts > 0 else 0.0,
            "mean_neighbor_dist_mm": mean_d,
            "std_neighbor_dist_mm": std_d,
            "cutoff_distance_mm": cutoff,
        },
    )


def find_mesh_boundary_loops(
    vertices: np.ndarray,
    faces: np.ndarray,
) -> list[list[int]]:
    """Identifies all closed open-boundary edge loops on a triangular mesh."""
    verts = np.asarray(vertices, dtype=np.float64)
    tris = np.asarray(faces, dtype=np.int64)

    native = mesh_boundary_successors_fast(tris, len(verts))
    boundary_directed: dict[int, int]
    if native is not None:
        successors, order = native
        boundary_directed = {int(source): int(successors[source]) for source in order}
    else:
        # Edge adjacency count: directed edges
        edge_counts: dict[tuple[int, int], int] = {}
        for tri in tris:
            for i in range(3):
                e = (int(tri[i]), int(tri[(i + 1) % 3]))
                edge_counts[e] = edge_counts.get(e, 0) + 1

        # Boundary edges are those where the reverse edge does not exist
        boundary_directed = {}
        for (u, v), count in edge_counts.items():
            if (v, u) not in edge_counts:
                boundary_directed[u] = v

    # Chain into loops
    loops: list[list[int]] = []
    visited: set[int] = set()

    for start_node in list(boundary_directed.keys()):
        if start_node in visited:
            continue
        loop = [start_node]
        visited.add(start_node)
        curr = boundary_directed.get(start_node)
        while curr is not None and curr not in visited:
            loop.append(curr)
            visited.add(curr)
            curr = boundary_directed.get(curr)

        if curr == start_node and len(loop) >= 3:
            loops.append(loop)

    return loops


def fill_small_mesh_holes(
    vertices: np.ndarray,
    faces: np.ndarray,
    max_hole_perimeter_mm: float = 40.0,
) -> tuple[np.ndarray, np.ndarray, dict[str, Any]]:
    """Detects and triangulates small open holes and boundary tears on a surface mesh.

    Args:
        vertices: (V, 3) vertex coordinates.
        faces: (F, 3) triangle indices.
        max_hole_perimeter_mm: Maximum loop perimeter eligible for automatic closure.

    Returns:
        (updated_vertices, updated_faces, metrics)
    """
    verts = np.asarray(vertices, dtype=np.float64).copy()
    tris = list(np.asarray(faces, dtype=np.int64).tolist())

    loops = find_mesh_boundary_loops(verts, np.array(tris))
    holes_closed = 0
    new_faces_count = 0

    new_verts_list = list(verts.tolist())

    for loop in loops:
        loop_pts = verts[loop]
        # Calculate loop perimeter
        diffs = loop_pts - np.roll(loop_pts, -1, axis=0)
        perimeter = float(np.sum(np.linalg.norm(diffs, axis=1)))

        if perimeter <= max_hole_perimeter_mm and len(loop) >= 3:
            # Add centroid vertex to bridge the hole
            centroid = np.mean(loop_pts, axis=0)
            centroid_idx = len(new_verts_list)
            new_verts_list.append(centroid.tolist())

            # Create triangle fan to centroid with manifold-consistent reversed edge winding
            for i in range(len(loop)):
                v1 = loop[i]
                v2 = loop[(i + 1) % len(loop)]
                tris.append([v2, v1, centroid_idx])
                new_faces_count += 1

            holes_closed += 1

    return (
        np.asarray(new_verts_list, dtype=np.float64),
        np.asarray(tris, dtype=np.int64),
        {
            "holes_detected": len(loops),
            "holes_closed": holes_closed,
            "new_faces_added": new_faces_count,
        },
    )


def taubin_mesh_smoothing(
    vertices: np.ndarray,
    faces: np.ndarray,
    iterations: int = 5,
    lamb: float = 0.5,
    nu: float = -0.53,
) -> np.ndarray:
    """Applies non-shrinking Taubin mesh surface smoothing.

    Attenuates high-frequency scanner micro-noise and surface roughness while
    preserving overall bounding dimensions, sharp feature positions, and internal volume.
    """
    V = np.asarray(vertices, dtype=np.float64).copy()
    if len(V) == 0 or len(faces) == 0 or iterations <= 0:
        return V

    f = np.asarray(faces, dtype=np.int64)
    # Build unique undirected edges
    edges = np.vstack([f[:, [0, 1]], f[:, [1, 2]], f[:, [2, 0]]])
    edges = np.vstack([edges, edges[:, [1, 0]]])
    edges = np.unique(edges, axis=0)

    # Filter out-of-bounds edges
    valid_edge = (edges[:, 0] < len(V)) & (edges[:, 1] < len(V))
    edges = edges[valid_edge]
    if len(edges) == 0:
        return V

    A = sp.csr_matrix(
        (np.ones(len(edges)), (edges[:, 0], edges[:, 1])), shape=(len(V), len(V))
    )
    deg = np.array(A.sum(axis=1)).flatten()
    deg[deg == 0] = 1.0
    InvDeg = sp.diags(1.0 / deg)
    W = InvDeg @ A

    for _ in range(iterations):
        delta = W.dot(V) - V
        V += lamb * delta
        delta = W.dot(V) - V
        V += nu * delta

    return V


def snap_points_to_cad_primitives(
    points: np.ndarray,
    distance_threshold_mm: float = 0.3,
    min_inliers: int = 15,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Snaps noisy scan points belonging to detected CAD primitives onto exact geometric equations.

    Eliminates residual sensor micro-noise on planar faces and cylindrical bores,
    improving strict metrological tolerance compliance.
    """
    from .geometric_segmenter import GeometricPointSegmenter

    pts = np.asarray(points, dtype=np.float64).copy()
    if len(pts) < min_inliers:
        return pts, {
            "primitives_detected": 0,
            "snapped_points": 0,
            "planes_snapped": 0,
            "cylinders_snapped": 0,
        }

    extents = pts.max(axis=0) - pts.min(axis=0)
    max_extent = float(np.max(extents)) if len(extents) > 0 else 1.0
    effective_thresh = min(distance_threshold_mm, max(1e-4, 0.008 * max_extent))

    seg = GeometricPointSegmenter(
        distance_threshold_mm=effective_thresh, min_inliers=min_inliers
    )
    res = seg.segment(pts)
    prims = res.get("primitives", [])

    snapped_mask = np.zeros(len(pts), dtype=bool)
    planes_snapped = 0
    cylinders_snapped = 0

    for prim in prims:
        ptype = prim.get("primitive_type") or prim.get("type")
        inliers = prim.get("inliers", [])
        if len(inliers) < 3:
            continue
        inl_arr = np.asarray(inliers, dtype=np.int64)

        if ptype in ("PLANAR_SURFACE", "PLANE"):
            p0 = np.asarray(prim["plane_point"], dtype=np.float64)
            n = np.asarray(
                prim.get("plane_normal", prim.get("normal", [0, 0, 1])),
                dtype=np.float64,
            )
            norm_n = np.linalg.norm(n)
            if norm_n > 1e-7:
                n = n / norm_n
                dists = (pts[inl_arr] - p0) @ n
                pts[inl_arr] -= np.outer(dists, n)
                snapped_mask[inl_arr] = True
                planes_snapped += 1

        elif ptype in ("CYLINDRICAL_SURFACE", "CYLINDER"):
            axis_pt = np.asarray(
                prim.get("axis_origin", prim.get("center", [0, 0, 0])), dtype=np.float64
            )
            axis_dir = np.asarray(
                prim.get("axis_direction", prim.get("axis", [0, 0, 1])),
                dtype=np.float64,
            )
            r = float(prim.get("radius_mm", prim.get("radius", 1.0)))
            norm_v = np.linalg.norm(axis_dir)
            if norm_v > 1e-7 and r > 1e-4:
                v = axis_dir / norm_v
                inlier_pts = pts[inl_arr]
                p_proj = axis_pt + np.outer((inlier_pts - axis_pt) @ v, v)
                rad_vec = inlier_pts - p_proj
                rad_dist = np.linalg.norm(rad_vec, axis=1, keepdims=True)
                valid = rad_dist.flatten() > 1e-6
                if np.any(valid):
                    valid_idx = inl_arr[valid]
                    pts[valid_idx] = p_proj[valid] + r * (
                        rad_vec[valid] / rad_dist[valid]
                    )
                    snapped_mask[valid_idx] = True
                    cylinders_snapped += 1

    return pts, {
        "primitives_detected": len(prims),
        "snapped_points": int(np.count_nonzero(snapped_mask)),
        "planes_snapped": planes_snapped,
        "cylinders_snapped": cylinders_snapped,
    }


def auto_clean_hobby_scan(
    points: np.ndarray,
    faces: np.ndarray | None = None,
    std_ratio: float = 2.0,
    close_holes: bool = True,
    k_neighbors: int = 16,
    fill_holes: bool | None = None,
    nb_neighbors: int | None = None,
    smooth_iterations: int = 0,
    snap_primitives: bool = False,
    heal_symmetry: bool = False,
) -> dict[str, Any]:
    """All-in-one automated cleaner for consumer/hobby 3D scans."""
    if fill_holes is not None:
        close_holes = fill_holes
    if nb_neighbors is not None:
        k_neighbors = nb_neighbors

    pts = np.asarray(points, dtype=np.float64)

    # 1. Statistical Outlier Removal
    inliers, outliers, sor_metrics = statistical_outlier_removal(
        pts, k_neighbors=k_neighbors, std_ratio=std_ratio
    )
    inlier_mask = sor_metrics.get("inlier_mask")

    cleaned_pts = inliers
    cleaned_faces = None

    # Re-index faces if vertices were filtered
    if faces is not None and len(faces) > 0:
        if inlier_mask is not None and not inlier_mask.all():
            old_to_new = np.full(len(pts), -1, dtype=np.int64)
            old_to_new[inlier_mask] = np.arange(len(inliers), dtype=np.int64)
            f_arr = np.asarray(faces, dtype=np.int64)
            valid_tri_mask = (
                (old_to_new[f_arr[:, 0]] >= 0)
                & (old_to_new[f_arr[:, 1]] >= 0)
                & (old_to_new[f_arr[:, 2]] >= 0)
            )
            valid_tris = f_arr[valid_tri_mask]
            cleaned_faces = old_to_new[valid_tris]
        else:
            cleaned_faces = np.asarray(faces, dtype=np.int64)

    hole_metrics = {"holes_detected": 0, "holes_closed": 0, "new_faces_added": 0}

    # 2. Hole filling if mesh provided
    if cleaned_faces is not None and len(cleaned_faces) > 0 and close_holes:
        cleaned_pts, cleaned_faces, hole_metrics = fill_small_mesh_holes(
            cleaned_pts, cleaned_faces, max_hole_perimeter_mm=50.0
        )

    # 3. Taubin non-shrinking mesh surface smoothing
    if cleaned_faces is not None and len(cleaned_faces) > 0 and smooth_iterations > 0:
        cleaned_pts = taubin_mesh_smoothing(
            cleaned_pts, cleaned_faces, iterations=smooth_iterations
        )

    # 4. Bilateral Symmetry Healing
    symmetry_metrics: dict[str, Any] = {
        "is_symmetric": False,
        "symmetry_detected": False,
        "healed_points": 0,
    }
    if heal_symmetry and len(cleaned_pts) >= 8:
        try:
            from .symmetry_analysis import (
                detect_bilateral_symmetry,
                mirror_and_heal_defects,
            )

            sym_info = detect_bilateral_symmetry(cleaned_pts)
            if sym_info.get("is_symmetric", False):
                healed_pts, heal_info = mirror_and_heal_defects(
                    cleaned_pts,
                    plane_point=np.array(sym_info["plane_point"]),
                    plane_normal=np.array(sym_info["plane_normal"]),
                )
                symmetry_metrics = {
                    "is_symmetric": True,
                    "symmetry_detected": True,
                    "quality_score": sym_info.get("quality_score", 0.0),
                    "plane_point": sym_info.get("plane_point"),
                    "plane_normal": sym_info.get("plane_normal"),
                    "healed_points": heal_info.get("recovered_points_count", 0),
                    "mirrored_points_added": heal_info.get("mirrored_points_added", 0),
                }
                cleaned_pts = healed_pts
        except Exception:
            pass

    # 5. Snapping to Analytical CAD Primitives (Planes & Cylinders)
    primitive_snap_metrics = {
        "primitives_detected": 0,
        "snapped_points": 0,
        "planes_snapped": 0,
        "cylinders_snapped": 0,
    }
    if snap_primitives and len(cleaned_pts) >= 15:
        try:
            cleaned_pts, primitive_snap_metrics = snap_points_to_cad_primitives(
                cleaned_pts
            )
        except Exception:
            pass

    return {
        "points": cleaned_pts,
        "faces": cleaned_faces,
        "sor_metrics": sor_metrics,
        "hole_metrics": hole_metrics,
        "symmetry_metrics": symmetry_metrics,
        "primitive_snap_metrics": primitive_snap_metrics,
        "cleaned_success": True,
        "quality_status": "CLEANED_READY_FOR_RECONSTRUCTION",
    }
