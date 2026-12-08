from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import statistics
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

ROOT = Path(__file__).resolve().parents[1]


def _load(path: Path) -> Any:
    library = ctypes.CDLL(str(path))
    function = library.s2c_rust_point_triangle_distances
    pointer = ctypes.POINTER(ctypes.c_double)
    function.argtypes = [pointer, ctypes.c_int, pointer, ctypes.c_int, pointer]
    function.restype = ctypes.c_int
    return function


def _run(
    function: Any,
    points: npt.NDArray[np.float64],
    triangles: npt.NDArray[np.float64],
) -> npt.NDArray[np.float64]:
    output = np.empty(len(points), dtype=np.float64)
    status = function(
        points.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        ctypes.c_int(points.size),
        triangles.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        ctypes.c_int(triangles.size),
        output.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
    )
    if status != 0:
        raise RuntimeError(f"point-triangle FFI returned {status}")
    return output


def _run_concurrent(
    function: Any,
    pool: ThreadPoolExecutor,
    points: npt.NDArray[np.float64],
    triangles: npt.NDArray[np.float64],
    count: int,
) -> tuple[float, list[npt.NDArray[np.float64]]]:
    started = time.perf_counter()
    futures = [pool.submit(_run, function, points, triangles) for _ in range(count)]
    outputs = [future.result() for future in futures]
    return time.perf_counter() - started, outputs


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline-library", type=Path, required=True)
    parser.add_argument("--candidate-library", type=Path, required=True)
    parser.add_argument(
        "--pairs",
        type=int,
        nargs="+",
        default=[16_384, 49_152, 65_536, 262_144, 1_048_576],
    )
    parser.add_argument("--repeats", type=int, default=7)
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT
        / "docs"
        / "superpowers"
        / "evidence"
        / "point-triangle-paired-rust-parallel-2026-11-30.json",
    )
    args = parser.parse_args()
    if (
        args.repeats < 5
        or args.concurrency < 2
        or any(count < 1 for count in args.pairs)
    ):
        parser.error(
            "repeats >= 5, concurrency >= 2, and positive pair counts required"
        )
    if not args.baseline_library.is_file() or not args.candidate_library.is_file():
        parser.error("baseline and candidate libraries must exist")

    baseline = _load(args.baseline_library.resolve())
    candidate = _load(args.candidate_library.resolve())
    cases = []
    for count in args.pairs:
        rng = np.random.default_rng(73_900 + count)
        points = np.ascontiguousarray(rng.normal(size=(count, 3)), dtype=np.float64)
        triangles = np.ascontiguousarray(
            rng.normal(size=(count, 3, 3)), dtype=np.float64
        )
        triangles[::31, 2] = triangles[::31, 1]
        input_sha = hashlib.sha256(points.tobytes() + triangles.tobytes()).hexdigest()
        baseline_result = _run(baseline, points, triangles)
        candidate_result = _run(candidate, points, triangles)
        np.testing.assert_allclose(
            candidate_result, baseline_result, rtol=1e-12, atol=1e-12
        )
        durations: dict[str, list[float]] = {"baseline": [], "candidate": []}
        functions: dict[str, Any] = {"baseline": baseline, "candidate": candidate}
        for repeat in range(args.repeats):
            order = (
                ("baseline", "candidate")
                if repeat % 2 == 0
                else ("candidate", "baseline")
            )
            for name in order:
                started = time.perf_counter()
                result = _run(functions[name], points, triangles)
                durations[name].append(time.perf_counter() - started)
                np.testing.assert_allclose(
                    result, baseline_result, rtol=1e-12, atol=1e-12
                )
        concurrent_durations: dict[str, list[float]] = {
            "baseline": [],
            "candidate": [],
        }
        with (
            ThreadPoolExecutor(max_workers=args.concurrency) as baseline_pool,
            ThreadPoolExecutor(max_workers=args.concurrency) as candidate_pool,
        ):
            pools: dict[str, ThreadPoolExecutor] = {
                "baseline": baseline_pool,
                "candidate": candidate_pool,
            }
            for name in ("baseline", "candidate"):
                _, outputs = _run_concurrent(
                    functions[name], pools[name], points, triangles, args.concurrency
                )
                for output in outputs:
                    np.testing.assert_allclose(
                        output, baseline_result, rtol=1e-12, atol=1e-12
                    )
            for repeat in range(args.repeats):
                order = (
                    ("baseline", "candidate")
                    if repeat % 2 == 0
                    else ("candidate", "baseline")
                )
                for name in order:
                    elapsed, outputs = _run_concurrent(
                        functions[name],
                        pools[name],
                        points,
                        triangles,
                        args.concurrency,
                    )
                    concurrent_durations[name].append(elapsed)
                    for output in outputs:
                        np.testing.assert_allclose(
                            output, baseline_result, rtol=1e-12, atol=1e-12
                        )
        baseline_median = statistics.median(durations["baseline"])
        candidate_median = statistics.median(durations["candidate"])
        baseline_concurrent_median = statistics.median(concurrent_durations["baseline"])
        candidate_concurrent_median = statistics.median(
            concurrent_durations["candidate"]
        )
        cases.append(
            {
                "pair_count": count,
                "input_sha256": input_sha,
                "baseline_seconds": durations["baseline"],
                "candidate_seconds": durations["candidate"],
                "baseline_median_seconds": baseline_median,
                "candidate_median_seconds": candidate_median,
                "speedup": baseline_median / candidate_median,
                "concurrency": args.concurrency,
                "baseline_concurrent_seconds": concurrent_durations["baseline"],
                "candidate_concurrent_seconds": concurrent_durations["candidate"],
                "baseline_concurrent_median_seconds": baseline_concurrent_median,
                "candidate_concurrent_median_seconds": candidate_concurrent_median,
                "concurrent_throughput_speedup": baseline_concurrent_median
                / candidate_concurrent_median,
                "distance_parity_atol": 1e-12,
                "parity_passed": True,
            }
        )
    report = {
        "schema_version": 1,
        "benchmark": "paired exact point-triangle FFI: serial versus scoped Rust workers",
        "revision": subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip(),
        "baseline_library": str(args.baseline_library.resolve()),
        "baseline_sha256": hashlib.sha256(
            args.baseline_library.read_bytes()
        ).hexdigest(),
        "candidate_library": str(args.candidate_library.resolve()),
        "candidate_sha256": hashlib.sha256(
            args.candidate_library.read_bytes()
        ).hexdigest(),
        "cpu_logical_count": __import__("os").cpu_count(),
        "repeats": args.repeats,
        "concurrency": args.concurrency,
        "warmup_runs_per_path": 1,
        "parity": "paired outputs allclose at 1e-12",
        "cases": cases,
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
