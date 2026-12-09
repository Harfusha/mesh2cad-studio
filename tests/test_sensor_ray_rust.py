from __future__ import annotations

import numpy as np
import pytest
from typing import Any
from typing import TypeAlias
from unittest.mock import patch

from scan2cad_recovery.adaptive.evidence_map import (
    EvidenceMap,
    EvidenceVoxel,
    VoxelState,
    _python_sensor_ray_coords,
)
from scan2cad_recovery.rust_geometry import sensor_ray_voxels_rust
from scan2cad_recovery.rust_geometry import sensor_ray_voxels_cuda

pytestmark = pytest.mark.unit

VoxelSnapshot: TypeAlias = tuple[
    tuple[tuple[int, int, int], int, int, tuple[str, ...], tuple[str, ...]], ...
]
EvidenceSnapshot: TypeAlias = tuple[
    VoxelSnapshot, tuple[dict[str, Any], ...]
]


def test_sensor_ray_rust_matches_python_voxel_order() -> None:
    origin = np.array([17.25, -9.5, -50.0], dtype=np.float32)
    rng = np.random.default_rng(531)
    directions = rng.normal(size=(64, 3)).astype(np.float32)
    directions /= np.linalg.norm(directions, axis=1, keepdims=True)
    points = origin + directions * rng.uniform(4.0, 600.0, size=(64, 1)).astype(np.float32)

    rust = sensor_ray_voxels_rust(points, origin, 1.0, 1.0)
    if rust is None:
        pytest.skip("Packaged Rust geometry DLL has no sensor-ray entry point")

    coords, counts = rust
    actual = [coords[i, : int(count)].tolist() for i, count in enumerate(counts)]
    expected = [
        [list(coord) for coord in _python_sensor_ray_coords(point, origin, 1.0, 1.0)]
        for point in points
    ]
    assert actual == expected


def test_sensor_ray_rust_falls_back_for_clipped_long_range() -> None:
    origin = np.zeros(3, dtype=np.float32)
    points = np.array([[0.0, 0.0, 2000.0]], dtype=np.float32)
    rust = sensor_ray_voxels_rust(points, origin, 1.0, 1.0)
    if rust is None and sensor_ray_voxels_rust(
        np.array([[0.0, 0.0, 100.0]], dtype=np.float32), origin, 1.0, 1.0
    ) is None:
        pytest.skip("Packaged Rust geometry DLL has no sensor-ray entry point")
    assert rust is None

    python_map = EvidenceMap(voxel_size_mm=1.0)
    with patch("scan2cad_recovery.adaptive.evidence_map.sensor_ray_voxels_rust", return_value=None), patch(
        "scan2cad_recovery.adaptive.evidence_map.sensor_ray_voxels_cuda", return_value=None
    ):
        python_map._carve_sensor_rays(origin, points, "obs", "cal")
    accelerated_map = EvidenceMap(voxel_size_mm=1.0)
    accelerated_map._carve_sensor_rays(origin, points, "obs", "cal")
    assert accelerated_map.voxels.keys() == python_map.voxels.keys()
    assert all(
        accelerated_map.voxels[coord].state == voxel.state
        and accelerated_map.voxels[coord].carved_by_obs_ids == voxel.carved_by_obs_ids
        for coord, voxel in python_map.voxels.items()
    )


def test_sensor_ray_backends_fall_back_outside_int32_voxel_range() -> None:
    origin = np.array([2_200_000_000.0, 0.0, 0.0], dtype=np.float32)
    points = np.array([[2_200_000_512.0, 0.0, 0.0]], dtype=np.float32)
    rust = sensor_ray_voxels_rust(points, origin, 1.0, 1.0)
    if rust is None and sensor_ray_voxels_rust(
        np.array([[100.0, 0.0, 0.0]], dtype=np.float32), np.zeros(3, dtype=np.float32), 1.0, 1.0
    ) is None:
        pytest.skip("Packaged Rust geometry DLL has no sensor-ray entry point")
    assert rust is None
    assert sensor_ray_voxels_cuda(points, origin, 1.0, 1.0) is None


@pytest.mark.gpu
def test_sensor_ray_cuda_matches_python_including_clipped_rays() -> None:
    origin = np.array([0.0, 0.0, -50.0], dtype=np.float32)
    rng = np.random.default_rng(4401)
    directions = rng.normal(size=(24, 3)).astype(np.float32)
    directions /= np.linalg.norm(directions, axis=1, keepdims=True)
    points = origin + directions * np.linspace(1300.0, 3200.0, 24, dtype=np.float32)[:, None]

    cuda = sensor_ray_voxels_cuda(points, origin, 1.0, 1.0)
    if cuda is None:
        pytest.skip("CUDA runtime unavailable")
    coords, counts = cuda
    actual = [coords[i, : int(count)].tolist() for i, count in enumerate(counts)]
    expected = [
        [list(coord) for coord in _python_sensor_ray_coords(point, origin, 1.0, 1.0)]
        for point in points
    ]
    assert actual == expected


def test_sensor_ray_rust_preserves_evidence_map_conflicts() -> None:
    origin = np.array([0.0, 0.0, -30.0], dtype=np.float32)
    points = np.array([[0.0, 0.0, 30.0]], dtype=np.float32)
    if sensor_ray_voxels_rust(points, origin, 2.0, 0.5) is None:
        pytest.skip("Packaged Rust geometry DLL has no sensor-ray entry point")

    def make_map() -> EvidenceMap:
        evidence = EvidenceMap(voxel_size_mm=2.0, max_voxels=2)
        for coord, state in (
            ((0, 0, -10), VoxelState.PRIOR_HYPOTHESIS),
            ((0, 0, -6), VoxelState.OBSERVED_SURFACE),
        ):
            evidence.voxels[coord] = EvidenceVoxel(coord=coord, state=state)
        return evidence

    python_map = make_map()
    with patch("scan2cad_recovery.adaptive.evidence_map.sensor_ray_voxels_rust", return_value=None):
        python_map._carve_sensor_rays(origin, points, "obs", "cal")

    rust_map = make_map()
    rust_map._carve_sensor_rays(origin, points, "obs", "cal")

    def snapshot(evidence: EvidenceMap) -> EvidenceSnapshot:
        voxels = tuple(
            sorted(
                (
                    coord,
                    voxel.state,
                    voxel.conflict_count,
                    tuple(sorted(voxel.observation_ids)),
                    tuple(sorted(voxel.carved_by_obs_ids)),
                )
                for coord, voxel in evidence.voxels.items()
            )
        )
        return voxels, tuple(evidence.conflicts)

    assert snapshot(rust_map) == snapshot(python_map)
