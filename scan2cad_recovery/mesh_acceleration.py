"""Optional native and GPU acceleration for topology-preserving mesh operations."""

from __future__ import annotations

import logging
import math
from typing import Any

import numpy as np
from .gpu_runtime import cuda_is_usable
from .rust_geometry import voxel_cluster_labels_rust

logger = logging.getLogger(__name__)

GPU_MESH_DEDUP_MIN_VERTICES = 500_000
GPU_MESH_CLUSTER_MIN_FACES = 500_000


def prefer_gpu_mesh_deduplication(
    vertices: np.ndarray,
    *,
    min_gpu_vertices: int = GPU_MESH_DEDUP_MIN_VERTICES,
    sample_size: int = 250_000,
    max_unique_sample_ratio: float = 0.99,
) -> bool:
    """Auto-select CUDA for large duplicate-heavy meshes when available."""
    points = np.asarray(vertices)
    if len(points) < min_gpu_vertices or points.ndim != 2 or points.shape[1] != 3:
        return False

    try:
        import torch

        if not cuda_is_usable(torch):
            return False
    except Exception:
        return False

    sample_count = min(len(points), sample_size)
    sample_indices = np.random.default_rng(0).choice(
        len(points), size=sample_count, replace=False
    )
    unique_sample_ratio = len(np.unique(points[sample_indices], axis=0)) / sample_count
    return unique_sample_ratio < max_unique_sample_ratio


def compact_referenced_vertices(
    vertices: np.ndarray,
    faces: np.ndarray,
    *,
    all_vertices_referenced: bool = False,
) -> tuple[np.ndarray, np.ndarray]:
    """Drop orphan vertices unless caller proves every vertex appears in a face."""
    points = np.asarray(vertices)
    indices = np.asarray(faces)
    if all_vertices_referenced:
        return points, indices

    # Dense scans commonly reference every vertex. Avoid sorting millions of
    # face indices just to rediscover that; bincount gives an exact linear check.
    if (
        indices.size
        and np.issubdtype(indices.dtype, np.integer)
        and indices.min() >= 0
        and indices.max() < len(points)
    ):
        reference_counts = np.bincount(indices.reshape(-1), minlength=len(points))
        if reference_counts.size == len(points) and np.all(reference_counts):
            return points, indices

    used, inverse = np.unique(indices, return_inverse=True)
    return points[used], inverse.reshape(indices.shape)


def deduplicate_vertices(
    vertices: np.ndarray,
    *,
    prefer_gpu: bool = True,
    min_gpu_vertices: int = 250_000,
) -> tuple[np.ndarray, np.ndarray, str]:
    """Return sorted unique vertices and remap, without changing coordinate precision."""
    points = np.asarray(vertices)
    if points.ndim != 2 or points.shape[1] != 3:
        raise ValueError("Mesh vertices must be an N by 3 array")
    if not np.issubdtype(points.dtype, np.number) or not np.isfinite(points).all():
        raise ValueError("Mesh vertices must be finite numeric coordinates")
    if min_gpu_vertices < 0:
        raise ValueError("min_gpu_vertices must not be negative")

    if prefer_gpu and len(points) >= min_gpu_vertices:
        try:
            import torch

            if cuda_is_usable(torch):
                source = torch.from_numpy(np.ascontiguousarray(points)).to("cuda")
                unique, inverse = torch.unique(
                    source, dim=0, sorted=True, return_inverse=True
                )
                torch.cuda.synchronize()
                return unique.cpu().numpy(), inverse.cpu().numpy(), "cuda"
        except Exception as exc:
            # CUDA, driver, or allocation failures retain the established CPU path.
            logger.warning(
                "CUDA vertex deduplication failed; using CPU fallback: %s", exc
            )

    unique, inverse = np.unique(points, axis=0, return_inverse=True)
    return unique, inverse, "cpu"


def deduplicate_mesh(
    vertices: np.ndarray,
    faces: np.ndarray,
    *,
    prefer_gpu: bool = False,
    min_gpu_vertices: int = 250_000,
    prefer_pymeshlab: bool = True,
    min_pymeshlab_vertices: int = 250_000,
) -> tuple[np.ndarray, np.ndarray, str]:
    """Merge exact duplicate vertices in a mesh without building a point remap."""
    points = np.asarray(vertices)
    triangles = np.asarray(faces)
    if points.ndim != 2 or points.shape[1] != 3:
        raise ValueError("Mesh vertices must be an N by 3 array")
    if not np.issubdtype(points.dtype, np.number) or not np.isfinite(points).all():
        raise ValueError("Mesh vertices must be finite numeric coordinates")
    if (
        triangles.ndim != 2
        or triangles.shape[1] != 3
        or not np.issubdtype(triangles.dtype, np.integer)
    ):
        raise ValueError("Mesh faces must be an integer M by 3 array")
    if len(triangles) == 0:
        raise ValueError("Mesh faces must not be empty")
    if triangles.min() < 0 or triangles.max() >= len(points):
        raise ValueError("Mesh faces reference a missing vertex")
    if min_gpu_vertices < 0:
        raise ValueError("min_gpu_vertices must not be negative")
    if min_pymeshlab_vertices < 0:
        raise ValueError("min_pymeshlab_vertices must not be negative")

    # Use CUDA only for large, duplicate-heavy meshes. Low-duplication meshes
    # stay on the CPU; allocation or driver failures retain the CPU fallback.
    if prefer_gpu and len(points) >= min_gpu_vertices:
        try:
            import torch

            if cuda_is_usable(torch):
                unique, inverse, backend = deduplicate_vertices(
                    points, prefer_gpu=True, min_gpu_vertices=min_gpu_vertices
                )
                if backend == "cuda":
                    return unique, inverse[triangles], backend
        except Exception as exc:
            logger.warning(
                "CUDA mesh deduplication failed; using CPU fallback: %s", exc
            )

    if (
        prefer_pymeshlab
        and len(points) >= min_pymeshlab_vertices
        and len(points) <= np.iinfo(np.int32).max
    ):
        try:
            import pymeshlab  # type: ignore[import-untyped]

            mesh_set = pymeshlab.MeshSet()
            mesh_set.add_mesh(
                pymeshlab.Mesh(
                    vertex_matrix=np.ascontiguousarray(points),
                    face_matrix=np.ascontiguousarray(triangles, dtype=np.int32),
                ),
                "scan2cad_input",
            )
            mesh_set.meshing_remove_duplicate_vertices()
            reduced = mesh_set.current_mesh()
            reduced_vertices = np.asarray(reduced.vertex_matrix(), dtype=points.dtype)
            reduced_faces = np.asarray(reduced.face_matrix(), dtype=np.int64)
            if reduced_faces.shape != triangles.shape:
                raise ValueError("PyMeshLab changed the face count")
            sample = np.linspace(
                0, len(triangles) - 1, min(len(triangles), 2048), dtype=np.int64
            )
            if not np.array_equal(
                points[triangles[sample]], reduced_vertices[reduced_faces[sample]]
            ):
                raise ValueError("PyMeshLab changed sampled triangle geometry")
            return reduced_vertices, reduced_faces, "pymeshlab"
        except Exception as exc:
            logger.warning(
                "PyMeshLab vertex merge failed; using exact fallback: %s", exc
            )

    unique, inverse, backend = deduplicate_vertices(
        points,
        prefer_gpu=prefer_gpu,
        min_gpu_vertices=min_gpu_vertices,
    )
    return unique, inverse[triangles], backend


def _torch_mesh_edge_incidence(
    faces: np.ndarray,
    *,
    vertex_count: int,
    device: str,
) -> tuple[np.ndarray, np.ndarray]:
    """Encode and count triangle edges on the selected Torch device."""
    import torch

    triangles = torch.from_numpy(np.ascontiguousarray(faces, dtype=np.int64)).to(device)
    left = torch.cat((triangles[:, 0], triangles[:, 1], triangles[:, 2]))
    right = torch.cat((triangles[:, 1], triangles[:, 2], triangles[:, 0]))
    low = torch.minimum(left, right)
    high = torch.maximum(left, right)
    keys = low * vertex_count + high
    unique, counts = torch.unique(keys, sorted=True, return_counts=True)
    if str(device).startswith("cuda"):
        torch.cuda.synchronize()
    unique = unique.cpu().numpy()
    return np.column_stack(
        (unique // vertex_count, unique % vertex_count)
    ), counts.cpu().numpy()


def mesh_edge_incidence(
    faces: np.ndarray,
    *,
    vertex_count: int,
    prefer_gpu: bool = False,
    min_gpu_edges: int = 250_000,
) -> tuple[np.ndarray, np.ndarray, str]:
    """Count edges exactly; CUDA is opt-in because transfer and sort were slower."""
    triangles = np.asarray(faces)
    if (
        triangles.ndim != 2
        or triangles.shape[1] != 3
        or not np.issubdtype(triangles.dtype, np.integer)
    ):
        raise ValueError("Mesh faces must be an integer M by 3 array")
    if len(triangles) == 0:
        raise ValueError("Mesh faces must not be empty")
    if not isinstance(vertex_count, (int, np.integer)) or vertex_count < 1:
        raise ValueError("vertex_count must be a positive integer")
    if min_gpu_edges < 0:
        raise ValueError("min_gpu_edges must not be negative")
    if triangles.min() < 0 or triangles.max() >= vertex_count:
        raise ValueError("Mesh faces reference a missing vertex")
    if vertex_count > math.isqrt(np.iinfo(np.int64).max):
        raise ValueError("Mesh has too many vertices for exact edge encoding")

    triangles = np.asarray(triangles, dtype=np.int64)
    if prefer_gpu and len(triangles) * 3 >= min_gpu_edges:
        try:
            import torch

            if cuda_is_usable(torch):
                edges, counts = _torch_mesh_edge_incidence(
                    triangles, vertex_count=vertex_count, device="cuda"
                )
                return edges, counts, "cuda"
        except Exception as exc:
            logger.warning(
                "CUDA mesh edge counting failed; using CPU fallback: %s", exc
            )

    encoded_edges = np.concatenate(
        tuple(
            np.minimum(triangles[:, left], triangles[:, right]) * vertex_count
            + np.maximum(triangles[:, left], triangles[:, right])
            for left, right in ((0, 1), (1, 2), (2, 0))
        )
    )
    unique, counts = np.unique(encoded_edges, return_counts=True)
    return (
        np.column_stack((unique // vertex_count, unique % vertex_count)),
        counts,
        "cpu",
    )


def voxel_cluster_mesh_candidate(
    vertices: np.ndarray,
    faces: np.ndarray,
    *,
    max_faces: int,
    cell_size: float | None = None,
    prefer_gpu: bool = True,
    max_attempts: int = 4,
    boundary_guard_layers: int = 2,
) -> dict[str, Any]:
    """Build a bounded vertex-cluster candidate; callers must validate it.

    Open-boundary vertices stay fixed and unique. The candidate is only an
    accelerator proposal: callers must compare topology, boundary geometry,
    protected features, and sampled bidirectional deviation before accepting it.
    """
    points = np.asarray(vertices, dtype=np.float64)
    triangles = np.asarray(faces, dtype=np.int64)
    if (
        points.ndim != 2
        or points.shape[1:] != (3,)
        or not len(points)
        or not np.isfinite(points).all()
    ):
        raise ValueError("INVALID_MESH_VERTICES")
    if (
        triangles.ndim != 2
        or triangles.shape[1:] != (3,)
        or not len(triangles)
        or np.any(triangles < 0)
        or np.any(triangles >= len(points))
    ):
        raise ValueError("INVALID_MESH_TOPOLOGY")
    if (
        isinstance(max_faces, bool)
        or not isinstance(max_faces, int)
        or max_faces < 4
        or isinstance(max_attempts, bool)
        or not isinstance(max_attempts, int)
        or not 1 <= max_attempts <= 8
        or isinstance(boundary_guard_layers, bool)
        or not isinstance(boundary_guard_layers, int)
        or not 0 <= boundary_guard_layers <= 16
    ):
        raise ValueError("INVALID_MESH_BUDGET")
    if len(triangles) <= max_faces:
        raise ValueError("MESH_WITHIN_FACE_BUDGET")

    edges, edge_counts, _ = mesh_edge_incidence(
        triangles,
        vertex_count=len(points),
        prefer_gpu=prefer_gpu,
    )
    if np.any(edge_counts > 2):
        raise ValueError("NONMANIFOLD_MESH")
    source_boundary_edges = edges[edge_counts == 1]
    boundary_vertices = np.zeros(len(points), dtype=bool)
    boundary_vertices[np.unique(source_boundary_edges)] = True
    protected_vertices = boundary_vertices.copy()
    # Preserve a two-face band around every source boundary. Collapsing faces
    # immediately inside an open edge can create new sliver boundaries even
    # when the original boundary vertices themselves stay fixed.
    for _ in range(boundary_guard_layers):
        guard_faces = np.any(protected_vertices[triangles], axis=1)
        protected_vertices[np.unique(triangles[guard_faces])] = True

    if cell_size is None:
        sample = triangles[:: max(1, len(triangles) // 50_000)][:50_000]
        triangle_points = points[sample]
        lengths = np.linalg.norm(
            np.roll(triangle_points, -1, axis=1) - triangle_points, axis=2
        )
        usable = lengths[np.isfinite(lengths) & (lengths > 1e-12)]
        if not len(usable):
            raise ValueError("MESH_SPACING_UNAVAILABLE")
        spacing = float(np.median(usable))
        cell_size = spacing * math.sqrt(len(triangles) / max_faces)
    if (
        isinstance(cell_size, bool)
        or not isinstance(cell_size, (int, float))
        or not math.isfinite(cell_size)
        or cell_size <= 0
    ):
        raise ValueError("INVALID_CLUSTER_CELL_SIZE")

    torch = None
    use_cuda = False
    if prefer_gpu:
        try:
            import torch as torch_module

            if cuda_is_usable(torch_module):
                torch = torch_module
                use_cuda = True
        except Exception as exc:
            logger.warning(
                "CUDA mesh clustering unavailable; using CPU fallback: %s", exc
            )

    origin = points.min(axis=0)

    def cluster(current_cell_size: float) -> tuple[np.ndarray, np.ndarray]:
        grid = np.floor((points - origin) / current_cell_size).astype(np.int64)
        boundary_tag = np.where(
            protected_vertices, np.arange(len(points), dtype=np.int64) + 1, 0
        )
        keys = np.column_stack((grid, boundary_tag))
        if torch is not None:
            device_points = torch.as_tensor(points, dtype=torch.float64, device="cuda")
            device_keys = torch.as_tensor(keys, dtype=torch.int64, device="cuda")
            _, inverse = torch.unique(
                device_keys, dim=0, sorted=True, return_inverse=True
            )
            group_count = int(inverse.max().item()) + 1
            sums = torch.zeros((group_count, 3), dtype=torch.float64, device="cuda")
            sums.index_add_(0, inverse, device_points)
            counts = torch.bincount(inverse, minlength=group_count).to(torch.float64)
            clustered_vertices = (sums / counts[:, None]).cpu().numpy()
            mapped_faces = inverse[
                torch.as_tensor(triangles, dtype=torch.int64, device="cuda")
            ]
            valid = (
                (mapped_faces[:, 0] != mapped_faces[:, 1])
                & (mapped_faces[:, 1] != mapped_faces[:, 2])
                & (mapped_faces[:, 2] != mapped_faces[:, 0])
            )
            mapped_faces = mapped_faces[valid]
            canonical = torch.sort(mapped_faces, dim=1).values
            _, face_inverse = torch.unique(
                canonical, dim=0, sorted=True, return_inverse=True
            )
            first = torch.full(
                (int(face_inverse.max().item()) + 1,),
                len(mapped_faces),
                dtype=torch.int64,
                device="cuda",
            )
            first.scatter_reduce_(
                0,
                face_inverse,
                torch.arange(len(mapped_faces), device="cuda"),
                reduce="amin",
                include_self=True,
            )
            clustered_faces = mapped_faces[first].cpu().numpy()
            torch.cuda.synchronize()
        else:
            grouping = voxel_cluster_labels_rust(keys)
            if grouping is None:
                unique_keys, inverse = np.unique(keys, axis=0, return_inverse=True)
                group_count = len(unique_keys)
            else:
                inverse, group_count = grouping
            sums = np.zeros((group_count, 3), dtype=np.float64)
            np.add.at(sums, inverse, points)
            counts = np.bincount(inverse, minlength=group_count)
            clustered_vertices = sums / counts[:, None]
            mapped_faces = inverse[triangles]
            valid = (
                (mapped_faces[:, 0] != mapped_faces[:, 1])
                & (mapped_faces[:, 1] != mapped_faces[:, 2])
                & (mapped_faces[:, 2] != mapped_faces[:, 0])
            )
            mapped_faces = mapped_faces[valid]
            canonical = np.sort(mapped_faces, axis=1)
            _, first = np.unique(canonical, axis=0, return_index=True)
            clustered_faces = mapped_faces[np.sort(first)]
        if len(clustered_faces):
            used, compact_faces = np.unique(
                clustered_faces.reshape(-1), return_inverse=True
            )
            clustered_vertices = clustered_vertices[used]
            clustered_faces = compact_faces.reshape(-1, 3).astype(np.int64, copy=False)
        return clustered_vertices, clustered_faces

    selected = None
    selected_cell_size = float(cell_size)
    current_cell_size = selected_cell_size
    for _ in range(max_attempts):
        try:
            candidate_vertices, candidate_faces = cluster(current_cell_size)
        except Exception as exc:
            if use_cuda:
                logger.warning(
                    "CUDA mesh clustering failed; using CPU fallback: %s", exc
                )
                use_cuda = False
                torch = None
                candidate_vertices, candidate_faces = cluster(current_cell_size)
            else:
                raise
        if 0 < len(candidate_faces) < len(triangles):
            if len(candidate_faces) <= max_faces:
                selected = (candidate_vertices, candidate_faces)
                selected_cell_size = current_cell_size
                break
        ratio = (
            max(1.01, len(candidate_faces) / max_faces) if len(candidate_faces) else 4.0
        )
        current_cell_size *= math.sqrt(ratio) * 1.1
    if selected is None:
        raise ValueError("CLUSTER_CANDIDATE_UNAVAILABLE")
    candidate_vertices, candidate_faces = selected
    return {
        "vertices": candidate_vertices,
        "faces": candidate_faces,
        "_source_boundary_edges": source_boundary_edges,
        "backend": "cuda" if use_cuda else "cpu",
        "cell_size": selected_cell_size,
        "source_face_count": int(len(triangles)),
        "candidate_face_count": int(len(candidate_faces)),
        "boundary_vertices_preserved": int(np.count_nonzero(boundary_vertices)),
        "boundary_guard_vertices_preserved": int(np.count_nonzero(protected_vertices)),
        "boundary_guard_layers": boundary_guard_layers,
        "candidate_only": True,
    }
