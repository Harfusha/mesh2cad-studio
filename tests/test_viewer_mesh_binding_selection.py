from __future__ import annotations

import numpy as np
import pytest

from scan2cad_recovery.viewer_preview import sample_mesh_for_viewer

pytestmark = pytest.mark.unit


def test_bound_faces_are_preserved_with_degenerate_and_unbound_faces():
    vertices = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0], [2, 0, 0], [2, 1, 0]])
    faces = np.array([[0, 1, 2], [1, 3, 2], [1, 4, 3], [4, 5, 3], [0, 0, 0]])
    a = {"feature_id": "a", "parameter_key": "radius", "surface_type": "cylinder"}
    b = {"feature_id": "b", "parameter_key": "width", "surface_type": "plane"}
    bindings = [a, None, b, None, a]
    kwargs = dict(seed=17, max_display_faces=3, max_display_points=8, face_bindings=bindings)
    result = sample_mesh_for_viewer(vertices, faces, **kwargs)
    assert result == sample_mesh_for_viewer(vertices, faces, **kwargs)
    assert result["display_face_bindings"][:2] == [a, b]
    assert result["display_face_bindings"][2] is None
    assert result["display_vertices"][:6] == vertices[faces[[0, 2]]].reshape(-1, 3).tolist()


def test_all_bound_faces_and_feature_limit():
    vertices = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0]])
    faces = np.array([[0, 1, 2], [1, 3, 2]])
    binding = {"feature_id": "a", "parameter_key": "width", "surface_type": "plane"}
    result = sample_mesh_for_viewer(vertices, faces, seed=2, max_display_faces=2,
                                    max_display_points=2, face_bindings=[binding, binding])
    assert result["display_face_bindings"] == [binding, binding]
    with pytest.raises(ValueError, match="VIEWER_FEATURE_FACE_LIMIT"):
        sample_mesh_for_viewer(vertices, faces, seed=2, max_display_faces=1,
                               max_display_points=2, face_bindings=[binding, binding])


def test_preview_vertex_rounding_preserves_existing_output_contract():
    vertices = np.array([
        [-0.0, 0.000005, -0.000005],
        [1.234565, -1.234575, 0.0],
        [0.0, 1.0, 0.0],
        [1.0, 1.0, 1.0],
    ])
    faces = np.array([[0, 1, 2], [1, 2, 3]])
    kwargs = {"seed": 42, "max_display_faces": 2, "max_display_points": 4}
    baseline = sample_mesh_for_viewer(vertices, faces, **kwargs)
    rounded = sample_mesh_for_viewer(vertices, faces, _round_vertices=True, **kwargs)
    expected = np.asarray(baseline["display_vertices"]).round(5)
    actual = np.asarray(rounded.pop("display_vertices"))
    np.testing.assert_array_equal(actual, expected)
    np.testing.assert_array_equal(np.signbit(actual), np.signbit(expected))
    baseline.pop("display_vertices")
    assert rounded == baseline

