"""Local Vision-LLM Design Intent Assistant and Nominal Engineering Snapping."""
from __future__ import annotations
import math
from typing import Dict, List, Optional, Any, Tuple
from pathlib import Path
import numpy as np

# Standard ISO metric nominal dimension steps (in mm)
STANDARD_METRIC_SIZES = [
    1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0, 6.0, 7.0, 8.0, 9.0, 10.0,
    11.0, 12.0, 14.0, 15.0, 16.0, 18.0, 20.0, 22.0, 24.0, 25.0, 28.0, 30.0,
    32.0, 35.0, 40.0, 45.0, 50.0, 55.0, 60.0, 65.0, 70.0, 75.0, 80.0, 90.0, 100.0,
    110.0, 120.0, 125.0, 130.0, 140.0, 150.0, 160.0, 180.0, 200.0
]


def snap_to_nominal_dimension(val: float, tolerance: float = 0.35) -> float:
    """Snap a measured dimension to the nearest standard ISO metric size if within tolerance."""
    closest = min(STANDARD_METRIC_SIZES, key=lambda s: abs(s - val))
    if abs(closest - val) <= tolerance:
        return float(closest)
    # If not in table, snap to nearest 0.5 mm or 1.0 mm if close
    rounded_1 = round(val)
    if abs(rounded_1 - val) <= 0.15:
        return float(rounded_1)
    rounded_half = round(val * 2.0) / 2.0
    if abs(rounded_half - val) <= 0.10:
        return float(rounded_half)
    return round(val, 3)


def snap_angles_and_alignment(normal: List[float], tol_deg: float = 3.0) -> List[float]:
    """Snap normal vectors close to canonical Cartesian axes [1,0,0], [0,1,0], [0,0,1]."""
    n = np.array(normal, dtype=np.float64)
    norm = np.linalg.norm(n)
    if norm < 1e-6:
        return [0.0, 0.0, 1.0]
    n = n / norm

    # Check alignment against each axis
    for axis_idx in range(3):
        for sign in (1.0, -1.0):
            target = np.zeros(3)
            target[axis_idx] = sign
            angle_deg = np.degrees(np.arccos(np.clip(np.dot(n, target), -1.0, 1.0)))
            if angle_deg <= tol_deg:
                return target.tolist()
    return n.round(4).tolist()


class VisionDesignAssistant:
    def __init__(self):
        pass

    def render_orthographic_depth_maps(
        self,
        points: np.ndarray,
        resolution: int = 128,
        output_dir: Optional[Path] = None,
    ) -> Dict[str, np.ndarray]:
        """Render 3 orthogonal projections (Top, Front, Right) of the point cloud."""
        p = np.asarray(points, dtype=np.float32)
        p_min = p.min(axis=0)
        p_max = p.max(axis=0)
        extents = np.maximum(p_max - p_min, 1e-4)
        norm_p = (p - p_min) / np.max(extents)

        views = {}
        # Top View (XY)
        top = np.zeros((resolution, resolution), dtype=np.float32)
        ix = np.clip((norm_p[:, 0] * (resolution - 1)).astype(int), 0, resolution - 1)
        iy = np.clip((norm_p[:, 1] * (resolution - 1)).astype(int), 0, resolution - 1)
        top[iy, ix] = norm_p[:, 2] + 0.1
        views["top_xy"] = top

        # Front View (XZ)
        front = np.zeros((resolution, resolution), dtype=np.float32)
        iz = np.clip((norm_p[:, 2] * (resolution - 1)).astype(int), 0, resolution - 1)
        front[iz, ix] = norm_p[:, 1] + 0.1
        views["front_xz"] = front

        # Right View (YZ)
        right = np.zeros((resolution, resolution), dtype=np.float32)
        right[iz, iy] = norm_p[:, 0] + 0.1
        views["right_yz"] = right

        if output_dir:
            output_dir.mkdir(parents=True, exist_ok=True)
            for name, img in views.items():
                # Save as simple grayscale PGM image (requires no PIL or external deps)
                pgm_header = f"P2\n{resolution} {resolution}\n255\n"
                pixels = (np.clip(img, 0, 1) * 255).astype(np.uint8)
                pgm_body = " ".join(map(str, pixels.flatten()))
                (output_dir / f"{name}.pgm").write_text(pgm_header + pgm_body + "\n", encoding="ascii")

        return views

    def infer_design_intent(
        self,
        primitives: List[Dict[str, Any]],
        enable_nominal_snapping: bool = True,
    ) -> List[Dict[str, Any]]:
        """Apply mechanical engineering design intent and nominal dimension snapping."""
        refined = []
        for prim in primitives:
            p = dict(prim)
            p_type = p.get("type")

            if p_type == "PLANE" and enable_nominal_snapping:
                p["normal"] = snap_angles_and_alignment(p["normal"])
                if "offset_d" in p:
                    p["offset_d"] = round(p["offset_d"], 3)

            elif p_type == "CYLINDER" and enable_nominal_snapping:
                p["axis"] = snap_angles_and_alignment(p["axis"])
                raw_r = p.get("radius", 1.0)
                snapped_d = snap_to_nominal_dimension(raw_r * 2.0)
                p["radius"] = snapped_d / 2.0
                p["nominal_diameter_mm"] = snapped_d
                p["height"] = snap_to_nominal_dimension(p.get("height", 10.0))

            elif p_type == "SPHERE" and enable_nominal_snapping:
                raw_r = p.get("radius", 1.0)
                snapped_d = snap_to_nominal_dimension(raw_r * 2.0)
                p["radius"] = snapped_d / 2.0
                p["nominal_diameter_mm"] = snapped_d

            refined.append(p)
        return refined
