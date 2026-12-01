from types import SimpleNamespace

import numpy as np
import pytest
import trimesh

from scan2cad_recovery.adaptive.backends import surface_backends

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("requested,effective", [(4, 12), (28, 28), (64, 48)])
def test_dual_contouring_reports_actual_grid_resolution(
    monkeypatch, requested, effective
):
    points = np.zeros((8, 3))
    resolutions = []
    monkeypatch.setattr(
        surface_backends, "_extract_roi_points", lambda request: (points, None)
    )

    def contour(points, normals, resolution):
        resolutions.append(resolution)
        return trimesh.creation.box()

    monkeypatch.setattr(surface_backends, "run_qef_dual_contouring", contour)
    monkeypatch.setattr(
        surface_backends, "_measure_surface_fit", lambda points, mesh: (0.0, 0.0, 1.0)
    )
    request = SimpleNamespace(
        parameters={"grid_resolution": requested},
        profile=SimpleNamespace(value="NORMAL"),
        target_regions=[],
    )
    result = surface_backends.DualContouringSurfaceBackend().execute(request)
    assert result.status == "SUCCESS"
    assert resolutions == [effective]
    assert result.diagnostic_details["grid_resolution"] == effective
    assert result.diagnostic_details["grid_resolution_requested"] == requested
