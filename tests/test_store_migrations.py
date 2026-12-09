from __future__ import annotations

import json
from pathlib import Path
import sqlite3

import pytest

from scan2cad_recovery.store import Store
from scan2cad_recovery.store_schema import (
    SCHEMA_VERSION,
    _schema_version,
    migrate_project_store,
)
pytestmark = pytest.mark.unit


def test_upgrade_v2_indexes_only_studio_stage_history(tmp_path: Path) -> None:
    store = Store(tmp_path)
    with store.connect() as connection:
        connection.execute("INSERT INTO projects VALUES('p','project',1,'2026-01-01')")
        connection.executemany(
            "INSERT INTO events(project_id,type,payload,created_at) VALUES('p',?,?,'2026-01-01')",
            [
                ("STUDIO_STAGE_TRANSITION", '{"stage":"clean"}'),
                ("STUDIO_STAGE_TRANSITION", '{"stage":"cad"}'),
                ("UNRELATED_EVENT", '{}'),
            ],
        )
        connection.execute("DROP INDEX IF EXISTS idx_events_studio_stage")
        connection.execute("PRAGMA user_version=2")

    migrate_project_store(tmp_path)
    query = (
        "SELECT payload, created_at FROM events "
        "WHERE project_id=? AND type='STUDIO_STAGE_TRANSITION' ORDER BY sequence DESC LIMIT 1"
    )
    with Store(tmp_path).connect() as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 3
        assert connection.execute(query, ("p",)).fetchone()[0] == '{"stage":"cad"}'
        plan = connection.execute("EXPLAIN QUERY PLAN " + query, ("p",)).fetchall()
        assert any("idx_events_studio_stage" in row[3] for row in plan)
        assert connection.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 3

    with sqlite3.connect(tmp_path / "project.sqlite.pre-schema-v3.bak") as backup:
        assert backup.execute("PRAGMA user_version").fetchone()[0] == 2
        assert backup.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 3


def test_schema_version_rejects_invalid_sqlite_value():
    class Cursor:
        @staticmethod
        def fetchone():
            return ("invalid",)

    class Connection:
        @staticmethod
        def execute(query):
            assert query == "PRAGMA user_version"
            return Cursor()

    with pytest.raises(RuntimeError, match="DATABASE_SCHEMA_VERSION_INVALID"):
        _schema_version(Connection())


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
        assert connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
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
        assert connection.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION
        assert connection.execute("SELECT revision FROM projects WHERE id='p'").fetchone() == (7,)
        assert connection.execute("SELECT id FROM reference_photos WHERE id='photo'").fetchone() == ("photo",)
        assert connection.execute("SELECT id FROM photo_annotations WHERE id='annotation'").fetchone() == ("annotation",)
        assert connection.execute("SELECT id FROM artifacts WHERE id='artifact'").fetchone() == ("artifact",)
        assert connection.execute("SELECT id FROM workflows WHERE id='workflow'").fetchone() == ("workflow",)

    snapshot = root / f"project.sqlite.pre-schema-v{SCHEMA_VERSION}.bak"
    assert snapshot.is_file()
    with sqlite3.connect(snapshot) as connection:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 0
        assert connection.execute("SELECT id FROM workflows WHERE id='workflow'").fetchone() == ("workflow",)
        assert "evidence_json" not in {row[1] for row in connection.execute("PRAGMA table_info(calibrations)")}


def test_open_current_store_does_not_run_schema_writes(tmp_path, monkeypatch):
    Store(tmp_path)
    connect = sqlite3.connect

    def read_only_schema(*args, **kwargs):
        connection = connect(*args, **kwargs)

        def authorize(action, name, value, *_):
            if action in (sqlite3.SQLITE_CREATE_TABLE, sqlite3.SQLITE_CREATE_INDEX, sqlite3.SQLITE_ALTER_TABLE):
                return sqlite3.SQLITE_DENY
            if action == sqlite3.SQLITE_PRAGMA and name == "user_version" and value is not None:
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        connection.set_authorizer(authorize)
        return connection

    monkeypatch.setattr(sqlite3, "connect", read_only_schema)
    Store(tmp_path)


def test_failed_migration_rolls_back_all_schema_changes(tmp_path):
    db = tmp_path / "project.sqlite"
    with sqlite3.connect(db) as connection:
        connection.execute("CREATE TABLE photo_annotations (id TEXT PRIMARY KEY)")

    with pytest.raises(sqlite3.OperationalError, match="project_id"):
        migrate_project_store(tmp_path)

    with sqlite3.connect(db) as connection:
        assert connection.execute("PRAGMA user_version").fetchone() == (0,)
        assert connection.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall() == [
            ("photo_annotations",),
        ]
    assert (tmp_path / f"project.sqlite.pre-schema-v{SCHEMA_VERSION}.bak").is_file()


def test_upgrade_v1_canonicalizes_persisted_multiscan_workflow(tmp_path):
    store = Store(tmp_path)
    identity = [[int(i == j) for j in range(4)] for i in range(4)]
    payload = {
        "sources": [{"asset_id": "scan-a"}, {"asset_id": "scan-b"}],
        "transforms": [identity],
        "pairwise": [{"moving_asset_id": "scan-b", "reason": "AMBIGUOUS"}],
    }
    with store.connect() as connection:
        connection.execute("INSERT INTO projects VALUES('p','project',7,'2026-01-01')")
        connection.execute(
            "INSERT INTO workflows VALUES('w','p','MULTISCAN_REGISTRATION','REVIEW_REQUIRED',NULL,?,'2026-01-01','2026-01-01')",
            (json.dumps(payload),),
        )
        connection.execute("PRAGMA user_version=1")

    migrate_project_store(tmp_path)
    with Store(tmp_path).connect() as connection:
        current = json.loads(connection.execute("SELECT payload FROM workflows WHERE id='w'").fetchone()[0])
        assert connection.execute("SELECT revision FROM projects WHERE id='p'").fetchone()[0] == 7

    assert current["transforms"] == [identity, None]
    assert current["initial_transforms"] == [identity, None]
    assert current["unresolved_asset_ids"] == ["scan-b"]
    assert current["next_action"] == "ADJUST_UNRESOLVED_VIEWS"
    assert current["alignment_views"][1]["reason"] == "AMBIGUOUS"
    assert current["alignment_views"][1]["source_id"] == "scan-b"
    assert not ({"asset_id", "anchor_asset_id", "transform"} & current["alignment_views"][1].keys())
