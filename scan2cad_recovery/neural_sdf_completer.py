"""Heuristic point-cloud surface preview; output needs independent review."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
import trimesh


# ---------------------------------------------------------------------------
# Analytical Surface Fitting to initialize SDF
# ---------------------------------------------------------------------------
def _eval_point_cloud_sdf(
    query_pts: np.ndarray,
    surface_pts: np.ndarray,
    normals: np.ndarray | None = None,
) -> np.ndarray:
    """Evaluate signed distance from query points to point cloud.

    Sign is determined via dot product with nearest neighbor normal.
    """
    from scipy.spatial import cKDTree  # type: ignore[import-untyped]

    tree = cKDTree(surface_pts)
    dists, idxs = tree.query(query_pts)

    if normals is not None and len(normals) == len(surface_pts):
        nearest_normals = normals[idxs]
        diffs = query_pts - surface_pts[idxs]
        signs = np.sign(np.einsum("ij,ij->i", diffs, nearest_normals))
        signs[signs == 0] = 1.0
        return np.asarray(dists * signs, dtype=np.float32)

    # Estimate inside/outside using centroid distance heuristic
    centroid = surface_pts.mean(axis=0)
    q_dist_c = np.linalg.norm(query_pts - centroid, axis=1)
    s_dist_c = np.linalg.norm(surface_pts[idxs] - centroid, axis=1)
    signs = np.where(q_dist_c < s_dist_c, -1.0, 1.0)
    return np.asarray(dists * signs, dtype=np.float32)


# ---------------------------------------------------------------------------
# Marching Cubes Isosurface Extraction
# ---------------------------------------------------------------------------
def _extract_zero_isosurface(
    sdf_grid: np.ndarray,
    bounds_min: np.ndarray,
    bounds_max: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Extract zero-level set triangle mesh from 3D scalar field."""
    res_x, res_y, res_z = sdf_grid.shape
    # Trimesh native voxel marching cubes (zero external dependencies)
    occupied = sdf_grid <= 0.0
    if not np.any(occupied) or np.all(occupied):
        occupied = np.pad(occupied, 1, mode="constant", constant_values=False)
    pitch = (bounds_max - bounds_min) / np.array([res_x - 1, res_y - 1, res_z - 1])
    mesh = trimesh.voxel.ops.matrix_to_marching_cubes(occupied, pitch=pitch)
    mesh.apply_translation(bounds_min)
    return np.asarray(mesh.vertices, dtype=np.float64), np.asarray(
        mesh.faces, dtype=np.int64
    )


# ---------------------------------------------------------------------------
# Main Reconstructor Class
# ---------------------------------------------------------------------------
class NeuralSDFCompleter:
    """Legacy API for a centroid-sign surface preview, not neural reconstruction."""

    def __init__(self, grid_resolution: int = 32) -> None:
        self.grid_resolution = grid_resolution
        self._device = "cpu"

    def reconstruct(
        self,
        points: np.ndarray,
        padding_ratio: float = 0.15,
    ) -> dict[str, Any]:
        """Reconstruct watertight triangle mesh from partial point cloud.

        Args:
            points: (N, 3) point cloud array.
            padding_ratio: fractional expansion of bounding box.

        Returns:
            Dict containing:
              - 'vertices': (V, 3) float array
              - 'faces': (F, 3) int array
              - 'watertight': bool
              - 'volume_mm3': float
              - 'surface_area_mm2': float
              - 'device': str
        """
        pts = np.asarray(points, dtype=np.float64)
        if pts.ndim != 2 or pts.shape[1] != 3 or len(pts) < 16:
            raise ValueError("INSUFFICIENT_POINTS_FOR_SDF_RECONSTRUCTION")
        if not np.isfinite(pts).all():
            raise ValueError("NONFINITE_COORDINATES_IN_POINT_CLOUD")
        if (
            self.grid_resolution < 4
            or not math.isfinite(padding_ratio)
            or padding_ratio <= 0
        ):
            raise ValueError("INVALID_SDF_PREVIEW_SETTINGS")

        # 1. Compute padded bounds
        b_min = pts.min(axis=0)
        b_max = pts.max(axis=0)
        extents = b_max - b_min
        b_min_padded = b_min - extents * padding_ratio
        b_max_padded = b_max + extents * padding_ratio

        # 2. Regular 3D grid
        res = self.grid_resolution
        xs = np.linspace(b_min_padded[0], b_max_padded[0], res)
        ys = np.linspace(b_min_padded[1], b_max_padded[1], res)
        zs = np.linspace(b_min_padded[2], b_max_padded[2], res)
        grid_x, grid_y, grid_z = np.meshgrid(xs, ys, zs, indexing="ij")
        query_pts = np.stack([grid_x.ravel(), grid_y.ravel(), grid_z.ravel()], axis=1)

        # 3. Compute signed distance field
        sdf_vals = _eval_point_cloud_sdf(query_pts, pts)
        sdf_grid = sdf_vals.reshape((res, res, res))

        # 4. Marching cubes isosurface
        method = "nearest_point_centroid_sign_heuristic"
        try:
            verts, faces = _extract_zero_isosurface(
                sdf_grid, b_min_padded, b_max_padded
            )
            mesh = trimesh.Trimesh(vertices=verts, faces=faces, process=True)
        except Exception:
            # Fallback to trimesh convex hull
            mesh = trimesh.convex.convex_hull(pts)
            method = "convex_hull_fallback"

        # Ensure valid normals
        mesh.fix_normals()

        return {
            "status": "REVIEW_REQUIRED",
            "review_reason": "INFERRED_SURFACE_UNVALIDATED",
            "method": method,
            "model_available": False,
            "vertices": mesh.vertices,
            "faces": mesh.faces,
            "watertight": bool(mesh.is_watertight),
            "volume_mm3": float(mesh.volume) if mesh.is_watertight else None,
            "surface_area_mm2": float(mesh.area),
            "vertex_count": len(mesh.vertices),
            "face_count": len(mesh.faces),
            "device": str(self._device),
        }


def reconstruct_watertight_sdf(
    points: np.ndarray,
    grid_resolution: int = 32,
) -> dict[str, Any]:
    """Helper function to reconstruct watertight closed surface from points."""
    completer = NeuralSDFCompleter(grid_resolution=grid_resolution)
    return completer.reconstruct(points)
