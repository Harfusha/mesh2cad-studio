"""Frozen CLI dispatch contract for the internal SMART solid worker."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys

import pytest

from scan2cad_recovery import smart_solid_worker

pytestmark = pytest.mark.unit


def _load_run_cli():
    script = Path(__file__).resolve().parents[1] / "scripts" / "run_cli.py"
    spec = importlib.util.spec_from_file_location("scan2cad_test_run_cli", script)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_internal_smart_worker_switch_passes_worker_arguments(monkeypatch):
    run_cli = _load_run_cli()
    received = []

    def worker_main(argv):
        received.extend(argv)
        return 17

    monkeypatch.setattr(smart_solid_worker, "main", worker_main)
    worker_args = ["--input", "mesh.npz", "--request", "request.json", "--output", "stage"]

    result = run_cli.run(["--internal-smart-solid-worker", *worker_args])

    assert result == 17
    assert received == worker_args


def test_normal_and_frozen_cli_dispatch_remain_unchanged(monkeypatch):
    run_cli = _load_run_cli()
    calls = []
    monkeypatch.setattr(run_cli, "main", lambda argv: calls.append(argv) or 23)

    assert run_cli.run(["server", "--port", "8123"]) == 23
    assert calls == [["server", "--port", "8123"]]
    assert run_cli.entrypoint_args([], frozen=True) == ["server", "--browser"]
