import numpy as np
import pytest
torch = pytest.importorskip("torch")

from scan2cad_recovery.gpu_ransac import GPUMultiPrimitiveRANSAC
import scan2cad_recovery.gpu_ransac as gpu_ransac

pytestmark = pytest.mark.unit


def _sphere_points(count=500, radius=12.0, center=(0.0, 0.0, 0.0)):
    indices = np.arange(count, dtype=np.float64)
    z = 1.0 - 2.0 * (indices + 0.5) / count
    angle = np.pi * (3.0 - np.sqrt(5.0)) * indices
    radial = np.sqrt(1.0 - z * z)
    unit = np.column_stack((radial * np.cos(angle), radial * np.sin(angle), z))
    return np.asarray(center, dtype=np.float64) + radius * unit


def test_sphere_ransac_refit_is_seeded_and_reports_refined_rms():
    rng = np.random.default_rng(42)
    points = torch.tensor(
        np.vstack((_sphere_points(), rng.uniform(-25.0, 25.0, (60, 3)))),
        dtype=torch.float32,
    )
    fitter = GPUMultiPrimitiveRANSAC(device=torch.device("cpu"))

    first = fitter.fit_sphere_batch(points, num_candidates=512, dist_thresh=0.02, seed=8675309)
    second = fitter.fit_sphere_batch(points, num_candidates=512, dist_thresh=0.02, seed=8675309)

    assert first is not None
    assert second is not None
    np.testing.assert_allclose(first["center"], [0.0, 0.0, 0.0], atol=0.02)
    assert first["radius"] == pytest.approx(12.0, abs=0.02)
    assert first["rms_error"] < 0.01
    assert first["seed"] == second["seed"] == 8675309
    np.testing.assert_array_equal(first["inlier_mask"].numpy(), second["inlier_mask"].numpy())
    np.testing.assert_allclose(first["center"], second["center"], rtol=0, atol=1e-6)
    assert first["radius"] == pytest.approx(second["radius"], abs=1e-6)


def test_sphere_ransac_is_stable_under_source_order_permutation():
    points_np = _sphere_points(radius=12.0, center=(22.0, -17.0, 4.0))
    permutation = np.random.default_rng(19).permutation(len(points_np))
    points = torch.tensor(points_np, dtype=torch.float32)
    permuted = points[torch.as_tensor(permutation)]
    fitter = GPUMultiPrimitiveRANSAC(device=torch.device("cpu"))

    original = fitter.fit_sphere_batch(points, num_candidates=512, dist_thresh=0.02, seed=73)
    reordered = fitter.fit_sphere_batch(permuted, num_candidates=512, dist_thresh=0.02, seed=73)

    assert original is not None
    assert reordered is not None
    np.testing.assert_allclose(original["center"], reordered["center"], atol=0.002)
    assert original["radius"] == pytest.approx(reordered["radius"], abs=0.002)


def test_sphere_ransac_recovers_noisy_sphere_with_outliers():
    rng = np.random.default_rng(314159)
    center = np.array([22.0, -17.0, 4.0])
    sphere = _sphere_points(radius=12.0, center=center)
    noisy = sphere + rng.normal(0.0, 0.005, sphere.shape)
    outliers = rng.uniform(-40.0, 40.0, (75, 3))
    points = torch.tensor(np.vstack((noisy, outliers)), dtype=torch.float32)
    fitter = GPUMultiPrimitiveRANSAC(device=torch.device("cpu"))

    result = fitter.fit_sphere_batch(
        points, num_candidates=1024, dist_thresh=0.03, seed=271828
    )

    assert result is not None
    np.testing.assert_allclose(result["center"], center, atol=0.01)
    assert result["radius"] == pytest.approx(12.0, abs=0.01)
    assert result["rms_error"] < 0.01


@pytest.mark.parametrize("radius", [1.5, 20.0, 200.0])
def test_sphere_ransac_recovers_reference_radii_after_large_translation(radius):
    center = np.array([10_000.0, -20_000.0, 30_000.0])
    points = torch.tensor(_sphere_points(radius=radius, center=center), dtype=torch.float64)
    fitter = GPUMultiPrimitiveRANSAC(device=torch.device("cpu"))

    result = fitter.fit_sphere_batch(
        points, num_candidates=512, dist_thresh=max(0.01, radius * 0.0005), seed=913,
    )

    assert result is not None
    np.testing.assert_allclose(result["center"], center, atol=0.01)
    assert result["radius"] == pytest.approx(radius, abs=0.01)


@pytest.mark.skipif(not torch.cuda.is_available(), reason="CUDA is unavailable")
def test_sphere_ransac_matches_cpu_on_cuda():
    points = torch.tensor(
        _sphere_points(radius=20.0, center=(10000.0, -20000.0, 30000.0)), dtype=torch.float32
    )
    cpu = GPUMultiPrimitiveRANSAC(device=torch.device("cpu")).fit_sphere_batch(
        points, num_candidates=1024, dist_thresh=0.05, seed=401
    )
    gpu = GPUMultiPrimitiveRANSAC(device=torch.device("cuda")).fit_sphere_batch(
        points.cuda(), num_candidates=1024, dist_thresh=0.05, seed=401
    )

    assert cpu is not None and gpu is not None
    np.testing.assert_allclose(gpu["center"], cpu["center"], atol=0.02)
    assert gpu["radius"] == pytest.approx(cpu["radius"], abs=0.02)
    assert gpu["rms_error"] == pytest.approx(cpu["rms_error"], abs=0.01)


def test_hemisphere_is_not_misclassified_as_plane_or_cylinder():
    points_np = _sphere_points(radius=12.0, center=(5.0, -8.0, 3.0))
    points_np = points_np[points_np[:, 2] >= 3.0]
    points = torch.tensor(points_np, dtype=torch.float32)
    fitter = GPUMultiPrimitiveRANSAC(device=torch.device("cpu"))

    primitives = fitter.segment_all_primitives(
        points, min_inliers=100, max_primitives=1, dist_thresh=0.02, num_candidates=1024
    )

    assert len(primitives) == 1
    assert primitives[0]["type"] == "SPHERE"


def test_sphere_ransac_recovers_hemisphere():
    points_np = _sphere_points(radius=12.0, center=(5.0, -8.0, 3.0))
    points_np = points_np[points_np[:, 2] >= 3.0]
    points = torch.tensor(points_np, dtype=torch.float32)
    fitter = GPUMultiPrimitiveRANSAC(device=torch.device("cpu"))

    result = fitter.fit_sphere_batch(points, num_candidates=1024, dist_thresh=0.02, seed=191)

    assert result is not None
    np.testing.assert_allclose(result["center"], [5.0, -8.0, 3.0], atol=0.01)
    assert result["radius"] == pytest.approx(12.0, abs=0.01)


def test_sphere_ransac_rejects_ambiguous_small_cap():
    angles = np.linspace(0.0, 2.0 * np.pi, 48, endpoint=False)
    elevations = np.linspace(0.97, 1.0, 8)
    cap = np.array([
        (12.0 * np.sqrt(1.0 - z * z) * np.cos(angle),
         12.0 * np.sqrt(1.0 - z * z) * np.sin(angle), 12.0 * z)
        for z in elevations for angle in angles
    ])
    cap += np.random.default_rng(223).normal(0.0, 0.01, cap.shape)
    points = torch.tensor(cap, dtype=torch.float32)
    fitter = GPUMultiPrimitiveRANSAC(device=torch.device("cpu"))

    result = fitter.fit_sphere_batch(points, num_candidates=1024, dist_thresh=0.03, seed=211)

    assert result is None or (
        np.linalg.norm(np.asarray(result["center"])) < 0.25
        and result["radius"] == pytest.approx(12.0, abs=0.25)
    )


def test_sphere_ransac_rejects_only_four_unique_surface_points():
    tetrahedron = np.array(
        [[1.0, 1.0, 1.0], [-1.0, -1.0, 1.0], [-1.0, 1.0, -1.0], [1.0, -1.0, -1.0]],
        dtype=np.float64,
    ) * (12.0 / np.sqrt(3.0))
    points = torch.tensor(np.repeat(tetrahedron, 20, axis=0), dtype=torch.float32)
    fitter = GPUMultiPrimitiveRANSAC(device=torch.device("cpu"))

    result = fitter.fit_sphere_batch(points, num_candidates=1024, dist_thresh=0.02, seed=307)

    assert result is None


def test_sphere_ransac_rejects_coplanar_negative_case():
    angles = np.linspace(0.0, 2.0 * np.pi, 80, endpoint=False)
    points = torch.tensor(np.column_stack((np.cos(angles) * 10, np.sin(angles) * 10,
                                           np.zeros_like(angles))), dtype=torch.float32)
    fitter = GPUMultiPrimitiveRANSAC(device=torch.device("cpu"))

    result = fitter.fit_sphere_batch(points, num_candidates=256, dist_thresh=0.05, seed=12)

    assert result is None


@pytest.mark.parametrize(
    ("sphere_radius", "sphere_center"),
    [(1.5, (10000.0, -20000.0, 30000.0)), (3.0, (0.0, 0.0, 0.0)),
     (12.0, (38.0, -21.0, 7.0)), (20.0, (10000.0, -20000.0, 30000.0)),
     (48.0, (-120.0, 63.0, 205.0)), (200.0, (10000.0, -20000.0, 30000.0))],
)
def test_sphere_ransac_recovers_multiple_scales_and_world_offsets(sphere_radius, sphere_center):
    points = torch.tensor(
        _sphere_points(radius=sphere_radius, center=sphere_center), dtype=torch.float32
    )
    fitter = GPUMultiPrimitiveRANSAC(device=torch.device("cpu"))

    result = fitter.fit_sphere_batch(
        points, num_candidates=512, dist_thresh=max(0.01, sphere_radius * 0.001), seed=20261113
    )

    assert result is not None
    np.testing.assert_allclose(result["center"], sphere_center, atol=max(0.01, sphere_radius * 0.001))
    assert result["radius"] == pytest.approx(sphere_radius, abs=max(0.01, sphere_radius * 0.001))
    assert result["rms_error"] < max(0.005, sphere_radius * 0.0005)

def test_cylinder_ransac_is_translation_invariant():
    angles = torch.linspace(0.0, 2.0 * torch.pi, 120, dtype=torch.float64)[:-1]
    heights = torch.linspace(-5.0, 5.0, 20, dtype=torch.float64)
    angle_grid, height_grid = torch.meshgrid(angles, heights, indexing="ij")
    points = torch.stack(
        (
            4.0 * torch.cos(angle_grid).flatten(),
            4.0 * torch.sin(angle_grid).flatten(),
            height_grid.flatten(),
        ),
        dim=1,
    )
    normals = torch.stack(
        (
            torch.cos(angle_grid).flatten(),
            torch.sin(angle_grid).flatten(),
            torch.zeros(angle_grid.numel(), dtype=torch.float64),
        ),
        dim=1,
    )
    fitter = GPUMultiPrimitiveRANSAC(device=torch.device("cpu"))
    offsets = (
        torch.zeros(3, dtype=torch.float64),
        torch.tensor([100.0, -200.0, 300.0], dtype=torch.float64),
    )

    results = [
        fitter.fit_cylinder_batch(
            points + offset,
            normals,
            num_candidates=512,
            dist_thresh=0.05,
            seed=42,
        )
        for offset in offsets
    ]

    assert all(result is not None for result in results)
    assert results[0]["radius"] == pytest.approx(4.0, abs=0.05)
    assert results[1]["radius"] == pytest.approx(4.0, abs=0.05)


def test_plane_ransac_bounds_point_candidate_score_memory(monkeypatch):
    axis = torch.linspace(-20.0, 20.0, 64, dtype=torch.float32)
    xx, yy = torch.meshgrid(axis, axis, indexing="ij")
    points = torch.stack((xx.reshape(-1), yy.reshape(-1), torch.zeros_like(xx).reshape(-1)), dim=1)
    normals = torch.zeros_like(points)
    normals[:, 2] = 1.0
    original_matmul = torch.matmul
    max_score_pairs = 16_777_216
    observed_score_pairs = []

    def bounded_matmul(left, right, *args, **kwargs):
        if (left.ndim == 2 and right.ndim == 2 and left.shape[1] == 3
                and right.shape[0] == 3 and right.shape[1] > 1):
            score_pairs = left.shape[0] * right.shape[1]
            observed_score_pairs.append(score_pairs)
            assert score_pairs <= max_score_pairs
        return original_matmul(left, right, *args, **kwargs)

    monkeypatch.setattr(torch, "matmul", bounded_matmul)
    result = GPUMultiPrimitiveRANSAC(device=torch.device("cpu")).fit_plane_batch(
        points, normals, num_candidates=8192, dist_thresh=1e-4, seed=731
    )

    assert result is not None
    assert result["inlier_count"] == len(points)
    assert max(observed_score_pairs) <= max_score_pairs


def test_plane_candidate_block_scores_match_dense_cpu_oracle(monkeypatch):
    rng = np.random.default_rng(991)
    points = torch.tensor(rng.normal(size=(37, 3)), dtype=torch.float64)
    normals = torch.tensor(rng.normal(size=(37, 3)), dtype=torch.float64)
    normals /= torch.linalg.vector_norm(normals, dim=1, keepdim=True)
    candidate_normals = torch.tensor(rng.normal(size=(9, 3)), dtype=torch.float64)
    candidate_normals /= torch.linalg.vector_norm(candidate_normals, dim=1, keepdim=True)
    offsets = torch.tensor(rng.normal(size=9), dtype=torch.float64)
    monkeypatch.setattr(gpu_ransac, "_PLANE_RANSAC_SCORE_PAIR_BUDGET", 64)

    actual = gpu_ransac._count_plane_candidate_inliers(
        points, normals, candidate_normals, offsets, dist_thresh=0.7, normal_thresh=0.4
    )
    expected_distances = torch.matmul(points, candidate_normals.T) + offsets.unsqueeze(0)
    expected_alignment = torch.matmul(normals, candidate_normals.T).abs()
    expected = ((expected_distances.abs() <= 0.7) & (expected_alignment >= 0.4)).sum(dim=0)

    torch.testing.assert_close(actual, expected)
