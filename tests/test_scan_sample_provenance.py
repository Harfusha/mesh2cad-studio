import numpy as np
import pytest
import trimesh

from scan2cad_recovery.importers import load_scan, load_scan_with_face_indices
pytestmark = pytest.mark.unit


@pytest.mark.parametrize('kind', ['stl', 'obj'])
def test_sample_face_indices_match_original_triangles_and_legacy_samples(tmp_path, kind):
    vertices = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0],
                         [10, 0, 0], [11, 0, 0], [10, 1, 0]], dtype=float)
    mesh = trimesh.Trimesh(vertices=vertices, faces=[[0, 1, 2], [3, 4, 5]], process=False)
    path = tmp_path / ('two_faces.' + kind)
    path.write_bytes(mesh.export(file_type=kind).encode() if kind == 'obj' else mesh.export(file_type=kind))
    points, face_indices = load_scan_with_face_indices(path, kind)
    np.testing.assert_array_equal(points, load_scan(path, kind))
    assert face_indices.shape == (len(points),)
    assert set(face_indices.tolist()) == {0, 1}
    assert np.all((points[:, 0] < 2) == (face_indices == 0))


def test_point_cloud_has_no_invented_face_indices(tmp_path):
    path = tmp_path / 'points.ply'
    path.write_text('ply\nformat ascii 1.0\nelement vertex 3\nproperty float x\nproperty float y\nproperty float z\nend_header\n0 0 0\n1 0 0\n0 1 0\n')
    points, face_indices = load_scan_with_face_indices(path, 'ply')
    np.testing.assert_array_equal(points, load_scan(path, 'ply'))
    assert face_indices is None
