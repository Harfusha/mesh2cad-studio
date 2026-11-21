import struct

import numpy as np
import pytest

from scan2cad_recovery import importers
from scan2cad_recovery.importers import ScanError, read_ply

pytestmark = pytest.mark.unit


def _header(fmt, face_property="property list uchar int vertex_indices"):
    return (
        f"ply\nformat {fmt} 1.0\n"
        "element vertex 3\n"
        "property double y\nproperty double x\nproperty double z\n"
        "element face 1\n"
        f"{face_property}\n"
        "end_header\n"
    ).encode("ascii")


def test_stage_scan_file_removes_partial_destination_after_streaming_limit(tmp_path, monkeypatch):
    source_path = tmp_path / "growing-input.ply"
    destination = tmp_path / "staged.ply"
    source_path.write_bytes(b"x" * (1024 * 1024 + 1))
    monkeypatch.setattr(importers, "MAX_BYTES", 1024 * 1024)

    class GrowingSource:
        def is_file(self):
            return True

        def is_symlink(self):
            return False

        def stat(self):
            # Simulates the source growing after the initial size check.
            return type("Stat", (), {"st_size": 1024 * 1024})()

        def open(self, mode):
            return source_path.open(mode)

    with pytest.raises(ScanError, match="FILE_SIZE_LIMIT"):
        importers.stage_scan_file(GrowingSource(), destination)

    assert not destination.exists()


def test_stage_scan_file_preserves_existing_destination(tmp_path):
    source = tmp_path / "input.ply"
    destination = tmp_path / "staged.ply"
    source.write_bytes(b"valid")
    destination.write_bytes(b"keep")

    with pytest.raises(FileExistsError):
        importers.stage_scan_file(source, destination)

    assert destination.read_bytes() == b"keep"


def test_ascii_ply_validates_triangle_indices_and_preserves_xyz_property_order(tmp_path):
    path = tmp_path / "triangle-ascii.ply"
    path.write_bytes(
        _header("ascii")
        + b"0 0 0\n0 1 0\n1 0 0\n3 0 1 2\n"
    )

    points = read_ply(path)

    np.testing.assert_array_equal(points, [[0, 0, 0], [1, 0, 0], [0, 1, 0]])


def test_binary_little_endian_ply_validates_complete_triangle_records(tmp_path):
    path = tmp_path / "triangle-binary.ply"
    body = b"".join(struct.pack("<ddd", *values) for values in (
        (0, 0, 0), (0, 1, 0), (1, 0, 0)
    )) + struct.pack("<Biii", 3, 0, 1, 2)
    path.write_bytes(_header("binary_little_endian") + body)

    points = read_ply(path)

    np.testing.assert_array_equal(points, [[0, 0, 0], [1, 0, 0], [0, 1, 0]])


@pytest.mark.parametrize(
    ("tail", "error"),
    [
        (b"3 0 1", "INVALID_PLY_RECORD"),
        (b"3 0 1 9\n", "INVALID_PLY_FACE_INDEX"),
        (b"4 0 1 2 2\n", "UNSUPPORTED_PLY_POLYGON"),
    ],
)
def test_ascii_ply_rejects_truncated_invalid_or_polygon_faces(tmp_path, tail, error):
    path = tmp_path / "invalid-face.ply"
    path.write_bytes(_header("ascii") + b"0 0 0\n0 1 0\n1 0 0\n" + tail)

    with pytest.raises(ScanError, match=error):
        read_ply(path)


def test_binary_ply_rejects_truncated_triangle_record(tmp_path):
    path = tmp_path / "truncated-face.ply"
    vertices = b"".join(struct.pack("<ddd", *values) for values in (
        (0, 0, 0), (0, 1, 0), (1, 0, 0)
    ))
    path.write_bytes(_header("binary_little_endian") + vertices + struct.pack("<Bii", 3, 0, 1))

    with pytest.raises(ScanError, match="INVALID_PLY_RECORD"):
        read_ply(path)


def test_ascii_ply_validates_face_element_before_vertices(tmp_path):
    header = (
        "ply\nformat ascii 1.0\n"
        "element face 1\nproperty list uchar int vertex_indices\n"
        "element vertex 3\nproperty double y\nproperty double x\nproperty double z\n"
        "end_header\n"
    ).encode("ascii")
    path = tmp_path / "face-first.ply"
    path.write_bytes(header + b"3 0 1 2\n0 0 0\n0 1 0\n1 0 0\n")

    points = read_ply(path)

    np.testing.assert_array_equal(points, [[0, 0, 0], [1, 0, 0], [0, 1, 0]])


def test_binary_ply_rejects_out_of_range_face_indices(tmp_path):
    path = tmp_path / "invalid-binary-index.ply"
    vertices = b"".join(struct.pack("<ddd", *values) for values in (
        (0, 0, 0), (0, 1, 0), (1, 0, 0)
    ))
    path.write_bytes(_header("binary_little_endian") + vertices + struct.pack("<Biii", 3, 0, 1, 3))

    with pytest.raises(ScanError, match="INVALID_PLY_FACE_INDEX"):
        read_ply(path)


@pytest.mark.parametrize("fmt", ["ascii", "binary_little_endian"])
def test_ply_rejects_ambiguous_face_index_properties(tmp_path, fmt):
    header = _header(fmt).replace(
        b"property list uchar int vertex_indices\n",
        b"property list uchar int vertex_indices\n"
        b"property list uchar int vertex_index\n",
        1,
    )
    vertices = ((0, 0, 0), (0, 1, 0), (1, 0, 0))
    if fmt == "ascii":
        body = b"0 0 0\n0 1 0\n1 0 0\n3 0 1 2 3 0 2 1\n"
    else:
        body = b"".join(struct.pack("<ddd", *values) for values in vertices)
        body += struct.pack("<BiiiBiii", 3, 0, 1, 2, 3, 0, 2, 1)
    path = tmp_path / f"ambiguous-face-{fmt}.ply"
    path.write_bytes(header + body)

    with pytest.raises(ScanError, match="INVALID_PLY_FACE_PROPERTY"):
        read_ply(path)


def test_ply_rejects_face_count_over_limit_before_reading_records(tmp_path, monkeypatch):
    monkeypatch.setattr(importers, "MAX_TRIANGLES", 1)
    path = tmp_path / "too-many-faces.ply"
    header = _header("ascii").replace(b"element face 1", b"element face 2", 1)
    path.write_bytes(header)

    with pytest.raises(ScanError, match="TRIANGLE_COUNT_LIMIT"):
        read_ply(path)


def test_binary_ply_rejects_negative_face_list_count(tmp_path):
    path = tmp_path / "negative-face-count.ply"
    vertices = b"".join(struct.pack("<ddd", *values) for values in (
        (0, 0, 0), (0, 1, 0), (1, 0, 0)
    ))
    header = _header(
        "binary_little_endian",
        face_property="property list char int vertex_indices",
    )
    path.write_bytes(header + vertices + struct.pack("<b", -1))

    with pytest.raises(ScanError, match="INVALID_PLY_LIST_COUNT"):
        read_ply(path)


def test_ply_vertex_count_mutation_corpus_fails_closed_with_bounded_work(tmp_path):
    body = b"0 0 0\n0 1 0\n1 0 0\n3 0 1 2\n"
    counts = [0, 1, 2, 4, -1, 3.5, 10**12]
    counts.extend(
        int(value)
        for value in np.random.default_rng(229).integers(4, 1_000_000_000, size=32)
    )
    path = tmp_path / "mutated-count.ply"
    template = _header("ascii")

    for count in counts:
        header = template.replace(
            b"element vertex 3", f"element vertex {count}".encode("ascii"), 1
        )
        path.write_bytes(header + body)
        with pytest.raises(ScanError):
            read_ply(path)


def test_malformed_ply_header_corpus_fails_closed(tmp_path):
    malformed_headers = [
        b"not-ply\nformat ascii 1.0\nend_header\n",
        b"ply\nformat binary_big_endian 1.0\nend_header\n",
        (
            b"ply\nformat ascii 1.0\nelement vertex 3\n"
            b"property float x\nproperty float x\nproperty float z\nend_header\n"
        ),
        b"ply\nformat ascii 1.0\n" + b"comment bounded-header-probe\n" * 100,
    ]
    path = tmp_path / "mutated-header.ply"

    for header in malformed_headers:
        path.write_bytes(header)
        with pytest.raises(ScanError):
            read_ply(path)
