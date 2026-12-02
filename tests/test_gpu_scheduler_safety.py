from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from types import SimpleNamespace

import pytest

import scan2cad_recovery.gpu_scheduler as gpu_scheduler

pytestmark = pytest.mark.unit


def test_reservation_database_requires_a_local_app_data_root(monkeypatch):
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.delenv("XDG_STATE_HOME", raising=False)

    with pytest.raises(OSError, match="GPU_RESERVATION_DATA_DIR_UNAVAILABLE"):
        gpu_scheduler._reservation_database()


def test_reservation_database_rejects_reparse_directory(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(Path, "is_symlink", lambda path: path.name == "Scan2CAD")

    with pytest.raises(OSError, match="GPU_RESERVATION_PATH_REPARSE_POINT"):
        gpu_scheduler._reservation_database()


def test_process_liveness_probe_handles_present_missing_and_denied(monkeypatch):
    os_probe = SimpleNamespace(name="posix", kill=lambda _pid, _signal: None)
    monkeypatch.setattr(gpu_scheduler, "os", os_probe)
    assert gpu_scheduler._process_is_alive(123) is True

    def missing(_pid, _signal):
        raise ProcessLookupError

    os_probe.kill = missing
    assert gpu_scheduler._process_is_alive(123) is False

    def denied(_pid, _signal):
        raise PermissionError

    os_probe.kill = denied
    assert gpu_scheduler._process_is_alive(123) is True


def test_shared_vram_status_migrates_legacy_schema_and_counts_active_rows(
    monkeypatch, tmp_path
):
    database = tmp_path / "legacy.sqlite3"
    with sqlite3.connect(database) as connection:
        connection.execute(
            "CREATE TABLE reservations ("
            "lease_id TEXT PRIMARY KEY, pid INTEGER NOT NULL, reservation_mb INTEGER NOT NULL)"
        )
        connection.execute(
            "INSERT INTO reservations VALUES (?, ?, ?)",
            ("active", os.getpid(), 256),
        )

    monkeypatch.setattr(gpu_scheduler, "_reservation_database", lambda: database)
    monkeypatch.setattr(gpu_scheduler, "_process_is_alive", lambda _pid: True)

    status = gpu_scheduler.get_shared_vram_status(max_pool_mb=1024)

    assert status["allocated_mb"] == 256
    assert status["available_pool_mb"] == 768
    assert status["reservations_count"] == 1
    assert status["client_usage_mb"] == {"scan2cad": 256}


def test_reservations_expire_when_pid_is_reused(monkeypatch, tmp_path):
    database = tmp_path / "reservations.sqlite3"
    monkeypatch.setattr(gpu_scheduler, "_reservation_database", lambda: database)
    monkeypatch.setattr(gpu_scheduler, "_process_is_alive", lambda pid: True)
    owner = ["birth-1"]
    monkeypatch.setattr(gpu_scheduler, "_process_birth_identity", lambda pid: owner[0])
    lease = gpu_scheduler._shared_gpu_reservation(512, 1024, max_pool_mb=1024)
    assert lease
    assert gpu_scheduler.get_shared_vram_status(1024)["allocated_mb"] == 512
    owner[0] = "birth-2"
    assert gpu_scheduler.get_shared_vram_status(1024)["allocated_mb"] == 0
