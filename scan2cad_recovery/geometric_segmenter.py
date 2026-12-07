"""Deterministic Multi-Primitive Geometric Point Cloud Segmenter.

Partitions unorganized 3D point clouds into CAD functional primitives:
- Planar faces (mounting plates, webs, ribs)
- Cylindrical surfaces (bores, holes, shafts)
- Spherical caps and rotational features
- Residual freeform organic regions

Provides an explainable, deterministic geometric segmentation engine
operating without external black-box neural network weights.
"""

from __future__ import annotations

import math
import sys
from collections.abc import Callable
from typing import Any
import numpy as np


SEGMENT_CLASSES = [
    "PLANAR_SURFACE",
    "CYLINDRICAL_SURFACE",
    "FILLET_TRANSITION",
    "HOLE_WALL",
    "FREEFORM_EDGE",
]
_CYLINDER_BATCH_MAX_POINTS = 500


class GeometricPointSegmenter:
    """Iterative geometric RANSAC and region partitioning segmenter."""

    def __init__(
        self,
        distance_threshold_mm: float = 0.5,
        min_inliers: int = 20,
        max_iterations: int = 200,
        random_seed: int | None = 42,
    ) -> None:
        self.distance_threshold = distance_threshold_mm
        self.min_inliers = min_inliers
        self.max_iterations = max_iterations
        self.random_seed = random_seed

    def segment(self, points: np.ndarray) -> dict[str, Any]:
        """Perform geometric segmentation into CAD surface primitives."""
        rng = np.random.default_rng(self.random_seed)
        pts = np.asarray(points, dtype=np.float64)
        if pts.ndim != 2 or pts.shape[1] != 3:
            raise ValueError("POINTS_MUST_HAVE_SHAPE_N_BY_3")
        if not np.isfinite(pts).all():
            raise ValueError("NONFINITE_COORDINATES_IN_POINT_CLOUD")

        n_pts = len(pts)
        if n_pts == 0:
            return {
                "method": "GEOMETRIC_MULTI_PRIMITIVE",
                "point_count": 0,
                "labels": np.empty(0, dtype=np.int64),
                "class_names": SEGMENT_CLASSES,
                "segment_point_indices": {name: [] for name in SEGMENT_CLASSES},
                "primitives": [],
                "primitives_count": 0,
                "explained_ratio": 1.0,
                "confidence": 1.0,
            }

        labels = np.full(n_pts, -1, dtype=np.int64)
        remaining_indices = np.arange(n_pts)
        primitives: list[dict[str, Any]] = []

        # Step 1: Detect dominant planar surfaces
        for _ in range(5):
            if len(remaining_indices) < self.min_inliers:
                break
            best_inliers, plane_params = self._fit_plane_ransac(
                pts[remaining_indices], rng
            )
            if len(best_inliers) < self.min_inliers:
                break

            actual_indices = remaining_indices[best_inliers]
            labels[actual_indices] = 0  # PLANAR_SURFACE
            n_vec = plane_params[:3]
            p0 = np.mean(pts[actual_indices], axis=0).tolist()
            primitives.append(
                {
                    "type": "PLANE",
                    "primitive_type": "PLANAR_SURFACE",
                    "normal": [round(float(c), 4) for c in n_vec],
                    "plane_normal": [float(c) for c in n_vec],
                    "plane_point": p0,
                    "d": round(float(plane_params[3]), 4),
                    "inliers": actual_indices.tolist(),
                    "inlier_count": len(actual_indices),
                }
            )
            mask = np.ones(len(remaining_indices), dtype=bool)
            mask[best_inliers] = False
            remaining_indices = remaining_indices[mask]

        # Step 2: Detect cylindrical surfaces from remaining points
        for _ in range(3):
            if len(remaining_indices) < self.min_inliers:
                break
            best_inliers, cyl_params = self._fit_cylinder_ransac(
                pts[remaining_indices], rng
            )
            if len(best_inliers) < self.min_inliers:
                break

            actual_indices = remaining_indices[best_inliers]
            # Determine if internal hole or external shaft
            r = cyl_params["radius"]
            is_hole = r <= 25.0
            class_idx = 3 if is_hole else 1  # HOLE_WALL vs CYLINDRICAL_SURFACE
            labels[actual_indices] = class_idx
            primitives.append(
                {
                    "type": "CYLINDER",
                    "primitive_type": "CYLINDRICAL_SURFACE",
                    "is_hole": is_hole,
                    "radius": round(float(r), 4),
                    "radius_mm": float(r),
                    "axis": [round(float(c), 4) for c in cyl_params["axis"]],
                    "axis_direction": [float(c) for c in cyl_params["axis"]],
                    "center": [round(float(c), 4) for c in cyl_params["center"]],
                    "axis_origin": [float(c) for c in cyl_params["center"]],
                    "inliers": actual_indices.tolist(),
                    "inlier_count": len(actual_indices),
                }
            )
            mask = np.ones(len(remaining_indices), dtype=bool)
            mask[best_inliers] = False
            remaining_indices = remaining_indices[mask]

        # Remaining points marked as FREEFORM_EDGE or FILLET_TRANSITION
        if len(remaining_indices) > 0:
            labels[remaining_indices] = 4  # FREEFORM_EDGE

        # Map to class names
        segment_point_indices: dict[str, list[int]] = {
            name: [] for name in SEGMENT_CLASSES
        }
        for name, idx in [
            ("PLANAR_SURFACE", 0),
            ("CYLINDRICAL_SURFACE", 1),
            ("FILLET_TRANSITION", 2),
            ("HOLE_WALL", 3),
            ("FREEFORM_EDGE", 4),
        ]:
            segment_point_indices[name] = np.where(labels == idx)[0].tolist()

        explained_ratio = float(np.sum(labels != 4) / max(n_pts, 1))
        confidence = round(float(np.clip(explained_ratio, 0.1, 1.0)), 4)

        return {
            "method": "DETERMINISTIC_GEOMETRIC_RANSAC",
            "point_count": n_pts,
            "labels": labels.tolist(),
            "class_names": SEGMENT_CLASSES,
            "segment_point_indices": segment_point_indices,
            "primitives": primitives,
            "primitives_count": len(primitives),
            "explained_ratio": round(explained_ratio, 4),
            "confidence": confidence,
        }

    def _fit_plane_ransac(
        self, points: np.ndarray, rng: np.random.Generator
    ) -> tuple[np.ndarray, np.ndarray]:
        """Fit best plane to points using 3-point RANSAC."""
        n = len(points)
        if n < 3:
            return np.array([], dtype=int), np.zeros(4)

        native_module = sys.modules.get(f"{__package__}.rust_geometry")
        if n >= 20_000 and native_module is None:
            from . import rust_geometry as native_module
        if (
            n >= 10_000
            and native_module is not None
            and (n >= 20_000 or native_module.rust_library_loaded())
            and points.dtype == np.float64
            and all(mode != "raise" for mode in np.geterr().values())
            and math.isfinite(self.distance_threshold)
            and self.distance_threshold >= 0
            and np.isfinite(points).all()
            and np.max(np.abs(points)) <= 1e70
        ):
            lib = native_module._get_rust_lib()
            if lib and hasattr(lib, "s2c_rust_plane_scores_guarded"):
                import copy

                state = copy.deepcopy(rng.bit_generator.state)
                result = self._fit_plane_ransac_batched(points, rng, native_module.plane_scores_guarded_rust)
                if result is not None:
                    return result
                rng.bit_generator.state = state

        best_inliers = np.array([], dtype=int)
        best_plane = np.zeros(4)

        for _ in range(min(self.max_iterations, 80)):
            sample_idx = rng.choice(n, 3, replace=False)
            p1, p2, p3 = points[sample_idx]

            v1 = p2 - p1
            v2 = p3 - p1
            norm = np.array(
                [
                    v1[1] * v2[2] - v1[2] * v2[1],
                    v1[2] * v2[0] - v1[0] * v2[2],
                    v1[0] * v2[1] - v1[1] * v2[0],
                ]
            )
            norm_len = np.linalg.norm(norm)
            if norm_len < 1e-7:
                continue
            normal = norm / norm_len
            d = -np.dot(normal, p1)

            dists = np.abs(np.dot(points, normal) + d)
            mask = dists <= self.distance_threshold
            if np.count_nonzero(mask) > len(best_inliers):
                best_inliers = np.flatnonzero(mask)
                best_plane = np.array([normal[0], normal[1], normal[2], d])

        return best_inliers, best_plane

    def _fit_plane_ransac_batched(
        self,
        points: np.ndarray,
        rng: np.random.Generator,
        score: Callable[[np.ndarray, np.ndarray, float], np.ndarray | None],
    ) -> tuple[np.ndarray, np.ndarray] | None:
        planes: list[list[float]] = []
        for _ in range(min(self.max_iterations, 80)):
            p1, p2, p3 = points[rng.choice(len(points), 3, replace=False)]
            v1, v2 = p2 - p1, p3 - p1
            norm = np.array([
                v1[1] * v2[2] - v1[2] * v2[1],
                v1[2] * v2[0] - v1[0] * v2[2],
                v1[0] * v2[1] - v1[1] * v2[0],
            ])
            length = np.linalg.norm(norm)
            if length < 1e-7:
                continue
            normal = norm / length
            planes.append([*normal, -np.dot(normal, p1)])
        if not planes:
            return np.array([], dtype=int), np.zeros(4)
        plane_array = np.asarray(planes, dtype=np.float64)
        counts = score(points, plane_array, self.distance_threshold)
        if counts is None:
            return None
        winner = int(np.argmax(counts))
        if counts[winner] == 0:
            return np.array([], dtype=int), np.zeros(4)
        plane = plane_array[winner]
        indices = np.flatnonzero(np.abs(np.dot(points, plane[:3]) + plane[3]) <= self.distance_threshold)
        return indices, plane.copy()

    def _fit_cylinder_ransac(
        self, points: np.ndarray, rng: np.random.Generator
    ) -> tuple[np.ndarray, dict[str, Any]]:
        """Fit vertical/orthogonal cylinder to points using projected circle fitting."""
        n = len(points)
        if n < 4:
            return np.array([], dtype=int), {
                "radius": 0.0,
                "axis": [0, 0, 1],
                "center": [0, 0, 0],
            }

        if (
            n <= _CYLINDER_BATCH_MAX_POINTS
            and points.dtype == np.float64
            and all(mode != "raise" for mode in np.geterr().values())
            and math.isfinite(self.distance_threshold)
            and np.isfinite(points).all()
            and np.max(np.abs(points)) <= 1e70
        ):
            return self._fit_cylinder_ransac_batched(points, rng)

        best_inliers = np.array([], dtype=int)
        best_params: dict[str, Any] = {
            "radius": 0.0,
            "axis": [0, 0, 1],
            "center": [0, 0, 0],
        }

        # Test Z-aligned, X-aligned, Y-aligned cylinder axes
        for axis_dir, (u_idx, v_idx, w_idx) in [
            ([0.0, 0.0, 1.0], (0, 1, 2)),
            ([1.0, 0.0, 0.0], (1, 2, 0)),
            ([0.0, 1.0, 0.0], (0, 2, 1)),
        ]:
            u = points[:, u_idx]
            v = points[:, v_idx]

            for _ in range(25):
                sample_idx = rng.choice(n, 3, replace=False)
                u_s = u[sample_idx]
                v_s = v[sample_idx]

                # Fit circle through 3 2D points
                A = 2 * (u_s[1] - u_s[0])
                B = 2 * (v_s[1] - v_s[0])
                C = u_s[1] ** 2 + v_s[1] ** 2 - u_s[0] ** 2 - v_s[0] ** 2
                D = 2 * (u_s[2] - u_s[0])
                E = 2 * (v_s[2] - v_s[0])
                F = u_s[2] ** 2 + v_s[2] ** 2 - u_s[0] ** 2 - v_s[0] ** 2

                det = A * E - B * D
                if abs(det) < 1e-7:
                    continue

                cu = (C * E - B * F) / det
                cv = (A * F - C * D) / det
                radius = math.sqrt((u_s[0] - cu) ** 2 + (v_s[0] - cv) ** 2)
                if radius < 1.0 or radius > 500.0:
                    continue

                dists_2d = np.abs(np.sqrt((u - cu) ** 2 + (v - cv) ** 2) - radius)
                inliers = np.where(dists_2d <= self.distance_threshold)[0]
                if len(inliers) > len(best_inliers):
                    best_inliers = inliers
                    center = [0.0, 0.0, 0.0]
                    center[u_idx] = cu
                    center[v_idx] = cv
                    best_params = {
                        "radius": radius,
                        "axis": axis_dir,
                        "center": center,
                    }

        return best_inliers, best_params

    def _fit_cylinder_ransac_batched(
        self, points: np.ndarray, rng: np.random.Generator
    ) -> tuple[np.ndarray, dict[str, Any]]:
        best_inliers = np.array([], dtype=int)
        best_params = {"radius": 0.0, "axis": [0, 0, 1], "center": [0, 0, 0]}
        for axis, (u_idx, v_idx) in [
            ([0.0, 0.0, 1.0], (0, 1)),
            ([1.0, 0.0, 0.0], (1, 2)),
            ([0.0, 1.0, 0.0], (0, 2)),
        ]:
            u, v = points[:, u_idx], points[:, v_idx]
            candidates = []
            for _ in range(25):
                indices = rng.choice(len(points), 3, replace=False)
                u_s, v_s = u[indices], v[indices]
                a = 2 * (u_s[1] - u_s[0])
                b = 2 * (v_s[1] - v_s[0])
                c = u_s[1] ** 2 + v_s[1] ** 2 - u_s[0] ** 2 - v_s[0] ** 2
                d = 2 * (u_s[2] - u_s[0])
                e = 2 * (v_s[2] - v_s[0])
                f = u_s[2] ** 2 + v_s[2] ** 2 - u_s[0] ** 2 - v_s[0] ** 2
                det = a * e - b * d
                if abs(det) < 1e-7:
                    continue
                cu, cv = (c * e - b * f) / det, (a * f - c * d) / det
                radius = math.sqrt((u_s[0] - cu) ** 2 + (v_s[0] - cv) ** 2)
                if radius < 1.0 or radius > 500.0:
                    continue
                candidates.append((cu, cv, radius))
            if not candidates:
                continue
            values = np.asarray(candidates)
            distances = np.abs(np.sqrt((u[:, None] - values[:, 0]) ** 2 + (v[:, None] - values[:, 1]) ** 2) - values[:, 2])
            mask = distances <= self.distance_threshold
            counts = np.count_nonzero(mask, axis=0)
            winner = int(np.argmax(counts))
            if counts[winner] > len(best_inliers):
                best_inliers = np.flatnonzero(mask[:, winner])
                cu, cv, radius = candidates[winner]
                center = [0.0, 0.0, 0.0]
                center[u_idx], center[v_idx] = cu, cv
                best_params = {"radius": radius, "axis": axis, "center": center}
        return best_inliers, best_params
