import numpy as np
from numpy.typing import NDArray
from scipy.spatial import cKDTree  # type: ignore[import-untyped]
import sys
from types import SimpleNamespace
from typing import Any

import scan2cad_recovery.multiscan_registration as registration
from scan2cad_recovery.multiscan_registration import _points, propose_pairwise_alignment
import pytest

pytestmark = pytest.mark.unit


def _asymmetric_cloud(seed: int = 7, count: int = 1800) -> NDArray[np.float64]:
    rng = np.random.default_rng(seed)
    base: NDArray[np.float64] = rng.normal(size=(count, 3)) * np.array([22.0, 9.0, 4.0])
    base[: count // 5] += np.array([13.0, -4.0, 2.0])
    base[count // 5 : count // 3] += np.array([-7.0, 3.0, -1.0])
    return base


def _rotation() -> NDArray[np.float64]:
    ax, ay, az = np.deg2rad([19.0, -31.0, 67.0])
    rx = np.array(
        [[1, 0, 0], [0, np.cos(ax), -np.sin(ax)], [0, np.sin(ax), np.cos(ax)]]
    )
    ry = np.array(
        [[np.cos(ay), 0, np.sin(ay)], [0, 1, 0], [-np.sin(ay), 0, np.cos(ay)]]
    )
    rz = np.array(
        [[np.cos(az), -np.sin(az), 0], [np.sin(az), np.cos(az), 0], [0, 0, 1]]
    )
    rotation: NDArray[np.float64] = rz @ ry @ rx
    return rotation


def test_independent_partial_scan_recovers_rigid_pose_without_scale_change() -> None:
    full = _asymmetric_cloud()
    reference = full[:1450]
    expected_rotation = _rotation()
    expected_translation = np.array([34.0, -17.0, 8.5])
    observed = full[180:1500]
    moving = (observed - expected_translation) @ expected_rotation

    proposal = propose_pairwise_alignment(reference, moving)

    assert proposal["status"] == "ALIGNED"
    matrix = np.asarray(proposal["matrix"], dtype=float)
    assert np.allclose(matrix[:3, :3], expected_rotation, atol=0.04)
    assert np.allclose(matrix[:3, 3], expected_translation, atol=1.2)
    assert np.isclose(np.linalg.det(matrix[:3, :3]), 1.0, atol=1e-6)
    assert proposal["scale_applied"] is False
    assert proposal["overlap_fraction"] >= 0.5


@pytest.mark.gpu
def test_pairwise_registration_cpu_cuda_pose_parity(monkeypatch: pytest.MonkeyPatch) -> None:
    torch = pytest.importorskip("torch")
    if not torch.cuda.is_available():
        pytest.skip("CUDA is unavailable")
    import scan2cad_recovery.multiscan_registration as registration

    original_sampler = registration._voxel_grid_representatives
    sampled_backends: list[str] = []

    def sample_cpu(
        points: NDArray[np.float64],
        minimum: NDArray[np.float64],
        diagonal: float,
        cells_per_axis: int,
        **_kwargs: Any,
    ) -> tuple[NDArray[np.float64], str]:
        sampled, backend = original_sampler(
            points,
            minimum,
            diagonal,
            cells_per_axis,
            prefer_gpu=False,
        )
        sampled_backends.append(backend)
        return sampled, backend

    cloud = _asymmetric_cloud(count=6000)
    reference = np.tile(cloud, (42, 1))
    expected_rotation = _rotation()
    expected_translation = np.array([34.0, -17.0, 8.5])
    observed = np.tile(cloud[300:5900], (46, 1))
    moving = (observed - expected_translation) @ expected_rotation

    monkeypatch.setattr(registration, "_voxel_grid_representatives", sample_cpu)
    cpu = registration.propose_pairwise_alignment(reference, moving)
    assert sampled_backends == ["cpu", "cpu"]

    sampled_backends.clear()

    def sample_cuda(
        points: NDArray[np.float64],
        minimum: NDArray[np.float64],
        diagonal: float,
        cells_per_axis: int,
        **_kwargs: Any,
    ) -> tuple[NDArray[np.float64], str]:
        sampled, backend = original_sampler(
            points,
            minimum,
            diagonal,
            cells_per_axis,
            prefer_gpu=True,
            min_gpu_points=0,
        )
        sampled_backends.append(backend)
        return sampled, backend

    monkeypatch.setattr(registration, "_voxel_grid_representatives", sample_cuda)
    cuda = registration.propose_pairwise_alignment(reference, moving)

    assert sampled_backends == ["cuda", "cuda"]
    assert cpu["status"] == cuda["status"] == "ALIGNED"
    np.testing.assert_allclose(cuda["matrix"], cpu["matrix"], atol=1e-6)
    assert cuda["scale_applied"] is cpu["scale_applied"] is False


@pytest.mark.gpu
def test_voxel_sampling_uses_cuda_for_small_cloud_after_context_warmup() -> None:
    torch = pytest.importorskip("torch")
    from scan2cad_recovery.gpu_runtime import cuda_is_usable
    import scan2cad_recovery.multiscan_registration as registration

    if not cuda_is_usable(torch):
        pytest.skip("CUDA is unavailable")
    torch.cuda.init()
    points = np.random.default_rng(20261129).normal(size=(5_000, 3)) * [70.0, 25.0, 3.0]
    minimum = points.min(axis=0)
    diagonal = float(np.linalg.norm(np.ptp(points, axis=0)))

    expected, backend = registration._voxel_grid_representatives(
        points, minimum, diagonal, 54, prefer_gpu=False
    )
    actual, selected_backend = registration._voxel_grid_representatives(
        points, minimum, diagonal, 54
    )

    assert backend == "cpu"
    assert selected_backend == "cuda"
    np.testing.assert_array_equal(actual, expected)


def test_voxel_sampling_keeps_small_first_call_on_cpu(monkeypatch: pytest.MonkeyPatch) -> None:
    import scan2cad_recovery.multiscan_registration as registration

    cold_torch = SimpleNamespace(cuda=SimpleNamespace(is_initialized=lambda: False))
    monkeypatch.setitem(sys.modules, "torch", cold_torch)
    monkeypatch.setattr(
        registration,
        "cuda_is_usable",
        lambda *_: pytest.fail("cold small clouds must not initialize CUDA"),
    )
    points = np.random.default_rng(11).normal(size=(30_000, 3))
    minimum = points.min(axis=0)
    diagonal = float(np.linalg.norm(np.ptp(points, axis=0)))

    _, selected_backend = registration._voxel_grid_representatives(
        points, minimum, diagonal, 54
    )

    assert selected_backend == "cpu"


def test_scale_conflict_is_not_absorbed_by_similarity_registration() -> None:
    cloud = _asymmetric_cloud(count=600)
    proposal = propose_pairwise_alignment(cloud, cloud * 1.08)
    assert proposal["status"] != "ALIGNED"
    assert proposal["reason"] in {
        "LOW_OVERLAP",
        "SCALE_CONFLICT",
        "ALIGNMENT_RESIDUAL_HIGH",
        "AMBIGUOUS_ALIGNMENT",
    }


def test_one_percent_scale_conflict_is_not_absorbed_by_similarity_registration() -> None:
    cloud = _asymmetric_cloud(count=600)
    proposal = propose_pairwise_alignment(cloud, cloud * 1.01)

    assert proposal["status"] != "ALIGNED"
    assert proposal["scale_applied"] is False
    assert proposal["reason"] in {
        "LOW_OVERLAP",
        "SCALE_CONFLICT",
        "ALIGNMENT_RESIDUAL_HIGH",
        "AMBIGUOUS_ALIGNMENT",
    }


def test_low_overlap_fails_closed() -> None:
    rng = np.random.default_rng(28)
    left = rng.normal(size=(500, 3)) * [7.0, 3.0, 2.0]
    right = rng.normal(size=(500, 3)) * [7.0, 3.0, 2.0] + [80.0, 0.0, 0.0]
    proposal = propose_pairwise_alignment(left, right)
    assert proposal["status"] == "NEEDS_REVIEW"
    assert proposal["reason"] in {
        "LOW_OVERLAP",
        "AMBIGUOUS_ALIGNMENT",
        "SCALE_CONFLICT",
        "ALIGNMENT_RESIDUAL_HIGH",
    }


def test_insufficient_input_is_rejected() -> None:
    proposal = propose_pairwise_alignment(np.zeros((8, 3)), np.zeros((8, 3)))
    assert proposal["status"] == "NEEDS_REVIEW"
    assert proposal["reason"] == "INSUFFICIENT_GEOMETRY"


def test_repetitive_spherical_geometry_is_not_given_a_confident_pose() -> None:
    rng = np.random.default_rng(61)
    reference = rng.normal(size=(700, 3))
    reference /= np.linalg.norm(reference, axis=1, keepdims=True)
    moving = rng.normal(size=(700, 3))
    moving /= np.linalg.norm(moving, axis=1, keepdims=True)
    expected_rotation = _rotation()
    moving = moving @ expected_rotation
    proposal = propose_pairwise_alignment(reference, moving)
    assert proposal["status"] == "NEEDS_REVIEW"
    assert proposal["reason"] == "AMBIGUOUS_ALIGNMENT"


def test_rotationally_symmetric_cylinder_is_not_given_a_confident_pose() -> None:
    theta, height = np.meshgrid(
        np.linspace(0.0, 2.0 * np.pi, 32, endpoint=False), np.linspace(-20.0, 20.0, 25)
    )
    reference = np.column_stack(
        (5.0 * np.cos(theta.ravel()), 5.0 * np.sin(theta.ravel()), height.ravel())
    )
    moving = reference @ _rotation()

    proposal = propose_pairwise_alignment(reference, moving)

    assert proposal["status"] == "NEEDS_REVIEW"
    assert proposal["reason"] == "AMBIGUOUS_ALIGNMENT"
    assert proposal["matrix"] is None
    assert proposal["overlap_fraction"] == pytest.approx(1.0)
    assert proposal["competing_transforms"] == 2


def test_registration_sampling_keeps_similarly_sized_sparse_view_regions() -> None:
    x, y = np.meshgrid(np.linspace(-10.0, 10.0, 300), np.linspace(-10.0, 10.0, 300))
    dense_surface = np.column_stack((x.ravel(), y.ravel(), np.zeros(x.size)))
    sx, sy = np.meshgrid(np.linspace(-10.0, 10.0, 30), np.linspace(-10.0, 10.0, 30))
    sparse_surface = np.column_stack((sx.ravel(), sy.ravel(), np.full(sx.size, 15.0)))

    sampled = _points(np.vstack((dense_surface, sparse_surface)))

    assert len(sampled) <= 1200
    assert np.count_nonzero(sampled[:, 2] > 10.0) >= 100


def test_registration_sampling_covers_moderate_clouds_with_uneven_point_density() -> None:
    dense_x, dense_y = np.meshgrid(
        np.linspace(0.0, 10.0, 30), np.linspace(0.0, 10.0, 30)
    )
    dense_patch = np.column_stack(
        (dense_x.ravel(), dense_y.ravel(), np.zeros(dense_x.size))
    )
    broad_x, broad_y = np.meshgrid(
        np.linspace(0.0, 100.0, 30), np.linspace(20.0, 120.0, 30)
    )
    broad_patch = np.column_stack(
        (broad_x.ravel(), broad_y.ravel(), np.zeros(broad_x.size))
    )
    points = np.vstack((dense_patch, broad_patch))

    sampled = _points(points)
    coverage_distance = cKDTree(sampled).query(points, k=1, workers=1)[0]

    assert len(sampled) == 1200
    assert np.quantile(coverage_distance, 0.9) < 1.0


def test_same_scale_partial_surfaces_with_bad_fit_are_not_mislabeled_as_scale_conflict() -> None:
    rng = np.random.default_rng(90210)
    uv = rng.uniform(-1.0, 1.0, (30_000, 2))
    x, y = uv.T
    z = (
        0.31 * x * x
        + 0.19 * np.sin(2.7 * y)
        + 0.07 * np.sin(3.1 * x * y)
        + 0.025 * x * y * y
    )
    full = np.column_stack((x, y, z))
    reference = full[x < 0.55]
    moving = full[y > -0.65]
    angle = 0.31
    cosine, sine = np.cos(angle), np.sin(angle)
    rotation = np.array([[cosine, -sine, 0.0], [sine, cosine, 0.0], [0.0, 0.0, 1.0]])
    moving = moving @ rotation.T + np.array([0.37, -0.21, 0.14])

    proposal = propose_pairwise_alignment(reference, moving)

    assert proposal["status"] == "NEEDS_REVIEW"
    assert proposal["reason"] == "ALIGNMENT_RESIDUAL_HIGH"
    assert "SCALE_CONFLICT" in proposal["possible_causes"]


def test_pairwise_registration_tolerance_does_not_depend_on_frame_translation() -> None:
    cloud = _asymmetric_cloud(count=800)
    shifted = cloud + np.array([30000.0, -10000.0, 5000.0])
    original = propose_pairwise_alignment(cloud, cloud)
    offset = propose_pairwise_alignment(cloud, shifted)
    assert original["status"] == offset["status"] == "ALIGNED"
    assert offset["overlap_fraction"] == pytest.approx(original["overlap_fraction"])
    np.testing.assert_allclose(np.asarray(offset["matrix"])[:3, 3],
                               [-30000., 10000., -5000.], atol=0.01)
