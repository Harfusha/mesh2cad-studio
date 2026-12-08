"""Paired baseline benchmark for the exact <=16-segment distance path."""

import ast
import heapq
import json
import platform
import runpy
import statistics
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any, Protocol, cast

import numpy as np
from numpy.typing import ArrayLike, NDArray

from scan2cad_recovery import mesh_sections, rust_geometry

ROOT = Path(__file__).resolve().parents[1]
BASELINE_REVISION = "978f88b6710c895d63e57934f5f456deb1887e20"


class DistanceFunction(Protocol):
    def __call__(
        self,
        points: ArrayLike,
        segments: ArrayLike,
        max_pair_evaluations: int,
    ) -> NDArray[np.float64] | None: ...


def _baseline_function() -> DistanceFunction:
    source = subprocess.run(
        ["git", "show", f"{BASELINE_REVISION}:scan2cad_recovery/mesh_sections.py"],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    module = ast.parse(source)
    function = next(
        item
        for item in module.body
        if isinstance(item, ast.FunctionDef) and item.name == "_sampled_distances"
    )
    namespace = {"np": np, "heapq": heapq}
    exec(
        compile(ast.Module(body=[function], type_ignores=[]), "baseline.py", "exec"),
        namespace,
    )
    return cast(DistanceFunction, namespace["_sampled_distances"])


def _median_ms(
    function: DistanceFunction,
    points: NDArray[Any],
    segments: NDArray[Any],
    budget: int,
    repetitions: int = 7,
) -> float:
    samples: list[float] = []
    for _ in range(repetitions):
        start = time.perf_counter()
        function(points, segments, budget)
        samples.append((time.perf_counter() - start) * 1000)
    return statistics.median(samples)


def main() -> None:
    candidate_library = (
        ROOT
        / "target"
        / "s2c-segment-distance-bench"
        / "release"
        / "scan2cad_geometry_core.dll"
    )
    if candidate_library.is_file():
        rust_geometry._RUST_LIB = None
        rust_geometry._find_rust_library = lambda: candidate_library
    library = rust_geometry._get_rust_lib()
    backend = (
        "rust_ffi"
        if library and hasattr(library, "s2c_rust_point_segment_distances_2d")
        else "numpy"
    )
    tests = runpy.run_path(str(ROOT / "tests" / "test_open_surface_draft.py"))
    mesh = tests["open_mesh"]()
    raw = mesh.export(file_type="stl")
    inputs: list[tuple[NDArray[Any], NDArray[Any], int]] = []
    current = mesh_sections._sampled_distances

    def capture(
        points: ArrayLike, segments: ArrayLike, max_pair_evaluations: int
    ) -> NDArray[np.float64] | None:
        inputs.append(
            (
                np.asarray(points).copy(),
                np.asarray(segments).copy(),
                max_pair_evaluations,
            )
        )
        return current(points, segments, max_pair_evaluations)

    mesh_sections._sampled_distances = capture
    try:
        with tempfile.TemporaryDirectory() as directory:
            result = tests["prepare_open_surface_draft"](
                raw, "stl", 1.0, Path(directory) / "candidate"
            )
    finally:
        mesh_sections._sampled_distances = current

    baseline = _baseline_function()
    cases: list[dict[str, object]] = []
    for points, segments, budget in sorted(
        inputs, key=lambda item: len(item[0]) * len(item[1]), reverse=True
    )[:3]:
        expected = baseline(points, segments, budget)
        measured = current(points, segments, budget)
        if expected is None or measured is None:
            assert expected is measured
            max_error = None
        else:
            max_error = float(np.max(np.abs(expected - measured)))
            np.testing.assert_allclose(measured, expected, rtol=0, atol=1e-12)
        baseline_ms = _median_ms(baseline, points, segments, budget)
        current_ms = _median_ms(current, points, segments, budget)
        cases.append(
            {
                "queries": len(points),
                "segments": len(segments),
                "max_abs_error": max_error,
                "baseline_median_ms": round(baseline_ms, 3),
                "optimized_median_ms": round(current_ms, 3),
                "speedup": round(baseline_ms / current_ms, 2),
            }
        )

    print(
        json.dumps(
            {
                "baseline_revision": BASELINE_REVISION,
                "python": platform.python_version(),
                "numpy": np.__version__,
                "cpu": platform.processor(),
                "optimized_backend": backend,
                "captured_calls": len(inputs),
                "paired_cases": cases,
                "cad_surface_candidate_seconds": result["stage_timings_seconds"][
                    "cad_surface_candidate"
                ],
                "total_seconds": result["stage_timings_seconds"]["total"],
            },
            separators=(",", ":"),
        )
    )


if __name__ == "__main__":
    main()
