"""Compare QEF and the existing VTK extractor on the same sampled field."""

from __future__ import annotations

import hashlib
import json
import statistics
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any, Callable, cast

import numpy as np
import scipy.spatial  # type: ignore[import-untyped]
import trimesh
import vtk  # type: ignore[import-untyped]  # noqa: F401

if TYPE_CHECKING or __package__:
    from scripts.benchmark_qef_edge_grouping_e2e import cube_surface
else:
    from benchmark_qef_edge_grouping_e2e import cube_surface
from scan2cad_recovery import rust_geometry
from scan2cad_recovery.adaptive.backends import surface_backends as backends


def field_for(
    points: np.ndarray, normals: np.ndarray, resolution: int
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    minimum, maximum = points.min(axis=0), points.max(axis=0)
    extent = np.maximum(maximum - minimum, 1e-3)
    pad = np.maximum(extent * 0.12, 0.25)
    origin, upper = minimum - pad, maximum + pad
    spacing = (upper - origin) / (resolution - 1)
    axes = [np.linspace(origin[i], upper[i], resolution) for i in range(3)]
    grid = np.column_stack([a.ravel() for a in np.meshgrid(*axes, indexing="ij")])
    distances, indices = scipy.spatial.KDTree(points).query(grid, k=min(6, len(points)))
    if distances.ndim == 1:
        distances, indices = distances[:, None], indices[:, None]
    plane = np.sum((grid[:, None, :] - points[indices]) * normals[indices], axis=2)
    weights = 1.0 / np.maximum(distances**2, 1e-8)
    sdf = np.sum(weights * plane, axis=1) / np.sum(weights, axis=1)
    outside = np.any(
        (grid < minimum - spacing * 0.5) | (grid > maximum + spacing * 0.5), axis=1
    )
    sdf = np.where(outside & (sdf < 0), distances[:, 0], sdf)
    return sdf.reshape((resolution,) * 3), origin, spacing


def crossings(field: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    inside = field < 0
    coords, axes = [], []
    for axis in range(3):
        lower = [slice(None)] * 3
        upper = [slice(None)] * 3
        lower[axis], upper[axis] = slice(None, -1), slice(1, None)
        found = np.argwhere(inside[tuple(lower)] != inside[tuple(upper)])
        coords.append(found)
        axes.append(np.full(len(found), axis, dtype=np.int32))
    return np.concatenate(coords), np.concatenate(axes)


def distance_stats(points: np.ndarray, mesh: trimesh.Trimesh) -> dict[str, float | int]:
    selected = points[np.linspace(0, len(points) - 1, min(512, len(points)), dtype=int)]
    distances = []
    for chunk in np.array_split(selected, max(1, (len(selected) + 63) // 64)):
        _, d, _ = trimesh.proximity.closest_point(mesh, chunk)  # type: ignore[no-untyped-call]
        distances.extend(d.tolist())
    return {
        "rms": float(np.sqrt(np.mean(np.square(distances)))),
        "max": max(distances),
        "samples": len(selected),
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
    fandisk = cast(
        trimesh.Trimesh,
        trimesh.load(fixture, file_type="ply", force="mesh", process=True),
    )
    cube_points, cube_normals = cube_surface()
    scenarios = {
        "cube": (cube_points, cube_normals, trimesh.creation.box(extents=[2, 2, 2])),
        "fandisk": (
            np.asarray(fandisk.vertices),
            np.asarray(fandisk.vertex_normals),
            fandisk,
        ),
    }
    names = (
        "qef_edge_cell_groups_rust",
        "qef_cell_grouped_rust",
        "qef_dual_contouring_faces_rust",
    )
    originals: dict[str, Callable[..., Any]] = {
        name: getattr(backends, name) for name in names
    }
    counts: dict[str, int] = dict.fromkeys(names, 0)
    output: dict[str, dict[str, object]] = {}
    try:
        for label, (points, normals, reference) in scenarios.items():
            observed: dict[str, np.ndarray] = {}

            def groups(
                coords: np.ndarray, axes: np.ndarray, resolution: int
            ) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
                observed.update(coords=coords.copy(), axes=axes.copy())
                result = originals[names[0]](coords, axes, resolution)
                assert result is not None
                counts[names[0]] += 1
                return cast(
                    tuple[np.ndarray, np.ndarray, np.ndarray] | None, result
                )

            setattr(backends, "qef_edge_cell_groups_rust", groups)
            for name in names[1:]:

                def observe(*args: Any, _name: str = name, **kwargs: Any) -> Any:
                    result = originals[_name](*args, **kwargs)
                    assert result is not None
                    counts[_name] += 1
                    return result

                setattr(backends, name, observe)
            # Warm both paths before measuring; this also provides the crossing witness.
            qef = backends.run_qef_dual_contouring(points, normals, resolution=32)
            field, origin, spacing = field_for(points, normals, 32)
            coords, axes = crossings(field)
            np.testing.assert_array_equal(coords, observed["coords"])
            np.testing.assert_array_equal(axes, observed["axes"])
            backends._vtk_marching_cubes(field, origin, spacing)
            timings: dict[str, list[float]] = {"qef": [], "vtk": []}
            for i in range(3):
                for mode in ("qef", "vtk") if i % 2 == 0 else ("vtk", "qef"):
                    start = time.perf_counter()
                    if mode == "qef":
                        qef = backends.run_qef_dual_contouring(
                            points, normals, resolution=32
                        )
                    else:
                        field, origin, spacing = field_for(points, normals, 32)
                        vtk_mesh = backends._vtk_marching_cubes(field, origin, spacing)
                    timings[mode].append((time.perf_counter() - start) * 1000)
            results: dict[str, dict[str, object]] = {}
            for name, candidate in (("qef", qef), ("vtk", vtk_mesh)):
                assert len(candidate.faces) and np.isfinite(candidate.vertices).all()
                edges = np.sort(candidate.edges, axis=1)
                _, count = np.unique(edges, axis=0, return_counts=True)
                results[name] = {
                    "vertices": len(candidate.vertices),
                    "faces": len(candidate.faces),
                    "watertight": bool(candidate.is_watertight),
                    "boundary_edges": int((count == 1).sum()),
                    "nonmanifold_edges": int((count > 2).sum()),
                    "reference_vertices_to_mesh": distance_stats(
                        np.asarray(reference.vertices), candidate
                    ),
                    "mesh_vertices_to_reference": distance_stats(
                        np.asarray(candidate.vertices), reference
                    ),
                    "absolute_volume": float(abs(candidate.volume)),
                    "median_ms": statistics.median(timings[name]),
                    "samples_ms": timings[name],
                }
            output[label] = {
                "reference_watertight": bool(reference.is_watertight),
                "reference_absolute_volume": float(abs(reference.volume)),
                "crossings_match": True,
                "results": results,
            }
    finally:
        for name, original in originals.items():
            setattr(backends, name, original)
    assert all(value == 8 for value in counts.values())
    report = {
        "dll_sha256": digest,
        "fixture_sha256": hashlib.sha256(fixture.read_bytes()).hexdigest(),
        "surface_backends_sha256": hashlib.sha256(
            Path(backends.__file__).read_bytes()
        ).hexdigest(),
        "resolution": 32,
        "native_calls": counts,
        "cases": output,
        "limits": "Synthetic cube and Fandisk; same grid sign crossings; VTK converts field to float32; vertex samples are not a Hausdorff or physical accuracy guarantee; CPU only.",
    }
    (root / "docs/superpowers/evidence/qef-vtk-same-field-2026-12-01.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
