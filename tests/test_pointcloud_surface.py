"""Conservative surface proposals for imported point-only scans."""
from __future__ import annotations

import json
import numpy as np
import pytest
import trimesh
import torch

from scan2cad_recovery.pointcloud_surface import (
    PointCloudSurfaceError,
    reconstruct_point_cloud_surface,
)
from scan2cad_recovery.general_reconstruction import (
    HAS_OCP,
    GeneralReconstructionError,
    reconstruct_arbitrary_scan,
)
from scan2cad_recovery.smart_cad_engine import SmartGPUEngine


def _open_sphere_points():
    mesh = trimesh.creation.icosphere(subdivisions=3)
    points = np.asarray(mesh.vertices, dtype=np.float64)
    return points[points[:, 2] < 0.72]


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
def test_float32_point_cloud_with_ambiguous_topology_does_not_publish_candidate(tmp_path):
    points = _open_sphere_points().astype(np.float32)
    source = tmp_path / "float32-scan.ply"
    trimesh.points.PointCloud(points).export(source)

    with pytest.raises(GeneralReconstructionError, match="POINT_CLOUD_TOPOLOGY_REQUIRED:POINT_CLOUD_SURFACE_NONMANIFOLD"):
        reconstruct_arbitrary_scan(source, tmp_path / "candidate")

    assert not (tmp_path / "candidate" / "model.step").exists()


@pytest.mark.skipif(not HAS_OCP, reason="OpenCascade unavailable")
def test_default_smart_engine_uses_reviewed_point_cloud_path(tmp_path):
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
def test_default_smart_engine_asks_when_point_cloud_topology_is_ambiguous(tmp_path):
    source = tmp_path / "float32-scan.ply"
    trimesh.points.PointCloud(_open_sphere_points().astype(np.float32)).export(source)

    result = SmartGPUEngine(device=torch.device("cpu")).process_and_reconstruct(
        source, tmp_path / "candidate", scale_mm=1.0
    )

    assert result["status"] == "SURFACE_TOPOLOGY_REQUIRED"
    assert result["reason_code"].startswith("POINT_CLOUD_TOPOLOGY_REQUIRED:")
    assert result["question"]
    assert not (tmp_path / "candidate" / "model.step").exists()
