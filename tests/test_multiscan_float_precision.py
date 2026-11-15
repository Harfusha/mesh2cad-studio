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
