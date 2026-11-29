"""Unit tests for stepped rotary shaft reconstruction (RE-003) and symmetric repair (RE-004) (§15–18)."""
from __future__ import annotations
import math
import numpy as np
import pytest

from scan2cad_recovery.shaft_geometry import (
    shaft_proposal,
    reconstruct_damaged_symmetric_part,
    ShaftGeometryError,
)
from scan2cad_recovery.cad_compiler import CadCompiler
from scan2cad_recovery.dxf_exporter import export_manufacturing_dxf
pytestmark = pytest.mark.unit


def make_synthetic_3step_shaft(
    r1: float = 8.0, l1: float = 15.0,
    r2: float = 14.0, l2: float = 25.0,
    r3: float = 10.0, l3: float = 20.0,
    n_pts_per_step: int = 200,
) -> np.ndarray:
    """Generate synthetic point cloud for a 3-step stepped shaft aligned with Z."""
    pts = []
    rng = np.random.default_rng(42)

    steps = [(r1, 0.0, l1), (r2, l1, l1 + l2), (r3, l1 + l2, l1 + l2 + l3)]
    for r, z0, z1 in steps:
        # Cylindrical surface points
        theta = rng.uniform(0, 2 * math.pi, n_pts_per_step)
        z = rng.uniform(z0, z1, n_pts_per_step)
        x = r * np.cos(theta) + rng.normal(0, 0.01, n_pts_per_step)
        y = r * np.sin(theta) + rng.normal(0, 0.01, n_pts_per_step)
        pts.append(np.column_stack([x, y, z]))

    return np.vstack(pts)


def test_stepped_shaft_reconstruction_3steps():
    pts = make_synthetic_3step_shaft(r1=8.0, l1=15.0, r2=14.0, l2=25.0, r3=10.0, l3=20.0)
    proposal = shaft_proposal(pts, num_steps=3)

    assert proposal["family"] == "STEPPED_ROTARY_SHAFT"
    assert proposal["confidence"] >= 0.9
    params = proposal["parameters"]
    assert params["step_count"] == 3
    assert abs(params["total_length"] - 60.0) < 1.0

    steps = params["steps"]
    assert len(steps) == 3
    # Step 1
    assert abs(steps[0]["radius"] - 8.0) < 0.5
    assert abs(steps[0]["length"] - 15.0) < 1.0
    # Step 2
    assert abs(steps[1]["radius"] - 14.0) < 0.5
    assert abs(steps[1]["length"] - 25.0) < 1.0
    # Step 3
    assert abs(steps[2]["radius"] - 10.0) < 0.5
    assert abs(steps[2]["length"] - 20.0) < 1.0

    # Verify CAD IR and B-Rep compilation
    cad_ir = proposal["cad_ir"]
    compiler = CadCompiler(cad_ir)
    solid = compiler.compile_to_brep()
    assert solid.val().isValid() is True
    assert solid.val().Volume() > 0.0


def test_produced_stepped_shaft_cad_ir_exports_to_dxf(tmp_path):
    proposal = shaft_proposal(make_synthetic_3step_shaft(), num_steps=3)
    dxf_path = export_manufacturing_dxf(proposal["cad_ir"], tmp_path / "shaft.dxf")

    assert dxf_path.is_file()
    dxf = dxf_path.read_text(encoding="ascii")
    assert "STEPPED SHAFT L_TOTAL=" in dxf
    assert len(proposal["cad_ir"]["parameters"]["steps"]) == 3


def test_stepped_shaft_invalid_inputs():
    with pytest.raises(ShaftGeometryError):
        shaft_proposal(np.zeros((5, 3)))

    with pytest.raises(ShaftGeometryError):
        shaft_proposal(np.array([[float("nan"), 0, 0]] * 25))


def test_symmetric_damaged_part_reconstruction():
    # Intact half of a symmetrical plate (x from 0 to 40, y from -20 to 20, z from 0 to 6)
    rng = np.random.default_rng(123)
    n = 150
    x = rng.uniform(0.0, 40.0, n)
    x[0] = 0.0
    x[1] = 40.0
    y = rng.uniform(-20.0, 20.0, n)
    z = rng.uniform(0.0, 6.0, n)
    intact_half = np.column_stack([x, y, z])

    res = reconstruct_damaged_symmetric_part(intact_half, symmetry_plane="YZ")

    assert res["family"] == "SYMMETRIC_REPAIRED_COMPONENT"
    assert res["status"] == "REPAIRED_SYMMETRY_VERIFIED"
    assert res["restored_points_count"] == 2 * res["intact_points_count"]

    # Verify B-Rep compile
    compiler = CadCompiler(res["cad_ir"])
    solid = compiler.compile_to_brep()
    assert solid.val().isValid() is True
    # Length should be restored to ~80mm (40mm * 2)
    assert abs(res["parameters"]["length"] - 80.0) < 1.0
