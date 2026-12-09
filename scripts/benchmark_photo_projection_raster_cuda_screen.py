from __future__ import annotations

import argparse
import hashlib
import json
import platform
import statistics
import time
from collections.abc import Callable
from contextlib import ExitStack
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast
from unittest.mock import patch

import numpy as np
import torch

from scan2cad_recovery import photo_projection, rust_geometry
if TYPE_CHECKING or __package__:
    from scripts.benchmark_photo_projection_raster_rust import _run, _scene
else:
    from benchmark_photo_projection_raster_rust import _run, _scene


def _cuda_rasterize(
    uv: np.ndarray,
    depths: np.ndarray,
    width: int,
    height: int,
    step: int,
    depth_buffer: np.ndarray,
    max_checks: int,
) -> int | None:
    uv = np.asarray(uv, dtype=np.float64)
    depths = np.asarray(depths, dtype=np.float64)
    grid_width = (width + step - 1) // step
    grid_height = (height + step - 1) // step
    face_ids_list: list[np.ndarray] = []
    rows_list: list[np.ndarray] = []
    cols_list: list[np.ndarray] = []
    checks = 0
    for face_index, triangle in enumerate(uv):
        xs, ys = triangle[:, 0], triangle[:, 1]
        min_x, max_x = float(xs.min()), float(xs.max())
        min_y, max_y = float(ys.min()), float(ys.max())
        if max_x < 0.0 or min_x > 1.0 or max_y < 0.0 or min_y > 1.0:
            continue
        min_x, max_x, min_y, max_y = np.clip((min_x, max_x, min_y, max_y), 0.0, 1.0)
        col0 = max(0, min(grid_width - 1, int(np.ceil(min_x * width / step - 0.5))))
        col1 = min(grid_width - 1, int(np.floor(max_x * width / step - 0.5)))
        row0 = max(0, min(grid_height - 1, int(np.ceil(min_y * height / step - 0.5))))
        row1 = min(grid_height - 1, int(np.floor(max_y * height / step - 0.5)))
        if col0 > col1 or row0 > row1:
            continue
        face_rows, face_cols = np.mgrid[row0 : row1 + 1, col0 : col1 + 1]
        checks += face_rows.size
        if checks > max_checks:
            return None
        rows_list.append(face_rows.ravel())
        cols_list.append(face_cols.ravel())
        face_ids_list.append(np.full(face_rows.size, face_index, dtype=np.int64))
    if checks == 0:
        return 0

    face_ids = torch.as_tensor(np.concatenate(face_ids_list), device="cuda")
    rows = torch.as_tensor(np.concatenate(rows_list), device="cuda")
    cols = torch.as_tensor(np.concatenate(cols_list), device="cuda")
    triangles = torch.as_tensor(uv, dtype=torch.float64, device="cuda")[face_ids]
    triangle_depths = torch.as_tensor(depths, dtype=torch.float64, device="cuda")[
        face_ids
    ]
    px = (
        torch.minimum(
            (cols.to(torch.float64) + 0.5) * step,
            torch.tensor(width - 0.5, device="cuda", dtype=torch.float64),
        )
        / width
    )
    py = (
        torch.minimum(
            (rows.to(torch.float64) + 0.5) * step,
            torch.tensor(height - 0.5, device="cuda", dtype=torch.float64),
        )
        / height
    )
    ax, ay = triangles[:, 0, 0], triangles[:, 0, 1]
    bx, by = triangles[:, 1, 0], triangles[:, 1, 1]
    cx, cy = triangles[:, 2, 0], triangles[:, 2, 1]
    denominator = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
    valid = denominator.abs() > 1e-15
    safe_denominator = torch.where(valid, denominator, 1.0)
    w0 = ((by - cy) * (px - cx) + (cx - bx) * (py - cy)) / safe_denominator
    w1 = ((cy - ay) * (px - cx) + (ax - cx) * (py - cy)) / safe_denominator
    w2 = 1.0 - w0 - w1
    inverse_depth = (
        w0 / triangle_depths[:, 0]
        + w1 / triangle_depths[:, 1]
        + w2 / triangle_depths[:, 2]
    )
    covered = (
        valid
        & (w0 >= -1e-12)
        & (w1 >= -1e-12)
        & (w2 >= -1e-12)
        & torch.isfinite(inverse_depth)
        & (inverse_depth > 0.0)
    )
    cells = (rows * grid_width + cols)[covered]
    values = 1.0 / inverse_depth[covered]
    output = torch.as_tensor(np.array(depth_buffer, copy=True), device="cuda")
    output.scatter_reduce_(0, cells, values, reduce="amin", include_self=True)
    depth_buffer[:] = output.cpu().numpy()
    return checks


def _result_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, default=lambda item: item.tolist())


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--dll",
        type=Path,
        default=Path(
            "crates/scan2cad-geometry-core/target/release/scan2cad_geometry_core.dll"
        ),
    )
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if not torch.cuda.is_available():
        parser.error("CUDA is required for this screen")
    if args.repeats < 3 or not args.dll.is_file():
        parser.error("repeats >= 3 and an existing Rust DLL are required")

    vertices, faces = _scene()
    original = cast(
        Callable[..., Any],
        getattr(photo_projection, "rasterize_triangles_depth_into_rust"),
    )
    buffers: dict[str, np.ndarray] = {}
    results: dict[str, Any] = {}
    timings: dict[str, list[float]] = {"rust_batch": [], "cuda_screen": []}

    with ExitStack() as stack:
        stack.enter_context(patch.object(rust_geometry, "_RUST_LIB", None))
        stack.enter_context(
            patch.object(rust_geometry, "_find_rust_library", lambda: args.dll.resolve())
        )
        lib = rust_geometry._get_rust_lib()
        if lib is None or not hasattr(lib, "s2c_rust_rasterize_triangles_depth"):
            raise RuntimeError(f"Rust batch rasterizer unavailable: {args.dll}")
        rasterizer_patch = stack.enter_context(
            patch.object(photo_projection, "rasterize_triangles_depth_into_rust")
        )
        stack.enter_context(
            patch.object(
                photo_projection,
                "clip_rasterize_polygons_to_image_rust",
                lambda *values: None,
            )
        )

        def run(name: str, rasterizer: Callable[..., Any]) -> float:
            def capture(
                uv: np.ndarray,
                depths: np.ndarray,
                width: int,
                height: int,
                step: int,
                buffer: np.ndarray,
                budget: int,
            ) -> int:
                checks = rasterizer(uv, depths, width, height, step, buffer, budget)
                if not isinstance(checks, int):
                    raise RuntimeError(f"{name} depth rasterizer did not report checks")
                buffers[name] = buffer.copy()
                return checks

            rasterizer_patch.side_effect = capture
            started = time.perf_counter()
            result = _run(vertices, faces)
            torch.cuda.synchronize()
            elapsed = time.perf_counter() - started
            results[name] = result
            return elapsed

        run("rust_batch", original)
        run("cuda_screen", _cuda_rasterize)
        torch.cuda.synchronize()
        torch.cuda.reset_peak_memory_stats()
        for repeat in range(args.repeats):
            order = (
                ("cuda_screen", "rust_batch")
                if repeat % 2
                else ("rust_batch", "cuda_screen")
            )
            for name in order:
                function = original if name == "rust_batch" else _cuda_rasterize
                timings[name].append(run(name, function))

    rust_depth = buffers["rust_batch"]
    cuda_depth = buffers["cuda_screen"]
    if not np.array_equal(np.isinf(rust_depth), np.isinf(cuda_depth)):
        raise AssertionError("CUDA screen changed uncovered depth cells")
    finite = np.isfinite(rust_depth) & np.isfinite(cuda_depth)
    max_depth_error = float(
        np.max(np.abs(rust_depth[finite] - cuda_depth[finite]), initial=0.0)
    )
    if _result_json(results["rust_batch"]) != _result_json(results["cuda_screen"]):
        raise AssertionError("CUDA screen changed the photo projection result")
    if not np.allclose(rust_depth, cuda_depth, rtol=0.0, atol=1e-12):
        raise AssertionError(
            f"depth-buffer parity failed: max_abs_error={max_depth_error}"
        )

    medians = {name: statistics.median(samples) for name, samples in timings.items()}
    rust_path = args.dll.resolve()
    evidence = {
        "schema_version": 1,
        "benchmark": "photo visibility depth raster CUDA screen versus Rust batch",
        "device": torch.cuda.get_device_name(0),
        "torch": torch.__version__,
        "cuda_runtime": torch.version.cuda,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "rust_dll": str(rust_path),
        "rust_dll_sha256": hashlib.sha256(rust_path.read_bytes()).hexdigest(),
        "scene_faces": len(faces),
        "image": [1000, 1000],
        "repeats": args.repeats,
        "seconds": timings,
        "median_seconds": medians,
        "rust_to_cuda_speedup": medians["rust_batch"] / medians["cuda_screen"],
        "max_depth_abs_error": max_depth_error,
        "result_parity": True,
        "depth_buffer_parity_atol": 1e-12,
        "cuda_peak_allocated_bytes": torch.cuda.max_memory_allocated(),
        "decision": "not promoted: CUDA includes CPU bounding-box expansion and device transfers; compare only against the faster target Rust batch runtime",
    }
    rendered = json.dumps(evidence, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
