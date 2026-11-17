import json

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
pytestmark = pytest.mark.unit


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
