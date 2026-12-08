"""Profile deterministic synthetic unposed SfM with the default detector."""

from __future__ import annotations

import cProfile
import json
import pstats
import runpy
import time
from pathlib import Path
from typing import Any, Callable, cast

import cv2
import numpy as np
import scipy.optimize  # type: ignore[import-untyped]

from scan2cad_recovery.adaptive import photogrammetry


def main() -> None:
    fixture = runpy.run_path("tests/test_w2_reconstruction_algorithms.py")
    images, matrix = fixture["_render_textured_plane_views"]()
    cv2.setRNGSeed(20261203)
    engine = photogrammetry.PhotogrammetryEngine()
    engine._ensure_detectors()
    assert engine._sift is not None
    assert engine._sift.getNFeatures() == 2000
    original: Any = scipy.optimize.least_squares
    original_jacobian: Any = photogrammetry._grouped_bundle_jacobian
    jacobian_residual_calls = 0
    stages: list[dict[str, object]] = []

    def observed_jacobian(fun: Callable[..., Any], *args: Any) -> Any:
        def residual(value: np.ndarray) -> Any:
            nonlocal jacobian_residual_calls
            jacobian_residual_calls += 1
            return fun(value)

        return original_jacobian(residual, *args)

    def observed(
        fun: Callable[..., Any], x0: np.ndarray, *args: Any, **kwargs: Any
    ) -> Any:
        calls = 0

        def residual(value: np.ndarray) -> Any:
            nonlocal calls
            calls += 1
            return fun(value)

        initial = residual(x0)
        start = time.perf_counter()
        result = original(residual, x0, *args, **kwargs)
        stages.append({"variables": len(x0), "residuals": len(initial), "calls": calls,
                       "nfev": result.nfev, "njev": result.njev,
                       "elapsed_ms": (time.perf_counter() - start) * 1000})
        return result

    scipy.optimize.least_squares = observed
    photogrammetry._grouped_bundle_jacobian = observed_jacobian
    profile = cProfile.Profile()
    try:
        start = time.perf_counter()
        profile.enable()
        result = engine.reconstruct_unposed_multiview(images, matrix, min_inliers=10)
        profile.disable()
        elapsed = (time.perf_counter() - start) * 1000
    finally:
        scipy.optimize.least_squares = original
        photogrammetry._grouped_bundle_jacobian = original_jacobian
    stats = cast(Any, pstats.Stats(profile))
    rows = sorted(stats.stats.items(), key=lambda row: row[1][3], reverse=True)
    payload = {"feature_limit_per_image": 2000, "images": len(images), "status": result.status,
               "diagnostics": result.diagnostics, "profiled_ms": elapsed, "least_squares": stages,
               "jacobian_residual_calls": jacobian_residual_calls,
               "note": "One synthetic call with default SIFT and profiler overhead.",
               "top_cumulative": [{"file": key[0], "line": key[1], "function": key[2], "calls": value[1],
                                   "total_seconds": value[2], "cumulative_seconds": value[3]}
                                  for key, value in rows[:15]]}
    Path("docs/superpowers/evidence/sfm-default-profile-counted-2026-12-01.json").write_text(
        json.dumps(payload, indent=2), encoding="utf-8"
    )
    print(json.dumps({key: payload[key] for key in ("status", "profiled_ms", "least_squares", "jacobian_residual_calls")}))


if __name__ == "__main__":
    main()
