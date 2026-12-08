"""Compare CPU triangle-distance fallback with the installed Rust kernel."""

from __future__ import annotations

import hashlib
import json
import statistics
import time
from pathlib import Path

import numpy as np

from scan2cad_recovery import rust_geometry, triangle_distance


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    dll = (
        root
        / "dist/codex-qef-workers-native-20261201/release/scan2cad_geometry_core.dll"
    )
    assert rust_geometry._RUST_LIB is None
    rust_geometry._find_rust_library = lambda: dll
    assert rust_geometry._get_rust_lib() is not None
    rng = np.random.default_rng(42)
    output: dict[str, object] = {}
    for size in (1_000, 50_000, 100_000):
        points = rng.normal(size=(size, 3))
        triangles = rng.normal(size=(size, 3, 3))
        scale = np.geomspace(1e-4, 1e4, size)
        points *= scale[:, None]
        triangles *= scale[:, None, None]
        triangles[:10, 1] = triangles[:10, 0]
        timings: dict[str, list[float]] = {"numpy": [], "rust": []}
        reference: np.ndarray | None = None
        max_abs = 0.0
        for i in range(6):
            for mode in ("numpy", "rust") if i % 2 == 0 else ("rust", "numpy"):
                start = time.perf_counter()
                result = (
                    triangle_distance.point_triangle_distances(points, triangles)
                    if mode == "numpy"
                    else rust_geometry.point_triangle_distances_rust(points, triangles)
                )
                elapsed = (time.perf_counter() - start) * 1000
                assert result is not None
                if reference is None:
                    reference = result.copy()
                else:
                    max_abs = max(max_abs, float(np.max(np.abs(result - reference))))
                    np.testing.assert_allclose(
                        result, reference, rtol=1e-11, atol=1e-12
                    )
                if i:
                    timings[mode].append(elapsed)
        assert reference is not None
        indices = np.linspace(0, size - 1, min(size, 500), dtype=int)
        scalar = np.array(
            [
                triangle_distance.point_triangle_distance(points[j], triangles[j])
                for j in indices
            ]
        )
        np.testing.assert_allclose(reference[indices], scalar, rtol=1e-11, atol=1e-12)
        output[str(size)] = {
            "max_abs_difference": max_abs,
            "scalar_samples": len(indices),
            "median_ms": {k: statistics.median(v) for k, v in timings.items()},
            "samples_ms": timings,
        }
    report = {
        "dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
        "source_sha256": hashlib.sha256(
            Path(triangle_distance.__file__).read_bytes()
        ).hexdigest(),
        "cases": output,
        "limits": "Seeded synthetic paired inputs at scales 1e-4 to 1e4, including degenerate faces; helper-only CPU timing, not full validation or physical accuracy.",
    }
    (
        root / "docs/superpowers/evidence/triangle-distance-fallback-2026-12-01.json"
    ).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
