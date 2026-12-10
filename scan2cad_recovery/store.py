"""SQLite revision CAS and immutable project file ownership."""

from __future__ import annotations
from contextlib import contextmanager
from pathlib import Path
import sqlite3
import hashlib, json, secrets, os, tempfile, re
from datetime import datetime, timezone
from typing import Any, ContextManager, Generator
from .artifact_registry import (
    ALLOWED_RELATIVE_PATH,
    RAW_SCAN_MAX_BYTES as MAX_BYTES,
    artifact_type_for_path,
    max_bytes_for_path,
)
from .path_policy import _is_symlink_or_junction, open_confined
from .store_schema import connect_database, initialize_database

CAD_ARTIFACT_MAX_BYTES = 100_000_000
STEP_ARTIFACT_MAX_BYTES = 256 * 1024 * 1024


def _artifact_size_ceiling(relative: str) -> int:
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


def utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def ident(prefix: str) -> str:
    return prefix + "-" + secrets.token_hex(12)


class Conflict(ValueError):
    pass


class Corrupt(ValueError):
    pass


class Store:
    def __init__(self, root: Path | str):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.db = self.root / "project.sqlite"
        initialize_database(self.db)

    def connect(self) -> ContextManager[sqlite3.Connection]:
        return connect_database(self.db)

    @contextmanager
    def transaction(self) -> Generator[sqlite3.Connection, None, None]:
        # Reserve the SQLite write lock BEFORE checking expected_revision.
        # Concurrent updates must fail via revision CAS, not SQLITE_BUSY.
        with self.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            yield c

    def project(self, c: sqlite3.Connection, id: str) -> dict[str, Any]:
        r = c.execute("SELECT * FROM projects WHERE id=?", (id,)).fetchone()
        if r is None:
            raise KeyError("PROJECT_NOT_FOUND")
        return dict(r)

    def check(
        self, c: sqlite3.Connection, id: str, expected: int
    ) -> dict[str, Any]:
        project = self.project(c, id)
        if project["revision"] != expected:
            raise Conflict("PROJECT_REVISION_CONFLICT")
        return project

    def bump(self, c: sqlite3.Connection, id: str, rev: int) -> int:
        result = c.execute(
            "UPDATE projects SET revision=revision+1 WHERE id=? AND revision=?",
            (id, rev),
        )
        if result.rowcount != 1:
            raise Conflict("PROJECT_REVISION_CONFLICT")
        return rev + 1

    def event(
        self,
        c: sqlite3.Connection,
        project_id: str,
        kind: str,
        detail: dict[str, Any],
    ) -> str:
        created_at = utc()
        c.execute(
            "INSERT INTO events(project_id,type,payload,created_at) VALUES(?,?,?,?)",
            (project_id, kind, json.dumps(detail, sort_keys=True), created_at),
        )
        return created_at

    def row(
        self, c: sqlite3.Connection, table: str, id: str, project_id: str
    ) -> dict[str, Any]:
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

    def path(self, project_id: str, relative: str) -> Path:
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

    def read_checked(self, project_id: str, relative: str, digest: str) -> bytes:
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

    def verify_checked(self, project_id: str, relative: str, digest: str) -> int:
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

    def publish(
        self,
        project_id: str,
        relative: str,
        raw: bytes | str | os.PathLike[str],
        *,
        link_staged: bool = False,
    ) -> str:
        # Write a private same-filesystem temporary file first, fsync, then
        # link it into the final *unique* name (no accidental overwrite).
        # A crash before publication cannot expose a partial final artifact.
        # An orphan temp/link after an abrupt power loss is reported by audit.
        path = self.path(project_id, relative)
        path.parent.mkdir(parents=True, exist_ok=True)
        path = self.path(project_id, relative)  # recheck after directory creation
        ceiling = _artifact_size_ceiling(relative)
        if isinstance(raw, bytes):
            source = None
            raw_bytes: bytes | None = raw
        else:
            source = Path(raw)
            raw_bytes = None
        if source is not None:
            if not source.is_file() or source.stat().st_size > ceiling:
                raise Corrupt("ARTIFACT_SIZE_LIMIT")
        elif raw_bytes is not None and len(raw_bytes) > ceiling:
            raise Corrupt("ARTIFACT_SIZE_LIMIT")
        if link_staged:
            # An upload already owns a private file on the target filesystem.
            if source is None or not source.resolve().is_relative_to(self.root):
                raise Corrupt("UNSAFE_ARTIFACT_STAGING_PATH")
            fd = open_confined(source, self.root, os.O_RDWR | getattr(os, "O_BINARY", 0))
            with os.fdopen(fd, "r+b") as f:
                if os.fstat(f.fileno()).st_size > ceiling:
                    raise Corrupt("ARTIFACT_SIZE_LIMIT")
                digest = hashlib.file_digest(f, "sha256")
                os.fsync(f.fileno())
                os.link(source, path)
            return digest.hexdigest()

        fd, staged = tempfile.mkstemp(prefix=".s2c-pending-", dir=path.parent)
        digest = hashlib.sha256()
        try:
            with os.fdopen(fd, "wb") as f:
                if source is None:
                    assert raw_bytes is not None
                    f.write(raw_bytes)
                    digest.update(raw_bytes)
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
