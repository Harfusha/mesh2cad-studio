from __future__ import annotations

import argparse
import hashlib
import json
import platform
import statistics
import sys
import time
from contextlib import ExitStack
from pathlib import Path
from typing import Any, Callable, cast
from unittest.mock import patch

import numpy as np

from benchmark_photo_projection_raster_rust import _run, _scene
from scan2cad_recovery import photo_projection, rust_geometry


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--dll",
        type=Path,
        default=Path(
            "crates/scan2cad-geometry-core/target/release/scan2cad_geometry_core.dll"
        ),
    )
    parser.add_argument("--repeats", type=int, default=7)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    dll = args.dll.resolve(strict=True)
    if args.repeats < 1:
        parser.error("--repeats must be positive")

    make_scene = cast(Callable[[], tuple[np.ndarray, np.ndarray]], _scene)
    run_projection = cast(Callable[[np.ndarray, np.ndarray], Any], _run)
    vertices, faces = make_scene()
    rust_clip = cast(
        Callable[..., Any], getattr(photo_projection, "clip_polygons_to_image_rust")
    )
    calls = 0

    def require_rust_clip(*values: Any) -> Any:
        nonlocal calls
        result = rust_clip(*values)
        if result is None:
            raise RuntimeError("Rust polygon clip unexpectedly fell back")
        calls += 1
        return result

    backends: dict[str, Callable[..., Any]] = {
        "python_clip": lambda *values: None,
        "rust_clip": require_rust_clip,
    }
    times: dict[str, list[float]] = {name: [] for name in backends}
    results: dict[str, Any] = {}

    with ExitStack() as stack:
        stack.enter_context(patch.object(rust_geometry, "_RUST_LIB", None))
        stack.enter_context(patch.object(rust_geometry, "_find_rust_library", lambda: dll))
        lib = rust_geometry._get_rust_lib()
        if lib is None or not hasattr(lib, "s2c_rust_clip_polygons_to_image"):
            raise RuntimeError(f"DLL does not expose polygon clipping: {dll}")
        stack.enter_context(
            patch.object(photo_projection, "clip_rasterize_polygons_to_image_rust", lambda *values: None)
        )
        stack.enter_context(
            patch.object(photo_projection, "triangle_visibility_batch_rust_available", lambda: False)
        )
        clip_patch = stack.enter_context(
            patch.object(photo_projection, "clip_polygons_to_image_rust")
        )
        for name, clipper in backends.items():
            clip_patch.side_effect = clipper
            results[name] = run_projection(vertices, faces)
        calls = 0
        for repeat in range(args.repeats):
            order = tuple(backends)[repeat % 2 :] + tuple(backends)[: repeat % 2]
            for name in order:
                clip_patch.side_effect = backends[name]
                start = time.perf_counter()
                result = run_projection(vertices, faces)
                times[name].append(time.perf_counter() - start)
                results[name] = result

    if results["python_clip"] != results["rust_clip"]:
        raise AssertionError("Python and Rust clipping changed projection output")
    medians = {name: statistics.median(values) for name, values in times.items()}
    payload = {
        "benchmark": "photo projection batched Rust raster, Python versus Rust polygon clipping",
        "faces": len(faces),
        "image": [1000, 1000],
        "repeats": args.repeats,
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "cpu": platform.processor(),
        "seconds": times,
        "median_seconds": medians,
        "python_to_rust_clip_speedup": medians["python_clip"] / medians["rust_clip"],
        "paired_speedups": [
            python / rust
            for python, rust in zip(
                times["python_clip"], times["rust_clip"], strict=True
            )
        ],
        "exact_result_parity": True,
        "rust_clip_ffi_calls": calls,
        "rust_dll": str(dll),
        "rust_dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
    }
    output = json.dumps(payload, indent=2) + "\n"
    if args.output:
        args.output.write_text(output, encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
