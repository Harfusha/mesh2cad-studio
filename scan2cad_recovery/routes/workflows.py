from __future__ import annotations

import json

from fastapi import APIRouter, Depends

from ..adaptive.workflow_service import (
    get_adaptive_workflow_status,
    request_adaptive_cancel,
    request_adaptive_pause,
    resume_adaptive_workflow,
    start_adaptive_workflow,
)
from ..contracts import WorkflowCreateRequest
from ..orchestrator import WorkflowContext, choose_next_action
from ..store import ident, utc
from .context import ApiContext


def create_workflow_router(context: ApiContext) -> APIRouter:
    router = APIRouter()
    store = context.store

    @router.get(
        "/api/v1/projects/{pid}/workflows", dependencies=[Depends(context.auth)]
    )
    def list_workflows(pid: str) -> list[dict[str, object]]:
        with store.connect() as connection:
            store.project(connection, pid)
            rows = connection.execute(
                "SELECT id, project_id, type, status, current_step, payload, created_at, updated_at "
                "FROM workflows WHERE project_id=? ORDER BY created_at DESC",
                (pid,),
            ).fetchall()
            return [
                {
                    "id": row["id"],
                    "project_id": row["project_id"],
                    "type": row["type"],
                    "status": row["status"],
                    "current_step": row["current_step"],
                    "payload": json.loads(row["payload"]),
                    "created_at": row["created_at"],
                    "updated_at": row["updated_at"],
                }
                for row in rows
            ]

    @router.get(
        "/api/v1/projects/{pid}/workflows/{wid}", dependencies=[Depends(context.auth)]
    )
    def get_workflow_status(pid: str, wid: str) -> dict[str, object]:
        return get_adaptive_workflow_status(store, pid, wid)

    @router.post(
        "/api/v1/projects/{pid}/workflows/{wid}/resume",
        dependencies=[Depends(context.auth)],
    )
    def resume_workflow_route(pid: str, wid: str) -> dict[str, object]:
        return resume_adaptive_workflow(
            store,
            pid,
            wid,
            reconstruction_threads=context.reconstruction_threads,
            run_async=True,
        )

    @router.post(
        "/api/v1/projects/{pid}/workflows/{wid}/pause",
        dependencies=[Depends(context.auth)],
    )
    def pause_workflow_route(pid: str, wid: str) -> dict[str, object]:
        return request_adaptive_pause(store, pid, wid)

    @router.post(
        "/api/v1/projects/{pid}/workflows/{wid}/cancel",
        dependencies=[Depends(context.auth)],
    )
    def cancel_workflow_route(pid: str, wid: str) -> dict[str, object]:
        return request_adaptive_cancel(store, pid, wid)

    @router.post(
        "/api/v1/projects/{pid}/workflows",
        status_code=201,
        dependencies=[Depends(context.auth)],
    )
    def create_workflow(
        pid: str, body: WorkflowCreateRequest
    ) -> dict[str, object]:
        is_adaptive = (
            body.workflow_type == "ADAPTIVE_RECONSTRUCTION"
            or bool(body.parameters.get("adaptive", False))
            or body.parameters.get("mode") == "ADAPTIVE_RECONSTRUCTION"
        )
        if is_adaptive:
            return start_adaptive_workflow(
                store,
                pid,
                body.parameters,
                workflow_type=body.workflow_type,
                reconstruction_threads=context.reconstruction_threads,
                run_async=True,
            )

        with store.transaction() as connection:
            store.project(connection, pid)
            workflow_id = ident("wf")
            calibration = connection.execute(
                "SELECT 1 FROM calibrations WHERE project_id=?", (pid,)
            ).fetchone()
            hypotheses = connection.execute(
                "SELECT 1 FROM proposals WHERE project_id=?", (pid,)
            ).fetchall()
            artifacts = connection.execute(
                "SELECT 1 FROM artifacts WHERE project_id=?", (pid,)
            ).fetchall()
            workflow_context = WorkflowContext(
                project_id=pid,
                scale_verified=calibration is not None,
                hypotheses=[dict(row) for row in hypotheses],
                cad_candidates=[dict(row) for row in artifacts],
            )
            action = choose_next_action(workflow_context)
            status = "RUNNING" if action != "ASK_USER" else "WAITING_FOR_INPUT"
            now = utc()
            connection.execute(
                "INSERT INTO workflows(id, project_id, type, status, current_step, payload, created_at, updated_at) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (
                    workflow_id,
                    pid,
                    body.workflow_type,
                    status,
                    action,
                    json.dumps({"parameters": body.parameters, "next_action": action}),
                    now,
                    now,
                ),
            )
            store.event(
                connection,
                pid,
                "WORKFLOW_CREATED",
                {
                    "workflow_id": workflow_id,
                    "type": body.workflow_type,
                    "initial_step": action,
                    "status": status,
                },
            )
            return {
                "id": workflow_id,
                "project_id": pid,
                "type": body.workflow_type,
                "status": status,
                "current_step": action,
                "next_action": action,
            }

    return router
