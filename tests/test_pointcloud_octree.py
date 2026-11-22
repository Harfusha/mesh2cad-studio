from __future__ import annotations

from pathlib import Path
import numpy as np
import pytest
from scan2cad_recovery.pointcloud_octree import (
    OctreeError,
    PointCloudOctreeBuilder,
    adaptive_voxel_grid_filter,
)

pytestmark = pytest.mark.unit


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


def test_octree_error_guards(tmp_path: Path):
    builder = PointCloudOctreeBuilder(output_dir=tmp_path / "octree_err")
    with pytest.raises(OctreeError, match="CANNOT_BUILD_OCTREE_FROM_EMPTY"):
        builder.build(np.empty((0, 3)))

    with pytest.raises(OctreeError, match="INVALID_OCTREE_NODE_ID"):
        builder.get_node_bytes("../unsafe")
