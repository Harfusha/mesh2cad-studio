"""Tests for Smart GPU-Accelerated Scan-to-CAD Engine."""
from __future__ import annotations
import json
from pathlib import Path
import numpy as np
import pytest
import torch

from scan2cad_recovery.gpu_pointcloud import GPUPointCloud, get_torch_device
from scan2cad_recovery.gpu_ransac import GPUMultiPrimitiveRANSAC
from scan2cad_recovery.gpu_metrology import GPUMetrologyInspector
from scan2cad_recovery.vision_assistant import VisionDesignAssistant, snap_to_nominal_dimension
from scan2cad_recovery.smart_cad_engine import SmartGPUEngine, HAS_OCP

FANDISK = Path(__file__).resolve().parents[1] / "fixtures" / "real_scans" / "fandisk.ply"


def test_gpu_pointcloud_processing():
    device = get_torch_device()
    pts = np.random.randn(200, 3).astype(np.float32)
    # Add outlier
    pts[0] = [100.0, 100.0, 100.0]

    gpu_pc = GPUPointCloud(pts, device=device)
    assert len(gpu_pc) == 200

    filtered = gpu_pc.filter_statistical_outliers(nb_neighbors=15, std_ratio=2.0)
    assert len(filtered) < 200

    normals, curvatures = filtered.estimate_normals(k_neighbors=10)
    assert normals.shape == (len(filtered), 3)
    assert curvatures.shape == (len(filtered),)
    # Normals should be unit length
    lengths = torch.norm(normals, dim=1)
    assert torch.allclose(lengths, torch.ones_like(lengths), atol=1e-3)


def test_gpu_ransac_plane_and_cylinder():
    device = get_torch_device()
    ransac = GPUMultiPrimitiveRANSAC(device=device)

    # Synthetic plane at z = 5.0
    x = np.linspace(-10, 10, 20)
    y = np.linspace(-10, 10, 20)
    gx, gy = np.meshgrid(x, y)
    plane_pts = np.stack([gx.flatten(), gy.flatten(), np.full_like(gx.flatten(), 5.0)], axis=-1)
    t_pts = torch.from_numpy(plane_pts.astype(np.float32)).to(device)

    plane = ransac.fit_plane_batch(t_pts, dist_thresh=0.1)
    assert plane is not None
    assert plane["type"] == "PLANE"
    assert plane["inlier_count"] >= 350
    assert abs(abs(plane["normal"][2]) - 1.0) < 0.05

    # Synthetic cylinder along Z axis with radius 10.0
    theta = np.linspace(0, 2 * np.pi, 50, endpoint=False)
    z = np.linspace(0, 30, 20)
    g_th, g_z = np.meshgrid(theta, z)
    cyl_x = 10.0 * np.cos(g_th.flatten())
    cyl_y = 10.0 * np.sin(g_th.flatten())
    cyl_z = g_z.flatten()
    cyl_pts = np.stack([cyl_x, cyl_y, cyl_z], axis=-1)
    # Normals pointing outward
    cyl_norm = np.stack([np.cos(g_th.flatten()), np.sin(g_th.flatten()), np.zeros_like(cyl_z)], axis=-1)

    t_cyl_pts = torch.from_numpy(cyl_pts.astype(np.float32)).to(device)
    t_cyl_norm = torch.from_numpy(cyl_norm.astype(np.float32)).to(device)

    cyl = ransac.fit_cylinder_batch(t_cyl_pts, t_cyl_norm, dist_thresh=0.2)
    assert cyl is not None
    assert cyl["type"] == "CYLINDER"
    assert abs(cyl["radius"] - 10.0) < 0.5


def test_vision_assistant_nominal_snapping():
    assert snap_to_nominal_dimension(19.96) == 20.0
    assert snap_to_nominal_dimension(4.98) == 5.0
    assert snap_to_nominal_dimension(79.91) == 80.0
    assert snap_to_nominal_dimension(12.03) == 12.0

    va = VisionDesignAssistant()
    prims = [
        {"type": "CYLINDER", "radius": 9.98, "height": 49.95, "axis": [0.01, 0.0, 0.999]},
        {"type": "PLANE", "normal": [0.02, 0.999, 0.0], "offset_d": 15.002},
    ]
    refined = va.infer_design_intent(prims, enable_nominal_snapping=True)
    assert refined[0]["nominal_diameter_mm"] == 20.0
    assert refined[0]["height"] == 50.0
    assert refined[0]["axis"] == [0.0, 0.0, 1.0]
    assert refined[1]["normal"] == [0.0, 1.0, 0.0]


def test_gpu_metrology_inspector(tmp_path):
    device = get_torch_device()
    inspector = GPUMetrologyInspector(device=device)

    # 1 quad = 2 triangles at z=0
    cad_v = np.array([[-10, -10, 0], [10, -10, 0], [10, 10, 0], [-10, 10, 0]], dtype=np.float32)
    cad_f = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int64)

    # Scan points slightly offset by 0.02 mm
    scan_p = np.array([[0, 0, 0.02], [5, 5, 0.02], [-5, -5, 0.02]], dtype=np.float32)

    res = inspector.compute_deviation(scan_p, cad_v, cad_f)
    assert res["status"] == "CMM_INSPECTED_SUCCESS"
    assert res["rms_deviation_mm"] < 0.05
    assert res["within_tolerance_50um_percent"] == 100.0
    assert "GRADE_A" in res["metrological_grade"]

    ply_path = tmp_path / "test_heatmap.ply"
    inspector.export_colored_deviation_ply(scan_p, res["colors_rgb"], ply_path)
    assert ply_path.is_file()
    assert ply_path.stat().st_size > 50


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE required for STEP export")
def test_smart_gpu_pipeline_fandisk(tmp_path):
    if not FANDISK.is_file():
        pytest.skip("Fandisk scan fixture not downloaded")

    engine = SmartGPUEngine()
    out = tmp_path / "smart_fandisk_out"
    res = engine.process_and_reconstruct(FANDISK, out, scale_mm=1.0)

    assert res["status"] == "SUCCESS"
    assert res["volume_mm3"] > 0
    assert (out / "model.step").is_file()
    assert (out / "model.step").stat().st_size > 1000
    assert (out / "model.stl").is_file()
    assert (out / "model.cad.json").is_file()
    assert (out / "deviation_report.json").is_file()
    assert (out / "deviation_heatmap.ply").is_file()

    dev_data = json.loads((out / "deviation_report.json").read_text(encoding="utf-8"))
    assert "rms_deviation_mm" in dev_data
    assert "metrological_grade" in dev_data
    assert dev_data["point_count"] > 0
