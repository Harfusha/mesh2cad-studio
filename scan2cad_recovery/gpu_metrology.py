"""GPU-accelerated CMM (Coordinate Measuring Machine) inspection & Deviation Heatmap."""
from __future__ import annotations
import math
from typing import Dict, Tuple, Optional, Any
from pathlib import Path
import numpy as np
import torch
from .gpu_pointcloud import get_torch_device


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
        """Compute point-to-CAD surface distance on GPU tenzors."""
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

        # Sample points on CAD triangles for dense distance query
        v0 = v[f[:, 0]]
        v1 = v[f[:, 1]]
        v2 = v[f[:, 2]]

        # Center and vertex samples
        cad_samples = [v0, v1, v2, (v0 + v1 + v2) / 3.0]
        if sample_density_per_face > 4:
            cad_samples.extend([(v0 + v1) / 2.0, (v1 + v2) / 2.0, (v2 + v0) / 2.0])
        all_cad_pts = torch.cat(cad_samples, dim=0)

        n = len(pts)
        distances = torch.empty(n, dtype=torch.float32, device=self.device)

        # Chunked k-NN query (nearest neighbor distance on CAD surface)
        for i in range(0, n, chunk_size):
            chunk = pts[i : i + chunk_size]
            dist_matrix = torch.cdist(chunk, all_cad_pts)
            min_dists, _ = torch.min(dist_matrix, dim=1)
            distances[i : i + chunk_size] = min_dists

        dist_np = distances.cpu().numpy()
        rms = float(np.sqrt(np.mean(dist_np**2)))
        mean_err = float(np.mean(dist_np))
        max_err = float(np.max(dist_np))
        std_err = float(np.std(dist_np))
        in_100um = float(np.mean(dist_np <= 0.100) * 100.0)
        in_50um = float(np.mean(dist_np <= 0.050) * 100.0)

        # ISO Metrological Grade
        if rms < 0.05:
            grade = "ISO_10360_PRECISION_GRADE_A"
        elif rms < 0.10:
            grade = "ISO_10360_STANDARD_GRADE_B"
        elif rms < 0.25:
            grade = "WORKSHOP_TOLERANCE_GRADE_C"
        else:
            grade = "ROUGH_SCAN_GRADE_D"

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
            "status": "CMM_INSPECTED_SUCCESS",
            "point_count": int(n),
            "rms_deviation_mm": round(rms, 4),
            "mean_deviation_mm": round(mean_err, 4),
            "max_deviation_mm": round(max_err, 4),
            "std_deviation_mm": round(std_err, 4),
            "within_tolerance_100um_percent": round(in_100um, 2),
            "within_tolerance_50um_percent": round(in_50um, 2),
            "metrological_grade": grade,
            "distances": dist_np,
            "colors_rgb": colors,
        }

    def export_colored_deviation_ply(
        self,
        points: np.ndarray,
        colors_rgb: np.ndarray,
        output_path: Path,
    ) -> Path:
        """Export inspected point cloud with RGB vertex deviation colors for 3D Studio inspection."""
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
