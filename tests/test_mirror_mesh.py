import numpy as np
import pytest

from scan2cad_recovery.scan_cleaning import propose_mirror_mesh, validate_mirror_against_original
pytestmark = pytest.mark.unit


def source_mesh():
    vertices = np.array([[1, 0, 0], [1, 1, 0], [1, 0, 1],
                         [1, 3, 0], [1, 4, 0], [1, 3, 1]], dtype=float)
    faces = np.array([[0, 1, 2], [3, 4, 5]], dtype=np.int64)
    return vertices, faces


def test_missing_faces_are_reflected_without_modifying_original_mesh():
    vertices, faces = source_mesh()
    before_vertices, before_faces = vertices.copy(), faces.copy()
    result = propose_mirror_mesh(vertices, faces, plane_point=[0, 0, 0], plane_normal=[1, 0, 0])
    assert result['status'] == 'PREVIEW_ONLY'
    assert result['symmetry_evidence'] == 'SAMPLED_MESH_SUPPORT'
    assert result['support_ratio'] == 0
    assert result['source_face_indices'].tolist() == [0, 1]
    reflected = result['added_triangles']
    assert reflected.shape == (2, 3, 3)
    assert np.allclose(reflected[0], [[-1, 0, 0], [-1, 0, 1], [-1, 1, 0]])
    assert np.array_equal(vertices, before_vertices)
    assert np.array_equal(faces, before_faces)


def test_existing_opposite_face_and_protected_area_are_not_filled():
    vertices, faces = source_mesh()
    opposite = vertices[:3].copy()
    opposite[:, 0] *= -1
    vertices = np.vstack([vertices, opposite])
    faces = np.vstack([faces, [6, 8, 7]])
    result = propose_mirror_mesh(vertices, faces, plane_point=[0, 0, 0], plane_normal=[1, 0, 0])
    assert result['source_face_indices'].tolist() == [1]
    assert result['overlap_face_count'] == 1
    protected = propose_mirror_mesh(vertices, faces, plane_point=[0, 0, 0], plane_normal=[1, 0, 0],
        excluded_regions=[{'center': [-1, 3.1, .1], 'radius': .2}])
    assert protected['status'] == 'NEEDS_REVIEW'
    assert protected['reason'] == 'NO_UNAMBIGUOUS_MISSING_FACES'
    assert protected['protected_face_count'] == 1


def test_face_crossing_mirror_plane_is_not_inferred():
    vertices = np.array([[-1, 0, 0], [1, 1, 0], [1, 0, 1]], dtype=float)
    result = propose_mirror_mesh(vertices, np.array([[0, 1, 2]]),
        plane_point=[0, 0, 0], plane_normal=[1, 0, 0])
    assert result['status'] == 'NEEDS_REVIEW'
    assert result['crossing_face_count'] == 1


def test_protected_source_face_is_not_used_as_a_template():
    vertices, faces = source_mesh()
    result = propose_mirror_mesh(vertices, faces, plane_point=[0, 0, 0], plane_normal=[1, 0, 0],
        excluded_regions=[{'center': [1, .1, .1], 'radius': .2}])
    assert result['source_face_indices'].tolist() == [1]
    assert result['protected_face_count'] == 1


def test_bounding_box_overlap_is_conservatively_marked_ambiguous():
    vertices, faces = source_mesh()
    # The existing surface crosses the target triangle although none of its
    # vertices is a vertex of the reflected patch.
    crossing = np.array([[-1, -.1, .5], [-1, 1., .5], [-1, .5, -.1]])
    vertices = np.vstack([vertices, crossing])
    faces = np.vstack([faces, [6, 7, 8]])
    result = propose_mirror_mesh(vertices, faces, plane_point=[0, 0, 0], plane_normal=[1, 0, 0])
    assert result['source_face_indices'].tolist() == [1]
    assert result['overlap_face_count'] == 1


def test_original_scan_prevents_added_face_overlapping_detail_lost_by_reduction():
    vertices, faces = source_mesh()
    proposal = propose_mirror_mesh(vertices, faces, plane_point=[0, 0, 0], plane_normal=[1, 0, 0])
    original_vertices = np.vstack([vertices, [[-1, .1, .1], [-1, .4, .1], [-1, .1, .4]]])
    original_faces = np.vstack([faces, [6, 7, 8]])
    checked = validate_mirror_against_original(original_vertices, original_faces, vertices, faces,
        proposal['added_triangles'], plane_point=[0, 0, 0], plane_normal=[1, 0, 0])
    assert checked['safe_added_indices'].tolist() == [1]
    assert checked['overlap_face_count'] == 1
    assert checked['support_ratio'] < .7


@pytest.mark.parametrize('normal', [[0, 0, 0], [float('nan'), 0, 1]])
def test_invalid_plane_is_rejected(normal):
    vertices, faces = source_mesh()
    with pytest.raises(ValueError):
        propose_mirror_mesh(vertices, faces, plane_point=[0, 0, 0], plane_normal=normal)
