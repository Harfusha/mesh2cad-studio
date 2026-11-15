import numpy as np
import pytest

from scan2cad_recovery.scan_cleaning import review_fixture_mesh_faces, apply_fixture_mesh_review
from scan2cad_recovery.mcp_server import _fixture_mesh_review
pytestmark = pytest.mark.unit


def test_mesh_review_distinguishes_full_partial_and_unmatched_faces():
    fixture = np.array([[[0., 0., 0.], [2., 0., 0.], [0., 2., 0.]]])
    part = np.array([
        [[0.2, 0.2, 0.], [0.8, 0.2, 0.], [0.2, 0.8, 0.]],
        [[1.5, 0.2, 0.], [2.5, 0.2, 0.], [1.5, 1.2, 0.]],
        [[5., 0., 0.], [6., 0., 0.], [5., 1., 0.]],
    ])
    review = review_fixture_mesh_faces(part, fixture, tolerance=0.02)
    assert review['proposed_faces'].tolist() == [0]
    assert review['uncertain_faces'].tolist() == [1]
    assert review['unsupported_faces'].tolist() == [2]
    np.testing.assert_array_equal(part[0], [[.2, .2, 0], [.8, .2, 0], [.2, .8, 0]])


def test_crossing_surface_is_not_proposed_as_fixture():
    fixture = np.array([[[0., 0., 0.], [2., 0., 0.], [0., 2., 0.]]])
    part = np.array([[[.5, .5, -.01], [.5, .5, .01], [.5, 1., 0.]]])
    review = review_fixture_mesh_faces(part, fixture, tolerance=.03)
    assert review['proposed_faces'].size == 0
    assert review['uncertain_faces'].tolist() == [0]


@pytest.mark.parametrize('tolerance', [0, -1, float('nan'), float('inf')])
def test_mesh_review_rejects_invalid_tolerance(tolerance):
    triangles = np.array([[[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]]])
    with pytest.raises(ValueError):
        review_fixture_mesh_faces(triangles, triangles, tolerance=tolerance)


def test_mcp_mesh_summary_uses_confirmed_scale_and_registration(tmp_path):
    import hashlib
    import trimesh
    from scan2cad_recovery.store import Store, ident

    store = Store(tmp_path)
    project = ident('project')
    part_mesh = trimesh.creation.box(extents=[2., 2., 2.])
    part_mesh.apply_translation([10., 0., 0.])
    fixture_mesh = trimesh.creation.box(extents=[.2, .2, .2])
    assets = []
    for name, mesh in [('part', part_mesh), ('fixture', fixture_mesh)]:
        raw = mesh.export(file_type='stl')
        relative = f'raw/{ident("asset")}.stl'
        store.publish(project, relative, raw)
        assets.append({'kind': 'stl', 'relative_path': relative, 'sha256': hashlib.sha256(raw).hexdigest()})
    proposal = {'status': 'REVIEW_REQUIRED', 'registration': {'transform': {
        'rotation': np.eye(3).tolist(), 'translation': [10., 0., 0.]}}}
    summary = _fixture_mesh_review(store, project, assets[0], assets[1], 1., 10., proposal)
    assert summary['status'] == 'REVIEW_ONLY'
    assert summary['face_count'] == len(part_mesh.faces)
    assert summary['proposed_face_count'] == len(part_mesh.faces)
    assert summary['search_complete'] is False
    assert summary['face_mask_applied'] is False


def test_mcp_mesh_summary_does_not_invent_faces_for_point_cloud(tmp_path):
    from scan2cad_recovery.store import Store
    result = _fixture_mesh_review(Store(tmp_path), 'project', {'kind': 'ply'}, {'kind': 'stl'}, 1., 1., {})
    assert result is None


def test_mesh_review_shows_removed_surface_and_new_unknown_boundary(tmp_path, monkeypatch):
    import hashlib
    import trimesh
    from scan2cad_recovery.store import Store, ident
    store, project = Store(tmp_path), ident('project')
    vertices = np.array([[0., 0., 0.], [1., 0., 0.], [1., 1., 0.], [0., 1., 0.]])
    part = trimesh.Trimesh(vertices=vertices, faces=[[0, 1, 2], [0, 2, 3]], process=False)
    fixture = trimesh.Trimesh(vertices=vertices, faces=[[0, 1, 2]], process=False)
    assets = []
    for mesh in (part, fixture):
        raw = mesh.export(file_type='stl'); relative = f'raw/{ident("asset")}.stl'
        store.publish(project, relative, raw)
        assets.append({'kind': 'stl', 'relative_path': relative, 'sha256': hashlib.sha256(raw).hexdigest()})
    proposal = {'status': 'REVIEW_REQUIRED', 'registration': {'transform': {
        'rotation': np.eye(3).tolist(), 'translation': [0., 0., 0.]}}}
    result = _fixture_mesh_review(store, project, assets[0], assets[1], 1., 1., proposal)
    assert result['after_preview']['remaining_face_count'] == 1
    assert result['after_preview']['removed_face_count'] == 1
    assert result['after_preview']['new_boundary_edge_count'] == 1
    np.testing.assert_allclose(result['after_preview']['new_boundary_preview'][0], [.5, .5, 0.])
    assert result['face_mask_applied'] is False

    protected = _fixture_mesh_review(store, project, assets[0], assets[1], 1., 1., proposal,
                                     excluded_regions=[{'center': [.7, .2, 0.], 'radius': .1}])
    assert protected['protected_face_count'] == 1
    assert protected['after_preview'] is None
    import scan2cad_recovery.scan_cleaning as cleaning
    original_prepare = cleaning.prepare_reviewed_mesh
    def changed_geometry(*args, **kwargs):
        prepared = original_prepare(*args, **kwargs)
        prepared['vertices'][0, 2] += .001
        return prepared
    monkeypatch.setattr(cleaning, 'prepare_reviewed_mesh', changed_geometry)
    changed = _fixture_mesh_review(store, project, assets[0], assets[1], 1., 1., proposal)
    assert changed['mask_sha256'] != result['mask_sha256']


def test_dense_mesh_review_includes_the_simplified_result_and_estimate(tmp_path):
    import hashlib
    import trimesh
    from scan2cad_recovery.store import Store, ident
    store, project = Store(tmp_path), ident('project')
    fixture = trimesh.creation.box(extents=[1., 1., 1.])
    part = trimesh.creation.icosphere(subdivisions=6, radius=10.)
    part.apply_translation([0., 0., 30.])
    combined = trimesh.util.concatenate((fixture, part))
    assets = []
    for mesh in (combined, fixture):
        raw = mesh.export(file_type='stl'); relative = f'raw/{ident("asset")}.stl'
        store.publish(project, relative, raw)
        assets.append({'kind':'stl','relative_path':relative,'sha256':hashlib.sha256(raw).hexdigest()})
    proposal={'status':'REVIEW_REQUIRED','registration':{'transform':{
        'rotation':np.eye(3).tolist(),'translation':[0.,0.,0.]}}}
    review = _fixture_mesh_review(store, project, assets[0], assets[1], 1., 1., proposal, include_geometry=True)
    assert review['after_preview']['remaining_before_simplification'] > 25_000
    assert len(review['_derived_mesh']['faces']) <= 25_000
    assert review['after_preview']['deviation']['kind'] == 'SAMPLED_ESTIMATE'
    assert review['mask_sha256'] and review['face_mask_applied'] is False


def test_apply_mesh_review_keeps_protected_intersections_and_never_fills_boundaries():
    vertices = np.array([[0., 0., 0.], [2., 0., 0.], [0., 2., 0.],
                         [3., 0., 0.], [4., 0., 0.], [3., 1., 0.]])
    faces = np.array([[0, 1, 2], [3, 4, 5]], dtype=np.int64)
    original_vertices, original_faces = vertices.copy(), faces.copy()
    proposal = {'proposed_faces': np.array([0, 1]), 'candidate_created': False}
    result = apply_fixture_mesh_review(vertices, faces, proposal, selected_faces=[0, 1],
                                       excluded_regions=[{'center': [.5, .5, 0.], 'radius': .1}])
    np.testing.assert_array_equal(result['removed_face_indices'], [1])
    np.testing.assert_array_equal(result['protected_face_indices'], [0])
    np.testing.assert_array_equal(result['faces'], [[0, 1, 2]])
    np.testing.assert_array_equal(vertices, original_vertices)
    np.testing.assert_array_equal(faces, original_faces)
    assert result['boundary_edge_count'] == 3
    assert result['new_boundary_edge_count'] == 0
    assert result['hidden_surface_filled'] is False


def test_apply_mesh_review_marks_new_cut_as_unknown_boundary():
    vertices = np.array([[0., 0., 0.], [1., 0., 0.], [1., 1., 0.], [0., 1., 0.]])
    faces = np.array([[0, 1, 2], [0, 2, 3]])
    result = apply_fixture_mesh_review(vertices, faces,
        {'proposed_faces': np.array([0]), 'candidate_created': False}, selected_faces=[0])
    assert result['boundary_edge_count'] == 3
    assert result['new_boundary_edge_count'] == 1
    np.testing.assert_allclose(result['new_boundary_preview'][0], [.5, .5, 0.])


def test_apply_mesh_review_refuses_unwelded_coincident_vertices():
    vertices = np.array([[0., 0., 0.], [1., 0., 0.], [1., 1., 0.],
                         [0., 0., 0.], [1., 1., 0.], [0., 1., 0.]])
    faces = np.array([[0, 1, 2], [3, 4, 5]])
    with pytest.raises(ValueError, match='UNWELDED_MESH_TOPOLOGY'):
        apply_fixture_mesh_review(vertices, faces,
            {'proposed_faces': np.array([0]), 'candidate_created': False}, selected_faces=[0])


def test_removed_mesh_exports_open_step_without_filling_the_cut(tmp_path):
    import cadquery as cq
    import trimesh
    from collections import Counter
    from scan2cad_recovery.general_reconstruction import reconstruct_arbitrary_scan
    source = trimesh.creation.box(extents=[2, 3, 4])
    result = apply_fixture_mesh_review(source.vertices, source.faces,
        {'proposed_faces': np.array([0]), 'candidate_created': False}, selected_faces=[0])
    mesh = trimesh.Trimesh(vertices=result['vertices'], faces=result['faces'], process=False)
    path = tmp_path / 'derived.stl'; mesh.export(path)
    candidate = reconstruct_arbitrary_scan(path, tmp_path / 'candidate', sewing_tolerance=1e-6)
    assert candidate['candidate_kind'] == 'OPEN_SURFACE'
    assert candidate['solid_count'] == 0
    shape = cq.importers.importStep(candidate['files']['step']).val()
    assert shape.isValid() and len(shape.Faces()) == len(mesh.faces)
    counts = Counter(edge.hashCode() for face in shape.Faces() for edge in face.Edges())
    assert sum(count == 1 for count in counts.values()) == result['boundary_edge_count'] == 3
    assert len(source.faces) == 12


@pytest.mark.parametrize('selected', [[2], [-1], [0, 0], [0.5], [True]])
def test_apply_mesh_review_rejects_nonreviewed_or_invalid_faces(selected):
    vertices = np.array([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.]])
    faces = np.array([[0, 1, 2]])
    with pytest.raises(ValueError):
        apply_fixture_mesh_review(vertices, faces, {'proposed_faces': np.array([0]),
                                  'candidate_created': False}, selected_faces=selected)
