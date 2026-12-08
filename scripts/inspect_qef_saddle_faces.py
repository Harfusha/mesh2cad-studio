"""Locate grid-face ambiguities behind nonmanifold QEF edges on Fandisk."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Callable, cast

import numpy as np
import trimesh

from scan2cad_recovery import rust_geometry
from scan2cad_recovery.adaptive.backends import surface_backends


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    dll = root / "dist/codex-native-source-20261201/release/scan2cad_geometry_core.dll"
    digest = hashlib.sha256(dll.read_bytes()).hexdigest()
    assert digest == "043d6baa415ccc315bd3e1f5480b52b5a485db14cc5228c830c02250f9288c5f"
    assert rust_geometry._RUST_LIB is None
    rust_geometry._find_rust_library = lambda: dll
    fixture = root / "fixtures/real_scans/fandisk.ply"
    mesh = cast(
        trimesh.Trimesh,
        trimesh.load(fixture, file_type="ply", force="mesh", process=True),
    )
    original_groups: Callable[..., Any] = getattr(
        surface_backends, "qef_edge_cell_groups_rust"
    )
    original_mesh = trimesh.Trimesh
    captured: dict[str, np.ndarray] = {}

    def groups(
        coords: np.ndarray, axes: np.ndarray, resolution: int
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
        value = original_groups(coords, axes, resolution)
        assert value is not None
        captured.update(coords=coords.copy(), axes=axes.copy(), keys=value[0].copy())
        return cast(
            tuple[np.ndarray, np.ndarray, np.ndarray] | None, value
        )

    def construct(*args: Any, **kwargs: Any) -> trimesh.Trimesh:
        captured["raw_faces"] = np.asarray(kwargs["faces"]).copy()
        captured["raw_vertices"] = np.asarray(kwargs["vertices"]).copy()
        return original_mesh(*args, **kwargs)

    setattr(surface_backends, "qef_edge_cell_groups_rust", groups)
    setattr(trimesh, "Trimesh", construct)
    try:
        result = surface_backends.run_qef_dual_contouring(
            np.asarray(mesh.vertices), np.asarray(mesh.vertex_normals), resolution=32
        )
    finally:
        setattr(surface_backends, "qef_edge_cell_groups_rust", original_groups)
        setattr(trimesh, "Trimesh", original_mesh)
    np.testing.assert_array_equal(result.vertices, captured["raw_vertices"])
    np.testing.assert_array_equal(result.faces, captured["raw_faces"])
    faces = captured["raw_faces"]
    edges = np.sort(
        np.concatenate([faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]]),
        axis=1,
    )
    unique, incidence = np.unique(edges, axis=0, return_counts=True)
    crossings = {
        (int(axis), *map(int, coord))
        for axis, coord in zip(captured["axes"], captured["coords"])
    }
    records: list[dict[str, object]] = []
    for pair, count in zip(unique[incidence > 2], incidence[incidence > 2]):
        cells = []
        for key in captured["keys"][pair]:
            x, rem = divmod(int(key), 31 * 31)
            y, z = divmod(rem, 31)
            cells.append(np.array([x, y, z]))
        delta = np.abs(cells[1] - cells[0])
        assert int(delta.sum()) == 1
        normal = int(np.argmax(delta))
        other = [axis for axis in range(3) if axis != normal]
        base = np.minimum(*cells)
        base[normal] += 1
        face_edges = []
        for axis, offset_axis in ((other[0], other[1]), (other[1], other[0])):
            for offset in (0, 1):
                vertex = base.copy()
                vertex[offset_axis] += offset
                face_edges.append((axis, *map(int, vertex)))
        present = [edge for edge in face_edges if edge in crossings]
        records.append(
            {
                "cells": [cell.tolist() for cell in cells],
                "incidence": int(count),
                "crossing_grid_edges": [list(edge) for edge in present],
            }
        )
    assert len(records) == 3
    assert all(
        r["incidence"] == 4
        and isinstance(r["crossing_grid_edges"], list)
        and len(r["crossing_grid_edges"]) == 4
        for r in records
    )
    report = {
        "dll_sha256": digest,
        "fixture_sha256": hashlib.sha256(fixture.read_bytes()).hexdigest(),
        "surface_backends_sha256": hashlib.sha256(
            Path(surface_backends.__file__).read_bytes()
        ).hexdigest(),
        "resolution": 32,
        "raw_and_processed_arrays_equal": True,
        "nonmanifold_edges": records,
        "limits": "Fixture vertices and computed normals; CPU; does not determine the correct surface topology.",
    }
    path = root / "docs/superpowers/evidence/qef-fandisk-saddles-2026-12-01.json"
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
