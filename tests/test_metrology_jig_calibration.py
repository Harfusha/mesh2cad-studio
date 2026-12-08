"""Tests for 3D printed Metrology Jig spatial calibration and Quest lens alignment.

Covers:
- Kabsch-Umeyama SVD rigid alignment (rotation, translation, scale recovery).
- Realistic VR controller tracking noise tolerance (< 0.2 mm error).
- Outlier and scale drift detection (rejects > 5% scale deformation).
- FastAPI REST endpoint `/api/v1/projects/{pid}/calibration/jig`.
- Integrity of generated 3D printable STEP and STL calibration jig artifacts.
"""

from __future__ import annotations

import math
from pathlib import Path
import numpy as np
import pytest
from fastapi.testclient import TestClient

from scan2cad_recovery.api import create_app
from scripts.generate_metrology_calibration_jig import build_metrology_calibration_jig
from scan2cad_recovery.metrology_jig_calibration import (
    NOMINAL_JIG_SEATS_MM,
    NOMINAL_SPAN_X_MM,
    NOMINAL_SPAN_Y_MM,
    JigCalibrationError,
    calibrate_from_jig_touchpoints,
    solve_rigid_kabsch_umeyama,
)

pytestmark = [pytest.mark.unit, pytest.mark.integration]


def test_nominal_jig_dimensions():
    """Verify standard nominal jig dimensions match 100.00 mm baseline."""
    p0 = np.array(NOMINAL_JIG_SEATS_MM["SEAT_0_ORIGIN"])
    px = np.array(NOMINAL_JIG_SEATS_MM["SEAT_X_100MM"])
    py = np.array(NOMINAL_JIG_SEATS_MM["SEAT_Y_100MM"])
    pxy = np.array(NOMINAL_JIG_SEATS_MM["SEAT_DIAGONAL_XY"])

    assert np.isclose(np.linalg.norm(px - p0), NOMINAL_SPAN_X_MM, atol=1e-5)
    assert np.isclose(np.linalg.norm(py - p0), NOMINAL_SPAN_Y_MM, atol=1e-5)
    expected_diag = math.sqrt(NOMINAL_SPAN_X_MM**2 + NOMINAL_SPAN_Y_MM**2)
    assert np.isclose(np.linalg.norm(pxy - p0), expected_diag, atol=1e-5)


def test_kabsch_umeyama_perfect_transform():
    """Test perfect rigid rotation and translation recovery."""
    nominal = np.array(
        [
            [10.0, 10.0, 10.0],
            [110.0, 10.0, 10.0],
            [10.0, 110.0, 10.0],
            [110.0, 110.0, 10.0],
        ]
    )

    # Apply 45 deg Z-rotation and (50, -20, 15) translation
    angle = math.radians(45.0)
    c, s = math.cos(angle), math.sin(angle)
    r_true = np.array(
        [
            [c, -s, 0.0],
            [s, c, 0.0],
            [0.0, 0.0, 1.0],
        ]
    )
    t_true = np.array([50.0, -20.0, 15.0])

    transformed = (r_true @ nominal.T).T + t_true

    r_sol, t_sol, scale_sol, rmse = solve_rigid_kabsch_umeyama(
        transformed, nominal, with_scale=True
    )

    assert np.isclose(rmse, 0.0, atol=1e-6)
    assert np.isclose(scale_sol, 1.0, atol=1e-5)
    # Recovered nominal = scale * r_sol @ transformed + t_sol
    recovered = (scale_sol * (r_sol @ transformed.T)).T + t_sol
    assert np.allclose(recovered, nominal, atol=1e-5)


def test_jig_calibration_with_tracking_noise():
    """Simulate realistic VR tracking noise (Gaussian sigma=0.10 mm) on touchpoints."""
    np.random.seed(42)
    nominal = np.array(
        [
            [10.0, 10.0, 10.0],
            [110.0, 10.0, 10.0],
            [10.0, 110.0, 10.0],
            [110.0, 110.0, 10.0],
        ]
    )
    noise = np.random.normal(0.0, 0.10, size=nominal.shape)
    noisy_touches = (nominal + noise).tolist()

    res = calibrate_from_jig_touchpoints(noisy_touches)
    assert res["status"] == "PASS"
    assert res["is_calibrated"] is True
    assert res["rmse_mm"] < 0.35
    assert np.isclose(res["scale_factor"], 1.0, atol=0.01)
    assert len(res["vr_to_jig_transform_4x4"]) == 16
    assert len(res["jig_to_vr_transform_4x4"]) == 16


def test_jig_calibration_scale_drift_rejection():
    """Rejects touchpoints where distance differs by more than 5% (e.g. 108 mm instead of 100 mm)."""
    distorted_touches = [
        [10.0, 10.0, 10.0],
        [118.0, 10.0, 10.0],  # 108 mm instead of 100 mm (8% error)
        [10.0, 110.0, 10.0],
    ]

    res = calibrate_from_jig_touchpoints(distorted_touches)
    assert res["status"] == "FAIL"
    assert res["is_calibrated"] is False
    assert res["error_code"] == "SCALE_DRIFT_EXCEEDED"
    assert "more than 5.0%" in res["reason"]


def test_jig_calibration_invalid_point_count():
    with pytest.raises(JigCalibrationError):
        calibrate_from_jig_touchpoints([[0, 0, 0], [10, 0, 0]])  # Only 2 points


def test_rest_api_jig_calibration(fixture_client):
    """Test FastAPI endpoint POST /api/v1/projects/{pid}/calibration/jig."""
    client, workspace_dir = fixture_client

    # 1. Create project
    create_res = client.post("/api/v1/projects", json={"name": "Jig Test Project"})
    assert create_res.status_code == 201, create_res.text
    pid = create_res.json()["id"]

    # 2. Post valid 4 touch points
    touch_payload = {
        "touch_points": [
            [10.05, 9.98, 10.02],
            [110.02, 10.01, 9.97],
            [9.99, 110.04, 10.05],
            [110.08, 110.01, 10.02],
        ],
        "max_allowed_rmse_mm": 1.0,
    }
    calib_res = client.post(
        f"/api/v1/projects/{pid}/quest/workspace/calibration/jig", json=touch_payload
    )
    assert calib_res.status_code == 200, calib_res.text
    calib_data = calib_res.json()
    assert calib_data["status"] == "PASS"
    assert calib_data["is_calibrated"] is True
    assert calib_data["rmse_mm"] < 0.20

    # 3. Verify saved configuration
    cfg_file = (
        workspace_dir / "project_files" / pid / "config" / "quest_jig_calibration.json"
    )
    assert cfg_file.is_file()

    # 4. Invalid payload test
    bad_res = client.post(
        f"/api/v1/projects/{pid}/quest/workspace/calibration/jig",
        json={"touch_points": [[0, 0, 0]]},
    )
    assert bad_res.status_code == 422
    assert bad_res.status_code == 422


def test_physical_jig_cad_artifacts_exist():
    """Verify generated STEP and 3D printable STL files exist and are non-empty."""
    step_path = Path("fixtures/calibration_jig/scan2cad_metrology_jig.step")
    stl_path = Path("fixtures/calibration_jig/scan2cad_metrology_jig.stl")

    assert step_path.is_file(), f"STEP file missing at {step_path}"
    assert stl_path.is_file(), f"STL file missing at {stl_path}"

    assert step_path.stat().st_size > 10_000, "STEP file too small"
    assert stl_path.stat().st_size > 5_000, "STL file too small"

    # Verify standard STEP header
    content = step_path.read_text(encoding="latin-1")[:500]
    assert "ISO-10303-21;" in content
    assert "HEADER;" in content


def test_calibration_jig_generator_builds_one_valid_solid():
    shape = build_metrology_calibration_jig().val()
    assert shape.isValid()
    assert len(shape.Solids()) == 1
    assert shape.Volume() > 100_000.0
