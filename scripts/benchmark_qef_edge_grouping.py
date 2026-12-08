"""Measure stable edge-to-cell grouping for the QEF dual contouring workload."""

from __future__ import annotations

import json
import statistics
import time

import numpy as np

from scan2cad_recovery.rust_geometry import qef_edge_cell_groups_rust


def python_reference(
    coords: np.ndarray, axes: np.ndarray, resolution: int
) -> dict[int, list[int]]:
    cells: dict[int, list[int]] = {}
    width = resolution - 1
    for edge_id, (axis, coord) in enumerate(zip(axes, coords)):
        other_axes = [index for index in (0, 1, 2) if index != axis]
        ix, iy, iz = int(coord[0]), int(coord[1]), int(coord[2])
        for first_offset in (0, -1):
            for second_offset in (0, -1):
                cell = [ix, iy, iz]
                cell[other_axes[0]] += first_offset
                cell[other_axes[1]] += second_offset
                x, y, z = cell
                if 0 <= x < width and 0 <= y < width and 0 <= z < width:
                    key = (x * width + y) * width + z
                    cells.setdefault(key, []).append(edge_id)
    return cells


def numpy_grouping(
    coords: np.ndarray, axes: np.ndarray, resolution: int
) -> dict[int, list[int]]:
    width = resolution - 1
    offsets = np.zeros((3, 4, 3), dtype=np.int64)
    for axis in range(3):
        other_axes = [index for index in (0, 1, 2) if index != axis]
        for position, (first_offset, second_offset) in enumerate(
            (a, b) for a in (0, -1) for b in (0, -1)
        ):
            offsets[axis, position, other_axes[0]] = first_offset
            offsets[axis, position, other_axes[1]] = second_offset
    neighbors = coords[:, None, :] + offsets[axes]
    valid = np.all((neighbors >= 0) & (neighbors < width), axis=2)
    edge_ids = np.broadcast_to(np.arange(len(coords))[:, None], valid.shape)[valid]
    cells = neighbors[valid]
    keys = (cells[:, 0] * width + cells[:, 1]) * width + cells[:, 2]
    unique_keys, group_ids = np.unique(keys, return_inverse=True)
    first = np.full(len(unique_keys), len(keys), dtype=np.int64)
    np.minimum.at(first, group_ids, np.arange(len(keys)))
    group_order = np.argsort(first, kind="stable")
    ordered_ids = np.empty(len(unique_keys), dtype=np.int64)
    ordered_ids[group_order] = np.arange(len(unique_keys))
    order = np.lexsort((edge_ids, ordered_ids[group_ids]))
    grouped = {}
    sorted_ids = ordered_ids[group_ids[order]]
    starts = np.r_[0, np.flatnonzero(np.diff(sorted_ids)) + 1]
    ends = np.r_[starts[1:], len(order)]
    for start, end in zip(starts, ends):
        grouped[int(unique_keys[group_order[sorted_ids[start]]])] = edge_ids[order[start:end]].tolist()
    return grouped


def rust_grouping(
    coords: np.ndarray, axes: np.ndarray, resolution: int
) -> dict[int, list[int]] | None:
    result = qef_edge_cell_groups_rust(coords, axes, resolution)
    if result is None:
        return None
    keys, offsets, edge_ids = result
    return {
        int(key): edge_ids[start:end].tolist()
        for key, start, end in zip(keys, offsets[:-1], offsets[1:])
    }


def main() -> None:
    rng = np.random.default_rng(1064)
    resolution, edge_count = 32, 15_720
    axes = rng.integers(0, 3, edge_count, dtype=np.int64)
    coords = rng.integers(0, resolution, size=(edge_count, 3), dtype=np.int64)
    coords[np.arange(edge_count), axes] = rng.integers(0, resolution - 1, edge_count)
    expected = python_reference(coords, axes, resolution)
    actual = numpy_grouping(coords, axes, resolution)
    if expected != actual:
        raise AssertionError("edge-to-cell groups differ")
    native = rust_grouping(coords, axes, resolution)
    if native is None or native != expected:
        raise AssertionError("Rust edge-to-cell groups differ or ABI is unavailable")
    timings: dict[str, list[float]] = {
        "python_reference": [],
        "numpy_grouping": [],
        "rust_ffi": [],
    }
    for _ in range(9):
        for name, function in (
            ("python_reference", python_reference),
            ("numpy_grouping", numpy_grouping),
            ("rust_ffi", rust_grouping),
        ):
            start = time.perf_counter()
            result = function(coords, axes, resolution)
            timings[name].append((time.perf_counter() - start) * 1000)
            if result != expected:
                raise AssertionError(f"{name} diverged")
    report = {
        "resolution": resolution,
        "sign_changing_edges": edge_count,
        "cell_groups": len(expected),
        "cell_assignments": sum(map(len, expected.values())),
        "correctness_parity": True,
        "median_ms": {name: round(statistics.median(values), 4) for name, values in timings.items()},
        "p95_ms": {name: round(float(np.percentile(values, 95)), 4) for name, values in timings.items()},
        "speedup_vs_python": {
            name: round(
                statistics.median(timings["python_reference"])
                / statistics.median(values),
                3,
            )
            for name, values in timings.items()
            if name != "python_reference"
        },
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
