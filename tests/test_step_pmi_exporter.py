"""Real AP242 PMI roundtrip and fail-closed export tests."""
from __future__ import annotations

import hashlib
from pathlib import Path

import cadquery as cq
import pytest
from OCP.IFSelect import IFSelect_RetDone
from OCP.STEPControl import STEPControl_Reader
from OCP.StepShape import StepShape_ToleranceValue
import scan2cad_recovery.semantic_step_pmi as semantic_pmi

from scan2cad_recovery.step_pmi_exporter import (
    AP242_SCHEMA,
    export_step_with_pmi,
    inspect_step_pmi_features,
)

pytestmark = pytest.mark.unit


@pytest.fixture
def sleeve(tmp_path: Path):
    base = tmp_path / "base.step"
    cq.exporters.export(cq.Workplane("XY").cylinder(30, 20).faces(">Z").hole(10), str(base))
    model = inspect_step_pmi_features(base)
    bore = next(x["face_index"] for x in model["faces"] if x.get("diameter_mm") == 10.0)
    plane = next(x["face_index"] for x in model["faces"] if x["surface_type"] == "PLANE")
    return base, model["source_sha256"], bore, plane


def test_step_pmi_export_and_opencascade_reimport(tmp_path, sleeve):
    base, digest, bore, plane = sleeve
    annotations = [
        {"type": "DIMENSIONAL_TOLERANCE", "feature": "central_bore",
         "face_index": bore, "dimension_type": "DIAMETER", "nominal": 10.0,
         "lower_mm": -0.01, "upper_mm": 0.015},
        {"type": "GEOMETRIC_TOLERANCE", "feature": "top_face",
         "face_index": plane, "characteristic": "FLATNESS", "tolerance_value_mm": 0.02},
    ]
    out = tmp_path / "result.step"
    receipt = export_step_with_pmi(base, out, annotations, expected_source_sha256=digest)
    assert receipt["status"] == "EXPORTED"
    assert receipt["semantic_roundtrip_verified"] is True
    assert receipt["physical_certification"] is False
    assert receipt["pmi_count"] == 2
    assert receipt["sha256"] == hashlib.sha256(out.read_bytes()).hexdigest()
    content = out.read_text(encoding="latin-1")
    assert AP242_SCHEMA in content
    assert "DIMENSIONAL_SIZE" in content
    assert "FLATNESS_TOLERANCE" in content
    assert cq.importers.importStep(str(out)).val().isValid()
    reader = STEPControl_Reader()
    assert reader.ReadFile(str(out)) == IFSelect_RetDone
    model = reader.StepModel()
    entities = (model.Value(index) for index in range(1, model.NbEntities() + 1))
    (tolerance,) = [entity for entity in entities if isinstance(entity, StepShape_ToleranceValue)]
    bounds = (tolerance.LowerBound(), tolerance.UpperBound())
    assert [bound.ValueComponentMember().Name() for bound in bounds] == ["LENGTH_MEASURE", "LENGTH_MEASURE"]


@pytest.mark.parametrize("characteristic", ["CYLINDRICITY", "CIRCULARITY"])
def test_standalone_geometric_tolerance_roundtrip(tmp_path, sleeve, characteristic):
    base, digest, bore, _ = sleeve
    annotation = {"type": "GEOMETRIC_TOLERANCE", "feature": "bore", "face_index": bore,
                  "characteristic": characteristic, "tolerance_value_mm": 0.01}
    receipt = export_step_with_pmi(base, tmp_path / "result.step", [annotation],
                                   expected_source_sha256=digest)
    assert receipt["semantic_roundtrip_verified"]


def test_radius_dimension(tmp_path, sleeve):
    base, digest, bore, _ = sleeve
    annotation = {"type": "DIMENSIONAL_TOLERANCE", "feature": "bore", "face_index": bore,
                  "dimension_type": "RADIUS", "nominal": 5.0, "lower_mm": -0.01, "upper_mm": 0.015}
    assert export_step_with_pmi(base, tmp_path / "result.step", [annotation],
                                expected_source_sha256=digest)["semantic_roundtrip_verified"]


def test_unbound_or_unsupported_pmi_cannot_overwrite_existing_output(tmp_path, sleeve):
    base, digest, bore, _ = sleeve
    annotation = {"type": "DIMENSIONAL_TOLERANCE", "feature": "bore", "face_index": bore,
                  "dimension_type": "DIAMETER", "nominal": 10.0, "lower_mm": 0.0, "upper_mm": 0.015}
    out = tmp_path / "result.step"
    out.write_bytes(b"existing artifact")
    with pytest.raises(ValueError, match="SOURCE_HASH"):
        export_step_with_pmi(base, out, [annotation], expected_source_sha256="wrong")
    with pytest.raises(ValueError, match="FIT_CLASS_NOT_VERIFIED"):
        export_step_with_pmi(base, out, [{**annotation, "tolerance_class": "H7"}], expected_source_sha256=digest)
    with pytest.raises(ValueError, match="TYPE_UNSUPPORTED"):
        export_step_with_pmi(base, out, [{**annotation, "type": "THREAD_CALLOUT"}], expected_source_sha256=digest)
    with pytest.raises(ValueError, match="FACE_INDEX"):
        export_step_with_pmi(base, out, [{**annotation, "face_index": 999}], expected_source_sha256=digest)
    assert out.read_bytes() == b"existing artifact"


def test_step_pmi_export_missing_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        export_step_with_pmi(tmp_path / "missing.step", tmp_path / "out.step", [])


def test_step_pmi_export_invalid_step_file_raises(tmp_path):
    fake_step = tmp_path / "diagnostic.txt"
    data = b"DIAGNOSTIC LOG: Not a STEP file"
    fake_step.write_bytes(data)
    with pytest.raises(ValueError, match="INVALID_STEP_FILE"):
        export_step_with_pmi(fake_step, tmp_path / "out.step", [{"type": "SURFACE_FINISH"}],
                            expected_source_sha256=hashlib.sha256(data).hexdigest())


def test_step_pmi_rejects_compound_with_loose_face(tmp_path):
    solid = cq.Workplane("XY").box(10, 10, 10).val()
    loose_face = cq.Face.makeFromWires(
        cq.Wire.makeCircle(2, cq.Vector(20, 0, 0), cq.Vector(0, 0, 1))
    )
    mixed = cq.Compound.makeCompound([solid, loose_face])
    base = tmp_path / "mixed.step"
    cq.exporters.export(mixed, str(base))
    imported = cq.importers.importStep(str(base)).vals()
    assert len(imported) == 1 and len(imported[0].Solids()) == 1
    with pytest.raises(ValueError, match="INVALID_STEP_FILE"):
        inspect_step_pmi_features(base)


def test_step_pmi_accepts_compound_wrapping_only_the_solid():
    solid = cq.Workplane("XY").box(10, 10, 10).val()
    wrapped = cq.Compound.makeCompound([solid])
    assert wrapped.isValid() and len(wrapped.Solids()) == 1
    assert semantic_pmi._contains_only_solid_geometry(wrapped, wrapped.Solids()[0])


def test_step_pmi_rejects_ambiguous_face_binding(tmp_path, sleeve, monkeypatch):
    base, digest, bore, _ = sleeve
    monkeypatch.setattr(semantic_pmi, "_face_signature", lambda face: ("PLANE", (0.0,) * 10))
    annotation = {"type": "DIMENSIONAL_TOLERANCE", "feature": "bore", "face_index": bore,
                  "dimension_type": "DIAMETER", "nominal": 10.0,
                  "lower_mm": -0.01, "upper_mm": 0.015}
    with pytest.raises(ValueError, match="FACE_SELECTOR_AMBIGUOUS"):
        export_step_with_pmi(base, tmp_path / "result.step", [annotation],
                             expected_source_sha256=digest)


def test_step_pmi_step_envelope_accepts_utf8_bom_and_named_data_section():
    semantic_pmi._validate_step_envelope(
        b"\xef\xbb\xbfISO-10303-21;\nHEADER;\nENDSEC;\nDATA('named');\nENDSEC;\nEND-ISO-10303-21;"
    )


def test_step_pmi_readback_failure_preserves_existing_output(tmp_path, sleeve, monkeypatch):
    base, digest, bore, _ = sleeve
    out = tmp_path / "result.step"
    out.write_bytes(b"existing artifact")
    annotation = {"type": "DIMENSIONAL_TOLERANCE", "feature": "bore", "face_index": bore,
                  "dimension_type": "DIAMETER", "nominal": 10.0,
                  "lower_mm": -0.01, "upper_mm": 0.015}

    monkeypatch.setattr(semantic_pmi, "_normalize_pmi_measures", lambda writer: None)
    with pytest.raises(RuntimeError, match="AP242_DIMENSION_TOLERANCE_MEASURE_INVALID"):
        export_step_with_pmi(base, out, [annotation], expected_source_sha256=digest)
    assert out.read_bytes() == b"existing artifact"


def test_step_pmi_keeps_two_types_on_same_face_and_reports_label_limit(tmp_path, sleeve):
    base, digest, bore, _ = sleeve
    annotations = [
        {"type": "DIMENSIONAL_TOLERANCE", "feature": "bore_size", "face_index": bore,
         "dimension_type": "DIAMETER", "nominal": 10.0, "lower_mm": -0.01, "upper_mm": 0.015},
        {"type": "GEOMETRIC_TOLERANCE", "feature": "bore_form", "face_index": bore,
         "characteristic": "CYLINDRICITY", "tolerance_value_mm": 0.01},
    ]
    out = tmp_path / "result.step"
    receipt = export_step_with_pmi(base, out, annotations, part_number="SLEEVE-42",
                                   expected_source_sha256=digest)
    assert receipt["pmi_count"] == 2
    assert receipt["semantic_roundtrip_verified"] is True
    assert receipt["feature_names_preserved"] is False
    content = out.read_text(encoding="latin-1")
    assert "PRODUCT('SLEEVE-42'" in content
    assert "bore_size" not in content and "bore_form" not in content
