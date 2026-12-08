"""Check QEF parity and boundary topology at several resolutions."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Callable, cast

import numpy as np
import trimesh

from scan2cad_recovery import rust_geometry
from scan2cad_recovery.adaptive.backends import surface_backends


def topology(mesh: trimesh.Trimesh) -> dict[str, int | bool]:
    edges = np.sort(np.asarray(mesh.edges), axis=1)
    _, counts = np.unique(edges, axis=0, return_counts=True)
    return {
        "vertices": len(mesh.vertices),
        "faces": len(mesh.faces),
        "boundary_edges": int(np.count_nonzero(counts == 1)),
        "nonmanifold_edges": int(np.count_nonzero(counts > 2)),
        "watertight": bool(mesh.is_watertight),
        "winding_consistent": bool(mesh.is_winding_consistent),
    }


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    dll = root / "dist/codex-native-source-20261201/release/scan2cad_geometry_core.dll"
    digest = hashlib.sha256(dll.read_bytes()).hexdigest()
    assert digest == "043d6baa415ccc315bd3e1f5480b52b5a485db14cc5228c830c02250f9288c5f"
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
    names = (
        "qef_edge_cell_groups_rust",
        "qef_cell_grouped_rust",
        "qef_dual_contouring_faces_rust",
    )
    originals: dict[str, Callable[..., Any]] = {
        name: getattr(surface_backends, name) for name in names
    }
    calls: dict[str, int] = {name: 0 for name in names}

    def wrapper(name: str) -> Callable[..., Any]:
        def call(*args: Any, **kwargs: Any) -> Any:
            result = originals[name](*args, **kwargs)
            assert result is not None
            calls[name] += 1
            return result

        return call

    output: dict[str, dict[str, int | bool]] = {}
    try:
        for resolution in (16, 32, 48, 64):
            for name in names:
                setattr(surface_backends, name, lambda *args, **kwargs: None)
            python = surface_backends.run_qef_dual_contouring(
                points, normals, resolution=resolution
            )
            for name in names:
                setattr(surface_backends, name, wrapper(name))
            native = surface_backends.run_qef_dual_contouring(
                points, normals, resolution=resolution
            )
            np.testing.assert_array_equal(native.vertices, python.vertices)
            np.testing.assert_array_equal(native.faces, python.faces)
            assert len(native.faces) > 0
            output[str(resolution)] = topology(native)
    finally:
        for name, func in originals.items():
            setattr(surface_backends, name, func)
    assert all(value == len(output) for value in calls.values())
    assert output["48"] == output["64"]
    report = {
        "fixture_sha256": hashlib.sha256(fixture.read_bytes()).hexdigest(),
        "dll_sha256": digest,
        "input": topology(mesh),
        "output_by_resolution": output,
        "native_calls": calls,
        "effective_resolution": {"16": 16, "32": 32, "48": 48, "64": 48},
        "limits": "Fixture vertices and computed normals; CPU; exact Python/Rust array parity; does not establish reconstruction accuracy.",
    }
    path = root / "docs/superpowers/evidence/qef-fandisk-topology-2026-12-01.json"
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
