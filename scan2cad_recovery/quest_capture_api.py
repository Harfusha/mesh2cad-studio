"""Authenticated, loopback-only PCVR capture endpoints.

A Quest Link Unity process runs on the same Windows host as the normal
Scan2CAD backend. No LAN socket, CORS exception or extra token is created.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any, Callable

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from pydantic import BaseModel, Field

from .quest_capture import (
    CaptureError,
    MAX_ARCHIVE_BYTES,
    get_capture,
    import_capture_bundle,
    accept_provisional_observations,
)
from .store import Conflict, Corrupt, Store
from .quest_supplement_asset import build_supplement_asset


class AcceptProvisionalObservations(BaseModel):
    expected_revision: int = Field(ge=0)
    artifact_sha256: str
    user_confirmed: bool = False
    risk_acknowledged: bool = False


def register_quest_capture_routes(
    app: FastAPI,
    store: Store,
    auth: Callable[..., Any],
) -> None:
    router = APIRouter(
        prefix="/api/v1/projects/{pid}/quest",
        dependencies=[Depends(auth)],
    )

    @router.post("/captures", status_code=201)
    async def upload_quest_capture(
        pid: str,
        request: Request,
        expected_revision: int = Query(ge=0),
    ) -> dict[str, Any]:
        if (
            request.headers.get("content-type", "").split(";")[0].strip().lower()
            != "application/zip"
        ):
            raise HTTPException(
                415, detail={"code": "QUEST_ARCHIVE_CONTENT_TYPE_REQUIRED"}
            )
        if request.headers.get("content-encoding", "").lower() not in ("", "identity"):
            raise HTTPException(415, detail={"code": "QUEST_CONTENT_ENCODING_DENIED"})
        length = request.headers.get("content-length")
        if length:
            try:
                size = int(length)
            except ValueError as exc:
                raise HTTPException(
                    400, detail={"code": "INVALID_CONTENT_LENGTH"}
                ) from exc
            if size < 0:
                raise HTTPException(400, detail={"code": "INVALID_CONTENT_LENGTH"})
            if size > MAX_ARCHIVE_BYTES:
                raise HTTPException(413, detail={"code": "QUEST_ARCHIVE_SIZE_LIMIT"})
        with tempfile.TemporaryDirectory(prefix="scan2cad-quest-") as directory:
            path = Path(directory) / "session.zip"
            total = 0
            with path.open("wb") as output:
                async for chunk in request.stream():
                    total += len(chunk)
                    if total > MAX_ARCHIVE_BYTES:
                        raise HTTPException(
                            413, detail={"code": "QUEST_ARCHIVE_SIZE_LIMIT"}
                        )
                    output.write(chunk)
            try:
                return import_capture_bundle(store, pid, expected_revision, path)
            except CaptureError as exc:
                raise HTTPException(422, detail={"code": str(exc)}) from exc
            except Conflict as exc:
                raise HTTPException(409, detail={"code": str(exc)}) from exc
            except (Corrupt, KeyError) as exc:
                raise HTTPException(409, detail={"code": str(exc)}) from exc

    @router.get("/captures/{workflow_id}")
    def retrieve_quest_capture(pid: str, workflow_id: str) -> dict[str, Any]:
        try:
            return get_capture(store, pid, workflow_id)
        except (Conflict, Corrupt, KeyError) as exc:
            raise HTTPException(409, detail={"code": str(exc)}) from exc

    @router.post("/captures/{workflow_id}/observations/accept", status_code=201)
    def accept_quest_observed_scan(
        pid: str, workflow_id: str, body: AcceptProvisionalObservations
    ) -> dict[str, Any]:
        try:
            return accept_provisional_observations(
                store,
                pid,
                workflow_id,
                body.expected_revision,
                body.artifact_sha256,
                body.user_confirmed,
                body.risk_acknowledged,
            )
        except CaptureError as exc:
            raise HTTPException(422, detail={"code": str(exc)}) from exc
        except (Conflict, Corrupt) as exc:
            raise HTTPException(409, detail={"code": str(exc)}) from exc
        except KeyError as exc:
            raise HTTPException(404, detail={"code": str(exc)}) from exc

    @router.post("/captures/{workflow_id}/supplement", status_code=201)
    def prepare_quest_supplement(
        pid: str, workflow_id: str, body: AcceptProvisionalObservations
    ) -> dict[str, Any]:
        try:
            return build_supplement_asset(
                store, pid, workflow_id, body.expected_revision, body.artifact_sha256,
                body.user_confirmed, body.risk_acknowledged,
            )
        except (Conflict, Corrupt) as exc:
            raise HTTPException(409, detail={"code": str(exc)}) from exc
        except KeyError as exc:
            raise HTTPException(404, detail={"code": "QUEST_CAPTURE_NOT_FOUND"}) from exc
        except ValueError as exc:
            raise HTTPException(422, detail={"code": str(exc)}) from exc

    app.include_router(router)
