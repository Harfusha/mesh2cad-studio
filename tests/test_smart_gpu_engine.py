"""Tests for Smart GPU-Accelerated Scan-to-CAD Engine."""
from __future__ import annotations
import json
from pathlib import Path
import numpy as np
import pytest
import torch

from scan2cad_recovery.gpu_pointcloud import GPUPointCloud, get_torch_device
from scan2cad_recovery.gpu_ransac import GPUMultiPrimitiveRANSAC
from scan2cad_recovery.gpu_metrology import GPUMetrologyInspector
from scan2cad_recovery.vision_assistant import VisionDesignAssistant, snap_to_nominal_dimension
from scan2cad_recovery.smart_cad_engine import SmartGPUEngine, HAS_OCP, sample_analysis_points, validate_step_roundtrip, mesh_surface_topology, _prepare_with_adaptive_detail
from scan2cad_recovery.reconstruction_checkpoints import ReconstructionCheckpointStore
pytestmark = [pytest.mark.integration, pytest.mark.gpu]

FANDISK = Path(__file__).resolve().parents[1] / "fixtures" / "real_scans" / "fandisk.ply"


def test_closed_mesh_detail_retries_from_original_until_deviation_passes():
    vertices = np.arange(18, dtype=np.float64).reshape(6, 3)
    faces = np.array([[0, 1, 2], [3, 4, 5]], dtype=np.int64)
    attempts = []

    def prepare(received_vertices, received_faces, *, max_faces):
        attempts.append((received_vertices, received_faces, max_faces))
        if max_faces < 80_000:
            raise ValueError("SIMPLIFICATION_DEVIATION_TOO_HIGH")
        return {
            "vertices": received_vertices.copy(),
            "faces": received_faces.copy(),
            "deviation": {"kind": "SAMPLED_ESTIMATE", "max_mm": 0.02, "certified": False},
        }

    result = _prepare_with_adaptive_detail(vertices, faces, prepare=prepare)

    assert [attempt[2] for attempt in attempts] == [25_000, 50_000, 80_000]
    assert all(attempt[0] is vertices and attempt[1] is faces for attempt in attempts)
    assert result["face_budget"] == {
        "initial": 25_000,
        "used": 80_000,
        "maximum": 80_000,
        "refinements": 2,
    }
    assert result["deviation"]["certified"] is False


@pytest.mark.parametrize(("voxel_rejection", "quadric_rejection"), [
    ("BOUNDARY_GEOMETRY_CHANGED", None),
    ("MESH_TOPOLOGY_CHANGED", "BOUNDARY_GEOMETRY_CHANGED"),
    ("SIMPLIFICATION_DEVIATION_TOO_HIGH", None),
])
def test_smart_tries_quadric_once_for_voxel_topology_failure(voxel_rejection, quadric_rejection):
    from scan2cad_recovery.mesh_quality_budget import FaceBudgetExhausted

    vertices = np.arange(18, dtype=np.float64).reshape(6, 3)
    faces = np.array([[0, 1, 2], [3, 4, 5]], dtype=np.int64)
    attempts = []

    def prepare(received_vertices, received_faces, *, max_faces, prefer_gpu_cluster=True):
        assert received_vertices is vertices and received_faces is faces
        attempts.append((max_faces, prefer_gpu_cluster))
        if prefer_gpu_cluster:
            error = ValueError("SIMPLIFICATION_DEVIATION_TOO_HIGH")
            error.rejection_reason = voxel_rejection
            raise error
        if quadric_rejection:
            raise ValueError(quadric_rejection)
        return {"vertices": vertices, "faces": faces, "deviation": {"certified": False},
                "reduction_backend": "cpu_quadric"}

    def run():
        return _prepare_with_adaptive_detail(
            vertices, faces, prepare=prepare, before_quadric=lambda: attempts.append("quadric")
        )

    if voxel_rejection == "SIMPLIFICATION_DEVIATION_TOO_HIGH" or quadric_rejection:
        with pytest.raises(FaceBudgetExhausted) as raised:
            run()
        assert raised.value.rejection_reason == voxel_rejection
        assert raised.value.maximum_faces == 80_000
    else:
        result = run()
        assert result["fallback_reason"] == voxel_rejection
        assert result["reduction_backend"] == "cpu_quadric"
        assert result["face_budget"] == {"initial": 25_000, "used": 25_000, "maximum": 25_000, "refinements": 0}
    expected = [(25_000, True), (50_000, True), (80_000, True)]
    if voxel_rejection != "SIMPLIFICATION_DEVIATION_TOO_HIGH":
        expected += ["quadric", (25_000, False)]
    assert attempts == expected


def test_smart_reviewed_mesh_uses_validated_cpu_quadric_after_voxel_failure(monkeypatch):
    import trimesh
    from scan2cad_recovery import mesh_acceleration
    from scan2cad_recovery.scan_cleaning import prepare_reviewed_mesh

    source = trimesh.creation.box(extents=[10, 10, 10])
    for _ in range(7):
        source = source.subdivide()
    assert len(source.faces) > 80_000
    voxel_attempts = []
    prepare_attempts = []
    validation_failures = []

    def invalid_boundary_candidate(vertices, faces, *, max_faces, **_kwargs):
        voxel_attempts.append(max_faces)
        return {
            "vertices": vertices,
            "faces": faces[: max_faces - 1],
            "_source_boundary_edges": np.empty((0, 2), dtype=np.int64),
            "backend": "synthetic",
        }

    def prepare(vertices, faces, *, max_faces, prefer_gpu_cluster=True):
        assert vertices is source.vertices and faces is source.faces
        prepare_attempts.append((max_faces, prefer_gpu_cluster))
        try:
            return prepare_reviewed_mesh(
                vertices,
                faces,
                max_faces=max_faces,
                prefer_gpu_cluster=prefer_gpu_cluster,
            )
        except ValueError as error:
            if prefer_gpu_cluster:
                validation_failures.append(
                    (max_faces, getattr(error, "rejection_reason", str(error)))
                )
            raise

    monkeypatch.setattr(mesh_acceleration, "GPU_MESH_CLUSTER_MIN_FACES", 1)
    monkeypatch.setattr(
        mesh_acceleration, "voxel_cluster_mesh_candidate", invalid_boundary_candidate
    )

    result = _prepare_with_adaptive_detail(
        source.vertices,
        source.faces,
        prepare=prepare,
    )

    assert voxel_attempts == [25_000, 50_000, 80_000]
    assert validation_failures == [
        (25_000, "BOUNDARY_GEOMETRY_CHANGED"),
        (50_000, "BOUNDARY_GEOMETRY_CHANGED"),
        (80_000, "BOUNDARY_GEOMETRY_CHANGED"),
    ]
    assert prepare_attempts == [
        (25_000, True),
        (50_000, True),
        (80_000, True),
        (25_000, False),
    ]
    assert result["reduction_backend"] == "cpu_quadric"
    assert len(result["faces"]) <= 25_000
    assert mesh_surface_topology(result["vertices"], result["faces"])["can_form_solid"]
    assert result["deviation"]["kind"] == "SAMPLED_ESTIMATE"
    assert result["deviation"]["within_limit"] is True
    assert result["deviation"]["certified"] is False


@pytest.mark.parametrize("stop_status", ["PAUSED", "CANCELLED"])
def test_smart_stop_before_quadric_fallback_does_not_run_cpu_prepare(stop_status):
    vertices = np.arange(18, dtype=np.float64).reshape(6, 3)
    faces = np.array([[0, 1, 2], [3, 4, 5]], dtype=np.int64)
    attempts = []

    def prepare(_vertices, _faces, *, max_faces, prefer_gpu_cluster=True):
        attempts.append((max_faces, prefer_gpu_cluster))
        error = ValueError("SIMPLIFICATION_DEVIATION_TOO_HIGH")
        error.rejection_reason = "MESH_TOPOLOGY_CHANGED"
        raise error

    def stop_before_quadric():
        raise RuntimeError(stop_status)

    with pytest.raises(RuntimeError, match=stop_status):
        _prepare_with_adaptive_detail(
            vertices, faces, prepare=prepare, before_quadric=stop_before_quadric
        )

    assert attempts == [(25_000, True), (50_000, True), (80_000, True)]


def test_smart_mesh_refusal_reports_the_guard_that_failed(tmp_path, monkeypatch):
    import trimesh
    from scan2cad_recovery import smart_cad_engine
    from scan2cad_recovery.mesh_quality_budget import FaceBudgetExhausted

    def reject(*_args, **_kwargs):
        raise FaceBudgetExhausted(80_000, rejection_reason="BOUNDARY_GEOMETRY_CHANGED")

    source = tmp_path / "closed.ply"
    trimesh.creation.box(extents=[10, 10, 10]).export(source)
    monkeypatch.setattr(smart_cad_engine, "_prepare_with_adaptive_detail", reject)
    result = SmartGPUEngine(device=torch.device("cpu")).process_and_reconstruct(
        source, tmp_path / "output", enable_design_intent=False
    )

    assert result["status"] == "REVIEW_REQUIRED"
    assert result["reason_code"] == "SIMPLIFICATION_DEVIATION_TOO_HIGH"
    assert result["validation_reason"] == "BOUNDARY_GEOMETRY_CHANGED"
    assert not (tmp_path / "output" / "model.step").exists()


def test_open_mesh_is_not_eligible_for_solid():
    import trimesh
    box = trimesh.creation.box()
    closed = mesh_surface_topology(box.vertices, box.faces)
    opened = mesh_surface_topology(box.vertices, box.faces[:-1])
    assert closed["can_form_solid"] is True
    assert closed["boundary_edges"] == 0
    assert opened["can_form_solid"] is False
    assert opened["boundary_edges"] == 3
    assert len(opened["boundary_preview_mm"]) == 3
    assert all(len(point) == 3 for point in opened["boundary_preview_mm"])


def test_disconnected_closed_meshes_are_not_mislabeled_as_open_surface():
    import trimesh

    first = trimesh.creation.box()
    second = trimesh.creation.box(
        transform=trimesh.transformations.translation_matrix([3.0, 0.0, 0.0])
    )
    combined = trimesh.util.concatenate([first, second])

    topology = mesh_surface_topology(combined.vertices, combined.faces)

    assert topology["boundary_edges"] == 0
    assert topology["component_count"] == 2
    assert topology["closed_component_count"] == 2
    assert topology["all_components_watertight"] is True
    assert topology["can_form_solid"] is False


def test_step_roundtrip_accepts_valid_multi_solid_compound(tmp_path):
    cq = pytest.importorskip("cadquery")
    first = cq.Workplane("XY").box(1.0, 1.0, 1.0).val()
    second = cq.Workplane("XY").box(1.0, 1.0, 1.0).val().translate((3.0, 0.0, 0.0))
    compound = cq.Compound.makeCompound([first, second])
    path = tmp_path / "two-solids.step"

    compound.exportStep(str(path))

    assert len(cq.importers.importStep(str(path)).val().Solids()) == 2
    assert validate_step_roundtrip(path) is True


def test_closed_shell_compound_is_converted_to_all_solids():
    cq = pytest.importorskip("cadquery")
    from scan2cad_recovery.smart_cad_engine import _closed_solid_compound

    first = cq.Workplane("XY").box(1.0, 1.0, 1.0).val().Shells()[0]
    second = cq.Workplane("XY").box(1.0, 1.0, 1.0).val().translate((3.0, 0.0, 0.0)).Shells()[0]
    shells = cq.Compound.makeCompound([first, second])

    result = _closed_solid_compound(shells.wrapped, expected_count=2)

    assert result is not None
    shape, solid_count = result
    assert solid_count == 2
    assert len(shape.Solids()) == 2
    assert shape.isValid()


def test_point_cloud_does_not_invent_a_convex_solid(tmp_path):
    import trimesh
    points = np.array([[0,0,0], [5,0,0], [0,5,0], [0,0,5], [5,5,5]], dtype=float)
    source = tmp_path / 'points.ply'
    trimesh.points.PointCloud(points).export(source)
    out = tmp_path / 'out'
    result = SmartGPUEngine(device=torch.device('cpu')).process_and_reconstruct(source, out)
    assert result['status'] == 'SURFACE_TOPOLOGY_REQUIRED'
    assert result['question']
    assert not (out / 'model.step').exists()


def test_reconstruction_resumes_after_last_persisted_engine_stage(tmp_path):
    import hashlib

    source_hash = hashlib.sha256(FANDISK.read_bytes()).hexdigest()
    checkpoints = ReconstructionCheckpointStore(
        tmp_path / "checkpoints",
        source_sha256=source_hash,
        parameters={"scale_mm": 1.0, "enable_design_intent": True, "dist_thresh_mm": 0.4},
    )
    engine = SmartGPUEngine(device=torch.device("cpu"))
    segment_calls = []

    def segment(*args, **kwargs):
        segment_calls.append(True)
        return []

    engine.ransac.segment_all_primitives = segment

    def interrupt_after_primitives(event):
        if event["type"] == "STAGE_STARTED" and event["stage"] == "design_intent_inferred":
            raise RuntimeError("SIMULATED_RESTART")

    with pytest.raises(RuntimeError, match="SIMULATED_RESTART"):
        engine.process_and_reconstruct(
            FANDISK, tmp_path / "output", checkpoint_store=checkpoints,
            progress_callback=interrupt_after_primitives,
        )
    assert len(segment_calls) == 1
    assert checkpoints.load_latest()[0] == "primitives_segmented"

    resumed_events = []
    engine.ransac.segment_all_primitives = lambda *_args, **_kwargs: pytest.fail(
        "resume repeated RANSAC instead of restoring its checkpoint"
    )
    result = engine.process_and_reconstruct(
        FANDISK, tmp_path / "output", checkpoint_store=checkpoints,
        progress_callback=resumed_events.append,
    )

    assert result["status"]
    assert resumed_events[0]["type"] == "STAGE_RESUMED"
    assert resumed_events[0]["stage"] == "primitives_segmented"
    assert checkpoints.load_latest()[0] == "metrology_complete"


def test_api_point_cloud_candidate_is_reviewable_open_surface(fixture_client):
    import trimesh
    client, root = fixture_client
    pid = client.post('/api/v1/projects', json={'name':'Points'}).json()['id']
    cloud = trimesh.points.PointCloud(trimesh.creation.icosphere(subdivisions=2).vertices).export(file_type='ply')
    upload = client.post(f'/api/v1/projects/{pid}/upload?expected_revision=0&filename=points.ply',
                         content=cloud, headers={'Content-Type':'application/octet-stream'})
    aid = upload.json()['asset_id']
    cal = client.post(f'/api/v1/projects/{pid}/calibrate', json={
        'expected_revision':1, 'asset_id':aid, 'scale_mm_per_source_unit':1.,
        'reference_id':'scanner units', 'user_confirmed':True})
    assert cal.status_code == 200
    response = client.post(f'/api/v1/projects/{pid}/smart-gpu/reconstruct', json={
        'expected_revision':2, 'asset_id':aid, 'user_confirmed':True})
    assert response.status_code == 201
    candidate = response.json()
    assert candidate['status'] == 'CANDIDATE_REQUIRES_REVIEW'
    assert candidate['result_assessment']['geometry_status'] == 'OPEN_SURFACE'
    assert candidate['result_assessment']['user_confirmed'] is False
    validation = candidate['validation']
    assert validation['candidate_kind'] == 'OPEN_SURFACE'
    assert validation['solid_count'] == 0
    reconstruction = validation['point_cloud_surface_reconstruction']
    assert reconstruction['requires_review'] is True
    assert reconstruction['boundary_edge_count'] > 0
    assert reconstruction['nonmanifold_edge_count'] == 0
    assert validation['geometry_evidence']['unknown_regions']
    from scan2cad_recovery.store import Store
    with Store(root).connect() as connection:
        assert connection.execute('SELECT COUNT(*) FROM artifacts WHERE project_id=?',(pid,)).fetchone()[0] == 6


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE required for STEP export")
def test_step_roundtrip_rejects_corrupt_nonempty_file(tmp_path):
    import cadquery as cq
    valid = tmp_path / "valid.step"
    broken = tmp_path / "broken.step"
    cq.Workplane("XY").box(4, 5, 6).val().exportStep(str(valid))
    broken.write_text("not a STEP model", encoding="utf-8")
    assert validate_step_roundtrip(valid) is True
    assert validate_step_roundtrip(broken) is False


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE required for STEP export")
def test_step_roundtrip_accepts_multiple_solids_and_rejects_loose_faces(tmp_path):
    import cadquery as cq
    first = cq.Workplane("XY").box(4, 5, 6).val()
    second = cq.Workplane("XY").transformed(offset=(20, 0, 0)).box(2, 2, 2).val()
    loose_face = cq.Workplane("XY").transformed(offset=(40, 0, 0)).rect(2, 2).val()
    loose_face = cq.Face.makeFromWires(loose_face)

    multiple_path = tmp_path / "multiple.step"
    cq.Compound.makeCompound([first, second]).exportStep(str(multiple_path))
    assert validate_step_roundtrip(multiple_path) is True

    loose_path = tmp_path / "loose.step"
    cq.Compound.makeCompound([first, loose_face]).exportStep(str(loose_path))
    assert validate_step_roundtrip(loose_path) is False


def test_analysis_point_sample_is_bounded_and_repeatable():
    points = np.arange(30_000 * 3, dtype=np.float64).reshape(30_000, 3)

    first = sample_analysis_points(points, max_points=4_096, seed=12345)
    second = sample_analysis_points(points, max_points=4_096, seed=12345)

    assert first.shape == (4_096, 3)
    assert np.array_equal(first, second)
    assert len(np.unique(first[:, 0])) == 4_096


def test_multi_primitive_segmentation_uses_requested_candidate_budget(monkeypatch):
    ransac = GPUMultiPrimitiveRANSAC(device=torch.device("cpu"))
    observed = []

    def record_fit(points, normals=None, *, num_candidates=None, **kwargs):
        observed.append(num_candidates)
        return None

    monkeypatch.setattr(ransac, "fit_plane_batch", record_fit)
    monkeypatch.setattr(ransac, "fit_cylinder_batch", record_fit)
    monkeypatch.setattr(ransac, "fit_sphere_batch", record_fit)

    result = ransac.segment_all_primitives(
        torch.zeros((256, 3)),
        torch.zeros((256, 3)),
        min_inliers=8,
        max_primitives=1,
        num_candidates=64,
    )

    assert result == []
    assert observed == [64, 64, 32]


def test_multi_primitive_segmentation_keeps_positional_distance_threshold(monkeypatch):
    ransac = GPUMultiPrimitiveRANSAC(device=torch.device("cpu"))
    thresholds = []

    def record_fit(points, normals=None, **kwargs):
        thresholds.append(kwargs["dist_thresh"])
        return None

    monkeypatch.setattr(ransac, "fit_plane_batch", record_fit)
    monkeypatch.setattr(ransac, "fit_cylinder_batch", record_fit)
    monkeypatch.setattr(ransac, "fit_sphere_batch", record_fit)
    ransac.segment_all_primitives(torch.zeros((256, 3)), None, 8, 1, 0.25)
    assert thresholds == [0.25, 0.25, 0.25]


def test_gpu_pointcloud_processing():
    device = get_torch_device()
    pts = np.random.randn(200, 3).astype(np.float32)
    # Add outlier
    pts[0] = [100.0, 100.0, 100.0]

    gpu_pc = GPUPointCloud(pts, device=device)
    assert len(gpu_pc) == 200

    filtered = gpu_pc.filter_statistical_outliers(nb_neighbors=15, std_ratio=2.0)
    assert len(filtered) < 200

    normals, curvatures = filtered.estimate_normals(k_neighbors=10)
    assert normals.shape == (len(filtered), 3)
    assert curvatures.shape == (len(filtered),)
    # Normals should be unit length
    lengths = torch.norm(normals, dim=1)
    assert torch.allclose(lengths, torch.ones_like(lengths), atol=1e-3)


def test_gpu_ransac_plane_and_cylinder():
    device = get_torch_device()
    ransac = GPUMultiPrimitiveRANSAC(device=device)

    # Synthetic plane at z = 5.0
    x = np.linspace(-10, 10, 20)
    y = np.linspace(-10, 10, 20)
    gx, gy = np.meshgrid(x, y)
    plane_pts = np.stack([gx.flatten(), gy.flatten(), np.full_like(gx.flatten(), 5.0)], axis=-1)
    t_pts = torch.from_numpy(plane_pts.astype(np.float32)).to(device)

    plane = ransac.fit_plane_batch(t_pts, dist_thresh=0.1)
    assert plane is not None
    assert plane["type"] == "PLANE"
    assert plane["inlier_count"] >= 350
    assert abs(abs(plane["normal"][2]) - 1.0) < 0.05

    # Synthetic cylinder along Z axis with radius 10.0
    theta = np.linspace(0, 2 * np.pi, 50, endpoint=False)
    z = np.linspace(0, 30, 20)
    g_th, g_z = np.meshgrid(theta, z)
    cyl_x = 10.0 * np.cos(g_th.flatten())
    cyl_y = 10.0 * np.sin(g_th.flatten())
    cyl_z = g_z.flatten()
    cyl_pts = np.stack([cyl_x, cyl_y, cyl_z], axis=-1)
    # Normals pointing outward
    cyl_norm = np.stack([np.cos(g_th.flatten()), np.sin(g_th.flatten()), np.zeros_like(cyl_z)], axis=-1)

    t_cyl_pts = torch.from_numpy(cyl_pts.astype(np.float32)).to(device)
    t_cyl_norm = torch.from_numpy(cyl_norm.astype(np.float32)).to(device)

    cyl = ransac.fit_cylinder_batch(t_cyl_pts, t_cyl_norm, dist_thresh=0.2)
    assert cyl is not None
    assert cyl["type"] == "CYLINDER"
    assert abs(cyl["radius"] - 10.0) < 0.5


def test_cylinder_fit_avoids_per_candidate_syncs_for_realistic_cloud(monkeypatch):
    device = get_torch_device()
    ransac = GPUMultiPrimitiveRANSAC(device=device)
    theta = np.linspace(0, 2 * np.pi, 120, endpoint=False, dtype=np.float32)
    z = np.linspace(0, 70, 100, dtype=np.float32)
    grid_theta, grid_z = np.meshgrid(theta, z)
    flat_theta = grid_theta.ravel()
    points = np.stack((10 * np.cos(flat_theta), 10 * np.sin(flat_theta), grid_z.ravel()), axis=1)
    normals = np.stack((np.cos(flat_theta), np.sin(flat_theta), np.zeros_like(flat_theta)), axis=1)
    tensor_points = torch.from_numpy(points.astype(np.float32)).to(device)
    tensor_normals = torch.from_numpy(normals.astype(np.float32)).to(device)

    original_item = torch.Tensor.item
    item_calls = 0

    def count_item(tensor):
        nonlocal item_calls
        item_calls += 1
        return original_item(tensor)

    monkeypatch.setattr(torch.Tensor, "item", count_item)
    result = ransac.fit_cylinder_batch(tensor_points, tensor_normals, dist_thresh=0.2)

    assert result is not None
    assert result["inlier_count"] == 12_000
    assert result["radius"] == pytest.approx(10.0, abs=0.1)
    assert item_calls <= 20


def test_vision_assistant_nominal_snapping():
    assert snap_to_nominal_dimension(19.96) == 20.0
    assert snap_to_nominal_dimension(4.98) == 5.0
    assert snap_to_nominal_dimension(79.91) == 80.0
    assert snap_to_nominal_dimension(12.03) == 12.0

    va = VisionDesignAssistant()
    prims = [
        {"type": "CYLINDER", "radius": 9.98, "height": 49.95, "axis": [0.01, 0.0, 0.999]},
        {"type": "PLANE", "normal": [0.02, 0.999, 0.0], "offset_d": 15.002},
    ]
    refined = va.infer_design_intent(prims, enable_nominal_snapping=True)
    assert refined[0]["observed_diameter_mm"] == pytest.approx(19.96)
    assert refined[0]["nominal_diameter_proposal_mm"] == 20.0
    assert refined[0]["radius"] == 9.98
    assert refined[0]["observed_height_mm"] == 49.95
    assert refined[0]["nominal_height_proposal_mm"] == 50.0
    assert refined[0]["axis"] == [0.01, 0.0, 0.999]
    assert refined[0]["nominal_axis_proposal"] == [0.0, 0.0, 1.0]
    assert refined[1]["normal"] == [0.02, 0.999, 0.0]
    assert refined[1]["nominal_axis_proposal"] == [0.0, 1.0, 0.0]


def test_gpu_metrology_inspector(tmp_path):
    device = get_torch_device()
    inspector = GPUMetrologyInspector(device=device)

    # 1 quad = 2 triangles at z=0
    cad_v = np.array([[-10, -10, 0], [10, -10, 0], [10, 10, 0], [-10, 10, 0]], dtype=np.float32)
    cad_f = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.int64)

    # Scan points slightly offset by 0.02 mm
    scan_p = np.array([[0, 0, 0.02], [5, 5, 0.02], [-5, -5, 0.02]], dtype=np.float32)

    res = inspector.compute_deviation(scan_p, cad_v, cad_f)
    assert res["status"] == "DEVIATION_ESTIMATE"
    assert res["result_kind"] == "GEOMETRIC_DEVIATION_ESTIMATE"
    assert res["calibrated"] is False
    assert res["certified"] is False
    assert res["metrological_grade"] is None
    assert res["rms_deviation_mm"] < 0.05
    assert res["within_tolerance_50um_percent"] == 100.0

    ply_path = tmp_path / "test_heatmap.ply"
    inspector.export_colored_deviation_ply(scan_p, res["colors_rgb"], ply_path)
    assert ply_path.is_file()
    assert ply_path.stat().st_size > 50


def test_only_roundtripped_watertight_solid_reports_volume():
    from scan2cad_recovery.smart_cad_engine import _validated_volume_mm3

    assert _validated_volume_mm3(12.5, "SOLID_WATERTIGHT", True, 1) == 12.5
    assert _validated_volume_mm3(12.5, "OPEN_SURFACE", True, 0) is None
    assert _validated_volume_mm3(12.5, "SHELL_SEWED", True, 0) is None
    assert _validated_volume_mm3(12.5, "SOLID_WATERTIGHT", False, 1) is None
    assert _validated_volume_mm3(12.5, "SOLID_WATERTIGHT", True, 0) is None


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE required for STEP export")
def test_smart_gpu_pipeline_fandisk(tmp_path, monkeypatch):
    if not FANDISK.is_file():
        pytest.skip("Fandisk scan fixture not downloaded")

    from scan2cad_recovery import smart_cad_engine

    worker_results = []
    run_worker = smart_cad_engine._run_smart_solid_worker

    def observe_worker(*args, **kwargs):
        result = run_worker(*args, **kwargs)
        worker_results.append(result)
        return result

    monkeypatch.setattr(smart_cad_engine, "_run_smart_solid_worker", observe_worker)
    engine = SmartGPUEngine()
    out = tmp_path / "smart_fandisk_out"
    res = engine.process_and_reconstruct(FANDISK, out, scale_mm=1.0)

    assert res["status"] == "SUCCESS"
    assert len(worker_results) == 1
    assert worker_results[0]["solid_status"] == "SOLID_WATERTIGHT"
    assert worker_results[0]["solid_count"] > 0
    assert res["volume_mm3"] > 0
    assert (out / "model.step").is_file()
    assert (out / "model.step").stat().st_size > 1000
    assert (out / "model.stl").is_file()
    assert (out / "model.cad.json").is_file()
    assert (out / "deviation_report.json").is_file()
    assert (out / "deviation_heatmap.ply").is_file()

    validation = json.loads((out / "validation.json").read_text(encoding="utf-8"))
    assert validation["simplification_deviation"] == res["simplification_deviation"]
    assert validation["simplification_face_budget"] == res["simplification_face_budget"]
    assert validation["mesh_simplification"]["reduction_backend"] == res["mesh_simplification"]["reduction_backend"]

    dev_data = json.loads((out / "deviation_report.json").read_text(encoding="utf-8"))
    assert "rms_deviation_mm" in dev_data
    assert dev_data["metrological_grade"] is None
    assert dev_data["calibrated"] is False
    assert dev_data["certified"] is False
    assert dev_data["point_count"] > 0


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE required for STEP export")
def test_api_open_surface_reports_reason_without_publishing(fixture_client, monkeypatch):
    if not FANDISK.is_file():
        pytest.skip("Fandisk scan fixture not downloaded")
    client, root = fixture_client
    pid = client.post('/api/v1/projects', json={'name': 'Open surface'}).json()['id']
    upload = client.post(f'/api/v1/projects/{pid}/upload?expected_revision=0&filename=fandisk.ply',
                         content=FANDISK.read_bytes(), headers={'Content-Type': 'application/octet-stream'})
    aid = upload.json()['asset_id']
    cal = client.post(f'/api/v1/projects/{pid}/calibrate', json={
        'expected_revision': 1, 'asset_id': aid, 'scale_mm_per_source_unit': 1.0,
        'reference_id': 'measured reference', 'user_confirmed': True})
    assert cal.status_code == 200

    class OpenEngine:
        def process_and_reconstruct(self, source, output, **kwargs):
            output.mkdir(parents=True)
            (output / 'validation.json').write_text(json.dumps({'surface_topology': {'boundary_edges': 12, 'boundary_preview_mm': [[1, 2, 3]]}}))
            return {'status': 'OPEN_SURFACE'}

    monkeypatch.setattr('scan2cad_recovery.smart_cad_engine.SmartGPUEngine', OpenEngine)
    response = client.post(f'/api/v1/projects/{pid}/smart-gpu/reconstruct', json={
        'expected_revision': 2, 'asset_id': aid, 'user_confirmed': True})
    assert response.status_code == 422
    assert response.json()['detail']['code'] == 'OPEN_SURFACE'
    assert response.json()['detail']['surface_topology']['boundary_edges'] == 12
    assert response.json()['detail']['surface_topology']['boundary_preview_mm'] == [[1, 2, 3]]
    assert response.json()['detail']['scale_mm_per_source_unit'] == 1.0
    from scan2cad_recovery.store import Store
    with Store(root).connect() as connection:
        assert connection.execute('SELECT revision FROM projects WHERE id=?', (pid,)).fetchone()['revision'] == 2
        assert connection.execute('SELECT COUNT(*) FROM artifacts WHERE project_id=?', (pid,)).fetchone()[0] == 0


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE required for STEP export")
def test_api_smart_gpu_reconstruct_endpoint(fixture_client):
    if not FANDISK.is_file():
        pytest.skip("Fandisk scan fixture not downloaded")

    client, root = fixture_client
    # 1. Create project
    proj_resp = client.post("/api/v1/projects", json={"name": "Smart GPU API Test"})
    assert proj_resp.status_code == 201, proj_resp.text
    pid = proj_resp.json()["id"]

    # 2. Upload real fandisk PLY
    upload_resp = client.post(
        f"/api/v1/projects/{pid}/upload?expected_revision=0&filename=fandisk.ply",
        content=FANDISK.read_bytes(),
        headers={"Content-Type": "application/octet-stream"},
    )
    assert upload_resp.status_code == 201, upload_resp.text
    aid = upload_resp.json()["asset_id"]

    # 3. Calibrate
    cal_resp = client.post(
        f"/api/v1/projects/{pid}/calibrate",
        json={
            "expected_revision": 1,
            "asset_id": aid,
            "scale_mm_per_source_unit": 1.0,
            "reference_id": "fandisk-mm-direct",
            "user_confirmed": True,
        },
    )
    assert cal_resp.status_code == 200, cal_resp.text

    # 4. Trigger Smart GPU Reconstruction & Metrology
    smart_resp = client.post(
        f"/api/v1/projects/{pid}/smart-gpu/reconstruct",
        json={
            "expected_revision": 2,
            "asset_id": aid,
            "user_confirmed": True,
            "enable_design_intent": True,
        },
    )
    assert smart_resp.status_code == 201, smart_resp.text
    data = smart_resp.json()
    assert "candidate_id" in data
    assert "model.step" in data["artifacts"]
    assert "model.stl" in data["artifacts"]
    assert "deviation_heatmap.ply" in data["artifacts"]
    assert "metrology" in data
    assert "metrological_grade" in data["metrology"]

    # 5. Download STEP and Heatmap artifacts
    step_resp = client.get(data["artifacts"]["model.step"]["url"])
    assert step_resp.status_code == 200
    assert len(step_resp.content) > 10_000

    heatmap_resp = client.get(data["artifacts"]["deviation_heatmap.ply"]["url"])
    assert heatmap_resp.status_code == 200
    assert len(heatmap_resp.content) > 5_000

    # 6. Test all-in-one ZIP bundle export
    cid = data["candidate_id"]
    zip_resp = client.get(f"/api/v1/projects/{pid}/cad/candidates/{cid}/bundle.zip")
    assert zip_resp.status_code == 200
    assert zip_resp.headers["content-type"] == "application/zip"
    import io, zipfile
    with zipfile.ZipFile(io.BytesIO(zip_resp.content)) as zf:
        namelist = zf.namelist()
        assert "model.step" in namelist
        assert "model.stl" in namelist
        assert "model.cad.json" in namelist
        assert "deviation_report.json" in namelist
        assert "deviation_heatmap.ply" in namelist
        assert zf.getinfo("model.step").file_size > 10_000
