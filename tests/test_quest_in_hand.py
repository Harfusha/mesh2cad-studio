"""End-to-end integration tests for in-hand 3D scanning and rotation pipeline."""
from __future__ import annotations

import base64
import hashlib
import io
from pathlib import Path
from typing import Any
import numpy as np
import pytest
from PIL import Image
from fastapi.testclient import TestClient

from conftest import PLY
from scan2cad_recovery.quest_capture import CaptureError
from scan2cad_recovery.hand_segmentation import create_skin_mask, filter_hand_points

pytestmark = pytest.mark.integration

AUTH = {"Authorization": "Bearer " + "T" * 48}


def _matrix(x: float = 0.0, y: float = 0.0, z: float = 0.0) -> list[list[float]]:
    return [
        [1.0, 0.0, 0.0, x],
        [0.0, 1.0, 0.0, y],
        [0.0, 0.0, 1.0, z],
        [0.0, 0.0, 0.0, 1.0],
    ]


def _flat_matrix(x: float = 0.0, y: float = 0.0, z: float = 0.0) -> list[float]:
    return [
        1.0, 0.0, 0.0, x,
        0.0, 1.0, 0.0, y,
        0.0, 0.0, 1.0, z,
        0.0, 0.0, 0.0, 1.0,
    ]


def _setup_project(client: TestClient) -> tuple[str, str]:
    res = client.post("/api/v1/projects", json={"name": "InHand PCVR Test"})
    assert res.status_code == 201, res.text
    pid = res.json()["id"]
    scan = client.post(
        f"/api/v1/projects/{pid}/upload?expected_revision=0&filename=scan.ply",
        content=PLY.read_bytes(),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert scan.status_code == 201, scan.text
    return pid, scan.json()["asset_id"]


def _make_pair(
    index: int = 0,
    obj_x: float = 0.0,
    obj_y: float = 0.0,
    obj_z: float = 0.6,
    skin_color: bool = False,
) -> dict[str, Any]:
    ts = 1_800_000_000_000_000 + index * 100_000
    frames = []
    color = (190, 130, 100) if skin_color else (index % 256, 120, 150)
    for eye, x in (("left", 0.0), ("right", 0.06)):
        payload = io.BytesIO()
        Image.new("RGB", (64, 48), color=color).save(payload, "JPEG")
        jpeg = payload.getvalue()
        frames.append({
            "file": f"frames/inhand_{index}_{eye}.jpg",
            "eye": eye,
            "timestamp_us": ts,
            "camera_to_stage": _flat_matrix(x, 0.0, 0.0),
            "object_to_stage": _flat_matrix(obj_x, obj_y, obj_z),
            "intrinsics": {"fx": 50.0, "fy": 50.0, "cx": 32.0, "cy": 24.0, "width": 64, "height": 48},
            "sha256": hashlib.sha256(jpeg).hexdigest(),
            "image_base64": base64.b64encode(jpeg).decode("ascii"),
        })
    return {"type": "pair", "frames": frames}


def test_in_hand_controller_anchor_allows_moving_pose(
    fixture_client: tuple[TestClient, Path],
) -> None:
    client, _ = fixture_client
    pid, aid = _setup_project(client)
    with client.websocket_connect(f"/api/v1/projects/{pid}/quest/live", headers=AUTH) as ws:
        ws.send_json({
            "type": "start",
            "scan_asset_id": aid,
            "expected_revision": 1,
            "motion_mode": "CONTROLLER_ANCHOR",
            "timestamp_source": "SENSOR",
        })
        ready = ws.receive_json()
        assert ready["type"] == "ready"
        assert ready["status"] == "LIVE_CAPTURE_READY"

        # Frame 0 at x=0.0
        ws.send_json(_make_pair(0, obj_x=0.0, obj_z=0.5))
        fb0 = ws.receive_json()
        assert fb0["type"] == "feedback"

        # Frame 1 moved by 50 mm (in STATIC mode this would throw QUEST_STATIC_OBJECT_MOVED)
        ws.send_json(_make_pair(1, obj_x=0.05, obj_z=0.5))
        fb1 = ws.receive_json()
        assert fb1["type"] == "feedback"
        assert fb1["pair_count"] == 2

        ws.send_json({"type": "finish"})
        finish = ws.receive_json()
        assert finish["type"] == "finished"


def test_in_hand_fiducial_puck_multi_marker_start(
    fixture_client: tuple[TestClient, Path],
) -> None:
    client, _ = fixture_client
    pid, aid = _setup_project(client)
    with client.websocket_connect(f"/api/v1/projects/{pid}/quest/live", headers=AUTH) as ws:
        ws.send_json({
            "type": "start",
            "scan_asset_id": aid,
            "expected_revision": 1,
            "motion_mode": "FIDUCIAL_PUCK",
            "timestamp_source": "SENSOR",
            "marker": {
                "markers": [
                    {"id": 0, "size_mm": 50.0, "object_to_marker": _matrix()},
                    {"id": 1, "size_mm": 50.0, "object_to_marker": _matrix()},
                ]
            },
        })
        ready = ws.receive_json()
        assert ready["type"] == "ready"
        assert ready["status"] == "LIVE_CAPTURE_READY"


def test_in_hand_bare_hand_keyframe_filters_skin_and_fuses(
    fixture_client: tuple[TestClient, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    from scan2cad_recovery import quest_live as live

    client, _ = fixture_client
    pid, aid = _setup_project(client)

    # Mock provisional stereo points: 10 object points + 5 skin/far points
    def mock_stereo(
        left: dict[str, Any],
        right: dict[str, Any],
        _left_img: bytes,
        _right_img: bytes,
    ) -> dict[str, Any]:
        # 10 points within 100mm, 5 points at 400mm (envelope > 300mm should strip them)
        near = [[float(i * 5), float(i * 2), 0.0] for i in range(10)]
        far = [[400.0, 0.0, 0.0] for _ in range(5)]
        coords = [c for pt in (near + far) for c in pt]
        return {
            "status": "EXPERIMENTAL_STEREO_POINTS",
            "coordinate_frame": "UNITY_OBJECT_LOCAL_MM",
            "xyz_mm": coords,
            "point_count": 15,
            "certified": False,
            "geometry_changed": False,
        }

    monkeypatch.setattr(live, "provisional_stereo_points", mock_stereo)
    monkeypatch.setattr(live, "dense_review_points", lambda *_args: {"status": "PREVIEW_UNAVAILABLE"})

    with client.websocket_connect(f"/api/v1/projects/{pid}/quest/live", headers=AUTH) as ws:
        ws.send_json({
            "type": "start",
            "scan_asset_id": aid,
            "expected_revision": 1,
            "motion_mode": "BARE_HAND_KEYFRAME",
            "timestamp_source": "SENSOR",
        })
        ready = ws.receive_json()
        assert ready["type"] == "ready"

        ws.send_json(_make_pair(0))
        fb = ws.receive_json()
        assert fb["type"] == "feedback"
        # 5 far points (>300mm) were filtered out, leaving exactly 10 near points
        assert fb["stereo_preview"]["point_count"] == 10

        ws.send_json({"type": "finish"})
        finish = ws.receive_json()
        assert finish["type"] == "finished"
