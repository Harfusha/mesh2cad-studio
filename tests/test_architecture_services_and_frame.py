"""Tests for PLY coordinate frame contracts, modular services, and CI testing policy (S2C-419, S2C-424, S2C-427, R-28)."""
from __future__ import annotations

import json
from pathlib import Path
import numpy as np
import pytest

from scan2cad_recovery.importers import (
    read_ply,
    read_ply_with_metadata,
    write_binary_ply,
    ScanError,
)
from scan2cad_recovery.services import (
    ProjectService,
    ScanService,
    CadService,
    MetrologyService,
    ProjectModel,
    ScanIntakeModel,
    CadCandidateModel,
    MetrologyReportModel,
)
from scan2cad_recovery.store import Store
pytestmark = pytest.mark.unit

ROOT = Path(__file__).resolve().parents[1]


def test_ply_coordinate_frame_v1_roundtrip_invariance(tmp_path):
    """S2C-419, R-28: Large world coordinates with origin_offset preserve precision and roundtrip."""
    # World points centered at large translation (e.g. 50,000 mm)
    world_origin = np.asarray([50_000.0, -30_000.0, 10_000.0], dtype=np.float64)
    local_pts = np.asarray([
        [0.0, 0.0, 0.0],
        [10.5, 0.0, 0.0],
        [0.0, 20.25, 0.0],
        [5.0, 5.0, 15.125],
    ], dtype=np.float64)
    world_pts = local_pts + world_origin

    ply_path = tmp_path / "frame_v1.ply"
    # Export with subtract_origin_offset=True storing in float32 local frame
    write_binary_ply(
        ply_path,
        world_pts,
        origin_offset=world_origin,
        subtract_origin_offset=True,
        double_precision=False,
    )

    # Read with metadata
    pts_local_read, meta = read_ply_with_metadata(ply_path, apply_origin_offset=False)
    assert meta["coordinate_frame"] == "PLY_COORDINATE_FRAME_V1"
    np.testing.assert_allclose(meta["origin_offset"], world_origin)
    np.testing.assert_allclose(pts_local_read, local_pts, atol=1e-5)

    # Read with apply_origin_offset=True
    pts_world_read = read_ply(ply_path, apply_origin_offset=True)
    np.testing.assert_allclose(pts_world_read, world_pts, atol=1e-5)


def test_ply_coordinate_frame_fail_closed_on_invalid_offset(tmp_path):
    """R-28: Nonfinite or huge origin_offset fails closed with ScanError."""
    # Write invalid PLY manually with NaN in origin_offset
    bad_header = (
        "ply\n"
        "format binary_little_endian 1.0\n"
        "comment coordinate_frame=PLY_COORDINATE_FRAME_V1\n"
        "comment origin_offset=[NaN, 0.0, 0.0]\n"
        "element vertex 1\n"
        "property float x\nproperty float y\nproperty float z\n"
        "end_header\n"
    ).encode("ascii")
    bad_ply = tmp_path / "bad_nan.ply"
    bad_ply.write_bytes(bad_header + np.zeros((1, 3), dtype="<f4").tobytes())

    with pytest.raises(ScanError, match="INVALID_ORIGIN_OFFSET"):
        read_ply_with_metadata(bad_ply)

    # Test huge offset > 1e12
    huge_header = (
        "ply\n"
        "format binary_little_endian 1.0\n"
        "comment coordinate_frame=PLY_COORDINATE_FRAME_V1\n"
        "comment origin_offset=[1e15, 0.0, 0.0]\n"
        "element vertex 1\n"
        "property float x\nproperty float y\nproperty float z\n"
        "end_header\n"
    ).encode("ascii")
    huge_ply = tmp_path / "huge.ply"
    huge_ply.write_bytes(huge_header + np.zeros((1, 3), dtype="<f4").tobytes())

    with pytest.raises(ScanError, match="INVALID_ORIGIN_OFFSET"):
        read_ply_with_metadata(huge_ply)


def test_modular_services_layer(tmp_path):
    """S2C-424: Verify ProjectService, ScanService, CadService, and MetrologyService."""
    store = Store(tmp_path / "store")
    proj_svc = ProjectService(store)
    scan_svc = ScanService(store)
    cad_svc = CadService(store)
    metro_svc = MetrologyService()

    # 1. Project Service
    proj = proj_svc.create_project("Engine Block Bracket")
    assert proj["name"] == "Engine Block Bracket"
    assert proj["revision"] == 0
    projects = proj_svc.list_projects()
    assert len(projects) == 1
    events = proj_svc.get_events(proj["id"])
    assert len(events) == 1
    assert events[0]["type"] == "PROJECT_CREATED"

    # 2. Scan Service
    ok, reason = scan_svc.validate_scale_params(1.0, "CMM-Ref-100", user_confirmed=True)
    assert ok is True
    ok, reason = scan_svc.validate_scale_params(1.0, "Ref", user_confirmed=False)
    assert ok is False
    assert reason == "SCALE_USER_CONFIRMATION_REQUIRED"

    # 3. CAD Service
    step_forged = b"ISO-10303-21;\nHEADER;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n"
    ok, reason = cad_svc.validate_step_bytes(step_forged)
    assert ok is False
    assert reason != "VALID_STEP"
    cq = pytest.importorskip("cadquery")
    with __import__("tempfile").TemporaryDirectory() as tmp:
        step_path = Path(tmp) / "valid.step"
        cq.exporters.export(cq.Workplane("XY").box(2, 3, 4), str(step_path))
        ok, reason = cad_svc.validate_step_bytes(step_path.read_bytes())
    assert ok is True, reason
    assert reason == "VALID_STEP"
    ok, reason = cad_svc.validate_step_bytes(b"corrupted binary data")
    assert ok is False
    assert reason == "INVALID_STEP_HEADER"

    # 4. Metrology Service
    residuals = np.asarray([0.02, -0.05, 0.12, -0.08, 0.01])
    report = metro_svc.evaluate_residuals(residuals, tolerance_mm=0.2)
    assert report["all_within_tolerance"] is True
    assert report["max_residual_mm"] == 0.12
    assert report["mean_residual_mm"] > 0.0


@pytest.mark.parametrize("bad_scale", [True, False, float("nan"), float("inf"), -1.0, 0.0, "2"])
def test_audit5_scan_service_rejects_invalid_scale(tmp_path, bad_scale):
    svc = ScanService(Store(tmp_path / "store"))
    assert svc.validate_scale_params(bad_scale, "CMM-Reference-123", True)[0] is False


@pytest.mark.parametrize("bad_tolerance", [True, 0, -1, float("inf"), float("nan")])
def test_audit5_metrology_rejects_invalid_tolerance(bad_tolerance):
    with pytest.raises(ValueError, match="INVALID_METROLOGY_TOLERANCE"):
        MetrologyService.evaluate_residuals(np.array([0.1]), bad_tolerance)


@pytest.mark.parametrize("bad_residuals", [[0.0, float("nan")], [1, float("inf")], [], [[1.0, 2.0]]])
def test_audit5_metrology_rejects_invalid_residuals(bad_residuals):
    with pytest.raises(ValueError, match="INVALID_METROLOGY_RESIDUALS"):
        MetrologyService.evaluate_residuals(bad_residuals, 0.2)


def test_audit5_project_service_unique_ids_in_same_second(tmp_path):
    svc = ProjectService(Store(tmp_path / "store"))
    ids = [svc.create_project("same-name")["id"] for _ in range(200)]
    assert len(set(ids)) == 200
