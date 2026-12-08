"""Measure paired local HTTP ASCII PLY uploads with and without Rust validation."""

from __future__ import annotations

import hashlib
import json
import statistics
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import numpy as np
from fastapi.testclient import TestClient

from scan2cad_recovery import rust_geometry
from scan2cad_recovery.api import create_app
from scan2cad_recovery.routes import scans


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    dll = (
        root
        / "crates/scan2cad-geometry-core/target/ascii-ply/release/scan2cad_geometry_core.dll"
    )
    source = root / "fixtures/real_scans/bunny.ply"
    payload = source.read_bytes()
    rust_geometry._find_rust_library = lambda: dll
    rust_geometry._RUST_LIB = None
    library = rust_geometry._get_rust_lib()
    if library is None:
        raise RuntimeError("Native validator unavailable")
    native_function = getattr(
        library, "s2c_rust_validate_ascii_ply_triangles", None
    )
    if native_function is None:
        raise RuntimeError("Native validator unavailable")
    native = cast(
        Callable[..., int], native_function
    )
    calls: list[int] = []

    def observe_native(*args: Any) -> int:
        result = native(*args)
        calls.append(result)
        return result

    setattr(library, "s2c_rust_validate_ascii_ply_triangles", observe_native)
    original_load = cast(
        Callable[[Path, str], np.ndarray], getattr(scans, "load_scan")
    )
    point_hashes: list[str] = []

    def observe_load(path: Path, kind: str) -> np.ndarray:
        points = original_load(path, kind)
        point_hashes.append(hashlib.sha256(points.tobytes()).hexdigest())
        return points

    setattr(scans, "load_scan", observe_load)
    samples: dict[str, list[float]] = {"python": [], "rust": []}
    reference: tuple[str, Any, Any, Any] | None = None
    with tempfile.TemporaryDirectory(prefix="scan2cad-ply-http-") as temp:
        app = create_app(Path(temp) / "workspace", token="T" * 48)
        with TestClient(
            app,
            base_url="http://127.0.0.1",
            headers={"Authorization": "Bearer " + "T" * 48},
        ) as client:
            for iteration in range(8):
                for mode in (
                    ("python", "rust") if iteration % 2 == 0 else ("rust", "python")
                ):
                    rust_geometry._get_rust_lib = (
                        (lambda: None) if mode == "python" else (lambda: library)
                    )
                    project = client.post(
                        "/api/v1/projects", json={"name": f"PLY {iteration} {mode}"}
                    )
                    project.raise_for_status()
                    before = len(calls)
                    start = time.perf_counter()
                    response = client.post(
                        f"/api/v1/projects/{project.json()['id']}/upload?expected_revision=0&filename=scan.ply",
                        content=payload,
                        headers={"Content-Type": "application/octet-stream"},
                    )
                    elapsed = (time.perf_counter() - start) * 1000
                    response.raise_for_status()
                    result = response.json()
                    evidence = (
                        point_hashes[-1],
                        result["sha256"],
                        result["point_count"],
                        result["intake_metadata"],
                    )
                    recent = calls[before:]
                    if (mode == "python" and recent) or (
                        mode == "rust" and (not recent or not all(recent))
                    ):
                        raise RuntimeError("Native dispatch mismatch")
                    if reference is not None and evidence != reference:
                        raise RuntimeError("Upload result changed")
                    reference = evidence
                    if iteration:
                        samples[mode].append(elapsed)
    if reference is None:
        raise RuntimeError("No upload result was produced")
    print(
        json.dumps(
            {
                "source_sha256": hashlib.sha256(payload).hexdigest(),
                "dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
                "point_sha256": reference[0],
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
