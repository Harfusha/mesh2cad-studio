"""Measure QEF grid-query worker counts with exact end-to-end mesh parity."""

from __future__ import annotations

import hashlib
import json
import os
import statistics
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, cast

import numpy as np
import scipy.spatial  # type: ignore[import-untyped]
import trimesh

if TYPE_CHECKING or __package__:
    from scripts.benchmark_qef_edge_grouping_e2e import cube_surface
else:
    from benchmark_qef_edge_grouping_e2e import cube_surface
from scan2cad_recovery import rust_geometry
from scan2cad_recovery.adaptive.backends import surface_backends as backends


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
    cube_points, cube_normals = cube_surface()
    scenarios = [
        ("cube_28", cube_points, cube_normals, 28),
        ("cube_32", cube_points, cube_normals, 32),
        ("fandisk_16", np.asarray(mesh.vertices), np.asarray(mesh.vertex_normals), 16),
        ("fandisk_24", np.asarray(mesh.vertices), np.asarray(mesh.vertex_normals), 24),
        ("fandisk_28", np.asarray(mesh.vertices), np.asarray(mesh.vertex_normals), 28),
        ("fandisk_32", np.asarray(mesh.vertices), np.asarray(mesh.vertex_normals), 32),
        ("fandisk_48", np.asarray(mesh.vertices), np.asarray(mesh.vertex_normals), 48),
    ]
    original_tree = scipy.spatial.KDTree
    names = (
        "qef_edge_cell_groups_rust",
        "qef_cell_grouped_rust",
        "qef_dual_contouring_faces_rust",
    )
    originals: dict[str, Callable[..., Any]] = {
        name: getattr(backends, name) for name in names
    }
    native_calls: dict[str, int] = dict.fromkeys(names, 0)
    for name in names:

        def observe(*args: Any, _name: str = name, **kwargs: Any) -> Any:
            value = originals[_name](*args, **kwargs)
            assert value is not None
            native_calls[_name] += 1
            return value

        setattr(backends, name, observe)
    results: dict[str, dict[str, object]] = {}
    try:
        for label, points, normals, resolution in scenarios:
            workers = [1, 2, 4, 8]
            samples: dict[str, list[float]] = {str(n): [] for n in workers}
            query_calls: dict[str, int] = {str(n): 0 for n in workers}
            reference: tuple[np.ndarray, np.ndarray] | None = None
            for run in range(6):
                for count in (
                    workers[run % len(workers) :] + workers[: run % len(workers)]
                ):

                    class SelectedTree(scipy.spatial.KDTree):  # type: ignore[misc]
                        def query(
                            self, x: Any, *args: Any, **kwargs: Any
                        ) -> Any:
                            if len(x) == resolution**3:
                                kwargs["workers"] = count
                                query_calls[str(count)] += 1
                            return super().query(x, *args, **kwargs)

                    scipy.spatial.KDTree = SelectedTree
                    start = time.perf_counter()
                    result = backends.run_qef_dual_contouring(
                        points, normals, resolution=resolution
                    )
                    elapsed = (time.perf_counter() - start) * 1000
                    vertices, faces = (
                        np.asarray(result.vertices),
                        np.asarray(result.faces),
                    )
                    if reference is None:
                        reference = vertices.copy(), faces.copy()
                    else:
                        np.testing.assert_array_equal(vertices, reference[0])
                        np.testing.assert_array_equal(faces, reference[1])
                    if run:
                        samples[str(count)].append(elapsed)
            assert all(value == 6 for value in query_calls.values())
            assert reference is not None
            results[label] = {
                "query_points": resolution**3,
                "query_calls": query_calls,
                "vertices": len(reference[0]),
                "faces": len(reference[1]),
                "mesh_sha256": hashlib.sha256(
                    reference[0].tobytes() + reference[1].tobytes()
                ).hexdigest(),
                "median_ms": {key: statistics.median(v) for key, v in samples.items()},
                "samples_ms": samples,
            }
    finally:
        scipy.spatial.KDTree = original_tree
        for name, original in originals.items():
            setattr(backends, name, original)
    assert all(value == len(scenarios) * 24 for value in native_calls.values())
    report = {
        "logical_cpu_count": os.cpu_count(),
        "dll_sha256": digest,
        "fixture_sha256": hashlib.sha256(fixture.read_bytes()).hexdigest(),
        "surface_backends_sha256": hashlib.sha256(
            Path(backends.__file__).read_bytes()
        ).hexdigest(),
        "native_calls": native_calls,
        "cases": results,
        "limits": "Warm paired CPU measurements, one host; grid KDTree only; no GPU or physical scan accuracy guarantee.",
    }
    (root / "docs/superpowers/evidence/qef-grid-workers-2026-12-01.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
