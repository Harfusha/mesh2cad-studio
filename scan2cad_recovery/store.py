"""SQLite revision CAS and immutable project file ownership."""

from __future__ import annotations
from contextlib import contextmanager
from pathlib import Path
import hashlib, json, secrets, sqlite3, os, tempfile, re
from datetime import datetime, timezone
from .artifact_registry import (
    ALLOWED_RELATIVE_PATH,
    artifact_type_for_path,
    max_bytes_for_path,
)
from .importers import MAX_BYTES
from .path_policy import _is_symlink_or_junction, open_confined

CAD_ARTIFACT_MAX_BYTES = 100_000_000
STEP_ARTIFACT_MAX_BYTES = 256 * 1024 * 1024
SCHEMA_VERSION = 1
SQLITE_BUSY_TIMEOUT_SECONDS = 15


def _artifact_size_ceiling(relative):
    artifact_type = artifact_type_for_path(relative)
    if artifact_type and artifact_type.name == "raw_scan":
        return MAX_BYTES
    if artifact_type and artifact_type.name == "cad_step":
        return STEP_ARTIFACT_MAX_BYTES
    if artifact_type and artifact_type.name in (
        "design_candidate",
        "cad_mesh",
        "cad_document",
    ):
        return CAD_ARTIFACT_MAX_BYTES
    return max_bytes_for_path(relative)


def utc():
    return datetime.now(timezone.utc).isoformat()


def sha(data: bytes):
    return hashlib.sha256(data).hexdigest()


def ident(prefix: str):
    return prefix + "-" + secrets.token_hex(12)


class Conflict(ValueError):
    pass


class Corrupt(ValueError):
    pass


class Store:
    def __init__(self, root: Path | str, *, _allow_schema_migration: bool = False):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.db = self.root / "project.sqlite"
        with self.connect() as c:
            version = c.execute("PRAGMA user_version").fetchone()[0]
            if version > SCHEMA_VERSION:
                raise RuntimeError("DATABASE_SCHEMA_TOO_NEW")
            has_schema = c.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' LIMIT 1"
            ).fetchone()
            if version < SCHEMA_VERSION and has_schema and not _allow_schema_migration:
                raise RuntimeError("DATABASE_SCHEMA_MIGRATION_REQUIRED")
            if version < SCHEMA_VERSION and has_schema:
                self._snapshot_before_migration(c)
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript("""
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
            CREATE TABLE IF NOT EXISTS calibrations(asset_id TEXT PRIMARY KEY REFERENCES assets(id),project_id TEXT NOT NULL REFERENCES projects(id),scale REAL NOT NULL,reference_id TEXT NOT NULL,created_at TEXT NOT NULL);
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
            CREATE INDEX IF NOT EXISTS idx_projects_created ON projects(created_at,id);
            CREATE INDEX IF NOT EXISTS idx_events_project_seq ON events(project_id,sequence);
            CREATE INDEX IF NOT EXISTS idx_workflows_project ON workflows(project_id);
            CREATE INDEX IF NOT EXISTS idx_questions_project ON questions(project_id);
            CREATE INDEX IF NOT EXISTS idx_constraints_project ON constraints(project_id);
            CREATE INDEX IF NOT EXISTS idx_assets_project ON assets(project_id);
            CREATE INDEX IF NOT EXISTS idx_artifacts_candidate ON artifacts(project_id,candidate_id);
            CREATE INDEX IF NOT EXISTS idx_photo_annotations_photo ON photo_annotations(project_id,photo_id,revision);
            """)
            # Versioned, idempotent migrations run after the idempotent base
            # table declarations. Keep every migration inside one SQLite
            # transaction and set user_version only after all steps succeed.
            c.execute("BEGIN IMMEDIATE")
            columns = {r["name"] for r in c.execute("PRAGMA table_info(calibrations)")}
            if "evidence_json" not in columns:
                c.execute(
                    """ALTER TABLE calibrations ADD COLUMN evidence_json TEXT NOT NULL DEFAULT '{"method":"USER_DIRECT_SCALE","uncertainty":"UNKNOWN"}'"""
                )
            c.execute(f"PRAGMA user_version={SCHEMA_VERSION}")

    def _snapshot_before_migration(self, connection):
        snapshot = self.root / f"project.sqlite.pre-schema-v{SCHEMA_VERSION}.bak"
        if snapshot.exists():
            is_valid = False
            check_conn = None
            try:
                check_conn = sqlite3.connect(
                    f"file:{snapshot.resolve()}?mode=ro", uri=True
                )
                row = check_conn.execute("PRAGMA integrity_check").fetchone()
                if row and row[0] == "ok":
                    is_valid = True
            except Exception:
                is_valid = False
            finally:
                if check_conn is not None:
                    check_conn.close()
            if is_valid:
                return
            try:
                snapshot.unlink()
            except OSError:
                pass
        try:
            descriptor = os.open(
                snapshot,
                os.O_CREAT
                | (os.O_TRUNC if snapshot.exists() else os.O_EXCL)
                | os.O_WRONLY,
                0o600,
            )
            os.close(descriptor)
        except FileExistsError as exc:
            raise RuntimeError("DATABASE_SCHEMA_SNAPSHOT_ALREADY_EXISTS") from exc
        try:
            with sqlite3.connect(snapshot) as destination:
                connection.backup(destination)
        except Exception as exc:
            try:
                snapshot.unlink()
            except OSError:
                pass
            raise RuntimeError("DATABASE_SCHEMA_SNAPSHOT_FAILED") from exc

    @contextmanager
    def connect(self):
        c = sqlite3.connect(self.db, timeout=SQLITE_BUSY_TIMEOUT_SECONDS)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys=ON")
        c.execute(f"PRAGMA busy_timeout={SQLITE_BUSY_TIMEOUT_SECONDS * 1000}")
        try:
            yield c
            c.commit()
        except:
            c.rollback()
            raise
        finally:
            c.close()

    @contextmanager
    def transaction(self):
        # Reserve the SQLite write lock BEFORE checking expected_revision.
        # Concurrent updates must fail via revision CAS, not SQLITE_BUSY.
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            yield c

    def project(self, c, id):
        r = c.execute("SELECT * FROM projects WHERE id=?", (id,)).fetchone()
        if r is None:
            raise KeyError("PROJECT_NOT_FOUND")
        return dict(r)

    def check(self, c, id, expected):
        project = self.project(c, id)
        if project["revision"] != expected:
            raise Conflict("PROJECT_REVISION_CONFLICT")
        return project

    def bump(self, c, id, rev):
        result = c.execute(
            "UPDATE projects SET revision=revision+1 WHERE id=? AND revision=?",
            (id, rev),
        )
        if result.rowcount != 1:
            raise Conflict("PROJECT_REVISION_CONFLICT")
        return rev + 1

    def event(self, c, project_id, kind, detail):
        c.execute(
            "INSERT INTO events(project_id,type,payload,created_at) VALUES(?,?,?,?)",
            (project_id, kind, json.dumps(detail, sort_keys=True), utc()),
        )

    def row(self, c, table, id, project_id):
        if table not in (
            "assets",
            "proposals",
            "design_proposals",
            "artifacts",
            "workflows",
            "questions",
            "constraints",
            "reference_photos",
        ):
            raise ValueError("BAD_TABLE")
        item = c.execute(
            f"SELECT * FROM {table} WHERE id=? AND project_id=?", (id, project_id)
        ).fetchone()
        if item is None:
            raise KeyError("NOT_FOUND")
        return dict(item)

    def path(self, project_id, relative):
        # Asset names and path components are *generated IDs*, not user-supplied paths.
        if not ALLOWED_RELATIVE_PATH.fullmatch(relative):
            raise Corrupt("UNSAFE_STORED_PATH")
        if not re.fullmatch(r"project-[a-f0-9]{24}", project_id):
            raise Corrupt("UNSAFE_PROJECT_ID")
        root = self.root / "project_files" / project_id
        target = root / relative
        current = self.root
        for part in target.relative_to(self.root).parts:
            current = current / part
            if _is_symlink_or_junction(current):
                raise Corrupt("SYMLINKED_WORKSPACE_PATH")
        if not target.resolve(strict=False).is_relative_to(root.resolve(strict=False)):
            raise Corrupt("UNSAFE_WORKSPACE_ESCAPE")
        return target

    def read_checked(self, project_id, relative, digest):
        path = self.path(project_id, relative)
        # An externally modified project file must not trigger an unbounded
        # read into the API's address space before SHA verification.
        ceiling = _artifact_size_ceiling(relative)
        try:
            fd = open_confined(path, self.root, os.O_RDONLY)
            with os.fdopen(fd, "rb") as f:
                size = os.fstat(f.fileno()).st_size
                if size > ceiling:
                    raise Corrupt("REFERENCED_FILE_SIZE_LIMIT")
                raw = f.read(size + 1)
                if len(raw) != size or os.fstat(f.fileno()).st_size != size:
                    raise Corrupt("REFERENCED_FILE_HASH_MISMATCH")
        except FileNotFoundError as exc:
            raise Corrupt("REFERENCED_FILE_MISSING") from exc
        except OSError as exc:
            raise Corrupt("UNSAFE_STORED_PATH") from exc
        if sha(raw) != digest:
            raise Corrupt("REFERENCED_FILE_HASH_MISMATCH")
        return raw

    def verify_checked(self, project_id, relative, digest):
        """Verify a stored artifact without loading its full payload into memory."""
        path = self.path(project_id, relative)
        ceiling = _artifact_size_ceiling(relative)
        try:
            fd = open_confined(path, self.root, os.O_RDONLY)
            with os.fdopen(fd, "rb") as f:
                if os.fstat(f.fileno()).st_size > ceiling:
                    raise Corrupt("REFERENCED_FILE_SIZE_LIMIT")
                hasher = hashlib.sha256()
                total = 0
                while True:
                    chunk = f.read(1024 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > ceiling:
                        raise Corrupt("REFERENCED_FILE_SIZE_LIMIT")
                    hasher.update(chunk)
        except FileNotFoundError as exc:
            raise Corrupt("REFERENCED_FILE_MISSING") from exc
        except OSError as exc:
            raise Corrupt("UNSAFE_STORED_PATH") from exc
        if hasher.hexdigest() != digest:
            raise Corrupt("REFERENCED_FILE_HASH_MISMATCH")
        return total

    def publish(self, project_id, relative, raw):
        # Write a private same-filesystem temporary file first, fsync, then
        # link it into the final *unique* name (no accidental overwrite).
        # A crash before publication cannot expose a partial final artifact.
        # An orphan temp/link after an abrupt power loss is reported by audit.
        path = self.path(project_id, relative)
        path.parent.mkdir(parents=True, exist_ok=True)
        path = self.path(project_id, relative)  # recheck after directory creation
        ceiling = _artifact_size_ceiling(relative)
        source = Path(raw) if isinstance(raw, (str, os.PathLike)) else None
        if source is not None:
            if not source.is_file() or source.stat().st_size > ceiling:
                raise Corrupt("ARTIFACT_SIZE_LIMIT")
        elif len(raw) > ceiling:
            raise Corrupt("ARTIFACT_SIZE_LIMIT")
        fd, staged = tempfile.mkstemp(prefix=".s2c-pending-", dir=path.parent)
        digest = hashlib.sha256()
        try:
            with os.fdopen(fd, "wb") as f:
                if source is None:
                    f.write(raw)
                    digest.update(raw)
                else:
                    copied = 0
                    with source.open("rb") as src:
                        for chunk in iter(lambda: src.read(1024 * 1024), b""):
                            copied += len(chunk)
                            if copied > ceiling:
                                raise Corrupt("ARTIFACT_SIZE_LIMIT")
                            f.write(chunk)
                            digest.update(chunk)
                    if copied != source.stat().st_size:
                        raise Corrupt("ARTIFACT_SOURCE_CHANGED")
                f.flush()
                os.fsync(f.fileno())
            # NTFS hardlinks need target and stage on the same filesystem.
            # Link must FAIL rather than replace an existing destination.
            os.link(staged, path)
        finally:
            Path(staged).unlink(missing_ok=True)
        return digest.hexdigest()


def migrate_project_store(root: Path | str) -> Store:
    """Upgrade an existing project database explicitly, preserving a backup."""
    return Store(root, _allow_schema_migration=True)
