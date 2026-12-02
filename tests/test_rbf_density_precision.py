from types import SimpleNamespace

import numpy as np
import pytest
import trimesh

from scan2cad_recovery.adaptive.backends import surface_backends

pytestmark = pytest.mark.unit


def test_rbf_density_preserves_translated_cloud_precision(monkeypatch):
    torch = pytest.importorskip("torch")
    local_points = np.asarray(
        [[x, y, z] for x in range(3) for y in range(2) for z in range(2)],
        dtype=np.float64,
    ) * 0.5
    translation = np.asarray([2**35, -(2**36), 2**37], dtype=np.float64)
    points = local_points + translation
    captured = {}

    monkeypatch.setattr(
        surface_backends, "_extract_roi_points", lambda _req: (points, None)
    )
    monkeypatch.setattr(surface_backends, "cuda_is_usable", lambda _torch: False)

    original_tensor = torch.tensor

    def record_tensor(data, *args, **kwargs):
        if isinstance(data, np.ndarray):
            captured.setdefault("tensor_inputs", []).append(data.copy())
        return original_tensor(data, *args, **kwargs)

    monkeypatch.setattr(torch, "tensor", record_tensor)

    local_mesh_vertices = []

    def marching_cubes(_field, origin, spacing, level=0.0):
        assert level == 0.0
        assert np.all(spacing > 0)
        vertices = np.asarray(
            [origin, origin + [0.5, 0.0, 0.0], origin + [0.0, 0.5, 0.0]],
            dtype=np.float64,
        )
        local_mesh_vertices.append(vertices)
        return trimesh.Trimesh(vertices=vertices, faces=[[0, 1, 2]], process=False)

    monkeypatch.setattr(surface_backends, "_vtk_marching_cubes", marching_cubes)
    original_measure = surface_backends._measure_surface_fit

    def record_measure(source, mesh):
        captured["evaluated_source"] = np.asarray(source).copy()
        captured["evaluated_mesh"] = mesh
        return original_measure(source, mesh)

    monkeypatch.setattr(surface_backends, "_measure_surface_fit", record_measure)

    result = surface_backends.RbfDensitySurfaceBackend().execute(
        SimpleNamespace(vram_budget_mb=0.0, target_regions=[])
    )

    assert result.status == "SUCCESS", (result.failure_code, result.warnings)
    np.testing.assert_array_equal(
        captured["tensor_inputs"][0],
        (points - points.mean(axis=0)).astype(np.float32),
    )
    np.testing.assert_array_equal(captured["evaluated_source"], points)
    mesh = result.candidates[0].geometry_ref
    assert mesh.vertices.dtype == np.float64
    np.testing.assert_array_equal(mesh.vertices, local_mesh_vertices[0] + points.mean(axis=0))
    assert np.isfinite(result.candidates[0].metrics["source_fit_rms_mm"])
