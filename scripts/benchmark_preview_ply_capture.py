"""Compare complete PLY previews with and without validated face capture."""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import numpy as np

from scan2cad_recovery import preview_worker, rust_geometry
from scan2cad_recovery.importers import load_scan


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dll", type=Path, required=True)
    parser.add_argument("--samples", type=int, default=5)
    args = parser.parse_args()
    if args.samples < 1:
        parser.error("--samples must be positive")
    dll = args.dll.resolve(strict=True)
    rust_geometry._find_rust_library = lambda: dll
    library = rust_geometry._get_rust_lib()
    if not library or not hasattr(library, "s2c_rust_validate_ascii_ply_triangles"):
        raise RuntimeError("Native PLY validation unavailable")
    original = cast(
        Callable[[Path], tuple[np.ndarray, np.ndarray | None]],
        getattr(preview_worker, "load_ply_for_preview"),
    )
    captures: list[int | None] = []

    def candidate(path: Path) -> tuple[np.ndarray, np.ndarray | None]:
        points, faces = original(path)
        captures.append(None if faces is None else len(faces))
        return points, faces

    def baseline(path: Path) -> tuple[np.ndarray, np.ndarray | None]:
        return load_scan(path, "ply"), None

    source = Path("fixtures/real_scans/bunny.ply")
    inputs = (source, "ply", 1.0, 120, None, None, 150_000)
    samples: dict[str, list[float]] = {"baseline": [], "candidate": []}
    try:
        setattr(preview_worker, "load_ply_for_preview", baseline)
        expected = preview_worker.preview(*inputs)
        for iteration in range(args.samples):
            variants = (("baseline", baseline), ("candidate", candidate))
            for name, function in (variants if iteration % 2 == 0 else variants[::-1]):
                setattr(preview_worker, "load_ply_for_preview", function)
                start = time.perf_counter()
                result = preview_worker.preview(*inputs)
                samples[name].append((time.perf_counter() - start) * 1000)
                assert result == expected
    finally:
        setattr(preview_worker, "load_ply_for_preview", original)
    assert captures == [69_451] * args.samples
    print(json.dumps({
        "dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
        "encoding": "ascii",
        "vertices": len(expected["display_vertices"]), "faces": len(expected["display_faces"]),
        "captured_faces": captures, "exact_parity": True, "samples_ms": samples,
        "median_ms": {name: statistics.median(values) for name, values in samples.items()},
    }, indent=2))


if __name__ == "__main__":
    main()
