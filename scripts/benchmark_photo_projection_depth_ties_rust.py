from __future__ import annotations

import argparse
import hashlib
import json
import platform
import statistics
from contextlib import ExitStack
from pathlib import Path
from typing import Any, Callable, cast
from unittest.mock import patch

import numpy as np

from benchmark_photo_projection_raster_rust import _scene, _timed_run
from scan2cad_recovery import photo_projection, rust_geometry


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, default=21)
    parser.add_argument(
        "--dll",
        type=Path,
        default=Path(
            "crates/scan2cad-geometry-core/target/release/scan2cad_geometry_core.dll"
        ),
    )
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("--repeats must be positive")
    dll = args.dll.resolve(strict=True)
    make_scene = cast(Callable[[], tuple[np.ndarray, np.ndarray]], _scene)
    timed_run = cast(Callable[[np.ndarray, np.ndarray], tuple[float, Any]], _timed_run)
    vertices, faces = make_scene()
    rust_classifier = cast(
        Callable[..., Any], getattr(photo_projection, "classify_photo_depth_ties_rust")
    )
    classifiers: dict[str, Callable[..., Any]] = {
        "numpy": lambda *args: None,
        "rust": rust_classifier,
    }
    timings: dict[str, list[float]] = {name: [] for name in classifiers}
    results: dict[str, Any] = {}
    with ExitStack() as stack:
        stack.enter_context(patch.object(rust_geometry, "_RUST_LIB", None))
        stack.enter_context(patch.object(rust_geometry, "_find_rust_library", lambda: dll))
        lib = rust_geometry._get_rust_lib()
        if lib is None or not hasattr(lib, "s2c_rust_classify_photo_depth_ties"):
            raise RuntimeError(f"DLL does not expose photo depth tie classifier: {dll}")
        classifier_patch = stack.enter_context(
            patch.object(photo_projection, "classify_photo_depth_ties_rust")
        )
        for name, classifier in classifiers.items():
            classifier_patch.side_effect = classifier
            results[name] = timed_run(vertices, faces)[1]
        if results["numpy"] != results["rust"]:
            raise AssertionError("NumPy and Rust warmup results differ")
        for repeat in range(args.repeats):
            order = tuple(classifiers)
            if repeat % 2:
                order = order[::-1]
            for name in order:
                classifier_patch.side_effect = classifiers[name]
                elapsed, results[name] = timed_run(vertices, faces)
                timings[name].append(elapsed)
    if results["numpy"] != results["rust"]:
        raise AssertionError("NumPy and Rust photo projection results differ")

    medians = {name: statistics.median(values) for name, values in timings.items()}
    report = {
        "benchmark": "photo projection NumPy versus Rust depth tie classifier",
        "faces": len(faces),
        "image": [1000, 1000],
        "repeats": args.repeats,
        "python": platform.python_version(),
        "platform": platform.platform(),
        "cpu": platform.processor(),
        "seconds": timings,
        "median_seconds": medians,
        "numpy_to_rust_speedup": medians["numpy"] / medians["rust"],
        "paired_speedups": [
            before / after
            for before, after in zip(timings["numpy"], timings["rust"], strict=True)
        ],
        "exact_result_parity": True,
        "mask_sha256": results["rust"]["regions"][0]["mask_sha256"],
        "rust_dll": str(dll),
        "rust_dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
    }
    encoded = json.dumps(report, indent=2)
    if args.output:
        args.output.write_text(encoded + "\n", encoding="utf-8")
    print(encoded)


if __name__ == "__main__":
    main()
