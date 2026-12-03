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
def test_solid_worker_exports_same_closed_mesh_geometry(tmp_path):
    import cadquery as cq
    import trimesh

    source = trimesh.creation.box(extents=(2.0, 4.0, 6.0))
    topology = smart_cad_engine.mesh_surface_topology(source.vertices, source.faces)
    step_path = tmp_path / "model.step"
    stl_path = tmp_path / "model.stl"

    result = _run_smart_solid_worker(
        source.vertices, source.faces, topology, step_path, stl_path
    )

    step_shape = cq.importers.importStep(str(step_path)).val()
    exported_mesh = trimesh.load(stl_path, force="mesh")
    assert result["solid_status"] == "SOLID_WATERTIGHT"
    assert result["solid_count"] == 1
    assert result["volume_mm3"] == pytest.approx(48.0, abs=1e-4)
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
            cwd=kwargs["cwd"],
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
