from types import SimpleNamespace
import struct
import sys
import tracemalloc
import types

import numpy as np

import pytest

from scan2cad_recovery import importers
from scan2cad_recovery.importers import (
    MAX_BYTES,
    ScanError,
    load_scan,
    scan_intake_metadata,
    stage_scan_file,
)

pytestmark = pytest.mark.unit


def test_load_raw_xyz_asc_preserves_metric_coordinates(tmp_path):
    source = tmp_path / "capture.asc"
    source.write_text("0 0 0\n15.993 0 0\n0 2.5 4\n", encoding="ascii")

    points = load_scan(source, "asc")

    np.testing.assert_array_equal(
        points,
        np.array([[0.0, 0.0, 0.0], [15.993, 0.0, 0.0], [0.0, 2.5, 4.0]]),
    )


@pytest.mark.parametrize(
    "contents",
    [
        "0 0 0\n1 1\n0 0 1\n",
        "0 0 0\nnan 0 1\n0 0 1\n",
        "0 0 0\n1 1 1 extra\n0 0 1\n",
        "0 0 0\n1 1 1\n",
    ],
)
def test_load_raw_xyz_asc_rejects_malformed_or_short_cloud(tmp_path, contents):
    source = tmp_path / "invalid.asc"
    source.write_text(contents, encoding="ascii")

    with pytest.raises(ScanError, match="INVALID_POINT_CLOUD"):
        load_scan(source, "asc")


def test_load_raw_xyz_asc_enforces_point_count_limit(tmp_path, monkeypatch):
    monkeypatch.setattr(importers, "MAX_POINTS", 3)
    source = tmp_path / "oversized.asc"
    source.write_text("0 0 0\n1 0 0\n0 1 0\n0 0 1\n", encoding="ascii")

    with pytest.raises(ScanError, match="INVALID_POINT_CLOUD"):
        load_scan(source, "asc")


def test_oversized_scan_is_rejected_from_metadata_before_copying(tmp_path):
    class OversizedFile:
        def is_file(self):
            return True

        def is_symlink(self):
            return False

        def stat(self):
            return SimpleNamespace(st_size=MAX_BYTES + 1)

        def open(self, *_args, **_kwargs):
            raise AssertionError("oversized input must not be read")

    destination = tmp_path / "staged-scan.ply"
    with pytest.raises(ScanError, match="FILE_SIZE_LIMIT"):
        stage_scan_file(OversizedFile(), destination)

    assert not destination.exists()


def test_direct_ply_reader_enforces_input_file_size_limit(tmp_path, monkeypatch):
    source = tmp_path / "small.ply"
    source.write_text(
        "ply\nformat ascii 1.0\nelement vertex 3\n"
        "property float x\nproperty float y\nproperty float z\nend_header\n"
        "0 0 0\n1 0 0\n0 1 0\n",
        encoding="ascii",
    )
    monkeypatch.setattr(importers, "MAX_BYTES", source.stat().st_size - 1)

    with pytest.raises(ScanError, match="FILE_SIZE_LIMIT"):
        importers.read_ply(source)


def test_ply_intake_metadata_reports_source_points_and_unknown_units(tmp_path):
    source = tmp_path / "points.ply"
    raw = (
        b"ply\nformat ascii 1.0\nelement vertex 3\n"
        b"property float x\nproperty float y\nproperty float z\n"
        b"element face 1\nproperty list uchar int vertex_indices\nend_header\n"
        b"0 0 0\n1 0 0\n0 1 0\n3 0 1 2\n"
    )
    source.write_bytes(raw)

    intake = scan_intake_metadata(source, "ply", point_count=3)

    assert intake["file_type"] == "PLY"
    assert intake["file_size_bytes"] == len(raw)
    assert intake["point_count"] == 3
    assert intake["source_vertex_count"] == 3
    assert intake["triangle_count"] == 1
    assert intake["units"] == "UNKNOWN"
    assert "UNITS_NOT_DECLARED_OR_AMBIGUOUS" in intake["warnings"]


def test_ply_intake_metadata_does_not_report_oversized_declared_vertex_count(
    tmp_path, monkeypatch
):
    source = tmp_path / "oversized-vertices.ply"
    source.write_text(
        "ply\nformat ascii 1.0\nelement vertex 4\n"
        "property float x\nproperty float y\nproperty float z\nend_header\n",
        encoding="ascii",
    )
    monkeypatch.setattr(importers, "MAX_POINTS", 3)

    intake = scan_intake_metadata(source, "ply")

    assert intake["source_vertex_count"] is None
    assert intake["point_count"] is None


def test_ply_intake_metadata_does_not_report_oversized_declared_face_count(
    tmp_path, monkeypatch
):
    source = tmp_path / "oversized-faces.ply"
    source.write_text(
        "ply\nformat ascii 1.0\nelement vertex 3\n"
        "property float x\nproperty float y\nproperty float z\n"
        "element face 2\nproperty list uchar int vertex_indices\nend_header\n"
        "0 0 0\n1 0 0\n0 1 0\n3 0 1 2\n3 0 1 2\n",
        encoding="ascii",
    )
    monkeypatch.setattr(importers, "MAX_TRIANGLES", 1)

    intake = scan_intake_metadata(source, "ply")

    assert intake["source_vertex_count"] == 3
    assert intake["triangle_count"] is None


def test_obj_intake_metadata_triangulates_polygon_and_labels_sample_count(tmp_path):
    source = tmp_path / "quad.obj"
    raw = b"v 0 0 0\nv 1 0 0\nv 1 1 0\nv 0 1 0\nf 1 2 3 4\n"
    source.write_bytes(raw)

    intake = scan_intake_metadata(source, "obj", point_count=32)

    assert intake["point_count"] == 32
    assert intake["point_count_basis"] == "AREA_WEIGHTED_SURFACE_SAMPLES"
    assert intake["source_vertex_count"] == 4
    assert intake["triangle_count"] == 2


def test_binary_stl_intake_metadata_reads_declared_triangle_count(tmp_path):
    source = tmp_path / "one-triangle.stl"
    triangle = struct.pack("<12fH", 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0)
    raw = b"binary STL".ljust(80, b" ") + struct.pack("<I", 1) + triangle
    source.write_bytes(raw)

    intake = scan_intake_metadata(source, "stl", point_count=64)

    assert intake["file_type"] == "STL"
    assert intake["file_size_bytes"] == len(raw)
    assert intake["point_count"] == 64
    assert intake["triangle_count"] == 1
    assert intake["units"] == "UNKNOWN"


def test_obj_import_skips_external_material_and_texture_resolver(tmp_path, monkeypatch):
    source = tmp_path / "triangle.obj"
    source.write_text(
        "mtllib ../../outside.mtl\nv 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n",
        encoding="ascii",
    )

    class FakeTrimesh:
        vertices = np.asarray([[0, 0, 0], [1, 0, 0], [0, 1, 0]])
        faces = np.asarray([[0, 1, 2]])
        triangles = np.asarray([[[0, 0, 0], [1, 0, 0], [0, 1, 0]]], dtype=float)
        area_faces = np.asarray([0.5])

    call = {}

    def load_obj(path, **kwargs):
        call["path"] = path
        call["kwargs"] = kwargs
        return FakeTrimesh()

    fake_trimesh = types.ModuleType("trimesh")
    fake_trimesh.load = load_obj
    fake_trimesh.Trimesh = FakeTrimesh
    monkeypatch.setitem(sys.modules, "trimesh", fake_trimesh)
    load_scan(source, "obj")

    assert call["path"] == source
    assert call["kwargs"].get("skip_materials") is True


@pytest.mark.parametrize(
    ("raw", "max_points", "max_triangles", "error"),
    [
        (
            "v 0 0 0\nv 1 0 0\nv 0 1 0\nv 0 0 1\n",
            3,
            10,
            "POINT_COUNT_LIMIT",
        ),
        (
            "v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\nf 1 2 3\n",
            10,
            1,
            "TRIANGLE_COUNT_LIMIT",
        ),
    ],
)
def test_obj_preflight_rejects_count_limits_before_geometry_parser(
    tmp_path, monkeypatch, raw, max_points, max_triangles, error
):
    source = tmp_path / "oversized.obj"
    source.write_text(raw, encoding="ascii")
    monkeypatch.setattr(importers, "MAX_POINTS", max_points)
    monkeypatch.setattr(importers, "MAX_TRIANGLES", max_triangles)

    def parser_must_not_run(*_args, **_kwargs):
        pytest.fail("geometry parser must not run before source count limits pass")

    monkeypatch.setitem(
        sys.modules, "trimesh", SimpleNamespace(load=parser_must_not_run)
    )
    with pytest.raises(ScanError, match=error):
        load_scan(source, "obj")


@pytest.mark.parametrize("value", ["nan", "inf", "-inf"])
def test_obj_import_rejects_non_finite_vertex_coordinates(tmp_path, value):
    source = tmp_path / "non-finite.obj"
    source.write_text(
        f"v {value} 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n",
        encoding="ascii",
    )

    with pytest.raises(ScanError):
        load_scan(source, "obj")


def test_obj_import_rejects_non_finite_vertices_before_triangle_math(
    tmp_path, monkeypatch
):
    source = tmp_path / "non-finite.obj"
    source.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n", encoding="ascii")

    class Mesh:
        vertices = np.asarray([[np.inf, 0, 0], [1, 0, 0], [0, 1, 0]])
        faces = np.asarray([[0, 1, 2]])

        @property
        def triangles(self):
            pytest.fail("triangle math must not run before vertex validation")

        @property
        def area_faces(self):
            pytest.fail("area math must not run before vertex validation")

    monkeypatch.setitem(
        sys.modules,
        "trimesh",
        SimpleNamespace(load=lambda *_args, **_kwargs: Mesh(), Trimesh=Mesh),
    )

    with pytest.raises(ScanError, match="INVALID_VERTEX"):
        load_scan(source, "obj")


def test_obj_import_rejects_out_of_range_vertices_before_triangle_math(
    tmp_path, monkeypatch
):
    source = tmp_path / "out-of-range.obj"
    source.write_text("v 0 0 0\nv 1 0 0\nv 0 1 0\nf 1 2 3\n", encoding="ascii")

    class Mesh:
        vertices = np.asarray([[1e8, 0, 0], [1, 0, 0], [0, 1, 0]])
        faces = np.asarray([[0, 1, 2]])

        @property
        def triangles(self):
            pytest.fail("coordinate range must be checked before triangle math")

        @property
        def area_faces(self):
            pytest.fail("coordinate range must be checked before area math")

    monkeypatch.setitem(
        sys.modules,
        "trimesh",
        SimpleNamespace(load=lambda *_args, **_kwargs: Mesh(), Trimesh=Mesh),
    )

    with pytest.raises(ScanError, match="COORDINATE_RANGE_LIMIT"):
        load_scan(source, "obj")


@pytest.mark.parametrize("value", ["nan", "inf", "-inf"])
def test_ascii_ply_rejects_non_finite_vertex_coordinates(tmp_path, value):
    source = tmp_path / "non-finite.ply"
    source.write_text(
        "ply\nformat ascii 1.0\nelement vertex 3\n"
        "property float x\nproperty float y\nproperty float z\n"
        "end_header\n"
        f"{value} 0 0\n1 0 0\n0 1 0\n",
        encoding="ascii",
    )

    with pytest.raises(ScanError, match="INVALID_VERTEX"):
        load_scan(source, "ply")


@pytest.mark.parametrize("binary", [False, True])
def test_ply_rejects_out_of_range_face_indices(tmp_path, binary):
    source = tmp_path / (
        "invalid-indices-binary.ply" if binary else "invalid-indices-ascii.ply"
    )
    format_line = (
        b"format binary_little_endian 1.0\n" if binary else b"format ascii 1.0\n"
    )
    header = (
        b"ply\n" + format_line + b"element vertex 3\n"
        b"property float x\nproperty float y\nproperty float z\n"
        b"element face 1\nproperty list uchar int vertex_indices\nend_header\n"
    )
    if binary:
        body = struct.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0)
        body += b"\x03" + struct.pack("<3i", 0, 1, 3)
    else:
        body = b"0 0 0\n1 0 0\n0 1 0\n3 0 1 3\n"
    source.write_bytes(header + body)

    with pytest.raises(ScanError, match="INVALID_PLY_FACE_INDEX"):
        load_scan(source, "ply")


def test_binary_ply_rejects_truncated_vertex_records(tmp_path):
    source = tmp_path / "truncated-vertices.ply"
    header = (
        b"ply\nformat binary_little_endian 1.0\nelement vertex 3\n"
        b"property float x\nproperty float y\nproperty float z\nend_header\n"
    )
    source.write_bytes(header + struct.pack("<8f", 0, 0, 0, 1, 0, 0, 0, 1))

    with pytest.raises(ScanError, match="INVALID_VERTEX"):
        load_scan(source, "ply")


def test_ascii_ply_rejects_truncated_face_index_list(tmp_path):
    source = tmp_path / "truncated-face.ply"
    source.write_text(
        "ply\nformat ascii 1.0\nelement vertex 3\n"
        "property float x\nproperty float y\nproperty float z\n"
        "element face 1\nproperty list uchar int vertex_indices\nend_header\n"
        "0 0 0\n1 0 0\n0 1 0\n3 0 1\n",
        encoding="ascii",
    )

    with pytest.raises(ScanError, match="INVALID_PLY_RECORD"):
        load_scan(source, "ply")


def test_binary_ply_rejects_oversized_polygon_before_reading_indices(tmp_path):
    source = tmp_path / "oversized-polygon.ply"
    header = (
        b"ply\nformat binary_little_endian 1.0\nelement vertex 3\n"
        b"property float x\nproperty float y\nproperty float z\n"
        b"element face 1\nproperty list uint int vertex_indices\nend_header\n"
    )
    vertices = struct.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0)
    source.write_bytes(
        header + vertices + struct.pack("<I", importers.MAX_TRIANGLES * 3)
    )

    tracemalloc.start()
    try:
        with pytest.raises(ScanError, match="UNSUPPORTED_PLY_POLYGON"):
            load_scan(source, "ply")
        _, peak_bytes = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak_bytes < 1024 * 1024


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_binary_ply_rejects_non_finite_vertex_coordinates(tmp_path, value):
    source = tmp_path / "non-finite-binary.ply"
    header = (
        b"ply\nformat binary_little_endian 1.0\nelement vertex 3\n"
        b"property float x\nproperty float y\nproperty float z\nend_header\n"
    )
    source.write_bytes(header + struct.pack("<9f", value, 0, 0, 1, 0, 0, 0, 1, 0))

    with pytest.raises(ScanError, match="INVALID_VERTEX"):
        load_scan(source, "ply")


@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_binary_stl_rejects_non_finite_vertex_coordinates(tmp_path, value):
    source = tmp_path / "non-finite.stl"
    triangle = struct.pack("<12fH", 0, 0, 1, value, 0, 0, 1, 0, 0, 0, 1, 0, 0)
    source.write_bytes(b"binary STL".ljust(80, b" ") + struct.pack("<I", 1) + triangle)

    with pytest.raises(ScanError, match="INVALID_TRIANGLES"):
        load_scan(source, "stl")


def test_ascii_stl_rejects_non_finite_vertex_before_mesh_parser(tmp_path, monkeypatch):
    source = tmp_path / "non-finite.stl"
    source.write_text(
        "solid mesh\nfacet normal 0 0 1\nouter loop\n"
        "vertex inf 0 0\nvertex 1 0 0\nvertex 0 1 0\n"
        "endloop\nendfacet\nendsolid mesh\n",
        encoding="ascii",
    )

    def parser_must_not_run(*_args, **_kwargs):
        pytest.fail("non-finite STL must be rejected before mesh normal calculation")

    monkeypatch.setitem(
        sys.modules,
        "trimesh",
        SimpleNamespace(load=parser_must_not_run, Trimesh=object),
    )
    with pytest.raises(ScanError, match="INVALID_VERTEX"):
        load_scan(source, "stl")


@pytest.mark.parametrize("value", ["nan", "inf", "-inf"])
def test_ascii_stl_rejects_non_finite_vertex_coordinates(tmp_path, value):
    source = tmp_path / "non-finite-ascii.stl"
    source.write_text(
        "solid mesh\nfacet normal 0 0 1\nouter loop\n"
        f"vertex {value} 0 0\nvertex 1 0 0\nvertex 0 1 0\n"
        "endloop\nendfacet\nendsolid mesh\n",
        encoding="ascii",
    )

    with pytest.raises(ScanError):
        load_scan(source, "stl")
