from __future__ import annotations

import numpy as np
import pytest
from scan2cad_recovery.cad_sketcher import (
    SketcherError,
    compile_sketch_to_cadquery,
    compute_plane_basis,
    fit_slice_arc,
    fit_slice_circle,
    fit_slice_line,
    slice_mesh_plane,
    slice_point_cloud_plane,
)

pytestmark = pytest.mark.unit


def test_compute_plane_basis_orthonormality():
    normal = np.array([0.0, 0.0, 1.0])
    u, v, w = compute_plane_basis(normal)
    assert np.isclose(np.linalg.norm(u), 1.0)
    assert np.isclose(np.linalg.norm(v), 1.0)
    assert np.isclose(np.linalg.norm(w), 1.0)
    assert np.isclose(np.dot(u, v), 0.0)
    assert np.isclose(np.dot(u, w), 0.0)
    assert np.isclose(np.dot(v, w), 0.0)


def test_slice_point_cloud_plane():
    # Box of points around origin
    pts = np.random.uniform(-10, 10, (1000, 3))
    res = slice_point_cloud_plane(pts, plane_point=np.array([0, 0, 0]), plane_normal=np.array([0, 0, 1]), thickness_mm=1.0)
    assert res["point_count"] > 0
    assert res["points_2d"].shape[1] == 2
    # All sliced points must have Z within [-0.5, 0.5]
    assert np.all(np.abs(res["points_3d"][:, 2]) <= 0.5)


def test_slice_mesh_plane():
    # Simple tetrahedron
    verts = np.array([
        [0.0, 0.0, -5.0],
        [10.0, 0.0, 5.0],
        [0.0, 10.0, 5.0],
        [-10.0, -10.0, 5.0],
    ])
    faces = np.array([
        [0, 1, 2],
        [0, 2, 3],
        [0, 3, 1],
        [1, 3, 2],
    ])
    res = slice_mesh_plane(verts, faces, plane_point=np.array([0, 0, 0]), plane_normal=np.array([0, 0, 1]))
    assert res["segment_count"] >= 3
    assert len(res["segments_2d"]) >= 3


def test_fit_slice_line():
    # 2D line with small Gaussian noise
    t = np.linspace(0, 50, 50)
    noise = np.random.normal(0, 0.02, 50)
    pts_2d = np.column_stack([t, 2.0 * t + 5.0 + noise])

    res = fit_slice_line(pts_2d)
    assert res["type"] == "LINE"
    assert res["length"] > 100.0
    assert res["rms_residual_mm"] < 0.1


def test_fit_slice_circle():
    # 2D circle with small noise
    theta = np.linspace(0, 2 * np.pi, 60, endpoint=False)
    r = 25.0
    noise = np.random.normal(0, 0.02, 60)
    x = 10.0 + (r + noise) * np.cos(theta)
    y = -5.0 + (r + noise) * np.sin(theta)
    pts_2d = np.column_stack([x, y])

    res = fit_slice_circle(pts_2d)
    assert res["type"] == "CIRCLE"
    assert np.isclose(res["center"][0], 10.0, atol=0.2)
    assert np.isclose(res["center"][1], -5.0, atol=0.2)
    assert np.isclose(res["radius"], 25.0, atol=0.2)
    assert res["rms_residual_mm"] < 0.1


def test_fit_slice_arc():
    # Half circle arc
    theta = np.linspace(0, np.pi, 40)
    r = 15.0
    x = (r) * np.cos(theta)
    y = (r) * np.sin(theta)
    pts_2d = np.column_stack([x, y])

    res = fit_slice_arc(pts_2d)
    assert res["type"] == "ARC"
    assert np.isclose(res["radius"], 15.0, atol=0.2)


def test_compile_sketch_to_cadquery():
    # Rectangle with circle hole
    entities = [
        {"type": "RECTANGLE", "center": [0, 0], "width": 40.0, "height": 30.0},
    ]
    res = compile_sketch_to_cadquery(entities, depth_mm=12.0)
    assert res["is_solid"] is True
    assert np.isclose(res["volume_mm3"], 40.0 * 30.0 * 12.0, atol=1.0)
    assert len(res["step_bytes"]) > 500
    assert "extrude(12.0)" in res["python_code"]


def test_sketcher_error_guards():
    with pytest.raises(SketcherError, match="PLANE_NORMAL"):
        compute_plane_basis(np.array([0, 0, 0]))

    with pytest.raises(SketcherError, match="AT_LEAST_TWO_POINTS"):
        fit_slice_line(np.array([[1.0, 2.0]]))

    with pytest.raises(SketcherError, match="NO_SKETCH_ENTITIES"):
        compile_sketch_to_cadquery([])
