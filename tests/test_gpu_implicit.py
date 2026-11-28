from __future__ import annotations

import numpy as np
import pytest
import torch
from torch import nn

from scan2cad_recovery.gpu_implicit import (
    FourierFeatures,
    GPUImplicitReconstruction,
    NeuralSDF,
    repair_and_remesh_gpu,
)

pytestmark = pytest.mark.unit


def test_fourier_features_emit_finite_sine_cosine_pairs() -> None:
    encoder = FourierFeatures(in_features=3, num_frequencies=4)
    coords = torch.randn(7, 3, requires_grad=True)

    features = encoder(coords)
    features.sum().backward()

    assert features.shape == (7, 8)
    assert torch.isfinite(features).all()
    assert torch.isfinite(coords.grad).all()
    torch.testing.assert_close(
        features[:, :4].square() + features[:, 4:].square(),
        torch.ones(7, 4),
    )


def test_neural_sdf_forward_and_parameter_gradients_are_finite() -> None:
    model = NeuralSDF(num_freqs=4, hidden_dim=8)
    coords = torch.randn(5, 3, requires_grad=True)

    sdf = model(coords)
    sdf.square().mean().backward()

    assert sdf.shape == (5, 1)
    assert torch.isfinite(sdf).all()
    assert torch.isfinite(coords.grad).all()
    assert all(
        parameter.grad is not None and torch.isfinite(parameter.grad).all()
        for parameter in model.parameters()
    )


def test_train_neural_sdf_normalizes_points_and_returns_eval_model() -> None:
    points = torch.tensor(
        [[-2.0, 0.0, 1.0], [2.0, 0.0, 1.0], [0.0, 1.0, -1.0], [0.0, -1.0, -1.0]]
    )

    model = GPUImplicitReconstruction(device=torch.device("cpu")).train_neural_sdf(
        points, epochs=1, batch_size=4
    )

    assert not model.training
    torch.testing.assert_close(model.center, points.mean(dim=0, keepdim=True))
    torch.testing.assert_close(
        model.scale,
        (points - model.center).abs().max().clamp(min=1e-5) * 1.2,
    )
    assert torch.isfinite(model(torch.zeros(2, 3))).all()


def test_evaluate_grid_sdf_chunks_large_grid_and_returns_axes() -> None:
    class SumSDF(nn.Module):
        def __init__(self) -> None:
            super().__init__()
            self.center = torch.zeros(1, 3)
            self.scale = torch.ones(())
            self.chunk_sizes: list[int] = []

        def forward(self, coords: torch.Tensor) -> torch.Tensor:
            self.chunk_sizes.append(len(coords))
            return coords.sum(dim=1, keepdim=True)

    model = SumSDF()
    sdf, x, y, z = GPUImplicitReconstruction(
        device=torch.device("cpu")
    ).evaluate_grid_sdf(model, grid_res=26)

    assert sdf.shape == (26, 26, 26)
    assert model.chunk_sizes == [16384, 1192]
    assert all(axis.shape == (26,) for axis in (x, y, z))
    assert np.isfinite(sdf).all()
    np.testing.assert_allclose([x[0], x[-1]], [-1.0, 1.0])
    np.testing.assert_allclose(sdf[0, 0, 0], -3.0)


def test_repair_and_remesh_gpu_cleans_and_optionally_fills_mesh() -> None:
    import trimesh

    source = trimesh.creation.icosphere(subdivisions=1)
    open_faces = source.faces[:-1]

    repaired_vertices, repaired_faces = repair_and_remesh_gpu(
        source.vertices, open_faces, fill_holes=True
    )
    open_vertices, preserved_faces = repair_and_remesh_gpu(
        source.vertices, open_faces, fill_holes=False
    )

    assert trimesh.Trimesh(
        repaired_vertices, repaired_faces, process=False
    ).is_watertight
    assert not trimesh.Trimesh(
        open_vertices, preserved_faces, process=False
    ).is_watertight
    assert len(repaired_vertices) <= len(source.vertices)
    assert len(repaired_faces) >= len(open_faces)
