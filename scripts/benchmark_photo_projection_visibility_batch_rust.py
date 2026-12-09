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

import numpy as np
import trimesh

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
    parser.add_argument("--fixture", type=Path)
    parser.add_argument("--large-grid", action="store_true")
    parser.add_argument("--face-copies", type=int, default=1)
    args = parser.parse_args()
    dll = args.dll.resolve(strict=True)
    if args.repeats < 1 or args.face_copies < 1:
        parser.error("--repeats and --face-copies must be positive")
    if args.fixture and args.large_grid:
        parser.error("choose a fixture or the large grid")

    vertices: np.ndarray
    faces: np.ndarray
    if args.fixture:
        mesh = trimesh.load_mesh(args.fixture, file_type="ply", process=True)
        if not isinstance(mesh, trimesh.Trimesh):
            raise TypeError("Visibility benchmark fixture must load as one triangle mesh")
        vertices = np.asarray(mesh.vertices, dtype=np.float64)
        vertices = (vertices - (vertices.min(axis=0) + vertices.max(axis=0)) / 2) * (
            0.5 / np.ptp(vertices, axis=0).max()
        ) + np.array([1.0, 1.0, 2.0])
        faces = np.asarray(mesh.faces, dtype=np.int64)
    elif args.large_grid:
        nx, ny = 276, 201
        x, y = np.meshgrid(np.linspace(0.45, 1.55, nx), np.linspace(0.45, 1.55, ny))
        vertices = np.column_stack((x.ravel(), y.ravel(), np.full(nx * ny, 2.0)))
        first = (np.arange(ny - 1)[:, None] * nx + np.arange(nx - 1)).ravel()
        faces = np.stack((np.column_stack((first, first + 1, first + nx)),
                          np.column_stack((first + 1, first + nx + 1, first + nx))),
                         axis=1).reshape(-1, 3)
    else:
        vertices, faces = _scene()
    if args.face_copies > 1:
        points_per_copy = len(vertices)
        faces = np.concatenate([faces + i * points_per_copy for i in range(args.face_copies)])
        vertices = np.concatenate([vertices + [0.0, 0.0, 0.1 * i] for i in range(args.face_copies)])
    classify = cast(
        Callable[..., Any],
        getattr(photo_projection, "classify_triangle_visibility_batch_rust"),
    )
    calls: list[int] = []

    def require_batch(*values: Any) -> Any:
        result = classify(*values)
        if result is None:
            raise RuntimeError("Batched visibility unexpectedly fell back")
        calls.append(len(values[0]))
        return result

    backends: dict[str, bool] = {
        "per_triangle_rust": False,
        "batch_rust": True,
    }
    timings: dict[str, list[float]] = {name: [] for name in backends}
    results: dict[str, Any] = {}

    with ExitStack() as stack:
        stack.enter_context(patch.object(rust_geometry, "_RUST_LIB", None))
        stack.enter_context(patch.object(rust_geometry, "_find_rust_library", lambda: dll))
        lib = rust_geometry._get_rust_lib()
        if lib is None or not hasattr(lib, "s2c_rust_classify_triangle_visibility_batch"):
            raise RuntimeError(f"DLL does not expose visibility batch: {dll}")
        availability_patch = stack.enter_context(
            patch.object(photo_projection, "triangle_visibility_batch_rust_available")
        )
        classifier_patch = stack.enter_context(
            patch.object(photo_projection, "classify_triangle_visibility_batch_rust")
        )

        def select(enabled: bool) -> None:
            availability_patch.return_value = enabled
            classifier_patch.side_effect = require_batch

        for name, enabled in backends.items():
            select(enabled)
            results[name] = _run(vertices, faces)
        calls.clear()

        for repeat in range(args.repeats):
            names = tuple(backends)
            order = names[repeat % 2 :] + names[: repeat % 2]
            for name in order:
                select(backends[name])
                start = time.perf_counter()
                result = _run(vertices, faces)
                timings[name].append(time.perf_counter() - start)
                results[name] = result

    if results["per_triangle_rust"] != results["batch_rust"]:
        raise AssertionError("Batched visibility changed photo projection output")
    if len(calls) < args.repeats:
        raise AssertionError("Batched visibility was not used for every measured run")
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
        "batch_rust_ffi_calls": len(calls),
        "batch_face_counts": calls,
        "face_copies": args.face_copies,
        "large_grid": args.large_grid,
        "rust_dll": str(dll),
        "rust_dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
        "fixture": str(args.fixture) if args.fixture else None,
        "fixture_sha256": hashlib.sha256(args.fixture.read_bytes()).hexdigest() if args.fixture else None,
        "result_sha256": hashlib.sha256(json.dumps(results["batch_rust"], sort_keys=True).encode()).hexdigest(),
        "status": results["batch_rust"].get("status"),
        "regions": [
            {key: region.get(key) for key in ("visible_face_count", "ambiguous_face_count",
                                               "occluded_face_count", "mask_sha256")}
            for region in results["batch_rust"].get("regions", [])
        ],
    }
    output = json.dumps(payload, indent=2) + "\n"
    if args.output:
        args.output.write_text(output, encoding="utf-8")
    print(output, end="")


if __name__ == "__main__":
    main()
