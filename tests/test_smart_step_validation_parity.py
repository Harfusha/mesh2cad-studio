"""Parity checks for in-process and isolated SMART STEP validation."""

from __future__ import annotations

import pytest

from scan2cad_recovery.smart_cad_engine import (
    HAS_OCP,
    _run_isolated_step_validation,
    validate_step_roundtrip,
)


pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE required for STEP export"),
]


def test_isolated_step_validation_matches_multi_solid_result(tmp_path):
    import cadquery as cq

    first = cq.Workplane("XY").box(4, 5, 6).val()
    second = cq.Workplane("XY").transformed(offset=(20, 0, 0)).box(2, 2, 2).val()
    path = tmp_path / "multiple.step"
    cq.Compound.makeCompound([first, second]).exportStep(str(path))

    in_process = validate_step_roundtrip(path)
    isolated = _run_isolated_step_validation(path)

    assert in_process is True
    assert isolated is in_process


def test_isolated_step_validation_rejects_solid_with_loose_face(tmp_path):
    import cadquery as cq

    solid = cq.Workplane("XY").box(4, 5, 6).val()
    wire = cq.Workplane("XY").transformed(offset=(40, 0, 0)).rect(2, 2).val()
    loose_face = cq.Face.makeFromWires(wire)
    path = tmp_path / "solid-and-loose-face.step"
    cq.Compound.makeCompound([solid, loose_face]).exportStep(str(path))

    in_process = validate_step_roundtrip(path)
    isolated = _run_isolated_step_validation(path)

    assert in_process is False
    assert isolated is in_process
