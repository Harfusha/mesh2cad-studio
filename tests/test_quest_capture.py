from __future__ import annotations

import hashlib
import io
import json
import zipfile
from pathlib import Path
from typing import Any, cast

from httpx import Response
import pytest
from PIL import Image
from fastapi.testclient import TestClient

from conftest import PLY
from scan2cad_recovery.quest_capture import (
    CaptureError, inspect_bundle, next_view, validate_manifest,
)

pytestmark = pytest.mark.integration


def _image(color: tuple[int, int, int]) -> bytes:
    stream = io.BytesIO()
    Image.new("RGB", (64, 48), color).save(stream, "JPEG")
    return stream.getvalue()


def _pose(x: float = 0.0, y: float = 0.0, z: float = 0.0) -> list[int | float]:
    return [
        1, 0, 0, x,
        0, 1, 0, y,
        0, 0, 1, z,
        0, 0, 0, 1,
    ]


def _fixture(
    asset: str, *, duplicate: bool = False
) -> tuple[dict[str, Any], dict[str, bytes]]:
    first = _image((10, 20, 30))
    second = first if duplicate else _image((30, 50, 60))
    frames: list[dict[str, Any]] = []
    files: dict[str, bytes] = {}
    for index, (eye, img) in enumerate((("left", first), ("right", second))):
        name = f"frames/view{index}_{eye}.jpg"
        files[name] = img
        frames.append({
            "file": name,
            "eye": eye,
            "timestamp_us": 1_800_000_000_000_000 + index * 3000,
            "sha256": hashlib.sha256(img).hexdigest(),
            "camera_to_stage": _pose(index * 0.06, 0.0, 0.5),
            "object_to_stage": _pose(),
            "intrinsics": {
                "fx": 60.0, "fy": 60.0, "cx": 32.0, "cy": 24.0,
                "width": 64, "height": 48,
            },
        })
    return ({
        "schema": "scan2cad.quest.capture.v1",
        "stage_frame": "UNITY_WORLD_METERS",
        "motion_mode": "OBJECT_POSE_PER_FRAME",
        "timestamp_source": "SENSOR",
        "scan_asset_id": asset,
        "frames": frames,
    }, files)


def _bundle(
    manifest: dict[str, Any],
    files: dict[str, bytes],
    *,
    extra: tuple[str, bytes] | None = None,
) -> bytes:
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w", zipfile.ZIP_DEFLATED) as arc:
        arc.writestr("manifest.json", json.dumps(manifest))
        for path, image in files.items():
            arc.writestr(path, image)
        if extra is not None:
            arc.writestr(extra[0], extra[1])
    return bio.getvalue()


def _project(fixture_client: tuple[TestClient, Path]) -> tuple[TestClient, str, str]:
    client, _ = fixture_client
    project = client.post("/api/v1/projects", json={"name": "Quest test"}).json()
    pid = project["id"]
    uploaded = client.post(
        f"/api/v1/projects/{pid}/upload?expected_revision=0&filename=scan.ply",
        content=PLY.read_bytes(),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert uploaded.status_code == 201, uploaded.text
    return client, pid, uploaded.json()["asset_id"]


def _post(
    client: TestClient, pid: str, content: bytes, revision: int = 1
) -> Response:
    return cast(
        Response,
        client.post(
            f"/api/v1/projects/{pid}/quest/captures?expected_revision={revision}",
            content=content,
            headers={"Content-Type": "application/zip"},
        ),
    )


def test_pcvr_capture_import_persists_original_photos_and_review_only(
    fixture_client: tuple[TestClient, Path],
) -> None:
    client, pid, aid = _project(fixture_client)
    manifest, files = _fixture(aid)
    response = _post(client, pid, _bundle(manifest, files))
    assert response.status_code == 201, response.text
    result = response.json()
    assert result["frame_count"] == 2
    assert result["new_photo_count"] == 2
    assert result["revision"] == 2
    assert result["status"] == "REVIEW_REQUIRED"
    assert result["geometry_changed"] is False
    assert result["cad_export_allowed"] is False
    assert result["next_view"]["coverage_verified"] is False

    read = client.get(
        f"/api/v1/projects/{pid}/quest/captures/{result['workflow_id']}"
    )
    assert read.status_code == 200, read.text
    captured = read.json()
    assert captured["pose_status"] == "REVIEW_REQUIRED"
    assert captured["scan_asset_id"] == aid
    assert captured["camera_frames"][0]["eye"] == "left"
    assert len({f["photo_id"] for f in captured["camera_frames"]}) == 2
    for frame in captured["camera_frames"]:
        pic = client.get(
            f"/api/v1/projects/{pid}/reference-photos/{frame['photo_id']}"
        )
        assert pic.status_code == 200
        assert hashlib.sha256(pic.content).hexdigest() == frame["sha256"]
    assert len(client.get(f"/api/v1/projects/{pid}/assets").json()) == 1


def test_quest_capture_rejects_stale_revision_without_publishing(
    fixture_client: tuple[TestClient, Path],
) -> None:
    client, pid, aid = _project(fixture_client)
    manifest, files = _fixture(aid)
    response = _post(client, pid, _bundle(manifest, files), revision=0)
    assert response.status_code == 409
    assert client.get(
        f"/api/v1/projects/{pid}/reference-photos"
    ).json()["reference_photo_count"] == 0


def test_quest_capture_rejects_image_tampering_and_invalid_archive(
    fixture_client: tuple[TestClient, Path],
) -> None:
    client, pid, aid = _project(fixture_client)
    manifest, files = _fixture(aid)
    manifest["frames"][0]["sha256"] = "f" * 64
    assert _post(client, pid, _bundle(manifest, files)).status_code == 422
    manifest, files = _fixture(aid)
    assert _post(client, pid, _bundle(manifest, files, extra=("../escape", b"x"))).status_code == 422
    assert client.get(f"/api/v1/projects/{pid}").json()["revision"] == 1


def test_quest_capture_requires_real_intrinsics_and_rigid_poses(
    fixture_client: tuple[TestClient, Path],
) -> None:
    _, _, aid = _project(fixture_client)
    manifest, _ = _fixture(aid)
    manifest["frames"][0]["camera_to_stage"][0] = 2
    with pytest.raises(CaptureError, match="INVALID_CAMERA_POSE"):
        validate_manifest(manifest)
    manifest, _ = _fixture(aid)
    manifest["frames"][0]["intrinsics"]["fx"] = float("nan")
    with pytest.raises(CaptureError, match="INVALID_CAPTURE_NUMBER"):
        validate_manifest(manifest)
    manifest, _ = _fixture(aid)
    manifest["frames"][0]["file"] = "../secret.jpg"
    with pytest.raises(CaptureError, match="INVALID_CAPTURE_IMAGE_NAME"):
        validate_manifest(manifest)


def test_pcvr_capture_enforces_auth_and_mime(
    fixture_client: tuple[TestClient, Path],
) -> None:
    client, pid, aid = _project(fixture_client)
    manifest, files = _fixture(aid)
    data = _bundle(manifest, files)
    assert client.post(
        f"/api/v1/projects/{pid}/quest/captures?expected_revision=1",
        content=data, headers={"Content-Type": "text/plain"},
    ).status_code == 415
    # Existing request Origin and bearer checks must still apply.
    assert client.post(
        f"/api/v1/projects/{pid}/quest/captures?expected_revision=1",
        content=data, headers={"Content-Type": "application/zip", "Origin": "http://evil.example"},
    ).status_code == 403


def test_pcvr_duplicate_images_reuse_photo_assets(
    fixture_client: tuple[TestClient, Path],
) -> None:
    client, pid, aid = _project(fixture_client)
    manifest, files = _fixture(aid, duplicate=True)
    response = _post(client, pid, _bundle(manifest, files))
    assert response.status_code == 201, response.text
    assert response.json()["new_photo_count"] == 1


def test_quest_guidance_does_not_claim_real_surface_coverage(
    fixture_client: tuple[TestClient, Path],
) -> None:
    _, _, aid = _project(fixture_client)
    manifest, _ = _fixture(aid)
    hint = next_view(validate_manifest(manifest))
    assert hint["status"] == "VIEW_DIVERSITY_SUGGESTION"
    assert hint["coverage_verified"] is False
    assert hint["geometry_changed"] is False
    assert -180 <= hint["yaw_deg"] <= 180
