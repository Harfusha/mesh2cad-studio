"""Screen conditional in-front projection in CPU visual hull."""

from __future__ import annotations

import hashlib
import inspect
import json
import statistics
import textwrap
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import numpy as np

from scan2cad_recovery.adaptive import photogrammetry as module


def build_baseline() -> Callable[..., np.ndarray]:
    original = module.PhotogrammetryEngine.compute_visual_hull
    source = textwrap.dedent(inspect.getsource(original))
    old = """        subset = np.count_nonzero(in_front) * 4 < len(grid_pts) * 3
        points = grid_pts[in_front] if subset else grid_pts
        proj, _ = cv2.projectPoints(
            points.astype(np.float64),
            rvec,
            cam.t_vec,
            cam.k_matrix,
            cam.dist_coeffs,
        )
        if subset:
            proj_2d = np.full((len(grid_pts), 2), np.nan)
            proj_2d[in_front] = proj.reshape(-1, 2)
        else:
            proj_2d = proj.reshape(-1, 2)"""
    new = """        proj, _ = cv2.projectPoints(
            grid_pts.astype(np.float64),
            rvec,
            cam.t_vec,
            cam.k_matrix,
            cam.dist_coeffs,
        )
        proj_2d = proj.reshape(-1, 2)"""
    assert source.count(old) == 1
    namespace = dict(original.__globals__)
    namespace["_compute_visual_hull_cuda"] = lambda *args: None
    exec(source.replace(old, new), namespace)
    baseline = namespace.get("compute_visual_hull")
    if not callable(baseline):
        raise TypeError("Generated visual-hull baseline is not callable.")
    return cast(Callable[..., np.ndarray], baseline)


def main() -> None:
    production = module.PhotogrammetryEngine.compute_visual_hull
    baseline = build_baseline()
    rng = np.random.default_rng(42)
    masks = [(rng.random((128, 128)) > 0.15).astype(np.uint8) * 255 for _ in range(4)]
    engine = module.PhotogrammetryEngine()
    timings: dict[str, dict[str, Any]] = {}
    original_cuda = module._compute_visual_hull_cuda
    try:
        module._compute_visual_hull_cuda = lambda *args: None
        for depth in (-20.0, 20.0, 50.0, 90.0, 150.0):
            cameras = [
                module.CameraParameters(
                    k_matrix=np.array([[80.0, 0, 64], [0, 80.0, 64], [0, 0, 1]]),
                    dist_coeffs=np.array([0.03, -0.01, 0.001, -0.002, 0.005]),
                    r_mat=np.eye(3),
                    t_vec=np.array([[offset], [0.0], [depth]]),
                    image_size=(128, 128),
                )
                for offset in (-8.0, -2.0, 3.0, 9.0)
            ]
            bounds = ((-60.0, -60.0, -60.0), (60.0, 60.0, 60.0))
            expected = production(
                engine,
                masks,
                cameras,
                bounds,
                voxel_resolution_mm=2.0,
                max_grid_voxels=400_000,
            )
            samples: dict[str, list[float]] = {"production": [], "baseline": []}
            for i in range(7):
                order = (("production", production), ("baseline", baseline))
                for label, func in order if i % 2 == 0 else reversed(order):
                    start = time.perf_counter()
                    actual = func(
                        engine,
                        masks,
                        cameras,
                        bounds,
                        voxel_resolution_mm=2.0,
                        max_grid_voxels=400_000,
                    )
                    samples[label].append((time.perf_counter() - start) * 1000)
                    assert expected.tobytes() == actual.tobytes()
            timings[str(depth)] = {
                "milliseconds": samples,
                "median_ms": {
                    key: statistics.median(values) for key, values in samples.items()
                },
                "output_points": len(expected),
                "output_sha256": hashlib.sha256(expected.tobytes()).hexdigest(),
            }
        import cv2

        fuzz_counts = {"equal_output": 0, "equal_error": 0}
        for case in range(120):
            cameras = []
            test_masks = []
            for _ in range(2 + case % 3):
                rotation, _ = cv2.Rodrigues(rng.normal(0, 0.6, 3))
                distortion = rng.normal(0, 0.01, (4, 5, 8, 12, 14)[case % 5])
                if case % 19 == 0:
                    distortion = np.zeros(3)  # unsupported OpenCV distortion length
                cameras.append(
                    module.CameraParameters(
                        k_matrix=np.array([[80.0, 0, 32], [0, 80.0, 32], [0, 0, 1]]),
                        dist_coeffs=distortion,
                        r_mat=rotation,
                        t_vec=rng.uniform(-35, 70, (3, 1)),
                        image_size=(64, 64),
                    )
                )
                shape = (64, 64, 3) if case % 23 == 0 else (64, 64)
                test_masks.append(rng.integers(0, 256, shape, dtype=np.uint8))
            bounds = ((-20.0, -20.0, -20.0), (20.0, 20.0, 20.0))
            outcomes: list[tuple[Any, ...]] = []
            for func in (production, baseline):
                try:
                    result = func(
                        engine,
                        test_masks,
                        cameras,
                        bounds,
                        voxel_resolution_mm=3.0,
                    )
                    outcomes.append(
                        ("output", result.shape, result.dtype.str, result.tobytes())
                    )
                except Exception as exc:
                    outcomes.append(("error", type(exc).__name__, str(exc)))
            assert outcomes[0] == outcomes[1], f"parity failed for case {case}"
            fuzz_counts["equal_" + outcomes[0][0]] += 1
    finally:
        module._compute_visual_hull_cuda = original_cuda
    evidence = {
        "source_sha256": hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest(),
        "workload": "four synthetic cameras, 226981 grid points, CPU fallback",
        "camera_depths": timings,
        "randomized_cases": fuzz_counts,
    }
    Path(
        "docs/superpowers/evidence/hull-conditional-projection-screen-2026-12-01.json"
    ).write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(evidence, indent=2))


if __name__ == "__main__":
    main()
