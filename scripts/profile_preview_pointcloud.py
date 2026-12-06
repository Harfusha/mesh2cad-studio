"""Profile the complete point-cloud preview on a deterministic synthetic PLY."""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import tempfile
import time
from pathlib import Path

import numpy as np

from scan2cad_recovery import preview_worker, rust_geometry, viewer_preview
from scan2cad_recovery.importers import MAX_POINTS

PREVIEW_POINT_BUDGET = 2500


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dll", type=Path, required=True)
    parser.add_argument("--points", type=int, default=60_000)
    parser.add_argument("--workers", type=int, choices=(1, 2, 4), default=4)
    args = parser.parse_args()
    if not PREVIEW_POINT_BUDGET < args.points <= MAX_POINTS:
        parser.error(
            f"--points must be between {PREVIEW_POINT_BUDGET + 1} and {MAX_POINTS}"
        )
    rust_geometry._find_rust_library = lambda: args.dll.resolve(strict=True)
    rust_geometry._RUST_LIB = None
    lib = rust_geometry._get_rust_lib()
    if lib is None or not hasattr(lib, "s2c_rust_neighbor_centroid_deltas"):
        raise RuntimeError("native centroid kernel unavailable")
    original_tree = viewer_preview.cKDTree
    original_load = preview_worker.load_scan
    original_centroid = rust_geometry.neighbor_centroid_deltas_rust
    timings = {}

    def measure(name, function, *args, **kwargs):
        wall, cpu = time.perf_counter(), time.process_time()
        try:
            return function(*args, **kwargs)
        finally:
            values = timings.setdefault(name, [0.0, 0.0])
            values[0] += (time.perf_counter() - wall) * 1000
            values[1] += (time.process_time() - cpu) * 1000

    class ObservedTree:
        def __init__(self, *args, **kwargs):
            self.tree = measure("tree_build", original_tree, *args, **kwargs)

        def query(self, *args, **kwargs):
            if "workers" in kwargs:
                kwargs["workers"] = args_workers
            return measure("tree_query", self.tree.query, *args, **kwargs)

    args_workers = args.workers
    viewer_preview.cKDTree = ObservedTree
    preview_worker.load_scan = lambda *a, **k: measure("load_scan", original_load, *a, **k)
    rust_geometry.neighbor_centroid_deltas_rust = lambda *a, **k: measure("native_centroid", original_centroid, *a, **k)
    points = np.random.default_rng(42).normal(size=(args.points, 3)).astype("<f4")
    samples = []
    with tempfile.TemporaryDirectory(prefix="scan2cad-profile-") as temp:
        path = Path(temp) / "scan.ply"
        header = f"ply\nformat binary_little_endian 1.0\nelement vertex {len(points)}\n"
        header += "property float x\nproperty float y\nproperty float z\nend_header\n"
        path.write_bytes(header.encode() + points.tobytes())
        expected = None
        for _ in range(7):
            timings.clear()
            wall, cpu = time.perf_counter(), time.process_time()
            result = preview_worker.preview(path, "ply", 1.0, PREVIEW_POINT_BUDGET)
            total = [(time.perf_counter() - wall) * 1000, (time.process_time() - cpu) * 1000]
            if expected is not None:
                assert result == expected
            expected = result
            assert "native_centroid" in timings
            samples.append({"total": total, **timings})
    encoded = json.dumps(expected, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    print(json.dumps({"workers": args.workers, "result_sha256": hashlib.sha256(encoded).hexdigest(),
                      "samples_ms_wall_cpu": samples, "exact_parity": True,
                      "median_ms_wall_cpu": {name: [statistics.median(s[name][i] for s in samples)
                                                    for i in range(2)] for name in samples[0]}}, indent=2))


if __name__ == "__main__":
    main()
