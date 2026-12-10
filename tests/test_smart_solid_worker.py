"""Regression tests for the isolated SMART OCP solid stage."""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
import pytest

from scan2cad_recovery import smart_cad_engine
from scan2cad_recovery.smart_cad_engine import HAS_OCP, _run_smart_solid_worker

pytestmark = pytest.mark.integration


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE required for STEP export")
@pytest.mark.parametrize(
    "minimum_directory_length",
    [
        pytest.param(0, id="ordinary-path"),
        pytest.param(245, id="long-staging-path"),
        pytest.param(290, id="long-workspace-path"),
    ],
)
def test_solid_worker_exports_same_closed_mesh_geometry(tmp_path, minimum_directory_length):
    import cadquery as cq
    import trimesh

    source = trimesh.creation.box(extents=(2.0, 4.0, 6.0))
    topology = smart_cad_engine.mesh_surface_topology(source.vertices, source.faces)
    output_dir = tmp_path
    if len(str(output_dir)) < minimum_directory_length:
        padding = max(1, minimum_directory_length - len(str(output_dir)) - 1)
        output_dir /= "x" * padding
    step_path = output_dir / "model.step"
    stl_path = output_dir / "model.stl"

    result = _run_smart_solid_worker(
        source.vertices, source.faces, topology, step_path, stl_path
    )

    step_shape = cq.importers.importStep(str(step_path)).val()
    exported_mesh = trimesh.load(stl_path, force="mesh")
    assert result["solid_status"] == "SOLID_WATERTIGHT"
    assert result["solid_count"] == 1
    assert result["volume_mm3"] == pytest.approx(48.0, abs=1e-4)
    assert smart_cad_engine._run_isolated_step_validation(step_path)
    assert step_shape.isValid()
    assert len(step_shape.Solids()) == 1
    assert step_shape.Volume() == pytest.approx(48.0, abs=1e-4)
    assert np.asarray(exported_mesh.bounds) == pytest.approx(source.bounds, abs=1e-5)


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE required for worker import")
def test_worker_failure_keeps_previous_exports_and_cleans_staging(tmp_path):
    vertices = np.asarray([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])
    faces = np.asarray([[0, 1, 9]], dtype=np.int64)
    step_path = tmp_path / "model.step"
    stl_path = tmp_path / "model.stl"
    step_path.write_bytes(b"previous-step")
    stl_path.write_bytes(b"previous-stl")

    with pytest.raises(
        RuntimeError, match="SMART_SOLID_WORKER_FAILED.*SMART_SOLID_WORKER_INPUT_INVALID"
    ):
        _run_smart_solid_worker(
            vertices,
            faces,
            {"all_components_watertight": False, "boundary_edges": 3},
            step_path,
            stl_path,
        )

    assert step_path.read_bytes() == b"previous-step"
    assert stl_path.read_bytes() == b"previous-stl"
    assert not list(tmp_path.glob(".smart-solid-*"))


def test_heartbeat_continues_while_worker_process_is_busy(tmp_path, monkeypatch):
    real_popen = subprocess.Popen

    def run_busy_fake_worker(command, **kwargs):
        staging = Path(command[-1])
        script = (
            "import json, pathlib, sys, time\n"
            "if sys.stdin.buffer.readline() != b'GO\\n': raise SystemExit(73)\n"
            "end = time.perf_counter() + 0.8\n"
            "while time.perf_counter() < end:\n    pass\n"
            "p = pathlib.Path(sys.argv[1])\n"
            "(p / 'model.step').write_bytes(b'step')\n"
            "(p / 'model.stl').write_bytes(b'stl')\n"
            "(p / 'result.json').write_text(json.dumps({"
            "'solid_status': 'OPEN_SURFACE', 'solid_count': 0, 'volume_mm3': 0.0}))\n"
        )
        return real_popen(
            [sys.executable, "-c", script, str(staging)],
            stdin=kwargs["stdin"],
            stdout=kwargs["stdout"],
            stderr=kwargs["stderr"],
        )

    monkeypatch.setattr(smart_cad_engine.subprocess, "Popen", run_busy_fake_worker)
    beats = 0
    stop = threading.Event()

    def heartbeat():
        nonlocal beats
        while not stop.is_set():
            beats += 1
            time.sleep(0.005)

    heartbeat_thread = threading.Thread(target=heartbeat)
    heartbeat_thread.start()
    try:
        result = _run_smart_solid_worker(
            np.asarray([[0.0, 0.0, 0.0]]),
            np.asarray([[0, 0, 0]]),
            {"all_components_watertight": False, "boundary_edges": 3},
            tmp_path / "model.step",
            tmp_path / "model.stl",
        )
    finally:
        stop.set()
        heartbeat_thread.join(timeout=2)

    assert result["solid_status"] == "OPEN_SURFACE"
    assert beats >= 20
    assert heartbeat_thread.is_alive() is False


def test_interrupted_staging_recovery_removes_only_owned_temporary_outputs(tmp_path):
    output_dir = tmp_path / "output"
    output_dir.mkdir()

    complete_staging = output_dir / ".smart-solid-a1b2c3d4"
    complete_staging.mkdir()
    (complete_staging / "mesh.npz").write_bytes(b"staged mesh")
    (complete_staging / "request.json").write_text("{}", encoding="utf-8")
    for name in ("result.json", "error.json", "model.step", "model.stl"):
        (complete_staging / name).write_bytes(b"staged output")

    partial_staging = output_dir / ".smart-solid-e5f6a7b8"
    partial_staging.mkdir()
    (partial_staging / "request.json").write_text("{}", encoding="utf-8")

    protected_staging = output_dir / ".smart-solid-abcde123"
    protected_staging.mkdir()
    (protected_staging / "mesh.npz").write_bytes(b"staged mesh")
    (protected_staging / "operator-data.bin").write_bytes(b"keep")

    for name in (
        "mesh.npz",
        "request.json",
        "result.json",
        "error.json",
        "model.step",
        "model.stl",
    ):
        (output_dir / name).write_bytes(b"interrupted temporary output")

    for name in ("candidate", "rollback"):
        protected = output_dir / name
        protected.mkdir()
        (protected / "state.json").write_text("keep", encoding="utf-8")

    unknown_dir = output_dir / "review-notes"
    unknown_dir.mkdir()
    (unknown_dir / "keep.txt").write_text("keep", encoding="utf-8")
    (output_dir / "unrecognized.tmp").write_text("keep", encoding="utf-8")

    smart_cad_engine.recover_interrupted_smart_solid_staging(output_dir)

    assert not complete_staging.exists()
    assert not partial_staging.exists()
    assert (protected_staging / "mesh.npz").exists()
    assert (protected_staging / "operator-data.bin").read_bytes() == b"keep"
    assert all(
        (output_dir / name).read_bytes() == b"interrupted temporary output"
        for name in (
            "mesh.npz",
            "request.json",
            "result.json",
            "error.json",
            "model.step",
            "model.stl",
        )
    )
    assert (output_dir / "candidate" / "state.json").read_text(encoding="utf-8") == "keep"
    assert (output_dir / "rollback" / "state.json").read_text(encoding="utf-8") == "keep"
    assert (unknown_dir / "keep.txt").read_text(encoding="utf-8") == "keep"
    assert (output_dir / "unrecognized.tmp").read_text(encoding="utf-8") == "keep"
