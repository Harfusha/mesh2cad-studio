"""High-performance native Rust point cloud and mesh geometry bridge (§38).

Loads the compiled native Rust library (`scan2cad_geometry_core.dll`) via ctypes
for high-speed SIMD voxel downsampling, bounding box computation, and RANSAC plane fitting.
Gracefully falls back to optimized NumPy algorithms if the native library is not built.
"""

from __future__ import annotations

import ctypes
from ctypes import c_char_p, c_double, c_float, c_int, c_int64, c_uint64, c_size_t, c_ubyte, Structure, POINTER
import math
import os
from pathlib import Path
from typing import Any
import numpy as np
from numpy.typing import NDArray


class BoundingBoxResultC(Structure):
    _fields_ = [
        ("min_x", c_double),
        ("min_y", c_double),
        ("min_z", c_double),
        ("max_x", c_double),
        ("max_y", c_double),
        ("max_z", c_double),
        ("center_x", c_double),
        ("center_y", c_double),
        ("center_z", c_double),
        ("extent_x", c_double),
        ("extent_y", c_double),
        ("extent_z", c_double),
    ]


class PlaneRansacResultC(Structure):
    _fields_ = [
        ("normal_x", c_double),
        ("normal_y", c_double),
        ("normal_z", c_double),
        ("d", c_double),
        ("inlier_count", c_int),
    ]


class CylinderRansacResultC(Structure):
    _fields_ = [
        ("axis_x", c_double),
        ("axis_y", c_double),
        ("axis_z", c_double),
        ("center_x", c_double),
        ("center_y", c_double),
        ("center_z", c_double),
        ("radius", c_double),
        ("inlier_count", c_int),
        ("rms_error", c_double),
    ]


class DeviationStatsResultC(Structure):
    _fields_ = [
        ("min_deviation", c_double),
        ("max_deviation", c_double),
        ("mean_deviation", c_double),
        ("rms_deviation", c_double),
    ]


class SphereRansacResultC(Structure):
    _fields_ = [
        ("center_x", c_double),
        ("center_y", c_double),
        ("center_z", c_double),
        ("radius", c_double),
        ("inlier_count", c_int),
        ("rms_error", c_double),
    ]


class BatchNearestResultC(Structure):
    _fields_ = [
        ("min_deviation", c_double),
        ("max_deviation", c_double),
        ("mean_deviation", c_double),
        ("rms_deviation", c_double),
        ("inlier_count", c_int),
    ]


class Circle2DResultC(Structure):
    _fields_ = [
        ("center_x", c_double),
        ("center_y", c_double),
        ("radius", c_double),
        ("rms_error", c_double),
        ("inlier_count", c_int),
    ]


class SymmetryEvalResultC(Structure):
    _fields_ = [
        ("mean_error", c_double),
        ("rms_error", c_double),
        ("max_error", c_double),
        ("symmetric_ratio", c_double),
        ("inlier_count", c_int),
    ]


_RUST_LIB: ctypes.CDLL | None = None
_ROOT = Path(__file__).resolve().parents[1]
_GEOMETRY_ABI_VERSION = 1


def _find_rust_library() -> Path | None:
    packaged = _ROOT / "scan2cad_recovery" / "scan2cad_geometry_core.dll"
    return packaged if packaged.is_file() else None


def _get_rust_lib() -> ctypes.CDLL | None:
    global _RUST_LIB
    if _RUST_LIB is not None:
        return _RUST_LIB
    lib_path = _find_rust_library()
    if not lib_path:
        return None
    try:
        lib = ctypes.CDLL(str(lib_path))
        lib.s2c_rust_abi_version.argtypes = []
        lib.s2c_rust_abi_version.restype = c_int
        if lib.s2c_rust_abi_version() != _GEOMETRY_ABI_VERSION:
            return None

        # Configure the current ABI before exposing it to callers.
        lib.s2c_rust_version.restype = c_char_p

        lib.s2c_rust_bounding_box.argtypes = [
            POINTER(c_double),
            c_int,
            POINTER(BoundingBoxResultC),
        ]
        lib.s2c_rust_bounding_box.restype = c_int

        lib.s2c_rust_voxel_downsample.argtypes = [
            POINTER(c_double),
            c_int,
            c_double,
            POINTER(c_double),
            c_int,
            POINTER(c_int),
        ]
        lib.s2c_rust_voxel_downsample.restype = c_int
        lib.s2c_rust_sensor_ray_voxels.argtypes = [
            POINTER(ctypes.c_float),
            c_int,
            POINTER(ctypes.c_float),
            c_double,
            c_double,
            POINTER(c_int),
            c_int,
            POINTER(c_size_t),
        ]
        lib.s2c_rust_sensor_ray_voxels.restype = c_int
        lib.s2c_rust_voxel_first_indices.argtypes = [
            POINTER(c_int),
            c_int,
            POINTER(c_int),
            c_int,
            POINTER(c_int),
        ]
        lib.s2c_rust_voxel_first_indices.restype = c_int
        lib.s2c_rust_connected_components.argtypes = [
            POINTER(c_double),
            c_int,
            c_double,
            c_int,
            POINTER(c_int),
            c_int,
        ]
        lib.s2c_rust_connected_components.restype = c_int
        lib.s2c_rust_face_components.argtypes = [
            ctypes.POINTER(ctypes.c_longlong),
            c_int,
            c_int,
            POINTER(c_int),
            POINTER(c_int),
        ]
        lib.s2c_rust_face_components.restype = c_int
        lib.s2c_rust_mesh_boundary_successors.argtypes = [
            POINTER(c_int), c_int, c_int, POINTER(c_int), POINTER(c_int), POINTER(c_int)
        ]
        lib.s2c_rust_mesh_boundary_successors.restype = c_int

        lib.s2c_rust_plane_ransac.argtypes = [
            POINTER(c_double),
            c_int,
            c_double,
            c_int,
            POINTER(PlaneRansacResultC),
        ]
        lib.s2c_rust_plane_ransac.restype = c_int

        lib.s2c_rust_cylinder_ransac.argtypes = [
            POINTER(c_double),
            c_int,
            c_double,
            c_int,
            POINTER(CylinderRansacResultC),
        ]
        lib.s2c_rust_cylinder_ransac.restype = c_int

        lib.s2c_rust_plane_deviations.argtypes = [
            POINTER(c_double),
            c_int,
            c_double,
            c_double,
            c_double,
            c_double,
            POINTER(c_double),
            POINTER(DeviationStatsResultC),
        ]
        lib.s2c_rust_plane_deviations.restype = c_int

        lib.s2c_rust_sphere_ransac.argtypes = [
            POINTER(c_double),
            c_int,
            c_double,
            c_int,
            POINTER(SphereRansacResultC),
        ]
        lib.s2c_rust_sphere_ransac.restype = c_int

        lib.s2c_rust_batch_nearest_deviations.argtypes = [
            POINTER(c_double),
            c_int,
            POINTER(c_double),
            c_int,
            c_double,
            POINTER(c_double),
            POINTER(BatchNearestResultC),
        ]
        lib.s2c_rust_batch_nearest_deviations.restype = c_int

        lib.s2c_rust_batch_nearest_indices.argtypes = [
            POINTER(c_double),
            c_int,
            POINTER(c_double),
            c_int,
            POINTER(c_size_t),
            POINTER(c_double),
        ]
        lib.s2c_rust_batch_nearest_indices.restype = c_int

        lib.s2c_rust_point_segment_distances_2d.argtypes = [
            POINTER(c_double),
            c_int,
            POINTER(c_double),
            c_int,
            POINTER(c_double),
        ]
        lib.s2c_rust_point_segment_distances_2d.restype = c_int

        lib.s2c_rust_pocket_pair_candidates.argtypes = [
            POINTER(c_double), POINTER(c_double), POINTER(c_ubyte),
            POINTER(c_double), POINTER(c_ubyte), POINTER(c_ubyte), c_int,
            POINTER(c_int), POINTER(c_double),
        ]
        lib.s2c_rust_pocket_pair_candidates.restype = c_int

        lib.s2c_rust_fixture_alignment_candidates.argtypes = [
            POINTER(c_double),
            c_int,
            POINTER(c_double),
            c_int,
            POINTER(c_int),
            POINTER(c_int),
            c_int,
            c_double,
            POINTER(c_int),
        ]
        lib.s2c_rust_fixture_alignment_candidates.restype = c_int

        lib.s2c_rust_section_segments.argtypes = [
            POINTER(c_double),
            c_int,
            POINTER(c_int64),
            c_int,
            POINTER(c_double),
            POINTER(c_double),
            c_double,
            POINTER(c_double),
            c_int,
            POINTER(c_int),
        ]
        lib.s2c_rust_section_segments.restype = c_int

        lib.s2c_rust_point_triangle_distances.argtypes = [
            POINTER(c_double),
            c_int,
            POINTER(c_double),
            c_int,
            POINTER(c_double),
        ]
        lib.s2c_rust_point_triangle_distances.restype = c_int

        distances_with_sensitivity = getattr(
            lib, "s2c_rust_point_triangle_distances_with_sensitivity", None
        )
        if distances_with_sensitivity is not None:
            distances_with_sensitivity.argtypes = [
                POINTER(c_double),
                c_int,
                POINTER(c_double),
                c_int,
                POINTER(c_double),
                POINTER(c_ubyte),
            ]
            distances_with_sensitivity.restype = c_int

        lib.s2c_rust_fit_circle_2d.argtypes = [
            POINTER(c_double),
            c_int,
            c_double,
            POINTER(Circle2DResultC),
        ]
        lib.s2c_rust_fit_circle_2d.restype = c_int

        lib.s2c_rust_evaluate_reflection_symmetry.argtypes = [
            POINTER(c_double),
            c_int,
            c_double,
            c_double,
            c_double,
            c_double,
            c_double,
            POINTER(SymmetryEvalResultC),
        ]
        lib.s2c_rust_evaluate_reflection_symmetry.restype = c_int

        lib.s2c_rust_solve_cell_qef_batch.argtypes = [
            POINTER(c_double),
            POINTER(c_double),
            POINTER(c_size_t),
            c_size_t,
            POINTER(c_double),
            POINTER(c_double),
        ]
        lib.s2c_rust_solve_cell_qef_batch.restype = c_int

        lib.s2c_rust_solve_grouped_cell_qef.argtypes = [
            POINTER(c_double), POINTER(c_double), c_int,
            POINTER(ctypes.c_longlong), POINTER(c_int), POINTER(c_int),
            c_int, c_int, POINTER(c_double), POINTER(c_double),
            POINTER(c_double), c_int, POINTER(c_double),
        ]
        lib.s2c_rust_solve_grouped_cell_qef.restype = c_int

        lib.s2c_rust_farthest_point_indices.argtypes = [
            POINTER(c_double),
            c_int,
            POINTER(c_double),
            c_int,
            POINTER(c_int),
        ]
        lib.s2c_rust_farthest_point_indices.restype = c_int

        lib.s2c_rust_qef_edge_cell_groups.argtypes = [
            POINTER(c_int),
            POINTER(c_int),
            c_int,
            c_int,
            POINTER(ctypes.c_longlong),
            POINTER(c_int),
            POINTER(c_int),
            c_int,
        ]
        lib.s2c_rust_qef_edge_cell_groups.restype = c_int

        lib.s2c_rust_qef_dual_contouring_faces.argtypes = [
            POINTER(c_int), POINTER(c_int), POINTER(c_int), c_int,
            POINTER(c_int), c_int, POINTER(c_int), c_int,
        ]
        lib.s2c_rust_qef_dual_contouring_faces.restype = c_int

        lib.s2c_rust_stereo_lr_consistency.argtypes = [
            POINTER(c_float),
            POINTER(c_float),
            c_int,
            c_int,
            c_int,
            c_double,
            c_double,
            POINTER(c_ubyte),
            POINTER(c_float),
            POINTER(c_int64),
            POINTER(c_int),
        ]
        lib.s2c_rust_stereo_lr_consistency.restype = c_int

        # Current production kernels share the same versioned ABI.
        lib.s2c_rust_stl_areas.argtypes = [
            POINTER(c_ubyte), c_size_t, POINTER(c_double), c_size_t
        ]
        lib.s2c_rust_stl_areas.restype = c_int

        lib.s2c_rust_voxel_welford.argtypes = [
            POINTER(c_float), c_size_t, POINTER(c_int), c_size_t,
            POINTER(c_int), POINTER(c_float), POINTER(c_double),
            POINTER(c_size_t), c_size_t, POINTER(c_size_t),
        ]
        lib.s2c_rust_voxel_welford.restype = c_int

        welford_f64 = getattr(lib, "s2c_rust_voxel_welford_f64", None)
        if welford_f64 is not None:
            welford_f64.argtypes = [
                POINTER(c_double), c_size_t, POINTER(c_int), c_size_t,
                POINTER(c_int), POINTER(c_double), POINTER(c_double),
                POINTER(c_size_t), c_size_t, POINTER(c_size_t),
            ]
            welford_f64.restype = c_int

        update_welford = getattr(lib, "s2c_rust_voxel_welford_update_f64", None)
        if update_welford is not None:
            update_welford.argtypes = [
                POINTER(c_double), POINTER(c_size_t), c_size_t,
                POINTER(c_double), POINTER(c_size_t), c_size_t,
            ]
            update_welford.restype = c_int

        lib.s2c_rust_plane_scores_guarded.argtypes = [
            POINTER(c_double), c_size_t, POINTER(c_double), c_size_t,
            c_double, POINTER(c_size_t), c_size_t, POINTER(c_ubyte), c_size_t,
        ]
        lib.s2c_rust_plane_scores_guarded.restype = c_int

        lib.s2c_rust_neighbor_centroid_deltas.argtypes = [
            POINTER(c_double), c_size_t, POINTER(c_int64), c_size_t,
            c_size_t, POINTER(c_double), c_size_t,
        ]
        lib.s2c_rust_neighbor_centroid_deltas.restype = c_int

        lib.s2c_rust_weighted_face_pairs.argtypes = [
            POINTER(c_double), c_size_t, POINTER(c_double), c_size_t,
            POINTER(c_double), c_size_t,
        ]
        lib.s2c_rust_weighted_face_pairs.restype = c_int

        lib.s2c_rust_boundary_components.argtypes = [
            POINTER(c_uint64), c_size_t, POINTER(c_uint64), c_size_t,
            c_size_t, POINTER(c_uint64), c_size_t,
        ]
        lib.s2c_rust_boundary_components.restype = c_int

        lib.s2c_rust_component_euler.argtypes = [
            POINTER(c_uint64), c_size_t, POINTER(c_uint64), c_size_t,
            c_size_t, POINTER(c_int64), c_size_t,
        ]
        lib.s2c_rust_component_euler.restype = c_int

        lib.s2c_rust_full_boundary.argtypes = [
            POINTER(c_uint64), c_size_t, POINTER(c_uint64), c_size_t,
            c_size_t, POINTER(c_uint64), c_size_t,
        ]
        lib.s2c_rust_full_boundary.restype = c_int

        lib.s2c_rust_feature_edge_groups.argtypes = [
            POINTER(c_int64), c_size_t, POINTER(c_int64), c_size_t, POINTER(c_size_t),
        ]
        lib.s2c_rust_feature_edge_groups.restype = c_int

        preview_boundary = getattr(lib, "s2c_rust_preview_boundary_keys", None)
        if preview_boundary is not None:
            preview_boundary.argtypes = [
                POINTER(c_int64), c_size_t, c_size_t, POINTER(c_uint64), c_size_t, POINTER(c_size_t),
            ]
            preview_boundary.restype = c_int

        lib.s2c_rust_validate_ascii_ply_triangles.argtypes = [c_char_p, c_size_t, c_size_t, c_uint64]
        lib.s2c_rust_validate_ascii_ply_triangles.restype = c_int

        lib.s2c_rust_extract_ascii_ply_triangles.argtypes = [
            c_char_p, c_size_t, c_size_t, c_uint64, POINTER(c_uint64), c_size_t,
        ]
        lib.s2c_rust_extract_ascii_ply_triangles.restype = c_int

        lib.s2c_rust_validate_ascii_ply_vertices.argtypes = [c_char_p, c_size_t, c_size_t, c_size_t]
        lib.s2c_rust_validate_ascii_ply_vertices.restype = c_int

        octree_partition = getattr(lib, "s2c_rust_octree_partition", None)
        if octree_partition is not None:
            octree_partition.argtypes = [
                POINTER(c_float), c_size_t, c_size_t, POINTER(c_float),
                POINTER(c_ubyte), c_size_t, POINTER(c_float), c_size_t,
                POINTER(c_ubyte), c_size_t, POINTER(c_uint64), c_size_t,
            ]
            octree_partition.restype = c_int

        voxel_cluster_labels = getattr(lib, "s2c_rust_voxel_cluster_labels", None)
        if voxel_cluster_labels is not None:
            voxel_cluster_labels.argtypes = [POINTER(c_int64), c_size_t, POINTER(c_int64), c_size_t]
            voxel_cluster_labels.restype = c_int64

        _RUST_LIB = lib
        return _RUST_LIB
    except (OSError, AttributeError):
        return None


def is_rust_available() -> bool:
    """Return True if the native Rust geometry acceleration engine is loaded."""
    return _get_rust_lib() is not None


def rust_library_loaded() -> bool:
    """Report whether the native library was already loaded in this process."""
    return _RUST_LIB is not None


def feature_edge_groups_rust(faces: np.ndarray) -> np.ndarray | None:
    """Return ordered edge groups when the optional native ABI is available."""
    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_feature_edge_groups", None) if lib else None
    if native is None:
        return None
    try:
        faces = np.asarray(faces)
        if faces.ndim != 2 or faces.shape[1:] != (3,) or not 1 <= len(faces) <= 250_000 or faces.dtype != np.int64:
            return None
        faces = np.ascontiguousarray(faces)
        output = np.empty((faces.size, 5), dtype=np.int64)
        count = c_size_t()
        status = native(faces.ctypes.data_as(POINTER(c_int64)), faces.size,
                        output.ctypes.data_as(POINTER(c_int64)), output.size, ctypes.byref(count))
        if status != 0 or count.value > len(output):
            return None
        return output[:count.value]
    except (MemoryError, OverflowError, TypeError, ValueError, OSError):
        return None


def preview_boundary_keys_rust(faces: np.ndarray, vertex_count: int) -> np.ndarray | None:
    """Return compact open-edge keys, or let callers use their CPU fallback."""
    native = getattr(_get_rust_lib(), "s2c_rust_preview_boundary_keys", None)
    if native is None:
        return None
    if (
        faces.ndim != 2 or faces.shape[1] != 3 or faces.dtype != np.int64
        or not 1 <= len(faces) <= 2_000_000 or not 3 <= vertex_count <= 1_000_000
    ):
        return None
    try:
        faces = np.ascontiguousarray(faces)
        keys = np.empty(faces.size, dtype=np.uint64)
        count = c_size_t()
        status = native(
            faces.ctypes.data_as(POINTER(c_int64)), faces.size, vertex_count,
            keys.ctypes.data_as(POINTER(c_uint64)), keys.size, ctypes.byref(count),
        )
        if status != 0 or count.value > keys.size:
            return None
        return keys[:count.value]
    except (MemoryError, OverflowError, TypeError, ValueError, OSError):
        return None


def full_boundary_rust(faces: np.ndarray, owners: np.ndarray, component_count: int) -> np.ndarray | None:
    """Return boundary counts, raise for invalid geometry, or decline native execution."""
    try:
        faces = np.asarray(faces)
        owners = np.asarray(owners)
        if (
            isinstance(component_count, bool) or not isinstance(component_count, (int, np.integer))
            or not 1 <= component_count <= 250_000
            or faces.ndim != 2 or faces.shape[1:] != (3,) or not 1 <= len(faces) <= 250_000
            or faces.dtype.kind not in "iu" or owners.dtype.kind not in "iu"
            or owners.shape != (len(faces),) or np.any(faces < 0)
            or np.any(owners < 0) or np.any(owners >= component_count)
        ):
            return None
        faces = np.ascontiguousarray(faces, dtype=np.uint64)
        owners = np.ascontiguousarray(owners, dtype=np.uint64)
        output = np.empty(int(component_count), dtype=np.uint64)
    except (TypeError, ValueError, OverflowError, MemoryError):
        return None
    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_full_boundary", None) if lib else None
    if native is None:
        return None
    status = native(
        faces.ctypes.data_as(POINTER(c_uint64)), faces.size,
        owners.ctypes.data_as(POINTER(c_uint64)), owners.size,
        int(component_count), output.ctypes.data_as(POINTER(c_uint64)), output.size,
    )
    if status == 1:
        raise ValueError("INVALID_COMPONENT_BOUNDARY_SIGNATURE")
    return output if status == 0 else None


def component_euler_rust(faces: np.ndarray, owners: np.ndarray, component_count: int) -> np.ndarray | None:
    """Return per-component Euler values, or None when native execution is unavailable."""
    try:
        faces = np.asarray(faces)
        owners = np.asarray(owners)
        if (
            isinstance(component_count, bool) or not isinstance(component_count, (int, np.integer))
            or not 1 <= component_count <= 250_000
            or faces.ndim != 2 or faces.shape[1:] != (3,) or not 1 <= len(faces) <= 250_000
            or faces.dtype.kind not in "iu" or owners.dtype.kind not in "iu"
            or owners.shape != (len(faces),) or np.any(faces < 0)
            or np.any(owners < 0) or np.any(owners >= component_count)
        ):
            return None
        faces = np.ascontiguousarray(faces, dtype=np.uint64)
        owners = np.ascontiguousarray(owners, dtype=np.uint64)
        output = np.empty(int(component_count), dtype=np.int64)
    except (TypeError, ValueError, OverflowError, MemoryError):
        return None
    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_component_euler", None) if lib else None
    if native is None:
        return None
    status = native(
        faces.ctypes.data_as(POINTER(c_uint64)), faces.size,
        owners.ctypes.data_as(POINTER(c_uint64)), owners.size,
        int(component_count), output.ctypes.data_as(POINTER(c_int64)), output.size,
    )
    return output if status == 0 else None


def boundary_components_rust(edges: np.ndarray, owners: np.ndarray, component_count: int) -> np.ndarray | None:
    """Return boundary graph counts, or None if the native path is unavailable."""
    try:
        edges = np.asarray(edges)
        owners = np.asarray(owners)
        if (
            isinstance(component_count, bool) or not isinstance(component_count, (int, np.integer))
            or not 1 <= component_count <= 250_000
            or edges.ndim != 2 or edges.shape[1:] != (2,) or not 1 <= len(edges) <= 750_000
            or edges.dtype.kind not in "iu" or owners.dtype.kind not in "iu"
            or owners.shape != (len(edges),) or np.any(edges < 0)
            or np.any(owners < 0) or np.any(owners >= component_count)
        ):
            return None
        edges = np.ascontiguousarray(edges, dtype=np.uint64)
        owners = np.ascontiguousarray(owners, dtype=np.uint64)
    except (TypeError, ValueError, OverflowError, MemoryError):
        return None
    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_boundary_components", None) if lib else None
    if native is None:
        return None
    try:
        output = np.empty(int(component_count), dtype=np.uint64)
    except MemoryError:
        return None
    status = native(
        edges.ctypes.data_as(POINTER(c_uint64)), edges.size,
        owners.ctypes.data_as(POINTER(c_uint64)), owners.size,
        int(component_count), output.ctypes.data_as(POINTER(c_uint64)), output.size,
    )
    return output if status == 0 else None


def weighted_face_pairs_rust(values: np.ndarray, weights: np.ndarray) -> np.ndarray | None:
    """Return exact two-face weighted averages, or None when native execution is unsuitable."""
    try:
        values = np.asarray(values)
        weights = np.asarray(weights)
        modes = np.geterr()
        if (
            values.dtype != np.float64 or weights.dtype != np.float64
            or values.ndim != 4 or values.shape[1:] != (3, 2, 3)
            or weights.shape != (len(values), 2) or not 1 <= len(values) <= 250_000
            or modes["under"] != "ignore" or "raise" in modes.values()
            or not np.isfinite(values).all() or np.any(np.abs(values) > 1e100)
            or not np.isfinite(weights).all() or np.any(weights < 0)
            or np.any(weights > 1e100) or np.any(weights.sum(axis=1) <= 0)
        ):
            return None
        values = np.ascontiguousarray(values)
        weights = np.ascontiguousarray(weights)
    except (TypeError, ValueError, OverflowError):
        return None
    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_weighted_face_pairs", None) if lib else None
    if native is None:
        return None
    output = np.empty((len(values), 3, 3), dtype=np.float64)
    status = native(
        values.ctypes.data_as(POINTER(c_double)), values.size,
        weights.ctypes.data_as(POINTER(c_double)), weights.size,
        output.ctypes.data_as(POINTER(c_double)), output.size,
    )
    return output if status == 0 else None


def neighbor_centroid_deltas_rust(points: np.ndarray, neighbors: np.ndarray) -> np.ndarray | None:
    """Return exact neighbor-centroid offsets or None when native execution is unavailable."""
    try:
        pts = np.ascontiguousarray(points, dtype=np.float64)
        idx = np.asarray(neighbors)
    except (TypeError, ValueError, OverflowError):
        return None
    if (
        pts.ndim != 2 or pts.shape[1] != 3 or not len(pts)
        or idx.ndim != 2 or idx.shape[0] != len(pts) or not 1 <= idx.shape[1] <= 15
        or idx.dtype.kind not in "iu"
        or np.any(idx < 0) or np.any(idx >= len(pts))
        or not np.isfinite(pts).all() or np.max(np.abs(pts)) > 1e100
        or any(mode == "raise" for mode in np.geterr().values())
    ):
        return None
    idx = np.ascontiguousarray(idx, dtype=np.int64)
    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_neighbor_centroid_deltas", None) if lib else None
    if native is None:
        return None
    output = np.empty_like(pts)
    status = native(
        pts.ctypes.data_as(POINTER(c_double)), pts.size,
        idx.ctypes.data_as(POINTER(c_int64)), idx.size, idx.shape[1],
        output.ctypes.data_as(POINTER(c_double)), output.size,
    )
    return output if status == 0 else None


def octree_partition_node_rust(
    points: np.ndarray,
    colors: np.ndarray | None,
    step: int,
    midpoint: np.ndarray,
) -> tuple[np.ndarray, np.ndarray | None, np.ndarray] | None:
    """Return stably octant-grouped child points, or None without a compatible kernel."""
    try:
        pts = np.asarray(points)
        mid = np.asarray(midpoint)
        step = int(step)
        cols = np.asarray(colors) if colors is not None else None
    except (TypeError, ValueError, OverflowError):
        return None
    if (
        pts.dtype != np.float32 or pts.ndim != 2 or pts.shape[1] != 3
        or not pts.flags.c_contiguous or step <= 1 or len(pts) <= 1
        or mid.dtype != np.float32 or mid.shape != (3,) or not mid.flags.c_contiguous
        or (cols is not None and (
            cols.dtype != np.uint8 or cols.shape != pts.shape or not cols.flags.c_contiguous
        ))
    ):
        return None
    child_count = len(pts) - ((len(pts) - 1) // step + 1)
    if child_count <= 0:
        return None
    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_octree_partition", None) if lib else None
    if native is None:
        return None
    child_points = np.empty((child_count, 3), dtype=np.float32)
    child_colors = np.empty((child_count, 3), dtype=np.uint8) if cols is not None else None
    offsets = np.empty(9, dtype=np.uint64)
    color_ptr = (
        cols.ctypes.data_as(POINTER(c_ubyte)) if cols is not None else POINTER(c_ubyte)()
    )
    child_color_ptr = (
        child_colors.ctypes.data_as(POINTER(c_ubyte))
        if child_colors is not None
        else POINTER(c_ubyte)()
    )
    status = native(
        pts.ctypes.data_as(POINTER(c_float)), pts.size, step,
        mid.ctypes.data_as(POINTER(c_float)), color_ptr,
        cols.size if cols is not None else 0,
        child_points.ctypes.data_as(POINTER(c_float)), child_points.size,
        child_color_ptr, child_colors.size if child_colors is not None else 0,
        offsets.ctypes.data_as(POINTER(c_uint64)), offsets.size,
    )
    return (child_points, child_colors, offsets) if status == 0 else None


def voxel_cluster_labels_rust(keys: np.ndarray) -> tuple[np.ndarray, int] | None:
    """Return inverse labels in lexicographic voxel-key order when the kernel is available."""
    if (
        keys.dtype != np.int64 or keys.ndim != 2 or keys.shape[1] != 4
        or not len(keys) or not keys.flags.c_contiguous or not keys.flags.aligned
    ):
        return None
    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_voxel_cluster_labels", None) if lib else None
    if native is None:
        return None
    inverse = np.empty(len(keys), dtype=np.int64)
    count = native(
        keys.ctypes.data_as(POINTER(c_int64)), keys.size,
        inverse.ctypes.data_as(POINTER(c_int64)), inverse.size,
    )
    return (inverse, count) if 0 < count <= len(inverse) else None


def plane_scores_guarded_rust(points: np.ndarray, planes: np.ndarray, threshold: float) -> np.ndarray | None:
    """Score bounded-normal planes; return None if native execution is unavailable."""
    try:
        pts = np.ascontiguousarray(points, dtype=np.float64)
        candidates = np.ascontiguousarray(planes, dtype=np.float64)
        distance = float(threshold)
    except (TypeError, ValueError, OverflowError):
        return None
    if (
        pts.ndim != 2 or pts.shape[1] != 3 or not len(pts)
        or candidates.ndim != 2 or candidates.shape[1] != 4 or not len(candidates)
        or not np.isfinite(distance) or distance < 0
        or not np.isfinite(pts).all() or not np.isfinite(candidates).all()
        or np.any(np.abs(candidates[:, :3]) > 1.0 + 1e-14)
    ):
        return None
    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_plane_scores_guarded", None) if lib else None
    if native is None:
        return None
    counts = np.empty(len(candidates), dtype=np.uintp)
    uncertain = np.empty(len(candidates), dtype=np.uint8)
    status = native(
        pts.ctypes.data_as(POINTER(c_double)), pts.size,
        candidates.ctypes.data_as(POINTER(c_double)), candidates.size,
        distance, counts.ctypes.data_as(POINTER(c_size_t)), counts.size,
        uncertain.ctypes.data_as(POINTER(c_ubyte)), uncertain.size,
    )
    if status != 0 or np.any(uncertain > 1) or np.any(counts > len(pts)):
        return None
    for index in np.flatnonzero(uncertain):
        plane = candidates[index]
        counts[index] = np.count_nonzero(np.abs(np.dot(pts, plane[:3]) + plane[3]) <= distance)
    return counts


def binary_stl_areas_rust(records: np.ndarray, areas: np.ndarray) -> int | None:
    """Return the native validation status, or None when native execution is unavailable."""
    if (
        records.dtype != np.uint8
        or records.ndim != 1
        or not records.flags.c_contiguous
        or records.size != areas.size * 50
        or areas.dtype != np.float64
        or areas.ndim != 1
        or not areas.flags.c_contiguous
        or not areas.flags.aligned
        or not areas.flags.writeable
        or np.shares_memory(records, areas)
    ):
        return None
    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_stl_areas", None) if lib else None
    if native is None:
        return None
    status = native(
        records.ctypes.data_as(POINTER(c_ubyte)), records.size,
        areas.ctypes.data_as(POINTER(c_double)), areas.size,
    )
    return status if status in (0, 1, 2, 3) else None


def voxel_welford_rust(
    points: np.ndarray, voxel_coords: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray] | None:
    """Return first-seen voxel coordinates and float64 measured-point statistics."""
    pts = np.asarray(points, dtype=np.float64)
    coords = np.asarray(voxel_coords)
    if (
        pts.ndim != 2
        or pts.shape[1] != 3
        or coords.shape != pts.shape
        or not np.issubdtype(coords.dtype, np.integer)
        or len(pts) == 0
        or len(pts) > 1_000_000
    ):
        return None
    limits = np.iinfo(np.int32)
    if np.any(coords < limits.min) or np.any(coords > limits.max):
        return None
    pts = np.ascontiguousarray(pts)
    coords = np.ascontiguousarray(coords, dtype=np.int32)
    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_voxel_welford_f64", None) if lib else None
    if native is None:
        return None

    capacity = len(pts)
    out_coords = np.empty((capacity, 3), dtype=np.int32)
    out_means = np.empty((capacity, 3), dtype=np.float64)
    out_m2 = np.empty(capacity, dtype=np.float64)
    out_counts = np.empty(capacity, dtype=np.uintp)
    out_count = c_size_t(0)
    rc = native(
        pts.ctypes.data_as(POINTER(c_double)),
        c_size_t(pts.size),
        coords.ctypes.data_as(POINTER(c_int)),
        c_size_t(coords.size),
        out_coords.ctypes.data_as(POINTER(c_int)),
        out_means.ctypes.data_as(POINTER(c_double)),
        out_m2.ctypes.data_as(POINTER(c_double)),
        out_counts.ctypes.data_as(POINTER(c_size_t)),
        c_size_t(capacity),
        ctypes.byref(out_count),
    )
    if rc != 0 or out_count.value > capacity:
        return None
    count = out_count.value
    return (
        out_coords[:count],
        out_means[:count],
        out_m2[:count],
        out_counts[:count],
    )


def voxel_welford_update_available() -> bool:
    lib = _get_rust_lib()
    return lib is not None and hasattr(lib, "s2c_rust_voxel_welford_update_f64")


def voxel_welford_update_rust(
    points: np.ndarray, groups: np.ndarray, statistics: np.ndarray, counts: np.ndarray
) -> bool:
    """Update owned float64 centroid/M2/sensor rows and point counts in place."""
    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_voxel_welford_update_f64", None) if lib else None
    if (
        native is None
        or points.ndim != 2 or points.shape[1] != 3 or not 1 <= len(points) <= 1_000_000
        or groups.shape != (len(points),)
        or statistics.ndim != 2 or statistics.shape[1] != 5
        or counts.shape != (len(statistics),)
        or not 1 <= len(counts) <= len(points)
        or points.dtype != np.float64 or groups.dtype != np.uintp
        or statistics.dtype != np.float64 or counts.dtype != np.uintp
        or not all(a.flags.c_contiguous and a.flags.aligned for a in (points, groups, statistics, counts))
        or not statistics.flags.writeable or not counts.flags.writeable
        or any(np.may_share_memory(buf, inp) for buf in (statistics, counts) for inp in (points, groups))
        or np.may_share_memory(statistics, counts)
    ):
        return False

    return bool(native(
        points.ctypes.data_as(POINTER(c_double)),
        groups.ctypes.data_as(POINTER(c_size_t)),
        len(points),
        statistics.ctypes.data_as(POINTER(c_double)),
        counts.ctypes.data_as(POINTER(c_size_t)),
        len(counts),
    ) == 0)


def stereo_lr_consistency_rust(
    disp_left: np.ndarray,
    disp_right: np.ndarray,
    *,
    num_disparities: int,
    lr_tolerance: float,
    min_disp: float,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray] | None:
    """Fused Rust pass for stereo left-right consistency and index outputs."""
    left = np.asarray(disp_left, dtype=np.float32)
    right = np.asarray(disp_right, dtype=np.float32)
    if left.ndim != 2 or right.shape != left.shape or left.size == 0:
        return None
    height, width = left.shape
    if height > np.iinfo(np.int32).max or width > np.iinfo(np.int32).max:
        return None
    lib = _get_rust_lib()
    if lib is None:
        return None
    native = getattr(lib, "s2c_rust_stereo_lr_consistency", None)
    if native is None:
        return None

    left = np.ascontiguousarray(left)
    right = np.ascontiguousarray(right)
    valid = np.empty(left.shape, dtype=np.uint8)
    error = np.empty(left.shape, dtype=np.float32)
    yy = np.empty(left.shape, dtype=np.int64)
    xr = np.empty(left.shape, dtype=np.int32)
    result = native(
        left.ctypes.data_as(POINTER(c_float)),
        right.ctypes.data_as(POINTER(c_float)),
        c_int(height),
        c_int(width),
        c_int(num_disparities),
        c_double(lr_tolerance),
        c_double(min_disp),
        valid.ctypes.data_as(POINTER(c_ubyte)),
        error.ctypes.data_as(POINTER(c_float)),
        yy.ctypes.data_as(POINTER(c_int64)),
        xr.ctypes.data_as(POINTER(c_int)),
    )
    if result != 1:
        return None
    return valid.view(np.bool_), error, yy, xr


def farthest_point_sample_indices_rust(
    points: np.ndarray, count: int
) -> np.ndarray | None:
    """Return exact farthest-point indices using the native Rust batch loop."""
    try:
        pts = np.ascontiguousarray(points, dtype=np.float64)
        count = int(count)
    except (TypeError, ValueError, OverflowError):
        return None
    if (
        pts.ndim != 2
        or pts.shape[1] != 3
        or len(pts) == 0
        or count <= 0
        or count > np.iinfo(np.int32).max
        or pts.shape[0] > np.iinfo(np.int32).max
    ):
        return None
    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_farthest_point_indices", None) if lib else None
    if native is None:
        return None
    center = np.mean(pts, axis=0)
    delta = pts - center
    initial = np.ascontiguousarray(np.einsum("ij,ij->i", delta, delta))
    selected = np.empty(count, dtype=np.int32)
    rc = native(
        pts.ctypes.data_as(POINTER(c_double)),
        c_int(len(pts)),
        initial.ctypes.data_as(POINTER(c_double)),
        c_int(count),
        selected.ctypes.data_as(POINTER(c_int)),
    )
    return selected if rc == 0 else None


def qef_edge_cell_groups_rust(
    coords: np.ndarray, axes: np.ndarray, resolution: int
) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    """Group Hermite edge indices by first-seen dual-contouring cell in Rust."""
    try:
        raw_coords = np.asarray(coords)
        raw_axes = np.asarray(axes)
        resolution = int(resolution)
        int32 = np.iinfo(np.int32)
        if (
            raw_coords.ndim != 2
            or raw_coords.shape[1] != 3
            or raw_axes.ndim != 1
            or len(raw_coords) != len(raw_axes)
            or not np.issubdtype(raw_coords.dtype, np.integer)
            or not np.issubdtype(raw_axes.dtype, np.integer)
            or (raw_coords.size and (np.any(raw_coords < int32.min) or np.any(raw_coords > int32.max)))
            or (raw_axes.size and (np.any(raw_axes < int32.min) or np.any(raw_axes > int32.max)))
            or resolution < 2
            or len(raw_axes) == 0
            or len(raw_axes) > np.iinfo(np.int32).max // 4
        ):
            return None
        edge_coords = np.ascontiguousarray(raw_coords, dtype=np.int32)
        edge_axes = np.ascontiguousarray(raw_axes, dtype=np.int32)
    except (TypeError, ValueError, OverflowError):
        return None
    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_qef_edge_cell_groups", None) if lib else None
    if native is None:
        return None
    capacity = len(edge_axes) * 4
    cell_keys = np.empty(capacity, dtype=np.int64)
    offsets = np.empty(capacity + 1, dtype=np.int32)
    edge_ids = np.empty(capacity, dtype=np.int32)
    result = native(
        edge_coords.ctypes.data_as(POINTER(c_int)),
        edge_axes.ctypes.data_as(POINTER(c_int)),
        len(edge_axes),
        resolution,
        cell_keys.ctypes.data_as(POINTER(ctypes.c_longlong)),
        offsets.ctypes.data_as(POINTER(c_int)),
        edge_ids.ctypes.data_as(POINTER(c_int)),
        capacity,
    )
    if result < 0 or result > capacity:
        return None
    assignment_count = int(offsets[result])
    if (
        assignment_count < 0
        or assignment_count > capacity
        or offsets[0] != 0
        or np.any(np.diff(offsets[: result + 1]) <= 0)
        or np.any(edge_ids[:assignment_count] < 0)
        or np.any(edge_ids[:assignment_count] >= len(edge_axes))
    ):
        return None
    return (
        cell_keys[:result].copy(),
        offsets[: result + 1].copy(),
        edge_ids[:assignment_count].copy(),
    )


def qef_dual_contouring_faces_rust(
    coords: np.ndarray,
    axes: np.ndarray,
    negative: np.ndarray,
    cell_vertex_ids: np.ndarray,
    resolution: int,
) -> np.ndarray | None:
    """Emit oriented dual-contouring triangles in Rust, preserving edge order."""
    try:
        raw_coords, raw_axes, raw_negative, raw_ids = map(
            np.asarray, (coords, axes, negative, cell_vertex_ids)
        )
        resolution = int(resolution)
        limit = np.iinfo(np.int32)
        arrays = (raw_coords, raw_axes, raw_negative, raw_ids)
        if (
            raw_coords.ndim != 2 or raw_coords.shape[1] != 3
            or raw_axes.shape != (len(raw_coords),)
            or raw_negative.shape != (len(raw_coords),)
            or raw_ids.ndim != 1
            or resolution < 2
            or not all(np.issubdtype(array.dtype, np.integer) or array.dtype == np.bool_ for array in arrays)
            or any(array.size and (np.any(array < limit.min) or np.any(array > limit.max)) for array in arrays)
            or len(raw_ids) != (resolution - 1) ** 3
            or (raw_negative.size and np.any((raw_negative != 0) & (raw_negative != 1)))
            or resolution > np.iinfo(np.int32).max
            or len(raw_coords) > (np.iinfo(np.int32).max // 6)
        ):
            return None
        edge_coords = np.ascontiguousarray(raw_coords, dtype=np.int32)
        edge_axes = np.ascontiguousarray(raw_axes, dtype=np.int32)
        edge_negative = np.ascontiguousarray(raw_negative, dtype=np.int32)
        ids = np.ascontiguousarray(raw_ids, dtype=np.int32)
    except (TypeError, ValueError, OverflowError):
        return None
    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_qef_dual_contouring_faces", None) if lib else None
    if native is None:
        return None
    faces = np.empty(len(edge_coords) * 6, dtype=np.int32)
    result = native(
        edge_coords.ctypes.data_as(POINTER(c_int)),
        edge_axes.ctypes.data_as(POINTER(c_int)),
        edge_negative.ctypes.data_as(POINTER(c_int)),
        c_int(len(edge_coords)),
        ids.ctypes.data_as(POINTER(c_int)),
        c_int(resolution),
        faces.ctypes.data_as(POINTER(c_int)),
        c_int(len(faces)),
    )
    return faces[: result * 3].reshape(-1, 3) if result >= 0 else None


def solve_cell_qef_batch_rust(
    cells: list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]],
) -> np.ndarray | None:
    """Solve packed dual-contouring cell QEFs using the native Rust kernel."""
    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_solve_cell_qef_batch", None) if lib else None
    if native is None or not cells:
        return None

    points: list[np.ndarray] = []
    normals: list[np.ndarray] = []
    minima = np.empty((len(cells), 3), dtype=np.float64)
    maxima = np.empty((len(cells), 3), dtype=np.float64)
    offsets = np.empty(len(cells) + 1, dtype=np.uintp)
    offsets[0] = 0
    for index, (p_cross, n_cross, c_min, c_max) in enumerate(cells):
        p_arr = np.asarray(p_cross, dtype=np.float64)
        n_arr = np.asarray(n_cross, dtype=np.float64)
        min_arr = np.asarray(c_min, dtype=np.float64)
        max_arr = np.asarray(c_max, dtype=np.float64)
        if (
            p_arr.ndim != 2
            or p_arr.shape[1] != 3
            or p_arr.shape[0] == 0
            or n_arr.shape != p_arr.shape
            or min_arr.shape != (3,)
            or max_arr.shape != (3,)
        ):
            return None
        points.append(p_arr)
        normals.append(n_arr)
        minima[index] = min_arr
        maxima[index] = max_arr
    crossing_counts = np.fromiter(map(len, points), dtype=np.uintp, count=len(points))
    offsets[1:] = np.cumsum(crossing_counts, dtype=np.uintp)

    packed_points = np.concatenate(points).reshape(-1)
    packed_normals = np.concatenate(normals).reshape(-1)
    packed_bounds = np.ascontiguousarray(np.concatenate((minima, maxima), axis=1).reshape(-1))
    vertices = np.empty((len(cells), 3), dtype=np.float64)
    rc = native(
        packed_points.ctypes.data_as(POINTER(c_double)),
        packed_normals.ctypes.data_as(POINTER(c_double)),
        offsets.ctypes.data_as(POINTER(c_size_t)),
        c_size_t(len(cells)),
        packed_bounds.ctypes.data_as(POINTER(c_double)),
        vertices.ctypes.data_as(POINTER(c_double)),
    )
    return vertices if rc == 0 else None


def qef_cell_grouped_rust(
    points: np.ndarray,
    normals: np.ndarray,
    cell_keys: np.ndarray,
    offsets: np.ndarray,
    edge_ids: np.ndarray,
    origin: np.ndarray,
    cell_size: np.ndarray,
    margin: np.ndarray,
    resolution: int,
) -> np.ndarray | None:
    """Solve cell QEFs directly from Rust edge groups, without Python cell copies."""
    try:
        pts = np.asarray(points)
        nrms = np.asarray(normals)
        keys = np.asarray(cell_keys)
        group_offsets = np.asarray(offsets)
        selected_edges = np.asarray(edge_ids)
        origin_arr, size_arr, margin_arr = (
            np.ascontiguousarray(value, dtype=np.float64) for value in (origin, cell_size, margin)
        )
        resolution = int(resolution)
        int32, int64 = np.iinfo(np.int32), np.iinfo(np.int64)
        if (
            pts.ndim != 2 or pts.shape[1] != 3 or len(pts) == 0
            or nrms.shape != pts.shape
            or keys.ndim != 1 or len(keys) == 0
            or group_offsets.shape != (len(keys) + 1,)
            or selected_edges.ndim != 1 or len(selected_edges) == 0
            or any(not np.issubdtype(value.dtype, np.integer) for value in (keys, group_offsets, selected_edges))
            or (keys.size and (np.any(keys < 0) or np.any(keys > int64.max)))
            or any(value.size and (np.any(value < int32.min) or np.any(value > int32.max)) for value in (group_offsets, selected_edges))
            or group_offsets[0] != 0 or group_offsets[-1] != len(selected_edges)
            or np.any(np.diff(group_offsets) <= 0)
            or np.any(selected_edges < 0) or np.any(selected_edges >= len(pts))
            or origin_arr.shape != (3,) or size_arr.shape != (3,) or margin_arr.shape != (3,)
            or resolution < 2 or resolution > int32.max or len(pts) > int32.max
            or len(keys) > int32.max or len(selected_edges) > int32.max
            or np.any(keys >= (resolution - 1) ** 3)
            or not np.isfinite(pts).all() or not np.isfinite(nrms).all()
            or not np.isfinite(origin_arr).all() or not np.isfinite(size_arr).all() or not np.isfinite(margin_arr).all()
            or np.any(size_arr <= 0) or np.any(margin_arr < 0) or np.any(margin_arr >= size_arr * 0.5)
        ):
            return None
        packed_points = np.ascontiguousarray(pts, dtype=np.float64)
        packed_normals = np.ascontiguousarray(nrms, dtype=np.float64)
        packed_keys = np.ascontiguousarray(keys, dtype=np.int64)
        packed_offsets = np.ascontiguousarray(group_offsets, dtype=np.int32)
        packed_edges = np.ascontiguousarray(selected_edges, dtype=np.int32)
    except (TypeError, ValueError, OverflowError):
        return None
    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_solve_grouped_cell_qef", None) if lib else None
    if native is None:
        return None
    vertices = np.empty((len(packed_keys), 3), dtype=np.float64)
    rc = native(
        packed_points.ctypes.data_as(POINTER(c_double)),
        packed_normals.ctypes.data_as(POINTER(c_double)),
        c_int(len(packed_points)),
        packed_keys.ctypes.data_as(POINTER(ctypes.c_longlong)),
        packed_offsets.ctypes.data_as(POINTER(c_int)),
        packed_edges.ctypes.data_as(POINTER(c_int)),
        c_int(len(packed_edges)),
        c_int(len(packed_keys)),
        origin_arr.ctypes.data_as(POINTER(c_double)),
        size_arr.ctypes.data_as(POINTER(c_double)),
        margin_arr.ctypes.data_as(POINTER(c_double)),
        c_int(resolution),
        vertices.ctypes.data_as(POINTER(c_double)),
    )
    return vertices if rc == 0 else None


def rust_version() -> str:
    """Return the native Rust library version or 'Python Fallback'."""
    lib = _get_rust_lib()
    if lib:
        raw = lib.s2c_rust_version()
        if raw:
            text: str = raw.decode("utf-8", errors="replace")
            return text
    return "Python Fallback (NumPy Engine)"


def compute_bounding_box_fast(points: np.ndarray) -> dict[str, Any]:
    """Compute axis-aligned bounding box and extents using native Rust if available."""
    pts = np.ascontiguousarray(points, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] != 3 or pts.shape[0] == 0:
        raise ValueError("points must be a non-empty (N, 3) array")

    lib = _get_rust_lib()
    if lib:
        res = BoundingBoxResultC()
        c_pts = pts.ctypes.data_as(POINTER(c_double))
        count = c_int(pts.size)
        rc = lib.s2c_rust_bounding_box(c_pts, count, ctypes.byref(res))
        if rc == 0:
            return {
                "min": [res.min_x, res.min_y, res.min_z],
                "max": [res.max_x, res.max_y, res.max_z],
                "center": [res.center_x, res.center_y, res.center_z],
                "extents": [res.extent_x, res.extent_y, res.extent_z],
                "engine": "rust",
            }

    # Python / NumPy fallback
    min_pt = pts.min(axis=0)
    max_pt = pts.max(axis=0)
    extents = max_pt - min_pt
    center = (min_pt + max_pt) * 0.5
    return {
        "min": min_pt.tolist(),
        "max": max_pt.tolist(),
        "center": center.tolist(),
        "extents": extents.tolist(),
        "engine": "numpy",
    }


def voxel_downsample_rust(points: np.ndarray, voxel_size: float) -> np.ndarray | None:
    """Use native voxel centroids, or return None for an unavailable or rejected call."""
    pts = np.ascontiguousarray(points, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] != 3 or not len(pts) or pts.size > np.iinfo(np.int32).max:
        return None
    if not np.isfinite(pts).all() or not np.isfinite(voxel_size) or voxel_size <= 0:
        return None
    lib = _get_rust_lib()
    if lib is None:
        return None
    output = np.empty_like(pts)
    out_count = c_int(0)
    rc = lib.s2c_rust_voxel_downsample(
        pts.ctypes.data_as(POINTER(c_double)),
        c_int(pts.size),
        c_double(voxel_size),
        output.ctypes.data_as(POINTER(c_double)),
        c_int(output.size),
        ctypes.byref(out_count),
    )
    if rc != 0 or out_count.value <= 0 or out_count.value > output.size or out_count.value % 3:
        return None
    result = output[: out_count.value // 3]
    return result if np.isfinite(result).all() else None


def voxel_downsample_fast(points: np.ndarray, voxel_size: float) -> np.ndarray:
    """Return deterministically ordered voxel centroids on either backend."""
    try:
        pts = np.asarray(points, dtype=np.float64)
        voxel = float(voxel_size)
    except (TypeError, ValueError, OverflowError) as exc:
        raise ValueError("Points and voxel size must be numeric") from exc
    if pts.ndim != 2 or pts.shape[1] != 3:
        raise ValueError("Points must have shape Nx3")
    if not np.isfinite(pts).all():
        raise ValueError("Points must be finite")
    if not np.isfinite(voxel) or voxel <= 0:
        raise ValueError("Voxel size must be finite and positive")
    pts = np.ascontiguousarray(pts)
    if pts.shape[0] == 0:
        return pts.copy()

    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        scaled = np.floor(pts / voxel)
    i64 = np.iinfo(np.int64)
    if (
        not np.isfinite(scaled).all()
        or np.any(scaled < i64.min)
        or np.any(scaled >= i64.max)
    ):
        raise ValueError("Voxel coordinates exceed the supported integer range")

    lib = _get_rust_lib()
    if lib is not None:
        out_cap = pts.size
        out_buf = (c_double * out_cap)()
        out_count = c_int(0)
        c_pts = pts.ctypes.data_as(POINTER(c_double))
        rc = lib.s2c_rust_voxel_downsample(
            c_pts,
            c_int(pts.size),
            c_double(voxel_size),
            out_buf,
            c_int(out_cap),
            ctypes.byref(out_count),
        )
        if rc == 0 and out_count.value > 0:
            count = out_count.value // 3
            raw = np.frombuffer(
                memoryview(out_buf), dtype=np.float64, count=out_count.value
            )
            res_arr: np.ndarray = np.array(raw.reshape((count, 3)), copy=True)
            return res_arr

    # Sort keys once, then reduce contiguous groups. This matches the native
    # centroid and lexicographic ordering without per-point Python objects.
    keys = scaled.astype(np.int64)
    order = np.lexsort((keys[:, 2], keys[:, 1], keys[:, 0]))
    sorted_keys = keys[order]
    sorted_points = pts[order]
    starts = np.r_[
        0, np.flatnonzero(np.any(sorted_keys[1:] != sorted_keys[:-1], axis=1)) + 1
    ]
    sums = np.add.reduceat(sorted_points, starts, axis=0)
    counts = np.diff(np.r_[starts, len(pts)])[:, None]
    fallback_arr: np.ndarray = np.asarray(sums / counts, dtype=np.float64)
    return fallback_arr


def unique_voxel_first_indices(voxel_coords: np.ndarray) -> np.ndarray:
    """Return first point index per voxel, ordered lexicographically by voxel."""
    coords = np.asarray(voxel_coords)
    if (
        coords.ndim != 2
        or coords.shape[1] != 3
        or not np.issubdtype(coords.dtype, np.integer)
    ):
        raise ValueError("Voxel coordinates must be an integer Nx3 array")
    if coords.size == 0:
        return np.empty(0, dtype=np.intp)
    limits = np.iinfo(np.int32)
    if np.any(coords < limits.min) or np.any(coords > limits.max):
        raise ValueError("Voxel coordinates exceed the supported integer range")
    coords = np.ascontiguousarray(coords, dtype=np.int32)

    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_voxel_first_indices", None) if lib else None
    if native is not None:
        out_buf = (c_int * len(coords))()
        out_count = c_int(0)
        rc = native(
            coords.ctypes.data_as(POINTER(c_int)),
            c_int(len(coords)),
            out_buf,
            c_int(len(coords)),
            ctypes.byref(out_count),
        )
        if rc == 0:
            return np.frombuffer(
                memoryview(out_buf), dtype=np.int32, count=out_count.value
            ).astype(np.intp, copy=True)

    return np.unique(coords, axis=0, return_index=True)[1]


def sensor_ray_voxels_rust(
    points: np.ndarray,
    origin: np.ndarray,
    voxel_size: float,
    inv_voxel_size: float,
) -> tuple[np.ndarray, np.ndarray] | None:
    """Return per-ray Rust voxel arrays, or None when exact Python arithmetic is required."""
    pts = np.ascontiguousarray(points, dtype=np.float32)
    org = np.ascontiguousarray(origin, dtype=np.float32)
    if pts.ndim != 2 or pts.shape[1] != 3 or org.shape != (3,) or len(pts) > 999:
        return None
    if not len(pts):
        return np.empty((0, 2000, 3), dtype=np.int32), np.empty(0, dtype=np.uintp)
    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_sensor_ray_voxels", None) if lib else None
    if native is None:
        return None
    coords = np.empty((len(pts), 2000, 3), dtype=np.int32)
    counts = np.empty(len(pts), dtype=np.uintp)
    rc = native(
        pts.ctypes.data_as(POINTER(ctypes.c_float)),
        c_int(len(pts)),
        org.ctypes.data_as(POINTER(ctypes.c_float)),
        c_double(voxel_size),
        c_double(inv_voxel_size),
        coords.ctypes.data_as(POINTER(c_int)),
        c_int(coords.size),
        counts.ctypes.data_as(POINTER(c_size_t)),
    )
    return (coords, counts) if rc == 0 else None


def sensor_ray_voxels_cuda(
    points: np.ndarray,
    origin: np.ndarray,
    voxel_size: float,
    inv_voxel_size: float,
) -> tuple[np.ndarray, np.ndarray] | None:
    """Generate exact ordered ray voxels on CUDA; return None on unavailable CUDA."""
    try:
        import torch

        from .gpu_runtime import cuda_is_usable

        if not cuda_is_usable(torch):
            return None
        pts = np.ascontiguousarray(points, dtype=np.float32)
        org = np.ascontiguousarray(origin, dtype=np.float32)
        if pts.ndim != 2 or pts.shape[1] != 3 or org.shape != (3,) or len(pts) > 999:
            return None
        if not len(pts):
            return np.empty((0, 2000, 3), dtype=np.int32), np.empty(0, dtype=np.uintp)

        units = np.zeros_like(pts)
        times = np.zeros((len(pts), 2000), dtype=np.float32)
        counts = np.zeros(len(pts), dtype=np.int32)
        ray_step = voxel_size * 0.5
        for i, point in enumerate(pts):
            direction = point - org
            dist = float(np.linalg.norm(direction))
            if not np.isfinite(dist) or dist < voxel_size * 2.0:
                continue
            max_t = dist - voxel_size * 1.5
            if max_t <= 0.0:
                continue
            units[i] = direction / dist
            cur_t = max(voxel_size, max_t - ray_step * 2000)
            steps = 0
            while cur_t < max_t and steps < 2000:
                times[i, steps] = cur_t
                steps += 1
                cur_t += ray_step
            counts[i] = steps
        max_count = int(counts.max(initial=0))
        coords = np.empty((len(pts), 2000, 3), dtype=np.int32)
        if max_count:
            device = torch.device("cuda")
            unit_gpu = torch.as_tensor(units, device=device)
            time_gpu = torch.as_tensor(times[:, :max_count], device=device)
            origin_gpu = torch.as_tensor(org, device=device)
            scale_gpu = torch.as_tensor(inv_voxel_size, dtype=torch.float32, device=device)
            scaled_gpu = (
                origin_gpu[None, None, :] + unit_gpu[:, None, :] * time_gpu[:, :, None]
            ) * scale_gpu
            if not bool(
                torch.isfinite(scaled_gpu).all()
                and (scaled_gpu >= np.float32(np.iinfo(np.int32).min)).all()
                and (scaled_gpu < np.float32(2_147_483_648.0)).all()
            ):
                return None
            coords_gpu = torch.floor(scaled_gpu).to(torch.int32)
            coords_host = coords_gpu.cpu().numpy()
            for i, count in enumerate(counts):
                seen: set[tuple[int, int, int]] = set()
                unique_count = 0
                for raw in coords_host[i, : int(count)]:
                    coord = (int(raw[0]), int(raw[1]), int(raw[2]))
                    if coord not in seen:
                        seen.add(coord)
                        coords[i, unique_count] = raw
                        unique_count += 1
                counts[i] = unique_count
        return coords, counts.astype(np.uintp)
    except Exception:
        return None


def connected_components_fast(
    points: np.ndarray, radius: float, min_points: int
) -> np.ndarray | None:
    """Return size-ordered Rust radius components, or None when unavailable."""
    pts = np.ascontiguousarray(points, dtype=np.float64)
    try:
        radius = float(radius)
        min_points = int(min_points)
    except (TypeError, ValueError, OverflowError):
        return None
    if (
        pts.ndim != 2
        or pts.shape[1] != 3
        or not np.isfinite(pts).all()
        or not np.isfinite(radius)
        or radius <= 0
        or min_points <= 0
    ):
        return None
    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_connected_components", None) if lib else None
    if native is None:
        return None
    labels = (c_int * len(pts))()
    rc = native(
        pts.ctypes.data_as(POINTER(c_double)),
        c_int(len(pts)),
        c_double(radius),
        c_int(min_points),
        labels,
        c_int(len(pts)),
    )
    if rc != 0:
        return None
    return np.frombuffer(memoryview(labels), dtype=np.int32, count=len(pts)).copy()


def mesh_boundary_successors_fast(
    faces: np.ndarray, vertex_count: int
) -> tuple[np.ndarray, np.ndarray] | None:
    """Return Rust boundary successors and source order, or None if unavailable."""
    try:
        raw_faces = np.asarray(faces)
        vertex_count = int(vertex_count)
        if not np.issubdtype(raw_faces.dtype, np.integer):
            return None
        if raw_faces.size and (
            raw_faces.min() < 0 or raw_faces.max() >= vertex_count
            or raw_faces.max() > np.iinfo(np.int32).max
        ):
            return None
        face_array = np.ascontiguousarray(raw_faces, dtype=np.int32)
    except (TypeError, ValueError, OverflowError):
        return None
    if (
        face_array.ndim != 2
        or face_array.shape[1] != 3
        or vertex_count < 0
        or len(face_array) > np.iinfo(np.int32).max
        or face_array.size > np.iinfo(np.int32).max
        or vertex_count > np.iinfo(np.int32).max
        or np.any(face_array < 0)
        or np.any(face_array >= vertex_count)
    ):
        return None
    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_mesh_boundary_successors", None) if lib else None
    if native is None:
        return None
    successors = (c_int * vertex_count)()
    order = (c_int * vertex_count)()
    out_count = c_int(0)
    rc = native(
        face_array.ctypes.data_as(POINTER(c_int)),
        c_int(len(face_array)),
        c_int(vertex_count),
        successors,
        order,
        ctypes.byref(out_count),
    )
    if rc != 0:
        return None
    return (
        np.frombuffer(memoryview(successors), dtype=np.int32, count=vertex_count).copy(),
        np.frombuffer(memoryview(order), dtype=np.int32, count=out_count.value).copy(),
    )


def connected_face_components_fast(
    face_count: int, adjacent_face_pairs: np.ndarray
) -> tuple[int, np.ndarray] | None:
    """Return Rust connected-face labels when the native library supports them."""
    if isinstance(face_count, bool) or not isinstance(face_count, (int, np.integer)):
        return None
    face_count = int(face_count)
    if face_count <= 0 or face_count > np.iinfo(np.int32).max:
        return None
    pairs = np.asarray(adjacent_face_pairs)
    if (
        pairs.ndim != 2
        or pairs.shape[1:] != (2,)
        or not np.issubdtype(pairs.dtype, np.integer)
        or len(pairs) > np.iinfo(np.int32).max
        or np.any(pairs < 0)
        or np.any(pairs >= face_count)
    ):
        return None
    pairs = np.ascontiguousarray(pairs, dtype=np.int64)
    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_face_components", None) if lib else None
    if native is None:
        return None
    labels = (c_int * face_count)()
    component_count = c_int(0)
    rc = native(
        pairs.ctypes.data_as(POINTER(ctypes.c_longlong)),
        c_int(len(pairs)),
        c_int(face_count),
        labels,
        ctypes.byref(component_count),
    )
    if rc != 0:
        return None
    return component_count.value, np.frombuffer(memoryview(labels), dtype=np.int32).copy()


def plane_ransac_fast(
    points: np.ndarray,
    distance_threshold: float = 0.05,
    max_iterations: int = 100,
) -> tuple[np.ndarray, float, int]:
    """Fit dominant plane using native Rust RANSAC algorithm.

    Returns:
        (normal, d, inlier_count) where plane equation is normal . p + d = 0
    """
    pts = np.ascontiguousarray(points, dtype=np.float64)
    if pts.shape[0] < 3:
        raise ValueError("At least 3 points required for plane fitting")

    lib = _get_rust_lib()
    if lib:
        res = PlaneRansacResultC()
        c_pts = pts.ctypes.data_as(POINTER(c_double))
        rc = lib.s2c_rust_plane_ransac(
            c_pts,
            c_int(pts.size),
            c_double(distance_threshold),
            c_int(max_iterations),
            ctypes.byref(res),
        )
        if rc == 0:
            norm = np.array(
                [res.normal_x, res.normal_y, res.normal_z], dtype=np.float64
            )
            return norm, float(res.d), int(res.inlier_count)

    # Python fallback
    best_inliers = 0
    best_plane = (np.array([0.0, 0.0, 1.0]), 0.0)
    n = len(pts)
    step = max(1, n // 3)
    for it in range(min(max_iterations, 200)):
        i1 = (it * 17 + 1) % n
        i2 = (i1 + step) % n
        i3 = (i2 + step) % n
        if i1 == i2 or i2 == i3 or i1 == i3:
            continue
        v1 = pts[i2] - pts[i1]
        v2 = pts[i3] - pts[i1]
        normal = np.cross(v1, v2)
        norm_val = np.linalg.norm(normal)
        if norm_val < 1e-9:
            continue
        normal /= norm_val
        d = -float(np.dot(normal, pts[i1]))
        dists = np.abs(np.dot(pts, normal) + d)
        inliers = int(np.sum(dists <= distance_threshold))
        if inliers > best_inliers:
            best_inliers = inliers
            best_plane = (normal, d)

    return best_plane[0], best_plane[1], best_inliers


def fit_cylinder_ransac_fast(
    points: np.ndarray,
    distance_threshold: float = 0.5,
    max_iterations: int = 50,
) -> dict[str, Any] | None:
    """Fast deterministic cylinder RANSAC on flat [N, 3] points returning axis, center, radius, and inliers."""
    pts = np.ascontiguousarray(points, dtype=np.float64)
    if pts.shape[0] < 6:
        return None

    lib = _get_rust_lib()
    if lib and hasattr(lib, "s2c_rust_cylinder_ransac"):
        res = CylinderRansacResultC()
        c_pts = pts.ctypes.data_as(POINTER(c_double))
        rc = lib.s2c_rust_cylinder_ransac(
            c_pts,
            c_int(pts.size),
            c_double(distance_threshold),
            c_int(max_iterations),
            ctypes.byref(res),
        )
        if rc == 0:
            return {
                "axis": np.array(
                    [res.axis_x, res.axis_y, res.axis_z], dtype=np.float64
                ),
                "center": np.array(
                    [res.center_x, res.center_y, res.center_z], dtype=np.float64
                ),
                "radius": float(res.radius),
                "inlier_count": int(res.inlier_count),
                "rms_error": float(res.rms_error),
            }

    # Python fallback
    center = np.mean(pts, axis=0)
    best_inliers = 0
    best_res = None
    candidate_axes = [
        np.array([1.0, 0.0, 0.0]),
        np.array([0.0, 1.0, 0.0]),
        np.array([0.0, 0.0, 1.0]),
    ]
    for axis in candidate_axes:
        v = pts - center
        dots = np.dot(v, axis)
        perp = v - np.outer(dots, axis)
        radii = np.linalg.norm(perp, axis=1)
        cand_r = float(np.median(radii))
        if cand_r <= 0:
            continue
        errs = np.abs(radii - cand_r)
        inliers = int(np.sum(errs <= distance_threshold))
        if inliers > best_inliers:
            best_inliers = inliers
            best_res = {
                "axis": axis,
                "center": center,
                "radius": cand_r,
                "inlier_count": inliers,
                "rms_error": float(
                    np.sqrt(np.mean(errs[errs <= distance_threshold] ** 2))
                )
                if inliers > 0
                else 0.0,
            }
    return best_res


def compute_plane_deviations_fast(
    points: np.ndarray,
    normal: np.ndarray,
    d: float,
) -> tuple[np.ndarray, dict[str, float]]:
    """Compute signed distances from points to a plane and return deviations array + summary stats."""
    pts = np.ascontiguousarray(points, dtype=np.float64)
    norm = np.ascontiguousarray(normal, dtype=np.float64)
    n = pts.shape[0]
    out_devs = np.empty(n, dtype=np.float64)

    lib = _get_rust_lib()
    if lib and hasattr(lib, "s2c_rust_plane_deviations"):
        stats = DeviationStatsResultC()
        c_pts = pts.ctypes.data_as(POINTER(c_double))
        c_devs = out_devs.ctypes.data_as(POINTER(c_double))
        rc = lib.s2c_rust_plane_deviations(
            c_pts,
            c_int(pts.size),
            c_double(norm[0]),
            c_double(norm[1]),
            c_double(norm[2]),
            c_double(d),
            c_devs,
            ctypes.byref(stats),
        )
        if rc == 0:
            return out_devs, {
                "min": float(stats.min_deviation),
                "max": float(stats.max_deviation),
                "mean": float(stats.mean_deviation),
                "rms": float(stats.rms_deviation),
            }

    # Python fallback
    devs = np.dot(pts, norm) + d
    return devs, {
        "min": float(np.min(devs)),
        "max": float(np.max(devs)),
        "mean": float(np.mean(devs)),
        "rms": float(np.sqrt(np.mean(devs**2))),
    }


def fit_sphere_ransac_fast(
    points: np.ndarray,
    distance_threshold: float = 0.05,
    max_iterations: int = 100,
) -> dict[str, Any] | None:
    """Fit a 3D sphere using native Rust RANSAC with pure Python/NumPy fallback."""
    pts = np.ascontiguousarray(points, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] != 3 or pts.shape[0] < 4:
        return None

    lib = _get_rust_lib()
    if lib and hasattr(lib, "s2c_rust_sphere_ransac"):
        res = SphereRansacResultC()
        c_pts = pts.ctypes.data_as(POINTER(c_double))
        rc = lib.s2c_rust_sphere_ransac(
            c_pts,
            c_int(pts.size),
            c_double(distance_threshold),
            c_int(max_iterations),
            ctypes.byref(res),
        )
        if rc == 0:
            return {
                "center": np.array(
                    [res.center_x, res.center_y, res.center_z], dtype=np.float64
                ),
                "radius": float(res.radius),
                "inlier_count": int(res.inlier_count),
                "rms_error": float(res.rms_error),
            }

    # Python fallback
    n = pts.shape[0]
    best_res: dict[str, Any] | None = None
    best_inliers = 0
    rng = np.random.default_rng(42)
    for _ in range(min(max(max_iterations, 10), 300)):
        sample_indices = rng.choice(n, size=4, replace=False)
        p1, p2, p3, p4 = pts[sample_indices]
        a_mat = 2.0 * np.array([p2 - p1, p3 - p1, p4 - p1], dtype=np.float64)
        b_vec = np.array(
            [
                float(np.dot(p2, p2) - np.dot(p1, p1)),
                float(np.dot(p3, p3) - np.dot(p1, p1)),
                float(np.dot(p4, p4) - np.dot(p1, p1)),
            ],
            dtype=np.float64,
        )
        det = float(np.linalg.det(a_mat))
        if abs(det) < 1e-9:
            continue
        center = np.linalg.solve(a_mat, b_vec)
        radius = float(np.linalg.norm(p1 - center))
        if radius <= 0.0 or radius > 10000.0 or not np.isfinite(radius):
            continue
        dists = np.linalg.norm(pts - center, axis=1)
        errs = np.abs(dists - radius)
        inliers = int(np.sum(errs <= distance_threshold))
        if inliers > best_inliers:
            best_inliers = inliers
            best_res = {
                "center": center,
                "radius": radius,
                "inlier_count": inliers,
                "rms_error": float(
                    np.sqrt(np.mean(errs[errs <= distance_threshold] ** 2))
                )
                if inliers > 0
                else 0.0,
            }
    return best_res


def fixture_alignment_candidate_indices_rust(
    sample: np.ndarray,
    target: np.ndarray,
    source_triplets: np.ndarray,
    target_triplets: np.ndarray,
    tolerance: float,
) -> np.ndarray | None:
    """Screen seeded fixture-alignment triplets by rigid-distance parity."""
    try:
        sample = np.ascontiguousarray(sample, dtype=np.float64)
        target = np.ascontiguousarray(target, dtype=np.float64)
        source_triplets = np.ascontiguousarray(source_triplets, dtype=np.int32)
        target_triplets = np.ascontiguousarray(target_triplets, dtype=np.int32)
        tolerance = float(tolerance)
    except (TypeError, ValueError, OverflowError):
        return None
    if (
        sample.ndim != 2
        or sample.shape[1] != 3
        or target.ndim != 2
        or target.shape[1] != 3
        or source_triplets.ndim != 2
        or source_triplets.shape[1] != 3
        or target_triplets.shape != source_triplets.shape
        or len(source_triplets) == 0
        or not math.isfinite(tolerance)
        or tolerance <= 0.0
    ):
        return None
    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_fixture_alignment_candidates", None) if lib else None
    if native is None:
        return None
    out_indices = np.empty(len(source_triplets), dtype=np.int32)
    result_count = native(
        sample.ctypes.data_as(POINTER(c_double)),
        c_int(sample.size),
        target.ctypes.data_as(POINTER(c_double)),
        c_int(target.size),
        source_triplets.ctypes.data_as(POINTER(c_int)),
        target_triplets.ctypes.data_as(POINTER(c_int)),
        c_int(len(source_triplets)),
        c_double(tolerance),
        out_indices.ctypes.data_as(POINTER(c_int)),
    )
    if result_count < 0 or result_count > len(out_indices):
        return None
    return out_indices[:result_count].copy()


def pocket_pair_candidates_rust(
    normals: np.ndarray,
    distances: np.ndarray,
    has_faces: np.ndarray,
    facet_normals: np.ndarray,
    facet_valid: np.ndarray,
    top_face_in_bounds: np.ndarray,
) -> list[tuple[int, int, float]] | None:
    try:
        raw_normals = np.asarray(normals, dtype=np.float64)
        raw_distances = np.asarray(distances, dtype=np.float64)
        raw_has_faces = np.asarray(has_faces)
        raw_facets = np.asarray(facet_normals, dtype=np.float64)
        raw_facet_valid = np.asarray(facet_valid)
        raw_top_bounds = np.asarray(top_face_in_bounds)
        count = len(raw_distances)
        if (
            count < 2
            or raw_normals.shape != (count, 3)
            or raw_facets.shape != (count, 3)
            or raw_has_faces.shape != (count,)
            or raw_facet_valid.shape != (count,)
            or raw_top_bounds.shape != (count,)
            or count > np.iinfo(np.int32).max
            or any(
                values.size and np.any((values != 0) & (values != 1))
                for values in (raw_has_faces, raw_facet_valid, raw_top_bounds)
            )
        ):
            return None
        packed = (
            np.ascontiguousarray(raw_normals),
            np.ascontiguousarray(raw_distances),
            np.ascontiguousarray(raw_has_faces, dtype=np.uint8),
            np.ascontiguousarray(raw_facets),
            np.ascontiguousarray(raw_facet_valid, dtype=np.uint8),
            np.ascontiguousarray(raw_top_bounds, dtype=np.uint8),
        )
    except (TypeError, ValueError, OverflowError):
        return None
    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_pocket_pair_candidates", None) if lib else None
    if native is None:
        return None
    out_pairs = np.empty((count, 2), dtype=np.int32)
    out_depths = np.empty(count, dtype=np.float64)
    result = native(
        packed[0].ctypes.data_as(POINTER(c_double)),
        packed[1].ctypes.data_as(POINTER(c_double)),
        packed[2].ctypes.data_as(POINTER(c_ubyte)),
        packed[3].ctypes.data_as(POINTER(c_double)),
        packed[4].ctypes.data_as(POINTER(c_ubyte)),
        packed[5].ctypes.data_as(POINTER(c_ubyte)),
        c_int(count),
        out_pairs.ctypes.data_as(POINTER(c_int)),
        out_depths.ctypes.data_as(POINTER(c_double)),
    )
    if result < 0 or result > count:
        return None
    return [
        (int(floor), int(top), float(depth))
        for (floor, top), depth in zip(out_pairs[:result], out_depths[:result])
    ]


def point_segment_distances_2d_rust(
    points: np.ndarray, segments: np.ndarray
) -> np.ndarray | None:
    """Compute exact 2D point-to-segment distances through the optional Rust ABI."""
    try:
        pts = np.ascontiguousarray(points, dtype=np.float64)
        lines = np.ascontiguousarray(segments, dtype=np.float64)
    except (TypeError, ValueError, OverflowError):
        return None
    if (
        pts.ndim != 2
        or pts.shape[1] != 2
        or lines.ndim != 3
        or lines.shape[1:] != (2, 2)
        or not len(pts)
        or not len(lines)
        or pts.size > np.iinfo(np.int32).max
        or lines.size > np.iinfo(np.int32).max
    ):
        return None
    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_point_segment_distances_2d", None) if lib else None
    if native is None:
        return None
    distances = np.empty(len(pts), dtype=np.float64)
    rc = native(
        pts.ctypes.data_as(POINTER(c_double)),
        c_int(pts.size),
        lines.ctypes.data_as(POINTER(c_double)),
        c_int(lines.size),
        distances.ctypes.data_as(POINTER(c_double)),
    )
    return distances if rc == 0 and np.isfinite(distances).all() else None


def section_segments_rust(
    vertices: np.ndarray,
    faces: np.ndarray,
    origin: np.ndarray,
    normal: np.ndarray,
    plane_tolerance_mm: float,
) -> tuple[np.ndarray, int, int] | None:
    """Compute exact mesh/plane intersections through the optional Rust ABI."""
    try:
        points = np.ascontiguousarray(vertices, dtype=np.float64)
        raw_triangles = np.asarray(faces)
        if not np.issubdtype(raw_triangles.dtype, np.integer):
            return None
        triangles = np.ascontiguousarray(raw_triangles, dtype=np.int64)
        plane_origin = np.ascontiguousarray(origin, dtype=np.float64)
        plane_normal = np.ascontiguousarray(normal, dtype=np.float64)
        tolerance = float(plane_tolerance_mm)
    except (TypeError, ValueError, OverflowError):
        return None
    if (
        points.ndim != 2
        or points.shape[1] != 3
        or triangles.ndim != 2
        or triangles.shape[1] != 3
        or not len(points)
        or not len(triangles)
        or plane_origin.shape != (3,)
        or plane_normal.shape != (3,)
        or not np.isfinite(points).all()
        or not np.isfinite(plane_origin).all()
        or not np.isfinite(plane_normal).all()
        or not np.isfinite(tolerance)
        or tolerance < 0.0
        or np.any(triangles < 0)
        or np.any(triangles >= len(points))
        or points.size > np.iinfo(np.int32).max
        or triangles.size > np.iinfo(np.int32).max // 2
    ):
        return None
    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_section_segments", None) if lib else None
    if native is None:
        return None
    output = np.empty((len(triangles), 2, 3), dtype=np.float64)
    counts = np.zeros(3, dtype=np.int32)
    rc = native(
        points.ctypes.data_as(POINTER(c_double)),
        c_int(points.size),
        triangles.ctypes.data_as(POINTER(c_int64)),
        c_int(triangles.size),
        plane_origin.ctypes.data_as(POINTER(c_double)),
        plane_normal.ctypes.data_as(POINTER(c_double)),
        c_double(tolerance),
        output.ctypes.data_as(POINTER(c_double)),
        c_int(output.size),
        counts.ctypes.data_as(POINTER(c_int)),
    )
    if rc != 0 or counts[0] < 0 or counts[0] > len(triangles):
        return None
    segments = output[: counts[0]]
    if not np.isfinite(segments).all():
        return None
    return segments, int(counts[1]), int(counts[2])


def point_triangle_minima_indexed_rust(
    points: Any,
    vertices: Any,
    faces: Any,
    query_ids: Any,
    face_ids: Any,
    minima: Any,
) -> bool:
    try:
        queries = np.ascontiguousarray(points, dtype=np.float64)
        vertex_values = np.ascontiguousarray(vertices, dtype=np.float64)
        face_values = np.asarray(faces)
        query_values = np.asarray(query_ids)
        face_id_values = np.asarray(face_ids)
        output = np.asarray(minima)
        if not all(
            np.issubdtype(values.dtype, np.integer)
            for values in (face_values, query_values, face_id_values)
        ):
            return False
        face_values = np.ascontiguousarray(face_values, dtype=np.int64)
        query_values = np.ascontiguousarray(query_values, dtype=np.int64)
        face_id_values = np.ascontiguousarray(face_id_values, dtype=np.int64)
    except (TypeError, ValueError, OverflowError):
        return False

    int_max = np.iinfo(np.int32).max
    if (
        queries.ndim != 2
        or queries.shape[1] != 3
        or vertex_values.ndim != 2
        or vertex_values.shape[1] != 3
        or face_values.ndim != 2
        or face_values.shape[1] != 3
        or not len(queries)
        or not len(vertex_values)
        or not len(face_values)
        or query_values.ndim != 1
        or face_id_values.ndim != 1
        or not len(query_values)
        or len(query_values) != len(face_id_values)
        or output.dtype != np.float64
        or output.shape != (len(queries),)
        or not output.flags.c_contiguous
        or np.isnan(output).any()
        or queries.size > int_max
        or vertex_values.size > int_max
        or face_values.size > int_max
        or len(query_values) > int_max
    ):
        return False

    lib = _get_rust_lib()
    native = (
        getattr(lib, "s2c_rust_indexed_point_triangle_minima", None) if lib else None
    )
    if native is None:
        return False
    if native.argtypes is None:
        native.argtypes = [
            POINTER(c_double),
            c_int,
            POINTER(c_double),
            c_int,
            POINTER(c_int64),
            c_int,
            POINTER(c_int64),
            POINTER(c_int64),
            c_int,
            POINTER(c_double),
        ]
        native.restype = c_int
    rc = native(
        queries.ctypes.data_as(POINTER(c_double)),
        c_int(queries.size),
        vertex_values.ctypes.data_as(POINTER(c_double)),
        c_int(vertex_values.size),
        face_values.ctypes.data_as(POINTER(c_int64)),
        c_int(face_values.size),
        query_values.ctypes.data_as(POINTER(c_int64)),
        face_id_values.ctypes.data_as(POINTER(c_int64)),
        c_int(len(query_values)),
        output.ctypes.data_as(POINTER(c_double)),
    )
    return bool(rc == 0)


def triangle_visibility_batch_rust_available() -> bool:
    lib = _get_rust_lib()
    return bool(lib and getattr(lib, "s2c_rust_classify_triangle_visibility_batch", None))


def classify_triangle_visibility_batch_rust(
    triangles_uv: Any,
    triangle_depths: Any,
    image_width: int,
    image_height: int,
    sample_step: int,
    occlusion_depth: Any,
    max_checks: int,
) -> tuple[int, Any, Any] | None:
    try:
        uv = np.ascontiguousarray(triangles_uv, dtype=np.float64)
        depths = np.ascontiguousarray(triangle_depths, dtype=np.float64)
        occlusion = np.asarray(occlusion_depth)
    except (TypeError, ValueError, OverflowError):
        return None
    int_max = np.iinfo(np.int32).max
    if (
        uv.ndim != 3
        or uv.shape[1:] != (3, 2)
        or depths.shape != (len(uv), 3)
        or not np.isfinite(uv).all()
        or not np.isfinite(depths).all()
        or np.any(depths <= 0.0)
        or not isinstance(image_width, (int, np.integer))
        or not isinstance(image_height, (int, np.integer))
        or not isinstance(sample_step, (int, np.integer))
        or not isinstance(max_checks, (int, np.integer))
        or not 0 < image_width <= int_max
        or not 0 < image_height <= int_max
        or not 0 < sample_step <= int_max
        or not 0 <= max_checks <= int_max
        or occlusion.dtype != np.float64
        or occlusion.ndim != 1
        or not occlusion.flags.c_contiguous
        or np.shares_memory(occlusion, uv)
        or np.shares_memory(occlusion, depths)
    ):
        return None
    grid_width = (image_width + sample_step - 1) // sample_step
    grid_height = (image_height + sample_step - 1) // sample_step
    if occlusion.size < grid_width * grid_height:
        return None
    if not len(uv):
        return 0, np.empty(0, dtype=bool), np.empty(0, dtype=bool)
    lib = _get_rust_lib()
    native = (
        getattr(lib, "s2c_rust_classify_triangle_visibility_batch", None)
        if lib
        else None
    )
    if native is None:
        return None
    if native.argtypes is None:
        native.argtypes = [
            POINTER(c_double),
            POINTER(c_double),
            c_size_t,
            c_int,
            c_int,
            c_int,
            c_int,
            POINTER(c_double),
            c_size_t,
            POINTER(c_ubyte),
            POINTER(c_ubyte),
        ]
        native.restype = c_int
    visible = np.zeros(len(uv), dtype=np.uint8)
    hidden = np.zeros(len(uv), dtype=np.uint8)
    result = native(
        uv.ctypes.data_as(POINTER(c_double)),
        depths.ctypes.data_as(POINTER(c_double)),
        c_size_t(len(uv)),
        c_int(image_width),
        c_int(image_height),
        c_int(sample_step),
        c_int(max_checks),
        occlusion.ctypes.data_as(POINTER(c_double)),
        c_size_t(occlusion.size),
        visible.ctypes.data_as(POINTER(c_ubyte)),
        hidden.ctypes.data_as(POINTER(c_ubyte)),
    )
    if result < 0:
        return None
    return int(result), visible.view(np.bool_), hidden.view(np.bool_)


def classify_photo_depth_ties_rust(
    faces: Any, cells: Any, depths: Any, tolerances: Any
) -> Any | None:
    try:
        raw_faces = np.asarray(faces)
        raw_cells = None if cells is None else np.asarray(cells)
        raw_depths = np.asarray(depths, dtype=np.float64)
        raw_tolerances = np.asarray(tolerances, dtype=np.float64)
    except (TypeError, ValueError, OverflowError):
        return None
    if (
        raw_faces.ndim != 2
        or raw_faces.shape[1:] != (3,)
        or not np.issubdtype(raw_faces.dtype, np.integer)
        or raw_depths.shape != (len(raw_faces),)
        or raw_tolerances.ndim > 1
        or (raw_tolerances.ndim == 1 and raw_tolerances.shape != (len(raw_faces),))
        or not np.isfinite(raw_depths).all()
        or not np.isfinite(raw_tolerances).all()
        or np.any(raw_tolerances < 0.0)
        or (raw_cells is not None and raw_cells.shape != (len(raw_faces),))
        or (
            raw_cells is not None
            and not np.issubdtype(raw_cells.dtype, np.integer)
        )
        or (
            np.issubdtype(raw_faces.dtype, np.unsignedinteger)
            and np.any(raw_faces > np.iinfo(np.int64).max)
        )
        or (
            raw_cells is not None
            and np.issubdtype(raw_cells.dtype, np.unsignedinteger)
            and np.any(raw_cells > np.iinfo(np.int64).max)
        )
    ):
        return None
    face_values = np.ascontiguousarray(raw_faces, dtype=np.int64)
    depth_values = np.ascontiguousarray(raw_depths, dtype=np.float64)
    if raw_tolerances.ndim == 0:
        tolerance_values = np.full(len(face_values), raw_tolerances, dtype=np.float64)
    else:
        tolerance_values = np.ascontiguousarray(raw_tolerances, dtype=np.float64)
    cell_values = (
        np.empty(0, dtype=np.int64)
        if raw_cells is None
        else np.ascontiguousarray(raw_cells, dtype=np.int64)
    )
    tied = np.zeros(len(face_values), dtype=np.uint8)
    if not len(face_values):
        return tied.view(np.bool_)
    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_classify_photo_depth_ties", None) if lib else None
    if native is None:
        return None
    if native.argtypes is None:
        native.argtypes = [
            POINTER(c_int64),
            POINTER(c_int64),
            POINTER(c_double),
            POINTER(c_double),
            c_size_t,
            c_int,
            POINTER(c_ubyte),
        ]
        native.restype = c_int
    result = native(
        face_values.ctypes.data_as(POINTER(c_int64)),
        cell_values.ctypes.data_as(POINTER(c_int64)),
        depth_values.ctypes.data_as(POINTER(c_double)),
        tolerance_values.ctypes.data_as(POINTER(c_double)),
        c_size_t(len(face_values)),
        c_int(raw_cells is not None),
        tied.ctypes.data_as(POINTER(c_ubyte)),
    )
    return tied.view(np.bool_) if result == 0 else None


def duplicate_photo_face_keys_rust(
    keys: NDArray[np.int64],
) -> NDArray[np.bool_] | None:
    if keys.ndim != 2 or keys.shape[1] != 9 or keys.dtype != np.int64:
        return None
    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_duplicate_photo_face_keys", None) if lib else None
    if native is None:
        return None
    rows = np.require(keys, requirements=("C", "A"))
    duplicate: NDArray[np.bool_] = np.empty(len(rows), dtype=np.bool_)
    if native.argtypes is None:
        native.argtypes = [POINTER(c_int64), c_size_t, POINTER(c_ubyte)]
        native.restype = c_int
    result = native(
        rows.ctypes.data_as(POINTER(c_int64)),
        c_size_t(len(rows)),
        duplicate.ctypes.data_as(POINTER(c_ubyte)),
    )
    return duplicate if result == 0 else None


def clip_polygons_to_image_rust(
    polygons_uv: Any, polygon_depths: Any, vertex_counts: Any
) -> tuple[Any, Any, Any] | None:
    try:
        uv = np.ascontiguousarray(polygons_uv, dtype=np.float64)
        depths = np.ascontiguousarray(polygon_depths, dtype=np.float64)
        raw_counts = np.asarray(vertex_counts)
    except (TypeError, ValueError, OverflowError):
        return None
    if (
        uv.ndim != 3
        or uv.shape[1:] != (4, 2)
        or depths.shape != uv.shape[:2]
        or raw_counts.shape != (len(uv),)
        or not np.issubdtype(raw_counts.dtype, np.integer)
        or np.any(raw_counts < 0)
        or np.any(raw_counts > 4)
    ):
        return None
    counts = np.ascontiguousarray(raw_counts, dtype=np.int32)
    active = counts >= 3
    for vertex in range(4):
        present = active & (counts > vertex)
        if (
            not np.isfinite(uv[present, vertex]).all()
            or not np.isfinite(depths[present, vertex]).all()
            or np.any(depths[present, vertex] <= 0.0)
        ):
            return None
    if not len(uv):
        return np.empty((0, 8, 2)), np.empty((0, 8)), np.empty(0, dtype=np.int32)
    out_uv = np.empty((len(uv), 8, 2), dtype=np.float64)
    out_depths = np.empty((len(uv), 8), dtype=np.float64)
    out_counts = np.empty(len(uv), dtype=np.int32)
    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_clip_polygons_to_image", None) if lib else None
    if native is None:
        return None
    if native.argtypes is None:
        native.argtypes = [
            POINTER(c_double),
            POINTER(c_double),
            POINTER(c_int),
            c_size_t,
            POINTER(c_double),
            POINTER(c_double),
            POINTER(c_int),
        ]
        native.restype = c_int
    result = native(
        uv.ctypes.data_as(POINTER(c_double)),
        depths.ctypes.data_as(POINTER(c_double)),
        counts.ctypes.data_as(POINTER(c_int)),
        c_size_t(len(uv)),
        out_uv.ctypes.data_as(POINTER(c_double)),
        out_depths.ctypes.data_as(POINTER(c_double)),
        out_counts.ctypes.data_as(POINTER(c_int)),
    )
    if result != 0 or np.any(out_counts < 0) or np.any(out_counts > 8):
        return None
    return out_uv, out_depths, out_counts


def clip_rasterize_polygons_to_image_rust(
    polygons_uv: Any,
    polygon_depths: Any,
    vertex_counts: Any,
    image_width: int,
    image_height: int,
    sample_step: int,
    depth_buffer: Any,
    max_checks: int,
) -> int | None:
    try:
        uv = np.ascontiguousarray(polygons_uv, dtype=np.float64)
        depths = np.ascontiguousarray(polygon_depths, dtype=np.float64)
        raw_counts = np.asarray(vertex_counts)
        output = np.asarray(depth_buffer)
    except (TypeError, ValueError, OverflowError):
        return None
    int_max = np.iinfo(np.int32).max
    if (
        uv.ndim != 3
        or uv.shape[1:] != (4, 2)
        or depths.shape != uv.shape[:2]
        or raw_counts.shape != (len(uv),)
        or not np.issubdtype(raw_counts.dtype, np.integer)
        or np.any(raw_counts < 0)
        or np.any(raw_counts > 4)
        or not isinstance(image_width, (int, np.integer))
        or not isinstance(image_height, (int, np.integer))
        or not isinstance(sample_step, (int, np.integer))
        or not isinstance(max_checks, (int, np.integer))
        or not 0 < image_width <= int_max
        or not 0 < image_height <= int_max
        or not 0 < sample_step <= int_max
        or not 0 <= max_checks <= int_max
        or output.dtype != np.float64
        or output.ndim != 1
        or not output.flags.c_contiguous
        or not output.flags.writeable
        or np.shares_memory(output, uv)
        or np.shares_memory(output, depths)
    ):
        return None
    counts = np.ascontiguousarray(raw_counts, dtype=np.int32)
    active = counts >= 3
    for vertex in range(4):
        present = active & (counts > vertex)
        if (
            not np.isfinite(uv[present, vertex]).all()
            or not np.isfinite(depths[present, vertex]).all()
            or np.any(depths[present, vertex] <= 0.0)
        ):
            return None
    grid_width = (image_width + sample_step - 1) // sample_step
    grid_height = (image_height + sample_step - 1) // sample_step
    if output.size < grid_width * grid_height:
        return None
    if not len(uv):
        return 0
    lib = _get_rust_lib()
    native = (
        getattr(lib, "s2c_rust_clip_rasterize_polygons_to_image", None)
        if lib
        else None
    )
    if native is None:
        return None
    if native.argtypes is None:
        native.argtypes = [
            POINTER(c_double),
            POINTER(c_double),
            POINTER(c_int),
            c_size_t,
            c_int,
            c_int,
            c_int,
            c_int,
            POINTER(c_double),
            c_size_t,
        ]
        native.restype = c_int
    result = native(
        uv.ctypes.data_as(POINTER(c_double)),
        depths.ctypes.data_as(POINTER(c_double)),
        counts.ctypes.data_as(POINTER(c_int)),
        c_size_t(len(uv)),
        c_int(image_width),
        c_int(image_height),
        c_int(sample_step),
        c_int(max_checks),
        output.ctypes.data_as(POINTER(c_double)),
        c_size_t(output.size),
    )
    return int(result) if result >= 0 else None


def rasterize_triangles_depth_into_rust(
    triangles_uv: Any,
    triangle_depths: Any,
    image_width: int,
    image_height: int,
    sample_step: int,
    depth_buffer: Any,
    max_checks: int,
) -> int | None:
    try:
        uv = np.ascontiguousarray(triangles_uv, dtype=np.float64)
        depths = np.ascontiguousarray(triangle_depths, dtype=np.float64)
        output = np.asarray(depth_buffer)
    except (TypeError, ValueError, OverflowError):
        return None

    int_max = np.iinfo(np.int32).max
    if (
        uv.ndim != 3
        or uv.shape[1:] != (3, 2)
        or depths.shape != (len(uv), 3)
        or not np.isfinite(uv).all()
        or not np.isfinite(depths).all()
        or np.any(depths <= 0.0)
        or not isinstance(image_width, (int, np.integer))
        or not isinstance(image_height, (int, np.integer))
        or not isinstance(sample_step, (int, np.integer))
        or not isinstance(max_checks, (int, np.integer))
        or not 0 < image_width <= int_max
        or not 0 < image_height <= int_max
        or not 0 < sample_step <= int_max
        or not 0 <= max_checks <= int_max
        or output.dtype != np.float64
        or output.ndim != 1
        or not output.flags.c_contiguous
        or not output.flags.writeable
        or np.shares_memory(output, uv)
        or np.shares_memory(output, depths)
    ):
        return None

    grid_width = (image_width + sample_step - 1) // sample_step
    grid_height = (image_height + sample_step - 1) // sample_step
    if output.size < grid_width * grid_height:
        return None

    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_rasterize_triangles_depth", None) if lib else None
    if native is None:
        return None
    if native.argtypes is None:
        native.argtypes = [
            POINTER(c_double),
            POINTER(c_double),
            c_size_t,
            c_int,
            c_int,
            c_int,
            c_int,
            POINTER(c_double),
            c_size_t,
        ]
        native.restype = c_int
    result = native(
        uv.ctypes.data_as(POINTER(c_double)),
        depths.ctypes.data_as(POINTER(c_double)),
        c_size_t(len(uv)),
        c_int(image_width),
        c_int(image_height),
        c_int(sample_step),
        c_int(max_checks),
        output.ctypes.data_as(POINTER(c_double)),
        c_size_t(output.size),
    )
    return int(result) if result >= 0 else None


def rasterize_triangle_depth_into_rust(
    triangle_uv: Any,
    triangle_depth: Any,
    image_width: int,
    image_height: int,
    sample_step: int,
    depth_buffer: Any,
) -> int | None:
    try:
        uv = np.ascontiguousarray(triangle_uv, dtype=np.float64)
        depths = np.ascontiguousarray(triangle_depth, dtype=np.float64)
        output = np.asarray(depth_buffer)
    except (TypeError, ValueError, OverflowError):
        return None

    int_max = np.iinfo(np.int32).max
    if (
        uv.shape != (3, 2)
        or depths.shape != (3,)
        or not np.isfinite(uv).all()
        or not np.isfinite(depths).all()
        or np.any(depths <= 0.0)
        or not isinstance(image_width, (int, np.integer))
        or not isinstance(image_height, (int, np.integer))
        or not isinstance(sample_step, (int, np.integer))
        or not 0 < image_width <= int_max
        or not 0 < image_height <= int_max
        or not 0 < sample_step <= int_max
        or output.dtype != np.float64
        or output.ndim != 1
        or not output.flags.c_contiguous
        or not output.flags.writeable
        or np.shares_memory(output, uv)
        or np.shares_memory(output, depths)
    ):
        return None

    grid_width = (image_width + sample_step - 1) // sample_step
    grid_height = (image_height + sample_step - 1) // sample_step
    if output.size < grid_width * grid_height:
        return None

    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_rasterize_triangle_depth", None) if lib else None
    if native is None:
        return None
    if native.argtypes is None:
        native.argtypes = [
            POINTER(c_double),
            POINTER(c_double),
            c_int,
            c_int,
            c_int,
            POINTER(c_double),
            c_size_t,
        ]
        native.restype = c_int
    result = native(
        uv.ctypes.data_as(POINTER(c_double)),
        depths.ctypes.data_as(POINTER(c_double)),
        c_int(image_width),
        c_int(image_height),
        c_int(sample_step),
        output.ctypes.data_as(POINTER(c_double)),
        c_size_t(output.size),
    )
    return int(result) if result >= 0 else None


def rasterize_triangle_samples_rust(
    triangle_uv: Any,
    triangle_depth: Any,
    image_width: int,
    image_height: int,
    sample_step: int,
) -> tuple[np.ndarray, np.ndarray, int] | None:
    try:
        uv = np.ascontiguousarray(triangle_uv, dtype=np.float64)
        depths = np.ascontiguousarray(triangle_depth, dtype=np.float64)
    except (TypeError, ValueError, OverflowError):
        return None

    int_max = np.iinfo(np.int32).max
    if (
        uv.shape != (3, 2)
        or depths.shape != (3,)
        or not np.isfinite(uv).all()
        or not np.isfinite(depths).all()
        or np.any(depths <= 0.0)
        or not isinstance(image_width, (int, np.integer))
        or not isinstance(image_height, (int, np.integer))
        or not isinstance(sample_step, (int, np.integer))
        or not 0 < image_width <= int_max
        or not 0 < image_height <= int_max
        or not 0 < sample_step <= int_max
    ):
        return None

    grid_width = (image_width + sample_step - 1) // sample_step
    grid_height = (image_height + sample_step - 1) // sample_step
    if (
        uv[:, 0].max() < 0.0
        or uv[:, 0].min() > 1.0
        or uv[:, 1].max() < 0.0
        or uv[:, 1].min() > 1.0
    ):
        return np.empty(0, dtype=np.int64), np.empty(0, dtype=np.float64), 0
    min_x, max_x = np.clip([uv[:, 0].min(), uv[:, 0].max()], 0.0, 1.0)
    min_y, max_y = np.clip([uv[:, 1].min(), uv[:, 1].max()], 0.0, 1.0)
    col0 = max(0, math.ceil(min_x * image_width / sample_step - 0.5))
    col1 = min(grid_width - 1, math.floor(max_x * image_width / sample_step - 0.5))
    row0 = max(0, math.ceil(min_y * image_height / sample_step - 0.5))
    row1 = min(grid_height - 1, math.floor(max_y * image_height / sample_step - 0.5))
    if col0 > col1 or row0 > row1:
        return np.empty(0, dtype=np.int64), np.empty(0, dtype=np.float64), 0
    checks = (row1 - row0 + 1) * (col1 - col0 + 1)
    if checks > int_max:
        return None
    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_rasterize_triangle_samples", None) if lib else None
    if native is None:
        return None
    cells = np.empty(checks, dtype=np.int64)
    sample_depths = np.empty(checks, dtype=np.float64)
    if native.argtypes is None:
        native.argtypes = [
            POINTER(c_double),
            POINTER(c_double),
            c_int,
            c_int,
            c_int,
            POINTER(c_int64),
            POINTER(c_double),
            c_size_t,
            POINTER(c_int),
        ]
        native.restype = c_int
    checks_out = c_int()
    count = native(
        uv.ctypes.data_as(POINTER(c_double)),
        depths.ctypes.data_as(POINTER(c_double)),
        c_int(image_width),
        c_int(image_height),
        c_int(sample_step),
        cells.ctypes.data_as(POINTER(c_int64)),
        sample_depths.ctypes.data_as(POINTER(c_double)),
        c_size_t(checks),
        ctypes.byref(checks_out),
    )
    if count < 0 or count > checks or checks_out.value != checks:
        return None
    return cells[:count], sample_depths[:count], int(checks_out.value)


def point_triangle_distances_rust(
    points: np.ndarray, triangles: np.ndarray
) -> np.ndarray | None:
    """Compute exact distances for paired points and triangles through Rust."""
    try:
        queries = np.ascontiguousarray(points, dtype=np.float64)
        faces = np.ascontiguousarray(triangles, dtype=np.float64)
    except (TypeError, ValueError, OverflowError):
        return None
    if (
        queries.ndim != 2
        or queries.shape[1] != 3
        or faces.ndim != 3
        or faces.shape[1:] != (3, 3)
        or not len(queries)
        or len(queries) != len(faces)
        or not np.isfinite(queries).all()
        or not np.isfinite(faces).all()
        or queries.size > np.iinfo(np.int32).max
        or faces.size > np.iinfo(np.int32).max
    ):
        return None
    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_point_triangle_distances", None) if lib else None
    if native is None:
        return None
    distances = np.empty(len(queries), dtype=np.float64)
    rc = native(
        queries.ctypes.data_as(POINTER(c_double)),
        c_int(queries.size),
        faces.ctypes.data_as(POINTER(c_double)),
        c_int(faces.size),
        distances.ctypes.data_as(POINTER(c_double)),
    )
    return distances if rc == 0 and np.isfinite(distances).all() else None


def point_triangle_distances_with_sensitivity_rust(
    points: np.ndarray, triangles: np.ndarray
) -> tuple[np.ndarray, np.ndarray] | None:
    """Return paired distances and the optional native near-degenerate mask."""
    try:
        queries = np.ascontiguousarray(points, dtype=np.float64)
        faces = np.ascontiguousarray(triangles, dtype=np.float64)
    except (TypeError, ValueError, OverflowError):
        return None
    if (
        queries.ndim != 2
        or queries.shape[1] != 3
        or faces.ndim != 3
        or faces.shape[1:] != (3, 3)
        or not len(queries)
        or len(queries) != len(faces)
        or not np.isfinite(queries).all()
        or not np.isfinite(faces).all()
        or queries.size > np.iinfo(np.int32).max
        or faces.size > np.iinfo(np.int32).max
    ):
        return None
    lib = _get_rust_lib()
    native = (
        getattr(lib, "s2c_rust_point_triangle_distances_with_sensitivity", None)
        if lib
        else None
    )
    if native is None:
        return None
    distances = np.empty(len(queries), dtype=np.float64)
    sensitive = np.empty(len(queries), dtype=np.uint8)
    rc = native(
        queries.ctypes.data_as(POINTER(c_double)),
        c_int(queries.size),
        faces.ctypes.data_as(POINTER(c_double)),
        c_int(faces.size),
        distances.ctypes.data_as(POINTER(c_double)),
        sensitive.ctypes.data_as(POINTER(c_ubyte)),
    )
    if rc != 0 or not np.isfinite(distances).all():
        return None
    # Rust writes this mask from bools as 0/1; scanning it again would duplicate O(n) work.
    return distances, sensitive.view(np.bool_)


def batch_nearest_indices_rust(
    query_points: np.ndarray, ref_points: np.ndarray
) -> tuple[np.ndarray, np.ndarray] | None:
    """Return exact Rust nearest distances and reference indices when available."""
    queries = np.ascontiguousarray(query_points, dtype=np.float64)
    references = np.ascontiguousarray(ref_points, dtype=np.float64)
    if (
        queries.ndim != 2
        or queries.shape[1] != 3
        or not len(queries)
        or references.ndim != 2
        or references.shape[1] != 3
        or not len(references)
        or not np.isfinite(queries).all()
        or not np.isfinite(references).all()
    ):
        raise ValueError("Invalid nearest-neighbor points")
    lib = _get_rust_lib()
    native = getattr(lib, "s2c_rust_batch_nearest_indices", None) if lib else None
    if native is None:
        return None
    indices = np.empty(len(queries), dtype=np.uintp)
    distances = np.empty(len(queries), dtype=np.float64)
    rc = native(
        queries.ctypes.data_as(POINTER(c_double)),
        c_int(queries.size),
        references.ctypes.data_as(POINTER(c_double)),
        c_int(references.size),
        indices.ctypes.data_as(POINTER(c_size_t)),
        distances.ctypes.data_as(POINTER(c_double)),
    )
    if rc != 0 or np.any(indices >= len(references)) or not np.isfinite(distances).all():
        return None
    return distances, indices


def batch_nearest_deviations_fast(
    query_points: np.ndarray,
    ref_points: np.ndarray,
    tolerance: float = 0.1,
) -> tuple[np.ndarray, dict[str, Any]]:
    """Compute Euclidean nearest-neighbor distances from query to ref points via Rust KD-Tree."""
    q_pts = np.ascontiguousarray(query_points, dtype=np.float64)
    r_pts = np.ascontiguousarray(ref_points, dtype=np.float64)
    if q_pts.ndim != 2 or q_pts.shape[1] != 3 or q_pts.shape[0] == 0:
        raise ValueError("Invalid query points")
    if r_pts.ndim != 2 or r_pts.shape[1] != 3 or r_pts.shape[0] == 0:
        raise ValueError("Invalid reference points")

    n_q = q_pts.shape[0]
    out_distances = np.empty(n_q, dtype=np.float64)

    # shortcut: Rust wins only through 1k references on the measured PC; remeasure this crossover when hardware changes.
    lib = _get_rust_lib() if len(r_pts) <= 1_000 else None
    if lib and hasattr(lib, "s2c_rust_batch_nearest_deviations"):
        stats = BatchNearestResultC()
        c_q = q_pts.ctypes.data_as(POINTER(c_double))
        c_r = r_pts.ctypes.data_as(POINTER(c_double))
        c_out = out_distances.ctypes.data_as(POINTER(c_double))
        rc = lib.s2c_rust_batch_nearest_deviations(
            c_q,
            c_int(q_pts.size),
            c_r,
            c_int(r_pts.size),
            c_double(tolerance),
            c_out,
            ctypes.byref(stats),
        )
        if rc == 0:
            inliers = int(stats.inlier_count)
            pct = round(100.0 * inliers / max(1, n_q), 2)
            return out_distances, {
                "min_deviation_mm": float(stats.min_deviation),
                "max_deviation_mm": float(stats.max_deviation),
                "mean_deviation_mm": float(stats.mean_deviation),
                "rms_deviation_mm": float(stats.rms_deviation),
                "inlier_count": inliers,
                "inlier_percent": pct,
                "total_points": n_q,
            }

    # SciPy / NumPy fallback
    try:
        from scipy.spatial import cKDTree  # type: ignore[import-untyped]

        tree = cKDTree(r_pts)
        distances, _ = tree.query(q_pts, workers=-1)
        dists = np.asarray(distances, dtype=np.float64)
    except Exception:
        dists = np.empty(n_q, dtype=np.float64)
        for i in range(n_q):
            dists[i] = float(np.min(np.linalg.norm(r_pts - q_pts[i], axis=1)))

    inliers = int(np.sum(dists <= tolerance))
    return dists, {
        "min_deviation_mm": float(np.min(dists)),
        "max_deviation_mm": float(np.max(dists)),
        "mean_deviation_mm": float(np.mean(dists)),
        "rms_deviation_mm": float(np.sqrt(np.mean(dists**2))),
        "inlier_count": inliers,
        "inlier_percent": round(100.0 * inliers / max(1, n_q), 2),
        "total_points": n_q,
    }


def fit_circle_2d_fast(
    coords_2d: np.ndarray, distance_threshold: float = 0.05
) -> dict[str, Any] | None:
    """Fit a 2D circle to coordinates [N, 2] using native Rust or algebraic fallback."""
    pts = np.ascontiguousarray(coords_2d, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] != 2 or pts.shape[0] < 3:
        return None

    lib = _get_rust_lib()
    if lib and hasattr(lib, "s2c_rust_fit_circle_2d"):
        res = Circle2DResultC()
        c_pts = pts.ctypes.data_as(POINTER(c_double))
        rc = lib.s2c_rust_fit_circle_2d(
            c_pts,
            c_int(pts.size),
            c_double(distance_threshold),
            ctypes.byref(res),
        )
        if rc == 0:
            return {
                "center_x": float(res.center_x),
                "center_y": float(res.center_y),
                "radius": float(res.radius),
                "rms_error": float(res.rms_error),
                "inlier_count": int(res.inlier_count),
                "total_points": pts.shape[0],
            }

    # Python / NumPy Kåsa algebraic circle fit fallback
    x = pts[:, 0]
    y = pts[:, 1]
    a = np.column_stack((2.0 * x, 2.0 * y, np.ones_like(x)))
    b = x**2 + y**2
    try:
        sol, residuals, rank, s = np.linalg.lstsq(a, b, rcond=None)
        cx, cy, c_const = float(sol[0]), float(sol[1]), float(sol[2])
        r_sq = c_const + cx**2 + cy**2
        if r_sq <= 0.0:
            return None
        rad = float(np.sqrt(r_sq))
        dists = np.abs(np.hypot(x - cx, y - cy) - rad)
        inliers = int(np.sum(dists <= distance_threshold))
        return {
            "center_x": cx,
            "center_y": cy,
            "radius": rad,
            "rms_error": float(np.sqrt(np.mean(dists**2))),
            "inlier_count": inliers,
            "total_points": pts.shape[0],
        }
    except Exception:
        return None


def evaluate_reflection_symmetry_fast(
    points: np.ndarray,
    normal: list[float] | tuple[float, float, float] | np.ndarray,
    d: float,
    tolerance: float = 0.1,
) -> dict[str, Any] | None:
    """Evaluate reflection symmetry across plane n · x = d using native Rust or Python fallback."""
    pts = np.ascontiguousarray(points, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] != 3 or pts.shape[0] < 3:
        return None

    norm = np.asarray(normal, dtype=np.float64)
    norm_len = float(np.linalg.norm(norm))
    if norm_len < 1e-9:
        return None
    norm = norm / norm_len

    lib = _get_rust_lib()
    if lib and hasattr(lib, "s2c_rust_evaluate_reflection_symmetry"):
        res = SymmetryEvalResultC()
        c_pts = pts.ctypes.data_as(POINTER(c_double))
        rc = lib.s2c_rust_evaluate_reflection_symmetry(
            c_pts,
            c_int(pts.size),
            c_double(norm[0]),
            c_double(norm[1]),
            c_double(norm[2]),
            c_double(d),
            c_double(tolerance),
            ctypes.byref(res),
        )
        if rc == 0:
            return {
                "mean_error": float(res.mean_error),
                "rms_error": float(res.rms_error),
                "max_error": float(res.max_error),
                "symmetric_ratio": float(res.symmetric_ratio),
                "inlier_count": int(res.inlier_count),
                "total_points": pts.shape[0],
            }

    # Python fallback using KD-Tree
    dist_plane = pts @ norm - d
    p_mirrored = pts - 2.0 * dist_plane[:, None] * norm
    try:
        from scipy.spatial import cKDTree

        tree = cKDTree(pts)
        dists, _ = tree.query(p_mirrored, workers=-1)
    except Exception:
        dists = np.empty(len(pts), dtype=np.float64)
        for i in range(len(pts)):
            dists[i] = float(np.min(np.linalg.norm(pts - p_mirrored[i], axis=1)))

    inliers = int(np.sum(dists <= tolerance))
    n = len(pts)
    return {
        "mean_error": float(np.mean(dists)),
        "rms_error": float(np.sqrt(np.mean(dists**2))),
        "max_error": float(np.max(dists)),
        "symmetric_ratio": float(inliers / max(1, n)),
        "inlier_count": inliers,
        "total_points": n,
    }
