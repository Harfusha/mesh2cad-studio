"""Screen per-scan bounds through the photogrammetry backend with a stub engine."""

from __future__ import annotations

import inspect
import json
import statistics
import textwrap
import time
from pathlib import Path
from typing import Any, Callable, cast

import numpy as np

from scan2cad_recovery.adaptive.backends import photogrammetry_backend
from scan2cad_recovery.adaptive.contracts import (
    BackendResult,
    Observation,
    ReconstructionRequest,
)
from scan2cad_recovery.adaptive.photogrammetry import PhotogrammetryResult

Bounds = tuple[tuple[float, float, float], tuple[float, float, float]]
BackendExecute = Callable[
    [photogrammetry_backend.PhotogrammetryBackend, ReconstructionRequest],
    BackendResult,
]


def main() -> None:
    source = textwrap.dedent(inspect.getsource(photogrammetry_backend.PhotogrammetryBackend.execute))
    old = """        s_all = np.vstack(scan_pts_list)
        min_b = s_all.min(axis=0) - 5.0
        max_b = s_all.max(axis=0) + 5.0"""
    new = """        min_b = np.array([points.min(axis=0) for points in scan_pts_list]).min(axis=0) - 5.0
        max_b = np.array([points.max(axis=0) for points in scan_pts_list]).max(axis=0) + 5.0"""
    if source.count(old) != 1:
        raise RuntimeError("Unexpected photogrammetry bounds source")
    namespace = dict(vars(photogrammetry_backend))
    exec(compile(source.replace(old, new), photogrammetry_backend.__file__, "exec"), namespace)
    methods: dict[str, BackendExecute] = {
        "stacked": photogrammetry_backend.PhotogrammetryBackend.execute,
        "reduced": cast(BackendExecute, namespace["execute"]),
    }

    class Engine:
        def __init__(self) -> None:
            self.bounds: Bounds | None = None

        def extract_foreground_mask(self, image: np.ndarray) -> np.ndarray:
            return np.ones(image.shape[:2], dtype=np.uint8)

        def triangulate_dense_stereo_views(
            self, *args: Any, **kwargs: Any
        ) -> PhotogrammetryResult:
            return PhotogrammetryResult(points_3d=np.empty((0, 3), dtype=np.float32), status="FAILED")

        triangulate_stereo_views = triangulate_dense_stereo_views

        def compute_visual_hull(
            self, masks: Any, cameras: Any, bounds: Bounds, **kwargs: Any
        ) -> np.ndarray:
            self.bounds = bounds
            return np.empty((0, 3), dtype=np.float32)

    image = np.full((16, 16, 3), 127, dtype=np.uint8)
    k = np.array([[10., 0., 8.], [0., 10., 8.], [0., 0., 1.]])
    photos = [
        Observation(
            id=f"p{i}",
            asset_hash=f"photo-{i}",
            source_kind="REFERENCE_PHOTO",
            metadata={
                "image_bgr": image,
                "k_matrix": k,
                "r_mat": np.eye(3),
                "t_vec": [i, 0, 200],
                "units": "mm",
            },
        )
        for i in range(2)
    ]
    rng = np.random.default_rng(20261203)
    results: dict[str, dict[str, Any]] = {}
    for count in (36_000, 1_000_000):
        samples = [
            rng.normal(size=(count // 4, 3)).astype(np.float32) for _ in range(4)
        ]
        scans = [
            Observation(
                id=f"s{i}", asset_hash=f"scan-{i}", source_kind="FERRET_SCAN", samples=a
            )
            for i, a in enumerate(samples)
        ]
        request = ReconstructionRequest(request_id="bounds-screen", observations=photos + scans, target_regions=[])
        timings: dict[str, list[float]] = {name: [] for name in methods}
        expected: tuple[str, str | None, dict[str, Any], Bounds | None] | None = None
        for iteration in range(5):
            for name in (("stacked", "reduced") if iteration % 2 == 0 else ("reduced", "stacked")):
                backend = photogrammetry_backend.PhotogrammetryBackend()
                engine = Engine()
                setattr(backend, "_engine", engine)
                start = time.perf_counter()
                result = methods[name](backend, request)
                timings[name].append((time.perf_counter() - start) * 1000)
                value = (result.status, result.failure_code, result.diagnostic_details, engine.bounds)
                if expected is not None and value != expected:
                    raise AssertionError("Backend result or visual hull bounds mismatch")
                expected = value
        if expected is None:
            raise RuntimeError("No backend timings were produced")
        if expected[1] != "INSUFFICIENT_TRIANGULATED_CORRESPONDENCES":
            raise AssertionError(f"Unexpected backend outcome: {expected}")
        results[str(count)] = {
            "samples_ms": timings,
            "median_ms": {
                name: statistics.median(values) for name, values in timings.items()
            },
            "bounds": expected[-1],
            "failure_code": expected[1],
        }
    report = {"results": results, "note": "Backend path with stubbed stereo and hull; not end-to-end real-photo timing."}
    Path("docs/superpowers/evidence/photo-backend-bounds-screen-2026-12-01.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({key: value["median_ms"] for key, value in results.items()}))


if __name__ == "__main__":
    main()
