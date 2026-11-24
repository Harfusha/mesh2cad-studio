from __future__ import annotations

import json

from fastapi import APIRouter, Depends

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
    def list_workflows(pid: str):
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

    @router.post(
        "/api/v1/projects/{pid}/workflows",
        status_code=201,
        dependencies=[Depends(context.auth)],
    )
    def create_workflow(pid: str, body: WorkflowCreateRequest):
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
            is_adaptive = body.parameters.get("adaptive", False) or body.parameters.get("mode") == "ADAPTIVE_RECONSTRUCTION"
            if is_adaptive:
                scan_row = connection.execute(
                    "SELECT asset_id FROM scans WHERE project_id=? ORDER BY created_at DESC LIMIT 1", (pid,)
                ).fetchone()
                if scan_row:
                    action = "EXECUTE_ADAPTIVE_PIPELINE"
                    status = "RUNNING"
                else:
                    action = "REQUEST_SCAN"
                    status = "WAITING_FOR_INPUT"
                    qid = ident("q")
                    q_options = json.dumps({
                        "accepted_input_kind": "FERRET_SCAN",
                        "why": "Nahrajte počáteční 3D sken objektu pro zahájení adaptivní rekonstrukce.",
                        "can_skip": False,
                    })
                    connection.execute(
                        "INSERT INTO questions(id, project_id, workflow_id, prompt, status, options, created_at) "
                        "VALUES(?,?,?,?,?,?,?)",
                        (qid, pid, workflow_id, "Nahrajte počáteční 3D sken objektu.", "PENDING", q_options, utc()),
                    )
            else:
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
