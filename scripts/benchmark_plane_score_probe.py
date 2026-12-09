"""Screen a benchmark-only Rust batch scorer against the current plane fitter."""

from __future__ import annotations

import argparse
import ctypes
import json
import platform
import statistics
import time
import types
from pathlib import Path
from typing import Any, Callable, Mapping

import numpy as np

from scan2cad_recovery import rust_geometry
from scan2cad_recovery.geometric_segmenter import GeometricPointSegmenter


def candidate(
    segmenter: GeometricPointSegmenter,
    points: np.ndarray,
    rng: np.random.Generator,
    score: Callable[..., Any],
) -> tuple[np.ndarray, np.ndarray]:
    n = len(points)
    if n < 3:
        return np.array([], dtype=int), np.zeros(4)
    planes: list[list[float]] = []
    for _ in range(min(segmenter.max_iterations, 80)):
        p1, p2, p3 = points[rng.choice(n, 3, replace=False)]
        v1, v2 = p2 - p1, p3 - p1
        cross = np.array(
            [
                v1[1] * v2[2] - v1[2] * v2[1],
                v1[2] * v2[0] - v1[0] * v2[2],
                v1[0] * v2[1] - v1[1] * v2[0],
            ]
        )
        length = np.linalg.norm(cross)
        if length < 1e-7:
            continue
        normal = cross / length
        planes.append([*normal, float(-np.dot(normal, p1))])
    if not planes:
        return np.array([], dtype=int), np.zeros(4)
    plane_array = np.asarray(planes, dtype=np.float64)
    counts = np.empty(len(plane_array), dtype=np.uintp)
    score(
        points.ctypes.data,
        n,
        plane_array.ctypes.data,
        len(plane_array),
        segmenter.distance_threshold,
        counts.ctypes.data,
    )
    winner = int(np.argmax(counts))
    if counts[winner] == 0:
        return np.array([], dtype=int), np.zeros(4)
    plane = plane_array[winner]
    inliers = np.flatnonzero(
        np.abs(np.dot(points, plane[:3]) + plane[3]) <= segmenter.distance_threshold
    )
    return inliers, plane.copy()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dll", type=Path, required=True)
    parser.add_argument("--guarded", action="store_true")
    parser.add_argument("--checked-abi", action="store_true")
    parser.add_argument("--bridge", action="store_true")
    parser.add_argument("--repeats", type=int, default=31)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    if args.checked_abi and not args.guarded:
        parser.error("--checked-abi requires --guarded")
    if args.bridge and not args.checked_abi:
        parser.error("--bridge requires --checked-abi")
    library = ctypes.CDLL(str(args.dll.resolve(strict=True)))
    native_score: Any = (
        library.s2c_rust_plane_scores_guarded
        if args.checked_abi
        else library.score_guarded
        if args.guarded
        else library.score
    )
    if args.checked_abi:
        native_score.argtypes = [
            ctypes.c_void_p,
            ctypes.c_size_t,
            ctypes.c_void_p,
            ctypes.c_size_t,
            ctypes.c_double,
            ctypes.c_void_p,
            ctypes.c_size_t,
            ctypes.c_void_p,
            ctypes.c_size_t,
        ]
        native_score.restype = ctypes.c_int
    else:
        native_score.argtypes = [
            ctypes.c_void_p,
            ctypes.c_size_t,
            ctypes.c_void_p,
            ctypes.c_size_t,
            ctypes.c_double,
            ctypes.c_void_p,
        ]
        if args.guarded:
            native_score.argtypes = native_score.argtypes + [ctypes.c_void_p]
        native_score.restype = None
    fallback_counts: list[int] = []
    if args.bridge:
        rust_geometry._get_rust_lib = lambda: library

    def score(
        points_address: int,
        n: int,
        planes_address: int,
        m: int,
        threshold: float,
        counts_address: int,
    ) -> None:
        if args.bridge:
            points = np.ctypeslib.as_array(
                (ctypes.c_double * (3 * n)).from_address(points_address)
            ).reshape(n, 3)
            planes = np.ctypeslib.as_array(
                (ctypes.c_double * (4 * m)).from_address(planes_address)
            ).reshape(m, 4)
            counts = np.ctypeslib.as_array(
                (ctypes.c_size_t * m).from_address(counts_address)
            )
            result = rust_geometry.plane_scores_guarded_rust(points, planes, threshold)
            if result is None:
                raise RuntimeError("Native bridge rejected input")
            counts[:] = result
            return
        if not args.guarded:
            native_score(
                points_address, n, planes_address, m, threshold, counts_address
            )
            return
        flags = np.empty(m, dtype=np.uint8)
        if args.checked_abi:
            status = native_score(
                points_address,
                3 * n,
                planes_address,
                4 * m,
                threshold,
                counts_address,
                m,
                flags.ctypes.data,
                m,
            )
            if status:
                raise RuntimeError(f"Native scorer rejected input: {status}")
        else:
            native_score(
                points_address,
                n,
                planes_address,
                m,
                threshold,
                counts_address,
                flags.ctypes.data,
            )
        indices = np.flatnonzero(flags)
        fallback_counts.append(len(indices))
        if len(indices):
            points = np.ctypeslib.as_array(
                (ctypes.c_double * (3 * n)).from_address(points_address)
            ).reshape(n, 3)
            planes = np.ctypeslib.as_array(
                (ctypes.c_double * (4 * m)).from_address(planes_address)
            ).reshape(m, 4)
            counts = np.ctypeslib.as_array(
                (ctypes.c_size_t * m).from_address(counts_address)
            )
            for index in indices:
                plane = planes[index]
                counts[index] = np.count_nonzero(
                    np.abs(np.dot(points, plane[:3]) + plane[3]) <= threshold
                )

    segmenter = GeometricPointSegmenter(distance_threshold_mm=0.05)
    generator = np.random.default_rng(42)
    cases: dict[str, dict[str, Any]] = {}
    for kind in ("plane", "random"):
        for count in (250, 1_000, 10_000):
            points = generator.normal(size=(count, 3))
            if kind == "plane":
                points[:, 2] *= 0.05
            samples: list[list[float]] = [[], []]
            equal = True
            state_equal = True
            for iteration in range(args.repeats):
                results: list[tuple[np.ndarray, np.ndarray] | None] = [None, None]
                states: list[Mapping[str, Any] | None] = [None, None]
                for index in (0, 1) if iteration % 2 == 0 else (1, 0):
                    state = np.random.default_rng(iteration)
                    start = time.perf_counter()
                    results[index] = (
                        segmenter._fit_plane_ransac(points, state)
                        if index == 0
                        else candidate(segmenter, points, state, score)
                    )
                    samples[index].append((time.perf_counter() - start) * 1000)
                    states[index] = state.bit_generator.state
                first_result, second_result = results
                first_state, second_state = states
                assert first_result is not None and second_result is not None
                assert first_state is not None and second_state is not None
                equal &= all(
                    np.array_equal(a, b)
                    for a, b in zip(first_result, second_result, strict=True)
                )
                state_equal &= first_state == second_state
            before, after = map(statistics.median, samples)
            cases[f"{kind}-{count}"] = {
                "baseline_ms": samples[0],
                "candidate_ms": samples[1],
                "median_speedup": before / after,
                "exact_parity": equal,
                "rng_parity": state_equal,
            }
    full_cases: dict[str, dict[str, Any]] = {}
    for kind in ("plane", "random"):
        for count in (250, 1_000, 10_000):
            points = generator.normal(size=(count, 3))
            if kind == "plane":
                points[:, 2] *= 0.05
            worker = GeometricPointSegmenter(distance_threshold_mm=0.05)
            original = worker._fit_plane_ransac

            def native_fit(
                self: GeometricPointSegmenter,
                pts: np.ndarray,
                state: np.random.Generator,
            ) -> tuple[np.ndarray, np.ndarray]:
                return candidate(self, np.ascontiguousarray(pts), state, score)

            replacement = types.MethodType(native_fit, worker)
            complete_samples: list[list[float]] = [[], []]
            expected_result: dict[str, Any] | None = None
            parity = True
            for iteration in range(13):
                for index in (0, 1) if iteration % 2 == 0 else (1, 0):
                    setattr(
                        worker,
                        "_fit_plane_ransac",
                        original if index == 0 else replacement,
                    )
                    start = time.perf_counter()
                    result = worker.segment(points)
                    complete_samples[index].append((time.perf_counter() - start) * 1000)
                    if expected_result is None:
                        expected_result = result
                    parity &= result == expected_result
            before, after = map(statistics.median, complete_samples)
            full_cases[f"{kind}-{count}"] = {
                "baseline_ms": complete_samples[0],
                "candidate_ms": complete_samples[1],
                "median_speedup": before / after,
                "exact_parity": parity,
            }
    boundary_rng = np.random.default_rng(20261203)
    boundary_mismatches = 0
    for _ in range(1000):
        points = boundary_rng.normal(size=(100, 3))
        normal = boundary_rng.normal(size=3)
        normal /= np.linalg.norm(normal)
        offset = float(boundary_rng.normal())
        planes = np.array([[*normal, offset]])
        distances = np.abs(np.dot(points, normal) + offset)
        threshold = float(distances[int(boundary_rng.integers(len(points)))])
        expected_count = int(np.count_nonzero(distances <= threshold))
        counts = np.empty(1, dtype=np.uintp)
        score(
            points.ctypes.data,
            len(points),
            planes.ctypes.data,
            1,
            threshold,
            counts.ctypes.data,
        )
        boundary_mismatches += int(int(counts[0]) != expected_count)
    range_rng = np.random.default_rng(20261205)
    range_cases = 0
    range_mismatches = 0
    for scale in (1e-300, 1e-150, 1e-12, 1.0, 1e12, 1e150, 1e300):
        for _ in range(1000):
            points = range_rng.normal(size=(64, 3)) * scale
            normal = range_rng.normal(size=3)
            normal /= np.linalg.norm(normal)
            offset = float(range_rng.normal() * scale)
            planes = np.array([[*normal, offset]])
            distances = np.abs(np.dot(points, normal) + offset)
            threshold = (
                float(distances[int(range_rng.integers(len(points)))])
                if range_cases % 2 == 0
                else float(range_rng.uniform(0, 2) * scale)
            )
            expected_count = int(np.count_nonzero(distances <= threshold))
            counts = np.empty(1, dtype=np.uintp)
            score(
                points.ctypes.data,
                len(points),
                planes.ctypes.data,
                1,
                threshold,
                counts.ctypes.data,
            )
            range_mismatches += int(int(counts[0]) != expected_count)
            range_cases += 1
    report = {
        "platform": platform.platform(),
        "numpy": np.__version__,
        "repeats": args.repeats,
        "guarded": args.guarded,
        "bridge": args.bridge,
        "fallback_plane_count_total": sum(fallback_counts),
        "boundary_cases": 1000,
        "boundary_count_mismatches": boundary_mismatches,
        "range_cases": range_cases,
        "range_count_mismatches": range_mismatches,
        "limitations": "benchmark-only unsafe ABI; numerical threshold parity is not guaranteed",
        "cases": cases,
        "complete_segment_cases": full_cases,
    }
    output = json.dumps(report, indent=2)
    if args.output:
        args.output.write_text(output + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
