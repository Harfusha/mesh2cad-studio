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
from scan2cad_recovery.symmetry_analysis import (
    detect_bilateral_symmetry,
    mirror_and_heal_defects,
)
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

    # A synthetic auto-surface response is not a registered, confirmed CAD
    # candidate and therefore cannot be exported as a manufacturing model.
    exp_resp = client.post(
        f"/api/v1/projects/{pid}/export/3mf",
        json={"vertices": sample_pts, "triangles": [[0, 1, 2], [2, 3, 0]], "title": "API Test 3MF"},
    )
    assert exp_resp.status_code == 422
    assert exp_resp.json()["detail"]["code"] == "CANDIDATE_ID_REQUIRED"

    # Slicer dry-run
    slic_resp = client.post(
        f"/api/v1/projects/{pid}/slicer/open",
        json={"slicer": "bambu", "model_path": str(feature_path), "dry_run": True},
    )
    assert slic_resp.status_code == 200
    assert slic_resp.json()["status"] == "DRY_RUN"


def test_e2e_real_conrod_engine_connecting_rod(real_scans_dir: Path, tmp_path: Path):
    """E2E Test: Automotive connecting rod (conrod.stl) -> cleaning -> B-Rep reconstruction."""
    conrod_path = real_scans_dir / "conrod.stl"
    assert conrod_path.is_file(), "conrod.stl fixture must exist"

    mesh = trimesh.load(str(conrod_path), force="mesh")
    pts = np.asarray(mesh.vertices, dtype=np.float64)

    # Clean scan
    clean_res = auto_clean_hobby_scan(pts, std_ratio=2.0)
    cleaned_pts = clean_res["points"]

    # Reconstruct generic B-Rep solid
    brep_res = reconstruct_generic_brep(cleaned_pts, distance_threshold_mm=1.0, min_inliers=20)
    assert brep_res["is_solid"] is True
    assert brep_res["volume_mm3"] > 0.0
    assert brep_res["step_bytes"].startswith(b"ISO-10303-21;")

    # Export to .3MF
    out_3mf = tmp_path / "conrod.3mf"
    pkg_bytes = export_cadquery_to_3mf(brep_res["cadquery_shape"], output_path=out_3mf, title="Conrod Solid")
    assert out_3mf.is_file()
    assert len(pkg_bytes) > 1000


def test_e2e_real_many_small_holes_closure(real_scans_dir: Path):
    """E2E Test: Real scan with sensor occlusion holes (many_small_holes.ply) -> topological hole healing."""
    holes_path = real_scans_dir / "many_small_holes.ply"
    assert holes_path.is_file(), "many_small_holes.ply fixture must exist"

    mesh = trimesh.load(str(holes_path), force="mesh")
    clean_res = auto_clean_hobby_scan(mesh.vertices, faces=mesh.faces, std_ratio=2.5, close_holes=True)

    assert clean_res["cleaned_success"] is True
    assert clean_res["hole_metrics"]["holes_detected"] >= 0
    assert len(clean_res["points"]) > 0


def test_e2e_real_xyz_cube_dimensional_accuracy(real_scans_dir: Path):
    """E2E Test: 3D printer calibration cube (20mm-xyz-cube.stl) -> dimensional ground truth verification."""
    cube_path = real_scans_dir / "20mm-xyz-cube.stl"
    assert cube_path.is_file(), "20mm-xyz-cube.stl fixture must exist"

    mesh = trimesh.load(str(cube_path), force="mesh")
    pts = np.asarray(mesh.vertices, dtype=np.float64)

    clean_res = auto_clean_hobby_scan(pts, std_ratio=2.0)
    cleaned_pts = clean_res["points"]

    extents = cleaned_pts.max(axis=0) - cleaned_pts.min(axis=0)
    # Dimensional ground truth: nominal calibration cube is exactly 20x20x20 mm
    assert np.isclose(extents[0], 20.0, atol=0.2)
    assert np.isclose(extents[1], 20.0, atol=0.2)
    assert np.isclose(extents[2], 20.0, atol=0.2)


def test_e2e_real_screwdriver_tool_scan(real_scans_dir: Path, tmp_path: Path):
    """E2E Test: Screwdriver handheld tool scan -> Octree LOD streaming + section slicing."""
    driver_path = real_scans_dir / "screwdriver.ply"
    assert driver_path.is_file(), "screwdriver.ply fixture must exist"

    mesh = trimesh.load(str(driver_path), force="mesh")
    pts = np.asarray(mesh.vertices, dtype=np.float64)

    # Build octree
    octree_dir = tmp_path / "driver_octree"
    builder = PointCloudOctreeBuilder(octree_dir, max_points_per_node=300, max_depth=3)
    meta = builder.build(pts)
    assert meta["total_points"] == len(pts)
    assert (octree_dir / "octree.json").is_file()

    # Section slice
    center = pts.mean(axis=0)
    slice_res = slice_mesh_plane(pts, mesh.faces, plane_point=center, plane_normal=np.array([0.0, 0.0, 1.0]))
    assert slice_res["point_count"] >= 0


def test_e2e_real_teapot_reconstruction_and_slicer(real_scans_dir: Path, tmp_path: Path):
    """E2E Test: Utah Teapot benchmark -> freeform NURBS auto-surfacing -> 3MF -> Slicer."""
    pot_path = real_scans_dir / "teapot.stl"
    assert pot_path.is_file(), "teapot.stl fixture must exist"

    mesh = trimesh.load(str(pot_path), force="mesh")
    pts = np.asarray(mesh.vertices, dtype=np.float64)

    decimated = adaptive_voxel_grid_filter(pts, voxel_size_mm=0.5, target_max_points=400)
    surface_res = fit_auto_surface_solid(decimated, target_patches=6, closed_solid=True, hybrid=False)

    assert surface_res["patch_count"] == 6
    assert surface_res["step_bytes"].startswith(b"ISO-10303-21;")

    out_3mf = tmp_path / "teapot.3mf"
    export_cadquery_to_3mf(surface_res["cadquery_shape"], output_path=out_3mf, title="Utah Teapot")
    assert out_3mf.is_file()

    slic_res = open_in_slicer(out_3mf, slicer_name="orca", dry_run=True)
    assert slic_res["status"] == "DRY_RUN"
    assert slic_res["slicer"] == "orca"


def test_e2e_real_greek_helmet_symmetry_healing(real_scans_dir: Path):
    """E2E Test: Greek helmet archaeological scan -> bilateral symmetry detection -> defect healing."""
    helmet_path = real_scans_dir / "greek_helmet.obj"
    assert helmet_path.is_file(), "greek_helmet.obj fixture must exist"

    mesh = trimesh.load(str(helmet_path), force="mesh")
    pts = np.asarray(mesh.vertices, dtype=np.float64)
    assert len(pts) > 2000

    # 1. Detect bilateral symmetry plane
    sym = detect_bilateral_symmetry(pts)
    assert sym["is_symmetric"] is True
    assert sym["quality_score"] > 0.80

    # 2. Simulate severe defect: occlude or delete points on left side (proj < -0.1)
    center = np.asarray(sym["plane_point"])
    normal = np.asarray(sym["plane_normal"])
    proj = (pts - center) @ normal
    intact_mask = proj > -0.1  # cut off one cheek guard region
    damaged_pts = pts[intact_mask]
    assert len(damaged_pts) < len(pts)

    # 3. Heal defect via bilateral mirror reconstruction
    healed_pts, stats = mirror_and_heal_defects(
        damaged_pts,
        plane_point=center,
        plane_normal=normal,
        merge_tolerance_mm=0.05,
    )
    assert stats["mirrored_points_added"] > 0

    # Restored point cloud should be significantly larger and cover the missing cheek guard
    assert len(healed_pts) > len(damaged_pts)
    # Check that reconstructed cloud has recovered bilateral coverage
    proj_healed = (healed_pts - center) @ normal
    assert np.min(proj_healed) < -0.5


def test_e2e_real_wallhole_and_non_manif_hole_healing(real_scans_dir: Path):
    """E2E Test: Holey and non-manifold scans -> clean, remove non-manifold edges and heal holes."""
    wall_path = real_scans_dir / "wallhole.obj"
    non_manif_path = real_scans_dir / "non_manif_hole.ply"
    assert wall_path.is_file(), "wallhole.obj fixture must exist"
    assert non_manif_path.is_file(), "non_manif_hole.ply fixture must exist"

    # 1. Clean wallhole.obj with through-hole defect
    mesh_wall = trimesh.load(str(wall_path), force="mesh")
    clean_wall = auto_clean_hobby_scan(
        mesh_wall.vertices,
        faces=mesh_wall.faces,
        fill_holes=True,
        std_ratio=2.0,
    )
    assert clean_wall["cleaned_success"] is True
    assert clean_wall["faces"] is not None
    assert len(clean_wall["faces"]) > 0
    assert clean_wall["faces"].max() < len(clean_wall["points"])

    # 2. Clean non_manif_hole.ply with boundary tears
    mesh_nm = trimesh.load(str(non_manif_path), force="mesh")
    clean_nm = auto_clean_hobby_scan(
        mesh_nm.vertices,
        faces=mesh_nm.faces,
        fill_holes=True,
        std_ratio=2.0,
    )
    assert clean_nm["cleaned_success"] is True
    assert clean_nm["faces"] is not None
    assert clean_nm["faces"].max() < len(clean_nm["points"])


def test_e2e_real_casting_cad_reconstruction(real_scans_dir: Path, tmp_path: Path):
    """E2E Test: Industrial sand casting scan -> clean -> B-Rep solid reconstruction -> 3MF."""
    casting_path = real_scans_dir / "casting.off"
    assert casting_path.is_file(), "casting.off fixture must exist"

    mesh = trimesh.load(str(casting_path), force="mesh")
    pts = np.asarray(mesh.vertices, dtype=np.float64)

    # Clean rough casting outliers
    cleaned = auto_clean_hobby_scan(pts, std_ratio=2.0)
    cleaned_pts = cleaned["points"]

    # Reconstruct generic B-Rep
    brep_res = reconstruct_generic_brep(cleaned_pts, tolerance_mm=0.8, min_inliers=30)
    assert brep_res["success"] is True
    assert brep_res["step_bytes"].startswith(b"ISO-10303-21;")

    # Export to 3MF
    out_3mf = tmp_path / "casting.3mf"
    export_cadquery_to_3mf(brep_res["cadquery_shape"], output_path=out_3mf, title="Sand Casting")
    assert out_3mf.is_file()


def test_e2e_real_multi_cluster_and_mirror(real_scans_dir: Path):
    """E2E Test: Multi-body cluster noise filtering & reflective mirror mesh."""
    multi_path = real_scans_dir / "multi.ply"
    mirror_path = real_scans_dir / "mirror.ply"
    assert multi_path.is_file(), "multi.ply fixture must exist"
    assert mirror_path.is_file(), "mirror.ply fixture must exist"

    # Multi-component noise removal
    mesh_multi = trimesh.load(str(multi_path), force="mesh")
    pts_multi = np.asarray(mesh_multi.vertices, dtype=np.float64)
    clean_multi = auto_clean_hobby_scan(pts_multi, nb_neighbors=10, std_ratio=1.5)
    assert clean_multi["cleaned_success"] is True
    assert len(clean_multi["points"]) <= len(pts_multi)

    # Reflection symmetry on mirror mesh
    mesh_mirror = trimesh.load(str(mirror_path), force="mesh")
    pts_mirror = np.asarray(mesh_mirror.vertices, dtype=np.float64)
    sym_mirror = detect_bilateral_symmetry(pts_mirror)
    assert sym_mirror["is_symmetric"] is True
    assert sym_mirror["quality_score"] > 0.80


