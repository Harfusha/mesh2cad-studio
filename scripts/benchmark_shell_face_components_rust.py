"""Paired parity benchmark for Rust face-component labels in indexed shells."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np

from scan2cad_recovery import rust_geometry
from scan2cad_recovery.general_reconstruction import _edge_connected_face_components

ComponentExtractor = Callable[[np.ndarray], list[list[int]]]


def cpu_fallback_components(faces: np.ndarray) -> list[list[int]]:
    original_loader = rust_geometry._get_rust_lib
    setattr(rust_geometry, "_get_rust_lib", lambda: None)
    try:
        return _edge_connected_face_components(faces)
    finally:
        setattr(rust_geometry, "_get_rust_lib", original_loader)


def strip_mesh(face_count: int) -> np.ndarray:
    cells = face_count // 2
    left = np.arange(cells, dtype=np.int64) * 2
    right = left + 2
    upper_left, upper_right = left + 1, right + 1
    return np.stack(
        (
            np.column_stack((left, right, upper_right)),
            np.column_stack((left, upper_right, upper_left)),
        ),
        axis=1,
    ).reshape(-1, 3)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("docs/superpowers/evidence/shell-face-components-rust-2026-11-30.json"),
    )
    args = parser.parse_args()
    lib = rust_geometry._get_rust_lib()
    native_available = bool(lib and hasattr(lib, "s2c_rust_face_components"))
    library_path = Path(lib._name) if lib and getattr(lib, "_name", None) else None
    library_sha256 = None
    if library_path and library_path.is_file():
        with library_path.open("rb") as native_file:
            library_sha256 = hashlib.file_digest(native_file, "sha256").hexdigest()
    source_revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], text=True, encoding="utf-8"
    ).strip()
    cases: list[dict[str, object]] = []
    for face_count in (64, 128, 256, 512, 2_000, 10_000, 40_000, 100_000):
        faces = strip_mesh(face_count)
        python_samples: list[float] = []
        rust_samples: list[float] = []
        expected: list[list[int]] | None = None
        variants: tuple[tuple[str, ComponentExtractor, list[float]], ...] = (
            ("python", cpu_fallback_components, python_samples),
            ("rust", _edge_connected_face_components, rust_samples),
        )
        for repeat in range(5):
            outputs: dict[str, list[list[int]]] = {}
            run_order = variants[::-1] if repeat % 2 else variants
            for mode, function, samples in run_order:
                start = time.perf_counter()
                output = function(faces)
                samples.append(time.perf_counter() - start)
                outputs[mode] = output
            if expected is None:
                expected = outputs["python"]
            assert outputs["python"] == outputs["rust"]
            assert outputs["python"] == expected
        assert expected is not None
        python_median = statistics.median(python_samples)
        rust_median = statistics.median(rust_samples)
        cases.append(
            {
                "faces": len(faces),
                "component_count": len(expected),
                "exact_component_order_parity": True,
                "python_median_seconds": python_median,
                "rust_median_seconds": rust_median,
                "speedup": python_median / rust_median,
                "python_samples_seconds": python_samples,
                "rust_samples_seconds": rust_samples,
            }
        )
    results: dict[str, object] = {
        "native_rust_export_available": native_available,
        "rust_library_path": str(library_path) if library_path else None,
        "rust_library_sha256": library_sha256,
        "python": sys.version,
        "cpu_count": os.cpu_count(),
        "source_revision": source_revision,
        "repeats": 5,
        "cases": cases,
        "baseline": "same production code with the native library disabled",
        "candidate": "same production code with the Rust dispatch enabled",
        "limitations": ["Synthetic open strips on one host; real scan behavior unmeasured."],
    }
    args.output.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
