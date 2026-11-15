import numpy as np

from scan2cad_recovery.multiscan_workflow import (
    _SurfaceEquivalence,
    _checked_merged_face_count,
    _equivalent_tessellated_surface,
)
import pytest
pytestmark = pytest.mark.unit


def _square():
    vertices = np.array(
        [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1.0, 0.0], [0.0, 1.0, 0.0]]
    )
    faces = np.array([[0, 1, 2], [0, 2, 3]])
    return vertices, faces


def test_identical_surface_with_reordered_vertex_indices_is_proven_equivalent():
    vertices, faces = _square()
    permutation = np.array([2, 0, 3, 1])
    inverse = np.argsort(permutation)
    result = _equivalent_tessellated_surface(
        vertices,
        faces,
        vertices[permutation],
        inverse[faces],
        tolerance=1e-8,
    )
    assert result is _SurfaceEquivalence.EQUIVALENT


def test_coplanar_coarse_and_refined_surface_is_proven_equivalent():
    vertices, faces = _square()
    refined_vertices = np.vstack((vertices, [[0.5, 0.5, 0.0]]))
    refined_faces = np.array([[0, 1, 4], [1, 2, 4], [2, 3, 4], [3, 0, 4]])

    result = _equivalent_tessellated_surface(
        vertices, faces, refined_vertices, refined_faces, tolerance=1e-8
    )
    assert result is _SurfaceEquivalence.EQUIVALENT


def test_different_triangulations_of_nonplanar_patch_remain_uncertain():
    vertices = np.array(
        [[0.0, 0.0, 0.0], [1.0, 0.0, 1e-4], [1.0, 1.0, 0.0], [0.0, 1.0, 1e-4]]
    )
    first = np.array([[0, 1, 2], [0, 2, 3]])
    second = np.array([[0, 1, 3], [1, 2, 3]])

    result = _equivalent_tessellated_surface(
        vertices, first, vertices, second, tolerance=1e-8
    )

    assert result is _SurfaceEquivalence.UNCERTAIN


def test_hole_or_missing_region_is_classified_different():
    vertices, faces = _square()
    result = _equivalent_tessellated_surface(
        vertices, faces[:1], vertices, faces, tolerance=1e-8
    )
    assert result is _SurfaceEquivalence.DIFFERENT


def test_reversed_face_orientation_is_uncertain_and_cannot_be_dropped():
    vertices, faces = _square()
    result = _equivalent_tessellated_surface(
        vertices, faces[:, ::-1], vertices, faces, tolerance=1e-8
    )
    assert result is _SurfaceEquivalence.UNCERTAIN


def test_invalid_or_degenerate_surface_is_uncertain():
    vertices, _ = _square()
    degenerate = np.array([[0, 0, 1]])
    result = _equivalent_tessellated_surface(
        vertices, degenerate, vertices, degenerate, tolerance=1e-8
    )
    assert result is _SurfaceEquivalence.UNCERTAIN


def test_merged_face_count_uses_reimport_limit(monkeypatch):
    import scan2cad_recovery.multiscan_workflow as workflow

    monkeypatch.setattr(workflow, "MAX_MULTISCAN_FACES", 3)
    assert _checked_merged_face_count([np.empty((1, 3)), np.empty((2, 3))]) == 3
    try:
        _checked_merged_face_count([np.empty((2, 3)), np.empty((2, 3))])
    except ValueError as exc:
        assert str(exc) == "MULTISCAN_FACE_COUNT_LIMIT"
    else:
        raise AssertionError("merged asset beyond the re-import limit was accepted")
