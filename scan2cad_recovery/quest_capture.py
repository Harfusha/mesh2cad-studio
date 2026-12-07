"""Validated PCVR capture bundles. Camera data is evidence, never metrology or CAD.

Coordinates are Unity left-handed stage metres, converted to part-local view
directions only for *advisory* capture guidance. No scan vertices are changed.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import zipfile
from pathlib import Path
from typing import Any

import numpy as np

from .reference_photos import inspect_reference_photo_bytes, ReferencePhotoError
from .store import Conflict, Store, ident, utc

SCHEMA = "scan2cad.quest.capture.v1"
MAX_ARCHIVE_BYTES = 96 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 96 * 1024 * 1024
MAX_FRAMES = 24
MAX_MANIFEST_BYTES = 256 * 1024
MAX_IMAGE_BYTES = 10 * 1024 * 1024
_FILENAME = re.compile(r"frames/[a-zA-Z0-9_-]{1,60}\.(?:jpg|jpeg|png)\Z")
_SHA = re.compile(r"[0-9a-f]{64}\Z")


class CaptureError(ValueError):
    pass


def _number(v: Any) -> float:
    if isinstance(v, bool) or not isinstance(v, (float, int)) or not math.isfinite(v):
        raise CaptureError("INVALID_CAPTURE_NUMBER")
    return float(v)


def _matrix(raw: Any, name: str) -> np.ndarray:
    """Rigid 4x4 transform. Reject scale/reflection, non-finite and bad bottom row."""
    if isinstance(raw, list) and len(raw) == 16:
        raw = [raw[i : i + 4] for i in range(0, 16, 4)]
    if (
        not isinstance(raw, list)
        or len(raw) != 4
        or any(not isinstance(row, list) or len(row) != 4 for row in raw)
    ):
        raise CaptureError("INVALID_" + name)
    a = np.asarray([[_number(x) for x in row] for row in raw], dtype=np.float64)
    if (
        not np.allclose(a[3], [0, 0, 0, 1], atol=1e-6, rtol=0)
        or not np.allclose(a[:3, :3].T @ a[:3, :3], np.eye(3), atol=2e-3, rtol=0)
        or abs(np.linalg.det(a[:3, :3]) - 1.0) > 2e-3
        or np.max(np.abs(a[:3, 3])) > 1000
    ):
        raise CaptureError("INVALID_" + name)
    return a


def _intrinsics(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise CaptureError("MISSING_CAMERA_INTRINSICS")
    if set(value) != {"fx", "fy", "cx", "cy", "width", "height"}:
        raise CaptureError("INVALID_CAMERA_INTRINSICS")
    width, height = value["width"], value["height"]
    if (
        type(width) is not int
        or type(height) is not int
        or not (16 <= width <= 4096 and 16 <= height <= 4096)
    ):
        raise CaptureError("INVALID_CAMERA_RESOLUTION")
    fx, fy, cx, cy = (_number(value[k]) for k in ("fx", "fy", "cx", "cy"))
    if not (
        1 <= fx <= 20000
        and 1 <= fy <= 20000
        and -width <= cx <= 2 * width
        and -height <= cy <= 2 * height
    ):
        raise CaptureError("INVALID_CAMERA_INTRINSICS")
    return {"fx": fx, "fy": fy, "cx": cx, "cy": cy, "width": width, "height": height}


VALID_MOTION_MODES = (
    "STATIC",
    "MANUAL_KEYFRAME",
    "OBJECT_POSE_PER_FRAME",
    "BARE_HAND_KEYFRAME",
    "FIDUCIAL_PUCK",
    "CONTROLLER_ANCHOR",
)


def validate_manifest(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict) or value.get("schema") != SCHEMA:
        raise CaptureError("INVALID_QUEST_SCHEMA")
    if value.get("stage_frame") != "UNITY_WORLD_METERS":
        raise CaptureError("UNSUPPORTED_STAGE_FRAME")
    if value.get("motion_mode") not in VALID_MOTION_MODES:
        raise CaptureError("UNSUPPORTED_OBJECT_MOTION_MODE")
    if value.get("timestamp_source") not in ("APPLICATION_WALL_CLOCK", "SENSOR"):
        raise CaptureError("UNKNOWN_TIMESTAMP_SOURCE")
    asset = value.get("scan_asset_id")
    if not isinstance(asset, str) or not re.fullmatch(r"asset-[0-9a-f]{24}", asset):
        raise CaptureError("INVALID_SCAN_ASSET_ID")
    frames = value.get("frames")
    if not isinstance(frames, list) or not 2 <= len(frames) <= MAX_FRAMES:
        raise CaptureError("INVALID_FRAME_COUNT")
    seen_names: set[str] = set()
    result = []
    for index, frame in enumerate(frames):
        if not isinstance(frame, dict):
            raise CaptureError("INVALID_CAPTURE_FRAME")
        name = frame.get("file")
        if (
            not isinstance(name, str)
            or _FILENAME.fullmatch(name) is None
            or name in seen_names
        ):
            raise CaptureError("INVALID_CAPTURE_IMAGE_NAME")
        seen_names.add(name)
        eye = frame.get("eye")
        if eye not in ("left", "right"):
            raise CaptureError("INVALID_CAPTURE_EYE")
        ts = frame.get("timestamp_us")
        if type(ts) is not int or not 1_000_000_000_000 <= ts <= 99_999_999_999_999_999:
            raise CaptureError("INVALID_CAPTURE_TIMESTAMP")
        capture_sha = frame.get("sha256")
        if not isinstance(capture_sha, str) or _SHA.fullmatch(capture_sha) is None:
            raise CaptureError("INVALID_CAPTURE_DIGEST")
        camera = _matrix(frame.get("camera_to_stage"), "CAMERA_POSE")
        obj = _matrix(frame.get("object_to_stage"), "OBJECT_POSE")
        calibration = _intrinsics(frame.get("intrinsics"))
        result.append(
            {
                "file": name,
                "eye": eye,
                "timestamp_us": ts,
                "sha256": capture_sha,
                "intrinsics": calibration,
                "camera_to_stage": camera.tolist(),
                "object_to_stage": obj.tolist(),
                "pose_provenance": "APP_PROVIDED_UNVERIFIED",
            }
        )
    # Moving an object requires per-frame object tracking; no method is treated as
    # independently verified just because the capture application asserted it.
    return {
        "schema": SCHEMA,
        "stage_frame": "UNITY_WORLD_METERS",
        "motion_mode": value["motion_mode"],
        "timestamp_source": value["timestamp_source"],
        "scan_asset_id": asset,
        "frames": result,
        "pose_status": "REVIEW_REQUIRED",
    }


def inspect_bundle(
    path: Path,
) -> tuple[dict[str, Any], list[tuple[dict[str, Any], bytes, dict[str, Any]]]]:
    if not path.is_file() or path.stat().st_size > MAX_ARCHIVE_BYTES:
        raise CaptureError("QUEST_ARCHIVE_SIZE_LIMIT")
    try:
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
            names = [item.filename for item in infos]
            if len(names) != len(set(names)) or "manifest.json" not in names:
                raise CaptureError("INVALID_QUEST_ARCHIVE")
            if any(
                info.is_dir()
                or info.flag_bits & 1
                or (info.external_attr >> 16) & 0o170000 == 0o120000
                or info.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED)
                for info in infos
            ):
                raise CaptureError("UNSAFE_QUEST_ARCHIVE_ENTRY")
            if sum(info.file_size for info in infos) > MAX_UNCOMPRESSED_BYTES:
                raise CaptureError("QUEST_UNCOMPRESSED_SIZE_LIMIT")
            manifest_info = archive.getinfo("manifest.json")
            if manifest_info.file_size > MAX_MANIFEST_BYTES:
                raise CaptureError("QUEST_MANIFEST_SIZE_LIMIT")
            manifest = validate_manifest(json.loads(archive.read(manifest_info)))
            if set(names) != {
                "manifest.json",
                *(f["file"] for f in manifest["frames"]),
            }:
                raise CaptureError("QUEST_ARCHIVE_UNEXPECTED_FILES")
            validated = []
            for frame in manifest["frames"]:
                info = archive.getinfo(frame["file"])
                if not 0 < info.file_size <= MAX_IMAGE_BYTES:
                    raise CaptureError("QUEST_IMAGE_SIZE_LIMIT")
                content = archive.read(info)
                if hashlib.sha256(content).hexdigest() != frame["sha256"]:
                    raise CaptureError("QUEST_IMAGE_DIGEST_MISMATCH")
                meta = inspect_reference_photo_bytes(content, frame["file"])
                if (meta["width"], meta["height"]) != (
                    frame["intrinsics"]["width"],
                    frame["intrinsics"]["height"],
                ):
                    raise CaptureError("QUEST_IMAGE_INTRINSICS_MISMATCH")
                validated.append((frame, content, meta))
            return manifest, validated
    except (
        OSError,
        zipfile.BadZipFile,
        zipfile.LargeZipFile,
        UnicodeError,
        json.JSONDecodeError,
        ReferencePhotoError,
    ) as exc:
        raise CaptureError("INVALID_QUEST_ARCHIVE_CONTENT") from exc


def next_view(manifest: dict[str, Any]) -> dict[str, Any]:
    """Maximize angular diversity, not a claim of observed surface coverage."""
    directions = []
    for frame in manifest["frames"]:
        c = np.asarray(frame["camera_to_stage"], dtype=float)
        o = np.asarray(frame["object_to_stage"], dtype=float)
        relative = o[:3, :3].T @ (c[:3, 3] - o[:3, 3])
        norm = np.linalg.norm(relative)
        if norm > 1e-6:
            directions.append(relative / norm)
    if not directions:
        return {"status": "INSUFFICIENT_CAMERA_BASELINE", "coverage_verified": False}
    # Candidates in object local Unity coordinates. Keep the suggestion entirely
    # separate from observed surface evidence and depth-derived measurements.
    angles = [
        (-45, 0),
        (0, 0),
        (45, 0),
        (90, 0),
        (135, 0),
        (180, 0),
        (-135, 0),
        (-90, 0),
        (0, 45),
        (90, 45),
        (180, 45),
        (-90, 45),
        (0, -45),
        (90, -45),
        (180, -45),
        (-90, -45),
    ]
    best: tuple[float, int, int] | None = None
    for yaw, pitch in angles:
        y, p = math.radians(yaw), math.radians(pitch)
        d = np.asarray(
            [math.sin(y) * math.cos(p), math.sin(p), math.cos(y) * math.cos(p)]
        )
        score = min(
            math.degrees(math.acos(float(np.clip(d @ prior, -1, 1))))
            for prior in directions
        )
        if best is None or score > best[0]:
            best = (score, yaw, pitch)
    assert best is not None
    return {
        "status": "VIEW_DIVERSITY_SUGGESTION",
        "yaw_deg": best[1],
        "pitch_deg": best[2],
        "minimum_angular_separation_deg": round(best[0], 2),
        "coverage_verified": False,
        "geometry_changed": False,
        "note": "Move camera or track moving object. No missing surface is certified.",
    }


def import_capture_bundle(
    store: Store,
    project_id: str,
    expected_revision: int,
    path: Path,
    *,
    observed_points_unity_mm: list[float] | None = None,
    adaptive_evidence: dict[str, Any] | None = None,
) -> dict[str, Any]:
    manifest, frames = inspect_bundle(path)
    with store.transaction() as c:
        store.check(c, project_id, expected_revision)
        asset = store.row(c, "assets", manifest["scan_asset_id"], project_id)
        store.verify_checked(project_id, asset["relative_path"], asset["sha256"])
        cal = c.execute(
            "SELECT scale, reference_id FROM calibrations WHERE asset_id=? AND project_id=?",
            (asset["id"], project_id),
        ).fetchone()
        if adaptive_evidence is not None and (
            cal is None
            or cal["scale"] != adaptive_evidence["source_scale"]
            or cal["reference_id"] != adaptive_evidence["calibration_reference"]
        ):
            raise Conflict("QUEST_SUPPLEMENT_CALIBRATION_CHANGED")
        prior = {
            row["sha256"]: row["id"]
            for row in c.execute(
                "SELECT id,sha256 FROM reference_photos WHERE project_id=?",
                (project_id,),
            )
        }
        added = []
        published = []
        linked = []
        workflow_id = ident("workflow")
        try:
            for frame, image, meta in frames:
                digest = frame["sha256"]
                if digest in prior:
                    photo_id = prior[digest]
                else:
                    photo_id = ident("photo")
                    suffix = Path(frame["file"]).suffix.lower().lstrip(".")
                    relative = f"reference_photos/{photo_id}.{suffix}"
                    digest = store.publish(project_id, relative, image)
                    published.append(relative)
                    c.execute(
                        "INSERT INTO reference_photos(id,project_id,relative_path,sha256,original_name,media_type,width,height,created_at) "
                        "VALUES(?,?,?,?,?,?,?,?,?)",
                        (
                            photo_id,
                            project_id,
                            relative,
                            digest,
                            Path(frame["file"]).name,
                            meta["media_type"],
                            meta["width"],
                            meta["height"],
                            utc(),
                        ),
                    )
                    prior[digest] = photo_id
                    added.append(photo_id)
                linked.append({"photo_id": photo_id, **frame})
            provisional_artifact = None
            if observed_points_unity_mm and cal is not None:
                from .quest_observations import provisional_ply

                data, count = provisional_ply(observed_points_unity_mm)
                quest_id = ident("quest")
                artifact_id = ident("artifact")
                relative = f"quest/{quest_id}/observed_points.ply"
                digest = store.publish(project_id, relative, data)
                published.append(relative)
                c.execute(
                    "INSERT INTO artifacts(id,project_id,candidate_id,kind,relative_path,sha256,created_at) "
                    "VALUES(?,?,?,?,?,?,?)",
                    (
                        artifact_id,
                        project_id,
                        quest_id,
                        "QUEST_REVIEW_ONLY_OBSERVATIONS",
                        relative,
                        digest,
                        utc(),
                    ),
                )
                provisional_artifact = {
                    "artifact_id": artifact_id,
                    "sha256": digest,
                    "point_count": count,
                    "source": "UNVERIFIED_STEREO",
                    "status": "REVIEW_ONLY",
                    "url": f"/api/v1/projects/{project_id}/artifacts/{artifact_id}",
                }
            revision = store.bump(c, project_id, expected_revision)
            payload = {
                "schema": SCHEMA,
                "scan_asset_id": asset["id"],
                "scan_sha256": asset["sha256"],
                "scale_calibrated": cal is not None,
                "revision": revision,
                "motion_mode": manifest["motion_mode"],
                "timestamp_source": manifest["timestamp_source"],
                "pose_status": "REVIEW_REQUIRED",
                "geometry_changed": False,
                "camera_frames": linked,
                "next_view": next_view(manifest),
                "provisional_observations": provisional_artifact,
            }
            if adaptive_evidence is not None:
                payload["adaptive_evidence"] = adaptive_evidence
            c.execute(
                "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (
                    workflow_id,
                    project_id,
                    "QUEST_CAPTURE",
                    "REVIEW_REQUIRED",
                    "CAPTURE_REVIEW",
                    json.dumps(payload, sort_keys=True, allow_nan=False),
                    utc(),
                    utc(),
                ),
            )
            store.event(
                c,
                project_id,
                "QUEST_CAPTURE_IMPORTED",
                {
                    "workflow_id": workflow_id,
                    "frame_count": len(linked),
                    "new_photo_count": len(added),
                    "geometry_changed": False,
                },
            )
        except BaseException:
            for relative in published:
                store.path(project_id, relative).unlink(missing_ok=True)
            raise
    return {
        "workflow_id": workflow_id,
        "status": "REVIEW_REQUIRED",
        "revision": revision,
        "frame_count": len(linked),
        "new_photo_count": len(added),
        "scan_asset_id": asset["id"],
        "scale_calibrated": cal is not None,
        "next_view": payload["next_view"],
        "provisional_observations": provisional_artifact,
        "geometry_changed": False,
        "cad_export_allowed": False,
    }


def get_capture(store: Store, project_id: str, workflow_id: str) -> dict[str, Any]:
    with store.connect() as c:
        row = store.row(c, "workflows", workflow_id, project_id)
        if row["type"] != "QUEST_CAPTURE":
            raise KeyError("QUEST_CAPTURE_NOT_FOUND")
        result = json.loads(row["payload"])
        asset = store.row(c, "assets", result["scan_asset_id"], project_id)
        if asset["sha256"] != result["scan_sha256"]:
            raise Conflict("QUEST_SOURCE_SCAN_CHANGED")
        store.verify_checked(project_id, asset["relative_path"], asset["sha256"])
        if result.get("provisional_observations"):
            observed = result["provisional_observations"]
            artifact = c.execute(
                "SELECT sha256,relative_path FROM artifacts WHERE project_id=? AND id=?",
                (project_id, observed["artifact_id"]),
            ).fetchone()
            if artifact is None or artifact["sha256"] != observed["sha256"]:
                raise Conflict("QUEST_PROVISIONAL_OBSERVATIONS_CHANGED")
            store.verify_checked(
                project_id, artifact["relative_path"], artifact["sha256"]
            )
        for frame in result["camera_frames"]:
            photo = c.execute(
                "SELECT sha256,relative_path FROM reference_photos WHERE project_id=? AND id=?",
                (project_id, frame["photo_id"]),
            ).fetchone()
            if photo is None or photo["sha256"] != frame["sha256"]:
                raise Conflict("QUEST_REFERENCE_PHOTO_CHANGED")
            store.verify_checked(project_id, photo["relative_path"], photo["sha256"])
        return {"workflow_id": workflow_id, "status": row["status"], **result}


def accept_provisional_observations(
    store: Store,
    project_id: str,
    workflow_id: str,
    expected_revision: int,
    artifact_sha256: str,
    user_confirmed: bool,
    risk_acknowledged: bool,
) -> dict[str, Any]:
    """Explicitly create a NEW, uncalibrated scan asset from review-only points.

    Does not promote certainty, mutate the source, certify dimensions, or run
    CAD. Downstream multiscan/calibration remains the user's separate choice.
    """
    if user_confirmed is not True or risk_acknowledged is not True:
        raise Conflict("QUEST_REVIEW_CONFIRMATION_AND_RISK_ACK_REQUIRED")
    if not isinstance(artifact_sha256, str) or _SHA.fullmatch(artifact_sha256) is None:
        raise CaptureError("QUEST_ARTIFACT_HASH_REQUIRED")
    with store.transaction() as c:
        store.check(c, project_id, expected_revision)
        workflow = store.row(c, "workflows", workflow_id, project_id)
        if workflow["type"] != "QUEST_CAPTURE":
            raise KeyError("QUEST_CAPTURE_NOT_FOUND")
        payload = json.loads(workflow["payload"])
        if payload.get("accepted_as_asset_id"):
            raise Conflict("QUEST_OBSERVATIONS_ALREADY_IMPORTED")
        observation = payload.get("provisional_observations")
        if (
            not isinstance(observation, dict)
            or observation.get("status") != "REVIEW_ONLY"
            or observation.get("point_count", 0) < 10
            or observation.get("sha256") != artifact_sha256
        ):
            raise Conflict("QUEST_OBSERVATIONS_NOT_READY")
        source = store.row(c, "assets", payload["scan_asset_id"], project_id)
        if source["sha256"] != payload["scan_sha256"]:
            raise Conflict("QUEST_SOURCE_SCAN_CHANGED")
        store.verify_checked(project_id, source["relative_path"], source["sha256"])
        evidence = store.row(c, "artifacts", observation["artifact_id"], project_id)
        if (
            evidence["sha256"] != artifact_sha256
            or evidence["kind"] != "QUEST_REVIEW_ONLY_OBSERVATIONS"
        ):
            raise Conflict("QUEST_OBSERVATION_ARTIFACT_CHANGED")
        raw = store.read_checked(
            project_id, evidence["relative_path"], evidence["sha256"]
        )
        if (
            not raw.startswith(b"ply\nformat ascii 1.0\n")
            or b"comment scan2cad_quest_status REVIEW_ONLY" not in raw[:512]
        ):
            raise Conflict("QUEST_OBSERVATION_HEADER_INVALID")
        asset_id = ident("asset")
        relative = f"raw/{asset_id}.ply"
        digest = store.publish(project_id, relative, raw)
        try:
            c.execute(
                "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) "
                "VALUES(?,?,?,?,?,?,?)",
                (
                    asset_id,
                    project_id,
                    "ply",
                    relative,
                    digest,
                    "Quest-unverified-stereo-observations.ply",
                    utc(),
                ),
            )
            payload["accepted_as_asset_id"] = asset_id
            payload["accepted_revision"] = expected_revision + 1
            c.execute(
                "UPDATE workflows SET payload=?,updated_at=? WHERE id=?",
                (
                    json.dumps(payload, sort_keys=True, allow_nan=False),
                    utc(),
                    workflow_id,
                ),
            )
            revision = store.bump(c, project_id, expected_revision)
            store.event(
                c,
                project_id,
                "QUEST_PROVISIONAL_OBSERVATIONS_IMPORTED",
                {
                    "workflow_id": workflow_id,
                    "new_asset_id": asset_id,
                    "origin_scan_asset_id": source["id"],
                    "source_sha256": source["sha256"],
                    "provisional_sha256": artifact_sha256,
                    "status": "UNCALIBRATED_REQUIRES_NEW_REGISTRATION",
                },
            )
        except BaseException:
            store.path(project_id, relative).unlink(missing_ok=True)
            raise
    return {
        "asset_id": asset_id,
        "revision": revision,
        "source_asset_id": source["id"],
        "source_sha256": source["sha256"],
        "observation_sha256": artifact_sha256,
        "status": "UNCALIBRATED_REQUIRES_NEW_REGISTRATION",
        "geometry_changed": False,
        "original_scan_preserved": True,
        "metrology_certified": False,
        "cad_export_allowed": False,
    }
