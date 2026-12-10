from __future__ import annotations

import json
from pathlib import Path
from typing import Any, NoReturn

import numpy as np
import trimesh
from fastapi.testclient import TestClient

from scan2cad_recovery.api import create_app
from scan2cad_recovery import photo_projection
from scan2cad_recovery.photo_projection import (
    propose_photo_region_projection,
    propose_project_photo_regions,
)
from scan2cad_recovery.photo_annotations import create_photo_annotation
from scan2cad_recovery.store import Store
import pytest
pytestmark = pytest.mark.integration


def _face_at_depth(depth: float) -> np.ndarray:
    return _face_at_projected(depth, 0.5, 0.5)


def _face_at_projected(depth: float, u: float, v: float) -> np.ndarray:
    center = np.asarray([u * depth, v * depth, depth], dtype=np.float64)
    offsets = np.asarray([
        [-0.01, -0.01, 0.0],
        [0.01, -0.01, 0.0],
        [0.0, 0.01, 0.0],
    ]) * depth
    return center + offsets


def _pose(confidence: float = 0.9) -> dict[str, Any]:
    return {
        "status": "READY_FOR_REVIEW",
        "confidence": confidence,
        "user_confirmed": True,
        "projection_matrix": [
            [1.0, 0.0, 0.0, 0.0],
            [0.0, 1.0, 0.0, 0.0],
            [0.0, 0.0, 1.0, 0.0],
        ],
        "rotation_world_to_camera": np.eye(3).tolist(),
        "translation_world_to_camera_mm": [0.0, 0.0, 0.0],
    }


def _annotation() -> dict[str, Any]:
    return {
        "annotation_id": "pann_test",
        "region_type": "fixture",
        "polygon": [
            {"x": 0.4, "y": 0.4},
            {"x": 0.6, "y": 0.4},
            {"x": 0.6, "y": 0.6},
            {"x": 0.4, "y": 0.6},
        ],
    }


def _ray_triangle_distance(
    image_point: tuple[float, float], triangle: np.ndarray
) -> float | None:
    direction = np.asarray([*image_point, 1.0], dtype=np.float64)
    edge_a = triangle[1] - triangle[0]
    edge_b = triangle[2] - triangle[0]
    cross = np.cross(direction, edge_b)
    determinant = np.dot(edge_a, cross)
    if abs(determinant) <= 1e-12:
        return None
    offset = -triangle[0]
    u = np.dot(offset, cross) / determinant
    q = np.cross(offset, edge_a)
    v = np.dot(direction, q) / determinant
    distance = np.dot(edge_b, q) / determinant
    if u < -1e-12 or v < -1e-12 or u + v > 1.0 + 1e-12 or distance <= 0:
        return None
    return float(distance)


def _triangle_from_image_points(
    points: list[tuple[float, float]], depth: float
) -> np.ndarray:
    return np.asarray([[u * depth, v * depth, depth] for u, v in points], dtype=np.float64)


def test_photo_region_proposal_keeps_nearest_observed_face_and_marks_occlusion() -> None:
    vertices = np.vstack((_face_at_depth(2.0), _face_at_depth(4.0)))
    faces = np.asarray([[0, 1, 2], [3, 4, 5]], dtype=np.int64)
    original_vertices = vertices.copy()
    original_faces = faces.copy()

    result = propose_photo_region_projection(
        vertices,
        faces,
        [_annotation()],
        _pose(),
        image_width=1000,
        image_height=1000,
    )

    assert result["status"] == "READY_FOR_REVIEW"
    assert result["regions"][0]["visible_face_indices"] == [0]
    assert result["regions"][0]["occluded_face_indices"] == [1]
    assert result["regions"][0]["unobserved_polygon_area_is_unknown"] is True
    assert result["unknown_regions"] == 1
    assert result["geometry_changed"] is False
    assert np.array_equal(vertices, original_vertices)
    assert np.array_equal(faces, original_faces)


def test_visibility_batches_and_mid_batch_failure_match_scalar(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pathlib import Path
    from scan2cad_recovery import rust_geometry

    dll = Path(__file__).resolve().parents[1] / "crates/scan2cad-geometry-core/target/release/scan2cad_geometry_core.dll"
    if dll.is_file():
        monkeypatch.setattr(rust_geometry, "_find_rust_library", lambda: dll)
    monkeypatch.setattr(rust_geometry, "_RUST_LIB", None)
    if not rust_geometry.triangle_visibility_batch_rust_available():
        pytest.skip("Rust visibility batch export unavailable")
    monkeypatch.setattr(photo_projection, "_FACE_CHUNK_SIZE", 2)
    vertices = np.vstack([_face_at_projected(depth, center, center)
                          for center in (0.46, 0.50, 0.54) for depth in (2.0, 4.0)])
    faces = np.arange(18, dtype=np.int64).reshape(-1, 3)

    def run() -> dict[str, Any]:
        return propose_photo_region_projection(vertices, faces, [_annotation()], _pose(),
                                               image_width=1000, image_height=1000)

    monkeypatch.setattr(photo_projection, "triangle_visibility_batch_rust_available", lambda: False)
    expected = run()
    assert expected["status"] == "READY_FOR_REVIEW"
    assert expected["regions"][0]["visible_face_indices"] == [0, 2, 4]
    assert expected["regions"][0]["occluded_face_indices"] == [1, 3, 5]
    native = getattr(photo_projection, "classify_triangle_visibility_batch_rust")
    calls: list[int] = []

    def observed(*args: Any) -> Any:
        calls.append(len(args[0]))
        return native(*args)

    monkeypatch.setattr(photo_projection, "triangle_visibility_batch_rust_available", lambda: True)
    monkeypatch.setattr(photo_projection, "classify_triangle_visibility_batch_rust", observed)
    assert run() == expected
    assert calls == [2, 2, 2]
    calls.clear()

    def fail_second(*args: Any) -> Any:
        calls.append(len(args[0]))
        return None if len(calls) == 2 else native(*args)

    monkeypatch.setattr(photo_projection, "classify_triangle_visibility_batch_rust", fail_second)
    assert run() == expected
    assert calls == [2, 2]


def test_photo_visibility_matches_independent_pixel_ray_oracle() -> None:
    triangle_uv = [
        [(0.46, 0.46), (0.54, 0.46), (0.50, 0.54)],
        [(0.41, 0.41), (0.59, 0.41), (0.50, 0.59)],
    ]
    triangles = np.asarray([
        _triangle_from_image_points(triangle_uv[0], 2.0),
        _triangle_from_image_points(triangle_uv[1], 4.0),
    ])
    vertices = triangles.reshape((-1, 3))
    faces = np.arange(len(vertices), dtype=np.int64).reshape((-1, 3))
    sample_states: list[list[bool]] = [[] for _ in faces]
    for y in range(40, 60):
        for x in range(40, 60):
            point = ((x + 0.5) / 100, (y + 0.5) / 100)
            hits = [
                (distance, face_index)
                for face_index, triangle in enumerate(triangles)
                if (distance := _ray_triangle_distance(point, triangle)) is not None
            ]
            if not hits:
                continue
            nearest = min(distance for distance, _ in hits)
            for distance, face_index in hits:
                sample_states[face_index].append(abs(distance - nearest) <= 1e-9)

    expected_visible = [index for index, states in enumerate(sample_states) if states and all(states)]
    expected_hidden = [index for index, states in enumerate(sample_states) if states and not any(states)]
    expected_unknown = [
        index for index, states in enumerate(sample_states) if states and any(states) and not all(states)
    ]
    result = propose_photo_region_projection(
        vertices, faces, [_annotation()], _pose(), image_width=100, image_height=100,
    )

    region = result["regions"][0]
    assert region["visible_face_indices"] == expected_visible == [0]
    assert region["occluded_face_indices"] == expected_hidden == []
    assert region["ambiguous_face_indices"] == expected_unknown == [1]


def test_coplanar_overlap_matches_independent_pixel_ray_tie_oracle() -> None:
    triangle_uv = [
        [(0.45, 0.45), (0.55, 0.45), (0.50, 0.56)],
        [(0.47, 0.47), (0.53, 0.47), (0.50, 0.52)],
    ]
    triangles = np.asarray([_triangle_from_image_points(points, 2.0) for points in triangle_uv])
    sample_ties: set[int] = set()
    for y in range(40, 60):
        for x in range(40, 60):
            point = ((x + 0.5) / 100, (y + 0.5) / 100)
            hits = [
                (distance, face_index)
                for face_index, triangle in enumerate(triangles)
                if (distance := _ray_triangle_distance(point, triangle)) is not None
            ]
            if len(hits) > 1 and all(abs(distance - hits[0][0]) <= 1e-9 for distance, _ in hits):
                sample_ties.update(face_index for _, face_index in hits)

    vertices = triangles.reshape((-1, 3))
    faces = np.arange(len(vertices), dtype=np.int64).reshape((-1, 3))
    result = propose_photo_region_projection(
        vertices, faces, [_annotation()], _pose(), image_width=100, image_height=100,
    )

    assert sample_ties == {0, 1}
    assert result["regions"][0]["ambiguous_face_indices"] == sorted(sample_ties)
    assert result["regions"][0]["visible_face_indices"] == []


def test_concave_photo_region_keeps_face_unknown() -> None:
    annotation = _annotation()
    annotation["polygon"] = [
        {"x": 0.40, "y": 0.40}, {"x": 0.60, "y": 0.40},
        {"x": 0.60, "y": 0.48}, {"x": 0.48, "y": 0.48},
        {"x": 0.48, "y": 0.60}, {"x": 0.40, "y": 0.60},
    ]
    vertices = _triangle_from_image_points(
        [(0.41, 0.49), (0.47, 0.49), (0.44, 0.59)], 2.0,
    )
    result = propose_photo_region_projection(
        vertices, np.asarray([[0, 1, 2]], dtype=np.int64), [annotation], _pose(),
        image_width=100, image_height=100,
    )

    region = result["regions"][0]
    assert region["visible_face_indices"] == []
    assert region["ambiguous_face_indices"] == [0]


def test_concave_roi_ray_oracle_keeps_boundary_crossing_face_unknown() -> None:
    annotation = _annotation()
    polygon = [
        (0.40, 0.40), (0.60, 0.40), (0.60, 0.48),
        (0.48, 0.48), (0.48, 0.60), (0.40, 0.60),
    ]
    annotation["polygon"] = [{"x": x, "y": y} for x, y in polygon]
    triangle = _triangle_from_image_points(
        [(0.46, 0.46), (0.54, 0.46), (0.50, 0.54)], 2.0,
    )
    inside_roi_hits = outside_roi_hits = 0
    for y in range(40, 60):
        for x in range(40, 60):
            point = ((x + 0.5) / 100, (y + 0.5) / 100)
            if _ray_triangle_distance(point, triangle) is None:
                continue
            inside = False
            for (x1, y1), (x2, y2) in zip(polygon, polygon[1:] + polygon[:1]):
                if (y1 > point[1]) != (y2 > point[1]):
                    crossing_x = (x2 - x1) * (point[1] - y1) / (y2 - y1) + x1
                    if point[0] < crossing_x:
                        inside = not inside
            if inside:
                inside_roi_hits += 1
            else:
                outside_roi_hits += 1

    result = propose_photo_region_projection(
        triangle, np.asarray([[0, 1, 2]], dtype=np.int64), [annotation], _pose(),
        image_width=100, image_height=100,
    )

    assert inside_roi_hits > 0 and outside_roi_hits > 0
    assert result["regions"][0]["visible_face_indices"] == []
    assert result["regions"][0]["ambiguous_face_indices"] == [0]


def test_curved_roi_ray_oracle_keeps_boundary_crossing_face_unknown() -> None:
    annotation = _annotation()
    angles = np.linspace(0.0, 2.0 * np.pi, 65)[:-1]
    polygon = [(0.5 + 0.08 * np.cos(angle), 0.5 + 0.08 * np.sin(angle)) for angle in angles]
    annotation["polygon"] = [{"x": x, "y": y} for x, y in polygon]
    triangle = _triangle_from_image_points(
        [(0.44, 0.45), (0.56, 0.45), (0.50, 0.60)], 2.0,
    )
    inside_roi_hits = outside_roi_hits = 0
    for y in range(40, 61):
        for x in range(40, 61):
            point = ((x + 0.5) / 100, (y + 0.5) / 100)
            if _ray_triangle_distance(point, triangle) is None:
                continue
            inside = False
            for (x1, y1), (x2, y2) in zip(polygon, polygon[1:] + polygon[:1]):
                if (y1 > point[1]) != (y2 > point[1]):
                    crossing_x = (x2 - x1) * (point[1] - y1) / (y2 - y1) + x1
                    if point[0] < crossing_x:
                        inside = not inside
            if inside:
                inside_roi_hits += 1
            else:
                outside_roi_hits += 1

    result = propose_photo_region_projection(
        triangle, np.asarray([[0, 1, 2]], dtype=np.int64), [annotation], _pose(),
        image_width=100, image_height=100,
    )

    assert inside_roi_hits > 0 and outside_roi_hits > 0
    assert result["regions"][0]["visible_face_indices"] == []
    assert result["regions"][0]["ambiguous_face_indices"] == [0]


def test_photo_region_projection_stops_on_low_confidence_pose() -> None:
    result = propose_photo_region_projection(
        _face_at_depth(2.0),
        np.asarray([[0, 1, 2]], dtype=np.int64),
        [_annotation()],
        _pose(0.69),
        image_width=1000,
        image_height=1000,
    )

    assert result["status"] == "NEEDS_POSE_REVIEW"
    assert result["regions"] == []
    assert result["geometry_changed"] is False


def test_photo_region_projection_refuses_faces_behind_camera() -> None:
    vertices = _face_at_depth(-2.0)
    result = propose_photo_region_projection(
        vertices,
        np.asarray([[0, 1, 2]], dtype=np.int64),
        [_annotation()],
        _pose(),
        image_width=1000,
        image_height=1000,
    )

    assert result["status"] == "READY_FOR_REVIEW"
    assert result["regions"][0]["visible_face_indices"] == []
    assert result["unprojectable_face_count"] == 1


def test_photo_region_projection_marks_equal_depth_overlap_ambiguous() -> None:
    vertices = _face_at_depth(2.0)
    faces = np.asarray([[0, 1, 2], [0, 1, 2]], dtype=np.int64)

    result = propose_photo_region_projection(
        vertices,
        faces,
        [_annotation()],
        _pose(),
        image_width=1000,
        image_height=1000,
    )

    region = result["regions"][0]
    assert region["visible_face_indices"] == []
    assert region["ambiguous_face_indices"] == [0, 1]
    assert result["geometry_changed"] is False


def test_photo_region_projection_checks_occlusion_across_depth_tile_edges() -> None:
    vertices = np.vstack((_face_at_projected(2.0, 0.495, 0.5),
                          _face_at_projected(4.0, 0.505, 0.5)))
    faces = np.asarray([[0, 1, 2], [3, 4, 5]], dtype=np.int64)

    result = propose_photo_region_projection(
        vertices,
        faces,
        [_annotation()],
        _pose(),
        image_width=1000,
        image_height=1000,
    )

    region = result["regions"][0]
    assert region["visible_face_indices"] == [0]
    assert region["occluded_face_indices"] == []
    assert region["ambiguous_face_indices"] == [1]


def _project_fixture(
    tmp_path: Path, mesh: trimesh.Trimesh | None = None
) -> tuple[Store, str, str, str, str, str, int]:
    store = Store(tmp_path)
    project_id = "project-" + "a" * 24
    photo_id = "photo-" + "b" * 24
    asset_id = "asset-" + "c" * 24
    photo_raw = b"verified photo bytes"
    if mesh is None:
        mesh = trimesh.Trimesh(
            vertices=_face_at_depth(2.0), faces=np.asarray([[0, 1, 2]], dtype=np.int64),
            process=False,
        )
    mesh_raw = mesh.export(file_type="stl")
    assert isinstance(mesh_raw, bytes)
    photo_relative = f"reference_photos/{photo_id}.jpg"
    asset_relative = f"raw/{asset_id}.stl"
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
            (project_id, "projection test", 0, "2026-01-01T00:00:00Z"),
        )
    photo_sha = store.publish(project_id, photo_relative, photo_raw)
    asset_sha = store.publish(project_id, asset_relative, mesh_raw)
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO reference_photos(id,project_id,relative_path,sha256,original_name,media_type,width,height,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (photo_id, project_id, photo_relative, photo_sha, "photo.jpg", "image/jpeg",
             1000, 1000, "2026-01-01T00:00:00Z"),
        )
        connection.execute(
            "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (asset_id, project_id, "stl", asset_relative, asset_sha, "scan.stl", "2026-01-01T00:00:00Z"),
        )
        connection.execute(
            "INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at,evidence_json) "
            "VALUES(?,?,?,?,?,?)",
            (asset_id, project_id, 1.0, "user-confirmed-mm", "2026-01-01T00:00:00Z",
             json.dumps({"method": "USER_DIRECT_SCALE", "source_coordinate_unit": "mm",
                         "status": "USER_CONFIRMED", "calibration_uncertainty_mm": 0.1})),
        )
    ties = [
        {"image_point": [0.45 + i * 0.01, 0.45 + (i % 3) * 0.02],
         "scan_point_mm": [float(i), float(i % 4), float(i % 5)]}
        for i in range(8)
    ]
    annotation = create_photo_annotation(
        store, project_id, photo_id, 0, "fixture",
        [[0.4, 0.4], [0.6, 0.4], [0.6, 0.6], [0.4, 0.6]],
        scan_correspondences=ties, asset_id=asset_id,
    )
    return store, project_id, photo_id, asset_id, asset_sha, photo_sha, annotation["revision"]


def test_project_photo_region_proposal_binds_checked_mesh_and_keeps_source_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scan2cad_recovery.photo_projection import propose_project_photo_regions

    store, pid, photo_id, asset_id, asset_sha, photo_sha, revision = _project_fixture(tmp_path)
    approval = _approve_fixture_pose(monkeypatch, store, pid, photo_id, asset_id,
                                    asset_sha, photo_sha, revision)
    refused = propose_project_photo_regions(
        store, pid, photo_id, expected_revision=approval["revision"], asset_id=asset_id)
    assert refused["status"] == "NEEDS_POSE_CONFIRMATION"

    result = propose_project_photo_regions(
        store, pid, photo_id, expected_revision=approval["revision"], asset_id=asset_id,
        confirmed_pose_workflow_id=approval["workflow_id"],
    )
    assert result["status"] == "READY_FOR_REVIEW"
    assert result["source_assets"][0]["sha256"] == asset_sha
    assert result["regions"][0]["visible_face_indices"] == [0]
    assert result["geometry_changed"] is False
    assert result["candidate_created"] is False


def test_project_photo_region_proposal_projects_both_registered_source_scans(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scan2cad_recovery import photo_pose_review
    from scan2cad_recovery.importers import load_scan
    from scan2cad_recovery.multiscan_workflow import (
        confirm_multiscan, multiscan_adjust, multiscan_status, propose_multiscan,
    )

    base = trimesh.creation.icosphere(subdivisions=3)
    vertices = base.vertices.copy() * [0.18, 0.12, 0.1]
    vertices[:, 0] += 0.02 * np.sin(vertices[:, 1] * 23.0)
    vertices[:, 1] += 0.015 * np.cos(vertices[:, 2] * 17.0)
    vertices += [2.2, 2.2, 5.0]
    first_mesh = trimesh.Trimesh(vertices=vertices, faces=base.faces.copy(), process=False)
    store, pid, photo_id, first_id, first_sha, photo_sha, revision = _project_fixture(
        tmp_path, mesh=first_mesh,
    )
    second_id = "asset-" + "d" * 24
    second_mesh = first_mesh.copy()
    angle = 0.4
    moving_transform = np.array([
        [np.cos(angle), -np.sin(angle), 0.0, 0.5],
        [np.sin(angle), np.cos(angle), 0.0, -0.3],
        [0.0, 0.0, 1.0, 0.15],
        [0.0, 0.0, 0.0, 1.0],
    ])
    second_mesh.apply_transform(moving_transform)
    second_relative = f"raw/{second_id}.stl"
    second_mesh_raw = second_mesh.export(file_type="stl")
    assert isinstance(second_mesh_raw, bytes)
    second_sha = store.publish(pid, second_relative, second_mesh_raw)
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (second_id, pid, "stl", second_relative, second_sha, "second-scan.stl", "2026-01-01T00:00:00Z"),
        )
        connection.execute(
            "INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at,evidence_json) "
            "VALUES(?,?,?,?,?,?)",
            (second_id, pid, 1.0, "user-confirmed-mm", "2026-01-01T00:00:00Z",
             json.dumps({"method": "USER_DIRECT_SCALE", "source_coordinate_unit": "mm",
                         "status": "USER_CONFIRMED", "calibration_uncertainty_mm": 0.1})),
        )
    second_ties = [
        {"image_point": [0.46 + i * 0.01, 0.46 + (i % 3) * 0.02],
         "scan_point_mm": [float(i + 10), float(i % 4), float(i % 5)]}
        for i in range(8)
    ]
    annotation = create_photo_annotation(
        store, pid, photo_id, revision, "fixture",
        [[0.4, 0.4], [0.6, 0.4], [0.6, 0.6], [0.4, 0.6]],
        scan_correspondences=second_ties, asset_id=second_id,
    )
    registration = propose_multiscan(
        store, pid, annotation["revision"], [first_id, second_id],
    )
    assert registration["status"] == "REVIEW_REQUIRED"
    registration_id = registration["workflow_id"]
    alignment = multiscan_status(store, pid, registration_id)
    registration_revision = registration["revision"]
    if second_id in alignment["unresolved_asset_ids"]:
        assert alignment["transforms"][1] is None
        desired_transform = np.linalg.inv(moving_transform)
        moving_points = load_scan(store.path(pid, second_relative), "stl")
        pivot = moving_points.mean(axis=0)
        adjustment = multiscan_adjust(
            store, pid, registration_id, registration_revision, second_id,
            rotation_delta_deg=[0.0, 0.0, float(-np.degrees(angle))],
            translation_delta=(
                desired_transform[:3, 3] - pivot + desired_transform[:3, :3] @ pivot
            ).tolist(),
        )
        assert adjustment["needs_user_input"] is False
        registration_revision = adjustment["revision"]
    confirmed_registration = confirm_multiscan(
        store, pid, registration_id, registration_revision, True,
    )
    assert confirmed_registration["status"] == "CONFIRMED"
    with store.connect() as connection:
        registration_payload = json.loads(connection.execute(
            "SELECT payload FROM workflows WHERE id=? AND project_id=?",
            (registration_id, pid),
        ).fetchone()["payload"])
    sources = [
        {**source, "transform_to_world_4x4": transform}
        for source, transform in zip(registration_payload["sources"], registration_payload["transforms"])
    ]

    def estimate_mock(
        _store: Store, _project_id: str, _photo_id: str, **kwargs: Any
    ) -> dict[str, Any]:
        assert kwargs["registration_workflow_id"] == registration_id
        return {
            **_pose(), "user_confirmed": False, "geometry_changed": False,
            "project_id": pid, "project_revision": kwargs["expected_revision"],
            "photo_id": photo_id, "photo_sha256": photo_sha,
            "source_asset_ids": sorted([first_id, second_id]), "source_assets": sources,
            "registered_source_asset_ids": [first_id, second_id],
            "registration_workflow_id": registration_id,
            "coordinate_frame": "MULTISCAN_WORLD",
            "registration_confidence_estimate": registration_payload["confidence_estimate"],
        }

    monkeypatch.setattr(photo_pose_review, "estimate_project_photo_pose", estimate_mock)
    review = photo_pose_review.estimate_photo_pose_for_review(
        store, pid, photo_id, expected_revision=confirmed_registration["revision"],
        registration_workflow_id=registration_id,
    )
    approval = photo_pose_review.confirm_photo_pose(
        store, pid, photo_id, expected_revision=confirmed_registration["revision"],
        pose_review_sha256=review["pose_review_sha256"], user_confirmed=True,
        registration_workflow_id=registration_id,
    )

    result = propose_project_photo_regions(
        store, pid, photo_id, expected_revision=approval["revision"],
        confirmed_pose_workflow_id=approval["workflow_id"],
        registration_workflow_id=registration_id,
    )

    assert result["status"] == "READY_FOR_REVIEW"
    assert [(source["asset_id"], source["sha256"]) for source in result["source_assets"]] == [
        (first_id, first_sha), (second_id, second_sha),
    ]
    assert [item["asset_id"] for item in result["source_face_ranges"]] == [first_id, second_id]
    assert [item["face_count"] for item in result["source_face_ranges"]] == [
        len(first_mesh.faces), len(second_mesh.faces),
    ]
    assert result["geometry_changed"] is False
    assert result["candidate_created"] is False


def _bound_pose(
    project_id: str,
    photo_id: str,
    asset_id: str,
    asset_sha: str,
    photo_sha: str,
    revision: int,
) -> dict[str, Any]:
    return {
        **_pose(),
        "user_confirmed": False,
        "geometry_changed": False,
        "needs_user_confirmation": True,
        "project_id": project_id,
        "project_revision": revision,
        "photo_id": photo_id,
        "photo_sha256": photo_sha,
        "asset_id": asset_id,
        "source_asset_ids": [asset_id],
        "source_assets": [{
            "asset_id": asset_id,
            "sha256": asset_sha,
            "calibration_binding": {
                "scale_mm_per_source_unit": 1.0,
                "calibration_reference": "user-confirmed-mm",
                "calibration_created_at": "2026-01-01T00:00:00Z",
                "calibration_uncertainty_mm": 0.1,
            },
            "transform_to_world_4x4": None,
        }],
    }


def _approve_fixture_pose(
    monkeypatch: pytest.MonkeyPatch,
    store: Store,
    project_id: str,
    photo_id: str,
    asset_id: str,
    asset_sha: str,
    photo_sha: str,
    revision: int,
) -> dict[str, Any]:
    from scan2cad_recovery import photo_pose_review

    def estimate_mock(
        _store: Store, _project_id: str, _photo_id: str, **kwargs: Any
    ) -> dict[str, Any]:
        assert _project_id == project_id and _photo_id == photo_id
        return {
            **_bound_pose(project_id, photo_id, asset_id, asset_sha, photo_sha,
                          kwargs["expected_revision"]),
            "user_confirmed": False,
            "needs_user_confirmation": True,
            "geometry_changed": False,
        }
    monkeypatch.setattr(photo_pose_review, "estimate_project_photo_pose", estimate_mock)
    review = photo_pose_review.estimate_photo_pose_for_review(
        store, project_id, photo_id, expected_revision=revision, asset_id=asset_id)
    assert review["status"] == "READY_FOR_REVIEW"
    assert review["pose_review_sha256"]
    return photo_pose_review.confirm_photo_pose(
        store, project_id, photo_id, expected_revision=revision, asset_id=asset_id,
        pose_review_sha256=review["pose_review_sha256"], user_confirmed=True)


def test_rest_photo_region_projection_returns_review_only_proposal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, pid, photo_id, asset_id, asset_sha, photo_sha, rev = _project_fixture(tmp_path)
    approval = _approve_fixture_pose(
        monkeypatch, store, pid, photo_id, asset_id, asset_sha, photo_sha, rev)
    app = create_app(tmp_path, token="P" * 48)
    with TestClient(app, base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + "P" * 48}) as client:
        response = client.post(
            f"/api/v1/projects/{pid}/reference-photos/{photo_id}/region-projection",
            json={"expected_revision": approval["revision"], "asset_id": asset_id,
                  "confirmed_pose_workflow_id": approval["workflow_id"]},
        )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "READY_FOR_REVIEW"
    assert result["source_assets"][0]["sha256"] == asset_sha
    assert result["regions"][0]["visible_face_indices"] == [0]
    assert result["geometry_changed"] is False
    assert result["candidate_created"] is False


def test_mcp_photo_region_projection_returns_review_only_proposal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scan2cad_recovery import mcp_server as ms

    store, pid, photo_id, asset_id, asset_sha, photo_sha, rev = _project_fixture(tmp_path)
    monkeypatch.setattr(ms, "_data_dir", tmp_path)
    monkeypatch.setattr(ms, "_store_instance", store)
    approval = _approve_fixture_pose(
        monkeypatch, store, pid, photo_id, asset_id, asset_sha, photo_sha, rev)
    result = ms.project_photo_region_projection(
        pid, photo_id, approval["revision"], asset_id=asset_id,
        confirmed_pose_workflow_id=approval["workflow_id"],
    )
    assert result["status"] == "READY_FOR_REVIEW"
    assert result["source_assets"][0]["sha256"] == asset_sha
    assert result["regions"][0]["visible_face_indices"] == [0]
    assert result["geometry_changed"] is False
    assert result["candidate_created"] is False


def test_photo_pose_confirmation_survives_unrelated_revision_change_and_rejects_unreviewed_input(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scan2cad_recovery import photo_pose_review
    from scan2cad_recovery.store import Conflict

    store, pid, photo_id, asset_id, asset_sha, photo_sha, revision = _project_fixture(tmp_path)
    approval = _approve_fixture_pose(
        monkeypatch, store, pid, photo_id, asset_id, asset_sha, photo_sha, revision)
    with pytest.raises(Conflict, match="PROJECT_REVISION_CONFLICT"):
        photo_pose_review.confirm_photo_pose(
            store, pid, photo_id, expected_revision=revision, asset_id=asset_id,
            pose_review_sha256=approval["pose_review_sha256"], user_confirmed=True)
    with pytest.raises(Conflict, match="PHOTO_POSE_USER_CONFIRMATION_REQUIRED"):
        photo_pose_review.confirm_photo_pose(
            store, pid, photo_id, expected_revision=approval["revision"],
            asset_id=asset_id, pose_review_sha256=approval["pose_review_sha256"],
            user_confirmed=False)
    with store.transaction() as c:
        store.bump(c, pid, approval["revision"])
    recovered = photo_pose_review.confirmed_photo_pose(
        store, pid, photo_id, expected_revision=approval["revision"] + 1,
        confirmed_pose_workflow_id=approval["workflow_id"], asset_id=asset_id)
    assert recovered["user_confirmed"] is True


def test_rest_photo_pose_confirmation_rejects_forged_digest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scan2cad_recovery import photo_pose_review
    store, pid, photo_id, asset_id, asset_sha, photo_sha, revision = _project_fixture(tmp_path)
    def estimate_mock(
        _store: Store, _project_id: str, _photo_id: str, **kwargs: Any
    ) -> dict[str, Any]:
        return _bound_pose(pid, photo_id, asset_id, asset_sha, photo_sha,
                           kwargs["expected_revision"])
    monkeypatch.setattr(photo_pose_review, "estimate_project_photo_pose", estimate_mock)
    app = create_app(tmp_path, token="P" * 48)
    with TestClient(app, base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + "P" * 48}) as client:
        proposal = client.post(f"/api/v1/projects/{pid}/reference-photos/{photo_id}/camera-pose",
            json={"expected_revision": revision, "asset_id": asset_id})
        assert proposal.status_code == 200, proposal.text
        reviewed = proposal.json()
        assert reviewed.get("pose_review_sha256")
        refused = client.post(f"/api/v1/projects/{pid}/reference-photos/{photo_id}/camera-pose/confirm",
            json={"expected_revision": revision, "asset_id": asset_id,
                  "pose_review_sha256": "0" * 64, "user_confirmed": True})
        assert refused.status_code == 409
        assert "PHOTO_POSE_REVIEW_HASH_CHANGED" in refused.text
        confirmed = client.post(f"/api/v1/projects/{pid}/reference-photos/{photo_id}/camera-pose/confirm",
            json={"expected_revision": revision, "asset_id": asset_id,
                  "pose_review_sha256": reviewed["pose_review_sha256"],
                  "user_confirmed": True})
        assert confirmed.status_code == 200, confirmed.text
        assert confirmed.json()["status"] == "PHOTO_POSE_CONFIRMED"


def test_audit6_pose_fingerprint_is_revision_invariant_but_source_sensitive() -> None:
    from scan2cad_recovery.photo_pose_review import pose_fingerprint
    base = _bound_pose("p", "photo", "asset", "a" * 64, "b" * 64, 17)
    changed_revision = {**base, "project_revision": 18}
    assert pose_fingerprint(base) == pose_fingerprint(changed_revision)
    changed_scan = json.loads(json.dumps(base))
    changed_scan["source_assets"][0]["sha256"] = "c" * 64
    assert pose_fingerprint(base) != pose_fingerprint(changed_scan)
    changed_photo = {**base, "photo_sha256": "d" * 64}
    assert pose_fingerprint(base) != pose_fingerprint(changed_photo)


def test_audit6_confirmed_pose_rejects_source_binding_drift_without_revision(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scan2cad_recovery import photo_pose_review
    from scan2cad_recovery.store import Conflict
    store, pid, photo_id, asset_id, asset_sha, photo_sha, revision = _project_fixture(tmp_path)
    approval = _approve_fixture_pose(
        monkeypatch, store, pid, photo_id, asset_id, asset_sha, photo_sha, revision)
    def drifted_estimate(
        _store: Store, _pid: str, _photo_id: str, **kwargs: Any
    ) -> dict[str, Any]:
        return {**_bound_pose(pid, photo_id, asset_id, "e" * 64, photo_sha,
                              kwargs["expected_revision"]),
                "user_confirmed": False, "geometry_changed": False}
    monkeypatch.setattr(photo_pose_review, "estimate_project_photo_pose", drifted_estimate)
    with pytest.raises(Conflict, match="PHOTO_POSE_SOURCE_BINDING_CHANGED"):
        photo_pose_review.confirmed_photo_pose(
            store, pid, photo_id, expected_revision=approval["revision"],
            confirmed_pose_workflow_id=approval["workflow_id"], asset_id=asset_id)


def test_audit6_confirmed_pose_rejects_other_asset_and_registration(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scan2cad_recovery import photo_pose_review
    from scan2cad_recovery.store import Conflict
    store, pid, photo_id, asset_id, asset_sha, photo_sha, revision = _project_fixture(tmp_path)
    approval = _approve_fixture_pose(
        monkeypatch, store, pid, photo_id, asset_id, asset_sha, photo_sha, revision)
    with pytest.raises(Conflict, match="PHOTO_POSE_CONFIRMATION_STALE"):
        photo_pose_review.confirmed_photo_pose(
            store, pid, photo_id, expected_revision=approval["revision"],
            confirmed_pose_workflow_id=approval["workflow_id"], asset_id="other-asset")
    with pytest.raises(Conflict, match="PHOTO_POSE_CONFIRMATION_STALE"):
        photo_pose_review.confirmed_photo_pose(
            store, pid, photo_id, expected_revision=approval["revision"],
            confirmed_pose_workflow_id=approval["workflow_id"], asset_id=asset_id,
            registration_workflow_id="other-registration")


def test_audit7_photo_pose_confirmation_survives_new_store_instance(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scan2cad_recovery.photo_pose_review import (
        active_photo_pose_confirmation, confirmed_photo_pose,
    )
    store, pid, photo_id, asset_id, asset_sha, photo_sha, rev = _project_fixture(tmp_path)
    confirmed = _approve_fixture_pose(monkeypatch, store, pid, photo_id, asset_id,
                                     asset_sha, photo_sha, rev)
    reopened_store = Store(tmp_path)
    recovered = active_photo_pose_confirmation(
        reopened_store, pid, photo_id, expected_revision=confirmed["revision"],
        asset_id=asset_id,
    )
    assert recovered["status"] == "PHOTO_POSE_CONFIRMED"
    assert recovered["workflow_id"] == confirmed["workflow_id"]
    assert recovered["pose"]["user_confirmed"] is True
    assert recovered["pose"]["project_revision"] == confirmed["revision"]
    assert recovered["pose"]["projection_matrix"] == _pose()["projection_matrix"]


def test_audit7_active_photo_pose_survives_unrelated_revision_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scan2cad_recovery.photo_pose_review import active_photo_pose_confirmation
    store, pid, photo_id, asset_id, asset_sha, photo_sha, rev = _project_fixture(tmp_path)
    confirmed = _approve_fixture_pose(monkeypatch, store, pid, photo_id, asset_id,
                                     asset_sha, photo_sha, rev)
    with store.transaction() as conn:
        store.bump(conn, pid, confirmed["revision"])
    recovered = active_photo_pose_confirmation(
        store, pid, photo_id, expected_revision=confirmed["revision"] + 1, asset_id=asset_id)
    assert recovered["status"] == "PHOTO_POSE_CONFIRMED"
    assert recovered["workflow_id"] == confirmed["workflow_id"]
    assert recovered["pose"]["project_revision"] == confirmed["revision"] + 1


def test_audit6_sequential_camera_confirmations_remain_active(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scan2cad_recovery import photo_pose_review

    store, pid, photo_a, asset_id, asset_sha, photo_sha, revision = _project_fixture(tmp_path)
    photo_b = "photo-second-camera"
    photo_hashes = {photo_a: photo_sha, photo_b: "b" * 64}

    def estimate_mock(
        _store: Store, _pid: str, photo_id: str, **kwargs: Any
    ) -> dict[str, Any]:
        return _bound_pose(
            pid, photo_id, asset_id, asset_sha, photo_hashes[photo_id],
            kwargs["expected_revision"],
        )

    monkeypatch.setattr(photo_pose_review, "estimate_project_photo_pose", estimate_mock)
    approvals = []
    for photo_id in (photo_a, photo_b):
        review = photo_pose_review.estimate_photo_pose_for_review(
            store, pid, photo_id, expected_revision=revision, asset_id=asset_id,
        )
        approval = photo_pose_review.confirm_photo_pose(
            store, pid, photo_id, expected_revision=revision, asset_id=asset_id,
            pose_review_sha256=review["pose_review_sha256"], user_confirmed=True,
        )
        approvals.append(approval)
        revision = approval["revision"]

    for photo_id, approval in zip((photo_a, photo_b), approvals):
        recovered = photo_pose_review.active_photo_pose_confirmation(
            store, pid, photo_id, expected_revision=revision, asset_id=asset_id,
        )
        assert recovered["status"] == "PHOTO_POSE_CONFIRMED"
        assert recovered["workflow_id"] == approval["workflow_id"]


def test_audit7_photo_pose_snapshot_corruption_is_detected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scan2cad_recovery.photo_pose_review import confirmed_photo_pose
    from scan2cad_recovery.store import Conflict
    store, pid, photo_id, asset_id, asset_sha, photo_sha, rev = _project_fixture(tmp_path)
    confirmed = _approve_fixture_pose(monkeypatch, store, pid, photo_id, asset_id,
                                     asset_sha, photo_sha, rev)
    with store.transaction() as conn:
        entry = conn.execute("SELECT payload FROM workflows WHERE id=?",
                             (confirmed["workflow_id"],)).fetchone()
        tampered = json.loads(entry["payload"])
        tampered["pose_snapshot"]["projection_matrix"][0][0] = 0.0
        conn.execute("UPDATE workflows SET payload=? WHERE id=?",
                     (json.dumps(tampered), confirmed["workflow_id"]))
    with pytest.raises(Conflict, match="PHOTO_POSE_SNAPSHOT_INVALID"):
        confirmed_photo_pose(
            store, pid, photo_id, expected_revision=confirmed["revision"],
            confirmed_pose_workflow_id=confirmed["workflow_id"], asset_id=asset_id)


def test_audit7_rest_photo_pose_confirmation_recovers_after_reload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, pid, photo_id, asset_id, asset_sha, photo_sha, rev = _project_fixture(tmp_path)
    confirmed = _approve_fixture_pose(monkeypatch, store, pid, photo_id, asset_id,
                                     asset_sha, photo_sha, rev)
    app = create_app(tmp_path, token="P" * 48)
    with TestClient(app, base_url="http://127.0.0.1",
                    headers={"Authorization": "Bearer " + "P" * 48}) as client:
        response = client.get(
            f"/api/v1/projects/{pid}/reference-photos/{photo_id}/camera-pose/confirmed",
            params={"expected_revision": confirmed["revision"], "asset_id": asset_id})
        assert response.status_code == 200, response.text
        assert response.json()["workflow_id"] == confirmed["workflow_id"]
        assert response.json()["pose"]["user_confirmed"] is True


def test_audit8_near_plane_crossing_is_not_silently_marked_visible() -> None:
    """Centroid inside the image does not legitimize a triangle behind camera."""
    verts = np.array([
        [0.5, 0.5, -1.0],
        [1.0, 1.0, 2.0],
        [1.0, 0.0, 2.0],
    ])
    faces = np.array([[0, 1, 2]], dtype=np.int64)
    roi = {
        "annotation_id": "clip-test", "region_type": "fixture",
        "polygon": [
            {"x": .75, "y": .40}, {"x": .95, "y": .40},
            {"x": .95, "y": .60}, {"x": .75, "y": .60},
        ],
    }
    result = propose_photo_region_projection(
        verts, faces, [roi], _pose(), image_width=1000, image_height=1000,
    )
    assert result["status"] == "READY_FOR_REVIEW"
    assert result["regions"][0]["visible_face_indices"] == []
    assert result["regions"][0]["ambiguous_face_indices"] == [0]
    assert result["geometry_changed"] is False


def test_audit8_all_vertices_behind_camera_never_visible() -> None:
    verts = np.array([
        [.5, .5, -1], [.6, .5, -1], [.5, .6, -1],
    ], dtype=np.float64)
    faces = np.array([[0, 1, 2]], dtype=np.int64)
    result = propose_photo_region_projection(
        verts, faces, [_annotation()], _pose(),
        image_width=1000, image_height=1000,
    )
    assert result["status"] == "READY_FOR_REVIEW"
    assert result["regions"][0]["visible_face_indices"] == []
    assert result["geometry_changed"] is False


def test_audit8_approved_pose_found_after_128_unrelated_confirmations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scan2cad_recovery.photo_pose_review import active_photo_pose_confirmation
    from scan2cad_recovery.store import ident
    store, pid, photo_id, asset_id, asset_sha, photo_sha, revision = _project_fixture(tmp_path)
    approved = _approve_fixture_pose(
        monkeypatch, store, pid, photo_id, asset_id, asset_sha, photo_sha, revision,
    )
    # Other photos/older approvals do not invalidate the current revision.
    # The history search must not silently stop at the newest 128 rows.
    with store.transaction() as conn:
        for i in range(140):
            conn.execute(
                "INSERT INTO workflows("
                "id,project_id,type,status,current_step,payload,created_at,updated_at"
                ") VALUES (?,?,?,?,?,?,?,?)",
                (ident("workflow"), pid, "PHOTO_CAMERA_POSE", "CONFIRMED",
                 "POSE_REVIEW", json.dumps({
                     "photo_id": f"photo-other-{i}",
                     "confirmed_revision": approved["revision"],
                     "asset_id": asset_id,
                     "registration_workflow_id": None,
                 }), f"2030-01-01T00:00:{i:06d}Z",
                 f"2030-01-01T00:00:{i:06d}Z"),
            )
    recovered = active_photo_pose_confirmation(
        store, pid, photo_id, expected_revision=approved["revision"],
        asset_id=asset_id,
    )
    assert recovered["status"] == "PHOTO_POSE_CONFIRMED"
    assert recovered["workflow_id"] == approved["workflow_id"]


def test_audit10_pose_approval_autodiscovers_bound_source_on_reload(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scan2cad_recovery.photo_pose_review import active_photo_pose_confirmation
    store, pid, photo_id, asset_id, asset_sha, photo_sha, rev = _project_fixture(tmp_path)
    approved = _approve_fixture_pose(
        monkeypatch, store, pid, photo_id, asset_id, asset_sha, photo_sha, rev)
    # Frontend reload has no selected asset yet. The backend may reveal only
    # a receipt that survives the source/revision/hash verification.
    recovered = active_photo_pose_confirmation(
        store, pid, photo_id, expected_revision=approved["revision"])
    assert recovered["status"] == "PHOTO_POSE_CONFIRMED"
    assert recovered["asset_id"] == asset_id
    assert recovered["registration_workflow_id"] is None
    assert recovered["workflow_id"] == approved["workflow_id"]

    # Explicitly selecting another scan must never return the old approval.
    wrong_source = active_photo_pose_confirmation(
        store, pid, photo_id, expected_revision=approved["revision"],
        asset_id="asset-" + "d" * 24)
    assert wrong_source["status"] == "NOT_CONFIRMED"


def test_audit10_rest_pose_autodiscovery_verifies_source_binding(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, pid, photo_id, asset_id, asset_sha, photo_sha, rev = _project_fixture(tmp_path)
    approved = _approve_fixture_pose(
        monkeypatch, store, pid, photo_id, asset_id, asset_sha, photo_sha, rev)
    app = create_app(tmp_path, token="P" * 48)
    with TestClient(
        app, base_url="http://127.0.0.1",
        headers={"Authorization": "Bearer " + "P" * 48},
    ) as client:
        response = client.get(
            f"/api/v1/projects/{pid}/reference-photos/{photo_id}/camera-pose/confirmed",
            params={"expected_revision": approved["revision"]},
        )
        assert response.status_code == 200, response.text
        assert response.json()["asset_id"] == asset_id
        assert response.json()["workflow_id"] == approved["workflow_id"]


def test_audit11_roi_two_front_vertices_cannot_hide_near_plane_crossing() -> None:
    """The two-visible-vertices ROI shortcut must not pass a clipped triangle.

    Centroid projects to (~0.8, ~0.73), outside the annotated region, while
    two front vertices project inside the polygon. The third is behind camera.
    Previous ROI chunking dropped the near-plane guard entirely and returned
    the face as safely visible.
    """
    vertices = np.array([
        [1.0, 1.0, 2.0],
        [1.2, 1.0, 2.0],
        [0.2, 0.2, -1.0],
    ], dtype=np.float64)
    faces = np.array([[0, 1, 2]], dtype=np.int64)
    roi = {
        "annotation_id": "partial-crossing", "region_type": "fixture",
        "polygon": [
            {"x": .45, "y": .45}, {"x": .65, "y": .45},
            {"x": .65, "y": .55}, {"x": .45, "y": .55},
        ],
    }
    result = propose_photo_region_projection(
        vertices, faces, [roi], _pose(), image_width=1000, image_height=1000,
    )
    assert result["status"] == "READY_FOR_REVIEW"
    assert result["regions"][0]["visible_face_indices"] == []
    assert result["regions"][0]["ambiguous_face_indices"] == [0]
    assert result["geometry_changed"] is False


def test_audit11_near_plane_clip_handles_faces_after_chunk_boundary(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(photo_projection, "_FACE_CHUNK_SIZE", 2)
    verts = np.array([
        [.8, .8, 2.], [1.2, .8, 2.], [1., 1.2, 2.],
        [1., 1., 2.], [1.2, 1., 2.], [.2, .2, -1.],
    ], dtype=np.float64)
    faces = np.array([[0, 1, 2], [0, 1, 2], [3, 4, 5]], dtype=np.int64)
    roi = {
        "annotation_id": "partial-crossing", "region_type": "fixture",
        "polygon": [
            {"x": .45, "y": .45}, {"x": .65, "y": .45},
            {"x": .65, "y": .55}, {"x": .45, "y": .55},
        ],
    }
    result = propose_photo_region_projection(
        verts, faces, [roi], _pose(), image_width=1000, image_height=1000,
    )
    assert result["status"] == "READY_FOR_REVIEW"
    assert 2 in result["regions"][0]["ambiguous_face_indices"]


def test_audit17_clips_triangle_to_finite_near_plane_polygon() -> None:
    clipped = photo_projection._clip_triangle_to_near_plane(
        np.array([[0.5, 0.5, -1.0], [1.0, 1.0, 2.0], [1.0, 0.0, 2.0]]),
    )
    assert clipped.shape == (4, 3)
    assert np.all(clipped[:, 2] >= photo_projection._CAMERA_NEAR_MM)
    assert np.isfinite(clipped).all()


def test_photo_vertex_projection_uses_same_near_plane_as_triangle_clipping() -> None:
    near = photo_projection._CAMERA_NEAR_MM
    points = np.asarray([[1.0, 1.0, near * 0.5], [1.0, 1.0, near], [1.0, 1.0, near * 2]])

    uv = photo_projection._project_vertices(points, np.eye(4), np.eye(3), np.zeros(3))

    assert np.isnan(uv[:2]).all()
    assert np.isfinite(uv[2]).all()


def test_audit17_triangle_depth_buffer_detects_large_off_center_occluder() -> None:
    occluder = np.array([[.1, .1, 1.], [.9, .1, 1.], [.1, .9, 1.]])
    target = _face_at_projected(2.0, .2, .2)
    vertices = np.vstack((occluder, target))
    faces = np.array([[0, 1, 2], [3, 4, 5]], dtype=np.int64)
    roi = {
        "annotation_id": "small-target", "region_type": "fixture",
        "polygon": [
            {"x": .18, "y": .18}, {"x": .22, "y": .18},
            {"x": .22, "y": .22}, {"x": .18, "y": .22},
        ],
    }
    result = propose_photo_region_projection(
        vertices, faces, [roi], _pose(), image_width=256, image_height=256,
    )
    assert result["status"] == "READY_FOR_REVIEW"
    assert result["regions"][0]["visible_face_indices"] == []
    assert result["regions"][0]["occluded_face_indices"] == [1]


def test_audit11_rle_encoder_caps_pathological_checkerboard_mask() -> None:
    from scan2cad_recovery.photo_projection import _compute_rle
    faces = np.arange(0, 50_000, 2, dtype=np.int64)
    encoded, total_runs = _compute_rle(faces)
    assert total_runs == len(faces)
    assert len(encoded) == 10_000
    assert encoded[0] == [0, 1]
    assert encoded[-1] == [19_998, 1]
    assert _compute_rle(np.array([1, 2, 3, 9, 10])) == ([[1, 3], [9, 2]], 2)
    assert _compute_rle(np.array([], dtype=np.int64)) == ([], 0)


def test_audit11_photo_roi_refuses_unbounded_rle_serialization(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import scan2cad_recovery.photo_projection as projection

    # Alternate ROI and outside-ROI faces. Avoid the duplicate-surface oracle
    # here to isolate and test only the response-size limiter.
    vertices = np.vstack((
        _face_at_projected(2.0, 0.5, 0.5),
        _face_at_projected(2.0, 0.9, 0.9),
    ))
    faces = np.tile(np.array([[0, 1, 2], [3, 4, 5]], dtype=np.int64), (10_001, 1))
    monkeypatch.setattr(
        projection, "_find_depth_ties",
        lambda candidate_indices, visible, *args, **kwargs:
            np.zeros(np.count_nonzero(visible), dtype=bool),
    )
    result = projection.propose_photo_region_projection(
        vertices, faces, [_annotation()], _pose(), image_width=1000, image_height=1000,
    )
    assert result["status"] == "PHOTO_MASK_RLE_LIMIT_EXCEEDED"
    assert result["regions"] == []
    assert result["geometry_changed"] is False


def test_audit13_confirmed_pose_rechecks_project_revision_after_reestimate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Prevent stale confirmation when concurrent writer commits mid-estimation."""
    from scan2cad_recovery import photo_pose_review
    from scan2cad_recovery.store import Conflict

    store, pid, photo_id, asset_id, asset_sha, photo_sha, rev = _project_fixture(tmp_path)
    approved = _approve_fixture_pose(
        monkeypatch, store, pid, photo_id, asset_id, asset_sha, photo_sha, rev,
    )
    revision_after_approval = approved["revision"]
    called = False

    def mutate_during_estimate(
        _store: Store, _pid: str, _photo_id: str, **kwargs: Any
    ) -> dict[str, Any]:
        nonlocal called
        assert not called
        called = True
        assert kwargs["expected_revision"] == revision_after_approval
        # Simulates a concurrent source-edit / annotation mutation after the
        # original approval read, before confirmed_photo_pose returns.
        with store.transaction() as conn:
            store.bump(conn, pid, revision_after_approval)
        return _bound_pose(
            pid, photo_id, asset_id, asset_sha, photo_sha,
            revision_after_approval,
        )

    monkeypatch.setattr(photo_pose_review, "estimate_project_photo_pose", mutate_during_estimate)
    with pytest.raises(Conflict, match="PROJECT_REVISION_CONFLICT"):
        photo_pose_review.confirmed_photo_pose(
            store, pid, photo_id, expected_revision=revision_after_approval,
            confirmed_pose_workflow_id=approved["workflow_id"],
            asset_id=asset_id,
        )
    assert called


def test_audit13_confirmed_pose_detects_workflow_receipt_tamper_during_reestimate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scan2cad_recovery import photo_pose_review
    from scan2cad_recovery.store import Conflict

    store, pid, photo_id, asset_id, asset_sha, photo_sha, rev = _project_fixture(tmp_path)
    approved = _approve_fixture_pose(
        monkeypatch, store, pid, photo_id, asset_id, asset_sha, photo_sha, rev,
    )
    expected_revision = approved["revision"]

    def change_receipt(
        _store: Store, _pid: str, _photo_id: str, **kwargs: Any
    ) -> dict[str, Any]:
        with store.transaction() as conn:
            conn.execute(
                "UPDATE workflows SET status='REVOKED' WHERE id=? AND project_id=?",
                (approved["workflow_id"], pid),
            )
        return _bound_pose(
            pid, photo_id, asset_id, asset_sha, photo_sha, expected_revision,
        )

    monkeypatch.setattr(photo_pose_review, "estimate_project_photo_pose", change_receipt)
    with pytest.raises(Conflict, match="PHOTO_POSE_CONFIRMATION_STALE"):
        photo_pose_review.confirmed_photo_pose(
            store, pid, photo_id, expected_revision=expected_revision,
            confirmed_pose_workflow_id=approved["workflow_id"], asset_id=asset_id,
        )


def test_audit13_region_projection_checks_revision_after_file_verification(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Late project edit must not leak an authoritative stale face mask."""
    from scan2cad_recovery.photo_projection import propose_project_photo_regions
    from scan2cad_recovery.store import Conflict

    store, pid, photo_id, asset_id, asset_sha, photo_sha, rev = _project_fixture(tmp_path)
    approved = _approve_fixture_pose(
        monkeypatch, store, pid, photo_id, asset_id, asset_sha, photo_sha, rev,
    )
    expected_revision = approved["revision"]
    original_verify = store.verify_checked
    calls = 0

    def verify_then_bump(*args: Any, **kwargs: Any) -> Any:
        nonlocal calls
        result = original_verify(*args, **kwargs)
        calls += 1
        # Last hash integrity check runs *after* the old revision snapshot.
        if calls == 2:
            with store.transaction() as connection:
                store.bump(connection, pid, expected_revision)
        return result

    monkeypatch.setattr(store, "verify_checked", verify_then_bump)
    with pytest.raises(Conflict, match="PROJECT_REVISION_CONFLICT"):
        propose_project_photo_regions(
            store, pid, photo_id, expected_revision=expected_revision,
            asset_id=asset_id,
            confirmed_pose_workflow_id=approved["workflow_id"],
        )
    assert calls == 2


def test_audit17_repeated_vertex_face_is_uncertain_not_observed_surface() -> None:
    """A face with two identical indices has zero area in the photo."""
    verts = np.array([
        [.9, 1.0, 2.0], [1.1, 1.0, 2.0],
    ], dtype=np.float64)
    result = propose_photo_region_projection(
        verts, np.array([[0, 1, 1]], dtype=np.int64),
        [_annotation()], _pose(), image_width=1000, image_height=1000,
    )
    assert result["status"] == "READY_FOR_REVIEW"
    region = result["regions"][0]
    assert region["visible_face_indices"] == []
    assert region["occluded_face_indices"] == []
    assert region["ambiguous_face_indices"] == [0]
    assert region["degenerate_projected_face_uncertain"] == 1
    assert region["partial_roi_or_image_face_uncertain"] == 0
    assert result["degenerate_projected_face_count"] == 1
    assert result["geometry_changed"] is False


def test_audit17_edge_on_face_is_uncertain_despite_nonzero_world_area() -> None:
    """A genuine 3D triangle can project into a single line from the camera."""
    verts = np.array([
        [1., .9, 2.], [2., 2., 4.], [1.5, 1.65, 3.],
    ])
    assert np.linalg.norm(np.cross(verts[1]-verts[0], verts[2]-verts[0])) > .01
    result = propose_photo_region_projection(
        verts, np.array([[0, 1, 2]], dtype=np.int64),
        [_annotation()], _pose(), image_width=1000, image_height=1000,
    )
    region = result["regions"][0]
    assert region["visible_face_indices"] == []
    assert region["ambiguous_face_indices"] == [0]
    assert region["degenerate_projected_face_uncertain"] == 1


def test_audit17_thin_but_nonzero_projected_face_is_still_observable() -> None:
    """Avoid silently discarding real thin features through area thresholding."""
    verts = np.array([
        [.9, 1., 2.], [1.1, 1., 2.], [1., 1.008, 2.],
    ])
    result = propose_photo_region_projection(
        verts, np.array([[0, 1, 2]], dtype=np.int64),
        [_annotation()], _pose(), image_width=1000, image_height=1000,
    )
    region = result["regions"][0]
    assert region["visible_face_indices"] == [0]
    assert region["ambiguous_face_indices"] == []
    assert result["degenerate_projected_face_count"] == 0


def test_audit17_excess_unreferenced_mesh_vertices_are_rejected_early(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import scan2cad_recovery.photo_projection as projection
    monkeypatch.setattr(projection, "_MAX_VERTICES", 4)
    vertices = np.array([
        [.9, 1., 2.], [1.1, 1., 2.], [1., 1.1, 2.],
        [300., 200., 50.], [400., 200., 50.],
    ])
    with pytest.raises(ValueError, match="PHOTO_PROJECTION_VERTEX_LIMIT_EXCEEDED"):
        projection.propose_photo_region_projection(
            vertices, np.array([[0, 1, 2]], dtype=np.int64),
            [_annotation()], _pose(), image_width=1000, image_height=1000,
        )

    # The same mesh plus only one unused vertex stays within the cap.
    result = projection.propose_photo_region_projection(
        vertices[:4], np.array([[0, 1, 2]], dtype=np.int64),
        [_annotation()], _pose(), image_width=1000, image_height=1000,
    )
    assert result["status"] == "READY_FOR_REVIEW"
    assert result["regions"][0]["visible_face_indices"] == [0]


def test_audit17_vertex_limit_refuses_oversized_sequence_before_numpy_allocation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import scan2cad_recovery.photo_projection as projection

    monkeypatch.setattr(projection, "_MAX_VERTICES", 4)

    class TooManyVertices:
        def __len__(self) -> int:
            return 5

        def __array__(self, *args: Any, **kwargs: Any) -> NoReturn:
            pytest.fail("Oversized vertex payload must not be converted to NumPy")

        def __iter__(self) -> NoReturn:
            pytest.fail("Oversized vertex payload must not be iterated")

    with pytest.raises(ValueError, match="PHOTO_PROJECTION_VERTEX_LIMIT_EXCEEDED"):
        projection.propose_photo_region_projection(
            TooManyVertices(), np.array([[0, 1, 2]], dtype=np.int64),
            [_annotation()], _pose(), image_width=1000, image_height=1000,
        )


def test_audit17_face_limit_refuses_oversized_sequence_before_numpy_allocation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import scan2cad_recovery.photo_projection as projection

    monkeypatch.setattr(projection, "_MAX_FACES", 1)

    class TooManyFaces:
        def __len__(self) -> int:
            return 2

        def __array__(self, *args: Any, **kwargs: Any) -> NoReturn:
            pytest.fail("Oversized face payload must not be converted to NumPy")

    with pytest.raises(ValueError, match="INVALID_PHOTO_PROJECTION_FACES"):
        projection.propose_photo_region_projection(
            _face_at_depth(2.), TooManyFaces(),
            [_annotation()], _pose(), image_width=1000, image_height=1000,
        )
