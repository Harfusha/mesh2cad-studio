"""Screen small-cloud batched NumPy cylinder fits; not production code."""

from __future__ import annotations

import argparse
import json
import math
import platform
import statistics
import time
import types
from pathlib import Path
from typing import Any

import numpy as np

import scan2cad_recovery.geometric_segmenter as segmenter_module
from scan2cad_recovery.geometric_segmenter import GeometricPointSegmenter
from scan2cad_recovery.importers import load_scan


def batch(
    segmenter: GeometricPointSegmenter,
    points: np.ndarray,
    rng: np.random.Generator,
) -> tuple[np.ndarray, dict[str, Any]]:
    n = len(points)
    best = np.array([], dtype=int)
    params = {"radius": 0.0, "axis": [0, 0, 1], "center": [0, 0, 0]}
    if n < 4:
        return best, params
    for axis, (ui, vi, _) in [
        ([0.0, 0.0, 1.0], (0, 1, 2)),
        ([1.0, 0.0, 0.0], (1, 2, 0)),
        ([0.0, 1.0, 0.0], (0, 2, 1)),
    ]:
        u, v = points[:, ui], points[:, vi]
        candidates = []
        for _ in range(25):
            idx = rng.choice(n, 3, replace=False)
            us, vs = u[idx], v[idx]
            a = 2 * (us[1] - us[0])
            b = 2 * (vs[1] - vs[0])
            c = us[1] ** 2 + vs[1] ** 2 - us[0] ** 2 - vs[0] ** 2
            d = 2 * (us[2] - us[0])
            e = 2 * (vs[2] - vs[0])
            f = us[2] ** 2 + vs[2] ** 2 - us[0] ** 2 - vs[0] ** 2
            det = a * e - b * d
            if abs(det) < 1e-7:
                continue
            cu, cv = (c * e - b * f) / det, (a * f - c * d) / det
            radius = math.sqrt((us[0] - cu) ** 2 + (vs[0] - cv) ** 2)
            if radius < 1.0 or radius > 500.0:
                continue
            candidates.append((cu, cv, radius))
        if not candidates:
            continue
        values = np.asarray(candidates)
        distances = np.abs(
            np.sqrt((u[:, None] - values[:, 0]) ** 2 + (v[:, None] - values[:, 1]) ** 2)
            - values[:, 2]
        )
        mask = distances <= segmenter.distance_threshold
        counts = np.count_nonzero(mask, axis=0)
        winner = int(np.argmax(counts))
        if counts[winner] > len(best):
            best = np.flatnonzero(mask[:, winner])
            cu, cv, radius = candidates[winner]
            center = [0.0, 0.0, 0.0]
            center[ui], center[vi] = cu, cv
            params = {"radius": radius, "axis": axis, "center": center}
    return best, params


def _same_segmentation(left: dict[str, Any], right: dict[str, Any]) -> bool:
    if left.keys() != right.keys():
        return False
    for key, value in left.items():
        other = right[key]
        if isinstance(value, np.ndarray) or isinstance(other, np.ndarray):
            if not isinstance(value, np.ndarray) or not isinstance(other, np.ndarray):
                return False
            if not np.array_equal(value, other):
                return False
        elif value != other:
            return False
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, default=21)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    gen = np.random.default_rng(42)
    cases: dict[str, dict[str, object]] = {}
    for kind in ("cylinder", "random"):
        for n in (250, 500, 1000):
            if kind == "cylinder":
                theta = gen.uniform(0, 2 * np.pi, n)
                points = np.column_stack(
                    (10 * np.cos(theta), 10 * np.sin(theta), gen.uniform(-20, 20, n))
                )
            else:
                points = gen.normal(size=(n, 3)) * 10
            worker = GeometricPointSegmenter(distance_threshold_mm=0.05, min_inliers=20)
            samples: list[list[float]] = [[], []]
            reference: dict[str, Any] | None = None
            for i in range(args.repeats):
                for j in (0, 1) if i % 2 == 0 else (1, 0):
                    segmenter_module._CYLINDER_BATCH_MAX_POINTS = 0 if j == 0 else 500
                    start = time.perf_counter()
                    result = worker.segment(points)
                    samples[j].append((time.perf_counter() - start) * 1000)
                    if reference is None:
                        reference = result
                    if not _same_segmentation(result, reference):
                        raise AssertionError(f"Segmentation differs: {kind}, {n}")
            a, b = map(statistics.median, samples)
            cases[f"{kind}-{n}"] = {
                "baseline_ms": samples[0],
                "candidate_ms": samples[1],
                "median_speedup": a / b,
                "exact_parity": True,
            }
    root = Path(__file__).resolve().parents[1] / "fixtures/real_scans"
    for name in ("featuretype.stl", "bunny.ply", "fandisk.ply"):
        path = root / name
        cloud = load_scan(path, path.suffix[1:])
        for n in (250, 500):
            points = cloud[np.linspace(0, len(cloud) - 1, n, dtype=int)]
            worker = GeometricPointSegmenter(distance_threshold_mm=0.05, min_inliers=20)
            native_batch = worker._fit_cylinder_ransac_batched
            invoked: list[int] = []

            def counted(
                self: GeometricPointSegmenter,
                pts: np.ndarray,
                state: np.random.Generator,
            ) -> tuple[np.ndarray, dict[str, Any]]:
                invoked.append(len(pts))
                return native_batch(pts, state)

            setattr(
                worker,
                "_fit_cylinder_ransac_batched",
                types.MethodType(counted, worker),
            )
            native_samples: list[list[float]] = [[], []]
            native_reference: dict[str, Any] | None = None
            for i in range(args.repeats):
                for j in (0, 1) if i % 2 == 0 else (1, 0):
                    segmenter_module._CYLINDER_BATCH_MAX_POINTS = 0 if j == 0 else 500
                    start = time.perf_counter()
                    result = worker.segment(points)
                    native_samples[j].append((time.perf_counter() - start) * 1000)
                    if native_reference is None:
                        native_reference = result
                    if not _same_segmentation(result, native_reference):
                        raise AssertionError(f"Segmentation differs: {name}, {n}")
            a, b = map(statistics.median, native_samples)
            cases[f"{name}-{n}"] = {
                "baseline_ms": native_samples[0],
                "candidate_ms": native_samples[1],
                "median_speedup": a / b,
                "candidate_calls": len(invoked),
                "exact_parity": True,
            }
    report = {
        "platform": platform.platform(),
        "numpy": np.__version__,
        "repeats": args.repeats,
        "cases": cases,
    }
    output = json.dumps(report, indent=2)
    if args.output:
        args.output.write_text(output + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
