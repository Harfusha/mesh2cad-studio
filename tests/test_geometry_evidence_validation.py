import pytest

from scan2cad_recovery.geometry_evidence import build_geometry_evidence
pytestmark = pytest.mark.unit


def _build(**changes):
    arguments = {
        "triangle_count": 12,
        "surface_representation": "TESSELLATED_AP242",
        "unknown_regions": [],
    }
    arguments.update(changes)
    return build_geometry_evidence(**arguments)


def test_geometry_evidence_rejects_non_list_unknown_regions():
    with pytest.raises(ValueError, match="INVALID_UNKNOWN_REGION_EVIDENCE"):
        _build(unknown_regions="unknown")


def test_geometry_evidence_rejects_non_unknown_region_status():
    with pytest.raises(ValueError, match="INVALID_UNKNOWN_REGION_EVIDENCE"):
        _build(unknown_regions=[{"status": "OBSERVED", "reason": "bad provenance"}])


def test_geometry_evidence_rejects_malformed_primitive_patch():
    with pytest.raises(ValueError, match="INVALID_PRIMITIVE_EVIDENCE"):
        _build(primitives={"planar_faces": [None]})


def test_geometry_evidence_rejects_nonfinite_fit_confidence():
    with pytest.raises(ValueError, match="INVALID_PRIMITIVE_EVIDENCE"):
        _build(primitives={"planar_faces": [{"confidence": float("nan")} ]})


def test_geometry_evidence_preserves_valid_unknown_region_and_fit_metrics():
    region = {
        "status": "UNKNOWN",
        "reason": "UNOBSERVED_SOURCE_SURFACE",
        "open_boundary_loop_count": 2,
    }
    evidence = _build(
        unknown_regions=[region],
        primitives={"planar_faces": [{
            "status": "UNCERTAIN",
            "confidence": 0.5,
            "fit_residual_mm": 0.12,
            "fit_tolerance_mm": 0.2,
            "face_count": 4,
        }]},
    )
    assert evidence["unknown_regions"] == [region]
    assert evidence["inferred_regions"][0]["fit_residual_mm"] == 0.12
