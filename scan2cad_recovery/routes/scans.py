from __future__ import annotations

import errno
import json
import re
import sqlite3
import tempfile
from pathlib import Path

from anyio import CapacityLimiter, to_thread
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from starlette.requests import ClientDisconnect

from ..calibration import ReferenceConflict, multi_reference_scale
from ..contracts import Calibrate, ConfirmFrame, MultiCalibrate, SharedScaleCalibration
from ..frame_registration import (
    RegistrationError,
    propose_automatic_frame,
    registered_document,
    rigid_matrix,
)
from ..importers import MAX_BYTES, load_scan, scan_intake_metadata
from ..multiscan_workflow import (
    confirm_multiscan,
    multiscan_adjust,
    multiscan_preview,
    multiscan_status,
    propose_multiscan,
)
from ..scale_metadata import detect_declared_units_file, reference_is_estimated
from ..scale_transfer import SCAN_KINDS, confirmed_scan_scale_source
from ..store import Conflict, Corrupt, ident, utc
from ..upload_guard import (
    UploadRejected,
    validate_scan_media_type,
    validate_scan_signature,
)
from .context import ApiContext


def create_scan_router(context: ApiContext) -> APIRouter:
    router = APIRouter()
    store = context.store
    # Keep resident cloud and octree allocations bounded to one intake per server.
    upload_limiter = CapacityLimiter(1)

    @router.post(
        "/api/v1/projects/{pid}/frame/register",
        status_code=201,
        dependencies=[Depends(context.auth)],
    )
    def register_frame(pid: str, body: ConfirmFrame):
        """Review-only human confirmation of SCAN_CALIBRATED -> PART_LOCAL.

        A frame is immutable per imported asset and has no side effects on RAW.
        Reimport the source if you need a changed registration.
        """
        if body.user_confirmed is not True:
            raise Conflict("FRAME_USER_CONFIRMATION_REQUIRED")
        try:
            matrix = rigid_matrix(body.rotation_deg, body.translation_mm)
        except RegistrationError as exc:
            raise HTTPException(422, detail={"code": str(exc)}) from exc
        with store.transaction() as connection:
            store.check(connection, pid, body.expected_revision)
            asset = store.row(connection, "assets", body.asset_id, pid)
            calibration = connection.execute(
                "SELECT * FROM calibrations WHERE asset_id=? AND project_id=?",
                (body.asset_id, pid),
            ).fetchone()
            if calibration is None:
                raise Conflict("CALIBRATION_REQUIRED")
            store.read_checked(pid, asset["relative_path"], asset["sha256"])
            if connection.execute(
                "SELECT 1 FROM registrations WHERE asset_id=?", (body.asset_id,)
            ).fetchone():
                raise Conflict("FRAME_IMMUTABLE_REIMPORT_REQUIRED")
            registration_id = ident("reg")
            document = {
                "registration_id": registration_id,
                "source_asset_id": body.asset_id,
                "source_sha256": asset["sha256"],
                "source_frame_id": "SCAN_CALIBRATED",
                "target_frame_id": "PART_LOCAL",
                "scale_mm_per_source_unit": float(calibration["scale"]),
                "method": "USER_SPECIFIED_XYZ_EULER_V1",
                "rotation_deg": list(body.rotation_deg),
                "translation_mm": list(body.translation_mm),
                "matrix": matrix,
                "reference_id": body.reference_id,
                "status": "USER_CONFIRMED",
                "revision": body.expected_revision + 1,
                "source": "USER_DEFINED",
                "uncertainty": {
                    "status": "UNKNOWN",
                    "reason": "NO_INDEPENDENT_REGISTRATION",
                },
                "warnings": ["NOT_INDEPENDENTLY_REGISTERED", "NO_OBSERVABILITY_MAP"],
            }
            content = (
                json.dumps(document, sort_keys=True, allow_nan=False) + "\n"
            ).encode("utf-8")
            relative = f"registrations/{registration_id}.json"
            digest = store.publish(pid, relative, content)
            try:
                connection.execute(
                    "INSERT INTO registrations(asset_id,id,project_id,relative_path,sha256,source_sha256,scale,reference_id,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                    (
                        body.asset_id,
                        registration_id,
                        pid,
                        relative,
                        digest,
                        asset["sha256"],
                        float(calibration["scale"]),
                        body.reference_id,
                        utc(),
                    ),
                )
                revision = store.bump(connection, pid, body.expected_revision)
                store.event(
                    connection,
                    pid,
                    "PART_LOCAL_FRAME_USER_CONFIRMED",
                    {
                        "registration_id": registration_id,
                        "asset_id": body.asset_id,
                        "sha256": digest,
                        "reference_id": body.reference_id,
                        "revision": revision,
                    },
                )
            except BaseException:
                store.path(pid, relative).unlink(missing_ok=True)
                raise
        return {**document, "sha256": digest, "revision": revision}

    @router.get(
        "/api/v1/projects/{pid}/frame/{asset_id}", dependencies=[Depends(context.auth)]
    )
    def registration_detail(pid: str, asset_id: str):
        with store.connect() as connection:
            asset = store.row(connection, "assets", asset_id, pid)
            calibration = connection.execute(
                "SELECT scale FROM calibrations WHERE asset_id=? AND project_id=?",
                (asset_id, pid),
            ).fetchone()
            if calibration is None:
                raise Conflict("CALIBRATION_REQUIRED")
            document, digest = registered_document(
                store,
                connection,
                pid,
                asset_id,
                asset["sha256"],
                float(calibration["scale"]),
            )
        return (
            {"status": "NOT_REGISTERED", "asset_id": asset_id}
            if document is None
            else {**document, "sha256": digest}
        )

    @router.post(
        "/api/v1/projects/{pid}/frame/{asset_id}/propose",
        dependencies=[Depends(context.auth)],
    )
    def propose_frame(pid: str, asset_id: str):
        with store.connect() as connection:
            asset = store.row(connection, "assets", asset_id, pid)
            calibration = connection.execute(
                "SELECT scale FROM calibrations WHERE asset_id=? AND project_id=?",
                (asset_id, pid),
            ).fetchone()
            if calibration is None:
                raise Conflict("CALIBRATION_REQUIRED")
            asset_path = store.path(pid, asset["relative_path"])
            scale = float(calibration["scale"])
            kind = asset["kind"]
        points = load_scan(asset_path, kind)
        proposal = propose_automatic_frame(points * scale)
        return {"asset_id": asset_id, "scale": scale, **proposal}

    @router.post(
        "/api/v1/projects/{pid}/multiscan/propose", dependencies=[Depends(context.auth)]
    )
    def multiscan_propose(pid: str, body: dict):
        try:
            return propose_multiscan(
                store,
                pid,
                int(body.get("expected_revision", -1)),
                body.get("asset_ids", []),
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail={"code": str(exc)}) from exc

    @router.get(
        "/api/v1/projects/{pid}/multiscan", dependencies=[Depends(context.auth)]
    )
    def list_confirmed_multiscan(pid: str):
        with store.connect() as connection:
            store.project(connection, pid)
            rows = connection.execute(
                "SELECT id,payload FROM workflows WHERE project_id=? AND type='MULTISCAN_REGISTRATION' AND status='CONFIRMED' ORDER BY updated_at DESC,id",
                (pid,),
            ).fetchall()
        registrations = []
        for row in rows:
            try:
                payload = json.loads(row["payload"])
            except (TypeError, ValueError):
                continue
            asset_ids = payload.get("source_asset_ids", [])
            if (
                not isinstance(asset_ids, list)
                or len(asset_ids) < 2
                or not all(isinstance(item, str) and item for item in asset_ids)
            ):
                continue
            registrations.append(
                {
                    "workflow_id": row["id"],
                    "status": "CONFIRMED",
                    "source_asset_ids": asset_ids,
                }
            )
        return {"registrations": registrations}

    @router.get(
        "/api/v1/projects/{pid}/multiscan/{workflow_id}",
        dependencies=[Depends(context.auth)],
    )
    def multiscan_get(pid: str, workflow_id: str):
        return multiscan_status(store, pid, workflow_id)

    @router.get(
        "/api/v1/projects/{pid}/multiscan/{workflow_id}/preview",
        dependencies=[Depends(context.auth)],
    )
    def multiscan_preview_get(pid: str, workflow_id: str, mode: str = Query("current")):
        try:
            return multiscan_preview(store, pid, workflow_id, mode=mode)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail={"code": str(exc)}) from exc

    @router.post(
        "/api/v1/projects/{pid}/multiscan/{workflow_id}/adjust",
        dependencies=[Depends(context.auth)],
    )
    def multiscan_adjust_post(pid: str, workflow_id: str, body: dict):
        result = multiscan_adjust(
            store,
            pid,
            workflow_id,
            int(body.get("expected_revision", -1)),
            body.get("asset_id"),
            body.get("rotation_delta_deg"),
            body.get("translation_delta"),
            reset_to_proposal=body.get("reset_to_proposal", False),
        )
        if result.get("preview"):
            result["preview_url"] = (
                f"/api/v1/projects/{pid}/multiscan/{workflow_id}/preview"
            )
        return result

    @router.post(
        "/api/v1/projects/{pid}/multiscan/{workflow_id}/confirm",
        dependencies=[Depends(context.auth)],
    )
    def multiscan_confirm(pid: str, workflow_id: str, body: dict):
        result = confirm_multiscan(
            store,
            pid,
            workflow_id,
            int(body.get("expected_revision", -1)),
            body.get("confirmed") is True,
        )
        if result.get("derived_asset_id"):
            result["preview_url"] = (
                f"/api/v1/projects/{pid}/assets/{result['derived_asset_id']}/preview?max_points=5000"
            )
        return result

    @router.post(
        "/api/v1/projects/{pid}/calibrate", dependencies=[Depends(context.auth)]
    )
    def calibrate(pid: str, body: Calibrate):
        if not body.user_confirmed:
            raise Conflict("CALIBRATION_CONFIRMATION_REQUIRED")
        if reference_is_estimated(body.reference_id):
            raise Conflict("APPROXIMATE_REFERENCE_IS_NOT_CALIBRATION")
        with store.transaction() as connection:
            store.check(connection, pid, body.expected_revision)
            asset = store.row(connection, "assets", body.asset_id, pid)
            if str(asset["kind"]).lower() not in SCAN_KINDS:
                raise Conflict("CALIBRATION_SOURCE_NOT_SCAN")
            existing = connection.execute(
                "SELECT 1 FROM calibrations WHERE asset_id=?", (body.asset_id,)
            ).fetchone()
            if existing:
                raise Conflict("CALIBRATION_IMMUTABLE_REIMPORT_REQUIRED")
            evidence = {
                "status": "USER_CONFIRMED",
                "method": "USER_DIRECT_SCALE",
                "scale_mm_per_source_unit": body.scale_mm_per_source_unit,
                "calibration_reference": body.reference_id,
                "source_coordinate_unit": body.source_coordinate_unit,
                "calibration_uncertainty_mm": body.calibration_uncertainty_mm,
                "uncertainty": (
                    {"status": "KNOWN", "absolute_mm": body.calibration_uncertainty_mm}
                    if body.calibration_uncertainty_mm is not None
                    else {"status": "UNKNOWN"}
                ),
                "warnings": ["SINGLE_SCALE_NO_INDEPENDENT_CONSISTENCY_CHECK"],
            }
            connection.execute(
                "INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at,evidence_json) VALUES(?,?,?,?,?,?)",
                (
                    body.asset_id,
                    pid,
                    body.scale_mm_per_source_unit,
                    body.reference_id,
                    utc(),
                    json.dumps(evidence, sort_keys=True, allow_nan=False),
                ),
            )
            revision = store.bump(connection, pid, body.expected_revision)
            store.event(
                connection,
                pid,
                "SCALE_CONFIRMED",
                {
                    "asset_id": body.asset_id,
                    "reference_id": body.reference_id,
                    "scale": body.scale_mm_per_source_unit,
                },
            )
        return {"status": "USER_CONFIRMED", "revision": revision}

    @router.post(
        "/api/v1/projects/{pid}/calibrate/shared", dependencies=[Depends(context.auth)]
    )
    def calibrate_shared_scale(pid: str, body: SharedScaleCalibration):
        if not body.user_confirmed:
            raise Conflict("SHARED_SCALE_CONFIRMATION_REQUIRED")
        if body.source_asset_id in body.target_asset_ids:
            raise Conflict("SHARED_SCALE_SOURCE_MUST_BE_DIFFERENT_ASSET")
        with store.transaction() as connection:
            store.check(connection, pid, body.expected_revision)
            source = connection.execute(
                "SELECT a.id,a.kind,cal.scale,cal.reference_id,cal.evidence_json FROM assets a "
                "JOIN calibrations cal ON cal.asset_id=a.id AND cal.project_id=a.project_id "
                "WHERE a.id=? AND a.project_id=?",
                (body.source_asset_id, pid),
            ).fetchone()
            source_scale = confirmed_scan_scale_source(source)
            if source_scale is None:
                raise Conflict("SHARED_SCALE_SOURCE_NOT_CONFIRMED_SCAN")
            targets = []
            for asset_id in body.target_asset_ids:
                target = store.row(connection, "assets", asset_id, pid)
                if str(target["kind"]).lower() not in SCAN_KINDS:
                    raise Conflict("SHARED_SCALE_TARGET_NOT_SCAN")
                if connection.execute(
                    "SELECT 1 FROM calibrations WHERE asset_id=? AND project_id=?",
                    (asset_id, pid),
                ).fetchone():
                    raise Conflict("CALIBRATION_IMMUTABLE_REIMPORT_REQUIRED")
                targets.append(asset_id)
            scale, reference = source_scale
            evidence = {
                "status": "USER_CONFIRMED",
                "method": body.confirmation_method,
                "scale_mm_per_source_unit": scale,
                "calibration_reference": reference,
                "same_scale_as_asset_id": body.source_asset_id,
                "source_coordinate_unit": "unknown",
                "calibration_uncertainty_mm": None,
                "uncertainty": {"status": "UNKNOWN"},
                "warnings": [
                    "SINGLE_SCALE_NO_INDEPENDENT_CONSISTENCY_CHECK",
                    "SAME_SCALE_USER_CONFIRMED_NO_INDEPENDENT_CONSISTENCY_CHECK",
                ],
            }
            for asset_id in targets:
                connection.execute(
                    "INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at,evidence_json) VALUES(?,?,?,?,?,?)",
                    (
                        asset_id,
                        pid,
                        scale,
                        reference,
                        utc(),
                        json.dumps(evidence, sort_keys=True, allow_nan=False),
                    ),
                )
                store.event(
                    connection,
                    pid,
                    "SCALE_CONFIRMED",
                    {
                        "asset_id": asset_id,
                        "reference_id": reference,
                        "scale": scale,
                        "method": body.confirmation_method,
                        "same_scale_as_asset_id": body.source_asset_id,
                    },
                )
            revision = store.bump(connection, pid, body.expected_revision)
        return {
            "status": "USER_CONFIRMED",
            "revision": revision,
            "scale_mm_per_source_unit": scale,
            "reference_id": reference,
            "method": body.confirmation_method,
            "source_asset_id": body.source_asset_id,
            "target_asset_ids": targets,
        }

    @router.post(
        "/api/v1/projects/{pid}/calibrate/references",
        dependencies=[Depends(context.auth)],
    )
    def calibrate_references(pid: str, body: MultiCalibrate):
        if not body.user_confirmed:
            raise Conflict("CALIBRATION_CONFIRMATION_REQUIRED")
        try:
            report = multi_reference_scale(body.references)
        except ValueError as exc:
            if isinstance(exc, ReferenceConflict):
                raise
            raise HTTPException(422, detail={"code": str(exc)}) from exc
        report["calibration_reference"] = body.reference_id
        report["source_coordinate_unit"] = body.source_coordinate_unit
        with store.transaction() as connection:
            store.check(connection, pid, body.expected_revision)
            store.row(connection, "assets", body.asset_id, pid)
            if connection.execute(
                "SELECT 1 FROM calibrations WHERE asset_id=?", (body.asset_id,)
            ).fetchone():
                raise Conflict("CALIBRATION_IMMUTABLE_REIMPORT_REQUIRED")
            connection.execute(
                "INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at,evidence_json) VALUES(?,?,?,?,?,?)",
                (
                    body.asset_id,
                    pid,
                    report["scale_mm_per_source_unit"],
                    body.reference_id,
                    utc(),
                    json.dumps(report, sort_keys=True, allow_nan=False),
                ),
            )
            revision = store.bump(connection, pid, body.expected_revision)
            store.event(
                connection,
                pid,
                "SCALE_CONFIRMED",
                {
                    "asset_id": body.asset_id,
                    "reference_id": body.reference_id,
                    "scale": report["scale_mm_per_source_unit"],
                    "method": "WEIGHTED_MULTI_DISTANCE_V1",
                    "reference_measurement_ids": report["reference_measurement_ids"],
                },
            )
        return {**report, "revision": revision}

    @router.get(
        "/api/v1/projects/{pid}/calibration/{asset_id}",
        dependencies=[Depends(context.auth)],
    )
    def calibration_detail(pid: str, asset_id: str):
        with store.connect() as connection:
            store.row(connection, "assets", asset_id, pid)
            row = connection.execute(
                "SELECT * FROM calibrations WHERE asset_id=? AND project_id=?",
                (asset_id, pid),
            ).fetchone()
            if row is None:
                raise KeyError("CALIBRATION_NOT_FOUND")
            try:
                report = json.loads(row["evidence_json"])
            except (ValueError, TypeError) as exc:
                raise Corrupt("CALIBRATION_EVIDENCE_CORRUPT") from exc
            if not isinstance(report, dict):
                raise Corrupt("CALIBRATION_EVIDENCE_CORRUPT")
            if (
                report.get("method") == "USER_DIRECT_SCALE"
                and "scale_mm_per_source_unit" not in report
            ):
                report["scale_mm_per_source_unit"] = row["scale"]
            if not isinstance(
                report.get("scale_mm_per_source_unit"), (float, int)
            ) or not __import__("math").isfinite(report["scale_mm_per_source_unit"]):
                raise Corrupt("CALIBRATION_EVIDENCE_CORRUPT")
            if abs(report["scale_mm_per_source_unit"] - row["scale"]) > 1e-10:
                raise Corrupt("CALIBRATION_SCALE_MISMATCH")
            return report

    def finish_upload(
        pid: str, expected_revision: int, filename: str, kind: str, tmp_path: Path
    ):
        try:
            validate_scan_signature(tmp_path, kind, max_bytes=MAX_BYTES)
        except UploadRejected as exc:
            raise HTTPException(422, detail={"code": str(exc)}) from exc

        # A queued upload can become stale before it gets its intake worker.
        with store.connect() as connection:
            store.check(connection, pid, expected_revision)
        points = load_scan(tmp_path, kind)
        unit_metadata = detect_declared_units_file(tmp_path, kind)
        intake_metadata = scan_intake_metadata(
            tmp_path,
            kind,
            point_count=len(points),
            unit_metadata=unit_metadata,
        )
        oct_staging = tmp_path.parent / "octree"
        oct_meta = None
        if len(points) > 0:
            try:
                from ..pointcloud_octree import PointCloudOctreeBuilder

                builder = PointCloudOctreeBuilder(oct_staging)
                oct_meta = builder.build(points)
            except Exception:
                oct_meta = None
        asset_id = ident("asset")
        relative = f"raw/{asset_id}.{kind}"
        oct_target = store.root / "project_files" / pid / "octree"
        oct_backup = tmp_path.parent / "previous-octree"
        oct_published = False
        digest = None
        try:
            with store.transaction() as connection:
                store.check(connection, pid, expected_revision)
                digest = store.publish(pid, relative, tmp_path)
                connection.execute(
                    "INSERT INTO assets(id,project_id,kind,relative_path,sha256,original_name,created_at) VALUES(?,?,?,?,?,?,?)",
                    (asset_id, pid, kind, relative, digest, filename, utc()),
                )
                if unit_metadata:
                    reference = (
                        f"{unit_metadata['source']}: {unit_metadata['declaration']}"
                    )
                    evidence = {
                        "status": "FILE_METADATA",
                        "method": "EXPLICIT_HEADER_UNITS",
                        "scale_mm_per_source_unit": unit_metadata[
                            "scale_mm_per_source_unit"
                        ],
                        "source_coordinate_unit": unit_metadata["unit"],
                        "calibration_reference": reference,
                        "metadata_source": unit_metadata["source"],
                        "uncertainty": {"status": "UNKNOWN"},
                        "warnings": [
                            "FILE_UNIT_DECLARATION_NOT_INDEPENDENTLY_MEASURED"
                        ],
                    }
                    connection.execute(
                        "INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at,evidence_json) VALUES(?,?,?,?,?,?)",
                        (
                            asset_id,
                            pid,
                            unit_metadata["scale_mm_per_source_unit"],
                            reference,
                            utc(),
                            json.dumps(evidence, sort_keys=True, allow_nan=False),
                        ),
                    )
                revision = store.bump(connection, pid, expected_revision)
                store.event(
                    connection,
                    pid,
                    "SCAN_IMPORTED",
                    {
                        "asset_id": asset_id,
                        "sha256": digest,
                        "point_count": len(points),
                        "intake_metadata": intake_metadata,
                    },
                )
                if oct_meta:
                    # Preserve the last usable index until the new transaction commits.
                    if oct_target.exists():
                        oct_target.rename(oct_backup)
                    oct_staging.rename(oct_target)
                    oct_published = True
                    store.event(
                        connection,
                        pid,
                        "OCTREE_BUILT",
                        {
                            "asset_id": asset_id,
                            "total_points": oct_meta["total_points"],
                            "total_nodes": oct_meta["total_nodes"],
                        },
                    )
                if unit_metadata:
                    store.event(
                        connection,
                        pid,
                        "SCALE_FROM_FILE_METADATA",
                        {"asset_id": asset_id, "unit": unit_metadata["unit"]},
                    )
        except BaseException:
            if digest is not None:
                store.path(pid, relative).unlink(missing_ok=True)
            if oct_published:
                oct_target.rename(oct_staging)
            if oct_backup.exists():
                oct_backup.rename(oct_target)
            raise
        return {
            "asset_id": asset_id,
            "original_name": filename,
            "sha256": digest,
            "point_count": len(points),
            "revision": revision,
            "unit_metadata": unit_metadata,
            "intake_metadata": intake_metadata,
            "calibrated": bool(unit_metadata),
            "scale_mm_per_source_unit": unit_metadata["scale_mm_per_source_unit"]
            if unit_metadata
            else None,
        }

    @router.post(
        "/api/v1/projects/{pid}/upload",
        status_code=201,
        dependencies=[Depends(context.auth)],
    )
    async def upload(
        pid: str,
        request: Request,
        expected_revision: int = Query(ge=0),
        filename: str = "scan.ply",
    ):
        if not re.fullmatch(r"[\w. -]{1,100}", filename) or filename in (".", ".."):
            raise HTTPException(422, detail={"code": "UNSAFE_FILENAME"})
        kind = filename.rsplit(".", 1)[-1].lower()
        if kind not in ("ply", "obj", "stl"):
            raise HTTPException(422, detail={"code": "UNSUPPORTED_SCAN_TYPE"})
        try:
            validate_scan_media_type(
                kind,
                request.headers.get("content-type"),
                content_encoding=request.headers.get("content-encoding"),
            )
        except UploadRejected as exc:
            raise HTTPException(415, detail={"code": str(exc)}) from exc

        content_length = request.headers.get("content-length")
        if content_length is not None:
            try:
                declared_length = int(content_length, 10)
            except ValueError as exc:
                raise HTTPException(
                    400, detail={"code": "INVALID_CONTENT_LENGTH"}
                ) from exc
            if declared_length < 0:
                raise HTTPException(400, detail={"code": "INVALID_CONTENT_LENGTH"})
            if declared_length > MAX_BYTES:
                raise HTTPException(413, detail={"code": "FILE_SIZE_LIMIT"})

        try:
            with tempfile.TemporaryDirectory(prefix="scan2cad-import-", dir=store.root) as tmp:
                tmp_path = Path(tmp) / ("input." + kind)
                size = 0
                with tmp_path.open("wb") as output:
                    async for chunk in request.stream():
                        size += len(chunk)
                        if size > MAX_BYTES:
                            raise HTTPException(413, detail={"code": "FILE_SIZE_LIMIT"})
                        output.write(chunk)
                if not size:
                    raise HTTPException(422, detail={"code": "EMPTY_SCAN"})
                return await to_thread.run_sync(
                    finish_upload, pid, expected_revision, filename, kind, tmp_path,
                    limiter=upload_limiter,
                )
        except ClientDisconnect as exc:
            raise HTTPException(400, detail={"code": "UPLOAD_INTERRUPTED"}) from exc
        except OSError as exc:
            if exc.errno != errno.ENOSPC:
                raise
            raise HTTPException(507, detail={"code": "INSUFFICIENT_STORAGE"}) from exc
        except sqlite3.OperationalError as exc:
            if getattr(exc, "sqlite_errorcode", None) != sqlite3.SQLITE_FULL:
                raise
            raise HTTPException(507, detail={"code": "INSUFFICIENT_STORAGE"}) from exc

    return router
