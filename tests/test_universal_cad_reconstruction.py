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


def test_unify_brep_same_domain_reduces_facets():
    from scan2cad_recovery.universal_cad_reconstruction import unify_brep_same_domain
    import cadquery as cq

    box = cq.Workplane().box(10, 10, 10)
    raw = box.val().wrapped
    unified = unify_brep_same_domain(raw)
    assert unified.isValid()
    assert len(unified.Faces()) == 6


def test_thicken_open_sheet_to_solid():
    from scan2cad_recovery.universal_cad_reconstruction import thicken_open_sheet_to_solid

    # Open 2-triangle sheet
    v = np.array([[0, 0, 0], [10, 0, 0], [10, 10, 0], [0, 10, 0]], dtype=float)
    f = np.array([[0, 1, 2], [0, 2, 3]])
    sheet = trimesh.Trimesh(vertices=v, faces=f)
    assert not sheet.is_watertight

    solid_mesh = thicken_open_sheet_to_solid(sheet, thickness_mm=2.0)
    assert solid_mesh.is_watertight
    assert solid_mesh.volume > 0


def test_fit_revolute_solid_from_points():
    from scan2cad_recovery.universal_cad_reconstruction import fit_revolute_solid_from_points

    cyl_gt = trimesh.creation.cylinder(radius=6.0, height=30.0)
    pts, _ = trimesh.sample.sample_surface(cyl_gt, 500, seed=42)

    solid = fit_revolute_solid_from_points(pts, axis_origin=[0, 0, 0], axis_direction=[0, 0, 1], radius_mm=6.0)
    assert solid.isValid()
    assert len(solid.Faces()) == 3
    assert solid.Volume() > 0


def test_evaluate_solid_points_fidelity():
    from scan2cad_recovery.universal_cad_reconstruction import (
        evaluate_solid_points_fidelity,
        fit_prismatic_solid_from_points,
    )

    # Box should have high fidelity to box points
    box = trimesh.creation.box([20, 20, 10])
    pts_box, _ = trimesh.sample.sample_surface(box, 500, seed=42)
    solid_box = fit_prismatic_solid_from_points(pts_box, extrusion_axis=[0, 0, 1])
    is_faithful, mean_d, max_d = evaluate_solid_points_fidelity(solid_box, pts_box, tolerance_mm=0.2)
    assert is_faithful
    assert mean_d < 0.05


def test_universal_reconstruction_respects_requested_face_budget(tmp_path, monkeypatch):
    import scan2cad_recovery.universal_cad_reconstruction as universal

    class EmptySegmenter:
        def __init__(self, **_kwargs):
            pass

        def segment(self, _points):
            return {"primitives": []}

    sanitize_budgets = []
    reconstruction_budgets = []
    source_paths = []

    def record_sanitize(mesh, max_faces):
        sanitize_budgets.append(max_faces)
        return mesh

    def record_reconstruction(source_path, output_dir, *, preloaded_mesh, max_faces):
        reconstruction_budgets.append(max_faces)
        source_paths.append(source_path)
        (output_dir / "model.step").write_bytes(b"step")
        (output_dir / "model.stl").write_bytes(b"stl")
        return {"solid_count": 0, "volume_mm3": None}

    monkeypatch.setattr(universal, "GeometricPointSegmenter", EmptySegmenter)
    monkeypatch.setattr(
        universal,
        "detect_geometry_topology_class",
        lambda *_args, **_kwargs: {"strategy": "ORGANIC_FREEFORM"},
    )
    monkeypatch.setattr(universal, "heal_and_sanitize_mesh", record_sanitize)
    monkeypatch.setattr(universal, "reconstruct_arbitrary_scan", record_reconstruction)

    mesh = trimesh.creation.box(extents=(10.0, 8.0, 6.0))
    result = universal.reconstruct_universal_cad(
        mesh,
        output_dir=tmp_path / "budgeted",
        max_faces=500,
        unify_same_domain=False,
    )

    assert result["status"] == "SUCCESS"
    assert sanitize_budgets == [500]
    assert reconstruction_budgets == [500]
    assert source_paths == [tmp_path / "budgeted" / "_in_memory_mesh.stl"]
    assert not source_paths[0].exists()
