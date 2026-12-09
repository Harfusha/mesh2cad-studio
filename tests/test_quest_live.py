"""Live PCVR WebSocket integration tests with deterministic synthetic camera frames."""
from __future__ import annotations

import base64
import hashlib
import io
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image
from starlette.websockets import WebSocketDisconnect

from conftest import PLY
from scan2cad_recovery.quest_capture import CaptureError

pytestmark = pytest.mark.integration

AUTH = {"Authorization": "Bearer " + "T" * 48}
FixtureClient = tuple[TestClient, Path]


def pose(x: float = 0.0, z: float = 0.0) -> list[float]:
    return [1, 0, 0, x, 0, 1, 0, 0, 0, 0, 1, z, 0, 0, 0, 1]


def project(client: TestClient) -> tuple[str, str]:
    pid = client.post("/api/v1/projects", json={"name": "Quest realtime"}).json()["id"]
    scan = client.post(
        f"/api/v1/projects/{pid}/upload?expected_revision=0&filename=scan.ply",
        content=PLY.read_bytes(), headers={"Content-Type": "application/octet-stream"},
    )
    assert scan.status_code == 201, scan.text
    return pid, scan.json()["asset_id"]


def start(asset: str, revision: int = 1) -> dict[str, Any]:
    return {
        "type": "start", "expected_revision": revision,
        "scan_asset_id": asset, "motion_mode": "MANUAL_KEYFRAME",
        "timestamp_source": "SENSOR",
    }


def pair(index: int = 0) -> dict[str, Any]:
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


def test_live_capture_returns_feedback_and_finalizes_without_cad_mutation(
    fixture_client: FixtureClient,
) -> None:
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
            assert feedback["rig_quality"]["status"] == "ADVISORY_POSE_PLAUSIBLE"
            assert feedback["rig_quality"]["geometry_verified"] is False
            assert feedback["rig_quality"]["baseline_mm"] == pytest.approx(60.0)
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


def test_live_capture_applies_and_can_remove_region_without_restarting(
    fixture_client: FixtureClient,
) -> None:
    client, _ = fixture_client
    pid, aid = project(client)
    with client.websocket_connect(f"/api/v1/projects/{pid}/quest/live", headers=AUTH) as ws:
        ws.send_json(start(aid))
        assert ws.receive_json()["supports_capture_region"] is True
        region = {"mode": "box", "box_to_stage": pose(z=1.1), "half_size_m": [.1, .1, .1]}
        ws.send_json({**pair(0), "capture_region": region})
        restricted = ws.receive_json()
        assert restricted["status"] == "CAPTURE_REGION_NO_SURFACE"
        assert restricted["pair_count"] == 0
        ws.send_json(pair(1))
        unrestricted = ws.receive_json()
        assert unrestricted["status"] == "LIVE_REVIEW_ONLY"
        assert unrestricted["pair_count"] == 1
        ws.send_json({"type": "finish"})
        assert ws.receive_json()["pair_count"] == 1


def test_live_capture_incremental_flush_and_revision(fixture_client: FixtureClient) -> None:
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


def test_live_capture_fails_closed_on_digest_and_timing(fixture_client: FixtureClient) -> None:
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


def test_live_capture_websocket_rejects_unauthenticated_session(
    fixture_client: FixtureClient,
) -> None:
    client, _ = fixture_client
    pid, _ = project(client)
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(
            f"/api/v1/projects/{pid}/quest/live",
            headers={"Authorization": "Bearer invalid"},
        ) as ws:
            ws.receive_json()


def test_live_capture_prevents_wrong_project_revision(fixture_client: FixtureClient) -> None:
    client, _ = fixture_client
    pid, aid = project(client)
    with client.websocket_connect(f"/api/v1/projects/{pid}/quest/live", headers=AUTH) as ws:
        ws.send_json(start(aid, revision=0))
        response = ws.receive_json()
        assert response["type"] == "error"
        assert response["code"] == "PROJECT_REVISION_CONFLICT"
    assert client.get(f"/api/v1/projects/{pid}").json()["revision"] == 1


def test_quest_source_overlay_reuses_verified_scan_preview(fixture_client: FixtureClient) -> None:
    client, _ = fixture_client
    pid, aid = project(client)
    url = f"/api/v1/projects/{pid}/quest/source-preview?asset_id={aid}&max_points=120"
    missing_scale = client.get(url)
    assert missing_scale.status_code == 200, missing_scale.text
    assert missing_scale.json()["status"] == "SCALE_REQUIRED"
    assert missing_scale.json()["xyz_mm"] == []

    calibration = client.post(
        f"/api/v1/projects/{pid}/calibrate",
        json={"expected_revision": 1, "asset_id": aid,
              "scale_mm_per_source_unit": 1.0,
              "reference_id": "measured-physical-caliper",
              "user_confirmed": True},
    )
    assert calibration.status_code == 200, calibration.text
    overlay = client.get(url)
    assert overlay.status_code == 200, overlay.text
    doc = overlay.json()
    assert doc["status"] == "PREVIEW_ONLY"
    assert doc["units"] == "mm"
    assert doc["metrology_certified"] is False
    assert doc["point_count"] == 120
    assert len(doc["xyz_mm"]) == doc["point_count"] * 3
    # Typical raw PLY sources report open_boundary=None; the Quest
    # overlay must treat that as zero hints, not raise AttributeError.
    assert doc["open_boundary_xyz_mm"] == []
    assert doc["open_boundary_status"] == "POSSIBLE_MESH_OPEN_EDGES_NOT_CONFIRMED_HOLES"
    assert client.get(f"/api/v1/projects/{pid}").json()["revision"] == 2


def test_static_live_mode_refuses_target_motion(fixture_client: FixtureClient) -> None:
    client, _ = fixture_client
    pid, aid = project(client)
    with client.websocket_connect(f"/api/v1/projects/{pid}/quest/live", headers=AUTH) as ws:
        ws.send_json({
            **start(aid), "motion_mode": "STATIC",
        })
        assert ws.receive_json()["type"] == "ready"
        ws.send_json(pair(0))
        assert ws.receive_json()["type"] == "feedback"
        moved = pair(1)
        for frame in moved["frames"]:
            frame["object_to_stage"][3] = 0.08
        ws.send_json(moved)
        feedback = ws.receive_json()
        assert feedback["type"] == "error"
        assert feedback["code"] == "QUEST_STATIC_OBJECT_MOVED"
    # The already validated first pair is recovered by the server's
    # disconnect finalizer. The unexpectedly moved second pair is discarded.
    assert client.get(f"/api/v1/projects/{pid}").json()["revision"] == 2
    sessions = client.get(f"/api/v1/projects/{pid}/workflows").json()
    captures = [x for x in sessions if x["type"] == "QUEST_CAPTURE"]
    assert len(captures) == 1
    assert len(captures[0]["payload"]["camera_frames"]) == 2


def test_live_moving_mode_requires_real_marker_configuration(fixture_client: FixtureClient) -> None:
    client, _ = fixture_client
    pid, aid = project(client)
    with client.websocket_connect(f"/api/v1/projects/{pid}/quest/live", headers=AUTH) as ws:
        ws.send_json({**start(aid, revision=1), "motion_mode": "OBJECT_POSE_PER_FRAME"})
        result = ws.receive_json()
        assert result["type"] == "error"
        assert result["code"] == "QUEST_MOVING_OBJECT_TRACKER_REQUIRED"
    assert client.get(f"/api/v1/projects/{pid}").json()["revision"] == 1


def test_live_disconnect_commits_validated_pending_keyframes(fixture_client: FixtureClient) -> None:
    client, _ = fixture_client
    pid, aid = project(client)
    with client.websocket_connect(f"/api/v1/projects/{pid}/quest/live", headers=AUTH) as ws:
        ws.send_json({**start(aid), "motion_mode": "MANUAL_KEYFRAME"})
        assert ws.receive_json()["type"] == "ready"
        ws.send_json(pair(0))
        feedback = ws.receive_json()
        assert feedback["type"] == "feedback"
        assert feedback["pair_count"] == 1
        # No /finish: the server must publish accepted evidence anyway.
        ws.close()
    current = client.get(f"/api/v1/projects/{pid}").json()
    assert current["revision"] == 2
    workflows = client.get(f"/api/v1/projects/{pid}/workflows").json()
    captured = [x for x in workflows if x["type"] == "QUEST_CAPTURE"]
    assert len(captured) == 1
    assert len(captured[0]["payload"]["camera_frames"]) == 2
    assert captured[0]["status"] == "REVIEW_REQUIRED"


def test_live_capture_rejects_replayed_stereo_frame_but_keeps_prior_evidence(
    fixture_client: FixtureClient,
) -> None:
    client, _ = fixture_client
    pid, aid = project(client)
    with client.websocket_connect(f"/api/v1/projects/{pid}/quest/live", headers=AUTH) as ws:
        ws.send_json(start(aid))
        assert ws.receive_json()["type"] == "ready"
        ws.send_json(pair(0))
        accepted = ws.receive_json()
        assert accepted["type"] == "feedback"
        assert accepted["pair_count"] == 1
        # A disconnected/buggy camera must not be able to report the same
        # sensor timestamp and replay an old image with a new WS message.
        ws.send_json(pair(0))
        rejected = ws.receive_json()
        assert rejected["type"] == "error"
        assert rejected["code"] == "QUEST_STEREO_FRAME_REPLAYED"
    assert client.get(f"/api/v1/projects/{pid}").json()["revision"] == 2
    workflows = client.get(f"/api/v1/projects/{pid}/workflows").json()
    captures = [x for x in workflows if x["type"] == "QUEST_CAPTURE"]
    assert len(captures) == 1
    assert len(captures[0]["payload"]["camera_frames"]) == 2


def test_live_capture_rejects_partial_eye_replay_with_new_other_eye(
    fixture_client: FixtureClient,
) -> None:
    client, _ = fixture_client
    pid, aid = project(client)
    with client.websocket_connect(f"/api/v1/projects/{pid}/quest/live", headers=AUTH) as ws:
        ws.send_json(start(aid))
        assert ws.receive_json()["type"] == "ready"
        ws.send_json(pair(0))
        assert ws.receive_json()["pair_count"] == 1
        reused_left = pair(1)
        old_left_ts = pair(0)["frames"][0]["timestamp_us"]
        reused_left["frames"][0]["timestamp_us"] = old_left_ts
        # Preserve an otherwise synchronized two-eye pair: the test must
        # reach the per-eye replay check, not the earlier 40ms sync check.
        reused_left["frames"][1]["timestamp_us"] = old_left_ts + 3000
        ws.send_json(reused_left)
        error = ws.receive_json()
        assert error["type"] == "error"
        assert error["code"] == "QUEST_STEREO_FRAME_REPLAYED"
    # The first accepted pair remains recoverable; rejected pairs are excluded.
    assert client.get(f"/api/v1/projects/{pid}").json()["revision"] == 2


def test_live_suspect_camera_rig_does_not_emit_stereo_geometry(
    fixture_client: FixtureClient,
) -> None:
    client, _ = fixture_client
    pid, aid = project(client)
    with client.websocket_connect(f"/api/v1/projects/{pid}/quest/live", headers=AUTH) as ws:
        ws.send_json(start(aid))
        assert ws.receive_json()["type"] == "ready"
        bad = pair(0)
        # Metadata says cameras are almost half a metre apart. The pair is
        # still preserved as photo evidence, but may not produce stereo depth.
        bad["frames"][1]["camera_to_stage"][3] = 0.45
        ws.send_json(bad)
        feedback = ws.receive_json()
        assert feedback["type"] == "feedback", feedback
        quality = feedback["rig_quality"]
        assert quality["status"] == "CAMERA_RIG_SUSPECT"
        assert quality["baseline_mm"] == pytest.approx(450.0)
        assert quality["geometry_verified"] is False
        assert feedback["stereo_preview"]["status"] == "PREVIEW_UNAVAILABLE"
        assert feedback["stereo_preview"]["reason"] == "CAMERA_RIG_SUSPECT"
        assert feedback["stereo_preview"]["xyz_mm"] == []
        ws.send_json({"type": "finish"})
        assert ws.receive_json()["type"] == "finished"
    assert client.get(f"/api/v1/projects/{pid}").json()["revision"] == 2


def test_live_session_fuses_review_points_across_incremental_photo_batches(
    fixture_client: FixtureClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The final review cloud includes all accepted keyframes, not last six."""
    import scan2cad_recovery.quest_live as live

    client, _ = fixture_client
    pid, aid = project(client)
    calibration = client.post(
        f"/api/v1/projects/{pid}/calibrate",
        json={
            "expected_revision": 1, "asset_id": aid,
            "scale_mm_per_source_unit": 1.0,
            "reference_id": "independent-caliper-test",
            "user_confirmed": True,
        },
    )
    assert calibration.status_code == 200, calibration.text

    def observed_sparse(
        left: dict[str, Any],
        right: dict[str, Any],
        _left_image: bytes,
        _right_image: bytes,
    ) -> dict[str, Any]:
        i = (left["timestamp_us"] - 1_800_000_000_000_000) // 100_000
        flat = [float(coord) for point in range(10)
                for coord in (i * 30 + point * 3, 0., 0.)]
        return {
            "status": "EXPERIMENTAL_STEREO_POINTS",
            "coordinate_frame": "UNITY_OBJECT_LOCAL_MM",
            "xyz_mm": flat, "point_count": 10,
            "certified": False, "geometry_changed": False,
            "warnings": ["NOT_METROLOGY"],
        }

    monkeypatch.setattr(live, "provisional_stereo_points", observed_sparse)
    monkeypatch.setattr(
        live, "dense_review_points",
        lambda *_args: {"status": "PREVIEW_UNAVAILABLE"},
    )
    with client.websocket_connect(
        f"/api/v1/projects/{pid}/quest/live", headers=AUTH
    ) as ws:
        ws.send_json(start(aid, revision=2))
        assert ws.receive_json()["type"] == "ready"
        first_review = None
        for index in range(7):
            ws.send_json(pair(index))
            feedback = ws.receive_json()
            assert feedback["type"] == "feedback", feedback
            assert feedback["stereo_preview"]["point_count"] == 10
            if index == 5:
                first_review = feedback["provisional_observations"]
                assert feedback["revision"] == 3
                assert first_review["point_count"] == 60
        ws.send_json({"type": "finish"})
        ended = ws.receive_json()
        assert ended["type"] == "finished"
        assert ended["revision"] == 4

    catalog = client.get(
        f"/api/v1/projects/{pid}/quest/workspace/catalog"
    )
    assert catalog.status_code == 200, catalog.text
    observations = catalog.json()["observations"]
    assert len(observations) == 2
    counts = sorted(observation["point_count"] for observation in observations)
    assert counts == [60, 70]
    assert all(observation["accepted"] is False for observation in observations)
    assert client.get(f"/api/v1/projects/{pid}").json()["revision"] == 4


def test_valid_start_accepts_in_hand_modes() -> None:
    from scan2cad_recovery.quest_live import _valid_start
    asset = "asset-0123456789abcdef01234567"
    for mode in ("BARE_HAND_KEYFRAME", "FIDUCIAL_PUCK", "CONTROLLER_ANCHOR"):
        a, rev, m, src = _valid_start({
            "type": "start",
            "scan_asset_id": asset,
            "expected_revision": 1,
            "motion_mode": mode,
            "timestamp_source": "SENSOR"
        })
        assert m == mode


def test_live_capture_rejects_motion_blur(fixture_client: FixtureClient) -> None:
    client, _ = fixture_client
    pid, aid = project(client)
    with client.websocket_connect(f"/api/v1/projects/{pid}/quest/live", headers=AUTH) as ws:
        ws.send_json({
            "type": "start", "expected_revision": 1,
            "scan_asset_id": aid, "motion_mode": "MANUAL_KEYFRAME",
            "timestamp_source": "SENSOR",
            "min_laplacian_variance": 50.0,
        })
        assert ws.receive_json()["type"] == "ready"
        ws.send_json(pair(0))
        feedback = ws.receive_json()
        assert feedback["type"] == "feedback"
        assert feedback["status"] == "BLUR_REJECTED"
        assert feedback["reason"] == "MOTION_BLUR_DETECTED"


def test_adaptive_finish_previews_and_creates_a_supplement_without_touching_source(
    fixture_client: FixtureClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import numpy as np

    from scan2cad_recovery import quest_live as live
    from scan2cad_recovery.importers import load_scan
    from scan2cad_recovery.store import Store

    client, workspace = fixture_client
    pid, aid = project(client)
    reference = "adaptive-physical-reference"
    assert client.post(f"/api/v1/projects/{pid}/calibrate", json={
        "expected_revision": 1, "asset_id": aid, "scale_mm_per_source_unit": 1.0,
        "reference_id": reference, "user_confirmed": True,
    }).status_code == 200
    requested = client.get(
        f"/api/v1/projects/{pid}/quest/source-preview",
        params={"asset_id": aid, "max_points": 12000},
    ).json()
    scan = np.asarray(requested["xyz_mm"]).reshape(-1, 3) * [1, 1, -1]
    border = scan[scan[:, 0] > scan[:, 0].max() - 3]
    extension = np.vstack([border + [step, 0, 0] for step in (4, 7, 10, 13)])
    points = np.vstack([border, extension])[:1500].ravel().tolist()

    one_angle = border[:60].copy()
    one_angle[:, 2] = scan[:, 2].max() + 4

    def stereo(left: dict[str, Any], *_args: Any) -> dict[str, Any]:
        samples = points + one_angle.ravel().tolist() if left["camera_to_stage"][0][3] > .2 else points
        return {
            "status": "EXPERIMENTAL_STEREO_POINTS", "coordinate_frame": "UNITY_OBJECT_LOCAL_MM",
            "xyz_mm": samples, "point_count": len(samples) // 3,
        }

    monkeypatch.setattr(live, "provisional_stereo_points", stereo)
    monkeypatch.setattr(live, "dense_review_points", lambda *args: {})
    with client.websocket_connect(f"/api/v1/projects/{pid}/quest/live", headers=AUTH) as ws:
        ws.send_json({**start(aid, 2), "motion_mode": "STATIC", "adaptive_supplement": True})
        assert ws.receive_json()["adaptive_supplement"] is True
        for index, shift in enumerate((0, .002, .26)):
            message = pair(index)
            for frame in message["frames"]:
                frame["camera_to_stage"][3] += shift
            ws.send_json(message)
            update = ws.receive_json()
            assert update["status"] == ("REPEATED_VIEW" if index == 1 else "VIEW_USED")
            assert update["coverage_overlay"]["single_view_xyz_mm"]
        ws.send_json({"type": "finish"})
        finished = ws.receive_json()
    assert finished["pair_count"] == 2
    assert finished["adaptive"]["supported_points"] >= 10
    workflow = finished["workflow_id"]
    route = f"/api/v1/projects/{pid}/quest/captures/{workflow}"
    saved = client.get(route).json()
    assert len(saved["camera_frames"]) == 4
    digest = saved["provisional_observations"]["sha256"]
    model = client.get(f"/api/v1/projects/{pid}/quest/workspace/models/quest/{workflow}").json()
    assert model["supplement_base_points"] > 0
    assert model["point_count"] > model["supplement_base_points"]
    expected_amber = np.asarray(saved["adaptive_evidence"]["coverage_overlay"]["single_view_xyz_mm"]).reshape(-1, 3)
    assert len(expected_amber) > 0
    assert np.asarray(model["coverage_overlay"]["single_view_xyz_mm"]).reshape(-1, 3) == pytest.approx(
        expected_amber * [1, 1, -1]
    )
    assert model["coverage_overlay"]["coverage_verified"] is False
    assert model["metrology_certified"] is False
    body = {"expected_revision": finished["revision"], "artifact_sha256": digest}
    assert client.post(route + "/supplement", json=body).status_code == 409
    accepted = {"user_confirmed": True, "risk_acknowledged": True}
    result = client.post(route + "/supplement", json={**body, **accepted})
    assert result.status_code == 201, result.text
    result = result.json()
    assert result["added_points"] >= 10
    assert result["original_scan_preserved"] is True and result["cad_export_allowed"] is False
    store = Store(workspace)
    with store.connect() as c:
        original = store.row(c, "assets", aid, pid)
        merged = store.row(c, "assets", result["asset_id"], pid)
        store.verify_checked(pid, original["relative_path"], original["sha256"])
        original_points = load_scan(store.path(pid, original["relative_path"]), original["kind"])
        combined = load_scan(store.path(pid, merged["relative_path"]), "ply")
        assert np.array_equal(combined[:len(original_points)], original_points)
        assert len(combined) == len(original_points) + result["added_points"]
    assert client.post(route + "/supplement", json={
        **body, **accepted, "expected_revision": result["revision"],
    }).status_code == 409
    proposal = client.post(f"/api/v1/projects/{pid}/analyze", json={
        "expected_revision": result["revision"], "asset_id": result["asset_id"],
        "family": "GENERAL_ARBITRARY",
    })
    assert proposal.status_code == 201, proposal.text
    assert proposal.json()["source_asset_id"] == result["asset_id"]
    assert proposal.json()["status"] == "REVIEW_REQUIRED"


def test_markerless_capture_uses_calibrated_source_and_saves_only_tracked_frames(
    fixture_client: FixtureClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import numpy as np

    pytest.importorskip("cv2")
    from scan2cad_recovery import quest_live as live

    client, _ = fixture_client
    pid, aid = project(client)
    endpoint = f"/api/v1/projects/{pid}/quest/live"
    setup = {**start(aid), "motion_mode": "BARE_HAND_KEYFRAME", "track_object_features": True}
    with client.websocket_connect(endpoint, headers=AUTH) as ws:
        ws.send_json(setup)
        assert ws.receive_json()["code"] == "QUEST_MARKERLESS_REFERENCE_REQUIRED"
    calibrated = client.post(
        f"/api/v1/projects/{pid}/calibrate",
        json={"expected_revision": 1, "asset_id": aid, "scale_mm_per_source_unit": 1.0,
              "reference_id": "physical-reference", "user_confirmed": True},
    )
    assert calibrated.status_code == 200, calibrated.text
    reference = client.get(
        f"/api/v1/projects/{pid}/quest/source-preview",
        params={"asset_id": aid, "max_points": 12000},
    ).json()
    rng = np.random.default_rng(42)
    points = np.unique(np.asarray(reference["xyz_mm"]).reshape(-1, 3) * [.001, .001, -.001], axis=0)
    points = points[rng.choice(len(points), 48, replace=False)]
    descriptors = rng.integers(0, 256, (48, 32), dtype=np.uint8)
    rotation = np.array([[.94, 0, np.sqrt(1 - .94**2)], [0, 1, 0], [-np.sqrt(1 - .94**2), 0, .94]])
    offset = np.array([.01, -.02, .03])
    observations = iter((points, None, points @ rotation.T + offset))

    def stereo(*args: Any, stage_features: bool = False) -> dict[str, Any]:
        assert stage_features
        cloud = next(observations)
        if cloud is None:
            return {"status": "PREVIEW_UNAVAILABLE", "reason": "STEREO_INSUFFICIENT_TEXTURE"}
        return {"stage_points": cloud, "descriptors": descriptors, "coordinate_frame": "UNITY_OBJECT_LOCAL_MM"}

    monkeypatch.setattr(live, "provisional_stereo_points", stereo)
    with client.websocket_connect(endpoint, headers=AUTH) as ws:
        ws.send_json({**setup, "expected_revision": 2})
        assert ws.receive_json()["tracks_object_features"] is True
        ws.send_json(pair(0))
        first = ws.receive_json()
        assert first["tracking"]["status"] == "STEREO_FEATURES_TRACKED_REVIEW"
        assert "stage_points" not in first["stereo_preview"]
        ws.send_json(pair(1))
        lost = ws.receive_json()
        assert lost["status"] == "TRACKING_REQUIRED"
        assert lost["pair_count"] == 1
        ws.send_json(pair(2))
        moved = ws.receive_json()
        expected = np.eye(4)
        expected[:3, :3], expected[:3, 3] = rotation, offset
        assert moved["tracking"]["object_to_stage"] == pytest.approx(expected.ravel(), abs=1e-8)
        assert moved["pair_count"] == 2
        ws.send_json({"type": "finish"})
        finished = ws.receive_json()

    result = client.get(f"/api/v1/projects/{pid}/quest/captures/{finished['workflow_id']}").json()
    assert len(result["camera_frames"]) == 4
    assert np.asarray(result["camera_frames"][-1]["object_to_stage"]) == pytest.approx(expected, abs=1e-8)


def test_pose_only_packets_update_rotation_without_saving_camera_frames(
    fixture_client: FixtureClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from scan2cad_recovery import quest_live as live

    client, _ = fixture_client
    pid, aid = project(client)

    def track(
        frames: list[dict[str, Any]],
        blobs: dict[str, bytes],
        marker: dict[str, Any],
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        return frames, {"status": "STEREO_MARKER_TRACKED_REVIEW", "object_to_stage": pose(.1, -.2)}

    monkeypatch.setattr(live, "track_stereo_marker", track)
    with client.websocket_connect(f"/api/v1/projects/{pid}/quest/live", headers=AUTH) as ws:
        ws.send_json({
            **start(aid), "motion_mode": "OBJECT_POSE_PER_FRAME", "pose_updates": True,
            "marker": {"id": 0, "size_mm": 40, "object_to_marker": pose()},
        })
        assert ws.receive_json()["pose_updates"] is True
        ws.send_json({**pair(0), "pose_only": True})
        update = ws.receive_json()
        assert update["status"] == "POSE_UPDATE"
        assert update["tracking"]["object_to_stage"] == pose(.1, -.2)
        assert update["pair_count"] == 0
        ws.send_json({"type": "finish"})
        finish = ws.receive_json()
        assert finish["workflow_id"] is None and finish["revision"] == 1


def test_handheld_fit_keeps_reference_offset_and_rejects_lost_tag(
    fixture_client: FixtureClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import numpy as np

    from scan2cad_recovery import quest_live as live

    client, _ = fixture_client
    pid, aid = project(client)
    first_tag = np.asarray(pose(0.1, 0.3)).reshape(4, 4)
    fitted_part = np.asarray(pose(0.14, 0.37)).reshape(4, 4)
    turned_tag = np.array([[0, 0, 1, 0.2], [0, 1, 0, 0], [-1, 0, 0, 0.3], [0, 0, 0, 1]])
    detections = iter((None, first_tag, turned_tag, None))

    def track(
        frames: list[dict[str, Any]],
        blobs: dict[str, bytes],
        marker: dict[str, Any],
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        detection = next(detections)
        if detection is None:
            return frames, {"status": "TRACKING_LOST"}
        object_pose = detection @ np.asarray(marker["object_to_marker"])
        return [
            {**frame, "object_to_stage": object_pose.tolist()} for frame in frames
        ], {
            "status": "STEREO_MARKER_TRACKED_REVIEW",
            "object_to_stage": object_pose.ravel().tolist(),
            "geometry_verified": False,
        }

    monkeypatch.setattr(live, "track_stereo_marker", track)
    with client.websocket_connect(f"/api/v1/projects/{pid}/quest/live", headers=AUTH) as ws:
        ws.send_json({
            **start(aid), "motion_mode": "OBJECT_POSE_PER_FRAME",
            "fit_marker_to_initial_pose": True,
            "marker": {"id": 0, "size_mm": 40, "object_to_marker": pose()},
        })
        ready = ws.receive_json()
        assert ready["type"] == "ready"
        assert ready["fits_marker_to_initial_pose"] is True
        for index in range(4):
            message = pair(index)
            for frame in message["frames"]:
                frame["object_to_stage"] = fitted_part.ravel().tolist()
            ws.send_json(message)
            feedback = ws.receive_json()
            if index in (0, 3):
                assert feedback["status"] == "TRACKING_REQUIRED"
                assert feedback["pair_count"] == (0 if index == 0 else 2)
            else:
                expected = fitted_part if index == 1 else turned_tag @ np.linalg.solve(first_tag, fitted_part)
                assert feedback["tracking"]["object_to_stage"] == pytest.approx(expected.ravel())
        ws.send_json({"type": "finish"})
        finished = ws.receive_json()

    capture = client.get(f"/api/v1/projects/{pid}/quest/captures/{finished['workflow_id']}").json()
    assert len(capture["camera_frames"]) == 4
    assert np.asarray(capture["camera_frames"][-1]["object_to_stage"]) == pytest.approx(
        turned_tag @ np.linalg.solve(first_tag, fitted_part)
    )


def test_live_capture_hybrid_tracking_fallback(
    fixture_client: FixtureClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    client, _ = fixture_client
    pid, aid = project(client)

    marker_cfg = {
        "id": 0, "size_mm": 50.0, "object_to_marker": [
            [1.0, 0.0, 0.0, 0.0],
            [0.0, 1.0, 0.0, 0.0],
            [0.0, 0.0, 1.0, 0.0],
            [0.0, 0.0, 0.0, 1.0],
        ]
    }

    from scan2cad_recovery import quest_live as live
    call_count = 0

    def mock_track(
        p: list[dict[str, Any]], blobs: dict[str, bytes], m: dict[str, Any]
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return p, {"status": "STEREO_MARKER_TRACKED_REVIEW", "geometry_verified": False}
        else:
            return p, {"status": "MARKER_NOT_DETECTED", "geometry_verified": False}

    monkeypatch.setattr(live, "track_stereo_marker", mock_track)

    with client.websocket_connect(f"/api/v1/projects/{pid}/quest/live", headers=AUTH) as ws:
        ws.send_json({
            "type": "start", "expected_revision": 1,
            "scan_asset_id": aid, "motion_mode": "FIDUCIAL_PUCK",
            "timestamp_source": "SENSOR",
            "marker": marker_cfg,
            "hybrid_tracking": True,
        })
        assert ws.receive_json()["type"] == "ready"

        ws.send_json(pair(0))
        fb1 = ws.receive_json()
        assert fb1["type"] == "feedback"

        ws.send_json(pair(1))
        fb2 = ws.receive_json()
        assert fb2["type"] == "feedback"
        assert fb2["tracking"]["status"] == "HYBRID_FALLBACK_REVIEW"
        assert fb2["tracking"]["marker_lost"] is True


