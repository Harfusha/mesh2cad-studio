import numpy as np
import pytest

from scan2cad_recovery.viewer_preview import sample_mesh_for_viewer


def _two_triangle_mesh():
    vertices = np.array(
        [
            [0.0, 0.0, 0.0],
            [2.0, 0.0, 0.0],
            [0.0, 2.0, 0.0],
            [5.0, 0.0, 0.0],
            [7.0, 0.0, 0.0],
            [5.0, 2.0, 0.0],
        ]
    )
    faces = np.array([[0, 1, 2], [3, 4, 5]])
    return vertices, faces


def test_viewer_mesh_sample_contains_only_source_triangles_and_is_repeatable():
    vertices, faces = _two_triangle_mesh()
    first = sample_mesh_for_viewer(vertices, faces, seed=17, max_display_faces=2, max_display_points=20)
    second = sample_mesh_for_viewer(vertices, faces, seed=17, max_display_faces=2, max_display_points=20)

    assert first == second
    sampled = np.asarray(first["display_points"])
    assert np.allclose(sampled[:, 2], 0.0)
    assert np.all(sampled[:, 0] >= 0.0)
    assert np.all(sampled[:, 0] <= 7.0)
    assert np.all(sampled[:, 1] >= 0.0)
    assert np.all(sampled[:, 1] <= 2.0)

    render_vertices = np.asarray(first["display_vertices"])
    render_faces = np.asarray(first["display_faces"])
    assert len(render_faces) == 2
    assert render_vertices.shape == (6, 3)
    assert np.array_equal(render_faces, [[0, 1, 2], [3, 4, 5]])
    assert first["display_sampling"] in {
        "DETERMINISTIC_AREA_WEIGHTED_TRIANGLE_SAMPLE",
        "FEATURE_AWARE_TRIANGLE_SAMPLE",
    }
    assert first["sampling_resolution_mm_estimate"] > 0


def test_viewer_mesh_sampler_rejects_bad_geometry_and_unbounded_limits():
    vertices, faces = _two_triangle_mesh()
    with pytest.raises(ValueError, match="VIEWER_MESH_INVALID"):
        sample_mesh_for_viewer(vertices, np.array([[0, 1, 99]]), seed=1)
    with pytest.raises(ValueError, match="VIEWER_SAMPLE_LIMIT_INVALID"):
        sample_mesh_for_viewer(vertices, faces, seed=1, max_display_faces=500_001)
