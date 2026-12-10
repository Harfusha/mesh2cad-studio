from __future__ import annotations

import hashlib
import json
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from scan2cad_recovery.photo_annotations import create_photo_annotation
from scan2cad_recovery.photo_pose import estimate_camera_pose, estimate_project_photo_pose
from scan2cad_recovery.store import Corrupt, Conflict, Store
pytestmark = pytest.mark.unit


def _photo_pose_project(
    tmp_path: Path, *, add_ties: bool = True
) -> tuple[Store, str, str, str, Path, Path, list[dict[str, list[float]]]]:
    store = Store(tmp_path)
    project_id = "project-" + "a" * 24
    photo_id = "photo-" + "b" * 24
    asset_id = "asset-" + "d" * 24
    width, height = 1280, 960
    image = Image.new("RGB", (width, height), color=(30, 30, 30))
    encoded = BytesIO()
    image.save(encoded, format="JPEG")
    photo_raw = encoded.getvalue()
    photo_relative = f"reference_photos/{photo_id}.jpg"
    photo_path = store.path(project_id, photo_relative)
    photo_path.parent.mkdir(parents=True, exist_ok=True)
    photo_path.write_bytes(photo_raw)
    photo_sha = hashlib.sha256(photo_raw).hexdigest()

    asset_raw = b"calibrated source scan"
    asset_relative = f"raw/{asset_id}.stl"
    asset_path = store.path(project_id, asset_relative)
    asset_path.parent.mkdir(parents=True, exist_ok=True)
    asset_path.write_bytes(asset_raw)
    asset_sha = hashlib.sha256(asset_raw).hexdigest()
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
            (project_id, "camera pose", 0, "2026-01-01T00:00:00Z"),
        )
        connection.execute(
            "INSERT INTO reference_photos(id,project_id,relative_path,sha256,original_name,media_type,width,height,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (photo_id, project_id, photo_relative, photo_sha, "view.jpg", "image/jpeg", width, height,
             "2026-01-01T00:00:00Z"),
        )
        connection.execute(
            "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (asset_id, project_id, "stl", asset_relative, asset_sha, "scan.stl", "2026-01-01T00:00:00Z"),
        )
        connection.execute(
            "INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at) VALUES(?,?,?,?,?)",
            (asset_id, project_id, 1.0, "confirmed-mm", "2026-01-01T00:00:00Z"),
        )

    correspondences = _synthetic_ties(width, height)
    if add_ties:
        create_photo_annotation(
            store, project_id, photo_id, 0, "target_part",
            [[0.1, 0.1], [0.9, 0.1], [0.5, 0.9]],
            scan_correspondences=correspondences, asset_id=asset_id,
        )
    return store, project_id, photo_id, asset_id, photo_path, asset_path, correspondences


def _synthetic_ties(width: int, height: int) -> list[dict[str, list[float]]]:
    points = [
        [-80, -60, -20], [-25, -55, 15], [35, -45, -10], [75, -30, 25],
        [-65, 10, 35], [-15, 20, -25], [45, 15, 10], [85, 35, -15],
        [-50, 65, -5], [5, 70, 30], [55, 60, -30], [95, 75, 20],
    ]
    result = []
    for point in points:
        x, y, z = point
        camera_z = z + 1200.0
        result.append({
            "image_point": [
                (850.0 * x / camera_z + 640.0) / width,
                (830.0 * y / camera_z + 480.0) / height,
            ],
            "scan_point_mm": [float(x), float(y), float(z)],
        })
    return result


def test_project_camera_pose_uses_checked_photo_and_calibrated_asset_without_mutation(
    tmp_path: Path,
) -> None:
    store, project_id, photo_id, asset_id, _, _, _ = _photo_pose_project(tmp_path)

    result = estimate_project_photo_pose(store, project_id, photo_id, expected_revision=1)

    assert result["status"] == "READY_FOR_REVIEW"
    assert result["asset_id"] == asset_id
    assert result["photo_id"] == photo_id
    assert result["source_asset_sha256"]
    assert result["geometry_changed"] is False
    assert result["project_revision"] == 1
    with store.connect() as connection:
        assert store.project(connection, project_id)["revision"] == 1


def test_project_camera_pose_requires_current_project_revision(tmp_path: Path) -> None:
    store, project_id, photo_id, _, _, _, _ = _photo_pose_project(tmp_path)

    with pytest.raises(Conflict, match="PROJECT_REVISION_CONFLICT"):
        estimate_project_photo_pose(store, project_id, photo_id, expected_revision=0)


@pytest.mark.parametrize("target", ["photo", "scan"])
def test_project_camera_pose_refuses_corrupted_photo_or_scan_assets(
    tmp_path: Path, target: str
) -> None:
    store, project_id, photo_id, _, photo_path, asset_path, _ = _photo_pose_project(tmp_path)
    (photo_path if target == "photo" else asset_path).write_bytes(b"changed asset")

    with pytest.raises(Corrupt, match="REFERENCED_FILE_HASH_MISMATCH"):
        estimate_project_photo_pose(store, project_id, photo_id, expected_revision=1)


def test_project_camera_pose_requires_ties_and_reports_asset_ambiguity(tmp_path: Path) -> None:
    store, project_id, photo_id, asset_id, _, _, ties = _photo_pose_project(tmp_path, add_ties=False)
    missing = estimate_project_photo_pose(store, project_id, photo_id, expected_revision=0)
    assert missing["status"] == "NEEDS_CORRESPONDENCES"
    assert missing["geometry_changed"] is False

    second_asset_id = "asset-" + "e" * 24
    second_relative = f"raw/{second_asset_id}.stl"
    second_path = store.path(project_id, second_relative)
    second_path.write_bytes(b"second calibrated source scan")
    second_sha = hashlib.sha256(second_path.read_bytes()).hexdigest()
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (second_asset_id, project_id, "stl", second_relative, second_sha,
             "scan-two.stl", "2026-01-02T00:00:00Z"),
        )
        connection.execute(
            "INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at) VALUES(?,?,?,?,?)",
            (second_asset_id, project_id, 1.0, "confirmed-mm", "2026-01-02T00:00:00Z"),
        )
    create_photo_annotation(
        store, project_id, photo_id, 0, "target_part", [[0.1, 0.1], [0.9, 0.1], [0.5, 0.9]],
        scan_correspondences=ties, asset_id=asset_id,
    )
    create_photo_annotation(
        store, project_id, photo_id, 1, "target_part", [[0.1, 0.1], [0.9, 0.1], [0.5, 0.9]],
        scan_correspondences=ties, asset_id=second_asset_id,
    )

    ambiguous = estimate_project_photo_pose(store, project_id, photo_id, expected_revision=2)

    assert ambiguous["status"] == "NEEDS_ASSET_SELECTION"
    assert set(ambiguous["asset_ids"]) == {asset_id, second_asset_id}
    assert ambiguous["geometry_changed"] is False


def test_project_camera_pose_detects_stale_scan_scale_link(tmp_path: Path) -> None:
    store, project_id, photo_id, asset_id, _, _, _ = _photo_pose_project(tmp_path)
    with store.transaction() as connection:
        connection.execute("UPDATE calibrations SET scale=2.0 WHERE asset_id=?", (asset_id,))

    result = estimate_project_photo_pose(store, project_id, photo_id, expected_revision=1)

    assert result["status"] == "STALE_SCAN_CALIBRATION"
    assert result["geometry_changed"] is False
    assert result["projection_matrix"] is None


def test_project_camera_pose_combines_ties_from_confirmed_registered_scans(
    tmp_path: Path,
) -> None:
    store, project_id, photo_id, first_asset_id, _, _, ties = _photo_pose_project(
        tmp_path, add_ties=False,
    )
    second_asset_id = "asset-" + "e" * 24
    second_relative = f"raw/{second_asset_id}.stl"
    second_path = store.path(project_id, second_relative)
    second_path.write_bytes(b"second calibrated source scan")
    second_sha = hashlib.sha256(second_path.read_bytes()).hexdigest()
    second_to_world = [
        [1.0, 0.0, 0.0, 240.0],
        [0.0, 1.0, 0.0, -35.0],
        [0.0, 0.0, 1.0, 18.0],
        [0.0, 0.0, 0.0, 1.0],
    ]
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (second_asset_id, project_id, "stl", second_relative, second_sha,
             "scan-two.stl", "2026-01-02T00:00:00Z"),
        )
        connection.execute(
            "INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at) VALUES(?,?,?,?,?)",
            (second_asset_id, project_id, 1.0, "confirmed-mm-two", "2026-01-02T00:00:00Z"),
        )

    first_annotation = create_photo_annotation(
        store, project_id, photo_id, 0, "target_part",
        [[0.1, 0.1], [0.9, 0.1], [0.5, 0.9]],
        scan_correspondences=ties[:6], asset_id=first_asset_id,
    )
    local_second_ties = [
        {
            "image_point": tie["image_point"],
            "scan_point_mm": [tie["scan_point_mm"][0] - 240.0,
                              tie["scan_point_mm"][1] + 35.0,
                              tie["scan_point_mm"][2] - 18.0],
        }
        for tie in ties[6:]
    ]
    second_annotation = create_photo_annotation(
        store, project_id, photo_id, first_annotation["revision"], "target_part",
        [[0.1, 0.1], [0.9, 0.1], [0.5, 0.9]],
        scan_correspondences=local_second_ties, asset_id=second_asset_id,
    )
    workflow_id = "workflow-" + "f" * 24
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (workflow_id, project_id, "MULTISCAN_REGISTRATION", "CONFIRMED", "MERGED_SCAN_READY",
             json.dumps({
                 "sources": [
                     {"asset_id": first_asset_id,
                      "sha256": hashlib.sha256(store.path(project_id, f"raw/{first_asset_id}.stl").read_bytes()).hexdigest(),
                      "calibration_binding": {
                          "scale_mm_per_source_unit": 1.0,
                          "calibration_reference": "confirmed-mm",
                          "calibration_created_at": "2026-01-01T00:00:00Z",
                      }},
                     {"asset_id": second_asset_id, "sha256": second_sha,
                      "calibration_binding": {
                          "scale_mm_per_source_unit": 1.0,
                          "calibration_reference": "confirmed-mm-two",
                          "calibration_created_at": "2026-01-02T00:00:00Z",
                      }},
                 ],
                 "transforms": [
                     [[1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0],
                      [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]],
                     second_to_world,
                 ],
                 "derived_asset_id": "asset-" + "9" * 24,
             }, sort_keys=True),
             "2026-01-03T00:00:00Z", "2026-01-03T00:00:00Z"),
        )

    result = estimate_project_photo_pose(
        store, project_id, photo_id, expected_revision=second_annotation["revision"],
        registration_workflow_id=workflow_id,
    )
    expected = estimate_camera_pose(ties, image_width=1280, image_height=960)

    assert result["status"] == "READY_FOR_REVIEW"
    assert result["correspondence_count"] == len(ties)
    assert result["registration_workflow_id"] == workflow_id
    assert set(result["registered_source_asset_ids"]) == {first_asset_id, second_asset_id}
    assert {source["asset_id"] for source in result["source_assets"]} == {
        first_asset_id, second_asset_id,
    }
    assert result["source_assets"][1]["transform_to_world_4x4"] == second_to_world
    assert result["camera_center_mm"] == pytest.approx(expected["camera_center_mm"], abs=1e-5)
    assert result["geometry_changed"] is False

    with store.transaction() as connection:
        connection.execute(
            "UPDATE workflows SET status='REVIEW_REQUIRED' WHERE id=?", (workflow_id,),
        )
    pending = estimate_project_photo_pose(
        store, project_id, photo_id, expected_revision=second_annotation["revision"],
        registration_workflow_id=workflow_id,
    )
    assert pending["status"] == "NEEDS_CONFIRMED_REGISTRATION"
    with store.transaction() as connection:
        connection.execute(
            "UPDATE workflows SET status='CONFIRMED' WHERE id=?", (workflow_id,),
        )
        connection.execute(
            "UPDATE calibrations SET scale=2.0 WHERE asset_id=?", (second_asset_id,),
        )
    stale_calibration = estimate_project_photo_pose(
        store, project_id, photo_id, expected_revision=second_annotation["revision"],
        registration_workflow_id=workflow_id,
    )
    assert stale_calibration["status"] == "STALE_REGISTERED_SCAN_CALIBRATION"
    assert stale_calibration["geometry_changed"] is False
