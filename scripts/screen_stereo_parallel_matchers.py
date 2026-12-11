"""Screen independent parallel SGBM matchers with exact disparity parity."""

from __future__ import annotations

import hashlib
import inspect
import json
import os
import statistics
import textwrap
import time
from pathlib import Path
from typing import Any, Protocol, cast

import numpy as np

from scan2cad_recovery.adaptive import photogrammetry as module


StereoResult = tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]


class StereoFunction(Protocol):
    @property
    def __globals__(self) -> dict[str, Any]: ...

    def __call__(
        self,
        gray1: np.ndarray,
        gray2: np.ndarray,
        *,
        num_disparities: int = 64,
        block_size: int = 5,
        lr_tolerance: float = 2.0,
        min_disp: float = 0.5,
    ) -> StereoResult: ...


def build_candidate() -> StereoFunction:
    original = module.compute_stereo_disparity_with_lr_check
    source = textwrap.dedent(inspect.getsource(original))
    start = source.index("    sgbm = cv2.StereoSGBM_create(")
    end = source.index("    cuda_result = (", start)
    setup = source[start : source.index("    disp_l = ", start)]
    assert setup.count("sgbm = cv2.StereoSGBM_create(") == 1
    factory = "    def matcher():\n" + textwrap.indent(
        setup.replace("    sgbm = ", "    return ", 1), "    "
    )
    parallel = """    from concurrent.futures import ThreadPoolExecutor
    g2_flip = np.ascontiguousarray(gray2[:, ::-1])
    g1_flip = np.ascontiguousarray(gray1[:, ::-1])
    left = matcher()
    right = matcher()
    with ThreadPoolExecutor(max_workers=2) as pool:
        left_future = pool.submit(left.compute, gray1, gray2)
        right_future = pool.submit(right.compute, g2_flip, g1_flip)
        disp_l = left_future.result().astype(np.float32) / 16.0
        disp_r = right_future.result().astype(np.float32)[:, ::-1] / 16.0

"""
    namespace = dict(original.__globals__)
    namespace["_stereo_lr_consistency_cuda"] = lambda *args, **kwargs: None
    exec(source[:start] + factory + parallel + source[end:], namespace)
    return cast(StereoFunction, namespace[original.__name__])


def main() -> None:
    original = module.compute_stereo_disparity_with_lr_check
    candidate = build_candidate()
    rng = np.random.default_rng(42)
    results: dict[str, object] = {}
    saved = module._stereo_lr_consistency_cuda
    try:
        module._stereo_lr_consistency_cuda = lambda *args, **kwargs: None
        for height, width in ((240, 320), (480, 640), (720, 1280)):
            left = rng.integers(0, 256, (height, width), dtype=np.uint8)
            right = np.roll(left, -8, axis=1)
            expected = original(left, right)
            expected_bytes = [array.tobytes() for array in expected]
            samples: dict[str, list[float]] = {"original": [], "parallel": []}
            for i in range(3):
                order = (("original", original), ("parallel", candidate))
                for label, func in order if i % 2 == 0 else reversed(order):
                    tick = time.perf_counter()
                    actual = func(left, right)
                    samples[label].append((time.perf_counter() - tick) * 1000)
                    assert [array.tobytes() for array in actual] == expected_bytes
            results[f"{width}x{height}"] = {
                "milliseconds": samples,
                "median_ms": {
                    key: statistics.median(values) for key, values in samples.items()
                },
                "output_sha256": hashlib.sha256(b"".join(expected_bytes)).hexdigest(),
            }
    finally:
        module._stereo_lr_consistency_cuda = saved
    evidence = {
        "source_sha256": hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest(),
        "input": "seeded shifted synthetic grayscale images",
        "results": results,
    }
    output = Path(
        os.environ.get(
            "SCAN2CAD_STEREO_MATCHER_OUTPUT",
            "docs/superpowers/evidence/stereo-parallel-matchers-screen-2026-12-01.json",
        )
    )
    output.write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(evidence, indent=2))


if __name__ == "__main__":
    main()
