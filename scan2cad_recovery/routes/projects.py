from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends, HTTPException

from ..candidate_comparison import annotate_candidate_geometry
from ..contracts import ProjectCreate
from .context import ApiContext


def create_project_router(context: ApiContext) -> APIRouter:
    router = APIRouter()

    @router.get("/api/v1/projects", dependencies=[Depends(context.auth)])
    def list_projects() -> list[dict[str, Any]]:
        return context.project_service.list_projects()

    @router.post(
        "/api/v1/projects", status_code=201, dependencies=[Depends(context.auth)]
    )
    def create_project(body: ProjectCreate) -> dict[str, Any]:
        if not body.name.strip():
            raise HTTPException(422, detail={"code": "EMPTY_PROJECT_NAME"})
        return context.project_service.create_project(body.name)

    @router.get("/api/v1/projects/{pid}", dependencies=[Depends(context.auth)])
    def project(pid: str) -> dict[str, Any]:
        return context.project_service.get_project(pid)

    @router.get("/api/v1/projects/{pid}/assets", dependencies=[Depends(context.auth)])
    def list_assets(pid: str) -> list[dict[str, object]]:
        with context.store.connect() as connection:
            context.store.project(connection, pid)
            rows = connection.execute(
                "SELECT a.*,cal.asset_id AS calibrated,cal.scale,cal.reference_id FROM assets a "
                "LEFT JOIN calibrations cal ON a.id=cal.asset_id WHERE a.project_id=? ORDER BY a.created_at,a.id",
                (pid,),
            )
            return [
                {
                    "asset_id": row["id"],
                    "original_name": row["original_name"],
                    "sha256": row["sha256"],
                    "kind": row["kind"],
                    "calibrated": row["calibrated"] is not None,
                    "scale_mm_per_source_unit": float(row["scale"])
                    if row["calibrated"] is not None
                    else None,
                    "scale_reference_id": row["reference_id"],
                    "source_kind": "DERIVED_CAD"
                    if row["reference_id"] == "CAD_EXPORT_MM"
                    else "SCAN",
                }
                for row in rows
            ]

    @router.get(
        "/api/v1/projects/{pid}/proposals", dependencies=[Depends(context.auth)]
    )
    def list_proposals(pid: str, asset_id: str) -> list[dict[str, Any]]:
        with context.store.connect() as connection:
            context.store.project(connection, pid)
            context.store.row(connection, "assets", asset_id, pid)
            proposals = connection.execute(
                "SELECT * FROM proposals WHERE project_id=? AND asset_id=? ORDER BY created_at,id DESC LIMIT 15",
                (pid, asset_id),
            ).fetchall()
            return [
                {
                    **json.loads(
                        context.store.read_checked(
                            pid, proposal["relative_path"], proposal["sha256"]
                        )
                    ),
                    "sha256": proposal["sha256"],
                }
                for proposal in proposals
            ]

    @router.get(
        "/api/v1/projects/{pid}/cad/candidates", dependencies=[Depends(context.auth)]
    )
    def list_candidates(pid: str) -> list[dict[str, Any]]:
        with context.store.connect() as connection:
            context.store.project(connection, pid)
            rows = connection.execute(
                "SELECT * FROM artifacts WHERE project_id=? AND candidate_id LIKE 'cad-%' ORDER BY created_at,id",
                (pid,),
            ).fetchall()
            items: dict[str, dict[str, Any]] = {}
            for row in rows:
                candidate = items.setdefault(
                    row["candidate_id"],
                    {
                        "candidate_id": row["candidate_id"],
                        "created_at": row["created_at"],
                        "artifacts": {},
                    },
                )
                candidate["artifacts"][row["kind"]] = {
                    "id": row["id"],
                    "sha256": row["sha256"],
                    "url": f"/api/v1/projects/{pid}/artifacts/{row['id']}",
                }
            return annotate_candidate_geometry(list(items.values()))

    return router
