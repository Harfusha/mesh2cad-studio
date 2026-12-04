import numpy as np
import pytest
from scan2cad_recovery.reconstruction import mesh_conditioning
import trimesh

from scan2cad_recovery.scan_cleaning import prepare_reviewed_mesh
pytestmark = pytest.mark.gpu


def test_nearest_surface_search_expands_past_centroid_neighbors_for_long_triangles():
    from scan2cad_recovery.scan_cleaning import _closest_surface_distances

    tiny = []
    offsets = np.array([[-.001, -.001, 0.], [.001, -.001, 0.], [0., .001, 0.]])
    for index in range(12):
        center = np.array([index * .001, 0., .01])
        tiny.append(center + offsets)
    long_triangle = np.array([[0., 0., 0.], [100., 0., 0.], [0., .01, 0.]])
    triangles = np.asarray([*tiny, long_triangle])
    point = np.array([[.001, .0005, 0.]])

    bounded, complete = _closest_surface_distances(
        point, triangles, initial_neighbors=8, max_neighbors=8
    )
    assert complete.tolist() == [False]
    assert bounded[0] == pytest.approx(.01)

    exact, complete = _closest_surface_distances(
        point, triangles, initial_neighbors=8, max_neighbors=len(triangles)
    )
    assert complete.tolist() == [True]
    assert exact[0] == pytest.approx(0., abs=1e-10)


def test_nearest_surface_search_uses_paired_rust_distance_with_numpy_fallback(monkeypatch):
    from scan2cad_recovery import rust_geometry
    from scan2cad_recovery.scan_cleaning import _closest_surface_distances

    library = rust_geometry._get_rust_lib()
    if library is None or not hasattr(library, "s2c_rust_point_triangle_distances"):
        pytest.skip("candidate native ABI unavailable")

    rng = np.random.default_rng(907)
    points = rng.normal(size=(64, 3))
    triangles = rng.normal(size=(128, 3, 3))
    triangles[::17, 2] = triangles[::17, 1]
    native_legacy = rust_geometry.point_triangle_distances_rust
    native_combined = rust_geometry.point_triangle_distances_with_sensitivity_rust

    # Establish the no-native reference explicitly; the combined ABI is optional.
    monkeypatch.setattr(
        rust_geometry, "point_triangle_distances_with_sensitivity_rust", lambda *_: None
    )
    monkeypatch.setattr(rust_geometry, "point_triangle_distances_rust", lambda *_: None)
    expected, expected_complete = _closest_surface_distances(
        points, triangles, initial_neighbors=8, max_neighbors=128
    )

    legacy_calls = []

    def record_legacy(query_points, candidate_triangles):
        legacy_calls.append(len(query_points))
        return native_legacy(query_points, candidate_triangles)

    monkeypatch.setattr(
        rust_geometry, "point_triangle_distances_rust", record_legacy
    )
    legacy_actual, legacy_complete = _closest_surface_distances(
        points, triangles, initial_neighbors=8, max_neighbors=128
    )

    assert legacy_calls
    np.testing.assert_array_equal(legacy_complete, expected_complete)
    np.testing.assert_allclose(legacy_actual, expected, rtol=1e-12, atol=1e-12)

    if not hasattr(library, "s2c_rust_point_triangle_distances_with_sensitivity"):
        return

    combined_calls = []

    def record_combined(query_points, candidate_triangles):
        combined_calls.append(len(query_points))
        return native_combined(query_points, candidate_triangles)

    def unexpected_legacy(*_args):
        pytest.fail("combined ABI path unexpectedly called the legacy adapter")

    monkeypatch.setattr(
        rust_geometry, "point_triangle_distances_with_sensitivity_rust", record_combined
    )
    monkeypatch.setattr(
        rust_geometry, "point_triangle_distances_rust", unexpected_legacy
    )
    combined_actual, combined_complete = _closest_surface_distances(
        points, triangles, initial_neighbors=8, max_neighbors=128
    )

    assert combined_calls
    np.testing.assert_array_equal(combined_complete, expected_complete)
    np.testing.assert_allclose(combined_actual, expected, rtol=1e-12, atol=1e-12)


def test_reduction_preserves_watertight_topology_and_reports_only_estimate():
    source = trimesh.creation.icosphere(subdivisions=3, radius=10.)
    result = prepare_reviewed_mesh(source.vertices, source.faces, max_faces=1100)
    mesh = trimesh.Trimesh(vertices=result['vertices'], faces=result['faces'], process=False)
    assert len(mesh.faces) <= 1100 and mesh.is_watertight
    assert mesh.euler_number == source.euler_number
    assert result['deviation']['kind'] == 'SAMPLED_ESTIMATE'
    assert result['deviation']['certified'] is False
    assert result['deviation']['nearest_search_complete'] is True
    assert result['deviation']['source_to_candidate_max_mm'] >= result['deviation']['source_to_candidate_p95_mm']
    assert result['deviation']['candidate_to_source_max_mm'] >= result['deviation']['candidate_to_source_p95_mm']
    assert result['deviation']['p99_mm'] <= result['deviation']['max_mm']


def test_feature_weighted_qem_preserves_a_local_spike_better_than_uniform_qem():
    from scan2cad_recovery.reconstruction.mesh_conditioning import (
        _mesh_vertex_feature_weights,
        _simplify_mesh_pymeshlab,
        reduce_triangle_mesh,
    )
    from scan2cad_recovery.scan_cleaning import _closest_surface_distances

    source = trimesh.creation.icosphere(subdivisions=3, radius=10.)
    spike = len(source.vertices) - 1
    direction = source.vertices[spike] / np.linalg.norm(source.vertices[spike])
    source.vertices[spike] += direction * 3.
    vertices, faces = source.vertices, source.faces
    weights = _mesh_vertex_feature_weights(vertices, faces)
    assert weights[spike] >= .8 * weights.max() and weights[spike] > 0
    feature_triangles = source.triangles[np.any(faces == spike, axis=1)]
    feature_samples = np.concatenate((
        feature_triangles.reshape(-1, 3),
        feature_triangles.mean(axis=1),
        ((feature_triangles[:, 0] + feature_triangles[:, 1]) * .5),
        ((feature_triangles[:, 1] + feature_triangles[:, 2]) * .5),
        ((feature_triangles[:, 2] + feature_triangles[:, 0]) * .5),
    ))

    target_faces = len(faces) // 4
    uniform_vertices, uniform_faces = _simplify_mesh_pymeshlab(
        vertices, faces, target_faces
    )
    weighted_vertices, weighted_faces = reduce_triangle_mesh(
        vertices, faces, target_faces
    )

    def spike_error(candidate_vertices, candidate_faces):
        distances, complete = _closest_surface_distances(
            feature_samples,
            candidate_vertices[candidate_faces],
        )
        assert complete.all()
        return float(distances.max())

    assert spike_error(weighted_vertices, weighted_faces) < spike_error(
        uniform_vertices, uniform_faces
    )


def test_reduction_is_reproducible_for_same_input():
    source = trimesh.creation.icosphere(subdivisions=3, radius=10.)
    first = prepare_reviewed_mesh(source.vertices, source.faces, max_faces=1100)
    second = prepare_reviewed_mesh(source.vertices, source.faces, max_faces=1100)
    np.testing.assert_array_equal(first['vertices'], second['vertices'])
    np.testing.assert_array_equal(first['faces'], second['faces'])


def test_large_reduction_uses_reviewed_voxel_cluster_before_cpu_quadric(monkeypatch):
    import scan2cad_recovery.general_reconstruction as reconstruction
    from scan2cad_recovery import mesh_acceleration

    side = 80
    y, x = np.meshgrid(np.arange(side), np.arange(side), indexing='ij')
    vertices = np.column_stack((x.ravel(), y.ravel(), np.zeros(side * side)))
    ids = np.arange(side * side, dtype=np.int64).reshape(side, side)
    upper_left = ids[:-1, :-1].ravel()
    upper_right = ids[:-1, 1:].ravel()
    lower_left = ids[1:, :-1].ravel()
    lower_right = ids[1:, 1:].ravel()
    faces = np.vstack((
        np.column_stack((upper_left, upper_right, lower_left)),
        np.column_stack((upper_right, lower_right, lower_left)),
    ))

    def unexpected_quadric(*_args, **_kwargs):
        raise AssertionError('Dense input should use the bounded cluster candidate')

    monkeypatch.setattr(mesh_acceleration, 'GPU_MESH_CLUSTER_MIN_FACES', 1_000)
    monkeypatch.setattr(mesh_conditioning, 'reduce_triangle_mesh', unexpected_quadric)

    result = prepare_reviewed_mesh(vertices, faces, max_faces=2_500)

    assert result['reduction_backend'] in {'cpu_voxel_cluster', 'cuda_voxel_cluster'}
    assert len(result['faces']) <= 2_500
    assert result['deviation']['within_limit'] is True
    assert result['deviation']['certified'] is False


def test_reduction_rejects_a_local_spike_missed_by_area_samples(monkeypatch):
    import scan2cad_recovery.general_reconstruction as reconstruction

    source = trimesh.creation.icosphere(subdivisions=3, radius=10.)
    spike = len(source.vertices) - 1
    assert spike not in source.faces[0]
    original_vertices = source.vertices.copy()
    direction = original_vertices[spike] / np.linalg.norm(original_vertices[spike])
    source.vertices[spike] += direction * 3.

    def flatten_spike(vertices, faces, max_faces):
        simplified = vertices.copy()
        simplified[spike] = original_vertices[spike]
        return simplified, faces.copy()

    def sample_away_from_spike(mesh, count, seed):
        point = mesh.triangles[0].mean(axis=0)
        return np.repeat(point[None, :], count, axis=0), np.zeros(count, dtype=np.int64)

    monkeypatch.setattr(mesh_conditioning, 'reduce_triangle_mesh', flatten_spike)
    monkeypatch.setattr(trimesh.sample, 'sample_surface', sample_away_from_spike)

    with pytest.raises(ValueError, match='SIMPLIFICATION_DEVIATION_TOO_HIGH') as error:
        prepare_reviewed_mesh(source.vertices, source.faces, max_faces=len(source.faces)-1)

    deviation = error.value.best_effort['deviation']
    assert deviation['max_direction'] == 'SOURCE_TO_CANDIDATE'
    np.testing.assert_allclose(deviation['max_location_mm'], source.vertices[spike])


@pytest.mark.parametrize(('subdivisions', 'should_reject'), [(5, False), (6, True)])
def test_reduction_tolerance_tracks_scan_sampling_density(monkeypatch, subdivisions, should_reject):
    import scan2cad_recovery.general_reconstruction as reconstruction

    source = trimesh.creation.icosphere(subdivisions=subdivisions, radius=100.)
    spike = len(source.vertices) - 1
    assert spike not in source.faces[0]
    original_vertices = source.vertices.copy()
    direction = original_vertices[spike] / np.linalg.norm(original_vertices[spike])
    source.vertices[spike] += direction * 1.4

    def flatten_spike(vertices, faces, max_faces):
        simplified = vertices.copy()
        simplified[spike] = original_vertices[spike]
        return simplified, faces.copy()

    def sample_away_from_spike(mesh, count, seed):
        point = mesh.triangles[0].mean(axis=0)
        return np.repeat(point[None, :], count, axis=0), np.zeros(count, dtype=np.int64)

    monkeypatch.setattr(mesh_conditioning, 'reduce_triangle_mesh', flatten_spike)
    monkeypatch.setattr(trimesh.sample, 'sample_surface', sample_away_from_spike)

    if should_reject:
        with pytest.raises(ValueError, match='SIMPLIFICATION_DEVIATION_TOO_HIGH'):
            prepare_reviewed_mesh(source.vertices, source.faces, max_faces=len(source.faces)-1)
    else:
        result = prepare_reviewed_mesh(source.vertices, source.faces, max_faces=len(source.faces)-1)
        assert result['deviation']['max_mm'] == pytest.approx(1.4, abs=.1)


def test_reduction_refuses_any_change_to_protected_faces(monkeypatch):
    import scan2cad_recovery.general_reconstruction as reconstruction
    source = trimesh.creation.icosphere(subdivisions=2, radius=10.)
    def altered(vertices, faces, max_faces):
        changed = vertices.copy(); changed[:, 2] += .01
        return changed, faces[:-1]
    monkeypatch.setattr(mesh_conditioning, 'reduce_triangle_mesh', altered)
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
    monkeypatch.setattr(mesh_conditioning, 'reduce_triangle_mesh', altered)
    with pytest.raises(ValueError, match='BOUNDARY_GEOMETRY_CHANGED'):
        prepare_reviewed_mesh(source.vertices, source.faces, max_faces=len(source.faces)-1)


def test_reduction_refuses_closing_a_narrow_gap_on_a_long_part(monkeypatch):
    import scan2cad_recovery.general_reconstruction as reconstruction

    left = trimesh.creation.box(extents=[100., 1., 1.])
    right = trimesh.creation.box(extents=[100., 1., 1.])
    right.apply_translation([100.2, 0., 0.])
    source = trimesh.util.concatenate((left, right))
    split = len(left.vertices)

    def close_gap(vertices, faces, max_faces):
        result = vertices.copy()
        result[split:, 0] -= 0.2
        return result, faces.copy()

    monkeypatch.setattr(mesh_conditioning, 'reduce_triangle_mesh', close_gap)
    with pytest.raises(ValueError, match='SIMPLIFICATION_DEVIATION_TOO_HIGH'):
        prepare_reviewed_mesh(
            source.vertices, source.faces, max_faces=len(source.faces) - 1,
            prefer_gpu_cluster=False,
        )


def test_reduction_keeps_an_unchanged_narrow_gap_on_a_long_part(monkeypatch):
    import scan2cad_recovery.general_reconstruction as reconstruction

    left = trimesh.creation.box(extents=[100., 1., 1.])
    right = trimesh.creation.box(extents=[100., 1., 1.])
    right.apply_translation([100.2, 0., 0.])
    source = trimesh.util.concatenate((left, right))

    def unchanged(vertices, faces, max_faces):
        return vertices.copy(), faces.copy()

    monkeypatch.setattr(mesh_conditioning, 'reduce_triangle_mesh', unchanged)
    result = prepare_reviewed_mesh(
        source.vertices, source.faces, max_faces=len(source.faces) - 1,
        prefer_gpu_cluster=False,
    )
    assert result['deviation']['max_mm'] < 1e-9
