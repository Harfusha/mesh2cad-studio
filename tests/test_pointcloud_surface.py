"""Conservative surface proposals for imported point-only scans."""
from __future__ import annotations

import json
import numpy as np
import pytest
import trimesh

from scan2cad_recovery.pointcloud_surface import (
    PointCloudSurfaceError,
    reconstruct_point_cloud_surface,
)
from scan2cad_recovery.general_reconstruction import (
    HAS_OCP,
    GeneralReconstructionError,
    reconstruct_arbitrary_scan,
)
pytestmark = pytest.mark.integration


def _open_sphere_points():
    mesh = trimesh.creation.icosphere(subdivisions=3)
    points = np.asarray(mesh.vertices, dtype=np.float64)
    return points[points[:, 2] < 0.72]


def test_planar_fallback_retains_points_and_leaves_an_unobserved_hole_open():
    from scan2cad_recovery.pointcloud_surface import _supported_planar_patches, _supported_planar_triangles

    grid = np.asarray([[x, y, 0.0] for x in range(-20, 21, 2) for y in range(-20, 21, 2)
                       if x**2 + y**2 >= 9**2])
    faces = _supported_planar_triangles(grid)
    assert len(faces) > 400
    centers = grid[faces].mean(axis=1)
    assert np.min(np.linalg.norm(centers[:, :2], axis=1)) > 8.0
    layers = np.vstack([grid, grid + [0, 0, 2]])
    assert len(_supported_planar_triangles(layers)) == 0
    patches = _supported_planar_patches(layers)
    assert len(patches) == 2 * len(faces)
    assert np.all(np.ptp(layers[patches][:, :, 2], axis=1) == 0)


def test_ball_pivoting_keeps_large_unobserved_cap_open():
    points = _open_sphere_points()

    vertices, faces, report = reconstruct_point_cloud_surface(points)

    edges = np.sort(np.concatenate((faces[:, [0, 1]], faces[:, [1, 2]], faces[:, [2, 0]])), axis=1)
    _, edge_counts = np.unique(edges, axis=0, return_counts=True)
    assert len(faces) > 0
    assert np.any(edge_counts == 1)
    assert not np.any(edge_counts > 2)
    assert vertices[:, 2].max() == pytest.approx(points[:, 2].max())
    assert report["algorithm"] == "ball_pivoting"
    assert report["confidence"] == "medium"
    assert report["requires_review"] is True
    assert report["large_gaps"] == "left_open"
    assert report["pivot_radius_mm"] > 0


def test_point_cloud_surface_stops_when_support_is_too_sparse():
    points = np.asarray([[0., 0., 0.], [1., 0., 0.], [0., 1., 0.], [0., 0., 1.], [1., 1., 1.]])

    with pytest.raises(PointCloudSurfaceError, match="POINT_CLOUD_TOO_SMALL"):
        reconstruct_point_cloud_surface(points)


def test_point_cloud_surface_stops_on_nonfinite_points():
    points = np.vstack((_open_sphere_points()[:64], [np.nan, 0., 0.]))

    with pytest.raises(PointCloudSurfaceError, match="POINT_CLOUD_NONFINITE"):
        reconstruct_point_cloud_surface(points)


@pytest.mark.skipif(not HAS_OCP, reason="OpenCascade unavailable")
def test_point_cloud_ply_creates_reviewable_open_step_candidate(tmp_path):
    points = _open_sphere_points()
    source = tmp_path / "partial-scan.ply"
    rows = "\n".join(" ".join(format(float(value), ".17g") for value in point) for point in points)
    source.write_text(
        "ply\nformat ascii 1.0\n"
        f"element vertex {len(points)}\n"
        "property double x\nproperty double y\nproperty double z\n"
        f"end_header\n{rows}\n",
        encoding="ascii",
    )

    result = reconstruct_arbitrary_scan(source, tmp_path / "candidate")

    assert result["status"] == "SUCCESS"
    assert result["candidate_kind"] == "OPEN_SURFACE"
    proposal = result["point_cloud_surface_reconstruction"]
    assert proposal["algorithm"] == "ball_pivoting"
    assert proposal["requires_review"] is True
    assert proposal["boundary_edge_count"] > 0
    assert (tmp_path / "candidate" / "model.step").is_file()
    validation = json.loads((tmp_path / "candidate" / "validation.json").read_text())
    assert validation["point_cloud_surface_reconstruction"] == proposal
    assert validation["unknown_regions"]


@pytest.mark.skipif(not HAS_OCP, reason="OpenCascade unavailable")
def test_float32_point_cloud_remains_an_uncertain_open_surface(tmp_path):
    points = _open_sphere_points().astype(np.float32)
    source = tmp_path / "float32-scan.ply"
    trimesh.points.PointCloud(points).export(source)

    result = reconstruct_arbitrary_scan(source, tmp_path / "candidate")

    assert result["status"] == "SUCCESS"
    assert result["candidate_kind"] == "OPEN_SURFACE"
    assert result["solid_count"] == 0
    assert result["point_cloud_surface_reconstruction"]["requires_review"] is True
    validation = json.loads((tmp_path / "candidate" / "validation.json").read_text())
    assert validation["unknown_regions"]
    assert validation["candidate_kind"] == "OPEN_SURFACE"


@pytest.mark.skipif(not HAS_OCP, reason="OpenCascade unavailable")
def test_default_smart_engine_uses_reviewed_point_cloud_path(tmp_path):
    torch = pytest.importorskip("torch")
    from scan2cad_recovery.smart_cad_engine import SmartGPUEngine

    points = _open_sphere_points()
    source = tmp_path / "partial-scan.ply"
    rows = "\n".join(" ".join(format(float(value), ".17g") for value in point) for point in points)
    source.write_text(
        "ply\nformat ascii 1.0\n"
        f"element vertex {len(points)}\n"
        "property double x\nproperty double y\nproperty double z\n"
        f"end_header\n{rows}\n",
        encoding="ascii",
    )

    result = SmartGPUEngine(device=torch.device("cpu")).process_and_reconstruct(
        source, tmp_path / "candidate", scale_mm=1.0
    )

    assert result["status"] == "SUCCESS"
    assert result["point_cloud_surface_reconstruction"]["requires_review"] is True
    assert result["execution"]["device"] == "CPU"
    assert (tmp_path / "candidate" / "model.step").is_file()


@pytest.mark.skipif(not HAS_OCP, reason="OpenCascade unavailable")
def test_default_smart_engine_keeps_float32_point_cloud_as_reviewable_open_surface(tmp_path):
    torch = pytest.importorskip("torch")
    from scan2cad_recovery.smart_cad_engine import SmartGPUEngine

    source = tmp_path / "float32-scan.ply"
    trimesh.points.PointCloud(_open_sphere_points().astype(np.float32)).export(source)

    result = SmartGPUEngine(device=torch.device("cpu")).process_and_reconstruct(
        source, tmp_path / "candidate", scale_mm=1.0
    )

    assert result["status"] == "SUCCESS"
    assert result["candidate_kind"] == "OPEN_SURFACE"
    assert result["solid_count"] == 0
    assert result["point_cloud_surface_reconstruction"]["requires_review"] is True
    assert result["point_cloud_surface_reconstruction"]["boundary_edge_count"] > 0
    assert (tmp_path / "candidate" / "model.step").is_file()


@pytest.mark.skipif(not HAS_OCP, reason="OpenCascade unavailable")
def test_default_smart_engine_asks_when_point_cloud_support_is_insufficient(tmp_path):
    torch = pytest.importorskip("torch")
    from scan2cad_recovery.smart_cad_engine import SmartGPUEngine

    points = np.asarray([
        [0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0],
        [0.0, 0.0, 1.0], [1.0, 1.0, 1.0],
    ])
    source = tmp_path / "sparse-scan.ply"
    rows = "\n".join(" ".join(format(float(value), ".17g") for value in point) for point in points)
    source.write_text(
        "ply\nformat ascii 1.0\n"
        f"element vertex {len(points)}\n"
        "property double x\nproperty double y\nproperty double z\n"
        f"end_header\n{rows}\n",
        encoding="ascii",
    )

    result = SmartGPUEngine(device=torch.device("cpu")).process_and_reconstruct(
        source, tmp_path / "candidate", scale_mm=1.0
    )

    assert result["status"] == "SURFACE_TOPOLOGY_REQUIRED"
    assert result["reason_code"].startswith("POINT_CLOUD_TOPOLOGY_REQUIRED:")
    assert result["question"]
    assert not (tmp_path / "candidate" / "model.step").exists()


def test_api_persists_generated_open_surface_for_point_cloud_review(fixture_client):
    client, _ = fixture_client
    project_id = client.post("/api/v1/projects", json={"name": "Point cloud surface"}).json()["id"]
    cloud = trimesh.points.PointCloud(trimesh.creation.icosphere(subdivisions=2).vertices).export(file_type="ply")
    upload = client.post(
        f"/api/v1/projects/{project_id}/upload?expected_revision=0&filename=points.ply",
        content=cloud,
        headers={"Content-Type": "application/octet-stream"},
    )
    asset_id = upload.json()["asset_id"]
    calibration = client.post(
        f"/api/v1/projects/{project_id}/calibrate",
        json={
            "expected_revision": 1,
            "asset_id": asset_id,
            "scale_mm_per_source_unit": 1.0,
            "reference_id": "scanner units",
            "user_confirmed": True,
        },
    )
    assert calibration.status_code == 200, calibration.text

    response = client.post(
        f"/api/v1/projects/{project_id}/smart-gpu/reconstruct",
        json={
            "expected_revision": 2,
            "asset_id": asset_id,
            "user_confirmed": True,
            "enable_design_intent": False,
        },
    )
    assert response.status_code == 201, response.text
    candidate = response.json()
    assert candidate["status"] == "CANDIDATE_REQUIRES_REVIEW"
    assert candidate["result_assessment"]["geometry_status"] == "OPEN_SURFACE"
    assert candidate["result_assessment"]["user_confirmed"] is False
    validation = candidate["validation"]
    assert validation["status"] == "REVIEW_REQUIRED"
    assert validation["is_valid"] is False
    assert validation["geometry_is_valid"] is True
    assert validation["candidate_kind"] == "OPEN_SURFACE"
    assert validation["solid_count"] == 0
    assert validation["step_roundtrip_valid"] is True
    assert validation["geometry_evidence"]["unknown_regions"]
    assert "model.step" in candidate["artifacts"]
    detail = client.get(
        f"/api/v1/projects/{project_id}/cad/candidates/{candidate['candidate_id']}"
    )
    assert detail.status_code == 200, detail.text
