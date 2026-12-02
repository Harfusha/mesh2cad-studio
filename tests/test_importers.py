from types import SimpleNamespace
import inspect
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


def test_ply_intake_fast_counts_match_original_with_malformed_faces(tmp_path):
    code = inspect.getsource(importers._ply_intake_counts)
    marker = 'if len(list_properties) == 1:'
    assert code.count(marker) == 1
    namespace = dict(vars(importers))
    exec(
        compile(
            code.replace(marker, 'if False and len(list_properties) == 1:'),
            importers.__file__,
            "exec",
        ),
        namespace,
    )
    baseline = namespace["_ply_intake_counts"]
    source = tmp_path / "metadata.ply"
    rng = np.random.default_rng(20261202)
    types = [
        ("uchar", "B"),
        ("char", "b"),
        ("ushort", "H"),
        ("short", "h"),
        ("uint", "I"),
        ("int", "i"),
    ]
    for binary in (False, True):
        for count_name, count_fmt in types:
            for index_name, index_fmt in types:
                fmt = "binary_little_endian" if binary else "ascii"
                header = (
                    f"ply\nformat {fmt} 1.0\nelement vertex 3\nproperty float x\nproperty float y\nproperty float z\n"
                    f"element face 4\nproperty list {count_name} {index_name} vertex_indices\nend_header\n"
                ).encode()
                vertices = struct.pack("<9f", *([0] * 9)) if binary else b"0 0 0\n" * 3
                faces = (
                    struct.pack("<" + count_fmt + index_fmt * 3, 3, 0, 1, 2) * 4
                    if binary
                    else b"3 0 1 2\n" * 4
                )
                for variant in range(8):
                    payload = bytearray(faces)
                    if variant == 1:
                        payload = payload[: int(rng.integers(0, len(payload)))]
                    elif variant > 1:
                        pos = int(rng.integers(0, len(payload)))
                        payload[pos] = int(rng.integers(0, 256))
                    source.write_bytes(header + vertices + payload)
                    assert importers._ply_intake_counts(source) == baseline(source), (
                        binary,
                        count_name,
                        index_name,
                        variant,
                    )


def test_ply_metadata_face_scalars_match_original_on_mutations(tmp_path):
    code = inspect.getsource(importers._ply_intake_counts)
    marker = ('if len(list_properties) == 1:' if 'if len(list_properties) == 1:' in code
              else 'if len(face_element["properties"]) == 1:')
    assert code.count(marker) == 1
    namespace = dict(vars(importers))
    exec(compile(code.replace(marker, 'if False:', 1), importers.__file__, 'exec'), namespace)
    baseline = namespace['_ply_intake_counts']
    source = tmp_path / 'metadata.ply'
    rng = np.random.default_rng(20261202)
    for scalar_first in (True, False):
        scalars = b'property uchar red\nproperty float quality\n'
        indices = b'property list uchar int vertex_indices\n'
        props = scalars + indices if scalar_first else indices + scalars
        face = struct.pack('<BfBiii', 31, 0.5, 3, 0, 1, 2) if scalar_first else struct.pack('<BiiiBf', 3, 0, 1, 2, 31, 0.5)
        header = (b'ply\nformat binary_little_endian 1.0\nelement vertex 3\n'
                  b'property float x\nproperty float y\nproperty float z\nelement face 4\n' + props + b'end_header\n')
        data = header + struct.pack('<9f', *([0] * 9)) + face * 4
        for mutation in range(150):
            candidate = bytearray(data)
            if mutation == 1:
                candidate = candidate[: int(rng.integers(len(header) + 36, len(candidate)))]
            elif mutation > 1:
                candidate[int(rng.integers(len(header) + 36, len(candidate)))] = int(rng.integers(256))
            source.write_bytes(candidate)
            assert importers._ply_intake_counts(source) == baseline(source), (scalar_first, mutation)


def test_ply_metadata_face_scalars_fallback_preserves_polygons_and_truncation(tmp_path):
    source = tmp_path / 'metadata-boundary.ply'
    header = (b'ply\nformat binary_little_endian 1.0\nelement vertex 3\n'
              b'property float x\nproperty float y\nproperty float z\nelement face 65537\n'
              b'property list uchar int vertex_indices\nproperty uchar red\nend_header\n')
    vertices = struct.pack('<9f', *([0] * 9))
    triangle = struct.pack('<BiiiB', 3, 0, 1, 2, 10)
    quad = struct.pack('<BiiiiB', 4, 0, 1, 2, 0, 10)
    source.write_bytes(header + vertices + triangle * 65536 + quad)
    assert importers._ply_intake_counts(source) == (3, 65538)
    source.write_bytes(header + vertices + triangle * 65536 + triangle[:1])
    assert importers._ply_intake_counts(source) == (3, None)
    source.write_bytes(header + vertices + triangle * 65536 + triangle[:-1])
    assert importers._ply_intake_counts(source) == (3, None)
    metadata = scan_intake_metadata(source, 'ply')
    assert metadata['triangle_count'] is None
    assert metadata['triangle_count_status'] == 'UNAVAILABLE'


def test_binary_ply_fast_faces_match_original_parser_on_mutations(tmp_path):
    source_code = inspect.getsource(importers.read_ply_with_metadata)
    marker = 'and element["name"] == "face"'
    assert source_code.count(marker) == 1
    namespace = dict(vars(importers))
    exec(
        compile(
            source_code.replace(marker, "and False " + marker, 1),
            importers.__file__,
            "exec",
        ),
        namespace,
    )
    baseline = namespace["read_ply_with_metadata"]
    rng = np.random.default_rng(20261201)
    path = tmp_path / "mutated.ply"
    count_types = [
        ("uchar", "B"),
        ("char", "b"),
        ("ushort", "H"),
        ("short", "h"),
        ("uint", "I"),
        ("int", "i"),
    ]
    index_types = [
        ("uchar", "B"),
        ("char", "b"),
        ("ushort", "H"),
        ("short", "h"),
        ("uint", "I"),
        ("int", "i"),
    ]

    def read(function):
        try:
            points, metadata = function(path)
            return ("ok", points, metadata)
        except Exception as exc:
            return (type(exc).__name__, str(exc))

    for count_name, count_fmt in count_types:
        for index_name, index_fmt in index_types:
            header = (
                "ply\nformat binary_little_endian 1.0\n"
                "element vertex 4\nproperty float x\nproperty float y\nproperty float z\n"
                f"element face 4\nproperty list {count_name} {index_name} vertex_indices\nend_header\n"
            ).encode()
            vertices = struct.pack("<12f", 0, 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1)
            faces = struct.pack("<" + count_fmt + index_fmt * 3, 3, 0, 1, 2) * 4
            data = header + vertices + faces
            for mutation in range(16):
                candidate = bytearray(data)
                if mutation == 1:
                    candidate = candidate[
                        : int(rng.integers(len(header) + len(vertices), len(candidate)))
                    ]
                elif mutation > 1:
                    pos = int(rng.integers(len(header) + len(vertices), len(candidate)))
                    candidate[pos] = int(rng.integers(0, 256))
                path.write_bytes(candidate)
                expected, actual = (
                    read(baseline),
                    read(importers.read_ply_with_metadata),
                )
                assert expected[0] == actual[0], (
                    count_name,
                    index_name,
                    mutation,
                    expected,
                    actual,
                )
                if expected[0] == "ok":
                    np.testing.assert_array_equal(expected[1], actual[1])
                    assert expected[2] == actual[2]
                else:
                    assert expected[1] == actual[1], (
                        count_name,
                        index_name,
                        mutation,
                        expected,
                        actual,
                    )


@pytest.mark.parametrize("count_name,count_fmt,index_name,index_fmt", [
    ("uchar", "B", "int", "i"), ("short", "h", "ushort", "H"),
    ("uint", "I", "uint", "I"), ("int", "i", "char", "b"),
])
def test_binary_ply_face_scalar_properties_match_original_on_mutations(
    tmp_path, count_name, count_fmt, index_name, index_fmt,
):
    code = inspect.getsource(importers.read_ply_with_metadata)
    marker = 'and element["name"] == "face"'
    assert code.count(marker) == 1
    namespace = dict(vars(importers))
    exec(compile(code.replace(marker, 'and False ' + marker, 1), importers.__file__, 'exec'), namespace)
    baseline = namespace["read_ply_with_metadata"]
    source = tmp_path / "faces.ply"
    rng = np.random.default_rng(20261202)
    list_property = f"property list {count_name} {index_name} vertex_indices\n".encode()
    scalar_property = b"property uchar red\nproperty float quality\n"
    vertices = struct.pack("<9f", *([0] * 9))

    def outcome(reader):
        try:
            points, metadata = reader(source)
            return ("ok", points.tobytes(), metadata)
        except ScanError as exc:
            return ("error", str(exc))

    for scalar_first in (True, False):
        props = scalar_property + list_property if scalar_first else list_property + scalar_property
        face = (struct.pack("<Bf" + count_fmt + index_fmt * 3, 31, 0.5, 3, 0, 1, 2)
                if scalar_first else struct.pack("<" + count_fmt + index_fmt * 3 + "Bf", 3, 0, 1, 2, 31, 0.5))
        header = (b"ply\nformat binary_little_endian 1.0\nelement vertex 3\n"
                  b"property float x\nproperty float y\nproperty float z\nelement face 4\n" + props + b"end_header\n")
        data = header + vertices + face * 4
        for mutation in range(100):
            candidate = bytearray(data)
            if mutation == 1:
                candidate = candidate[: int(rng.integers(len(header) + len(vertices), len(candidate)))]
            elif mutation > 1:
                candidate[int(rng.integers(len(header) + len(vertices), len(candidate)))] = int(rng.integers(256))
            source.write_bytes(candidate)
            assert outcome(importers.read_ply_with_metadata) == outcome(baseline), (scalar_first, mutation)


@pytest.mark.parametrize("scalar", [False, True])
def test_binary_ply_batched_faces_preserve_error_order_and_chunk_boundaries(tmp_path, scalar):
    header = (
        b"ply\nformat binary_little_endian 1.0\n"
        b"element vertex 3\nproperty float x\nproperty float y\nproperty float z\n"
        b"element face 65537\nproperty list uchar int vertex_indices\n"
        + (b"property uchar red\n" if scalar else b"") + b"end_header\n"
    )
    vertices = struct.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0)
    extra = b"\x11" if scalar else b""
    face = struct.pack("<Biii", 3, 0, 1, 2) + extra
    source = tmp_path / "many.ply"
    source.write_bytes(header + vertices + face * 65537)
    points = importers.read_ply(source)
    np.testing.assert_array_equal(points, [[0, 0, 0], [1, 0, 0], [0, 1, 0]])

    invalid_index = struct.pack("<Biii", 3, 0, 1, 3) + extra
    invalid_count = struct.pack("<Biiii", 4, 0, 1, 2, 0) + extra
    source.write_bytes(header + vertices + face * 65535 + invalid_index + invalid_count)
    with pytest.raises(ScanError, match="INVALID_PLY_FACE_INDEX"):
        importers.read_ply(source)


def test_ascii_ply_fast_faces_match_original_parser_on_noncanonical_and_invalid_rows(
    tmp_path,
):
    code = inspect.getsource(importers.read_ply_with_metadata)
    marker = 'and element.get("name") == "face"'
    assert code.count(marker) == 1
    namespace = dict(vars(importers))
    exec(
        compile(
            code.replace(marker, "and False " + marker, 1), importers.__file__, "exec"
        ),
        namespace,
    )
    baseline = namespace["read_ply_with_metadata"]
    source = tmp_path / "ascii.ply"
    cases = [
        b"3 0 1 2\n3 2 1 0\n",
        b"+3 +0 1 2\n3 0 1 2\n",
        b"3 0 1 128\n3 0 1 2\n",
        b"3 0 1 -1\n3 0 1 2\n",
        b"3 0 1 3\n4 0 1 2 0\n",
        b"3 0 1 2\n3 0 1\n",
        b"3 0 1 2\n3 0 1 2\nextra",
    ]

    def read(function):
        try:
            points, metadata = function(source)
            return ("ok", points, metadata)
        except Exception as exc:
            return (type(exc).__name__, str(exc))

    for count_type in ("uchar", "char", "ushort", "short", "uint", "int"):
        for index_type in ("uchar", "char", "ushort", "short", "uint", "int"):
            header = (
                "ply\nformat ascii 1.0\nelement vertex 3\nproperty float x\nproperty float y\nproperty float z\n"
                f"element face 2\nproperty list {count_type} {index_type} vertex_indices\nend_header\n0 0 0\n1 0 0\n0 1 0\n"
            ).encode()
            for data in cases:
                source.write_bytes(header + data)
                expected, actual = (
                    read(baseline),
                    read(importers.read_ply_with_metadata),
                )
                assert actual[0] == expected[0]
                if expected[0] == "ok":
                    np.testing.assert_array_equal(actual[1], expected[1])
                    assert actual[2] == expected[2]
                else:
                    assert actual[1] == expected[1]


def test_ascii_ply_fast_vertices_match_scalar_parser(tmp_path):
    code = inspect.getsource(importers.read_ply_with_metadata)
    marker = 'and element.get("name") == "vertex"'
    assert code.count(marker) == 1
    namespace = dict(vars(importers))
    exec(
        compile(
            code.replace(marker, "and False " + marker, 1), importers.__file__, "exec"
        ),
        namespace,
    )
    baseline = namespace["read_ply_with_metadata"]
    source = tmp_path / "vertices.ply"
    rng = np.random.default_rng(20261201)
    values = rng.uniform(-1e10, 1e10, size=(4097, 4))
    rows = [
        " ".join(format(value, ".17g") for value in row).encode() + b"\n"
        for row in values
    ]
    header = (
        b"ply\nformat ascii 1.0\nelement vertex 4097\nproperty float z\n"
        b"property float intensity\nproperty float x\nproperty float y\nend_header\n"
    )

    def read(function):
        try:
            points, metadata = function(source)
            return ("ok", points, metadata)
        except Exception as exc:
            return (type(exc).__name__, str(exc))

    variants = [
        None,
        b"nan 0 0 0\n",
        b"1e100 0 0 0\n",
        b"0 nan 0 0\n",
        b"0 0 0\n",
        b"0 0 0 0 extra\n",
        b"0 0 0 \xff\n",
    ]
    for replacement in variants:
        current = rows.copy()
        if replacement is not None:
            current[4095] = replacement
        source.write_bytes(header + b"".join(current))
        expected, actual = read(baseline), read(importers.read_ply_with_metadata)
        assert actual[0] == expected[0]
        if expected[0] == "ok":
            np.testing.assert_array_equal(actual[1], expected[1])
            assert actual[2] == expected[2]
        else:
            assert actual[1] == expected[1]


def test_ascii_ply_fast_vertices_match_scalar_at_float32_midpoints(tmp_path):
    from decimal import Decimal, localcontext

    code = inspect.getsource(importers.read_ply_with_metadata)
    marker = 'and element.get("name") == "vertex"'
    assert code.count(marker) == 1
    namespace = dict(vars(importers))
    exec(
        compile(
            code.replace(marker, "and False " + marker, 1), importers.__file__, "exec"
        ),
        namespace,
    )
    baseline = namespace["read_ply_with_metadata"]
    rng = np.random.default_rng(20261201)
    bits = np.r_[
        np.array([1, 0x007FFFFF, 0x00800000, 0x3F800000, 0x7F7FFFFD], dtype=np.uint32),
        rng.integers(1, 0x7F7FFFFE, size=256, dtype=np.uint32),
    ]
    tokens = []
    with localcontext() as context:
        context.prec = 200
        for bit in bits:
            low = np.asarray(bit, dtype=np.uint32).view(np.float32).item()
            high = (
                np.asarray(bit + np.uint32(1), dtype=np.uint32).view(np.float32).item()
            )
            left, right = Decimal.from_float(low), Decimal.from_float(high)
            midpoint, epsilon = (left + right) / 2, (right - left) * Decimal("1e-30")
            for value in (midpoint - epsilon, midpoint, midpoint + epsilon):
                tokens.extend((str(value), str(-value)))
    header = (
        "ply\nformat ascii 1.0\n"
        f"element vertex {len(tokens)}\n"
        "property float x\nproperty float y\nproperty float z\nend_header\n"
    ).encode()
    source = tmp_path / "rounding.ply"
    source.write_bytes(header + "".join(f"{value} -0 1\n" for value in tokens).encode())
    expected, _ = baseline(source)
    actual, _ = importers.read_ply_with_metadata(source)
    np.testing.assert_array_equal(actual.view(np.uint64), expected.view(np.uint64))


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


def test_binary_ply_vertex_columns_keep_property_order_and_normal_validation(tmp_path):
    source = tmp_path / "ordered-vertices.ply"
    header = (
        b"ply\nformat binary_little_endian 1.0\nelement vertex 3\n"
        b"property float z\nproperty float nx\nproperty float x\n"
        b"property float ny\nproperty float y\nproperty float nz\nend_header\n"
    )
    rows = (2, 0, 10, 0, 20, 1, 3, 0, 11, 0, 21, 1, 4, 0, 12, 0, 22, 1)
    source.write_bytes(header + struct.pack("<18f", *rows))

    points = load_scan(source, "ply")
    np.testing.assert_array_equal(points, [[10, 20, 2], [11, 21, 3], [12, 22, 4]])
    source.write_bytes(header + struct.pack("<18f", *rows[:1], float("nan"), *rows[2:]))
    with pytest.raises(ScanError, match="INVALID_NORMALS"):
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


@pytest.mark.parametrize(
    ("normal_z", "height", "rejected"),
    [(1.0, 1.0, False), (-1.0, 1.0, True), (-1e-7, 1.0, False), (-1.0, 0.0, False)],
)
def test_binary_stl_normal_validation_with_mixed_faces(tmp_path, normal_z, height, rejected):
    source = tmp_path / "mixed.stl"
    good = struct.pack("<12fH", 0, 0, 1, 0, 0, 0, 1, 0, 0, 0, 1, 0, 0)
    face = struct.pack("<12fH", 0, 0, normal_z, 0, 0, 0, 1, 0, 0, 0, height, 0, 0)
    source.write_bytes(b"binary STL".ljust(80, b" ") + struct.pack("<I", 2) + good + face)
    if rejected:
        with pytest.raises(ScanError, match="INCONSISTENT_NORMALS"):
            load_scan(source, "stl")
    else:
        assert load_scan(source, "stl").shape == (35_000, 3)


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
