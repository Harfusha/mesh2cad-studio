import numpy as np
import pytest
import scan2cad_recovery.pointcloud_surface as surface

from scan2cad_recovery.pointcloud_surface import _local_spacing_profile


def test_local_spacing_profile_captures_sparse_and_dense_regions():
    dense_axis = np.arange(20, dtype=np.float64) * 0.1
    sparse_axis = 5.0 + np.arange(20, dtype=np.float64) * 0.5
    dense = np.asarray([(x, y, 0.0) for x in dense_axis for y in dense_axis])
    sparse = np.asarray([(x, y, 0.0) for x in sparse_axis for y in sparse_axis])
    cloud = np.vstack((dense, sparse))

    distances, profile = _local_spacing_profile(cloud)

    assert len(distances) == len(cloud)
    assert profile["p10_mm"] == pytest.approx(0.1)
    assert profile["p50_mm"] == pytest.approx(0.3)
    assert profile["p90_mm"] == pytest.approx(0.5)
    assert profile["p90_to_p10_ratio"] == pytest.approx(5.0)
    regional_spacings = [region["p50_mm"] for region in profile["density_regions"]]
    assert min(regional_spacings) == pytest.approx(0.1)
    assert max(regional_spacings) == pytest.approx(0.5)
    assert all(region["suggested_pivot_radius_mm"] > region["p50_mm"] for region in profile["density_regions"])


def test_open_partial_surface_reports_boundary_map_and_coverage():
    vertices = np.asarray([[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0]], dtype=float)
    faces = np.asarray([[0, 1, 2]], dtype=np.int64)

    mapper = getattr(surface, "_surface_incompleteness_map", None)
    assert callable(mapper)
    report = mapper(vertices, faces, input_point_count=4)

    assert report["status"] == "PARTIAL_OPEN_SURFACE"
    assert report["coverage_ratio"] == pytest.approx(0.75)
    assert report["boundary_edge_count"] == 3
    assert len(report["boundary_preview_mm"]) == 3


def test_bounded_radius_sweep_preserves_each_density_region_anchor():
    regions = [
        {"p50_mm": 0.01 * (2 ** index), "p90_mm": 0.011 * (2 ** index)}
        for index in range(8)
    ]

    sweep = surface._candidate_pivot_radii(
        np.asarray([region["p50_mm"] for region in regions]),
        {"density_regions": regions, "density_region_origin_mm": [0.0, 0.0, 0.0]},
        diagonal=100.0,
    )

    assert len(sweep.radii) <= sweep.candidate_budget == 32
    assert len(sweep.radii) < sweep.candidate_count_before_budget
    assert sweep.truncated is True
    assert all(
        any(np.isclose(radius, anchor, rtol=0.0, atol=1e-12) for radius in sweep.radii)
        for region in regions
        for anchor in (region["p50_mm"], region["p90_mm"])
    )


def test_no_safe_pivot_candidate_returns_partial_open_surface_report(monkeypatch):
    import sys
    from types import SimpleNamespace

    class FakeMesh:
        def __init__(self, *, vertex_matrix, v_normals_matrix=None):
            self.vertices = np.asarray(vertex_matrix, dtype=np.float64)
            self.normals = v_normals_matrix

    class FakeCurrentMesh:
        def __init__(self, normals=False):
            self.normals = normals

        def vertex_normal_matrix(self):
            return np.tile([0.0, 0.0, 1.0], (100, 1))

        def vertex_matrix(self):
            return np.empty((0, 3), dtype=np.float64)

        def face_matrix(self):
            return np.empty((0, 3), dtype=np.int64)

    class FakeMeshSet:
        def __init__(self):
            self.mesh = None

        def add_mesh(self, mesh):
            self.mesh = mesh

        def apply_filter(self, name, **kwargs):
            pass

        def current_mesh(self):
            return FakeCurrentMesh()

    fake_pymeshlab = SimpleNamespace(
        Mesh=FakeMesh,
        MeshSet=FakeMeshSet,
        PercentageValue=lambda value: value,
    )
    monkeypatch.setitem(sys.modules, "pymeshlab", fake_pymeshlab)
    monkeypatch.setattr(
        surface,
        "_candidate_pivot_radii",
        lambda *args, **kwargs: surface._PivotRadiusSweep((0.2,), 1, 32),
    )
    axis = np.linspace(0.0, 1.0, 10)
    cloud = np.asarray([(x, y, 0.0) for x in axis for y in axis])

    vertices, faces, report = surface.reconstruct_point_cloud_surface(cloud)

    assert vertices.shape == cloud.shape
    assert faces.shape == (0, 3)
    assert report["status"] == "PARTIAL_OPEN_SURFACE"
    assert report["incompleteness_map"]["status"] == "PARTIAL_OPEN_SURFACE"
    assert report["incompleteness_map"]["geometry_available"] is False
    assert report["incompleteness_map"]["unobserved_surface"] == "UNKNOWN_NOT_FILLED"


def test_general_reconstruction_stops_before_cad_for_empty_partial_surface(monkeypatch, tmp_path):
    pytest.importorskip("trimesh")
    from types import SimpleNamespace

    import scan2cad_recovery.general_reconstruction as general

    cloud = np.asarray([(x, y, 0.0) for x in range(10) for y in range(10)], dtype=float)
    report = {
        "status": "PARTIAL_OPEN_SURFACE",
        "input_point_count": len(cloud),
        "face_count": 0,
        "incompleteness_map": {
            "status": "PARTIAL_OPEN_SURFACE",
            "geometry_available": False,
            "unobserved_surface": "UNKNOWN_NOT_FILLED",
        },
    }
    monkeypatch.setattr(general, "HAS_OCP", True)
    monkeypatch.setattr(
        general.trimesh,
        "load",
        lambda *_args, **_kwargs: SimpleNamespace(faces=np.empty((0, 3), dtype=np.int64)),
    )
    monkeypatch.setattr(general, "load_scan", lambda *_args, **_kwargs: cloud)
    monkeypatch.setattr(
        surface,
        "reconstruct_point_cloud_surface",
        lambda points: (np.asarray(points), np.empty((0, 3), dtype=np.int64), report),
    )
    output_dir = tmp_path / "draft"

    with pytest.raises(general.GeneralReconstructionError) as error:
        general.reconstruct_arbitrary_scan(tmp_path / "scan.ply", output_dir)

    assert str(error.value) == "POINT_CLOUD_PARTIAL_OPEN_SURFACE:NO_SAFE_TRIANGLES"
    assert error.value.details["status"] == "PARTIAL_OPEN_SURFACE"
    assert error.value.details["surface_reconstruction"] == report
    assert not any(output_dir.iterdir())


def test_api_exposes_partial_surface_map_without_creating_candidate(monkeypatch, tmp_path):
    pytest.importorskip("fastapi.testclient")
    from fastapi.testclient import TestClient

    import scan2cad_recovery.api as api
    import scan2cad_recovery.general_reconstruction as general

    token = "T" * 48
    app = api.create_app(tmp_path / "workspace", token=token)
    cloud = [(float(x), float(y), 0.0) for x in range(10) for y in range(10)]
    header = (
        "ply\nformat ascii 1.0\nelement vertex 100\n"
        "property float x\nproperty float y\nproperty float z\nend_header\n"
    )
    payload = (header + "\n".join(f"{x} {y} {z}" for x, y, z in cloud) + "\n").encode()
    report = {
        "status": "PARTIAL_OPEN_SURFACE",
        "input_point_count": len(cloud),
        "face_count": 0,
        "incompleteness_map": {
            "status": "PARTIAL_OPEN_SURFACE",
            "geometry_available": False,
            "unobserved_surface": "UNKNOWN_NOT_FILLED",
        },
    }

    def partial_reconstruction(*_args, **_kwargs):
        raise general.GeneralReconstructionError(
            "POINT_CLOUD_PARTIAL_OPEN_SURFACE:NO_SAFE_TRIANGLES",
            details={"status": "PARTIAL_OPEN_SURFACE", "surface_reconstruction": report},
        )

    monkeypatch.setattr(api, "SMART_RECONSTRUCTION_AVAILABLE", False)
    monkeypatch.setattr(api, "CAD_RECONSTRUCTION_AVAILABLE", True)
    monkeypatch.setattr(general, "reconstruct_arbitrary_scan", partial_reconstruction)

    with TestClient(app, base_url="http://127.0.0.1", headers={"Authorization": f"Bearer {token}"}) as client:
        project = client.post("/api/v1/projects", json={"name": "Partial surface"})
        assert project.status_code == 201, project.text
        project_id = project.json()["id"]
        upload = client.post(
            f"/api/v1/projects/{project_id}/upload?expected_revision=0&filename=points.ply",
            content=payload,
            headers={"Content-Type": "application/octet-stream"},
        )
        assert upload.status_code == 201, upload.text
        asset_id = upload.json()["asset_id"]
        calibrated = client.post(
            f"/api/v1/projects/{project_id}/calibrate",
            json={
                "expected_revision": 1,
                "asset_id": asset_id,
                "scale_mm_per_source_unit": 1.0,
                "reference_id": "independent-measurement",
                "user_confirmed": True,
            },
        )
        assert calibrated.status_code == 200, calibrated.text

        response = client.post(
            f"/api/v1/projects/{project_id}/smart-gpu/reconstruct",
            json={"expected_revision": 2, "asset_id": asset_id, "user_confirmed": True},
        )

    assert response.status_code == 422, response.text
    detail = response.json()["detail"]
    assert detail["code"] == "PARTIAL_OPEN_SURFACE"
    assert detail["surface_topology"]["surface_reconstruction"] == report
    project_root = tmp_path / "workspace" / "project_files" / project_id
    assert not (project_root / "cad").exists()


