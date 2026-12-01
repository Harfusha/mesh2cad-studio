"""Tests for heatmap_generator (Pillar 28)."""
from __future__ import annotations

from pathlib import Path
import numpy as np
import pytest
import trimesh

from scan2cad_recovery.heatmap_generator import (
    HeatmapGenerator,
    _scalar_to_rgb,
    generate_deviation_heatmap,
)

pytestmark = pytest.mark.unit


def test_heatmap_colors_match_scalar_at_tolerance_and_color_boundaries(monkeypatch, tmp_path):
    import scipy.spatial

    tolerance = 0.05
    steps = tolerance + (1.0 - tolerance) * (1.0 - np.arange(221) / 220.0)
    values = np.concatenate(([0.0, tolerance, 1.0], steps,
                             np.nextafter(steps, -np.inf), np.nextafter(steps, np.inf)))

    class Tree:
        def __init__(self, _points):
            pass

        def query(self, _points, *, k):
            assert k == 1
            return values, np.zeros(len(values), dtype=np.int64)

    monkeypatch.setattr(scipy.spatial, 'cKDTree', Tree)
    points = np.zeros((len(values), 3))
    output = tmp_path / 'heatmap.ply'
    result = HeatmapGenerator(tolerance).generate_heatmap(points, points[:1], output)
    expected = np.asarray([_scalar_to_rgb(float(value), 0.0, float(values.max()), tolerance)
                           for value in values], dtype=np.uint8)
    np.testing.assert_array_equal(result['vertex_colors_rgb'], expected)
    records = output.read_text(encoding='utf-8').split('end_header\n', 1)[1].splitlines()
    assert [tuple(map(int, row.split()[3:])) for row in records] == [tuple(color) for color in expected]


@pytest.mark.parametrize('size', [1, 63, 64, 65])
def test_heatmap_color_dispatch_matches_scalar(monkeypatch, size):
    import scipy.spatial

    values = np.linspace(0.0, 0.3, size)

    class Tree:
        def __init__(self, _points):
            pass

        def query(self, _points, *, k):
            return values, np.zeros(size, dtype=np.int64)

    monkeypatch.setattr(scipy.spatial, 'cKDTree', Tree)
    result = HeatmapGenerator().generate_heatmap(np.zeros((size, 3)), np.zeros((1, 3)))
    expected = [_scalar_to_rgb(float(value), float(values.min()), float(values.max())) for value in values]
    np.testing.assert_array_equal(result['vertex_colors_rgb'], expected)


def test_heatmap_float32_mesh_distances_match_python_scalar(monkeypatch):
    from scan2cad_recovery import metrology_benchmark

    tolerance = 0.05
    steps = tolerance + (1.0 - tolerance) * (1.0 - np.arange(221) / 220.0)
    values = np.concatenate((steps.astype(np.float32), np.array([0, 1], dtype=np.float32)))
    monkeypatch.setattr(metrology_benchmark, 'compute_point_to_mesh_distance',
                        lambda _points, _mesh, batch_size: values)
    points = np.zeros((len(values), 3))
    result = HeatmapGenerator(tolerance).generate_heatmap(points, trimesh.creation.box())
    expected = [_scalar_to_rgb(float(value), float(values.min()), float(values.max()), tolerance) for value in values]
    np.testing.assert_array_equal(result['vertex_colors_rgb'], expected)


@pytest.mark.parametrize('dtype', [np.float32, np.float64])
def test_heatmap_colors_match_scalar_across_tolerances(monkeypatch, dtype):
    import scipy.spatial

    rng = np.random.default_rng(20261202)
    current = []

    class Tree:
        def __init__(self, _points):
            pass

        def query(self, _points, *, k):
            return current[0], np.zeros(len(current[0]), dtype=np.int64)

    monkeypatch.setattr(scipy.spatial, 'cKDTree', Tree)
    for exponent in range(-10, 7):
        tolerance = 10.0 ** exponent
        values = (rng.random(256) * tolerance * 3).astype(dtype)
        values[:3] = np.asarray([0, tolerance, tolerance * 3], dtype=dtype)
        current[:] = [values]
        result = HeatmapGenerator(tolerance).generate_heatmap(np.zeros((len(values), 3)), np.zeros((1, 3)))
        expected = [_scalar_to_rgb(float(value), float(values.min()), float(values.max()), tolerance) for value in values]
        np.testing.assert_array_equal(result['vertex_colors_rgb'], expected)


def test_heatmap_float32_tolerance_percentage_matches_color_classification(monkeypatch):
    import scipy.spatial

    value = np.float32(0.05)
    distances = np.resize(np.array([np.nextafter(value, np.float32(-np.inf)), value,
                                    np.nextafter(value, np.float32(np.inf))], dtype=np.float32), 90)

    class Tree:
        def __init__(self, _points):
            pass

        def query(self, _points, *, k):
            return distances, np.zeros(len(distances), dtype=np.int64)

    monkeypatch.setattr(scipy.spatial, 'cKDTree', Tree)
    result = HeatmapGenerator(0.05).generate_heatmap(np.zeros((90, 3)), np.zeros((1, 3)))
    expected = round(sum(float(value) <= 0.05 for value in distances) / len(distances) * 100, 2)
    assert result['in_tolerance_percentage'] == expected
    assert np.count_nonzero(result['vertex_colors_rgb'][:, 0] == 30) == 30


def test_heatmap_rms_is_finite_for_large_finite_distances():
    points = np.tile([1e153, 0.0, 0.0], (1000, 1))
    points[::2] = 0.0
    result = HeatmapGenerator().generate_heatmap(points, np.zeros((1, 3)))
    assert result['rms_deviation_mm'] == pytest.approx(1e153 / np.sqrt(2.0))
    assert np.isfinite(result['rms_deviation_mm'])


def test_heatmap_rms_falls_back_after_float32_square_overflow(monkeypatch):
    import scipy.spatial

    class Tree:
        def __init__(self, _points):
            pass

        def query(self, points, *, k):
            return np.full(len(points), 1e20, dtype=np.float32), np.zeros(len(points), dtype=np.int64)

    monkeypatch.setattr(scipy.spatial, 'cKDTree', Tree)
    result = HeatmapGenerator().generate_heatmap(np.zeros((90, 3)), np.zeros((1, 3)))
    assert result['rms_deviation_mm'] == pytest.approx(float(np.float32(1e20)))


def test_heatmap_tolerance_boundary_preserves_exact_distance_classification(monkeypatch):
    from scan2cad_recovery import metrology_benchmark

    tolerance = 0.004586047329545554
    distances = np.resize(np.array([np.nextafter(tolerance, -np.inf), tolerance,
                                    np.nextafter(tolerance, np.inf)]), 90)
    monkeypatch.setattr(metrology_benchmark, 'compute_point_to_mesh_distance',
                        lambda _points, _mesh, batch_size: distances)
    result = HeatmapGenerator(tolerance).generate_heatmap(np.zeros((90, 3)), trimesh.creation.box())
    assert result['in_tolerance_percentage'] == round(float(np.mean(distances <= tolerance) * 100), 2)
    np.testing.assert_array_equal(result['distances_mm_assumed'], distances)
    np.testing.assert_array_equal(result['vertex_colors_rgb'][:3, 0], [30, 30, 255])
def test_heatmap_mesh_distance_batches_match_single_batch(monkeypatch):
    from scan2cad_recovery import metrology_benchmark

    mesh = trimesh.creation.box()
    values = np.linspace(-0.9, 0.9, 1025)
    points = np.column_stack((values, values * 0.5, values * -0.25))
    compute = metrology_benchmark.compute_point_to_mesh_distance
    expected = compute(points, mesh, batch_size=8192)
    used = []

    def observe(pts, target, batch_size):
        used.append(batch_size)
        return compute(pts, target, batch_size=batch_size)

    monkeypatch.setattr(metrology_benchmark, 'compute_point_to_mesh_distance', observe)
    result = HeatmapGenerator().generate_heatmap(points, mesh)
    assert used == [512]
    np.testing.assert_array_equal(result['distances_mm_assumed'], expected)


@pytest.mark.parametrize('size', [1, 4096, 4097, 8192, 8193])
def test_heatmap_ply_rows_preserve_numpy_formatting_at_chunk_boundary(monkeypatch, tmp_path, size):
    import scipy.spatial

    class Tree:
        def __init__(self, _points):
            pass

        def query(self, points, *, k):
            return np.zeros(len(points)), np.zeros(len(points), dtype=np.int64)

    monkeypatch.setattr(scipy.spatial, 'cKDTree', Tree)
    values = np.array([-0.0, 0.0, 1.23445, np.nextafter(1.23445, np.inf), -1e100])
    points = np.resize(values, (size, 3))
    output = tmp_path / 'rows.ply'
    result = HeatmapGenerator().generate_heatmap(points, points[:1], output)
    colors = result['vertex_colors_rgb']
    expected = [f'{points[i, 0]:.4f} {points[i, 1]:.4f} {points[i, 2]:.4f} '
                f'{colors[i, 0]} {colors[i, 1]} {colors[i, 2]}' for i in range(len(points))]
    assert output.read_text(encoding='utf-8').split('end_header\n', 1)[1].splitlines() == expected


def test_heatmap_perfect_fit():
    # Scan points exactly on reference box
    box = trimesh.creation.box(extents=(20, 20, 20))
    pts = np.asarray(box.vertices, dtype=np.float64)

    res = generate_deviation_heatmap(pts, box, tolerance_band_mm=0.05)
    assert res["status"] == "HEATMAP_GENERATED"
    assert res["in_tolerance_percentage"] == 100.0
    assert res["rms_deviation_mm"] < 1e-4
    assert res["vertex_colors_rgb"].shape == (len(pts), 3)


def test_heatmap_uses_triangle_surface_instead_of_mesh_vertices():
    square = trimesh.Trimesh(
        vertices=[[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [1.0, 1.0, 0.0], [0.0, 1.0, 0.0]],
        faces=[[0, 1, 2], [0, 2, 3]],
        process=False,
    )

    result = HeatmapGenerator().generate_heatmap(np.array([[0.5, 0.5, 0.0]]), square)

    assert result["rms_deviation_mm"] == pytest.approx(0.0, abs=1e-9)
    assert result["distance_kind"] == "EXACT_POINT_TO_TRIANGLE_UNSIGNED"
    assert result["calibrated"] is False


def test_heatmap_with_offset_and_ply_export(tmp_path: Path):
    # Reference cylinder
    cyl = trimesh.creation.cylinder(radius=10.0, height=30.0)
    # Scan with +0.2mm offset (excess)
    pts = np.asarray(cyl.vertices, dtype=np.float64) * 1.02

    ply_out = tmp_path / "heatmap_test.ply"
    res = generate_deviation_heatmap(pts, cyl, output_ply_path=ply_out, tolerance_band_mm=0.05)
    assert res["max_deviation_mm"] > 0.05
    assert res["in_tolerance_percentage"] < 100.0
    assert ply_out.is_file()
    content = ply_out.read_text(encoding="utf-8")
    assert "property uchar red" in content
    assert "element vertex" in content
