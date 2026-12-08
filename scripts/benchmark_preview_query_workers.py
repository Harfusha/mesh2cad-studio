"""Screen complete preview latency and parity for cKDTree query worker counts."""

from __future__ import annotations

import json
import os
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol, cast

import numpy as np

from scan2cad_recovery import rust_geometry, viewer_preview


class KDTreeLike(Protocol):
    def query(self, points: np.ndarray, *, k: int, **kwargs: Any) -> Any: ...


def main() -> None:
    dll = Path(
        "crates/scan2cad-geometry-core/target/preview-centroid/release/scan2cad_geometry_core.dll"
    ).resolve(strict=True)
    rust_geometry._find_rust_library = lambda: dll
    rust_geometry._RUST_LIB = None
    if rust_geometry._get_rust_lib() is None:
        raise RuntimeError("Candidate library did not load")
    original_tree = cast(
        Callable[[np.ndarray], KDTreeLike], getattr(viewer_preview, "cKDTree")
    )
    rng = np.random.default_rng(20261201)
    results: dict[str, object] = {}
    try:
        for count, simultaneous in (
            (3_000, 1),
            (5_000, 1),
            (10_000, 1),
            (100_000, 1),
            (100_000, 2),
            (100_000, 4),
        ):
            inputs = [rng.normal(size=(count, 3)) for _ in range(simultaneous)]
            samples: dict[str, list[float]] = {
                str(workers): [] for workers in (1, 2, 4)
            }
            reference: list[dict[str, Any]] | None = None
            for iteration in range(7):
                order = (1, 2, 4) if iteration % 2 == 0 else (4, 2, 1)
                for workers in order:

                    class Tree:
                        def __init__(self, points: np.ndarray) -> None:
                            self.tree = original_tree(points)

                        def query(
                            self, points: np.ndarray, *, k: int, **kwargs: Any
                        ) -> Any:
                            return self.tree.query(points, k=k, workers=workers if k == 15 else 1)

                    setattr(viewer_preview, "cKDTree", Tree)
                    start = time.perf_counter()
                    if simultaneous == 1:
                        output: list[dict[str, Any]] = [
                            viewer_preview.sample_point_cloud_feature_aware(
                                inputs[0], max_points=2500
                            )
                        ]
                    else:
                        with ThreadPoolExecutor(max_workers=simultaneous) as executor:
                            output = list(
                                executor.map(
                                    lambda points: (
                                        viewer_preview.sample_point_cloud_feature_aware(
                                            points, max_points=2500
                                        )
                                    ),
                                    inputs,
                                )
                            )
                    samples[str(workers)].append((time.perf_counter() - start) * 1000)
                    if reference is not None and output != reference:
                        raise RuntimeError(
                            f"Preview output changed for workers={workers}"
                        )
                    reference = output
            results[f"{count}_points_{simultaneous}_concurrent"] = {
                "samples_ms": samples,
                "median_ms": {
                    key: statistics.median(values) for key, values in samples.items()
                },
                "exact_output_parity": True,
            }
    finally:
        setattr(viewer_preview, "cKDTree", original_tree)
    print(json.dumps({"logical_cpus": os.cpu_count(), "results": results}, indent=2))


if __name__ == "__main__":
    main()
