"""Measure production Rust ASCII PLY metadata dispatch on a bundled fixture."""

from __future__ import annotations

import hashlib
import json
import statistics
import time
from pathlib import Path
from typing import Any

from scan2cad_recovery import importers, rust_geometry


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    dll = (
        root
        / "crates/scan2cad-geometry-core/target/ascii-ply-vertices/release/scan2cad_geometry_core.dll"
    )
    rust_geometry._find_rust_library = lambda: dll
    rust_geometry._RUST_LIB = None
    library = rust_geometry._get_rust_lib()
    if library is None:
        raise RuntimeError("Native Rust library unavailable")
    native = getattr(library, "s2c_rust_validate_ascii_ply_triangles", None)
    if native is None:
        raise RuntimeError("Native validator unavailable")
    calls: list[Any] = []

    def observe(*args: Any) -> Any:
        result = native(*args)
        calls.append(result)
        return result

    setattr(library, "s2c_rust_validate_ascii_ply_triangles", observe)
    path = root / "fixtures/real_scans/bunny.ply"
    samples: dict[str, list[float]] = {"baseline": [], "rust": []}
    reference: tuple[int | None, int | None] | None = None
    for iteration in range(7):
        for mode in (
            ("baseline", "rust") if iteration % 2 == 0 else ("rust", "baseline")
        ):
            rust_geometry._get_rust_lib = (
                (lambda: None) if mode == "baseline" else (lambda: library)
            )
            before = len(calls)
            start = time.perf_counter()
            counts = importers._ply_intake_counts(path)
            samples[mode].append((time.perf_counter() - start) * 1000)
            recent = calls[before:]
            if (mode == "baseline" and recent) or (
                mode == "rust" and (not recent or not all(recent))
            ):
                raise RuntimeError("Incorrect metadata dispatch")
            if reference is not None and counts != reference:
                raise RuntimeError("Metadata counts changed")
            reference = counts
    print(
        json.dumps(
            {
                "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
                "dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
                "counts": reference,
                "samples_ms": samples,
                "median_ms": {
                    key: statistics.median(values) for key, values in samples.items()
                },
                "parity": True,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
