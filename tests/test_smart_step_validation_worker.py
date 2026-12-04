from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
import torch
import trimesh

from scan2cad_recovery import smart_cad_engine


pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        not smart_cad_engine.HAS_OCP, reason="OpenCASCADE required for STEP validation"
    ),
]


def _write_box_step(path: Path) -> None:
    import cadquery as cq

    cq.Workplane("XY").box(1.0, 2.0, 3.0).val().exportStep(str(path))


def test_isolated_step_validation_accepts_current_step_and_rejects_corruption(tmp_path):
    step_path = tmp_path / "model.step"
    _write_box_step(step_path)
    assert smart_cad_engine._run_isolated_step_validation(step_path) is True

    step_path.write_bytes(b"corrupt STEP")
    assert smart_cad_engine._run_isolated_step_validation(step_path) is False
    assert smart_cad_engine._run_isolated_step_validation(tmp_path / "missing.step") is False


def test_step_validation_failure_or_non_boolean_result_fails_closed(tmp_path, monkeypatch):
    step_path = tmp_path / "model.step"
    step_path.write_bytes(b"nonempty")

    class Guard:
        def __init__(self, memory_budget_mb):
            assert memory_budget_mb == 0

        def assign_process(self, process):
            return True

        def close(self):
            pass

    class FailedProcess:
        stdin = None

        def __init__(self, *_args, **_kwargs):
            raise OSError("worker start failed")

    monkeypatch.setattr(smart_cad_engine, "HAS_OCP", True)
    monkeypatch.setattr("scan2cad_recovery.job_objects.JobObjectGuard", Guard)
    monkeypatch.setattr(smart_cad_engine.subprocess, "Popen", FailedProcess)
    assert smart_cad_engine._run_isolated_step_validation(step_path) is False

    class Process:
        def __init__(self, command, **_kwargs):
            self.stdin = SimpleNamespace(write=lambda _value: None, flush=lambda: None, close=lambda: None)
            result_path = Path(command[command.index("--result") + 1])
            result_path.write_text('{"valid":1}', encoding="utf-8")

        def wait(self):
            return 0

        def poll(self):
            return 0

        def kill(self):
            pass

    monkeypatch.setattr(smart_cad_engine.subprocess, "Popen", Process)
    assert smart_cad_engine._run_isolated_step_validation(step_path) is False


def test_heartbeat_continues_while_step_validation_worker_is_busy(tmp_path, monkeypatch):
    step_path = tmp_path / "model.step"
    step_path.write_bytes(b"nonempty")
    real_popen = subprocess.Popen

    def run_busy_worker(_command, **kwargs):
        script = (
            "import json,pathlib,sys,time; "
            "sys.stdin.buffer.readline()==b'GO\\n' or sys.exit(73); "
            "end=time.perf_counter()+0.7; "
            "exec('while time.perf_counter()<end: pass'); "
            "pathlib.Path(sys.argv[1]).write_text(json.dumps({'valid':False}))"
        )
        return real_popen(
            [sys.executable, "-c", script, str(_result_path(_command))],
            stdin=kwargs["stdin"],
            stdout=kwargs["stdout"],
            stderr=kwargs["stderr"],
            cwd=kwargs["cwd"],
        )

    def _result_path(command):
        return Path(command[command.index("--result") + 1])

    monkeypatch.setattr(smart_cad_engine.subprocess, "Popen", run_busy_worker)
    beats = 0
    stop = threading.Event()

    def heartbeat():
        nonlocal beats
        while not stop.is_set():
            beats += 1
            time.sleep(0.005)

    thread = threading.Thread(target=heartbeat)
    thread.start()
    try:
        assert smart_cad_engine._run_isolated_step_validation(step_path) is False
    finally:
        stop.set()
        thread.join(timeout=2)
    assert beats >= 20
    assert not thread.is_alive()


def test_resume_from_solid_exported_revalidates_current_step(tmp_path, monkeypatch):
    mesh = trimesh.creation.box(extents=(1.0, 2.0, 3.0))
    points = np.asarray(mesh.vertices, dtype=np.float64)
    faces = np.asarray(mesh.faces, dtype=np.int64)
    checkpoint_chain = {
        "scan_loaded": ({"raw_pts": points}, {"kind": "stl"}),
        "point_cloud_analyzed": (
            {
                "analysis_points": points,
                "normals": np.ones_like(points),
                "curvatures": np.zeros(len(points)),
                "normal_orientation_confidence": np.ones(len(points)),
            },
            {"normal_orientation": "fixed", "normal_orientation_uncertainty": 0.0},
        ),
        "primitives_segmented": ({}, {"primitives": []}),
        "design_intent_inferred": ({}, {"primitives": []}),
        "mesh_prepared": (
            {"clean_vertices": points, "clean_faces": faces},
            {"mesh_simplification": {"deviation": 0.0, "face_budget": len(faces), "reduction_backend": "cpu"}},
        ),
        "solid_exported": (
            {},
            {
                "topology": {"boundary_edges": 0, "nonmanifold_edges": 0},
                "solid_status": "SOLID_WATERTIGHT",
                "solid_count": 1,
                "volume_mm3": 6.0,
                "step_roundtrip_valid": True,
            },
        ),
    }

    class Checkpoints:
        def load_chain(self):
            return checkpoint_chain

        def save(self, *_args, **_kwargs):
            pass

    class PointCloud:
        def __init__(self, cloud_points, device=None):
            self.points = cloud_points
            self.world_transform = SimpleNamespace(origin_mm=torch.zeros(3))
            self.max_coordinate_precision_loss_mm = 0.0
            self.normal_orientation = "fixed"
            self.normal_orientation_uncertainty = 0.0
            self.normal_orientation_confidence = torch.ones(len(cloud_points))

    class Metrology:
        def compute_deviation(self, *, scan_points, cad_vertices, cad_faces):
            return {
                "colors_rgb": np.zeros((len(scan_points), 3), dtype=np.uint8),
                "metrological_grade": "UNVERIFIED",
                "status": "UNVERIFIED",
                "calibrated": False,
                "certified": False,
                "rms_deviation_mm": 0.0,
            }

        def export_colored_deviation_ply(self, *, output_path, **_kwargs):
            output_path.write_bytes(b"ply\n")

    monkeypatch.setattr(smart_cad_engine, "GPUPointCloud", PointCloud)
    step_path = tmp_path / "model.step"
    _write_box_step(step_path)
    # The checkpoint's old true value is intentionally stale after this replacement.
    step_path.write_bytes(b"corrupt current STEP")
    engine = smart_cad_engine.SmartGPUEngine.__new__(smart_cad_engine.SmartGPUEngine)
    engine.device = torch.device("cpu")
    engine.metrology = Metrology()
    result = engine.process_and_reconstruct(
        tmp_path / "source.stl",
        tmp_path,
        checkpoint_store=Checkpoints(),
    )

    assert result["solid_status"] == "INVALID_GEOMETRY"
    validation = json.loads((tmp_path / "validation.json").read_text(encoding="utf-8"))
    assert validation["step_roundtrip_valid"] is False
