"""Unit tests for swept pipe elbow geometry reconstruction (§RE-006)."""
from __future__ import annotations

import math
from pathlib import Path
import numpy as np
import pytest

from scan2cad_recovery.pipe_geometry import pipe_elbow_proposal, PipeGeometryError
from scan2cad_recovery.dxf_exporter import export_manufacturing_dxf

pytestmark = pytest.mark.unit


def _generate_synthetic_elbow_points(
    r_bend: float = 60.0,
    outer_diam: float = 30.0,
    wall_th: float = 3.5,
    angle_deg: float = 90.0,
    n_points: int = 1500,
) -> np.ndarray:
    """Generate surface points of a 90-degree swept pipe elbow."""
    rng = np.random.default_rng(202)
    r_out = outer_diam / 2.0
    r_in = r_out - wall_th
    max_angle_rad = math.radians(angle_deg)

    pts = []
    # 1. Outer toroidal mantle
    n_out = int(n_points * 0.70)
    phi = rng.uniform(0, max_angle_rad, size=n_out)  # angle along bend
    theta = rng.uniform(0, 2 * math.pi, size=n_out)  # angle around pipe tube
    # Centerline point at (r_bend * cos(phi), r_bend * sin(phi), 0)
    cx = r_bend * np.cos(phi)
    cy = r_bend * np.sin(phi)
    # Tube cross section offset in normal and binormal
    # normal is radial outward from bend center: (cos(phi), sin(phi), 0)
    # binormal is along Z: (0, 0, 1)
    x = cx + r_out * np.cos(theta) * np.cos(phi)
    y = cy + r_out * np.cos(theta) * np.sin(phi)
    z = r_out * np.sin(theta)
    pts.append(np.column_stack([x, y, z]))

    # 2. End face rings at phi = 0 and phi = max_angle_rad
    for end_phi in (0.0, max_angle_rad):
        n_end = int(n_points * 0.15)
        r_ann = np.sqrt(rng.uniform(r_in**2, r_out**2, size=n_end))
        th_ann = rng.uniform(0, 2 * math.pi, size=n_end)
        cx_end = r_bend * math.cos(end_phi)
        cy_end = r_bend * math.sin(end_phi)
        ex = cx_end + r_ann * np.cos(th_ann) * math.cos(end_phi)
        ey = cy_end + r_ann * np.cos(th_ann) * math.sin(end_phi)
        ez = r_ann * np.sin(th_ann)
        pts.append(np.column_stack([ex, ey, ez]))

    all_pts = np.vstack(pts)
    noise = rng.normal(0, 0.04, size=all_pts.shape)
    return all_pts + noise


def test_standard_90deg_elbow_proposal():
    pts = _generate_synthetic_elbow_points(
        r_bend=50.0,
        outer_diam=25.0,
        wall_th=3.0,
        angle_deg=90.0,
    )
    result = pipe_elbow_proposal(pts, default_angle_deg=90.0)

    assert result["family"] == "SWEPT_PIPE_ELBOW"
    assert result["status"] == "REVIEW_REQUIRED"

    p = result["parameters"]
    assert 22.0 <= p["outer_diameter"] <= 28.0
    assert 40.0 <= p["bend_radius"] <= 60.0
    assert p["angle_deg"] == 90.0
    assert p["wall_thickness"] > 0.5

    # B-Rep validation
    assert result["volume_mm3"] > 5000.0
    assert result["cad_ir"]["features"][0]["operation"] == "TORUS_SEGMENT"


def test_45deg_elbow_proposal():
    pts = _generate_synthetic_elbow_points(
        r_bend=70.0,
        outer_diam=35.0,
        wall_th=4.0,
        angle_deg=45.0,
    )
    result = pipe_elbow_proposal(pts, default_angle_deg=45.0)

    assert result["family"] == "SWEPT_PIPE_ELBOW"
    assert result["parameters"]["angle_deg"] == 45.0
    assert result["volume_mm3"] > 5000.0


def test_pipe_elbow_dxf_export(tmp_path: Path):
    pts = _generate_synthetic_elbow_points(
        r_bend=60.0,
        outer_diam=30.0,
        wall_th=3.5,
        angle_deg=90.0,
    )
    proposal = pipe_elbow_proposal(pts)
    dxf_path = tmp_path / "elbow.dxf"

    out = export_manufacturing_dxf(proposal["cad_ir"], dxf_path)
    assert out.is_file()
    content = out.read_text(encoding="ascii")
    assert "OUTLINE" in content
    assert "CENTERLINES" in content
    assert "PIPE ELBOW" in content


def test_pipe_elbow_errors():
    with pytest.raises(PipeGeometryError, match="POINTS_MUST_BE_AT_LEAST_30"):
        pipe_elbow_proposal(np.zeros((15, 3)))

    bad = np.ones((50, 3))
    bad[10, 0] = np.nan
    with pytest.raises(PipeGeometryError, match="NONFINITE_COORDINATES"):
        pipe_elbow_proposal(bad)

    degen = np.zeros((100, 3))
    with pytest.raises(PipeGeometryError, match="DEGENERATE_PIPE_DIMENSIONS"):
        pipe_elbow_proposal(degen)
