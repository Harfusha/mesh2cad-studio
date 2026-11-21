"""A user-protected thin mesh feature survives fixture-face removal."""
from __future__ import annotations

import sys
import types

import numpy as np
import pytest

from scan2cad_recovery.scan_cleaning import apply_fixture_mesh_review

pytestmark = pytest.mark.unit


def test_protected_thin_face_survives_while_adjacent_selected_face_is_removed(monkeypatch):
    vertices = np.asarray([
        [10., 0., 0.], [11., 0., 0.], [10., 1., 0.],  # Kept base face.
        [0., 0., 0.], [0., 10., 0.], [0., 0., 0.1],   # Thin fin.
        [20., 0., 0.], [21., 0., 0.], [20., 1., 0.],  # Unprotected fixture face.
    ])
    faces = np.asarray([[0, 1, 2], [3, 4, 5], [6, 7, 8]], dtype=np.int64)
    original_vertices, original_faces = vertices.copy(), faces.copy()
    thin_center = vertices[faces[1]].mean(axis=0).tolist()

    # The selected sphere is centered exactly on the thin fin's centroid. This
    # stub isolates protected-mask propagation from the absent optional trimesh
    # package; the geometric nearest-point primitive is separately owned by it.
    trimesh = types.ModuleType("trimesh")
    triangles = types.ModuleType("trimesh.triangles")
    triangles.closest_point = lambda mesh, points: mesh.mean(axis=1)
    trimesh.triangles = triangles
    monkeypatch.setitem(sys.modules, "trimesh", trimesh)
    monkeypatch.setitem(sys.modules, "trimesh.triangles", triangles)

    result = apply_fixture_mesh_review(
        vertices,
        faces,
        {"candidate_created": False, "proposed_faces": [1, 2]},
        selected_faces=[1, 2],
        excluded_regions=[{"center": thin_center, "radius": 0.01}],
    )

    np.testing.assert_array_equal(result["protected_face_indices"], [1])
    np.testing.assert_array_equal(result["removed_face_indices"], [2])
    np.testing.assert_array_equal(result["faces"], [[0, 1, 2], [3, 4, 5]])
    np.testing.assert_array_equal(vertices, original_vertices)
    np.testing.assert_array_equal(faces, original_faces)
