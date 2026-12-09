from __future__ import annotations

import os
from pathlib import Path
import inspect
import numpy as np
import pytest
from scan2cad_recovery.pointcloud_octree import (
    OctreeError,
    PointCloudOctreeBuilder,
    adaptive_voxel_grid_filter,
)

pytestmark = pytest.mark.unit


def test_voxel_filter_does_not_merge_distinct_hash_collisions():
    far = np.array([193496.635, 738560.935, 0.0])
    points = np.array([[0.0, 0.0, 0.0], far, [0.0, 0.0, 0.0], far])
    result = adaptive_voxel_grid_filter(points, voxel_size_mm=0.01, target_max_points=3)
    assert len(result) == 2
    assert any(np.array_equal(point, points[0]) for point in result)
    assert any(np.array_equal(point, far) for point in result)


def test_voxel_filter_separates_interleaved_collision_bucket():
    base = np.array([19349663, 73856093, 0], dtype=np.float64)
    cells = np.stack([base * index * 0.01 + [0.005, 0.005, 0.0] for index in range(10)])
    points = np.repeat(cells, 4, axis=0)
    points = points[np.random.default_rng(42).permutation(len(points))]
    result = adaptive_voxel_grid_filter(points, voxel_size_mm=0.01, target_max_points=30)
    assert len(result) == len(cells)
    assert {tuple(row) for row in result} == {tuple(row) for row in cells}


def test_voxel_representatives_match_scalar_reference():
    import scan2cad_recovery.pointcloud_octree as octree

    code = inspect.getsource(octree.adaptive_voxel_grid_filter)
    start = code.index("    selected_indices = cell_starts.copy()")
    end = code.index("    decimated = sorted_pts[selected_indices]", start)
    scalar = '''    selected_indices = []
    for i, start in enumerate(cell_starts):
        end = cell_starts[i + 1] if i + 1 < len(cell_starts) else n_pts
        if end - start == 1:
            selected_indices.append(start)
        else:
            cell_pts = sorted_pts[start:end]
            centroid = cell_pts.mean(axis=0)
            dists = np.sum((cell_pts - centroid) ** 2, axis=1)
            selected_indices.append(start + int(np.argmin(dists)))
'''
    namespace = dict(vars(octree))
    exec(compile(code[:start] + scalar + code[end:], octree.__file__, "exec"), namespace)
    reference = namespace["adaptive_voxel_grid_filter"]
    rng = np.random.default_rng(20261202)
    for scale in (0.1, 1.0, 100.0):
        points = rng.uniform(-scale, scale, size=(5000, 3))
        points[:100] = points[100:200]
        expected = reference(points, voxel_size_mm=0.5, target_max_points=2500)
        actual = adaptive_voxel_grid_filter(points, voxel_size_mm=0.5, target_max_points=2500)
        np.testing.assert_array_equal(actual, expected)


def test_adaptive_voxel_grid_filter():
    # 50,000 synthetic points in a 100x100x100mm cube
    pts = np.random.uniform(0, 100, (50000, 3))
    decimated = adaptive_voxel_grid_filter(pts, voxel_size_mm=2.0, target_max_points=5000)
    assert len(decimated) <= 5000
    assert len(decimated) > 500
    # Boundary preservation: min and max coordinates should stay close to original
    assert np.allclose(decimated.min(axis=0), pts.min(axis=0), atol=3.0)
    assert np.allclose(decimated.max(axis=0), pts.max(axis=0), atol=3.0)


def test_pointcloud_octree_builder(tmp_path: Path):
    # 20,000 points
    pts = np.random.uniform(-50, 50, (20000, 3))
    builder = PointCloudOctreeBuilder(output_dir=tmp_path / "octree", max_points_per_node=2000, max_depth=3)
    meta = builder.build(pts)

    assert meta["version"] == "scan2cad.octree.v2"
    assert meta["total_points"] == 20000
    assert meta["total_nodes"] > 1
    assert "r" in meta["nodes"]

    # Verify node binary file retrieval
    root_bytes = builder.get_node_bytes("r")
    assert len(root_bytes) > 0

    # Read binary header
    import struct
    pt_count, has_color = struct.unpack("<IB", root_bytes[:5])
    assert pt_count > 0
    assert has_color == 0


@pytest.mark.parametrize("count", [4, 10])
@pytest.mark.parametrize("with_colors", [False, True])
def test_octree_root_retains_order_with_strided_points_and_colors(tmp_path, count, with_colors):
    import struct

    points = np.arange(count * 3, dtype=np.float32).reshape(count, 3)[::-1]
    colors = np.arange(count * 3, dtype=np.uint8).reshape(count, 3)[::-1] if with_colors else None
    builder = PointCloudOctreeBuilder(tmp_path / "octree", max_points_per_node=3, max_depth=2)
    meta = builder.build(points, colors)
    step = max(1, count // 3)
    expected_points = (points[::step].astype(np.float64) - meta["coordinate_origin"]).astype(np.float32)
    expected = struct.pack("<IB", len(expected_points), int(with_colors)) + expected_points.tobytes()
    if with_colors:
        expected += colors[::step].tobytes()
    assert builder.get_node_bytes("r") == expected
    assert meta["nodes"]["r"]["point_count"] == len(expected_points)


def test_octree_tiles_preserve_detail_at_large_world_offsets(tmp_path):
    import struct

    origin = np.array([1_000_000.0, -2_000_000.0, 500_000.0])
    points = origin + np.array(
        [[0.0, 0.0, 0.0], [0.01, 0.02, 0.03], [0.04, 0.01, 0.02]],
        dtype=np.float64,
    )
    builder = PointCloudOctreeBuilder(tmp_path / "octree", max_points_per_node=10)

    metadata = builder.build(points)

    assert metadata["version"] == "scan2cad.octree.v2"
    np.testing.assert_array_equal(metadata["bounds_min"], points.min(axis=0))
    np.testing.assert_array_equal(metadata["bounds_max"], points.max(axis=0))
    tile = builder.get_node_bytes("r")
    count, has_color = struct.unpack("<IB", tile[:5])
    local_points = np.frombuffer(tile[5:], dtype=np.float32).reshape(count, 3)
    restored_points = local_points.astype(np.float64) + metadata["coordinate_origin"]
    np.testing.assert_allclose(restored_points, points, atol=1e-8)
    assert np.unique(local_points, axis=0).shape[0] == len(points)
    assert has_color == 0


@pytest.mark.parametrize("points", [
    np.array([[0.0, 0.0, 0.0], [np.inf, 1.0, 2.0]]),
    np.array([[-1e39, 0.0, 0.0], [1e39, 1.0, 1.0]]),
])
def test_octree_rejects_nonfinite_or_unrepresentable_coordinates(tmp_path, points):
    with pytest.raises(OctreeError):
        PointCloudOctreeBuilder(tmp_path / "octree").build(points)


def test_octree_partition_falls_back_without_rust_library(monkeypatch):
    from scan2cad_recovery import rust_geometry

    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: None)
    assert rust_geometry.octree_partition_node_rust(
        np.arange(60, dtype=np.float32).reshape(20, 3),
        None,
        3,
        np.zeros(3, dtype=np.float32),
    ) is None


def test_octree_partition_falls_back_without_symbol(monkeypatch):
    from scan2cad_recovery import rust_geometry

    monkeypatch.setattr(rust_geometry, "_get_rust_lib", lambda: object())
    assert rust_geometry.octree_partition_node_rust(
        np.arange(60, dtype=np.float32).reshape(20, 3),
        None,
        3,
        np.zeros(3, dtype=np.float32),
    ) is None


def test_octree_small_nodes_skip_native_partition(monkeypatch, tmp_path):
    from scan2cad_recovery import rust_geometry

    def unexpected_native_call(*args):
        pytest.fail("Small octree nodes should stay on the NumPy path")

    monkeypatch.setattr(rust_geometry, "octree_partition_node_rust", unexpected_native_call)
    points = np.random.default_rng(20261202).uniform(-4, 4, size=(8_001, 3)).astype(np.float32)
    meta = PointCloudOctreeBuilder(tmp_path / "small", max_points_per_node=4_000).build(points)
    assert meta["total_points"] == len(points)


@pytest.mark.parametrize("with_colors", [False, True])
def test_octree_rust_partition_matches_python_tiles(
    tmp_path, monkeypatch, with_colors
):
    from scan2cad_recovery import rust_geometry

    test_library = os.environ.get("SCAN2CAD_TEST_RUST_DLL")
    library = Path(test_library) if test_library else rust_geometry._find_rust_library()
    if library is None or not library.is_file():
        pytest.skip("Build the Rust geometry release library to exercise the FFI.")
    monkeypatch.setattr(rust_geometry, "_RUST_LIB", None)
    monkeypatch.setattr(rust_geometry, "_find_rust_library", lambda: library)
    lib = rust_geometry._get_rust_lib()
    native = getattr(lib, "s2c_rust_octree_partition", None) if lib else None
    if native is None:
        pytest.skip("Rust geometry DLL does not expose octree partition yet.")

    count = 50_001
    rng = np.random.default_rng(20261202 + count)
    points = rng.uniform(-4, 4, size=(count, 3)).astype(np.float32)
    points[:8] = np.asarray(
        [
            [-4, -4, -4], [4, 4, 4], [0, 0, 0], [0, -4, 4],
            [4, 0, -4], [-4, 4, 0], [0, 4, -4], [4, -4, 0],
        ],
        dtype=np.float32,
    )
    colors = (
        rng.integers(0, 256, size=(count, 3), dtype=np.uint8)
        if with_colors
        else None
    )
    native_partition = rust_geometry.octree_partition_node_rust
    calls = []

    def observe_partition(*args):
        result = native_partition(*args)
        if result is not None:
            calls.append(len(args[0]))
        return result

    monkeypatch.setattr(rust_geometry, "octree_partition_node_rust", observe_partition)
    native_dir = tmp_path / "native"
    native_meta = PointCloudOctreeBuilder(
        native_dir, max_points_per_node=5_000, max_depth=3
    ).build(points, colors)
    native_files = {path.name: path.read_bytes() for path in native_dir.iterdir()}
    assert calls == [count]

    monkeypatch.setattr(rust_geometry, "octree_partition_node_rust", lambda *args: None)
    python_dir = tmp_path / "python"
    python_meta = PointCloudOctreeBuilder(
        python_dir, max_points_per_node=5_000, max_depth=3
    ).build(points, colors)
    python_files = {path.name: path.read_bytes() for path in python_dir.iterdir()}
    assert native_meta == python_meta
    assert native_files == python_files


def test_octree_error_guards(tmp_path: Path):
    builder = PointCloudOctreeBuilder(output_dir=tmp_path / "octree_err")
    with pytest.raises(OctreeError, match="CANNOT_BUILD_OCTREE_FROM_EMPTY"):
        builder.build(np.empty((0, 3)))

    with pytest.raises(OctreeError, match="INVALID_OCTREE_NODE_ID"):
        builder.get_node_bytes("../unsafe")


def test_octree_stored_slice_benchmark_baseline_matches_current(tmp_path, monkeypatch):
    from scripts.benchmark_octree_stored_slices import baseline_build
    from scan2cad_recovery import rust_geometry

    monkeypatch.setattr(rust_geometry, "octree_partition_node_rust", lambda *args: None)
    rng = np.random.default_rng(20261208)
    points = rng.normal(size=(60_000, 3)).astype(np.float32)
    colors = rng.integers(0, 256, size=(60_000, 3), dtype=np.uint8)
    baseline_dir = tmp_path / "baseline"
    current_dir = tmp_path / "current"
    baseline = baseline_build()(
        PointCloudOctreeBuilder(baseline_dir, max_points_per_node=4_000, max_depth=1),
        points,
        colors,
    )
    current = PointCloudOctreeBuilder(
        current_dir, max_points_per_node=4_000, max_depth=1
    ).build(points, colors)

    assert baseline == current
    assert {path.name: path.read_bytes() for path in baseline_dir.iterdir()} == {
        path.name: path.read_bytes() for path in current_dir.iterdir()
    }
