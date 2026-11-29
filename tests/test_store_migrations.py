from __future__ import annotations

import sqlite3

import pytest

from scan2cad_recovery.store import Store, migrate_project_store
pytestmark = pytest.mark.unit


def test_legacy_schema_migration_is_idempotent_and_preserves_rows(tmp_path):
    root = tmp_path / "legacy"
    root.mkdir()
    db = root / "project.sqlite"
    with sqlite3.connect(db) as connection:
        connection.execute(
            "CREATE TABLE calibrations(asset_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, "
            "scale REAL NOT NULL, reference_id TEXT NOT NULL, created_at TEXT NOT NULL)"
        )
        connection.execute(
            "INSERT INTO calibrations VALUES('asset-a','project-a',2.5,'ref-a','2026-01-01')"
        )

    with pytest.raises(RuntimeError, match="DATABASE_SCHEMA_MIGRATION_REQUIRED"):
        Store(root)
    migrate_project_store(root)
    migrate_project_store(root)

    with sqlite3.connect(db) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 1
        row = connection.execute(
            "SELECT asset_id,scale,evidence_json FROM calibrations"
        ).fetchone()
        assert row[:2] == ("asset-a", 2.5)
        assert "USER_DIRECT_SCALE" in row[2]


def test_unknown_future_schema_fails_before_mutating_database(tmp_path):
    root = tmp_path / "future"
    root.mkdir()
    db = root / "project.sqlite"
    with sqlite3.connect(db) as connection:
        connection.execute("CREATE TABLE future_data(value TEXT NOT NULL)")
        connection.execute("INSERT INTO future_data VALUES('keep')")
        connection.execute("PRAGMA user_version=99")

    with pytest.raises(RuntimeError, match="DATABASE_SCHEMA_TOO_NEW"):
        Store(root)

    with sqlite3.connect(db) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 99
        assert connection.execute("SELECT value FROM future_data").fetchone()[0] == "keep"
        assert connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='projects'"
        ).fetchone() is None


def test_legacy_project_snapshot_and_migration_preserve_working_records(tmp_path):
    root = tmp_path / "legacy-project"
    store = Store(root)
    with store.connect() as connection:
        connection.execute("INSERT INTO projects VALUES('p','legacy',7,'2026-01-01')")
        connection.execute("INSERT INTO assets VALUES('a','p','ply','raw/a.ply','h','scan.ply','2026-01-01')")
        connection.execute("INSERT INTO calibrations(asset_id,project_id,scale,reference_id,created_at) VALUES('a','p',1.0,'ref','2026-01-01')")
        connection.execute("INSERT INTO reference_photos VALUES('photo','p','photos/p.jpg','photo-h','p.jpg','image/jpeg',8,6,'2026-01-01')")
        connection.execute("INSERT INTO photo_annotations VALUES('annotation','p','photo',7,'{}','2026-01-01')")
        connection.execute("INSERT INTO artifacts VALUES('artifact','p','candidate','cad_document','artifacts/a.json','artifact-h','2026-01-01')")
        connection.execute("INSERT INTO workflows VALUES('workflow','p','MULTISCAN_REGISTRATION','REVIEW_REQUIRED','MULTISCAN_REVIEW','{}','2026-01-01','2026-01-01')")
        connection.execute("ALTER TABLE calibrations DROP COLUMN evidence_json")
        connection.execute("PRAGMA user_version=0")

    with pytest.raises(RuntimeError, match="DATABASE_SCHEMA_MIGRATION_REQUIRED"):
        Store(root)
    migrate_project_store(root)

    with sqlite3.connect(root / "project.sqlite") as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 1
        assert connection.execute("SELECT revision FROM projects WHERE id='p'").fetchone() == (7,)
        assert connection.execute("SELECT id FROM reference_photos WHERE id='photo'").fetchone() == ("photo",)
        assert connection.execute("SELECT id FROM photo_annotations WHERE id='annotation'").fetchone() == ("annotation",)
        assert connection.execute("SELECT id FROM artifacts WHERE id='artifact'").fetchone() == ("artifact",)
        assert connection.execute("SELECT id FROM workflows WHERE id='workflow'").fetchone() == ("workflow",)

    snapshot = root / "project.sqlite.pre-schema-v1.bak"
    assert snapshot.is_file()
    with sqlite3.connect(snapshot) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 0
        assert connection.execute("SELECT id FROM workflows WHERE id='workflow'").fetchone() == ("workflow",)
        assert "evidence_json" not in {row[1] for row in connection.execute("PRAGMA table_info(calibrations)")}
