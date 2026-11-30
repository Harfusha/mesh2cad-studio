"""Paired parity benchmark for Rust face-component labels in indexed shells."""

from __future__ import annotations

import json
import ast
import hashlib
import statistics
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

from scan2cad_recovery.general_reconstruction import (
    GeneralReconstructionError,
    _edge_connected_face_components,
)
from scan2cad_recovery import rust_geometry


def head_implementation():
    path = "scan2cad_recovery/general_reconstruction.py"
    source = subprocess.check_output(
        ["git", "show", f"HEAD:{path}"], text=True, encoding="utf-8"
    )
    module = ast.parse(source)
    function = next(
        node
        for node in module.body
        if isinstance(node, ast.FunctionDef)
        and node.name == "_edge_connected_face_components"
    )
    namespace = {"np": np, "GeneralReconstructionError": GeneralReconstructionError}
    exec(compile(ast.Module(body=[function], type_ignores=[]), path, "exec"), namespace)
    return namespace[function.name]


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
    lib = rust_geometry._get_rust_lib()
    native_available = bool(lib and hasattr(lib, "s2c_rust_face_components"))
    library_path = Path(lib._name) if lib and getattr(lib, "_name", None) else None
    library_sha256 = None
    if library_path and library_path.is_file():
        with library_path.open("rb") as native_file:
            library_sha256 = hashlib.file_digest(native_file, "sha256").hexdigest()
    baseline = head_implementation()
    results = {
        "native_rust_export_available": native_available,
        "rust_library_path": str(library_path) if library_path else None,
        "rust_library_sha256": library_sha256,
        "python": sys.version,
        "cpu_count": __import__("os").cpu_count(),
        "baseline_revision": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], text=True, encoding="utf-8"
        ).strip(),
        "repeats": 5,
        "cases": [],
    }
    for face_count in (64, 128, 256, 512, 2_000, 10_000, 40_000, 100_000):
        faces = strip_mesh(face_count)
        old_samples, new_samples = [], []
        expected = None
        for repeat in range(5):
            variants = (
                (baseline, old_samples),
                (_edge_connected_face_components, new_samples),
            )
            if repeat % 2:
                variants = variants[::-1]
            outputs = {}
            for function, samples in variants:
                start = time.perf_counter()
                output = function(faces)
                samples.append(time.perf_counter() - start)
                outputs[function] = output
            if expected is None:
                expected = outputs[baseline]
            assert outputs[baseline] == outputs[_edge_connected_face_components]
            assert outputs[baseline] == expected
        old_median = statistics.median(old_samples)
        new_median = statistics.median(new_samples)
        results["cases"].append(
            {
                "faces": len(faces),
                "component_count": len(expected),
                "exact_component_order_parity": True,
                "python_median_seconds": old_median,
                "candidate_median_seconds": new_median,
                "speedup": old_median / new_median,
                "python_samples_seconds": old_samples,
                "candidate_samples_seconds": new_samples,
            }
        )

    path = Path("docs/superpowers/evidence/shell-face-components-rust-2026-11-30.json")
    path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
