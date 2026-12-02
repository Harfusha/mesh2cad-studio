import numpy as np
import pytest
from pathlib import Path
from scan2cad_recovery.importers import write_binary_ply, read_ply, read_ply_with_metadata, ScanError
pytestmark = pytest.mark.unit


def test_double_precision_preserves_submillimeter_geometry(tmp_path: Path):
    # Base coordinates shifted by 1,000,000 mm (1 km offset, typical for large plant / CMM frame)
    large_origin = np.array([1_000_000.0, 500_000.0, -250_000.0])
    # Fine local features with 0.001 mm (1 micrometer) precision
    local_offsets = np.array([
        [0.0, 0.0, 0.0],
        [0.0125, 0.025, 0.0375],
        [10.123456, 20.654321, 30.987654],
        [-5.0005, 12.0002, -8.0001],
    ])
    points = large_origin + local_offsets

    # Float32 export: ULP at 1,000,000 is 2^-4 = 0.0625 mm, so sub-0.05 mm deltas lose precision
    f32_path = tmp_path / "f32.ply"
    write_binary_ply(f32_path, points, double_precision=False)
    f32_read = read_ply(f32_path)
    f32_error = np.max(np.abs(f32_read - points))
    assert f32_error > 0.001  # Verifies measurable float32 precision loss (> 1 micron)

    # Double precision export: error should be sub-nanometer (< 1e-6 mm)
    f64_path = tmp_path / "f64.ply"
    write_binary_ply(f64_path, points, double_precision=True)
    f64_read, meta = read_ply_with_metadata(f64_path)
    f64_error = np.max(np.abs(f64_read - points))
    assert f64_error < 1e-6  # Sub-micrometer metrology preserved
    assert any("coordinate_dtype=float64" in c for c in meta["comments"])


def test_origin_offset_comment_roundtrip(tmp_path: Path):
    points = np.array([
        [0.0, 0.0, 0.0],
        [10.0, 20.0, 30.0],
        [50.0, -10.0, 2.5],
    ], dtype=np.float64)
    origin_offset = np.array([1_000_000.0, 2_000_000.0, 500_000.0])

    path = tmp_path / "offset.ply"
    write_binary_ply(path, points, origin_offset=origin_offset, double_precision=True)

    # Read without apply_origin_offset
    read_local, meta = read_ply_with_metadata(path, apply_origin_offset=False)
    assert np.allclose(read_local, points, atol=1e-6)
    assert meta["origin_offset"] is not None
    assert np.allclose(meta["origin_offset"], origin_offset, atol=1e-6)

    # Read with apply_origin_offset
    read_world = read_ply(path, apply_origin_offset=True)
    expected_world = points + origin_offset
    assert np.allclose(read_world, expected_world, atol=1e-6)


@pytest.mark.parametrize("coordinate_type", [np.float32, np.float64])
def test_ply_export_finite_precision_bound_at_max_coordinate(tmp_path, coordinate_type):
    limits = np.finfo(coordinate_type)
    maximum = limits.max
    points = np.array([[maximum, 0, 0], [-maximum, 1, 0], [0, 0, 1]], dtype=coordinate_type)[::-1]
    path = tmp_path / "maximum.ply"

    with np.errstate(over="raise"):
        write_binary_ply(path, points, double_precision=coordinate_type is np.float64)

    actual, metadata = read_ply_with_metadata(path)
    np.testing.assert_array_equal(actual, points)
    precision_bound = next(
        float(comment.split("=", 1)[1])
        for comment in metadata["comments"]
        if comment.startswith("coordinate_precision_bound_mm=")
    )
    spacing = np.ldexp(1.0, limits.maxexp - limits.nmant - 1)
    assert precision_bound == pytest.approx(spacing * np.sqrt(3.0) / 2.0)


def test_ply_float32_export_rejects_coordinate_above_finite_range(tmp_path):
    above_maximum = np.nextafter(float(np.finfo(np.float32).max), np.inf)
    points = np.array([[above_maximum, 0, 0], [0, 1, 0], [0, 0, 1]])
    path = tmp_path / "overflow.ply"

    with pytest.raises(ScanError, match="PLY_FLOAT32_COORDINATE_OVERFLOW"):
        write_binary_ply(path, points)

    assert not path.exists()


def test_write_empty_binary_ply_has_no_vertex_bytes(tmp_path):
    path = tmp_path / "empty.ply"
    write_binary_ply(path, np.empty((0, 3), dtype=np.float64), double_precision=True)
    header, data = path.read_bytes().split(b"end_header\n", 1)
    assert b"element vertex 0\n" in header
    assert data == b""
