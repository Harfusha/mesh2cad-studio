import io
import json
import os
import sys
from pathlib import Path
import pytest

from scan2cad_recovery.workspace_backup import (
    create,
    restore,
    verify,
    resolve_passphrase,
    BackupError,
    main,
    PBKDF2_DEFAULT_ITERATIONS,
    MAGIC_ENC_V2,
)
pytestmark = pytest.mark.unit


def _populate_dummy_workspace(ws: Path):
    ws.mkdir(parents=True, exist_ok=True)
    import sqlite3
    db = ws / "project.sqlite"
    conn = sqlite3.connect(db)
    conn.execute("CREATE TABLE projects(id TEXT PRIMARY KEY, name TEXT NOT NULL, revision INTEGER NOT NULL, created_at TEXT NOT NULL)")
    conn.execute("CREATE TABLE assets(id TEXT PRIMARY KEY, project_id TEXT NOT NULL, kind TEXT NOT NULL, relative_path TEXT NOT NULL, sha256 TEXT NOT NULL, original_name TEXT NOT NULL, created_at TEXT NOT NULL)")
    conn.execute("CREATE TABLE calibrations(asset_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, scale REAL NOT NULL, reference_id TEXT NOT NULL, created_at TEXT NOT NULL, evidence_json TEXT NOT NULL)")
    conn.execute("CREATE TABLE proposals(id TEXT PRIMARY KEY, project_id TEXT NOT NULL, asset_id TEXT NOT NULL, relative_path TEXT NOT NULL, sha256 TEXT NOT NULL, source_sha256 TEXT NOT NULL, scale REAL NOT NULL, created_at TEXT NOT NULL)")
    conn.execute("CREATE TABLE artifacts(id TEXT PRIMARY KEY, project_id TEXT NOT NULL, candidate_id TEXT NOT NULL, kind TEXT NOT NULL, relative_path TEXT NOT NULL, sha256 TEXT NOT NULL, created_at TEXT NOT NULL)")
    conn.execute("CREATE TABLE constraints(id TEXT PRIMARY KEY, project_id TEXT NOT NULL, revision INTEGER NOT NULL, document TEXT NOT NULL, created_at TEXT NOT NULL)")
    conn.execute("CREATE TABLE workflows(id TEXT PRIMARY KEY, project_id TEXT NOT NULL, type TEXT NOT NULL, status TEXT NOT NULL, current_step TEXT NOT NULL, payload TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL)")
    conn.execute("CREATE TABLE reference_photos(id TEXT PRIMARY KEY, project_id TEXT NOT NULL, relative_path TEXT NOT NULL, sha256 TEXT NOT NULL, original_name TEXT NOT NULL, media_type TEXT NOT NULL, width INTEGER NOT NULL, height INTEGER NOT NULL, created_at TEXT NOT NULL)")
    conn.execute("CREATE TABLE photo_annotations(id TEXT PRIMARY KEY, project_id TEXT NOT NULL, photo_id TEXT NOT NULL, revision INTEGER NOT NULL, document TEXT NOT NULL, created_at TEXT NOT NULL)")
    conn.execute("INSERT INTO projects VALUES('project-0123456789abcdef01234567', 'Test Project', 1, '2026-11-14T00:00:00Z')")
    conn.commit()
    conn.close()


def test_encrypted_backup_defaults_to_250k_iterations(tmp_path: Path):
    ws = tmp_path / "ws1"
    _populate_dummy_workspace(ws)
    archive = tmp_path / "enc250.s2cbak"
    secret = "TestPassphraseSecret123!"

    result = create(ws, archive, passphrase=secret)
    assert result["status"] == "CREATED"
    assert result["encrypted"] is True

    # Read archive header and verify iterations is 250,000
    with archive.open("rb") as f:
        magic = f.read(len(MAGIC_ENC_V2))
        assert magic == MAGIC_ENC_V2
        header_len = int.from_bytes(f.read(4), "big")
        header = json.loads(f.read(header_len).decode("utf-8"))
        assert header["iterations"] == PBKDF2_DEFAULT_ITERATIONS
        assert header["iterations"] == 250_000

    # Verify and restore
    v_res = verify(archive, passphrase=secret)
    assert v_res["encrypted"] is True

    dest = tmp_path / "dest1"
    r_res = restore(archive, dest, passphrase=secret)
    assert r_res["status"] == "RESTORED"
    assert (dest / "project.sqlite").is_file()

    # Reject wrong passphrase
    dest_fail = tmp_path / "dest_fail"
    with pytest.raises(BackupError, match="INVALID_PASSPHRASE_OR_CORRUPT_ARCHIVE"):
        restore(archive, dest_fail, passphrase="WrongPassword!")


def test_resolve_passphrase_precedence_and_sources(tmp_path: Path, monkeypatch):
    class Args:
        passphrase_stdin = False
        passphrase_env = None
        passphrase_file = None
        passphrase = None

    args = Args()

    # None provided
    assert resolve_passphrase(args) is None

    # CLI arg with warning
    args.passphrase = "cli_secret"
    assert resolve_passphrase(args) == "cli_secret"

    # File takes precedence over CLI arg
    secret_file = tmp_path / "secret.txt"
    secret_file.write_text("file_secret\n", encoding="utf-8")
    args.passphrase_file = secret_file
    assert resolve_passphrase(args) == "file_secret"

    # Env takes precedence over file
    monkeypatch.setenv("BACKUP_PW_ENV", "env_secret")
    args.passphrase_env = "BACKUP_PW_ENV"
    assert resolve_passphrase(args) == "env_secret"

    # Stdin takes highest precedence
    args.passphrase_stdin = True
    monkeypatch.setattr(sys, "stdin", io.StringIO("stdin_secret\n"))
    assert resolve_passphrase(args) == "stdin_secret"


def test_cli_passphrase_file_roundtrip(tmp_path: Path, capsys):
    ws = tmp_path / "ws_cli"
    _populate_dummy_workspace(ws)
    archive = tmp_path / "cli_backup.s2cbak"
    secret_file = tmp_path / "pwd.txt"
    secret_file.write_text("MySecurePassphraseViaFile", encoding="utf-8")

    # Run create via CLI with --passphrase-file
    rc = main(["create", "--data-dir", str(ws), "--archive", str(archive), "--passphrase-file", str(secret_file)])
    assert rc == 0

    # Run restore via CLI with --passphrase-file
    dest = tmp_path / "dest_cli"
    rc_restore = main(["restore", "--data-dir", str(dest), "--archive", str(archive), "--passphrase-file", str(secret_file)])
    assert rc_restore == 0
    assert (dest / "project.sqlite").is_file()
