from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse

from .context import ApiContext


def create_events_router(context: ApiContext) -> APIRouter:
    router = APIRouter()
    store = context.store

    @router.get("/api/v1/projects/{pid}/events", dependencies=[Depends(context.auth)])
    def events(
        pid: str,
        limit: int | None = Query(None, ge=1, le=1000),
        after: int = Query(0, ge=0),
    ):
        with store.connect() as connection:
            store.project(connection, pid)
            if limit is not None:
                rows = connection.execute(
                    "SELECT * FROM events WHERE project_id=? AND sequence > ? ORDER BY sequence ASC LIMIT ?",
                    (pid, after, limit),
                ).fetchall()
            elif after > 0:
                rows = connection.execute(
                    "SELECT * FROM events WHERE project_id=? AND sequence > ? ORDER BY sequence ASC",
                    (pid, after),
                ).fetchall()
            else:
                rows = connection.execute(
                    "SELECT * FROM events WHERE project_id=? ORDER BY sequence ASC",
                    (pid,),
                ).fetchall()
            return [
                {
                    "sequence": row["sequence"],
                    "type": row["type"],
                    "detail": json.loads(row["payload"]),
                }
                for row in rows
            ]

    @router.get(
        "/api/v1/projects/{pid}/events/stream", dependencies=[Depends(context.auth)]
    )
    async def stream_project_events(
        pid: str,
        request: Request,
        after: int = Query(0, ge=0),
        live: bool = Query(False),
    ):
        header_last = request.headers.get("last-event-id") or request.headers.get(
            "Last-Event-ID"
        )
        cursor = after
        if header_last and header_last.isdigit():
            cursor = max(cursor, int(header_last))

        with store.connect() as connection:
            store.project(connection, pid)

        async def event_stream():
            nonlocal cursor
            with store.connect() as connection:
                rows = connection.execute(
                    "SELECT sequence, type, payload, created_at FROM events WHERE project_id=? AND sequence > ? ORDER BY sequence ASC",
                    (pid, cursor),
                ).fetchall()
                for row in rows:
                    cursor = max(cursor, row["sequence"])
                    data = json.dumps(
                        {
                            "sequence": row["sequence"],
                            "type": row["type"],
                            "payload": json.loads(row["payload"]),
                            "created_at": row["created_at"],
                        }
                    )
                    yield f"id: {row['sequence']}\nevent: {row['type']}\ndata: {data}\n\n"

            if live:
                for _ in range(50):
                    if await request.is_disconnected():
                        break
                    await asyncio.sleep(0.1)
                    with store.connect() as connection:
                        new_rows = connection.execute(
                            "SELECT sequence, type, payload, created_at FROM events WHERE project_id=? AND sequence > ? ORDER BY sequence ASC",
                            (pid, cursor),
                        ).fetchall()
                        for row in new_rows:
                            cursor = max(cursor, row["sequence"])
                            data = json.dumps(
                                {
                                    "sequence": row["sequence"],
                                    "type": row["type"],
                                    "payload": json.loads(row["payload"]),
                                    "created_at": row["created_at"],
                                }
                            )
                            yield f"id: {row['sequence']}\nevent: {row['type']}\ndata: {data}\n\n"

        return StreamingResponse(event_stream(), media_type="text/event-stream")

    return router
