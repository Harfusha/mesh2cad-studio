"""Tests for Universal Adaptive CAD Reconstruction Pipeline (Template-Free Reverse Engineering)."""

from __future__ import annotations

import tempfile
from pathlib import Path

import numpy as np
import pytest
import trimesh

from scan2cad_recovery.metrology_benchmark import benchmark_cad_reconstruction_accuracy
from scan2cad_recovery.universal_cad_reconstruction import (
    UniversalReconstructionError,
    detect_geometry_topology_class,
    fit_prismatic_solid_from_points,
    reconstruct_universal_cad,
)

pytestmark = pytest.mark.unit


def test_detect_geometry_topology_class_prismatic():
    # Points on 6 faces of a cube with parallel opposing planar normals
    primitives = [
        {"type": "PLANAR_SURFACE", "plane_normal": [0, 0, 1], "inliers": list(range(50))},
        {"type": "PLANAR_SURFACE", "plane_normal": [0, 0, -1], "inliers": list(range(50, 100))},
        {"type": "PLANAR_SURFACE", "plane_normal": [1, 0, 0], "inliers": list(range(100, 150))},
    ]
    pts = np.random.uniform(-10, 10, (150, 3))
    topo = detect_geometry_topology_class(pts, primitives)
    assert topo["strategy"] == "PRISMATIC_EXTRUSION"
    assert topo["confidence"] > 0.5


def test_detect_geometry_topology_class_revolute():
    # Cylinder covering > 25% of points
    primitives = [
        {"type": "CYLINDRICAL_SURFACE", "radius_mm": 15.0, "axis_direction": [0, 0, 1], "inliers": list(range(60))},
    ]
    pts = np.random.uniform(-10, 10, (100, 3))
    topo = detect_geometry_topology_class(pts, primitives)
    assert topo["strategy"] == "REVOLUTE_TURNING"


def test_fit_prismatic_solid_from_points_creates_valid_solid():
    pts_box = np.random.uniform(-15, 15, (200, 3))
    solid = fit_prismatic_solid_from_points(pts_box, extrusion_axis=np.array([0, 0, 1]))
    assert solid.val().isValid()
    assert solid.val().Volume() > 0


def test_universal_cad_reconstruction_cube(tmp_path: Path):
    box = trimesh.creation.box([30, 20, 10])
    res = reconstruct_universal_cad(box, output_dir=tmp_path / "cad_cube")

    assert res["status"] == "SUCCESS"
    assert res["solid_count"] == 1
    assert Path(res["step_path"]).is_file()
    assert Path(res["stl_path"]).is_file()

    rec_mesh = trimesh.load(res["stl_path"])
    acc = benchmark_cad_reconstruction_accuracy(rec_mesh, box, tolerance_class="f")
    assert acc["strict_compliance_pct"] >= 95.0


def test_universal_cad_reconstruction_from_pointcloud(tmp_path: Path):
    box = trimesh.creation.box([25, 25, 25])
    pts, _ = trimesh.sample.sample_surface(box, 1500, seed=42)

    res = reconstruct_universal_cad(pts, output_dir=tmp_path / "cad_pts")
    assert res["status"] == "SUCCESS"
    assert res["solid_count"] == 1
    assert res["volume_mm3"] > 0


def test_universal_cad_reconstruction_error_guards():
    with pytest.raises(UniversalReconstructionError, match="Points must be"):
        reconstruct_universal_cad(np.zeros((10, 2)))

    with pytest.raises(FileNotFoundError):
        reconstruct_universal_cad("non_existent_file_xyz123.stl")
