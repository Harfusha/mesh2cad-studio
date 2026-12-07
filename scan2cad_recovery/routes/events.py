from __future__ import annotations

import asyncio
import json
import sqlite3
import time
from collections.abc import AsyncIterator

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
    ) -> list[dict[str, object]]:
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
    ) -> StreamingResponse:
        header_last = request.headers.get("last-event-id") or request.headers.get(
            "Last-Event-ID"
        )
        cursor = after
        if header_last and header_last.isdigit():
            cursor = max(cursor, int(header_last))

        def verify_project() -> None:
            with store.connect() as connection:
                store.project(connection, pid)

        await asyncio.to_thread(verify_project)

        def fetch_batch(after_sequence: int) -> list[sqlite3.Row]:
            with store.connect() as connection:
                return connection.execute(
                    "SELECT sequence, type, payload, created_at FROM events "
                    "WHERE project_id=? AND sequence>? ORDER BY sequence ASC LIMIT 250",
                    (pid, after_sequence),
                ).fetchall()

        async def event_stream() -> AsyncIterator[str]:
            nonlocal cursor
            last_activity = time.monotonic()
            while not await request.is_disconnected():
                rows = await asyncio.to_thread(fetch_batch, cursor)
                for row in rows:
                    cursor = row["sequence"]
                    data = json.dumps({
                        "sequence": cursor,
                        "type": row["type"],
                        "payload": json.loads(row["payload"]),
                        "created_at": row["created_at"],
                    })
                    yield f"id: {cursor}\nevent: {row['type']}\ndata: {data}\n\n"
                    last_activity = time.monotonic()
                if len(rows) == 250:
                    continue
                if not live:
                    return
                if time.monotonic() - last_activity >= 15:
                    yield ": keepalive\n\n"
                    last_activity = time.monotonic()
                await asyncio.sleep(0.25)

        return StreamingResponse(event_stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    return router
