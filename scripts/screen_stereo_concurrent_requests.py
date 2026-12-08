"""Compare two simultaneous stereo requests for the matcher prototype."""

from __future__ import annotations

import hashlib
import json
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable

import numpy as np

from scan2cad_recovery.adaptive import photogrammetry as module
from scripts.screen_stereo_parallel_matchers import StereoFunction, StereoResult, build_candidate


def main() -> None:
    original = module.compute_stereo_disparity_with_lr_check
    candidate = build_candidate()
    rng = np.random.default_rng(42)
    pairs: list[tuple[np.ndarray, np.ndarray]] = []
    for shift in (8, 12):
        left = rng.integers(0, 256, (480, 640), dtype=np.uint8)
        pairs.append((left, np.roll(left, -shift, axis=1)))
    saved = module._stereo_lr_consistency_cuda
    samples: dict[str, list[float]] = {"original": [], "parallel": []}
    try:
        module._stereo_lr_consistency_cuda = lambda *args, **kwargs: None
        expected = [[part.tobytes() for part in original(*pair)] for pair in pairs]
        for i in range(5):
            order = (("original", original), ("parallel", candidate))
            for label, func in order if i % 2 == 0 else reversed(order):
                start = time.perf_counter()
                with ThreadPoolExecutor(max_workers=2) as pool:
                    invoke: Callable[[StereoFunction, tuple[np.ndarray, np.ndarray]], StereoResult]
                    invoke = lambda function, request: function(*request)
                    futures = [pool.submit(invoke, func, pair) for pair in pairs]
                    actual = [future.result() for future in futures]
                samples[label].append((time.perf_counter() - start) * 1000)
                assert [
                    [part.tobytes() for part in result] for result in actual
                ] == expected
    finally:
        module._stereo_lr_consistency_cuda = saved
    evidence = {
        "source_sha256": hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest(),
        "workload": "two simultaneous synthetic 640x480 stereo requests, CPU",
        "milliseconds": samples,
        "median_ms": {
            key: statistics.median(values) for key, values in samples.items()
        },
        "output_sha256": [
            hashlib.sha256(b"".join(parts)).hexdigest() for parts in expected
        ],
    }
    Path(
        "docs/superpowers/evidence/stereo-concurrent-requests-screen-2026-12-01.json"
    ).write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(evidence, indent=2))


if __name__ == "__main__":
    main()
