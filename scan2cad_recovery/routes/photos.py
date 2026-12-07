from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response

from ..importers import file_sha256
from ..reference_photos import ReferencePhotoError, inspect_reference_photo
from ..store import Conflict, Corrupt, ident, utc
from .context import ApiContext


def create_photo_router(context: ApiContext) -> APIRouter:
    router = APIRouter()
    store = context.store

    @router.post(
        "/api/v1/projects/{pid}/reference-photos",
        status_code=201,
        dependencies=[Depends(context.auth)],
    )
    async def add_reference_photo(
        pid: str,
        request: Request,
        expected_revision: int = Query(ge=0),
        filename: str = "reference.jpg",
    ) -> dict[str, object]:
        import re

        if not re.fullmatch(r"[\w. -]{1,120}", filename) or filename in (".", ".."):
            raise HTTPException(422, detail={"code": "UNSAFE_FILENAME"})
        if Path(filename).suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp"):
            raise HTTPException(422, detail={"code": "UNSUPPORTED_PHOTO_TYPE"})
        with tempfile.TemporaryDirectory(prefix="scan2cad-reference-photo-") as tmp:
            source = Path(tmp) / Path(filename).name
            size = 0
            with source.open("wb") as output:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > 10 * 1024 * 1024:
                        raise HTTPException(413, detail={"code": "PHOTO_SIZE_LIMIT"})
                    output.write(chunk)
            try:
                metadata = inspect_reference_photo(source)
            except ReferencePhotoError as exc:
                raise HTTPException(422, detail={"code": str(exc)}) from exc
            digest = file_sha256(source).hex()
            with store.connect() as c:
                project = store.project(c, pid)
                existing = c.execute(
                    "SELECT id FROM reference_photos WHERE project_id=? AND sha256=?",
                    (pid, digest),
                ).fetchone()
            if existing:
                return {
                    "photo_id": existing["id"],
                    "revision": project["revision"],
                    "already_attached": True,
                    "scale_calibrated": False,
                }
            photo_id = ident("photo")
            extension = source.suffix.lower().lstrip(".")
            relative = f"reference_photos/{photo_id}.{extension}"
            with store.transaction() as c:
                store.check(c, pid, expected_revision)
                digest = store.publish(pid, relative, source)
                try:
                    c.execute(
                        "INSERT INTO reference_photos(id,project_id,relative_path,sha256,original_name,media_type,width,height,created_at) VALUES(?,?,?,?,?,?,?,?,?)",
                        (
                            photo_id,
                            pid,
                            relative,
                            digest,
                            metadata["original_name"],
                            metadata["media_type"],
                            metadata["width"],
                            metadata["height"],
                            utc(),
                        ),
                    )
                    revision = store.bump(c, pid, expected_revision)
                    store.event(
                        c,
                        pid,
                        "REFERENCE_PHOTO_ADDED",
                        {
                            "photo_id": photo_id,
                            "media_type": metadata["media_type"],
                            "width": metadata["width"],
                            "height": metadata["height"],
                        },
                    )
                except BaseException:
                    store.path(pid, relative).unlink(missing_ok=True)
                    raise
        return {
            "photo_id": photo_id,
            "original_name": metadata["original_name"],
            "media_type": metadata["media_type"],
            "width": metadata["width"],
            "height": metadata["height"],
            "revision": revision,
            "scale_calibrated": False,
        }

    @router.get(
        "/api/v1/projects/{pid}/reference-photos", dependencies=[Depends(context.auth)]
    )
    def list_reference_photos(pid: str) -> dict[str, object]:
        with store.connect() as c:
            store.project(c, pid)
            rows = c.execute(
                "SELECT id,original_name,media_type,width,height,created_at FROM reference_photos WHERE project_id=? ORDER BY created_at,id",
                (pid,),
            ).fetchall()
        return {
            "reference_photo_count": len(rows),
            "photos": [
                {
                    "photo_id": r["id"],
                    "original_name": r["original_name"],
                    "media_type": r["media_type"],
                    "width": r["width"],
                    "height": r["height"],
                    "created_at": r["created_at"],
                    "url": f"/api/v1/projects/{pid}/reference-photos/{r['id']}",
                }
                for r in rows
            ],
        }

    @router.get(
        "/api/v1/projects/{pid}/reference-photos/{photo_id}",
        dependencies=[Depends(context.auth)],
    )
    def get_reference_photo(pid: str, photo_id: str) -> Response:
        with store.connect() as c:
            row = c.execute(
                "SELECT * FROM reference_photos WHERE project_id=? AND id=?",
                (pid, photo_id),
            ).fetchone()
            if row is None:
                raise HTTPException(404, detail={"code": "REFERENCE_PHOTO_NOT_FOUND"})
            item = dict(row)
        raw = store.read_checked(pid, item["relative_path"], item["sha256"])
        return Response(
            content=raw,
            media_type=item["media_type"],
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )

    @router.get(
        "/api/v1/projects/{pid}/reference-photos/{photo_id}/annotations",
        dependencies=[Depends(context.auth)],
    )
    def list_reference_photo_annotations(
        pid: str, photo_id: str
    ) -> dict[str, object]:
        from ..photo_annotations import list_photo_annotations

        try:
            annotations = list_photo_annotations(store, pid, photo_id)
        except KeyError as exc:
            raise HTTPException(404, detail={"code": str(exc).strip(chr(39))}) from exc
        return {
            "photo_id": photo_id,
            "annotations": annotations,
            "projection_status": "NOT_REGISTERED",
            "geometry_changed": False,
        }

    @router.post(
        "/api/v1/projects/{pid}/reference-photos/{photo_id}/annotations",
        status_code=201,
        dependencies=[Depends(context.auth)],
    )
    def add_reference_photo_annotation(
        pid: str, photo_id: str, body: dict[str, Any]
    ) -> dict[str, object]:
        from ..photo_annotations import create_photo_annotation

        required = {"expected_revision", "region_type", "polygon"}
        if not required.issubset(body):
            raise HTTPException(
                422, detail={"code": "PHOTO_ANNOTATION_FIELDS_REQUIRED"}
            )
        try:
            return create_photo_annotation(
                store,
                pid,
                photo_id,
                body["expected_revision"],
                body["region_type"],
                body["polygon"],
                body.get("note", ""),
                scan_correspondences=body.get("scan_correspondences"),
                asset_id=body.get("asset_id"),
            )
        except Conflict:
            raise
        except KeyError as exc:
            raise HTTPException(404, detail={"code": str(exc).strip(chr(39))}) from exc
        except ValueError as exc:
            raise HTTPException(422, detail={"code": str(exc)}) from exc

    @router.post(
        "/api/v1/projects/{pid}/reference-photos/{photo_id}/camera-pose",
        dependencies=[Depends(context.auth)],
    )
    def estimate_reference_photo_camera_pose(
        pid: str, photo_id: str, body: dict[str, Any]
    ) -> dict[str, object]:
        from ..photo_pose_review import estimate_photo_pose_for_review

        if "expected_revision" not in body:
            raise HTTPException(422, detail={"code": "PROJECT_REVISION_REQUIRED"})
        try:
            return estimate_photo_pose_for_review(
                store,
                pid,
                photo_id,
                expected_revision=body["expected_revision"],
                asset_id=body.get("asset_id"),
                registration_workflow_id=body.get("registration_workflow_id"),
            )
        except KeyError as exc:
            raise HTTPException(404, detail={"code": str(exc).strip(chr(39))}) from exc
        except ValueError as exc:
            raise HTTPException(422, detail={"code": str(exc)}) from exc

    @router.get(
        "/api/v1/projects/{pid}/reference-photos/{photo_id}/camera-pose/confirmed",
        dependencies=[Depends(context.auth)],
    )
    def get_confirmed_reference_photo_camera_pose(
        pid: str,
        photo_id: str,
        expected_revision: int = Query(ge=0),
        asset_id: str | None = None,
        registration_workflow_id: str | None = None,
    ) -> dict[str, object]:
        from ..photo_pose_review import active_photo_pose_confirmation

        try:
            return active_photo_pose_confirmation(
                store,
                pid,
                photo_id,
                expected_revision=expected_revision,
                asset_id=asset_id,
                registration_workflow_id=registration_workflow_id,
            )
        except Conflict:
            raise
        except KeyError as exc:
            raise HTTPException(404, detail={"code": str(exc).strip(chr(39))}) from exc
        except ValueError as exc:
            raise HTTPException(422, detail={"code": str(exc)}) from exc

    @router.post(
        "/api/v1/projects/{pid}/reference-photos/{photo_id}/camera-pose/confirm",
        dependencies=[Depends(context.auth)],
    )
    def confirm_reference_photo_camera_pose(
        pid: str, photo_id: str, body: dict[str, Any]
    ) -> dict[str, object]:
        from ..photo_pose_review import confirm_photo_pose

        required = {"expected_revision", "pose_review_sha256", "user_confirmed"}
        if not required.issubset(body):
            raise HTTPException(
                422, detail={"code": "PHOTO_POSE_CONFIRMATION_FIELDS_REQUIRED"}
            )
        try:
            return confirm_photo_pose(
                store,
                pid,
                photo_id,
                expected_revision=body["expected_revision"],
                pose_review_sha256=body["pose_review_sha256"],
                user_confirmed=body["user_confirmed"],
                asset_id=body.get("asset_id"),
                registration_workflow_id=body.get("registration_workflow_id"),
            )
        except Conflict:
            raise
        except KeyError as exc:
            raise HTTPException(404, detail={"code": str(exc).strip(chr(39))}) from exc
        except ValueError as exc:
            raise HTTPException(422, detail={"code": str(exc)}) from exc

    @router.post(
        "/api/v1/projects/{pid}/reference-photos/{photo_id}/region-projection",
        dependencies=[Depends(context.auth)],
    )
    def project_reference_photo_regions(
        pid: str, photo_id: str, body: dict[str, Any]
    ) -> dict[str, object]:
        from ..photo_projection import propose_project_photo_regions

        if "expected_revision" not in body:
            raise HTTPException(422, detail={"code": "PROJECT_REVISION_REQUIRED"})
        try:
            return propose_project_photo_regions(
                store,
                pid,
                photo_id,
                expected_revision=body["expected_revision"],
                asset_id=body.get("asset_id"),
                registration_workflow_id=body.get("registration_workflow_id"),
                confirmed_pose_workflow_id=body.get("confirmed_pose_workflow_id"),
            )
        except Conflict:
            raise
        except Corrupt:
            raise
        except KeyError as exc:
            raise HTTPException(404, detail={"code": str(exc).strip(chr(39))}) from exc
        except ValueError as exc:
            raise HTTPException(422, detail={"code": str(exc)}) from exc

    return router
