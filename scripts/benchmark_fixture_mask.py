"""Compare fixture-removal mask selection with its existing KDTree distances."""

from __future__ import annotations

import json
import statistics
import time
from collections import defaultdict
import numpy as np
from scipy.spatial import cKDTree  # type: ignore[import-untyped]


def grid_mask(aligned: np.ndarray, part: np.ndarray, tolerance: float) -> np.ndarray:
    cells: defaultdict[tuple[int, int, int], list[int]] = defaultdict(list)
    for index, cell in enumerate(np.floor(aligned / tolerance).astype(np.int64)):
        cells[tuple(cell)].append(index)
    result: list[int] = []
    for index, (point, cell) in enumerate(
        zip(part, np.floor(part / tolerance).astype(np.int64))
    ):
        candidates: list[int] = []
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for dz in (-1, 0, 1):
                    candidates.extend(
                        cells.get(
                            (cell[0] + dx, cell[1] + dy, cell[2] + dz), ()
                        )
                    )
        if candidates and np.min(np.linalg.norm(aligned[candidates] - point, axis=1)) <= tolerance:
            result.append(index)
    return np.asarray(result, dtype=np.int64)


def main() -> None:
    rng = np.random.default_rng(17)
    fixture = rng.uniform([-4, -2, 0], [4, 2, 1], size=(3000, 3))
    rotation = np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1.]])
    aligned = fixture @ rotation + [12, 7, 0]
    part = np.vstack([
        aligned,
        rng.uniform([10, 4, 2], [14, 10, 20], size=(8000, 3)),
    ])
    tolerance = 0.08
    distances = cKDTree(aligned).query(part, k=1, workers=1)[0]
    expected = np.flatnonzero(distances <= tolerance)
    actual = grid_mask(aligned, part, tolerance)
    np.testing.assert_array_equal(actual, expected)

    timings: dict[str, list[float]] = {"grid": [], "reused_kdtree_mask": []}
    for _ in range(11):
        start = time.perf_counter()
        result = grid_mask(aligned, part, tolerance)
        timings["grid"].append((time.perf_counter() - start) * 1000)
        start = time.perf_counter()
        result = np.flatnonzero(distances <= tolerance)
        timings["reused_kdtree_mask"].append((time.perf_counter() - start) * 1000)
        np.testing.assert_array_equal(result, expected)

    report = {
        "fixture_points": len(aligned),
        "part_points": len(part),
        "tolerance_mm": tolerance,
        "selected_points": len(expected),
        "correctness_parity": True,
        "median_ms": {
            key: round(statistics.median(values), 4)
            for key, values in timings.items()
        },
        "p95_ms": {
            key: round(float(np.percentile(values, 95)), 4)
            for key, values in timings.items()
        },
        "speedup": round(
            statistics.median(timings["grid"])
            / statistics.median(timings["reused_kdtree_mask"]),
            2,
        ),
        "note": "KDTree construction/query excluded from both mask timings; production already queries this tree for ambiguity screening.",
    }
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
