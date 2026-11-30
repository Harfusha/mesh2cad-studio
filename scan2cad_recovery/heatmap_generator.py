"""Bounded unsigned point-to-surface deviation estimates and PLY heatmaps."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Any

import numpy as np
import trimesh


# ---------------------------------------------------------------------------
# Colormap: in tolerance green; increasing unsigned distance yellow to red.
# ---------------------------------------------------------------------------
def _scalar_to_rgb(
    val: float,
    v_min: float,
    v_max: float,
    tol: float = 0.05,
) -> tuple[int, int, int]:
    """Map an unsigned distance estimate to RGB; it carries no material sign."""
    if val <= tol:
        return (30, 220, 30)
    span = max(v_max - tol, 1e-6)
    t = min(1.0, max(0.0, (val - tol) / span))
    return (255, int(220 * (1.0 - t)), 0)


class HeatmapGenerator:
    """Computes unsigned geometric distance estimates and color-mapped PLY."""

    def __init__(self, tolerance_band_mm: float = 0.05) -> None:
        if not math.isfinite(float(tolerance_band_mm)) or tolerance_band_mm <= 0:
            raise ValueError("TOLERANCE_BAND_MUST_BE_FINITE_AND_POSITIVE")
        self.tolerance_band_mm = float(tolerance_band_mm)

    def generate_heatmap(
        self,
        scan_points: np.ndarray,
        reference_mesh_or_points: trimesh.Trimesh | np.ndarray,
        output_ply_path: Path | str | None = None,
    ) -> dict[str, Any]:
        """Compute nearest-surface distances and generate color-mapped PLY.

        Args:
            scan_points: (N, 3) scan point coordinates.
            reference_mesh_or_points: CAD reference mesh or point cloud.
            output_ply_path: Optional path to write colored PLY.

        Returns:
            Dict containing deviations, in-tolerance percentage, min/max error, and colored mesh.
        """
        pts = np.asarray(scan_points, dtype=np.float64)
        n = len(pts)
        if pts.ndim != 2 or pts.shape[1] != 3 or n == 0 or not np.isfinite(pts).all():
            raise ValueError("SCAN_POINTS_MUST_BE_NONEMPTY_FINITE_NX3")
        if n > 500_000:
            raise ValueError("HEATMAP_POINT_LIMIT_EXCEEDED")

        if isinstance(reference_mesh_or_points, trimesh.Trimesh) and len(
            reference_mesh_or_points.faces
        ):
            ref_mesh = reference_mesh_or_points
            if (
                not np.isfinite(ref_mesh.vertices).all()
                or len(ref_mesh.faces) > 2_000_000
                or np.any(ref_mesh.faces < 0)
                or np.any(ref_mesh.faces >= len(ref_mesh.vertices))
            ):
                raise ValueError("REFERENCE_MESH_INVALID_OR_OVER_LIMIT")
            try:
                from .metrology_benchmark import compute_point_to_mesh_distance

                distances = compute_point_to_mesh_distance(
                    pts, ref_mesh, batch_size=8192
                )
            except (ImportError, ModuleNotFoundError) as exc:
                raise ValueError("EXACT_MESH_DISTANCE_UNAVAILABLE") from exc
            distance_kind = "EXACT_POINT_TO_TRIANGLE_UNSIGNED"
        else:
            from scipy.spatial import cKDTree  # type: ignore[import-untyped]

            ref_pts = (
                np.asarray(reference_mesh_or_points.vertices, dtype=np.float64)
                if isinstance(reference_mesh_or_points, trimesh.Trimesh)
                else np.asarray(reference_mesh_or_points, dtype=np.float64)
            )
            if (
                ref_pts.ndim != 2
                or ref_pts.shape[1] != 3
                or not len(ref_pts)
                or not np.isfinite(ref_pts).all()
            ):
                raise ValueError("REFERENCE_POINTS_MUST_BE_NONEMPTY_FINITE_NX3")
            distances = cKDTree(ref_pts).query(pts, k=1)[0]
            distance_kind = "NEAREST_REFERENCE_POINT_UNSIGNED"
        if not np.isfinite(distances).all():
            raise ValueError("HEATMAP_DISTANCE_NONFINITE")

        # 2. Statistics
        v_min = float(np.min(distances))
        v_max = float(np.max(distances))
        rms_dev = float(np.sqrt(np.mean(distances**2)))
        in_tol_count = int(np.sum(distances <= self.tolerance_band_mm))
        in_tol_pct = float(in_tol_count / n * 100.0)

        # 3. Compute vertex colors
        colors = np.empty((n, 4), dtype=np.uint8)
        colors[:, 3] = 255  # alpha
        for i, val in enumerate(distances):
            r, g, b = _scalar_to_rgb(
                float(val), v_min, v_max, tol=self.tolerance_band_mm
            )
            colors[i, 0] = r
            colors[i, 1] = g
            colors[i, 2] = b

        # 4. Optional PLY export
        if output_ply_path:
            out_p = Path(output_ply_path)
            out_p.parent.mkdir(parents=True, exist_ok=True)
            # Write ASCII PLY with vertex colors
            header = [
                "ply",
                "format ascii 1.0",
                f"element vertex {n}",
                "property float x",
                "property float y",
                "property float z",
                "property uchar red",
                "property uchar green",
                "property uchar blue",
                "element face 0",
                "property list uchar int vertex_indices",
                "end_header",
            ]
            lines = ["\n".join(header)]
            for i in range(n):
                lines.append(
                    f"{pts[i, 0]:.4f} {pts[i, 1]:.4f} {pts[i, 2]:.4f} "
                    f"{colors[i, 0]} {colors[i, 1]} {colors[i, 2]}"
                )
            out_p.write_text("\n".join(lines) + "\n", encoding="utf-8")

        return {
            "status": "HEATMAP_GENERATED",
            "result_kind": "GEOMETRIC_DISTANCE_ESTIMATE",
            "calibrated": False,
            "certified": False,
            "distance_kind": distance_kind,
            "point_count": n,
            "min_deviation_mm": round(v_min, 4),
            "max_deviation_mm": round(v_max, 4),
            "rms_deviation_mm": round(rms_dev, 4),
            "tolerance_band_mm": self.tolerance_band_mm,
            "in_tolerance_percentage": round(in_tol_pct, 2),
            "distances_mm_assumed": distances,
            "vertex_colors_rgb": colors[:, :3],
            "output_ply": str(output_ply_path) if output_ply_path else None,
        }


def generate_deviation_heatmap(
    scan_points: np.ndarray,
    reference_mesh_or_points: trimesh.Trimesh | np.ndarray,
    output_ply_path: Path | str | None = None,
    tolerance_band_mm: float = 0.05,
) -> dict[str, Any]:
    """Helper function to generate 3D deviation heatmap."""
    gen = HeatmapGenerator(tolerance_band_mm=tolerance_band_mm)
    return gen.generate_heatmap(scan_points, reference_mesh_or_points, output_ply_path)
