"""[D] Immutable user-confirmed rigid registration SCAN_CALIBRATED -> PART_LOCAL.

This is NOT automatic alignment, independent scanner calibration, observability,
or evidence that a user-supplied transform is geometrically correct.
"""

from __future__ import annotations
import json
import math
import sqlite3
import numpy as np
from collections.abc import Sequence
from typing import Any
from .store import Conflict, Corrupt, Store


class RegistrationError(ValueError):
    pass


def rigid_matrix(
    rotation_deg: Sequence[int | float], translation_mm: Sequence[int | float]
) -> list[list[float]]:
    if (
        len(rotation_deg) != 3
        or len(translation_mm) != 3
        or any(
            type(v) not in (float, int) or not math.isfinite(v)
            for v in (*rotation_deg, *translation_mm)
        )
    ):
        raise RegistrationError("NONFINITE_FRAME_COORDINATES")
    if any(abs(v) > 360 for v in rotation_deg) or any(
        abs(v) > 100_000 for v in translation_mm
    ):
        raise RegistrationError("FRAME_NUMERIC_LIMIT")
    rx, ry, rz = np.deg2rad(rotation_deg)
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    x = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]])
    y = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]])
    z = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]])
    matrix = np.eye(4)
    matrix[:3, :3] = z @ y @ x
    matrix[:3, 3] = translation_mm
    return matrix.tolist()


def verify_document(
    doc: dict[str, Any], source_sha256: str | None = None, scale: float | None = None
) -> dict[str, Any]:
    try:
        if (
            not isinstance(doc, dict)
            or doc["status"] != "USER_CONFIRMED"
            or doc["source_frame_id"] != "SCAN_CALIBRATED"
            or doc["target_frame_id"] != "PART_LOCAL"
            or doc["method"] != "USER_SPECIFIED_XYZ_EULER_V1"
            or not isinstance(doc["reference_id"], str)
            or len(doc["reference_id"]) < 3
            or not isinstance(doc["registration_id"], str)
            or not isinstance(doc["source_asset_id"], str)
            or not isinstance(doc.get("revision"), int)
            or doc["revision"] < 1
            or doc.get("source") != "USER_DEFINED"
            or doc.get("uncertainty", {}).get("status") != "UNKNOWN"
        ):
            raise RegistrationError("FRAME_DOCUMENT_INVALID")
        original = np.asarray(doc["matrix"], dtype=np.float64)
        expected = np.asarray(rigid_matrix(doc["rotation_deg"], doc["translation_mm"]))
        if (
            original.shape != (4, 4)
            or not np.isfinite(original).all()
            or not np.allclose(original, expected, atol=1e-9, rtol=0)
        ):
            raise RegistrationError("FRAME_MATRIX_MISMATCH")
        if source_sha256 is not None and doc["source_sha256"] != source_sha256:
            raise RegistrationError("FRAME_SOURCE_MISMATCH")
        if scale is not None and (
            not math.isfinite(float(doc["scale_mm_per_source_unit"]))
            or abs(float(doc["scale_mm_per_source_unit"]) - scale) > 1e-10
        ):
            raise RegistrationError("FRAME_SCALE_MISMATCH")
        return doc
    except (KeyError, TypeError, ValueError, OverflowError) as exc:
        raise RegistrationError("FRAME_DOCUMENT_INVALID") from exc


def transform_points(
    points_mm: np.ndarray, doc: dict[str, Any] | None
) -> np.ndarray:
    if doc is None:
        return points_mm
    verify_document(doc)
    matrix = np.asarray(doc["matrix"], dtype=np.float64)
    points = np.asarray(points_mm, dtype=np.float64)
    if points.ndim != 2 or points.shape[1] != 3 or not np.isfinite(points).all():
        raise RegistrationError("INVALID_FRAME_POINTS")
    transformed = points @ matrix[:3, :3].T + matrix[:3, 3]
    if not np.isfinite(transformed).all():
        raise RegistrationError("NONFINITE_FRAME_POINTS")
    return transformed


def registered_document(
    store: Store,
    c: sqlite3.Connection,
    pid: str,
    asset_id: str,
    source_sha256: str,
    scale: float,
) -> tuple[dict[str, Any] | None, str | None]:
    row = c.execute(
        "SELECT * FROM registrations WHERE asset_id=? AND project_id=?", (asset_id, pid)
    ).fetchone()
    if row is None:
        return None, None
    raw = store.read_checked(pid, row["relative_path"], row["sha256"])
    try:
        doc = json.loads(raw)
        verify_document(doc, source_sha256, scale)
        if (
            doc["source_asset_id"] != asset_id
            or doc["registration_id"] != row["id"]
            or doc["reference_id"] != row["reference_id"]
            or doc["scale_mm_per_source_unit"] != row["scale"]
        ):
            raise RegistrationError("FRAME_PROVENANCE_MISMATCH")
        return doc, row["sha256"]
    except (ValueError, TypeError, KeyError, RegistrationError) as exc:
        raise Corrupt("FRAME_REGISTRATION_PROVENANCE_INVALID") from exc


def propose_automatic_frame(points_mm: np.ndarray) -> dict[str, Any]:
    """Deterministic PCA-based automatic frame alignment proposal.

    Computes principal geometric axes and centroid to suggest PART_LOCAL orientation.
    Returns a proposal document that requires explicit user confirmation.
    """
    pts = np.asarray(points_mm, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[1] != 3 or len(pts) < 4:
        raise RegistrationError("INVALID_FRAME_POINTS")
    if not np.isfinite(pts).all():
        raise RegistrationError("NONFINITE_FRAME_POINTS")

    centroid = np.mean(pts, axis=0)
    centered = pts - centroid
    cov = np.cov(centered, rowvar=False)
    eigvals, eigvecs = np.linalg.eigh(cov)

    # Sort eigenvectors by decreasing eigenvalue (major -> normal)
    idx = np.argsort(eigvals)[::-1]
    v_major = eigvecs[:, idx[0]]
    v_minor = eigvecs[:, idx[1]]
    v_normal = np.cross(v_major, v_minor)
    norm = np.linalg.norm(v_normal)
    if norm < 1e-12:
        raise RegistrationError("DEGENERATE_POINT_CLOUD_FRAME")
    v_normal = v_normal / norm

    # Construct orthonormal right-handed rotation matrix R_align
    # mapping principal axes to canonical X, Y, Z
    R_align = np.column_stack([v_major, v_minor, v_normal]).T
    if np.linalg.det(R_align) < 0:
        R_align[2, :] = -R_align[2, :]

    # Extract Euler angles in ZYX convention: R = Rz(rz) * Ry(ry) * Rx(rx)
    # R_align = Rz * Ry * Rx
    sy = -float(R_align[2, 0])
    sy_clamped = max(-1.0, min(1.0, sy))
    ry = math.asin(sy_clamped)
    cos_ry = math.cos(ry)
    if abs(cos_ry) > 1e-6:
        rx = math.atan2(float(R_align[2, 1]), float(R_align[2, 2]))
        rz = math.atan2(float(R_align[1, 0]), float(R_align[0, 0]))
    else:
        rx = math.atan2(-float(R_align[1, 2]), float(R_align[1, 1]))
        rz = 0.0

    rot_deg = [
        float(round(math.degrees(rx), 4)),
        float(round(math.degrees(ry), 4)),
        float(round(math.degrees(rz), 4)),
    ]
    # Translation maps centroid to origin
    t_mm = [float(round(-float(x), 4)) for x in (R_align @ centroid)]

    mat = rigid_matrix(rot_deg, t_mm)
    var_sum = float(np.sum(eigvals)) if np.sum(eigvals) > 0 else 1.0
    explained = [float(round(float(v) / var_sum, 4)) for v in eigvals[idx]]

    return {
        "status": "PROPOSED_PENDING_CONFIRMATION",
        "method": "AUTOMATIC_PCA_PRINCIPAL_AXES_V1",
        "rotation_deg": rot_deg,
        "translation_mm": t_mm,
        "matrix": mat,
        "centroid_mm": [float(round(float(c), 4)) for c in centroid],
        "variance_explained": explained,
        "requires_user_confirmation": True,
        "note": "Initial automatic alignment proposal computed from point distribution. User review and confirmation required.",
    }
