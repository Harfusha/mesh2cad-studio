"""Workspace-level backup download."""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from starlette.background import BackgroundTask

from ..contracts import BackupExport
from .context import ApiContext


def create_workspace_router(context: ApiContext) -> APIRouter:
    router = APIRouter()

    @router.post("/api/v1/workspace/backup", dependencies=[Depends(context.auth)])
    def workspace_backup_export(body: BackupExport) -> FileResponse:
        """Explicit opt-in download; no restore endpoint for a running DB."""
        if not body.passphrase and body.acknowledge_unencrypted is not True:
            raise HTTPException(409, detail={"code": "BACKUP_UNENCRYPTED_ACK_REQUIRED"})
        if body.passphrase is not None and len(body.passphrase) < 8:
            raise HTTPException(
                422,
                detail={
                    "code": "PASSPHRASE_TOO_SHORT",
                    "message": "Passphrase must be at least 8 characters",
                },
            )
        from ..workspace_backup import create, BackupError

        out = Path(tempfile.mkdtemp(prefix="s2c-workspace-download-"))
        archive = out / (
            "scan2cad-workspace.s2cenc"
            if body.passphrase
            else "scan2cad-workspace.s2cbak"
        )
        try:
            create(context.store.root, archive, passphrase=body.passphrase)
        except (BackupError, OSError) as exc:
            shutil.rmtree(out, ignore_errors=True)
            raise HTTPException(
                409, detail={"code": "BACKUP_REFUSED", "reason": str(exc)}
            ) from exc
        return FileResponse(
            archive,
            media_type="application/octet-stream",
            filename=archive.name,
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
            background=BackgroundTask(shutil.rmtree, out, ignore_errors=True),
        )

    return router
