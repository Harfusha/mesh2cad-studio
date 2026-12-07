"""Project lifecycle and event sourcing service (S2C-424)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from ..store import Store, ident, utc


class ProjectModel(BaseModel):
    id: str
    name: str
    revision: int = 0
    created_at: str


class ProjectEventModel(BaseModel):
    id: str
    project_id: str
    kind: str
    payload: dict[str, Any] = Field(default_factory=dict)
    revision: int
    created_at: str


class ProjectService:
    """Manages project database operations with event logging and concurrency checks."""

    def __init__(self, store: Store) -> None:
        self.store = store

    def list_projects(self) -> list[dict[str, Any]]:
        with self.store.connect() as c:
            return [
                dict(r) for r in c.execute("SELECT * FROM projects ORDER BY created_at")
            ]

    def get_project(self, project_id: str) -> dict[str, Any]:
        with self.store.connect() as c:
            return self.store.project(c, project_id)

    def create_project(self, name: str) -> dict[str, Any]:
        if not isinstance(name, str):
            raise ValueError("INVALID_PROJECT_NAME")
        name_clean = name.strip()
        if not name_clean:
            raise ValueError("EMPTY_PROJECT_NAME")
        if len(name_clean) > 120:
            raise ValueError("INVALID_PROJECT_NAME")
        # CSPRNG IDs match REST/MCP and cannot collide under concurrent requests.
        pid = ident("project")
        now_iso = utc()
        with self.store.transaction() as c:
            c.execute(
                "INSERT INTO projects(id,name,revision,created_at) VALUES(?,?,?,?)",
                (pid, name_clean, 0, now_iso),
            )
            self.store.event(c, pid, "PROJECT_CREATED", {"name": name_clean})
        return {"id": pid, "name": name_clean, "revision": 0}

    def get_events(self, project_id: str) -> list[dict[str, Any]]:
        with self.store.connect() as c:
            rows = c.execute(
                "SELECT * FROM events WHERE project_id=? ORDER BY sequence",
                (project_id,),
            ).fetchall()
            return [dict(r) for r in rows]
