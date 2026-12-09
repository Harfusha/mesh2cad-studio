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
from collections.abc import Callable
from typing import TYPE_CHECKING, Any, cast
from unittest.mock import patch

if TYPE_CHECKING or __package__:
    from scripts.benchmark_photo_projection_raster_rust import _run, _scene
else:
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
    parser.add_argument("--repeats", type=int, default=21)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    dll = args.dll.resolve(strict=True)
    if args.repeats < 1:
        parser.error("--repeats must be positive")

    vertices, faces = _scene()
    clipper = cast(
        Callable[..., Any], getattr(photo_projection, "clip_polygons_to_image_rust")
    )
    fused = cast(
        Callable[..., Any], getattr(photo_projection, "clip_rasterize_polygons_to_image_rust")
    )
    ffi_calls: dict[str, int] = {"separate": 0, "fused": 0}

    def count_separate(*values: Any) -> Any:
        result = clipper(*values)
        if result is None:
            raise RuntimeError("Separate Rust clipping unexpectedly fell back")
        ffi_calls["separate"] += 1
        return result

    def count_fused(*values: Any) -> Any:
        result = fused(*values)
        if result is None:
            raise RuntimeError("Fused Rust rasterizer unexpectedly fell back")
        ffi_calls["fused"] += 1
        return result

    backends: dict[str, tuple[Callable[..., Any], Callable[..., Any]]] = {
        "separate_rust_clip_raster": (count_separate, lambda *values: None),
        "fused_rust_clip_raster": (lambda *values: None, count_fused),
    }
    timings: dict[str, list[float]] = {name: [] for name in backends}
    results: dict[str, Any] = {}

    with ExitStack() as stack:
        stack.enter_context(patch.object(rust_geometry, "_RUST_LIB", None))
        stack.enter_context(patch.object(rust_geometry, "_find_rust_library", lambda: dll))
        lib = rust_geometry._get_rust_lib()
        if lib is None or not hasattr(lib, "s2c_rust_clip_rasterize_polygons_to_image"):
            raise RuntimeError(f"DLL does not expose fused rasterizer: {dll}")
        clip_patch = stack.enter_context(
            patch.object(photo_projection, "clip_polygons_to_image_rust")
        )
        fused_patch = stack.enter_context(
            patch.object(photo_projection, "clip_rasterize_polygons_to_image_rust")
        )

        def select(backend: tuple[Callable[..., Any], Callable[..., Any]]) -> None:
            clip_patch.side_effect = backend[0]
            fused_patch.side_effect = backend[1]

        for name, backend in backends.items():
            select(backend)
            results[name] = _run(vertices, faces)
        ffi_calls.update({name: 0 for name in ffi_calls})

        for repeat in range(args.repeats):
            names = tuple(backends)
            order = names[repeat % 2 :] + names[: repeat % 2]
            for name in order:
                select(backends[name])
                start = time.perf_counter()
                result = _run(vertices, faces)
                timings[name].append(time.perf_counter() - start)
                results[name] = result

    if results["separate_rust_clip_raster"] != results["fused_rust_clip_raster"]:
        raise AssertionError("Fused and separate Rust projection outputs differ")
    medians = {name: statistics.median(values) for name, values in timings.items()}
    payload = {
        "benchmark": "photo projection separate versus fused Rust clip and raster",
        "faces": len(faces),
        "image": [1000, 1000],
        "repeats": args.repeats,
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "cpu": platform.processor(),
        "seconds": timings,
        "median_seconds": medians,
        "separate_to_fused_speedup": medians["separate_rust_clip_raster"]
        / medians["fused_rust_clip_raster"],
        "paired_speedups": [
            separate / fused
            for separate, fused in zip(
                timings["separate_rust_clip_raster"],
                timings["fused_rust_clip_raster"],
                strict=True,
            )
        ],
        "exact_result_parity": True,
        "rust_ffi_calls": ffi_calls,
        "rust_dll": str(dll),
        "rust_dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
    }
    output = json.dumps(payload, indent=2) + "\n"
    if args.output:
        args.output.write_text(output, encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
