from __future__ import annotations

import numpy as np
import pytest
from scan2cad_recovery.auto_surfacing import (
    AutoSurfacingError,
    bernstein_basis_cubic,
    create_bicubic_bspline_face,
    fit_auto_surface_solid,
    generate_closed_quad_layout_patches,
    generate_open_quad_layout_patches,
)

pytestmark = pytest.mark.unit


def test_bernstein_basis_properties():
    # Partition of unity: sum of Bernstein basis functions must equal 1.0 everywhere
    for t in np.linspace(0.0, 1.0, 21):
        basis = bernstein_basis_cubic(t)
        assert len(basis) == 4
        assert np.isclose(basis.sum(), 1.0)
        assert (basis >= 0.0).all()


def test_create_bicubic_bspline_face_valid():
    ctrl = np.zeros((4, 4, 3), dtype=np.float64)
    for i in range(4):
        for j in range(4):
            ctrl[i, j] = [i * 10.0, j * 10.0, np.sin(i + j)]

    face = create_bicubic_bspline_face(ctrl)
    assert face is not None


def test_generate_quad_layout_patches_closed_and_open():
    u, v = np.mgrid[0 : 2 * np.pi : 15j, 0 : np.pi : 10j]
    x = 15.0 * np.cos(u) * np.sin(v)
    y = 15.0 * np.sin(u) * np.sin(v)
    z = 15.0 * np.cos(v)
    sphere_pts = np.vstack([x.ravel(), y.ravel(), z.ravel()]).T

    closed_patches = generate_closed_quad_layout_patches(sphere_pts, patches_per_face=1)
    assert len(closed_patches) == 6
    assert closed_patches[0].shape == (4, 4, 3)

    # Open patches
    open_patches = generate_open_quad_layout_patches(sphere_pts, grid_u=2, grid_v=2)
    assert len(open_patches) == 4
    assert open_patches[0].shape == (4, 4, 3)


def test_fit_auto_surface_solid_sphere():
    u, v = np.mgrid[0 : 2 * np.pi : 18j, 0 : np.pi : 12j]
    r = 20.0
    x = r * np.cos(u) * np.sin(v)
    y = r * np.sin(u) * np.sin(v)
    z = r * np.cos(v)
    pts = np.vstack([x.ravel(), y.ravel(), z.ravel()]).T

    res = fit_auto_surface_solid(pts, target_patches=6, closed_solid=True, hybrid=False)
    assert res["is_solid"] is True
    assert res["topology"] == "CLOSED_SOLID"
    assert res["patch_count"] == 6
    assert res["volume_mm3"] > 0.0
    assert res["surface_area_mm2"] > 0.0
    assert len(res["step_bytes"]) > 1000
    assert res["step_bytes"].startswith(b"ISO-10303-21;")


def test_fit_auto_surface_solid_open_plate():
    x, y = np.meshgrid(np.linspace(0, 40, 12), np.linspace(0, 25, 12))
    z = 1.5 * np.sin(x / 8.0) + 1.2 * np.cos(y / 6.0)
    pts = np.vstack([x.ravel(), y.ravel(), z.ravel()]).T

    res = fit_auto_surface_solid(pts, target_patches=4, closed_solid=False, hybrid=False)
    assert res["topology"] == "OPEN_SHELL"
    assert res["patch_count"] == 4
    assert len(res["step_bytes"]) > 1000


def test_fit_auto_surface_error_guards():
    with pytest.raises(AutoSurfacingError, match="INSUFFICIENT_POINTS"):
        fit_auto_surface_solid(np.zeros((5, 3)))

    with pytest.raises(AutoSurfacingError, match="NONFINITE"):
        bad_pts = np.zeros((30, 3))
        bad_pts[0, 0] = np.nan
        fit_auto_surface_solid(bad_pts)


def test_fit_bicubic_quad_patch_with_surface_sample():
    from scan2cad_recovery.auto_surfacing import fit_quad_patch_control_points

    c_sw = np.array([0.0, 0.0, 0.0])
    c_se = np.array([10.0, 0.0, 0.0])
    c_nw = np.array([0.0, 10.0, 0.0])
    c_ne = np.array([10.0, 10.0, 0.0])

    def sample_fn(u: float, v: float, p: np.ndarray) -> np.ndarray:
        return p + np.array([0.0, 0.0, np.sin(u * np.pi) * np.sin(v * np.pi) * 2.0])

    ctrl = fit_quad_patch_control_points(c_nw, c_ne, c_sw, c_se, surface_sample_func=sample_fn)
    assert ctrl.shape == (4, 4, 3)
    assert ctrl[0, 0, 2] == 0.0
    assert ctrl[1, 1, 2] > 0.0


def test_fit_auto_surface_solid_hybrid_cut():
    u, v = np.mgrid[0 : 2 * np.pi : 18j, 0 : np.pi : 12j]
    r = 25.0
    x = r * np.cos(u) * np.sin(v)
    y = r * np.sin(u) * np.sin(v)
    z = r * np.cos(v)
    pts = np.vstack([x.ravel(), y.ravel(), z.ravel()]).T

    cyl_prim = {
        "type": "CYLINDRICAL_SURFACE",
        "axis_origin": [0.0, 0.0, 0.0],
        "axis_direction": [0.0, 0.0, 1.0],
        "radius_mm": 5.0,
    }

    res = fit_auto_surface_solid(
        pts,
        target_patches=6,
        closed_solid=True,
        hybrid=True,
        primitives=[cyl_prim],
    )
    assert res["is_solid"] is True
    assert res["hybrid_features_applied"] is True
    assert res["volume_mm3"] > 0.0

