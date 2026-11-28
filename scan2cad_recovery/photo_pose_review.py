"""Hash-bound explicit camera-pose review workflow.

Reviewing a pose is a project revision change; the next projection is
read-only and must use the exact confirmed revision/source bindings.
No geometry or CAD candidate is mutated by confirmation.
"""

from __future__ import annotations

import hashlib
import json
import math
import re

from .photo_pose import estimate_project_photo_pose
from .store import Conflict, ident, utc


def pose_fingerprint(pose: dict) -> str:
    """Deterministic hash of geometry, correspondence and immutable source bindings.

    Project revision changes only as a consequence of the review transaction;
    it must not change the underlying camera prediction fingerprint.
    """
    canonical = {
        key: val
        for key, val in pose.items()
        if key
        not in {
            "project_revision",
            "pose_review_sha256",
            "user_confirmed",
            "needs_user_confirmation",
            "confirmed_pose_workflow_id",
        }
    }
    return hashlib.sha256(
        json.dumps(
            canonical,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    ).hexdigest()


def estimate_photo_pose_for_review(
    store,
    project_id: str,
    photo_id: str,
    *,
    expected_revision: int,
    asset_id: str | None = None,
    registration_workflow_id: str | None = None,
) -> dict:
    pose = estimate_project_photo_pose(
        store,
        project_id,
        photo_id,
        expected_revision=expected_revision,
        asset_id=asset_id,
        registration_workflow_id=registration_workflow_id,
    )
    if pose.get("status") == "READY_FOR_REVIEW":
        return {**pose, "pose_review_sha256": pose_fingerprint(pose)}
    return pose


def _valid_review_pose(pose: dict) -> bool:
    confidence = pose.get("confidence")
    return (
        pose.get("status") == "READY_FOR_REVIEW"
        and isinstance(confidence, (int, float))
        and not isinstance(confidence, bool)
        and math.isfinite(confidence)
        and confidence >= 0.7
        and pose.get("user_confirmed") is False
        and pose.get("geometry_changed") is False
        and isinstance(pose.get("projection_matrix"), list)
    )


def confirm_photo_pose(
    store,
    project_id: str,
    photo_id: str,
    *,
    expected_revision: int,
    pose_review_sha256: str,
    user_confirmed: bool,
    asset_id: str | None = None,
    registration_workflow_id: str | None = None,
) -> dict:
    if user_confirmed is not True:
        raise Conflict("PHOTO_POSE_USER_CONFIRMATION_REQUIRED")
    if (
        type(expected_revision) is not int
        or expected_revision < 0
        or not isinstance(pose_review_sha256, str)
        or re.fullmatch(r"[0-9a-f]{64}", pose_review_sha256) is None
    ):
        raise ValueError("INVALID_PHOTO_POSE_REVIEW")
    review = estimate_photo_pose_for_review(
        store,
        project_id,
        photo_id,
        expected_revision=expected_revision,
        asset_id=asset_id,
        registration_workflow_id=registration_workflow_id,
    )
    if not _valid_review_pose(review):
        raise Conflict("PHOTO_POSE_NOT_READY_FOR_CONFIRMATION")
    if review["pose_review_sha256"] != pose_review_sha256:
        raise Conflict("PHOTO_POSE_REVIEW_HASH_CHANGED")
    workflow_id = ident("workflow")
    now = utc()
    # Freeze the exact proposal that the user approved. Its projection
    # parameters must never be silently substituted with a re-estimate.
    review_snapshot = {
        key: value for key, value in review.items() if key != "pose_review_sha256"
    }
    if pose_fingerprint(review_snapshot) != pose_review_sha256:
        raise Conflict("PHOTO_POSE_REVIEW_HASH_CHANGED")
    payload = {
        "pose_snapshot": review_snapshot,
        "photo_id": photo_id,
        "photo_sha256": review["photo_sha256"],
        "source_revision": expected_revision,
        "confirmed_revision": expected_revision + 1,
        "asset_id": asset_id,
        "registration_workflow_id": registration_workflow_id,
        "pose_review_sha256": pose_review_sha256,
    }
    with store.transaction() as c:
        store.check(c, project_id, expected_revision)
        # Confirmed only after a successful CAS update. All corresponding
        # source mutations in the application also change project revision.
        result = store.bump(c, project_id, expected_revision)
        c.execute(
            "INSERT INTO workflows(id,project_id,type,status,current_step,payload,created_at,updated_at) "
            "VALUES(?,?,?,?,?,?,?,?)",
            (
                workflow_id,
                project_id,
                "PHOTO_CAMERA_POSE",
                "CONFIRMED",
                "POSE_REVIEW",
                json.dumps(payload, sort_keys=True),
                now,
                now,
            ),
        )
        store.event(
            c,
            project_id,
            "PHOTO_CAMERA_POSE_CONFIRMED",
            {
                "workflow_id": workflow_id,
                "photo_id": photo_id,
                "pose_review_sha256": pose_review_sha256,
            },
        )
    return {
        "status": "PHOTO_POSE_CONFIRMED",
        "workflow_id": workflow_id,
        "project_id": project_id,
        "photo_id": photo_id,
        "revision": result,
        "pose_review_sha256": pose_review_sha256,
        "geometry_changed": False,
        "candidate_created": False,
    }


def confirmed_photo_pose(
    store,
    project_id: str,
    photo_id: str,
    *,
    expected_revision: int,
    confirmed_pose_workflow_id: str,
    asset_id: str | None = None,
    registration_workflow_id: str | None = None,
) -> dict:
    if (
        not isinstance(confirmed_pose_workflow_id, str)
        or not confirmed_pose_workflow_id
    ):
        raise Conflict("PHOTO_POSE_CONFIRMATION_REQUIRED")
    with store.connect() as c:
        store.check(c, project_id, expected_revision)
        entry = c.execute(
            "SELECT type,status,payload FROM workflows WHERE id=? AND project_id=?",
            (confirmed_pose_workflow_id, project_id),
        ).fetchone()
    if (
        entry is None
        or entry["type"] != "PHOTO_CAMERA_POSE"
        or entry["status"] != "CONFIRMED"
    ):
        raise Conflict("PHOTO_POSE_CONFIRMATION_NOT_FOUND")
    try:
        payload = json.loads(entry["payload"])
    except (TypeError, ValueError) as exc:
        raise Conflict("PHOTO_POSE_SNAPSHOT_INVALID") from exc
    if not isinstance(payload, dict):
        raise Conflict("PHOTO_POSE_SNAPSHOT_INVALID")
    if (
        payload.get("photo_id") != photo_id
        or payload.get("confirmed_revision") != expected_revision
        or payload.get("asset_id") != asset_id
        or payload.get("registration_workflow_id") != registration_workflow_id
    ):
        raise Conflict("PHOTO_POSE_CONFIRMATION_STALE")
    snapshot = payload.get("pose_snapshot")
    if (
        not isinstance(snapshot, dict)
        or not _valid_review_pose(snapshot)
        or pose_fingerprint(snapshot) != payload.get("pose_review_sha256")
        or snapshot.get("photo_sha256") != payload.get("photo_sha256")
    ):
        raise Conflict("PHOTO_POSE_SNAPSHOT_INVALID")
    fresh = estimate_photo_pose_for_review(
        store,
        project_id,
        photo_id,
        expected_revision=expected_revision,
        asset_id=asset_id,
        registration_workflow_id=registration_workflow_id,
    )
    if (
        not _valid_review_pose(fresh)
        or fresh.get("pose_review_sha256") != payload.get("pose_review_sha256")
        or fresh.get("photo_sha256") != payload.get("photo_sha256")
    ):
        raise Conflict("PHOTO_POSE_SOURCE_BINDING_CHANGED")
    # Estimation performs CPU work outside the original read transaction.
    # A concurrent writer can advance the revision after estimate rechecked
    # its own inputs but before this function returns an authoritative
    # confirmed pose. Recheck the CAS immediately before returning it.
    with store.connect() as c:
        store.check(c, project_id, expected_revision)
        current = c.execute(
            "SELECT type,status,payload FROM workflows WHERE id=? AND project_id=?",
            (confirmed_pose_workflow_id, project_id),
        ).fetchone()
        if (
            current is None
            or current["type"] != "PHOTO_CAMERA_POSE"
            or current["status"] != "CONFIRMED"
            or current["payload"] != entry["payload"]
        ):
            raise Conflict("PHOTO_POSE_CONFIRMATION_STALE")
    return {
        **snapshot,
        "project_revision": expected_revision,
        "user_confirmed": True,
        "needs_user_confirmation": False,
        "confirmed_pose_workflow_id": confirmed_pose_workflow_id,
    }


def active_photo_pose_confirmation(
    store,
    project_id: str,
    photo_id: str,
    *,
    expected_revision: int,
    asset_id: str | None = None,
    registration_workflow_id: str | None = None,
) -> dict:
    """Recover a previously approved pose only for the exact current revision.

    This permits a browser reload without treating a locally cached workflow ID
    or an old approval as authoritative. Every returned approval is reverified
    against live project/photo/scan/calibration/registration bindings.
    """
    if type(expected_revision) is not int or expected_revision < 0:
        raise ValueError("INVALID_PROJECT_REVISION")
    # When the browser has not selected an asset yet, discover the *recorded*
    # source binding of the only receipt valid at this project revision. A
    # supplied binding is always matched exactly and cannot be substituted.
    autodiscover = asset_id is None and registration_workflow_id is None
    matched_id = None
    matched_asset_id = None
    matched_registration_id = None
    with store.connect() as c:
        store.check(c, project_id, expected_revision)
        cursor = c.execute(
            "SELECT id,payload FROM workflows WHERE project_id=? AND type=? "
            "AND status='CONFIRMED' ORDER BY created_at DESC,id DESC",
            (project_id, "PHOTO_CAMERA_POSE"),
        )
        while matched_id is None:
            rows = cursor.fetchmany(128)
            if not rows:
                break
            for row in rows:
                try:
                    payload = json.loads(row["payload"])
                except (TypeError, ValueError):
                    continue
                if not isinstance(payload, dict):
                    continue
                if (
                    payload.get("photo_id") == photo_id
                    and payload.get("confirmed_revision") == expected_revision
                    and (
                        autodiscover
                        or (
                            payload.get("asset_id") == asset_id
                            and payload.get("registration_workflow_id")
                            == registration_workflow_id
                        )
                    )
                ):
                    matched_id = row["id"]
                    matched_asset_id = payload.get("asset_id")
                    matched_registration_id = payload.get("registration_workflow_id")
                    break
    if matched_id is not None:
        pose = confirmed_photo_pose(
            store,
            project_id,
            photo_id,
            expected_revision=expected_revision,
            confirmed_pose_workflow_id=matched_id,
            asset_id=matched_asset_id,
            registration_workflow_id=matched_registration_id,
        )
        return {
            "status": "PHOTO_POSE_CONFIRMED",
            "workflow_id": matched_id,
            "project_revision": expected_revision,
            "asset_id": matched_asset_id,
            "registration_workflow_id": matched_registration_id,
            "pose": pose,
        }
    return {"status": "NOT_CONFIRMED", "project_revision": expected_revision}
