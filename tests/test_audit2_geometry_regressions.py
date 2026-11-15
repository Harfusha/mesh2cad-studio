import numpy as np
import pytest
pytestmark = [pytest.mark.gpu, pytest.mark.slow]
torch = pytest.importorskip("torch")
from pathlib import Path

from scan2cad_recovery.gpu_metrology import GPUMetrologyInspector, point_triangle_distance
from scan2cad_recovery.gpu_pointcloud import GPUPointCloud, gpu_pairwise_dist
from scan2cad_recovery.gpu_ransac import GPUMultiPrimitiveRANSAC
from scan2cad_recovery.importers import MAX_TRIANGLES, ScanError, read_ply
from scan2cad_recovery.pointcloud_surface import _candidate_pivot_radii, _local_spacing_profile
from scan2cad_recovery.vision_assistant import VisionDesignAssistant
from scan2cad_recovery.model_manager import LlamaServerLifecycle, ModelEntry, ModelRegistry, VramBudget


def test_point_triangle_distance_uses_nearest_edge_and_handles_degeneracy():
    triangle = np.array([[0.0, 0.0, 0.0], [10.0, 0.0, 0.0], [0.0, 10.0, 0.0]])
    assert point_triangle_distance(np.array([5.0, -1.0, 0.0]), triangle) == pytest.approx(1.0)
    assert point_triangle_distance(np.array([2.0, 2.0, 3.0]), triangle) == pytest.approx(3.0)
    line_triangle = np.array([[0.0, 0.0, 0.0], [10.0, 0.0, 0.0], [5.0, 0.0, 0.0]])
    assert point_triangle_distance(np.array([5.0, 2.0, 0.0]), line_triangle) == pytest.approx(2.0)


def test_deviation_search_does_not_miss_long_triangle_with_distant_centroid():
    vertices = []
    faces = []
    for _ in range(8):
        base = len(vertices)
        vertices.extend([[0.1, 0.0, 0.0], [0.1, 0.01, 0.0], [0.1, 0.0, 0.01]])
        faces.append([base, base + 1, base + 2])
    base = len(vertices)
    vertices.extend([[0.0, 0.0, 0.001], [1000.0, 0.0, 0.0], [0.0, 1000.0, 0.0]])
    faces.append([base, base + 1, base + 2])

    result = GPUMetrologyInspector(device=torch.device("cpu")).compute_deviation(
        np.array([[0.0, 0.0, 0.0]]), np.asarray(vertices), np.asarray(faces), chunk_size=1
    )
    assert result["distances"][0] == pytest.approx(0.001, abs=1e-6)
    assert result["verified_bounds"] is True


def test_exact_deviation_matches_brute_force_and_is_translation_order_invariant():
    rng = np.random.default_rng(2413)
    vertices = rng.normal(size=(60, 3))
    faces = np.arange(60).reshape(-1, 3)
    points = rng.normal(size=(9, 3))
    inspector = GPUMetrologyInspector(device=torch.device("cpu"))
    direct = inspector.compute_deviation(points, vertices, faces, chunk_size=3)["distances"]
    expected = np.array([
        min(point_triangle_distance(point, vertices[face]) for face in faces)
        for point in points
    ])
    np.testing.assert_allclose(direct, expected, rtol=1e-12, atol=1e-12)

    order = rng.permutation(len(faces))
    shifted = inspector.compute_deviation(
        points + np.array([1e6, -2e6, 3e6]),
        vertices + np.array([1e6, -2e6, 3e6]),
        faces[order],
        chunk_size=2,
    )["distances"]
    np.testing.assert_allclose(shifted, direct, rtol=1e-8, atol=1e-8)


def test_ply_ascii_face_records_are_complete_and_indexed(tmp_path):
    ply = tmp_path / "triangle_ascii.ply"
    ply.write_text(
        "ply\nformat ascii 1.0\nelement face 1\n"
        "property list uchar int vertex_indices\nelement vertex 3\n"
        "property float x\nproperty float y\nproperty float z\nend_header\n"
        "3 0 1 2\n0 0 0\n1 0 0\n0 1 0\n",
        encoding="ascii",
    )
    np.testing.assert_array_equal(read_ply(ply), [[0, 0, 0], [1, 0, 0], [0, 1, 0]])

    ply.write_text(ply.read_text(encoding="ascii").replace("3 0 1 2", "3 0 1 9"), encoding="ascii")
    with pytest.raises(ScanError, match="INVALID_PLY_FACE_INDEX"):
        read_ply(ply)

    ply.write_text(ply.read_text(encoding="ascii").replace("3 0 1 9", "4 0 1 2 0"), encoding="ascii")
    with pytest.raises(ScanError, match="UNSUPPORTED_PLY_POLYGON"):
        read_ply(ply)

    ply.write_text(ply.read_text(encoding="ascii").replace("4 0 1 2 0", "-1"), encoding="ascii")
    with pytest.raises(ScanError, match="INVALID_PLY_RECORD"):
        read_ply(ply)


def test_ply_vertex_only_and_face_count_limit(tmp_path):
    ply = tmp_path / "vertices_only.ply"
    vertex_header = (
        "ply\nformat ascii 1.0\nelement vertex 3\n"
        "property float x\nproperty float y\nproperty float z\nend_header\n"
    )
    ply.write_text(vertex_header + "0 0 0\n1 0 0\n0 1 0\n", encoding="ascii")
    assert read_ply(ply).shape == (3, 3)

    ply.write_text(
        vertex_header.replace("element vertex 3", f"element face {MAX_TRIANGLES + 1}\n"
                              "property list uchar int vertex_indices\nelement vertex 3")
        + "0 0 0\n1 0 0\n0 1 0\n",
        encoding="ascii",
    )
    with pytest.raises(ScanError, match="TRIANGLE_COUNT_LIMIT"):
        read_ply(ply)


def test_ply_binary_truncated_face_and_duplicate_properties_rejected(tmp_path):
    ply = tmp_path / "triangle_binary.ply"
    header = (
        b"ply\nformat binary_little_endian 1.0\nelement vertex 3\n"
        b"property float x\nproperty float y\nproperty float z\n"
        b"element face 1\nproperty list uchar int vertex_indices\nend_header\n"
    )
    vertices = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype="<f4").tobytes()
    ply.write_bytes(header + vertices + b"\x03" + np.array([0, 1, 2], dtype="<i4").tobytes())
    np.testing.assert_array_equal(read_ply(ply), [[0, 0, 0], [1, 0, 0], [0, 1, 0]])

    ply.write_bytes(header + vertices + b"\x03\x00\x00")
    with pytest.raises(ScanError, match="INVALID_PLY_RECORD"):
        read_ply(ply)

    ply.write_bytes(header.replace(b"property float x\n", b"property float x\nproperty float x\n") + vertices + b"\x03\x00\x00\x00\x01\x00\x00\x00\x02\x00\x00\x00")
    with pytest.raises(ScanError, match="DUPLICATE_PLY_PROPERTY"):
        read_ply(ply)


def test_normals_do_not_assume_a_virtual_camera_and_can_use_known_viewpoint():
    xy = np.array([(x, y) for x in range(4) for y in range(4)], dtype=np.float32)
    points = np.column_stack((xy, np.full(len(xy), 2000, dtype=np.float32)))

    unoriented = GPUPointCloud(points, device=torch.device("cpu"))
    normals, _ = unoriented.estimate_normals(k_neighbors=8)
    assert float(normals[:, 2].mean()) > 0.99
    assert unoriented.normal_orientation == "NEIGHBOR_CONSISTENT_UNORIENTED"
    assert unoriented.normal_orientation_uncertainty == "GLOBAL_SIGN_UNRESOLVED"
    assert float(unoriented.normal_orientation_confidence.min()) >= 0.0

    viewed = GPUPointCloud(points, device=torch.device("cpu"))
    camera_normals, _ = viewed.estimate_normals(k_neighbors=8, viewpoint=(0.0, 0.0, 2010.0))
    assert float(camera_normals[:, 2].mean()) > 0.99
    assert viewed.normal_orientation == "VIEWPOINT_ORIENTED"
    assert "VIEWPOINT_CALIBRATION_UNVERIFIED" in viewed.normal_orientation_uncertainty


@pytest.mark.parametrize("device_name", ["cpu"] + (["cuda"] if torch.cuda.is_available() else []))
def test_normals_follow_calibrated_views_for_rotated_scans_and_keep_symmetric_sign_unknown(device_name):
    axis = np.linspace(-3.0, 3.0, 9)
    xy = np.array([(x, y) for x in axis for y in axis], dtype=np.float64)
    plane = np.column_stack((xy, np.zeros(len(xy))))
    angle_y, angle_z = np.deg2rad(37.0), np.deg2rad(23.0)
    rotate_y = np.array([[np.cos(angle_y), 0.0, np.sin(angle_y)],
                         [0.0, 1.0, 0.0],
                         [-np.sin(angle_y), 0.0, np.cos(angle_y)]])
    rotate_z = np.array([[np.cos(angle_z), -np.sin(angle_z), 0.0],
                         [np.sin(angle_z), np.cos(angle_z), 0.0],
                         [0.0, 0.0, 1.0]])
    rotation = rotate_z @ rotate_y
    origin = np.array([1_000_000.0, 10_000.0, -10_000.0])
    points = plane @ rotation.T + origin
    expected_normal = rotation @ np.array([0.0, 0.0, 1.0])

    device = torch.device(device_name)
    front = GPUPointCloud(points, device=device)
    front_normals, _ = front.estimate_normals(
        k_neighbors=8, viewpoint=origin + expected_normal * 50.0,
    )
    back = GPUPointCloud(points, device=device)
    back_normals, _ = back.estimate_normals(
        k_neighbors=8, viewpoint=origin - expected_normal * 50.0,
    )

    expected_normal_t = torch.tensor(expected_normal, device=device, dtype=front_normals.dtype)
    assert float((front_normals.mean(dim=0) * expected_normal_t).sum()) > 0.99
    assert float((back_normals.mean(dim=0) * expected_normal_t).sum()) < -0.99
    assert front.normal_orientation_uncertainty.startswith("VIEWPOINT_CALIBRATION_UNVERIFIED")

    index = np.arange(162, dtype=np.float64)
    z = 1.0 - 2.0 * (index + 0.5) / len(index)
    angle = index * (np.pi * (3.0 - np.sqrt(5.0)))
    radius = np.sqrt(1.0 - z * z)
    sphere = np.column_stack((radius * np.cos(angle), radius * np.sin(angle), z))
    symmetric = GPUPointCloud(sphere, device=device)
    symmetric.estimate_normals(k_neighbors=12)
    assert symmetric.normal_orientation_uncertainty == "GLOBAL_SIGN_UNRESOLVED"
    assert symmetric.normal_orientation == "NEIGHBOR_CONSISTENT_UNORIENTED"


def test_nominal_inference_never_fabricates_missing_cylinder_measurements():
    primitive = {"type": "CYLINDER", "axis": [0.0, 0.0, 1.0]}

    inferred = VisionDesignAssistant().infer_design_intent([primitive])[0]

    assert "observed_diameter_mm" not in inferred
    assert "nominal_diameter_proposal_mm" not in inferred
    assert "observed_height_mm" not in inferred
    assert "nominal_height_proposal_mm" not in inferred
    assert inferred["diameter_status"] == "OBSERVATION_MISSING"
    assert inferred["height_status"] == "OBSERVATION_MISSING"
    assert inferred["requires_confirmation"] is True


def test_nominal_inference_preserves_measurements_and_separates_proposals():
    primitive = {"type": "CYLINDER", "radius": 2.4, "height": 9.92, "axis": [0.0, 0.0, 1.0]}

    inferred = VisionDesignAssistant().infer_design_intent([primitive])[0]

    assert inferred["radius"] == pytest.approx(2.4)
    assert inferred["height"] == pytest.approx(9.92)
    assert inferred["observed_diameter_mm"] == pytest.approx(4.8)
    assert inferred["nominal_diameter_proposal_mm"] == pytest.approx(5.0)
    assert inferred["diameter_delta_mm"] == pytest.approx(0.2)
    assert inferred["observed_height_mm"] == pytest.approx(9.92)
    assert inferred["nominal_height_proposal_mm"] == pytest.approx(10.0)
    assert inferred["requires_confirmation"] is True


def test_nominal_inference_marks_nonfinite_sphere_radius_invalid():
    inferred = VisionDesignAssistant().infer_design_intent([{"type": "SPHERE", "radius": float("nan")}])[0]

    assert inferred["diameter_status"] == "INVALID_OBSERVATION"
    assert "observed_diameter_mm" not in inferred
    assert "nominal_diameter_proposal_mm" not in inferred
    assert inferred["requires_confirmation"] is True


def test_nominal_inference_marks_missing_sphere_radius_unresolved():
    inferred = VisionDesignAssistant().infer_design_intent([{"type": "SPHERE"}])[0]

    assert inferred["diameter_status"] == "OBSERVATION_MISSING"
    assert "observed_diameter_mm" not in inferred
    assert "nominal_diameter_proposal_mm" not in inferred
    assert inferred["requires_confirmation"] is True


@pytest.mark.parametrize("normal", [[0.0, 0.0, 0.0], [float("nan"), 0.0, 1.0]])
def test_degenerate_plane_normal_requires_review_without_axis_inference(normal):
    inferred = VisionDesignAssistant().infer_design_intent(
        [{"type": "PLANE", "normal": normal}]
    )[0]

    assert inferred["normal_status"] == "DEGENERATE_NORMAL"
    assert inferred["nominal_axis_proposal"] is None
    assert inferred["requires_confirmation"] is True


def test_mixed_density_spacing_profiles_seed_bounded_local_pivot_radii():
    dense = np.array([
        [x * 0.1, y * 0.1, z * 0.1]
        for x in range(5) for y in range(5) for z in range(5)
    ])
    sparse = np.array([
        [10.0 + x * 0.4, y * 0.4, z * 0.4]
        for x in range(5) for y in range(5) for z in range(5)
    ])
    cloud = np.vstack((dense, sparse))
    neighbor_distances, profile = _local_spacing_profile(cloud)
    diagonal = float(np.linalg.norm(np.ptp(cloud, axis=0)))

    radii = _candidate_pivot_radii(neighbor_distances, profile, diagonal)

    assert profile["p90_to_p10_ratio"] >= 3.9
    assert len(profile["density_regions"]) == 2
    assert radii.radii == tuple(sorted(set(radii.radii)))
    assert len(radii.radii) <= radii.candidate_budget
    assert radii.candidate_count_before_budget >= len(radii.radii)
    for region in profile["density_regions"]:
        assert any(np.isclose(radius, region["suggested_pivot_radius_mm"]) for radius in radii.radii)
    assert max(radii.radii) < diagonal * 0.12


def test_orthographic_depth_maps_are_order_independent_for_occluded_points():
    points = np.array([[0.0, 0.0, 1.0], [0.0, 0.0, 3.0], [1.0, 1.0, 2.0]])
    assistant = VisionDesignAssistant()
    forward = assistant.render_orthographic_depth_maps(points, resolution=8)
    reverse = assistant.render_orthographic_depth_maps(points[::-1], resolution=8)

    for name in forward:
        np.testing.assert_array_equal(forward[name], reverse[name])
    metadata = assistant.last_projection_metadata["top_xy"]
    assert metadata["depth_convention"] == "MAX_Z"
    assert metadata["valid_pixel_mask"].any()


def test_model_runtime_fallbacks_resolve_under_current_user_paths(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "AppData" / "Local"))
    monkeypatch.setattr("scan2cad_recovery.model_manager.shutil.which", lambda _: None)
    root = tmp_path / "workspace"
    root.mkdir()

    ollama_server = tmp_path / "AppData" / "Local" / "Programs" / "Ollama" / "lib" / "ollama" / "llama-server.exe"
    ollama_server.parent.mkdir(parents=True)
    ollama_server.write_bytes(b"stub")
    local_ai_model = tmp_path / ".local-ai-hub" / "state" / "models" / "llama.cpp" / "nvfp4.gguf"
    local_ai_model.parent.mkdir(parents=True)
    local_ai_model.write_bytes(b"stub")

    lifecycle = LlamaServerLifecycle(root=root)
    assert lifecycle.server_bin == ollama_server.resolve()
    assert lifecycle.model_path == local_ai_model.resolve()


def test_unimplemented_runtime_benchmark_does_not_return_synthetic_success(monkeypatch):
    registry = ModelRegistry()
    registry.register(ModelEntry(model_id="offline-llama", runtime="llama.cpp", model_path="model.gguf"))
    monkeypatch.setattr(registry, "probe_llama_server", lambda: {"online": False})
    result = registry.benchmark_model("offline-llama")
    assert result["success"] is False
    assert result["measured"] is False
    assert result["availability"] is False
    assert result["error_kind"] == "RUNTIME_UNAVAILABLE"


def test_ollama_model_must_be_installed_before_benchmarking(monkeypatch):
    registry = ModelRegistry()
    entry = ModelEntry(model_id="test-ollama", runtime="ollama", model_path="missing-model:latest")
    registry.register(entry)
    monkeypatch.setattr(registry, "probe_ollama", lambda: {"online": True})
    monkeypatch.setattr(registry, "list_installed_ollama_models", lambda: ["other-model:latest"])
    monkeypatch.setattr(registry, "query_llm", lambda *args, **kwargs: pytest.fail("must not use fallback inference"))
    result = registry.benchmark_model(entry.model_id)
    assert result["availability"] is False
    assert result["measured"] is False
    assert result["error_kind"] == "MODEL_NOT_INSTALLED"


def test_ollama_runtime_online_does_not_verify_missing_default_model(monkeypatch):
    registry = ModelRegistry()
    monkeypatch.setattr(registry, "probe_llama_server", lambda: {"online": False})
    monkeypatch.setattr(registry, "probe_ollama", lambda: {"online": True})
    monkeypatch.setattr(registry, "list_installed_ollama_models", lambda: ["another-model:latest"])
    assert registry.get_verified_model().model_id == "deterministic-rule-engine"


def test_vram_budget_unknown_default_and_current_usage_are_conservative():
    assert VramBudget().device_name == "UNKNOWN"
    assert not VramBudget().can_fit_model(1)
    busy = VramBudget(
        total_vram_mb=10_000,
        gui_reserve_mb=2_000,
        usable_budget_mb=8_000,
        current_used_mb=7_000,
        device_name="test GPU",
    )
    assert not busy.can_fit_model(2_000)


def test_pairwise_distance_refuses_unbounded_dense_output(monkeypatch):
    points = torch.empty((3000, 3), dtype=torch.float32)
    monkeypatch.setattr(torch, "matmul", lambda *args, **kwargs: pytest.fail("dense allocation attempted"))
    with pytest.raises(ValueError, match="PAIRWISE_DISTANCE_RESOURCE_LIMIT"):
        gpu_pairwise_dist(points, points)


def test_deviation_edge_distance_reports_exact_cpu_bounds():
    inspector = GPUMetrologyInspector(device=torch.device("cpu"))
    result = inspector.compute_deviation(
        np.array([[5.0, -1.0, 0.0]], dtype=np.float64),
        np.array([[0.0, 0.0, 0.0], [10.0, 0.0, 0.0], [0.0, 10.0, 0.0]]),
        np.array([[0, 1, 2]]),
    )
    assert result["distances"][0] == pytest.approx(1.0, abs=1e-5)
    assert result["distance_kind"] == "EXACT_POINT_TO_TRIANGLE"
    assert result["algorithm"] == "CPU_CENTROID_BOUNDS_CKDTREE"
    assert result["verified_bounds"] is True
    shifted = inspector.compute_deviation(
        np.array([[1_000_005.0, -999_001.0, 500_000.0]], dtype=np.float64),
        np.array([[1_000_000.0, -999_000.0, 500_000.0],
                  [1_000_010.0, -999_000.0, 500_000.0],
                  [1_000_000.0, -998_990.0, 500_000.0]], dtype=np.float64),
        np.array([[0, 1, 2]]),
        chunk_size=1,
    )
    assert shifted["distances"][0] == pytest.approx(1.0, abs=1e-5)
    assert shifted["local_coordinate_origin_mm"] == pytest.approx([1_000_003.3333333334, -998_996.6666666666, 500_000.0])


def test_sphere_fit_uses_four_points_and_is_repeatable_after_large_translation():
    index = torch.arange(240, dtype=torch.float64)
    z = 1.0 - 2.0 * (index + 0.5) / len(index)
    angle = index * (np.pi * (3.0 - np.sqrt(5.0)))
    radial = torch.sqrt(1.0 - z.square())
    unit = torch.stack((radial * torch.cos(angle), radial * torch.sin(angle), z), dim=1)
    center = torch.tensor([10000.0, -20000.0, 30000.0], dtype=torch.float64)
    points = center + 20.0 * unit
    fitter = GPUMultiPrimitiveRANSAC(device=torch.device("cpu"))

    first = fitter.fit_sphere_batch(points, num_candidates=512, dist_thresh=0.05)
    second = fitter.fit_sphere_batch(points, num_candidates=512, dist_thresh=0.05)

    assert first is not None and second is not None
    assert first["center"] == pytest.approx(center.tolist(), abs=1e-6)
    assert first["radius"] == pytest.approx(20.0, abs=1e-6)
    assert first["center"] == second["center"]
    assert first["radius"] == pytest.approx(second["radius"], abs=1e-12)
    assert first["algorithm_version"] == "sphere-v2"


def test_plane_rms_matches_refined_plane_not_initial_hypothesis():
    x, y = torch.meshgrid(torch.linspace(-10, 10, 20), torch.linspace(-8, 8, 18), indexing="ij")
    z = 2.0 + 0.002 * torch.sin(x * 0.7) * torch.cos(y * 0.4)
    points = torch.stack((x.flatten(), y.flatten(), z.flatten()), dim=1)
    fit = GPUMultiPrimitiveRANSAC(device=torch.device("cpu")).fit_plane_batch(
        points, num_candidates=256, dist_thresh=0.02
    )
    assert fit is not None
    normal = torch.tensor(fit["normal"], dtype=points.dtype)
    residual = points @ normal + fit["offset_d"]
    expected = torch.sqrt(torch.mean(residual[fit["inlier_mask"]].square())).item()
    assert fit["rms_error"] == pytest.approx(expected, abs=1e-7)


def test_depth_maps_use_order_independent_visible_depth_and_record_mask():
    assistant = VisionDesignAssistant()
    points = np.array([[0.0, 0.0, 0.0], [0.0, 0.0, 10.0], [10.0, 10.0, 0.0]])
    forward = assistant.render_orthographic_depth_maps(points, resolution=8)
    forward_meta = assistant.last_projection_metadata["top_xy"]
    reverse = assistant.render_orthographic_depth_maps(points[::-1], resolution=8)
    assert np.array_equal(forward["top_xy"], reverse["top_xy"])
    assert forward["top_xy"][0, 0] == pytest.approx(1.1)
    assert forward_meta["depth_convention"] == "MAX_Z"
    assert forward_meta["valid_pixel_mask"][0, 0]


def test_depth_maps_preserve_holes_concavity_and_single_point_coverage():
    assistant = VisionDesignAssistant()
    occluded = np.array(
        [
            [0.0, 0.0, 0.0],
            [4.0, 0.0, 0.0],
            [0.0, 4.0, 0.0],
            [4.0, 4.0, 0.0],
            [2.0, 2.0, 0.0],
            [2.0, 2.0, 4.0],
        ]
    )
    depth_maps = assistant.render_orthographic_depth_maps(occluded, resolution=5)
    top_meta = assistant.last_projection_metadata["top_xy"]
    assert depth_maps["top_xy"][2, 2] == pytest.approx(1.1)
    assert top_meta["valid_pixel_mask"][2, 2]

    ring = np.array(
        [[0.0, 0.0, 1.0], [4.0, 0.0, 1.0], [0.0, 4.0, 1.0], [4.0, 4.0, 1.0]]
    )
    assistant.render_orthographic_depth_maps(ring, resolution=5)
    assert not assistant.last_projection_metadata["top_xy"]["valid_pixel_mask"][2, 2]

    sparse_maps = assistant.render_orthographic_depth_maps(
        np.array([[9.0, -2.0, 100.0]]), resolution=4
    )
    for view_name, image in sparse_maps.items():
        assert image.shape == (4, 4)
        assert assistant.last_projection_metadata[view_name]["valid_pixel_mask"].sum() == 1


def test_nominal_dimension_stays_a_proposal_and_degenerate_normal_stays_unknown():
    assistant = VisionDesignAssistant()
    result = assistant.infer_design_intent([{"type": "CYLINDER", "radius": 2.4, "height": 10.0,
                                               "axis": [0.0, 0.0, 0.0]}])[0]
    assert result["radius"] == pytest.approx(2.4)
    assert result["observed_diameter_mm"] == pytest.approx(4.8)
    assert result["nominal_diameter_proposal_mm"] == pytest.approx(5.0)
    assert result["requires_confirmation"] is True
    assert result["nominal_axis_proposal"] is None
    assert result["observed_axis"] == [0.0, 0.0, 0.0]


def test_nominal_dimensions_preserve_4_8_5_15_and_out_of_tolerance_observations():
    assistant = VisionDesignAssistant()
    results = assistant.infer_design_intent([
        {"type": "CYLINDER", "radius": 2.4, "height": 5.37,
         "radius_uncertainty_mm": 0.05, "axis": [0.0, 0.0, 1.0]},
        {"type": "CYLINDER", "radius": 2.575, "height": 10.0,
         "axis": [0.0, 0.0, 1.0]},
    ])
    first, second = results
    assert first["radius"] == pytest.approx(2.4)
    assert first["height"] == pytest.approx(5.37)
    assert first["observed_diameter_mm"] == pytest.approx(4.8)
    assert first["nominal_diameter_proposal_mm"] == pytest.approx(5.0)
    assert first["diameter_delta_mm"] == pytest.approx(0.2)
    assert first["diameter_uncertainty_mm"] == pytest.approx(0.1)
    assert first["observed_height_mm"] == pytest.approx(5.37)
    assert first["nominal_height_proposal_mm"] == pytest.approx(5.37)
    assert first["height_delta_mm"] == pytest.approx(0.0)
    assert first["height_uncertainty_mm"] == "UNKNOWN"
    assert second["observed_diameter_mm"] == pytest.approx(5.15)
    assert second["nominal_diameter_proposal_mm"] == pytest.approx(5.0)
    assert second["diameter_delta_mm"] == pytest.approx(-0.15)
    assert second["radius"] == pytest.approx(2.575)


def test_degenerate_cylinder_axis_requires_review_even_without_dimension_change():
    result = VisionDesignAssistant().infer_design_intent([{
        "type": "CYLINDER", "radius": 2.5, "height": 10.0, "axis": [0.0, 0.0, 0.0]
    }])[0]
    assert result["radius"] == pytest.approx(2.5)
    assert result["diameter_delta_mm"] == pytest.approx(0.0)
    assert result["axis_status"] == "DEGENERATE_NORMAL"
    assert result["requires_confirmation"] is True


def test_oblique_plane_keeps_observed_normal_and_reports_proposal():
    observed = [2**-0.5, 2**-0.5, 0.0]
    result = VisionDesignAssistant().infer_design_intent([{
        "type": "PLANE", "normal": observed, "offset_d": 3.141592
    }])[0]
    assert result["observed_normal"] == observed
    assert result["nominal_axis_proposal"] == pytest.approx(observed, abs=1e-4)
    assert result["observed_offset_d"] == pytest.approx(3.141592)
    assert result["nominal_offset_proposal_d"] == pytest.approx(3.142)
    assert result["requires_confirmation"] is True


@pytest.mark.parametrize("normal", ([0.0, 0.0, 0.0], [float("nan"), 0.0, 1.0]))
def test_degenerate_or_nonfinite_plane_normal_stays_unknown(normal):
    result = VisionDesignAssistant().infer_design_intent([{
        "type": "PLANE", "normal": normal, "offset_d": 2.0
    }])[0]

    assert result["observed_normal"] == normal
    assert result["nominal_axis_proposal"] is None
    assert result["normal_status"] == "DEGENERATE_NORMAL"
    assert result["requires_confirmation"] is True


def test_orthographic_depth_maps_use_visible_extreme_and_ignore_point_order():
    points = np.asarray([
        [0.0, 0.0, 0.0],
        [0.0, 0.0, 10.0],
        [10.0, 10.0, 0.0],
    ])
    assistant = VisionDesignAssistant()
    forward = assistant.render_orthographic_depth_maps(points, resolution=3)
    metadata = assistant.last_projection_metadata
    reverse = assistant.render_orthographic_depth_maps(points[::-1], resolution=3)

    assert all(np.array_equal(forward[name], reverse[name]) for name in forward)
    assert forward["top_xy"][0, 0] == pytest.approx(1.1)
    assert metadata["top_xy"]["depth_convention"] == "MAX_Z"
    assert metadata["top_xy"]["valid_pixel_mask"][0, 0]
    assert metadata["top_xy"]["original_world_frame"]["origin"] == [0.0, 0.0, 0.0]

