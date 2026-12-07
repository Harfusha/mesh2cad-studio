"""Bounded exact mesh-distance estimate and review heatmap."""

from __future__ import annotations
import math
import time
from typing import Dict, Tuple, Optional, Any
from pathlib import Path
import numpy as np
import torch
from .gpu_pointcloud import get_torch_device
from .gpu_runtime import cuda_is_usable
from . import rust_geometry
from .triangle_distance import point_triangle_distance

CPU_POINT_TRIANGLE_PAIR_BATCH_LIMIT = 65_536


def _point_triangle_distances_torch(
    point: torch.Tensor, triangles: torch.Tensor
) -> torch.Tensor:
    """Vectorized exact distance to paired queries and non-degenerate or degenerate triangles."""
    if point.ndim == 1:
        point = point.unsqueeze(0)
    a, b, c = triangles.unbind(dim=1)
    ab, ac = b - a, c - a
    normal = torch.cross(ab, ac, dim=1)
    normal_sq = (normal * normal).sum(dim=1)
    edge_product = (ab * ab).sum(dim=1) * (ac * ac).sum(dim=1)
    nondegenerate = normal_sq > torch.finfo(
        triangles.dtype
    ).eps * edge_product.clamp_min(torch.finfo(triangles.dtype).tiny)

    safe_normal_sq = normal_sq.clamp_min(torch.finfo(triangles.dtype).tiny)
    signed = ((point - a) * normal).sum(dim=1)
    projected_delta = (point - a) - (signed / safe_normal_sq).unsqueeze(1) * normal
    d00 = (ab * ab).sum(dim=1)
    d01 = (ab * ac).sum(dim=1)
    d11 = (ac * ac).sum(dim=1)
    d20 = (projected_delta * ab).sum(dim=1)
    d21 = (projected_delta * ac).sum(dim=1)
    denominator = (d00 * d11 - d01 * d01).clamp_min(torch.finfo(triangles.dtype).tiny)
    beta = (d11 * d20 - d01 * d21) / denominator
    gamma = (d00 * d21 - d01 * d20) / denominator
    inside = nondegenerate & (beta >= 0.0) & (gamma >= 0.0) & (beta + gamma <= 1.0)
    plane_distance = signed.abs() / safe_normal_sq.sqrt()

    def segment_distance(start: torch.Tensor, end: torch.Tensor) -> torch.Tensor:
        edge = end - start
        length_sq = (edge * edge).sum(dim=1)
        safe_length_sq = length_sq.clamp_min(torch.finfo(triangles.dtype).tiny)
        t = (((point - start) * edge).sum(dim=1) / safe_length_sq).clamp(0.0, 1.0)
        closest = start + t.unsqueeze(1) * edge
        distance = torch.linalg.vector_norm(point - closest, dim=1)
        return torch.where(
            length_sq > torch.finfo(triangles.dtype).tiny,
            distance,
            torch.linalg.vector_norm(point - start, dim=1),
        )

    edge_distance = torch.stack(
        (segment_distance(a, b), segment_distance(b, c), segment_distance(c, a))
    ).amin(dim=0)
    return torch.where(inside, plane_distance, edge_distance)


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
        total_started = time.perf_counter()
        pts_np = np.asarray(
            scan_points.detach().cpu().numpy()
            if torch.is_tensor(scan_points)
            else scan_points,
            dtype=np.float64,
        )
        vertices_np = np.asarray(
            cad_vertices.detach().cpu().numpy()
            if torch.is_tensor(cad_vertices)
            else cad_vertices,
            dtype=np.float64,
        )
        faces_np = np.asarray(
            cad_faces.detach().cpu().numpy()
            if torch.is_tensor(cad_faces)
            else cad_faces,
            dtype=np.int64,
        )

        if (
            pts_np.ndim != 2
            or pts_np.shape[1] != 3
            or not len(pts_np)
            or not np.isfinite(pts_np).all()
        ):
            raise ValueError("SCAN_POINTS_INVALID")
        if (
            vertices_np.ndim != 2
            or vertices_np.shape[1] != 3
            or not np.isfinite(vertices_np).all()
        ):
            raise ValueError("CAD_VERTICES_INVALID")
        if faces_np.ndim != 2 or faces_np.shape[1] != 3 or not len(faces_np):
            raise ValueError("CAD_FACES_INVALID")
        if np.any(faces_np < 0) or np.any(faces_np >= len(vertices_np)):
            raise ValueError("CAD_FACE_INDEX_INVALID")
        if chunk_size <= 0:
            raise ValueError("CHUNK_SIZE_INVALID")

        local_origin = vertices_np.mean(axis=0)
        points_local = pts_np - local_origin
        vertices_local = vertices_np - local_origin
        if (
            not np.isfinite(local_origin).all()
            or not np.isfinite(points_local).all()
            or not np.isfinite(vertices_local).all()
        ):
            raise ValueError("DEVIATION_NUMERIC_RANGE")
        from scipy.spatial import cKDTree  # type: ignore[import-untyped]

        centroids = np.empty((len(faces_np), 3), dtype=np.float64)
        radii = np.empty(len(faces_np), dtype=np.float64)
        face_geometry_started = time.perf_counter()
        face_build_chunk = max(1, min(65_536, 1_000_000 // 9))
        for face_start in range(0, len(faces_np), face_build_chunk):
            face_stop = min(face_start + face_build_chunk, len(faces_np))
            triangles = vertices_local[faces_np[face_start:face_stop]]
            centers = triangles.mean(axis=1)
            centroids[face_start:face_stop] = centers
            radii[face_start:face_stop] = np.linalg.norm(
                triangles - centers[:, None, :], axis=2
            ).max(axis=1)
        if not np.isfinite(centroids).all() or not np.isfinite(radii).all():
            raise ValueError("DEVIATION_NUMERIC_RANGE")
        face_geometry_seconds = time.perf_counter() - face_geometry_started
        spatial_index_started = time.perf_counter()
        tree = cKDTree(centroids)
        spatial_index_seconds = time.perf_counter() - spatial_index_started
        maximum_radius = float(radii.max(initial=0.0))
        dist_np = np.empty(len(points_local), dtype=np.float64)
        candidate_limit = 100_000
        peak_candidate_faces = 0
        exact_triangle_evaluations = 0
        exact_query_started = time.perf_counter()
        use_cuda = self.device.type == "cuda" and cuda_is_usable(torch)
        gpu_pair_batch_limit = 65_536
        cpu_pair_batch_limit = CPU_POINT_TRIANGLE_PAIR_BATCH_LIMIT
        peak_candidate_pair_batch = 0

        def evaluate_cuda_pairs(
            point_chunk: np.ndarray, query_indices: np.ndarray, face_indices: np.ndarray
        ) -> np.ndarray:
            nonlocal peak_candidate_pair_batch
            peak_candidate_pair_batch = max(
                peak_candidate_pair_batch, len(face_indices)
            )
            gpu_points = torch.as_tensor(
                point_chunk, dtype=torch.float64, device=self.device
            )
            gpu_query_indices = torch.as_tensor(
                query_indices, dtype=torch.int64, device=self.device
            )
            triangle_batch = torch.as_tensor(
                vertices_local[faces_np[face_indices]],
                dtype=torch.float64,
                device=self.device,
            )
            pair_distances = _point_triangle_distances_torch(
                gpu_points[gpu_query_indices], triangle_batch
            )
            minimums = torch.full(
                (len(point_chunk),),
                float("inf"),
                dtype=torch.float64,
                device=self.device,
            )
            minimums.scatter_reduce_(
                0, gpu_query_indices, pair_distances, reduce="amin", include_self=True
            )
            return minimums.cpu().numpy()

        def evaluate_cuda_candidate_chunk(
            point_chunk: np.ndarray, nearest_distances: np.ndarray
        ) -> tuple[np.ndarray, int, int]:
            nonlocal peak_candidate_faces, exact_triangle_evaluations
            radii_query = nearest_distances + maximum_radius
            radii_query += (
                np.finfo(np.float64).eps * np.maximum(radii_query, 1.0) * 16.0
            )
            counts = np.asarray(
                tree.query_ball_point(
                    point_chunk, radii_query, workers=1, return_length=True
                ),
                dtype=np.int64,
            ).reshape(-1)
            if np.any(counts > candidate_limit):
                raise ValueError("DEVIATION_CANDIDATE_RESOURCE_LIMIT")
            if np.any(counts < 1):
                raise ValueError("DEVIATION_SPATIAL_INDEX_INVARIANT_FAILED")
            if int(counts.sum()) > gpu_pair_batch_limit and len(point_chunk) > 1:
                midpoint = len(point_chunk) // 2
                left_distances, left_peak, left_evaluations = (
                    evaluate_cuda_candidate_chunk(
                        point_chunk[:midpoint], nearest_distances[:midpoint]
                    )
                )
                right_distances, right_peak, right_evaluations = (
                    evaluate_cuda_candidate_chunk(
                        point_chunk[midpoint:], nearest_distances[midpoint:]
                    )
                )
                return (
                    np.concatenate((left_distances, right_distances)),
                    max(left_peak, right_peak),
                    left_evaluations + right_evaluations,
                )
            peak = int(counts.max(initial=0))
            evaluations = int(counts.sum())
            candidate_lists = tree.query_ball_point(
                point_chunk, radii_query, workers=1, return_sorted=False
            )
            if len(point_chunk) == 1 and evaluations > gpu_pair_batch_limit:
                face_ids = np.asarray(candidate_lists[0], dtype=np.int64)
                minimum = np.full(1, float("inf"), dtype=np.float64)
                for face_start in range(0, len(face_ids), gpu_pair_batch_limit):
                    face_batch = face_ids[
                        face_start : face_start + gpu_pair_batch_limit
                    ]
                    query_batch = np.zeros(len(face_batch), dtype=np.int64)
                    minimum = np.minimum(
                        minimum,
                        evaluate_cuda_pairs(point_chunk, query_batch, face_batch),
                    )
                return minimum, peak, evaluations
            face_ids = np.concatenate(
                [np.asarray(items, dtype=np.int64) for items in candidate_lists]
            )
            query_ids = np.repeat(np.arange(len(point_chunk), dtype=np.int64), counts)
            return (
                evaluate_cuda_pairs(point_chunk, query_ids, face_ids),
                peak,
                evaluations,
            )

        def evaluate_cpu_candidate_chunk(
            point_chunk: np.ndarray, nearest_distances: np.ndarray
        ) -> tuple[np.ndarray, int, int]:
            radii_query = nearest_distances + maximum_radius
            radii_query += (
                np.finfo(np.float64).eps * np.maximum(radii_query, 1.0) * 16.0
            )
            counts = np.asarray(
                tree.query_ball_point(
                    point_chunk, radii_query, workers=1, return_length=True
                ),
                dtype=np.int64,
            ).reshape(-1)
            if np.any(counts > candidate_limit):
                raise ValueError("DEVIATION_CANDIDATE_RESOURCE_LIMIT")
            if np.any(counts < 1):
                raise ValueError("DEVIATION_SPATIAL_INDEX_INVARIANT_FAILED")
            if int(counts.sum()) > cpu_pair_batch_limit and len(point_chunk) > 1:
                midpoint = len(point_chunk) // 2
                left, left_peak, left_evaluations = evaluate_cpu_candidate_chunk(
                    point_chunk[:midpoint], nearest_distances[:midpoint]
                )
                right, right_peak, right_evaluations = evaluate_cpu_candidate_chunk(
                    point_chunk[midpoint:], nearest_distances[midpoint:]
                )
                return (
                    np.concatenate((left, right)),
                    max(left_peak, right_peak),
                    left_evaluations + right_evaluations,
                )
            candidate_lists = tree.query_ball_point(
                point_chunk, radii_query, workers=1, return_sorted=False
            )
            peak = int(counts.max(initial=0))
            face_ids = np.concatenate(
                [np.asarray(items, dtype=np.int64) for items in candidate_lists]
            )
            query_ids = np.repeat(np.arange(len(point_chunk), dtype=np.int64), counts)
            minimums = np.full(len(point_chunk), float("inf"), dtype=np.float64)
            indexed_minima = rust_geometry.point_triangle_minima_indexed_rust(
                point_chunk, vertices_local, faces_np, query_ids, face_ids, minimums
            )
            for first in range(
                0, 0 if indexed_minima else len(face_ids), cpu_pair_batch_limit
            ):
                batch_faces = face_ids[first : first + cpu_pair_batch_limit]
                batch_queries = query_ids[first : first + cpu_pair_batch_limit]
                triangles = vertices_local[faces_np[batch_faces]]
                distances = rust_geometry.point_triangle_distances_rust(
                    point_chunk[batch_queries], triangles
                )
                if distances is None:
                    for query_index, face_index in zip(batch_queries, batch_faces):
                        minimums[query_index] = min(
                            minimums[query_index],
                            point_triangle_distance(
                                point_chunk[query_index],
                                vertices_local[faces_np[face_index]],
                            ),
                        )
                else:
                    np.minimum.at(minimums, batch_queries, distances)
            return minimums, peak, len(face_ids)

        for point_start in range(0, len(points_local), chunk_size):
            point_stop = min(point_start + chunk_size, len(points_local))
            point_chunk = points_local[point_start:point_stop]
            nearest_centroid_distance, _ = tree.query(point_chunk, k=1, workers=1)
            if use_cuda:
                try:
                    distances, peak, evaluations = evaluate_cuda_candidate_chunk(
                        point_chunk,
                        np.asarray(nearest_centroid_distance, dtype=np.float64),
                    )
                except torch.cuda.OutOfMemoryError as exc:
                    raise ValueError("DEVIATION_RESOURCE_LIMIT") from exc
                dist_np[point_start:point_stop] = distances
                peak_candidate_faces = max(peak_candidate_faces, peak)
                exact_triangle_evaluations += evaluations
            else:
                distances, peak, evaluations = evaluate_cpu_candidate_chunk(
                    point_chunk,
                    np.asarray(nearest_centroid_distance, dtype=np.float64),
                )
                dist_np[point_start:point_stop] = distances
                peak_candidate_faces = max(peak_candidate_faces, peak)
                exact_triangle_evaluations += evaluations
        exact_query_seconds = time.perf_counter() - exact_query_started

        n = len(points_local)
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
        colors[:, 1] = np.clip(255 * (1.0 - 2.0 * np.abs(norm_d - 0.5)), 0, 255).astype(
            np.uint8
        )
        # Blue
        colors[:, 2] = np.clip(255 * (0.5 - 2.0 * norm_d), 0, 255).astype(np.uint8)

        return {
            "status": "DEVIATION_ESTIMATE",
            "result_kind": "GEOMETRIC_DEVIATION_ESTIMATE",
            "calibrated": False,
            "certified": False,
            "metrological_grade": None,
            "measurement_note": "Numerical point-to-mesh estimate only; no calibration or certification.",
            "distance_kind": "EXACT_POINT_TO_TRIANGLE",
            "algorithm": "CUDA_CENTROID_BOUNDS_CKDTREE_TORCH_EXACT"
            if use_cuda
            else "CPU_CENTROID_BOUNDS_CKDTREE",
            "execution_backend": "cuda" if use_cuda else "cpu",
            "verified_bounds": True,
            "units": "mm_assumed",
            "sampling": "input_scan_points",
            "local_coordinate_origin_mm": local_origin.tolist(),
            "performance_profile": {
                "face_count": int(len(faces_np)),
                "query_point_count": int(n),
                "chunk_size": int(chunk_size),
                "candidate_face_limit_per_point": int(candidate_limit),
                "peak_candidate_faces_per_point": int(peak_candidate_faces),
                "gpu_pair_batch_limit": int(gpu_pair_batch_limit),
                "peak_candidate_pair_batch": int(peak_candidate_pair_batch),
                "exact_triangle_evaluations": int(exact_triangle_evaluations),
                "timings_seconds": {
                    "face_geometry": round(face_geometry_seconds, 6),
                    "spatial_index_build": round(spatial_index_seconds, 6),
                    "exact_queries": round(exact_query_seconds, 6),
                    "total": round(time.perf_counter() - total_started, 6),
                },
            },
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
            lines.append(
                f"{points[i, 0]:.4f} {points[i, 1]:.4f} {points[i, 2]:.4f} {int(colors_rgb[i, 0])} {int(colors_rgb[i, 1])} {int(colors_rgb[i, 2])}"
            )

        content = "\n".join(header + lines) + "\n"
        output_path.write_text(content, encoding="utf-8")
        return output_path
