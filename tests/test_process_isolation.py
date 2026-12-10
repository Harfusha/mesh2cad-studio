"""Tests for process isolation and worker tree shutdown (Master Spec v10 §29)."""
from __future__ import annotations

import subprocess
import sys
import pytest
from scan2cad_recovery.process_isolation import (
    DesktopProcessTreeGuard,
    terminate_worker_tree,
)

pytestmark = pytest.mark.unit


def test_desktop_process_tree_guard_lifecycle() -> None:
    guard = DesktopProcessTreeGuard(memory_budget_mb=1024)
    if sys.platform == "win32":
        proc = subprocess.Popen(["cmd.exe", "/c", "ping -n 5 127.0.0.1 >nul"])
    else:
        proc = subprocess.Popen(["sleep", "5"])

    try:
        assigned = guard.register_worker(proc)
        # On Windows, assign_process succeeds or is gracefully handled
        if sys.platform == "win32":
            assert assigned is True or guard.job_guard.job_handle is not None
        receipt = guard.shutdown()
        assert receipt["backend_process_tree_shutdown"] is True
        assert receipt["status"] == "PASS"
    finally:
        try:
            proc.kill()
        except OSError:
            pass


def test_terminate_worker_tree() -> None:
    res = terminate_worker_tree()
    assert res["backend_process_tree_shutdown"] is True
    assert res["status"] == "PASS"
