"""Tests for STEP AP242 Semantic Product & Manufacturing Information (PMI) Exporter."""
from __future__ import annotations

from pathlib import Path
import cadquery as cq
import pytest

from scan2cad_recovery.step_pmi_exporter import export_step_with_pmi, AP242_SCHEMA

pytestmark = pytest.mark.unit


def test_step_pmi_export_and_opencascade_reimport(tmp_path: Path):
    # 1. Create a minimal cylinder with a central bore in CadQuery
    cyl = cq.Workplane("XY").cylinder(30, 20).faces(">Z").hole(10)
    base_step = tmp_path / "base_sleeve.step"
    cq.exporters.export(cyl, str(base_step))
    assert base_step.exists()

    # 2. Enrich with GD&T PMI annotations
    pmi = [
        {
            "type": "DIMENSIONAL_TOLERANCE",
            "feature": "central_bore",
            "nominal": 10.0,
            "tolerance_class": "H7",
            "lower_mm": 0.0,
            "upper_mm": 0.015,
        },
        {
            "type": "GEOMETRIC_TOLERANCE",
            "characteristic": "CONCENTRICITY",
            "feature": "outer_cylinder",
            "tolerance_value_mm": 0.02,
            "datum": "bore_centerline",
        },
        {
            "type": "THREAD_CALLOUT",
            "feature": "mount_thread",
            "thread": "M10x1.5",
            "class": "6H",
        },
        {
            "type": "SURFACE_FINISH",
            "feature": "top_face",
            "roughness_ra_um": 0.8,
        },
    ]

    out_step = tmp_path / "pmi_sleeve.step"
    res = export_step_with_pmi(base_step, out_step, pmi, part_number="SLEEVE-AP242-01")

    assert res["status"] == "EXPORTED"
    assert res["pmi_count"] == 4
    assert res["schema"] == AP242_SCHEMA
    assert out_step.exists()

    # 3. Check STEP text content
    content = out_step.read_text(encoding="latin-1")
    assert AP242_SCHEMA in content
    assert "central_bore Nominal 10.000 mm" in content
    assert "FIT:H7" in content
    assert "CONCENTRICITY" in content
    assert "THREAD:M10x1.5-6H" in content
    assert "SURFACE_FINISH:Ra 0.80 um" in content

    # 4. Verify OpenCASCADE still imports valid solid geometry
    imported = cq.importers.importStep(str(out_step)).val()
    assert imported.isValid()
    assert len(imported.Solids()) == 1
    assert imported.Volume() == pytest.approx(cyl.val().Volume(), rel=1e-4)


def test_step_pmi_export_missing_file_raises(tmp_path: Path):
    with pytest.raises(FileNotFoundError):
        export_step_with_pmi(tmp_path / "missing.step", tmp_path / "out.step", [])


def test_step_pmi_export_invalid_step_file_raises(tmp_path: Path):
    # Finding 34: Non-STEP diagnostic text must be rejected fail-closed
    fake_step = tmp_path / "diagnostic.txt"
    fake_step.write_text("DIAGNOSTIC LOG: Not a STEP file\nSome text with callout", encoding="utf-8")
    with pytest.raises(ValueError, match="INVALID_STEP_FILE"):
        export_step_with_pmi(fake_step, tmp_path / "out.step", [{"type": "SURFACE_FINISH", "feature": "face"}])
