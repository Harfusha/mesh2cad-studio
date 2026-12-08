"""Benchmark the withdrawn candidate counter against production NumPy."""

from __future__ import annotations

import hashlib
import ctypes
import json
import statistics
import time
from pathlib import Path
from typing import Any, cast

import numpy as np
import trimesh

from scan2cad_recovery import rust_geometry
from scan2cad_recovery.adaptive import validation

def main() -> None:
    root = Path(__file__).resolve().parents[1]
    dll = root / "dist/codex-edge-incidence-20261201/release/scan2cad_geometry_core.dll"
    assert rust_geometry._RUST_LIB is None
    rust_geometry._find_rust_library = lambda: dll
    lib = rust_geometry._get_rust_lib()
    assert lib is not None and hasattr(lib, "s2c_rust_mesh_edge_counts")
    kernel: Any = lib.s2c_rust_mesh_edge_counts
    kernel.argtypes = [
        ctypes.POINTER(ctypes.c_int64),
        ctypes.c_size_t,
        ctypes.c_size_t,
        ctypes.POINTER(ctypes.c_size_t),
    ]
    kernel.restype = ctypes.c_int
    source = root / "fixtures/real_scans/bunny.ply"
    bunny = cast(
        trimesh.Trimesh,
        trimesh.load(source, file_type="ply", force="mesh", process=True),
    )
    original = validation._mesh_edge_counts
    native_calls = 0
    output: dict[str, dict[str, object]] = {}
    try:
        subdivided = bunny.subdivide()
        for label, base in (("bunny", bunny), ("bunny_subdivided", subdivided)):
            faces = np.vstack([base.faces, base.faces[0]])
            samples: dict[str, list[float]] = {"numpy": [], "rust": []}
            expected: tuple[int, int] | None = None
            for run in range(4):
                for mode in ("numpy", "rust") if run % 2 == 0 else ("rust", "numpy"):
                    mesh = trimesh.Trimesh(
                        vertices=base.vertices, faces=faces, process=False
                    )
                    assert not mesh.is_watertight

                    def native(mesh: trimesh.Trimesh) -> tuple[int, int]:
                        nonlocal native_calls
                        faces = np.ascontiguousarray(mesh.faces, dtype=np.int64)
                        value = (ctypes.c_size_t * 2)()
                        rc = kernel(
                            faces.ctypes.data_as(ctypes.POINTER(ctypes.c_int64)),
                            len(faces),
                            len(mesh.vertices),
                            value,
                        )
                        assert rc == 0
                        native_calls += 1
                        return int(value[0]), int(value[1])

                    start = time.perf_counter()
                    counts = native(mesh) if mode == "rust" else original(mesh)
                    elapsed = (time.perf_counter() - start) * 1000
                    if expected is None:
                        expected = counts
                    assert counts == expected
                    if run:
                        samples[mode].append(elapsed)
            if expected is None:
                raise RuntimeError("Edge-count benchmark produced no result")
            output[label] = {
                "faces": len(faces),
                "boundary_edges": expected[0],
                "nonmanifold_edges": expected[1],
                "median_ms": {
                    name: statistics.median(values) for name, values in samples.items()
                },
                "samples_ms": samples,
            }
    finally:
        validation._mesh_edge_counts = original
    assert native_calls == 8
    report = {
        "dll_sha256": hashlib.sha256(dll.read_bytes()).hexdigest(),
        "validation_sha256": hashlib.sha256(
            Path(validation.__file__).read_bytes()
        ).hexdigest(),
        "bridge_sha256": hashlib.sha256(
            Path(rust_geometry.__file__).read_bytes()
        ).hexdigest(),
        "fixture_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "native_calls": native_calls,
        "cases": output,
        "limits": "Withdrawn experimental DLL only; edge diagnostics after existing watertightness check; three warm runs, one CPU host; not total validation time or GPU.",
    }
    (
        root / "docs/superpowers/evidence/edge-incidence-stage-rescreen-2026-12-01.json"
    ).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
