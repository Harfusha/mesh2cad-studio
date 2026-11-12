import pytest
from pathlib import Path

from scan2cad_recovery.photo_annotations import (
    create_photo_annotation,
    list_photo_annotations,
    validate_photo_annotation,
)
from scan2cad_recovery.store import Store


def test_photo_annotation_is_image_only_and_preserves_normalized_polygon():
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


@pytest.mark.parametrize("region_type", ["body", "remove", "part/fixture", None, [], 4])
def test_photo_annotation_rejects_unknown_region_types(region_type):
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
def test_photo_annotation_rejects_degenerate_or_unsafe_polygons(polygon):
    with pytest.raises(ValueError):
        validate_photo_annotation("target_part", polygon)


def test_photo_annotation_rejects_oversized_notes():
    with pytest.raises(ValueError, match="PHOTO_ANNOTATION_NOTE_TOO_LONG"):
        validate_photo_annotation("unknown", [[0, 0], [1, 0], [0, 1]], "x" * 501)


@pytest.mark.parametrize("revision", [True, -1, 1.5, "0"])
def test_photo_annotation_rejects_invalid_project_revision(tmp_path, revision):
    store, project_id, photo_id = _photo_store(tmp_path)
    with pytest.raises(ValueError, match="INVALID_PROJECT_REVISION"):
        create_photo_annotation(
            store, project_id, photo_id, revision, "fixture", [[0, 0], [1, 0], [0, 1]]
        )


def _photo_store(tmp_path: Path):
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


def test_photo_annotations_persist_immutably_and_advance_project_revision(tmp_path):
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


def test_photo_annotations_cannot_cross_project_boundaries(tmp_path):
    store, project_id, photo_id = _photo_store(tmp_path)
    other_project = "project-" + "c" * 24
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
            (other_project, "other project", 0, "2026-01-01T00:00:00Z"),
        )
    with pytest.raises(KeyError, match="REFERENCE_PHOTO_NOT_FOUND"):
        list_photo_annotations(store, other_project, photo_id)


def test_mcp_photo_annotation_roundtrip_keeps_geometry_unchanged(tmp_path):
    import scan2cad_recovery.mcp_server as mcp_server

    store, project_id, photo_id = _photo_store(tmp_path)
    mcp_server._store_instance = store
    created = mcp_server.project_annotate_reference_photo(
        project_id, photo_id, 0, "target_part", [[0.1, 0.1], [0.9, 0.1], [0.5, 0.9]], "Díl"
    )

    assert created["status"] == "ANNOTATED"
    assert created["geometry_changed"] is False
    assert created["projection_status"] == "NOT_REGISTERED"
    listed = mcp_server.project_list_photo_annotations(project_id, photo_id)
    assert listed["status"] == "OK"
    assert listed["annotations"] == [{key: value for key, value in created.items()
                                       if key not in {"status", "geometry_changed"}}]
    assert listed["geometry_changed"] is False


def test_mcp_photo_annotation_rejects_stale_revision(tmp_path):
    import scan2cad_recovery.mcp_server as mcp_server

    store, project_id, photo_id = _photo_store(tmp_path)
    mcp_server._store_instance = store
    created = mcp_server.project_annotate_reference_photo(
        project_id, photo_id, 2, "fixture", [[0.1, 0.1], [0.9, 0.1], [0.5, 0.9]]
    )
    assert created["status"] == "CONFLICT"
    assert created["error"] == "PROJECT_REVISION_CONFLICT"
