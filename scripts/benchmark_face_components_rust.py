"""Matched SciPy/Python and production Rust sparse-face connectivity benchmark."""

from __future__ import annotations

import argparse
import json
import platform
import statistics
import sys
import time
from pathlib import Path
from collections.abc import Callable

import numpy as np
from scipy.sparse import coo_matrix  # type: ignore[import-untyped]
from scipy.sparse.csgraph import connected_components  # type: ignore[import-untyped]

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scan2cad_recovery.mesh_components import connected_face_components
from scan2cad_recovery.rust_geometry import connected_face_components_fast


def scipy_reference(face_count: int, pairs: np.ndarray) -> tuple[int, np.ndarray]:
    rows = np.concatenate((pairs[:, 0], pairs[:, 1]))
    columns = np.concatenate((pairs[:, 1], pairs[:, 0]))
    graph = coo_matrix(
        (np.ones(len(rows), dtype=np.uint8), (rows, columns)),
        shape=(face_count, face_count),
    ).tocsr()
    count, labels = connected_components(graph, directed=False, return_labels=True)
    return int(count), labels


def timed(
    operation: Callable[[], tuple[int, np.ndarray]], runs: int
) -> tuple[tuple[int, np.ndarray], list[float]]:
    result = operation()
    samples = []
    for _ in range(runs):
        start = time.perf_counter()
        result = operation()
        samples.append(time.perf_counter() - start)
    return result, samples


def benchmark(sizes: list[int], runs: int) -> dict[str, object]:
    rng = np.random.default_rng(13)
    records: list[dict[str, object]] = []
    native_available = connected_face_components_fast(300, np.column_stack((np.arange(200), np.arange(1, 201)))) is not None
    for face_count in sizes:
        chain = np.column_stack((np.arange(face_count - 1), np.arange(1, face_count)))
        extra = np.column_stack(
            (rng.integers(0, face_count, size=face_count // 2), rng.integers(0, face_count, size=face_count // 2))
        )
        pairs = np.ascontiguousarray(np.concatenate((chain, extra)), dtype=np.int64)
        expected, python_times = timed(lambda: scipy_reference(face_count, pairs), runs)
        actual, production_times = timed(lambda: connected_face_components(face_count, pairs), runs)
        assert expected[0] == actual[0]
        np.testing.assert_array_equal(expected[1], actual[1])
        records.append(
            {
                "face_count": face_count,
                "edge_count": len(pairs),
                "python_scipy_median_seconds": statistics.median(python_times),
                "python_scipy_p95_seconds": float(np.percentile(python_times, 95)),
                "production_median_seconds": statistics.median(production_times),
                "production_p95_seconds": float(np.percentile(production_times, 95)),
                "speedup": statistics.median(python_times) / statistics.median(production_times),
                "exact_label_parity": True,
            }
        )
    return {
        "benchmark": "connected face components; SciPy COO/CSR reference vs production Rust dispatch",
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "processor": platform.processor(),
        "native_library_available": native_available,
        "runs": runs,
        "face_component_threshold": 128,
        "results": records,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--sizes", nargs="+", type=int, default=[10_000, 100_000, 500_000])
    parser.add_argument("--runs", type=int, default=7)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "docs/superpowers/evidence/face-components-rust-2026-11-29.json",
    )
    args = parser.parse_args()
    report = benchmark(args.sizes, args.runs)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
