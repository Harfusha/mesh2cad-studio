"""Unit regressions for the isolated design geometry worker boundary."""

from __future__ import annotations

import json
from types import SimpleNamespace

import numpy as np
import pytest

from scan2cad_recovery import design_geometry_worker as worker

pytestmark = pytest.mark.unit


def _args(tmp_path, *, kind="ply", config=None, scale="2"):
    source = tmp_path / f"scan.{kind}"
    source.write_bytes(b"fixture")
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps(config), encoding="utf-8")
    output_path = tmp_path / "proposal.json"
    return [
        "--source",
        str(source),
        "--kind",
        kind,
        "--scale",
        scale,
        "--config",
        str(config_path),
        "--output",
        str(output_path),
    ], output_path


def test_non_object_config_returns_refused(tmp_path, capsys):
    source = tmp_path / "scan.ply"
    source.write_bytes(b"fixture")
    config_path = tmp_path / "config.json"
    config_path.write_text("[]", encoding="utf-8")
    output_path = tmp_path / "proposal.json"

    result = worker.main(
        [
            "--source",
            str(source),
            "--kind",
            "ply",
            "--scale",
            "1",
            "--config",
            str(config_path),
            "--output",
            str(output_path),
        ]
    )

    assert result == 2
    assert json.loads(capsys.readouterr().out)["status"] == "REFUSED"
    assert not output_path.exists()


@pytest.mark.parametrize("scale", ["nan", "0", "1000001"])
def test_invalid_scale_returns_refused_before_scan_load(
    tmp_path, monkeypatch, capsys, scale
):
    argv, output = _args(tmp_path, config={}, scale=scale)
    monkeypatch.setattr(
        worker, "load_scan", lambda *_: pytest.fail("invalid scale must stop first")
    )

    assert worker.main(argv) == 2
    assert json.loads(capsys.readouterr().out) == {
        "status": "REFUSED",
        "reason": "INVALID_CALIBRATED_SCALE",
    }
    assert not output.exists()


def test_ply_worker_preserves_scaled_points_and_provenance(
    tmp_path, monkeypatch, capsys
):
    config = {
        "clearance_mm": 1.0,
        "wall_mm": 2.0,
        "guard_height_mm": 3.0,
        "hole_diameter_mm": 4.0,
        "assembly_travel_mm": 5.0,
        "forbidden_volumes": [],
    }
    argv, output = _args(tmp_path, config=config)
    monkeypatch.setattr(worker, "load_scan", lambda *_: np.array([[1.0, 2.0, 3.0]]))
    monkeypatch.setattr(
        worker, "transform_points", lambda points, _registration: points
    )
    monkeypatch.setattr(worker, "sampling_provenance", lambda *_: {"point_count": 1})
    received = {}

    def plan(points, **_kwargs):
        received["points"] = points.copy()
        return {"collision_result": "CLEAR"}

    monkeypatch.setattr(worker, "design_plan", plan)

    assert worker.main(argv) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "REVIEW_REQUIRED"
    result = json.loads(output.read_text(encoding="utf-8"))
    assert received["points"].tolist() == [[2.0, 4.0, 6.0]]
    assert result["source_frame_id"] == "SCAN_CALIBRATED"
    assert result["source_sampling"] == {
        "point_count": 1,
        "reference_aabb_source": "ALL_RAW_PLY_POINTS",
    }


def test_obj_worker_includes_exact_scaled_mesh_vertex_extrema(
    tmp_path, monkeypatch, capsys
):
    config = {
        "template": "MOUNTING_ADAPTER_PLATE_V1",
        "registration": {"rotation": np.eye(3).tolist(), "translation": [0, 0, 0]},
    }
    argv, output = _args(tmp_path, kind="obj", config=config)
    vertices = np.array([[-1, -2, -3], [4, 5, 6], [0, 0, 0]], dtype=float)
    monkeypatch.setattr(worker, "load_scan", lambda *_: np.array([[0.0, 0.0, 0.0]]))
    monkeypatch.setattr(
        worker, "transform_points", lambda points, _registration: points
    )
    monkeypatch.setattr(worker, "sampling_provenance", lambda *_: {"point_count": 1})
    monkeypatch.setattr(
        "trimesh.load", lambda *_args, **_kwargs: SimpleNamespace(vertices=vertices)
    )
    received = {}

    def plan(points, **_kwargs):
        received["points"] = points.copy()
        return {"collision_result": "CLEAR"}

    monkeypatch.setattr(worker, "adapter_plan", plan)

    assert worker.main(argv) == 0
    assert json.loads(capsys.readouterr().out)["status"] == "REVIEW_REQUIRED"
    result = json.loads(output.read_text(encoding="utf-8"))
    assert received["points"].tolist() == [
        [0.0, 0.0, 0.0],
        [-2.0, -4.0, -6.0],
        [8.0, 10.0, 12.0],
    ]
    assert result["source_frame_id"] == "PART_LOCAL"
    assert (
        result["source_sampling"]["reference_aabb_source"] == "EXACT_ALL_MESH_VERTICES"
    )


@pytest.mark.parametrize(
    "vertices",
    [
        pytest.param(np.zeros((2, 3)), id="too-few"),
        pytest.param(np.zeros((3, 2)), id="wrong-shape"),
        pytest.param(np.full((3, 3), np.nan), id="non-finite"),
        pytest.param(np.zeros((500_001, 3)), id="too-many"),
    ],
)
def test_obj_worker_refuses_invalid_reference_mesh_bounds(
    tmp_path, monkeypatch, capsys, vertices
):
    argv, output = _args(
        tmp_path, kind="obj", config={"template": "MOUNTING_ADAPTER_PLATE_V1"}
    )
    monkeypatch.setattr(worker, "load_scan", lambda *_: np.zeros((3, 3)))
    monkeypatch.setattr(
        worker, "transform_points", lambda points, _registration: points
    )
    monkeypatch.setattr(worker, "sampling_provenance", lambda *_: {"point_count": 3})
    monkeypatch.setattr(
        "trimesh.load", lambda *_args, **_kwargs: SimpleNamespace(vertices=vertices)
    )

    assert worker.main(argv) == 2
    refusal = json.loads(capsys.readouterr().out)
    assert refusal == {
        "status": "REFUSED",
        "reason": "INVALID_MESH_REFERENCE_ENVELOPE",
    }
    assert not output.exists()


def test_obj_worker_refuses_non_mesh_loader_result(tmp_path, monkeypatch, capsys):
    argv, output = _args(
        tmp_path, kind="obj", config={"template": "MOUNTING_ADAPTER_PLATE_V1"}
    )
    monkeypatch.setattr(worker, "load_scan", lambda *_: np.zeros((3, 3)))
    monkeypatch.setattr(
        worker, "transform_points", lambda points, _registration: points
    )
    monkeypatch.setattr(worker, "sampling_provenance", lambda *_: {"point_count": 3})
    monkeypatch.setattr(
        "trimesh.load", lambda *_args, **_kwargs: SimpleNamespace(geometry={})
    )

    assert worker.main(argv) == 2
    assert json.loads(capsys.readouterr().out) == {
        "status": "REFUSED",
        "reason": "INVALID_MESH_REFERENCE_ENVELOPE",
    }
    assert not output.exists()
