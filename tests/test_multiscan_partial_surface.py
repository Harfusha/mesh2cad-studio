import math

import numpy as np
import pytest
from scipy.spatial import cKDTree
from scipy.spatial.transform import Rotation

from scan2cad_recovery.multiscan_registration import (
    MAX_REGISTRATION_POINTS,
    _points,
    _voxel_grid_representatives,
    propose_pairwise_alignment,
)
pytestmark = pytest.mark.gpu


def _sample_plate_with_features(seed=31):
    rng = np.random.default_rng(seed)

    def face(x0, x1, y0, y1, z, count):
        return np.column_stack((
            rng.uniform(x0, x1, count),
            rng.uniform(y0, y1, count),
            np.full(count, z),
        ))

    return np.vstack((
        face(-40, 40, -100, 100, 0, 3200),
        face(-31, -18, -45, -15, 7, 450),
        face(8, 25, 25, 57, 12, 500),
        face(-5, 5, 72, 87, 18, 350),
        np.column_stack((
            np.full(500, 40.0),
            rng.uniform(-100, 100, 500),
            rng.uniform(0, 10, 500),
        )),
    ))


def test_noisy_partial_views_with_shared_asymmetric_geometry_recover_pose():
    rng = np.random.default_rng(41)
    shape_rng = np.random.default_rng(7)
    full = shape_rng.normal(size=(1800, 3)) * np.array([22.0, 9.0, 4.0])
    full[:360] += np.array([13.0, -4.0, 2.0])
    full[360:600] += np.array([-7.0, 3.0, -1.0])
    reference = full[:1450]
    observed = full[180:1500]
    expected_rotation = Rotation.from_euler(
        "xyz", [19, -31, 67], degrees=True
    ).as_matrix()
    expected_translation = np.array([34.0, -17.0, 8.5])
    moving = (observed - expected_translation) @ expected_rotation
    moving += rng.normal(0, 0.12, moving.shape)
    moving = np.vstack((moving, rng.uniform(-100, 100, (len(moving) // 10, 3))))

    proposal = propose_pairwise_alignment(reference, moving)

    assert proposal["status"] == "ALIGNED", proposal
    matrix = np.asarray(proposal["matrix"], dtype=float)
    assert np.allclose(matrix[:3, :3], expected_rotation, atol=0.04)
    assert np.allclose(matrix[:3, 3], expected_translation, atol=1.2)
    assert proposal["scale_applied"] is False


def test_partial_flat_overlap_with_noise_and_outliers_stays_ambiguous():
    rng = np.random.default_rng(32)
    part = _sample_plate_with_features()
    reference = part[:3600]
    observed = part[900:]
    expected_rotation = Rotation.from_euler(
        "xyz", [21, -33, 71], degrees=True
    ).as_matrix()
    expected_translation = np.array([32.0, -18.0, 11.0])
    moving = (observed - expected_translation) @ expected_rotation
    moving += rng.normal(0, 0.15, moving.shape)
    outliers = rng.uniform(-150, 150, (len(moving) // 8, 3))
    moving = np.vstack((moving, outliers))

    proposal = propose_pairwise_alignment(reference, moving)

    assert proposal["status"] == "NEEDS_REVIEW", proposal
    assert proposal["reason"] == "AMBIGUOUS_ALIGNMENT"
    assert proposal["matrix"] is None
    assert proposal["scale_applied"] is False


def test_sampling_preserves_enough_points_for_thin_surface_geometry():
    points = _sample_plate_with_features()

    sampled = _points(points)

    assert len(sampled) >= 700


def test_cuda_voxel_sampler_preserves_input_points_and_surface_coverage():
    torch = pytest.importorskip("torch")
    if not torch.cuda.is_available():
        pytest.skip("CUDA device unavailable")
    points = _sample_plate_with_features()
    minimum = points.min(axis=0)
    diagonal = float(np.linalg.norm(np.ptp(points, axis=0)))
    cells = math.ceil(MAX_REGISTRATION_POINTS ** (1.0 / 3.0) * 5)
    cell_size = diagonal / cells

    cpu_points, cpu_backend = _voxel_grid_representatives(
        points, minimum, diagonal, cells, prefer_gpu=False
    )
    gpu_points, gpu_backend = _voxel_grid_representatives(
        points, minimum, diagonal, cells, prefer_gpu=True, min_gpu_points=0
    )

    assert cpu_backend == "cpu"
    assert gpu_backend == "cuda"
    assert len(gpu_points) >= 700
    assert np.all(cKDTree(points).query(gpu_points, k=1)[0] == 0)
    assert np.allclose(np.ptp(gpu_points, axis=0), np.ptp(cpu_points, axis=0), atol=cell_size)
