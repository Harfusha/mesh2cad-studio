"""Control callback behavior for isolated SMART OCP subprocesses."""

from __future__ import annotations

import io
import json
import subprocess
from pathlib import Path

import numpy as np
import pytest
import torch
import trimesh

from scan2cad_recovery import job_objects, smart_cad_engine

pytestmark = pytest.mark.integration


class PauseRequested(Exception):
    pass


class CancelRequested(Exception):
    pass


def _install_blocked_worker(monkeypatch, *, return_code=None, validation_result=None):
    processes = []

    class Guard:
        def __init__(self, memory_budget_mb):
            assert memory_budget_mb == 0

        def assign_process(self, process):
            return True

        def close(self):
            pass

    class Process:
        def __init__(self, command, **_kwargs):
            self.command = command
            self.stdin = io.BytesIO()
            self.wait_timeouts = []
            self.return_code = return_code
            self.killed = False
            if validation_result is not None:
                result_path = Path(command[command.index("--result") + 1])
                result_path.write_text(
                    json.dumps({"valid": validation_result}), encoding="utf-8"
                )
            processes.append(self)

        def wait(self, timeout=None):
            if self.killed:
                return -9
            if self.return_code is not None:
                return self.return_code
            self.wait_timeouts.append(timeout)
            raise subprocess.TimeoutExpired(self.command, timeout)

        def poll(self):
            return -9 if self.killed else self.return_code

        def kill(self):
            self.killed = True

    monkeypatch.setattr(job_objects, "JobObjectGuard", Guard)
    monkeypatch.setattr(smart_cad_engine.subprocess, "Popen", Process)
    return processes


@pytest.mark.parametrize("exception_type", [PauseRequested, CancelRequested])
def test_solid_worker_interrupt_terminates_child_without_publishing(
    tmp_path, monkeypatch, exception_type
):
    processes = _install_blocked_worker(monkeypatch)
    step_path = tmp_path / "model.step"
    stl_path = tmp_path / "model.stl"
    step_path.write_bytes(b"old-step")
    stl_path.write_bytes(b"old-stl")
    exception = exception_type("control requested")
    calls = []

    def control_callback():
        calls.append(True)
        raise exception

    with pytest.raises(exception_type) as raised:
        smart_cad_engine._run_smart_solid_worker(
            np.asarray([[0.0, 0.0, 0.0]]),
            np.asarray([[0, 0, 0]], dtype=np.int64),
            {"all_components_watertight": False},
            step_path,
            stl_path,
            control_callback=control_callback,
        )

    assert raised.value is exception
    assert calls == [True]
    assert len(processes) == 1
    assert processes[0].wait_timeouts == [0.5]
    assert processes[0].killed
    assert processes[0].poll() is not None
    assert step_path.read_bytes() == b"old-step"
    assert stl_path.read_bytes() == b"old-stl"
    assert not list(tmp_path.glob(".smart-solid-*"))


@pytest.mark.parametrize("exception_type", [PauseRequested, CancelRequested])
def test_step_validator_interrupt_terminates_child_and_propagates(
    tmp_path, monkeypatch, exception_type
):
    monkeypatch.setattr(smart_cad_engine, "HAS_OCP", True)
    processes = _install_blocked_worker(monkeypatch)
    step_path = tmp_path / "model.step"
    step_path.write_bytes(b"step-data")
    exception = exception_type("control requested")
    calls = []

    def control_callback():
        calls.append(True)
        raise exception

    with pytest.raises(exception_type) as raised:
        smart_cad_engine._run_isolated_step_validation(
            step_path, control_callback=control_callback
        )

    assert raised.value is exception
    assert calls == [True]
    assert len(processes) == 1
    assert processes[0].wait_timeouts == [0.5]
    assert processes[0].killed
    assert processes[0].poll() is not None
    assert not list(tmp_path.glob(".smart-step-validation-*"))


def test_solid_worker_interrupt_does_not_save_solid_checkpoint(tmp_path, monkeypatch):
    monkeypatch.setattr(smart_cad_engine, "HAS_OCP", True)
    processes = _install_blocked_worker(monkeypatch)
    mesh = trimesh.creation.box(extents=(1.0, 2.0, 3.0))
    points = np.asarray(mesh.vertices, dtype=np.float64)
    faces = np.asarray(mesh.faces, dtype=np.int64)
    chain = {
        "scan_loaded": (
            {"raw_pts": points, "mesh_vertices": points, "faces_to_sew": faces},
            {"kind": "stl"},
        ),
        "point_cloud_analyzed": (
            {
                "analysis_points": points,
                "normals": np.ones_like(points),
                "curvatures": np.zeros(len(points)),
            },
            {"normal_orientation": "fixed", "normal_orientation_uncertainty": 0.0},
        ),
        "primitives_segmented": ({}, {"primitives": []}),
        "design_intent_inferred": ({}, {"primitives": []}),
        "mesh_prepared": (
            {"clean_vertices": points, "clean_faces": faces},
            {
                "mesh_simplification": {
                    "deviation": 0.0,
                    "face_budget": len(faces),
                    "reduction_backend": "cpu",
                }
            },
        ),
    }

    class Checkpoints:
        def __init__(self):
            self.saved_stages = []

        def load_chain(self):
            return chain

        def save(self, stage, *_args, **_kwargs):
            self.saved_stages.append(stage)

    checkpoints = Checkpoints()
    events = []
    exception = PauseRequested("pause requested")

    def control_callback():
        raise exception

    source = tmp_path / "scan.stl"
    source.write_bytes(b"checkpoint-backed source")
    output = tmp_path / "out"
    engine = smart_cad_engine.SmartGPUEngine(device=torch.device("cpu"))

    with pytest.raises(PauseRequested) as raised:
        engine.process_and_reconstruct(
            source,
            output,
            checkpoint_store=checkpoints,
            progress_callback=events.append,
            control_callback=control_callback,
        )

    assert raised.value is exception
    assert processes[0].killed
    assert "solid_exported" not in checkpoints.saved_stages
    assert any(
        event["stage"] == "solid_exported" and event["type"] == "STAGE_STARTED"
        for event in events
    )
    assert not any(
        event["stage"] == "solid_exported" and event["type"] == "STAGE_COMPLETED"
        for event in events
    )
    assert not (output / "model.step").exists()
    assert not (output / "model.stl").exists()


def test_step_validator_keeps_ordinary_worker_failure_as_false(tmp_path, monkeypatch):
    monkeypatch.setattr(smart_cad_engine, "HAS_OCP", True)
    processes = _install_blocked_worker(
        monkeypatch, return_code=0, validation_result=False
    )
    step_path = tmp_path / "model.step"
    step_path.write_bytes(b"step-data")

    assert smart_cad_engine._run_isolated_step_validation(step_path) is False
    assert len(processes) == 1
    assert processes[0].poll() == 0
