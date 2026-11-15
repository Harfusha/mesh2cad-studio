"""Tests for Spline Fitting (§15-18, §24), Acceptance Validation Suite (§38-41), and Binary PLY CLI (§13)."""
from __future__ import annotations
import json
import os
import subprocess
import sys
from pathlib import Path
import numpy as np
import pytest

from conftest import ROOT
from scan2cad_recovery.spline_fitting import fit_spline_profile, SplineFittingError
from scan2cad_recovery.cad_compiler import CadCompiler
from scan2cad_recovery.acceptance_validator import (
    generate_cmm_template,
    validate_physical_acceptance_dataset,
    DEFAULT_TOLERANCES,
)
from scan2cad_recovery.importers import write_binary_ply, read_ply
pytestmark = pytest.mark.slow


def test_spline_profile_fitting_and_cad_compiler(tmp_path):
    # Generate points on an elliptical cylinder cross section (organic profile)
    angles = np.linspace(0, 2 * np.pi, 60, endpoint=False)
    pts = []
    for z in (0.0, 2.5, 5.0, 7.5, 10.0):
        for a in angles:
            x = 20.0 * np.cos(a) + 0.1 * np.sin(3 * a)
            y = 10.0 * np.sin(a) + 0.1 * np.cos(3 * a)
            pts.append([x, y, z])
    pts = np.array(pts, dtype=np.float64)

    res = fit_spline_profile(pts, target_control_points=12)
    assert res["family"] == "ORGANIC_SPLINE_PROFILE"
    assert res["status"] == "REVIEW_REQUIRED"
    assert res["parameters"]["extrude_height"] == pytest.approx(10.0)
    assert len(res["parameters"]["spline_points"]) >= 3

    # Compile the resulting CAD IR directly
    cad_ir = res["cad_ir"]
    compiler = CadCompiler(cad_ir)
    solid = compiler.compile_geometry()
    shape = solid.val()
    assert shape.isValid() is True
    assert len(shape.Solids()) == 1
    assert shape.Volume() > 100.0

    out_dir = tmp_path / "spline_cad_out"
    report = compiler.export_all(out_dir)
    assert (out_dir / "model.step").is_file()
    assert report["brep_valid"] is True


def test_spline_fitting_error_cases():
    with pytest.raises(SplineFittingError, match="POINTS_MUST_BE_AT_LEAST_10_3D_COORDINATES"):
        fit_spline_profile(np.zeros((5, 3)))

    with pytest.raises(SplineFittingError, match="NONFINITE_COORDINATES_IN_POINT_CLOUD"):
        bad = np.zeros((20, 3))
        bad[0, 0] = float("nan")
        fit_spline_profile(bad)


def test_cli_organic_spline_and_binary_ply(tmp_path):
    # Create organic spline test PLY
    angles = np.linspace(0, 2 * np.pi, 40, endpoint=False)
    pts = []
    for z in (0.0, 5.0, 10.0):
        for a in angles:
            pts.append([15.0 * np.cos(a), 8.0 * np.sin(a), z])
    pts = np.array(pts, dtype=np.float64)

    ply_in = tmp_path / "organic_scan.ply"
    write_binary_ply(ply_in, pts)
    target = tmp_path / "organic_out"

    cmd = [
        sys.executable,
        "-m",
        "scan2cad_recovery.cli",
        str(ply_in),
        "--output",
        str(target),
        "--family",
        "ORGANIC_SPLINE_PROFILE",
        "--binary-ply",
        "--confirm-scale",
        "--confirm-cad",
    ]
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    done = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=70)
    assert done.returncode == 0, done.stderr
    assert (target / "model.step").is_file()
    assert (target / "model.stl").is_file()
    assert (target / "scan.binary.ply").is_file()

    # Verify binary PLY roundtrip
    bin_pts = read_ply(target / "scan.binary.ply")
    np.testing.assert_allclose(pts, bin_pts, rtol=1e-5, atol=1e-5)


def test_cmm_template_generation_and_validation(tmp_path):
    template_file = tmp_path / "cmm_template.json"
    template = generate_cmm_template(template_file)
    assert template_file.is_file()
    assert len(template["scenarios"]) == 15
    assert template["dataset_class"] == "real-unmeasured"
    assert all(item["cmm_measurements"]["calibration_certificate_id"] is None
               for item in template["scenarios"])
    assert all(item["cmm_measurements"]["calibrated_scale_factor"] is None
               for item in template["scenarios"])

    scans_dir = tmp_path / "scans"
    scans_dir.mkdir()

    # Validate with empty files / missing measurements: reports truthful BLOCKED
    val_report = validate_physical_acceptance_dataset(scans_dir, template_file)
    assert val_report["all_accepted"] is False
    assert val_report["accepted_count"] == 0
    assert val_report["rejected_count"] == 15
    assert val_report["physical_evidence_status"] == "UNVERIFIED"
    assert val_report["real_scan_acceptance_count"] == 0
    assert len(val_report["results"]) == 15
