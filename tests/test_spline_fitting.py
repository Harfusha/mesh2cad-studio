"""Unit tests for B-Spline curve and wavy surface fitting (§15–18)."""
from __future__ import annotations
import math
import numpy as np
import pytest

from scan2cad_recovery.spline_fitting import (
    fit_spline_profile,
    fit_wavy_surface,
    SplineFittingError,
)
from scan2cad_recovery.cad_compiler import CadCompiler
pytestmark = pytest.mark.unit


def test_spline_contour_fitting_cad():
    # Oval / ellipse points in XY with extrusion along Z
    theta = np.linspace(0, 2 * math.pi, 60, endpoint=False)
    x = 30.0 * np.cos(theta)
    y = 15.0 * np.sin(theta)
    z = np.linspace(0, 10, 60)
    pts = np.column_stack([x, y, z])

    res = fit_spline_profile(pts, target_control_points=12)
    assert res["family"] == "ORGANIC_SPLINE_PROFILE"
    assert res["status"] == "REVIEW_REQUIRED"
    assert res["parameters"]["extrude_height"] == 10.0

    cad_ir = res["cad_ir"]
    compiler = CadCompiler(cad_ir)
    solid = compiler.compile_to_brep()
    assert solid.val().isValid() is True
    assert solid.val().Volume() > 0.0


def test_wavy_surface_fitting_rms_tolerance():
    # Mathematical smooth wavy surface: z = 0.02 * sin(0.1*x) * cos(0.1*y)
    xs = np.linspace(-20, 20, 12)
    ys = np.linspace(-20, 20, 12)
    grid_x, grid_y = np.meshgrid(xs, ys)
    grid_z = 0.02 * np.sin(0.1 * grid_x) * np.cos(0.1 * grid_y)

    pts = np.column_stack([grid_x.ravel(), grid_y.ravel(), grid_z.ravel()])

    res = fit_wavy_surface(pts, degree=3, max_rms_mm=0.05)
    assert res["within_tolerance"] is True
    assert res["status"] == "SURFACE_FITTED"
    assert res["rms_error_mm"] <= 0.05
    assert res["points_count"] == 144
