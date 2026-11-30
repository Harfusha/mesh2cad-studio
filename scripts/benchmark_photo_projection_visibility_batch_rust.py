from __future__ import annotations

import argparse
import hashlib
import json
import platform
import statistics
import sys
import time
from pathlib import Path

from benchmark_photo_projection_raster_rust import _run, _scene
from scan2cad_recovery import photo_projection, rust_geometry


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--dll",
        type=Path,
        default=Path(
            "crates/scan2cad-geometry-core/target/release/scan2cad_geometry_core.dll"
        ),
    )
    parser.add_argument("--repeats", type=int, default=21)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    dll = args.dll.resolve(strict=True)
    if args.repeats < 1:
        parser.error("--repeats must be positive")

    rust_geometry._RUST_LIB = None
    rust_geometry._find_rust_library = lambda: dll
    lib = rust_geometry._get_rust_lib()
    if lib is None or not hasattr(lib, "s2c_rust_classify_triangle_visibility_batch"):
        raise RuntimeError(f"DLL does not expose visibility batch: {dll}")

    vertices, faces = _scene()
    classify = photo_projection.classify_triangle_visibility_batch_rust
    calls = 0

    def require_batch(*values):
        nonlocal calls
        result = classify(*values)
        if result is None:
            raise RuntimeError("Batched visibility unexpectedly fell back")
        calls += 1
        return result

    backends = {
        "per_triangle_rust": False,
        "batch_rust": True,
    }
    timings = {name: [] for name in backends}
    results = {}

    def select(enabled):
        photo_projection.triangle_visibility_batch_rust_available = lambda: enabled
        photo_projection.classify_triangle_visibility_batch_rust = require_batch

    for name, enabled in backends.items():
        select(enabled)
        results[name] = _run(vertices, faces)
    calls = 0

    for repeat in range(args.repeats):
        names = tuple(backends)
        order = names[repeat % 2 :] + names[: repeat % 2]
        for name in order:
            select(backends[name])
            start = time.perf_counter()
            result = _run(vertices, faces)
            timings[name].append(time.perf_counter() - start)
            results[name] = result
    photo_projection.classify_triangle_visibility_batch_rust = classify
    photo_projection.triangle_visibility_batch_rust_available = (
        rust_geometry.triangle_visibility_batch_rust_available
    )

    if results["per_triangle_rust"] != results["batch_rust"]:
        raise AssertionError("Batched visibility changed photo projection output")
    medians = {name: statistics.median(values) for name, values in timings.items()}
    payload = {
        "benchmark": "photo projection per-triangle versus batched Rust visibility sampling",
        "faces": len(faces),
        "image": [1000, 1000],
        "repeats": args.repeats,
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "cpu": platform.processor(),
        "seconds": timings,
        "median_seconds": medians,
        "per_triangle_to_batch_speedup": medians["per_triangle_rust"]
        / medians["batch_rust"],
        "paired_speedups": [
            single / batch
            for single, batch in zip(
                timings["per_triangle_rust"], timings["batch_rust"], strict=True
            )
        ],
        "exact_result_parity": True,
        "batch_rust_ffi_calls": calls,
        "rust_dll": str(dll),
        "rust_dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
    }
    output = json.dumps(payload, indent=2) + "\n"
    if args.output:
        args.output.write_text(output, encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
