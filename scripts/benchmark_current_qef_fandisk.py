"""Compare current Rust QEF and Python fallback on the Fandisk fixture."""

from __future__ import annotations

import hashlib
import json
import statistics
import time
from pathlib import Path
from typing import Any, Callable, cast

import numpy as np
import trimesh

from scan2cad_recovery import rust_geometry
from scan2cad_recovery.adaptive.backends import surface_backends


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    dll = root / "dist/codex-native-source-20261201/release/scan2cad_geometry_core.dll"
    expected_hash = "043d6baa415ccc315bd3e1f5480b52b5a485db14cc5228c830c02250f9288c5f"
    assert hashlib.sha256(dll.read_bytes()).hexdigest() == expected_hash
    assert rust_geometry._RUST_LIB is None
    rust_geometry._find_rust_library = lambda: dll
    assert rust_geometry._get_rust_lib() is not None
    fixture = root / "fixtures/real_scans/fandisk.ply"
    mesh = cast(
        trimesh.Trimesh,
        trimesh.load(fixture, file_type="ply", force="mesh", process=True),
    )
    points = np.asarray(mesh.vertices, dtype=np.float64)
    normals = np.asarray(mesh.vertex_normals, dtype=np.float64)
    assert (
        len(points) > 0 and points.shape == normals.shape and np.isfinite(normals).all()
    )
    names = (
        "qef_edge_cell_groups_rust",
        "qef_cell_grouped_rust",
        "qef_dual_contouring_faces_rust",
    )
    originals: dict[str, Callable[..., Any]] = {
        name: getattr(surface_backends, name) for name in names
    }
    counts: dict[str, dict[str, int]] = {
        name: {"success": 0, "fallback": 0} for name in names
    }
    wrapped: dict[str, Callable[..., Any]] = {}
    for name in names:

        def observe(*args: Any, _name: str = name, **kwargs: Any) -> Any:
            value = originals[_name](*args, **kwargs)
            counts[_name]["fallback" if value is None else "success"] += 1
            return value

        wrapped[name] = observe
    samples: dict[str, list[float]] = {"python": [], "rust": []}
    reference: tuple[np.ndarray, np.ndarray, bool, str] | None = None
    try:
        for i in range(3):
            modes = ("python", "rust") if i % 2 == 0 else ("rust", "python")
            for mode in modes:
                for name in names:
                    setattr(
                        surface_backends,
                        name,
                        (lambda *args, **kwargs: None)
                        if mode == "python"
                        else wrapped[name],
                    )
                start = time.perf_counter()
                result = surface_backends.run_qef_dual_contouring(
                    points, normals, resolution=32
                )
                samples[mode].append((time.perf_counter() - start) * 1000)
                vertices = np.asarray(result.vertices)
                faces = np.asarray(result.faces)
                digest = hashlib.sha256(
                    vertices.tobytes() + faces.tobytes()
                ).hexdigest()
                if reference is None:
                    reference = (
                        vertices.copy(),
                        faces.copy(),
                        bool(result.is_watertight),
                        digest,
                    )
                else:
                    np.testing.assert_array_equal(vertices, reference[0])
                    np.testing.assert_array_equal(faces, reference[1])
                    assert bool(result.is_watertight) == reference[2]
    finally:
        for name, func in originals.items():
            setattr(surface_backends, name, func)
    assert reference is not None and len(reference[0]) > 0 and len(reference[1]) > 0
    assert all(
        value["success"] > 0 and value["fallback"] == 0 for value in counts.values()
    )
    report = {
        "dll_sha256": expected_hash,
        "fixture_sha256": hashlib.sha256(fixture.read_bytes()).hexdigest(),
        "input_vertices": len(points),
        "vertices": len(reference[0]),
        "faces": len(reference[1]),
        "watertight": reference[2],
        "mesh_sha256": reference[3],
        "milliseconds": samples,
        "median_ms": {
            key: statistics.median(values) for key, values in samples.items()
        },
        "native_calls": counts,
        "limits": "fixture-derived mesh vertices/normals; direct DLL; resolution 32; CPU only",
    }
    Path(
        "docs/superpowers/evidence/qef-fandisk-current-dll-2026-12-01.json"
    ).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
