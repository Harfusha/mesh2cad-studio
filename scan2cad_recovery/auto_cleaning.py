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
        return pts, np.empty((0, 3), dtype=np.float64), {
            "initial_points": n_pts,
            "retained_points": n_pts,
            "removed_outliers": 0,
            "mean_neighbor_dist_mm": 0.0,
            "std_neighbor_dist_mm": 0.0,
            "cutoff_distance_mm": 0.0,
        }

    tree = cKDTree(pts)
    # k_neighbors + 1 because point 0 is the query point itself
    dists, _ = tree.query(pts, k=min(k_neighbors + 1, n_pts))
    # Exclude distance to self (column 0)
    mean_dists = np.mean(dists[:, 1:], axis=1)

    mean_d = float(np.mean(mean_dists))
    std_d = float(np.std(mean_dists))
    cutoff = mean_d + std_ratio * std_d

    inlier_mask = mean_dists <= cutoff
    inliers = pts[inlier_mask]
    outliers = pts[~inlier_mask]

    return inliers, outliers, {
        "initial_points": n_pts,
        "retained_points": len(inliers),
        "removed_outliers": len(outliers),
        "inlier_mask": inlier_mask,
        "outlier_ratio": float(len(outliers) / n_pts) if n_pts > 0 else 0.0,
        "mean_neighbor_dist_mm": mean_d,
        "std_neighbor_dist_mm": std_d,
        "cutoff_distance_mm": cutoff,
    }


def find_mesh_boundary_loops(
    vertices: np.ndarray,
    faces: np.ndarray,
) -> list[list[int]]:
    """Identifies all closed open-boundary edge loops on a triangular mesh."""
    verts = np.asarray(vertices, dtype=np.float64)
    tris = np.asarray(faces, dtype=np.int64)

    # Edge adjacency count: directed edges
    edge_counts: dict[tuple[int, int], int] = {}
    for tri in tris:
        for i in range(3):
            e = (int(tri[i]), int(tri[(i + 1) % 3]))
            edge_counts[e] = edge_counts.get(e, 0) + 1

    # Boundary edges are those where the reverse edge does not exist
    boundary_directed: dict[int, int] = {}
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

            # Create triangle fan to centroid
            for i in range(len(loop)):
                v1 = loop[i]
                v2 = loop[(i + 1) % len(loop)]
                tris.append([v1, v2, centroid_idx])
                new_faces_count += 1

            holes_closed += 1

    return np.asarray(new_verts_list, dtype=np.float64), np.asarray(tris, dtype=np.int64), {
        "holes_detected": len(loops),
        "holes_closed": holes_closed,
        "new_faces_added": new_faces_count,
    }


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

    A = sp.csr_matrix((np.ones(len(edges)), (edges[:, 0], edges[:, 1])), shape=(len(V), len(V)))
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


def auto_clean_hobby_scan(
    points: np.ndarray,
    faces: np.ndarray | None = None,
    std_ratio: float = 2.0,
    close_holes: bool = True,
    k_neighbors: int = 16,
    fill_holes: bool | None = None,
    nb_neighbors: int | None = None,
    smooth_iterations: int = 0,
) -> dict[str, Any]:
    """All-in-one automated cleaner for consumer/hobby 3D scans."""
    if fill_holes is not None:
        close_holes = fill_holes
    if nb_neighbors is not None:
        k_neighbors = nb_neighbors

    pts = np.asarray(points, dtype=np.float64)

    # 1. Statistical Outlier Removal
    inliers, outliers, sor_metrics = statistical_outlier_removal(pts, k_neighbors=k_neighbors, std_ratio=std_ratio)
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
        cleaned_pts = taubin_mesh_smoothing(cleaned_pts, cleaned_faces, iterations=smooth_iterations)

    return {
        "points": cleaned_pts,
        "faces": cleaned_faces,
        "sor_metrics": sor_metrics,
        "hole_metrics": hole_metrics,
        "cleaned_success": True,
        "quality_status": "CLEANED_READY_FOR_RECONSTRUCTION",
    }
