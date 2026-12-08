"""Paired Python/Rust benchmark for fixture-alignment candidate screening."""

from __future__ import annotations

import hashlib
import json
import platform
import statistics
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from scan2cad_recovery import rust_geometry, scan_cleaning


ROOT = Path(__file__).resolve().parents[1]
LIBRARY = (
    ROOT
    / "crates"
    / "scan2cad-geometry-core"
    / "target"
    / "release"
    / "scan2cad_geometry_core.dll"
)
Alignment = tuple[tuple[NDArray[np.float64], NDArray[np.float64]] | None, bool]


def _case(count: int) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    rng = np.random.default_rng(941 + count)
    source = rng.normal(size=(count, 3))
    angle = 0.23
    rotation = np.array(
        [
            [np.cos(angle), -np.sin(angle), 0.0],
            [np.sin(angle), np.cos(angle), 0.0],
            [0.0, 0.0, 1.0],
        ]
    )
    return source, source @ rotation + np.array([0.4, -0.2, 0.7])


def _median_ms(
    function: Callable[[NDArray[np.float64], NDArray[np.float64], float], Alignment],
    source: NDArray[np.float64],
    target: NDArray[np.float64],
    tolerance: float,
    repetitions: int,
) -> float:
    samples: list[float] = []
    for _ in range(repetitions):
        start = time.perf_counter()
        function(source, target, tolerance)
        samples.append((time.perf_counter() - start) * 1000)
    return statistics.median(samples)


def main() -> None:
    assert LIBRARY.is_file(), f"Build release Rust library first: {LIBRARY}"
    rust_geometry._RUST_LIB = None
    rust_geometry._find_rust_library = lambda: LIBRARY
    lib = rust_geometry._get_rust_lib()
    assert lib is not None and hasattr(lib, "s2c_rust_fixture_alignment_candidates")

    screen = rust_geometry.fixture_alignment_candidate_indices_rust

    def python_path(
        source: NDArray[np.float64], target: NDArray[np.float64], tolerance: float
    ) -> Alignment:
        rust_geometry.fixture_alignment_candidate_indices_rust = lambda *_args: None
        try:
            return scan_cleaning._global_fixture_alignment(source, target, tolerance)
        finally:
            rust_geometry.fixture_alignment_candidate_indices_rust = screen

    cases = []
    for count in (48, 128, 512, 2048, 10000, 20000, 30000, 50000, 100000):
        source, target = _case(count)
        expected = python_path(source, target, 1e-6)
        actual = scan_cleaning._global_fixture_alignment(source, target, 1e-6)
        assert actual[1] == expected[1]
        if expected[0] is None:
            assert actual[0] is None
        else:
            assert actual[0] is not None
            np.testing.assert_array_equal(actual[0][0], expected[0][0])
            np.testing.assert_array_equal(actual[0][1], expected[0][1])

        baseline_ms = _median_ms(python_path, source, target, 1e-6, 7)
        candidate_ms = _median_ms(
            scan_cleaning._global_fixture_alignment, source, target, 1e-6, 7
        )
        cases.append(
            {
                "point_count": count,
                "exact_result_parity": True,
                "python_median_ms": round(baseline_ms, 4),
                "rust_median_ms": round(candidate_ms, 4),
                "speedup": round(baseline_ms / candidate_ms, 3),
            }
        )

    print(
        json.dumps(
            {
                "benchmark": "fixture alignment exact Python/Rust candidate screen",
                "python": platform.python_version(),
                "cpu": platform.processor(),
                "rust_library_sha256": hashlib.sha256(LIBRARY.read_bytes()).hexdigest(),
                "repetitions": 7,
                "cases": cases,
            },
            separators=(",", ":"),
        )
    )


if __name__ == "__main__":
    main()
