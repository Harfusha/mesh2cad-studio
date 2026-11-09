"""GPU-accelerated geometric deviation estimate and review heatmap."""
from __future__ import annotations
import math
from typing import Dict, Tuple, Optional, Any
from pathlib import Path
import numpy as np
import torch
from .gpu_pointcloud import get_torch_device, gpu_pairwise_dist


class GPUMetrologyInspector:
    def __init__(self, device: Optional[torch.device] = None):
        self.device = device or get_torch_device()

    def compute_deviation(
        self,
        scan_points: np.ndarray | torch.Tensor,
        cad_vertices: np.ndarray | torch.Tensor,
        cad_faces: np.ndarray | torch.Tensor,
        sample_density_per_face: int = 5,
        chunk_size: int = 8192,
    ) -> Dict[str, Any]:
        """Estimate point-to-CAD surface distance numerically; no calibrated measurement."""
        if isinstance(scan_points, np.ndarray):
            pts = torch.from_numpy(scan_points.astype(np.float32)).to(self.device)
        else:
            pts = scan_points.to(device=self.device, dtype=torch.float32)

        if isinstance(cad_vertices, np.ndarray):
            v = torch.from_numpy(cad_vertices.astype(np.float32)).to(self.device)
        else:
            v = cad_vertices.to(device=self.device, dtype=torch.float32)

        if isinstance(cad_faces, np.ndarray):
            f = torch.from_numpy(cad_faces.astype(np.int64)).to(self.device)
        else:
            f = cad_faces.to(device=self.device, dtype=torch.int64)

        # Triangle vertices and centroids
        v0 = v[f[:, 0]]
        v1 = v[f[:, 1]]
        v2 = v[f[:, 2]]
        centroids = (v0 + v1 + v2) / 3.0

        n = len(pts)
        distances = torch.empty(n, dtype=torch.float32, device=self.device)

        m_candidates = min(len(f), 8)

        # Chunked exact point-to-triangle distance query on GPU
        for i in range(0, n, chunk_size):
            chunk = pts[i : i + chunk_size]
            dist_to_centers = gpu_pairwise_dist(chunk, centroids)
            _, top_f = torch.topk(dist_to_centers, m_candidates, largest=False)

            chunk_v0 = v0[top_f]  # [chunk_len, m_candidates, 3]
            chunk_v1 = v1[top_f]
            chunk_v2 = v2[top_f]

            e0 = chunk_v1 - chunk_v0
            e1 = chunk_v2 - chunk_v0
            cross_n = torch.cross(e0, e1, dim=-1)
            n_len = torch.norm(cross_n, dim=-1, keepdim=True).clamp(min=1e-8)
            n_unit = cross_n / n_len

            diff = chunk.unsqueeze(1) - chunk_v0
            d_plane = (diff * n_unit).sum(dim=-1).abs()

            p_proj = chunk.unsqueeze(1) - (diff * n_unit).sum(dim=-1, keepdim=True) * n_unit
            w = p_proj - chunk_v0
            d00 = (e0 * e0).sum(dim=-1)
            d01 = (e0 * e1).sum(dim=-1)
            d11 = (e1 * e1).sum(dim=-1)
            d20 = (w * e0).sum(dim=-1)
            d21 = (w * e1).sum(dim=-1)
            denom = (d00 * d11 - d01 * d01).clamp(min=1e-8)
            coord_v = (d11 * d20 - d01 * d21) / denom
            coord_w = (d00 * d21 - d01 * d20) / denom
            coord_u = 1.0 - coord_v - coord_w
            inside = (coord_u >= -0.01) & (coord_v >= -0.01) & (coord_w >= -0.01)

            d_v0 = torch.norm(chunk.unsqueeze(1) - chunk_v0, dim=-1)
            d_v1 = torch.norm(chunk.unsqueeze(1) - chunk_v1, dim=-1)
            d_v2 = torch.norm(chunk.unsqueeze(1) - chunk_v2, dim=-1)
            d_edge = torch.minimum(torch.minimum(d_v0, d_v1), d_v2)

            exact_dist = torch.where(inside, d_plane, d_edge).min(dim=-1).values
            distances[i : i + chunk_size] = exact_dist

        dist_np = distances.cpu().numpy()
        rms = float(np.sqrt(np.mean(dist_np**2)))
        mean_err = float(np.mean(dist_np))
        max_err = float(np.max(dist_np))
        std_err = float(np.std(dist_np))
        in_100um = float(np.mean(dist_np <= 0.100) * 100.0)
        in_50um = float(np.mean(dist_np <= 0.050) * 100.0)

        # Color mapping (Jet colormap: Blue = 0 deviation, Green = 0.05, Yellow = 0.1, Red >= 0.2)
        norm_d = np.clip(dist_np / 0.2, 0.0, 1.0)
        colors = np.zeros((n, 3), dtype=np.uint8)
        # Red
        colors[:, 0] = np.clip(255 * (2.0 * norm_d - 0.5), 0, 255).astype(np.uint8)
        # Green
        colors[:, 1] = np.clip(255 * (1.0 - 2.0 * np.abs(norm_d - 0.5)), 0, 255).astype(np.uint8)
        # Blue
        colors[:, 2] = np.clip(255 * (0.5 - 2.0 * norm_d), 0, 255).astype(np.uint8)

        return {
            "status": "DEVIATION_ESTIMATE",
            "result_kind": "GEOMETRIC_DEVIATION_ESTIMATE",
            "calibrated": False,
            "certified": False,
            "metrological_grade": None,
            "measurement_note": "Numerical point-to-mesh estimate only; no calibration or certification.",
            "point_count": int(n),
            "rms_deviation_mm": round(rms, 4),
            "mean_deviation_mm": round(mean_err, 4),
            "max_deviation_mm": round(max_err, 4),
            "std_deviation_mm": round(std_err, 4),
            "within_tolerance_100um_percent": round(in_100um, 2),
            "within_tolerance_50um_percent": round(in_50um, 2),
            "distances": dist_np,
            "colors_rgb": colors,
        }

    def export_colored_deviation_ply(
        self,
        points: np.ndarray,
        colors_rgb: np.ndarray,
        output_path: Path,
    ) -> Path:
        """Export point cloud with RGB deviation estimate colors for visual review."""
        output_path.parent.mkdir(parents=True, exist_ok=True)
        n = len(points)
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
            "end_header",
        ]
        lines = []
        for i in range(n):
            lines.append(f"{points[i, 0]:.4f} {points[i, 1]:.4f} {points[i, 2]:.4f} {int(colors_rgb[i, 0])} {int(colors_rgb[i, 1])} {int(colors_rgb[i, 2])}")

        content = "\n".join(header + lines) + "\n"
        output_path.write_text(content, encoding="utf-8")
        return output_path
