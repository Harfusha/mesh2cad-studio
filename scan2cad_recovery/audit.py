"""Read-only SQLite / immutable Artifact Store integrity audit.

Runs on a *stopped* server or a read-only snapshot for consistent results.
Reports orphan files. Optional collection requires an explicit offline apply flag.
"""

from __future__ import annotations
import argparse, hashlib, json, re, sqlite3, stat, time
from pathlib import Path, PurePosixPath
from typing import Literal, NotRequired, Sequence, TypedDict
from .artifact_registry import artifact_type_for_path
from .store_schema import SCHEMA_VERSION


class AuditReport(TypedDict):
    status: Literal["PASS", "FAIL"]
    errors: list[str]
    warnings: list[str]
    verified_files: int
    project_count: NotRequired[int]
    referenced_files: NotRequired[int]


class OrphanArtifact(TypedDict):
    relative_path: str
    size: int
    mtime_ns: int
    device: int
    inode: int
    link_count: int


class CollectionReport(TypedDict, total=False):
    status: Literal["REFUSED", "REMOVED", "DRY_RUN", "PASS"]
    error: str
    audit: AuditReport
    path: str
    candidate_count: int
    removed_count: int
    candidates: list[str]
    removed: list[str]
    retained: list[dict[str, object]]
    applied: bool


def audit_workspace(root: Path) -> AuditReport:
    root = root.absolute()
    db = root / "project.sqlite"
    errors: list[str] = []
    warnings: list[str] = []
    referenced: set[Path] = set()
    if root.is_symlink() or not db.is_file() or db.is_symlink():
        return {
            "status": "FAIL",
            "errors": ["MISSING_OR_SYMLINKED_DATABASE"],
            "warnings": [],
            "verified_files": 0,
        }
    try:
        c = sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)
        c.row_factory = sqlite3.Row
        try:
            version = c.execute("PRAGMA user_version").fetchone()[0]
            if version != SCHEMA_VERSION:
                raise sqlite3.DatabaseError(f"UNSUPPORTED_DATABASE_SCHEMA:{version}")
            check = c.execute("PRAGMA integrity_check").fetchone()[0]
            if check != "ok":
                errors.append("SQLITE_INTEGRITY_FAILED:" + check[:200])
            fk = list(c.execute("PRAGMA foreign_key_check"))
            if fk:
                errors.append("SQLITE_FOREIGN_KEYS_INVALID")
            projects = c.execute("SELECT count(*) FROM projects").fetchone()[0]
            files: list[tuple[str, str, str, str]] = []
            for kind in (
                "assets",
                "reference_photos",
                "registrations",
                "proposals",
                "design_proposals",
                "artifacts",
            ):
                for row in c.execute(
                    f"SELECT project_id,relative_path,sha256 FROM {kind}"
                ):
                    files.append(
                        (kind, row["project_id"], row["relative_path"], row["sha256"])
                    )
        finally:
            c.close()
    except (sqlite3.Error, OSError) as e:
        return {
            "status": "FAIL",
            "errors": ["INVALID_DATABASE:" + str(e)[:200]],
            "warnings": [],
            "verified_files": 0,
        }
    validated = 0
    for kind, pid, rel, digest in files:
        if (
            not re.fullmatch(r"project-[a-f0-9]{24}", pid)
            or artifact_type_for_path(rel) is None
        ):
            errors.append("UNSAFE_DB_PATH:" + str(kind))
            continue
        path = root / "project_files" / pid / rel
        referenced.add(path)
        current = root
        unsafe = False
        for part in path.relative_to(root).parts:
            current = current / part
            if current.is_symlink():
                unsafe = True
                break
        if unsafe:
            errors.append("SYMLINKED_PATH:" + str(kind))
            continue
        try:
            if not path.is_file():
                raise ValueError("MISSING_FILE")
            with path.open("rb") as stream:
                hasher = hashlib.sha256()
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    hasher.update(chunk)
            if hasher.hexdigest() != digest:
                raise ValueError("HASH_MISMATCH")
            validated += 1
        except (OSError, ValueError) as e:
            errors.append(f"{kind}:{e}")
    assets = root / "project_files"
    if assets.exists():
        for path in assets.rglob("*"):
            if path.is_symlink():
                errors.append("SYMLINK_IN_PROJECT_FILES")
                continue
            if path.is_file() and path not in referenced:
                warnings.append("ORPHAN_FILE:" + str(path.relative_to(root)))
    return {
        "status": "PASS" if not errors else "FAIL",
        "project_count": projects,
        "referenced_files": len(files),
        "verified_files": validated,
        "errors": errors,
        "warnings": warnings,
    }


def _path_is_safe_regular_file(root: Path, relative: str) -> Path | None:
    parts = PurePosixPath(relative)
    if (
        len(parts.parts) < 4
        or parts.parts[0] != "project_files"
        or not re.fullmatch(r"project-[a-f0-9]{24}", parts.parts[1])
        or str(parts) != relative
        or ".." in parts.parts
        or "." in parts.parts
    ):
        return None
    current = root
    for part in parts.parts:
        current = current / part
        try:
            mode = current.lstat().st_mode
        except OSError:
            return None
        if stat.S_ISLNK(mode):
            return None
    return current if stat.S_ISREG(mode) else None


def _history_reference_tokens(relative: str) -> set[str]:
    parts = PurePosixPath(relative).parts
    tokens = {relative, "/".join(parts[1:]), "/".join(parts[2:])}
    tokens.update(
        re.findall(
            r"(?:asset|photo|cad|design|proposal|dprop|reg)-[a-f0-9]{24}", relative
        )
    )
    return tokens


def _database_history_references(
    connection: sqlite3.Connection, candidates: list[OrphanArtifact]
) -> set[str]:
    token_map = {
        item["relative_path"]: _history_reference_tokens(item["relative_path"])
        for item in candidates
    }
    referenced = set()
    tables = [
        row[0]
        for row in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )
    ]
    for table in tables:
        quoted_table = '"' + table.replace('"', '""') + '"'
        columns = [
            row[1] for row in connection.execute(f"PRAGMA table_info({quoted_table})")
        ]
        if not columns:
            continue
        quoted_columns = ",".join(
            '"' + name.replace('"', '""') + '"' for name in columns
        )
        for row in connection.execute(f"SELECT {quoted_columns} FROM {quoted_table}"):
            for value in row:
                if not isinstance(value, (str, bytes)):
                    continue
                for relative, tokens in token_map.items():
                    if relative in referenced:
                        continue
                    if any(
                        (
                            token.encode("utf-8") in value
                            if isinstance(value, bytes)
                            else token in value
                        )
                        for token in tokens
                    ):
                        referenced.add(relative)
    return referenced


def collect_orphan_artifacts(
    root: Path, *, apply: bool = False, minimum_age_seconds: int = 7 * 24 * 60 * 60
) -> CollectionReport:
    """Dry-run registry-approved orphan collection; apply only while server is stopped."""
    root = root.absolute()
    db = root / "project.sqlite"
    if (
        not isinstance(minimum_age_seconds, int)
        or isinstance(minimum_age_seconds, bool)
        or minimum_age_seconds < 0
    ):
        return {"status": "REFUSED", "error": "INVALID_MINIMUM_AGE"}
    if root.is_symlink() or not db.is_file() or db.is_symlink():
        return {"status": "REFUSED", "error": "MISSING_OR_SYMLINKED_DATABASE"}
    initial = audit_workspace(root)
    if initial["status"] != "PASS":
        return {
            "status": "REFUSED",
            "error": "WORKSPACE_AUDIT_FAILED",
            "audit": initial,
        }
    try:
        connection = sqlite3.connect(db, timeout=2)
        connection.execute("PRAGMA busy_timeout=2000")
        connection.execute("BEGIN IMMEDIATE")
        # Recheck after acquiring the write reservation; writers cannot add a
        # reference between this audit, the history scan, and deletion.
        current = audit_workspace(root)
        if current["status"] != "PASS":
            connection.rollback()
            connection.close()
            return {
                "status": "REFUSED",
                "error": "WORKSPACE_AUDIT_FAILED",
                "audit": current,
            }
        now = time.time()
        candidates: list[OrphanArtifact] = []
        retained: list[dict[str, object]] = []
        for warning in current["warnings"]:
            if not warning.startswith("ORPHAN_FILE:"):
                continue
            relative = warning.partition(":")[2].replace("\\", "/")
            parts = PurePosixPath(relative).parts
            artifact_relative = "/".join(parts[2:]) if len(parts) >= 4 else ""
            if artifact_type_for_path(artifact_relative) is None:
                continue
            path = _path_is_safe_regular_file(root, relative)
            if path is None:
                connection.rollback()
                connection.close()
                return {
                    "status": "REFUSED",
                    "error": "UNSAFE_ORPHAN_PATH",
                    "path": relative,
                }
            info = path.stat(follow_symlinks=False)
            age = now - info.st_mtime
            item: OrphanArtifact = {
                "relative_path": relative,
                "size": info.st_size,
                "mtime_ns": info.st_mtime_ns,
                "device": info.st_dev,
                "inode": info.st_ino,
                "link_count": info.st_nlink,
            }
            if age < minimum_age_seconds:
                retained.append({**item, "reason": "TOO_RECENT"})
            elif info.st_nlink != 1:
                retained.append({**item, "reason": "MULTIPLE_HARD_LINKS"})
            else:
                candidates.append(item)
        referenced = _database_history_references(connection, candidates)
        for item in candidates:
            if item["relative_path"] in referenced:
                retained.append({**item, "reason": "REFERENCED_BY_DATABASE_HISTORY"})
        eligible = [
            item for item in candidates if item["relative_path"] not in referenced
        ]
        removed: list[str] = []
        if apply:
            for item in eligible:
                path = _path_is_safe_regular_file(root, item["relative_path"])
                if path is None:
                    retained.append(
                        {**item, "reason": "PATH_CHANGED_DURING_COLLECTION"}
                    )
                    continue
                try:
                    info = path.stat(follow_symlinks=False)
                except OSError:
                    retained.append(
                        {**item, "reason": "FILE_CHANGED_DURING_COLLECTION"}
                    )
                    continue
                if (
                    info.st_dev,
                    info.st_ino,
                    info.st_size,
                    info.st_mtime_ns,
                    info.st_nlink,
                ) != (item["device"], item["inode"], item["size"], item["mtime_ns"], 1):
                    retained.append(
                        {**item, "reason": "FILE_CHANGED_DURING_COLLECTION"}
                    )
                    continue
                try:
                    path.unlink()
                except OSError:
                    retained.append({**item, "reason": "DELETE_FAILED"})
                    continue
                removed.append(item["relative_path"])
        connection.commit()
        connection.close()
    except (OSError, sqlite3.Error) as exc:
        try:
            connection.rollback()
            connection.close()
        except (UnboundLocalError, sqlite3.Error):
            pass
        return {"status": "REFUSED", "error": "COLLECTION_FAILED:" + str(exc)[:200]}
    return {
        "status": "REMOVED"
        if apply and removed
        else ("DRY_RUN" if not apply else "PASS"),
        "candidate_count": len(eligible),
        "removed_count": len(removed),
        "candidates": [item["relative_path"] for item in eligible],
        "removed": removed,
        "retained": retained,
        "applied": apply,
    }


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--data-dir", type=Path, required=True)
    p.add_argument("--collect-orphans", action="store_true")
    p.add_argument(
        "--apply",
        action="store_true",
        help="Delete aged unreferenced artifacts; stop API first",
    )
    p.add_argument("--minimum-age-days", type=int, default=7)
    args = p.parse_args(argv)
    if args.apply and not args.collect_orphans:
        p.error("--apply requires --collect-orphans")
    if args.minimum_age_days < 0:
        p.error("--minimum-age-days must be nonnegative")
    result = (
        collect_orphan_artifacts(
            args.data_dir,
            apply=args.apply,
            minimum_age_seconds=args.minimum_age_days * 24 * 60 * 60,
        )
        if args.collect_orphans
        else audit_workspace(args.data_dir)
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0 if result["status"] in ("PASS", "DRY_RUN", "REMOVED") else 2


if __name__ == "__main__":
    raise SystemExit(main())
