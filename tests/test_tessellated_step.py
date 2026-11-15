from pathlib import Path
from unittest.mock import patch

import numpy as np
import pytest
import scan2cad_recovery.tessellated_step as tessellated_step

from scan2cad_recovery.tessellated_step import (
    TessellatedStepError,
    _parse_ap242_tessellation,
    _read_tessellation,
    _step_face_index_dtype,
    export_tessellated_step,
    validate_tessellated_step,
)
pytestmark = pytest.mark.unit


def test_ap242_tessellated_surface_step_roundtrips_mesh_geometry(tmp_path: Path):
    vertices = np.asarray([
        [0.0, 0.0, 0.0], [2.0, 0.0, 0.0],
        [2.0, 1.0, 0.25], [0.0, 1.0, 0.0],
    ])
    faces = np.asarray([[0, 1, 2], [0, 2, 3]])
    path = tmp_path / "surface.step"

    report = export_tessellated_step(vertices, faces, path)

    text = path.read_text(encoding="ascii", errors="replace")
    assert report["matches"] is True
    assert report["representation"] == "TESSELLATED_AP242"
    assert report["triangle_count"] == 2
    assert report["solid_count"] == 0
    assert report["max_roundtrip_deviation_mm"] <= 1e-7
    assert report["stage_timings_seconds"].keys() == {
        "triangulation_build",
        "step_transfer",
        "step_file_write",
        "step_roundtrip_read",
        "roundtrip_validation",
        "total",
    }
    assert all(value >= 0 for value in report["stage_timings_seconds"].values())
    assert "TESSELLATED_SHAPE_REPRESENTATION" in text
    assert "TRIANGULATED_SURFACE_SET" in text


def test_streamed_ap242_writer_roundtrips_exact_mesh_through_parser_and_occt(tmp_path: Path):
    vertices = np.asarray([
        [-12.25, 0.0, 1e-6], [0.0, 3.5, -4.25],
        [10.0, 1.0, 2.0], [0.5, -2.0, 7.75],
    ])
    faces = np.asarray([[2, 0, 3], [0, 1, 3]])
    path = tmp_path / "streamed-surface.step"

    with patch.object(tessellated_step, "_DIRECT_AP242_FACE_THRESHOLD", 1, create=True):
        report = export_tessellated_step(vertices, faces, path)

    text = path.read_text(encoding="ascii", errors="replace")
    parsed_vertices, parsed_faces = _parse_ap242_tessellation(text)
    occt_vertices, occt_faces = tessellated_step._read_tessellation_with_ocp(path)

    assert report["writer_backend"] == "streamed_ap242"
    timings = report["stage_timings_seconds"]
    assert {
        "coordinate_serialization",
        "triangle_serialization",
        "step_file_read",
        "step_geometry_import",
    } <= timings.keys()
    assert timings["step_roundtrip_read"] == pytest.approx(
        timings["step_file_read"] + timings["step_geometry_import"]
    )
    assert (timings["coordinate_serialization"]
            + timings["triangle_serialization"] <= timings["step_file_write"])
    assert tessellated_step._TRIANGULATED_SURFACE_SET_NO_NORMALS_RE.search(text)
    np.testing.assert_array_equal(parsed_vertices, vertices)
    np.testing.assert_array_equal(parsed_faces, faces)
    np.testing.assert_array_equal(occt_vertices, vertices)
    np.testing.assert_array_equal(occt_faces, faces)


def test_streamed_ap242_reports_separate_write_and_read_stages(tmp_path, monkeypatch):
    vertices = np.asarray([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])
    faces = np.asarray([[0, 1, 2]], dtype=np.int64)
    monkeypatch.setattr(
        tessellated_step,
        "_ap242_template",
        lambda _output_dir: ("PREFIX\n", "MIDDLE\n", "SUFFIX\n", "1", "2", True),
    )
    monkeypatch.setattr(
        tessellated_step,
        "_read_tessellation",
        lambda _path, *, text=None: (vertices.copy(), faces.copy()),
    )

    report = tessellated_step._export_streamed_ap242(
        vertices, faces, tmp_path / "timings.step", 0.0
    )

    timings = report["stage_timings_seconds"]
    assert {
        "coordinate_serialization",
        "triangle_serialization",
        "step_file_read",
        "step_geometry_import",
    } <= timings.keys()
    assert timings["step_roundtrip_read"] == pytest.approx(
        timings["step_file_read"] + timings["step_geometry_import"]
    )
    assert (timings["coordinate_serialization"]
            + timings["triangle_serialization"] <= timings["step_file_write"])


def test_ap242_parser_preserves_coordinate_and_face_order(tmp_path: Path):
    vertices = np.asarray([
        [-12.25, 0.0, 1e-6], [0.0, 3.5, -4.25],
        [10.0, 1.0, 2.0], [0.5, -2.0, 7.75],
    ])
    faces = np.asarray([[2, 0, 3], [0, 1, 3]])
    path = tmp_path / "surface.step"
    export_tessellated_step(vertices, faces, path)

    parsed_vertices, parsed_faces = _parse_ap242_tessellation(
        path.read_text(encoding="ascii", errors="replace")
    )

    np.testing.assert_array_equal(parsed_vertices, vertices)
    np.testing.assert_array_equal(parsed_faces, faces)
    assert parsed_faces.dtype == np.int32


def test_step_face_index_dtype_keeps_large_mesh_indices_safe():
    assert _step_face_index_dtype(np.iinfo(np.int32).max) is np.int32
    assert _step_face_index_dtype(np.iinfo(np.int32).max + 1) is np.int64


def test_ap242_parser_reads_surface_without_optional_normals():
    text = """ISO-10303-21;
DATA;
#15 = TRIANGULATED_SURFACE_SET('',#16,0,(),(),(
    (1,2,3)
    ,(1,3,4)));
#16 = COORDINATES_LIST('',4,((0.,0.,0.),(2.,0.,0.),(2.,1.,0.25),(0.,1.,0.)));
#23 = TESSELLATED_SHAPE_REPRESENTATION('',(#15),#24);
ENDSEC;
END-ISO-10303-21;
"""
    with patch.object(tessellated_step, "_TRIANGULATED_SURFACE_SET_RE", None):
        vertices, faces = _parse_ap242_tessellation(text)

    np.testing.assert_array_equal(
        vertices,
        [[0.0, 0.0, 0.0], [2.0, 0.0, 0.0], [2.0, 1.0, 0.25], [0.0, 1.0, 0.0]],
    )
    np.testing.assert_array_equal(faces, [[0, 1, 2], [0, 2, 3]])


def test_ap242_parser_fast_path_does_not_use_full_entity_regexes(monkeypatch):
    text = """ISO-10303-21;
DATA;
#15 = TRIANGULATED_SURFACE_SET('',#16,0,(),(),(
    (1,2,3)
    ,(1,3,4)));
#16 = COORDINATES_LIST('',4,((0.,0.,0.),(2.,0.,0.),(2.,1.,0.25),(0.,1.,0.)));
#23 = TESSELLATED_SHAPE_REPRESENTATION('',(#15),#24);
ENDSEC;
END-ISO-10303-21;
"""
    monkeypatch.setattr(tessellated_step, "_COORDINATES_LIST_RE", None)
    monkeypatch.setattr(tessellated_step, "_TRIANGULATED_SURFACE_SET_RE", None)
    monkeypatch.setattr(tessellated_step, "_TRIANGULATED_SURFACE_SET_NO_NORMALS_RE", None)

    vertices, faces = _parse_ap242_tessellation(text)

    np.testing.assert_array_equal(
        vertices,
        [[0.0, 0.0, 0.0], [2.0, 0.0, 0.0], [2.0, 1.0, 0.25], [0.0, 1.0, 0.0]],
    )
    np.testing.assert_array_equal(faces, [[0, 1, 2], [0, 2, 3]])


def test_reader_falls_back_to_occt_for_other_step_layouts(tmp_path: Path):
    path = tmp_path / "other-layout.step"
    path.write_text("ISO-10303-21;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n")
    expected_vertices = np.asarray([[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])
    expected_faces = np.asarray([[0, 1, 2]], dtype=np.int64)

    with patch(
        "scan2cad_recovery.tessellated_step._parse_ap242_tessellation",
        side_effect=TessellatedStepError("unsupported layout"),
    ), patch(
        "scan2cad_recovery.tessellated_step._read_tessellation_with_ocp",
        return_value=(expected_vertices, expected_faces),
    ) as occt_reader:
        vertices, faces = _read_tessellation(path)

    occt_reader.assert_called_once_with(path)
    np.testing.assert_array_equal(vertices, expected_vertices)
    np.testing.assert_array_equal(faces, expected_faces)


def test_existing_tessellated_step_can_be_revalidated_against_candidate_mesh(tmp_path: Path):
    vertices = np.asarray([
        [0.0, 0.0, 0.0], [2.0, 0.0, 0.0],
        [2.0, 1.0, 0.25], [0.0, 1.0, 0.0],
    ])
    faces = np.asarray([[0, 1, 2], [0, 2, 3]])
    path = tmp_path / "surface.step"
    export_tessellated_step(vertices, faces, path)

    report = validate_tessellated_step(path, vertices, faces)

    assert report["matches"] is True
    assert report["representation"] == "TESSELLATED_AP242"
    assert report["solid_count"] == 0


def test_validation_uses_linear_face_check_before_canonical_sort(tmp_path: Path):
    vertices = np.asarray([
        [0.0, 0.0, 0.0], [2.0, 0.0, 0.0],
        [2.0, 1.0, 0.25], [0.0, 1.0, 0.0],
    ])
    faces = np.asarray([[0, 1, 2], [0, 2, 3]])
    path = tmp_path / "surface.step"
    export_tessellated_step(vertices, faces, path)

    with patch(
        "scan2cad_recovery.tessellated_step._oriented_triangle_keys",
        side_effect=AssertionError("exact face order must avoid sorting"),
    ):
        report = validate_tessellated_step(path, vertices, faces)

    assert report["matches"] is True


def test_validation_keeps_canonical_fallback_for_reordered_faces(tmp_path: Path):
    vertices = np.asarray([
        [0.0, 0.0, 0.0], [2.0, 0.0, 0.0],
        [2.0, 1.0, 0.25], [0.0, 1.0, 0.0],
    ])
    faces = np.asarray([[0, 1, 2], [0, 2, 3]])
    path = tmp_path / "surface.step"
    export_tessellated_step(vertices, faces, path)
    rotated = faces[:, [1, 2, 0]]

    with patch(
        "scan2cad_recovery.tessellated_step._read_tessellation",
        return_value=(vertices, rotated),
    ):
        report = validate_tessellated_step(path, vertices, faces)

    assert report["matches"] is True


def test_existing_tessellated_step_rejects_candidate_mesh_mismatch(tmp_path: Path):
    vertices = np.asarray([
        [0.0, 0.0, 0.0], [2.0, 0.0, 0.0],
        [2.0, 1.0, 0.25], [0.0, 1.0, 0.0],
    ])
    faces = np.asarray([[0, 1, 2], [0, 2, 3]])
    path = tmp_path / "surface.step"
    export_tessellated_step(vertices, faces, path)
    changed_vertices = vertices.copy()
    changed_vertices[0, 2] = 0.5

    with pytest.raises(TessellatedStepError, match="TESSELLATED_STEP_VERTEX_MISMATCH"):
        validate_tessellated_step(path, changed_vertices, faces)


@pytest.mark.parametrize(
    ("vertices", "faces"),
    [
        (np.asarray([[0.0, 0.0, 0.0]]), np.asarray([[0, 0, 1]])),
        (np.asarray([[0.0, 0.0, np.nan], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]]),
         np.asarray([[0, 1, 2]])),
    ],
)
def test_tessellated_step_rejects_invalid_mesh(tmp_path: Path, vertices, faces):
    with pytest.raises(TessellatedStepError):
        export_tessellated_step(vertices, faces, tmp_path / "invalid.step")

    assert not (tmp_path / "invalid.step").exists()
