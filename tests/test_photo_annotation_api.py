from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image
import pytest
pytestmark = pytest.mark.integration


def _png_bytes() -> bytes:
    image = Image.new("RGB", (80, 60), (20, 40, 60))
    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()


def _project_with_photo(client: Any) -> tuple[str, str, int]:
    project = client.post("/api/v1/projects", json={"name": "Anotace fotky"}).json()
    response = client.post(
        f"/api/v1/projects/{project['id']}/reference-photos?expected_revision=0&filename=reference.png",
        content=_png_bytes(),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert response.status_code == 201, response.text
    return project["id"], response.json()["photo_id"], response.json()["revision"]


def test_photo_annotation_http_roundtrip_is_image_only(
    fixture_client: tuple[Any, Path],
) -> None:
    client, _ = fixture_client
    project_id, photo_id, revision = _project_with_photo(client)
    polygon = [[0.1, 0.1], [0.9, 0.1], [0.8, 0.9], [0.2, 0.85]]

    created = client.post(
        f"/api/v1/projects/{project_id}/reference-photos/{photo_id}/annotations",
        json={"expected_revision": revision, "region_type": "target_part", "polygon": polygon,
              "note": "Svislý díl"},
    )

    assert created.status_code == 201, created.text
    annotation = created.json()
    assert annotation["region_type"] == "target_part"
    assert annotation["coordinate_space"] == "NORMALIZED_IMAGE"
    assert annotation["image_only"] is True
    assert annotation["projection_status"] == "NOT_REGISTERED"
    assert annotation["revision"] == revision + 1
    listed = client.get(
        f"/api/v1/projects/{project_id}/reference-photos/{photo_id}/annotations"
    )
    assert listed.status_code == 200, listed.text
    assert listed.json()["annotations"] == [annotation]


def test_photo_annotation_http_rejects_stale_revision_and_foreign_photo(
    fixture_client: tuple[Any, Path],
) -> None:
    client, _ = fixture_client
    project_id, photo_id, revision = _project_with_photo(client)
    body = {"expected_revision": revision - 1, "region_type": "fixture",
            "polygon": [[0.1, 0.1], [0.9, 0.1], [0.5, 0.9]]}
    stale = client.post(
        f"/api/v1/projects/{project_id}/reference-photos/{photo_id}/annotations", json=body
    )
    assert stale.status_code == 409

    other = client.post("/api/v1/projects", json={"name": "Jiný projekt"}).json()
    foreign = client.post(
        f"/api/v1/projects/{other['id']}/reference-photos/{photo_id}/annotations",
        json={**body, "expected_revision": 0},
    )
    assert foreign.status_code == 404


def test_photo_annotation_http_rejects_invalid_polygon(
    fixture_client: tuple[Any, Path],
) -> None:
    client, _ = fixture_client
    project_id, photo_id, revision = _project_with_photo(client)
    response = client.post(
        f"/api/v1/projects/{project_id}/reference-photos/{photo_id}/annotations",
        json={"expected_revision": revision, "region_type": "target_part",
              "polygon": [[0, 0], [1, 1], [0, 1], [1, 0]]},
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "SELF_INTERSECTING_PHOTO_ANNOTATION_POLYGON"


def test_photo_camera_pose_http_asks_for_ties_without_mutating_project(
    fixture_client: tuple[Any, Path],
) -> None:
    client, _ = fixture_client
    project_id, photo_id, revision = _project_with_photo(client)
    endpoint = f"/api/v1/projects/{project_id}/reference-photos/{photo_id}/camera-pose"

    first = client.post(endpoint, json={"expected_revision": revision})
    second = client.post(endpoint, json={"expected_revision": revision})

    assert first.status_code == 200, first.text
    assert first.json()["status"] == "NEEDS_CORRESPONDENCES"
    assert first.json()["question"]
    assert first.json()["geometry_changed"] is False
    assert second.status_code == 200, second.text
    assert second.json()["status"] == "NEEDS_CORRESPONDENCES"


def test_multiscan_list_is_project_scoped_and_only_exposes_confirmed_workflows(
    fixture_client: tuple[Any, Path],
) -> None:
    client, _ = fixture_client
    project = client.post("/api/v1/projects", json={"name": "Registrace skenů"}).json()
    response = client.get(f"/api/v1/projects/{project['id']}/multiscan")

    assert response.status_code == 200, response.text
    assert response.json() == {"registrations": []}
    foreign = client.get("/api/v1/projects/not-a-project/multiscan")
    assert foreign.status_code == 404
