"""High-performance native Rust point cloud and mesh geometry bridge (§38).

Loads the compiled native Rust library (`scan2cad_geometry_core.dll`) via ctypes
for high-speed SIMD voxel downsampling, bounding box computation, and RANSAC plane fitting.
Gracefully falls back to optimized NumPy algorithms if the native library is not built.
"""

from __future__ import annotations

import ctypes
from ctypes import c_char_p, c_double, c_int, c_size_t, Structure, POINTER
import os
from pathlib import Path
from typing import Any
import numpy as np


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


def _find_rust_library() -> Path | None:
    candidates = [
        _ROOT
        / "crates"
        / "scan2cad-geometry-core"
        / "target"
        / "release"
        / "scan2cad_geometry_core.dll",
        _ROOT
        / "crates"
        / "scan2cad-geometry-core"
        / "target"
        / "debug"
        / "scan2cad_geometry_core.dll",
        _ROOT / "scan2cad_recovery" / "scan2cad_geometry_core.dll",
        Path("scan2cad_geometry_core.dll"),
    ]
    for path in candidates:
        if path.is_file():
            return path
    return None


def _get_rust_lib() -> ctypes.CDLL | None:
    global _RUST_LIB
    if _RUST_LIB is not None:
        return _RUST_LIB
    lib_path = _find_rust_library()
    if not lib_path:
        return None
    try:
        lib = ctypes.CDLL(str(lib_path))
        # Configure function prototypes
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
        if hasattr(lib, "s2c_rust_voxel_first_indices"):
            lib.s2c_rust_voxel_first_indices.argtypes = [
                POINTER(c_int),
                c_int,
                POINTER(c_int),
                c_int,
                POINTER(c_int),
            ]
            lib.s2c_rust_voxel_first_indices.restype = c_int
        if hasattr(lib, "s2c_rust_voxel_version"):
            lib.s2c_rust_voxel_version.restype = c_int
        if hasattr(lib, "s2c_rust_connected_components"):
            lib.s2c_rust_connected_components.argtypes = [
                POINTER(c_double),
                c_int,
                c_double,
                c_int,
                POINTER(c_int),
                c_int,
            ]
            lib.s2c_rust_connected_components.restype = c_int
        if hasattr(lib, "s2c_rust_face_components"):
            lib.s2c_rust_face_components.argtypes = [
                ctypes.POINTER(ctypes.c_longlong),
                c_int,
                c_int,
                POINTER(c_int),
                POINTER(c_int),
            ]
            lib.s2c_rust_face_components.restype = c_int
        if hasattr(lib, "s2c_rust_mesh_boundary_successors"):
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

        if hasattr(lib, "s2c_rust_cylinder_ransac"):
            lib.s2c_rust_cylinder_ransac.argtypes = [
                POINTER(c_double),
                c_int,
                c_double,
                c_int,
                POINTER(CylinderRansacResultC),
            ]
            lib.s2c_rust_cylinder_ransac.restype = c_int

        if hasattr(lib, "s2c_rust_plane_deviations"):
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

        if hasattr(lib, "s2c_rust_sphere_ransac"):
            lib.s2c_rust_sphere_ransac.argtypes = [
                POINTER(c_double),
                c_int,
                c_double,
                c_int,
                POINTER(SphereRansacResultC),
            ]
            lib.s2c_rust_sphere_ransac.restype = c_int

        if hasattr(lib, "s2c_rust_batch_nearest_deviations"):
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

        if hasattr(lib, "s2c_rust_fit_circle_2d"):
            lib.s2c_rust_fit_circle_2d.argtypes = [
                POINTER(c_double),
                c_int,
                c_double,
                POINTER(Circle2DResultC),
            ]
            lib.s2c_rust_fit_circle_2d.restype = c_int

        if hasattr(lib, "s2c_rust_evaluate_reflection_symmetry"):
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

        if hasattr(lib, "s2c_rust_solve_cell_qef_batch"):
            lib.s2c_rust_solve_cell_qef_batch.argtypes = [
                POINTER(c_double),
                POINTER(c_double),
                POINTER(c_size_t),
                c_size_t,
                POINTER(c_double),
                POINTER(c_double),
            ]
            lib.s2c_rust_solve_cell_qef_batch.restype = c_int

        if hasattr(lib, "s2c_rust_farthest_point_indices"):
            lib.s2c_rust_farthest_point_indices.argtypes = [
                POINTER(c_double),
                c_int,
                POINTER(c_double),
                c_int,
                POINTER(c_int),
            ]
            lib.s2c_rust_farthest_point_indices.restype = c_int

        if hasattr(lib, "s2c_rust_qef_edge_cell_groups"):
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

        _RUST_LIB = lib
        return _RUST_LIB
    except Exception:
        return None


def is_rust_available() -> bool:
    """Return True if the native Rust geometry acceleration engine is loaded."""
    return _get_rust_lib() is not None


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
    if lib and getattr(lib, "s2c_rust_voxel_version", lambda: 0)() >= 2:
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
