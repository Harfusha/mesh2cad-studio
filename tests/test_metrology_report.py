"""Unit and integration tests for engineering metrology report generator."""
from __future__ import annotations

import numpy as np
import pytest

from scan2cad_recovery.metrology_report import MetrologyReportGenerator

pytestmark = [pytest.mark.unit, pytest.mark.integration]


def test_metrology_report_surface_statistics():
    gen = MetrologyReportGenerator(part_name="Test Part", project_id="proj-123", tolerance_mm=0.05)
    # 10 deviations: 8 within +/- 0.05 mm, 1 excess (+0.08), 1 undercut (-0.09)
    devs = [0.01, -0.02, 0.03, -0.01, 0.04, -0.03, 0.00, 0.02, 0.08, -0.09]
    stats = gen.compute_surface_statistics(devs)

    assert stats["point_count"] == 10
    assert stats["pass_rate_percent"] == 80.0
    assert stats["max_excess_mm"] == 0.08
    assert stats["max_undercut_mm"] == -0.09
    assert stats["rms_mm"] > 0.0


def test_metrology_report_gdt_evaluation():
    gen = MetrologyReportGenerator(part_name="Test Plate", project_id="proj-456", tolerance_mm=0.05)

    planes = [{
        "points": [
            [0.0, 0.0, 0.01],
            [10.0, 0.0, -0.01],
            [0.0, 10.0, 0.02],
            [10.0, 10.0, -0.02],
        ],
        "normal": [0.0, 0.0, 1.0],
    }]

    cylinders = [{
        "diameter_mm": 20.02,
        "nominal_diameter_mm": 20.00,
    }]

    gdt = gen.evaluate_gdt_features(planes, cylinders)
    assert len(gdt) == 2
    assert gdt[0]["feature_id"] == "PLANE_1"
    assert gdt[0]["status"] == "PASS"
    assert gdt[1]["feature_id"] == "BORE_1"
    assert gdt[1]["status"] == "PASS"


def test_metrology_report_perpendicularity():
    gen = MetrologyReportGenerator(part_name="Right Angle Bracket", project_id="proj-999", tolerance_mm=0.05)
    planes = [
        {"points": [[0, 0, 0], [10, 0, 0], [0, 10, 0], [10, 10, 0]], "normal": [0.0, 0.0, 1.0]},
        {"points": [[0, 0, 0], [0, 10, 0], [0, 0, 10], [0, 10, 10]], "normal": [1.0, 0.0, 0.0]},
    ]
    gdt = gen.evaluate_gdt_features(planes=planes)
    # Evaluates flatness of PLANE_1 (Datum A), flatness of PLANE_2, and perpendicularity of PLANE_2 against Datum A
    assert len(gdt) == 3
    assert gdt[0]["characteristic"] == "FLATNESS"
    assert gdt[1]["characteristic"] == "FLATNESS"
    assert gdt[2]["characteristic"] == "PERPENDICULARITY"
    assert gdt[2]["datum"] == "A"
    assert gdt[2]["status"] == "PASS"
    assert gdt[2]["measured_value_deg"] == 0.0


def test_metrology_report_parallelism_and_coaxiality():
    gen = MetrologyReportGenerator(part_name="Bearing Housing", project_id="proj-888", tolerance_mm=0.05)
    # Parallel top and bottom planes
    planes = [
        {"points": [[0, 0, 0], [10, 0, 0], [0, 10, 0], [10, 10, 0]], "normal": [0.0, 0.0, 1.0]},
        {"points": [[0, 0, 20], [10, 0, 20], [0, 10, 20], [10, 10, 20]], "normal": [0.0, 0.0, 1.0]},
    ]
    # Coaxial bores along Z axis
    cylinders = [
        {"diameter_mm": 50.0, "nominal_diameter_mm": 50.0, "center": [0, 0, 5], "axis": [0, 0, 1]},
        {"diameter_mm": 30.0, "nominal_diameter_mm": 30.0, "center": [0.01, 0.0, 15], "axis": [0, 0, 1]},
    ]
    gdt = gen.evaluate_gdt_features(planes=planes, cylinders=cylinders)
    characteristics = [item["characteristic"] for item in gdt]
    assert "PARALLELISM" in characteristics
    assert "COAXIALITY" in characteristics

    coax = [item for item in gdt if item["characteristic"] == "COAXIALITY"][0]
    assert coax["status"] == "PASS"
    assert coax["measured_value_mm"] == 0.01
    assert coax["datum"] == "BORE_1"


def test_metrology_report_html_rendering():
    gen = MetrologyReportGenerator(
        part_name="Precision Bushing",
        project_id="proj-789",
        tolerance_mm=0.05,
        source_sha256="a" * 64,
        candidate_sha256="b" * 64,
    )
    devs = [0.01, -0.01, 0.02, 0.00, -0.02]
    html_output = gen.generate_report_html(devs)

    assert "<!DOCTYPE html>" in html_output
    assert "Engineering Metrology Inspection Report" in html_output
    assert "Precision Bushing" in html_output
    assert "proj-789" in html_output
    assert "INSPECTION REVIEW [PASS]" in html_output

    # Test insufficient data when deviations are empty
    empty_html = gen.generate_report_html([])
    assert "INSUFFICIENT DATA [NO MEASUREMENTS]" in empty_html

    # Test tolerance exceeded
    fail_html = gen.generate_report_html([0.10, 0.20, -0.15])
    assert "REVIEW REQUIRED [TOLERANCE EXCEEDED]" in fail_html
