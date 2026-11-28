"""CAD worker integration checks, including STEP round-trip validation."""

from __future__ import annotations

import json
from types import SimpleNamespace

import numpy as np
import pytest

from scan2cad_recovery import design_worker
from scan2cad_recovery.design_around import (
    DesignError,
    adapter_plan,
    design_plan,
    validate_mounting_points,
)

pytestmark = pytest.mark.integration


def _scan_points():
    return np.asarray(
        [[x, y, z] for x in (-40, 40) for y in (-20, 20) for z in (0, 5)] * 20,
        dtype=float,
    )


def _worker_plan(template="guard"):
    points = _scan_points()
    if template == "adapter":
        return adapter_plan(
            points,
            standoff_height_mm=10.0,
            plate_thickness_mm=5.0,
            hole_diameter_mm=3.0,
            margin_mm=5.0,
        )
    return design_plan(
        points,
        clearance_mm=0.3,
        wall_mm=4.0,
        height_mm=8.0,
        hole_diameter_mm=2.0,
        assembly_travel_mm=25.0,
        forbidden_volumes=[],
    )


@pytest.mark.parametrize("template", ["guard", "adapter"])
def test_worker_builds_reimported_step_for_each_template(tmp_path, capsys, template):
    points = _scan_points()
    if template == "adapter":
        plan = adapter_plan(
            points,
            standoff_height_mm=10.0,
            plate_thickness_mm=5.0,
            hole_diameter_mm=3.0,
            margin_mm=5.0,
        )
    else:
        plan = design_plan(
            points,
            clearance_mm=0.3,
            wall_mm=4.0,
            height_mm=8.0,
            hole_diameter_mm=2.0,
            assembly_travel_mm=25.0,
            forbidden_volumes=[],
        )
    payload = {
        "plan": plan,
        "mounting_points": plan["suggested_mounting_points"],
    }
    input_path = tmp_path / "input.json"
    input_path.write_text(json.dumps(payload, allow_nan=False), encoding="utf-8")
    output = tmp_path / "output"

    assert (
        design_worker.main(["--input", str(input_path), "--output", str(output)]) == 0
    )
    assert json.loads(capsys.readouterr().out) == {
        "status": "BUILT",
        "validation_status": "UNKNOWN_DUE_TO_INCOMPLETE_SCAN",
    }
    assert {
        "guard.step",
        "guard.stl",
        "guard.py",
        "design.cad.json",
        "collision_report.json",
    } <= {path.name for path in output.iterdir()}
    report = json.loads((output / "collision_report.json").read_text())
    design_ir = json.loads((output / "design.cad.json").read_text())
    assert report["brep_valid"] is True
    assert report["solid_count"] == 1
    assert report["step_reimport"] is True
    assert report["step_volume_mm3"] == pytest.approx(report["expected_volume_mm3"])
    assert report["not_metrological_certification"] is True
    assert design_ir["source_scan_coverage"] == "UNKNOWN"
    assert design_ir["parameters"]["mounting_points"] == validate_mounting_points(
        plan, plan["suggested_mounting_points"]
    )


def test_worker_refuses_collision_plan_before_creating_output(tmp_path, capsys):
    plan = design_plan(
        _scan_points(),
        clearance_mm=0.3,
        wall_mm=4.0,
        height_mm=8.0,
        hole_diameter_mm=2.0,
        assembly_travel_mm=25.0,
        forbidden_volumes=[
            {"name": "cable", "min_xyz_mm": [42, -1, 14], "max_xyz_mm": [43, 1, 16]}
        ],
    )
    assert plan["collision_result"] == "POSSIBLE_COLLISION"
    input_path = tmp_path / "input.json"
    input_path.write_text(
        json.dumps(
            {"plan": plan, "mounting_points": plan["suggested_mounting_points"]},
            allow_nan=False,
        ),
        encoding="utf-8",
    )
    output = tmp_path / "output"

    assert (
        design_worker.main(["--input", str(input_path), "--output", str(output)]) == 2
    )
    refusal = json.loads(capsys.readouterr().out)
    assert refusal == {
        "status": "REFUSED",
        "reason": "ASSEMBLY_COLLISION_BLOCKS_BUILD",
    }
    assert not output.exists()


@pytest.mark.parametrize("template", ["guard", "adapter"])
def test_worker_refuses_invalid_brep_before_export(tmp_path, monkeypatch, template):
    plan = _worker_plan(template)

    class InvalidShape:
        def isValid(self):
            return False

    class FakeWorkplane:
        def __getattr__(self, _name):
            return lambda *_args, **_kwargs: self

        def val(self):
            return InvalidShape()

    monkeypatch.setattr(design_worker.cq, "Workplane", lambda *_args: FakeWorkplane())
    output = tmp_path / "output"

    with pytest.raises(DesignError, match="INVALID_GUARD_BREP_OR_VOLUME"):
        design_worker.build(
            {"plan": plan, "mounting_points": plan["suggested_mounting_points"]},
            output,
        )
    assert not (output / "guard.step").exists()


def test_worker_refuses_step_volume_mismatch(tmp_path, monkeypatch):
    plan = _worker_plan()
    g = plan["geometry"]
    expected = (
        g["outer_length_mm"] * g["outer_width_mm"]
        - g["inner_length_mm"] * g["inner_width_mm"]
        - 4 * np.pi * (g["hole_diameter_mm"] / 2) ** 2
    ) * g["guard_height_mm"]

    class Shape:
        def __init__(self, volume):
            self.volume = volume

        def isValid(self):
            return True

        def Solids(self):
            return [self]

        def Volume(self):
            return self.volume

    class FakeWorkplane:
        def __getattr__(self, _name):
            return lambda *_args, **_kwargs: self

        def val(self):
            return Shape(expected)

    monkeypatch.setattr(design_worker.cq, "Workplane", lambda *_args: FakeWorkplane())
    monkeypatch.setattr(design_worker.cq.exporters, "export", lambda *_args: None)
    monkeypatch.setattr(
        design_worker.cq.importers,
        "importStep",
        lambda *_args: SimpleNamespace(val=lambda: Shape(expected + 1.0)),
    )

    with pytest.raises(DesignError, match="GUARD_STEP_REIMPORT_FAILED"):
        design_worker.build(
            {"plan": plan, "mounting_points": plan["suggested_mounting_points"]},
            tmp_path / "output",
        )
