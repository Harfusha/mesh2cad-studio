"""Compare complete dense and grouped SfM on bounded synthetic views."""

from __future__ import annotations

import argparse
import hashlib
import json
import runpy
import statistics
import time
from pathlib import Path
from typing import Any, Callable, cast

import cv2
import numpy as np
import scipy.optimize  # type: ignore[import-untyped]  # SciPy's optimizer stubs are unavailable.

from scan2cad_recovery.adaptive.photogrammetry import (
    PhotogrammetryEngine,
    PhotogrammetryResult,
)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--features", type=int, default=60)
    parser.add_argument("--views", type=int, choices=(2, 3, 4), default=4)
    parser.add_argument("--repeats", type=int, default=2)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not 10 <= args.features <= 100 or not 1 <= args.repeats <= 5:
        parser.error("features must be 10..100 and repeats 1..5")
    fixture_path = Path("tests/test_w2_reconstruction_algorithms.py")
    images, matrix = cast(
        tuple[list[np.ndarray], np.ndarray],
        runpy.run_path(str(fixture_path))["_render_textured_plane_views"](),
    )
    h, w = images[-1].shape[:2]
    fourth = cv2.warpAffine(
        images[-1], np.asarray([[1, 0, 3], [0, 1, -2]], dtype=np.float32), (w, h)
    )
    images = (images + [fourth])[:args.views]
    solver: Callable[..., Any] = scipy.optimize.least_squares
    samples: dict[str, list[float]] = {"dense": [], "grouped": []}
    expected: PhotogrammetryResult | None = None
    jac_calls: dict[str, list[list[bool]]] = {"dense": [], "grouped": []}

    def run(mode: str) -> tuple[float, PhotogrammetryResult, list[bool]]:
        calls: list[bool] = []

        def observed(
            fun: Callable[..., Any], x0: Any, *other: Any, **kwargs: Any
        ) -> Any:
            calls.append("jac" in kwargs)
            if mode == "dense":
                kwargs.pop("jac", None)
            return solver(fun, x0, *other, **kwargs)

        scipy.optimize.least_squares = observed
        try:
            cv2.setRNGSeed(20261203)
            engine = PhotogrammetryEngine()
            engine._sift = getattr(cv2, "SIFT_create")(nfeatures=args.features)
            engine._orb = getattr(cv2, "ORB_create")(nfeatures=args.features)
            engine._ensure_detectors()
            assert engine._sift is not None
            assert engine._sift.getNFeatures() == args.features
            start = time.perf_counter()
            result = engine.reconstruct_unposed_multiview(images, matrix, min_inliers=10)
            elapsed = (time.perf_counter() - start) * 1000
        finally:
            scipy.optimize.least_squares = solver
        if calls != [True] or not result.diagnostics.get("bundle_adjusted"):
            raise RuntimeError(f"Expected bundle adjustment, observed {calls}: {result.diagnostics}")
        return elapsed, result, calls

    for iteration in range(args.repeats):
        for mode in (("dense", "grouped") if iteration % 2 == 0 else ("grouped", "dense")):
            elapsed, result, calls = run(mode)
            samples[mode].append(elapsed)
            jac_calls[mode].append(calls)
            if expected is not None:
                if expected.status != result.status or expected.diagnostics != result.diagnostics:
                    raise AssertionError("Reconstruction status or diagnostics mismatch")
                if expected.confidence is None or result.confidence is None:
                    raise AssertionError("Reconstruction confidence is required for parity")
                np.testing.assert_array_equal(expected.points_3d.view(np.uint32), result.points_3d.view(np.uint32))
                np.testing.assert_array_equal(expected.confidence.view(np.uint32), result.confidence.view(np.uint32))
                for a, b in zip(expected.camera_poses, result.camera_poses, strict=True):
                    np.testing.assert_array_equal(a.r_mat.view(np.uint64), b.r_mat.view(np.uint64))
                    np.testing.assert_array_equal(a.t_vec.view(np.uint64), b.t_vec.view(np.uint64))
            else:
                expected = result
    assert expected is not None
    payload: dict[str, Any] = {"features": args.features, "views": args.views, "repeats": args.repeats,
               "samples_ms": samples, "median_ms": {name: statistics.median(values) for name, values in samples.items()},
               "diagnostics": expected.diagnostics, "status": expected.status, "exact_parity": True,
               "fixture_sha256": hashlib.sha256(fixture_path.read_bytes()).hexdigest(),
               "source_sha256": hashlib.sha256(Path("scan2cad_recovery/adaptive/photogrammetry.py").read_bytes()).hexdigest(),
               "note": "Synthetic capped-feature views; fourth view is an affine image warp."}
    args.output.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(json.dumps({key: payload[key] for key in ("median_ms", "status", "diagnostics")}))


if __name__ == "__main__":
    main()
