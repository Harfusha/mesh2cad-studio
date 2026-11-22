from __future__ import annotations

import numpy as np
import pytest
from scan2cad_recovery.generic_brep_reconstruction import (
    GenericBRepError,
    make_planar_face_from_boundary,
    reconstruct_generic_brep,
)

pytestmark = pytest.mark.unit


def test_make_planar_face_from_boundary():
    p0 = np.array([0.0, 0.0, 10.0])
    normal = np.array([0.0, 0.0, 1.0])
    # 4 corners of a rectangle in 3D
    pts = np.array([
        [0.0, 0.0, 10.0],
        [30.0, 0.0, 10.0],
        [30.0, 20.0, 10.0],
        [0.0, 20.0, 10.0],
    ])
    face = make_planar_face_from_boundary(p0, normal, pts)
    assert face is not None


def test_reconstruct_generic_brep_box_with_hole():
    # Synthetic box with top/bottom/side planes and a vertical cylinder bore
    pts_list = []
    # Top and bottom planes
    for z in (0.0, 25.0):
        x, y = np.meshgrid(np.linspace(0, 50, 8), np.linspace(0, 40, 8))
        pts_list.append(np.column_stack([x.ravel(), y.ravel(), np.full(64, z)]))

    # Cylinder bore at center (25, 20), radius 6
    theta = np.linspace(0, 2 * np.pi, 30, endpoint=False)
    z_cyl = np.linspace(0, 25, 10)
    th_g, z_g = np.meshgrid(theta, z_cyl)
    cx = 25.0 + 6.0 * np.cos(th_g).ravel()
    cy = 20.0 + 6.0 * np.sin(th_g).ravel()
    cz = z_g.ravel()
    pts_list.append(np.column_stack([cx, cy, cz]))

    all_pts = np.vstack(pts_list)
    res = reconstruct_generic_brep(all_pts, distance_threshold_mm=0.8, min_inliers=20)

    assert res["is_solid"] is True
    assert res["volume_mm3"] > 0.0
    assert res["reconstruction_mode"] == "GENERIC_BOUNDARY_BREP"
    assert len(res["step_bytes"]) > 1000
    assert res["step_bytes"].startswith(b"ISO-10303-21;")


def test_generic_brep_error_guards():
    with pytest.raises(GenericBRepError, match="INSUFFICIENT_POINTS"):
        reconstruct_generic_brep(np.zeros((5, 3)))
