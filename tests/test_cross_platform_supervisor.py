"""Tests for cross-platform process tree supervisor and job objects."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path
import pytest

from scan2cad_recovery.job_objects import JobObjectGuard

pytestmark = pytest.mark.unit


def test_job_object_guard_lifecycle():
    guard = JobObjectGuard(memory_budget_mb=2048)
    assert guard.memory_budget_mb == 2048

    # Keep the kill-on-close job from terminating the test runner itself.
    process = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        res = guard.assign_process(process)
        # On Windows should be True if permissions allow, on POSIX records PID
        if sys.platform != "win32":
            assert res is True
            assert process.pid in guard._posix_pids

        stats = guard.query_stats()
        assert isinstance(stats, dict)
        if sys.platform != "win32":
            assert stats["platform"] == "posix"
            assert stats["memory_budget_mb"] == 2048
    finally:
        guard.close()
        try:
            process.wait(timeout=5)
            terminated_by_guard = True
        except subprocess.TimeoutExpired:
            terminated_by_guard = False
        if not terminated_by_guard:
            process.terminate()
            process.wait(timeout=5)

    if res:
        assert terminated_by_guard
    if sys.platform != "win32":
        assert len(guard._posix_pids) == 0


def test_job_object_guard_simulated_posix(monkeypatch):
    guard = JobObjectGuard(memory_budget_mb=1024)
    # Simulate non-windows platform
    monkeypatch.setattr(guard, "is_windows", False)
    assigned = guard.assign_process(999999)
    assert assigned is True
    assert 999999 in guard._posix_pids

    stats = guard.query_stats()
    assert stats["platform"] == "posix"
    assert stats["active_child_pids"] == 1

    guard.close()
    assert len(guard._posix_pids) == 0


def test_dockerfile_syntax_validity():
    dockerfile = Path("Dockerfile")
    assert dockerfile.is_file()
    text = dockerfile.read_text(encoding="utf-8")
    assert "FROM python:3.11-slim" in text
    assert "COPY --from=ghcr.io/astral-sh/uv:latest" in text
    assert "ENTRYPOINT" in text
