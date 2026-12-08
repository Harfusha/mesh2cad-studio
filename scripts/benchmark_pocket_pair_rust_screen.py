"""Paired exact-output screen for pocket-pair Rust dispatch."""

from __future__ import annotations

import json
from pathlib import Path
import statistics
import time
from collections.abc import Callable
from typing import Any, cast

import numpy as np

from scan2cad_recovery.reconstruction import geometric_evidence


Feature = dict[str, Any]
PocketPairCandidates = Callable[
    [np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray],
    list[tuple[int, int, float]] | None,
]


def _features(count: int, active: int) -> tuple[list[Feature], np.ndarray]:
    features = [
        {
            "feature_id": f"plane_{index}",
            "normal": [0.0, 0.0, 1.0],
            "support_face_indices": [index] if index < active else [],
            "distance_mm": index * 2.0,
        }
        for index in range(count)
    ]
    return features, np.tile([0.0, 0.0, 1.0], (active, 1))


def _same(left: list[Feature], right: list[Feature]) -> None:
    assert left == right


def _run(features: list[Feature], normals: np.ndarray) -> list[Feature]:
    return geometric_evidence._detect_pockets_evidence(features, normals)


def benchmark(repeats: int = 9) -> dict[str, Any]:
    native = cast(
        PocketPairCandidates,
        getattr(geometric_evidence, "pocket_pair_candidates_rust"),
    )
    cases: list[dict[str, Any]] = []
    try:
        for count in (8, 16, 31, 32, 64, 128, 256):
            for active in sorted(
                {min(count, value) for value in (2, 4, 6, 8, 16, count)}
            ):
                features, normals = _features(count, active)
                native_times: list[float] = []
                fallback_times: list[float] = []
                for repeat in range(repeats):
                    order = (
                        ((native, native_times), (None, fallback_times))
                        if repeat % 2 == 0
                        else ((None, fallback_times), (native, native_times))
                    )
                    outputs: list[list[Feature]] = []
                    for implementation, samples in order:
                        setattr(
                            geometric_evidence,
                            "pocket_pair_candidates_rust",
                            implementation,
                        )
                        start = time.perf_counter()
                        outputs.append(_run(features, normals))
                        samples.append(time.perf_counter() - start)
                    _same(outputs[0], outputs[1])
                native_median = statistics.median(native_times)
                fallback_median = statistics.median(fallback_times)
                cases.append(
                    {
                        "feature_count": count,
                        "active_feature_count": active,
                        "output_count": len(outputs[0]),
                        "exact_output_parity": True,
                        "native_median_seconds": native_median,
                        "fallback_median_seconds": fallback_median,
                        "speedup": fallback_median / native_median,
                        "native_samples_seconds": native_times,
                        "fallback_samples_seconds": fallback_times,
                    }
                )
    finally:
        setattr(geometric_evidence, "pocket_pair_candidates_rust", native)
    return {"repeats": repeats, "cases": cases}


def main() -> None:
    result = benchmark()
    output = Path("docs/superpowers/evidence/pocket-pair-rust-screen-2026-11-30.json")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
