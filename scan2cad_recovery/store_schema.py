"""Canonical project database schema and one-time upgrades."""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

from .multiscan_state import alignment_view_records

SCHEMA_VERSION = 3
SQLITE_BUSY_TIMEOUT_SECONDS = 15
_STUDIO_STAGE_INDEX = (
    "CREATE INDEX IF NOT EXISTS idx_events_studio_stage ON events(project_id,sequence) "
    "WHERE type='STUDIO_STAGE_TRANSITION'"
)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS projects(id TEXT PRIMARY KEY,name TEXT NOT NULL,revision INTEGER NOT NULL,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS assets(id TEXT PRIMARY KEY,project_id TEXT NOT NULL,kind TEXT NOT NULL,
    relative_path TEXT NOT NULL,sha256 TEXT NOT NULL,original_name TEXT NOT NULL,created_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id));
CREATE TABLE IF NOT EXISTS reference_photos(id TEXT PRIMARY KEY,project_id TEXT NOT NULL,
    relative_path TEXT NOT NULL,sha256 TEXT NOT NULL,original_name TEXT NOT NULL,
    media_type TEXT NOT NULL,width INTEGER NOT NULL,height INTEGER NOT NULL,created_at TEXT NOT NULL,
    UNIQUE(project_id,sha256),
    FOREIGN KEY(project_id) REFERENCES projects(id));
CREATE TABLE IF NOT EXISTS photo_annotations(id TEXT PRIMARY KEY,project_id TEXT NOT NULL,
    photo_id TEXT NOT NULL,revision INTEGER NOT NULL,document TEXT NOT NULL,created_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id),
    FOREIGN KEY(photo_id) REFERENCES reference_photos(id));
CREATE TABLE IF NOT EXISTS calibrations(asset_id TEXT PRIMARY KEY REFERENCES assets(id),project_id TEXT NOT NULL REFERENCES projects(id),scale REAL NOT NULL,reference_id TEXT NOT NULL,created_at TEXT NOT NULL,
    evidence_json TEXT NOT NULL DEFAULT '{"method":"USER_DIRECT_SCALE","uncertainty":"UNKNOWN"}');
CREATE TABLE IF NOT EXISTS design_proposals(id TEXT PRIMARY KEY,project_id TEXT NOT NULL,asset_id TEXT NOT NULL,relative_path TEXT NOT NULL,
    sha256 TEXT NOT NULL,source_sha256 TEXT NOT NULL,scale REAL NOT NULL,created_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id),FOREIGN KEY(asset_id) REFERENCES assets(id));
CREATE TABLE IF NOT EXISTS proposals(id TEXT PRIMARY KEY,project_id TEXT NOT NULL,asset_id TEXT NOT NULL,relative_path TEXT NOT NULL,
    sha256 TEXT NOT NULL,source_sha256 TEXT NOT NULL,scale REAL NOT NULL,created_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id),FOREIGN KEY(asset_id) REFERENCES assets(id));
CREATE TABLE IF NOT EXISTS registrations(asset_id TEXT PRIMARY KEY REFERENCES assets(id),id TEXT NOT NULL UNIQUE,
    project_id TEXT NOT NULL REFERENCES projects(id),relative_path TEXT NOT NULL,sha256 TEXT NOT NULL,
    source_sha256 TEXT NOT NULL,scale REAL NOT NULL,reference_id TEXT NOT NULL,created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS artifacts(id TEXT PRIMARY KEY,project_id TEXT NOT NULL,candidate_id TEXT NOT NULL,kind TEXT NOT NULL,relative_path TEXT NOT NULL,sha256 TEXT NOT NULL,created_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id));
CREATE TABLE IF NOT EXISTS events(sequence INTEGER PRIMARY KEY AUTOINCREMENT,project_id TEXT NOT NULL,type TEXT NOT NULL,payload TEXT NOT NULL,created_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id));
CREATE TABLE IF NOT EXISTS workflows(id TEXT PRIMARY KEY,project_id TEXT NOT NULL,type TEXT NOT NULL,status TEXT NOT NULL,current_step TEXT,payload TEXT NOT NULL,created_at TEXT NOT NULL,updated_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id));
CREATE TABLE IF NOT EXISTS questions(id TEXT PRIMARY KEY,project_id TEXT NOT NULL,workflow_id TEXT,prompt TEXT NOT NULL,status TEXT NOT NULL,options TEXT,answer TEXT,created_at TEXT NOT NULL,resolved_at TEXT,
    FOREIGN KEY(project_id) REFERENCES projects(id));
CREATE TABLE IF NOT EXISTS constraints(id TEXT PRIMARY KEY,project_id TEXT NOT NULL,type TEXT NOT NULL,target TEXT NOT NULL,operator TEXT NOT NULL,value TEXT,source TEXT NOT NULL,description TEXT,created_at TEXT NOT NULL,
    FOREIGN KEY(project_id) REFERENCES projects(id));
CREATE INDEX IF NOT EXISTS idx_events_project_seq ON events(project_id,sequence);
CREATE INDEX IF NOT EXISTS idx_workflows_project ON workflows(project_id);
CREATE INDEX IF NOT EXISTS idx_questions_project ON questions(project_id);
CREATE INDEX IF NOT EXISTS idx_constraints_project ON constraints(project_id);
CREATE INDEX IF NOT EXISTS idx_assets_project ON assets(project_id);
CREATE INDEX IF NOT EXISTS idx_artifacts_candidate ON artifacts(project_id,candidate_id);
CREATE INDEX IF NOT EXISTS idx_photo_annotations_photo ON photo_annotations(project_id,photo_id,revision);
"""


@contextmanager
def connect_database(db: Path) -> Iterator[sqlite3.Connection]:
    with closing(
        sqlite3.connect(db, timeout=SQLITE_BUSY_TIMEOUT_SECONDS)
    ) as connection:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys=ON")
        with connection:
            yield connection


def _schema_version(connection: sqlite3.Connection) -> int:
    row = connection.execute("PRAGMA user_version").fetchone()
    if row is None or not isinstance(row[0], int) or isinstance(row[0], bool):
        raise RuntimeError("DATABASE_SCHEMA_VERSION_INVALID")
    version = row[0]
    if version > SCHEMA_VERSION:
        raise RuntimeError("DATABASE_SCHEMA_TOO_NEW")
    return version


def _has_tables(connection: sqlite3.Connection) -> bool:
    return (
        connection.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name NOT GLOB 'sqlite_*' LIMIT 1"
        ).fetchone()
        is not None
    )


def _backup_before_upgrade(db: Path) -> None:
    snapshot = db.with_name(f"{db.name}.pre-schema-v{SCHEMA_VERSION}.bak")
    descriptor, filename = tempfile.mkstemp(dir=db.parent, prefix=f".{snapshot.name}.")
    os.close(descriptor)
    temporary = Path(filename)
    try:
        # The writer holds a RESERVED lock. Use a second, read-only connection
        # so SQLite can back up the committed state while writes are excluded.
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as source:
            with closing(sqlite3.connect(temporary)) as destination:
                source.backup(destination)
        temporary.replace(snapshot)
    except (OSError, sqlite3.Error) as exc:
        raise RuntimeError("DATABASE_SCHEMA_SNAPSHOT_FAILED") from exc
    finally:
        temporary.unlink(missing_ok=True)


def _create_schema(connection: sqlite3.Connection) -> None:
    # executescript would commit the open transaction before running DDL.
    for statement in _SCHEMA.strip().rstrip(";").split(";"):
        connection.execute(statement)


def _upgrade_v0(connection: sqlite3.Connection) -> None:
    _create_schema(connection)
    columns = {
        row["name"] for row in connection.execute("PRAGMA table_info(calibrations)")
    }
    if "evidence_json" not in columns:
        connection.execute(
            """ALTER TABLE calibrations ADD COLUMN evidence_json TEXT NOT NULL DEFAULT '{"method":"USER_DIRECT_SCALE","uncertainty":"UNKNOWN"}'"""
        )


def _upgrade_v1(connection: sqlite3.Connection) -> None:
    rows = connection.execute(
        "SELECT id, status, payload FROM workflows WHERE type='MULTISCAN_REGISTRATION'"
    ).fetchall()
    for row in rows:
        try:
            payload = json.loads(row["payload"])
        except json.JSONDecodeError:
            continue
        if not isinstance(payload, dict):
            continue
        sources = payload.get("sources")
        transforms = payload.get("transforms")
        if (
            not sources
            or not isinstance(sources, list)
            or not isinstance(transforms, list)
        ):
            continue
        if not all(
            isinstance(source, dict) and isinstance(source.get("asset_id"), str)
            for source in sources
        ):
            continue
        source_ids = [source["asset_id"] for source in sources]
        initial = payload.get("initial_transforms", transforms)
        if not isinstance(initial, list) or max(len(transforms), len(initial)) > len(
            sources
        ):
            continue

        original = json.dumps(payload, sort_keys=True)
        for key, matrices in (
            ("transforms", transforms),
            ("initial_transforms", initial),
        ):
            payload[key] = matrices + [None] * (len(sources) - len(matrices))
        unresolved = [
            source_id
            for source_id, matrix in zip(source_ids, payload["transforms"], strict=True)
            if matrix is None
        ]
        payload.setdefault("unresolved_asset_ids", unresolved)
        payload.setdefault(
            "initial_unresolved_asset_ids",
            [
                source_id
                for source_id, matrix in zip(
                    source_ids, payload["initial_transforms"], strict=True
                )
                if matrix is None
            ],
        )
        if row["status"] == "REVIEW_REQUIRED" and payload.get("next_action") is None:
            payload["next_action"] = (
                "ADJUST_UNRESOLVED_VIEWS"
                if unresolved
                else "REVIEW_ALIGNMENT_AND_CONFIRM"
            )

        pairwise = payload.setdefault("pairwise", [])
        views = payload.get("alignment_views")
        if not isinstance(views, list):
            views = alignment_view_records(
                source_ids,
                payload["transforms"],
                [view for view in pairwise if isinstance(view, dict)]
                if isinstance(pairwise, list)
                else [],
            )
            payload["alignment_views"] = views
        for view in views:
            if not isinstance(view, dict):
                continue
            for alias, field in (
                ("asset_id", "source_id"),
                ("anchor_asset_id", "anchor_id"),
                ("transform", "transform_4x4"),
            ):
                if alias in view:
                    view.setdefault(field, view.pop(alias))

        updated = json.dumps(payload, sort_keys=True)
        if updated != original:
            connection.execute(
                "UPDATE workflows SET payload=? WHERE id=?", (updated, row["id"])
            )


def initialize_database(db: Path, *, upgrade: bool = False) -> None:
    with connect_database(db) as connection:
        if _schema_version(connection) == SCHEMA_VERSION:
            return

        # An empty file may be in the middle of initialization by another
        # process. Check again after taking SQLite's write lock.
        if _has_tables(connection) and not upgrade:
            if _schema_version(connection) == SCHEMA_VERSION:
                return
            raise RuntimeError("DATABASE_SCHEMA_MIGRATION_REQUIRED")

        connection.execute("BEGIN IMMEDIATE")
        version = _schema_version(connection)
        if version == SCHEMA_VERSION:
            return

        if _has_tables(connection):
            if not upgrade:
                raise RuntimeError("DATABASE_SCHEMA_MIGRATION_REQUIRED")
            _backup_before_upgrade(db)
            if version == 0:
                _upgrade_v0(connection)
            if version < 2:
                _upgrade_v1(connection)
        else:
            _create_schema(connection)
        connection.execute(_STUDIO_STAGE_INDEX)
        connection.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
        connection.commit()

        # Journal mode changes require their own lock after the schema commit.
        # A concurrent reader may keep the existing, valid journal mode.
        try:
            connection.execute("PRAGMA journal_mode=WAL").fetchone()
        except sqlite3.OperationalError as exc:
            if exc.sqlite_errorcode not in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                raise


def migrate_project_store(root: Path | str) -> None:
    """Prepare an existing store at application startup or during maintenance."""
    database = Path(root).resolve() / "project.sqlite"
    if database.is_file():
        initialize_database(database, upgrade=True)
