import pytest
from pathlib import Path
from io import BytesIO
from typing import Any
from PIL import Image
from conftest import PLY

from scan2cad_recovery.photo_annotations import (
    create_photo_annotation,
    list_photo_annotations,
    validate_photo_annotation,
)
from scan2cad_recovery.store import Store
pytestmark = pytest.mark.integration


def test_photo_annotation_is_image_only_and_preserves_normalized_polygon() -> None:
    result = validate_photo_annotation(
        "fixture",
        [[0.1, 0.2], [0.8, 0.2], [0.75, 0.9], [0.15, 0.85]],
        "Základna přípravku",
    )

    assert result["region_type"] == "fixture"
    assert result["polygon"] == [
        {"x": 0.1, "y": 0.2},
        {"x": 0.8, "y": 0.2},
        {"x": 0.75, "y": 0.9},
        {"x": 0.15, "y": 0.85},
    ]
    assert result["image_only"] is True
    assert result["projection_status"] == "NOT_REGISTERED"


def _scan_correspondences() -> list[dict[str, list[float]]]:
    return [
        {"image_point": [0.10 + index * 0.10, 0.15 + index * 0.05],
         "scan_point_mm": [float(index), float(index % 3), float(index % 2)]}
        for index in range(6)
    ]


def test_photo_annotation_preserves_manual_photo_to_scan_ties_without_claiming_pose() -> None:
    correspondences = _scan_correspondences()
    result = validate_photo_annotation(
        "target_part", [[0.1, 0.1], [0.9, 0.1], [0.5, 0.9]], scan_correspondences=correspondences
    )

    assert result["scan_correspondences"] == correspondences
    assert result["geometry_link_status"] == "PENDING_CAMERA_POSE"
    assert result["projection_status"] == "NOT_REGISTERED"
    assert result["image_only"] is True


@pytest.mark.parametrize(
    ("correspondences", "error"),
    [
        ([], "PHOTO_CORRESPONDENCES_INSUFFICIENT"),
        (_scan_correspondences()[:5], "PHOTO_CORRESPONDENCES_INSUFFICIENT"),
        ([{"image_point": [0.1, 0.2], "scan_point_mm": [0.0, 1.0]}] * 6, "INVALID_PHOTO_CORRESPONDENCE"),
        ([{"image_point": [True, 0.2], "scan_point_mm": [0.0, 1.0, 2.0]}] * 6, "INVALID_PHOTO_CORRESPONDENCE"),
        ([{"image_point": [0.1, 0.2], "scan_point_mm": [0.0, float("nan"), 2.0]}] * 6, "INVALID_PHOTO_CORRESPONDENCE"),
    ],
)
def test_photo_annotation_rejects_invalid_scan_correspondences(
    correspondences: Any, error: str
) -> None:
    with pytest.raises(ValueError, match=error):
        validate_photo_annotation(
            "target_part", [[0.1, 0.1], [0.9, 0.1], [0.5, 0.9]], scan_correspondences=correspondences
        )


@pytest.mark.parametrize("region_type", ["body", "remove", "part/fixture", None, [], 4])
def test_photo_annotation_rejects_unknown_region_types(region_type: Any) -> None:
    with pytest.raises(ValueError, match="INVALID_PHOTO_REGION_TYPE"):
        validate_photo_annotation(region_type, [[0, 0], [1, 0], [0, 1]])


@pytest.mark.parametrize(
    "polygon",
    [
        [[0.1, 0.1], [0.8, 0.8]],
        [[0.1, 0.1], [0.8, 0.8], [0.1, 0.1]],
        [[0.1, 0.1], [0.8, 0.8], [0.5, 0.5]],
        [[0.1, 0.1], [0.9, 0.9], [0.1, 0.9], [0.9, 0.1]],
        [[-0.1, 0.1], [0.8, 0.1], [0.5, 0.8]],
        [[0.1, 0.1], [1.1, 0.1], [0.5, 0.8]],
        [[0.1, 0.1], [0.8, 0.1], [float("nan"), 0.8]],
    ],
)
def test_photo_annotation_rejects_degenerate_or_unsafe_polygons(polygon: Any) -> None:
    with pytest.raises(ValueError):
        validate_photo_annotation("target_part", polygon)


def test_photo_annotation_rejects_oversized_notes() -> None:
    with pytest.raises(ValueError, match="PHOTO_ANNOTATION_NOTE_TOO_LONG"):
        validate_photo_annotation("unknown", [[0, 0], [1, 0], [0, 1]], "x" * 501)


@pytest.mark.parametrize("revision", [True, -1, 1.5, "0"])
def test_photo_annotation_rejects_invalid_project_revision(
    tmp_path: Path, revision: Any
) -> None:
    store, project_id, photo_id = _photo_store(tmp_path)
    with pytest.raises(ValueError, match="INVALID_PROJECT_REVISION"):
        create_photo_annotation(
            store, project_id, photo_id, revision, "fixture", [[0, 0], [1, 0], [0, 1]]
        )


def _photo_store(tmp_path: Path) -> tuple[Store, str, str]:
    store = Store(tmp_path)
    project_id = "project-" + "a" * 24
    photo_id = "photo-" + "b" * 24
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
            (project_id, "photo test", 0, "2026-01-01T00:00:00Z"),
        )
        connection.execute(
            "INSERT INTO reference_photos(id,project_id,relative_path,sha256,original_name,media_type,width,height,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (photo_id, project_id, "reference_photos/" + photo_id + ".jpg", "f" * 64,
             "test.jpg", "image/jpeg", 640, 480, "2026-01-01T00:00:00Z"),
        )
    return store, project_id, photo_id


def test_photo_annotations_persist_immutably_and_advance_project_revision(
    tmp_path: Path,
) -> None:
    store, project_id, photo_id = _photo_store(tmp_path)
    annotation = create_photo_annotation(
        store, project_id, photo_id, 0, "fixture", [[0.1, 0.1], [0.9, 0.1], [0.5, 0.9]], "Přípravek"
    )

    assert annotation["revision"] == 1
    assert annotation["image_only"] is True
    assert annotation["projection_status"] == "NOT_REGISTERED"
    assert list_photo_annotations(store, project_id, photo_id) == [annotation]
    with pytest.raises(ValueError, match="PROJECT_REVISION_CONFLICT"):
        create_photo_annotation(
            store, project_id, photo_id, 0, "unknown", [[0.1, 0.1], [0.9, 0.1], [0.5, 0.9]]
        )
    assert list_photo_annotations(store, project_id, photo_id) == [annotation]


def test_photo_scan_correspondences_are_asset_bound_and_persisted(tmp_path: Path) -> None:
    store, project_id, photo_id = _photo_store(tmp_path)
    asset_id = "asset-" + "d" * 24
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)",
            (asset_id, project_id, "stl", "assets/scan.stl", "e" * 64, "scan.stl", "2026-01-01T00:00:00Z"),
        )
        connection.execute(
            "INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at) VALUES(?,?,?,?,?)",
            (asset_id, project_id, 1.0, "user-confirmed-mm", "2026-01-01T00:00:00Z"),
        )

    annotation = create_photo_annotation(
        store, project_id, photo_id, 0, "target_part", [[0.1, 0.1], [0.9, 0.1], [0.5, 0.9]],
        scan_correspondences=_scan_correspondences(), asset_id=asset_id,
    )

    assert annotation["geometry_link_status"] == "PENDING_CAMERA_POSE"
    assert annotation["geometry_link"]["asset_id"] == asset_id
    assert annotation["geometry_link"]["scale_mm_per_source_unit"] == 1.0
    assert annotation["geometry_link"]["asset_sha256"] == "e" * 64
    assert annotation["projection_status"] == "NOT_REGISTERED"
    assert list_photo_annotations(store, project_id, photo_id) == [annotation]


def test_photo_scan_correspondences_require_confirmed_scan_scale(tmp_path: Path) -> None:
    store, project_id, photo_id = _photo_store(tmp_path)
    asset_id = "asset-" + "d" * 24
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)",
            (asset_id, project_id, "stl", "assets/scan.stl", "e" * 64, "scan.stl", "2026-01-01T00:00:00Z"),
        )

    with pytest.raises(ValueError, match="PHOTO_ASSET_SCALE_UNVERIFIED"):
        create_photo_annotation(
            store, project_id, photo_id, 0, "target_part", [[0.1, 0.1], [0.9, 0.1], [0.5, 0.9]],
            scan_correspondences=_scan_correspondences(), asset_id=asset_id,
        )


def test_photo_scan_correspondences_reject_foreign_asset(tmp_path: Path) -> None:
    store, project_id, photo_id = _photo_store(tmp_path)
    foreign_project = "project-" + "c" * 24
    asset_id = "asset-" + "d" * 24
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
            (foreign_project, "foreign", 0, "2026-01-01T00:00:00Z"),
        )
        connection.execute(
            "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)",
            (asset_id, foreign_project, "stl", "assets/scan.stl", "e" * 64, "scan.stl", "2026-01-01T00:00:00Z"),
        )

    with pytest.raises(KeyError, match="PHOTO_ASSET_NOT_FOUND"):
        create_photo_annotation(
            store, project_id, photo_id, 0, "target_part", [[0.1, 0.1], [0.9, 0.1], [0.5, 0.9]],
            scan_correspondences=_scan_correspondences(), asset_id=asset_id,
        )


def test_photo_annotation_rest_persists_scan_ties_without_projection(
    fixture_client: tuple[Any, Path],
) -> None:
    client, _ = fixture_client
    project = client.post("/api/v1/projects", json={"name": "Photo ties"}).json()
    project_id = project["id"]
    upload = client.post(
        f"/api/v1/projects/{project_id}/upload?expected_revision=0&filename=scan.ply",
        content=PLY.read_bytes(),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert upload.status_code == 201, upload.text
    asset_id = upload.json()["asset_id"]
    calibration = client.post(
        f"/api/v1/projects/{project_id}/calibrate",
        json={"expected_revision": 1, "asset_id": asset_id,
              "scale_mm_per_source_unit": 1.0, "reference_id": "user-confirmed-mm",
              "user_confirmed": True},
    )
    assert calibration.status_code == 200, calibration.text

    image_buffer = BytesIO()
    Image.new("RGB", (32, 24), color="white").save(image_buffer, format="JPEG")
    photo = client.post(
        f"/api/v1/projects/{project_id}/reference-photos?expected_revision=2&filename=reference.jpg",
        content=image_buffer.getvalue(),
        headers={"Content-Type": "image/jpeg"},
    )
    assert photo.status_code == 201, photo.text
    photo_id = photo.json()["photo_id"]

    response = client.post(
        f"/api/v1/projects/{project_id}/reference-photos/{photo_id}/annotations",
        json={
            "expected_revision": 3,
            "region_type": "target_part",
            "polygon": [[0.1, 0.1], [0.9, 0.1], [0.5, 0.9]],
            "asset_id": asset_id,
            "scan_correspondences": _scan_correspondences(),
        },
    )
    assert response.status_code == 201, response.text
    annotation = response.json()
    assert annotation["geometry_link"]["asset_id"] == asset_id
    assert annotation["geometry_link_status"] == "PENDING_CAMERA_POSE"
    assert annotation["projection_status"] == "NOT_REGISTERED"
    assert annotation["image_only"] is True

    listed = client.get(
        f"/api/v1/projects/{project_id}/reference-photos/{photo_id}/annotations"
    )
    assert listed.status_code == 200, listed.text
    assert listed.json()["annotations"] == [annotation]


def test_photo_annotations_cannot_cross_project_boundaries(tmp_path: Path) -> None:
    store, project_id, photo_id = _photo_store(tmp_path)
    other_project = "project-" + "c" * 24
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
            (other_project, "other project", 0, "2026-01-01T00:00:00Z"),
        )
    with pytest.raises(KeyError, match="REFERENCE_PHOTO_NOT_FOUND"):
        list_photo_annotations(store, other_project, photo_id)


def test_mcp_photo_annotation_roundtrip_keeps_geometry_unchanged(tmp_path: Path) -> None:
    import scan2cad_recovery.mcp_server as mcp_server

    store, project_id, photo_id = _photo_store(tmp_path)
    mcp_server._store_instance = store
    created = mcp_server.project_annotate_reference_photo(
        project_id, photo_id, 0, "target_part", [[0.1, 0.1], [0.9, 0.1], [0.5, 0.9]], "Díl"
    )

    assert created["status"] == "ANNOTATED"
    assert created["geometry_changed"] is False
    assert created["projection_status"] == "NOT_REGISTERED"


def test_mcp_photo_annotation_accepts_asset_bound_correspondences(tmp_path: Path) -> None:
    import scan2cad_recovery.mcp_server as mcp_server

    store, project_id, photo_id = _photo_store(tmp_path)
    asset_id = "asset-" + "d" * 24
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)",
            (asset_id, project_id, "stl", "assets/scan.stl", "e" * 64, "scan.stl", "2026-01-01T00:00:00Z"),
        )
        connection.execute(
            "INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at) VALUES(?,?,?,?,?)",
            (asset_id, project_id, 1.0, "user-confirmed-mm", "2026-01-01T00:00:00Z"),
        )
    mcp_server._store_instance = store

    created = mcp_server.project_annotate_reference_photo(
        project_id, photo_id, 0, "target_part", [[0.1, 0.1], [0.9, 0.1], [0.5, 0.9]],
        scan_correspondences=_scan_correspondences(), asset_id=asset_id,
    )

    assert created["status"] == "ANNOTATED"
    assert created["geometry_changed"] is False
    assert created["geometry_link"]["asset_id"] == asset_id
    assert created["geometry_link_status"] == "PENDING_CAMERA_POSE"
    assert created["projection_status"] == "NOT_REGISTERED"
    listed = mcp_server.project_list_photo_annotations(project_id, photo_id)
    assert listed["status"] == "OK"
    assert listed["annotations"] == [{key: value for key, value in created.items()
                                       if key not in {"status", "geometry_changed"}}]
    assert listed["geometry_changed"] is False


def test_mcp_photo_annotation_rejects_stale_revision(tmp_path: Path) -> None:
    import scan2cad_recovery.mcp_server as mcp_server

    store, project_id, photo_id = _photo_store(tmp_path)
    mcp_server._store_instance = store
    created = mcp_server.project_annotate_reference_photo(
        project_id, photo_id, 2, "fixture", [[0.1, 0.1], [0.9, 0.1], [0.5, 0.9]]
    )
    assert created["status"] == "CONFLICT"
    assert created["error"] == "PROJECT_REVISION_CONFLICT"
