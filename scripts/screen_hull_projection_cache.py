"""Compare CPU visual hull with lazy reuse of the float64 projection grid."""

from __future__ import annotations

import hashlib
import inspect
import json
import statistics
import textwrap
import time
from pathlib import Path

import numpy as np

from scan2cad_recovery.adaptive import photogrammetry as module


def main() -> None:
    original = module.PhotogrammetryEngine.compute_visual_hull
    source = textwrap.dedent(inspect.getsource(original))
    before = "    for mask, cam in zip(masks, cams_mm):"
    conversion = "            grid_pts.astype(np.float64),"
    assert source.count(before) == source.count(conversion) == 1
    source = source.replace(before, "    projection_grid = None\n" + before)
    source = source.replace(
        "        proj, _ = cv2.projectPoints(\n" + conversion,
        "        if projection_grid is None:\n"
        "            projection_grid = grid_pts.astype(np.float64)\n"
        "        proj, _ = cv2.projectPoints(\n"
        "            projection_grid,",
    )
    namespace = dict(original.__globals__)
    namespace["_compute_visual_hull_cuda"] = lambda *args: None
    exec(source, namespace)
    candidate = namespace["compute_visual_hull"]
    cameras = [
        module.CameraParameters(
            k_matrix=np.array([[80.0, 0, 64], [0, 80.0, 64], [0, 0, 1]]),
            dist_coeffs=np.array([0.03, -0.01, 0.001, -0.002, 0.005]),
            r_mat=np.eye(3),
            t_vec=np.array([[offset], [0.0], [150.0]]),
            image_size=(128, 128),
        )
        for offset in (-8.0, -2.0, 3.0, 9.0)
    ]
    rng = np.random.default_rng(42)
    masks = [(rng.random((128, 128)) > 0.15).astype(np.uint8) * 255 for _ in cameras]
    engine = module.PhotogrammetryEngine()
    args = (masks, cameras, ((-60, -60, -60), (60, 60, 60)))
    kwargs = {"voxel_resolution_mm": 2.0, "max_grid_voxels": 400_000}
    saved = module._compute_visual_hull_cuda
    timings = {"original": [], "candidate": []}
    try:
        module._compute_visual_hull_cuda = lambda *args: None
        expected = original(engine, *args, **kwargs)
        assert expected.tobytes() == candidate(engine, *args, **kwargs).tobytes()
        for i in range(5):
            order = (("original", original), ("candidate", candidate))
            for label, func in order if i % 2 == 0 else reversed(order):
                start = time.perf_counter()
                actual = func(engine, *args, **kwargs)
                timings[label].append((time.perf_counter() - start) * 1000)
                assert expected.tobytes() == actual.tobytes()
    finally:
        module._compute_visual_hull_cuda = saved
    result = {
        "source_sha256": hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest(),
        "workload": "four synthetic cameras, 226981 grid points, CPU fallback",
        "output_points": len(expected),
        "output_sha256": hashlib.sha256(expected.tobytes()).hexdigest(),
        "milliseconds": timings,
        "median_ms": {
            key: statistics.median(values) for key, values in timings.items()
        },
    }
    Path(
        "docs/superpowers/evidence/hull-projection-grid-cache-screen-2026-12-01.json"
    ).write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
