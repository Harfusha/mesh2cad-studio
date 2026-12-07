"""Bounded, bearer-authenticated PCVR WebSocket with incremental guidance.

This is a capture and *provisional stereo preview* stream, not automatic
CAD reconstruction. Every persisted batch is a revisioned review-only project
artifact via the existing immutable photo import.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import hmac
import json
import tempfile
import zipfile
from collections.abc import Callable
from typing import Any, TypedDict, cast

import numpy as np
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect

from .quest_capture import (
    CaptureError,
    SCHEMA,
    MAX_IMAGE_BYTES,
    VALID_MOTION_MODES,
    validate_manifest,
    next_view,
    import_capture_bundle,
)
from .quest_stereo_preview import provisional_stereo_points
from .quest_dense_preview import dense_review_points
from .quest_capture_region import CaptureRegion
from .quest_fusion import BoundedReviewFusion
from .quest_marker_tracking import parse_marker_settings, track_stereo_marker
from .quest_object_tracking import QuestObjectTracker
from .quest_adaptive_supplement import AdaptiveSupplement
from .hand_segmentation import filter_hand_points
from .quest_calibration import compute_rigid_auto_snap
from .reference_photos import inspect_reference_photo_bytes, ReferencePhotoError
from .store import Conflict, Corrupt, Store, ident

MAX_LIVE_MESSAGE = 4 * 1024 * 1024
MAX_JPEG_BYTES = 1024 * 1024
FLUSH_AFTER_PAIRS = 6
MAX_SESSION_PAIRS = 240


class _RegionOptions(TypedDict, total=False):
    region: CaptureRegion


def _check_image_sharpness(
    jpeg_bytes: bytes, min_variance: float = 8.0
) -> tuple[bool, float]:
    """Advisory Laplacian variance check to reject motion blur."""
    try:
        import cv2
        from io import BytesIO
        from PIL import Image

        with Image.open(BytesIO(jpeg_bytes)) as im:
            gray = np.asarray(im.convert("L"))
        var = float(cv2.Laplacian(gray, cv2.CV_64F).var())
        return var >= min_variance, var
    except Exception:
        return True, 100.0


def _valid_start(message: dict[str, Any]) -> tuple[str, int, str, str]:
    if message.get("type") != "start":
        raise CaptureError("QUEST_LIVE_START_REQUIRED")
    asset = message.get("scan_asset_id")
    revision = message.get("expected_revision")
    mode = message.get("motion_mode")
    if (
        not isinstance(asset, str)
        or len(asset) != 30
        or not asset.startswith("asset-")
        or any(c not in "0123456789abcdef" for c in asset[6:])
    ):
        raise CaptureError("INVALID_SCAN_ASSET_ID")
    if type(revision) is not int or revision < 0:
        raise CaptureError("INVALID_PROJECT_REVISION")
    if mode not in VALID_MOTION_MODES:
        raise CaptureError("UNSUPPORTED_OBJECT_MOTION_MODE")
    source = message.get("timestamp_source")
    if source not in ("SENSOR", "APPLICATION_WALL_CLOCK"):
        raise CaptureError("UNKNOWN_TIMESTAMP_SOURCE")
    return asset, revision, mode, source


def _validate_pair(
    message: dict[str, Any], asset: str, mode: str, timestamp_source: str
) -> tuple[list[dict[str, Any]], dict[str, bytes]]:
    if (
        message.get("type") != "pair"
        or not isinstance(message.get("frames"), list)
        or len(message["frames"]) != 2
    ):
        raise CaptureError("QUEST_STEREO_PAIR_REQUIRED")
    frames: list[dict[str, Any]] = []
    blobs: dict[str, bytes] = {}
    for frame in message["frames"]:
        if not isinstance(frame, dict):
            raise CaptureError("INVALID_CAPTURE_FRAME")
        encoded = frame.get("image_base64")
        if not isinstance(encoded, str) or len(encoded) > MAX_JPEG_BYTES * 4 // 3 + 8:
            raise CaptureError("QUEST_LIVE_IMAGE_LIMIT")
        try:
            image = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise CaptureError("QUEST_LIVE_IMAGE_INVALID") from exc
        if not 0 < len(image) <= MAX_JPEG_BYTES:
            raise CaptureError("QUEST_LIVE_IMAGE_LIMIT")
        metadata = {k: v for k, v in frame.items() if k != "image_base64"}
        if hashlib.sha256(image).hexdigest() != metadata.get("sha256"):
            raise CaptureError("QUEST_IMAGE_DIGEST_MISMATCH")
        if frame.get("file") in blobs:
            raise CaptureError("INVALID_CAPTURE_IMAGE_NAME")
        blobs[cast(str, frame.get("file"))] = image
        frames.append(metadata)
    if {f.get("eye") for f in frames} != {"left", "right"}:
        raise CaptureError("QUEST_STEREO_EYES_REQUIRED")
    manifest = validate_manifest(
        {
            "schema": SCHEMA,
            "stage_frame": "UNITY_WORLD_METERS",
            "motion_mode": mode,
            "timestamp_source": timestamp_source,
            "scan_asset_id": asset,
            "frames": frames,
        }
    )
    if abs(frames[0]["timestamp_us"] - frames[1]["timestamp_us"]) > 40_000:
        raise CaptureError("QUEST_STEREO_NOT_SYNCHRONIZED")
    for frame in manifest["frames"]:
        image = blobs[frame["file"]]
        try:
            info = inspect_reference_photo_bytes(image, frame["file"])
        except ReferencePhotoError as exc:
            raise CaptureError(str(exc)) from exc
        if (info["width"], info["height"]) != (
            frame["intrinsics"]["width"],
            frame["intrinsics"]["height"],
        ):
            raise CaptureError("QUEST_IMAGE_INTRINSICS_MISMATCH")
    return manifest["frames"], blobs


def _stereo_rig_quality(pair: list[dict[str, Any]]) -> dict[str, Any]:
    """Advisory camera geometry checks from application-supplied poses.

    This is NOT an independent calibration or a proof of usable stereo depth.
    Implausible pairs retain their image evidence, but cannot yield new points.
    """
    views = {frame["eye"]: frame for frame in pair}
    left, right = (
        np.asarray(views[eye]["camera_to_stage"], dtype=np.float64)
        for eye in ("left", "right")
    )
    baseline_mm = float(np.linalg.norm(left[:3, 3] - right[:3, 3]) * 1000)
    relative = left[:3, :3].T @ right[:3, :3]
    orientation_deg = float(
        np.degrees(np.arccos(np.clip((float(np.trace(relative)) - 1) / 2, -1, 1)))
    )
    sync_ms = abs(views["left"]["timestamp_us"] - views["right"]["timestamp_us"]) / 1000
    plausible = 20 <= baseline_mm <= 140 and orientation_deg <= 15 and sync_ms <= 40
    return {
        "status": "ADVISORY_POSE_PLAUSIBLE" if plausible else "CAMERA_RIG_SUSPECT",
        "baseline_mm": round(baseline_mm, 2),
        "relative_orientation_deg": round(orientation_deg, 2),
        "timestamp_difference_ms": round(sync_ms, 3),
        "geometry_verified": False,
    }


def _merge_review_stereo(
    sparse: dict[str, Any], dense: dict[str, Any], *, limit: int = 1800
) -> dict[str, Any]:
    """Merge bounded unverified stereo evidence; never infer a continuous face."""
    if (
        sparse.get("status") != "EXPERIMENTAL_STEREO_POINTS"
        or dense.get("status") != "EXPERIMENTAL_DENSE_STEREO_POINTS"
    ):
        return sparse
    coords = np.asarray(sparse["xyz_mm"] + dense["xyz_mm"], dtype=np.float64)
    if (
        coords.size % 3
        or coords.size > 12000
        or not np.isfinite(coords).all()
        or np.max(np.abs(coords)) > 400
    ):
        return sparse
    points = coords.reshape((-1, 3))
    voxels = np.floor(points / 2).astype(np.int32)
    _, first = np.unique(voxels, axis=0, return_index=True)
    combined = points[np.sort(first)[:limit]]
    return {
        **sparse,
        "xyz_mm": combined.round(3).ravel().tolist(),
        "point_count": len(combined),
        "method": "ORB_FEATURES_AND_RECTIFIED_SGBM_REVIEW_ONLY",
        "dense_eligible_pixels": dense.get("raw_eligible_pixels", 0),
        "dense_review_points": dense.get("point_count", 0),
        "warnings": list(
            dict.fromkeys(
                list(sparse.get("warnings", [])) + list(dense.get("warnings", []))
            )
        ),
        "certified": False,
        "geometry_changed": False,
    }


def _flush(
    store: Store,
    project_id: str,
    revision: int,
    asset: str,
    mode: str,
    timestamp_source: str,
    frames: list[dict[str, Any]],
    blobs: dict[str, bytes],
    points: list[float] | None = None,
    adaptive_evidence: dict[str, Any] | None = None,
) -> dict[str, Any]:
    if not frames:
        return {"revision": revision, "frame_count": 0}
    manifest = {
        "schema": SCHEMA,
        "stage_frame": "UNITY_WORLD_METERS",
        "scan_asset_id": asset,
        "motion_mode": mode,
        "timestamp_source": timestamp_source,
        "frames": frames,
    }
    # Use existing strict ZIP validator, revision CAS, photo hashing and store.
    with tempfile.TemporaryDirectory(prefix="scan2cad-quest-live-") as td:
        path = Path(td) / "capture.zip"
        with zipfile.ZipFile(
            path, mode="w", compression=zipfile.ZIP_DEFLATED
        ) as archive:
            archive.writestr("manifest.json", json.dumps(manifest, allow_nan=False))
            for frame in frames:
                archive.writestr(frame["file"], blobs[frame["file"]])
        return import_capture_bundle(
            store, project_id, revision, path, observed_points_unity_mm=points,
            adaptive_evidence=adaptive_evidence,
        )


def register_quest_live_routes(
    app: FastAPI,
    store: Store,
    auth_token: str,
    source_preview: Callable[..., dict[str, Any]],
) -> None:
    @app.websocket("/api/v1/projects/{pid}/quest/live")
    async def quest_live(websocket: WebSocket, pid: str) -> None:
        # Link Unity runs on the same Windows host as Scan2CAD. Do not expose
        # this endpoint on a LAN interface or authenticate using URL tokens.
        if websocket.url.hostname not in ("localhost", "127.0.0.1", "testserver"):
            await websocket.close(code=1008, reason="HOST_DENIED")
            return
        origin = websocket.headers.get("origin")
        scheme = "https" if websocket.url.scheme == "wss" else "http"
        expected_origin = f"{scheme}://{websocket.headers.get('host', '')}"
        if origin and origin != expected_origin:
            await websocket.close(code=1008, reason="ORIGIN_DENIED")
            return
        auth = websocket.headers.get("authorization", "")
        candidate = auth[7:] if auth.startswith("Bearer ") else ""
        if not hmac.compare_digest(candidate, auth_token):
            await websocket.close(code=1008, reason="UNAUTHORIZED")
            return
        await websocket.accept()
        frames: list[dict[str, Any]] = []
        blobs: dict[str, bytes] = {}
        recent: list[dict[str, Any]] = []
        fusion = BoundedReviewFusion(max_points=25_000, voxel_mm=2.0)
        pair_count = 0
        static_object_pose: np.ndarray | None = None
        last_tracked_object_pose: np.ndarray | None = None
        last_accepted_timestamp_us: dict[str, int] = {"left": 0, "right": 0}
        revision: int | None = None
        asset: str | None = None
        mode: str | None = None
        timestamp_source: str | None = None
        supplement: AdaptiveSupplement | None = None
        supplement_context: dict[str, Any] = {}
        last_batch_id: str | None = None

        def capture_points() -> list[float]:
            return supplement.confirmed_points() if supplement is not None else fusion.snapshot()

        def capture_evidence() -> dict[str, Any] | None:
            if supplement is None:
                return None
            return {
                **supplement_context,
                **supplement.summary(),
                "coverage_overlay": supplement.coverage_overlay(),
            }

        async def receive() -> dict[str, Any]:
            wire = await websocket.receive_text()
            if len(wire) > MAX_LIVE_MESSAGE:
                raise CaptureError("QUEST_LIVE_MESSAGE_LIMIT")
            try:
                value = json.loads(wire)
            except json.JSONDecodeError as exc:
                raise CaptureError("QUEST_LIVE_JSON_INVALID") from exc
            if not isinstance(value, dict):
                raise CaptureError("QUEST_LIVE_JSON_INVALID")
            return value

        try:
            start = await asyncio.wait_for(receive(), timeout=10)
            asset, revision, mode, timestamp_source = _valid_start(start)
            pose_updates = start.get("pose_updates", False)
            if not isinstance(pose_updates, bool):
                raise CaptureError("QUEST_POSE_UPDATES_INVALID")
            min_laplacian_variance = float(start.get("min_laplacian_variance", 0.0))
            hybrid_tracking = bool(start.get("hybrid_tracking", True))
            marker: dict[str, Any] | None = parse_marker_settings(start.get("marker"))
            markerless = start.get("track_object_features", False)
            if type(markerless) is not bool or (markerless and (marker is not None or mode != "BARE_HAND_KEYFRAME")):
                raise CaptureError("QUEST_MARKERLESS_MODE_REQUIRED")
            adaptive = start.get("adaptive_supplement", False)
            if type(adaptive) is not bool or (adaptive and not (markerless or marker is not None or mode == "STATIC")):
                raise CaptureError("QUEST_SUPPLEMENT_REQUIRES_TRACKING_OR_STATIONARY_PART")
            if adaptive:
                hybrid_tracking = False
            fit_pending = start.get("fit_marker_to_initial_pose", False)
            if type(fit_pending) is not bool or (
                fit_pending and (marker is None or "markers" in marker)
            ):
                raise CaptureError("QUEST_MARKER_FIT_REQUIRES_SINGLE_TAG")
            fits_marker_to_initial_pose = fit_pending
            if fit_pending:
                if marker is not None:
                    marker["object_to_marker"] = np.eye(4).tolist()
                # A moving part cannot use its last position when the tag is lost.
                hybrid_tracking = False
            if mode in ("OBJECT_POSE_PER_FRAME", "FIDUCIAL_PUCK") and marker is None:
                raise CaptureError("QUEST_MOVING_OBJECT_TRACKER_REQUIRED")
            if marker is not None and mode not in (
                "OBJECT_POSE_PER_FRAME",
                "FIDUCIAL_PUCK",
            ):
                raise CaptureError("QUEST_MARKER_MOTION_MODE_REQUIRED")
            with store.connect() as c:
                store.check(c, pid, revision)
                source = store.row(c, "assets", asset, pid)
                store.verify_checked(pid, source["relative_path"], source["sha256"])
                if adaptive:
                    calibration = c.execute(
                        "SELECT scale,reference_id FROM calibrations WHERE project_id=? AND asset_id=?", (pid, asset)
                    ).fetchone()
                    if calibration is None or calibration["reference_id"] == "CAD_EXPORT_MM":
                        raise CaptureError("QUEST_SUPPLEMENT_SOURCE_REQUIRED")
                    supplement_context = {
                        "session_id": ident("quest-session"), "source_scale": calibration["scale"],
                        "calibration_reference": calibration["reference_id"],
                    }
            object_tracker: QuestObjectTracker | None = None
            if markerless or adaptive:
                try:
                    reference = await asyncio.to_thread(source_preview, pid, asset, max_points=12000)
                except HTTPException as exc:
                    raise CaptureError("QUEST_MARKERLESS_REFERENCE_REQUIRED") from exc
                if reference.get("status") != "PREVIEW_ONLY" or reference.get("frame_id") != "SCAN_CALIBRATED":
                    raise CaptureError("QUEST_MARKERLESS_REFERENCE_REQUIRED")
                reference_points = np.asarray(reference["xyz_mm"]).reshape(-1, 3) * [0.001, 0.001, -0.001]
                if markerless:
                    object_tracker = QuestObjectTracker(reference_points)
                if adaptive:
                    edges = np.asarray(reference.get("open_boundary_xyz_mm", [])).reshape(-1, 3)
                    supplement = AdaptiveSupplement(reference_points * 1000, open_edges_mm=edges * [1, 1, -1])
                with store.connect() as c:
                    store.check(c, pid, revision)
            await websocket.send_json(
                {
                    "type": "ready",
                    "revision": revision,
                    "status": "LIVE_CAPTURE_READY",
                    "fits_marker_to_initial_pose": fits_marker_to_initial_pose,
                    "tracks_object_features": markerless,
                    "pose_updates": pose_updates and (marker is not None or object_tracker is not None),
                    "supports_capture_region": True,
                    "adaptive_supplement": adaptive,
                    "geometry_changed": False,
                    "cad_export_allowed": False,
                }
            )
            while True:
                message = await asyncio.wait_for(receive(), timeout=60)
                if message.get("type") == "finish":
                    result = await asyncio.to_thread(
                        _flush,
                        store,
                        pid,
                        revision,
                        asset,
                        mode,
                        timestamp_source,
                        frames,
                        blobs,
                        capture_points(),
                        capture_evidence(),
                    )
                    await websocket.send_json(
                        {
                            "type": "finished",
                            "revision": result["revision"],
                            "workflow_id": result.get("workflow_id") or last_batch_id,
                            "pair_count": pair_count,
                            "adaptive": supplement.summary() if supplement is not None else None,
                            "status": "REVIEW_REQUIRED",
                            "geometry_changed": False,
                            "cad_export_allowed": False,
                        }
                    )
                    # Prevent finalizer from duplicating an already-committed
                    # terminal batch when the client closes normally.
                    frames.clear()
                    blobs.clear()
                    # Retain the bounded global cloud across incremental photo
                    # batches, so the latest review artifact includes all views.
                    await websocket.close(code=1000)
                    return
                pose_only = message.get("pose_only", False)
                region = CaptureRegion.parse(message["capture_region"]) if "capture_region" in message else None
                region_options: _RegionOptions = (
                    {"region": region} if region is not None else {}
                )
                if not isinstance(pose_only, bool) or (
                    pose_only and not (pose_updates and (marker is not None or object_tracker is not None))
                ):
                    raise CaptureError("QUEST_POSE_UPDATES_INVALID")
                if not pose_only and pair_count >= MAX_SESSION_PAIRS:
                    raise CaptureError("QUEST_LIVE_SESSION_PAIR_LIMIT")
                pair, pair_blobs = _validate_pair(
                    message, asset, mode, timestamp_source
                )
                for frame in pair:
                    if (
                        frame["timestamp_us"]
                        <= last_accepted_timestamp_us[frame["eye"]]
                    ):
                        raise CaptureError("QUEST_STEREO_FRAME_REPLAYED")
                if not pose_only and min_laplacian_variance > 0.0:
                    left_f = next(f for f in pair if f["eye"] == "left")
                    right_f = next(f for f in pair if f["eye"] == "right")
                    sharp_l, var_l = _check_image_sharpness(
                        pair_blobs[left_f["file"]], min_laplacian_variance
                    )
                    sharp_r, var_r = _check_image_sharpness(
                        pair_blobs[right_f["file"]], min_laplacian_variance
                    )
                    if not (sharp_l and sharp_r):
                        await websocket.send_json(
                            {
                                "type": "feedback",
                                "status": "BLUR_REJECTED",
                                "pair_count": pair_count,
                                "revision": revision,
                                "reason": "MOTION_BLUR_DETECTED",
                                "left_variance": round(var_l, 2),
                                "right_variance": round(var_r, 2),
                                "stereo_preview": {
                                    "status": "PREVIEW_UNAVAILABLE",
                                    "reason": "MOTION_BLUR_DETECTED",
                                    "xyz_mm": [],
                                    "point_count": 0,
                                    "certified": False,
                                },
                                "geometry_changed": False,
                                "cad_export_allowed": False,
                            }
                        )
                        continue
                if mode == "STATIC":
                    current = np.asarray(pair[0]["object_to_stage"], dtype=np.float64)
                    same_pair = np.asarray(pair[1]["object_to_stage"], dtype=np.float64)
                    if (
                        np.linalg.norm(current[:3, 3] - same_pair[:3, 3]) > 0.005
                        or np.max(np.abs(current[:3, :3] - same_pair[:3, :3])) > 0.03
                    ):
                        raise CaptureError("QUEST_STATIC_OBJECT_MOVED")
                    if static_object_pose is None:
                        static_object_pose = current
                    if (
                        np.linalg.norm(current[:3, 3] - static_object_pose[:3, 3])
                        > 0.005
                        or np.max(np.abs(current[:3, :3] - static_object_pose[:3, :3]))
                        > 0.03
                    ):
                        raise CaptureError("QUEST_STATIC_OBJECT_MOVED")
                tracking: dict[str, Any] = {
                    "status": "MANUAL_OR_STATIC_REVIEW",
                    "geometry_verified": False,
                }
                tracked_preview: dict[str, Any] | None = None
                if object_tracker is not None:
                    left = next(f for f in pair if f["eye"] == "left")
                    right = next(f for f in pair if f["eye"] == "right")
                    preview_for_tracking: dict[str, Any] = {
                        "reason": "CAMERA_RIG_SUSPECT"
                    }
                    if _stereo_rig_quality(pair)["status"] != "CAMERA_RIG_SUSPECT":
                        preview_for_tracking = await asyncio.to_thread(
                            provisional_stereo_points, left, right, pair_blobs[left["file"]],
                            pair_blobs[right["file"]], stage_features=True, **region_options,
                        )
                    stage_points = preview_for_tracking.pop("stage_points", None)
                    descriptors = preview_for_tracking.pop("descriptors", None)
                    pixels = preview_for_tracking.pop("pixels", None)
                    gray = preview_for_tracking.pop("gray", None)
                    if stage_points is None:
                        object_tracker.miss()
                        pose = None
                    else:
                        pose = await asyncio.to_thread(
                            object_tracker.observe, stage_points, descriptors, np.asarray(left["object_to_stage"]),
                            pixels=pixels, gray=gray,
                        )
                    if pose is None:
                        tracking = {"status": "TRACKING_LOST", "reason": preview_for_tracking.get("reason", "OBJECT_FEATURES_UNCERTAIN")}
                    else:
                        for frame in pair:
                            frame["object_to_stage"] = pose.tolist()
                        tracking = {
                            "status": "STEREO_FEATURES_TRACKED_REVIEW" if object_tracker.measurement_verified
                            else "STEREO_FEATURES_PREVIEW_ONLY",
                            "object_to_stage": pose.ravel().tolist(),
                            "geometry_verified": False,
                        }
                        if not pose_only and object_tracker.measurement_verified:
                            xyz = object_tracker.review_points(stage_points, pose) * 1000
                            preview_for_tracking.update(
                                status="EXPERIMENTAL_STEREO_POINTS", point_count=len(xyz),
                                xyz_mm=xyz.round(2).ravel().tolist(),
                            )
                    tracked_preview = preview_for_tracking
                if marker is not None:
                    manual_pose = pair[0]["object_to_stage"] if fit_pending else None
                    pair, tracking = await asyncio.to_thread(
                        track_stereo_marker, pair, pair_blobs, marker, **region_options,
                    )
                    if tracking["status"] == "STEREO_MARKER_TRACKED_REVIEW":
                        if fit_pending:
                            if manual_pose is None:
                                raise CaptureError("QUEST_MARKER_FIT_REQUIRES_SINGLE_TAG")
                            # The first detection uses identity, so its pose is the tag's.
                            # Keep the manually placed part fixed on that frame.
                            marker = parse_marker_settings({
                                **marker,
                                "object_to_marker": np.linalg.solve(
                                    pair[0]["object_to_stage"], manual_pose
                                ).tolist(),
                            })
                            for frame in pair:
                                frame["object_to_stage"] = manual_pose
                            tracking["object_to_stage"] = np.asarray(manual_pose).ravel().tolist()
                            fit_pending = False
                        last_tracked_object_pose = np.asarray(
                            pair[0]["object_to_stage"], dtype=np.float64
                        )
                    else:
                        if hybrid_tracking and region is None and not pose_updates and last_tracked_object_pose is not None:
                            pair[0]["object_to_stage"] = (
                                last_tracked_object_pose.tolist()
                            )
                            pair[1]["object_to_stage"] = (
                                last_tracked_object_pose.tolist()
                            )
                            tracking = {
                                "status": "HYBRID_FALLBACK_REVIEW",
                                "method": "PRIOR_POSE_ODOMETRY",
                                "marker_lost": True,
                                "geometry_verified": False,
                            }
                if pose_only or tracking["status"] == "STEREO_FEATURES_PREVIEW_ONLY":
                    for frame in pair:
                        last_accepted_timestamp_us[frame["eye"]] = frame["timestamp_us"]
                    await websocket.send_json({
                        "type": "feedback", "status": "POSE_UPDATE", "tracking": tracking,
                        "revision": revision, "pair_count": pair_count,
                        "geometry_changed": False, "cad_export_allowed": False,
                    })
                    continue
                if (marker is not None or object_tracker is not None) and tracking["status"] not in (
                    "STEREO_MARKER_TRACKED_REVIEW", "HYBRID_FALLBACK_REVIEW", "STEREO_FEATURES_TRACKED_REVIEW",
                ):
                    await websocket.send_json(
                        {
                            "type": "feedback",
                            "status": "TRACKING_REQUIRED",
                            "pair_count": pair_count,
                            "revision": revision,
                            "tracking": tracking,
                            "stereo_preview": {
                                "status": "PREVIEW_UNAVAILABLE",
                                "xyz_mm": [],
                                "point_count": 0,
                                "certified": False,
                            },
                            "geometry_changed": False,
                            "cad_export_allowed": False,
                        }
                    )
                    continue
                for frame in pair:
                    last_accepted_timestamp_us[frame["eye"]] = frame["timestamp_us"]
                rig_quality = _stereo_rig_quality(pair)
                left = next(f for f in pair if f["eye"] == "left")
                right = next(f for f in pair if f["eye"] == "right")
                # CPU-only optional preview, executed off the WebSocket event loop.
                preview: dict[str, Any]
                if rig_quality["status"] == "CAMERA_RIG_SUSPECT":
                    preview = {
                        "status": "PREVIEW_UNAVAILABLE",
                        "reason": "CAMERA_RIG_SUSPECT",
                        "xyz_mm": [],
                        "point_count": 0,
                        "certified": False,
                    }
                elif tracked_preview is not None:
                    preview = tracked_preview
                else:
                    preview = await asyncio.to_thread(
                        provisional_stereo_points,
                        left,
                        right,
                        pair_blobs[left["file"]],
                        pair_blobs[right["file"]],
                        **region_options,
                    )
                if preview.get("status") == "EXPERIMENTAL_STEREO_POINTS" and (
                    (supplement is None and object_tracker is None)
                    or (supplement is not None and supplement.new_angle(left))
                ):
                    # Sparse epipolar matches are a prerequisite for attempting
                    # dense rectified disparity. No new points when pose/texture
                    # verification failed; dense output is review-only.
                    dense = await asyncio.to_thread(
                        dense_review_points,
                        left,
                        right,
                        pair_blobs[left["file"]],
                        pair_blobs[right["file"]],
                        **region_options,
                    )
                    preview = _merge_review_stereo(preview, dense)
                    if supplement is None and mode == "BARE_HAND_KEYFRAME" and preview.get("xyz_mm"):
                        pts = np.asarray(preview["xyz_mm"]).reshape(-1, 3)
                        clean_pts, _ = filter_hand_points(pts, envelope_radius_mm=300.0)
                        prior = fusion.snapshot()
                        if len(prior) >= 20 and len(clean_pts) >= 20:
                            snap = compute_rigid_auto_snap(clean_pts, np.asarray(prior), local_only=True)
                            if snap.get("status") == "AUTO_SNAP_CONVERGED":
                                transform = np.asarray(snap["transform_matrix"]).reshape(4, 4)
                                rotation, offset = transform[:3, :3], transform[:3, 3]
                                center_shift = (rotation - np.eye(3)) @ np.mean(clean_pts, axis=0) + offset
                                if np.linalg.norm(center_shift) <= 4 and np.trace(rotation) >= 1 + 2 * np.cos(np.deg2rad(5)):
                                    clean_pts = (clean_pts - offset) @ rotation
                                    preview["auto_snap"] = snap
                                else:
                                    preview["alignment"] = "ALIGNMENT_UNCERTAIN"
                            else:
                                preview["alignment"] = "ALIGNMENT_UNCERTAIN"
                        preview["xyz_mm"] = clean_pts.ravel().tolist()
                        preview["point_count"] = len(clean_pts)
                    # Retain a bounded, deterministic sample of all accepted
                    # object-local views. Old photo batches are immutable, and
                    # each new workflow contains an updated cumulative cloud.
                decision = "LIVE_REVIEW_ONLY"
                if region is not None and not preview.get("point_count"):
                    decision = "CAPTURE_REGION_NO_SURFACE"
                elif supplement is not None:
                    decision = supplement.observe(left, preview.get("xyz_mm", []))
                elif preview.get("status") == "EXPERIMENTAL_STEREO_POINTS":
                    fusion.add(preview["xyz_mm"])
                commit = None
                used = decision != "CAPTURE_REGION_NO_SURFACE" and (supplement is None or decision == "VIEW_USED")
                if used:
                    frames.extend(pair)
                    blobs.update(pair_blobs)
                    recent.extend(pair)
                    recent = recent[-24:]
                    pair_count += 1
                guide = supplement.next_view() if supplement is not None else next_view({"frames": recent})
                if used and pair_count % FLUSH_AFTER_PAIRS == 0:
                    commit = await asyncio.to_thread(
                        _flush,
                        store,
                        pid,
                        revision,
                        asset,
                        mode,
                        timestamp_source,
                        frames,
                        blobs,
                        capture_points(),
                        capture_evidence(),
                    )
                    revision = commit["revision"]
                    last_batch_id = commit["workflow_id"]
                    frames.clear()
                    blobs.clear()
                    # Do not reset the session-wide voxel fusion here.
                await websocket.send_json(
                    {
                        "type": "feedback",
                        "status": decision,
                        "pair_count": pair_count,
                        "revision": revision,
                        "next_view": guide,
                        "stereo_preview": preview,
                        "tracking": tracking,
                        "rig_quality": rig_quality,
                        "adaptive": supplement.summary() if supplement is not None else None,
                        "coverage_overlay": supplement.coverage_overlay() if supplement is not None else None,
                        "committed_workflow_id": commit.get("workflow_id")
                        if commit
                        else None,
                        "provisional_observations": commit.get(
                            "provisional_observations"
                        )
                        if commit
                        else None,
                        "geometry_changed": False,
                        "cad_export_allowed": False,
                    }
                )
        except WebSocketDisconnect:
            # The finalizer persists any accepted but unflushed stereo pairs.
            return
        except (
            CaptureError,
            Conflict,
            Corrupt,
            KeyError,
            ValueError,
            asyncio.TimeoutError,
            zipfile.BadZipFile,
            OSError,
        ) as exc:
            # Filesystem failures must not leak a Windows path or traceback
            # into a VR status label. Surface a bounded operational code.
            code = (
                "QUEST_LIVE_TIMEOUT"
                if isinstance(exc, asyncio.TimeoutError)
                else "QUEST_LIVE_STORAGE_FAILURE"
                if isinstance(exc, OSError)
                else str(exc)
            )
            if len(code) > 96:
                code = "QUEST_LIVE_INVALID_DATA"
            try:
                await websocket.send_json(
                    {"type": "error", "code": code, "geometry_changed": False}
                )
                await websocket.close(code=1008)
            except (RuntimeError, OSError):
                pass
        finally:
            # A real-time client can disconnect before the sixth keyframe.
            # Preserve every ACCEPTED pending stereopair as a review-only
            # workflow. Never rebase a revision conflict or force an invalid
            # capture into the user's project.
            if frames and revision is not None and asset and mode and timestamp_source:
                try:
                    _flush(
                        store,
                        pid,
                        revision,
                        asset,
                        mode,
                        timestamp_source,
                        frames,
                        blobs,
                        capture_points(),
                        capture_evidence(),
                    )
                except (
                    CaptureError,
                    Conflict,
                    Corrupt,
                    KeyError,
                    ValueError,
                    OSError,
                    zipfile.BadZipFile,
                ):
                    # No unauthenticated filesystem fallback. A later crash-safe
                    # spool would be needed to recover from disk/DB errors.
                    pass
