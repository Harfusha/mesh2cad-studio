import json
from pathlib import Path

import pytest

from scan2cad_recovery.mesh_sections import validate_automatic_mesh_sections

pytestmark = pytest.mark.integration


def test_reconstruction_preserves_a_through_hole_in_emitted_stl(
    tmp_path: Path,
) -> None:
    trimesh = pytest.importorskip("trimesh")
    pytest.importorskip("cadquery")
    from scan2cad_recovery.general_reconstruction import reconstruct_arbitrary_scan

    source = trimesh.creation.annulus(r_min=1.0, r_max=4.0, height=2.0, sections=32)
    source_path = tmp_path / "annulus-source.stl"
    source.export(source_path)

    result = reconstruct_arbitrary_scan(
        source_path,
        tmp_path / "annulus-reconstruction",
        scale_mm=1.0,
    )
    candidate = trimesh.load(result["files"]["stl"], force="mesh", process=True)
    checks = validate_automatic_mesh_sections(
        source.vertices,
        source.faces,
        candidate.vertices,
        candidate.faces,
        sample_spacing_mm=0.1,
        allowed_deviation_mm=0.25,
    )
    validation = json.loads(
        Path(result["files"]["validation"]).read_text(encoding="utf-8")
    )

    assert source.is_volume and candidate.is_volume
    assert result["candidate_is_valid"] is True
    assert result["validation_status"] == "VALID"
    assert checks["status"] == "WITHIN_TOLERANCE"
    assert all(axis["status"] == "WITHIN_TOLERANCE" for axis in checks["axes"].values())
    assert validation["section_validation"]["status"] == "WITHIN_TOLERANCE"
