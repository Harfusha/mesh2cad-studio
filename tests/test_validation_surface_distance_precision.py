from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import trimesh

from scan2cad_recovery import rust_geometry, scan_cleaning, triangle_distance
from scan2cad_recovery.adaptive.contracts import Candidate, Observation
from scan2cad_recovery.adaptive.evidence_map import EvidenceMap
from scan2cad_recovery.adaptive.validation import (
    _source_surface_distances,
    validate_candidate,
)

pytestmark = pytest.mark.unit


def test_fandisk_nearest_distance_uses_nearest_face_not_normal_tie():
    fixture = Path(__file__).resolve().parents[1] / "fixtures/real_scans/fandisk.ply"
    mesh = trimesh.load(fixture, file_type="ply", force="mesh", process=True)
    point = np.array([[0.7318880897569657, 0.6984186388973124, 0.5107387442510805]])
    distance = _source_surface_distances(
        SimpleNamespace(geometry_ref=mesh), point, point
    )
    assert distance[0] == pytest.approx(0.00032626200502305913, rel=0, abs=1e-14)


def test_tessellated_brep_uses_precise_triangle_distances(monkeypatch):
    monkeypatch.setattr(rust_geometry, "point_triangle_distances_rust", lambda *_: None)
    vertices = [
        SimpleNamespace(x=0.0, y=0.0, z=0.0),
        SimpleNamespace(x=1.0, y=0.0, z=0.0),
        SimpleNamespace(x=1.0, y=1e-9, z=0.0),
    ]
    geometry = SimpleNamespace(tessellate=lambda tolerance: (vertices, [[0, 1, 2]]))
    point = np.array([[0.8, 0.4e-9, 1e-12]])
    result = _source_surface_distances(
        SimpleNamespace(geometry_ref=geometry), point, point
    )
    assert result[0] == pytest.approx(1e-12, rel=0, abs=1e-20)


@pytest.mark.parametrize("offset", [0.0, 1e9])
def test_small_triangle_distance_matches_scalar_with_or_without_native(
    monkeypatch, offset
):
    monkeypatch.setattr(rust_geometry, "point_triangle_distances_rust", lambda *_: None)
    point = (
        np.array([[-0.05209958862559034, 0.05662648637578871, 0.026145473724910145]])
        + offset
    )
    triangle = (
        np.array(
            [
                [
                    [-0.05209429934620857, 0.0559627003967762, 0.02662709914147854],
                    [-0.05225279927253723, 0.056725699454545975, 0.025927899405360222],
                    [-0.05231739953160286, 0.057381998747587204, 0.02661770023405552],
                ]
            ]
        )
        + offset
    )
    mesh = trimesh.Trimesh(vertices=triangle[0], faces=[[0, 1, 2]], process=False)
    expected = triangle_distance.point_triangle_distance(
        point[0] - triangle[0, 0], triangle[0] - triangle[0, 0]
    )
    distance = _source_surface_distances(
        SimpleNamespace(geometry_ref=mesh), point, point
    )
    assert distance[0] == pytest.approx(expected, rel=0, abs=1e-13)


def test_incomplete_index_search_scans_all_faces_in_bounded_chunks(monkeypatch):
    monkeypatch.setattr(
        rust_geometry, "point_triangle_distances_with_sensitivity_rust", lambda *_: None
    )
    monkeypatch.setattr(rust_geometry, "point_triangle_distances_rust", lambda *_: None)
    monkeypatch.setattr(
        scan_cleaning,
        "_closest_surface_distances",
        lambda points, triangles, **_kwargs: (
            np.zeros(len(points)),
            np.zeros(len(points), dtype=bool),
        ),
    )
    triangle = np.array([[0.0, 0.0, 10.0], [1.0, 0.0, 10.0], [0.0, 1.0, 10.0]])
    vertices = np.tile(triangle, (5000, 1))
    vertices[-3:, 2] = 0
    mesh = trimesh.Trimesh(
        vertices=vertices, faces=np.arange(len(vertices)).reshape(-1, 3), process=False
    )
    points = np.array([[0.2, 0.2, 1.0], [0.2, 0.2, 2.0]])
    original = triangle_distance.point_triangle_distances
    sizes = []

    def observe(pts, triangles):
        sizes.append(len(pts))
        return original(pts, triangles)

    monkeypatch.setattr(triangle_distance, "point_triangle_distances", observe)
    distances = _source_surface_distances(
        SimpleNamespace(geometry_ref=mesh), points, points
    )
    np.testing.assert_allclose(distances, [1.0, 2.0], atol=1e-12)
    assert len(sizes) == 4 and max(sizes) <= 4096


@pytest.mark.parametrize("use_native", [False, True])
def test_random_mesh_distances_match_exhaustive_scalar(monkeypatch, use_native):
    if use_native:
        lib = rust_geometry._get_rust_lib()
        if lib is None or not hasattr(lib, "s2c_rust_point_triangle_distances"):
            pytest.skip("candidate native ABI unavailable")
    else:
        monkeypatch.setattr(
            rust_geometry, "point_triangle_distances_rust", lambda *_: None
        )
    rng = np.random.default_rng(2026)
    vertices = rng.normal(size=(90, 3))
    faces = rng.integers(0, len(vertices), size=(120, 3))
    faces[0] = [0, 0, 1]
    mesh = trimesh.Trimesh(vertices=vertices, faces=faces, process=False)
    points = rng.normal(size=(25, 3))
    expected = np.array(
        [
            min(
                triangle_distance.point_triangle_distance(point, face)
                for face in mesh.triangles
            )
            for point in points
        ]
    )
    actual = _source_surface_distances(
        SimpleNamespace(geometry_ref=mesh), points, points
    )
    np.testing.assert_allclose(actual, expected, rtol=1e-11, atol=1e-13)

@pytest.mark.parametrize(("x", "expected"), [(750000.24, 1.0), (750000.26, 0.0)])
def test_free_space_validation_preserves_candidate_voxel_at_large_x(
    x: float, expected: float
) -> None:
    evidence = EvidenceMap(voxel_size_mm=0.25)
    evidence.add_observation(
        Observation(
            id="calibrated-ray",
            asset_hash="calibrated-ray",
            source_kind="FERRET_SCAN",
            sensor_calibration_id="calibrated",
            samples=np.array([[750000.24, 0, 3]], dtype=np.float64),
            metadata={"camera_position": [750000.24, 0, 0]},
        ),
        carve_free_space=True,
    )
    candidate = Candidate(
        id="candidate-near-voxel-boundary",
        geometry_ref=np.array([[x, 0, 1.125]], dtype=np.float64),
    )

    receipt = validate_candidate(candidate, evidence)

    assert receipt.free_space_violation_rate == expected
