from __future__ import annotations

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

    assert meta["version"] == "scan2cad.octree.v1"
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
    expected_points = points[::step]
    expected = struct.pack("<IB", len(expected_points), int(with_colors)) + expected_points.tobytes()
    if with_colors:
        expected += colors[::step].tobytes()
    assert builder.get_node_bytes("r") == expected
    assert meta["nodes"]["r"]["point_count"] == len(expected_points)


def test_octree_error_guards(tmp_path: Path):
    builder = PointCloudOctreeBuilder(output_dir=tmp_path / "octree_err")
    with pytest.raises(OctreeError, match="CANNOT_BUILD_OCTREE_FROM_EMPTY"):
        builder.build(np.empty((0, 3)))

    with pytest.raises(OctreeError, match="INVALID_OCTREE_NODE_ID"):
        builder.get_node_bytes("../unsafe")
