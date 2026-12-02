"""Tests for NURBS & B-Spline Multi-Patch Surface Fitting Engine."""
from __future__ import annotations

import tempfile
from pathlib import Path
import cadquery as cq
import numpy as np
import pytest

from scan2cad_recovery.nurbs_fitter import fit_nurbs_surface_patches

pytestmark = pytest.mark.unit


def test_nurbs_fitter_synthetic_curved_sheet():
    # Parabolic surface z = 0.005 * (x^2 - y^2)
    x = np.linspace(-30, 30, 25)
    y = np.linspace(-15, 15, 20)
    xx, yy = np.meshgrid(x, y)
    zz = 0.005 * (xx**2 - yy**2)

    pts = np.column_stack([xx.ravel(), yy.ravel(), zz.ravel()])

    res = fit_nurbs_surface_patches(pts, grid_res_u=10, grid_res_v=8)
    assert res["status"] == "FITTED"
    assert res["face_count"] == 9  # 10 wires -> 9 ruled faces
    assert res["surface_area_mm2"] > 1000.0
    assert res["rms_residual_mm"] < 0.20
    assert res["p95_residual_mm"] < 0.40

    shell = res["shell"]
    assert shell.isValid()


def test_nurbs_fitter_step_export_and_reimport(tmp_path: Path):
    x = np.linspace(0, 50, 20)
    y = np.linspace(0, 30, 15)
    xx, yy = np.meshgrid(x, y)
    zz = 5.0 * np.sin(xx / 10.0)

    pts = np.column_stack([xx.ravel(), yy.ravel(), zz.ravel()])

    res = fit_nurbs_surface_patches(pts, grid_res_u=8, grid_res_v=6)
    shell = res["shell"]

    step_path = tmp_path / "nurbs_surface.step"
    cq.exporters.export(shell, str(step_path))
    assert step_path.exists()
    assert step_path.stat().st_size > 500

    imported = cq.importers.importStep(str(step_path)).val()
    assert imported.isValid()
    assert len(imported.Faces()) >= 7


def test_nurbs_fitter_rejects_insufficient_points():
    pts = np.zeros((8, 3))
    with pytest.raises(ValueError, match="INSUFFICIENT_GEOMETRY"):
        fit_nurbs_surface_patches(pts)


def test_nurbs_reports_actual_open_surface_and_rejects_bad_grid():
    x, y = np.meshgrid(np.linspace(-4, 4, 12), np.linspace(-3, 3, 12))
    points = np.column_stack((x.ravel(), y.ravel(), (0.1*x*x).ravel()))
    result = fit_nurbs_surface_patches(points, grid_res_u=5, grid_res_v=5)
    assert result["representation"] == "OPEN_SHEET"
    assert result["residual_method"] == "POINT_TO_BREP_SURFACE"
    assert result["residual_sample_count"] == len(points)
    assert not result["independent_validation"]
    with pytest.raises(ValueError, match="INVALID_NURBS_GRID_RESOLUTION"):
        fit_nurbs_surface_patches(points, grid_res_u=1)
