from __future__ import annotations

import argparse
import json
import statistics
import time
from pathlib import Path

import numpy as np

from scan2cad_recovery import photo_projection, rust_geometry


def _scene():
    depth = 2.0
    nx, ny = 101, 61
    xs = np.linspace(0.35, 0.65, nx) * depth
    ys = np.linspace(0.35, 0.65, ny) * depth
    grid_x, grid_y = np.meshgrid(xs, ys)
    vertices = np.column_stack(
        (grid_x.ravel(), grid_y.ravel(), np.full(nx * ny, depth))
    )
    faces = []
    for row in range(ny - 1):
        for col in range(nx - 1):
            first = row * nx + col
            right = first + 1
            below = first + nx
            diagonal = below + 1
            faces.extend(([first, right, below], [right, diagonal, below]))
    return vertices, np.asarray(faces, dtype=np.int64)


def _run(vertices, faces):
    pose = {
        "status": "READY_FOR_REVIEW",
        "user_confirmed": True,
        "confidence": 0.9,
        "projection_matrix": [
            [1.0, 0.0, 0.0, 0.0],
            [0.0, 1.0, 0.0, 0.0],
            [0.0, 0.0, 1.0, 0.0],
        ],
        "rotation_world_to_camera": np.eye(3).tolist(),
        "translation_world_to_camera_mm": [0.0, 0.0, 0.0],
    }
    annotation = {
        "annotation_id": "benchmark",
        "region_type": "fixture",
        "polygon": [
            {"x": 0.2, "y": 0.2},
            {"x": 0.8, "y": 0.2},
            {"x": 0.8, "y": 0.8},
            {"x": 0.2, "y": 0.8},
        ],
    }
    return photo_projection.propose_photo_region_projection(
        vertices, faces, [annotation], pose, image_width=1000, image_height=1000
    )


def _timed_run(vertices, faces):
    start = time.perf_counter()
    result = _run(vertices, faces)
    return time.perf_counter() - start, result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--dll",
        type=Path,
        default=Path(
            "crates/scan2cad-geometry-core/target/release/scan2cad_geometry_core.dll"
        ),
    )
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()
    dll = args.dll.resolve(strict=True)
    if args.repeats < 1:
        parser.error("--repeats must be positive")

    rust_geometry._RUST_LIB = None
    rust_geometry._find_rust_library = lambda: dll
    lib = rust_geometry._get_rust_lib()
    if lib is None or not hasattr(lib, "s2c_rust_rasterize_triangles_depth"):
        raise RuntimeError(f"DLL does not expose rasterizer: {dll}")

    vertices, faces = _scene()
    rust_rasterizer = photo_projection.rasterize_triangle_depth_into_rust
    rust_batch_rasterizer = photo_projection.rasterize_triangles_depth_into_rust
    rust_samples_rasterizer = photo_projection.rasterize_triangle_samples_rust
    original_clipper = photo_projection.clip_polygons_to_image_rust
    original_fused = photo_projection.clip_rasterize_polygons_to_image_rust
    original_visibility_batch = (
        photo_projection.triangle_visibility_batch_rust_available
    )
    timings = {"python": [], "rust_scalar": [], "rust_batch": []}
    results = {}
    backends = {
        "python": (lambda *args: None, lambda *args: None, lambda *args: None),
        "rust_scalar": (rust_rasterizer, rust_samples_rasterizer, lambda *args: None),
        "rust_batch": (
            rust_rasterizer,
            rust_samples_rasterizer,
            rust_batch_rasterizer,
        ),
    }

    def select(rasterizers):
        (
            photo_projection.rasterize_triangle_depth_into_rust,
            photo_projection.rasterize_triangle_samples_rust,
            photo_projection.rasterize_triangles_depth_into_rust,
        ) = rasterizers
        photo_projection.clip_polygons_to_image_rust = lambda *args: None
        photo_projection.clip_rasterize_polygons_to_image_rust = lambda *args: None
        photo_projection.triangle_visibility_batch_rust_available = lambda: False

    for name, rasterizers in backends.items():
        select(rasterizers)
        _, result = _timed_run(vertices, faces)
        results[name] = result
    for repeat in range(args.repeats):
        names = tuple(backends)
        order = names[repeat % len(names) :] + names[: repeat % len(names)]
        for name in order:
            select(backends[name])
            elapsed, result = _timed_run(vertices, faces)
            timings[name].append(elapsed)
            results[name] = result
    select(backends["rust_batch"])
    photo_projection.clip_polygons_to_image_rust = original_clipper
    photo_projection.clip_rasterize_polygons_to_image_rust = original_fused
    photo_projection.triangle_visibility_batch_rust_available = (
        original_visibility_batch
    )

    if not (results["python"] == results["rust_scalar"] == results["rust_batch"]):
        raise AssertionError("Python, scalar Rust, and batched Rust results differ")
    medians = {name: statistics.median(times) for name, times in timings.items()}
    print(
        json.dumps(
            {
                "faces": len(faces),
                "sample_grid_cells": 1000 * 1000,
                "seconds": timings,
                "median_seconds": medians,
                "scalar_to_batch_speedup": medians["rust_scalar"]
                / medians["rust_batch"],
                "python_to_batch_speedup": medians["python"] / medians["rust_batch"],
                "exact_result_parity": True,
                "mask_sha256": results["rust_batch"]["regions"][0]["mask_sha256"],
                "dll": str(dll),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
