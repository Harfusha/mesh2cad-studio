from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from mcp.server.fastmcp import Image as MCPImage

from scan2cad_recovery import mcp_server
from scan2cad_recovery.api import create_app
from scan2cad_recovery.reference_photos import ReferencePhotoError, inspect_reference_photo
from scan2cad_recovery.store import Corrupt, Store
pytestmark = pytest.mark.integration


def _write_jpeg(path: Path, color: tuple[int, int, int] = (24, 48, 72)) -> None:
    Image.new("RGB", (16, 12), color).save(path, format="JPEG")


def test_reference_photo_metadata_is_detected_from_image_content(tmp_path: Path) -> None:
    photo = tmp_path / "reference.jpg"
    _write_jpeg(photo)

    details = inspect_reference_photo(photo)

    assert details == {
        "media_type": "image/jpeg",
        "width": 16,
        "height": 12,
        "size_bytes": photo.stat().st_size,
        "original_name": "reference.jpg",
    }


def test_reference_photo_rejects_mismatched_extension_and_content(tmp_path: Path) -> None:
    photo = tmp_path / "reference.jpg"
    photo.write_bytes(b"not a jpeg")

    with pytest.raises(ReferencePhotoError, match="INVALID_IMAGE"):
        inspect_reference_photo(photo)

    disguised = tmp_path / "disguised.jpg"
    Image.new("RGB", (16, 12), "white").save(disguised, format="PNG")
    with pytest.raises(ReferencePhotoError, match="PHOTO_EXTENSION_MISMATCH"):
        inspect_reference_photo(disguised)


def test_reference_photo_rejects_oversized_file_before_decode(tmp_path: Path) -> None:
    photo = tmp_path / "too-large.jpg"
    with photo.open("wb") as stream:
        stream.truncate(10 * 1024 * 1024 + 1)

    with pytest.raises(ReferencePhotoError, match="PHOTO_SIZE_LIMIT"):
        inspect_reference_photo(photo)


def test_mcp_attaches_photo_as_project_reference_without_changing_scan_assets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    data_dir = tmp_path / "store"
    store = Store(data_dir)
    project_id = "project-" + "1" * 24
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,1,?)",
            (project_id, "Photo reference test", "2026-11-08T00:00:00Z"),
        )
    monkeypatch.setattr(mcp_server, "get_store", lambda: store)
    photo = tmp_path / "rear.jpg"
    _write_jpeg(photo)

    attached = mcp_server.project_add_reference_photo(
        project_id=project_id,
        input_path=str(photo),
        expected_revision=1,
    )
    listed = mcp_server.project_list_reference_photos(project_id=project_id)

    assert attached["status"] == "ATTACHED"
    assert attached["revision"] == 2
    assert attached["media_type"] == "image/jpeg"
    assert listed["reference_photo_count"] == 1
    assert listed["photos"][0]["original_name"] == "rear.jpg"
    assert listed["photos"][0]["width"] == 16
    assert listed["photos"][0]["height"] == 12
    duplicate = mcp_server.project_add_reference_photo(
        project_id=project_id,
        input_path=str(photo),
        expected_revision=1,
    )
    assert duplicate["status"] == "ALREADY_ATTACHED"
    assert duplicate["revision"] == 2
    with store.connect() as connection:
        assert connection.execute(
            "SELECT COUNT(*) FROM assets WHERE project_id=?", (project_id,)
        ).fetchone()[0] == 0


def test_mcp_vision_markings_use_hash_verified_photo_without_project_mutation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = Store(tmp_path / "vision-store")
    project_id = "project-" + "6" * 24
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,1,?)",
            (project_id, "Vision marking test", "2026-11-21T00:00:00Z"),
        )
    monkeypatch.setattr(mcp_server, "get_store", lambda: store)
    photo = tmp_path / "flange_M12.jpg"
    _write_jpeg(photo)
    attached = mcp_server.project_add_reference_photo(
        project_id=project_id, input_path=str(photo), expected_revision=1,
    )
    calls = []

    def fake_inspect(
        image: bytes, *, image_name: str, model_id: str
    ) -> dict[str, object]:
        calls.append((image, image_name, model_id))
        return {
            "status": "REVIEW_REQUIRED",
            "method": "local_vision_model",
            "requires_human_confirmation": True,
            "markings": {"threads": ["M8"]},
        }

    monkeypatch.setattr(
        "scan2cad_recovery.visual_marking_inspector.inspect_visual_markings", fake_inspect
    )

    result = mcp_server.project_inspect_reference_photo_markings(
        project_id=project_id, photo_id=attached["photo_id"],
    )

    assert calls == [(photo.read_bytes(), photo.name, "minicpm-v-8b-vision-local")]
    assert result["photo_sha256"]
    assert result["inspection"]["requires_human_confirmation"] is True
    with store.connect() as connection:
        assert connection.execute(
            "SELECT revision FROM projects WHERE id=?", (project_id,)
        ).fetchone()[0] == 2
        assert connection.execute(
            "SELECT COUNT(*) FROM events WHERE project_id=?", (project_id,)
        ).fetchone()[0] == 1


def test_browser_api_uploads_lists_and_serves_reference_photo_without_scale_calibration(
    tmp_path: Path,
) -> None:
    token = "reference-photo-test-" + "A" * 40
    client = TestClient(create_app(tmp_path / "workspace", token), base_url="http://127.0.0.1")
    headers = {"Authorization": f"Bearer {token}"}
    project = client.post("/api/v1/projects", json={"name": "Photo reference"}, headers=headers).json()
    photo = tmp_path / "front.jpg"
    _write_jpeg(photo)

    uploaded = client.post(
        f"/api/v1/projects/{project['id']}/reference-photos?expected_revision=0&filename=front.jpg",
        content=photo.read_bytes(), headers=headers,
    )
    assert uploaded.status_code == 201, uploaded.text
    assert uploaded.json()["revision"] == 1
    assert uploaded.json()["scale_calibrated"] is False

    listing = client.get(f"/api/v1/projects/{project['id']}/reference-photos", headers=headers).json()
    assert listing["reference_photo_count"] == 1
    fetched = client.get(listing["photos"][0]["url"], headers=headers)
    assert fetched.status_code == 200
    assert fetched.headers["content-type"] == "image/jpeg"
    assert fetched.content == photo.read_bytes()


def test_browser_api_rejects_non_image_even_with_supported_filename(tmp_path: Path) -> None:
    token = "reference-photo-test-" + "B" * 40
    client = TestClient(create_app(tmp_path / "workspace", token), base_url="http://127.0.0.1")
    headers = {"Authorization": f"Bearer {token}"}
    project = client.post("/api/v1/projects", json={"name": "Bad photo"}, headers=headers).json()

    uploaded = client.post(
        f"/api/v1/projects/{project['id']}/reference-photos?expected_revision=0&filename=front.jpg",
        content=b"not an image", headers=headers,
    )
    assert uploaded.status_code == 422
    assert uploaded.json()["detail"]["code"] == "INVALID_IMAGE"


def test_browser_api_photo_retry_is_idempotent_even_with_old_revision(tmp_path: Path) -> None:
    token = "reference-photo-test-" + "C" * 40
    client = TestClient(create_app(tmp_path / "workspace", token), base_url="http://127.0.0.1")
    headers = {"Authorization": f"Bearer {token}"}
    project = client.post("/api/v1/projects", json={"name": "Stale photo"}, headers=headers).json()
    photo = tmp_path / "rear.jpg"
    _write_jpeg(photo)

    uploaded = client.post(
        f"/api/v1/projects/{project['id']}/reference-photos?expected_revision=0&filename=rear.jpg",
        content=photo.read_bytes(), headers=headers,
    )
    assert uploaded.status_code == 201, uploaded.text
    assert uploaded.json()["revision"] == 1
    assert client.post(
        f"/api/v1/projects/{project['id']}/reference-photos?expected_revision=0&filename=rear.jpg",
        content=photo.read_bytes(), headers=headers,
    ).json()["already_attached"] is True


@pytest.mark.parametrize(
    ("extension", "image_format", "mime_type"),
    [("jpg", "JPEG", "image/jpeg"), ("png", "PNG", "image/png"), ("webp", "WEBP", "image/webp")],
)
def test_mcp_reads_only_verified_project_photo_as_image_content(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    extension: str, image_format: str, mime_type: str,
) -> None:
    store = Store(tmp_path / "store")
    project_id = "project-" + "4" * 24
    other_project_id = "project-" + "5" * 24
    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,1,?)",
            (project_id, "MCP image test", "2026-11-09T00:00:00Z"),
        )
        connection.execute(
            "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,1,?)",
            (other_project_id, "Other MCP image test", "2026-11-09T00:00:00Z"),
        )
    monkeypatch.setattr(mcp_server, "get_store", lambda: store)
    photo = tmp_path / f"front.{extension}"
    Image.new("RGB", (16, 12), (24, 48, 72)).save(photo, format=image_format)
    attached = mcp_server.project_add_reference_photo(
        project_id=project_id, input_path=str(photo), expected_revision=1,
    )

    image = mcp_server.project_read_reference_photo(
        project_id=project_id, photo_id=attached["photo_id"],
    )

    assert isinstance(image, MCPImage)
    assert image.data == photo.read_bytes()
    assert image.to_image_content().mimeType == mime_type
    with pytest.raises(ValueError, match="REFERENCE_PHOTO_NOT_FOUND"):
        mcp_server.project_read_reference_photo(
            project_id=other_project_id, photo_id=attached["photo_id"],
        )
    stored_photo = Path(mcp_server.project_list_reference_photos(project_id)["photos"][0]["source_path"])
    stored_photo.write_bytes(b"tampered")
    with pytest.raises(Corrupt, match="REFERENCED_FILE_HASH_MISMATCH"):
        mcp_server.project_read_reference_photo(
            project_id=project_id, photo_id=attached["photo_id"],
        )
