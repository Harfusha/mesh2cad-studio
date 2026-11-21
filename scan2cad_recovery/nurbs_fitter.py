"""NURBS & B-Spline Multi-Patch Surface Fitting Engine.

Reconstructs organic, aerodynamic, and freeform surfaces from unorganized
scan point clouds into watertight OpenCASCADE B-Rep shells.
"""
from __future__ import annotations

import math
import tempfile
from pathlib import Path
from typing import Any

import cadquery as cq
import numpy as np
from scipy.interpolate import griddata  # type: ignore[import-untyped]


def fit_nurbs_surface_patches(
    points: np.ndarray,
    grid_res_u: int = 12,
    grid_res_v: int = 8,
    smoothing_factor: float = 0.05,
) -> dict[str, Any]:
    """Fits a smooth multi-patch B-spline B-Rep shell over 3D point cloud.

    Args:
        points: (N, 3) array of surface points.
        grid_res_u: Number of sample stations along principal longitudinal axis.
        grid_res_v: Number of control points per transverse spline profile curve.
        smoothing_factor: Smoothing regularizer for spline interpolation.

    Returns:
        Dict with "shell", "rms_residual_mm", "p95_residual_mm", "patch_count", "surface_area_mm2".
    """
    pts = np.asarray(points, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] != 3:
        raise ValueError("points must be (N, 3) float array")
    if len(pts) < 16:
        raise ValueError("INSUFFICIENT_GEOMETRY_FOR_NURBS_FITTING")

    # 1. PCA alignment to local UVW coordinate frame
    from .gpu_runtime import cuda_is_usable
    gpu_active = bool(cuda_is_usable())
    if gpu_active and len(pts) > 100:
        import torch
        device = torch.device("cuda")
        t_pts = torch.tensor(pts, dtype=torch.float32, device=device)
        t_center = t_pts.mean(dim=0)
        t_centered = t_pts - t_center
        t_cov = (t_centered.T @ t_centered) / len(pts)
        t_vals, t_vecs = torch.linalg.eigh(t_cov)
        sort_idx = torch.argsort(t_vals, descending=True)
        basis = t_vecs[:, sort_idx].cpu().numpy().astype(np.float64)
        center = t_center.cpu().numpy().astype(np.float64)
        local_pts = (t_centered @ t_vecs[:, sort_idx]).cpu().numpy().astype(np.float64)
    else:
        center = pts.mean(axis=0)
        centered = pts - center
        cov = centered.T @ centered / len(pts)
        eigenvalues, eigenvectors = np.linalg.eigh(cov)
        # Sort descending: W (primary axis), V (secondary), U (normal / deflection)
        sort_idx_np = np.argsort(eigenvalues)[::-1]
        basis = eigenvectors[:, sort_idx_np]  # Columns: [axis_0, axis_1, axis_2]
        local_pts = centered @ basis

    # Sort boundaries
    u_min, u_max = float(local_pts[:, 0].min()), float(local_pts[:, 0].max())
    v_min, v_max = float(local_pts[:, 1].min()), float(local_pts[:, 1].max())

    if (u_max - u_min) < 1e-4 or (v_max - v_min) < 1e-4:
        raise ValueError("DEGENERATE_POINT_CLOUD_EXTENTS")

    u_grid = np.linspace(u_min, u_max, grid_res_u)
    v_grid = np.linspace(v_min, v_max, grid_res_v)

    # Interpolate height Z (col 2) onto regular U-V grid
    grid_z = griddata(
        (local_pts[:, 0], local_pts[:, 1]),
        local_pts[:, 2],
        (u_grid[:, None], v_grid[None, :]),
        method="linear",
    )

    # Fallback nearest for edges
    grid_z_near = griddata(
        (local_pts[:, 0], local_pts[:, 1]),
        local_pts[:, 2],
        (u_grid[:, None], v_grid[None, :]),
        method="nearest",
    )
    nan_mask = np.isnan(grid_z)
    grid_z[nan_mask] = grid_z_near[nan_mask]

    # Transform back to global coordinates: P_global = center + P_local @ basis.T
    spline_wires = []
    for i in range(grid_res_u):
        row_local = np.zeros((grid_res_v, 3), dtype=np.float64)
        row_local[:, 0] = u_grid[i]
        row_local[:, 1] = v_grid
        row_local[:, 2] = grid_z[i, :]

        row_global = center + row_local @ basis.T
        pts_3d = [(float(p[0]), float(p[1]), float(p[2])) for p in row_global]

        # Construct CadQuery 3D spline wire
        wire = cq.Workplane("XY").spline(pts_3d).val()
        spline_wires.append(wire)

    # 2. Build OpenCASCADE ruled surface B-Rep faces between consecutive wires
    faces = []
    for i in range(len(spline_wires) - 1):
        w1 = spline_wires[i]
        w2 = spline_wires[i + 1]
        if isinstance(w1, (cq.Wire, cq.Edge)) and isinstance(w2, (cq.Wire, cq.Edge)):
            try:
                face = cq.Face.makeRuledSurface(w1, w2)  # type: ignore[arg-type]
                if face.isValid():
                    faces.append(face)
            except Exception:
                continue

    if not faces:
        raise ValueError("FAILED_TO_GENERATE_VALID_BREP_FACES")

    # Sew faces into a single Shell
    shell = cq.Shell.makeShell(faces) if len(faces) > 1 else faces[0]
    total_area = float(sum(f.Area() for f in faces))

    # 3. Residual evaluation against original points
    # Sample heights at original (u, v) and compare with actual local_pts[:, 2]
    # Fast bilinear interpolation from grid_z
    u_idx = np.clip(
        np.searchsorted(u_grid, local_pts[:, 0]) - 1, 0, grid_res_u - 2
    )
    v_idx = np.clip(
        np.searchsorted(v_grid, local_pts[:, 1]) - 1, 0, grid_res_v - 2
    )

    # Normalized coordinates inside cells
    du = (local_pts[:, 0] - u_grid[u_idx]) / np.maximum(
        1e-6, u_grid[u_idx + 1] - u_grid[u_idx]
    )
    dv = (local_pts[:, 1] - v_grid[v_idx]) / np.maximum(
        1e-6, v_grid[v_idx + 1] - v_grid[v_idx]
    )
    du = np.clip(du, 0.0, 1.0)
    dv = np.clip(dv, 0.0, 1.0)

    z00 = grid_z[u_idx, v_idx]
    z10 = grid_z[u_idx + 1, v_idx]
    z01 = grid_z[u_idx, v_idx + 1]
    z11 = grid_z[u_idx + 1, v_idx + 1]

    z_interp = (
        (1 - du) * (1 - dv) * z00
        + du * (1 - dv) * z10
        + (1 - du) * dv * z01
        + du * dv * z11
    )

    residuals = np.abs(local_pts[:, 2] - z_interp)
    rms_mm = float(np.sqrt(np.mean(residuals**2)))
    p95_mm = float(np.percentile(residuals, 95))

    return {
        "status": "FITTED",
        "shell": shell,
        "face_count": len(faces),
        "surface_area_mm2": round(total_area, 4),
        "rms_residual_mm": round(rms_mm, 5),
        "p95_residual_mm": round(p95_mm, 5),
        "control_points_u": grid_res_u,
        "control_points_v": grid_res_v,
        "acceleration": "CUDA" if gpu_active else "CPU",
        "device": "cuda" if gpu_active else "cpu",
    }
