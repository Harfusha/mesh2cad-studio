import numpy as np
import pytest
import torch

from scan2cad_recovery.gpu_pointcloud import GPUPointCloud
from scan2cad_recovery.importers import write_binary_ply
from scan2cad_recovery.world_transform import WorldTransform
pytestmark = pytest.mark.gpu


@pytest.mark.parametrize(
    "translation",
    ([0.0, 0.0, 0.0], [1e4, 1e4, -1e4], [1e6, 0.0, 0.0]),
)
@pytest.mark.parametrize("device_name", ["cpu"] + (["cuda"] if torch.cuda.is_available() else []))
def test_world_transform_and_gpu_cloud_preserve_local_geometry(translation, device_name):
    translation = np.asarray(translation, dtype=np.float64)
    local = np.array(
        [[0.0, 0.0, 0.0], [0.25, -0.5, 1.0], [-1.25, 2.0, 0.5]],
        dtype=np.float64,
    )
    transform = WorldTransform(translation)
    world = transform.to_world(local)

    assert transform.to_local(world) == pytest.approx(local, abs=1e-9)
    cloud = GPUPointCloud(world, device=torch.device(device_name))
    assert cloud.world_transform.origin_mm == pytest.approx(translation + local.mean(axis=0), abs=1e-9)
    assert cloud.points.detach().cpu().numpy() == pytest.approx(local - local.mean(axis=0), abs=2e-7)
    assert cloud.cpu_points() == pytest.approx(world, abs=2e-7)


def test_world_transform_rejects_invalid_origin_and_points():
    with pytest.raises(ValueError, match="WORLD_TRANSFORM_ORIGIN_INVALID"):
        WorldTransform([0.0, float("nan"), 0.0])
    transform = WorldTransform([0.0, 0.0, 0.0])
    with pytest.raises(ValueError, match="WORLD_TRANSFORM_POINTS_INVALID"):
        transform.to_local([[0.0, 0.0, float("inf")]])


def test_binary_ply_records_float32_coordinate_precision_loss(tmp_path):
    points = np.array([[1_000_000.0, 0.0, 0.0], [1_000_000.125, 1.0, 0.0]])
    path = tmp_path / "precision.ply"

    write_binary_ply(path, points)

    header = path.read_bytes().split(b"end_header\n", 1)[0].decode("ascii")
    assert "comment coordinate_dtype=float32" in header
    bound_line = next(line for line in header.splitlines() if "coordinate_precision_bound_mm=" in line)
    bound_mm = float(bound_line.split("=", 1)[1])
    expected_bound_mm = float(np.spacing(np.float32(1_000_000.125))) * np.sqrt(3.0) / 2.0
    assert bound_mm == pytest.approx(expected_bound_mm)
