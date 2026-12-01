from __future__ import annotations

import numpy as np
import pytest
import trimesh

from scan2cad_recovery.smart_cad_engine import mesh_surface_topology

pytestmark = pytest.mark.unit


def test_open_components_are_counted_without_constructing_submeshes(monkeypatch):
    vertices = np.array(
        [[0, 0, 0], [1, 0, 0], [0, 1, 0], [3, 0, 0], [4, 0, 0], [3, 1, 0]], dtype=float
    )
    faces = np.array([[0, 1, 2], [3, 4, 5]])
    monkeypatch.setattr(
        trimesh.Trimesh,
        "split",
        lambda *args, **kwargs: pytest.fail("open meshes do not need submeshes"),
    )
    result = mesh_surface_topology(vertices, faces)
    assert result["boundary_edges"] == 6
    assert result["nonmanifold_edges"] == 0
    assert result["component_count"] == 2
    assert result["closed_component_count"] == 0
    assert result["all_components_watertight"] is False
    assert result["can_form_solid"] is False
    assert len(result["boundary_preview_mm"]) == 6


def test_nonmanifold_components_match_face_adjacency():
    vertices = np.array(
        [[0, 0, 0], [1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1]], dtype=float
    )
    faces = np.array([[0, 1, 2], [1, 0, 3], [0, 1, 4]])
    result = mesh_surface_topology(vertices, faces)
    assert result["nonmanifold_edges"] == 1
    assert result["component_count"] == 3
    assert result["closed_component_count"] == 0
    assert result["can_form_solid"] is False


def test_invalid_face_index_is_not_hidden_by_nonmanifold_edges():
    vertices = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype=float)
    faces = np.repeat([[0, 1, 3]], 3, axis=0)
    with pytest.raises(IndexError, match="out of bounds"):
        mesh_surface_topology(vertices, faces)


def test_nonfinite_vertices_keep_existing_split_behavior(monkeypatch):
    vertices = np.array([[0, 0, 0], [1, 0, 0], [0, np.nan, 0]], dtype=float)
    faces = np.array([[0, 1, 2]])
    original = trimesh.Trimesh.split
    calls = []

    def observe(mesh, *args, **kwargs):
        calls.append(True)
        return original(mesh, *args, **kwargs)

    monkeypatch.setattr(trimesh.Trimesh, "split", observe)
    result = mesh_surface_topology(vertices, faces)
    assert calls == [True]
    assert result["component_count"] == 1
