"""Measure production ASCII vertex dispatch around its point-count threshold."""

from __future__ import annotations

import json
import statistics
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import numpy as np

from scan2cad_recovery import importers, rust_geometry


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    rust_geometry._find_rust_library = lambda: (
        root
        / "crates/scan2cad-geometry-core/target/ascii-ply-vertices/release/scan2cad_geometry_core.dll"
    )
    rust_geometry._RUST_LIB = None
    library = rust_geometry._get_rust_lib()
    if library is None:
        raise RuntimeError("Native validator unavailable")
    native_function = getattr(
        library, "s2c_rust_validate_ascii_ply_vertices", None
    )
    if native_function is None:
        raise RuntimeError("Native validator unavailable")
    native = cast(Callable[..., int], native_function)
    calls: list[int] = []

    def observe(*args: Any) -> int:
        value = native(*args)
        calls.append(value)
        return value

    setattr(library, "s2c_rust_validate_ascii_ply_vertices", observe)
    results: dict[str, dict[str, object]] = {}
    old_library = None
    with tempfile.TemporaryDirectory(prefix="scan2cad-ply-vertex-cross-") as temp:
        path = Path(temp) / "scan.ply"
        for count in (9_999, 10_000, 20_000, 50_000):
            path.write_bytes(
                (
                    f"ply\nformat ascii 1.0\nelement vertex {count}\nproperty float x\nproperty float y\nproperty float z\nend_header\n"
                ).encode()
                + b"0.1 0.2 0.3\n" * count
            )
            samples: dict[str, list[float]] = {"baseline": [], "rust": []}
            reference: tuple[np.ndarray, dict[str, Any]] | None = None
            for iteration in range(7):
                for mode in (
                    ("baseline", "rust") if iteration % 2 == 0 else ("rust", "baseline")
                ):
                    rust_geometry._get_rust_lib = (
                        (lambda: old_library)
                        if mode == "baseline"
                        else (lambda: library)
                    )
                    before = len(calls)
                    start = time.perf_counter()
                    points, metadata = importers.read_ply_with_metadata(path)
                    samples[mode].append((time.perf_counter() - start) * 1000)
                    recent = calls[before:]
                    if (
                        (mode == "baseline" and recent)
                        or (
                            mode == "rust"
                            and count >= 10_000
                            and (not recent or not all(recent))
                        )
                        or (mode == "rust" and count < 10_000 and recent)
                    ):
                        raise RuntimeError("Unexpected native dispatch")
                    if reference is not None and (
                        not np.array_equal(
                            points.view(np.uint64), reference[0].view(np.uint64)
                        )
                        or metadata != reference[1]
                    ):
                        raise RuntimeError("PLY output parity failed")
                    reference = (points, metadata)
            results[str(count)] = {
                "samples_ms": samples,
                "median_ms": {
                    key: statistics.median(values) for key, values in samples.items()
                },
                "exact_parity": True,
            }
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
