import json
import inspect

import numpy as np
import pytest
import trimesh

from scan2cad_recovery.general_reconstruction import (
    _filter_planar_patches_with_conflicting_projections,
    reconstruct_arbitrary_scan,
)
from scan2cad_recovery.planar_patches import (
    group_coplanar_triangle_patches,
    select_planar_patches_for_export,
)
from scan2cad_recovery import planar_patches
from scan2cad_recovery import rust_geometry
pytestmark = pytest.mark.unit


def test_boundary_loop_tracking_matches_original_on_mixed_meshes():
    def baseline(faces):
        edges = np.concatenate((faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]]))
        edges.sort(axis=1)
        unique, counts = np.unique(edges, axis=0, return_counts=True)
        if np.any(counts > 2):
            return None
        boundary = unique[counts == 1]
        adjacency = {}
        for left, right in boundary:
            a, b = int(left), int(right)
            adjacency.setdefault(a, []).append(b)
            adjacency.setdefault(b, []).append(a)
        if not adjacency or any(len(neighbors) != 2 for neighbors in adjacency.values()):
            return None
        remaining = {tuple(map(int, edge)) for edge in boundary}
        loops = []
        while remaining:
            start = min(min(edge) for edge in remaining)
            loop = [start]
            previous, current = None, start
            while True:
                candidates = sorted(n for n in adjacency[current]
                                    if tuple(sorted((current, n))) in remaining and n != previous)
                if not candidates:
                    return None
                following = candidates[0]
                remaining.remove(tuple(sorted((current, following))))
                if following == start:
                    break
                if following in loop:
                    return None
                loop.append(following)
                previous, current = current, following
            if len(loop) < 3:
                return None
            loops.append(loop)
        return loops
    rng = np.random.default_rng(20261202)
    for _ in range(300):
        faces = rng.integers(-2, 20, size=(int(rng.integers(0, 40)), 3))
        assert planar_patches._boundary_loops(faces) == baseline(faces)
    count = 2000
    ring = np.arange(1, count + 1)
    fan = np.column_stack((np.zeros(count, dtype=np.int64), ring, np.roll(ring, -1)))
    assert planar_patches._boundary_loops(fan) == baseline(fan)
    assert planar_patches._boundary_loops(np.vstack((fan, fan + count + 1))) == baseline(np.vstack((fan, fan + count + 1)))
    many = rng.permutation(1200).reshape(-1, 3)
    assert planar_patches._boundary_loops(many) == baseline(many)


def test_small_planar_boundary_uses_loaded_native_edges(monkeypatch):
    faces = np.array([[0, 1, 2], [2, 1, 3]], dtype=np.int64)
    groups = np.array([[0, 1, 0, -1, 1], [1, 2, 0, 1, 2], [0, 2, 0, -1, 1],
                       [1, 3, 1, -1, 1], [2, 3, 1, -1, 1]], dtype=np.int64)
    calls = []
    monkeypatch.setattr(rust_geometry, 'rust_library_loaded', lambda: True)
    monkeypatch.setattr(rust_geometry, '_get_rust_lib', lambda: type('Lib', (), {'s2c_rust_feature_edge_groups': object()})())
    monkeypatch.setattr(rust_geometry, 'feature_edge_groups_rust', lambda value: calls.append(value.copy()) or groups)
    assert planar_patches._boundary_loops(faces) == [[0, 1, 3, 2]]
    assert len(calls) == 1


def test_small_planar_boundary_falls_back_when_native_declines(monkeypatch):
    faces = np.array([[0, 1, 2], [2, 1, 3]], dtype=np.int64)
    monkeypatch.setattr(rust_geometry, 'rust_library_loaded', lambda: True)
    monkeypatch.setattr(rust_geometry, '_get_rust_lib', lambda: type('Lib', (), {'s2c_rust_feature_edge_groups': object()})())
    monkeypatch.setattr(rust_geometry, 'feature_edge_groups_rust', lambda value: None)
    assert planar_patches._boundary_loops(faces) == [[0, 1, 3, 2]]


@pytest.mark.parametrize('loaded', [False, True])
def test_small_planar_boundary_falls_back_without_native_symbol(monkeypatch, loaded):
    faces = np.array([[0, 1, 2], [2, 1, 3]], dtype=np.int64)
    monkeypatch.setattr(rust_geometry, 'rust_library_loaded', lambda: loaded)
    monkeypatch.setattr(rust_geometry, '_get_rust_lib', lambda: object())
    def unexpected(_faces):
        raise AssertionError('unavailable kernel was called')
    monkeypatch.setattr(rust_geometry, 'feature_edge_groups_rust', unexpected)
    assert planar_patches._boundary_loops(faces) == [[0, 1, 3, 2]]


@pytest.mark.parametrize('count,expected_native', [(127, True), (128, True), (250000, True), (250001, False)])
def test_planar_boundary_native_face_limit(monkeypatch, count, expected_native):
    faces = np.zeros((count, 3), dtype=np.int64)
    calls = []
    monkeypatch.setattr(rust_geometry, 'rust_library_loaded', lambda: True)
    monkeypatch.setattr(rust_geometry, '_get_rust_lib', lambda: type('Lib', (), {'s2c_rust_feature_edge_groups': object()})())
    monkeypatch.setattr(rust_geometry, 'feature_edge_groups_rust',
                        lambda value: calls.append(len(value)) or np.array([[0, 0, 0, 0, count * 3]], dtype=np.int64))
    assert planar_patches._boundary_loops(faces) is None
    assert calls == ([count] if expected_native else [])


@pytest.mark.parametrize('count', [2, 31, 32, 33])
def test_planar_patch_vertex_order_matches_numpy_at_small_group_limit(count):
    code = inspect.getsource(planar_patches.group_coplanar_triangle_patches)
    optimized = '''        if len(patch_faces) <= 32:
            used_vertices = np.asarray(sorted(set(patch_faces.ravel().tolist())), dtype=np.int64)
        else:
            used_vertices = np.unique(patch_faces)'''
    if optimized in code:
        code = code.replace(optimized, '        used_vertices = np.unique(patch_faces)')
    namespace = dict(vars(planar_patches))
    exec(compile(code, planar_patches.__file__, 'exec'), namespace)
    angles = np.arange(count) * (2 * np.pi / count)
    if count == 2:
        vertices = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0]], dtype=float)
        faces = np.array([[0, 1, 2], [1, 3, 2]], dtype=np.int64)
    else:
        vertices = np.vstack(([0., 0., 0.], np.column_stack((np.cos(angles), np.sin(angles), np.zeros(count)))))
        ring = np.arange(1, count + 1)
        faces = np.column_stack((np.zeros(count, dtype=np.int64), ring, np.roll(ring, -1)))
    permutation = np.random.default_rng(count).permutation(len(vertices))
    permuted = np.empty_like(vertices)
    permuted[permutation] = vertices
    faces = permutation[faces]
    expected = namespace['group_coplanar_triangle_patches'](permuted, faces, tolerance=1e-8)
    assert expected
    assert expected[0]['vertex_indices'] == sorted(set(faces.ravel().tolist()))
    assert planar_patches.group_coplanar_triangle_patches(permuted, faces, tolerance=1e-8) == expected


def test_conflicting_planar_intersections_reject_only_the_affected_patches():
    vertices = np.asarray([
        [0.0, 0.0, 1.0], [1.0, 0.0, 1.0], [0.0, 1.0, 1.0],
        [3.0, 0.0, 2.0], [4.0, 0.0, 2.0], [3.0, 1.0, 2.0],
    ])
    horizontal = {"origin": [0, 0, 0], "normal": [0, 0, 1], "vertex_indices": [0, 1]}
    vertical = {"origin": [1, 0, 0], "normal": [1, 0, 0], "vertex_indices": [0, 2]}
    independent = {"origin": [0, 0, 2], "normal": [0, 0, 1], "vertex_indices": [3, 4, 5]}

    selected, rejected_count, projected = _filter_planar_patches_with_conflicting_projections(
        vertices, [horizontal, vertical, independent]
    )

    assert selected == [independent]
    assert rejected_count == 2
    assert np.allclose(projected[3], vertices[3])


def test_near_parallel_conflict_keeps_larger_individually_supported_patch():
    vertices = np.asarray([
        [0.0, 0.0, 0.0], [0.0, 1.0, 0.0],
        [1.0, 0.0, 0.0],
    ])
    angle = 0.001
    larger = {
        "origin": [0.0, 0.0, 0.0],
        "normal": [0.0, 0.0, 1.0],
        "vertex_indices": [0, 1],
        "face_indices": list(range(100)),
    }
    near_parallel = {
        "origin": [0.0, 0.0, 0.04],
        "normal": [np.sin(angle), 0.0, np.cos(angle)],
        "vertex_indices": [0, 2],
        "face_indices": [100],
    }

    selected, rejected_count, projected = _filter_planar_patches_with_conflicting_projections(
        vertices, [near_parallel, larger], max_projection_mm=0.05
    )

    assert selected == [larger]
    assert rejected_count == 1
    assert np.linalg.norm(projected[0] - vertices[0]) <= 0.05


def test_nearby_planar_patches_share_their_fitted_plane_intersection():
    vertices = np.asarray([[0.03, 0.0, 0.02]])
    horizontal = {"origin": [0, 0, 0], "normal": [0, 0, 1], "vertex_indices": [0]}
    vertical = {"origin": [0, 0, 0], "normal": [1, 0, 0], "vertex_indices": [0]}

    selected, rejected_count, projected = _filter_planar_patches_with_conflicting_projections(
        vertices, [horizontal, vertical], max_projection_mm=0.05
    )

    assert selected == [horizontal, vertical]
    assert rejected_count == 0
    assert np.allclose(projected[0], [0.0, 0.0, 0.0], atol=1e-10)


@pytest.mark.parametrize("scale", [0.1, 1.0, 1000.0])
def test_smooth_curved_strip_splits_into_locally_planar_patches(scale):
    vertices = []
    faces = []
    for x in range(14):
        vertices.extend(([scale * x, 0.0, scale * 0.0005 * x * x],
                         [scale * x, scale, scale * 0.0005 * x * x]))
    for x in range(13):
        left = 2 * x
        right = left + 2
        faces.extend(([left, right, right + 1], [left, right + 1, left + 1]))

    patches = group_coplanar_triangle_patches(
        np.asarray(vertices), np.asarray(faces), tolerance=0.01 * scale
    )

    covered = [face for patch in patches for face in patch["face_indices"]]
    assert len(patches) >= 2
    assert len(set(covered)) >= int(0.75 * len(faces))
    assert all(patch["max_deviation"] <= 0.01 * scale for patch in patches)


def test_planar_intersection_keeps_supported_plane_when_other_exceeds_tolerance():
    vertices = np.asarray([[0.0, 0.0, 1.0]])
    horizontal = {"origin": [0, 0, 0], "normal": [0, 0, 1], "vertex_indices": [0]}
    vertical = {"origin": [0, 0, 0], "normal": [1, 0, 0], "vertex_indices": [0]}

    selected, rejected_count, projected = _filter_planar_patches_with_conflicting_projections(
        vertices, [horizontal, vertical], max_projection_mm=0.05
    )

    assert selected == [vertical]
    assert rejected_count == 1
    assert np.allclose(projected[0], vertices[0])


def test_coplanar_grid_forms_one_patch_with_one_boundary_loop():
    vertices = np.asarray([
        [0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [2.0, 0.0, 0.0],
        [0.0, 1.0, 0.0], [1.0, 1.0, 0.0], [2.0, 1.0, 0.0],
        [0.0, 2.0, 0.0], [1.0, 2.0, 0.0], [2.0, 2.0, 0.0],
    ])
    faces = np.asarray([
        [0, 1, 4], [0, 4, 3], [1, 2, 5], [1, 5, 4],
        [3, 4, 7], [3, 7, 6], [4, 5, 8], [4, 8, 7],
    ])

    patches = group_coplanar_triangle_patches(vertices, faces, tolerance=1e-8)

    assert len(patches) == 1
    assert len(patches[0]["face_indices"]) == len(faces)
    assert len(patches[0]["boundary_loops"]) == 1
    assert set(patches[0]["boundary_loops"][0]) == {0, 1, 2, 3, 5, 6, 7, 8}
    assert patches[0]["max_deviation"] <= 1e-8
    assert patches[0]["rms_deviation"] == pytest.approx(0.0, abs=1e-12)


@pytest.mark.parametrize("scale", [0.01, 1.0, 100.0])
def test_adaptive_normal_tolerance_joins_noisy_planar_grid_within_geometry_tolerance(scale):
    vertices = []
    for y in range(8):
        for x in range(8):
            height = (0.001 if (x + y) % 2 else -0.001) * scale
            vertices.append([x * 0.1 * scale, y * 0.1 * scale, height])

    faces = []
    for y in range(7):
        for x in range(7):
            lower_left = y * 8 + x
            lower_right = lower_left + 1
            upper_left = lower_left + 8
            upper_right = upper_left + 1
            faces.extend(([lower_left, lower_right, upper_right],
                          [lower_left, upper_right, upper_left]))

    triangles = np.asarray(faces, dtype=np.int64)
    patches = group_coplanar_triangle_patches(
        np.asarray(vertices), triangles, tolerance=0.01 * scale,
        angular_tolerance_degrees=1.0,
    )

    assert len(patches) == 1
    assert len(patches[0]["face_indices"]) == len(triangles)
    assert patches[0]["max_deviation"] <= 0.01 * scale


def test_adaptive_normal_tolerance_keeps_curved_region_out_of_planar_patch():
    vertices = []
    for y in range(9):
        for x in range(9):
            px, py = x * 0.1, y * 0.1
            vertices.append([px, py, 0.1 * (px * px + py * py)])

    faces = []
    for y in range(8):
        for x in range(8):
            lower_left = y * 9 + x
            lower_right = lower_left + 1
            upper_left = lower_left + 9
            upper_right = upper_left + 1
            faces.extend(([lower_left, lower_right, upper_right],
                          [lower_left, upper_right, upper_left]))

    patches = group_coplanar_triangle_patches(
        np.asarray(vertices), np.asarray(faces), tolerance=0.01,
        angular_tolerance_degrees=1.0,
    )

    assert all(patch["max_deviation"] <= 0.01 for patch in patches)
    assert all(len(patch["face_indices"]) < 64 for patch in patches)


def test_symmetric_pair_fit_joins_two_noisy_triangles_within_plane_tolerance():
    vertices = np.asarray([
        [0.0, 0.0, 0.02], [1.0, 0.0, -0.02],
        [1.0, 1.0, 0.02], [0.0, 1.0, -0.02],
    ])
    faces = np.asarray([[0, 1, 2], [0, 2, 3]], dtype=np.int64)

    patches = group_coplanar_triangle_patches(
        vertices, faces, tolerance=0.025, angular_tolerance_degrees=1.0
    )

    assert len(patches) == 1
    assert len(patches[0]["face_indices"]) == 2
    assert patches[0]["max_deviation"] <= 0.025


def test_planar_export_skips_patches_that_reduce_too_few_faces():
    patches = [
        {"face_indices": list(range(start, start + 2))}
        for start in range(0, 10, 2)
    ]

    selected, exported_faces, reason = select_planar_patches_for_export(
        patches, total_face_count=100, minimum_reduction_ratio=0.1
    )

    assert selected == []
    assert exported_faces == 100
    assert reason == "INSUFFICIENT_FACE_REDUCTION"


def test_planar_export_keeps_patches_that_materially_reduce_faces():
    patches = [{"face_indices": list(range(60))}]

    selected, exported_faces, reason = select_planar_patches_for_export(
        patches, total_face_count=100, minimum_reduction_ratio=0.1
    )

    assert selected == patches
    assert exported_faces == 41
    assert reason is None


def test_coplanar_ring_keeps_inner_hole_boundary():
    outer = np.asarray([
        [-2.0, -2.0, 0.0], [2.0, -2.0, 0.0],
        [2.0, 2.0, 0.0], [-2.0, 2.0, 0.0],
    ])
    inner = np.asarray([
        [-1.0, -1.0, 0.0], [1.0, -1.0, 0.0],
        [1.0, 1.0, 0.0], [-1.0, 1.0, 0.0],
    ])
    vertices = np.vstack((outer, inner))
    faces = []
    for i in range(4):
        j = (i + 1) % 4
        faces.extend(([i, j, 4 + j], [i, 4 + j, 4 + i]))

    patches = group_coplanar_triangle_patches(vertices, np.asarray(faces), tolerance=1e-8)

    assert len(patches) == 1
    loops = patches[0]["boundary_loops"]
    assert len(loops) == 2
    loop_vertices = [set(loop) for loop in loops]
    assert {frozenset(loop) for loop in loop_vertices} == {
        frozenset({0, 1, 2, 3}), frozenset({4, 5, 6, 7})
    }


def test_non_coplanar_and_nonmanifold_regions_fall_back():
    curved_vertices = np.asarray([
        [0.0, 0.0, 0.0], [1.0, 0.0, 0.0],
        [0.0, 1.0, 0.0], [0.0, 0.0, 1.0],
    ])
    curved_faces = np.asarray([[0, 1, 2], [1, 0, 3]])
    assert group_coplanar_triangle_patches(
        curved_vertices, curved_faces, tolerance=1e-8
    ) == []

    nonmanifold_faces = np.asarray([[0, 1, 2], [1, 0, 3], [0, 1, 4]])
    nonmanifold_vertices = np.vstack((curved_vertices, [[0.5, 0.0, -1.0]]))
    assert group_coplanar_triangle_patches(
        nonmanifold_vertices, nonmanifold_faces, tolerance=1e-8
    ) == []


def test_step_export_merges_planar_ring_without_filling_hole_or_claiming_solid(tmp_path):
    import cadquery as cq

    outer = np.asarray([
        [-2.0, -2.0, 0.0], [2.0, -2.0, 0.0],
        [2.0, 2.0, 0.0], [-2.0, 2.0, 0.0],
    ])
    inner = np.asarray([
        [-1.0, -1.0, 0.0], [1.0, -1.0, 0.0],
        [1.0, 1.0, 0.0], [-1.0, 1.0, 0.0],
    ])
    vertices = np.vstack((outer, inner))
    faces = []
    for i in range(4):
        j = (i + 1) % 4
        faces.extend(([i, j, 4 + j], [i, 4 + j, 4 + i]))
    mesh = trimesh.Trimesh(vertices=vertices, faces=np.asarray(faces), process=False)
    source = mesh.export(file_type="stl")
    source_path = tmp_path / "ring.stl"
    source_path.write_bytes(source)
    output = tmp_path / "candidate"

    result = reconstruct_arbitrary_scan(
        source_path, output, max_faces=100, planar_patch_tolerance_mm=1e-7
    )

    cad_ir = json.loads((output / "model.cad.json").read_text(encoding="utf-8"))
    import hashlib
    scan_graph = cad_ir["scan_feature_graph"]
    source_sha256 = hashlib.sha256(source_path.read_bytes()).hexdigest()
    shape = cq.importers.importStep(str(output / "model.step")).val()
    assert shape.isValid()
    assert len(shape.Solids()) == 0
    assert len(shape.Faces()) == 1
    assert shape.Area() == 12.0
    assert result["candidate_kind"] == "OPEN_SURFACE"
    assert result["planar_patch_aggregation"]["merged_face_count"] == 8
    assert result["planar_patch_aggregation"]["exported_face_count"] == 1
    assert cad_ir["primitives"]["planar_faces"][0]["fit_tolerance_mm"] == pytest.approx(1e-7)
    assert scan_graph["source_sha256"] == source_sha256
    assert scan_graph["source_hash_basis"] == "SOURCE_FILE_BYTES"
    assert scan_graph["nodes"]
    assert all(node["source_sha256"] == source_sha256 for node in scan_graph["nodes"])
    assert scan_graph["fallback_feature_id"] == cad_ir["result_feature"]
    assert scan_graph["unknown_regions"] == cad_ir["geometry_evidence"]["unknown_regions"]
    assert scan_graph["editable_operations"] == []
    assert source_path.read_bytes() == source


def test_planar_fit_projection_is_bounded_and_reported(tmp_path):
    outer = np.asarray([
        [-2.0, -2.0, 0.0], [2.0, -2.0, 0.0],
        [2.0, 2.0, 0.0], [-2.0, 2.0, 0.0],
    ])
    inner = np.asarray([
        [-1.0, -1.0, 0.0], [1.0, -1.0, 0.0],
        [1.0, 1.0, 0.0], [-1.0, 1.0, 0.0],
    ])
    vertices = np.vstack((outer, inner))
    vertices[0, 2] = 0.0001
    faces = []
    for i in range(4):
        j = (i + 1) % 4
        faces.extend(([i, j, 4 + j], [i, 4 + j, 4 + i]))
    mesh = trimesh.Trimesh(vertices=vertices, faces=np.asarray(faces), process=False)
    source = mesh.export(file_type="stl")
    source_path = tmp_path / "noisy_ring.stl"
    source_path.write_bytes(source)

    result = reconstruct_arbitrary_scan(
        source_path, tmp_path / "candidate", max_faces=100,
        planar_patch_tolerance_mm=0.001,
    )

    projection = result["planar_patch_aggregation"]["max_projection_mm"]
    assert 0.0 < projection <= 0.001
    assert source_path.read_bytes() == source
