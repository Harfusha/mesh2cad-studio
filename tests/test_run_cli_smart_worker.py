"""Frozen CLI dispatch contract for internal geometry workers."""

from __future__ import annotations

import importlib
from collections.abc import Sequence

import pytest

from scan2cad_recovery import smart_solid_worker
from scripts import run_cli

pytestmark = pytest.mark.unit


def test_internal_smart_worker_switch_passes_worker_arguments(monkeypatch: pytest.MonkeyPatch) -> None:
    received: list[str] = []

    def worker_main(argv: list[str]) -> int:
        received.extend(argv)
        return 17

    monkeypatch.setattr(smart_solid_worker, "main", worker_main)
    worker_args = ["--input", "mesh.npz", "--request", "request.json", "--output", "stage"]

    result = run_cli.run(["--internal-smart-solid-worker", *worker_args])

    assert result == 17
    assert received == worker_args


def test_normal_and_frozen_cli_dispatch_remain_unchanged(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[list[str]] = []

    def launcher_main(argv: Sequence[str]) -> int:
        calls.append(list(argv))
        return 23

    monkeypatch.setattr(run_cli, "main", launcher_main)

    assert run_cli.run(["server", "--port", "8123"]) == 23
    assert calls == [["server", "--port", "8123"]]
    assert run_cli.entrypoint_args([], frozen=True) == ["server", "--browser"]


@pytest.mark.parametrize(
    "worker",
    [
        "preview_worker",
        "analysis_worker",
        "cad_worker",
        "design_geometry_worker",
        "design_worker",
    ],
)
def test_frozen_module_invocations_reach_only_packaged_workers(
    monkeypatch: pytest.MonkeyPatch, worker: str
) -> None:
    module_name = f"scan2cad_recovery.{worker}"
    module = importlib.import_module(module_name)
    received: list[list[str]] = []

    def worker_main(argv: Sequence[str]) -> int:
        received.append(list(argv))
        return 19

    monkeypatch.setattr(module, "main", worker_main)
    argv = ["--output", "result.json"]
    assert run_cli.run(["-m", module_name, *argv], frozen=True) == 19
    assert received == [argv]


def test_frozen_launcher_rejects_unlisted_module_names() -> None:
    with pytest.raises(SystemExit) as exc:
        run_cli.run(["-m", "venv", "unrequested"], frozen=True)
    assert exc.value.code == 2
