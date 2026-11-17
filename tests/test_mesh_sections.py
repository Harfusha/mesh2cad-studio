import numpy as np
import pytest

from scan2cad_recovery.mesh_sections import compare_mesh_sections
from scan2cad_recovery.scan_cleaning import validate_mesh_sections
pytestmark = pytest.mark.unit


def _extruded_polygon(profile_xz, cap_triangles):
    profile = np.asarray(profile_xz, dtype=np.float64)
    vertices = np.asarray(
        [[x, y, z] for y in (0.0, 1.0) for x, z in profile],
        dtype=np.float64,
    )
    offset = len(profile)
    faces = [list(face) for face in cap_triangles]
    faces.extend([list(reversed([index + offset for index in face])) for face in cap_triangles])
    for index in range(len(profile)):
        following = (index + 1) % len(profile)
        faces.extend((
            [index, following, following + offset],
            [index, following + offset, index + offset],
        ))
    return vertices, np.asarray(faces, dtype=np.int64)


def _stepped_prism():
    return _extruded_polygon(
        [[0, 0], [8, 0], [8, 2], [8, 4], [5, 4], [5, 2], [0, 2]],
        [[0, 1, 2], [0, 2, 5], [0, 5, 6], [2, 3, 4], [2, 4, 5]],
    )


def _flat_envelope_prism():
    return _extruded_polygon(
        [[0, 0], [8, 0], [8, 4], [0, 4]],
        [[0, 1, 2], [0, 2, 3]],
    )


def test_identical_mesh_sections_match():
    vertices, faces = _stepped_prism()

    result = compare_mesh_sections(
        vertices, faces, vertices, faces,
        plane_origin=[0.0, 0.5, 0.0],
        plane_normal=[0.0, 1.0, 0.0],
        sample_spacing_mm=0.1,
        allowed_deviation_mm=0.25,
    )

    assert result["status"] == "WITHIN_TOLERANCE"
    assert result["max_deviation_mm"] == 0.0


def test_section_comparison_ignores_triangle_order_and_winding():
    vertices, faces = _stepped_prism()

    result = compare_mesh_sections(
        vertices, faces, vertices, faces[::-1, ::-1],
        plane_origin=[0.0, 0.5, 0.0],
        plane_normal=[0.0, 1.0, 0.0],
        sample_spacing_mm=0.1,
        allowed_deviation_mm=0.25,
    )

    assert result["status"] == "WITHIN_TOLERANCE"
    assert result["max_deviation_mm"] == 0.0


def test_section_comparison_detects_a_missing_height_step():
    source_vertices, source_faces = _stepped_prism()
    candidate_vertices, candidate_faces = _flat_envelope_prism()

    result = compare_mesh_sections(
        source_vertices, source_faces, candidate_vertices, candidate_faces,
        plane_origin=[0.0, 0.5, 0.0],
        plane_normal=[0.0, 1.0, 0.0],
        sample_spacing_mm=0.1,
        allowed_deviation_mm=0.25,
    )

    assert result["status"] == "DEVIATION_EXCEEDED"
    assert result["max_deviation_mm"] >= 1.9
    assert result["candidate_section_segment_count"] > 0


def test_coplanar_slice_is_reported_as_ambiguous():
    vertices, faces = _stepped_prism()

    result = compare_mesh_sections(
        vertices, faces, vertices, faces,
        plane_origin=[0.0, 0.0, 2.0],
        plane_normal=[0.0, 0.0, 1.0],
        sample_spacing_mm=0.1,
        allowed_deviation_mm=0.25,
    )

    assert result["status"] == "AMBIGUOUS_SECTION"
    assert result["reference_coplanar_face_count"] > 0


def test_cleaning_gate_rejects_a_candidate_that_lost_a_height_step():
    source_vertices, source_faces = _stepped_prism()
    candidate_vertices, candidate_faces = _flat_envelope_prism()

    with pytest.raises(ValueError, match="SIMPLIFICATION_SECTION_VALIDATION_FAILED") as caught:
        validate_mesh_sections(
            source_vertices,
            source_faces,
            candidate_vertices,
            candidate_faces,
            section_planes=[{"origin": [0.0, 0.5, 0.0], "normal": [0.0, 1.0, 0.0]}],
            sample_spacing_mm=0.1,
            allowed_deviation_mm=0.25,
        )

    assert caught.value.section_checks[0]["status"] == "DEVIATION_EXCEEDED"


def test_cleaning_gate_returns_matching_section_evidence():
    vertices, faces = _stepped_prism()

    results = validate_mesh_sections(
        vertices,
        faces,
        vertices,
        faces,
        section_planes=[{"origin": [0.0, 0.5, 0.0], "normal": [0.0, 1.0, 0.0]}],
        sample_spacing_mm=0.1,
        allowed_deviation_mm=0.25,
    )

    assert results[0]["status"] == "WITHIN_TOLERANCE"


def test_general_reconstruction_candidate_preserves_source_height_section(tmp_path):
    trimesh = pytest.importorskip("trimesh")
    pytest.importorskip("cadquery")
    from scan2cad_recovery.general_reconstruction import reconstruct_arbitrary_scan

    source_vertices, source_faces = _stepped_prism()
    source_mesh = trimesh.Trimesh(
        vertices=source_vertices, faces=source_faces, process=False,
    )
    source_path = tmp_path / "stepped-source.stl"
    source_mesh.export(source_path)

    result = reconstruct_arbitrary_scan(
        source_path, tmp_path / "reconstruction", scale_mm=1.0,
    )
    candidate_mesh = trimesh.load(result["files"]["stl"], force="mesh", process=False)
    checks = validate_mesh_sections(
        source_vertices,
        source_faces,
        candidate_mesh.vertices,
        candidate_mesh.faces,
        section_planes=[{"origin": [0.0, 0.5, 0.0], "normal": [0.0, 1.0, 0.0]}],
        sample_spacing_mm=0.1,
        allowed_deviation_mm=0.5,
    )

    assert checks[0]["status"] == "WITHIN_TOLERANCE"
    assert checks[0]["sample_count"] > 0
