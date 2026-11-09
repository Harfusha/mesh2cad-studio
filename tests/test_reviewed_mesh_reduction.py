import numpy as np
import pytest
import trimesh

from scan2cad_recovery.scan_cleaning import prepare_reviewed_mesh


def test_reduction_preserves_watertight_topology_and_reports_only_estimate():
    source = trimesh.creation.icosphere(subdivisions=3, radius=10.)
    result = prepare_reviewed_mesh(source.vertices, source.faces, max_faces=1100)
    mesh = trimesh.Trimesh(vertices=result['vertices'], faces=result['faces'], process=False)
    assert len(mesh.faces) <= 1100 and mesh.is_watertight
    assert mesh.euler_number == source.euler_number
    assert result['deviation']['kind'] == 'SAMPLED_ESTIMATE'
    assert result['deviation']['certified'] is False


def test_reduction_is_reproducible_for_same_input():
    source = trimesh.creation.icosphere(subdivisions=3, radius=10.)
    first = prepare_reviewed_mesh(source.vertices, source.faces, max_faces=1100)
    second = prepare_reviewed_mesh(source.vertices, source.faces, max_faces=1100)
    np.testing.assert_array_equal(first['vertices'], second['vertices'])
    np.testing.assert_array_equal(first['faces'], second['faces'])


def test_reduction_refuses_any_change_to_protected_faces(monkeypatch):
    import scan2cad_recovery.general_reconstruction as reconstruction
    source = trimesh.creation.icosphere(subdivisions=2, radius=10.)
    def altered(vertices, faces, max_faces):
        changed = vertices.copy(); changed[:, 2] += .01
        return changed, faces[:-1]
    monkeypatch.setattr(reconstruction, 'reduce_triangle_mesh', altered)
    with pytest.raises(ValueError, match='PROTECTED_FACES_CHANGED'):
        prepare_reviewed_mesh(source.vertices, source.faces, max_faces=len(source.faces)-1,
                              excluded_regions=[{'center':[0.,0.,10.], 'radius':2.}])


def test_reduction_refuses_changed_open_boundaries(monkeypatch):
    import scan2cad_recovery.general_reconstruction as reconstruction
    source = trimesh.creation.icosphere(subdivisions=2, radius=10.)
    source.update_faces(np.arange(len(source.faces)) != 0)
    def altered(vertices, faces, max_faces):
        changed = vertices.copy(); changed[:, 2] += .01
        return changed, faces[:-1]
    monkeypatch.setattr(reconstruction, 'reduce_triangle_mesh', altered)
    with pytest.raises(ValueError, match='BOUNDARY_GEOMETRY_CHANGED'):
        prepare_reviewed_mesh(source.vertices, source.faces, max_faces=len(source.faces)-1)
