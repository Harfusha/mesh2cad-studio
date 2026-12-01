import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier
from pathlib import Path
import pytest

from scan2cad_recovery.store import Store
from scan2cad_recovery.store_schema import SCHEMA_VERSION, migrate_project_store
pytestmark = pytest.mark.unit


def test_migration_resume_with_existing_valid_snapshot(tmp_path: Path):
    db_path = tmp_path / "project.sqlite"
    # Create database with user_version = 0 and some data
    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE projects(id TEXT PRIMARY KEY, name TEXT NOT NULL, revision INTEGER NOT NULL, created_at TEXT NOT NULL)")
        conn.execute("INSERT INTO projects VALUES('project-test1', 'Test', 1, '2026-11-14')")
        conn.execute("PRAGMA user_version = 0")
        conn.commit()

    # Pre-create a valid snapshot (simulating migration interrupted after backup was created)
    snapshot = tmp_path / f"project.sqlite.pre-schema-v{SCHEMA_VERSION}.bak"
    with closing(sqlite3.connect(db_path)) as src, closing(sqlite3.connect(snapshot)) as dst:
        src.backup(dst)
        with src:
            src.execute("UPDATE projects SET name='Updated' WHERE id='project-test1'")

    assert snapshot.is_file()

    # Now open Store — should NOT raise DATABASE_SCHEMA_SNAPSHOT_ALREADY_EXISTS, should resume and finish
    migrate_project_store(tmp_path)
    store = Store(tmp_path)
    with store.connect() as c:
        ver = c.execute("PRAGMA user_version").fetchone()[0]
        assert ver == SCHEMA_VERSION
        row = c.execute("SELECT name FROM projects WHERE id='project-test1'").fetchone()
        assert row["name"] == "Updated"

    with closing(sqlite3.connect(snapshot)) as backup:
        assert backup.execute("SELECT name FROM projects").fetchone() == ("Updated",)


def test_migration_resume_with_corrupt_existing_snapshot(tmp_path: Path):
    db_path = tmp_path / "project.sqlite"
    with sqlite3.connect(db_path) as conn:
        conn.execute("CREATE TABLE projects(id TEXT PRIMARY KEY, name TEXT NOT NULL, revision INTEGER NOT NULL, created_at TEXT NOT NULL)")
        conn.execute("INSERT INTO projects VALUES('project-test2', 'Test2', 1, '2026-11-14')")
        conn.execute("PRAGMA user_version = 0")
        conn.commit()

    # Pre-create a corrupted / half-written snapshot
    snapshot = tmp_path / f"project.sqlite.pre-schema-v{SCHEMA_VERSION}.bak"
    snapshot.write_bytes(b"NOT A SQLITE FILE")

    # Store should detect corruption, recreate valid snapshot, and migrate successfully
    migrate_project_store(tmp_path)
    store = Store(tmp_path)
    with store.connect() as c:
        ver = c.execute("PRAGMA user_version").fetchone()[0]
        assert ver == SCHEMA_VERSION
        row = c.execute("SELECT name FROM projects WHERE id='project-test2'").fetchone()
        assert row["name"] == "Test2"

    # Verify new snapshot was created and is valid
    assert snapshot.is_file()
    with sqlite3.connect(snapshot) as check:
        status = check.execute("PRAGMA integrity_check").fetchone()[0]
        assert status == "ok"


def test_concurrent_upgrade_serializes_schema_changes(tmp_path: Path):
    with closing(sqlite3.connect(tmp_path / "project.sqlite")) as connection:
        connection.execute("CREATE TABLE projects(id TEXT PRIMARY KEY, name TEXT NOT NULL, revision INTEGER NOT NULL, created_at TEXT NOT NULL)")

    ready = Barrier(8)

    def upgrade():
        ready.wait(timeout=10)
        migrate_project_store(tmp_path)

    with ThreadPoolExecutor(max_workers=8) as executor:
        futures = [executor.submit(upgrade) for _ in range(8)]
        for future in futures:
            future.result(timeout=30)

    with Store(tmp_path).connect() as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
    assert (tmp_path / f"project.sqlite.pre-schema-v{SCHEMA_VERSION}.bak").is_file()
