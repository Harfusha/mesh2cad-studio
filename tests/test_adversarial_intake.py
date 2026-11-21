"""Unit tests for adversarial PLY and STL intake scenarios (§13, S2C-015-017)."""
from __future__ import annotations

import os
from pathlib import Path
import struct
import pytest

from scan2cad_recovery import importers
from scan2cad_recovery.importers import ScanError, load_scan, read_ply, stage_scan_file

pytestmark = pytest.mark.unit


def test_binary_ply_rejects_oversized_declared_payload_before_read_allocation(tmp_path, monkeypatch):
    properties = ["property double x", "property double y", "property double z"]
    properties.extend(f"property double p{index}" for index in range(92))
    header = (
        "ply\nformat binary_little_endian 1.0\nelement vertex 500000\n"
        + "\n".join(properties)
        + "\nend_header\n"
    ).encode("ascii")
    source = tmp_path / "truncated-wide-vertices.ply"
    source.write_bytes(header + bytes(600_000 - len(header)))
    real_open = Path.open

    class ReadGuard:
        def __init__(self, stream):
            self.stream = stream

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            self.stream.close()

        def __getattr__(self, name):
            return getattr(self.stream, name)

        def read(self, size=-1):
            if size > source.stat().st_size:
                raise AssertionError("reader requested more bytes than the whole input file")
            return self.stream.read(size)

    def guarded_open(path, *args, **kwargs):
        stream = real_open(path, *args, **kwargs)
        return ReadGuard(stream) if path == source else stream

    monkeypatch.setattr(Path, "open", guarded_open)

    with pytest.raises(ScanError, match="INVALID_VERTEX"):
        read_ply(source)


def test_stl_non_finite_normal_rejected(tmp_path: Path):
    """Binary STL with NaN or Inf normal components is rejected with INVALID_NORMALS."""
    source = tmp_path / "nan_normal.stl"
    # Header: 80 bytes padding + 4 bytes triangle count (1)
    # Triangle: 3 normal floats (NaN, 0, 0), 9 vertex floats ((0,0,0), (1,0,0), (0,1,0)), 2 attribute bytes
    triangle = struct.pack(
        "<12fH",
        float("nan"), 0.0, 0.0,
        0.0, 0.0, 0.0,
        1.0, 0.0, 0.0,
        0.0, 1.0, 0.0,
        0,
    )
    source.write_bytes(b"STL_HEADER".ljust(80, b"\x00") + struct.pack("<I", 1) + triangle)

    with pytest.raises(ScanError, match="INVALID_NORMALS"):
        load_scan(source, "stl")


def test_stl_inconsistent_inverted_normal_rejected(tmp_path: Path):
    """Binary STL with normal pointing strictly antiparallel to vertex winding is rejected."""
    source = tmp_path / "inverted_normal.stl"
    # Vertex winding (0,0,0) -> (1,0,0) -> (0,1,0) produces upward normal (0, 0, +1).
    # Provide stored normal (0, 0, -1) which is strictly opposite.
    triangle = struct.pack(
        "<12fH",
        0.0, 0.0, -1.0,
        0.0, 0.0, 0.0,
        1.0, 0.0, 0.0,
        0.0, 1.0, 0.0,
        0,
    )
    source.write_bytes(b"STL_HEADER".ljust(80, b"\x00") + struct.pack("<I", 1) + triangle)

    with pytest.raises(ScanError, match="INCONSISTENT_NORMALS"):
        load_scan(source, "stl")


def test_ply_non_finite_normal_rejected(tmp_path: Path):
    """Binary PLY with non-finite normal property is rejected with INVALID_NORMALS."""
    source = tmp_path / "nan_normal.ply"
    header = (
        b"ply\n"
        b"format binary_little_endian 1.0\n"
        b"element vertex 3\n"
        b"property float x\n"
        b"property float y\n"
        b"property float z\n"
        b"property float nx\n"
        b"property float ny\n"
        b"property float nz\n"
        b"end_header\n"
    )
    # 3 vertices, each: x, y, z, nx, ny, nz (first vertex has NaN normal)
    v1 = struct.pack("<6f", 0.0, 0.0, 0.0, float("nan"), 0.0, 1.0)
    v2 = struct.pack("<6f", 1.0, 0.0, 0.0, 0.0, 0.0, 1.0)
    v3 = struct.pack("<6f", 0.0, 1.0, 0.0, 0.0, 0.0, 1.0)
    source.write_bytes(header + v1 + v2 + v3)

    with pytest.raises(ScanError, match="INVALID_NORMALS"):
        read_ply(source)


def test_zip_bomb_disguised_as_ply_rejected(tmp_path: Path):
    """A ZIP bomb or archive disguised as .ply is immediately rejected at intake."""
    source = tmp_path / "zip_bomb.ply"
    # ZIP magic bytes PK\x03\x04 followed by compressed bomb structure
    source.write_bytes(b"PK\x03\x04" + b"\x00" * 1024)

    with pytest.raises(ScanError, match="NOT_PLY"):
        load_scan(source, "ply")


def test_ply_element_count_exceeding_file_size_rejected(tmp_path: Path):
    """A PLY file claiming millions of points within a few bytes is rejected."""
    source = tmp_path / "count_bomb.ply"
    header = (
        b"ply\n"
        b"format binary_little_endian 1.0\n"
        b"element vertex 400000\n"
        b"property float x\n"
        b"property float y\n"
        b"property float z\n"
        b"end_header\n"
    )
    # File size is ~100 bytes, but declares 400,000 vertices (which needs ~4.8MB)
    source.write_bytes(header)

    with pytest.raises(ScanError, match="PLY_ELEMENT_COUNT_LIMIT"):
        read_ply(source)


def test_ply_header_overflow_line_limit_rejected(tmp_path: Path):
    """A PLY file with an oversized header line (>1024 bytes) is rejected."""
    source = tmp_path / "long_header_line.ply"
    header = b"ply\nformat ascii 1.0\ncomment " + (b"A" * 2000) + b"\nend_header\n"
    source.write_bytes(header)

    with pytest.raises(ScanError, match="INVALID_PLY_HEADER"):
        read_ply(source)


def test_ply_header_overflow_lines_count_rejected(tmp_path: Path):
    """A PLY file with more than 100 header lines without end_header is rejected."""
    source = tmp_path / "endless_header.ply"
    lines = [b"ply\n", b"format ascii 1.0\n"]
    for i in range(120):
        lines.append(f"comment line {i}\n".encode("ascii"))
    source.write_bytes(b"".join(lines))

    with pytest.raises(ScanError, match="PLY_HEADER_TOO_LONG"):
        read_ply(source)


def test_symlink_import_path_rejected(tmp_path: Path):
    """A scan path that is a symbolic link is rejected before reading."""
    real_file = tmp_path / "real_scan.ply"
    real_file.write_bytes(
        b"ply\nformat ascii 1.0\nelement vertex 3\n"
        b"property float x\nproperty float y\nproperty float z\nend_header\n"
        b"0 0 0\n1 0 0\n0 1 0\n"
    )

    symlink_file = tmp_path / "symlink_scan.ply"
    try:
        os.symlink(real_file, symlink_file)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation not permitted in this environment")

    with pytest.raises(ScanError, match="INVALID_SCAN_FILE_OR_SIZE"):
        load_scan(symlink_file, "ply")

    target_staged = tmp_path / "staged.ply"
    with pytest.raises(ScanError, match="INVALID_SCAN_FILE_OR_SIZE"):
        stage_scan_file(symlink_file, target_staged)
