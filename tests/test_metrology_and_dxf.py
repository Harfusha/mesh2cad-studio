"""Targeted tests for ISO 2768-m Metrology Engine and 2D DXF Exporter."""
from __future__ import annotations
import math
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

from conftest import ROOT, project_and_import
from scan2cad_recovery.api import create_app
from scan2cad_recovery.metrology import (
    get_iso_tolerance,
    evaluate_iso_compliance,
    generate_html_certificate,
    CLASS_NAMES,
)
from scan2cad_recovery.metrology_report import MetrologyReportGenerator
from scan2cad_recovery.dxf_exporter import DxfWriter, export_cad_to_dxf
pytestmark = pytest.mark.integration


def test_iso_tolerance_lookup():
    # Linear dimensions under ISO 2768-1
    assert get_iso_tolerance(2.5, "f") == 0.05
    assert get_iso_tolerance(2.5, "m") == 0.10
    assert get_iso_tolerance(5.0, "m") == 0.10
    assert get_iso_tolerance(25.0, "m") == 0.20
    assert get_iso_tolerance(80.0, "m") == 0.30
    assert get_iso_tolerance(200.0, "m") == 0.50


def test_iso_evaluation_with_no_measured_dimensions_is_not_a_pass():
    result = evaluate_iso_compliance({"length": 80.0}, {})

    assert result["status"] == "INSUFFICIENT_DATA"
    assert result["achieved_class"] == "NOT_EVALUATED"
    assert result["features_evaluated_count"] == 0

    html = generate_html_certificate("part-123", "PLATE_FOUR_HOLES", result)
    assert "INSUFFICIENT_DATA" in html
    assert "ISO 2768-f (Fine / Precision)" not in html


def test_surface_report_with_no_deviations_is_not_a_pass():
    generator = MetrologyReportGenerator("Part", "project-1")
    report = generator.generate_report_json([])

    assert report["overall_status"] == "INSUFFICIENT_DATA"
    assert report["surface_statistics"]["point_count"] == 0
    assert report["surface_statistics"]["pass_rate_percent"] == 0.0
    assert "INSUFFICIENT DATA [NO MEASUREMENTS]" in generator.generate_report_html([])


def test_iso_evaluation_and_html_certificate():
    nominal = {
        "length": 80.0,
        "width": 40.0,
        "thickness": 5.0,
        "pitch_x": 50.0,
        "pitch_y": 24.0,
        "hole_diameter": 5.0,
    }
    # Measured with very small deviation (< 0.05 mm) -> ISO 2768-f
    measured_fine = {
        "length": 80.02,
        "width": 39.99,
        "thickness": 5.01,
        "pitch_x": 50.015,
        "pitch_y": 23.985,
        "hole_diameter": 5.02,
    }

    eval_fine = evaluate_iso_compliance(nominal, measured_fine)
    assert eval_fine["status"] == "CONFORMING"
    assert eval_fine["achieved_class"] in ("f", "m")
    assert eval_fine["max_absolute_deviation_mm"] == pytest.approx(0.02, abs=0.005)

    # Measured with larger deviation (> 0.5 mm)
    measured_coarse = {**nominal, "length": 80.75}
    eval_coarse = evaluate_iso_compliance(nominal, measured_coarse)
    assert eval_coarse["features"]["length"]["passes"]["m"] is False
    assert eval_coarse["achieved_class"] in ("c", "v", "FAILED")

    # The generated comparison report must not claim physical CMM inspection.
    html = generate_html_certificate("part-123", "PLATE_FOUR_HOLES", eval_fine)
    assert "<!DOCTYPE html>" in html
    assert "KONTROLA ROZMĚRŮ" in html
    assert "ISO 2768" in html
    assert "nikoli o fyzické měření nebo ISO certifikát" in html
    assert "Zeiss Contura" not in html
    assert "part-123" in html
    assert "PLATE_FOUR_HOLES" in html


def test_html_certificate_escapes_untrusted_labels():
    payload = '<svg onload="alert(1)"><script>alert(2)</script></svg>'
    evaluation = {
        "status": "CONFORMING",
        "achieved_class_name": payload,
        "features": {
            payload: {
                "nominal_mm": 10.0,
                "measured_mm": 10.0,
                "deviation_mm": 0.0,
                "tolerances": {"f": 0.05, "m": 0.1},
                "passes": {"m": True},
            },
        },
    }

    html = generate_html_certificate(payload, payload, evaluation)

    assert "&lt;svg onload=&quot;alert(1)&quot;&gt;" in html
    assert "&lt;script&gt;alert(2)&lt;/script&gt;" in html
    assert "<svg onload=\"alert(1)\">" not in html
    assert "<script>alert(2)</script>" not in html


def test_dxf_exporter_all_families(tmp_path):
    # 1. Plate
    plate_dxf = tmp_path / "plate.dxf"
    export_cad_to_dxf("PLATE_FOUR_HOLES", {
        "length": 80.0, "width": 40.0, "thickness": 5.0,
        "pitch_x": 50.0, "pitch_y": 24.0, "hole_diameter": 5.0,
    }, plate_dxf)
    assert plate_dxf.is_file()
    plate_text = plate_dxf.read_text(encoding="ascii")
    assert "AC1009" in plate_text
    assert "OUTLINE" in plate_text
    assert "HOLES" in plate_text
    assert "CENTERLINES" in plate_text
    assert "EOF" in plate_text
    with pytest.raises(ValueError, match="CAD_DRAWING_FAMILY_UNSUPPORTED"):
        export_cad_to_dxf("FOUR_HOLE_PLATE", {
            "length": 80.0, "width": 40.0, "thickness": 5.0,
            "pitch_x": 50.0, "pitch_y": 24.0, "hole_diameter": 5.0,
        }, tmp_path / "legacy.dxf")
    with pytest.raises(ValueError, match="CAD_DRAWING_FAMILY_UNSUPPORTED"):
        export_cad_to_dxf("NOT_A_CAD_FAMILY", {}, tmp_path / "unsupported.dxf")

    # 2. Sleeve
    sleeve_dxf = tmp_path / "sleeve.dxf"
    export_cad_to_dxf("COAXIAL_THROUGH_BORE_SLEEVE", {
        "outer_radius": 15.0, "bore_radius": 6.0, "height": 20.0,
    }, sleeve_dxf)
    assert sleeve_dxf.is_file()
    sleeve_text = sleeve_dxf.read_text(encoding="ascii")
    assert "SLEEVE" in sleeve_text

    # 3. Bracket
    bracket_dxf = tmp_path / "bracket.dxf"
    export_cad_to_dxf("ANGLE_BRACKET_L", {
        "arm_length_x": 50.0, "arm_length_z": 40.0, "width": 30.0,
        "thickness": 5.0, "hole_diameter": 5.0,
    }, bracket_dxf)
    assert bracket_dxf.is_file()

    # 4. Stepped Shaft
    shaft_dxf = tmp_path / "shaft.dxf"
    export_cad_to_dxf("STEPPED_ROTARY_SHAFT", {
        "steps": [{"diameter": 25.0, "length": 35.0}, {"diameter": 18.0, "length": 45.0}],
    }, shaft_dxf)
    assert shaft_dxf.is_file()


@pytest.mark.parametrize("angle_deg", [30, 45, 60, 90, 180])
def test_pipe_elbow_dxf_preserves_declared_angle(tmp_path, angle_deg):
    path = tmp_path / f"elbow-{angle_deg}.dxf"
    export_cad_to_dxf(
        "SWEPT_PIPE_ELBOW",
        {
            "bend_radius": 30.0,
            "outer_diameter": 20.0,
            "wall_thickness": 2.0,
            "angle_deg": angle_deg,
        },
        path,
    )

    dxf = path.read_text(encoding="ascii")
    end_x = math.cos(math.radians(angle_deg))
    end_y = math.sin(math.radians(angle_deg))
    assert f"PIPE ELBOW {angle_deg}DEG" in dxf
    assert (
        f"10\n{20.0 * end_x:.4f}\n20\n{20.0 * end_y:.4f}\n30\n0.0\n"
        f"11\n{40.0 * end_x:.4f}\n21\n{40.0 * end_y:.4f}\n31\n0.0"
    ) in dxf


def test_cli_dxf_and_report_html_flags(tmp_path):
    ply_in = ROOT / "fixtures" / "synthetic_four_hole_plate.ply"
    target = tmp_path / "out_dxf_test"
    cmd = [
        sys.executable,
        "-m",
        "scan2cad_recovery.cli",
        str(ply_in),
        "--family",
        "PLATE_FOUR_HOLES",
        "--output",
        str(target),
        "--dxf",
        "--report-html",
        "--confirm-scale",
        "--confirm-cad",
    ]
    env = {**os.environ, "PYTHONPATH": str(ROOT)}
    done = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=70)
    assert done.returncode == 0, done.stderr
    assert (target / "model.step").is_file()
    assert (target / "model.dxf").is_file()
    assert (target / "metrology_certificate.html").is_file()
    report = (target / "metrology_certificate.html").read_text(encoding="utf-8")
    assert "KONTROLA ROZMĚRŮ" in report
    assert "nikoli o fyzické měření nebo ISO certifikát" in report


def test_api_dxf_and_metrology_endpoints(fixture_client):
    client, root = fixture_client
    pid, aid = project_and_import(client)
    base = f"/api/v1/projects/{pid}"

    # Calibrate & Analyze & Build Plate
    client.post(base + "/calibrate", json={
        "asset_id": aid, "expected_revision": 1,
        "scale_mm_per_source_unit": 1.0, "reference_id": "ref", "user_confirmed": True
    })
    draft = client.post(base + "/analyze", json={"asset_id": aid, "expected_revision": 2, "family": "PLATE_FOUR_HOLES"}).json()
    built = client.post(base + "/cad/build", json={
        "asset_id": aid, "expected_revision": 3,
        "proposal_id": draft["proposal_id"], "user_confirmed": True,
        **draft["parameters"]
    })
    assert built.status_code == 201
    candidate_id = built.json()["candidate_id"]

    # The drawing belongs to the explicitly selected candidate.
    r_dxf = client.get(f"{base}/cad/candidates/{candidate_id}/dxf")
    assert r_dxf.status_code == 200
    assert r_dxf.headers["content-type"] == "application/dxf"
    assert "SECTION" in r_dxf.text
    assert "OUTLINE" in r_dxf.text

    # Endpoint returns a computed review, not a fabricated CMM certificate.
    r_cert = client.get(f"{base}/metrology/certificate")
    assert r_cert.status_code == 200
    assert "text/html" in r_cert.headers["content-type"]
    assert "KONTROLA ROZMĚRŮ" in r_cert.text
    assert "ISO 2768" in r_cert.text
    assert "nikoli o fyzické měření nebo ISO certifikát" in r_cert.text
