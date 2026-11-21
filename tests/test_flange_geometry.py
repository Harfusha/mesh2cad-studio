"""Unit tests for circular flange with bolt circle reconstruction (§RE-005)."""
from __future__ import annotations

import math
from pathlib import Path
import numpy as np
import pytest

from scan2cad_recovery.flange_geometry import flange_proposal, FlangeGeometryError
from scan2cad_recovery.dxf_exporter import export_manufacturing_dxf

pytestmark = pytest.mark.unit


def _generate_synthetic_flange_points(
    outer_diam: float = 120.0,
    flange_th: float = 16.0,
    bore_diam: float = 40.0,
    pcd: float = 85.0,
    hole_count: int = 4,
    hole_diam: float = 10.0,
    hub_diam: float = 0.0,
    hub_h: float = 0.0,
    n_points: int = 2500,
) -> np.ndarray:
    """Generate synthetic surface points of a circular mounting flange."""
    rng = np.random.default_rng(42)
    pts = []

    r_out = outer_diam / 2.0
    r_bore = bore_diam / 2.0
    r_pcd = pcd / 2.0
    r_hole = hole_diam / 2.0

    # 1. Flange top and bottom planar faces
    for z in (0.0, flange_th):
        n_face = n_points // 4
        # sample annular region
        r = np.sqrt(rng.uniform(r_bore**2, r_out**2, size=n_face))
        theta = rng.uniform(0, 2 * math.pi, size=n_face)
        x = r * np.cos(theta)
        y = r * np.sin(theta)

        # Filter out points that fall inside bolt holes
        valid = np.ones(n_face, dtype=bool)
        for i in range(hole_count):
            hx = r_pcd * math.cos(2 * math.pi * i / hole_count)
            hy = r_pcd * math.sin(2 * math.pi * i / hole_count)
            dist_sq = (x - hx) ** 2 + (y - hy) ** 2
            valid &= (dist_sq > (r_hole * 1.05) ** 2)

        pts.append(np.column_stack([x[valid], y[valid], np.full(np.sum(valid), z)]))

    # 2. Outer cylindrical surface
    n_cyl = n_points // 4
    theta_cyl = rng.uniform(0, 2 * math.pi, size=n_cyl)
    z_cyl = rng.uniform(0, flange_th, size=n_cyl)
    pts.append(np.column_stack([r_out * np.cos(theta_cyl), r_out * np.sin(theta_cyl), z_cyl]))

    # 3. Inner bore cylindrical surface
    n_bore = n_points // 6
    theta_bore = rng.uniform(0, 2 * math.pi, size=n_bore)
    z_bore = rng.uniform(0, flange_th + hub_h, size=n_bore)
    pts.append(np.column_stack([r_bore * np.cos(theta_bore), r_bore * np.sin(theta_bore), z_bore]))

    # 4. Optional Hub
    if hub_diam > bore_diam and hub_h > 0:
        r_hub = hub_diam / 2.0
        n_hub = n_points // 6
        theta_hub = rng.uniform(0, 2 * math.pi, size=n_hub)
        z_hub = rng.uniform(flange_th, flange_th + hub_h, size=n_hub)
        pts.append(np.column_stack([r_hub * np.cos(theta_hub), r_hub * np.sin(theta_hub), z_hub]))

    all_pts = np.vstack(pts)
    # Add slight realistic measurement noise (sigma = 0.05 mm)
    noise = rng.normal(0, 0.05, size=all_pts.shape)
    return all_pts + noise


def test_standard_4_hole_flange_proposal():
    pts = _generate_synthetic_flange_points(
        outer_diam=100.0,
        flange_th=12.0,
        bore_diam=30.0,
        pcd=65.0,
        hole_count=4,
        hole_diam=8.0,
    )
    result = flange_proposal(pts, default_hole_count=4, default_hole_diameter=8.0)

    assert result["family"] == "CIRCULAR_FLANGE_BOLT_CIRCLE"
    assert result["status"] == "REVIEW_REQUIRED"
    assert result["has_hub"] is False

    p = result["parameters"]
    assert 96.0 <= p["outer_diameter"] <= 104.0
    assert 10.0 <= p["flange_thickness"] <= 14.0
    assert 25.0 <= p["bore_diameter"] <= 35.0
    assert p["hole_count"] == 4
    assert p["hole_diameter"] == 8.0

    # B-Rep validation
    assert result["volume_mm3"] > 10_000.0
    assert result["cad_ir"]["family"] == "CIRCULAR_FLANGE_BOLT_CIRCLE"


def test_flange_with_hub_and_6_holes():
    pts = _generate_synthetic_flange_points(
        outer_diam=140.0,
        flange_th=15.0,
        bore_diam=40.0,
        pcd=100.0,
        hole_count=6,
        hole_diam=10.0,
        hub_diam=70.0,
        hub_h=15.0,
    )
    result = flange_proposal(pts, default_hole_count=6, default_hole_diameter=10.0)

    assert result["family"] == "CIRCULAR_FLANGE_BOLT_CIRCLE"
    assert result["has_hub"] is True
    p = result["parameters"]
    assert p["hole_count"] == 6
    assert 60.0 <= p.get("hub_diameter", 0.0) <= 80.0
    assert result["volume_mm3"] > 20_000.0


def test_flange_axis_permutation_realignment():
    # Generate flange with axis along X instead of Z
    pts = _generate_synthetic_flange_points(
        outer_diam=80.0,
        flange_th=10.0,
        bore_diam=25.0,
        pcd=55.0,
        hole_count=4,
    )
    # Permute Z -> X: (x, y, z) -> (z, y, x)
    perm_pts = pts[:, [2, 1, 0]]
    result = flange_proposal(perm_pts, default_hole_count=4)

    assert result["family"] == "CIRCULAR_FLANGE_BOLT_CIRCLE"
    assert 76.0 <= result["parameters"]["outer_diameter"] <= 84.0


def test_flange_dxf_export(tmp_path: Path):
    pts = _generate_synthetic_flange_points(
        outer_diam=110.0,
        flange_th=14.0,
        bore_diam=35.0,
        pcd=75.0,
        hole_count=4,
        hole_diam=8.0,
    )
    proposal = flange_proposal(pts, default_hole_count=4, default_hole_diameter=8.0)
    dxf_file = tmp_path / "flange.dxf"

    out = export_manufacturing_dxf(proposal["cad_ir"], dxf_file)
    assert out.is_file()
    content = out.read_text(encoding="ascii")
    assert "OUTLINE" in content
    assert "HOLES" in content
    assert "CENTERLINES" in content
    assert "FLANGE OD=" in content


def test_flange_error_handling():
    # Empty / too few points
    with pytest.raises(FlangeGeometryError, match="POINTS_MUST_BE_AT_LEAST_20"):
        flange_proposal(np.zeros((10, 3)))

    # Non-finite coordinates
    bad_pts = np.ones((50, 3))
    bad_pts[10, 0] = np.nan
    with pytest.raises(FlangeGeometryError, match="NONFINITE_COORDINATES"):
        flange_proposal(bad_pts)

    # Degenerate dimensions
    degen = np.zeros((100, 3))
    with pytest.raises(FlangeGeometryError, match="DEGENERATE_FLANGE_DIMENSIONS"):
        flange_proposal(degen)
