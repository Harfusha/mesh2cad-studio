"""Live PCVR WebSocket integration tests with deterministic synthetic camera frames."""
from __future__ import annotations

import base64
import hashlib
import io

import pytest
from PIL import Image
from starlette.websockets import WebSocketDisconnect

from conftest import PLY
from scan2cad_recovery.quest_capture import CaptureError

pytestmark = pytest.mark.integration

AUTH = {"Authorization": "Bearer " + "T" * 48}


def pose(x=0.0, z=0.0):
    return [1, 0, 0, x, 0, 1, 0, 0, 0, 0, 1, z, 0, 0, 0, 1]


def project(client):
    pid = client.post("/api/v1/projects", json={"name": "Quest realtime"}).json()["id"]
    scan = client.post(
        f"/api/v1/projects/{pid}/upload?expected_revision=0&filename=scan.ply",
        content=PLY.read_bytes(), headers={"Content-Type": "application/octet-stream"},
    )
    assert scan.status_code == 201, scan.text
    return pid, scan.json()["asset_id"]


def start(asset, revision=1):
    return {
        "type": "start", "expected_revision": revision,
        "scan_asset_id": asset, "motion_mode": "OBJECT_POSE_PER_FRAME",
        "timestamp_source": "SENSOR",
    }


def pair(index=0):
    ts = 1_800_000_000_000_000 + index * 100_000
    frames = []
    for eye, x in (("left", 0.0), ("right", 0.06)):
        payload = io.BytesIO()
        Image.new("RGB", (64, 48), color=(index % 256, 20, 35)).save(payload, "JPEG")
        jpeg = payload.getvalue()
        frames.append({
            "file": f"frames/view{index}_{eye}.jpg",
            "eye": eye, "timestamp_us": ts,
            "sha256": hashlib.sha256(jpeg).hexdigest(),
            "camera_to_stage": pose(x, 0.5),
            "object_to_stage": pose(),
            "intrinsics": {
                "fx": 60.0, "fy": 60.0, "cx": 32.0, "cy": 24.0,
                "width": 64, "height": 48,
            },
            "image_base64": base64.b64encode(jpeg).decode("ascii"),
        })
    return {"type": "pair", "frames": frames}


def test_live_capture_returns_feedback_and_finalizes_without_cad_mutation(fixture_client):
    client, _ = fixture_client
    pid, aid = project(client)
    with client.websocket_connect(f"/api/v1/projects/{pid}/quest/live", headers=AUTH) as ws:
        ws.send_json(start(aid))
        assert ws.receive_json()["type"] == "ready"
        for i in range(3):
            ws.send_json(pair(i))
            feedback = ws.receive_json()
            assert feedback["type"] == "feedback"
            assert feedback["status"] == "LIVE_REVIEW_ONLY"
            assert feedback["pair_count"] == i + 1
            assert feedback["next_view"]["coverage_verified"] is False
            assert feedback["stereo_preview"]["certified"] is False
            assert feedback["geometry_changed"] is False
            assert feedback["cad_export_allowed"] is False
        ws.send_json({"type": "finish"})
        ended = ws.receive_json()
        assert ended["type"] == "finished"
        assert ended["revision"] == 2
        assert ended["workflow_id"].startswith("workflow-")
    actual = client.get(
        f"/api/v1/projects/{pid}/quest/captures/{ended['workflow_id']}"
    )
    assert actual.status_code == 200, actual.text
    assert len(actual.json()["camera_frames"]) == 6
    assert client.get(f"/api/v1/projects/{pid}").json()["revision"] == 2
    assert len(client.get(f"/api/v1/projects/{pid}/assets").json()) == 1


def test_live_capture_incremental_flush_and_revision(fixture_client):
    client, _ = fixture_client
    pid, aid = project(client)
    with client.websocket_connect(f"/api/v1/projects/{pid}/quest/live", headers=AUTH) as ws:
        ws.send_json(start(aid))
        assert ws.receive_json()["revision"] == 1
        for i in range(7):
            ws.send_json(pair(i))
            response = ws.receive_json()
            assert response["type"] == "feedback"
            if i == 5:
                assert response["revision"] == 2
                assert response["committed_workflow_id"]
            if i == 6:
                assert response["revision"] == 2
                assert response["committed_workflow_id"] is None
        ws.send_json({"type": "finish"})
        assert ws.receive_json()["revision"] == 3
    assert client.get(f"/api/v1/projects/{pid}").json()["revision"] == 3


def test_live_capture_fails_closed_on_digest_and_timing(fixture_client):
    client, _ = fixture_client
    pid, aid = project(client)
    with client.websocket_connect(f"/api/v1/projects/{pid}/quest/live", headers=AUTH) as ws:
        ws.send_json(start(aid))
        assert ws.receive_json()["type"] == "ready"
        corrupted = pair(0)
        corrupted["frames"][0]["sha256"] = "0" * 64
        ws.send_json(corrupted)
        error = ws.receive_json()
        assert error["type"] == "error"
        assert error["code"] == "QUEST_IMAGE_DIGEST_MISMATCH"
    assert client.get(f"/api/v1/projects/{pid}").json()["revision"] == 1
    with client.websocket_connect(f"/api/v1/projects/{pid}/quest/live", headers=AUTH) as ws:
        ws.send_json(start(aid))
        assert ws.receive_json()["type"] == "ready"
        delayed = pair(0)
        delayed["frames"][1]["timestamp_us"] += 200_000
        ws.send_json(delayed)
        error = ws.receive_json()
        assert error["code"] == "QUEST_STEREO_NOT_SYNCHRONIZED"


def test_live_capture_websocket_rejects_unauthenticated_session(fixture_client):
    client, _ = fixture_client
    pid, _ = project(client)
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(
            f"/api/v1/projects/{pid}/quest/live",
            headers={"Authorization": "Bearer invalid"},
        ) as ws:
            ws.receive_json()


def test_live_capture_prevents_wrong_project_revision(fixture_client):
    client, _ = fixture_client
    pid, aid = project(client)
    with client.websocket_connect(f"/api/v1/projects/{pid}/quest/live", headers=AUTH) as ws:
        ws.send_json(start(aid, revision=0))
        response = ws.receive_json()
        assert response["type"] == "error"
        assert response["code"] == "PROJECT_REVISION_CONFLICT"
    assert client.get(f"/api/v1/projects/{pid}").json()["revision"] == 1
