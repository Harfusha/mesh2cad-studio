"""GPU-accelerated point cloud preprocessing, k-NN, normals, and curvature."""

from __future__ import annotations
import math
import numbers
import hashlib
import os
import threading
import weakref
from typing import Any, Optional, Tuple
import numpy as np
import torch
from .gpu_runtime import cuda_is_usable
from .world_transform import WorldTransform

MAX_PAIRWISE_DISTANCE_ELEMENTS = 8_388_608
# Two dense kNN result arrays (distances + int64 indices) already require
# 12–16 bytes per element. Bound output allocation before choosing an engine.
MAX_KNN_OUTPUT_ELEMENTS = 8_388_608
MAX_KDTREE_WORKERS = 32


def get_torch_device() -> torch.device:
    # Respect the same administrative CPU-only policy as the GPU scheduler.
    from .gpu_scheduler import GPUScheduler

    if GPUScheduler.is_cpu_forced() or GPUScheduler.task_backend() == "cpu":
        return torch.device("cpu")
    return torch.device("cuda" if cuda_is_usable(torch) else "cpu")


def gpu_pairwise_dist(
    x: torch.Tensor, y: torch.Tensor, chunk_cols: int = 2048
) -> torch.Tensor:
    """Euclidean distances without unstable squared-norm dot-product cancellation.

    The previous GEMM identity ||x||²+||y||²-2x·y could report *zero*
    for distinct points within a cloud (e.g. 1000.00 vs 1000.01 mm).
    This is not acceptable for nearest-neighbor geometry and metrology.
    Use PyTorch's direct Euclidean kernel, explicitly disabling its GEMM
    fast path; preserve bounded column tiling and the pairwise resource cap.
    """
    if x.ndim != 2 or y.ndim != 2 or x.shape[1] != y.shape[1]:
        raise ValueError("PAIRWISE_DISTANCE_SHAPE_INVALID")
    if x.device != y.device or x.dtype != y.dtype or not x.is_floating_point():
        raise ValueError("PAIRWISE_DISTANCE_TENSOR_MISMATCH")
    if type(chunk_cols) is not int or chunk_cols < 1:
        raise ValueError("PAIRWISE_DISTANCE_CHUNK_INVALID")
    if x.shape[0] * y.shape[0] > MAX_PAIRWISE_DISTANCE_ELEMENTS:
        raise ValueError("PAIRWISE_DISTANCE_RESOURCE_LIMIT")
    if not bool(torch.isfinite(x).all()) or not bool(torch.isfinite(y).all()):
        raise ValueError("PAIRWISE_DISTANCE_NONFINITE_INPUT")
    if x.shape[0] == 0 or y.shape[0] == 0:
        return torch.empty((x.shape[0], y.shape[0]), dtype=x.dtype, device=x.device)

    # A shared rebase limits the magnitude of intermediate subtractions,
    # while the direct kernel avoids catastrophic cancellation of norms.
    origin = x[0].clone()
    x_local = x - origin
    y_local = y - origin
    if y.shape[0] <= chunk_cols:
        return torch.cdist(
            x_local,
            y_local,
            p=2,
            compute_mode="donot_use_mm_for_euclid_dist",
        )
    dists = []
    for j in range(0, y.shape[0], chunk_cols):
        dists.append(
            torch.cdist(
                x_local,
                y_local[j : j + chunk_cols],
                p=2,
                compute_mode="donot_use_mm_for_euclid_dist",
            )
        )
    return torch.cat(dists, dim=1)


# Explicit opt-in: every cache lookup verifies a content SHA-256 fingerprint.
# CPU cKDTree data must be copied to an immutable snapshot, since PyTorch CPU
# .numpy() shares the tensor storage and tensor.data can bypass _version.
# Normal and auto kNN requests remain uncached.
_TREE_CACHE: dict[
    tuple[object, ...], tuple[Any, int, weakref.ReferenceType[torch.Tensor], int]
] = {}
_TREE_CACHE_LOCK = threading.RLock()
_TREE_CACHE_MAX_BYTES = 256 * 1024 * 1024


def clear_tree_cache() -> None:
    """Clear cached cKDTree references."""
    with _TREE_CACHE_LOCK:
        _TREE_CACHE.clear()


def gpu_knn(
    points: torch.Tensor,
    k: int,
    *,
    reference_points: Optional[torch.Tensor] = None,
    query_indices: Optional[torch.Tensor] = None,
    query_chunk_size: int = 2048,
    reference_chunk_size: int = 4096,
    algorithm: str = "auto",
    max_tiled_comparisons: int = 1,
    stats: Optional[dict[str, Any]] = None,
    use_tree_cache: bool = True,
) -> Tuple[torch.Tensor, torch.Tensor]:
    """Use cKDTree by default; tiled PyTorch search remains an explicit option."""
    if points.ndim != 2 or points.shape[1] != 3:
        raise ValueError("Points must be an N by 3 tensor")
    reference_points = points if reference_points is None else reference_points
    if reference_points.ndim != 2 or reference_points.shape[1] != 3:
        raise ValueError("Reference points must be an N by 3 tensor")
    if reference_points.device != points.device:
        raise ValueError("Query and reference points must use the same device")
    if (
        points.dtype not in (torch.float32, torch.float64)
        or reference_points.dtype != points.dtype
    ):
        # cKDTree internally converts to float64 whereas the tiled path
        # uses the input tensor dtype. Reject unsupported/mismatched precision
        # so algorithm selection cannot silently change metrology semantics.
        raise ValueError("KNN_POINT_DTYPE_MISMATCH")
    if type(k) is not int or k < 1 or k > len(reference_points):
        raise ValueError("k must be between 1 and the reference point count")
    # Refuse inherently unallocatable N×k requests *before* copying index
    # tensors or running an O(N) coordinate-to-reference mapping check.
    count = len(points)
    reference_count = len(reference_points)
    if count * k > MAX_KNN_OUTPUT_ELEMENTS:
        raise ValueError("KNN_OUTPUT_RESOURCE_LIMIT")
    if type(max_tiled_comparisons) is not int or max_tiled_comparisons < 1:
        raise ValueError("KNN_COMPARISON_BUDGET_INVALID")
    if (
        type(query_chunk_size) is not int
        or query_chunk_size < 1
        or type(reference_chunk_size) is not int
        or reference_chunk_size < 1
    ):
        raise ValueError("Nearest-neighbor chunk sizes must be positive")
    implicit_self_indices = query_indices is None and reference_points is points
    if implicit_self_indices:
        query_indices = torch.arange(len(points), device=points.device)
    if query_indices is not None and (
        not isinstance(query_indices, torch.Tensor)
        or query_indices.ndim != 1
        or len(query_indices) != len(points)
        or query_indices.device != points.device
        or query_indices.dtype not in (torch.int32, torch.int64)
        or (
            len(query_indices)
            and (
                query_indices.min() < 0 or query_indices.max() >= len(reference_points)
            )
        )
    ):
        raise ValueError("KNN_QUERY_INDICES_INVALID")
    if query_indices is not None:
        # Caller-owned index tensors can be changed through .data after
        # validation. Freeze the identity map for the entire operation.
        query_indices = query_indices.detach().clone()
        if len(query_indices) and (
            query_indices.min() < 0 or query_indices.max() >= len(reference_points)
        ):
            raise ValueError("KNN_QUERY_INDICES_INVALID")
    if query_indices is not None and not implicit_self_indices:
        # An arbitrary in-range index must not silently force distance zero:
        # both the tiled and cKDTree paths must prove the claimed self-map.
        # Check by chunks to avoid allocating a full point-cloud gather.
        for start in range(0, len(points), query_chunk_size):
            stop = min(start + query_chunk_size, len(points))
            referenced = reference_points.index_select(
                0, query_indices[start:stop].to(torch.long)
            )
            if not torch.equal(points[start:stop], referenced):
                raise ValueError("KNN_QUERY_INDICES_COORDINATE_MISMATCH")

    if algorithm not in ("auto", "kdtree", "kdtree_cached", "tiled", "exact_tiled"):
        raise ValueError("UNSUPPORTED_KNN_ALGORITHM")
    # shortcut: keep auto off tiled search until matched benchmarks show a win on target hardware.
    use_kdtree = algorithm in ("kdtree", "kdtree_cached") or (
        algorithm == "auto" and (count * reference_count > max_tiled_comparisons)
    )
    # Never cache mutable inputs implicitly, even if use_tree_cache=True.
    cache_enabled = use_tree_cache and algorithm == "kdtree_cached"
    is_cuda = points.is_cuda
    device_to_host_bytes = 0
    host_to_device_bytes = 0

    if use_kdtree:
        from scipy.spatial import cKDTree  # type: ignore[import-untyped]

        try:
            requested_workers = int(os.environ.get("OMP_NUM_THREADS", "1"))
        except ValueError:
            requested_workers = 1
        workers = min(MAX_KDTREE_WORKERS, max(1, requested_workers))

        if is_cuda:
            device_to_host_bytes += points.element_size() * points.numel()
            pts_np = points.detach().cpu().numpy()
        else:
            pts_np = points.detach().numpy()

        # PyTorch CPU .numpy() aliases mutable tensor storage. Freeze *query*
        # coordinates as well as reference coordinates: a caller can otherwise
        # mutate a query after the self-index check but before cKDTree.query.
        # The tree may then return an index for another location while the
        # identity override incorrectly assigns a distance of zero.
        pts_np = np.array(pts_np, order="C", copy=True)
        if not np.isfinite(pts_np).all():
            raise ValueError("KNN_NONFINITE_QUERY_POINTS")
        ref_id = id(reference_points)
        ref_ptr = reference_points.data_ptr()
        ref_np = None
        source_snapshot = None
        content_sha256 = None
        if cache_enabled:
            # It is essential to hash actual values, not just tensor._version:
            # mutable .data and shared-storage aliases can evade versioning.
            if reference_points is points:
                ref_np = pts_np
            elif is_cuda:
                device_to_host_bytes += (
                    reference_points.element_size() * reference_points.numel()
                )
                ref_np = reference_points.detach().cpu().numpy()
            else:
                ref_np = reference_points.detach().numpy()
            # Snapshot BEFORE hashing. Otherwise a concurrent mutation after
            # SHA-256 but before cKDTree(copy_data=True) can store a tree for
            # different point coordinates under the old content hash.
            source_snapshot = np.array(ref_np, order="C", copy=True)
            if not np.isfinite(source_snapshot).all():
                raise ValueError("KNN_NONFINITE_REFERENCE_POINTS")
            content_sha256 = hashlib.sha256(source_snapshot.tobytes()).digest()
            if reference_points is points:
                # Self-kNN must query exactly the same frozen points that
                # backed the content hash and the tree, even if an external
                # writer mutates the source tensor immediately afterward.
                pts_np = source_snapshot
        cache_key = (
            ref_id,
            ref_ptr,
            reference_count,
            tuple(reference_points.shape),
            str(reference_points.dtype),
            str(reference_points.device),
            int(reference_points._version),
            content_sha256,
        )

        tree: Any = None
        cache_hit = False
        with _TREE_CACHE_LOCK:
            cached = _TREE_CACHE.get(cache_key) if cache_enabled else None
        if cached is not None and cached[2]() is reference_points:
            tree = cached[0]
            cache_hit = True
        else:
            if ref_np is None:
                if reference_points is points:
                    ref_np = pts_np
                elif is_cuda:
                    device_to_host_bytes += (
                        reference_points.element_size() * reference_points.numel()
                    )
                    ref_np = reference_points.detach().cpu().numpy()
                else:
                    ref_np = reference_points.detach().numpy()
                if not np.isfinite(ref_np).all():
                    raise ValueError("KNN_NONFINITE_REFERENCE_POINTS")
            # Cached entries own a private frozen snapshot, and the hash is
            # computed from those *same bytes*. Never hash a live tensor and
            # then build the tree from a later, independently read version.
            # Non-cached queries still force a copy of external tensor data.
            if source_snapshot is not None:
                tree = cKDTree(source_snapshot, copy_data=False)
            else:
                tree = cKDTree(
                    np.ascontiguousarray(ref_np),
                    copy_data=reference_points is not points,
                )
            if cache_enabled:
                # The cache map is shared by concurrent reconstruction threads.
                # Construction happens outside the lock; only container
                # mutation and accounting are serialized.
                with _TREE_CACHE_LOCK:
                    for key, value in list(_TREE_CACHE.items()):
                        if key[0] == ref_id or value[2]() is None:
                            _TREE_CACHE.pop(key, None)
                    memory_bytes = int(tree.data.nbytes * 3 + reference_count * 64)
                    if memory_bytes <= _TREE_CACHE_MAX_BYTES:
                        _TREE_CACHE[cache_key] = (
                            tree,
                            reference_count,
                            weakref.ref(reference_points),
                            memory_bytes,
                        )
                    while (
                        len(_TREE_CACHE) > 8
                        or sum(value[3] for value in _TREE_CACHE.values())
                        > _TREE_CACHE_MAX_BYTES
                    ):
                        _TREE_CACHE.pop(next(iter(_TREE_CACHE)))

        query_k = min(k + 1, reference_count)
        query_chunk = max(1, MAX_KNN_OUTPUT_ELEMENTS // query_k)
        dists_np = np.empty((count, k), dtype=np.float64)
        idxs_np = np.empty((count, k), dtype=np.int64)
        for query_start in range(0, count, query_chunk):
            query_stop = min(query_start + query_chunk, count)
            queries_np = pts_np[query_start:query_stop]
            chunk_dists, chunk_idxs = tree.query(
                queries_np, k=query_k, workers=workers
            )
            if query_k == 1:
                chunk_dists = chunk_dists[:, None]
                chunk_idxs = chunk_idxs[:, None]
            tie_rows = np.zeros(len(queries_np), dtype=bool)
            if k > 1:
                tie_rows |= np.any(
                    chunk_dists[:, 1:k] == chunk_dists[:, : k - 1], axis=1
                )
            boundary_ties = np.zeros(len(queries_np), dtype=bool)
            if query_k > k:
                boundary_ties = chunk_dists[:, k - 1] == chunk_dists[:, k]
                tie_rows |= boundary_ties
            dists_np[query_start:query_stop] = chunk_dists[:, :k]
            idxs_np[query_start:query_stop] = chunk_idxs[:, :k]
            for row in np.flatnonzero(tie_rows):
                candidate_indices = chunk_idxs[row, :k]
                candidate_distances = chunk_dists[row, :k]
                if query_k > k and boundary_ties[row]:
                    radius = np.nextafter(chunk_dists[row, k - 1], np.inf)
                    # shortcut: dense ties use O(reference_count) per row; stream if production hits memory pressure.
                    candidate_indices = np.asarray(
                        tree.query_ball_point(
                            queries_np[row], radius, workers=workers
                        ),
                        dtype=np.int64,
                    )
                    candidate_indices = np.union1d(
                        candidate_indices, chunk_idxs[row, :query_k]
                    )
                    candidate_distances = np.linalg.norm(
                        tree.data[candidate_indices] - queries_np[row], axis=1
                    )
                order = np.lexsort((candidate_indices, candidate_distances))[:k]
                output_row = query_start + row
                dists_np[output_row] = candidate_distances[order]
                idxs_np[output_row] = candidate_indices[order]
        if query_indices is not None and count:
            # The preflight torch.equal check can race a tensor write when
            # reference and query arrays are separate. The authoritative
            # coordinate check must use the *actual frozen KDTree coordinates*
            # and the *frozen query coordinates* used for this operation.
            frozen_indices = query_indices.detach().cpu().numpy()
            if not np.array_equal(pts_np, tree.data[frozen_indices]):
                raise ValueError("KNN_QUERY_INDICES_COORDINATE_MISMATCH")
            # cKDTree may choose another identical-coordinate vertex when
            # duplicate scan points tie at distance zero. With an explicit
            # validated self-map, identity must take priority (even for k=1).
            self_ref = query_indices.detach().cpu().numpy()
            matches = idxs_np == self_ref[:, None]
            matched_position = np.argmax(matches, axis=1)
            matched_position[~np.any(matches, axis=1)] = k - 1
            rows = np.arange(count)
            dists_np = np.array(dists_np, copy=True)
            idxs_np = np.array(idxs_np, copy=True)
            dists_np[rows, matched_position] = 0.0
            idxs_np[rows, matched_position] = self_ref
            rank = np.broadcast_to(np.arange(k, dtype=np.int64), (count, k)).copy()
            rank[rows, matched_position] = -1
            order = np.argsort(rank, axis=1, kind="stable")
            dists_np = np.take_along_axis(dists_np, order, axis=1)
            idxs_np = np.take_along_axis(idxs_np, order, axis=1)
        dtype = torch.float32 if points.dtype == torch.float32 else torch.float64
        out_dists = torch.from_numpy(dists_np).to(dtype=dtype, device=points.device)
        out_idxs = torch.from_numpy(idxs_np).to(dtype=torch.long, device=points.device)

        if is_cuda:
            host_to_device_bytes += dists_np.nbytes + idxs_np.nbytes

        if stats is not None:
            stats["algorithm_used"] = "kdtree_cached" if cache_hit else "kdtree_built"
            stats["execution_device"] = "cpu"
            stats["cache_hit"] = cache_hit
            stats["device_to_host_bytes"] = device_to_host_bytes
            stats["host_to_device_bytes"] = host_to_device_bytes
            stats["exact_matches_verified"] = True
            stats["verified_against_oracle"] = False
            with _TREE_CACHE_LOCK:
                stats["tree_cache_bytes_estimated"] = sum(
                    value[3] for value in _TREE_CACHE.values()
                )
            stats["cache_validation"] = (
                "CONTENT_SHA256" if cache_enabled else "DISABLED"
            )

        return out_dists, out_idxs

    if stats is not None:
        stats["algorithm_used"] = "gpu_tiled"
        stats["execution_device"] = points.device.type
        stats["cache_hit"] = False
        stats["device_to_host_bytes"] = 0
        stats["host_to_device_bytes"] = 0
        stats["exact_matches_verified"] = True

    distances = torch.empty((count, k), dtype=points.dtype, device=points.device)
    indices = torch.empty((count, k), dtype=torch.long, device=points.device)

    # Independently caller-chosen positive tile dimensions can multiply to
    # more than the pairwise-distance cap (e.g. 4,096×4,096). Adapt the two
    # steps to the cap rather than failing in the inner distance kernel.
    # The final output itself has a separate N×k resource ceiling above.
    effective_query_chunk = min(
        query_chunk_size, max(1, count), MAX_PAIRWISE_DISTANCE_ELEMENTS
    )
    effective_reference_chunk = min(
        reference_chunk_size,
        max(1, MAX_PAIRWISE_DISTANCE_ELEMENTS // effective_query_chunk),
    )
    if stats is not None:
        stats["effective_query_chunk_size"] = effective_query_chunk
        stats["effective_reference_chunk_size"] = effective_reference_chunk

    for query_start in range(0, count, effective_query_chunk):
        query = points[query_start : query_start + effective_query_chunk]
        best_distances = torch.empty(
            (len(query), 0), dtype=points.dtype, device=points.device
        )
        best_indices = torch.empty(
            (len(query), 0), dtype=torch.long, device=points.device
        )

        query_end = min(query_start + len(query), count)
        self_indices = (
            query_indices[query_start:query_end] if query_indices is not None else None
        )
        for reference_start in range(0, reference_count, effective_reference_chunk):
            reference_end = min(
                reference_start + effective_reference_chunk, reference_count
            )
            reference = reference_points[reference_start:reference_end]
            tile_distances = gpu_pairwise_dist(query, reference)
            if self_indices is not None:
                reference_indices = torch.arange(
                    reference_start,
                    reference_end,
                    dtype=torch.long,
                    device=points.device,
                )
                is_self = self_indices[:, None] == reference_indices[None, :]
                tile_distances = torch.where(is_self, 0.0, tile_distances)
            tile_indices = torch.arange(
                reference_start, reference_end, dtype=torch.long, device=points.device
            ).expand(len(query), -1)

            torch_candidate_distances = torch.cat(
                (best_distances, tile_distances), dim=1
            )
            torch_candidate_indices = torch.cat((best_indices, tile_indices), dim=1)
            keep = min(k, torch_candidate_distances.shape[1])
            if self_indices is not None:
                # When a scan has >k exact duplicate coordinates, topk can
                # discard the requested self index before its reference tile
                # is visited. Rank a *validated* self-map ahead of zero-distance
                # ties, but return actual nonnegative Euclidean distances.
                self_mask = torch_candidate_indices == self_indices[:, None]
                ranking_distances = torch.where(
                    self_mask, -torch.inf, torch_candidate_distances
                )
            else:
                ranking_distances = torch_candidate_distances
            ordered_count = min(keep + 1, torch_candidate_distances.shape[1])
            ordered_values, ordered_indices = torch.topk(
                ranking_distances, ordered_count, dim=1, largest=False, sorted=True
            )
            torch_order = ordered_indices[:, :keep].clone()
            torch_tie_rows = torch.zeros(
                len(query), dtype=torch.bool, device=points.device
            )
            if keep > 1:
                torch_tie_rows |= torch.any(
                    ordered_values[:, 1:keep] == ordered_values[:, : keep - 1], dim=1
                )
            if ordered_count > keep:
                torch_tie_rows |= ordered_values[:, keep - 1] == ordered_values[:, keep]
            tied_indices = torch_candidate_indices[torch_tie_rows]
            by_index = torch.argsort(tied_indices, dim=1, stable=True)
            tied_distances = torch.gather(ranking_distances[torch_tie_rows], 1, by_index)
            by_distance = torch.argsort(tied_distances, dim=1, stable=True)[:, :keep]
            torch_order[torch_tie_rows] = torch.gather(by_index, 1, by_distance)
            best_distances = torch.gather(torch_candidate_distances, 1, torch_order)
            best_indices = torch.gather(torch_candidate_indices, 1, torch_order)

        distances[query_start:query_end] = best_distances
        indices[query_start:query_end] = best_indices

    return distances, indices


class GPUPointCloud:
    def __init__(
        self,
        points: np.ndarray | torch.Tensor,
        device: Optional[torch.device] = None,
        *,
        origin_mm: Optional[np.ndarray] = None,
        local_coordinates: bool = False,
    ):
        if device is None:
            self.device = get_torch_device()
        else:
            self.device = device

        if isinstance(points, np.ndarray):
            world_points = np.asarray(points, dtype=np.float64)
            if (
                world_points.ndim != 2
                or world_points.shape[1] != 3
                or not np.isfinite(world_points).all()
            ):
                raise ValueError("POINT_CLOUD_COORDINATES_INVALID")
            if local_coordinates:
                if origin_mm is None:
                    raise ValueError("LOCAL_POINT_CLOUD_ORIGIN_REQUIRED")
                self.world_transform = WorldTransform(origin_mm)
                local_points = world_points
            else:
                self.world_transform = WorldTransform(
                    world_points.mean(axis=0, dtype=np.float64)
                )
                local_points = self.world_transform.to_local(world_points)
            self.points = torch.from_numpy(local_points.astype(np.float32)).to(
                self.device
            )
        else:
            source = points.detach().to(device="cpu", dtype=torch.float64).numpy()
            if (
                source.ndim != 2
                or source.shape[1] != 3
                or not np.isfinite(source).all()
            ):
                raise ValueError("POINT_CLOUD_COORDINATES_INVALID")
            if local_coordinates:
                if origin_mm is None:
                    raise ValueError("LOCAL_POINT_CLOUD_ORIGIN_REQUIRED")
                self.world_transform = WorldTransform(origin_mm)
                local_points = source
            else:
                self.world_transform = WorldTransform(
                    source.mean(axis=0, dtype=np.float64)
                )
                local_points = self.world_transform.to_local(source)
            self.points = torch.as_tensor(
                local_points.astype(np.float32), device=self.device
            )

        max_local_coordinate = (
            float(np.max(np.abs(local_points))) if len(local_points) else 0.0
        )
        float32_ulp_mm = (
            float(np.spacing(np.float32(max_local_coordinate)))
            if max_local_coordinate
            else 0.0
        )
        self.max_coordinate_precision_loss_mm = float32_ulp_mm * np.sqrt(3.0) / 2.0

        self.normals: Optional[torch.Tensor] = None
        self.curvatures: Optional[torch.Tensor] = None
        self.normal_orientation: Optional[str] = None
        self.normal_orientation_uncertainty: Optional[str] = None
        self.normal_orientation_confidence: Optional[torch.Tensor] = None

    def __len__(self) -> int:
        return len(self.points)

    def cpu_points(self) -> np.ndarray:
        local = self.points.detach().cpu().numpy().astype(np.float64)
        return self.world_transform.to_world(local)

    def to_world_primitives(self, primitives: Any) -> Any:
        """Restore world-space positions after fitting the local float32 cloud."""
        position_keys = {"center", "centroid", "origin", "point", "apex"}

        def translate(value: Any) -> Any:
            if isinstance(value, list):
                return [translate(item) for item in value]
            if isinstance(value, tuple):
                return tuple(translate(item) for item in value)
            if not isinstance(value, dict):
                return value
            result = {key: translate(item) for key, item in value.items()}
            for key in position_keys:
                vector = result.get(key)
                if isinstance(vector, (list, tuple)) and len(vector) == 3:
                    result[key] = (
                        np.asarray(vector, dtype=np.float64) + self.world_transform.origin_mm
                    ).tolist()
            normal = result.get("normal")
            if (
                "offset_d" in result
                and isinstance(normal, (list, tuple))
                and len(normal) == 3
            ):
                result["offset_d"] = float(
                    result["offset_d"] - np.dot(normal, self.world_transform.origin_mm)
                )
            bounds = result.get("bounds")
            if isinstance(bounds, dict):
                for key in ("min", "max"):
                    vector = bounds.get(key)
                    if isinstance(vector, (list, tuple)) and len(vector) == 3:
                        bounds[key] = (
                            np.asarray(vector, dtype=np.float64) + self.world_transform.origin_mm
                        ).tolist()
            return result

        return translate(primitives)

    def cpu_normals(self) -> Optional[np.ndarray]:
        if self.normals is None:
            return None
        return self.normals.detach().cpu().numpy()

    def cpu_curvatures(self) -> Optional[np.ndarray]:
        if self.curvatures is None:
            return None
        return self.curvatures.detach().cpu().numpy()

    def filter_statistical_outliers(
        self,
        nb_neighbors: int = 20,
        std_ratio: float = 2.0,
        chunk_size: int = 4096,
        protected_mask: Optional[torch.Tensor] = None,
    ) -> "GPUPointCloud":
        """Statistical outlier removal accelerated on GPU."""
        try:
            valid_std_ratio = (
                not isinstance(std_ratio, bool)
                and isinstance(std_ratio, numbers.Real)
                and math.isfinite(std_ratio)
                and std_ratio >= 0
            )
        except (OverflowError, TypeError, ValueError):
            valid_std_ratio = False
        if (
            isinstance(nb_neighbors, bool)
            or not isinstance(nb_neighbors, numbers.Integral)
            or nb_neighbors < 1
            or not valid_std_ratio
            or isinstance(chunk_size, bool)
            or not isinstance(chunk_size, numbers.Integral)
            or chunk_size < 1
        ):
            raise ValueError("OUTLIER_FILTER_PARAMETERS_INVALID")
        n = len(self.points)
        protected = None
        if protected_mask is not None:
            try:
                protected = torch.as_tensor(protected_mask, device=self.device)
            except (TypeError, ValueError, RuntimeError) as exc:
                raise ValueError("OUTLIER_FILTER_PROTECTED_MASK_INVALID") from exc
            if (
                protected.dtype != torch.bool
                or protected.ndim != 1
                or len(protected) != n
            ):
                raise ValueError("OUTLIER_FILTER_PROTECTED_MASK_INVALID")
        if n <= nb_neighbors:
            return self

        k = min(nb_neighbors + 1, n)
        mean_dists = torch.empty(n, dtype=torch.float32, device=self.device)

        for i in range(0, n, chunk_size):
            chunk = self.points[i : i + chunk_size]
            topk_dists, _ = gpu_knn(
                chunk,
                k,
                reference_points=self.points,
                query_indices=torch.arange(i, i + len(chunk), device=self.device),
                query_chunk_size=len(chunk),
                reference_chunk_size=min(4096, n),
                algorithm="kdtree_cached" if n > chunk_size else "auto",
            )
            # Exclude self distance (index 0)
            mean_dists[i : i + chunk_size] = topk_dists[:, 1:].mean(dim=1)

        mu = mean_dists.mean()
        sigma = mean_dists.std()
        threshold = mu + std_ratio * sigma
        mask = mean_dists <= threshold
        if protected is not None:
            mask |= protected

        filtered = GPUPointCloud(
            self.points[mask],
            device=self.device,
            origin_mm=self.world_transform.origin_mm,
            local_coordinates=True,
        )
        return filtered

    def estimate_normals(
        self,
        k_neighbors: int = 30,
        chunk_size: int = 2048,
        viewpoint: Optional[Tuple[float, float, float]] = None,
    ) -> Tuple[torch.Tensor, torch.Tensor]:
        """Estimate normals; orient from a known viewpoint or consistently by neighbors."""
        n = len(self.points)
        k = min(k_neighbors, n)
        if n < 3 or k < 3 or chunk_size < 1:
            raise ValueError("NORMAL_ESTIMATION_INPUT_INVALID")
        vp = None
        if viewpoint is not None:
            vp_np = np.asarray(viewpoint, dtype=np.float64)
            if vp_np.shape != (3,) or not np.isfinite(vp_np).all():
                raise ValueError("VIEWPOINT_INVALID")
            vp = torch.as_tensor(
                self.world_transform.to_local(vp_np),
                dtype=torch.float32,
                device=self.device,
            )
        normals = torch.empty((n, 3), dtype=torch.float32, device=self.device)
        curvatures = torch.empty(n, dtype=torch.float32, device=self.device)
        graph_neighbor_count = min(8, max(0, k - 1)) if vp is None else 0
        graph_neighbors = (
            np.empty((n, graph_neighbor_count), dtype=np.int32)
            if graph_neighbor_count
            else None
        )

        for i in range(0, n, chunk_size):
            chunk = self.points[i : i + chunk_size]
            _, idx = gpu_knn(
                chunk,
                k,
                reference_points=self.points,
                query_indices=torch.arange(i, i + len(chunk), device=self.device),
                query_chunk_size=len(chunk),
                reference_chunk_size=min(4096, n),
                algorithm="kdtree_cached" if n > chunk_size else "auto",
            )  # [chunk_len, k]

            # Gather neighbors: [chunk_len, k, 3]
            neighbors = self.points[idx]
            centroids = neighbors.mean(dim=1, keepdim=True)  # [chunk_len, 1, 3]
            shifted = neighbors - centroids  # [chunk_len, k, 3]

            # Batch covariance: [chunk_len, 3, 3]
            cov = torch.bmm(shifted.transpose(1, 2), shifted) / max(1, k - 1)

            # Eigen-decomposition on GPU
            evals, evecs = torch.linalg.eigh(
                cov
            )  # evals ascending: evals[:, 0] is smallest

            # Smallest eigenvector is normal
            norm = evecs[:, :, 0]  # [chunk_len, 3]

            if vp is not None:
                p_to_vp = vp - chunk
                dot = (norm * p_to_vp).sum(dim=1, keepdim=True)
                norm = torch.where(dot < 0, -norm, norm)
            elif graph_neighbors is not None:
                graph_neighbors[i : i + len(chunk)] = (
                    idx[:, 1 : graph_neighbor_count + 1]
                    .detach()
                    .cpu()
                    .numpy()
                    .astype(np.int32)
                )

            # Curvature = lambda_0 / sum(lambda)
            total_eval = evals.sum(dim=1).clamp(min=1e-8)
            curv = (evals[:, 0] / total_eval).clamp(min=0.0, max=1.0)

            normals[i : i + chunk_size] = norm
            curvatures[i : i + chunk_size] = curv

        self.normals = normals
        self.curvatures = curvatures
        if vp is not None:
            rays = vp.unsqueeze(0) - self.points
            ray_lengths = torch.linalg.vector_norm(rays, dim=1).clamp(min=1e-8)
            self.normal_orientation = "VIEWPOINT_ORIENTED"
            self.normal_orientation_uncertainty = (
                "VIEWPOINT_CALIBRATION_UNVERIFIED; PER_POINT_ALIGNMENT_RECORDED"
            )
            self.normal_orientation_confidence = (
                torch.abs((normals * rays).sum(dim=1)) / ray_lengths
            )
            self.normal_orientation_confidence.clamp_(0.0, 1.0)
        else:
            oriented = normals.detach().cpu().numpy().astype(np.float64, copy=True)
            visited = np.zeros(n, dtype=bool)

            def canonicalize(index: int) -> None:
                axis = int(np.argmax(np.abs(oriented[index])))
                if oriented[index, axis] < 0:
                    oriented[index] *= -1.0

            if graph_neighbors is not None:
                for root in range(n):
                    if visited[root]:
                        continue
                    canonicalize(root)
                    visited[root] = True
                    pending = [root]
                    while pending:
                        current = pending.pop()
                        for neighbor in graph_neighbors[current]:
                            neighbor = int(neighbor)
                            if neighbor < 0 or neighbor >= n or visited[neighbor]:
                                continue
                            alignment = float(
                                np.dot(oriented[current], oriented[neighbor])
                            )
                            if alignment < 0:
                                oriented[neighbor] *= -1.0
                            elif abs(alignment) <= 1e-8:
                                canonicalize(neighbor)
                            visited[neighbor] = True
                            pending.append(neighbor)

            self.normals = torch.as_tensor(
                oriented, dtype=torch.float32, device=self.device
            )
            self.normal_orientation = (
                "NEIGHBOR_CONSISTENT_UNORIENTED"
                if graph_neighbors is not None
                else "CANONICAL_SIGN_ONLY_UNCERTAIN"
            )
            self.normal_orientation_uncertainty = "GLOBAL_SIGN_UNRESOLVED"
            confidence = np.zeros(n, dtype=np.float32)
            if graph_neighbors is not None:
                for index, adjacent in enumerate(graph_neighbors):
                    adjacent = adjacent[(adjacent >= 0) & (adjacent < n)]
                    if len(adjacent):
                        agreement = oriented[adjacent] @ oriented[index]
                        confidence[index] = float(np.clip(agreement, 0.0, 1.0).mean())
            self.normal_orientation_confidence = torch.as_tensor(
                confidence, device=self.device
            )
        return self.normals, curvatures

    def voxel_downsample(self, voxel_size: float) -> "GPUPointCloud":
        """Voxel grid downsampling on GPU."""
        try:
            valid_voxel_size = (
                not isinstance(voxel_size, bool)
                and isinstance(voxel_size, numbers.Real)
                and math.isfinite(voxel_size)
                and voxel_size >= 0
            )
        except (OverflowError, TypeError, ValueError):
            valid_voxel_size = False
        if not valid_voxel_size:
            raise ValueError("VOXEL_SIZE_INVALID")
        if voxel_size == 0:
            return self
        scaled = torch.floor(self.points / voxel_size).to(torch.int64)
        # Unique integer coordinates
        unique_coords, inverse_indices = torch.unique(
            scaled, dim=0, return_inverse=True
        )
        # Fast centroid computation per voxel
        voxel_counts = (
            torch.bincount(inverse_indices, minlength=len(unique_coords))
            .clamp(min=1)
            .unsqueeze(1)
        )
        downsampled = torch.zeros(
            (len(unique_coords), 3), dtype=torch.float32, device=self.device
        )
        downsampled.scatter_add_(
            0, inverse_indices.unsqueeze(1).expand(-1, 3), self.points
        )
        downsampled = downsampled / voxel_counts

        res = GPUPointCloud(
            downsampled,
            device=self.device,
            origin_mm=self.world_transform.origin_mm,
            local_coordinates=True,
        )
        return res

    def adaptive_curvature_downsample(
        self,
        base_voxel_size: float,
        *,
        curvature_threshold: float = 0.04,
        coarse_factor: float = 2.5,
        k_neighbors: int = 15,
    ) -> GPUPointCloud:
        """Downsample with fine resolution in high-curvature feature regions and coarse resolution on flats."""
        if len(self.points) < k_neighbors + 1:
            return self

        # 1. Compute k-NN for curvature estimation
        k = min(k_neighbors, len(self.points) - 1)
        _, nn_idx = gpu_knn(self.points, k, reference_points=self.points)

        # 2. Compute local neighborhood covariance for each point
        nn_points = self.points[nn_idx]
        centroids = torch.mean(nn_points, dim=1, keepdim=True)
        centered = nn_points - centroids
        cov = torch.bmm(centered.transpose(1, 2), centered) / float(k)
        evals = torch.linalg.eigvalsh(cov)
        evals = torch.clamp(evals, min=0.0)
        sum_evals = torch.sum(evals, dim=1).clamp(min=1e-12)
        curvature = evals[:, 0] / sum_evals

        # 3. Partition into features (high curvature) and planar (low curvature)
        high_mask = curvature >= curvature_threshold
        low_mask = ~high_mask

        # 4. Downsample each partition
        fine_cloud = self.points[high_mask]
        coarse_cloud = self.points[low_mask]

        out_points = []
        if len(fine_cloud) > 0:
            pc_fine = GPUPointCloud(
                fine_cloud,
                device=self.device,
                origin_mm=self.world_transform.origin_mm,
                local_coordinates=True,
            )
            out_points.append(pc_fine.voxel_downsample(base_voxel_size).points)

        if len(coarse_cloud) > 0:
            pc_coarse = GPUPointCloud(
                coarse_cloud,
                device=self.device,
                origin_mm=self.world_transform.origin_mm,
                local_coordinates=True,
            )
            out_points.append(
                pc_coarse.voxel_downsample(base_voxel_size * coarse_factor).points
            )

        if out_points:
            combined = torch.cat(out_points, dim=0)
        else:
            combined = self.points

        return GPUPointCloud(
            combined,
            device=self.device,
            origin_mm=self.world_transform.origin_mm,
            local_coordinates=True,
        )
