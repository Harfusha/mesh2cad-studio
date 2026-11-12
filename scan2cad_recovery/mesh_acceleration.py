"""Optional GPU acceleration for large, topology-preserving mesh operations."""
from __future__ import annotations

import importlib.util
import logging
import math
import numpy as np
import sys

logger = logging.getLogger(__name__)


def prefer_gpu_mesh_deduplication(
    vertices: np.ndarray,
    *,
    min_gpu_vertices: int = 1_000_000,
    sample_size: int = 250_000,
    max_unique_sample_ratio: float = 0.99,
) -> bool:
    """Auto-select CUDA when useful, avoiding a known faster CPU mesh backend."""
    points = np.asarray(vertices)
    if len(points) < min_gpu_vertices or points.ndim != 2 or points.shape[1] != 3:
        return False

    try:
        import torch
        if not torch.cuda.is_available():
            return False
    except Exception:
        return False

    # The reference 5M-vertex scan measured PyMeshLab at 4.27s and Torch unique
    # at 5.62s. Keep this automatic path on CPU when PyMeshLab is installed;
    # callers can still explicitly opt into CUDA after measuring their hardware.
    try:
        if "pymeshlab" in sys.modules:
            cpu_mesh_backend_available = sys.modules["pymeshlab"] is not None
        else:
            cpu_mesh_backend_available = importlib.util.find_spec("pymeshlab") is not None
    except (ImportError, ValueError):
        cpu_mesh_backend_available = False
    if cpu_mesh_backend_available:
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

            if torch.cuda.is_available():
                source = torch.from_numpy(np.ascontiguousarray(points)).to("cuda")
                unique, inverse = torch.unique(
                    source, dim=0, sorted=True, return_inverse=True
                )
                torch.cuda.synchronize()
                return unique.cpu().numpy(), inverse.cpu().numpy(), "cuda"
        except Exception as exc:
            # CUDA, driver, or allocation failures retain the established CPU path.
            logger.warning("CUDA vertex deduplication failed; using CPU fallback: %s", exc)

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
    if triangles.ndim != 2 or triangles.shape[1] != 3 or not np.issubdtype(
        triangles.dtype, np.integer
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

    # CUDA remains opt-in: on the 5.0M-vertex reference scan, Torch unique was
    # slower than PyMeshLab (5.62 s versus 4.27 s). Keep PyMeshLab as the CPU
    # default; measured GPU runs can opt in explicitly.
    if prefer_gpu and len(points) >= min_gpu_vertices:
        try:
            import torch

            if torch.cuda.is_available():
                unique, inverse, backend = deduplicate_vertices(
                    points, prefer_gpu=True, min_gpu_vertices=min_gpu_vertices
                )
                if backend == "cuda":
                    return unique, inverse[triangles], backend
        except Exception as exc:
            logger.warning("CUDA mesh deduplication failed; using CPU fallback: %s", exc)

    if prefer_pymeshlab and len(points) >= min_pymeshlab_vertices and len(points) <= np.iinfo(np.int32).max:
        try:
            import pymeshlab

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
            if not np.array_equal(points[triangles[sample]], reduced_vertices[reduced_faces[sample]]):
                raise ValueError("PyMeshLab changed sampled triangle geometry")
            return reduced_vertices, reduced_faces, "pymeshlab"
        except Exception as exc:
            logger.warning("PyMeshLab vertex merge failed; using exact fallback: %s", exc)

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
    return np.column_stack((unique // vertex_count, unique % vertex_count)), counts.cpu().numpy()


def mesh_edge_incidence(
    faces: np.ndarray,
    *,
    vertex_count: int,
    prefer_gpu: bool = False,
    min_gpu_edges: int = 250_000,
) -> tuple[np.ndarray, np.ndarray, str]:
    """Count edges exactly; CUDA is opt-in because transfer and sort were slower."""
    triangles = np.asarray(faces)
    if triangles.ndim != 2 or triangles.shape[1] != 3 or not np.issubdtype(
        triangles.dtype, np.integer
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

            if torch.cuda.is_available():
                edges, counts = _torch_mesh_edge_incidence(
                    triangles, vertex_count=vertex_count, device="cuda"
                )
                return edges, counts, "cuda"
        except Exception as exc:
            logger.warning("CUDA mesh edge counting failed; using CPU fallback: %s", exc)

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
