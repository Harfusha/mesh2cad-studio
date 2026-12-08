"""Screen projecting only in-front grid points in CPU visual hull."""

from __future__ import annotations

import argparse
import hashlib
import inspect
import json
import statistics
import textwrap
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeAlias, cast

import numpy as np

from scan2cad_recovery.adaptive import photogrammetry as module

Bounds: TypeAlias = tuple[tuple[float, float, float], tuple[float, float, float]]
ComputeVisualHull: TypeAlias = Callable[
    [
        module.PhotogrammetryEngine,
        list[np.ndarray],
        list[module.CameraParameters],
        Bounds,
        float,
        int,
    ],
    np.ndarray,
]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="write the screen report to this path")
    options = parser.parse_args()
    original = module.PhotogrammetryEngine.compute_visual_hull
    source = textwrap.dedent(inspect.getsource(original))
    old = """        proj, _ = cv2.projectPoints(
            grid_pts.astype(np.float64),
            rvec,
            cam.t_vec,
            cam.k_matrix,
            cam.dist_coeffs,
        )
        proj_2d = proj.reshape(-1, 2)"""
    new = """        proj, _ = cv2.projectPoints(
            grid_pts[in_front].astype(np.float64),
            rvec,
            cam.t_vec,
            cam.k_matrix,
            cam.dist_coeffs,
        )
        proj_2d = np.full((len(grid_pts), 2), np.nan)
        proj_2d[in_front] = proj.reshape(-1, 2)"""
    assert source.count(old) == 1
    namespace = dict(original.__globals__)
    namespace["_compute_visual_hull_cuda"] = lambda *args: None
    exec(source.replace(old, new), namespace)
    candidate = cast(ComputeVisualHull, namespace["compute_visual_hull"])
    rng = np.random.default_rng(42)
    masks = [(rng.random((128, 128)) > 0.15).astype(np.uint8) * 255 for _ in range(4)]
    engine = module.PhotogrammetryEngine()
    timings: dict[str, dict[str, Any]] = {}
    original_cuda = module._compute_visual_hull_cuda
    try:
        module._compute_visual_hull_cuda = lambda *args: None
        for depth in (20.0, 150.0):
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
            bounds: Bounds = ((-60, -60, -60), (60, 60, 60))
            expected = original(engine, masks, cameras, bounds, 2.0, 400_000)
            samples: dict[str, list[float]] = {"original": [], "candidate": []}
            for i in range(5):
                order = (("original", original), ("candidate", candidate))
                for label, func in order if i % 2 == 0 else reversed(order):
                    start = time.perf_counter()
                    actual = func(engine, masks, cameras, bounds, 2.0, 400_000)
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
    finally:
        module._compute_visual_hull_cuda = original_cuda
    result = {
        "source_sha256": hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest(),
        "workload": "four synthetic cameras, 226981 grid points, CPU fallback",
        "camera_depths": timings,
    }
    output = json.dumps(result, indent=2)
    if options.output is not None:
        options.output.write_text(output + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    main()
