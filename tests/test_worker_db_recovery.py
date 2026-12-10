from __future__ import annotations

from pathlib import Path

import pytest

from scan2cad_recovery.store import Store
pytestmark = pytest.mark.unit


def test_sqlite_transaction_rolls_back_and_recovers_after_memory_error(
    tmp_path: Path,
) -> None:
    store = Store(tmp_path / "workspace")

    with pytest.raises(MemoryError):
        with store.transaction() as connection:
            connection.execute(
                "INSERT INTO projects(id, name, revision, created_at) VALUES (?, ?, ?, ?)",
                ("project-before-oom", "Before OOM", 0, "2026-11-14T00:00:00Z"),
            )
            raise MemoryError("simulated worker memory exhaustion")

    with store.connect() as connection:
        assert connection.execute("SELECT count(*) FROM projects").fetchone()[0] == 0

    with store.transaction() as connection:
        connection.execute(
            "INSERT INTO projects(id, name, revision, created_at) VALUES (?, ?, ?, ?)",
            ("project-after-oom", "After OOM", 0, "2026-11-14T00:00:01Z"),
        )

    with store.connect() as connection:
        rows = connection.execute("SELECT id FROM projects").fetchall()
        assert [row["id"] for row in rows] == ["project-after-oom"]
