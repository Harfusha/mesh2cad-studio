"""Compare stacked and per-scan bounds before visual hull construction."""

from __future__ import annotations

import json
import statistics
import time
from pathlib import Path

import numpy as np


def stacked(arrays: list[np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
    all_points = np.vstack(arrays)
    return all_points.min(axis=0) - 5.0, all_points.max(axis=0) + 5.0


def reduced(arrays: list[np.ndarray]) -> tuple[np.ndarray, np.ndarray]:
    lower = np.array([points.min(axis=0) for points in arrays]).min(axis=0)
    upper = np.array([points.max(axis=0) for points in arrays]).max(axis=0)
    return lower - 5.0, upper + 5.0


def equal(a: tuple[np.ndarray, np.ndarray], b: tuple[np.ndarray, np.ndarray]) -> bool:
    return all(np.array_equal(left.view(np.uint8), right.view(np.uint8)) for left, right in zip(a, b, strict=True))


def main() -> None:
    rng = np.random.default_rng(20261203)
    checked = 0
    special = np.array([-np.inf, -1.0, -0.0, 0.0, 1.0, np.inf, np.nan])
    for dtype in (np.float32, np.float64):
        for _ in range(3000):
            arrays: list[np.ndarray] = [rng.choice(special, size=(int(rng.integers(1, 25)), 3)).astype(dtype)
                                         for _ in range(int(rng.integers(1, 8)))]
            if not equal(stacked(arrays), reduced(arrays)):
                raise AssertionError(f"bounds mismatch for {dtype}")
            checked += 1
    arrays = [rng.normal(size=(250_000, 3)).astype(np.float32) for _ in range(4)]
    times: dict[str, list[float]] = {"stacked": [], "reduced": []}
    for iteration in range(7):
        values: dict[str, tuple[np.ndarray, np.ndarray]] = {}
        for name in (("stacked", "reduced") if iteration % 2 == 0 else ("reduced", "stacked")):
            start = time.perf_counter()
            values[name] = (stacked if name == "stacked" else reduced)(arrays)
            times[name].append((time.perf_counter() - start) * 1000)
        if not equal(values["stacked"], values["reduced"]):
            raise AssertionError("large bounds mismatch")
    result = {"special_cases": checked, "points": sum(map(len, arrays)), "samples_ms": times,
              "median_ms": {name: statistics.median(values) for name, values in times.items()},
              "note": "Bounds computation only; no full backend or peak-memory measurement."}
    Path("docs/superpowers/evidence/photo-scan-bounds-screen-2026-12-01.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps({key: result[key] for key in ("special_cases", "points", "median_ms")}))


if __name__ == "__main__":
    main()
