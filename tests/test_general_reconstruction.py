"""Tests for General Arbitrary B-Rep Scan-to-CAD Reconstruction Engine."""
from __future__ import annotations
import json
from pathlib import Path
import numpy as np
import pytest
from scan2cad_recovery.general_reconstruction import (
    reconstruct_arbitrary_scan,
    detect_geometric_primitives,
    _automatic_planar_patch_tolerance,
    HAS_OCP,
)
from scan2cad_recovery import general_reconstruction
from scan2cad_recovery import planar_patches
from scan2cad_recovery import smart_cad_engine
from scan2cad_recovery.cli import main as cli_main
pytestmark = pytest.mark.integration

FANDISK = Path(__file__).resolve().parents[1] / "fixtures" / "real_scans" / "fandisk.ply"


@pytest.mark.parametrize("scale_mm", [0.0, -1.0, float("nan"), float("inf"), True, 10**400])
def test_general_reconstruction_rejects_invalid_scale_before_output(tmp_path, monkeypatch, scale_mm):
    monkeypatch.setattr(general_reconstruction, "HAS_OCP", True)
    output = tmp_path / "invalid-scale"

    with pytest.raises(general_reconstruction.GeneralReconstructionError, match="INVALID_SCALE_MM"):
        reconstruct_arbitrary_scan(tmp_path / "missing.ply", output, scale_mm=scale_mm)

    assert not output.exists()


@pytest.mark.parametrize("scale_mm", [0.0, -1.0, float("nan"), float("inf"), True, 10**400])
def test_open_surface_draft_rejects_invalid_scale_before_load(tmp_path, scale_mm):
    with pytest.raises(general_reconstruction.GeneralReconstructionError, match="INVALID_INPUT"):
        general_reconstruction.prepare_open_surface_draft(
            b"mesh", "ply", scale_mm, tmp_path / "draft",
        )


def test_general_reconstruction_rejects_scale_overflow(tmp_path, monkeypatch):
    import trimesh

    monkeypatch.setattr(general_reconstruction, "HAS_OCP", True)
    mesh = trimesh.Trimesh(
        vertices=np.asarray([[1e200, 0., 0.], [0., 1e200, 0.], [0., 0., 1e200]]),
        faces=np.asarray([[0, 1, 2]]),
        process=False,
    )

    with pytest.raises(general_reconstruction.GeneralReconstructionError, match="SCALE_OVERFLOW"):
        reconstruct_arbitrary_scan(
            tmp_path / "preloaded.ply", tmp_path / "overflow", scale_mm=1e200,
            preloaded_mesh=mesh,
        )


def test_open_surface_draft_rejects_scale_overflow_before_topology(tmp_path, monkeypatch):
    import trimesh

    vertices = np.asarray([[1e200, 0., 0.], [0., 1e200, 0.], [0., 0., 1e200]])
    mesh = trimesh.Trimesh(vertices=vertices, faces=np.asarray([[0, 1, 2]]), process=False)
    monkeypatch.setattr(general_reconstruction.trimesh, "load", lambda *args, **kwargs: mesh)
    monkeypatch.setattr(
        general_reconstruction, "deduplicate_mesh",
        lambda vertices, faces, **kwargs: (vertices.copy(), faces, "cpu"),
    )

    with pytest.raises(general_reconstruction.GeneralReconstructionError, match="SCALE_OVERFLOW"):
        general_reconstruction.prepare_open_surface_draft(
            b"mesh", "ply", 1e200, tmp_path / "draft",
        )


@pytest.mark.parametrize(
    "scale",
    [
        0.001, 0.003, 0.01, 0.03, 0.1, 0.3, 1.0, 3.0,
        10.0, 25.4, 30.0, 100.0, 300.0, 1_000.0, 10_000.0,
    ],
)
def test_automatic_planar_tolerance_scales_with_scan_and_respects_cap(scale):
    vertices = np.asarray([
        [0.0, 0.0, 0.0], [scale, 0.0, 0.0],
        [0.0, scale, 0.0], [scale, scale, 0.0],
    ])
    faces = np.asarray([[0, 1, 2], [1, 3, 2]], dtype=np.int64)

    tolerance = _automatic_planar_patch_tolerance(vertices, faces)

    diagonal = float(np.linalg.norm(np.ptp(vertices, axis=0)))
    assert tolerance == pytest.approx(min(0.25, diagonal * 0.002, scale * 1.5))


def test_primitive_detector_default_uses_automatic_scan_fit_tolerance(monkeypatch):
    vertices = np.asarray([
        [0.0, 0.0, 0.0], [1_000.0, 0.0, 0.0],
        [0.0, 1_000.0, 0.0], [1_000.0, 1_000.0, 0.0],
    ])
    faces = np.asarray([[0, 1, 2], [1, 3, 2]], dtype=np.int64)
    tolerances = []

    def capture_tolerance(*args, **kwargs):
        tolerances.append(kwargs["tolerance"])
        return []

    from scan2cad_recovery.reconstruction import geometric_evidence
    monkeypatch.setattr(geometric_evidence, "group_coplanar_triangle_patches", capture_tolerance)
    detect_geometric_primitives(vertices, faces)

    assert tolerances == [pytest.approx(_automatic_planar_patch_tolerance(vertices, faces))]


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE / CadQuery required")
@pytest.mark.parametrize("reduction_fails", [False, True])
def test_dense_open_surface_uses_reviewed_reduction_before_analytic_fit(
        tmp_path, monkeypatch, reduction_fails):
    import trimesh

    side = 102  # 20,402 faces: just over the candidate face budget below.
    x, y = np.meshgrid(np.arange(side), np.arange(side))
    vertices = np.column_stack((x.ravel(), y.ravel(), np.zeros(side * side)))
    faces = []
    for row in range(side - 1):
        for column in range(side - 1):
            lower_left = row * side + column
            lower_right = lower_left + 1
            upper_left = lower_left + side
            upper_right = upper_left + 1
            faces.extend(((lower_left, lower_right, upper_left),
                          (lower_right, upper_right, upper_left)))
    mesh = trimesh.Trimesh(vertices=vertices, faces=np.asarray(faces), process=False)
    raw = mesh.export(file_type="ply")
    monkeypatch.setattr(general_reconstruction, "_OPEN_SURFACE_CANDIDATE_FACE_LIMIT", 20_000)
    monkeypatch.setattr(general_reconstruction, "_TESSELLATED_STEP_FACE_THRESHOLD", 1)

    coarse_xy = np.asarray([[x, y] for y in (0.0, 50.0, 100.0)
                            for x in (0.0, 50.0, 100.0)])
    coarse_vertices = np.column_stack((coarse_xy, np.zeros(len(coarse_xy))))
    coarse_faces = []
    for row in range(2):
        for column in range(2):
            lower_left = row * 3 + column
            coarse_faces.extend(((lower_left, lower_left + 1, lower_left + 3),
                                 (lower_left + 1, lower_left + 4, lower_left + 3)))
    reduced = {"vertices": coarse_vertices, "faces": np.asarray(coarse_faces),
               "deviation": {"max_mm": 0.01, "rms_mm": 0.005,
                             "allowed_deviation_mm": 0.25,
                             "sampling_spacing_mm": 1.0}}
    prepare_calls = []

    def reviewed_reduction(source_vertices, source_faces, *, max_faces, **kwargs):
        prepare_calls.append((len(source_vertices), len(source_faces), max_faces))
        if reduction_fails:
            raise ValueError("SIMPLIFICATION_DEVIATION_TOO_HIGH")
        return reduced

    from scan2cad_recovery import scan_cleaning
    monkeypatch.setattr(scan_cleaning, "prepare_reviewed_mesh", reviewed_reduction)

    result = general_reconstruction.prepare_open_surface_draft(
        raw, "ply", 1.0, tmp_path / "dense-open-surface"
    )

    expected_prepare_calls = [(len(vertices), len(faces), 20_000)]
    if reduction_fails:
        expected_prepare_calls.append((len(vertices), len(faces), 40_000))
    assert prepare_calls == expected_prepare_calls
    if reduction_fails:
        assert result["validation"]["source_geometry_preserved"] is True
        assert result["validation"]["simplification_fallback"]["reason"] == "SIMPLIFICATION_DEVIATION_TOO_HIGH"
        assert result["surface_representation"] == "HYBRID_ANALYTIC_PLANAR_PATCHES"
    else:
        assert result["validation"]["source_geometry_preserved"] is False
        assert result["validation"]["planar_patch_aggregation"]["patch_count"] == 1
        assert result["validation"]["unknown_regions"]
        assert result["validation"]["solid_count"] == 0


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE / CadQuery required")
def test_source_preserved_non_coplanar_scan_keeps_local_planar_fits(tmp_path, monkeypatch):
    import trimesh
    from scan2cad_recovery import scan_cleaning

    side = 102
    x, y = np.meshgrid(np.arange(side), np.arange(side))
    vertices = np.column_stack((x.ravel(), y.ravel(), np.zeros(side * side)))
    faces = []
    for row in range(side - 1):
        for column in range(side - 1):
            lower_left = row * side + column
            lower_right = lower_left + 1
            upper_left = lower_left + side
            upper_right = upper_left + 1
            faces.extend(((lower_left, lower_right, upper_left),
                          (lower_right, upper_right, upper_left)))

    def vertical_index(z_index, y_index):
        if z_index == 0:
            return y_index * side
        return side * side + (z_index - 1) * side + y_index

    vertical_vertices = np.asarray(
        [[0, y_index, z_index]
         for z_index in range(1, side)
         for y_index in range(side)],
        dtype=np.float64,
    )
    vertices = np.vstack((vertices, vertical_vertices))
    for z_index in range(side - 1):
        for y_index in range(side - 1):
            lower_left = vertical_index(z_index, y_index)
            lower_right = vertical_index(z_index, y_index + 1)
            upper_left = vertical_index(z_index + 1, y_index)
            upper_right = vertical_index(z_index + 1, y_index + 1)
            faces.extend(((lower_left, lower_right, upper_left),
                          (lower_right, upper_right, upper_left)))

    mesh = trimesh.Trimesh(vertices=vertices, faces=np.asarray(faces), process=False)
    assert len(mesh.faces) > 40_000
    raw = mesh.export(file_type="ply")
    monkeypatch.setattr(general_reconstruction, "_OPEN_SURFACE_CANDIDATE_FACE_LIMIT", 25_000)
    monkeypatch.setattr(general_reconstruction, "_TESSELLATED_STEP_FACE_THRESHOLD", 1)

    def refuse_reduction(*_args, **_kwargs):
        raise ValueError("SIMPLIFICATION_DEVIATION_TOO_HIGH")

    monkeypatch.setattr(scan_cleaning, "prepare_reviewed_mesh", refuse_reduction)

    result = general_reconstruction.prepare_open_surface_draft(
        raw, "ply", 1.0, tmp_path / "non-coplanar-open-surface"
    )

    assert result["validation"]["source_geometry_preserved"] is True
    assert result["surface_representation"] == "HYBRID_ANALYTIC_PLANAR_PATCHES"
    assert result["planar_patch_aggregation"]["patch_count"] >= 2
    assert result["validation"]["solid_count"] == 0
    assert result["validation"]["section_validation"]["certified"] is False
    assert result["validation"]["section_validation"]["review_only"] is True
    assert result["unknown_regions"]


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE / CadQuery required")
@pytest.mark.parametrize("invalid_best_effort", [False, True])
def test_over_budget_best_effort_is_saved_as_review_only_candidate(
        tmp_path, monkeypatch, invalid_best_effort):
    import trimesh
    from scan2cad_recovery.mesh_quality_budget import FaceBudgetExhausted

    side = 102
    x, y = np.meshgrid(np.arange(side), np.arange(side))
    vertices = np.column_stack((x.ravel(), y.ravel(), np.zeros(side * side)))
    faces = []
    for row in range(side - 1):
        for column in range(side - 1):
            lower_left = row * side + column
            lower_right = lower_left + 1
            upper_left = lower_left + side
            upper_right = upper_left + 1
            faces.extend(((lower_left, lower_right, upper_left),
                          (lower_right, upper_right, upper_left)))
    mesh = trimesh.Trimesh(vertices=vertices, faces=np.asarray(faces), process=False)
    raw = mesh.export(file_type="ply")
    monkeypatch.setattr(general_reconstruction, "_OPEN_SURFACE_CANDIDATE_FACE_LIMIT", 20_000)
    monkeypatch.setattr(general_reconstruction, "_TESSELLATED_STEP_FACE_THRESHOLD", 1)

    coarse_xy = np.asarray([[x, y] for y in (0.0, 50.0, 100.0)
                            for x in (0.0, 50.0, 100.0)])
    coarse_vertices = np.column_stack((coarse_xy, np.zeros(len(coarse_xy))))
    coarse_faces = np.asarray([
        (0, 1, 3), (1, 4, 3), (1, 2, 4), (2, 5, 4),
        (3, 4, 6), (4, 7, 6), (4, 5, 7), (5, 8, 7),
    ])
    best_effort = {
        "vertices": coarse_vertices,
        "faces": coarse_faces,
        "deviation": {
            "max_mm": 0.8,
            "rms_mm": 0.2,
            "allowed_deviation_mm": 0.25,
            "sampling_spacing_mm": 1.0,
            "within_limit": False,
        },
        "face_budget": {"initial": 10_000, "used": len(coarse_faces),
                        "maximum": 20_000, "refinements": 2},
    }
    if invalid_best_effort:
        best_effort["faces"] = coarse_faces.copy()
        best_effort["faces"][0, 0] = len(coarse_vertices)

    def exhausted_reduction(*args, **kwargs):
        raise FaceBudgetExhausted(
            20_000, best_effort=best_effort, refinements=2
        )

    monkeypatch.setattr(
        general_reconstruction, "prepare_with_adaptive_face_budget", exhausted_reduction
    )

    result = general_reconstruction.prepare_open_surface_draft(
        raw, "ply", 1.0, tmp_path / "review-only-best-effort"
    )

    validation = result["validation"]
    if invalid_best_effort:
        assert validation["source_geometry_preserved"] is True
        assert validation["simplification_fallback"]["reason"] == "SIMPLIFICATION_DEVIATION_TOO_HIGH"
        assert result.get("review_only_candidate") is None
    else:
        assert validation["source_geometry_preserved"] is True
        assert validation["simplification_face_budget"]["candidate_face_count"] == len(faces)
        assert validation["simplification_deviation"] is None
        assert validation["simplification_quality_review"]["status"] == "REVIEW_REQUIRED"
        assert validation["simplification_fallback"]["status"] == "SOURCE_PRESERVED"
        preview = result["review_only_candidate"]
        assert preview["status"] == "REVIEW_ONLY_CANDIDATE"
        assert preview["export_allowed"] is False
        assert (tmp_path / "review-only-best-effort" / preview["file"]).is_file()
        assert preview["face_count"] == len(coarse_faces)
        assert preview["deviation"]["within_limit"] is False
    assert validation["unknown_regions"]
    assert validation["solid_count"] == 0
    assert raw == mesh.export(file_type="ply")


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE / CadQuery required")
def test_general_arbitrary_worker_refuses_implicit_bounding_box(tmp_path):
    from scan2cad_recovery.cad_worker import BuildError, build_general_arbitrary

    output = tmp_path / "implicit_placeholder"
    with pytest.raises(BuildError, match="GENERAL_ARBITRARY_REQUIRES_EXPLICIT_CAD_IR"):
        build_general_arbitrary({"point_count": 1000}, output)
    assert not output.exists()


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE is required for STEP reconstruction")
def test_open_surface_candidate_reuses_its_planar_patch_fit(tmp_path, monkeypatch):
    import trimesh

    mesh = trimesh.creation.box(extents=(10.0, 8.0, 6.0))
    mesh = mesh.subdivide()
    mesh.update_faces(mesh.face_normals[:, 2] < 0.9)
    source = tmp_path / "open_box.stl"
    source.write_bytes(mesh.export(file_type="stl"))

    from scan2cad_recovery.reconstruction import geometric_evidence
    original_grouping = geometric_evidence.group_coplanar_triangle_patches
    grouping_calls = []

    def count_grouping_calls(*args, **kwargs):
        grouping_calls.append(kwargs.copy())
        return original_grouping(*args, **kwargs)

    monkeypatch.setattr(geometric_evidence, "group_coplanar_triangle_patches", count_grouping_calls)
    result = reconstruct_arbitrary_scan(
        source,
        tmp_path / "candidate",
        scale_mm=1.0,
        max_faces=len(mesh.faces) + 1,
        planar_patch_tolerance_mm=0.01,
    )

    assert len(grouping_calls) == 1
    assert result["candidate_kind"] == "OPEN_SURFACE"
    assert result["planar_patch_aggregation"]["patch_count"] > 0


def test_planar_fit_skips_when_maximum_possible_reduction_is_below_export_gate(monkeypatch):
    vertices = [
        [0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0], [2, 0, 0],
    ]
    faces = [[0, 1, 2], [1, 3, 2], [1, 4, 3]]
    for index in range(97):
        base = len(vertices)
        x = 10.0 + index * 2.0
        vertices.extend([[x, 0, 0], [x + 1, 0, 0], [x, 1, 0]])
        faces.append([base, base + 1, base + 2])

    def fitting_must_be_skipped(_faces):
        raise AssertionError("patch loops are useless below the CAD face-reduction gate")

    monkeypatch.setattr(planar_patches, "_boundary_loops", fitting_must_be_skipped)
    result = planar_patches.group_coplanar_triangle_patches(
        np.asarray(vertices, dtype=float),
        np.asarray(faces, dtype=np.int64),
        tolerance=1e-6,
        minimum_faces=3,
        minimum_export_reduction_ratio=0.1,
    )

    assert result == []


def test_primitive_detection_finds_plane_independent_of_world_orientation():
    normal = np.asarray((1.0, 1.0, 1.0), dtype=float)
    normal /= np.linalg.norm(normal)
    axis = np.asarray([1.0, -1.0, 0.0])
    axis /= np.linalg.norm(axis)
    other = np.cross(normal, axis)
    vertices = np.asarray([[0.0, 0.0, 0.0], axis, other, axis + other])
    faces = np.asarray([[0, 1, 2], [1, 3, 2]])

    result = detect_geometric_primitives(vertices, faces)

    assert len(result["planar_faces"]) == 1
    detected = np.asarray(result["planar_faces"][0]["normal"])
    assert abs(float(detected @ normal)) == pytest.approx(1.0, abs=1e-8)
    assert result["planar_faces"][0]["face_count"] == 2
    assert result["planar_faces"][0]["fit_residual_rms_mm"] == pytest.approx(0.0, abs=1e-12)
    assert result["planar_faces"][0]["confidence"] == 1.0
    assert result["planar_faces"][0]["confidence_basis"] == "ONE_MINUS_RMS_RESIDUAL_OVER_FIT_TOLERANCE"


def test_primitive_detection_does_not_evaluate_volume_for_open_planar_mesh():
    import warnings

    vertices = np.asarray(
        [[float(x), float(y), 0.0] for y in range(4) for x in range(4)],
        dtype=float,
    )
    faces = []
    for y in range(3):
        for x in range(3):
            lower_left = y * 4 + x
            lower_right = lower_left + 1
            upper_left = lower_left + 4
            upper_right = upper_left + 1
            faces.extend(
                ([lower_left, lower_right, upper_right], [lower_left, upper_right, upper_left])
            )

    with warnings.catch_warnings():
        warnings.filterwarnings(
            "error",
            message="invalid value encountered in divide",
            category=RuntimeWarning,
        )
        result = detect_geometric_primitives(vertices, np.asarray(faces, dtype=np.int64))

    assert len(result["planar_faces"]) == 1


def test_primitive_detection_keeps_disconnected_parallel_planes_separate():
    vertices = np.asarray([
        [0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [1.0, 1.0, 0.0],
        [0.0, 0.0, 1.0], [1.0, 0.0, 1.0], [0.0, 1.0, 1.0], [1.0, 1.0, 1.0],
    ])
    faces = np.asarray([[0, 1, 2], [1, 3, 2], [4, 5, 6], [5, 7, 6]])

    result = detect_geometric_primitives(vertices, faces)

    assert len(result["planar_faces"]) == 2
    offsets = sorted(plane["distance_mm"] for plane in result["planar_faces"])
    assert offsets == pytest.approx([0.0, 1.0])
    assert all(plane["face_count"] == 2 for plane in result["planar_faces"])


def test_primitive_detection_finds_cylindrical_side_and_reports_fit_confidence():
    import trimesh

    mesh = trimesh.creation.cylinder(radius=5.0, height=12.0, sections=48)
    side = np.abs(mesh.face_normals[:, 2]) < 0.1
    vertices = np.asarray(mesh.vertices, dtype=float)
    faces = np.asarray(mesh.faces[side], dtype=np.int64)

    result = detect_geometric_primitives(vertices, faces)

    assert len(result["cylindrical_patches"]) == 1
    cylinder = result["cylindrical_patches"][0]
    assert cylinder["radius_mm"] == pytest.approx(5.0, abs=0.02)
    assert cylinder["fit_residual_mm"] < 0.02
    assert cylinder["angular_coverage_degrees"] > 350
    assert 0.8 <= cylinder["confidence"] <= 1.0
    assert cylinder["status"] == "PROPOSED"
    assert cylinder["fit_kind"] == "SAMPLED_ESTIMATE"


def test_cylinder_candidate_respects_scan_derived_fit_tolerance():
    import trimesh

    mesh = trimesh.creation.cylinder(radius=5.0, height=12.0, sections=48)
    vertices = np.asarray(mesh.vertices, dtype=float)
    angle = np.arctan2(vertices[:, 1], vertices[:, 0])
    vertices[:, :2] *= (1.0 + 0.002 * np.cos(angle * 5.0))[:, None]
    side = np.abs(mesh.face_normals[:, 2]) < 0.1
    result = detect_geometric_primitives(
        vertices, np.asarray(mesh.faces[side], dtype=np.int64),
        _planar_fit_tolerance_mm=0.001,
    )

    assert len(result["cylindrical_patches"]) == 1
    cylinder = result["cylindrical_patches"][0]
    assert cylinder["fit_residual_mm"] > cylinder["fit_tolerance_mm"]
    assert cylinder["status"] == "UNCERTAIN"


def test_primitive_detection_marks_short_cylindrical_arc_uncertain():
    import trimesh

    mesh = trimesh.creation.cylinder(radius=5.0, height=12.0, sections=48)
    centers = np.asarray(mesh.triangles_center, dtype=float)
    angles = np.mod(np.arctan2(centers[:, 1], centers[:, 0]), 2.0 * np.pi)
    arc = (angles < np.deg2rad(95.0)) & (np.abs(mesh.face_normals[:, 2]) < 0.1)

    result = detect_geometric_primitives(
        np.asarray(mesh.vertices, dtype=float), np.asarray(mesh.faces[arc], dtype=np.int64)
    )

    assert len(result["cylindrical_patches"]) == 1
    cylinder = result["cylindrical_patches"][0]
    assert cylinder["angular_coverage_degrees"] < 120
    assert cylinder["status"] == "UNCERTAIN"
    assert cylinder["confidence"] < 0.65


def test_primitive_detection_does_not_call_sphere_a_cylinder():
    import trimesh

    mesh = trimesh.creation.icosphere(subdivisions=2, radius=5.0)

    result = detect_geometric_primitives(
        np.asarray(mesh.vertices, dtype=float), np.asarray(mesh.faces, dtype=np.int64)
    )

    assert result["cylindrical_patches"] == []


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE / CadQuery required")
def test_open_cylindrical_scan_exports_fit_as_uncertified_cad_ir(tmp_path):
    import trimesh

    mesh = trimesh.creation.cylinder(radius=5.0, height=12.0, sections=24)
    side = np.abs(mesh.face_normals[:, 2]) < 0.1
    mesh.update_faces(side)
    source = tmp_path / "open-cylinder.ply"
    source.write_bytes(trimesh.exchange.ply.export_ply(mesh, encoding="binary_little_endian"))

    result = reconstruct_arbitrary_scan(
        source, tmp_path / "open-cylinder-output", cylindrical_patch_tolerance_mm=0.05
    )

    assert result["candidate_kind"] == "OPEN_SURFACE"
    cad_ir = json.loads(Path(result["files"]["cad_json"]).read_text(encoding="utf-8"))
    cylinder = cad_ir["primitives"]["cylindrical_patches"][0]
    assert cylinder["status"] == "PROPOSED"
    assert cylinder["fit_kind"] == "SAMPLED_ESTIMATE"
    assert cad_ir["parameters"]["detected_cylinders_count"] == 1
    assert cad_ir["parameters"]["surface_representation"] == "ANALYTIC_CYLINDER"
    assert cad_ir["parameters"]["face_count"] == len(mesh.faces)
    assert cad_ir["parameters"]["exported_face_count"] == 1
    validation = json.loads(Path(result["files"]["validation"]).read_text(encoding="utf-8"))
    assert validation["step_roundtrip_valid"] is True
    assert validation["unknown_regions"][0]["status"] == "UNKNOWN"


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE / CadQuery required")
def test_noisy_cylindrical_scan_falls_back_to_triangle_faces(tmp_path):
    import trimesh

    mesh = trimesh.creation.cylinder(radius=5.0, height=12.0, sections=24)
    side = np.abs(mesh.face_normals[:, 2]) < 0.1
    mesh.update_faces(side)
    vertices = np.asarray(mesh.vertices, dtype=float)
    radial = vertices[:, :2] / np.maximum(np.linalg.norm(vertices[:, :2], axis=1, keepdims=True), 1e-12)
    vertices[:, :2] += radial * np.random.default_rng(7).normal(0.0, 0.15, len(vertices))[:, None]
    mesh.vertices = vertices
    source = tmp_path / "noisy-open-cylinder.ply"
    source.write_bytes(trimesh.exchange.ply.export_ply(mesh, encoding="binary_little_endian"))

    result = reconstruct_arbitrary_scan(source, tmp_path / "noisy-open-cylinder-output")

    assert result["candidate_kind"] == "OPEN_SURFACE"
    cad_ir = json.loads(Path(result["files"]["cad_json"]).read_text(encoding="utf-8"))
    assert cad_ir["primitives"]["cylindrical_patches"][0]["status"] == "UNCERTAIN"
    assert cad_ir["parameters"]["surface_representation"] == "TRIANGULATED_FALLBACK"
    assert cad_ir["parameters"]["face_count"] == len(mesh.faces)


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE / CadQuery required")
def test_reconstruct_closed_triangle_scan_produces_one_valid_solid(tmp_path):
    import trimesh
    mesh=trimesh.creation.icosphere(subdivisions=2,radius=10.)
    source=tmp_path/'closed-scan.ply'
    source.write_bytes(trimesh.exchange.ply.export_ply(mesh,encoding='binary_little_endian'))

    result=reconstruct_arbitrary_scan(source,tmp_path/'closed-output',scale_mm=1.)

    assert result['status']=='SUCCESS'
    assert result['candidate_kind']=='SOLID'
    assert result['solid_count']==1
    assert result['volume_mm3']>0
    assert Path(result['files']['step']).is_file()


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE / CadQuery required")
def test_reconstruct_arbitrary_fandisk(tmp_path):
    if not FANDISK.is_file():
        pytest.skip("Fandisk scan fixture not downloaded")

    out = tmp_path / "fandisk_out"
    res = reconstruct_arbitrary_scan(FANDISK, out)

    assert res["status"] == "SUCCESS"
    assert res["is_valid"] is True
    assert res["volume_mm3"] > 0
    assert (out / "model.step").is_file()
    assert (out / "model.step").stat().st_size > 1000
    assert (out / "model.stl").is_file()
    assert (out / "model.cad.json").is_file()
    assert (out / "model.py").is_file()
    assert (out / "validation.json").is_file()

    val_data = json.loads((out / "validation.json").read_text(encoding="utf-8"))
    assert val_data["status"] == "VALID"
    assert val_data["solid_count"] == 1


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE / CadQuery required")
def test_cli_general_arbitrary_scan(tmp_path):
    if not FANDISK.is_file():
        pytest.skip("Fandisk scan fixture not downloaded")

    out = tmp_path / "cli_out"
    ret = cli_main([
        str(FANDISK),
        "--output", str(out),
        "--family", "GENERAL_ARBITRARY",
        "--confirm-scale",
        "--confirm-cad",
    ])
    assert ret == 0
    assert (out / "model.step").is_file()
    assert (out / "model.cad.json").is_file()


def test_cli_smart_gpu_reports_open_surface_without_solid_metrics(
    tmp_path, capsys, monkeypatch
):
    source = tmp_path / "open_scan.stl"
    source.write_bytes(b"test scan")
    output = tmp_path / "open_surface_candidate"

    class OpenSurfaceEngine:
        def process_and_reconstruct(self, input_path, output_dir, *, scale_mm):
            output_dir.mkdir(parents=True, exist_ok=True)
            (output_dir / "model.step").write_bytes(b"validated open surface STEP")
            return {"status": "OPEN_SURFACE_DRAFT"}

    monkeypatch.setattr(smart_cad_engine, "SmartGPUEngine", OpenSurfaceEngine)

    result = cli_main([
        str(source),
        "--output", str(output),
        "--scale-mm-per-source-unit", "1.0",
        "--confirm-scale",
        "--confirm-cad",
        "--smart-gpu",
    ])

    assert result == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["status"] == "OPEN_SURFACE_DRAFT"
    assert payload["solid_status"] is None
    assert payload["volume_mm3"] is None
    assert payload["metrology"] is None
    assert (output / "model.step").is_file()


@pytest.mark.skipif(not HAS_OCP, reason="OpenCASCADE / CadQuery required")
def test_api_bbox_only_arbitrary_build_is_refused(fixture_client):
    if not FANDISK.is_file():
        pytest.skip("Fandisk scan fixture not downloaded")

    client, root = fixture_client
    # 1. Create project
    proj_resp = client.post("/api/v1/projects", json={"name": "Fandisk Arbitrary Test"})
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

    # 4. Propose automatic PCA frame
    prop_frame = client.post(f"/api/v1/projects/{pid}/frame/{aid}/propose")
    assert prop_frame.status_code == 200, prop_frame.text
    frame_data = prop_frame.json()
    assert frame_data["status"] == "PROPOSED_PENDING_CONFIRMATION"

    # 5. Analyze as GENERAL_ARBITRARY
    analyze_resp = client.post(
        f"/api/v1/projects/{pid}/analyze",
        json={
            "expected_revision": 2,
            "asset_id": aid,
            "family": "GENERAL_ARBITRARY",
        },
    )
    assert analyze_resp.status_code == 201, analyze_resp.text
    proposal = analyze_resp.json()
    assert proposal["family"] == "GENERAL_ARBITRARY"
    assert "bbox_x" in proposal["parameters"]
    assert "bbox_y" in proposal["parameters"]
    assert "bbox_z" in proposal["parameters"]
    assert "point_count" in proposal["parameters"]
    assert type(proposal["parameters"]["point_count"]) is int

    # Bounding-box extents are not enough information to build arbitrary CAD.
    build_resp = client.post(
        f"/api/v1/projects/{pid}/cad/build/general",
        json={
            "expected_revision": 3,
            "asset_id": aid,
            "proposal_id": proposal["proposal_id"],
            "user_confirmed": True,
            **proposal["parameters"],
        },
    )
    assert build_resp.status_code == 422, build_resp.text
    error_payload = build_resp.json()
    assert "detail" in error_payload, error_payload
    detail = error_payload["detail"]
    assert detail["code"] == "GENERAL_ARBITRARY_REQUIRES_SCAN_RECONSTRUCTION"
    assert "rozměrů obálky" in detail["message"]


def test_face_component_count_does_not_require_optional_networkx(monkeypatch):
    import sys
    import trimesh

    mesh = trimesh.util.concatenate([trimesh.creation.box(), trimesh.creation.box()])
    monkeypatch.setitem(sys.modules, "networkx", None)

    from scan2cad_recovery.reconstruction.mesh_conditioning import _count_face_components

    assert _count_face_components(mesh) == 2

