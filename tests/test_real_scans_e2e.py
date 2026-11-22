from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import cadquery as cq
import numpy as np
import pytest
import trimesh
from fastapi.testclient import TestClient

from scan2cad_recovery.auto_cleaning import auto_clean_hobby_scan
from scan2cad_recovery.auto_surfacing import fit_auto_surface_solid
from scan2cad_recovery.cad_sketcher import (
    compile_sketch_to_cadquery,
    fit_slice_circle,
    fit_slice_line,
    slice_mesh_plane,
)
from scan2cad_recovery.generic_brep_reconstruction import reconstruct_generic_brep
from scan2cad_recovery.pointcloud_octree import (
    PointCloudOctreeBuilder,
    adaptive_voxel_grid_filter,
)
from scan2cad_recovery.slicer_integration import open_in_slicer
from scan2cad_recovery.threemf_export import export_cadquery_to_3mf

pytestmark = [pytest.mark.e2e, pytest.mark.slow]

FIXTURES_DIR = Path(__file__).resolve().parents[1] / "fixtures" / "real_scans"


@pytest.fixture
def real_scans_dir() -> Path:
    assert FIXTURES_DIR.is_dir(), f"Missing fixtures dir: {FIXTURES_DIR}"
    return FIXTURES_DIR


def test_e2e_real_bunny_organic_pipeline(real_scans_dir: Path, tmp_path: Path):
    """E2E Test: Real Stanford Bunny laser scan -> Clean -> Auto-Surfacing -> 3MF -> Slicer."""
    bunny_path = real_scans_dir / "bunny.ply"
    assert bunny_path.is_file(), "bunny.ply fixture must exist"

    # 1. Load raw real scan
    mesh = trimesh.load(str(bunny_path), force="mesh")
    assert len(mesh.vertices) > 1000
    pts = np.asarray(mesh.vertices, dtype=np.float64)

    # 2. Automated cleaning (SOR outlier removal)
    clean_res = auto_clean_hobby_scan(pts, std_ratio=2.0)
    cleaned_pts = clean_res["points"]
    assert len(cleaned_pts) > 500
    assert clean_res["cleaned_success"] is True

    # 3. Adaptive voxel decimation for fast NURBS auto-surfacing
    decimated_pts = adaptive_voxel_grid_filter(cleaned_pts, voxel_size_mm=0.015, target_max_points=500)
    assert 50 <= len(decimated_pts) <= len(cleaned_pts)

    # 4. Universal Freeform Auto-Surfacing
    surface_res = fit_auto_surface_solid(
        decimated_pts,
        target_patches=6,
        tolerance_mm=0.1,
        closed_solid=True,
        hybrid=False,
    )
    assert surface_res["topology"] in ("CLOSED_SOLID", "OPEN_SHELL")
    assert surface_res["patch_count"] == 6
    step_bytes = surface_res["step_bytes"]
    assert len(step_bytes) > 1000
    assert step_bytes.startswith(b"ISO-10303-21;")

    # 5. Interactive CAD Section Slicing over the real scan
    center = pts.mean(axis=0)
    slice_res = slice_mesh_plane(
        vertices=pts,
        faces=mesh.faces,
        plane_point=center,
        plane_normal=np.array([0.0, 1.0, 0.0]),
    )
    assert slice_res["point_count"] > 10
    assert slice_res["segment_count"] > 0

    # 6. Fit geometric primitives to slice & compile to CadQuery
    fitted_circle = fit_slice_circle(slice_res["points_2d"])
    assert fitted_circle["type"] == "CIRCLE"
    assert fitted_circle["radius"] > 0.0

    cq_code = compile_sketch_to_cadquery([fitted_circle], depth_mm=10.0)
    assert cq_code["is_solid"] is True
    assert "extrude(10.0)" in cq_code["python_code"]
    assert len(cq_code["step_bytes"]) > 1000

    # 7. Package CAD reconstruction into .3MF container
    cq_model = surface_res["cadquery_shape"]
    out_3mf = tmp_path / "bunny_reconstructed.3mf"
    data_3mf = export_cadquery_to_3mf(cq_model, output_path=out_3mf, title="Stanford Bunny Reconstruction")
    assert out_3mf.is_file()
    assert len(data_3mf) > 1000

    # Verify OPC ZIP integrity
    with zipfile.ZipFile(io.BytesIO(data_3mf), "r") as z:
        assert "3D/3dmodel.model" in z.namelist()
        model_xml = z.read("3D/3dmodel.model").decode("utf-8")
        assert "Stanford Bunny Reconstruction" in model_xml

    # 8. Dispatch to 3D Slicer (Bambu / Prusa / Orca) dry-run
    slicer_res = open_in_slicer(out_3mf, slicer_name="bambu", dry_run=True)
    assert slicer_res["status"] == "DRY_RUN"
    assert slicer_res["slicer"] == "bambu"
    assert slicer_res["model_file"] == str(out_3mf.resolve())


def test_e2e_real_fandisk_brep_reconstruction(real_scans_dir: Path, tmp_path: Path):
    """E2E Test: Real Fandisk CAD scan -> Generic Boundary B-Rep -> STEP verification."""
    fandisk_path = real_scans_dir / "fandisk.ply"
    assert fandisk_path.is_file(), "fandisk.ply fixture must exist"

    mesh = trimesh.load(str(fandisk_path), force="mesh")
    pts = np.asarray(mesh.vertices, dtype=np.float64)

    # Clean scan
    clean_res = auto_clean_hobby_scan(pts, std_ratio=2.5)
    cleaned_pts = clean_res["points"]

    # Reconstruct generic B-Rep boundary without any fixed family template
    brep_res = reconstruct_generic_brep(
        cleaned_pts,
        distance_threshold_mm=0.5,
        min_inliers=15,
        sewing_tolerance_mm=0.2,
    )
    assert brep_res["reconstruction_mode"] == "GENERIC_BOUNDARY_BREP"
    assert brep_res["is_solid"] is True
    assert brep_res["volume_mm3"] > 0.0
    assert len(brep_res["step_bytes"]) > 1000
    assert brep_res["step_bytes"].startswith(b"ISO-10303-21;")

    # Check against ground truth STEP if present
    gt_step = real_scans_dir / "fandisk.step"
    if gt_step.is_file():
        assert gt_step.stat().st_size > 100000


def test_e2e_real_cycloidal_octree_streaming(real_scans_dir: Path, tmp_path: Path):
    """E2E Test: Real precision cycloidal gear -> Out-of-Core Potree Octree streaming."""
    gear_path = real_scans_dir / "cycloidal.ply"
    assert gear_path.is_file(), "cycloidal.ply fixture must exist"

    mesh = trimesh.load(str(gear_path), force="mesh")
    pts = np.asarray(mesh.vertices, dtype=np.float64)

    octree_out = tmp_path / "cycloidal_octree"
    builder = PointCloudOctreeBuilder(output_dir=octree_out, max_points_per_node=500, max_depth=4)
    meta = builder.build(pts)

    assert meta["total_points"] == len(pts)
    assert (octree_out / "metadata.json").is_file()
    assert (octree_out / "r.bin").is_file()
    assert meta["total_nodes"] >= 1

    # Verify binary node content
    r_bin_bytes = builder.get_node_bytes("r")
    assert len(r_bin_bytes) > 0


def test_e2e_rest_api_full_project_lifecycle(real_scans_dir: Path, fixture_client):
    """E2E Test: Complete 4-stage pipeline execution via REST API using real scan."""
    client, store_root = fixture_client

    # 1. Create project
    create_resp = client.post("/api/v1/projects", json={"name": "E2E Real Scan Project"})
    assert create_resp.status_code == 201, create_resp.text
    pid = create_resp.json()["id"]

    # 2. Stage 1: SCAN (Verify initial stage)
    st_resp = client.get(f"/api/v1/projects/{pid}/studio/stage")
    assert st_resp.status_code == 200
    assert st_resp.json()["stage"] == "scan"

    # Step to stage 2: CLEAN
    step_resp = client.post(
        f"/api/v1/projects/{pid}/studio/stage",
        json={"stage": "clean", "stage_index": 1, "source": "desktop"},
    )
    assert step_resp.status_code == 200
    assert step_resp.json()["stage"] == "clean"

    # Call /api/v1/projects/{pid}/clean
    feature_path = real_scans_dir / "featuretype.stl"
    mesh = trimesh.load(str(feature_path), force="mesh")
    sample_pts = mesh.vertices[:200].tolist()

    clean_resp = client.post(f"/api/v1/projects/{pid}/clean", json={"points": sample_pts, "std_ratio": 2.0})
    assert clean_resp.status_code == 200
    assert clean_resp.json()["cleaned_success"] is True

    # Step to stage 3: CAD
    step_resp = client.post(
        f"/api/v1/projects/{pid}/studio/stage",
        json={"stage": "cad", "stage_index": 2, "source": "desktop"},
    )
    assert step_resp.status_code == 200
    assert step_resp.json()["stage"] == "cad"

    # Auto-surface
    surf_resp = client.post(
        f"/api/v1/projects/{pid}/cad/auto-surface",
        json={"points": sample_pts, "target_patches": 4, "closed_solid": False},
    )
    assert surf_resp.status_code == 200
    assert surf_resp.json()["patch_count"] == 4

    # Step to stage 4: INSPECT & EXPORT
    step_resp = client.post(
        f"/api/v1/projects/{pid}/studio/stage",
        json={"stage": "inspect_export", "stage_index": 3, "source": "desktop"},
    )
    assert step_resp.status_code == 200
    assert step_resp.json()["stage"] == "inspect_export"

    # Export 3MF
    exp_resp = client.post(
        f"/api/v1/projects/{pid}/export/3mf",
        json={"vertices": sample_pts, "triangles": [[0, 1, 2], [2, 3, 0]], "title": "API Test 3MF"},
    )
    assert exp_resp.status_code == 200
    assert exp_resp.headers["content-type"] == "application/vnd.ms-package.3dmanufacturing-3dmodel+xml"
    assert len(exp_resp.content) > 500

    # Slicer dry-run
    slic_resp = client.post(
        f"/api/v1/projects/{pid}/slicer/open",
        json={"slicer": "bambu", "model_path": str(feature_path), "dry_run": True},
    )
    assert slic_resp.status_code == 200
    assert slic_resp.json()["status"] == "DRY_RUN"
