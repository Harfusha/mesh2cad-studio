from __future__ import annotations

import json

import numpy as np
import trimesh
from fastapi.testclient import TestClient

from scan2cad_recovery.api import create_app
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


def _pose(confidence: float = 0.9) -> dict:
    return {
        "status": "READY_FOR_REVIEW",
        "confidence": confidence,
        "projection_matrix": [
            [1.0, 0.0, 0.0, 0.0],
            [0.0, 1.0, 0.0, 0.0],
            [0.0, 0.0, 1.0, 0.0],
        ],
        "rotation_world_to_camera": np.eye(3).tolist(),
        "translation_world_to_camera_mm": [0.0, 0.0, 0.0],
    }


def _annotation() -> dict:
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


def test_photo_region_proposal_keeps_nearest_observed_face_and_marks_occlusion():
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


def test_photo_region_projection_stops_on_low_confidence_pose():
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


def test_photo_region_projection_refuses_faces_behind_camera():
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


def test_photo_region_projection_marks_equal_depth_overlap_ambiguous():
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


def test_photo_region_projection_checks_occlusion_across_depth_tile_edges():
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
    assert region["occluded_face_indices"] == [1]


def _project_fixture(tmp_path):
    store = Store(tmp_path)
    project_id = "project-" + "a" * 24
    photo_id = "photo-" + "b" * 24
    asset_id = "asset-" + "c" * 24
    photo_raw = b"verified photo bytes"
    mesh = trimesh.Trimesh(
        vertices=_face_at_depth(2.0), faces=np.asarray([[0, 1, 2]], dtype=np.int64),
        process=False,
    )
    mesh_raw = mesh.export(file_type="stl")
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
             json.dumps({"calibration_uncertainty_mm": 0.1})),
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


def test_project_photo_region_proposal_binds_checked_mesh_and_keeps_source_unchanged(tmp_path, monkeypatch):
    from scan2cad_recovery import photo_pose

    store, project_id, photo_id, asset_id, asset_sha, photo_sha, revision = _project_fixture(tmp_path)
    pose = {
        **_pose(),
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
    monkeypatch.setattr(photo_pose, "estimate_project_photo_pose", lambda *args, **kwargs: pose)

    result = propose_project_photo_regions(
        store, project_id, photo_id, expected_revision=revision, asset_id=asset_id,
    )

    assert result["status"] == "READY_FOR_REVIEW"
    assert result["source_assets"][0]["sha256"] == asset_sha
    assert result["regions"][0]["visible_face_indices"] == [0]
    assert result["geometry_changed"] is False
    assert result["candidate_created"] is False


def _bound_pose(project_id, photo_id, asset_id, asset_sha, photo_sha, revision):
    return {
        **_pose(),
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


def test_rest_photo_region_projection_returns_review_only_proposal(tmp_path, monkeypatch):
    from scan2cad_recovery import photo_pose

    store, project_id, photo_id, asset_id, asset_sha, photo_sha, revision = _project_fixture(tmp_path)
    monkeypatch.setattr(
        photo_pose, "estimate_project_photo_pose",
        lambda *args, **kwargs: _bound_pose(project_id, photo_id, asset_id, asset_sha, photo_sha, revision),
    )
    app = create_app(tmp_path, token="P" * 48)
    with TestClient(app, base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + "P" * 48}) as client:
        response = client.post(
            f"/api/v1/projects/{project_id}/reference-photos/{photo_id}/region-projection",
            json={"expected_revision": revision, "asset_id": asset_id},
        )

    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "READY_FOR_REVIEW"
    assert result["source_assets"][0]["sha256"] == asset_sha
    assert result["regions"][0]["visible_face_indices"] == [0]
    assert result["geometry_changed"] is False
    assert result["candidate_created"] is False


def test_mcp_photo_region_projection_returns_review_only_proposal(tmp_path, monkeypatch):
    from scan2cad_recovery import mcp_server as ms, photo_pose

    store, project_id, photo_id, asset_id, asset_sha, photo_sha, revision = _project_fixture(tmp_path)
    monkeypatch.setattr(ms, "_data_dir", tmp_path)
    monkeypatch.setattr(ms, "_store_instance", store)
    monkeypatch.setattr(
        photo_pose, "estimate_project_photo_pose",
        lambda *args, **kwargs: _bound_pose(project_id, photo_id, asset_id, asset_sha, photo_sha, revision),
    )

    result = ms.project_photo_region_projection(project_id, photo_id, revision, asset_id=asset_id)

    assert result["status"] == "READY_FOR_REVIEW"
    assert result["source_assets"][0]["sha256"] == asset_sha
    assert result["regions"][0]["visible_face_indices"] == [0]
    assert result["geometry_changed"] is False
    assert result["candidate_created"] is False
