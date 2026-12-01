"""Screen cKDTree leaf sizes for complete feature-aware preview sampling."""

from __future__ import annotations

import hashlib
import json
import statistics
import time
from pathlib import Path

import numpy as np

from scan2cad_recovery import rust_geometry, viewer_preview
from scan2cad_recovery.importers import load_scan


def main():
    root = Path(__file__).resolve().parents[1]
    dll = (
        root
        / "crates/scan2cad-geometry-core/target/preview-centroid/release/scan2cad_geometry_core.dll"
    )
    rust_geometry._find_rust_library = lambda: dll
    rust_geometry._RUST_LIB = None
    if rust_geometry._get_rust_lib() is None:
        raise RuntimeError("Candidate library unavailable")
    rng = np.random.default_rng(42)
    cases = {
        "normal-3000": rng.normal(size=(3000, 3)),
        "normal-50000": rng.normal(size=(50000, 3)),
        "integer-grid-50000": rng.integers(-20, 21, size=(50000, 3)).astype(np.float64),
    }
    sources = {}
    for name in ("bunny.ply", "fandisk.ply"):
        path = root / "fixtures/real_scans" / name
        cases[name] = load_scan(path, "ply")
        sources[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    original_tree = viewer_preview.cKDTree
    report = {}
    sizes = (8, 16, 24, 32, 48, 64)
    try:
        for name, points in cases.items():
            samples = {str(size): [] for size in sizes}
            exact = {str(size): True for size in sizes}
            viewer_preview.cKDTree = original_tree
            reference = viewer_preview.sample_point_cloud_feature_aware(
                points, max_points=500
            )
            for iteration in range(5):
                for size in sizes if iteration % 2 == 0 else sizes[::-1]:

                    def tree(points, *, leafsize=size):
                        return original_tree(
                            points, leafsize=leafsize if len(points) >= 3000 else 16
                        )

                    viewer_preview.cKDTree = tree
                    start = time.perf_counter()
                    output = viewer_preview.sample_point_cloud_feature_aware(
                        points, max_points=500
                    )
                    samples[str(size)].append((time.perf_counter() - start) * 1000)
                    if output != reference:
                        exact[str(size)] = False
            report[name] = {
                "points": len(points),
                "source_sha256": sources.get(name),
                "samples_ms": samples,
                "median_ms": {
                    key: statistics.median(values) for key, values in samples.items()
                },
                "exact_output_parity": exact,
            }
    finally:
        viewer_preview.cKDTree = original_tree
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
